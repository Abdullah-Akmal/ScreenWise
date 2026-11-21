"""Auth and tenancy dependencies.

Org isolation rule: handlers never query a customer table directly by id.
They go through `owned()` / `scoped()`, which always add the org_id filter.
"""

import uuid
import logging
from typing import TypeVar

from fastapi import Depends, HTTPException, Request
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import User
from app.security import COOKIE_NAME, decode_token

T = TypeVar("T")
log = logging.getLogger(__name__)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:]
    payload = decode_token(token) if token else None
    if not payload:
        raise HTTPException(401, "Not signed in")
    user = db.get(User, uuid.UUID(payload["sub"]))
    if not user:
        raise HTTPException(401, "Not signed in")
    return user


def require_role(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "You don't have permission to do that")
        return user

    return dep


# Recruiters and admins manage jobs and candidates; interviewers are read-only.
recruiter = require_role("admin", "recruiter")
admin = require_role("admin")


def scoped(model: type[T], user: User) -> Select:
    """A SELECT on `model` restricted to the user's organization."""
    return select(model).where(model.org_id == user.org_id)  # type: ignore[attr-defined]


def owned(db: Session, model: type[T], obj_id: uuid.UUID | str, user: User) -> T:
    """Fetch one row by id, 404 unless it belongs to the user's organization."""
    try:
        oid = obj_id if isinstance(obj_id, uuid.UUID) else uuid.UUID(str(obj_id))
    except ValueError:
        raise HTTPException(404, "Not found")
    obj = db.scalar(scoped(model, user).where(model.id == oid))  # type: ignore[attr-defined]
    if obj is None:
        raise HTTPException(404, "Not found")
    return obj


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit(name: str, limit: int, window_sec: int):
    """Fixed-window limit per client IP for public endpoints.

    Redis is part of the production safety boundary. If it is unavailable,
    rejecting the request is safer than silently disabling abuse protection.
    """

    def dep(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        try:
            import redis
        except ImportError:
            log.exception("Rate limiting dependency is unavailable")
            raise HTTPException(503, "Request protection is temporarily unavailable")
        try:
            r = redis.Redis.from_url(settings.redis_url, socket_timeout=0.5)
            key = f"rl:{name}:{client_ip(request)}"
            n = r.incr(key)
            if n == 1:
                r.expire(key, window_sec)
        except redis.RedisError:
            log.exception("Rate limiting backend is unavailable")
            raise HTTPException(503, "Request protection is temporarily unavailable")
        if n > limit:
            raise HTTPException(429, "Too many requests. Please try again shortly.")

    return dep
