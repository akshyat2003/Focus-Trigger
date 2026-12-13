"""Derived operational statuses (PRD 12.3, 12.5, Appendix E). Location and
enforcement are always reported as separate, independent facts (NFR-17)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    CommandStatus,
    Device,
    DeviceStatus,
    PolicyCommand,
    PresenceSession,
    Reader,
    ReaderStatus,
    SessionSource,
    utcnow,
)
from . import config_service

# device_id -> number of open authenticated WebSockets (maintained by realtime.py)
CONNECTED_DEVICES: dict[str, int] = {}


def reader_health(s: Session, r: Reader, now: datetime | None = None) -> str:
    now = now or utcnow()
    if r.status == ReaderStatus.REVOKED:
        return "REVOKED"
    if r.zone_id is None or r.last_seen_at is None:
        return "UNPROVISIONED"
    offline_after = int(config_service.get(s, "reader_offline_after_seconds"))
    if (now - r.last_seen_at).total_seconds() > offline_after:
        return "OFFLINE"
    if r.nfc_ok is False:
        return "READER_ERROR"
    return "ONLINE"


def device_connectivity(s: Session, d: Device | None, now: datetime | None = None) -> str | None:
    if d is None:
        return None
    if d.status == DeviceStatus.REVOKED:
        return "REVOKED"
    now = now or utcnow()
    window = int(config_service.get(s, "device_heartbeat_seconds")) * int(
        config_service.get(s, "device_missed_heartbeats")
    )
    fresh = d.last_seen_at is not None and (now - d.last_seen_at).total_seconds() <= window
    if CONNECTED_DEVICES.get(d.id, 0) > 0 and fresh:
        return "CONNECTED"
    return "DISCONNECTED"


def enforcement_status(s: Session, d: Device | None, latest: PolicyCommand | None, connectivity: str | None) -> str | None:
    if d is None:
        return None
    if d.status == DeviceStatus.REVOKED or not d.enforcement_capable:
        return "UNAVAILABLE"
    if latest is None:
        return None
    if latest.status in (CommandStatus.APPLIED, CommandStatus.PARTIAL, CommandStatus.UNAVAILABLE):
        return latest.status
    if latest.status == CommandStatus.FAILED:
        if latest.timed_out and latest.acknowledged_at is None and connectivity != "CONNECTED":
            return "OUT_OF_SYNC"
        return "FAILED"
    # PENDING: never shown as applied before a matching ACK (AT-32).
    return "PENDING"


def presence_status(s: Session, open_sess: PresenceSession | None, last_closed: PresenceSession | None,
                    now: datetime | None = None) -> str:
    now = now or utcnow()
    if open_sess is None:
        if last_closed is not None and last_closed.end_reason == "AUTO_EXPIRY":
            return "EXPIRED"
        return "NO_ZONE"
    if open_sess.source == SessionSource.MANUAL:
        return "MANUAL_OVERRIDE"
    stale_after = int(config_service.get(s, "presence_stale_after_minutes"))
    if now - open_sess.last_tap_at < timedelta(minutes=stale_after):
        return "RECENT"
    return "STALE"


def failed_packages(latest: PolicyCommand | None) -> list[dict[str, Any]]:
    if latest is None or not latest.result:
        return []
    out = list(latest.result.get("failed_packages") or [])
    out += [{"package": p, "reason": "NOT_INSTALLED"} for p in latest.result.get("not_installed_packages") or []]
    return out
