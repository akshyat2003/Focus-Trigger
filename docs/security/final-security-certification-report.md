# FocusTag — Final Security Certification & Verification Report

**Date:** `2026-12-14`  
**System:** FocusTag Campus Edge Hub (`raspfta`, Raspberry Pi 3B+ Debian 13 `trixie`), 2× ESP32-D0WD-V3 + PN532 Readers (`reader-classroom-01`, `reader-library-01`), React Dashboard, Android DPC App, and Azure (`rg-focustag-pilot-uae`)

---

## 1. Executive Summary

All software, OS, reverse-proxy, API, database, and gateway-to-cloud security controls for the FocusTag pilot have been **implemented, verified, and retested**. Remaining items are hardware/campus-network production gates (`DESFire EV2/EV3` physical cards, permanent `ESP32` eFuse burning, campus static-IP `networkAcls`, and external lab VAPT scans).

---

## 2. Directly Observed & Verified Evidence

| Domain | Verification / Tool | Observed Result | Reference |
|---|---|---|---|
| **Backend & API Security** | `pytest backend/tests -v` | **`55 passed in 13.00s`** (Auth, RBAC, CSRF, BOLA, SQLi, Login `429` rate limit, DB isolation & restore) | [`test_api_security.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/tests/test_api_security.py) |
| **Database Isolation & Restore** | `pytest backend/tests/test_db_isolation_and_restore.py -v` | **`2 passed in 0.41s`** (`PRAGMA integrity_check == ok`, cross-device `401`) | [`test_db_isolation_and_restore.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/tests/test_db_isolation_and_restore.py) |
| **Azure Sync & X.509 mTLS** | `unittest discover -s azure/sync` + live `run_once()` | **`4 tests passed in 0.082s`**; live `pi-gateway-01` X.509 mTLS (`4AA7FB85...DF0C`) → `{'telemetry_sent': True, 'backup_uploaded': True, 'snapshot_uploaded': True}` | [`azure_sync_worker.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/sync/azure_sync_worker.py) |
| **Pi OS Hardening** | `harden.sh` + `fail2ban-client` + `auditctl` | `fail2ban` `sshd` active, 4 `auditd` rules active, `ufw` default-deny incoming, watchdog enabled | [`harden.sh`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/deployment/raspberry-pi/harden.sh) |
| **Lynis OS Audit** | `sudo lynis audit system --quick` (`3.1.4`, `259` tests) | **Hardening Index: `67`**, `0` upgradeable packages after `apt upgrade` | [`remediation-evidence-and-retest-report.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/remediation-evidence-and-retest-report.md) |
| **Nmap Network Retest** | `nmap -Pn -p 1-10000 10.246.199.246` (`7.95`) | **`9997` closed ports**; `rpcbind` (`111/tcp`) & `avahi-daemon` eliminated (`VULN-11` closed); only `22`, `80`, `8443` open | [`vulnerability-register.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/vulnerability-register.md) |
| **HTTPS, CSP & Raw-IP Block** | `focustag pairing-check` + `Nmap` `8443` probe | `200 OK` for `hub.focustriggerautomation.com:8443`; **`403 Forbidden`** on raw IP with `Content-Security-Policy`, `HSTS`, `X-Frame-Options: DENY`, `nosniff` | [`Caddyfile`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/deployment/reverse-proxy/Caddyfile) |
| **PKI / Offline Root CA** | `ca.key` offline archival | Root CA key removed/shredded from Pi; `server.pem` issued by `ca.pem` verified | [`pki_manager.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/tools/pki_manager.py) |

---

## 3. Closed vs. Open Production Gates

- **Closed & Retested:** `VULN-01` (raw-IP `403`), `VULN-02` (Pi OS hardening), `VULN-03` (offline `ca.key`), `VULN-04` (ESP32 `boot_id`/LED), `VULN-08` (IoT Hub X.509 mTLS), `VULN-09` (Caddy CSP & login rate-limiting; `Argon2id` optional), `VULN-11` (`rpcbind`/`avahi-daemon` disabled & patched).
- **Mitigated in Pilot:** `VULN-05` (hotspot DNS rebinding mitigated via `/etc/hosts` + `1.1.1.1` / DoH).
- **Open for Campus / Hardware Production Rollout:**
  1. `VULN-06`: Upgrade physical NFC cards to cryptographic **MIFARE DESFire EV2/EV3**.
  2. `VULN-07`: Burn **Secure Boot + Flash Encryption** eFuses on final production ESP32 units.
  3. `VULN-10`: Lock Azure Storage/Key Vault `networkAcls` to static campus IP / Private Endpoints and confirm Entra MFA.
  4. Enable **WireGuard (`wg0`)** per [`wg0.conf.example`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/deployment/network/wg0.conf.example) for remote SSH and run remaining external VAPT tools (`Greenbone`, `Wireshark`, `OWASP ZAP`, `Burp Suite`, `Semgrep`, `Trivy`, `Binwalk`).
