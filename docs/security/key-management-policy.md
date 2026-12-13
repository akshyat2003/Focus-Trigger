# FocusTag — Cryptographic Key Management Policy

**Document ID:** `SEC-KMP-001`  
**Date:** 2026-12-13  
**Scope:** All cryptographic keys, certificates, and authentication secrets across FocusTag hardware, Raspberry Pi edge hub, Android app, and Azure cloud.

---

## 1. Cryptographic Key Hierarchy

```text
Tier 1 — Offline Root Signing Key (`ca.key`, ECDSA P-256)
  │  Stored OFFLINE (encrypted removable media / hardware vault).
  │  NEVER stored on Raspberry Pi, ESP32 flash, Android APK, or Git.
  ▼
Tier 2 — Service & Device Leaf Signing/Auth Keys
  ├── Pi Gateway TLS Key (`server.key`, ECDSA P-256) — TLS server identity
  ├── Pi IoT Hub Key (`pi-gateway-01` X.509 / SAS) — Azure IoT Hub auth
  ├── ESP32 Reader Keys/Tokens (`reader-classroom-01`, `reader-library-01`)
  └── Android Device Keys/Tokens (Android Keystore / `EncryptedSharedPreferences`)
  
Tier 3 — Data Encryption Keys (DEKs) & Session Keys
  ├── Backup Encryption Key (`FOCUSTAG_BACKUP_FERNET_KEY` — AES-128-CBC + HMAC-SHA256)
  ├── Admin Session / CSRF Secrets (`focustag.db` `admin_sessions`)
  └── Credential Hash Keys (SHA-256 / Argon2 / PBKDF2 in `backend/app/security.py`)
```

---

## 2. Mandatory Key Separation & Generation Rules

1. **Strict Separation of Signing vs. Encryption Keys:**
   - **Signing / Identity Keys** (ECDSA P-256 `ca.key`, `server.key`, device leaf keys) are used **only** for X.509 certificate signing, TLS handshakes, and CRL issuance—never for bulk data encryption.
   - **Data Encryption Keys** (`FOCUSTAG_BACKUP_FERNET_KEY`) are used **only** for encrypting SQLite backup archives (`.db.gz.enc`).
2. **CSPRNG Generation Only:**
   - Python: `cryptography.hazmat.primitives.asymmetric.ec.generate_private_key(ec.SECP256R1())`, `Fernet.generate_key()`, `secrets.token_urlsafe(32)`.
   - ESP32: Hardware TRNG (`esp_random()`).
3. **Zero Hardcoded Keys & Zero Secrets in Git:**
   - Production keys are never placed in source files. `.gitignore` and CI (`repo-hygiene` in `.github/workflows/ci.yml`) block `.env*`, `.pem`, `.key`, `.crt`, `.p12`, `.pfx`, `secrets.h`, and `.db` files.
4. **Environment Separation (Dev / Test / Prod):**
   - **CI / Dev:** Uses throwaway CAs (`tools/gen_site_ca.py` in `$RUNNER_TEMP`) and test fixtures (`backend/tests/`).
   - **Pilot / Prod:** Uses a dedicated offline Root CA, dedicated Azure Key Vault (`azure/infrastructure/keyvault.bicep`), and distinct device/reader credentials.
5. **Root CA Key Removal from Raspberry Pi:**
   - `ca.key` must **not** remain on the Raspberry Pi after `server.pem` is issued. Move `/var/lib/focustag/tls/ca.key` to encrypted offline storage and remove it from the Pi (`shred -u` / `rm`).
6. **Least Privilege & Key Operation Auditing:**
   - Pi keys: `/etc/focustag/focustag.env` (`0600`), `/var/lib/focustag/tls/server.key` (`0640`, `focustag:caddy`).
   - Cloud keys: Azure Key Vault RBAC (`enableRbacAuthorization: true`).
   - Auditing: Every reader/device/admin token creation, rotation, and revocation writes an immutable `audit_events` row on the Pi; Azure Key Vault & IoT Hub log administrative operations to Log Analytics (`focustag-logs-pilot-lavbb6`).
