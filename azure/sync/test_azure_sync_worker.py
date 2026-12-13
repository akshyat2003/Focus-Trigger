import sqlite3
import tempfile
import unittest
from pathlib import Path

from azure_sync_worker import collect_minimized_telemetry, create_verified_backup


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


if __name__ == "__main__":
    unittest.main()
