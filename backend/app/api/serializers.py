"""Read models for the dashboard. Presence and enforcement are separate fields."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    AdminUser,
    AuditEvent,
    Device,
    PolicyCommand,
    PolicyVersion,
    PresenceSession,
    Reader,
    Student,
    TapEvent,
    Zone,
    utcnow,
)
from ..services import commands, enrollment, policy, status
from ..services.time_utils import iso


def last_closed_session(s: Session, student_id: str) -> PresenceSession | None:
    return s.scalars(
        select(PresenceSession)
        .where(PresenceSession.student_id == student_id, PresenceSession.ended_at.is_not(None))
        .order_by(PresenceSession.ended_at.desc())
    ).first()


def device_out(s: Session, d: Device | None, now: datetime) -> dict[str, Any] | None:
    if d is None:
        return None
    latest = commands.latest_command(s, d.id)
    conn = status.device_connectivity(s, d, now)
    return {
        "id": d.id,
        "status": d.status,
        "model": d.model,
        "manufacturer": d.manufacturer,
        "android_version": d.android_version,
        "sdk_int": d.sdk_int,
        "app_version": d.app_version,
        "enforcement_mode": d.enforcement_mode,
        "enforcement_capable": d.enforcement_capable,
        "enforcement_issue": d.enforcement_issue,
        "device_owner": d.device_owner_confirmed,
        "connectivity": conn,
        "last_seen_at": iso(d.last_seen_at),
        "last_applied_sequence": d.last_applied_sequence,
        "enrolled_at": iso(d.enrolled_at),
        "inventory_count": len(d.inventory or []),
        "inventory_at": iso(d.inventory_at),
        "enforcement": {
            "status": status.enforcement_status(s, d, latest, conn),
            "desired_sequence": latest.sequence if latest else None,
            "desired_policy_id": latest.policy_id if latest else None,
            "desired_policy_version": latest.policy_version if latest else None,
            "desired_zone_name": latest.zone_name if latest else None,
            "desired_packages": latest.desired_packages if latest else [],
            "issued_at": iso(latest.issued_at) if latest else None,
            "acknowledged_at": iso(latest.acknowledged_at) if latest else None,
            "failed_packages": status.failed_packages(latest),
        },
    }


def student_row(s: Session, st: Student, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    sess = s.scalars(
        select(PresenceSession).where(PresenceSession.student_id == st.id, PresenceSession.ended_at.is_(None))
    ).first()
    closed = last_closed_session(s, st.id) if sess is None else None
    card = enrollment.active_card(s, st.id)
    dev = commands.active_device(s, st.id)
    desired = policy.desired_for_zone(s, sess.zone if sess else None)
    return {
        "id": st.id,
        "student_code": st.student_code,
        "display_name": st.display_name,
        "status": st.status,
        "presence": {
            "status": status.presence_status(s, sess, closed, now),
            # Always "last tap-confirmed zone": not GPS / continuous tracking (PRD 6.3).
            "zone": {"id": sess.zone.id, "name": sess.zone.name} if sess else None,
            "since": iso(sess.entered_at) if sess else None,
            "last_tap_at": iso(sess.last_tap_at) if sess else None,
            "source": sess.source if sess else None,
            "last_zone_name": closed.zone.name if closed else None,
            "ended_at": iso(closed.ended_at) if closed else None,
            "end_reason": closed.end_reason if closed else None,
        },
        "desired_policy": {
            "policy_id": desired.policy_id,
            "version": desired.policy_version,
            "packages": desired.packages,
        },
        "card": {"id": card.id, "fingerprint": card.fingerprint, "type": card.credential_type,
                 "enrolled_at": iso(card.enrolled_at)} if card else None,
        "device": device_out(s, dev, now),
        "enrollment_complete": bool(st.status == "ACTIVE" and card and dev and dev.enforcement_capable),
    }


def reader_out(s: Session, r: Reader, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    return {
        "id": r.id,
        "label": r.label,
        "zone": {"id": r.zone.id, "name": r.zone.name} if r.zone else None,
        "status": r.status,
        "health": status.reader_health(s, r, now),
        "firmware_version": r.firmware_version,
        "hardware_revision": r.hardware_revision,
        "last_seen_at": iso(r.last_seen_at),
        "last_event_at": iso(r.last_event_at),
        "nfc_ok": r.nfc_ok,
        "clock_skew_seconds": r.clock_skew_seconds,
        "heartbeat": r.last_heartbeat,
        "created_at": iso(r.created_at),
        "revoked_at": iso(r.revoked_at),
    }


def version_out(pv: PolicyVersion | None) -> dict[str, Any] | None:
    if pv is None:
        return None
    return {
        "id": pv.id,
        "version": pv.version,
        "status": pv.status,
        "notes": pv.notes,
        "packages": [{"package_name": p.package_name, "display_name": p.display_name} for p in pv.packages],
        "created_at": iso(pv.created_at),
        "published_at": iso(pv.published_at),
    }


def zone_out(s: Session, z: Zone, now: datetime | None = None, with_count: bool = True) -> dict[str, Any]:
    now = now or utcnow()
    reader = s.scalars(select(Reader).where(Reader.zone_id == z.id, Reader.status == "ACTIVE")).first()
    pv = policy.published_version(s, z.policy_id)
    out: dict[str, Any] = {
        "id": z.id,
        "zone_code": z.zone_code,
        "name": z.name,
        "description": z.description,
        "location_label": z.location_label,
        "active": z.active,
        "policy": {
            "id": z.policy_id,
            "name": z.policy.name if z.policy else None,
            "published_version": pv.version if pv else None,
            "package_count": len(pv.packages) if pv else 0,
        } if z.policy_id else None,
        "reader": reader_out(s, reader, now) if reader else None,
    }
    if with_count:
        out["active_students"] = len(list(s.scalars(
            select(PresenceSession.id).where(PresenceSession.zone_id == z.id, PresenceSession.ended_at.is_(None))
        )))
    return out


def tap_out(ev: TapEvent, names: dict[str, str]) -> dict[str, Any]:
    return {
        "kind": "TAP",
        "id": ev.id,
        "event_id": ev.event_id,
        "commit_seq": ev.commit_seq,
        "received_at": iso(ev.received_at),
        "reader_time": iso(ev.reader_time),
        "reader_id": ev.reader_id,
        "student_id": ev.student_id,
        "student_name": names.get(ev.student_id or "", None),
        "zone_id": ev.zone_id,
        "zone_name": names.get(ev.zone_id or "", None),
        "from_zone_name": names.get(ev.from_zone_id or "", None),
        "result": ev.result,
        "transition": ev.transition,
        "reason": ev.reason,
        "offline_queued": ev.offline_queued,
        "command_id": ev.command_id,
        "policy_id": ev.policy_id,
        "policy_version": ev.policy_version,
    }


def audit_out(a: AuditEvent) -> dict[str, Any]:
    return {
        "kind": "AUDIT",
        "id": a.id,
        "created_at": iso(a.created_at),
        "actor_type": a.actor_type,
        "actor_id": a.actor_id,
        "actor_name": a.actor_name,
        "action": a.action,
        "entity_type": a.entity_type,
        "entity_id": a.entity_id,
        "before": a.before_json,
        "after": a.after_json,
        "reason": a.reason,
    }


def command_out(c: PolicyCommand) -> dict[str, Any]:
    return {
        "id": c.id,
        "sequence": c.sequence,
        "trigger": c.trigger,
        "status": c.status,
        "timed_out": c.timed_out,
        "zone_name": c.zone_name,
        "policy_id": c.policy_id,
        "policy_version": c.policy_version,
        "desired_packages": c.desired_packages,
        "issued_at": iso(c.issued_at),
        "delivered_at": iso(c.delivered_at),
        "acknowledged_at": iso(c.acknowledged_at),
        "result": c.result,
    }


def user_out(u: AdminUser) -> dict[str, Any]:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role,
        "active": u.active,
        "created_at": iso(u.created_at),
        "last_login_at": iso(u.last_login_at),
    }


def name_map(s: Session) -> dict[str, str]:
    names = {st.id: st.display_name for st in s.scalars(select(Student))}
    names.update({z.id: z.name for z in s.scalars(select(Zone))})
    return names
