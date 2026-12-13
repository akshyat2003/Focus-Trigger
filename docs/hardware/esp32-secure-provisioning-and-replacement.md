# ESP32 Secure Provisioning, Hardening & Device Replacement Procedure

**Document ID:** `HW-SEC-002`  
**Date:** 2026-12-13  
**Target Chip:** `ESP32-D0WD-V3 (revision v3.1)`

---

## 1. Production Hardware Security Controls

1. **Secure Boot V2 (`RSA-3072`):**
   - Generate an offline RSA-3072 Secure Boot signing key (`espsecure.py generate_signing_key --version 2 secure_boot_signing_key.pem`) and store it in the offline admin vault—**never** commit to Git or store on the Pi.
   - Sign bootloader and application images before flashing; burn `ABS_DONE_0` (`SECURE_BOOT_V2_EN`) so the ESP32 ROM refuses any unsigned/tampered firmware.
2. **Flash Encryption (Release Mode):**
   - Enable `CONFIG_SECURE_FLASH_ENC_ENABLED=y` and `CONFIG_SECURE_FLASH_ENCRYPTION_MODE_RELEASE=y` in ESP-IDF `sdkconfig`.
   - On first boot, the ESP32 generates a hardware-unique 256-bit AES key in `BLOCK1` (read/write-protected from software) and encrypts `bootloader`, `partitions`, `nvs_keys`, `app`, and `LittleFS` / `spiffs` partitions.
   - Burns `FLASH_CRYPT_CNT` (maxed/write-protected) so plaintext flashing is permanently blocked.
3. **Credential Protection (NVS Encryption):**
   - Store Wi-Fi credentials, `READER_ID`, `READER_TOKEN`, and `LOCAL_CA_CERT_PEM` in an **encrypted NVS partition** (`nvs_key` partition encrypted by Flash Encryption) instead of plaintext strings in `app` flash.
4. **Restrict JTAG & UART Debugging in Production:**
   - Burn `JTAG_DISABLE=1` (blocks JTAG hardware debugging).
   - Burn `DISABLE_DL_ENCRYPT=1`, `DISABLE_DL_DECRYPT=1`, `DISABLE_DL_CACHE=1` (prevents reading encrypted flash via UART ROM Download Mode).
   - Set `CONFIG_BOOTLOADER_LOG_LEVEL_NONE` / `WARN` in production so no tokens or UIDs leak over UART.
5. **Anti-Rollback & OTA Integrity:**
   - Enable `CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK=y` and increment `CONFIG_APP_PROJECT_VER` on security patches so an attacker cannot downgrade a reader to older vulnerable firmware.

---

## 2. Pre-Provisioning Verification Commands (Non-Destructive)
Before burning any eFuses on a new ESP32:
```powershell
# Verify chip revision >= v3.0 and Coding Scheme = None
esptool.py --port COM5 chip_id
espefuse.py --port COM5 summary
```

---

## 3. Manufacturing & Provisioning Credential Protection
- Provision `READER_ID` and `READER_TOKEN` over USB in a trusted provisioning station **after** Secure Boot V2 signing key generation; never reuse one `READER_TOKEN` across multiple boards.
- Keep `secure_boot_signing_key.pem` offline (same vault as `ca.key`).

---

## 4. Compromised or Faulty ESP32 Replacement Procedure
1. **Revoke Immediately:** In the Admin Dashboard (`https://hub.focustriggerautomation.com:8443` → **Readers**), click **Revoke** on the compromised/faulty `reader_id` (immediately blocks it with `403 READER_REVOKED`).
2. **Rotate / Register New Reader Identity:**
   - Either rotate the secret (`Rotate secret`) for the physical zone's `reader_id` or register a new `reader_id` (e.g. `reader-classroom-02`) and bind it to the zone.
3. **Provision Replacement Hardware:**
   - Verify `ESP32-D0WD-V3 (rev v3.0+)` via `espefuse.py summary`.
   - Flash signed firmware + unique `READER_TOKEN` + `ca.pem` (`40:12:C1:10...`).
   - Verify `[NFC] PN532 detected`, `[WIFI] Connected!`, `[HEARTBEAT] HTTP 200`, and Green/Red LED + Buzzer test in the installed enclosure.
4. **Audit:** Record the replacement reason and old hardware disposal in `audit_events` / `identity-registry.json`.
