# FocusTag Phase 24 — Production Security Certification & Continuous Improvement

**Status:** Phase 24 Deliverable  
**Applies to:** Complete FocusTag System (`raspfta` Raspberry Pi Hub, ESP32-D0WD-V3 + PN532 Readers, Android DPC App, React Dashboard, Azure `rg-focustag-pilot-uae`)

---

## 1. Production Certification Gate (Items 1–12)

> [!IMPORTANT]
> Pilot verification is complete on the bench, **but production sign-off for real college or industrial deployment requires closing all `PROD GATE OPEN` items below** (never treat a pilot bench as production-certified while high-risk gates remain open).

| # | Certification Item | Current Status | Observed Pilot Evidence / Open Production Gate |
|---|---|---|---|
| 1 | **Complete all previous phases** | **Docs & Pilot Complete** | Phases 1–16, 19, and 20 documented under `docs/security/`, `docs/hardware/`, `docs/firmware/`, `deployment/`, `tools/`, and `azure/`. |
| 2 | **Verify every production device identity** | **Pilot Verified / Prod Gate** | `reader-classroom-01`, `reader-library-01`, and `pi-gateway-01` verified. **Prod Gate:** Issue unique X.509 certs (`pki_manager.py`) for every production ESP32 & Pi (`VULN-08`). |
| 3 | **Verify encryption configurations** | **Pilot Verified / Prod Gate** | TLS 1.2+ on `:8443` & Azure, Fernet `.db.gz.enc` backups, `scrypt` + SHA-256 + ECDSA P-256 command signing. **Prod Gate:** Enable ESP32 Flash Encryption (`VULN-07`) and `Argon2id` (`VULN-09`). |
| 4 | **Verify certificate validity** | **VERIFIED (Pilot)** | `sudo focustag pairing-check` passed (`server.pem` issued by `ca.pem`, `200 OK` on `hub.focustriggerautomation.com:8443`); `ca.key` moved offline. |
| 5 | **Verify device revocation** | **VERIFIED (Automated)** | `test_pairing_code_single_use_and_revoked_device_rejected` and `test_at04_unknown_card_and_at22_revoked` passed (`54 passed` suite); CRL support in `pki_manager.py` & `mosquitto.conf`. |
| 6 | **Verify access permissions** | **VERIFIED (Automated & Host)** | `test_api_security.py` & `test_zone_engine.py` verify RBAC/CSRF/BOLA; `harden.sh` enforces `0640`/`0600`, `ufw`, `fail2ban`, `auditd`. |
| 7 | **Verify network isolation** | **Pilot Verified / Prod Gate** | Caddy raw-IP `403`, `ufw` default-deny incoming, `ip_forward=0`. **Prod Gate:** Campus VLAN segmentation + `wg0` WireGuard-only SSH (`firewall-matrix.md`). |
| 8 | **Verify backups and restoration** | **VERIFIED (Automated & Live)** | `test_backup_integrity_and_restore_roundtrip` (`PRAGMA integrity_check == ok`) and live `azure_sync_worker.run_once()` (`backup_uploaded: True`) passed. |
| 9 | **Complete independent penetration testing** | **PENDING (External Tools)** | Automated unit/API tests (`54 passed`) complete; external `Nmap`, `Lynis`, `Greenbone`, `Wireshark`, `OWASP ZAP`, `Burp Suite`, `Semgrep`, `Trivy`, `Binwalk` scans must be executed (`remediation-evidence-and-retest-report.md`). |
| 10 | **Fix critical and high-risk findings** | **OPEN (Prod Gates)** | `VULN-01`..`VULN-04` closed; **High-risk `VULN-06` (DESFire EV2/EV3) and `VULN-07` (ESP32 Secure Boot/Flash Encryption)** must be closed before real campus rollout (`vulnerability-register.md`). |
| 11 | **Perform production readiness review (PRR)** | **Scheduled** | Conduct PRR walkthrough using this checklist once `VULN-06`–`VULN-10` and external VAPT scans are closed. |
| 12 | **Obtain security sign-off** | **PENDING** | Requires signed approval in Section 3 below. |

---

## 2. Continuous Improvement & Ongoing Security Cadence (Items 13–14)

| Cadence | Activity | Owner | Artifact / Tool |
|---|---|---|---|
| **Every Pull Request (CI)** | Run `pytest backend/tests`, `unittest azure/sync`, `Semgrep` SAST, and `Trivy` dependency/Bicep scan. | CI / Backend Lead | `.github/workflows/` |
| **Daily (Automated)** | `unattended-upgrades` on Pi, `focustag-azure-sync` encrypted backup (`< 26h` alert), Azure Monitor KQL alerts (`focustag-logs-pilot-lavbb6`). | Edge / Cloud Lead | `alerts-and-kql.md` |
| **Monthly** | Run `sudo lynis audit system --quick` on Pi, review `/var/log/ufw.log` & `fail2ban-client status sshd`, verify cert expiry (`> 30d`). | Edge / Infra Lead | `harden.sh` / `openssl` |
| **Quarterly** | RBAC & user access review (`GET /api/v1/admin/users`, `az role assignment list`), backup restore drill on spare media, key/secret rotation check. | Security Lead | `azure-iam-matrix.md` |
| **Annually / Major Release** | Independent VAPT (`Nmap`, `Greenbone`, `OWASP ZAP`, `Burp Suite`, `Binwalk`) and Threat Model refresh. | External / Security Lead | `vapt-penetration-testing-report.md` |

---

## 3. Production Security Sign-Off

| Role | Name | Decision (`APPROVED` / `CONDITIONAL` / `HOLD`) | Date | Signature / Notes |
|---|---|---|---|---|
| **Security Lead** | — | `HOLD (Pending VULN-06..10 & VAPT)` | — | Pilot bench verified; close prod gates before campus launch. |
| **Edge / Infrastructure Lead** | — | — | — | — |
| **Firmware / Hardware Lead** | — | — | — | — |
| **Cloud / Azure Lead** | — | — | — | — |
| **Campus IT / Project Sponsor** | — | — | — | — |
