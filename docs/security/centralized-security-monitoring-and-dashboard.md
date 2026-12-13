# FocusTag Phase 19 — Centralized Security Monitoring & Dashboard

**Status:** Phase 19 Deliverable  
**Central SIEM / Log Sink:** Azure Log Analytics Workspace `focustag-logs-pilot-lavbb6` (`rg-focustag-pilot-uae`, `uaenorth`) + Azure Monitor Workbook

---

## 1. Security Log Collection Matrix (All 11 Sources)

| # | Source | Events Collected | Local / Edge Collector | Central Transport to Azure |
|---|---|---|---|---|
| 1 | **ESP32 Devices** (`reader-classroom-01`, `reader-library-01`) | Boot `boot_id`, `firmware_version`, Wi-Fi RSSI, `free_heap`, HTTP/TLS errors, offline queue depth | `POST /api/v1/readers/heartbeat` → SQLite `readers` & `audit_events` | `azure_sync_worker.py` → IoT Hub / `audit-archives` |
| 2 | **PN532 / NFC Events** | Unknown card taps (`UNKNOWN_CARD`), offline replays (`STALE_OFFLINE_EVENT`), duplicate-guard triggers, revoked card taps | `tap_events` table + `focustag-hub` logs | `audit-archives` (`live-snapshot.json`) + `focustag_logs` |
| 3 | **Raspberry Pi OS** | Kernel/OOM/watchdog events, `auditd` (`/etc/focustag/focustag.env`, `/var/lib/focustag/tls`, `sshd_config`) | `systemd-journald` + `/var/log/audit/audit.log` | Azure Monitor Agent (AMA) / Data Collection Rule (DCR) → `Syslog` / custom table |
| 4 | **SSH & VNC** | SSH auth successes/failures, Fail2Ban bans (`sshd` jail), VNC service state (disabled in production) | `/var/log/auth.log` + `/var/log/fail2ban.log` | AMA / journald forwarder → `focustag-logs-pilot-lavbb6` |
| 5 | **Mosquitto MQTT** (`:8883`) | TLS handshake failures, client cert CN mismatches, ACL topic denials (`DENIED`) | `/var/log/mosquitto/mosquitto.log` | AMA file/syslog collector → `focustag-logs-pilot-lavbb6` |
| 6 | **Firewall (`ufw`)** | Blocked inbound/outbound packets (`[UFW BLOCK]`) | `/var/log/ufw.log` (`ufw logging medium`) | AMA Syslog → `focustag-logs-pilot-lavbb6` |
| 7 | **Backend APIs** (`focustag-hub`) | `LOGIN`, `LOGIN_FAILED`, `LOGOUT`, `401`/`403` auth/CSRF/BOLA errors, `audit_events` mutations | `journalctl -u focustag-hub` + SQLite `audit_events` | `audit-archives` + AMA journald |
| 8 | **Azure Control & Data Plane** | RBAC changes, IoT Hub `Connections`/`DeviceTelemetry`, Storage `StorageWrite`/`StorageDelete`, Key Vault `AuditEvent` | Azure Activity Log + Resource Diagnostic Settings | Native Azure → `focustag-logs-pilot-lavbb6` |
| 9 | **Database** (`focustag.db`) | `DATABASE_RESTORED`, `PRAGMA integrity_check` failures, backup age, unauthorized file-access via `auditd` | `audit_events` + `auditd` (`focustag_secrets`) | `audit-archives` + AMA |
| 10 | **Web Dashboard & Caddy** (`:8443`) | Raw-IP `403` blocks, TLS errors, admin UI mutations, CSV exports | `journalctl -u caddy` + `focustag-hub` | AMA / `audit_events` |
| 11 | **Android / iOS Apps** | Pairing claims (`enroll/claim`), revoked device attempts, enforcement mode changes (`ACCESSIBILITY` disabled), command ACKs | `devices`, `policy_acknowledgements`, `audit_events` | `audit-archives` (`live-snapshot.json`) |

---

## 2. Central Security Monitoring Dashboard (Azure Monitor Workbook)

Build a single **FocusTag Security Operations Workbook** in `focustag-logs-pilot-lavbb6` with 5 panels:
1. **Authentication & Brute-Force Panel:** `LOGIN_FAILED` count, Fail2Ban banned IPs, SSH auth failures, Caddy `403` raw-IP probes.
2. **Device & Firmware Integrity Panel:** Active vs. offline readers, `firmware_version` drift per `reader_id`, `boot_id` unexpected resets, `UNKNOWN_CARD` / `STALE_OFFLINE_EVENT` spikes.
3. **MQTT & Certificate Health Panel:** Mosquitto TLS/ACL denials, IoT Hub `Connections` errors, certificate days-to-expiry (`< 30d`).
4. **Admin & Data Governance Panel:** `SUPER_ADMIN` role changes, `/audit/export.csv` downloads, `DATABASE_RESTORED` events, Key Vault `SecretGet` operations.
5. **Network & Service Availability Panel:** `[UFW BLOCK]` top source/dest ports, unexpected outbound connections, `systemd` service restarts (`focustag-hub`, `caddy`, `focustag-azure-sync`, `mosquitto`).
