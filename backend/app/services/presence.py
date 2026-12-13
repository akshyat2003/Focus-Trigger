"""Zone state machine: tap processing, manual corrections and expiry
(PRD section 6, 5.5, 12.4)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import security
from ..models import (
    CardCredential,
    CredentialStatus,
    EndReason,
    PolicyCommand,
    PresenceSession,
    Reader,
    ReaderStatus,
    SessionSource,
    Student,
    StudentStatus,
    TapEvent,
    TapResult,
    Transition,
    Zone,
    utcnow,
)
from . import audit, commands, config_service
from .audit import Actor
from .errors import Conflict, DomainError, NotFound
from .notify import mark_dashboard
from .time_utils import iso, parse_ts


@dataclass
class TapInput:
    event_id: str
    credential: str
    reader_time: str | None = None
    firmware_version: str | None = None
    counter: int | None = None
    boot_id: str | None = None
    offline_queued: bool = False


@dataclass
class TapOutcome:
    event: TapEvent
    is_retry: bool = False
    zone: Zone | None = None
    extra: dict[str, Any] = field(default_factory=dict)


MESSAGES = {
    Transition.CHECK_IN: "Check-in accepted. Policy update queued.",
    Transition.CHECK_OUT: "Check-out accepted. Zone restrictions will be released.",
    Transition.TRANSFER: "Transfer accepted. New zone policy queued.",
    Transition.DUPLICATE: "Duplicate presentation ignored.",
    Transition.REJECTED_UNKNOWN_CARD: "Card not recognised.",
    Transition.REJECTED_INACTIVE_STUDENT: "Student record is not active.",
    Transition.REJECTED_READER: "Reader is not registered to an active zone.",
    Transition.STALE_OFFLINE_EVENT: "Offline tap recorded for audit only. Not confirmed.",
}


def open_session(s: Session, student_id: str) -> PresenceSession | None:
    return s.scalars(
        select(PresenceSession).where(PresenceSession.student_id == student_id, PresenceSession.ended_at.is_(None))
    ).first()


def _next_commit_seq(s: Session) -> int:
    return (s.scalar(select(func.max(TapEvent.commit_seq))) or 0) + 1


def process_tap(s: Session, reader: Reader, inp: TapInput) -> TapOutcome:
    """Single serialised transaction for one presentation (PRD 6.2, 10.3).

    Caller must hold the global write lock (use db.write_tx)."""
    now = utcnow()

    # 1) Idempotency: same event_id => return the stored terminal outcome (AT-10).
    prior = s.scalars(select(TapEvent).where(TapEvent.event_id == inp.event_id)).first()
    if prior is not None:
        if prior.reader_id != reader.id:
            raise Conflict("EVENT_ID_READER_MISMATCH", "event_id was already used by a different reader")
        return TapOutcome(prior, is_retry=True, zone=s.get(Zone, prior.zone_id) if prior.zone_id else None)

    reader_time = parse_ts(inp.reader_time)
    cred_ref = security.credential_ref_for(inp.credential) if inp.credential else None
    ev = TapEvent(
        event_id=inp.event_id,
        commit_seq=_next_commit_seq(s),
        reader_id=reader.id,
        credential_ref=cred_ref,
        zone_id=reader.zone_id,
        reader_counter=inp.counter,
        reader_boot_id=inp.boot_id,
        reader_time=reader_time,
        firmware_version=inp.firmware_version,
        offline_queued=bool(inp.offline_queued),
        received_at=now,
        result=TapResult.REJECTED,
        transition=Transition.REJECTED_READER,
    )
    reader.last_event_at = now
    if inp.firmware_version:
        reader.firmware_version = inp.firmware_version
    mark_dashboard(s, "events", "readers")

    def finish(result: str, transition: str, reason: str | None = None) -> TapOutcome:
        ev.result, ev.transition, ev.reason = result, transition, reason
        ev.message = MESSAGES.get(transition)
        s.add(ev)
        s.flush()
        return TapOutcome(ev, zone=zone)

    # 2) Reader must be active and bound to an active zone. Zone comes only
    #    from the server-side mapping (ADR-001, PRD 13.1).
    zone = s.get(Zone, reader.zone_id) if reader.zone_id else None
    if reader.status != ReaderStatus.ACTIVE or zone is None or not zone.active:
        ev.zone_id = None
        return finish(TapResult.REJECTED, Transition.REJECTED_READER, "READER_NOT_BOUND_TO_ACTIVE_ZONE")

    # 3) Offline / replay classification happens before any state mutation
    #    (ADR-005, PRD 6.4, 9.4, AT-11, AT-31).
    offline_reason = None
    if inp.offline_queued:
        offline_reason = "READER_OFFLINE_QUEUE"
    elif reader_time is not None:
        skew = reader.clock_skew_seconds or 0.0  # server_now - reader_clock, from heartbeats
        corrected = reader_time + timedelta(seconds=skew)
        max_age = int(config_service.get(s, "offline_event_max_age_seconds"))
        if (now - corrected).total_seconds() > max_age:
            offline_reason = "EVENT_TOO_OLD"
    if offline_reason is None and inp.counter is not None:
        if inp.boot_id and reader.boot_id == inp.boot_id and reader.last_counter is not None:
            if inp.counter <= reader.last_counter:
                offline_reason = "COUNTER_REGRESSION"
    if inp.counter is not None:
        if inp.boot_id and reader.boot_id != inp.boot_id:
            reader.boot_id, reader.last_counter = inp.boot_id, inp.counter
        elif reader.last_counter is None or inp.counter > reader.last_counter:
            reader.last_counter = inp.counter

    # 4) Resolve credential -> student (FR-02).
    card = s.scalars(select(CardCredential).where(CardCredential.credential_ref == cred_ref)).first() if cred_ref else None
    if card is not None:
        ev.student_id = card.student_id

    if offline_reason:
        return finish(TapResult.OFFLINE_REPLAY_AUDIT_ONLY, Transition.STALE_OFFLINE_EVENT, offline_reason)
    if card is None:
        return finish(TapResult.REJECTED, Transition.REJECTED_UNKNOWN_CARD, "UNKNOWN_CARD")
    if card.status != CredentialStatus.ACTIVE:
        return finish(TapResult.REJECTED, Transition.REJECTED_UNKNOWN_CARD, "CARD_REVOKED")
    student = s.get(Student, card.student_id)
    if student is None or student.status != StudentStatus.ACTIVE:
        return finish(TapResult.REJECTED, Transition.REJECTED_INACTIVE_STUDENT, "STUDENT_INACTIVE")

    # 5) Server duplicate guard: same card + same reader within N seconds of an
    #    accepted event (PRD 6.2). Card must be removed and re-presented after it.
    guard = int(config_service.get(s, "duplicate_guard_seconds"))
    recent = s.scalars(
        select(TapEvent)
        .where(
            TapEvent.credential_ref == cred_ref,
            TapEvent.reader_id == reader.id,
            TapEvent.result == TapResult.ACCEPTED,
            TapEvent.received_at >= now - timedelta(seconds=guard),
        )
        .limit(1)
    ).first()
    if recent is not None:
        return finish(TapResult.DUPLICATE, Transition.DUPLICATE, "DUPLICATE_GUARD")

    # 6) State transition (ADR-004). One transaction updates the old session,
    #    new session, event outcome and desired command.
    current = open_session(s, student.id)
    ev.from_zone_id = current.zone_id if current else None
    if current is None:
        transition = Transition.CHECK_IN
        s.add(PresenceSession(student_id=student.id, zone_id=zone.id, entered_at=now, last_tap_at=now,
                              source=SessionSource.TAP, source_event_id=inp.event_id))
    elif current.zone_id == zone.id:
        transition = Transition.CHECK_OUT
        current.ended_at, current.end_reason, current.end_event_id = now, EndReason.CHECK_OUT, inp.event_id
        current.last_tap_at = now
    else:
        transition = Transition.TRANSFER
        current.ended_at, current.end_reason, current.end_event_id = now, EndReason.TRANSFER, inp.event_id
        s.flush()  # release the one-open-session index before opening the next
        s.add(PresenceSession(student_id=student.id, zone_id=zone.id, entered_at=now, last_tap_at=now,
                              source=SessionSource.TAP, source_event_id=inp.event_id))
    s.flush()

    cmd = commands.issue_for_student(s, student.id, trigger="TAP")
    if cmd is not None:
        ev.command_id = cmd.id
        ev.policy_id, ev.policy_version = cmd.policy_id, cmd.policy_version
    else:
        desired = commands.current_desired(s, student.id)
        ev.policy_id, ev.policy_version = desired.policy_id, desired.policy_version
    mark_dashboard(s, "presence")
    out = finish(TapResult.ACCEPTED, transition)
    if cmd is None:
        out.extra["warning"] = "NO_ACTIVE_DEVICE"
    return out


def tap_response(out: TapOutcome) -> dict[str, Any]:
    """Wire format returned to the reader (PRD 13.3)."""
    ev = out.event
    result = TapResult.DUPLICATE if out.is_retry else ev.result
    body: dict[str, Any] = {
        "event_id": ev.event_id,
        "result": result,
        "transition": Transition.DUPLICATE if out.is_retry else ev.transition,
        "student_ref": ev.student_id if ev.result == TapResult.ACCEPTED else None,
        "zone": {"id": out.zone.id, "name": out.zone.name} if out.zone else None,
        "policy": {"id": ev.policy_id, "version": ev.policy_version} if ev.policy_id else None,
        "command_id": ev.command_id,
        "message": ev.message,
        "reason": ev.reason,
        # Lets firmware show amber "accepted, phone enforcement pending" (PRD 9.6).
        "enforcement": "PENDING" if ev.command_id and ev.result == TapResult.ACCEPTED else None,
        "led": _led_for(result, ev),
    }
    if out.is_retry:
        body["original_result"] = ev.result
        body["original_transition"] = ev.transition
        body["message"] = "Event already processed."
    body.update(out.extra)
    return body


def _led_for(result: str, ev: TapEvent) -> str:
    if result == TapResult.ACCEPTED:
        return "AMBER" if ev.command_id else "GREEN"
    if result == TapResult.DUPLICATE:
        return "NEUTRAL"
    return "RED"


def record_heartbeat(s: Session, reader: Reader, payload: dict[str, Any]) -> None:
    now = utcnow()
    reader.last_seen_at = now
    if payload.get("firmware_version"):
        reader.firmware_version = str(payload["firmware_version"])[:32]
    if "nfc_ok" in payload:
        reader.nfc_ok = bool(payload["nfc_ok"])
    rt = parse_ts(payload.get("reader_time"))
    if rt is not None:
        reader.clock_skew_seconds = round((now - rt).total_seconds(), 3)
    safe = {k: payload.get(k) for k in ("uptime_s", "rssi", "nfc_ok", "queue_depth", "free_heap", "ip", "boot_id")}
    safe["reader_time"] = payload.get("reader_time")
    reader.last_heartbeat = safe
    mark_dashboard(s, "readers")


# ---------------------------------------------------------------- manual corrections
def _session_snapshot(sess: PresenceSession | None) -> dict[str, Any] | None:
    if sess is None:
        return {"zone_id": None}
    return {"zone_id": sess.zone_id, "session_id": sess.id, "source": sess.source, "entered_at": iso(sess.entered_at)}


def _require_reason(reason: str | None) -> str:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise DomainError("REASON_REQUIRED", "A correction reason is required")
    return reason


def _active_student(s: Session, student_id: str) -> Student:
    st = s.get(Student, student_id)
    if st is None:
        raise NotFound("STUDENT_NOT_FOUND", "Student not found")
    return st


def manual_checkout(s: Session, actor: Actor, student_id: str, reason: str | None) -> PolicyCommand | None:
    reason = _require_reason(reason)
    _active_student(s, student_id)
    sess = open_session(s, student_id)
    if sess is None:
        raise DomainError("NOT_CHECKED_IN", "Student has no active zone")
    before = _session_snapshot(sess)
    sess.ended_at, sess.end_reason = utcnow(), EndReason.MANUAL_CHECKOUT
    s.flush()
    cmd = commands.issue_for_student(s, student_id, trigger="MANUAL")
    audit.record(s, actor, "MANUAL_CHECKOUT", entity_type="student", entity_id=student_id, before=before,
                 after={"zone_id": None, "command_id": cmd.id if cmd else None}, reason=reason)
    mark_dashboard(s, "presence")
    return cmd


def manual_move(s: Session, actor: Actor, student_id: str, zone_id: str, reason: str | None) -> PolicyCommand | None:
    reason = _require_reason(reason)
    st = _active_student(s, student_id)
    if st.status != StudentStatus.ACTIVE:
        raise DomainError("STUDENT_INACTIVE", "Cannot move an inactive student")
    zone = s.get(Zone, zone_id)
    if zone is None or not zone.active:
        raise NotFound("ZONE_NOT_FOUND", "Target zone not found or inactive")
    now = utcnow()
    sess = open_session(s, student_id)
    before = _session_snapshot(sess)
    if sess is not None:
        if sess.zone_id == zone_id and sess.source == SessionSource.MANUAL:
            raise DomainError("ALREADY_IN_ZONE", "Student is already manually placed in that zone")
        sess.ended_at, sess.end_reason = now, EndReason.MANUAL_MOVE
        s.flush()
    new = PresenceSession(student_id=student_id, zone_id=zone_id, entered_at=now, last_tap_at=now,
                          source=SessionSource.MANUAL)
    s.add(new)
    s.flush()
    cmd = commands.issue_for_student(s, student_id, trigger="MANUAL")
    audit.record(s, actor, "MANUAL_MOVE", entity_type="student", entity_id=student_id, before=before,
                 after=_session_snapshot(new) | {"command_id": cmd.id if cmd else None}, reason=reason)
    mark_dashboard(s, "presence")
    return cmd


def resend_policy(s: Session, actor: Actor, student_id: str, reason: str | None) -> PolicyCommand:
    _active_student(s, student_id)
    device = commands.active_device(s, student_id)
    if device is None:
        raise DomainError("NO_ACTIVE_DEVICE", "Student has no active enrolled device")
    cmd = commands.issue_for_device(s, device, trigger="RESEND")
    audit.record(s, actor, "POLICY_RESENT", entity_type="student", entity_id=student_id,
                 after={"command_id": cmd.id, "sequence": cmd.sequence}, reason=(reason or "").strip() or None)
    return cmd


def end_session_for_deactivation(s: Session, actor: Actor, student_id: str) -> None:
    sess = open_session(s, student_id)
    if sess is not None:
        sess.ended_at, sess.end_reason = utcnow(), EndReason.STUDENT_DEACTIVATED
        s.flush()
        commands.issue_for_student(s, student_id, trigger="MANUAL")
        mark_dashboard(s, "presence")


def expire_sessions(s: Session) -> int:
    """Idempotent hard-expiry job (PRD 6.3, AT-21, AT-27)."""
    hours = int(config_service.get(s, "presence_expire_after_hours"))
    cutoff = utcnow() - timedelta(hours=hours)
    n = 0
    for sess in s.scalars(
        select(PresenceSession).where(PresenceSession.ended_at.is_(None), PresenceSession.last_tap_at < cutoff)
    ):
        before = _session_snapshot(sess)
        sess.ended_at, sess.end_reason = utcnow(), EndReason.AUTO_EXPIRY
        s.flush()
        cmd = commands.issue_for_student(s, sess.student_id, trigger="EXPIRY")
        audit.record(s, audit.SYSTEM, "SESSION_EXPIRED", entity_type="student", entity_id=sess.student_id,
                     before=before, after={"zone_id": None, "command_id": cmd.id if cmd else None},
                     reason="AUTO_EXPIRY")
        n += 1
    if n:
        mark_dashboard(s, "presence")
    return n
