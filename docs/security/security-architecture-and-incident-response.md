# FocusTag — Security Architecture & Incident Response

**Document ID:** `SEC-ARCH-001`  
**Date:** 2026-12-13

---

## 1. Security Architecture Summary

### 1.1 Defense-in-Depth Layers
1. **Perimeter & Transport Layer:**
   - Dedicated private Wi-Fi LAN; zero WAN port forwarding.
   - UFW host firewall (`default deny incoming`; only LAN subnets on ports `22`, `80`, `8443`).
   - Caddy reverse proxy (`:8443`) enforcing TLS 1.2+, `hub.focustriggerautomation.com` host allowlist (`403` on raw IP), `2MB` body limit, and security headers (`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `HSTS`).
2. **Identity & Access Control Layer:**
   - **Readers:** Per-reader `X-Reader-Id` + revocable `Bearer` token (`secret_hash`).
   - **Android Devices:** Per-device bearer token (`token_hash`) issued via one-time pairing token.
   - **Admins:** Role-ranked RBAC (`VIEWER < OPERATOR < SUPER_ADMIN`), `HttpOnly`/`Secure` session cookies, CSRF validation, and immutable `audit_events`.
3. **Host & Runtime Layer (Raspberry Pi 3B+):**
   - Non-root service account (`focustag`), `ProtectSystem=strict`, `ProtectHome=true`, `NoNewPrivileges=true`, `MemoryMax` caps, `journald` `100M` limit, SSH `PermitRootLogin no`, and `15s` hardware watchdog.
4. **Data & Cloud Layer (Azure):**
   - Local SQLite WAL with single authoritative writer and versioned transactions.
   - Daily `PRAGMA integrity_check`-verified, gzip-compressed, Fernet-encrypted backups (`pi-backups`) retained for 7+ days locally and 180 days in Azure Blob (`allowBlobPublicAccess: false`, `TLS1_2`).

---

## 2. Incident Response Requirements & Playbooks

### 2.1 General Requirements
- All security incidents must be logged with discovery time, affected `reader_id`/`device_id`/`student_id`, containment actions, root cause, and verification of recovery.
- Never silently delete `audit_events` or `tap_events` during incident handling.

### 2.2 Scenario Playbooks

| Incident | Immediate Containment (0–15 min) | Eradication & Recovery |
|---|---|---|
| **Lost / Stolen Student Phone** | Revoke device in Admin UI (`POST /api/v1/devices/{id}/revoke`) or Students page. | Issue new pairing token only after verifying student identity; review recent `policy_acknowledgements`. |
| **Lost / Cloned NFC Card** | Revoke card credential (`POST /api/v1/cards/{id}/revoke`). | Review `tap_events` for suspicious timestamps; issue replacement card; perform audited manual checkout if stuck in a zone. |
| **Compromised / Tampered ESP32 Reader** | Revoke reader (`POST /api/v1/readers/{id}/revoke`) or rotate secret; inspect physical enclosure/USB port. | Re-flash verified firmware with a new `READER_TOKEN` in `secrets.h`; verify `[HEARTBEAT] HTTP 200` and review `tap_events` during exposure window. |
| **Azure / MQTT Key Exposure** | Rotate IoT Hub key (`az iot hub device-identity renew-key`) and/or Storage account key (`az storage account keys renew`); update `/etc/focustag/focustag.env`. | Restart `focustag-azure-sync`; inspect Azure Activity Log & IoT Hub `Connections` logs for unauthorized access. |
| **Raspberry Pi Physical / OS Compromise** | Isolate Pi from LAN; revoke `pi-gateway-01` in Azure IoT Hub and rotate Storage keys. | Provision a clean Raspberry Pi OS image, run `install.sh` + `harden.sh`, generate a **new** Site CA (`gen_site_ca.py`), restore SQLite DB from latest verified `.db.gz.enc` backup, and re-provision readers/phones. |
| **Ransomware / SD Card Corruption** | Stop `focustag-hub`; preserve logs if forensic review needed. | Re-image MicroSD, decrypt latest clean `.db.gz.enc` from Azure `pi-backups` using `FOCUSTAG_BACKUP_FERNET_KEY`, verify `PRAGMA integrity_check`, and restart services. |
