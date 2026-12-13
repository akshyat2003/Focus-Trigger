"""Persistence model. Mirrors PRD section 14 / 14.2; invariants from 14.1 are
enforced with unique + partial unique indexes wherever SQLite allows."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class UTCDateTime(TypeDecorator):
    """Stores naive UTC, always returns tz-aware UTC (NFR-11)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: Optional[datetime], dialect):  # noqa: ANN001
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime passed to UTCDateTime")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: Optional[datetime], dialect):  # noqa: ANN001
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- enums (str)
class StudentStatus:
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class CredentialStatus:
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class DeviceStatus:
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class ReaderStatus:
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class PolicyVersionStatus:
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class SessionSource:
    TAP = "TAP"
    MANUAL = "MANUAL"


class EndReason:
    CHECK_OUT = "CHECK_OUT"
    TRANSFER = "TRANSFER"
    MANUAL_CHECKOUT = "MANUAL_CHECKOUT"
    MANUAL_MOVE = "MANUAL_MOVE"
    AUTO_EXPIRY = "AUTO_EXPIRY"
    STUDENT_DEACTIVATED = "STUDENT_DEACTIVATED"


class TapResult:
    ACCEPTED = "ACCEPTED"
    DUPLICATE = "DUPLICATE"
    REJECTED = "REJECTED"
    OFFLINE_REPLAY_AUDIT_ONLY = "OFFLINE_REPLAY_AUDIT_ONLY"


class Transition:
    CHECK_IN = "CHECK_IN"
    CHECK_OUT = "CHECK_OUT"
    TRANSFER = "TRANSFER"
    DUPLICATE = "DUPLICATE"
    REJECTED_UNKNOWN_CARD = "REJECTED_UNKNOWN_CARD"
    REJECTED_INACTIVE_STUDENT = "REJECTED_INACTIVE_STUDENT"
    REJECTED_READER = "REJECTED_READER"
    STALE_OFFLINE_EVENT = "STALE_OFFLINE_EVENT"


class CommandStatus:
    PENDING = "PENDING"
    APPLIED = "APPLIED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"
    SUPERSEDED = "SUPERSEDED"


class Role:
    SUPER_ADMIN = "SUPER_ADMIN"
    OPERATOR = "OPERATOR"
    VIEWER = "VIEWER"
    ALL = (SUPER_ADMIN, OPERATOR, VIEWER)


# ---------------------------------------------------------------- tables
class Student(Base):
    __tablename__ = "students"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    student_code: Mapped[str] = mapped_column(String(64), unique=True)  # institutional ref
    display_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default=StudentStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class CardCredential(Base):
    __tablename__ = "card_credentials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.id"))
    # HMAC(site pepper, raw UID). Raw UIDs are never stored or returned (PRD 9.3, 14.2).
    credential_ref: Mapped[str] = mapped_column(String(64), unique=True)
    credential_type: Mapped[str] = mapped_column(String(24), default="UID_PROTOTYPE")
    fingerprint: Mapped[str] = mapped_column(String(16))  # short display hint, not reversible
    status: Mapped[str] = mapped_column(String(16), default=CredentialStatus.ACTIVE)
    enrolled_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    student: Mapped[Student] = relationship()

    __table_args__ = (
        Index(
            "uq_one_active_card_per_student",
            "student_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
        ),
    )


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16), default=DeviceStatus.ACTIVE)
    device_owner_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    # ADR-009: ACCESSIBILITY (student phone, primary) or DEVICE_OWNER (managed phone).
    enforcement_mode: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    # True only while the phone reports it can actually block right now
    # (Accessibility service enabled, or Device Owner held).
    enforcement_capable: Mapped[bool] = mapped_column(Boolean, default=False)
    enforcement_issue: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    manufacturer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    android_version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    sdk_int: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    app_version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    last_applied_sequence: Mapped[int] = mapped_column(Integer, default=0)
    # Installed + suspendable package inventory reported by the DPC (PRD 7.3).
    inventory: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    inventory_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    enrolled_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    student: Mapped[Student] = relationship()

    __table_args__ = (
        Index(
            "uq_one_active_device_per_student",
            "student_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
        ),
    )


class PairingToken(Base):
    __tablename__ = "pairing_tokens"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    device_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)


class Policy(Base):
    """A policy lineage (e.g. "Classroom Focus"). Zones reference the lineage;
    the effective rule set is the single PUBLISHED version (PRD 7.5/7.6)."""

    __tablename__ = "policies"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    versions: Mapped[list["PolicyVersion"]] = relationship(
        back_populates="policy", order_by="PolicyVersion.version", cascade="all, delete-orphan"
    )


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.id"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=PolicyVersionStatus.DRAFT)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    published_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    published_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    policy: Mapped[Policy] = relationship(back_populates="versions")
    packages: Mapped[list["PolicyPackage"]] = relationship(
        cascade="all, delete-orphan", order_by="PolicyPackage.package_name"
    )

    __table_args__ = (
        UniqueConstraint("policy_id", "version"),
        Index(
            "uq_one_published_version",
            "policy_id",
            unique=True,
            sqlite_where=text("status = 'PUBLISHED'"),
        ),
        Index(
            "uq_one_draft_version",
            "policy_id",
            unique=True,
            sqlite_where=text("status = 'DRAFT'"),
        ),
    )


class PolicyPackage(Base):
    __tablename__ = "policy_packages"
    policy_version_id: Mapped[str] = mapped_column(ForeignKey("policy_versions.id"), primary_key=True)
    package_name: Mapped[str] = mapped_column(String(255), primary_key=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)


class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    zone_code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location_label: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    policy_id: Mapped[Optional[str]] = mapped_column(ForeignKey("policies.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    policy: Mapped[Optional[Policy]] = relationship()


class Reader(Base):
    __tablename__ = "readers"
    # Human-readable provisioned identity, e.g. "reader-classroom-01" (PRD 9.2).
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    zone_id: Mapped[Optional[str]] = mapped_column(ForeignKey("zones.id"), nullable=True)
    secret_hash: Mapped[str] = mapped_column(String(64))
    hardware_uid: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    hardware_revision: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    label: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=ReaderStatus.ACTIVE)
    firmware_version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    last_heartbeat: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    nfc_ok: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    last_event_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    # Replay/reset detection (PRD 9.6): counter is monotonic within one boot_id.
    boot_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_counter: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    clock_skew_seconds: Mapped[Optional[float]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    zone: Mapped[Optional[Zone]] = relationship()

    __table_args__ = (
        Index(
            "uq_one_active_reader_per_zone",
            "zone_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE' AND zone_id IS NOT NULL"),
        ),
    )


class TapEvent(Base):
    __tablename__ = "tap_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_id: Mapped[str] = mapped_column(String(64), unique=True)
    # Monotonic Pi commit order: the authoritative ordering for online events.
    commit_seq: Mapped[int] = mapped_column(Integer, index=True)
    reader_id: Mapped[Optional[str]] = mapped_column(ForeignKey("readers.id"), nullable=True)
    credential_ref: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    student_id: Mapped[Optional[str]] = mapped_column(ForeignKey("students.id"), nullable=True, index=True)
    zone_id: Mapped[Optional[str]] = mapped_column(ForeignKey("zones.id"), nullable=True)
    from_zone_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reader_counter: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reader_boot_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reader_time: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    firmware_version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    offline_queued: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    result: Mapped[str] = mapped_column(String(32))
    transition: Mapped[str] = mapped_column(String(32))
    reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    message: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    command_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    policy_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    policy_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class PresenceSession(Base):
    __tablename__ = "presence_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.id"), index=True)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"))
    entered_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_tap_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ended_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    end_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default=SessionSource.TAP)
    source_event_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    end_event_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    zone: Mapped[Zone] = relationship()

    __table_args__ = (
        Index(
            "uq_one_open_session_per_student",
            "student_id",
            unique=True,
            sqlite_where=text("ended_at IS NULL"),
        ),
    )


class PolicyCommand(Base):
    __tablename__ = "policy_commands"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    server_epoch: Mapped[int] = mapped_column(Integer, default=1)
    zone_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    zone_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    policy_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    policy_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    desired_packages: Mapped[list[str]] = mapped_column(JSON, default=list)
    trigger: Mapped[str] = mapped_column(String(32))  # TAP, MANUAL, PUBLISH, EXPIRY, RESEND, RECONCILE
    status: Mapped[str] = mapped_column(String(16), default=CommandStatus.PENDING)
    timed_out: Mapped[bool] = mapped_column(Boolean, default=False)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    signature: Mapped[str] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("device_id", "sequence"),)


class PolicyAcknowledgement(Base):
    __tablename__ = "policy_acknowledgements"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    command_id: Mapped[str] = mapped_column(String(36), index=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    overall_status: Mapped[str] = mapped_column(String(32))
    applied_packages: Mapped[list[str]] = mapped_column(JSON, default=list)
    not_installed_packages: Mapped[list[str]] = mapped_column(JSON, default=list)
    failed_packages: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    device_owner: Mapped[bool] = mapped_column(Boolean)
    applied_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # CURRENT: matched latest desired sequence. STALE: retained as history only (AT-33).
    disposition: Mapped[str] = mapped_column(String(16))


class AdminUser(Base):
    __tablename__ = "admin_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[str] = mapped_column(ForeignKey("admin_users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    user: Mapped[AdminUser] = relationship()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_type: Mapped[str] = mapped_column(String(16))  # ADMIN, SYSTEM, READER, DEVICE
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    before_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    after_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class SystemConfig(Base):
    __tablename__ = "system_config"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
