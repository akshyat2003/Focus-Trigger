#!/usr/bin/env bash
set -euo pipefail

# FocusTag Raspberry Pi 3B+ (Debian 13 trixie) OS Hardening & Crash-Prevention Script
# Run as root: sudo bash deployment/raspberry-pi/harden.sh

echo "[1/10] Installing security packages (fail2ban, auditd, apparmor, unattended-upgrades)..."
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  fail2ban auditd apparmor apparmor-utils unattended-upgrades

echo "[2/10] Configuring systemd journal size limits (protect MicroSD)..."
mkdir -p /etc/systemd/journald.conf.d
cat >/etc/systemd/journald.conf.d/focustag.conf <<'EOF'
[Journal]
SystemMaxUse=100M
RuntimeMaxUse=32M
MaxRetentionSec=14day
EOF
systemctl restart systemd-journald

echo "[3/10] Enabling Raspberry Pi hardware watchdog (auto-reboot on kernel hang)..."
mkdir -p /etc/systemd/system.conf.d
cat >/etc/systemd/system.conf.d/watchdog.conf <<'EOF'
[Manager]
RuntimeWatchdogSec=15s
RebootWatchdogSec=2min
EOF

echo "[4/10] Hardening sysctl network & memory parameters..."
cat >/etc/sysctl.d/99-focustag-hardening.conf <<'EOF'
net.ipv4.tcp_syncookies = 1
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.default.accept_redirects = 0
net.ipv4.icmp_echo_ignore_broadcasts = 1
vm.panic_on_oom = 0
EOF
sysctl --system >/dev/null

echo "[5/10] Hardening SSH (disable root login; enforce key auth once authorized_keys is verified)..."
mkdir -p /etc/ssh/sshd_config.d
cat >/etc/ssh/sshd_config.d/99-focustag.conf <<'EOF'
PermitRootLogin no
PubkeyAuthentication yes
MaxAuthTries 4
ClientAliveInterval 300
ClientAliveCountMax 2
EOF
systemctl reload ssh || systemctl reload sshd || true

echo "[6/10] Configuring Fail2Ban for sshd..."
cat >/etc/fail2ban/jail.d/focustag-ssh.conf <<'EOF'
[sshd]
enabled = true
port = ssh
maxretry = 5
bantime = 1h
findtime = 10m
EOF
systemctl enable --now fail2ban
systemctl restart fail2ban

echo "[7/10] Configuring auditd rules for FocusTag secrets, TLS, and SSH config..."
cat >/etc/audit/rules.d/99-focustag.rules <<'EOF'
-w /etc/focustag/focustag.env -p wa -k focustag_secrets
-w /var/lib/focustag/tls -p wa -k focustag_tls
-w /etc/ssh/sshd_config -p wa -k sshd_config
-w /etc/ssh/sshd_config.d -p wa -k sshd_config
EOF
augenrules --load || true
systemctl enable --now auditd

echo "[8/10] Enabling automatic security updates and NTP time sync..."
dpkg-reconfigure -f noninteractive unattended-upgrades || true
systemctl enable --now systemd-timesyncd || true
timedatectl set-ntp true || true

echo "[9/10] Disabling unnecessary services and configuring UFW (LAN-only 22, 80, 8443)..."
for svc in bluetooth hciuart cups triggerhappy; do
  systemctl disable --now "$svc" 2>/dev/null || true
done

if command -v ufw >/dev/null 2>&1; then
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow from 10.0.0.0/8 to any port 22 proto tcp
  ufw allow from 192.168.0.0/16 to any port 22 proto tcp
  ufw allow from 10.0.0.0/8 to any port 80 proto tcp
  ufw allow from 192.168.0.0/16 to any port 80 proto tcp
  ufw allow from 10.0.0.0/8 to any port 8443 proto tcp
  ufw allow from 192.168.0.0/16 to any port 8443 proto tcp
  ufw --force enable
fi

echo "[10/10] Reloading hardened systemd units and Caddy..."
cp /opt/focustag/deployment/systemd/focustag-hub.service /etc/systemd/system/
cp /opt/focustag/deployment/systemd/focustag-azure-sync.service /etc/systemd/system/
cp /opt/focustag/deployment/reverse-proxy/Caddyfile /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl restart focustag-hub focustag-azure-sync caddy

echo "Phase 8 OS hardening complete."
