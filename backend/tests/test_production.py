"""Production boundary regressions: scoped transfers, admission and readiness."""
from datetime import datetime,timedelta,timezone
from urllib.parse import urlparse,parse_qs
from fastapi.testclient import TestClient
from sqlalchemy import select
from backend.database import Analysis,Job,TransferTicket
from backend.services.security import session_hash
from backend.tests.test_api import app_client,wav_bytes,run_fake_job,upload

def prepare(client,**overrides):
    return client.post('/api/analysis/prepare-upload',json={'filename':'original.wav','size':len(wav_bytes()),'title':'Authorized original','rights_confirmed':True,**overrides})

def test_ticket_upload_without_cookie_is_private_and_single_use(app_client,monkeypatch):
    app,client,settings=app_client
    grant=prepare(client).json()
    with TestClient(app) as stranger:
        response=stranger.post(grant['upload_url'],headers={'Authorization':'Bearer '+grant['token']},files={'file':('ignored.mp3',wav_bytes(),'audio/wav')})
        assert response.status_code==202,response.text
        job=response.json()
        assert stranger.get('/api/jobs/'+job['id']).status_code==401
        assert stranger.post(grant['upload_url'],headers={'Authorization':'Bearer '+grant['token']},files={'file':('original.wav',wav_bytes(),'audio/wav')}).status_code==401
    assert client.get('/api/jobs/'+job['id']).status_code==200
    run_fake_job(monkeypatch,job['id'],settings)
    data=client.get('/api/analysis/'+job['analysis_id']).json()
    assert data['title']=='Authorized original'

def test_ticket_requires_rights_and_exact_size(app_client):
    app,client,settings=app_client
    assert prepare(client,rights_confirmed=False).status_code==403
    grant=prepare(client,size=len(wav_bytes())-1).json()
    response=client.post(grant['upload_url'],headers={'Authorization':'Bearer '+grant['token']},files={'file':('original.wav',wav_bytes(),'audio/wav')})
    assert response.status_code==413

def test_expired_and_wrong_scope_tickets_are_rejected_before_body(app_client):
    app,client,settings=app_client
    grant=prepare(client).json()
    with app.state.sessions() as db:
        ticket=db.get(TransferTicket,session_hash(grant['token']))
        ticket.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);db.commit()
    response=client.post(grant['upload_url'],headers={'Authorization':'Bearer '+grant['token'],'Origin':settings.origins[0]},content=b'not multipart')
    assert response.status_code==401
    assert response.headers['access-control-allow-origin']==settings.origins[0]

def test_pending_uploads_reserve_owner_capacity(app_client):
    app,client,settings=app_client
    settings.max_active_jobs_per_owner=1
    assert prepare(client).status_code==200
    assert prepare(client).status_code==429

def test_global_queue_and_storage_budgets(app_client):
    app,client,settings=app_client
    settings.owner_storage_mb=100
    assert prepare(client).status_code==413
    settings.owner_storage_mb=1024;settings.max_queued_jobs=1
    assert prepare(client).status_code==200
    assert prepare(client).status_code==503

def test_readiness_and_request_ids(app_client):
    app,client,settings=app_client
    response=client.get('/api/ready')
    assert response.status_code==200,response.text
    assert response.json()['checks']['database']['ok']
    assert len(response.headers['x-request-id'])==32

def test_direct_upload_cors_preflight(app_client):
    app,client,settings=app_client
    response=client.options('/api/analysis/upload-direct',headers={'Origin':settings.origins[0],'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'})
    assert response.status_code==200
    assert 'authorization' in response.headers['access-control-allow-headers'].lower()

def test_private_playback_redirect_bypasses_gateway_with_range_support(app_client,monkeypatch):
    app,client,settings=app_client
    job=upload(client).json();run_fake_job(monkeypatch,job['id'],settings)
    settings.public_api_url='https://backend.example'
    response=client.get('/api/analysis/'+job['analysis_id']+'/audio',follow_redirects=False)
    assert response.status_code==307
    target=urlparse(response.headers['location'])
    with TestClient(app) as stranger:
        media=stranger.get(target.path+'?'+target.query,headers={'Range':'bytes=0-31'})
        assert media.status_code==206
        assert len(media.content)==32
        invalid=stranger.get('/api/media/another-recording?'+target.query)
        assert invalid.status_code==401
    secret=parse_qs(target.query)['ticket'][0]
    with app.state.sessions() as db:
        ticket=db.get(TransferTicket,session_hash(secret));ticket.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);db.commit()
    assert client.get(target.path+'?'+target.query).status_code==401

def test_failed_job_releases_playback_reservation(app_client,monkeypatch):
    app,client,settings=app_client
    import backend.audio.pipeline
    from backend.workers.jobs import perform_job
    job=upload(client).json()
    def fail(*args,**kwargs):raise RuntimeError('private detail')
    monkeypatch.setattr(backend.audio.pipeline,'analyze_audio',fail)
    perform_job(job['id'],settings.model_dump(mode='json'))
    with app.state.sessions() as db:
        record=db.get(Analysis,job['analysis_id'])
        assert record.reserved_bytes==0
        assert record.storage_bytes==len(wav_bytes())

def test_cancelling_a_pending_ticket_releases_the_slot(app_client):
    app,client,settings=app_client
    settings.max_active_jobs_per_owner=1
    ticket=prepare(client).json()
    assert prepare(client).status_code==429
    assert client.post('/api/analysis/cancel-upload',json={'token':ticket['token']}).status_code==204
    assert prepare(client).status_code==200

def test_chunked_upload_is_bounded_before_disk_exhaustion(app_client):
    app,client,settings=app_client
    ticket=prepare(client).json()
    boundary='bounded-upload-test'
    def chunks():
        yield f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="original.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
        for _ in range(12):yield b'x'*(256*1024)
        yield f'\r\n--{boundary}--\r\n'.encode()
    response=client.post(ticket['upload_url'],headers={'Authorization':'Bearer '+ticket['token'],'Content-Type':f'multipart/form-data; boundary={boundary}'},content=chunks())
    assert response.status_code==413,response.text

def test_combined_runtime_repairs_jobs_after_host_restart(app_client):
    from backend.runtime import repair_interrupted_jobs
    app,client,settings=app_client
    job=upload(client).json()
    with app.state.sessions() as db:
        entry=db.get(Job,job['id']);entry.status='processing';entry.attempts=1;db.commit()
    repair_interrupted_jobs(settings)
    response=client.get('/api/jobs/'+job['id']).json()
    assert response['status']=='failed' and response['retryable']
    with app.state.sessions() as db:assert db.get(Analysis,job['analysis_id']).reserved_bytes==0

def test_hosted_postgresql_url_is_normalized():
    from backend.config import Settings
    settings=Settings(_env_file=None,database_url='postgresql://u:p@host/db')
    assert settings.database_url=='postgresql+psycopg://u:p@host/db'
