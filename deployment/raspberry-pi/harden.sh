#!/usr/bin/env bash
set -euo pipefail

# FocusTag Raspberry Pi 3B+ OS Hardening & Crash-Prevention Script
# Run as root: sudo bash deployment/raspberry-pi/harden.sh

echo "[1/6] Configuring systemd journal size limits (protect MicroSD)..."
mkdir -p /etc/systemd/journald.conf.d
cat >/etc/systemd/journald.conf.d/focustag.conf <<'EOF'
[Journal]
SystemMaxUse=100M
RuntimeMaxUse=32M
MaxRetentionSec=14day
EOF
systemctl restart systemd-journald

echo "[2/6] Enabling Raspberry Pi hardware watchdog (auto-reboot on kernel hang)..."
mkdir -p /etc/systemd/system.conf.d
cat >/etc/systemd/system.conf.d/watchdog.conf <<'EOF'
[Manager]
RuntimeWatchdogSec=15s
RebootWatchdogSec=2min
EOF

echo "[3/6] Hardening sysctl network & memory parameters..."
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

echo "[4/6] Hardening SSH (disable root login)..."
mkdir -p /etc/ssh/sshd_config.d
cat >/etc/ssh/sshd_config.d/99-focustag.conf <<'EOF'
PermitRootLogin no
MaxAuthTries 4
ClientAliveInterval 300
ClientAliveCountMax 2
EOF
systemctl reload ssh || systemctl reload sshd || true

echo "[5/6] Updating UFW firewall (LAN-only ports 22, 80->8443, 8443)..."
if command -v ufw >/dev/null 2>&1; then
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow from 10.0.0.0/8 to any port 22 proto tcp
  ufw allow from 192.168.0.0/16 to any port 22 proto tcp
  ufw allow from 10.0.0.0/8 to any port 80 proto tcp
  ufw allow from 192.168.0.0/16 to any port 80 proto tcp
  ufw allow from 10.0.0.0/8 to any port 8443 proto tcp
  ufw allow from 192.168.0.0/16 to any port 8443 proto tcp
  ufw allow from 172.16.0.0/12 to any port 22 proto tcp
  ufw allow from 172.16.0.0/12 to any port 80 proto tcp
  ufw allow from 172.16.0.0/12 to any port 8443 proto tcp
  ufw --force enable
fi

echo "[6/6] Reloading hardened systemd units and Caddy..."
cp /opt/focustag/deployment/systemd/focustag-hub.service /etc/systemd/system/
cp /opt/focustag/deployment/systemd/focustag-azure-sync.service /etc/systemd/system/
cp /opt/focustag/deployment/reverse-proxy/Caddyfile /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl restart focustag-hub focustag-azure-sync caddy

echo "OS hardening and anti-crash configuration complete."
