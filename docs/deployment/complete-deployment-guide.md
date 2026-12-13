# FocusTag — Complete End-to-End Deployment Guide

## 1. Architecture Overview
- **Cloud Layer (Azure Only — `rg-focustag-pilot-uae`):**
  - Azure IoT Hub (`F1` free tier): minimized gateway/reader telemetry (`pi-gateway-01`).
  - Azure Blob Storage (`Standard_LRS`, private): encrypted daily SQLite backups (`pi-backups`) & audit archives (`audit-archives`).
  - Azure Monitor / Log Analytics: diagnostics & alerts.
- **Edge Authority (Raspberry Pi 3B+):**
  - FastAPI + SQLite (WAL mode) + React Admin Dashboard served behind Caddy HTTPS (`:8443`, with `:80` → `:8443` redirect).
  - Hardened with `ufw` (LAN-only), `systemd` memory caps & auto-restart, `journald` MicroSD protection, hardware watchdog (`15s`), and SSH hardening.
- **Zone Readers (2× ESP32 + PN532 SPI + LEDs/Buzzer):**
  - `SCK=18, MISO=19, MOSI=23, SS=5`, `Green LED=25, Red LED=26, Buzzer=27`.
  - Connects over 2.4 GHz Wi-Fi using TLS CA pinning (`ca.pem`) + `X-Reader-Id` + `Bearer` token.
- **Student Mobile App (`android/`):**
  - Kotlin + Jetpack Compose app bundled with `ca.pem` (`android/app/src/main/res/raw/focustag_ca.pem`).

---

## 2. Full Deployment Sequence

### A. Azure Provisioning (One-Time)
1. Deploy `azure/infrastructure/main.bicep` in your allowed region (e.g. `uaenorth`).
2. Register `pi-gateway-01` in IoT Hub and retrieve IoT Hub + Storage connection strings.

### B. Raspberry Pi 3B+ Setup & OS Hardening
1. Copy repository to `/opt/focustag` and run:
   ```bash
   sudo bash /opt/focustag/deployment/raspberry-pi/install.sh
   ```
2. Generate local TLS site CA:
   ```bash
   sudo /opt/focustag/.venv/bin/python /opt/focustag/tools/gen_site_ca.py \
     --out /var/lib/focustag/tls --ip <PI_IP> --dns focustag-edge.local
   sudo usermod -aG focustag caddy
   sudo chown -R focustag:focustag /var/lib/focustag/tls
   sudo chmod 750 /var/lib/focustag /var/lib/focustag/tls
   sudo chmod 640 /var/lib/focustag/tls/server.pem /var/lib/focustag/tls/server.key /var/lib/focustag/tls/ca.pem
   ```
3. Configure `/etc/focustag/focustag.env` (`FOCUSTAG_DATA_DIR=/var/lib/focustag`, `FOCUSTAG_DASHBOARD_DIST=/opt/focustag/dashboard/dist`, Azure strings, Fernet key).
4. Create `SUPER_ADMIN` and seed/configure zones & readers via `python -m app.cli`.
5. Apply OS hardening & anti-crash watchdog:
   ```bash
   sudo bash /opt/focustag/deployment/raspberry-pi/harden.sh
   ```

### C. ESP32 Readers (Reader 1 & Reader 2)
1. Copy `firmware/esp32-reader/include/secrets.example.h` → `secrets.h` with 2.4 GHz Wi-Fi credentials, `READER_ID`, `READER_TOKEN`, `PI_BASE_URL`, and `ca.pem`.
2. Ensure `-DHARDWARE_PINS_VERIFIED=1` in `platformio.ini`, then flash via `pio run -e esp32dev --target upload`.

### D. Android App Build (iQOO Neo 10)
1. Copy `/var/lib/focustag/tls/ca.pem` from the Pi to `android/app/src/main/res/raw/focustag_ca.pem`.
2. Build APK:
   ```bash
   cd android
   ./gradlew assembleDebug
   ```
3. Install `app-debug.apk` on your iQOO Neo 10, enroll via the Admin Dashboard **Enrollment** wizard, and test NFC tap + policy sync.
