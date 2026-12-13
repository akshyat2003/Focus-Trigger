# FocusTag — STRIDE Threat Model

**Document ID:** `SEC-TM-001`  
**Baseline:** FocusTag PRD v1.1 / Proposed v1.2, `ADR-001`, `ADR-002`, `ADR-003`  
**Date:** 2026-12-13

---

## 1. System Trust Boundaries

```text
[TB-1: Physical Zone]                 [TB-2: Campus Wi-Fi LAN]            [TB-3: Edge Hub (Pi 3B+)]          [TB-4: Public Internet / Azure]
NFC Card ──(13.56MHz)──► ESP32+PN532  ──(TLS 1.2+ :8443)──► Caddy (:8443) ──(127.0.0.1:8000)──► FastAPI + SQLite ──(TLS 1.2 Outbound)──► Azure IoT Hub & Blob
                              ▲                                  ▲                                                    ▲
                              │                                  │                                                    │
                    [TB-5: Student Endpoint]          [TB-6: Admin Console]                                [Azure Portal / RBAC]
                    iQOO Neo 10 (BYOD)                Browser (Admin/Operator)
```

| Boundary ID | Boundary Name | Crossing Traffic | Primary Controls |
|---|---|---|---|
| `TB-1` | Physical Card ↔ ESP32 Reader | 13.56 MHz NFC UID read; physical access to reader/Pi | Enclosure, tamper/heartbeat monitoring, `credential_ref` hashing |
| `TB-2` | Campus Wi-Fi ↔ Pi Edge Proxy | HTTPS/WSS (`:8443`) from ESP32s, Android, Admin browsers | Private site CA (`ca.pem`), `Host` allowlist (`hub.focustriggerautomation.com`), UFW LAN-only |
| `TB-3` | Caddy Reverse Proxy ↔ Pi OS / SQLite | Localhost `127.0.0.1:8000`, systemd services, `/var/lib/focustag` | `ProtectSystem=strict`, `NoNewPrivileges=true`, `chmod 600` `.env`, WAL single writer |
| `TB-4` | Pi Edge Hub ↔ Azure Cloud | Outbound-only MQTTS/HTTPS (`8883`/`443`) | No WAN port forwarding, TLS 1.2, private Blob containers, Fernet-encrypted backups |
| `TB-5` | Student Android App ↔ Pi Hub | Device enrollment, policy poll/ACK, WebSocket | `focustag_ca.pem` pinning, bearer token (`token_hash`), `device_auth` |
| `TB-6` | Admin Browser ↔ Pi Hub | Login, student/card/policy/zone management | Session cookie + CSRF + server-side RBAC (`VIEWER`, `OPERATOR`, `SUPER_ADMIN`) |

---

## 2. STRIDE Analysis of Required Attack Scenarios

| # | Attack Scenario | STRIDE Category | Entry Point / Vector | Impact | Current & Planned Mitigations |
|---|---|---|---|---|---|
| 1 | **Unauthorized physical access to Raspberry Pi** | **T**ampering, **I**nformation Disclosure | Attacker removes MicroSD card or connects keyboard/HDMI to Pi 3B+ | Full SQLite DB read (`focustag.db`), `.env` Azure keys & CA private key (`ca.key`) theft | Lockable ventilated Pi enclosure; `chmod 600` on `/etc/focustag/focustag.env` & `ca.key`; `PermitRootLogin no`; offline backup copies (`pi-backups`); future LUKS/encrypted `/var/lib/focustag` |
| 2 | **ESP32 device impersonation** | **S**poofing | Rogue device on Wi-Fi sends fake taps to `/api/v1/readers/events` | Fake student check-ins/checkouts, attendance manipulation | Unique per-reader `X-Reader-Id` + `Bearer` token (`secret_hash` in SQLite); revocable via Admin UI (`POST /readers/{id}/revoke`); future mTLS client certs per reader |
| 3 | **NFC card cloning** | **S**poofing | Attacker copies UID of an enrolled UID-only NFC card onto a magic/emulated card | Impersonating another student's physical tap | Accepted as **prototype-grade known limitation** (PRD §14); mitigated operationally by instant card revocation, audit logs, and migrating to cryptographic NFC (DESFire EV2/EV3) for production |
| 4 | **MQTT credential theft** | **S**poofing, **I**nformation Disclosure | Attacker extracts `AZURE_IOTHUB_DEVICE_CONNECTION_STRING` (`SharedAccessKey`) from Pi or logs | Rogue telemetry injection to `focustag-iothub-pilot-lavbb6` | `chmod 600` on `/etc/focustag/focustag.env`; never stored in Git; IoT Hub telemetry cannot mutate Pi live presence; rotate key via `az iot hub device-identity renew-key` |
| 5 | **Network interception (MitM)** | **I**nformation Disclosure, **T**ampering | Attacker on shared Wi-Fi sniffs or intercepts traffic to `:8443` | Credential/token theft, session hijacking, forged policy responses | Mandatory TLS 1.2+ (`Caddy`); ESP32 validates `LOCAL_CA_CERT_PEM` (no `setInsecure()`); Android pins `focustag_ca.pem`; Caddy rejects raw IP (`403`) & forces `hub.focustriggerautomation.com` |
| 6 | **Replay attacks** | **T**ampering, **R**epudiation | Attacker replays captured `/api/v1/readers/events` payload | Re-opening expired sessions or altering current student zone | Unique `event_id` idempotency; monotonic `counter` + per-boot `esp_random()` `boot_id` (`COUNTER_REGRESSION` check); `offline_queued=true` events are audit-only and never mutate current zone |
| 7 | **API authorization bypass** | **E**levation of Privilege, **I**nformation Disclosure | Student/Viewer/Operator calls `/api/v1/admin/*` endpoints or manipulates IDs | Unauthorized policy edits, student data access, or manual overrides | Deny-by-default server-side dependencies (`reader_auth`, `device_auth`, role rank checks in `deps.py`); CSRF cookie validation on mutating admin calls; `pytest` positive/negative auth tests |
| 8 | **Super Admin account compromise** | **E**levation of Privilege, **T**ampering | Credential stuffing, weak password, or stolen session cookie | Full control over zones, policies, readers, and student records | Strong password policy; hashed passwords; revocable `admin_sessions` with expiry; `HttpOnly`/`Secure` cookies; mandatory reason + immutable `audit_events` for overrides |
| 9 | **Database data extraction** | **I**nformation Disclosure | SQL injection, exposed `.db` file, or stolen backup blob | Leak of student names, hashed credentials, presence history | Parameterized SQLAlchemy ORM queries; `focustag.db` not served by Caddy/FastAPI; backups Fernet-encrypted (`.db.gz.enc`) before upload to private `pi-backups` container |
| 10 | **Malicious firmware installation** | **T**ampering, **E**levation of Privilege | Attacker flashes rogue firmware over USB to ESP32 | Extracts `secrets.h` Wi-Fi/reader token, sends forged taps | Physical enclosure & port protection; per-reader revocable tokens limit blast radius to 1 zone; enable ESP32 Secure Boot v2 + Flash Encryption for production hardware |
| 11 | **Supply-chain compromise** | **T**ampering | Compromised PyPI/npm/PlatformIO/Gradle package or GitHub Action | Backdoor in Pi hub, dashboard, firmware, or Android APK | Pinned `requirements.txt` & `package-lock.json`; GitHub Actions CI (`repo-hygiene`, `pytest`, `npm ci`); `FOCUSTAG_SITE_CA_PEM` scoped to repo Variables; review dependency updates |
| 12 | **Cloud credential theft** | **I**nformation Disclosure, **E**levation of Privilege | Leak of `AZURE_STORAGE_CONNECTION_STRING` or Azure Portal credentials | Access to `pi-backups` / `audit-archives` blobs or IoT Hub | Backups in `pi-backups` are Fernet-encrypted (useless without `FOCUSTAG_BACKUP_FERNET_KEY`); `allowBlobPublicAccess: false`; Azure MFA & RBAC least privilege; key rotation runbook |
| 13 | **Ransomware & Denial-of-Service (DoS)** | **D**enial of Service | Flood of HTTP/tap requests on Wi-Fi, disk-fill via logs, or Pi OS freeze | Campus check-ins halt or Pi becomes unresponsive | Caddy `request_body max_size 2MB`; UFW LAN-only (`22, 80, 8443`); `MemoryMax` (`512M`/`256M`); `journald` `100M` cap; Pi hardware watchdog (`15s`); offline ESP32 LittleFS queue; 7+ daily encrypted Azure backups |
