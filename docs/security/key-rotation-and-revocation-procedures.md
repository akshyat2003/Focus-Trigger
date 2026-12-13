# FocusTag — Key Rotation & Revocation Procedures

**Document ID:** `SEC-KRR-001`  
**Date:** 2026-12-13

---

## 1. Remove Root CA Key (`ca.key`) from the Raspberry Pi
Run after issuing `server.pem` (and copy `ca.key` to an encrypted offline USB/password manager first):
```bash
# 1. Copy /var/lib/focustag/tls/ca.key to your secure offline admin machine via scp
# 2. Remove ca.key from the Pi so compromise of the Pi never compromises the Root CA:
sudo shred -u /var/lib/focustag/tls/ca.key
```

---

## 2. Key Rotation Procedures

| Key | Rotation Steps |
|---|---|
| **Pi TLS Server Key (`server.key`)** | 1. On offline signing machine, run `python tools/pki_manager.py issue --ca-dir <offline-ca> --out <out> --id hub.focustriggerautomation.com --role server --ip <PI_IP> --dns hub.focustriggerautomation.com`.<br>2. Copy new `server.pem` & `server.key` (`0640`) to Pi `/var/lib/focustag/tls/`.<br>3. `sudo systemctl reload caddy` and run `sudo focustag pairing-check`. |
| **ESP32 Reader Token** | 1. In Admin UI → **Readers** → click **Rotate secret** (generates new token, invalidates old `secret_hash`, logs `audit_events`).<br>2. Update `READER_TOKEN` in `secrets.h` and re-flash (`-e classroom` or `-e library`). |
| **Backup Encryption Key (`FOCUSTAG_BACKUP_FERNET_KEY`)** | 1. Generate a new key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.<br>2. Record the old key in your offline key archive (needed to decrypt older `.db.gz.enc` backups).<br>3. Update `FOCUSTAG_BACKUP_FERNET_KEY` in `/etc/focustag/focustag.env` + Azure Key Vault, then `sudo systemctl restart focustag-azure-sync`. |
| **Azure IoT Hub Key (`pi-gateway-01`)** | 1. Rotate secondary key: `az iot hub device-identity renew-key --hub-name focustag-iothub-pilot-lavbb6 --device-id pi-gateway-01 --key-type secondary`.<br>2. Update `/etc/focustag/focustag.env` with secondary connection string, restart `focustag-azure-sync`, then renew primary key. |
| **Azure Storage Account Key** | 1. Renew `key2`: `az storage account keys renew -g rg-focustag-pilot-uae -n focustagpilotlavbb6 --key key2`.<br>2. Update `/etc/focustag/focustag.env` to `key2`, restart `focustag-azure-sync`, then renew `key1`. |

---

## 3. Key Revocation Procedures

1. **Revoke a Compromised Reader (`ESP32`):**
   - Admin UI → **Readers** → **Revoke** (immediate `403 READER_REVOKED` on `/api/v1/readers/*`).
   - Run `python tools/pki_manager.py revoke --ca-dir <offline-ca> --serial <SERIAL> --reason keyCompromise` to update `crl.pem`.
2. **Revoke a Compromised Student Phone:**
   - Admin UI → **Students** → select student → **Revoke device** (immediate `401`/`403` on `/api/v1/devices/*`).
3. **Revoke a Compromised Pi Gateway:**
   - Disable IoT Hub identity: `az iot hub device-identity update --hub-name focustag-iothub-pilot-lavbb6 --device-id pi-gateway-01 --status disabled`.
   - Renew Storage account keys immediately and reissue a new Root CA + fresh `server.pem` on a clean Pi image.
4. **Revoke an Admin Account:**
   - Deactivate the admin user in **Administration** (or via CLI) and clear active `admin_sessions`.
