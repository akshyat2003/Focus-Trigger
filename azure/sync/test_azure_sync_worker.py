import sqlite3
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from azure_sync_worker import (
    collect_full_snapshot,
    collect_minimized_telemetry,
    create_verified_backup,
    dispatch_iothub_telemetry,
)


class AzureSyncWorkerTests(unittest.TestCase):
    def test_collect_minimized_telemetry_without_pii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE readers (id TEXT PRIMARY KEY)")
            conn.execute("INSERT INTO readers (id) VALUES ('reader-a'), ('reader-b')")
            conn.execute("CREATE TABLE presence_sessions (id TEXT PRIMARY KEY, ended_at TEXT)")
            conn.execute("INSERT INTO presence_sessions VALUES ('s1', NULL), ('s2', '2026-12-13T00:00:00Z')")
            conn.commit()
            conn.close()

            data = collect_minimized_telemetry(db_path)
            self.assertTrue(data["db_present"])
            self.assertEqual(data["readers_total"], 2)
            self.assertEqual(data["active_sessions"], 1)
            self.assertNotIn("uid", str(data).lower())

    def test_create_verified_backup_and_prune(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "test.db"
            backup_dir = root / "backups"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE t (x INT)")
            conn.execute("INSERT INTO t VALUES (42)")
            conn.commit()
            conn.close()

            out = create_verified_backup(db_path, backup_dir, keep_daily=7)
            self.assertTrue(out.exists())
            self.assertTrue(out.name.endswith(".db.gz"))

    def test_collect_full_snapshot_excludes_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE students (id TEXT PRIMARY KEY, code TEXT, display_name TEXT)")
            conn.execute("INSERT INTO students VALUES ('s1', 'STU-1001', 'Asha Rao')")
            conn.execute(
                "CREATE TABLE readers (id TEXT PRIMARY KEY, zone_id TEXT, label TEXT, status TEXT, "
                "firmware_version TEXT, last_heartbeat_at TEXT, last_tap_at TEXT, boot_id TEXT, secret_hash TEXT)"
            )
            conn.execute(
                "INSERT INTO readers VALUES ('r1', 'z1', 'Room 1', 'ACTIVE', '0.2.0', NULL, NULL, 'b1', 'SECRET_HASH')"
            )
            conn.commit()
            conn.close()

            snap = collect_full_snapshot(db_path)
            self.assertEqual(len(snap["tables"]["students"]), 1)
            self.assertEqual(snap["tables"]["students"][0]["display_name"], "Asha Rao")
            self.assertNotIn("secret_hash", snap["tables"]["readers"][0])

    def test_dispatch_iothub_telemetry_prefers_x509_mtls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cert = Path(tmp) / "gw.pem"
            key = Path(tmp) / "gw.key"
            cert.write_text("CERT")
            key.write_text("KEY")
            cfg = {
                "AZURE_IOTHUB_HOSTNAME": "focustag-iothub-pilot-lavbb6.azure-devices.net",
                "AZURE_IOTHUB_DEVICE_ID": "pi-gateway-01",
                "AZURE_IOTHUB_CERT_FILE": str(cert),
                "AZURE_IOTHUB_KEY_FILE": str(key),
                "AZURE_IOTHUB_DEVICE_CONNECTION_STRING": "HostName=x;DeviceId=y;SharedAccessKey=z",
            }
            with patch("azure_sync_worker.send_iothub_telemetry_x509") as m_x509, patch(
                "azure_sync_worker.send_iothub_telemetry"
            ) as m_sas:
                sent = dispatch_iothub_telemetry(cfg, {"event_id": "tel-1"})
                self.assertTrue(sent)
                m_x509.assert_called_once()
                m_sas.assert_not_called()


if __name__ == "__main__":
    unittest.main()
