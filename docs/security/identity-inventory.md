# FocusTag — Cryptographic Identity Inventory

**Document ID:** `SEC-ID-001`  
**Date:** 2026-12-13  
**Policy:** Every device, service, and administrator has a distinct identity. Shared universal credentials are prohibited in production.

| Component | Identity Identifier | Credential / Certificate Type | Scope / Authority | Storage & Protection | Revocation Mechanism |
|---|---|---|---|---|---|
| **ESP32 #1 (Classroom 1)** | `reader-classroom-01` | Unique ECDSA P-256 device cert (`clientAuth`) + unique per-reader `Bearer` token (`secret_hash`) | Submit taps & heartbeats for `zone-classroom-01` only | `secrets.h` / NVS (prod: Flash Encryption) | `pki_manager.py revoke` (CRL) + `POST /api/v1/readers/reader-classroom-01/revoke` |
| **ESP32 #2 (Library)** | `reader-library-01` | Unique ECDSA P-256 device cert (`clientAuth`) + unique per-reader `Bearer` token (`secret_hash`) | Submit taps & heartbeats for `zone-library` only | `secrets.h` / NVS (prod: Flash Encryption) | `pki_manager.py revoke` (CRL) + `POST /api/v1/readers/reader-library-01/revoke` |
| **Raspberry Pi 3B+ Edge Hub** | `pi-gateway-01` / `hub.focustriggerautomation.com` | Gateway LAN TLS server cert (`server.pem`) + IoT Hub X.509 / SAS device identity | Local presence authority; outbound IoT Hub telemetry & Blob backups | `/var/lib/focustag/tls/server.key` (`0640`), `/etc/focustag/focustag.env` (`0600`) | `pki_manager.py revoke` + `az iot hub device-identity update --status disabled` |
| **Azure Services** | System/User-Assigned Managed Identity + Key Vault RBAC | Azure AD Managed Identity + Key Vault secrets (`keyvault.bicep`) | Scoped access to Key Vault, Blob (`pi-backups`, `audit-archives`), IoT Hub | Azure Key Vault (`enableRbacAuthorization: true`) | Disable Managed Identity / remove Azure RBAC assignment |
| **Administrators** | Individual usernames (e.g. `admin-akshat`, `op-01`, `auditor-01`) | Individual Argon2/PBKDF2 password hashes + revocable `admin_sessions` | Role-scoped (`VIEWER`, `OPERATOR`, `SUPER_ADMIN`) | SQLite `admin_users` & `admin_sessions`; `HttpOnly`/`Secure` cookies | Deactivate user / delete `admin_sessions` row |
| **Backend Services** | `focustag-hub`, `focustag-azure-sync` | Dedicated OS user (`focustag`) + read-only SQLite access for sync worker | `focustag-hub`: local API/DB; `focustag-azure-sync`: read-only DB + Azure outbound | Systemd `EnvironmentFile=/etc/focustag/focustag.env`, `ProtectSystem=strict` | Rotate env secrets & restart service |
| **Mobile Applications** | Unique `device_id` per enrolled phone (`devices.id`) | Per-device `Bearer` token (`token_hash`) via one-time pairing token + pinned `focustag_ca.pem` | Own student presence, policy receipt, and ACKs only | Android `EncryptedSharedPreferences` / Keystore (`SecureStore.kt`) | `POST /api/v1/devices/{id}/revoke` |
