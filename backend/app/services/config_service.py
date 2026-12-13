"""Versioned, audited runtime configuration (PRD 6.2, 6.3, NFR-14)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import SystemConfig, utcnow

DEFAULTS: dict[str, Any] = {
    "site_name": "Pilot Campus",
    "timezone": "Asia/Kolkata",
    "presence_stale_after_minutes": 30,
    "presence_expire_after_hours": 12,
    "duplicate_guard_seconds": 3,
    "command_ack_timeout_seconds": 60,
    "reader_offline_after_seconds": 90,
    "device_heartbeat_seconds": 30,
    "device_missed_heartbeats": 3,
    # Delayed events older than this are audit-only even without the queue flag (PRD 15.4).
    "offline_event_max_age_seconds": 600,
    "pairing_token_ttl_minutes": 30,
    "tap_retention_days": 90,
    "audit_retention_days": 365,
    "backup_keep_days": 7,
    "server_epoch": 1,
    # Packages that may never be put in a zone policy (PRD 7.3, 11.3, AT-16).
    "protected_packages": [
        "com.focustag.app",
        "android",
        "com.android.systemui",
        "com.android.settings",
        "com.android.phone",
        "com.android.dialer",
        "com.google.android.dialer",
        "com.android.server.telecom",
        "com.android.emergency",
        "com.android.permissioncontroller",
        "com.google.android.permissioncontroller",
        "com.android.packageinstaller",
        "com.google.android.packageinstaller",
        "com.android.vending",
        "com.google.android.gms",
        "com.android.launcher3",
        "com.google.android.apps.nexuslauncher",
        "com.android.shell",
        "com.android.providers.settings",
        "com.android.inputmethod.latin",
        "com.google.android.inputmethod.latin",
        "com.android.networkstack",
        "com.android.bluetooth",
        "com.android.nfc",
        "com.android.cellbroadcastreceiver",
    ],
}

EDITABLE_KEYS = {
    "site_name": str,
    "timezone": str,
    "presence_stale_after_minutes": int,
    "presence_expire_after_hours": int,
    "duplicate_guard_seconds": int,
    "command_ack_timeout_seconds": int,
    "reader_offline_after_seconds": int,
    "device_heartbeat_seconds": int,
    "device_missed_heartbeats": int,
    "offline_event_max_age_seconds": int,
    "pairing_token_ttl_minutes": int,
    "tap_retention_days": int,
    "audit_retention_days": int,
    "backup_keep_days": int,
    "protected_packages": list,
}


def get(s: Session, key: str) -> Any:
    row = s.get(SystemConfig, key)
    if row is None:
        return DEFAULTS[key]
    return row.value


def get_all(s: Session) -> dict[str, dict[str, Any]]:
    rows = {r.key: r for r in s.query(SystemConfig).all()}
    out: dict[str, dict[str, Any]] = {}
    for k, default in DEFAULTS.items():
        r = rows.get(k)
        out[k] = {
            "value": r.value if r else default,
            "version": r.version if r else 0,
            "updated_at": r.updated_at.isoformat() if r else None,
            "editable": k in EDITABLE_KEYS,
        }
    return out


def set_value(s: Session, key: str, value: Any, actor_id: str | None) -> tuple[Any, Any]:
    before = get(s, key)
    row = s.get(SystemConfig, key)
    if row is None:
        row = SystemConfig(key=key, value=value, version=1, updated_by=actor_id, updated_at=utcnow())
        s.add(row)
    else:
        row.value = value
        row.version += 1
        row.updated_by = actor_id
        row.updated_at = utcnow()
    s.flush()
    return before, value
