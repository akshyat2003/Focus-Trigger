"""Authentication dependencies: per-reader secret, per-device token, and
cookie sessions + CSRF + roles for admins (PRD 10.4, 13.1, 15.1)."""
from __future__ import annotations

from datetime import timedelta
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import security
from ..config import settings
from ..db import get_session
from ..models import AdminSession, AdminUser, Device, DeviceStatus, Reader, ReaderStatus, Role, utcnow
from ..services.audit import Actor

SESSION_COOKIE = "ft_session"
CSRF_COOKIE = "ft_csrf"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return authorization[7:].strip() or None


def unauthorized(code: str = "UNAUTHORIZED", message: str = "Authentication required") -> HTTPException:
    return HTTPException(status_code=401, detail={"code": code, "message": message})


# ---------------------------------------------------------------- readers
def reader_auth(
    authorization: str | None = Header(default=None),
    x_reader_id: str | None = Header(default=None),
    s: Session = Depends(get_session),
) -> Reader:
    token = _bearer(authorization)
    if not token or not x_reader_id:
        raise unauthorized("READER_AUTH_REQUIRED", "Reader id and credential required")
    reader = s.get(Reader, x_reader_id)
    if reader is None or not security.tokens_equal(reader.secret_hash, security.hash_token(token)):
        raise unauthorized("READER_AUTH_FAILED", "Unknown reader or invalid credential")
    if reader.status != ReaderStatus.ACTIVE:
        raise HTTPException(status_code=403, detail={"code": "READER_REVOKED", "message": "Reader is revoked"})
    return reader


# ---------------------------------------------------------------- devices
def device_from_token(s: Session, token: str | None) -> Device | None:
    if not token:
        return None
    dev = s.scalars(select(Device).where(Device.token_hash == security.hash_token(token))).first()
    if dev is None or dev.status != DeviceStatus.ACTIVE:
        return None
    return dev


def device_auth(
    device_id: str,
    authorization: str | None = Header(default=None),
    s: Session = Depends(get_session),
) -> Device:
    dev = device_from_token(s, _bearer(authorization))
    if dev is None or dev.id != device_id:
        raise unauthorized("DEVICE_AUTH_FAILED", "Unknown, revoked or mismatched device credential")
    return dev


# ---------------------------------------------------------------- admins
class AdminContext:
    def __init__(self, user: AdminUser, session: AdminSession) -> None:
        self.user = user
        self.session = session

    @property
    def actor(self) -> Actor:
        return Actor("ADMIN", self.user.id, self.user.username)


def load_admin_session(s: Session, token: str | None) -> AdminSession | None:
    if not token:
        return None
    sess = s.scalars(select(AdminSession).where(AdminSession.token_hash == security.hash_token(token))).first()
    if sess is None or sess.expires_at < utcnow() or not sess.user.active:
        return None
    return sess


def create_admin_session(s: Session, user: AdminUser) -> tuple[str, AdminSession]:
    token = security.new_token(32)
    sess = AdminSession(
        token_hash=security.hash_token(token),
        csrf_token=security.new_token(24),
        user_id=user.id,
        expires_at=utcnow() + timedelta(hours=settings.session_hours),
    )
    s.add(sess)
    return token, sess


def admin_auth(request: Request, s: Session = Depends(get_session)) -> AdminContext:
    sess = load_admin_session(s, request.cookies.get(SESSION_COOKIE))
    if sess is None:
        raise unauthorized()
    if request.method not in SAFE_METHODS:
        header = request.headers.get("x-csrf-token", "")
        if not header or not security.tokens_equal(header, sess.csrf_token):
            raise HTTPException(status_code=403, detail={"code": "CSRF_FAILED", "message": "Missing or invalid CSRF token"})
    return AdminContext(sess.user, sess)


def require_role(*roles: str) -> Callable[..., AdminContext]:
    allowed = set(roles)

    def dep(ctx: AdminContext = Depends(admin_auth)) -> AdminContext:
        if ctx.user.role not in allowed:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Your role does not allow this action"})
        return ctx

    return dep


any_admin = require_role(*Role.ALL)
operator = require_role(Role.SUPER_ADMIN, Role.OPERATOR)
super_admin = require_role(Role.SUPER_ADMIN)
