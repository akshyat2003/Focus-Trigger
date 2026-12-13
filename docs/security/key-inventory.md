# FocusTag — Cryptographic Key Inventory

**Document ID:** `SEC-KI-001`  
**Date:** 2026-12-13

| Key ID | Purpose | Algorithm / Type | Usage Class | Storage Location | Rotation Cadence |
|---|---|---|---|---|---|
| `KEY-CA-ROOT` | Signs `server.pem`, device certs & `crl.pem` | ECDSA P-256 | Signing (Offline) | Offline encrypted vault (remove from Pi after issuance) | 10 years (or immediate on compromise) |
| `KEY-PI-TLS` | Terminates HTTPS/WSS (`:8443`) on Caddy | ECDSA P-256 | TLS Server Auth | Pi `/var/lib/focustag/tls/server.key` (`0640`) | Every 12–24 months (warn at 30 days) |
| `KEY-BACKUP-DEK` | Encrypts SQLite backups (`*.db.gz.enc`) | Fernet (AES-128-CBC + HMAC-SHA256) | Data Encryption | Pi `/etc/focustag/focustag.env` (`0600`) + Azure Key Vault / offline copy | Every 90–180 days |
| `KEY-IOTHUB-GW` | Authenticates `pi-gateway-01` to Azure IoT Hub | SAS / X.509 P-256 | Gateway Auth | Pi `/etc/focustag/focustag.env` (`0600`) + Azure Key Vault | Every 90 days (via primary/secondary swap) |
| `KEY-BLOB-STORAGE` | Uploads encrypted backups & archives to `focustagpilotlavbb6` | Azure Storage Key / Scoped SAS | Cloud Storage Auth | Pi `/etc/focustag/focustag.env` (`0600`) + Azure Key Vault | Every 90 days |
| `KEY-READER-01` | Authenticates `reader-classroom-01` | 256-bit CSPRNG token + P-256 device key | Reader Auth | ESP32 #1 `secrets.h` / NVS; `secret_hash` in SQLite | Every 180 days or on tamper |
| `KEY-READER-02` | Authenticates `reader-library-01` | 256-bit CSPRNG token + P-256 device key | Reader Auth | ESP32 #2 `secrets.h` / NVS; `secret_hash` in SQLite | Every 180 days or on tamper |
| `KEY-DEVICE-APP` | Authenticates enrolled student Android app | 256-bit CSPRNG token | Mobile Device Auth | Android Keystore (`SecureStore.kt`); `token_hash` in SQLite | On re-enrollment or revocation |
| `KEY-ADMIN-PW` | Verifies admin console login | Salted password hash | Admin Auth | SQLite `admin_users.password_hash` | Per institutional password policy |
