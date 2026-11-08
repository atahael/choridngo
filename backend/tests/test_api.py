import asyncio
import copy
import io
import wave
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.config import Settings
from backend.database import Analysis, Job
from backend.main import create_app
from backend.services.youtube import YouTubeError, parse_youtube_url, resolve_youtube
from backend.workers.jobs import perform_job


def wav_bytes():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        file.writeframes(b"\0\0" * 16000)
    return stream.getvalue()


def analysis_result():
    return {"duration": 1.0, "sample_rate": 16000,
            "classification": {"label": "instrumental", "confidence": 0.9, "method": "test", "message": ""},
            "chords": [{"start": 0, "end": 1, "chord": "Am", "confidence": 0.9}],
            "beats": [0, 0.5], "tempo": {"bpm": 120, "confidence": 0.8},
            "key": {"label": "A minor", "confidence": 0.7},
            "lyrics": {"status": "unavailable", "language": None, "segments": [], "message": "Not transcribed."},
            "waveform": [0.1, 0.2], "warnings": [], "method": "test"}


@pytest.fixture
def app_client(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, app_env="test", database_url=f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}",
                        storage_dir=tmp_path / "uploads", sample_dir=tmp_path / "samples", max_upload_mb=1,
                        rate_limit_per_minute=1000, upload_limit_per_hour=100)
    app = create_app(settings)
    with TestClient(app) as client:
        monkeypatch.setattr(app.state.runner, "submit", lambda job_id: None)
        client.get("/api/session")
        yield app, client, settings


def upload(client, **data):
    return client.post("/api/analysis/upload", data={"rights_confirmed": "true", "title": "Original test", **data},
                       files={"file": ("original.wav", wav_bytes(), "audio/wav")})


def run_fake_job(monkeypatch, job_id, settings):
    import backend.audio.pipeline
    import backend.audio.decode
    monkeypatch.setattr(backend.audio.pipeline, "analyze_audio", lambda *args, **kwargs: analysis_result())
    def fake_playback(source, destination):
        destination.write_bytes(wav_bytes())
        return destination
    monkeypatch.setattr(backend.audio.decode, "prepare_playback", fake_playback)
    perform_job(job_id, settings.model_dump(mode="json"))


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?t=12",
    "https://youtube.com/shorts/dQw4w9WgXcQ", "https://youtube.com/embed/dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ", "youtube.com/watch?v=dQw4w9WgXcQ&list=abc",
])
def test_valid_youtube(url):
    assert parse_youtube_url(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ", "file:///etc/passwd",
    "https://youtube.com@evil.example/watch?v=dQw4w9WgXcQ", "https://127.0.0.1/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/short", "https://youtube.com/watch?v=dQw4w9WgXcQ&v=abcdefghijk",
    "https://youtube.com:99999/watch?v=dQw4w9WgXcQ", "javascript:alert(1)",
])
def test_invalid_youtube(url):
    with pytest.raises(YouTubeError):
        parse_youtube_url(url)


def test_youtube_without_key_never_claims_analysis():
    result = asyncio.run(resolve_youtube("https://youtu.be/dQw4w9WgXcQ", ""))
    assert result["metadata_available"] is False
    assert result["title"] is None
    assert "upload an audio recording" in result["message"]


@pytest.mark.parametrize("status,payload,error_code", [
    (200, {"items": []}, 404),
    (200, {"items": [{"status": {"embeddable": False}}]}, 422),
    (500, {}, 502),
    (403, {"error": {"errors": [{"reason": "accessNotConfigured"}]}}, 502),
])
def test_unavailable_metadata(monkeypatch, status, payload, error_code):
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url, **kwargs):
            assert url == "https://www.googleapis.com/youtube/v3/videos"
            return httpx.Response(status, json=payload)
    monkeypatch.setattr("backend.services.youtube.httpx.AsyncClient", FakeClient)
    with pytest.raises(YouTubeError) as error:
        asyncio.run(resolve_youtube("https://youtu.be/dQw4w9WgXcQ", "server-test-key"))
    assert error.value.status_code == error_code


def test_quota_error_preserves_embedded_workflow(monkeypatch):
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs):
            return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
    monkeypatch.setattr("backend.services.youtube.httpx.AsyncClient", FakeClient)
    result = asyncio.run(resolve_youtube("https://youtu.be/dQw4w9WgXcQ", "server-test-key"))
    assert result["metadata_status"] == "quota_exceeded"
    assert result["video_id"] == "dQw4w9WgXcQ"


def test_network_failure_has_safe_message(monkeypatch):
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs): raise httpx.ConnectError("private diagnostic")
    monkeypatch.setattr("backend.services.youtube.httpx.AsyncClient", FakeClient)
    with pytest.raises(YouTubeError) as error:
        asyncio.run(resolve_youtube("https://youtu.be/dQw4w9WgXcQ", "server-test-key"))
    assert error.value.status_code == 502
    assert "private diagnostic" not in error.value.message


def test_private_session_cookie_and_upload_authorization(app_client):
    app, client, settings = app_client
    response = client.get("/api/session")
    assert response.json()["private"] is True
    client.cookies.clear()
    response = client.get("/api/session")
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]
    response = upload(client, rights_confirmed="false")
    assert response.status_code == 403
    response = upload(client)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert len(list(settings.storage_dir.iterdir())) == 1


def test_upload_invalid_format_magic_and_size(app_client):
    app, client, settings = app_client
    denied = client.post("/api/analysis/upload", data={"rights_confirmed": "true"}, files={"file": ("app.exe", b"MZ", "application/octet-stream")})
    assert denied.status_code == 415
    invalid = client.post("/api/analysis/upload", data={"rights_confirmed": "true"}, files={"file": ("music.wav", b"not audio", "audio/wav")})
    assert invalid.status_code == 422
    oversized = client.post("/api/analysis/upload", data={"rights_confirmed": "true"}, files={"file": ("large.wav", wav_bytes() + b"\0" * 1048576, "audio/wav")})
    assert oversized.status_code == 413
    assert list(settings.storage_dir.iterdir()) == []


def test_job_completion_history_and_private_ownership(app_client, monkeypatch):
    app, client, settings = app_client
    job = upload(client).json()
    run_fake_job(monkeypatch, job["id"], settings)
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "completed"
    result = client.get(f"/api/analysis/{job['analysis_id']}")
    assert result.status_code == 200
    assert result.json()["chords"][0]["chord"] == "Am"
    assert result.json()["created_at"].endswith("+00:00")
    assert client.get("/api/analyses").json()[0]["id"] == job["analysis_id"]
    assert client.get(result.json()["audio_url"]).status_code == 200
    client.cookies.clear()
    assert client.get(f"/api/analysis/{job['analysis_id']}").status_code == 401
    client.get("/api/session")
    assert client.get(f"/api/analysis/{job['analysis_id']}").status_code == 404
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert client.get(f"/api/analysis/{job['analysis_id']}/audio").status_code == 404
    assert client.get("/api/analyses").json() == []


def test_corrections_timing_exports_and_delete(app_client, monkeypatch):
    app, client, settings = app_client
    job = upload(client).json()
    run_fake_job(monkeypatch, job["id"], settings)
    base = f"/api/analysis/{job['analysis_id']}"
    response = client.patch(base + "/timing", json={"transpose": 2, "capo": 3, "offset_ms": -125})
    assert response.json()["settings"] == {"transpose": 2, "capo": 3, "offset_ms": -125}
    assert client.patch(base + "/timing", json={"capo": 13}).status_code == 422
    chords = [{"start": 0, "end": 0.5, "chord": "C", "confidence": 1}, {"start": 0.5, "end": 1, "chord": "G7", "confidence": 1}]
    assert client.patch(base + "/corrections", json={"chords": chords}).status_code == 200
    chords[1]["start"] = 0.4
    assert client.patch(base + "/corrections", json={"chords": chords}).status_code == 422
    assert client.patch(base + "/corrections", json={"chords": [{"start": 0, "end": 2, "chord": "C", "confidence": 1}]}).status_code == 422
    assert client.patch(base + "/corrections", json={"chords": [{"start": 0, "end": 1, "chord": "<script>", "confidence": 1}]}).status_code == 422
    assert client.get(base + "/export?format=csv").text.startswith("start,end,chord,confidence")
    sheet = client.get(base + "/export?format=txt")
    assert sheet.status_code == 200
    assert "| C | D | B" in sheet.text  # +2 semitones sounding, minus capo3 shape.
    exported = client.get(base + "/export?format=json").json()
    assert exported["title"] == "Original test"
    assert exported["display_chords"][0]["sounding_chord"] == "D"
    assert exported["display_chords"][0]["shape_chord"] == "B"
    assert exported["display_chords"][0]["playback_start"] == -0.125
    assert client.get(base + "/export?format=pdf").status_code == 422
    assert client.delete(base).status_code == 204
    assert client.get(base).status_code == 404
    assert not list(settings.storage_dir.iterdir())


def test_background_failure_retry_and_no_demo_fallback(app_client, monkeypatch):
    import backend.audio.pipeline
    app, client, settings = app_client
    job = upload(client).json()
    def fail(*args, **kwargs):
        raise RuntimeError("sensitive path must stay in server logs")
    monkeypatch.setattr(backend.audio.pipeline, "analyze_audio", fail)
    perform_job(job["id"], settings.model_dump(mode="json"))
    state = client.get(f"/api/jobs/{job['id']}").json()
    assert state["status"] == "failed" and state["retryable"] is True
    assert "sensitive" not in state["error"]
    assert client.get(f"/api/analysis/{job['analysis_id']}").status_code == 409
    retried = client.post(f"/api/jobs/{job['id']}/retry")
    assert retried.status_code == 202
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code == 409
    run_fake_job(monkeypatch, job["id"], settings)
    final = client.get(f"/api/jobs/{job['id']}").json()
    assert final["status"] == "completed" and final["attempts"] == 2


def test_invalid_audio_failure_not_retryable(app_client, monkeypatch):
    import backend.audio.pipeline
    app, client, settings = app_client
    job = upload(client).json()
    def fail(*args, **kwargs): raise ValueError("This is not a song. Please provide a music track.")
    monkeypatch.setattr(backend.audio.pipeline, "analyze_audio", fail)
    perform_job(job["id"], settings.model_dump(mode="json"))
    failed = client.get(f"/api/jobs/{job['id']}").json()
    assert failed["retryable"] is False
    assert failed["error"] == "This is not a song. Please provide a music track."


def test_origin_protection(app_client):
    app, client, settings = app_client
    assert client.post("/api/youtube/resolve", json={"url": "https://youtu.be/dQw4w9WgXcQ"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/youtube/resolve", json={"url": "https://youtu.be/dQw4w9WgXcQ"}, headers={"Origin": "http://localhost:3000"}).status_code == 200


def test_lyrics_import_and_word_bounds(app_client, monkeypatch):
    app, client, settings = app_client
    job = upload(client).json()
    run_fake_job(monkeypatch, job["id"], settings)
    base = f"/api/analysis/{job['analysis_id']}"
    imported = client.post(base + "/lyrics", data={"rights_confirmed": "true"}, files={"file": ("original.lrc", b"[00:00.00]Original words", "text/plain")})
    assert imported.status_code == 200
    assert imported.json()["lyrics"]["segments"][0]["text"] == "Original words"
    invalid = [{"start": 0, "end": 1, "text": "Words", "words": [{"start": 0, "end": 1.5, "word": "Words"}]}]
    assert client.patch(base + "/corrections", json={"lyrics": invalid}).status_code == 422


def test_retention_deletes_expired_completed_uploads(app_client, monkeypatch):
    from backend.services.retention import cleanup
    app, client, settings = app_client
    job = upload(client).json()
    run_fake_job(monkeypatch, job["id"], settings)
    with app.state.sessions() as db:
        record = db.get(Analysis, job["analysis_id"])
        record.created_at = datetime.now(timezone.utc) - timedelta(days=31)
        db.commit()
    assert cleanup(settings) == {"deleted": 1, "failed": 0}
    assert not list(settings.storage_dir.iterdir())
    assert client.get(f"/api/analysis/{job['analysis_id']}").status_code == 404


def test_interrupted_local_job_is_recoverable(app_client):
    app, client, settings = app_client
    job = upload(client).json()
    with app.state.sessions() as db:
        entry = db.get(Job, job["id"])
        entry.status, entry.attempts = "processing", 1
        db.commit()
    app.state.runner.recover(app.state.sessions)
    state = client.get(f"/api/jobs/{job['id']}").json()
    assert state["status"] == "failed"
    assert state["retryable"] is True
    assert "local analysis process stopped" in state["error"]


def test_export_chord_arithmetic_capo_and_quality():
    from backend.services.music import display_chords, transpose_chord
    assert [transpose_chord(chord, 2) for chord in ["C", "G", "Am", "F"]] == ["D", "A", "Bm", "G"]
    assert transpose_chord("Bbmaj7", 2) == "Cmaj7"
    assert transpose_chord("F#m7", -12) == "F#m7"
    assert transpose_chord("N", 7) == "N"
    assert transpose_chord("B#", 0) == "C"
    assert transpose_chord("Cb7", 0) == "B7"
    event = display_chords([{"start": 1, "end": 2, "chord": "D", "confidence": 1}], {"transpose": 0, "capo": 2, "offset_ms": 250})[0]
    assert event["sounding_chord"] == "D" and event["shape_chord"] == "C"
    assert event["playback_start"] == 1.25


def test_delayed_rq_callback_does_not_fail_newer_attempt(app_client, monkeypatch):
    from types import SimpleNamespace
    from backend.workers.jobs import rq_failure
    app, client, settings = app_client
    job = upload(client).json()
    with app.state.sessions() as db:
        entry = db.get(Job, job["id"])
        entry.status, entry.attempts = "processing", 2
        db.commit()
    monkeypatch.setattr("backend.workers.jobs.Settings", lambda: settings)
    rq_failure(SimpleNamespace(args=[job["id"]], meta={"expected_attempt": 1, "claimed_attempt": 1}), None, RuntimeError, None, None)
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "processing"
    rq_failure(SimpleNamespace(args=[job["id"]], meta={"expected_attempt": 2, "claimed_attempt": 2}), None, RuntimeError, None, None)
    failed = client.get(f"/api/jobs/{job['id']}").json()
    assert failed["status"] == "failed" and failed["retryable"] is True


@pytest.mark.parametrize("origin", ["*", "https://*.example.org", "https://example.org/path", "https://user@example.org", "https://example.org\nInjected"])
def test_config_rejects_non_exact_origins(origin):
    with pytest.raises(ValueError):
        Settings(_env_file=None, allowed_origins=origin)


def test_production_rejects_insecure_configuration(tmp_path):
    with pytest.raises(RuntimeError, match="Production requires"):
        Settings(_env_file=None, app_env="production", storage_dir=tmp_path).ensure_directories()
    with pytest.raises(RuntimeError, match="must use HTTPS"):
        Settings(_env_file=None, app_env="production", cookie_secure=True, job_mode="rq", storage_dir=tmp_path).ensure_directories()


def test_secure_cookie_uses_host_prefix():
    assert Settings(_env_file=None, cookie_secure=True).cookie_name == "__Host-choridngo_session"
    with pytest.raises(ValueError, match="Host-prefix"):
        Settings(_env_file=None, cookie_name="__Host-session", cookie_secure=False)


def test_s3_objects_receive_private_cache_and_audio_type(tmp_path, monkeypatch):
    from backend.services.storage import archive_audio
    captured = {}
    class FakeS3:
        def upload_file(self, path, bucket, key, **kwargs):
            captured.update(path=path, bucket=bucket, key=key, **kwargs)
    monkeypatch.setattr("backend.services.storage.client", lambda settings: FakeS3())
    source = tmp_path / "private.playback.wav"
    source.write_bytes(wav_bytes())
    settings = Settings(_env_file=None, s3_bucket="private-test")
    assert archive_audio(settings, source, "audio/uuid.playback.wav") == "audio/uuid.playback.wav"
    assert captured["ExtraArgs"]["CacheControl"] == "private, no-store"
    assert captured["ExtraArgs"]["ContentType"].startswith("audio/")


def test_rq_startup_recovers_sql_committed_queued_jobs(app_client, monkeypatch):
    from backend.workers.jobs import JobRunner
    app, client, settings = app_client
    queued = upload(client).json()
    active = upload(client).json()
    with app.state.sessions() as db:
        entry = db.get(Job, active["id"])
        entry.status, entry.attempts = "processing", 1
        db.commit()
    production_runner = JobRunner(settings.model_copy(update={"job_mode": "rq"}))
    dispatched = []
    monkeypatch.setattr(production_runner, "submit", dispatched.append)
    production_runner.recover(app.state.sessions)
    assert dispatched == [queued["id"]]
    assert client.get(f"/api/jobs/{active['id']}").json()["status"] == "processing"


def test_startup_queue_failure_is_persisted_for_retry(app_client, monkeypatch):
    from backend.workers.jobs import JobRunner
    app, client, settings = app_client
    queued = [upload(client).json() for _ in range(2)]
    production_runner = JobRunner(settings.model_copy(update={"job_mode": "rq"}))
    calls = []
    def unavailable(job_id):
        calls.append(job_id)
        raise ConnectionError("private queue address")
    monkeypatch.setattr(production_runner, "submit", unavailable)
    production_runner.recover(app.state.sessions)
    assert len(calls) == 1  # Do not repeat a connection timeout for every queued row.
    for job in queued:
        state = client.get(f"/api/jobs/{job['id']}").json()
        assert state["status"] == "failed" and state["retryable"] is True
        assert "private queue address" not in state["error"]


def test_unclaimed_duplicate_dispatch_cannot_fail_active_worker(app_client, monkeypatch):
    from types import SimpleNamespace
    from backend.workers.jobs import rq_failure
    app, client, settings = app_client
    job = upload(client).json()
    with app.state.sessions() as db:
        entry = db.get(Job, job["id"])
        entry.status, entry.attempts = "processing", 1
        db.commit()
    monkeypatch.setattr("backend.workers.jobs.Settings", lambda: settings)
    rq_failure(SimpleNamespace(args=[job["id"]], meta={"expected_attempt": 1}), None, RuntimeError, None, None)
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "processing"


def test_timed_out_rq_job_is_repaired_if_callback_could_not_persist(app_client):
    app, client, settings = app_client
    job = upload(client).json()
    settings.job_mode = "rq"  # Keep the test's mocked local dispatcher and limiter.
    with app.state.sessions() as db:
        entry = db.get(Job, job["id"])
        entry.status, entry.attempts = "processing", 1
        entry.updated_at = datetime.now(timezone.utc) - timedelta(minutes=66)
        db.commit()
    state = client.get(f"/api/jobs/{job['id']}").json()
    assert state["status"] == "failed" and state["retryable"] is True
