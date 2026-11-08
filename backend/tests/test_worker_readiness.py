"""Idle worker readiness must cover RQ's actual blocking dequeue interval."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from rq import Worker as RQWorker

from backend.services.readiness import check_ready
from backend.tests.test_api import app_client


def test_production_worker_heartbeat_interval_fits_readiness_window(monkeypatch):
    from backend.workers import worker

    captured = {}
    settings = SimpleNamespace(redis_url="redis://unused", ensure_directories=lambda: None)
    monkeypatch.setattr(worker, "Settings", lambda: settings)
    monkeypatch.setattr(worker.Redis, "from_url", lambda *args, **kwargs: object())
    monkeypatch.setattr(worker, "Queue", lambda *args, **kwargs: "audio")

    class ConfiguredWorker:
        def __init__(self, queues, **kwargs):
            captured.update(kwargs)

        def work(self, **kwargs):
            captured["work"] = kwargs

    monkeypatch.setattr(worker, "Worker", ConfiguredWorker)
    worker.main()

    # Use RQ's real dequeue calculation rather than mirroring it in the test.
    actual = object.__new__(RQWorker)
    actual.worker_ttl = captured["worker_ttl"]
    assert actual.dequeue_timeout == 75
    assert actual.dequeue_timeout < 120
    assert captured["work"] == {"with_scheduler": True}


@pytest.mark.parametrize("age,queues,expected", [(75, ["audio"], True), (121, ["audio"], False), (10, ["other"], False)])
def test_readiness_accepts_valid_idle_worker_but_rejects_stale_or_other_queue(
    app_client, monkeypatch, age, queues, expected,
):
    import redis
    from rq import Worker

    app, client, settings = app_client
    settings.job_mode = "rq"
    fake_redis = SimpleNamespace(ping=lambda: True)
    monkeypatch.setattr(redis.Redis, "from_url", lambda *args, **kwargs: fake_redis)
    heartbeat = datetime.now(timezone.utc) - timedelta(seconds=age)
    fake_worker = SimpleNamespace(last_heartbeat=heartbeat, queue_names=lambda: queues)
    monkeypatch.setattr(Worker, "all", lambda **kwargs: [fake_worker])

    state = check_ready(settings, app.state.engine)
    assert state["checks"]["redis"]["ok"]
    assert state["checks"]["worker"]["ok"] is expected
    assert state["ready"] is expected
