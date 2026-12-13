# FocusTag — Debian 13 (`trixie`) OS Hardening Baseline & Encryption Policy (Phase 8)

**Document ID:** `SEC-OS-001`  
**Date:** 2026-12-13  
**Target:** Raspberry Pi 3B+ (`raspfta`, Debian 13 `trixie` arm64)

---

## 1. Pre-Hardening Backup
Before applying OS changes:
1. Run an immediate verified backup to Azure Blob (`pi-backups`) via `azure_sync_worker.py` (`run_once()`).
2. Confirm `/var/lib/focustag/focustag.db`, `/etc/focustag/focustag.env`, and `/etc/caddy/Caddyfile` are backed up.

---

## 2. OS & Service Hardening Controls (`deployment/raspberry-pi/harden.sh`)
- **Packages & Auto-Updates:** `apt update && apt full-upgrade`, plus `unattended-upgrades` for automatic Debian security patches.
- **Unnecessary Services Disabled:** `bluetooth`, `hciuart`, `cups`, `triggerhappy`.
- **Non-Root Accounts:** Services run under `focustag` (`/usr/sbin/nologin`); administration uses `admin` via `sudo`.
- **SSH Policy:**
  - `PermitRootLogin no`, `PubkeyAuthentication yes`, `MaxAuthTries 4`.
  - After adding your Windows SSH public key (`ssh-copy-id admin@10.246.199.246`) and confirming key login works, set `PasswordAuthentication no` in `/etc/ssh/sshd_config.d/99-focustag.conf` and reload `ssh`.
- **Fail2Ban:** `[sshd]` jail (`maxretry = 5`, `findtime = 10m`, `bantime = 1h`).
- **Firewall (UFW):** Default-deny incoming; allows LAN subnets (`10.0.0.0/8`, `192.168.0.0/16`) on `22/tcp`, `80/tcp`, and `8443/tcp` only. Zero WAN port forwarding.
- **AppArmor & auditd:** `apparmor` enabled (verify `apparmor=1 security=apparmor` in `/boot/firmware/cmdline.txt`); `auditd` watches `/etc/focustag/focustag.env`, `/var/lib/focustag/tls`, and `/etc/ssh/sshd_config*`.
- **Time Synchronization & Watchdog:** `systemd-timesyncd` (`timedatectl set-ntp true`) and `RuntimeWatchdogSec=15s`.
- **Permissions:** `/etc/focustag/focustag.env` (`0600`), `/var/lib/focustag/tls` (`0750`), `/var/lib/focustag/tls/server.key` (`0640`), `journald` capped at `100M`.

---

## 3. Disk Encryption Evaluation (LUKS on Raspberry Pi 3B+)
- **Hardware Constraint:** The Raspberry Pi 3B+ **has no TPM** and cannot securely store and automatically unlock its own LUKS disk-encryption key against a physical attacker who steals the MicroSD card (storing a keyfile on unencrypted `/boot` gives zero protection against SD theft).
- **Recommended Production Design if SD Theft Is in Scope:**
  - Encrypt `/var/lib/focustag` (or rootfs) with **LUKS2** and unlock it remotely over **Dropbear SSH in initramfs** (`dropbear-initramfs`) after reboot/power-loss, so no decryption key ever sits unencrypted on the MicroSD card.
  - **Recovery:** Maintain an offline recovery passphrase in the admin vault + daily encrypted `*.db.gz.enc` backups in Azure `pi-backups`.
