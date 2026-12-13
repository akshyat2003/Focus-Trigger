"""Students, cards, pairing tokens and device enrollment (PRD 5.1, 12.4)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import security
from ..models import (
    CardCredential,
    CredentialStatus,
    Device,
    DeviceStatus,
    PairingToken,
    Student,
    StudentStatus,
    TapEvent,
    Transition,
    utcnow,
)
from . import audit, commands, config_service, presence
from .audit import Actor
from .errors import Conflict, DomainError, NotFound
from .notify import mark_dashboard


def create_student(s: Session, actor: Actor, student_code: str, display_name: str) -> Student:
    code, name = student_code.strip(), display_name.strip()
    if not code or not name:
        raise DomainError("INVALID_STUDENT", "student_code and display_name are required")
    if s.scalars(select(Student).where(Student.student_code == code)).first():
        raise Conflict("STUDENT_EXISTS", f"Student code '{code}' already exists")
    st = Student(student_code=code, display_name=name)
    s.add(st)
    s.flush()
    audit.record(s, actor, "STUDENT_CREATED", entity_type="student", entity_id=st.id,
                 after={"student_code": code, "display_name": name})
    mark_dashboard(s, "students")
    return st


def update_student(s: Session, actor: Actor, student_id: str, *, display_name: str | None = None,
                   status: str | None = None, reason: str | None = None) -> Student:
    st = s.get(Student, student_id)
    if st is None:
        raise NotFound("STUDENT_NOT_FOUND", "Student not found")
    before = {"display_name": st.display_name, "status": st.status}
    if display_name is not None:
        st.display_name = display_name.strip()
    if status is not None:
        if status not in (StudentStatus.ACTIVE, StudentStatus.INACTIVE):
            raise DomainError("INVALID_STATUS", "status must be ACTIVE or INACTIVE")
        if status != st.status and status == StudentStatus.INACTIVE:
            presence.end_session_for_deactivation(s, actor, st.id)
        st.status = status
    s.flush()
    audit.record(s, actor, "STUDENT_UPDATED", entity_type="student", entity_id=st.id, before=before,
                 after={"display_name": st.display_name, "status": st.status}, reason=reason)
    mark_dashboard(s, "students")
    return st


def active_card(s: Session, student_id: str) -> CardCredential | None:
    return s.scalars(
        select(CardCredential).where(CardCredential.student_id == student_id,
                                     CardCredential.status == CredentialStatus.ACTIVE)
    ).first()


def register_card(s: Session, actor: Actor, student_id: str, *, raw_credential: str | None = None,
                  from_event_id: str | None = None, credential_type: str = "UID_PROTOTYPE") -> CardCredential:
    """Bind a card either from a typed/scanned raw value or from a recent
    REJECTED_UNKNOWN_CARD tap (so admins never handle raw UIDs)."""
    st = s.get(Student, student_id)
    if st is None:
        raise NotFound("STUDENT_NOT_FOUND", "Student not found")
    if active_card(s, student_id):
        raise Conflict("CARD_ALREADY_ACTIVE", "Student already has an active card; revoke it first")
    if from_event_id:
        ev = s.scalars(select(TapEvent).where(TapEvent.event_id == from_event_id)).first()
        if ev is None or ev.transition != Transition.REJECTED_UNKNOWN_CARD or not ev.credential_ref:
            raise DomainError("INVALID_CAPTURE_EVENT", "Event is not an unknown-card presentation")
        ref = ev.credential_ref
    elif raw_credential and raw_credential.strip():
        ref = security.credential_ref_for(raw_credential)
    else:
        raise DomainError("CREDENTIAL_REQUIRED", "Provide raw_credential or from_event_id")
    existing = s.scalars(select(CardCredential).where(CardCredential.credential_ref == ref)).first()
    if existing is not None:
        raise Conflict("CARD_IN_USE", "This card is already registered (active or revoked). Use a new card.")
    card = CardCredential(student_id=student_id, credential_ref=ref, fingerprint=security.fingerprint(ref),
                          credential_type=credential_type)
    s.add(card)
    s.flush()
    audit.record(s, actor, "CARD_REGISTERED", entity_type="student", entity_id=student_id,
                 after={"card_id": card.id, "fingerprint": card.fingerprint, "credential_type": credential_type})
    mark_dashboard(s, "students")
    return card


def revoke_card(s: Session, actor: Actor, card_id: str, reason: str | None) -> CardCredential:
    card = s.get(CardCredential, card_id)
    if card is None:
        raise NotFound("CARD_NOT_FOUND", "Card not found")
    if card.status == CredentialStatus.REVOKED:
        return card
    card.status, card.revoked_at = CredentialStatus.REVOKED, utcnow()
    audit.record(s, actor, "CARD_REVOKED", entity_type="student", entity_id=card.student_id,
                 before={"card_id": card.id, "status": "ACTIVE"}, after={"card_id": card.id, "status": "REVOKED"},
                 reason=reason)
    mark_dashboard(s, "students")
    return card


def create_pairing_token(s: Session, actor: Actor, student_id: str) -> tuple[PairingToken, str]:
    st = s.get(Student, student_id)
    if st is None:
        raise NotFound("STUDENT_NOT_FOUND", "Student not found")
    if st.status != StudentStatus.ACTIVE:
        raise DomainError("STUDENT_INACTIVE", "Student is not active")
    if commands.active_device(s, student_id):
        raise Conflict("DEVICE_ALREADY_ACTIVE", "Student already has an active device; revoke it first")
    # Single outstanding token per student.
    now = utcnow()
    for t in s.scalars(select(PairingToken).where(PairingToken.student_id == student_id,
                                                  PairingToken.used_at.is_(None),
                                                  PairingToken.revoked_at.is_(None))):
        t.revoked_at = now
    code = security.new_pairing_code()
    ttl = int(config_service.get(s, "pairing_token_ttl_minutes"))
    tok = PairingToken(student_id=student_id, token_hash=security.hash_token(code), created_by=actor.id,
                       expires_at=now + timedelta(minutes=ttl))
    s.add(tok)
    s.flush()
    audit.record(s, actor, "PAIRING_TOKEN_CREATED", entity_type="student", entity_id=student_id,
                 after={"token_id": tok.id, "expires_at": tok.expires_at.isoformat()})
    return tok, code


def claim_device(s: Session, code: str, info: dict[str, Any]) -> tuple[Device, str]:
    """Redeem a single-use pairing code and bind the managed phone (PRD 5.1 step 5)."""
    now = utcnow()
    tok = s.scalars(select(PairingToken).where(PairingToken.token_hash == security.hash_token(code.strip().upper()))).first()
    if tok is None or tok.used_at or tok.revoked_at or tok.expires_at < now:
        raise DomainError("INVALID_PAIRING_TOKEN", "Pairing code is invalid, expired or already used", 401)
    st = s.get(Student, tok.student_id)
    if st is None or st.status != StudentStatus.ACTIVE:
        raise DomainError("STUDENT_INACTIVE", "Student is not active", 403)
    if commands.active_device(s, st.id):
        raise Conflict("DEVICE_ALREADY_ACTIVE", "Student already has an active device")
    device_token = security.new_token(32)
    dev = Device(
        student_id=st.id,
        token_hash=security.hash_token(device_token),
        model=(info.get("model") or None),
        manufacturer=(info.get("manufacturer") or None),
        android_version=(info.get("android_version") or None),
        sdk_int=info.get("sdk_int"),
        app_version=(info.get("app_version") or None),
        last_seen_at=now,
    )
    commands.apply_capability(dev, info)
    s.add(dev)
    s.flush()
    tok.used_at, tok.device_id = now, dev.id
    audit.record(s, Actor("DEVICE", dev.id, info.get("model")), "DEVICE_ENROLLED", entity_type="student",
                 entity_id=st.id, after={"device_id": dev.id, "enforcement_mode": dev.enforcement_mode,
                                         "enforcement_capable": dev.enforcement_capable,
                                         "model": dev.model, "android_version": dev.android_version})
    # Baseline desired state so the dashboard never shows an unknown device state.
    commands.issue_for_device(s, dev, trigger="ENROLL")
    mark_dashboard(s, "students", "devices")
    return dev, device_token


def revoke_device(s: Session, actor: Actor, device_id: str, reason: str | None) -> Device:
    dev = s.get(Device, device_id)
    if dev is None:
        raise NotFound("DEVICE_NOT_FOUND", "Device not found")
    if dev.status == DeviceStatus.REVOKED:
        return dev
    dev.status, dev.revoked_at = DeviceStatus.REVOKED, utcnow()
    audit.record(s, actor, "DEVICE_REVOKED", entity_type="student", entity_id=dev.student_id,
                 before={"device_id": dev.id, "status": "ACTIVE"},
                 after={"device_id": dev.id, "status": "REVOKED",
                        "note": "An offline phone cannot receive a release command after revocation."},
                 reason=reason)
    mark_dashboard(s, "students", "devices")
    s.info.setdefault("disconnect_devices", set()).add(dev.id)
    return dev


def record_inventory(s: Session, dev: Device, packages: list[dict[str, Any]]) -> int:
    clean = []
    for p in packages[:2000]:
        name = str(p.get("package_name") or p.get("package") or "").strip()
        if not name:
            continue
        clean.append({
            "package_name": name[:255],
            "label": (str(p.get("label") or "")[:200] or None),
            "system": bool(p.get("system", False)),
            "suspendable": bool(p.get("suspendable", True)),
        })
    dev.inventory, dev.inventory_at, dev.last_seen_at = clean, utcnow(), utcnow()
    mark_dashboard(s, "devices")
    return len(clean)
