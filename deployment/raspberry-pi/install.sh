#!/usr/bin/env bash
set -euo pipefail

# FocusTag Raspberry Pi 3B+ Installation & Hardening Script
# Run as root (sudo bash deployment/raspberry-pi/install.sh)

INSTALL_DIR="/opt/focustag"
DATA_DIR="/var/lib/focustag"
ENV_DIR="/etc/focustag"

echo "[1/6] Creating system user and directories..."
id -u focustag >/dev/null 2>&1 || useradd --system --home "${DATA_DIR}" --shell /usr/sbin/nologin focustag
mkdir -p "${INSTALL_DIR}" "${DATA_DIR}/tls" "${DATA_DIR}/backups" "${ENV_DIR}"
chown -R focustag:focustag "${DATA_DIR}"

echo "[2/6] Setting up Python virtual environment and dashboard dist..."
python3 -m venv "${INSTALL_DIR}/.venv"
"${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip
"${INSTALL_DIR}/.venv/bin/pip" install -r "${INSTALL_DIR}/backend/requirements.txt"
"${INSTALL_DIR}/.venv/bin/pip" install -r "${INSTALL_DIR}/azure/sync/requirements.txt"

if [ ! -d "${INSTALL_DIR}/dashboard/dist" ] && command -v npm >/dev/null 2>&1; then
  (cd "${INSTALL_DIR}/dashboard" && npm ci && npm run build)
fi

echo "[3/6] Installing environment template (if missing)..."
if [ ! -f "${ENV_DIR}/focustag.env" ]; then
  cp "${INSTALL_DIR}/deployment/.env.example" "${ENV_DIR}/focustag.env"
  chmod 600 "${ENV_DIR}/focustag.env"
  echo "Created ${ENV_DIR}/focustag.env — fill in real Azure/TLS values before starting services."
fi

echo "[4/6] Configuring LAN-only firewall (ufw)..."
if command -v ufw >/dev/null 2>&1; then
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow from 10.0.0.0/8 to any port 8443 proto tcp
  ufw allow from 192.168.0.0/16 to any port 8443 proto tcp
  ufw allow from 172.16.0.0/12 to any port 8443 proto tcp
  ufw --force enable
fi

echo "[5/6] Installing systemd units..."
cp "${INSTALL_DIR}/deployment/systemd/focustag-hub.service" /etc/systemd/system/
cp "${INSTALL_DIR}/deployment/systemd/focustag-azure-sync.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable focustag-hub.service focustag-azure-sync.service

echo "[6/6] Done. Generate site CA with tools/gen_site_ca.py and start services."
