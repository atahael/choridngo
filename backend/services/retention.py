"""Delete expired private recordings; schedule daily in production.

Run from repository root: python -m backend.services.retention
"""
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select

from backend.config import Settings
from backend.database import Analysis, Job, OwnerSession, TransferTicket, make_database
from backend.services.storage import delete_audio

logger = logging.getLogger(__name__)


def cleanup(settings: Settings | None = None) -> dict:
    settings = settings or Settings()
    engine, sessions = make_database(settings.database_url)
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.retention_days)
    deleted, failed = 0, 0
    try:
        with sessions() as db:
            db.execute(delete(TransferTicket).where(TransferTicket.expires_at<datetime.now(timezone.utc)))
            db.commit()
            records = db.scalars(select(Analysis).where(Analysis.created_at < cutoff)).all()
            for record in records:
                active = db.scalar(select(Job).where(Job.analysis_id == record.id, Job.status.in_(["queued", "processing"])))
                if active:
                    continue
                try:
                    delete_audio(settings, record.storage_key or f"audio/{record.id}.playback.wav")
                    path = Path(record.audio_path).resolve()
                    if path.is_relative_to(settings.storage_dir.resolve()):
                        path.unlink(missing_ok=True)
                    (settings.storage_dir / f"{record.id}.playback.wav").unlink(missing_ok=True)
                    db.execute(delete(Job).where(Job.analysis_id == record.id))
                    db.delete(record)
                    db.commit()
                    deleted += 1
                except Exception:
                    db.rollback()
                    failed += 1
                    logger.exception("Unable to remove retained analysis %s", record.id)
            used_sessions = select(Analysis.owner_id).union(select(TransferTicket.owner_id))
            db.execute(delete(OwnerSession).where(OwnerSession.expires_at < datetime.now(timezone.utc), OwnerSession.id.not_in(used_sessions)))
            db.commit()
        # Abandoned partial uploads have generated UUID names and no corresponding record.
        with sessions() as db:
            records = db.scalars(select(Analysis)).all()
            paths = {str(Path(record.audio_path).resolve()) for record in records}
            paths.update(str((settings.storage_dir / f"{record.id}.playback.wav").resolve()) for record in records)
        for path in settings.storage_dir.glob("*"):
            if path.is_file() and str(path.resolve()) not in paths and path.stat().st_mtime < cutoff.timestamp():
                path.unlink(missing_ok=True)
        return {"deleted": deleted, "failed": failed}
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(cleanup())
