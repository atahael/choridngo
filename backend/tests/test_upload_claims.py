"""One-use direct uploads claim before receiving bytes and retain capacity."""
import asyncio
from types import SimpleNamespace

import httpx
from sqlalchemy import func, select

from backend.database import Analysis, Job, TransferTicket
from backend.services.security import session_hash
from backend.services.admission import playback_reservation
from backend.tests.test_api import app_client, wav_bytes, upload


def prepare(client):
    response = client.post("/api/analysis/prepare-upload", json={
        "filename": "original.wav", "size": len(wav_bytes()),
        "title": "Streamed original", "rights_confirmed": True,
    })
    assert response.status_code == 200, response.text
    return response.json()


def multipart_body():
    boundary = "scoped-stream-test"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="original.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n"
    ).encode() + wav_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return boundary, body


def test_inflight_claim_blocks_replay_before_body_and_keeps_owner_slot(app_client):
    app, client, settings = app_client
    settings.max_active_jobs_per_owner = 1
    grant = prepare(client)
    grant_id = session_hash(grant["token"])
    boundary, body = multipart_body()

    async def exercise():
        entered_body, release_body = asyncio.Event(), asyncio.Event()
        replay_body_reads = []

        async def slow_body():
            entered_body.set()
            await release_body.wait()
            yield body

        async def forbidden_replay_body():
            replay_body_reads.append(True)
            yield body

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver",
            cookies=dict(client.cookies),
        ) as browser:
            headers = {
                "Authorization": "Bearer " + grant["token"],
                "Content-Type": "multipart/form-data; boundary=" + boundary,
            }
            first = asyncio.create_task(browser.post("/api/analysis/upload-direct", headers=headers, content=slow_body()))
            try:
                await asyncio.wait_for(entered_body.wait(), timeout=5)
                with app.state.sessions() as db:
                    ticket = db.get(TransferTicket, grant_id)
                    assert ticket.consumed and ticket.resource_id is None
                    assert db.scalar(select(func.count()).select_from(Analysis)) == 0
                replay = await browser.post("/api/analysis/upload-direct", headers=headers, content=forbidden_replay_body())
                assert replay.status_code == 401, replay.text
                assert replay_body_reads == []
                another = await browser.post("/api/analysis/prepare-upload", json={
                    "filename": "another.wav", "size": len(wav_bytes()), "rights_confirmed": True,
                })
                assert another.status_code == 429, another.text
            finally:
                release_body.set()
                finished = await asyncio.wait_for(first, timeout=5)
            assert finished.status_code == 202, finished.text
            analysis_id = finished.json()["analysis_id"]
            with app.state.sessions() as db:
                ticket = db.get(TransferTicket, grant_id)
                assert ticket.consumed and ticket.resource_id == analysis_id
                assert db.scalar(select(func.count()).select_from(Job)) == 1

    asyncio.run(exercise())


def test_malformed_body_releases_claim_but_cannot_replay(app_client):
    app, client, settings = app_client
    settings.max_active_jobs_per_owner = 1
    grant = prepare(client)
    failed = client.post(grant["upload_url"], headers={
        "Authorization": "Bearer " + grant["token"],
        "Content-Type": "multipart/form-data; boundary=missing",
    }, content=b"malformed multipart")
    assert failed.status_code in {400, 422}, failed.text
    with app.state.sessions() as db:
        assert db.get(TransferTicket, session_hash(grant["token"])) is None
        assert db.scalar(select(func.count()).select_from(Analysis)) == 0

    async def exercise_replay():
        reads = []

        async def body():
            reads.append(True)
            yield b"this request must not be read"

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as browser:
            response = await browser.post(grant["upload_url"], headers={
                "Authorization": "Bearer " + grant["token"],
                "Content-Type": "multipart/form-data; boundary=unused",
            }, content=body())
        assert response.status_code == 401
        assert reads == []

    asyncio.run(exercise_replay())
    assert prepare(client)["token"] != grant["token"]


def test_small_ticket_bounds_stream_to_authorized_size_plus_overhead(app_client):
    app, client, settings = app_client
    settings.max_upload_mb = 100
    grant = prepare(client)
    boundary, _ = multipart_body()

    async def exercise():
        reads = []

        async def excessive_body():
            yield (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="original.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n"
            ).encode()
            for index in range(16):
                reads.append(index)
                yield b"x" * (256 * 1024)
            yield f"\r\n--{boundary}--\r\n".encode()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as browser:
            response = await browser.post(grant["upload_url"], headers={
                "Authorization": "Bearer " + grant["token"],
                "Content-Type": "multipart/form-data; boundary=" + boundary,
            }, content=excessive_body())
        assert response.status_code == 413, response.text
        assert len(reads) <= 5  # ~32 KB granted bytes + 1 MiB multipart allowance.
        with app.state.sessions() as db:
            assert db.get(TransferTicket, session_hash(grant["token"])) is None

    asyncio.run(exercise())


def test_disk_admission_counts_other_owners_pending_and_queued_promises(app_client, monkeypatch):
    app, client, settings = app_client
    queued = upload(client).json()
    pending = prepare(client)
    with app.state.sessions() as db:
        promised_playback = db.get(Analysis, queued["analysis_id"]).reserved_bytes
        pending_ticket = db.get(TransferTicket, session_hash(pending["token"]))
        promised_upload = pending_ticket.payload["size"] + playback_reservation(settings)
        assert promised_playback > 0 and promised_upload > 0

    # A fresh workspace has no active jobs or storage use of its own.
    client.cookies.clear()
    client.get("/api/session")
    payload = {"filename": "second-owner.wav", "size": len(wav_bytes()), "rights_confirmed": True}
    proposed = settings.min_storage_free_mb * 1024 * 1024 + payload["size"] + playback_reservation(settings)
    free = proposed + promised_playback + promised_upload // 2
    monkeypatch.setattr("backend.services.admission.shutil.disk_usage", lambda path: SimpleNamespace(free=free))
    denied = client.post("/api/analysis/prepare-upload", json=payload)
    assert denied.status_code == 503, denied.text
    assert "storage" in denied.json()["detail"].lower()

    # Once all promises fit, the same new workspace can obtain its ticket.
    free = proposed + promised_playback + promised_upload + 1
    admitted = client.post("/api/analysis/prepare-upload", json=payload)
    assert admitted.status_code == 200, admitted.text
