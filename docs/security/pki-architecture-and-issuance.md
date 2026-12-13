# FocusTag — PKI Architecture & Certificate Issuance Process

**Document ID:** `SEC-PKI-001`  
**Date:** 2026-12-13  
**Completion Criterion:** No production device or service relies on a shared universal credential.

---

## 1. PKI Hierarchy & Offline Root Protection

```text
[Offline Root CA]  (FocusTag Root CA — ECDSA P-256, 10-year validity)
   │  Private key (`ca.key`) kept OFFLINE on encrypted air-gapped USB / hardware token;
   │  NEVER stored on ESP32s, Android phones, or public Git.
   ▼
   ├──► [Gateway Identity: pi-gateway-01]
   │       • LAN Server Cert (`server.pem`, ECDSA P-256, 825 days, SAN: hub.focustriggerautomation.com, IP)
   │       • Azure IoT Hub X.509 Client Cert (thumbprint registered on `pi-gateway-01`)
   │
   ├──► [ESP32 #1: reader-classroom-01]
   │       • Unique ECDSA P-256 device keypair + X.509 Client Cert (`clientAuth`, 365 days)
   │       • Unique per-reader API Bearer credential (`secret_hash` in SQLite)
   │
   ├──► [ESP32 #2: reader-library-01]
   │       • Unique ECDSA P-256 device keypair + X.509 Client Cert (`clientAuth`, 365 days)
   │       • Unique per-reader API Bearer credential (`secret_hash` in SQLite)
   │
   └──► [X.509 CRL (`crl.pem`)]
           • Signed by CA on every revocation; enforced at reverse proxy / registry.
```

---

## 2. Certificate Issuance Policies

| Profile | Subject CN | Algorithm | Validity | Key Usage / EKU | SANs |
|---|---|---|---|---|---|
| **Root CA** | `FocusTag Site Root CA` | ECDSA P-256 (SHA-256) | 3650 days (10 yr) | `keyCertSign`, `cRLSign`, `BasicConstraints(ca=True, pathlen=0)` | None |
| **Pi Gateway Server** | `hub.focustriggerautomation.com` | ECDSA P-256 (SHA-256) | 825 days (~27 mo) | `digitalSignature`, `keyEncipherment`, `serverAuth` | DNS + Pi LAN IP |
| **Pi Gateway Client (IoT Hub)** | `pi-gateway-01` | ECDSA P-256 (SHA-256) | 365 days (1 yr) | `digitalSignature`, `clientAuth` | `URI:urn:focustag:gateway:pi-gateway-01` |
| **ESP32 Reader Device** | `<reader_id>` (e.g. `reader-classroom-01`) | ECDSA P-256 (SHA-256) | 365 days (1 yr) | `digitalSignature`, `clientAuth` | `URI:urn:focustag:reader:<reader_id>` |

---

## 3. Lifecycle Operations (`tools/pki_manager.py`)

1. **Initialize Offline Root CA:**
   ```bash
   python tools/pki_manager.py init-ca --out /secure/offline-ca
   ```
   Stores `ca.pem` (public) and `ca.key` (`chmod 0600`, kept offline).
2. **Issue Unique Device / Gateway Certificates:**
   ```bash
   python tools/pki_manager.py issue --ca-dir /secure/offline-ca --out /tmp/certs --id reader-classroom-01 --role reader
   python tools/pki_manager.py issue --ca-dir /secure/offline-ca --out /tmp/certs --id reader-library-01 --role reader
   python tools/pki_manager.py issue --ca-dir /secure/offline-ca --out /tmp/certs --id pi-gateway-01 --role gateway
   ```
   Each issuance generates a unique ECDSA P-256 private key (`0600`), records the serial, subject, SHA-256 thumbprint, and expiry in `identity-registry.json`, and outputs the cert/key pair.
3. **Expiration Monitoring:**
   ```bash
   python tools/pki_manager.py check-expiry --registry /secure/offline-ca/identity-registry.json --warn-days 30
   ```
   Exits non-zero if any active certificate is expired or within 30 days of expiration.
4. **Rotation (Zero-Downtime):**
   - Generate a new keypair & certificate (`issue`) 30 days before expiry.
   - For **Pi Gateway → IoT Hub:** register new SHA-256 thumbprint as **secondary** X.509 thumbprint on `pi-gateway-01`, deploy new cert to Pi, promote to primary, then revoke old cert.
   - For **Caddy / ESP32:** deploy new `server.pem` (signed by same `ca.pem`) and reload Caddy (`systemctl reload caddy`).
5. **Revocation:**
   ```bash
   python tools/pki_manager.py revoke --ca-dir /secure/offline-ca --serial <HEX_SERIAL> --reason keyCompromise
   ```
   Marks the certificate `REVOKED` in `identity-registry.json` and regenerates a CA-signed **`crl.pem`**. Immediately pair with `POST /api/v1/readers/{id}/revoke` on the Pi hub.

---

## 4. Private Key Protection Controls
- **Root CA (`ca.key`):** Stored offline; never placed on ESP32 flash, Android APKs, or Git.
- **Pi Gateway (`server.key`):** `0640` owned by `focustag:focustag`, readable only by `focustag` and `caddy`.
- **ESP32 Devices:** Unique per-device `READER_TOKEN` + device key in git-ignored `secrets.h` / NVS; enable ESP32 Flash Encryption & Secure Boot v2 for production hardware.
- **Cloud Secrets:** Stored in **Azure Key Vault** (`azure/infrastructure/keyvault.bicep`) using Azure RBAC + Managed Identity rather than static shared keys.
