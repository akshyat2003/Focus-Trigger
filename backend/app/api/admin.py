"""Role-protected admin API used by the dashboard (PRD 12, 13.2, 13.6)."""
from __future__ import annotations

import csv
import io
import re
import time
from collections import defaultdict, deque
from urllib.parse import quote
from datetime import timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import security
from ..config import settings
from ..db import db, get_session, write_tx
from ..models import (
    AdminUser,
    AuditEvent,
    CardCredential,
    Device,
    Policy,
    PolicyCommand,
    PresenceSession,
    Reader,
    ReaderStatus,
    Role,
    Student,
    TapEvent,
    TapResult,
    Transition,
    Zone,
    utcnow,
)
from ..realtime import dashboard_hub
from ..services import audit, backup, commands, config_service, enrollment, policy, presence, reachability, status
from ..services.errors import Conflict, DomainError, NotFound
from ..services.notify import mark_dashboard
from ..services.time_utils import iso, parse_ts
from . import serializers as ser
from .deps import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    AdminContext,
    any_admin,
    create_admin_session,
    load_admin_session,
    operator,
    super_admin,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,63}$")


# ================================================================= auth
_LOGIN_WINDOW_S = 60.0
_LOGIN_MAX_FAILURES = 10
_LOGIN_FAILURES: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _prune_failures(key: tuple[str, str], now: float) -> deque[float]:
    q = _LOGIN_FAILURES[key]
    while q and now - q[0] > _LOGIN_WINDOW_S:
        q.popleft()
    return q


def clear_login_rate_limits() -> None:
    _LOGIN_FAILURES.clear()


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response) -> dict[str, Any]:
    client_ip = request.client.host if request.client else "unknown"
    uname = body.username.strip()
    rate_key = (client_ip, uname[:64])
    now = time.monotonic()
    if len(_prune_failures(rate_key, now)) >= _LOGIN_MAX_FAILURES:
        raise HTTPException(
            429,
            {"code": "RATE_LIMITED", "message": "Too many failed login attempts. Try again shortly."},
            headers={"Retry-After": str(int(_LOGIN_WINDOW_S))},
        )
    with write_tx() as s:
        u = s.scalars(select(AdminUser).where(AdminUser.username == uname)).first()
        if u is None or not u.active or not security.verify_password(body.password, u.password_hash):
            _prune_failures(rate_key, now).append(now)
            audit.record(s, audit.Actor("ADMIN", None, body.username[:64]), "LOGIN_FAILED")
            raise HTTPException(401, {"code": "LOGIN_FAILED", "message": "Invalid username or password"})
        _LOGIN_FAILURES.pop(rate_key, None)
        if security.needs_rehash(u.password_hash):
            u.password_hash = security.hash_password(body.password)
        token, sess = create_admin_session(s, u)
        u.last_login_at = utcnow()
        audit.record(s, audit.Actor("ADMIN", u.id, u.username), "LOGIN")
        csrf = sess.csrf_token
        user = ser.user_out(u)
    max_age = settings.session_hours * 3600
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=settings.cookie_secure, samesite="strict",
                        max_age=max_age, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=settings.cookie_secure, samesite="strict",
                        max_age=max_age, path="/")
    return {"user": user, "csrf_token": csrf}


@router.post("/auth/logout")
def logout(response: Response, ctx: AdminContext = Depends(any_admin)) -> dict[str, Any]:
    with write_tx() as s:
        sess = s.get(type(ctx.session), ctx.session.id)
        if sess:
            s.delete(sess)
        audit.record(s, ctx.actor, "LOGOUT")
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(ctx: AdminContext = Depends(any_admin)) -> dict[str, Any]:
    return {"user": ser.user_out(ctx.user), "csrf_token": ctx.session.csrf_token}


# ================================================================= overview
@router.get("/overview")
def overview(ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> dict[str, Any]:
    now = utcnow()
    students = list(s.scalars(select(Student).where(Student.status == "ACTIVE")))
    rows = [ser.student_row(s, st, now) for st in students]
    zones = [ser.zone_out(s, z, now) for z in s.scalars(select(Zone).order_by(Zone.name))]
    readers = [ser.reader_out(s, r, now) for r in s.scalars(select(Reader).where(Reader.status == ReaderStatus.ACTIVE))]

    def count(pred) -> int:  # noqa: ANN001
        return sum(1 for r in rows if pred(r))

    enf = lambda r: (r["device"] or {}).get("enforcement", {}).get("status")  # noqa: E731
    exceptions = [
        {"student_id": r["id"], "display_name": r["display_name"], "enforcement": enf(r),
         "connectivity": (r["device"] or {}).get("connectivity"),
         "issue": (r["device"] or {}).get("enforcement_issue"),
         "failed_packages": (r["device"] or {}).get("enforcement", {}).get("failed_packages", []),
         "zone": (r["presence"]["zone"] or {}).get("name")}
        for r in rows if enf(r) in ("PARTIAL", "FAILED", "UNAVAILABLE", "OUT_OF_SYNC")
    ]
    since = now - timedelta(hours=24)
    stale_offline = s.query(TapEvent).filter(TapEvent.result == TapResult.OFFLINE_REPLAY_AUDIT_ONLY,
                                             TapEvent.received_at >= since).count()
    return {
        "generated_at": iso(now),
        "students": {
            "active": len(rows),
            "in_zone": count(lambda r: r["presence"]["zone"] is not None),
            "checked_out": count(lambda r: r["presence"]["zone"] is None),
            "stale": count(lambda r: r["presence"]["status"] == "STALE"),
            "manual": count(lambda r: r["presence"]["status"] == "MANUAL_OVERRIDE"),
            "enrollment_incomplete": count(lambda r: not r["enrollment_complete"]),
        },
        "readers": {
            "total": len(readers),
            "online": sum(1 for r in readers if r["health"] == "ONLINE"),
            "offline": sum(1 for r in readers if r["health"] == "OFFLINE"),
            "error": sum(1 for r in readers if r["health"] in ("READER_ERROR", "UNPROVISIONED")),
        },
        "devices": {
            "total": count(lambda r: r["device"] is not None),
            "connected": count(lambda r: (r["device"] or {}).get("connectivity") == "CONNECTED"),
            "disconnected": count(lambda r: (r["device"] or {}).get("connectivity") == "DISCONNECTED"),
            "blocking_disabled": count(lambda r: r["device"] is not None and not r["device"]["enforcement_capable"]),
        },
        "enforcement": {k: count(lambda r, k=k: enf(r) == k)
                        for k in ("APPLIED", "PENDING", "PARTIAL", "FAILED", "UNAVAILABLE", "OUT_OF_SYNC")},
        "offline_replays_24h": stale_offline,
        "zones": zones,
        "exceptions": exceptions,
        "backup": backup.status(),
    }


# ================================================================= zones
class ZoneIn(BaseModel):
    zone_code: str
    name: str
    description: Optional[str] = None
    location_label: Optional[str] = None
    policy_id: Optional[str] = None


class ZonePatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    location_label: Optional[str] = None
    policy_id: Optional[str] = None
    clear_policy: bool = False
    active: Optional[bool] = None
    reason: Optional[str] = None


@router.get("/zones")
def list_zones(ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    now = utcnow()
    return [ser.zone_out(s, z, now) for z in s.scalars(select(Zone).order_by(Zone.name))]


@router.get("/zones/{zone_id}")
def get_zone(zone_id: str, ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> dict[str, Any]:
    z = s.get(Zone, zone_id)
    if z is None:
        raise NotFound("ZONE_NOT_FOUND", "Zone not found")
    now = utcnow()
    out = ser.zone_out(s, z, now)
    sids = list(s.scalars(select(PresenceSession.student_id).where(PresenceSession.zone_id == z.id,
                                                                   PresenceSession.ended_at.is_(None))))
    out["students"] = [ser.student_row(s, s.get(Student, sid), now) for sid in sids]
    return out


def _check_policy(s: Session, policy_id: str | None) -> None:
    if policy_id and s.get(Policy, policy_id) is None:
        raise NotFound("POLICY_NOT_FOUND", "Policy not found")


@router.post("/zones", status_code=201)
def create_zone(body: ZoneIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        if not _CODE_RE.match(body.zone_code):
            raise DomainError("INVALID_ZONE_CODE", "zone_code must be 2-64 chars: letters, digits, _ . -")
        if s.scalars(select(Zone).where(Zone.zone_code == body.zone_code)).first():
            raise Conflict("ZONE_EXISTS", "zone_code already exists")
        _check_policy(s, body.policy_id)
        z = Zone(zone_code=body.zone_code, name=body.name.strip(), description=body.description,
                 location_label=body.location_label, policy_id=body.policy_id)
        s.add(z)
        s.flush()
        audit.record(s, ctx.actor, "ZONE_CREATED", entity_type="zone", entity_id=z.id,
                     after={"zone_code": z.zone_code, "name": z.name, "policy_id": z.policy_id})
        mark_dashboard(s, "zones")
        return ser.zone_out(s, z)


@router.patch("/zones/{zone_id}")
def patch_zone(zone_id: str, body: ZonePatch, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        z = s.get(Zone, zone_id)
        if z is None:
            raise NotFound("ZONE_NOT_FOUND", "Zone not found")
        before = {"name": z.name, "policy_id": z.policy_id, "active": z.active}
        if body.name is not None:
            z.name = body.name.strip()
        if body.description is not None:
            z.description = body.description
        if body.location_label is not None:
            z.location_label = body.location_label
        policy_changed = False
        if body.clear_policy:
            policy_changed, z.policy_id = z.policy_id is not None, None
        elif body.policy_id is not None and body.policy_id != z.policy_id:
            _check_policy(s, body.policy_id)
            z.policy_id, policy_changed = body.policy_id, True
        if body.active is not None and body.active != z.active:
            if not body.active:
                occupied = s.scalars(select(PresenceSession).where(PresenceSession.zone_id == z.id,
                                                                   PresenceSession.ended_at.is_(None))).first()
                if occupied:
                    raise DomainError("ZONE_OCCUPIED", "Check students out of this zone before deactivating it")
            z.active = body.active
        s.flush()
        issued = 0
        if policy_changed:
            # Occupants receive the new zone policy now, not at their next tap (PRD 7.5).
            for sid in s.scalars(select(PresenceSession.student_id).where(PresenceSession.zone_id == z.id,
                                                                          PresenceSession.ended_at.is_(None))):
                if commands.issue_for_student(s, sid, trigger="PUBLISH"):
                    issued += 1
        audit.record(s, ctx.actor, "ZONE_UPDATED", entity_type="zone", entity_id=z.id, before=before,
                     after={"name": z.name, "policy_id": z.policy_id, "active": z.active, "commands_issued": issued},
                     reason=body.reason)
        mark_dashboard(s, "zones")
        return ser.zone_out(s, z)


# ================================================================= readers
class ReaderIn(BaseModel):
    reader_id: str
    zone_id: Optional[str] = None
    label: Optional[str] = None
    hardware_uid: Optional[str] = None
    hardware_revision: Optional[str] = None


class ReaderPatch(BaseModel):
    zone_id: Optional[str] = None
    unassign: bool = False
    label: Optional[str] = None
    hardware_revision: Optional[str] = None
    reason: Optional[str] = None


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


@router.get("/readers")
def list_readers(ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    now = utcnow()
    return [ser.reader_out(s, r, now) for r in s.scalars(select(Reader).order_by(Reader.id))]


def _assign_zone_check(s: Session, zone_id: str, reader_id: str) -> None:
    z = s.get(Zone, zone_id)
    if z is None:
        raise NotFound("ZONE_NOT_FOUND", "Zone not found")
    other = s.scalars(select(Reader).where(Reader.zone_id == zone_id, Reader.status == ReaderStatus.ACTIVE,
                                           Reader.id != reader_id)).first()
    if other:
        raise Conflict("ZONE_HAS_READER", f"Zone already has active reader '{other.id}'. Unassign or revoke it first.")


@router.post("/readers", status_code=201)
def create_reader(body: ReaderIn, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        if not _CODE_RE.match(body.reader_id):
            raise DomainError("INVALID_READER_ID", "reader_id must be 2-64 chars: letters, digits, _ . -")
        if s.get(Reader, body.reader_id):
            raise Conflict("READER_EXISTS", "reader_id already exists")
        if body.zone_id:
            _assign_zone_check(s, body.zone_id, body.reader_id)
        secret = security.new_token(32)
        r = Reader(id=body.reader_id, zone_id=body.zone_id, label=body.label, hardware_uid=body.hardware_uid or None,
                   hardware_revision=body.hardware_revision, secret_hash=security.hash_token(secret))
        s.add(r)
        s.flush()
        audit.record(s, ctx.actor, "READER_REGISTERED", entity_type="reader", entity_id=r.id,
                     after={"zone_id": r.zone_id, "label": r.label})
        mark_dashboard(s, "readers", "zones")
        # The secret is returned exactly once for provisioning the ESP32.
        return ser.reader_out(s, r) | {"provisioning_secret": secret}


@router.patch("/readers/{reader_id}")
def patch_reader(reader_id: str, body: ReaderPatch, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        r = s.get(Reader, reader_id)
        if r is None:
            raise NotFound("READER_NOT_FOUND", "Reader not found")
        before = {"zone_id": r.zone_id, "label": r.label}
        if body.unassign:
            r.zone_id = None
        elif body.zone_id:
            _assign_zone_check(s, body.zone_id, r.id)
            r.zone_id = body.zone_id
        if body.label is not None:
            r.label = body.label
        if body.hardware_revision is not None:
            r.hardware_revision = body.hardware_revision
        s.flush()
        audit.record(s, ctx.actor, "READER_UPDATED", entity_type="reader", entity_id=r.id, before=before,
                     after={"zone_id": r.zone_id, "label": r.label}, reason=body.reason)
        mark_dashboard(s, "readers", "zones")
        return ser.reader_out(s, r)


@router.post("/readers/{reader_id}/revoke")
def revoke_reader(reader_id: str, body: ReasonIn, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        r = s.get(Reader, reader_id)
        if r is None:
            raise NotFound("READER_NOT_FOUND", "Reader not found")
        before = {"status": r.status, "zone_id": r.zone_id}
        r.status, r.revoked_at = ReaderStatus.REVOKED, utcnow()
        audit.record(s, ctx.actor, "READER_REVOKED", entity_type="reader", entity_id=r.id, before=before,
                     after={"status": r.status}, reason=body.reason)
        mark_dashboard(s, "readers", "zones")
        return ser.reader_out(s, r)


@router.post("/readers/{reader_id}/rotate-secret")
def rotate_reader_secret(reader_id: str, body: ReasonIn, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        r = s.get(Reader, reader_id)
        if r is None:
            raise NotFound("READER_NOT_FOUND", "Reader not found")
        secret = security.new_token(32)
        r.secret_hash = security.hash_token(secret)
        if r.status == ReaderStatus.REVOKED:
            r.status, r.revoked_at = ReaderStatus.ACTIVE, None
            if r.zone_id:
                _assign_zone_check(s, r.zone_id, r.id)
        audit.record(s, ctx.actor, "READER_SECRET_ROTATED", entity_type="reader", entity_id=r.id, reason=body.reason)
        mark_dashboard(s, "readers")
        return ser.reader_out(s, r) | {"provisioning_secret": secret}


# ================================================================= policies
class PackageIn(BaseModel):
    package_name: str
    display_name: Optional[str] = None


class PolicyIn(BaseModel):
    name: str
    policy_id: Optional[str] = None
    packages: list[PackageIn] = []
    notes: Optional[str] = None


class DraftIn(BaseModel):
    packages: list[PackageIn]
    notes: Optional[str] = None


class PolicyPatch(BaseModel):
    name: str


def _policy_detail(s: Session, p: Policy) -> dict[str, Any]:
    pub = policy.published_version(s, p.id)
    draft = policy.draft_version(s, p.id)
    zones = list(s.scalars(select(Zone).where(Zone.policy_id == p.id)))
    return {
        "id": p.id,
        "name": p.name,
        "created_at": iso(p.created_at),
        "published": ser.version_out(pub),
        "draft": ser.version_out(draft),
        "versions": [{"version": v.version, "status": v.status, "published_at": iso(v.published_at),
                      "package_count": len(v.packages)} for v in reversed(p.versions)],
        "zones": [{"id": z.id, "name": z.name} for z in zones],
    }


@router.get("/policies")
def list_policies(ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [_policy_detail(s, p) for p in s.scalars(select(Policy).order_by(Policy.name))]


@router.get("/policies/{policy_id}")
def get_policy(policy_id: str, ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> dict[str, Any]:
    p = s.get(Policy, policy_id)
    if p is None:
        raise NotFound("POLICY_NOT_FOUND", "Policy not found")
    out = _policy_detail(s, p)
    out["history"] = [ser.version_out(v) for v in reversed(p.versions)]
    return out


@router.post("/policies", status_code=201)
def create_policy(body: PolicyIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        if body.policy_id and not _CODE_RE.match(body.policy_id):
            raise DomainError("INVALID_POLICY_ID", "policy_id must be 2-64 chars: letters, digits, _ . -")
        p = policy.create_policy(s, ctx.actor, name=body.name, policy_id=body.policy_id,
                                 packages=[x.model_dump() for x in body.packages], notes=body.notes)
        mark_dashboard(s, "policies")
        return _policy_detail(s, p)


@router.patch("/policies/{policy_id}")
def rename_policy(policy_id: str, body: PolicyPatch, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        p = policy.rename_policy(s, ctx.actor, policy_id, body.name)
        mark_dashboard(s, "policies")
        return _policy_detail(s, p)


@router.put("/policies/{policy_id}/draft")
def save_draft(policy_id: str, body: DraftIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        policy.save_draft(s, ctx.actor, policy_id, [x.model_dump() for x in body.packages], body.notes)
        mark_dashboard(s, "policies")
        return _policy_detail(s, s.get(Policy, policy_id))


@router.delete("/policies/{policy_id}/draft")
def discard_draft(policy_id: str, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        policy.discard_draft(s, ctx.actor, policy_id)
        mark_dashboard(s, "policies")
        return _policy_detail(s, s.get(Policy, policy_id))


@router.post("/policies/{policy_id}/publish")
def publish_policy(policy_id: str, body: ReasonIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        policy.publish(s, ctx.actor, policy_id, body.reason)
        mark_dashboard(s, "policies", "zones")
        return _policy_detail(s, s.get(Policy, policy_id))


@router.get("/packages/catalog")
def package_catalog(ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> dict[str, Any]:
    """Union of packages reported installed by enrolled phones (PRD 7.3)."""
    protected = set(config_service.get(s, "protected_packages"))
    catalog: dict[str, dict[str, Any]] = {}
    devices = list(s.scalars(select(Device).where(Device.status == "ACTIVE")))
    for d in devices:
        for p in d.inventory or []:
            name = p["package_name"]
            e = catalog.setdefault(name, {"package_name": name, "label": p.get("label"), "devices": 0,
                                          "suspendable_on": 0, "system": p.get("system", False)})
            e["devices"] += 1
            if p.get("suspendable", True):
                e["suspendable_on"] += 1
    items = [e | {"protected": e["package_name"] in protected} for e in catalog.values()]
    items.sort(key=lambda e: (e["protected"], e["system"], -(e["devices"]), e["package_name"]))
    return {"device_count": len(devices), "packages": items, "protected": sorted(protected)}


# ================================================================= students
class StudentIn(BaseModel):
    student_code: str
    display_name: str


class StudentPatch(BaseModel):
    display_name: Optional[str] = None
    status: Optional[str] = None
    reason: Optional[str] = None


class CardIn(BaseModel):
    raw_credential: Optional[str] = Field(default=None, max_length=128)
    from_event_id: Optional[str] = None
    credential_type: str = "UID_PROTOTYPE"


class MoveIn(BaseModel):
    zone_id: str
    reason: str
    confirm: bool = False


class CorrectionIn(BaseModel):
    action: str  # CHECKOUT | MOVE | RESEND
    zone_id: Optional[str] = None
    reason: str
    confirm: bool = False


@router.get("/students")
def list_students(
    q: Optional[str] = None,
    zone_id: Optional[str] = None,
    include_inactive: bool = False,
    ctx: AdminContext = Depends(any_admin),
    s: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    stmt = select(Student).order_by(Student.display_name)
    if not include_inactive:
        stmt = stmt.where(Student.status == "ACTIVE")
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Student.display_name.ilike(like), Student.student_code.ilike(like)))
    if zone_id:
        sub = select(PresenceSession.student_id).where(PresenceSession.zone_id == zone_id,
                                                       PresenceSession.ended_at.is_(None))
        stmt = stmt.where(Student.id.in_(sub))
    now = utcnow()
    return [ser.student_row(s, st, now) for st in s.scalars(stmt)]


@router.post("/students", status_code=201)
def create_student(body: StudentIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        st = enrollment.create_student(s, ctx.actor, body.student_code, body.display_name)
        return ser.student_row(s, st)


@router.get("/students/{student_id}")
def get_student(student_id: str, ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> dict[str, Any]:
    st = s.get(Student, student_id)
    if st is None:
        raise NotFound("STUDENT_NOT_FOUND", "Student not found")
    out = ser.student_row(s, st)
    names = ser.name_map(s)
    out["cards"] = [{"id": c.id, "fingerprint": c.fingerprint, "status": c.status, "type": c.credential_type,
                     "enrolled_at": iso(c.enrolled_at), "revoked_at": iso(c.revoked_at)}
                    for c in s.scalars(select(CardCredential).where(CardCredential.student_id == st.id)
                                       .order_by(CardCredential.enrolled_at.desc()))]
    out["devices"] = [ser.device_out(s, d, utcnow()) for d in s.scalars(
        select(Device).where(Device.student_id == st.id).order_by(Device.enrolled_at.desc()))]
    out["sessions"] = [{"id": p.id, "zone_name": p.zone.name, "entered_at": iso(p.entered_at),
                        "ended_at": iso(p.ended_at), "end_reason": p.end_reason, "source": p.source}
                       for p in s.scalars(select(PresenceSession).where(PresenceSession.student_id == st.id)
                                          .order_by(PresenceSession.entered_at.desc()).limit(50))]
    out["events"] = [ser.tap_out(e, names) for e in s.scalars(
        select(TapEvent).where(TapEvent.student_id == st.id).order_by(TapEvent.commit_seq.desc()).limit(50))]
    dev = commands.active_device(s, st.id)
    out["commands"] = [ser.command_out(c) for c in s.scalars(
        select(PolicyCommand).where(PolicyCommand.device_id == dev.id).order_by(PolicyCommand.sequence.desc())
        .limit(20))] if dev else []
    out["audit"] = [ser.audit_out(a) for a in s.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == st.id).order_by(AuditEvent.created_at.desc()).limit(50))]
    return out


@router.patch("/students/{student_id}")
def patch_student(student_id: str, body: StudentPatch, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        st = enrollment.update_student(s, ctx.actor, student_id, display_name=body.display_name,
                                       status=body.status, reason=body.reason)
        return ser.student_row(s, st)


@router.post("/students/{student_id}/cards", status_code=201)
def register_card(student_id: str, body: CardIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        enrollment.register_card(s, ctx.actor, student_id, raw_credential=body.raw_credential,
                                 from_event_id=body.from_event_id, credential_type=body.credential_type)
        return ser.student_row(s, s.get(Student, student_id))


@router.post("/cards/{card_id}/revoke")
def revoke_card(card_id: str, body: ReasonIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        c = enrollment.revoke_card(s, ctx.actor, card_id, body.reason)
        return ser.student_row(s, s.get(Student, c.student_id))


@router.get("/cards/unknown-recent")
def unknown_cards(reader_id: Optional[str] = None, minutes: int = 30, ctx: AdminContext = Depends(operator),
                  s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    """Recent unknown-card taps for 'tap the new card on a reader' enrollment.
    Only opaque fingerprints are shown, never raw UIDs."""
    stmt = (select(TapEvent).where(TapEvent.transition == Transition.REJECTED_UNKNOWN_CARD,
                                   TapEvent.received_at >= utcnow() - timedelta(minutes=minutes))
            .order_by(TapEvent.received_at.desc()).limit(20))
    if reader_id:
        stmt = stmt.where(TapEvent.reader_id == reader_id)
    return [{"event_id": e.event_id, "reader_id": e.reader_id, "received_at": iso(e.received_at),
             "fingerprint": security.fingerprint(e.credential_ref or "")} for e in s.scalars(stmt)]


@router.post("/students/{student_id}/pairing-token", status_code=201)
def pairing_token(student_id: str, request: Request, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        tok, code = enrollment.create_pairing_token(s, ctx.actor, student_id)
        base = reachability.pairing_address(str(request.base_url))
        return {
            "token_id": tok.id,
            "pairing_code": code,  # shown once
            "expires_at": iso(tok.expires_at),
            # Payload for the enrollment QR scanned by the FocusTag app.
            "qr_payload": {"v": 1, "server": base, "code": code},
            # Encode this URI in the QR: the stock camera opens the FocusTag app with it.
            "enroll_uri": f"focustag://enroll?server={quote(base, safe='')}&code={code}",
            # Reasons a phone will not be able to use this address (shown by the dashboard).
            "server_warnings": reachability.address_warnings(base),
        }


@router.post("/devices/{device_id}/revoke")
def revoke_device(device_id: str, body: ReasonIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        d = enrollment.revoke_device(s, ctx.actor, device_id, body.reason)
        return ser.student_row(s, s.get(Student, d.student_id))


def _correction(s: Session, ctx: AdminContext, student_id: str, body: CorrectionIn) -> dict[str, Any]:
    action = body.action.upper()
    if action == "CHECKOUT":
        presence.manual_checkout(s, ctx.actor, student_id, body.reason)
    elif action == "MOVE":
        if not body.confirm:
            raise DomainError("CONFIRMATION_REQUIRED", "Manual move requires explicit confirmation")
        if not body.zone_id:
            raise DomainError("ZONE_REQUIRED", "zone_id is required for MOVE")
        presence.manual_move(s, ctx.actor, student_id, body.zone_id, body.reason)
    elif action == "RESEND":
        presence.resend_policy(s, ctx.actor, student_id, body.reason)
    else:
        raise DomainError("INVALID_ACTION", "action must be CHECKOUT, MOVE or RESEND")
    return ser.student_row(s, s.get(Student, student_id))


@router.post("/students/{student_id}/corrections")
def correction(student_id: str, body: CorrectionIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        return _correction(s, ctx, student_id, body)


@router.post("/students/{student_id}/checkout")
def checkout(student_id: str, body: ReasonIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        return _correction(s, ctx, student_id, CorrectionIn(action="CHECKOUT", reason=body.reason or ""))


@router.post("/students/{student_id}/move")
def move(student_id: str, body: MoveIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        return _correction(s, ctx, student_id, CorrectionIn(action="MOVE", zone_id=body.zone_id,
                                                            reason=body.reason, confirm=body.confirm))


@router.post("/students/{student_id}/resend-policy")
def resend(student_id: str, body: ReasonIn, ctx: AdminContext = Depends(operator)) -> dict[str, Any]:
    with write_tx() as s:
        return _correction(s, ctx, student_id, CorrectionIn(action="RESEND", reason=body.reason or "resend"))


# ================================================================= events / audit
@router.get("/events")
def events(
    kind: str = "tap",
    student_id: Optional[str] = None,
    zone_id: Optional[str] = None,
    reader_id: Optional[str] = None,
    result: Optional[str] = None,
    action: Optional[str] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ctx: AdminContext = Depends(any_admin),
    s: Session = Depends(get_session),
) -> dict[str, Any]:
    t_from, t_to = parse_ts(since), parse_ts(until)
    if kind == "audit":
        stmt = select(AuditEvent)
        if student_id:
            stmt = stmt.where(AuditEvent.entity_id == student_id)
        if action:
            stmt = stmt.where(AuditEvent.action == action)
        if t_from:
            stmt = stmt.where(AuditEvent.created_at >= t_from)
        if t_to:
            stmt = stmt.where(AuditEvent.created_at <= t_to)
        total = s.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = s.scalars(stmt.order_by(AuditEvent.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
        return {"total": total, "page": page, "page_size": page_size, "items": [ser.audit_out(a) for a in rows]}
    stmt = select(TapEvent)
    if student_id:
        stmt = stmt.where(TapEvent.student_id == student_id)
    if zone_id:
        stmt = stmt.where(TapEvent.zone_id == zone_id)
    if reader_id:
        stmt = stmt.where(TapEvent.reader_id == reader_id)
    if result:
        stmt = stmt.where(or_(TapEvent.result == result, TapEvent.transition == result))
    if t_from:
        stmt = stmt.where(TapEvent.received_at >= t_from)
    if t_to:
        stmt = stmt.where(TapEvent.received_at <= t_to)
    total = s.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = s.scalars(stmt.order_by(TapEvent.commit_seq.desc()).offset((page - 1) * page_size).limit(page_size))
    names = ser.name_map(s)
    return {"total": total, "page": page, "page_size": page_size, "items": [ser.tap_out(e, names) for e in rows]}


@router.get("/audit/export.csv")
def export_audit(ctx: AdminContext = Depends(super_admin)) -> StreamingResponse:
    with write_tx() as s:
        audit.record(s, ctx.actor, "AUDIT_EXPORTED")
        rows = list(s.scalars(select(AuditEvent).order_by(AuditEvent.created_at)))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["created_at", "actor_type", "actor", "action", "entity_type", "entity_id", "reason", "before", "after"])
        for a in rows:
            w.writerow([iso(a.created_at), a.actor_type, a.actor_name or a.actor_id or "", a.action,
                        a.entity_type or "", a.entity_id or "", a.reason or "", a.before_json or "", a.after_json or ""])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=focustag-audit.csv"})


# ================================================================= administration
class UserIn(BaseModel):
    username: str
    password: str = Field(min_length=10)
    role: str
    display_name: Optional[str] = None


class UserPatch(BaseModel):
    role: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=10)
    display_name: Optional[str] = None


@router.get("/users")
def list_users(ctx: AdminContext = Depends(super_admin), s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [ser.user_out(u) for u in s.scalars(select(AdminUser).order_by(AdminUser.username))]


@router.post("/users", status_code=201)
def create_user(body: UserIn, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    if body.role not in Role.ALL:
        raise DomainError("INVALID_ROLE", f"role must be one of {', '.join(Role.ALL)}")
    with write_tx() as s:
        if s.scalars(select(AdminUser).where(AdminUser.username == body.username.strip())).first():
            raise Conflict("USER_EXISTS", "Username already exists")
        u = AdminUser(username=body.username.strip(), password_hash=security.hash_password(body.password),
                      role=body.role, display_name=body.display_name)
        s.add(u)
        s.flush()
        audit.record(s, ctx.actor, "ADMIN_USER_CREATED", entity_type="admin_user", entity_id=u.id,
                     after={"username": u.username, "role": u.role})
        return ser.user_out(u)


@router.patch("/users/{user_id}")
def patch_user(user_id: str, body: UserPatch, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        u = s.get(AdminUser, user_id)
        if u is None:
            raise NotFound("USER_NOT_FOUND", "User not found")
        before = {"role": u.role, "active": u.active}
        if body.role is not None:
            if body.role not in Role.ALL:
                raise DomainError("INVALID_ROLE", "Invalid role")
            u.role = body.role
        if body.active is not None:
            if u.id == ctx.user.id and not body.active:
                raise DomainError("CANNOT_DEACTIVATE_SELF", "You cannot deactivate your own account")
            u.active = body.active
        if body.password:
            u.password_hash = security.hash_password(body.password)
        if body.display_name is not None:
            u.display_name = body.display_name
        s.flush()
        if u.role != Role.SUPER_ADMIN or not u.active:
            remaining = s.scalars(select(AdminUser).where(AdminUser.role == Role.SUPER_ADMIN,
                                                          AdminUser.active.is_(True),
                                                          AdminUser.username != "cloud-sync")).first()
            if remaining is None:
                raise DomainError("LAST_SUPER_ADMIN", "At least one active Super Admin is required")
        audit.record(s, ctx.actor, "ADMIN_USER_UPDATED", entity_type="admin_user", entity_id=u.id, before=before,
                     after={"role": u.role, "active": u.active, "password_changed": bool(body.password)})
        return ser.user_out(u)


@router.get("/config")
def get_config(ctx: AdminContext = Depends(any_admin), s: Session = Depends(get_session)) -> dict[str, Any]:
    return config_service.get_all(s)


class ConfigPatch(BaseModel):
    values: dict[str, Any]
    reason: Optional[str] = None


@router.patch("/config")
def patch_config(body: ConfigPatch, ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        for key, value in body.values.items():
            typ = config_service.EDITABLE_KEYS.get(key)
            if typ is None:
                raise DomainError("CONFIG_NOT_EDITABLE", f"'{key}' is not editable")
            if typ is int:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise DomainError("INVALID_CONFIG", f"'{key}' must be an integer") from None
                if value < 1:
                    raise DomainError("INVALID_CONFIG", f"'{key}' must be positive")
            elif typ is list:
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise DomainError("INVALID_CONFIG", f"'{key}' must be a list of strings")
            elif not isinstance(value, typ):
                raise DomainError("INVALID_CONFIG", f"'{key}' has the wrong type")
            before, after = config_service.set_value(s, key, value, ctx.user.id)
            audit.record(s, ctx.actor, "CONFIG_CHANGED", entity_type="config", entity_id=key,
                         before={"value": before}, after={"value": after}, reason=body.reason)
        mark_dashboard(s, "config")
        return config_service.get_all(s)


@router.get("/backups")
def backups(ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    return backup.status()


@router.post("/backups/run")
def run_backup(ctx: AdminContext = Depends(super_admin)) -> dict[str, Any]:
    with write_tx() as s:
        keep = int(config_service.get(s, "backup_keep_days"))
    res = backup.run_backup(keep)
    with write_tx() as s:
        audit.record(s, ctx.actor, "BACKUP_CREATED", after=res)
    return res | {"status": backup.status()}


# ================================================================= live feed
@router.websocket("/live")
async def live(ws: WebSocket) -> None:
    from starlette.concurrency import run_in_threadpool

    def check() -> bool:
        s = db.session()
        try:
            return load_admin_session(s, ws.cookies.get(SESSION_COOKIE)) is not None
        finally:
            s.close()

    if not await run_in_threadpool(check):
        await ws.close(code=4401)
        return
    await ws.accept()
    dashboard_hub.sockets.add(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive pings from the browser
    except WebSocketDisconnect:
        pass
    finally:
        dashboard_hub.sockets.discard(ws)
