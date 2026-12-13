"""Azure IoT Hub telemetry and Blob Storage backup worker for FocusTag Pi Hub.

Reads minimized aggregate telemetry from the local SQLite database (read-only)
and performs daily integrity-checked SQLite backups to Azure Blob Storage.
Internet or Azure outages never block or mutate local campus operations.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("focustag.azure_sync")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def collect_minimized_telemetry(db_path: Path) -> dict[str, Any]:
    """Read aggregate reader/presence counts from SQLite without PII or raw UIDs."""
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "event_id": f"tel-{uuid.uuid4()}",
        "source_type": "PI_GATEWAY_SUMMARY",
        "pi_commit_time": utc_now_iso(),
        "readers_total": 0,
        "active_sessions": 0,
    }
    if not db_path.exists():
        payload["db_present"] = False
        return payload

    payload["db_present"] = True
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
    try:
        cur = conn.cursor()
        tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "readers" in tables:
            payload["readers_total"] = cur.execute("SELECT COUNT(*) FROM readers").fetchone()[0]
        if "presence_sessions" in tables:
            payload["active_sessions"] = cur.execute(
                "SELECT COUNT(*) FROM presence_sessions WHERE ended_at IS NULL"
            ).fetchone()[0]
    finally:
        conn.close()
    return payload


def collect_full_snapshot(db_path: Path) -> dict[str, Any]:
    """Read-only export of all non-secret hub tables for Azure Blob archival."""
    snapshot: dict[str, Any] = {
        "schema_version": "1.0",
        "exported_at": utc_now_iso(),
        "tables": {},
    }
    if not db_path.exists():
        return snapshot

    safe_tables = [
        "students",
        "zones",
        "policies",
        "policy_versions",
        "policy_packages",
        "presence_sessions",
        "tap_events",
        "audit_events",
        "policy_commands",
        "policy_acknowledgements",
    ]
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        existing = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tbl in safe_tables:
            if tbl in existing:
                rows = cur.execute(f"SELECT * FROM {tbl}").fetchall()  # noqa: S608
                snapshot["tables"][tbl] = [dict(r) for r in rows]
        if "readers" in existing:
            rows = cur.execute(
                "SELECT id, zone_id, label, status, firmware_version, last_heartbeat_at, last_tap_at, boot_id FROM readers"
            ).fetchall()
            snapshot["tables"]["readers"] = [dict(r) for r in rows]
        if "devices" in existing:
            rows = cur.execute(
                "SELECT id, student_id, model, os_version, app_version, status, last_seen_at FROM devices"
            ).fetchall()
            snapshot["tables"]["devices"] = [dict(r) for r in rows]
        if "card_credentials" in existing:
            rows = cur.execute(
                "SELECT id, student_id, fingerprint, status, created_at, revoked_at FROM card_credentials"
            ).fetchall()
            snapshot["tables"]["card_credentials"] = [dict(r) for r in rows]
    finally:
        conn.close()
    return snapshot


def upload_blob_json(storage_conn_str: str, container: str, blob_name: str, data: dict[str, Any]) -> None:
    from azure.storage.blob import BlobServiceClient, ContentSettings

    service = BlobServiceClient.from_connection_string(storage_conn_str)
    blob = service.get_blob_client(container=container, blob=blob_name)
    payload = json.dumps(data, default=str, separators=(",", ":")).encode("utf-8")
    blob.upload_blob(
        payload,
        overwrite=True,
        content_settings=ContentSettings(content_type="application/json"),
    )


def create_verified_backup(
    db_path: Path,
    backup_dir: Path,
    fernet_key: str | None = None,
    keep_daily: int = 7,
) -> Path:
    """Create a consistent SQLite backup, verify integrity, compress, and optionally encrypt."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_backup = backup_dir / f"focustag-{stamp}.db"

    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10.0)
    dst = sqlite3.connect(str(raw_backup))
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {check}")
    finally:
        dst.close()
        src.close()

    gz_path = backup_dir / f"focustag-{stamp}.db.gz"
    with raw_backup.open("rb") as f_in, gzip.open(gz_path, "wb") as f_out:
        f_out.write(f_in.read())
    raw_backup.unlink(missing_ok=True)

    final_path = gz_path
    if fernet_key and fernet_key != "REPLACE_ME":
        from cryptography.fernet import Fernet

        enc_path = backup_dir / f"focustag-{stamp}.db.gz.enc"
        token = Fernet(fernet_key.encode()).encrypt(gz_path.read_bytes())
        enc_path.write_bytes(token)
        gz_path.unlink(missing_ok=True)
        final_path = enc_path

    # Retain at least `keep_daily` most recent local backups.
    existing = sorted(backup_dir.glob("focustag-*.db.gz*"), reverse=True)
    for stale in existing[keep_daily:]:
        stale.unlink(missing_ok=True)

    return final_path


def send_iothub_telemetry(conn_str: str, payload: dict[str, Any]) -> None:
    from azure.iot.device import IoTHubDeviceClient, Message

    client = IoTHubDeviceClient.create_from_connection_string(conn_str)
    client.connect()
    try:
        msg = Message(json.dumps(payload), content_encoding="utf-8", content_type="application/json")
        client.send_message(msg)
    finally:
        client.shutdown()


def send_iothub_telemetry_x509(
    hostname: str,
    device_id: str,
    cert_file: Path,
    key_file: Path,
    payload: dict[str, Any],
) -> None:
    from azure.iot.device import IoTHubDeviceClient, Message, X509

    x509 = X509(cert_file=str(cert_file), key_file=str(key_file))
    client = IoTHubDeviceClient.create_from_x509_certificate(
        hostname=hostname,
        device_id=device_id,
        x509=x509,
    )
    client.connect()
    try:
        msg = Message(json.dumps(payload), content_encoding="utf-8", content_type="application/json")
        client.send_message(msg)
    finally:
        client.shutdown()


def dispatch_iothub_telemetry(cfg: Any, payload: dict[str, Any]) -> bool:
    """Send telemetry via X.509 mTLS when configured, otherwise fall back to SAS connection string."""
    cert_path = Path(cfg.get("AZURE_IOTHUB_CERT_FILE", "")) if cfg.get("AZURE_IOTHUB_CERT_FILE") else None
    key_path = Path(cfg.get("AZURE_IOTHUB_KEY_FILE", "")) if cfg.get("AZURE_IOTHUB_KEY_FILE") else None
    hostname = cfg.get("AZURE_IOTHUB_HOSTNAME", "")
    device_id = cfg.get("AZURE_IOTHUB_DEVICE_ID", "")
    if hostname and device_id and cert_path and key_path and cert_path.is_file() and key_path.is_file():
        send_iothub_telemetry_x509(hostname, device_id, cert_path, key_path, payload)
        return True

    iothub_cs = cfg.get("AZURE_IOTHUB_DEVICE_CONNECTION_STRING", "")
    if iothub_cs and "REPLACE_ME" not in iothub_cs:
        send_iothub_telemetry(iothub_cs, payload)
        return True
    return False


def upload_blob_backup(storage_conn_str: str, container: str, file_path: Path) -> None:
    from azure.storage.blob import BlobServiceClient

    service = BlobServiceClient.from_connection_string(storage_conn_str)
    blob = service.get_blob_client(container=container, blob=file_path.name)
    with file_path.open("rb") as data:
        blob.upload_blob(data, overwrite=True)


def run_once(env: dict[str, str] | None = None) -> dict[str, Any]:
    cfg = env or os.environ
    db_path = Path(cfg.get("FOCUSTAG_DB_PATH", "/var/lib/focustag/focustag.db"))
    backup_dir = Path(cfg.get("FOCUSTAG_BACKUP_DIR", "/var/lib/focustag/backups"))
    iothub_cs = cfg.get("AZURE_IOTHUB_DEVICE_CONNECTION_STRING", "")
    storage_cs = cfg.get("AZURE_STORAGE_CONNECTION_STRING", "")
    container = cfg.get("AZURE_BACKUP_CONTAINER", "pi-backups")
    archive_container = cfg.get("AZURE_ARCHIVE_CONTAINER", "audit-archives")
    full_sync = cfg.get("AZURE_FULL_SNAPSHOT_SYNC", "false").strip().lower() in {"1", "true", "yes"}
    fernet_key = cfg.get("FOCUSTAG_BACKUP_FERNET_KEY")

    telemetry = collect_minimized_telemetry(db_path)
    result: dict[str, Any] = {"telemetry_sent": False, "backup_uploaded": False, "snapshot_uploaded": False}

    if dispatch_iothub_telemetry(cfg, telemetry):
        result["telemetry_sent"] = True

    if db_path.exists():
        backup_file = create_verified_backup(db_path, backup_dir, fernet_key=fernet_key)
        result["backup_file"] = str(backup_file)
        if storage_cs and "REPLACE_ME" not in storage_cs:
            upload_blob_backup(storage_cs, container, backup_file)
            result["backup_uploaded"] = True
            if full_sync:
                upload_blob_json(storage_cs, archive_container, "live-snapshot.json", collect_full_snapshot(db_path))
                result["snapshot_uploaded"] = True

    return result


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    sync_interval = int(os.environ.get("AZURE_SYNC_INTERVAL_S", "60"))
    backup_interval = int(os.environ.get("AZURE_BACKUP_INTERVAL_S", "86400"))
    # Trigger first backup on startup cycle, then every `backup_interval` seconds.
    last_backup = time.monotonic() - backup_interval

    while True:
        now = time.monotonic()
        try:
            db_path = Path(os.environ.get("FOCUSTAG_DB_PATH", "/var/lib/focustag/focustag.db"))
            dispatch_iothub_telemetry(os.environ, collect_minimized_telemetry(db_path))

            storage_cs = os.environ.get("AZURE_STORAGE_CONNECTION_STRING", "")
            full_sync = os.environ.get("AZURE_FULL_SNAPSHOT_SYNC", "false").strip().lower() in {"1", "true", "yes"}
            if full_sync and db_path.exists() and storage_cs and "REPLACE_ME" not in storage_cs:
                archive_container = os.environ.get("AZURE_ARCHIVE_CONTAINER", "audit-archives")
                upload_blob_json(storage_cs, archive_container, "live-snapshot.json", collect_full_snapshot(db_path))

            if now - last_backup >= backup_interval and db_path.exists():
                backup_dir = Path(os.environ.get("FOCUSTAG_BACKUP_DIR", "/var/lib/focustag/backups"))
                backup_file = create_verified_backup(
                    db_path,
                    backup_dir,
                    fernet_key=os.environ.get("FOCUSTAG_BACKUP_FERNET_KEY"),
                )
                if storage_cs and "REPLACE_ME" not in storage_cs:
                    upload_blob_backup(storage_cs, os.environ.get("AZURE_BACKUP_CONTAINER", "pi-backups"), backup_file)
                last_backup = now
        except Exception as exc:  # noqa: BLE001
            log.warning("Azure sync/backup cycle failed (local core unaffected): %s", exc)
        time.sleep(sync_interval)


if __name__ == "__main__":
    main()
