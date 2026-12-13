# FocusTag Phase 14 — Tenant/Object Isolation & Database Restore Test Report

**Applies to:** [`test_db_isolation_and_restore.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/tests/test_db_isolation_and_restore.py), [`test_api_security.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/tests/test_api_security.py), and [`backup.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/services/backup.py)

---

## 1. Automated Test Execution (Observed on `2026-12-13`)

Command:
```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_db_isolation_and_restore.py -v
```
Result: **2 passed in 0.41s**
- `test_cross_student_device_isolation` — `PASSED`
  - Verified that Device A's bearer token cannot access or mutate Device B's `/commands`, `/ack`, or `/heartbeat` endpoints (HTTP `401`).
- `test_backup_integrity_and_restore_roundtrip` — `PASSED`
  - Verified `backup.run_backup()` produces an integrity-checked SQLite copy (`PRAGMA integrity_check == "ok"`, `PRAGMA foreign_key_check` empty), and `backup.restore()` restores prior state, rolls back post-backup mutations (`S-TEMP`), bumps `server_epoch`, and records a `DATABASE_RESTORED` audit event.

---

## 2. Encrypted Cloud Backup Test (Observed)

Command:
```powershell
python -m unittest discover -s azure/sync -p "test_*.py" -v
```
- `test_create_verified_backup_and_prune` — `ok` (verified `create_verified_backup()` + Fernet encryption + retention pruning).

---

## 3. Multi-Campus Future Test Gate

If FocusTag scales from per-campus Pi databases to a shared multi-campus cloud database (PostgreSQL / Azure SQL), add a `test_postgres_rls_cross_campus_isolation` integration check verifying that querying with `SET app.campus_id = 'campus-a'` returns zero rows belonging to `campus-b`.
