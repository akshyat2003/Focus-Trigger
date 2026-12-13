# FocusTag Phase 20 — Remediation Evidence & Retest Report

**Date:** `2026-12-13`  
**Scope:** Verified fixes and automated security test evidence observed in the FocusTag repository and `raspfta` pilot environment.

---

## 1. Verified Remediation Evidence (Directly Observed)

| Control / Vuln | Verification Command / Action | Observed Output / Result | Status |
|---|---|---|---|
| **Backend API Security & DB Isolation (`54` tests)** | `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` | **`54 passed, 1 warning in 12.50s`** — includes `test_api_security.py` (unauth `401`, RBAC `403`, CSRF `403`, logout revocation, BOLA `401`/`403`, SQLi safety) and `test_db_isolation_and_restore.py` (cross-student device isolation + `PRAGMA integrity_check == ok` backup/restore). | **PASS** |
| **Azure Sync & Encrypted Backup (`3` tests)** | `python -m unittest discover -s azure/sync -p "test_*.py" -v` | **`Ran 3 tests in 0.085s - OK`** (`test_collect_full_snapshot_excludes_secrets`, `test_collect_minimized_telemetry_without_pii`, `test_create_verified_backup_and_prune`). | **PASS** |
| **Pi OS Hardening (`VULN-02`)** | `sudo bash /opt/focustag/deployment/raspberry-pi/harden.sh` + `sudo fail2ban-client status sshd` + `sudo auditctl -l` | `Phase 8 OS hardening complete.`, `fail2ban` `sshd` jail active, 4 `auditd` watch rules loaded (`focustag_secrets`, `focustag_tls`, `sshd_config`), `ufw` active (`default deny incoming`). | **PASS** |
| **Domain TLS & Pairing Check** | `sudo focustag pairing-check` on `raspfta` | `OK server.pem was issued by ca.pem`; `OK https://hub.focustriggerautomation.com:8443/api/v1/health answered 200 over HTTPS with this CA`. | **PASS** |
| **Raw-IP Dashboard Block (`VULN-01`)** | `curl.exe -skI https://10.246.199.246:8443/api/v1/health` | `HTTP/1.1 403 Forbidden` with `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. | **PASS** |
| **Live Azure IoT Hub + Blob Sync** | `azure_sync_worker.run_once()` on `raspfta` | `{'telemetry_sent': True, 'backup_uploaded': True, 'backup_file': '/var/lib/focustag/backups/focustag-20261213T145926Z.db.gz.enc'}`. | **PASS** |

---

## 2. Pending External Tool Scans & Retest Sign-Off

The following external VAPT scans from [`vapt-penetration-testing-report.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/vapt-penetration-testing-report.md) have not yet been executed in this environment and remain **REQUIRED** before full campus production launch:

| Tool | Target | Status | Sign-Off Date / Reviewer |
|---|---|---|---|
| `Nmap` (full TCP/UDP) | `10.246.199.246` | `PENDING` | — |
| `Lynis` | `raspfta` OS baseline | `PENDING` | — |
| `Greenbone` | `10.246.199.246` | `PENDING` | — |
| `Wireshark` / `tshark` | LAN TLS & MQTTS traffic | `PENDING` | — |
| `OWASP ZAP` & `Burp Suite` | `hub.focustriggerautomation.com:8443` | `PENDING` | — |
| `Semgrep` & `Trivy` | Full repo SAST / SCA / Bicep IaC | `PENDING` | — |
| `Binwalk` | `firmware.bin` | `PENDING` | — |
