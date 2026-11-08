import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update

from backend.config import Settings
from backend.database import Analysis, Base, Job, make_database
from backend.services.storage import archive_audio

logger = logging.getLogger(__name__)


def public_job(job: Job) -> dict:
    return {name: getattr(job, name) for name in ("id", "analysis_id", "status", "stage", "progress", "error", "retryable", "attempts")}


def perform_job(job_id: str, settings_data: dict | None = None) -> None:
    settings = Settings(**settings_data) if settings_data else Settings()
    engine, sessions = make_database(settings.database_url)
    try:
        with sessions() as db:
            job = db.get(Job, job_id)
            if not job or job.status != "queued":
                return
            analysis = db.get(Analysis, job.analysis_id)
            if analysis is None:
                return
            claimed = db.execute(update(Job).where(Job.id == job_id, Job.status == "queued").values(
                status="processing", stage="Validating audio", progress=5, attempts=Job.attempts + 1,
                updated_at=datetime.now(timezone.utc)))
            if claimed.rowcount != 1:
                db.rollback()
                return
            db.commit()
            source_path = Path(analysis.audio_path)
            analysis_id = analysis.id
            transcribe, language = job.transcribe, job.language
            claimed_attempt = job.attempts

        try:
            from rq import get_current_job
            dispatch = get_current_job()
            if dispatch is not None:
                dispatch.meta["claimed_attempt"] = claimed_attempt
                dispatch.save_meta()
        except Exception:
            # A temporary queue outage must not discard already claimed analysis work.
            logger.warning("Unable to persist RQ claim metadata for job %s", job_id, exc_info=True)

        def progress(stage: str, percent: int):
            with sessions() as db:
                entry = db.get(Job, job_id)
                if entry:
                    entry.stage = str(stage)[:100]
                    entry.progress = min(98, max(entry.progress, int(percent)))
                    entry.updated_at = datetime.now(timezone.utc)
                    db.commit()

        try:
            from backend.audio.pipeline import analyze_audio
            result = analyze_audio(str(source_path), progress=progress, transcribe=transcribe, language=language)
            if float(result.get("duration", 0)) > settings.max_duration_seconds:
                raise ValueError(f"Recording exceeds the {settings.max_duration_seconds}-second duration limit.")
            from backend.api.schemas import ChordEvent, LyricSegment, validate_segments
            chords = [ChordEvent.model_validate(event) for event in result.get("chords", [])]
            validate_segments(chords, result["duration"])
            # Lyrics include source/alignment metadata; core timestamps still pass the same constraints.
            segments = [LyricSegment.model_validate(event) for event in result.get("lyrics", {}).get("segments", [])]
            validate_segments(segments, result["duration"])
            progress("Preparing browser playback", 96)
            from backend.audio.decode import prepare_playback
            playback = prepare_playback(source_path, settings.storage_dir / f"{analysis_id}.playback.wav")
            storage_key = archive_audio(settings, playback, f"audio/{analysis_id}.playback.wav")
            progress("Finalizing analysis", 98)
            with sessions() as db:
                entry = db.get(Job, job_id)
                record = db.get(Analysis, entry.analysis_id) if entry else None
                if not entry or not record:
                    return
                record.result = result
                record.storage_key = storage_key
                record.storage_bytes=source_path.stat().st_size+playback.stat().st_size
                record.reserved_bytes=0
                entry.status, entry.stage, entry.progress = "completed", "Completed", 100
                entry.error, entry.retryable = None, False
                entry.updated_at = datetime.now(timezone.utc)
                db.commit()
        except Exception as error:
            logger.exception("Analysis job %s failed", job_id)
            with sessions() as db:
                entry = db.get(Job, job_id)
                if entry:
                    record=db.get(Analysis,entry.analysis_id)
                    if record:
                        record.reserved_bytes=0
                    known = isinstance(error, ValueError) or error.__class__.__name__ in {"NonMusicError", "AudioValidationError", "AudioError"}
                    entry.error = str(error)[:500] if known else "Audio analysis failed. Please retry. The server log contains diagnostic details."
                    entry.status, entry.stage = "failed", "Failed"
                    entry.retryable = not known and entry.attempts < 3
                    entry.updated_at = datetime.now(timezone.utc)
                    db.commit()
    finally:
        engine.dispose()


def rq_failure(rq_job, connection, exc_type, exc_value, traceback):
    """RQ also invokes this for timeout/abandoned jobs that bypass perform_job."""
    settings = Settings()
    engine, sessions = make_database(settings.database_url)
    try:
        with sessions() as db:
            entry = db.get(Job, rq_job.args[0])
            if entry and entry.status in {"processing", "queued"}:
                meta = rq_job.get_meta(refresh=True) if hasattr(rq_job, "get_meta") else rq_job.meta
                meta = meta or {}
                expected = meta.get("expected_attempt")
                if expected is not None and entry.attempts != expected - (entry.status == "queued"):
                    # A delayed callback from an earlier dispatch must not fail a newer retry.
                    return
                if entry.status == "processing" and meta.get("claimed_attempt") != entry.attempts:
                    # A duplicate dispatch can fail before claiming while a different worker
                    # is legitimately processing this attempt. Only its claimant can fail it.
                    return
                entry.status, entry.stage = "failed", "Worker interrupted"
                record=db.get(Analysis,entry.analysis_id)
                if record:
                    record.reserved_bytes=0
                entry.error = "The analysis worker stopped or exceeded its resource limit. Retry when capacity is available."
                entry.retryable = entry.attempts < 3
                entry.updated_at = datetime.now(timezone.utc)
                db.commit()
    finally:
        engine.dispose()


class JobRunner:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="choridngo-audio") if settings.job_mode == "local" else None

    def submit(self, job_id: str) -> None:
        if self.pool:
            self.pool.submit(perform_job, job_id, self.settings.model_dump(mode="json"))
        else:
            from redis import Redis
            from rq import Queue
            queue = Queue("audio", connection=Redis.from_url(self.settings.redis_url, socket_connect_timeout=3, socket_timeout=3))
            from uuid import uuid4
            engine, sessions = make_database(self.settings.database_url)
            try:
                with sessions() as db:
                    entry = db.get(Job, job_id)
                    expected_attempt = entry.attempts + 1 if entry else 1
            finally:
                engine.dispose()
            queue.enqueue(perform_job, job_id, job_timeout=3600, job_id=f"analysis-{job_id}-{uuid4()}",
                          result_ttl=86400, failure_ttl=604800, on_failure=rq_failure, meta={"expected_attempt": expected_attempt})

    def recover(self, sessions) -> None:
        with sessions() as db:
            if self.pool:
                # Local startup owns its executor; production workers may still be running.
                interrupted = db.scalars(select(Job).where(Job.status == "processing")).all()
                for job in interrupted:
                    job.status, job.stage = "failed", "Interrupted"
                    job.error = "The local analysis process stopped. Retry this job to resume safely."
                    job.retryable = job.attempts < 3
                    record=db.get(Analysis,job.analysis_id)
                    if record:
                        record.reserved_bytes=0
                    job.updated_at = datetime.now(timezone.utc)
            queued = list(db.scalars(select(Job.id).where(Job.status == "queued")))
            db.commit()
        unavailable = False
        for job_id in queued:
            try:
                if unavailable:
                    raise RuntimeError("Queue is unavailable")
                # Also repairs a crash between the SQL commit and Redis enqueue.
                # Duplicate dispatches are safe: perform_job atomically claims queued rows.
                self.submit(job_id)
            except Exception:
                if not unavailable:
                    logger.exception("Unable to recover queued analysis jobs")
                unavailable = True
                with sessions() as db:
                    changed = db.execute(update(Job).where(Job.id == job_id, Job.status == "queued").values(
                        status="failed", stage="Queue unavailable", retryable=True,
                        error="The analysis queue was unavailable during recovery. Retry when the worker is available.",
                        updated_at=datetime.now(timezone.utc)))
                    if changed.rowcount == 1:
                        entry = db.get(Job, job_id)
                        record = db.get(Analysis, entry.analysis_id) if entry else None
                        if record:
                            record.reserved_bytes = 0
                    db.commit()

    def shutdown(self) -> None:
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=False)
