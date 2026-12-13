# FocusTag Phase 14 — Database Encryption & Retention Policy

**Applies to:** Pi Edge SQLite (`/var/lib/focustag/focustag.db`), local backups (`/var/lib/focustag/backups/`), and Azure Blob (`focustagpilotlavbb6`)

---

## 1. Encryption Controls

1. **In Transit:**
   - Local hub-to-SQLite uses local OS file descriptors (no unencrypted TCP DB listener).
   - Gateway-to-Azure Blob uploads (`azure_sync_worker.py`) enforce HTTPS TLS 1.2+ (`supportsHttpsTrafficOnly: true`, `minimumTlsVersion: 'TLS1_2'`).
2. **At Rest & Backups:**
   - **Cloud Backups:** `create_verified_backup()` runs `PRAGMA integrity_check`, compresses with `gzip`, and encrypts with **Fernet** (AES-128-CBC + HMAC-SHA256) using `FOCUSTAG_BACKUP_FERNET_KEY` before writing `*.db.gz.enc` and uploading to Azure Blob (`pi-backups`, server-side AES-256).
   - **Key Separation:** `FOCUSTAG_BACKUP_FERNET_KEY` is stored in `/etc/focustag/focustag.env` (`0640`) and Azure Key Vault — **never** inside `focustag.db` or GitHub.
   - **Local Volume / SQLCipher Roadmap:** For deployments where physical SD-card theft is in scope, pair OS permissions (`0640`) with either SQLCipher page encryption or an encrypted data partition with secure remote unlock (Phase 8).
3. **Field-Level Protection:**
   - NFC card UIDs are immediately transformed by `credential_ref_for()` (`HMAC-SHA256(credential_pepper, normalized_uid)`).
   - Admin passwords use `scrypt` (`N=16384, r=8, p=1`, 16-byte random salt); bearer/session tokens are stored solely as SHA-256 digests.

---

## 2. Retention & Deletion Schedule

| Artifact | Retention Window | Mechanism |
|---|---|---|
| **Local Pi Backups (`focustag-*.db*`)** | Latest **7** backups | Pruned automatically by `backup.run_backup(keep=7)` and `create_verified_backup(keep_daily=7)` |
| **Azure Blob (`pi-backups/`, `audit-archives/`)** | **30 days** Hot → Cool; **180 days** Delete | Enforced by Azure Storage lifecycle policy in [`main.bicep`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/infrastructure/main.bicep) |
| **Azure Blob Soft-Deleted Objects** | **14 days** | `deleteRetentionPolicy.days: 14` in `main.bicep` |
| **Log Analytics (`focustag-logs-pilot-lavbb6`)** | **30 days** | `retentionInDays: 30` in `main.bicep` |
| **Local Systemd Journal** | **14 days** / **100 MB** max | `/etc/systemd/journald.conf.d/focustag.conf` (`harden.sh`) |
