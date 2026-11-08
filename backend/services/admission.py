"""Transactional admission for processing slots and private-storage budgets."""
from datetime import datetime,timezone
import shutil
from fastapi import HTTPException
from sqlalchemy import select,func,text
from backend.database import Analysis,Job,TransferTicket

def lock_admission(db):
    if db.bind.dialect.name=="postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(438925018)"))

def playback_reservation(settings):
    return settings.max_duration_seconds*44100*2*2+1024*1024

def admit(db,settings,owner_id,incoming_bytes,exclude_ticket=None):
    lock_admission(db)
    now=datetime.now(timezone.utc)
    # A claimed request may still be streaming its body. Count it until its
    # persisted analysis atomically replaces this reservation, even after its
    # one-use ticket has been consumed.
    pending=list(db.scalars(select(TransferTicket).where(TransferTicket.purpose=="upload",TransferTicket.resource_id.is_(None),TransferTicket.expires_at>now)))
    pending=[t for t in pending if t.id!=exclude_ticket]
    active=list(db.execute(select(Job.owner_id).where(Job.status.in_(["queued","processing"]))).scalars())
    if len(active)+len(pending)>=settings.max_queued_jobs:
        raise HTTPException(503,"The analysis queue is at capacity. Please try again shortly.",headers={"Retry-After":"30"})
    if active.count(owner_id)+sum(t.owner_id==owner_id for t in pending)>=settings.max_active_jobs_per_owner:
        raise HTTPException(429,"Your workspace already has the maximum number of active uploads or analyses.",headers={"Retry-After":"30"})
    used=db.scalar(select(func.coalesce(func.sum(Analysis.storage_bytes+Analysis.reserved_bytes),0)).where(Analysis.owner_id==owner_id)) or 0
    reserved=sum(int(t.payload.get("size",0))+playback_reservation(settings) for t in pending if t.owner_id==owner_id)
    if used+reserved+incoming_bytes+playback_reservation(settings)>settings.owner_storage_mb*1024*1024:
        raise HTTPException(413,"Your private workspace storage budget is full. Delete previous recordings before uploading more.")
    # Existing source/playback files are already reflected in disk_usage.free.
    # Outstanding promises are not: include every workspace's queued playback
    # and upload tickets so concurrent owners cannot overcommit the same disk.
    queued_disk=db.scalar(select(func.coalesce(func.sum(Analysis.reserved_bytes),0))) or 0
    pending_disk=sum(int(t.payload.get("size",0))+playback_reservation(settings) for t in pending)
    required=(settings.min_storage_free_mb*1024*1024)+incoming_bytes+playback_reservation(settings)+queued_disk+pending_disk
    if shutil.disk_usage(settings.storage_dir).free<required:
        raise HTTPException(503,"Audio storage is temporarily at capacity. Please try again later.")
