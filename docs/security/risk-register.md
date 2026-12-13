# FocusTag — Asset Classification & Risk Register

**Document ID:** `SEC-RR-001`  
**Date:** 2026-12-13

---

## 1. Asset Sensitivity Classification

| Asset ID | Asset | Location | Sensitivity | Rationale |
|---|---|---|---|---|
| `AST-01` | Site CA Private Key (`ca.key`) & TLS Key (`server.key`) | Pi `/var/lib/focustag/tls/` | **Critical (Secret)** | Compromise enables forging trusted Pi server certificates |
| `AST-02` | Azure IoT Hub & Storage Keys, Backup Fernet Key | Pi `/etc/focustag/focustag.env` | **Critical (Secret)** | Grants write/read access to Azure cloud resources & backup decryption |
| `AST-03` | Reader & Device Auth Tokens / Admin Passwords | ESP32 `secrets.h`, Android Keystore, SQLite hashes | **Critical (Secret)** | Enables reader impersonation, device spoofing, or admin takeover |
| `AST-04` | Local SQLite Edge Database (`focustag.db`) | Pi `/var/lib/focustag/` | **High (Restricted PII & Operational)** | Authoritative student records, hashed card credentials, presence, audit trail |
| `AST-05` | Encrypted DB Backups (`*.db.gz.enc`) | Pi `/var/lib/focustag/backups/` & Azure `pi-backups` | **High (Encrypted)** | Full DB snapshot; protected by Fernet encryption |
| `AST-06` | Full State Snapshot (`live-snapshot.json`) | Azure `audit-archives` (when `AZURE_FULL_SNAPSHOT_SYNC=true`) | **High (Restricted PII)** | Contains student names, presence sessions, tap/audit events (no passwords/secrets) |
| `AST-07` | ESP32 Firmware & Pi Application Source | GitHub `Focus-Trigger`, `/opt/focustag` | **Medium (Internal/IP)** | Publicly or privately hosted code; must remain free of secrets |
| `AST-08` | Public Site CA Cert (`ca.pem`) | Pi, ESP32 `secrets.h`, Android `focustag_ca.pem` | **Low (Public)** | Public root certificate used for pinning; safe to distribute to clients |

---

## 2. Risk Register

*(Ratings: **Likelihood / Impact** = Low / Medium / High / Critical. Residual risk reflects controls currently implemented vs. planned.)*

| Risk ID | Threat Scenario | Inherent Risk | Existing Controls | Residual Risk | Remaining Action / Owner |
|---|---|---|---|---|---|
| `RSK-01` | **NFC card cloning** (UID-only cards) | High | Instant card revocation (`POST /cards/{id}/revoke`), audit log, `ADR`/PRD §14 documented limitation | **Medium** | Migrate to cryptographic NFC tags (e.g., DESFire EV2/EV3) before full campus rollout (System Owner) |
| `RSK-02` | **Unauthorized physical access to Pi** (MicroSD theft) | High | `chmod 600` `.env`/`ca.key`, `PermitRootLogin no`, lockable enclosure requirement | **Medium** | Place Pi in physically locked cabinet; evaluate encrypted partition for `/var/lib/focustag` (System Owner) |
| `RSK-03` | **Malicious firmware / physical ESP32 tampering** | High | Per-reader unique revocable Bearer token, non-metal indoor wall enclosure | **Medium** | Enable ESP32 Secure Boot v2 & Flash Encryption for production units (System Owner) |
| `RSK-04` | **Network interception / MitM on shared Wi-Fi** | High | TLS 1.2+ Caddy `:8443`, `ca.pem` pinning on ESP32 & Android, raw IP blocked (`403`) | **Low** | Maintain CA renewal schedule (`tools/gen_site_ca.py`) (System Owner) |
| `RSK-05` | **ESP32 device impersonation** | High | Per-reader `X-Reader-Id` + `Bearer` token (`secret_hash`), instant revocation | **Low** | Optional upgrade to mTLS client certificates per reader (System Owner) |
| `RSK-06` | **Replay attacks (live or offline queue)** | High | `event_id` uniqueness, `boot_id` + `counter` (`COUNTER_REGRESSION`), audit-only offline replay | **Low** | Covered by automated `pytest` & Unity tests |
| `RSK-07` | **API authorization bypass / IDOR** | High | Server-side `deps.py` role & `device_auth`/`reader_auth` checks, CSRF tokens | **Low** | Expand object-level `institution_id`/`campus_id` scope tests in Phase 4 (System Owner) |
| `RSK-08` | **Super Admin account compromise** | High | Password hashing, `HttpOnly`/`Secure` session cookies, revocable sessions, audit trail | **Medium** | Add MFA or hardware-key/TOTP support for `SUPER_ADMIN` before multi-admin pilot (System Owner) |
| `RSK-09` | **Database extraction (SQLi / backup leak)** | High | SQLAlchemy parameterized queries, DB outside webroot, Fernet-encrypted `.db.gz.enc` | **Low** | Keep `FOCUSTAG_BACKUP_FERNET_KEY` backed up offline separately from Azure |
| `RSK-10` | **MQTT / Cloud credential theft** | Medium | `chmod 600` `.env`, Azure cannot mutate Pi live state, private Blob containers | **Low** | Rotate IoT Hub & Storage keys periodically and after any exposure |
| `RSK-11` | **Supply-chain compromise** | Medium | Pinned `requirements.txt` & `package-lock.json`, GitHub CI checks | **Low** | Enable Dependabot / periodic dependency audits (System Owner) |
| `RSK-12` | **Ransomware / DoS / Pi crash** | Medium | UFW LAN-only, Caddy `2MB` limit, `MemoryMax`, `journald` `100M` cap, `15s` watchdog, 7+ daily Azure backups | **Low** | Perform clean-image restore drill before controlled pilot |
