# FocusTag — Secure Firmware Architecture (Phase 5)

**Document ID:** `FW-SEC-001`  
**Date:** 2026-12-13  
**Target:** `ESP32-D0WD-V3 (revision v3.1)` (`firmware/esp32-reader/`)

---

## 1. Boot & Partition Architecture
- **Partition Layout (`min_spiffs.csv`):**
  - `otadata` (8 KB) — Tracks active OTA slot (`ota_0` / `ota_1`) and rollback state.
  - `app0` (`ota_0`, 1.87 MB) & `app1` (`ota_1`, 1.87 MB) — Dual-slot OTA enabling automatic rollback if a new image fails self-test.
  - `spiffs` / `LittleFS` — Stores `/offline_queue.jsonl` (`audit-only` offline tap buffer).
  - `nvs` / `nvs_key` — Protected device configuration (`READER_ID`, `READER_TOKEN`, Wi-Fi, `LOCAL_CA_CERT_PEM`).
- **Chain of Trust (Production ESP-IDF Build via `sdkconfig.security.example`):**
  1. **ESP32 Mask ROM** verifies Bootloader RSA-3072 PSS signature against `ABS_DONE_0` eFuse digest.
  2. **Bootloader** verifies active `ota_x` application signature + anti-rollback `secure_version` counter.
  3. **Application** runs PN532 SPI + Wi-Fi + TLS (`WiFiClientSecure::setCACert(LOCAL_CA_CERT_PEM)`) + heartbeat self-test.

---

## 2. Device Configuration Protection
- **Development/Bench:** Runtime secrets isolated in git-ignored `firmware/esp32-reader/include/secrets.h` (never committed).
- **Production:** Flash Encryption (`Release Mode`) + `CONFIG_NVS_ENCRYPTION=y` encrypts NVS and `LittleFS` with the chip-unique 256-bit `BLOCK1` AES key; `JTAG_DISABLE` and `DISABLE_DL_*` block physical readout.

---

## 3. Anti-Rollback & Secure Firmware Recovery
- **Anti-Rollback:**
  - Production builds set `CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK=y` and increment `CONFIG_BOOTLOADER_EFUSE_SECURE_VERSION` on security fixes.
  - OTA verification (`tools/sign_firmware.py`) also enforces `manifest.security_version >= current_security_version` before flashing.
- **Automatic OTA Rollback & Recovery:**
  - New OTA firmware boots in `ESP_OTA_IMG_PENDING_VERIFY` state.
  - Firmware must pass: (a) PN532 SPI detection (`g_nfc_ok == true`), (b) Wi-Fi association, and (c) signed TLS heartbeat (`HTTP 200` from `hub.focustriggerautomation.com:8443`) before confirming validity (`esp_ota_mark_app_valid_cancel_rollback()`).
  - If the health check fails or crashes, the watchdog reboots into the previous known-good `ota_x` slot.
- **USB Recovery:** Only **signed** recovery images signed with the offline release key can boot once Secure Boot V2 is enabled.
