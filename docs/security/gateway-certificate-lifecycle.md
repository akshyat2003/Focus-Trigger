# FocusTag Phase 11 — Gateway Certificate Lifecycle

**Applies to:** Gateway Device `pi-gateway-01` (`raspfta`) and Azure IoT Hub `focustag-iothub-pilot-lavbb6`

---

## 1. Lifecycle Overview

| Stage | Cadence / Trigger | Responsible Component | Security Control |
|---|---|---|---|
| **1. Issuance** | Initial provisioning or replacement | Offline CA / [`pki_manager.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/tools/pki_manager.py) | ECDSA P-256 key generated on Pi (key never leaves Pi); CSR signed offline; 365-day validity (`clientAuth` EKU) |
| **2. Registration** | Before first mTLS connection | Azure IoT Hub (`pi-gateway-01`) | Register primary SHA-256 thumbprint (or upload root CA for CA-signed verification) |
| **3. Storage** | Continuous | Pi `/etc/focustag/certs/` | `pi-gateway-01.key` (`0600`, `focustag:focustag`); `pi-gateway-01.pem` (`0644`); monitored by `auditd` |
| **4. Monitoring** | Daily (`focustag` health check) | `openssl x509 -checkend` | Alert at **30 days** remaining (`2592000s`); critical alert at **7 days** |
| **5. Renewal** | At ≤ 30 days remaining | Admin + IoT Hub Dual-Thumbprint | Generate new keypair → register as **Secondary Thumbprint** in IoT Hub → switch Pi config → verify → remove old primary |
| **6. Revocation** | Suspected compromise / lost Pi | Admin + Azure IoT Hub + CRL | Disable `pi-gateway-01` in IoT Hub (`--status disabled`), delete thumbprint, add cert serial to CRL via `pki_manager.py`, rotate `FOCUSTAG_BACKUP_FERNET_KEY` |

---

## 2. Zero-Downtime Renewal Procedure (Dual-Thumbprint Swap)

1. **Generate new key & certificate on Pi** (`pi-gateway-01.new.key`, `pi-gateway-01.new.pem`).
2. **Compute SHA-1/SHA-256 thumbprint** of `pi-gateway-01.new.pem`:
   ```bash
   openssl x509 -in /etc/focustag/certs/pi-gateway-01.new.pem -noout -fingerprint -sha256
   ```
3. **Register as Secondary Thumbprint** on `pi-gateway-01` in Azure IoT Hub (`focustag-iothub-pilot-lavbb6`) while keeping the active Primary Thumbprint intact.
4. **Atomically swap cert/key on Pi** (`mv` + `chmod 600`) and restart `focustag-azure-sync`:
   ```bash
   sudo systemctl restart focustag-azure-sync
   sudo journalctl -u focustag-azure-sync -n 20 --no-pager
   ```
5. **Confirm telemetry succeeds** in Azure IoT Hub, then promote the new thumbprint to Primary and clear the old thumbprint.

---

## 3. Expiration Check Command

Run on `raspfta` (or via automated cron/systemd timer) to fail if the gateway certificate expires within 30 days:

```bash
openssl x509 -in /etc/focustag/certs/pi-gateway-01.pem -noout -checkend 2592000
```
- Exit code `0`: Valid for > 30 days.
- Exit code `1`: Renewal required immediately.
