# FocusTag Phase 11 — Gateway-to-Cloud Communication Testing Report

**Applies to:** `raspfta` (`pi-gateway-01`), [`azure_sync_worker.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/sync/azure_sync_worker.py), Azure IoT Hub `focustag-iothub-pilot-lavbb6`, and Azure Blob Storage `focustagpilotlavbb6`

---

## 1. Automated Unit Tests (Executed & Observed)

Command run on `2026-12-13`:
```powershell
python -m unittest discover -s azure/sync -p "test_*.py" -v
```
Result: **3 tests passed in 0.085s (`OK`)**:
- `test_collect_full_snapshot_excludes_secrets` — `ok`
- `test_collect_minimized_telemetry_without_pii` — `ok`
- `test_create_verified_backup_and_prune` — `ok`

---

## 2. Live Pilot Cloud Sync Verification (Observed on `raspfta`)

Executed on Raspberry Pi `raspfta` via `/opt/focustag/.venv/bin/python` calling `azure_sync_worker.run_once()`:
```text
{'telemetry_sent': True, 'backup_uploaded': True, 'backup_file': '/var/lib/focustag/backups/focustag-20261213T145926Z.db.gz.enc'}
```
- Confirms end-to-end TLS delivery to `focustag-iothub-pilot-lavbb6.azure-devices.net` and encrypted backup upload (`.db.gz.enc`) to `focustagpilotlavbb6.blob.core.windows.net`.

---

## 3. Hardened mTLS, TLS 1.3 & Replay Protection Verification Matrix

Run these checks on `raspfta` after provisioning the X.509 gateway certificate (`/etc/focustag/certs/pi-gateway-01.pem` + `.key`) to promote the pilot SAS connection to full mTLS:

| Test ID | Control Tested | Verification Command / Method | Expected Result | Status |
|---|---|---|---|---|
| `GC-01` | TLS 1.3 negotiation (Blob Storage) | `openssl s_client -connect focustagpilotlavbb6.blob.core.windows.net:443 -tls1_3 -brief` | Negotiates `TLSv1.3` with valid `Verify return code: 0 (ok)` | `PENDING` |
| `GC-02` | TLS 1.2+ & hostname validation (IoT Hub) | `openssl s_client -connect focustag-iothub-pilot-lavbb6.azure-devices.net:8883 -verify_hostname focustag-iothub-pilot-lavbb6.azure-devices.net` | Chain verified (`Verify return code: 0 (ok)`), SAN matches IoT Hub | `PENDING` |
| `GC-03` | Reject TLS 1.0 / 1.1 downgrade | `openssl s_client -connect focustagpilotlavbb6.blob.core.windows.net:443 -tls1_1` | Handshake rejected / protocol alert | `PENDING` |
| `GC-04` | Mutual TLS gateway auth | Connect with `IoTHubDeviceClient.create_from_x509_certificate(...)` using `pi-gateway-01.pem` & `.key` | `send_message()` succeeds; Azure IoT Hub logs authenticated connection for `pi-gateway-01` | `PENDING` |
| `GC-05` | Reject wrong/revoked gateway cert | Attempt connection with an unregistered or disabled X.509 thumbprint | IoT Hub rejects connection (`UnauthorizedError` / TLS alert) | `PENDING` |
| `GC-06` | Certificate expiration check | `openssl x509 -in /etc/focustag/certs/pi-gateway-01.pem -noout -checkend 2592000` | Exit `0` (valid > 30 days) | `PENDING` |
| `GC-07` | Request IDs & deduplication | Send two telemetry messages with identical `event_id` (`tel-...`) | Cloud consumer processes once and ignores duplicate `event_id` | `PENDING` |
| `GC-08` | Offline resilience & queue protection | Disconnect Pi WAN, run `run_once()`, reconnect WAN | Local NFC taps unaffected; encrypted `.db.gz.enc` retained locally and uploaded upon reconnect | `PENDING` |
| `GC-09` | Local secret & queue permissions | `stat -c "%a %U:%G %n" /etc/focustag/focustag.env /var/lib/focustag/focustag.db` | `640` / `focustag` (no world-read permissions) | `PENDING` |
| `GC-10` | Auditd secret-access logging | `sudo ausearch -k focustag_secrets -ts recent` | Records any write/attribute change to `/etc/focustag/focustag.env` | `PENDING` |
