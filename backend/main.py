"""HTTP API. No media is downloaded from YouTube or arbitrary external hosts."""
import csv
import io
import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import delete, select, update

from backend.api.schemas import CorrectionPatch, ResolveRequest, TimingPatch, UploadPrepare, TransferCancel, validate_segments
from backend.config import Settings
from backend.database import Analysis, Base, Job, OwnerSession, TransferTicket, make_database
from backend.services.admission import admit, playback_reservation, lock_admission
from backend.services.security import RateLimiter, check_write_origin, ensure_owner_session, owner, session_hash
from backend.services.storage import audio_url, delete_audio
from backend.services.music import display_chords
from backend.services.youtube import VIDEO_ID, YouTubeError, resolve_youtube
from backend.workers.jobs import JobRunner, public_job

SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
logger = logging.getLogger(__name__)


def db_session(request: Request):
    with request.app.state.sessions() as session:
        yield session


def timestamp(value) -> str:
    # SQLite drops tzinfo while PostgreSQL preserves it; expose the same UTC API.
    return (value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def analysis_response(record: Analysis) -> dict:
    if record.result is None:
        raise HTTPException(409, "This analysis has not completed yet.")
    warnings = list(record.result.get("warnings", []))
    if record.youtube_video_id:
        warnings.append("The uploaded recording has not been acoustically matched to the YouTube video. Confirm the version and adjust the synchronization offset.")
    return {**record.result, "warnings": warnings, "id": record.id, "title": record.title, "source": record.source,
            "created_at": timestamp(record.created_at), "audio_url": f"/api/analysis/{record.id}/audio",
            "youtube_video_id": record.youtube_video_id, "settings": record.settings}


def get_analysis(analysis_id: str, request: Request, db) -> Analysis:
    identity = owner(request, db)
    record = db.scalar(select(Analysis).where(Analysis.id == analysis_id, Analysis.owner_id == identity.id))
    if record is None:
        raise HTTPException(404, "Analysis not found in this private browser session.")
    return record


def get_job(job_id: str, request: Request, db) -> Job:
    identity = owner(request, db)
    job = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == identity.id))
    if job is None:
        raise HTTPException(404, "Job not found in this private browser session.")
    if request.app.state.settings.job_mode == "rq" and job.status == "processing":
        # RQ enforces a 3600-second job timeout. This owner-scoped fallback repairs
        # a callback that could not persist during an accompanying service outage.
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=3900)
        updated = job.updated_at if job.updated_at.tzinfo else job.updated_at.replace(tzinfo=timezone.utc)
        if updated < cutoff:
            repaired = db.execute(update(Job).where(Job.id == job.id, Job.status == "processing", Job.updated_at < cutoff).values(
                status="failed", stage="Worker interrupted", retryable=job.attempts < 3,
                error="The analysis worker exceeded its processing window. Retry when the service is available.",
                updated_at=datetime.now(timezone.utc)).execution_options(synchronize_session=False))
            if repaired.rowcount == 1:
                record=db.get(Analysis,job.analysis_id)
                if record:
                    record.reserved_bytes=0
            db.commit()
            db.refresh(job)
    return job


def check_magic(extension: str, header: bytes) -> None:
    valid = {
        ".wav": header.startswith(b"RIFF") and header[8:12] == b"WAVE",
        ".flac": header.startswith(b"fLaC"),
        ".mp3": header.startswith(b"ID3") or (len(header) > 1 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0),
        ".m4a": len(header) > 12 and header[4:8] == b"ftyp",
        ".ogg": header.startswith(b"OggS"),
    }.get(extension, False)
    if not valid:
        raise HTTPException(422, "The file content does not match its supported audio format.")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_directories()
    engine, sessions = make_database(settings.database_url)
    runner = JobRunner(settings)

    @asynccontextmanager
    async def lifespan(app):
        if settings.app_env != "production":
            # Upgrade the original unversioned development database additively.
            from sqlalchemy import inspect,text
            if inspect(engine).has_table("analyses"):
                columns={column["name"] for column in inspect(engine).get_columns("analyses")}
                with engine.begin() as connection:
                    for column in ("storage_bytes","reserved_bytes"):
                        if column not in columns:
                            connection.execute(text(f"ALTER TABLE analyses ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0"))
            Base.metadata.create_all(engine)
        runner.recover(sessions)
        yield
        runner.shutdown()
        engine.dispose()

    app = FastAPI(title="Choridngo API", version="1.0.0", lifespan=lifespan)
    app.state.settings, app.state.engine, app.state.sessions, app.state.runner = settings, engine, sessions, runner
    app.state.limiter = RateLimiter(settings.redis_url if settings.job_mode == "rq" else None)
    app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True,
                       allow_methods=["GET", "HEAD", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type","Authorization","Range"], expose_headers=["X-Request-ID","Content-Range","Accept-Ranges"])

    @app.middleware("http")
    async def safeguards(request: Request, call_next):
        request_id=uuid4().hex
        started=time.monotonic()
        try:
            if request.method in {"POST", "PATCH", "DELETE"}:
                check_write_origin(request, allow_cross_site_bearer=request.url.path == "/api/analysis/upload-direct")
                if request.method=="POST" and request.url.path.endswith(("/upload","/upload-direct","/lyrics")):
                    with sessions() as authentication_db:
                        if request.url.path.endswith("/upload-direct"):
                            authorization=request.headers.get("authorization","")
                            secret=authorization[7:] if authorization.startswith("Bearer ") else ""
                            lock_admission(authentication_db)
                            grant=authentication_db.get(TransferTicket,session_hash(secret)) if len(secret)==64 else None
                            now=datetime.now(timezone.utc)
                            if not grant or grant.purpose!="upload" or grant.consumed or grant.resource_id is not None or grant.expires_at.replace(tzinfo=timezone.utc)<=now:
                                raise HTTPException(401,"A valid, unused upload ticket is required.")
                            identity=authentication_db.get(OwnerSession,grant.owner_id)
                            if identity is None or identity.expires_at.replace(tzinfo=timezone.utc)<=now:
                                raise HTTPException(401,"The workspace for this upload has expired.")
                            claimed=authentication_db.execute(update(TransferTicket).where(
                                TransferTicket.id==grant.id,TransferTicket.purpose=="upload",
                                TransferTicket.consumed.is_(False),TransferTicket.resource_id.is_(None),
                                TransferTicket.expires_at>now,
                            ).values(consumed=True).execution_options(synchronize_session=False))
                            if claimed.rowcount!=1:
                                raise HTTPException(401,"A valid, unused upload ticket is required.")
                            # Bind the one-use claim before FastAPI can parse or spool multipart.
                            # The row continues reserving capacity until a persisted analysis
                            # replaces that reservation or this request's finally block releases it.
                            authentication_db.commit()
                            request.state.upload_ticket_id=grant.id
                            request.state.upload_body_limit=int(grant.payload["size"])+1024*1024
                        else:
                            owner(request,authentication_db)
                length = request.headers.get("content-length")
                if request.method in {"POST", "PATCH"}:
                    try:
                        length_int = int(length) if length is not None else 0
                    except ValueError:
                        raise HTTPException(400, "Invalid Content-Length header.") from None
                    if length_int < 0:
                        raise HTTPException(400, "Invalid Content-Length header.")
                    is_upload=request.url.path.endswith(("/upload","/upload-direct"))
                    limit = (settings.max_upload_mb * 1024 * 1024 + 1024 * 1024) if is_upload else 3 * 1024 * 1024
                    limit=min(limit,getattr(request.state,"upload_body_limit",limit))
                    if length_int > limit:
                        raise HTTPException(413, "Request exceeds the upload size limit.")
                    received=0
                    original_receive=request._receive
                    async def bounded_receive():
                        nonlocal received
                        message=await original_receive()
                        received+=len(message.get("body",b""))
                        if received>limit:
                            request.state.body_too_large=True
                            raise HTTPException(413,"Request exceeds the upload size limit.")
                        return message
                    request._receive=bounded_receive
            peer = request.client.host if request.client else "unknown"
            # Never trust forwarded-IP headers supplied by callers.
            key = session_hash(peer)
            token = request.cookies.get(settings.cookie_name, "")
            if request.method=="OPTIONS":
                return await call_next(request)
            if len(token) == 64:
                # Session keys keep proxy peers from sharing one low request budget.
                app.state.limiter.check(f"request:{session_hash(token)}", settings.rate_limit_per_minute, 60)
                app.state.limiter.check(f"peer:{key}", settings.rate_limit_per_minute * 100, 60)
            else:
                app.state.limiter.check(f"request:{key}", settings.rate_limit_per_minute, 60)
            response = await call_next(request)
            if getattr(request.state,"body_too_large",False):
                response=JSONResponse({"detail":"Request exceeds the upload size limit."},status_code=413)
        except HTTPException as error:
            response = JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)
        except Exception:
            logger.exception("Unhandled API failure request_id=%s",request_id)
            response=JSONResponse({"detail":"The service could not complete this request. Please retry.","request_id":request_id},status_code=500)
        finally:
            claimed_ticket=getattr(request.state,"upload_ticket_id",None)
            if claimed_ticket:
                try:
                    with sessions() as cleanup_db:
                        cleanup_db.execute(delete(TransferTicket).where(
                            TransferTicket.id==claimed_ticket,TransferTicket.purpose=="upload",
                            TransferTicket.consumed.is_(True),TransferTicket.resource_id.is_(None),
                        ))
                        cleanup_db.commit()
                except Exception:
                    logger.exception("Unable to release incomplete upload claim request_id=%s",request_id)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Request-ID"]=request_id
        if request.headers.get("origin") in settings.origins:
            response.headers["Access-Control-Allow-Origin"]=request.headers["origin"]
            response.headers["Access-Control-Allow-Credentials"]="true"
            response.headers["Access-Control-Expose-Headers"]="X-Request-ID,Content-Range,Accept-Ranges"
            response.headers["Vary"]="Origin"
        logger.info("api_request method=%s status=%s duration_ms=%d request_id=%s",request.method,response.status_code,int((time.monotonic()-started)*1000),request_id)
        return response

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "1.0.0", "job_mode": settings.job_mode,
                "transcription_configured": bool(settings.whisper_model), "youtube_metadata_configured": bool(settings.youtube_api_key)}

    @app.get("/api/ready")
    def ready():
        from backend.services.readiness import check_ready
        state=check_ready(settings,engine)
        return JSONResponse(state,status_code=200 if state["ready"] else 503)

    @app.get("/api/session")
    def session(request: Request, response: Response, db=Depends(db_session)):
        ensure_owner_session(request, response, db)
        return {"private": True, "session_days": settings.session_days, "retention_days": settings.retention_days,
                "max_upload_mb": settings.max_upload_mb, "max_duration_seconds": settings.max_duration_seconds,
                "transcription_configured": bool(settings.whisper_model),"direct_upload":bool(settings.public_api_url)}

    @app.post("/api/youtube/resolve")
    async def youtube(body: ResolveRequest):
        try:
            return await resolve_youtube(body.url, settings.youtube_api_key)
        except YouTubeError as error:
            raise HTTPException(error.status_code, error.message) from None

    @app.get("/api/demo")
    def demo():
        path = settings.sample_dir / "demo.json"
        if not path.is_file():
            raise HTTPException(503, "Demo assets have not been generated. Run python sample-data/generate_demo.py.")
        result = json.loads(path.read_text(encoding="utf-8"))
        return {**result, "id": "demo", "source": "demo", "audio_url": "/api/demo/audio",
                "settings": {"transpose": 0, "capo": 0, "offset_ms": 0}, "youtube_video_id": None}

    @app.get("/api/demo/audio")
    def demo_audio():
        path = settings.sample_dir / "demo.wav"
        if not path.is_file():
            raise HTTPException(404, "Demo audio is not available.")
        return FileResponse(path, media_type="audio/wav", filename="Choridngo-Afterglow.wav")

    async def upload_core(request,file,rights_confirmed,title,youtube_video_id,transcribe,language,db,identity,expected_size=None):
        app.state.limiter.check(f"upload:{identity.id}", settings.upload_limit_per_hour, 3600)
        peer = request.client.host if request.client else "unknown"
        app.state.limiter.check(f"upload-peer:{session_hash(peer)}", settings.upload_limit_per_hour * 20, 3600)
        if not rights_confirmed:
            raise HTTPException(403, "Confirm that you own this recording or have permission to process it.")
        if youtube_video_id and not VIDEO_ID.fullmatch(youtube_video_id):
            raise HTTPException(422, "Invalid associated YouTube video ID.")
        if language and not re.fullmatch(r"[a-z]{2,3}", language):
            raise HTTPException(422, "Language must be a two- or three-letter language code.")
        extension = Path(file.filename or "").suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise HTTPException(415, "Supported audio formats: MP3, WAV, FLAC, M4A, OGG.")
        analysis_id, job_id = str(uuid4()), str(uuid4())
        target = settings.storage_dir / f"{analysis_id}{extension}"
        size = 0
        try:
            claimed_ticket=getattr(request.state,"upload_ticket_id",None)
            admit(db,settings,identity.id,expected_size or settings.max_upload_mb*1024*1024,exclude_ticket=claimed_ticket)
            with target.open("xb") as output:
                while chunk := await file.read(1024 * 1024):
                    if size == 0:
                        check_magic(extension, chunk[:64])
                    size += len(chunk)
                    if size > settings.max_upload_mb * 1024 * 1024:
                        raise HTTPException(413, f"Audio files must be at most {settings.max_upload_mb} MB.")
                    if expected_size is not None and size>expected_size:
                        raise HTTPException(413,"Uploaded audio exceeds its authorized ticket size.")
                    output.write(chunk)
            if size == 0:
                raise HTTPException(422, "The uploaded audio file is empty.")
            if expected_size is not None and size!=expected_size:
                raise HTTPException(422,"Uploaded audio size does not match its authorized ticket.")
            # Private generated file names have no user-controlled path components.
            target.chmod(0o600)
            safe_title = title.strip()[:200] or Path(file.filename or "Untitled recording").stem[:200]
            safe_title = "".join(character for character in safe_title if character.isprintable()) or "Untitled recording"
            record = Analysis(id=analysis_id, owner_id=identity.id, title=safe_title, audio_path=str(target),
                              youtube_video_id=youtube_video_id or None,storage_bytes=size,reserved_bytes=playback_reservation(settings))
            job = Job(id=job_id, analysis_id=analysis_id, owner_id=identity.id, transcribe=transcribe, language=language or None)
            db.add_all([record, job])
            if claimed_ticket:
                grant=db.get(TransferTicket,claimed_ticket)
                if grant is None or not grant.consumed or grant.resource_id is not None or grant.owner_id!=identity.id:
                    raise HTTPException(401,"The upload authorization is no longer valid. Please choose the file again.")
                grant.resource_id=analysis_id
            db.commit()
            try:
                runner.submit(job_id)
            except Exception:
                logger.exception("Unable to enqueue job %s", job_id)
                job.status, job.stage, job.error, job.retryable = "failed", "Queue unavailable", "Analysis queue is unavailable. Retry when the worker is available.", True
                record.reserved_bytes=0
                db.commit()
            return public_job(job)
        except Exception:
            db.rollback()
            # Remove only files from an upload that never became a persisted analysis.
            if db.get(Analysis, analysis_id) is None:
                target.unlink(missing_ok=True)
            raise
        finally:
            await file.close()

    @app.post("/api/analysis/upload",status_code=202)
    async def upload(request:Request,file:UploadFile=File(...),rights_confirmed:bool=Form(False),title:str=Form(""),youtube_video_id:str|None=Form(None),transcribe:bool=Form(False),language:str|None=Form(None),db=Depends(db_session)):
        return await upload_core(request,file,rights_confirmed,title,youtube_video_id,transcribe,language,db,owner(request,db))

    @app.post("/api/analysis/prepare-upload")
    def prepare_upload(body:UploadPrepare,request:Request,db=Depends(db_session)):
        identity=owner(request,db)
        if not body.rights_confirmed:
            raise HTTPException(403,"Confirm that you own this recording or have permission to process it.")
        extension=Path(body.filename).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise HTTPException(415,"Supported audio formats: MP3, WAV, FLAC, M4A, OGG.")
        if body.size>settings.max_upload_mb*1024*1024:
            raise HTTPException(413,"This recording exceeds the configured upload limit.")
        if body.youtube_video_id and not VIDEO_ID.fullmatch(body.youtube_video_id):
            raise HTTPException(422,"Invalid associated YouTube video ID.")
        if body.language and not re.fullmatch(r"[a-z]{2,3}",body.language):
            raise HTTPException(422,"Invalid transcription language code.")
        app.state.limiter.check(f"prepare:{identity.id}",settings.upload_limit_per_hour,3600)
        admit(db,settings,identity.id,body.size)
        token=secrets.token_hex(32)
        ticket=TransferTicket(id=session_hash(token),owner_id=identity.id,purpose="upload",payload=body.model_dump(),expires_at=datetime.now(timezone.utc)+timedelta(seconds=settings.upload_ticket_seconds))
        db.add(ticket);db.commit()
        return {"upload_url":settings.public_api_url+"/api/analysis/upload-direct","token":token,"expires_in":settings.upload_ticket_seconds}

    @app.post("/api/analysis/upload-direct",status_code=202)
    async def upload_direct(request:Request,file:UploadFile=File(...),db=Depends(db_session)):
        claimed_ticket=getattr(request.state,"upload_ticket_id",None)
        if not claimed_ticket:
            raise HTTPException(401,"An authorized upload ticket is required.")
        lock_admission(db)
        ticket=db.get(TransferTicket,claimed_ticket)
        now=datetime.now(timezone.utc)
        if ticket is None or ticket.purpose!="upload" or not ticket.consumed or ticket.resource_id is not None or ticket.expires_at.replace(tzinfo=timezone.utc)<=now:
            raise HTTPException(401,"This upload ticket is invalid, expired, or already used. Please choose the file again.")
        payload=ticket.payload
        identity=db.get(OwnerSession,ticket.owner_id)
        if identity is None or identity.expires_at.replace(tzinfo=timezone.utc)<=now:
            raise HTTPException(401,"The workspace for this upload has expired.")
        file.filename=payload["filename"]
        return await upload_core(request,file,payload["rights_confirmed"],payload["title"],payload["youtube_video_id"],payload["transcribe"],payload["language"],db,identity,payload["size"])

    @app.post("/api/analysis/cancel-upload",status_code=204)
    def cancel_upload(body:TransferCancel,request:Request,db=Depends(db_session)):
        identity=owner(request,db)
        db.execute(delete(TransferTicket).where(TransferTicket.id==session_hash(body.token),TransferTicket.owner_id==identity.id,TransferTicket.purpose=="upload",TransferTicket.consumed.is_(False)))
        db.commit()
        return Response(status_code=204)

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str, request: Request, db=Depends(db_session)):
        return public_job(get_job(job_id, request, db))

    @app.post("/api/jobs/{job_id}/retry", status_code=202)
    def retry(job_id: str, request: Request, db=Depends(db_session)):
        job = get_job(job_id, request, db)
        if job.status != "failed" or not job.retryable or job.attempts >= 3:
            raise HTTPException(409, "This job cannot be retried. Upload a corrected recording if the input was invalid.")
        admit(db,settings,job.owner_id,0)
        record=db.get(Analysis,job.analysis_id)
        record.reserved_bytes=playback_reservation(settings)
        updated = db.execute(update(Job).where(Job.id == job.id, Job.status == "failed", Job.retryable.is_(True), Job.attempts < 3)
                             .values(status="queued", stage="Queued for retry", progress=0, error=None, retryable=False))
        if updated.rowcount != 1:
            db.rollback()
            raise HTTPException(409, "This job has already been retried.")
        db.commit()
        db.refresh(job)
        try:
            runner.submit(job.id)
        except Exception:
            job.status, job.stage, job.error, job.retryable = "failed", "Queue unavailable", "The analysis queue is still unavailable.", True
            record.reserved_bytes=0
            db.commit()
            raise HTTPException(503, job.error) from None
        return public_job(job)

    @app.get("/api/analyses")
    def history(request: Request, db=Depends(db_session)):
        identity = owner(request, db)
        records = db.scalars(select(Analysis).where(Analysis.owner_id == identity.id).order_by(Analysis.created_at.desc()).limit(100)).all()
        result = []
        for record in records:
            latest_job = db.scalar(select(Job).where(Job.analysis_id == record.id).order_by(Job.created_at.desc()))
            result.append({"id": record.id, "title": record.title, "source": record.source,
                           "created_at": timestamp(record.created_at), "duration": (record.result or {}).get("duration"),
                           "status": latest_job.status if latest_job else "unknown", "job_id": latest_job.id if latest_job else None,
                           "key": (record.result or {}).get("key"), "tempo": (record.result or {}).get("tempo")})
        return result

    @app.get("/api/analysis/{analysis_id}")
    def analysis(analysis_id: str, request: Request, db=Depends(db_session)):
        return analysis_response(get_analysis(analysis_id, request, db))

    @app.get("/api/analysis/{analysis_id}/audio")
    def audio(analysis_id: str, request: Request, db=Depends(db_session)):
        record = get_analysis(analysis_id, request, db)
        if record.storage_key and settings.s3_bucket:
            try:
                return RedirectResponse(audio_url(settings, record.storage_key), status_code=307)
            except Exception:
                raise HTTPException(503, "Private audio storage is temporarily unavailable.") from None
        if settings.public_api_url:
            token=secrets.token_hex(32)
            db.add(TransferTicket(id=session_hash(token),owner_id=record.owner_id,purpose="playback",resource_id=record.id,payload={},expires_at=datetime.now(timezone.utc)+timedelta(seconds=settings.playback_ticket_seconds)))
            db.commit()
            return RedirectResponse(settings.public_api_url+f"/api/media/{record.id}?ticket="+token,status_code=307)
        normalized = settings.storage_dir / f"{record.id}.playback.wav"
        path = normalized if normalized.is_file() else Path(record.audio_path)
        if not path.resolve().is_relative_to(settings.storage_dir.resolve()) or not path.is_file():
            raise HTTPException(404, "This recording is no longer available.")
        return FileResponse(path, media_type={".wav": "audio/wav", ".mp3": "audio/mpeg", ".flac": "audio/flac", ".m4a": "audio/mp4", ".ogg": "audio/ogg"}.get(path.suffix))

    @app.get("/api/media/{analysis_id}")
    def direct_media(analysis_id:str,ticket:str,db=Depends(db_session)):
        if len(ticket)!=64:
            raise HTTPException(401,"A private playback ticket is required.")
        grant=db.get(TransferTicket,session_hash(ticket))
        if not grant or grant.purpose!="playback" or grant.resource_id!=analysis_id or grant.expires_at.replace(tzinfo=timezone.utc)<=datetime.now(timezone.utc):
            raise HTTPException(401,"This playback link has expired. Reopen the recording to refresh it.")
        record=db.get(Analysis,analysis_id)
        if record is None or record.owner_id!=grant.owner_id:
            raise HTTPException(404,"The recording is no longer available.")
        playback=settings.storage_dir/f"{record.id}.playback.wav"
        path=playback if playback.is_file() else Path(record.audio_path).resolve()
        if not path.is_relative_to(settings.storage_dir) or not path.is_file():
            raise HTTPException(404,"The recording is no longer available.")
        return FileResponse(path,media_type="audio/wav" if path.suffix==".wav" else None)

    @app.patch("/api/analysis/{analysis_id}/timing")
    def timing(analysis_id: str, body: TimingPatch, request: Request, db=Depends(db_session)):
        record = get_analysis(analysis_id, request, db)
        record.settings = {**record.settings, **body.model_dump(exclude_none=True)}
        db.commit()
        return analysis_response(record)

    @app.patch("/api/analysis/{analysis_id}/corrections")
    def corrections(analysis_id: str, body: CorrectionPatch, request: Request, db=Depends(db_session)):
        record = get_analysis(analysis_id, request, db)
        if record.result is None:
            raise HTTPException(409, "Wait for this analysis to complete before editing.")
        result = dict(record.result)
        try:
            if body.chords is not None:
                validate_segments(body.chords, result["duration"])
                result["chords"] = [event.model_dump() for event in body.chords]
            if body.lyrics is not None:
                validate_segments(body.lyrics, result["duration"])
                result["lyrics"] = {**result.get("lyrics", {}), "status": "user_corrected",
                                    "segments": [event.model_dump() for event in body.lyrics],
                                    "message": "User-edited authorized lyrics and timestamps."}
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        record.result = result
        db.commit()
        return analysis_response(record)

    @app.post("/api/analysis/{analysis_id}/lyrics")
    async def lyrics(analysis_id: str, request: Request, file: UploadFile = File(...),
                     rights_confirmed: bool = Form(False), db=Depends(db_session)):
        record = get_analysis(analysis_id, request, db)
        if not rights_confirmed:
            raise HTTPException(403, "Confirm that you have permission to use these lyrics.")
        if record.result is None:
            raise HTTPException(409, "Wait for this analysis to complete before importing lyrics.")
        extension = Path(file.filename or "").suffix.lower().lstrip(".")
        if extension not in {"txt", "lrc", "srt"}:
            raise HTTPException(415, "Import lyrics as TXT, LRC, or SRT.")
        data = await file.read(1024 * 1024 + 1)
        await file.close()
        if len(data) > 1024 * 1024:
            raise HTTPException(413, "Lyrics must be at most 1 MB.")
        try:
            from backend.audio.lyrics import import_lyrics
            segments = import_lyrics(data.decode("utf-8-sig"), extension, record.result["duration"])
            validate_segments(segments, record.result["duration"])
        except (ValueError, UnicodeError) as error:
            raise HTTPException(422, str(error)) from None
        record.result = {**record.result, "lyrics": {"status": "user_provided", "language": None,
                          "segments": segments, "message": "TXT phrase timings are estimated; edit them to match the vocals." if extension == "txt" else "User-provided lyric timestamps. Adjust timing as needed."}}
        db.commit()
        return analysis_response(record)

    @app.get("/api/analysis/{analysis_id}/export")
    def export(analysis_id: str, request: Request, format: str = "json", db=Depends(db_session)):
        record = get_analysis(analysis_id, request, db)
        data = analysis_response(record)
        data["display_chords"] = display_chords(data["chords"], data["settings"])
        if format == "json":
            content, media = json.dumps(data, ensure_ascii=False, indent=2), "application/json"
        elif format == "csv":
            output = io.StringIO(newline="")
            writer = csv.writer(output)
            columns = ["start", "end", "chord", "confidence", "sounding_chord", "shape_chord", "playback_start", "playback_end"]
            writer.writerow(columns)
            for event in data["display_chords"]:
                writer.writerow([event[column] for column in columns])
            content, media = output.getvalue(), "text/csv"
        elif format == "txt":
            lines = [record.title, "Choridngo chord sheet", "Settings: " + json.dumps(data["settings"]),
                     "Times use the analysis clock. Saved playback offsets are included in JSON/CSV exports.",
                     "Audio pitch stays unchanged by these guitar-practice labels.", "", "Start-End (s) | Original | Sounding | Capo shape"]
            lines.extend(f"{event['start']:.3f}-{event['end']:.3f} | {event['chord']} | {event['sounding_chord']} | {event['shape_chord']}" for event in data["display_chords"])
            lines += ["", "Private authorized lyrics:"] + [f"{event['start']:.3f}s  {event['text']}" for event in data.get("lyrics", {}).get("segments", [])]
            content, media = "\n".join(lines), "text/plain"
        else:
            raise HTTPException(422, "Export format must be json, csv, or txt.")
        return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="choridngo-{record.id}.{format}"'})

    @app.delete("/api/analysis/{analysis_id}", status_code=204)
    def remove(analysis_id: str, request: Request, db=Depends(db_session)):
        record = get_analysis(analysis_id, request, db)
        active = db.scalar(select(Job).where(Job.analysis_id == record.id, Job.status.in_(["queued", "processing"])))
        if active:
            raise HTTPException(409, "Wait for the active analysis job to finish before deleting it.")
        try:
            delete_audio(settings, record.storage_key or f"audio/{record.id}.playback.wav")
        except Exception:
            raise HTTPException(503, "Could not delete the private audio object. Please retry.") from None
        path = Path(record.audio_path)
        if path.resolve().is_relative_to(settings.storage_dir.resolve()):
            path.unlink(missing_ok=True)
        (settings.storage_dir / f"{record.id}.playback.wav").unlink(missing_ok=True)
        db.execute(delete(Job).where(Job.analysis_id == record.id))
        db.delete(record)
        db.commit()
        return Response(status_code=204)

    return app


app = create_app()
