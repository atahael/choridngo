import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response

from backend.database.models import OwnerSession


class RateLimiter:
    """Development limiter; production uses Redis, shared across processes."""
    def __init__(self, redis_url=None):
        self.events = defaultdict(deque)
        self.lock = threading.Lock()
        self.redis = None
        if redis_url:
            from redis import Redis
            self.redis = Redis.from_url(redis_url, socket_connect_timeout=3, socket_timeout=3)

    def check(self, key: str, limit: int, window: int) -> None:
        now = time.time()
        if self.redis:
            # Fixed window atomic INCR/EXPIRE. No IP or session token is stored in cleartext.
            bucket = f"choridngo:rate:{key}:{int(now // window)}"
            try:
                pipeline = self.redis.pipeline()
                pipeline.incr(bucket)
                pipeline.expire(bucket, window + 1)
                count, _ = pipeline.execute()
            except Exception:
                raise HTTPException(503, "Rate-limiting service is temporarily unavailable.") from None
            if count > limit:
                raise HTTPException(429, "Too many requests. Please try again later.", headers={"Retry-After": str(window)})
            return
        with self.lock:
            values = self.events[key]
            while values and values[0] <= now - window:
                values.popleft()
            if len(values) >= limit:
                raise HTTPException(429, "Too many requests. Please try again later.", headers={"Retry-After": str(window)})
            values.append(now)
            if len(self.events) > 10000:
                for item in list(self.events):
                    if not self.events[item] or self.events[item][-1] < now - 3600:
                        del self.events[item]


def session_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def owner(request: Request, db) -> OwnerSession:
    token = request.cookies.get(request.app.state.settings.cookie_name, "")
    if len(token) != 64:
        raise HTTPException(401, "Start a browser session before accessing private recordings.")
    record = db.get(OwnerSession, session_hash(token))
    if record is None:
        raise HTTPException(401, "Your private browser session has expired.")
    expiry = record.expires_at.replace(tzinfo=timezone.utc)
    if expiry < datetime.now(timezone.utc):
        raise HTTPException(401, "Your private browser session has expired.")
    return record


def ensure_owner_session(request: Request, response: Response, db) -> OwnerSession:
    try:
        record = owner(request, db)
        # Sliding expiry keeps active private browser histories available.
        settings = request.app.state.settings
        record.expires_at = datetime.now(timezone.utc) + timedelta(days=settings.session_days)
        db.commit()
        token = request.cookies[settings.cookie_name]
        response.set_cookie(settings.cookie_name, token, httponly=True, secure=settings.cookie_secure,
                            samesite="lax", max_age=settings.session_days * 86400, path="/")
        return record
    except HTTPException:
        token = secrets.token_hex(32)
        settings = request.app.state.settings
        record = OwnerSession(id=session_hash(token), expires_at=datetime.now(timezone.utc) + timedelta(days=settings.session_days))
        db.add(record)
        db.commit()
        response.set_cookie(settings.cookie_name, token, httponly=True, secure=settings.cookie_secure,
                            samesite="lax", max_age=settings.session_days * 86400, path="/")
        return record


def check_write_origin(request: Request, *, allow_cross_site_bearer: bool = False) -> None:
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in request.app.state.settings.origins:
        raise HTTPException(403, "This request origin is not allowed.")
    if request.headers.get("sec-fetch-site") == "cross-site":
        # A frontend and its API may use different registrable domains. Only
        # the cookie-free upload route may cross that boundary, and its caller
        # must validate the scoped bearer ticket before parsing the body.
        # Cookie-authenticated writes retain the stricter CSRF boundary.
        if not (allow_cross_site_bearer and origin in request.app.state.settings.origins):
            raise HTTPException(403, "Cross-site writes are not allowed.")
