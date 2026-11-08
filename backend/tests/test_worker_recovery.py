"""Startup queue failures must release only the jobs they actually fail."""
from backend.database import Analysis, Job
from backend.tests.test_api import app_client, upload
from backend.workers.jobs import JobRunner


def test_unavailable_queue_recovery_releases_storage_reservation(app_client, monkeypatch):
    app, client, settings = app_client
    job = upload(client).json()
    with app.state.sessions() as db:
        assert db.get(Analysis, job["analysis_id"]).reserved_bytes > 0
    runner = JobRunner(settings.model_copy(update={"job_mode": "rq"}))

    def unavailable(job_id):
        raise ConnectionError("unavailable test queue")

    monkeypatch.setattr(runner, "submit", unavailable)
    runner.recover(app.state.sessions)
    with app.state.sessions() as db:
        failed = db.get(Job, job["id"])
        assert failed.status == "failed" and failed.retryable
        assert db.get(Analysis, job["analysis_id"]).reserved_bytes == 0


def test_recovery_does_not_release_reservation_of_concurrently_claimed_job(app_client, monkeypatch):
    app, client, settings = app_client
    job = upload(client).json()
    with app.state.sessions() as db:
        reserved = db.get(Analysis, job["analysis_id"]).reserved_bytes
        assert reserved > 0
    runner = JobRunner(settings.model_copy(update={"job_mode": "rq"}))

    def another_worker_claimed_before_enqueue_failed(job_id):
        with app.state.sessions() as db:
            entry = db.get(Job, job_id)
            entry.status, entry.attempts = "processing", 1
            db.commit()
        raise ConnectionError("unavailable test queue")

    monkeypatch.setattr(runner, "submit", another_worker_claimed_before_enqueue_failed)
    runner.recover(app.state.sessions)
    with app.state.sessions() as db:
        assert db.get(Job, job["id"]).status == "processing"
        assert db.get(Analysis, job["analysis_id"]).reserved_bytes == reserved


def test_stale_job_poll_does_not_release_a_worker_that_just_reported_progress(app_client):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import event, update

    app, client, settings = app_client
    job = upload(client).json()
    settings.job_mode = "rq"
    with app.state.sessions() as db:
        entry = db.get(Job, job["id"])
        entry.status, entry.attempts = "processing", 1
        entry.updated_at = datetime.now(timezone.utc) - timedelta(seconds=4000)
        reserved = db.get(Analysis, job["analysis_id"]).reserved_bytes
        db.commit()

    refreshed = False

    def worker_progress_before_conditional_repair(connection, cursor, statement, parameters, context, many):
        nonlocal refreshed
        if not refreshed and statement.startswith("UPDATE jobs"):
            refreshed = True
            # Exercise a failed compare-and-set: the worker's fresh heartbeat
            # becomes visible after the poll read its earlier stale timestamp.
            connection.execute(update(Job).where(Job.id == job["id"]).values(updated_at=datetime.now(timezone.utc)))

    event.listen(app.state.engine, "before_cursor_execute", worker_progress_before_conditional_repair)
    try:
        response = client.get("/api/jobs/" + job["id"])
    finally:
        event.remove(app.state.engine, "before_cursor_execute", worker_progress_before_conditional_repair)
    assert refreshed
    assert response.status_code == 200
    assert response.json()["status"] == "processing"
    with app.state.sessions() as db:
        assert db.get(Analysis, job["analysis_id"]).reserved_bytes == reserved
