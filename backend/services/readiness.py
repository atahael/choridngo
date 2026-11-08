"""Readiness reports dependency state without exposing credentials or addresses."""
from datetime import datetime,timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from sqlalchemy import text,inspect

def check_ready(settings,engine):
    checks={}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            tables=set(inspect(conn).get_table_names())
            checks["database"]={"ok":{"analyses","jobs","owner_sessions","transfer_tickets"}.issubset(tables)}
            if settings.app_env=="production":
                revision=conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                checks["database"]["ok"] &= revision=="0002_transfers_and_quotas"
    except Exception:
        checks["database"]={"ok":False}
    try:
        with NamedTemporaryFile(dir=settings.storage_dir,prefix=".ready-") as probe:
            probe.write(b"ready");probe.flush()
        checks["storage"]={"ok":True}
    except Exception:
        checks["storage"]={"ok":False}
    if settings.job_mode=="rq":
        try:
            from redis import Redis
            from rq import Worker
            redis=Redis.from_url(settings.redis_url,socket_connect_timeout=2,socket_timeout=2)
            redis.ping()
            checks["redis"]={"ok":True}
            workers=Worker.all(connection=redis)
            now=datetime.now(timezone.utc)
            alive=[w for w in workers if w.last_heartbeat and (now-w.last_heartbeat.replace(tzinfo=timezone.utc)).total_seconds()<120 and "audio" in w.queue_names()]
            checks["worker"]={"ok":bool(alive),"count":len(alive)}
        except Exception:
            checks.setdefault("redis",{"ok":False});checks["worker"]={"ok":False,"count":0}
    else:
        checks["worker"]={"ok":True,"mode":"local"}
    if settings.s3_bucket:
        try:
            from backend.services.storage import client
            client(settings).head_bucket(Bucket=settings.s3_bucket)
            checks["object_storage"]={"ok":True}
        except Exception:
            checks["object_storage"]={"ok":False}
    return {"ready":all(c["ok"] for c in checks.values()),"checks":checks}
