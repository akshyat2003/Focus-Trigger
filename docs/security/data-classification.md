# FocusTag Phase 14 — Data Classification

**Applies to:** All 17 tables in [`models.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/models.py) and filesystem secrets

| Classification | Data / Tables | Sensitivity & Examples | Storage & Protection Control |
|---|---|---|---|
| **Restricted (Secrets & Auth Material)** | `admin_users.password_hash`, `admin_sessions.token_hash` / `csrf_token`, `readers.secret_hash`, `devices.token_hash`, `pairing_tokens`, `/var/lib/focustag/secrets/*` (`credential_pepper`, `command_signing_key.pem`) | Compromise enables impersonation or forged commands. | Never returned in API responses or `collect_full_snapshot()`. Hashed (`scrypt` / SHA-256); keys `0600` (`focustag:focustag`); backed up encrypted. |
| **Confidential (PII & Attendance)** | `students` (`code`, `name`), `presence_sessions` (`student_id`, `zone_id`, `started_at`, `ended_at`), `tap_events`, `devices` (`student_id`, `model`), `card_credentials` (`credential_ref`, `fingerprint`) | Identifies student movement, attendance, and device state. | Stored locally on Pi (`0640`); raw NFC UIDs never stored (only HMAC-SHA256 `credential_ref`); Azure telemetry (`collect_minimized_telemetry`) strips all PII; Azure backups Fernet-encrypted (`*.db.gz.enc`). |
| **Internal (Policy & Audit)** | `policies`, `policy_versions`, `policy_packages`, `zones`, `readers` (metadata), `policy_commands`, `policy_acknowledgements`, `audit_events`, `system_config` | Campus configuration, enforcement rules, and tamper-evident audit trail. | Protected by RBAC (`any_admin` / `operator` / `super_admin`), ECDSA command signatures, and 180-day Azure Blob archive retention. |
| **Public** | `/api/v1/health` (`status`, `version`) | Non-sensitive liveness indicator. | Served over HTTPS (`:8443`) for `hub.focustriggerautomation.com` only. |
