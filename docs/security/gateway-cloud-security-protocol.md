# FocusTag Phase 11 — Gateway-to-Cloud Security Protocol

**Status:** Phase 11 Deliverable  
**Applies to:** Raspberry Pi Edge Hub (`raspfta` / IoT Hub device `pi-gateway-01`), [`azure_sync_worker.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/sync/azure_sync_worker.py), and Azure Pilot (`rg-focustag-pilot-uae` in `uaenorth`)

---

## 1. Objective
Prevent an attacker from impersonating the Raspberry Pi gateway (`pi-gateway-01`) to Azure, intercepting or tampering with telemetry/backup traffic in transit, replaying old payloads, or corrupting the local offline sync queue.

---

## 2. Current Pilot Baseline vs. Target Hardened Protocol

| Control | Current Pilot Baseline (Observed) | Target Production / Hardened Protocol |
|---|---|---|
| **Gateway Identity** | IoT Hub SAS connection string (`DeviceId=pi-gateway-01`) in `/etc/focustag/focustag.env` | Unique X.509 gateway certificate (`CN=pi-gateway-01`) issued via [`pki_manager.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/tools/pki_manager.py) |
| **Transport Encryption** | TLS 1.2+ over MQTT (`:8883`) and HTTPS (`:443`) | **TLS 1.3** preferred where supported (Azure Blob `:443` / OpenSSL 3.5 on Debian 13 `trixie`); **TLS 1.2** floor where Azure IoT Hub `:8883` requires it |
| **Gateway Authentication** | Symmetric SAS key (`SharedAccessKey`) | **Mutual TLS (mTLS)** via `IoTHubDeviceClient.create_from_x509_certificate(...)` |
| **Cloud Service Validation** | System CA store (`certifi` / Debian `/etc/ssl/certs`) | Strict hostname + DigiCert/Microsoft Azure root CA chain validation |
| **Request IDs & Replay** | `event_id: "tel-<uuid4>"`, `pi_commit_time` UTC ISO | Unique `event_id`, monotonic `gateway_seq`, `pi_commit_time` skew check |
| **Offline Queue & Backups** | Read-only SQLite + `PRAGMA integrity_check` + gzip + Fernet (`*.db.gz.enc`) | Same + `0640` permissions (`focustag:focustag`) + HMAC/ECDSA manifest signature |

---

## 3. Protocol Controls (Implementation Items 1–12)

### 3.1 Unique Gateway Certificate & Mutual TLS (Items 1, 3)
- Issue a dedicated ECDSA P-256 certificate for `pi-gateway-01` (never shared with ESP32 readers or other gateways):
  - `Subject`: `CN=pi-gateway-01, O=FocusTag, OU=EdgeGateway`
  - `ExtendedKeyUsage`: `clientAuth`
  - `KeyUsage`: `digitalSignature, keyEncipherment`
- Store the private key at `/etc/focustag/certs/pi-gateway-01.key` (`chmod 600`, owner `focustag:focustag`) and certificate at `/etc/focustag/certs/pi-gateway-01.pem` (`chmod 644`).
- Register `pi-gateway-01` in Azure IoT Hub (`focustag-iothub-pilot-lavbb6`) using **X.509 Self-Signed** (primary + secondary thumbprints) or **X.509 CA Signed** authentication, then connect from Python using:
  ```python
  from azure.iot.device import IoTHubDeviceClient, X509
  x509 = X509(
      cert_file="/etc/focustag/certs/pi-gateway-01.pem",
      key_file="/etc/focustag/certs/pi-gateway-01.key",
  )
  client = IoTHubDeviceClient.create_from_x509_certificate(
      hostname="focustag-iothub-pilot-lavbb6.azure-devices.net",
      device_id="pi-gateway-01",
      x509=x509,
  )
  ```

### 3.2 TLS 1.3 Configuration & Cipher Policy (Item 2)
- Debian 13 (`trixie`) ships OpenSSL 3.5, which negotiates **TLS 1.3** (`TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256`) by default for HTTPS (`azure-storage-blob` → `focustagpilotlavbb6.blob.core.windows.net:443`).
- Azure Storage Account `focustagpilotlavbb6` enforces `minimumTlsVersion: TLS1_2` at the control plane; Python `ssl.create_default_context()` upgrades to TLS 1.3 automatically when supported by the server.
- Explicitly forbid SSLv3, TLS 1.0, and TLS 1.1 (`OP_NO_TLSv1 | OP_NO_TLSv1_1`).

### 3.3 Azure Service Identity & Certificate Chain Validation (Items 4, 5, 6)
- **Hostname Verification:** Never disable `check_hostname` or `CERT_REQUIRED`. Clients must verify SANs match `focustag-iothub-pilot-lavbb6.azure-devices.net` and `focustagpilotlavbb6.blob.core.windows.net`.
- **Chain & Expiration Enforcement:** Python `ssl` verifies the full X.509 chain up to the trusted Debian/DigiCert root store (`/etc/ssl/certs/ca-certificates.crt`) and rejects any expired (`notAfter < now`) or not-yet-valid (`notBefore > now`) server certificate.
- **Revocation:** Enforce `systemd-timesyncd` (deployed in Phase 8) so clock skew cannot bypass `notAfter` checks; check CRL/revocation status via [`pki_manager.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/tools/pki_manager.py) for internal CAs and OCSP/system CA updates (`unattended-upgrades` for `ca-certificates`) for Azure endpoints.

### 3.4 Request Identifiers, Replay Protection & Payload Signing (Items 8, 9)
- **Request Identifiers:** Every telemetry message emitted by `collect_minimized_telemetry()` carries a globally unique `event_id` (`tel-<uuid4>`) and UTC timestamp `pi_commit_time`.
- **Replay Window:** Cloud consumers (Azure IoT Hub routing / Log Analytics / ingestion functions) reject or flag telemetry where `|cloud_received_utc - pi_commit_time| > 300s` (unless marked `offline_replay=true` from an authenticated outbox flush).
- **Payload Signing (Sensitive Events & Backup Manifests):** For audit archives (`live-snapshot.json`) and encrypted backups (`focustag-*.db.gz.enc`), compute an ECDSA P-256 or HMAC-SHA256 detached signature over `(sha256(artifact), exported_at, gateway_id)` using the gateway signing key (kept separate from the TLS transport key per Phase 3) and attach it as blob metadata (`x-ms-meta-sig`, `x-ms-meta-sha256`).

### 3.5 Secure Offline Synchronization & Local Queue Protection (Items 10, 11)
- **Local-First Resilience:** `azure_sync_worker.py` opens SQLite in read-only URI mode (`file:<db_path>?mode=ro`) and catches all network/Azure exceptions so internet outages never block campus NFC taps.
- **Queue & Backup Protection:**
  - `/var/lib/focustag/` is `chmod 750`, owned by `focustag:focustag`.
  - `/var/lib/focustag/focustag.db` and `/var/lib/focustag/backups/*.db.gz.enc` are readable only by `focustag` (encrypted at rest with `FOCUSTAG_BACKUP_FERNET_KEY` before leaving the Pi).
  - `/etc/focustag/focustag.env` is `chmod 640`, audited by `auditd` (`-w /etc/focustag/focustag.env -p wa -k focustag_secrets`).
- **Backoff & Integrity:** Failed uploads remain queued locally (`keep_daily=7` minimum) and retry on the next `AZURE_SYNC_INTERVAL_S` (`60s`) cycle with verified `PRAGMA integrity_check == ok`.

### 3.6 Prevent Duplicate Cloud Event Processing (Item 12)
- **Telemetry Deduplication:** Use `event_id` (`tel-<uuid4>`) as the idempotency key in downstream cloud storage/analytics; duplicate deliveries with the same `event_id` are ignored (`INSERT OR IGNORE` / `UPSERT` on `event_id`).
- **Blob Upload Idempotency:** Timestamped backups (`focustag-YYYYMMDDTHHMMSSZ.db.gz.enc`) use immutable UTC timestamps; `live-snapshot.json` uses deterministic overwrite with `exported_at` and SHA-256 metadata so repeated sync cycles never duplicate historical rows.
