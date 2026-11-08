"""Supervise API, RQ worker and retention on one persistent host volume.

The process exits when any child exits, allowing the host to restart the unit.
Linux container runtime; local development continues to use scripts/dev.*.
"""
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

logger=logging.getLogger(__name__)

def commands(port):
    return [
        [sys.executable,"-m","uvicorn","backend.main:app","--host","0.0.0.0","--port",str(port),"--no-access-log"],
        [sys.executable,"-m","backend.workers.worker"],
        [sys.executable,"-m","backend.services.maintenance"],
    ]

def repair_interrupted_jobs(settings):
    """This combined runtime owns the only worker sharing its local volume."""
    from backend.database import Analysis,Job,make_database
    from sqlalchemy import select
    from datetime import datetime,timezone
    engine,sessions=make_database(settings.database_url)
    try:
        with sessions() as db:
            for job in db.scalars(select(Job).where(Job.status=='processing')):
                job.status='failed';job.stage='Service restarted';job.retryable=job.attempts<3
                job.error='The analysis service restarted. Retry this recording to resume safely.'
                job.updated_at=datetime.now(timezone.utc)
                analysis=db.get(Analysis,job.analysis_id)
                if analysis:analysis.reserved_bytes=0
            db.commit()
    finally:engine.dispose()

def main():
    if os.name!="posix":
        raise RuntimeError("The production supervisor requires Linux. Use scripts/dev.ps1 for Windows development.")
    if not os.environ.get("PUBLIC_API_URL") and os.environ.get("RENDER_EXTERNAL_URL"):
        os.environ["PUBLIC_API_URL"]=os.environ["RENDER_EXTERNAL_URL"]
    from backend.config import ROOT,Settings
    settings=Settings();settings.ensure_directories()
    if settings.job_mode!="rq":
        raise RuntimeError("The production supervisor requires JOB_MODE=rq.")
    repair_interrupted_jobs(settings)
    stopped=False
    def stop(signum,frame):
        nonlocal stopped
        stopped=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    children=[]
    try:
        for command in commands(int(os.environ.get("PORT","8000"))):
            children.append(subprocess.Popen(command,cwd=ROOT,start_new_session=True))
        while not stopped:
            if any(child.poll() is not None for child in children):
                logger.error("A production child exited; shutting down the service unit")
                return 1
            time.sleep(1)
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                try:os.killpg(child.pid,signal.SIGTERM)
                except ProcessLookupError:pass
        deadline=time.monotonic()+15
        for child in children:
            try:
                child.wait(timeout=max(.1,deadline-time.monotonic()))
            except subprocess.TimeoutExpired:
                try:os.killpg(child.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                child.wait()
        try:repair_interrupted_jobs(settings)
        except Exception:logger.exception('Could not persist shutdown recovery; startup will repair interrupted jobs')

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
