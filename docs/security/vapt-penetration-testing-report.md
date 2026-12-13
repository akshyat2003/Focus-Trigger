# FocusTag Phase 20 — Vulnerability Assessment & Penetration Testing (VAPT) Report

**Status:** Phase 20 Deliverable  
**Scope:** Complete 10-target FocusTag ecosystem (`raspfta` Raspberry Pi 3B+, 2× ESP32-D0WD-V3 + PN532 readers, Mosquitto `:8883`, Hotspot/Campus Network, FastAPI Backend, Azure `rg-focustag-pilot-uae`, SQLite DB, React Web Dashboard, Android DPC App)

---

## 1. Ten-Target Testing Scope & Tool Mapping

| Target | Testing Scope | Primary Tools |
|---|---|---|
| **Raspberry Pi (`raspfta`)** | OS hardening, `systemd` services, `ufw`, `fail2ban`, `auditd`, file permissions | `Lynis`, `Nmap`, `Greenbone` |
| **ESP32 (`reader-classroom-01`, `reader-library-01`)** | Firmware binary inspection, flash encryption/secure boot eFuses, device identity | `Binwalk`, `espefuse.py`, `Semgrep` |
| **PN532 / NFC** | Card authentication, UID cloning exposure, replay & duplicate-guard resistance | Hardware test harness, `Wireshark` (TLS capture) |
| **MQTT (`:8883`)** | Anonymous rejection, client cert auth, ACL topic isolation, TLS 1.2+ | `Nmap`, `Wireshark`, `mosquitto_pub`/`sub` |
| **Network** | Segmentation, exposed ports, raw-IP `403`, discovery services disabled | `Nmap`, `Greenbone`, `Wireshark` |
| **Backend (`backend/app/`)** | Auth, RBAC, CSRF, BOLA, SQLi, error handling, dependency CVEs | `OWASP ZAP`, `Burp Suite`, `Semgrep`, `Trivy`, `pytest` |
| **Azure (`rg-focustag-pilot-uae`)** | Entra/RBAC, Key Vault, Storage public access, IoT Hub TLS/auth | `Trivy` (Bicep IaC scan), Azure Defender CSPM |
| **Database (`focustag.db`)** | Encryption at rest, key separation, restore integrity, cross-object isolation | `pytest`, `Trivy`, `auditctl` |
| **Web (`dashboard/`)** | **OWASP ASVS** (XSS, CSRF, CSP, `HttpOnly` cookies, clickjacking) | `OWASP ZAP`, `Burp Suite`, `Semgrep`, `Trivy` |
| **Mobile (`android/`)** | **OWASP MASVS** (CA pinning, ECDSA command verification, keystore, APK signing) | `Semgrep`, `Trivy`, APK/MobSF static checks |

---

## 2. Exact VAPT Execution Commands (9 Required Tools)

Run these commands from an authorized security workstation / Pi admin shell and attach raw logs as artifacts:

```bash
# 1. Nmap (Network & Pi service exposure)
nmap -Pn -sV -sC -p 1-10000 10.246.199.246 -oN nmap-pi-tcp.txt
nmap -Pn -sU -p 5353,5355,51820 10.246.199.246 -oN nmap-pi-udp.txt

# 2. Lynis (On Raspberry Pi raspfta — OS hardening audit)
sudo lynis audit system --quick | tee lynis-raspfta.txt

# 3. Greenbone / OpenVAS (Network vulnerability scan against 10.246.199.246)
# Target: 10.246.199.246 | Scan Config: Full and fast

# 4. Wireshark / tshark (Verify TLS 1.2+/1.3 encryption & absence of plaintext credentials)
tshark -i <interface> -f "host 10.246.199.246" -w focustag-capture.pcapng

# 5. OWASP ZAP (Baseline & active API/Web scan against domain)
zap-baseline.py -t https://hub.focustriggerautomation.com:8443 -r zap-report.html

# 6. Burp Suite (Manual OWASP ASVS / API proxy testing: BOLA, CSRF, RBAC, rate limits)
# Proxy Chrome & API requests through 127.0.0.1:8080 against hub.focustriggerautomation.com:8443

# 7. Semgrep (SAST across Python backend, React dashboard, Kotlin Android, C++ ESP32)
semgrep scan --config auto --config p/owasp-top-ten --config p/secrets .

# 8. Trivy (SCA dependencies + Bicep IaC misconfiguration scan)
trivy fs --scanners vuln,misconfig,secret .

# 9. Binwalk (ESP32 firmware binary analysis for hardcoded secrets/symbols)
binwalk -eM firmware/esp32-reader/.pio/build/classroom/firmware.bin
```
