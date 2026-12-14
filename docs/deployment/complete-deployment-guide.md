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
2. Give the Pi a fixed LAN IP (DHCP reservation on the router), then generate the site CA
   and the certificate for that IP. Phones connect by IP and refuse a certificate that does
   not list it. If you already have a CA that an installed APK trusts, copy its `ca.pem` and
   `ca.key` into `/var/lib/focustag/tls/` first; the script then prints "Reusing existing CA".
   ```bash
   sudo /opt/focustag/.venv/bin/python /opt/focustag/tools/gen_site_ca.py \
     --out /var/lib/focustag/tls --ip <PI_IP> --dns focustag-edge.local
   sudo usermod -aG focustag caddy
   sudo chown -R focustag:focustag /var/lib/focustag/tls
   sudo chmod 750 /var/lib/focustag /var/lib/focustag/tls
   sudo chmod 640 /var/lib/focustag/tls/server.pem /var/lib/focustag/tls/server.key /var/lib/focustag/tls/ca.pem
   ```
3. Configure `/etc/focustag/focustag.env`: `FOCUSTAG_HUB_URL=https://<PI_IP>:8443` (the address
   every pairing code carries), `FOCUSTAG_DATA_DIR=/var/lib/focustag`,
   `FOCUSTAG_DB_PATH=/var/lib/focustag/focustag.db` (the hub's database, read by the Azure
   worker), Azure strings, Fernet key. Then `sudo systemctl restart focustag-hub caddy`.
4. Create the `SUPER_ADMIN` and seed/configure zones & readers with the `focustag` command,
   which runs the CLI as the service user against the live database:
   ```bash
   sudo focustag create-admin admin
   sudo focustag pairing-check     # every line must say OK before pairing phones
   ```
5. Apply OS hardening & anti-crash watchdog:
   ```bash
   sudo bash /opt/focustag/deployment/raspberry-pi/harden.sh
   ```

### C. ESP32 Readers (Reader 1 & Reader 2)
1. Copy `firmware/esp32-reader/include/secrets.example.h` → `secrets.h` with 2.4 GHz Wi-Fi credentials, `READER_ID`, `READER_TOKEN`, `PI_BASE_URL`, and `ca.pem`.
2. Ensure `-DHARDWARE_PINS_VERIFIED=1` in `platformio.ini`, then flash via `pio run -e esp32dev --target upload`.

### D. Android App Build (iQOO Neo 10)
The app trusts only the CA it is built with, so the APK must contain the Pi's `ca.pem`.
Either:
- **GitHub Actions:** set the repository variable `FOCUSTAG_SITE_CA_PEM` (Settings > Secrets
  and variables > Actions > Variables) to the contents of the Pi's
  `/var/lib/focustag/tls/ca.pem`, then re-run **Build & Deploy Artifacts** and download
  `focustag-android-debug-apk`. An artifact named `...-TEST-CA-cannot-pair` was built
  without it and will never connect to the Pi. CI's own test APKs are in the same situation.
- **Locally:** copy the Pi's `ca.pem` to `android/app/src/main/res/raw/focustag_ca.pem` and
  run `cd android && ./gradlew assembleDebug`.

Install the APK, create a pairing code in the dashboard (**Enrollment**), and tap **Scan QR
code** in the app (it asks for camera permission once; the camera is used only while
scanning). Scanning with the phone's own camera app also works, or type the code and
`https://<PI_IP>:8443` into the app. Then test NFC tap
and policy sync. The pairing screen shows the first bytes of the CA the app trusts; they
must match the fingerprint `sudo focustag pairing-check` prints.

### E. If the phone cannot connect
The app says what went wrong; the dashboard also warns next to a pairing code whose
address cannot work.

| App says | Cause and fix |
| --- | --- |
| not issued by the CA built into this app | APK built with another CA (e.g. a CI artifact). Rebuild it as in D. |
| certificate is not valid for "&lt;address&gt;" | Re-run B.2 with that IP, then `sudo systemctl restart caddy`. |
| cannot look up "….local" | Set `FOCUSTAG_HUB_URL` to the IP (B.3) and make a new code. |
| nothing is accepting connections | Caddy is not running: `systemctl status caddy focustag-hub`. |
| no answer from … | Phone on mobile data, another Wi-Fi, or a guest network that isolates devices; or the firewall (`sudo ufw status`). |
