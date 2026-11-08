"""A separately hosted frontend can use scoped uploads, never cross-site cookies."""
from fastapi.testclient import TestClient

from backend.database import TransferTicket
from backend.services.security import session_hash
from backend.tests.test_api import app_client, wav_bytes


FRONTEND_ORIGIN = "https://choridngo.example"


def ticket(client):
    response = client.post("/api/analysis/prepare-upload", json={
        "filename": "original.wav", "size": len(wav_bytes()),
        "title": "Cross-site original", "rights_confirmed": True,
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_cross_site_upload_with_exact_origin_and_ticket_needs_no_cookie(app_client):
    app, owner, settings = app_client
    settings.allowed_origins = FRONTEND_ORIGIN
    grant = ticket(owner)
    with TestClient(app) as browser:
        response = browser.post("/api/analysis/upload-direct", headers={
            "Origin": FRONTEND_ORIGIN, "Sec-Fetch-Site": "cross-site",
            "Authorization": "Bearer " + grant["token"],
        }, files={"file": ("original.wav", wav_bytes(), "audio/wav")})
        assert response.status_code == 202, response.text
        assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
        assert "set-cookie" not in response.headers
        job_id = response.json()["id"]
        assert browser.get("/api/jobs/" + job_id).status_code == 401
        assert owner.get("/api/jobs/" + job_id).status_code == 200


def test_cross_site_invalid_ticket_is_rejected_before_multipart_parsing(app_client):
    app, client, settings = app_client
    settings.allowed_origins = FRONTEND_ORIGIN
    response = client.post("/api/analysis/upload-direct", headers={
        "Origin": FRONTEND_ORIGIN, "Sec-Fetch-Site": "cross-site",
        "Authorization": "Bearer " + "0" * 64,
        "Content-Type": "multipart/form-data; boundary=missing",
    }, content=b"not a valid multipart body")
    assert response.status_code == 401, response.text
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN


def test_cross_site_wrong_origin_cannot_consume_an_upload_ticket(app_client):
    app, client, settings = app_client
    settings.allowed_origins = FRONTEND_ORIGIN
    grant = ticket(client)
    response = client.post("/api/analysis/upload-direct", headers={
        "Origin": "https://untrusted.example", "Sec-Fetch-Site": "cross-site",
        "Authorization": "Bearer " + grant["token"],
    }, content=b"not a valid multipart body")
    assert response.status_code == 403
    with app.state.sessions() as db:
        assert not db.get(TransferTicket, session_hash(grant["token"])).consumed


def test_cross_site_ticket_upload_requires_an_origin(app_client):
    app, client, settings = app_client
    settings.allowed_origins = FRONTEND_ORIGIN
    grant = ticket(client)
    response = client.post("/api/analysis/upload-direct", headers={
        "Sec-Fetch-Site": "cross-site", "Authorization": "Bearer " + grant["token"],
    }, content=b"not a valid multipart body")
    assert response.status_code == 403


def test_cross_site_cookie_authenticated_writes_remain_blocked(app_client):
    app, client, settings = app_client
    settings.allowed_origins = FRONTEND_ORIGIN
    response = client.post("/api/analysis/prepare-upload", headers={
        "Origin": FRONTEND_ORIGIN, "Sec-Fetch-Site": "cross-site",
    }, json={"filename": "original.wav", "size": len(wav_bytes()), "rights_confirmed": True})
    assert response.status_code == 403
