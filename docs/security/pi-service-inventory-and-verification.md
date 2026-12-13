# FocusTag — Pi Service Inventory & Hardening Verification Report (Phase 8)

**Document ID:** `SEC-OS-002`  
**Date:** 2026-12-13

---

## 1. Authorized Service Inventory (`raspfta`)

| Service | User | Listen Port / Binding | Purpose | Sandboxing / Hardening |
|---|---|---|---|---|
| `focustag-hub.service` | `focustag` | `127.0.0.1:8000` (localhost only) | FastAPI edge hub + SQLite WAL + Dashboard | `MemoryMax=512M`, `ProtectSystem=strict`, `NoNewPrivileges=true` |
| `focustag-azure-sync.service` | `focustag` | Outbound HTTPS/MQTTS only | Azure IoT Hub telemetry + Blob backups/snapshots | `MemoryMax=256M`, `ProtectSystem=strict`, read-only SQLite |
| `caddy.service` | `caddy` | `*:80` (redirect), `*:8443` (TLS) | HTTPS front door (`hub.focustriggerautomation.com` only) | `403` on raw IP, security headers, `2MB` body limit |
| `ssh.service` | `root` (drops privs) | `*:22` (UFW LAN-only) | Admin management | `PermitRootLogin no`, `PubkeyAuthentication yes`, Fail2Ban |
| `fail2ban.service` | `root` | N/A | SSH brute-force protection | `maxretry=5`, `bantime=1h` |
| `auditd.service` | `root` | N/A | Kernel audit logging | Watches `.env`, `tls/`, `sshd_config*` |
| `ufw.service` | `root` | Kernel netfilter | Host firewall | Default-deny incoming; LAN-only `22, 80, 8443` |
| `systemd-timesyncd.service` | `systemd-timesync` | Outbound NTP | Clock synchronization | `timedatectl set-ntp true` |

---

## 2. Hardware Verification Commands (Run on `raspfta` After `harden.sh`)
```bash
sudo bash /opt/focustag/deployment/raspberry-pi/harden.sh
sudo ufw status verbose
sudo fail2ban-client status sshd
sudo auditctl -l
sudo aa-status
timedatectl status
sudo focustag pairing-check
sudo reboot
# After reboot, confirm all services auto-recovered:
sudo systemctl status focustag-hub focustag-azure-sync caddy fail2ban auditd --no-pager
```
