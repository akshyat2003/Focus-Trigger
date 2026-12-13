# ESP32 Hardware Capability & Security Report (Phase 4)

**Document ID:** `HW-SEC-001`  
**Date:** 2026-12-13  
**Target Boards:** 2× ESP32 DevKit V1 (`reader-classroom-01`, `reader-library-01`)

---

## 1. Observed Hardware Identity (ESP32 #1)
Captured directly from `esptool v5.4.0` during flashing:
- **Chip Type:** `ESP32-D0WD-V3 (revision v3.1)` (original ESP32 Xtensa LX6 dual-core, 240 MHz, 320 KB RAM, 4 MB Flash)
- **Crystal Frequency:** `40 MHz`
- **Features:** Wi-Fi, BT, Dual Core + LP Core, Vref calibration in eFuse, `Coding Scheme None`
- **MAC (ESP32 #1):** `20:50:0d:8c:1b:3c`

*(Run `esptool.py chip_id` and `espefuse.py --port <COM_PORT> summary` on **ESP32 #2** as well to confirm both boards are `revision v3.0+` before any production eFuse provisioning.)*

---

## 2. Security Capability Matrix (`ESP32-D0WD-V3 rev v3.1` vs. S2/S3/C3)

| Feature | `ESP32-D0WD-V3` (rev `v3.1`) | ESP32-S2 / S3 / C3 | FocusTag Implication |
|---|---|---|---|
| **Secure Boot V2** | Supported (`RSA-3072` PSS via `ABS_DONE_0`, added in rev `v3.0+`) | Supported (RSA-3072 / ECDSA on newer) | **Must** verify `rev >= v3.0` on every board; rev `v1.0` only had Secure Boot V1 |
| **Flash Encryption** | Supported (**AES-256** in `BLOCK1`, `FLASH_CRYPT_CNT`) | XTS-AES-128 / XTS-AES-256 | Uses original ESP32 `FLASH_CRYPT_CNT` / `CODING_SCHEME` eFuses—never apply S2/S3 `SPI_BOOT_CRYPT_CNT` instructions |
| **NVS Encryption** | Supported (HMAC/flash-encryption backed NVS keys) | Supported | Protects stored Wi-Fi SSID/password, `READER_TOKEN`, and offline queue in flash |
| **JTAG / UART Debug Lock** | `JTAG_DISABLE`, `DISABLE_DL_ENCRYPT`, `DISABLE_DL_DECRYPT`, `DISABLE_DL_CACHE` | `DIS_USB_JTAG`, `DIS_DOWNLOAD_MODE`, etc. | Original ESP32 disables JTAG & ROM Download encryption/decryption via these exact eFuses |
| **Coding Scheme** | `None` (observed) | N/A | Required for standard 256-bit `BLOCK1`/`BLOCK2` keys on `ESP32-D0WD-V3` |

---

## 3. Critical Platform & Irreversibility Warnings
1. **eFuses are one-time programmable (OTP) and irreversible:** Burning `ABS_DONE_0` or `FLASH_CRYPT_CNT` in Release Mode permanently locks the chip to that signing key / flash encryption key.
2. **Framework Requirement:** Standard PlatformIO `framework = arduino` prebuilt bootloaders do not ship with Secure Boot V2 + Flash Encryption enabled. Production locked units must be built using **ESP-IDF** (or PlatformIO `framework = espidf` with Arduino as an ESP-IDF component) using [sdkconfig.security.example](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/firmware/esp32-reader/sdkconfig.security.example).
3. **Never copy ESP32-S3/C3 eFuse commands** onto an `ESP32-D0WD-V3`; eFuse bit names and flash encryption modes differ.
