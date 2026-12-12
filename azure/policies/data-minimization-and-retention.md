# Azure Data Minimization, Retention, and RBAC Policy

## 1. Data Classification & Upload Rules

| Data Category | Uploaded to Azure? | Representation / Protection | Retention |
|---|---|---|---|
| Reader/Pi health & heartbeats | Yes (IoT Hub) | `reader_id`, status, uptime, queue depth | 30–90 days in Log Analytics |
| Presence & audit archive batches | Yes (Blob `audit-archives`) | Pseudonymous `student_ref`, `zone_id`, outcome, `event_id` | 180 days (Hot → Cool → Delete lifecycle) |
| Encrypted Pi SQLite backups | Yes (Blob `pi-backups`) | Age/AES-256-GCM encrypted tarball + SHA-256 manifest | Minimum 7 daily copies; 30–90 days archive |
| Raw NFC UIDs / card secrets | **No** | Never uploaded | N/A |
| Reader/device/admin tokens & passwords | **No** | Never uploaded | N/A |
| Continuous GPS trails | **No** | Never uploaded | N/A |
| Full student PII (name, email, phone) | **No (default)** | Kept locally on Pi; pseudonymous `student_ref` only | N/A |

## 2. Backup & Alert Thresholds
- **Daily Local + Cloud Backup:** Scheduled once every 24 hours.
- **Retention:** At least **7 daily copies** retained locally and in `pi-backups`.
- **Alert Threshold:** Trigger an operational alert if `now - last_successful_backup_at > 26 hours`.
- **Restore Drill:** Periodic restore test onto a clean image verifying SQLite integrity (`PRAGMA integrity_check`) and current-state resynchronization.

## 3. Azure RBAC & Access Principles
- **Pi Gateway Identity:** Scoped IoT Hub device identity + SAS/X.509 credential with `Storage Blob Data Contributor` scoped strictly to `audit-archives` and `pi-backups` containers (or SAS token with container-only write scope and rotation).
- **Admin / Super Admin:** Azure RBAC `Reader` / `Monitoring Reader` for dashboards; `Contributor` / `User Access Administrator` restricted to deployment pipelines and System Owner MFA-protected account.
- **Secrets:** Stored in environment variables / Azure Key Vault / Pi root-owned `0600` config files — never in Git.
