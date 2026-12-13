# FocusTag Phase 20 — Remediation Evidence & Retest Report

**Date:** `2026-12-13`  
**Scope:** Verified fixes and automated security test evidence observed in the FocusTag repository and `raspfta` pilot environment.

---

## 1. Verified Remediation Evidence (Directly Observed)

| Control / Vuln | Verification Command / Action | Observed Output / Result | Status |
|---|---|---|---|
| **Backend API Security & DB Isolation (`55` tests)** | `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` | **`55 passed, 1 warning in 13.00s`** — includes `test_api_security.py` (unauth `401`, RBAC `403`, CSRF `403`, logout revocation, BOLA `401`/`403`, SQLi safety, login brute-force `429 RATE_LIMITED`) and `test_db_isolation_and_restore.py`. | **PASS** |
| **Azure Sync & Encrypted Backup (`4` tests)** | `python -m unittest discover -s azure/sync -p "test_*.py" -v` | **`Ran 4 tests in 0.050s - OK`** (includes `test_dispatch_iothub_telemetry_prefers_x509_mtls`). | **PASS** |
| **Pi OS Hardening (`VULN-02`)** | `sudo bash /opt/focustag/deployment/raspberry-pi/harden.sh` + `sudo fail2ban-client status sshd` + `sudo auditctl -l` | `Phase 8 OS hardening complete.`, `fail2ban` `sshd` jail active, 4 `auditd` watch rules loaded (`focustag_secrets`, `focustag_tls`, `sshd_config`), `ufw` active (`default deny incoming`). | **PASS** |
| **Domain TLS & Pairing Check** | `sudo focustag pairing-check` on `raspfta` | `OK server.pem was issued by ca.pem`; `OK https://hub.focustriggerautomation.com:8443/api/v1/health answered 200 over HTTPS with this CA`. | **PASS** |
| **Raw-IP Dashboard Block (`VULN-01`, `VULN-09`)** | `curl.exe -skI https://10.246.199.246:8443/api/v1/health` & `nmap -Pn -sV -p 1-10000 10.246.199.246` | `HTTP/1.1 403 Forbidden` with `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. | **PASS** |
| **Nmap Port Scan & Retest (`raspfta`)** | `nmap -Pn -p 1-10000 10.246.199.246` (Nmap `7.95`, `2.13s`) | **Retest PASS (`VULN-11` closed):** `9997` closed ports; only `22/tcp` (`ssh`), `80/tcp` (`http`), `8443/tcp` (`https-alt`) open after masking `rpcbind` & `avahi-daemon`. | **PASS** |
| **Lynis System Audit (`raspfta`)** | `sudo lynis audit system --quick` (Lynis `3.1.4`, `259` tests) | **Hardening Index: `67`**. Firewall `[V]`, `auditd` `[ENABLED]`, `fail2ban` `[ENABLED]`. `2` warnings (`PKGS-7388`, `PKGS-7392`: `1` package upgrade pending), `47` suggestions (`rpcbind`, `avahi-daemon`, SSH forwarding, `sysctl`). | **EXECUTED (Baseline Recorded)** |
| **Live Azure IoT Hub (X.509 mTLS) + Blob Sync (`VULN-08`)** | `azure_sync_worker.run_once()` on `raspfta` (`AZURE_IOTHUB_CERT_FILE` + `AZURE_IOTHUB_KEY_FILE`) | `{'telemetry_sent': True, 'backup_uploaded': True, 'snapshot_uploaded': True, 'backup_file': '/var/lib/focustag/backups/focustag-20261213T185839Z.db.gz.enc'}` (`VULN-08` closed). | **PASS** |

---

## 2. Pending External Tool Scans & Retest Sign-Off

The following external VAPT scans from [`vapt-penetration-testing-report.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/vapt-penetration-testing-report.md) have not yet been executed in this environment and remain **REQUIRED** before full campus production launch:

| Tool | Target | Status | Sign-Off Date / Reviewer |
|---|---|---|---|
| `Nmap` (`-p 1-10000`) | `10.246.199.246` | **DONE** (`2026-12-14`, `111/tcp rpcbind` flagged as `VULN-11`) | Automated / Pilot |
| `Lynis` (`3.1.4`) | `raspfta` OS baseline | **DONE** (`2026-12-14`, Hardening Index `67`) | Automated / Pilot |
| `Greenbone` | `10.246.199.246` | `PENDING` | — |
| `Wireshark` / `tshark` | LAN TLS & MQTTS traffic | `PENDING` | — |
| `OWASP ZAP` & `Burp Suite` | `hub.focustriggerautomation.com:8443` | `PENDING` | — |
| `Semgrep` & `Trivy` | Full repo SAST / SCA / Bicep IaC | `PENDING` | — |
| `Binwalk` | `firmware.bin` | `PENDING` | — |
