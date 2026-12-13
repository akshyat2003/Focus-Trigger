"""Durable per-device desired-state commands and acknowledgements
(PRD 7.4, 7.6, 13.4, 13.5)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import security
from ..models import (
    CommandStatus,
    Device,
    DeviceStatus,
    PolicyAcknowledgement,
    PolicyCommand,
    PresenceSession,
    utcnow,
)
from . import config_service
from .errors import DomainError, NotFound
from .notify import mark_dashboard, mark_device
from .policy import NO_ZONE, DesiredState, desired_for_zone

ACK_STATUSES = {"APPLIED", "PARTIAL", "FAILED", "UNAVAILABLE", "ENFORCEMENT_UNAVAILABLE"}


def active_device(s: Session, student_id: str) -> Device | None:
    return s.scalars(
        select(Device).where(Device.student_id == student_id, Device.status == DeviceStatus.ACTIVE)
    ).first()


def latest_command(s: Session, device_id: str) -> PolicyCommand | None:
    return s.scalars(
        select(PolicyCommand).where(PolicyCommand.device_id == device_id).order_by(PolicyCommand.sequence.desc())
    ).first()


def current_desired(s: Session, student_id: str) -> DesiredState:
    sess = s.scalars(
        select(PresenceSession).where(PresenceSession.student_id == student_id, PresenceSession.ended_at.is_(None))
    ).first()
    return desired_for_zone(s, sess.zone if sess else None)


def _issue(s: Session, device: Device, desired: DesiredState, trigger: str, min_sequence: int = 0) -> PolicyCommand:
    max_seq = s.scalar(select(func.max(PolicyCommand.sequence)).where(PolicyCommand.device_id == device.id)) or 0
    seq = max(max_seq, device.last_applied_sequence or 0, min_sequence) + 1
    epoch = int(config_service.get(s, "server_epoch"))
    now = utcnow()
    issued_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    # Only the latest desired state matters; older un-acked commands are history.
    for old in s.scalars(
        select(PolicyCommand).where(
            PolicyCommand.device_id == device.id,
            PolicyCommand.status.in_([CommandStatus.PENDING, CommandStatus.FAILED]),
            PolicyCommand.acknowledged_at.is_(None),
        )
    ):
        old.status = CommandStatus.SUPERSEDED

    cmd = PolicyCommand(
        device_id=device.id,
        sequence=seq,
        server_epoch=epoch,
        zone_id=desired.zone_id,
        zone_name=desired.zone_name,
        policy_id=desired.policy_id,
        policy_version=desired.policy_version,
        desired_packages=list(desired.packages),
        trigger=trigger,
        status=CommandStatus.PENDING,
        issued_at=now,
        signature="",
    )
    s.add(cmd)
    s.flush()  # assigns cmd.id
    cmd.signature = security.sign_command(
        security.canonical_command_string(
            command_id=cmd.id,
            device_id=device.id,
            sequence=seq,
            server_epoch=epoch,
            zone_id=desired.zone_id,
            policy_id=desired.policy_id,
            policy_version=desired.policy_version,
            desired_blocked_packages=desired.packages,
            issued_at=issued_at,
        )
    )
    s.flush()
    mark_device(s, device.id)
    mark_dashboard(s, "enforcement")
    return cmd


def issue_for_student(s: Session, student_id: str, trigger: str) -> PolicyCommand | None:
    """Recompute the full desired set for the student's current zone and persist
    it as the device's newest command. Returns None if no active device."""
    device = active_device(s, student_id)
    if device is None:
        return None
    return _issue(s, device, current_desired(s, student_id), trigger)


def issue_for_device(s: Session, device: Device, trigger: str, min_sequence: int = 0) -> PolicyCommand:
    return _issue(s, device, current_desired(s, device.student_id), trigger, min_sequence=min_sequence)


def command_payload(cmd: PolicyCommand) -> dict[str, Any]:
    """Wire format sent to the DPC (PRD 13.4)."""
    return {
        "type": "APPLY_POLICY",
        "command_id": cmd.id,
        "device_id": cmd.device_id,
        "sequence": cmd.sequence,
        "server_epoch": cmd.server_epoch,
        "zone_id": cmd.zone_id,
        "zone_name": cmd.zone_name,
        "policy_id": cmd.policy_id,
        "policy_version": cmd.policy_version,
        "desired_blocked_packages": sorted(cmd.desired_packages or []),
        "issued_at": cmd.issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": None,
        "signature": cmd.signature,
    }


def reconcile_on_hello(s: Session, device: Device, reported_sequence: int | None) -> PolicyCommand:
    """Device (re)connected. Return the single latest desired command.

    If the phone reports an applied sequence at/above the Pi's newest one
    (e.g. the Pi was restored from a backup), issue a fresh command above the
    phone's sequence so it is not rejected as old (PRD 10.5 restore, 15.5).
    """
    reported = int(reported_sequence or 0)
    latest = latest_command(s, device.id)
    if latest is None:
        return issue_for_device(s, device, "RECONCILE", min_sequence=reported)
    if reported > latest.sequence or (reported == latest.sequence and latest.acknowledged_at is None):
        # Phone is ahead of (or equal to an un-acked) Pi sequence: Pi lost
        # history. Re-issue current desired state above the phone's counter.
        return issue_for_device(s, device, "RECONCILE", min_sequence=reported)
    return latest


ENFORCEMENT_MODES = {"ACCESSIBILITY", "DEVICE_OWNER", "NONE"}


def apply_capability(device: Device, payload: dict[str, Any]) -> bool:
    """Update the device's enforcement capability from an ACK/heartbeat/enroll
    payload. Backward compatible with the PRD's device_owner-only contract."""
    device_owner = bool(payload.get("device_owner", False))
    mode = str(payload.get("enforcement_mode") or ("DEVICE_OWNER" if device_owner else "NONE")).upper()
    if mode not in ENFORCEMENT_MODES:
        mode = "NONE"
    capable = payload.get("enforcement_active")
    capable = device_owner if capable is None else bool(capable)
    if mode == "NONE":
        capable = False
    device.device_owner_confirmed = device_owner
    device.enforcement_mode = mode
    device.enforcement_capable = capable
    issue = payload.get("enforcement_issue")
    device.enforcement_issue = (str(issue)[:64] if issue else None) if not capable else None
    return capable


def _norm_status(raw: str) -> str:
    raw = (raw or "").upper()
    if raw == "ENFORCEMENT_UNAVAILABLE":
        return CommandStatus.UNAVAILABLE
    return raw


def process_ack(s: Session, device: Device, payload: dict[str, Any]) -> PolicyAcknowledgement:
    status = _norm_status(payload.get("overall_status", ""))
    if status not in {CommandStatus.APPLIED, CommandStatus.PARTIAL, CommandStatus.FAILED, CommandStatus.UNAVAILABLE}:
        raise DomainError("INVALID_ACK_STATUS", f"overall_status '{payload.get('overall_status')}' is not valid")
    try:
        sequence = int(payload["sequence"])
    except (KeyError, TypeError, ValueError):
        raise DomainError("INVALID_ACK", "sequence is required") from None
    cmd = s.get(PolicyCommand, payload.get("command_id") or "")
    if cmd is None or cmd.device_id != device.id or cmd.sequence != sequence:
        raise NotFound("UNKNOWN_COMMAND", "ACK does not match a command issued to this device")

    # Idempotent: the same ACK delivered twice (WS + HTTP retry) is stored once.
    existing = s.scalars(
        select(PolicyAcknowledgement).where(
            PolicyAcknowledgement.command_id == cmd.id, PolicyAcknowledgement.overall_status == status
        )
    ).first()
    if existing is not None:
        return existing

    failed = payload.get("failed_packages") or []
    not_installed = payload.get("not_installed_packages") or []
    applied = payload.get("applied_packages") or []
    device_owner = bool(payload.get("device_owner", False))
    capable = apply_capability(device, payload)
    applied_at_raw = payload.get("applied_at")
    from .time_utils import parse_ts  # noqa: PLC0415

    latest = latest_command(s, device.id)
    is_current = latest is not None and latest.id == cmd.id
    ack = PolicyAcknowledgement(
        command_id=cmd.id,
        device_id=device.id,
        sequence=sequence,
        overall_status=status,
        applied_packages=list(applied),
        not_installed_packages=list(not_installed),
        failed_packages=list(failed),
        device_owner=device_owner,
        applied_at=parse_ts(applied_at_raw) if applied_at_raw else None,
        disposition="CURRENT" if is_current else "STALE",
    )
    s.add(ack)

    now = utcnow()
    device.last_seen_at = now
    if status in {CommandStatus.APPLIED, CommandStatus.PARTIAL}:
        device.last_applied_sequence = max(device.last_applied_sequence or 0, sequence)

    result = {
        "overall_status": status,
        "applied_packages": applied,
        "not_installed_packages": not_installed,
        "failed_packages": failed,
        "device_owner": device_owner,
        "enforcement_mode": device.enforcement_mode,
        "enforcement_capable": capable,
    }
    if is_current:
        # A matching ACK for the latest desired sequence decides enforcement.
        # PRD 7.6: APPLIED only if every requested package succeeded.
        final = status
        if status == CommandStatus.APPLIED and (failed or not_installed):
            final = CommandStatus.PARTIAL
        if not capable:
            final = CommandStatus.UNAVAILABLE
        cmd.status = final
        cmd.acknowledged_at = now
        cmd.result = result
    else:
        # Stale ACK (AT-33): keep as history, never promote a newer command.
        cmd.result = result | {"stale_ack": True}
        if cmd.acknowledged_at is None:
            cmd.acknowledged_at = now
    mark_dashboard(s, "enforcement", "devices")
    return ack


def timeout_pending(s: Session) -> int:
    """PENDING -> FAILED after the ACK timeout; still redelivered on reconnect
    and still promotable by a late matching ACK (PRD 12.3, 15.4)."""
    timeout = int(config_service.get(s, "command_ack_timeout_seconds"))
    cutoff = utcnow() - timedelta(seconds=timeout)
    n = 0
    for cmd in s.scalars(
        select(PolicyCommand).where(PolicyCommand.status == CommandStatus.PENDING, PolicyCommand.issued_at < cutoff)
    ):
        cmd.status = CommandStatus.FAILED
        cmd.timed_out = True
        cmd.result = (cmd.result or {}) | {"reason": "ACK_TIMEOUT"}
        n += 1
    if n:
        mark_dashboard(s, "enforcement")
    return n
