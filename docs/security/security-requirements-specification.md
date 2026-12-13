# FocusTag — Security Requirements Specification & Acceptance Criteria

**Document ID:** `SEC-SRS-001`  
**Date:** 2026-12-13

---

## 1. Security Requirements Specification

| Req ID | Domain | Requirement | Implementation Reference |
|---|---|---|---|
| `SR-01` | Transport Security | All HTTP/WebSocket traffic between ESP32, Android, Admin UI, and Pi must use TLS 1.2+ with a pinned site CA (`ca.pem`). No `setInsecure()` in release builds. | `deployment/reverse-proxy/Caddyfile`, `firmware/esp32-reader/src/main.cpp`, `android/.../focustag_ca.pem` |
| `SR-02` | Endpoint Host Isolation | Reverse proxy must serve only the authorized DNS hostname (`hub.focustriggerautomation.com`) and reject direct raw-IP requests (`403 Forbidden`). | `deployment/reverse-proxy/Caddyfile` |
| `SR-03` | Network Exposure | No WAN port forwarding to the Raspberry Pi. UFW must deny all incoming traffic by default and permit only LAN subnets on ports `22`, `80`, and `8443`. | `deployment/raspberry-pi/harden.sh` |
| `SR-04` | Reader Authentication | Each ESP32 reader must authenticate using a unique `X-Reader-Id` and revocable `Bearer` token (`secret_hash` stored in SQLite). Compromised readers must be revocable immediately. | `backend/app/api/deps.py`, `backend/app/api/readers.py` |
| `SR-05` | Replay & Ordering Integrity | Reader events must carry a unique `event_id`, per-boot `esp_random()` `boot_id`, and monotonic `counter`. Replayed offline events (`offline_queued=true`) and `COUNTER_REGRESSION` events must be audit-only and never mutate live zone state. | `backend/app/services/presence.py`, `firmware/esp32-reader/src/main.cpp` |
| `SR-06` | RBAC & Authorization | Backend is the sole authorization authority (`VIEWER`, `OPERATOR`, `SUPER_ADMIN`, `device_auth`, `reader_auth`). Mutating admin endpoints must validate CSRF + session + role rank and record an immutable `audit_events` row. | `backend/app/api/deps.py`, `backend/app/services/audit.py` |
| `SR-07` | Secrets Management | Zero secrets, private keys, `.env` files, or `.db` files may be committed to Git. Pi runtime secrets live in `/etc/focustag/focustag.env` (`chmod 600`). | `.gitignore`, `.github/workflows/ci.yml`, `deployment/.env.example` |
| `SR-08` | OS Hardening & Anti-Crash | Pi services must run as non-root (`focustag`) with `ProtectSystem=strict`, `NoNewPrivileges=true`, `MemoryMax` limits, `journald` `100M` cap, `PermitRootLogin no`, and `RuntimeWatchdogSec=15s`. | `deployment/systemd/*.service`, `deployment/raspberry-pi/harden.sh` |
| `SR-09` | Cloud & Backup Security | Azure Blob containers must disable public access (`allowBlobPublicAccess: false`) and enforce TLS 1.2. Backups must be integrity-checked (`PRAGMA integrity_check`), Fernet-encrypted, retained for 7+ daily copies, and alert if > 26 hours old. | `azure/infrastructure/main.bicep`, `azure/sync/azure_sync_worker.py` |
| `SR-10` | Credential Honesty (NFC) | UID-only NFC cards must be documented as prototype-grade and cloneable; production rollouts require cryptographic authentication (e.g., DESFire). | `docs/security/risk-register.md`, PRD §14 |

---

## 2. Security Acceptance Criteria

A release or pilot is security-accepted **only** when every criterion below has reproducible evidence:

1. **TLS & Pinning (`AC-SEC-01`):**
   - `sudo focustag pairing-check` reports `OK` for `server.pem` issuance and HTTPS round-trip.
   - `curl -skI https://<PI_IP>:8443/api/v1/health` returns `403`, while `https://hub.focustriggerautomation.com:8443/api/v1/health` returns `200`.
   - ESP32 rejects an untrusted/mismatched CA (`tls=X509 - Certificate verification failed`) and succeeds (`HTTP 200`) with the matching `ca.pem`.
2. **Reader Auth & Revocation (`AC-SEC-02`):**
   - Requests missing `X-Reader-Id` or with an invalid/revoked `Bearer` token return `401` or `403`.
3. **Replay Safety (`AC-SEC-03`):**
   - Duplicate `event_id` returns `DUPLICATE` without creating a second session.
   - `offline_queued=true` or `COUNTER_REGRESSION` returns `OFFLINE_REPLAY_AUDIT_ONLY` and does not alter current student location.
4. **RBAC & Negative Auth Tests (`AC-SEC-04`):**
   - `VIEWER` cannot mutate students, cards, zones, or policies; `OPERATOR` cannot access `SUPER_ADMIN` endpoints; unauthenticated requests to `/api/v1/admin/*` fail with `401`.
5. **Secret Hygiene (`AC-SEC-05`):**
   - CI `repo-hygiene` job passes with zero `.env`, `.pem`, `.key`, or `.db` files tracked in Git.
6. **Backup & Restore Integrity (`AC-SEC-06`):**
   - `azure_sync_worker.py` produces a `PRAGMA integrity_check == ok` Fernet-encrypted `.db.gz.enc` file in `pi-backups`, and a clean-image restore test verifies full state recovery.
