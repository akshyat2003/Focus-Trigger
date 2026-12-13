# FocusTag Phase 14 — Database Security Architecture

**Status:** Phase 14 Deliverable  
**Applies to:** Pi Edge SQLite (`/var/lib/focustag/focustag.db`), [`models.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/models.py), [`backup.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/services/backup.py), [`azure_sync_worker.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/sync/azure_sync_worker.py)

---

## 1. Architecture & Control Mapping (Items 1–12)

| # | Requirement | Edge Hub (Current Pilot) | Multi-Site / Cloud Scale Target |
|---|---|---|---|
| 1 | **Encryption at rest** | OS-level `focustag:focustag` `0640` file permissions; Fernet-encrypted cloud backups (`*.db.gz.enc`); Azure Storage AES-256 SSE. | Enable **SQLCipher** (AES-256-CBC per-page DB encryption) or LUKS encrypted `/var/lib/focustag` data volume on Pi; Azure SQL/Postgres TDE enabled. |
| 2 | **Encrypted DB connections** | Local SQLite uses Unix file I/O inside `focustag-hub` (`127.0.0.1` only; zero network DB port). Cloud sync uses TLS 1.2+ (`:443`/`:8883`). | Enforce `sslmode=verify-full` (TLS 1.2+/1.3) for any managed PostgreSQL/Azure SQL instance. |
| 3 | **Separate application DB identities** | `focustag-hub` holds read-write handle; `focustag-azure-sync` opens SQLite strictly read-only (`file:...?mode=ro`). | Dedicated DB roles: `focustag_app_rw` (DML only, no DDL), `focustag_sync_ro` (`SELECT` only), `focustag_migrator` (Alembic DDL only). |
| 4 | **Tenant & object isolation** | Single-campus Pi DB isolates objects per `student_id`, `device_id`, `reader_id`, and `zone_id`. | Multi-campus cloud DB: separate schema/DB per `campus_id` or PostgreSQL **Row-Level Security (RLS)** (`USING (campus_id = current_setting('app.campus_id'))`). |
| 5 | **Authorization at data layer** | Service/API dependencies (`device_auth`, `reader_auth`, `require_role`) scope all queries by authenticated entity ID. | RLS policies in Postgres/Azure SQL enforce tenant isolation even if an application query omits a `WHERE` filter. |
| 6 | **Field-level encryption / hashing** | Raw NFC UIDs → `credential_ref_for()` (HMAC-SHA256 + `credential_pepper`); tokens → SHA-256; passwords → `scrypt`. | Optional AES-GCM / Fernet column encryption for `students.name` if PII minimization on local disk is expanded. |
| 7 | **Separate key storage** | `FOCUSTAG_BACKUP_FERNET_KEY` stored in `/etc/focustag/focustag.env` (`0640`) and Azure Key Vault — separate from `/var/lib/focustag/focustag.db`. `credential_pepper` stored in `secrets_dir`. | Store SQLCipher / column-encryption master keys in Azure Key Vault (or hardware-backed key store) outside the DB file. |
| 8 | **Audit privileged DB access** | `auditd` watches `/var/lib/focustag/` and `/etc/focustag/focustag.env`; `audit_events` logs all admin mutations and `backups/run`. | Enable Azure SQL/Postgres audit logs → `focustag-logs-pilot-lavbb6`. |
| 9 | **Encrypt backups** | `azure_sync_worker.py` compresses + Fernet-encrypts (`*.db.gz.enc`) before uploading to private Azure Blob (`pi-backups`). | Ensure local `backup.py` `focustag-*.db` & `*.secrets.tar` reside on an encrypted volume or are wrapped with Fernet before off-box copy. |
| 10 | **Data retention & deletion** | `backup.py` retains `keep=7` local backups; Azure Blob lifecycle policy (`main.bicep`) tiers to Cool after 30 days and deletes after 180 days; Log Analytics retains 30 days. | Add scheduled purge job for `tap_events` / `presence_sessions` beyond institutional retention window (e.g., 180 days). |
| 11 | **Test restoration** | Verified by `test_db_isolation_and_restore.py` (`backup.run_backup` + `backup.restore` + `server_epoch` bump). | Run quarterly restore drill on spare Pi/staging DB. |
| 12 | **Test cross-tenant/object access** | Verified by `test_db_isolation_and_restore.py` and `test_api_security.py`. | Add automated RLS cross-tenant test if PostgreSQL multi-tenant DB is introduced. |
