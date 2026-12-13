# FocusTag — Firmware Version Inventory & Security Test Report (Phase 5)

**Document ID:** `FW-INV-001`  
**Date:** 2026-12-13

---

## 1. Firmware Version Inventory

| Device ID | Zone | Chip | Active Version | Security Version | Flash Mode | Status |
|---|---|---|---|---|---|---|
| `reader-classroom-01` | `zone-classroom-01` (Classroom 1) | `ESP32-D0WD-V3 (rev v3.1)` | `0.2.0-spi` (`[env:classroom]`) | `1` (bench) | `min_spiffs.csv` (USB bench) | Active & verified (`HTTP 200`) |
| `reader-library-01` | `zone-library` (Library) | `ESP32-D0WD-V3 (rev v3.1)` | `0.2.0-spi` (`[env:library]`) | `1` (bench) | `min_spiffs.csv` (USB bench) | Active & verified (`HTTP 200`) |

---

## 2. Firmware Test & Verification Evidence

| Test Suite / Check | Scope | Actual Result |
|---|---|---|
| `tools/test_sign_firmware.py` | ECDSA P-256 signing, SHA-256 integrity, tamper detection, anti-rollback rejection (`security_version < min`) | **PASS** (verified via `unittest`) |
| `firmware/esp32-reader/test/test_event_logic` | First-tap `event_id`, continuous-hold suppression, bounded offline queue, exponential backoff | Wired in GitHub Actions `firmware-native-tests` |
| `firmware/esp32-reader/test/test_feedback` | Green LED + 1 beep (`TAP_SUCCESS`), Red LED blink + 2 beeps (`TAP_FAILURE`) | Wired in GitHub Actions `firmware-native-tests` |
| Physical Bench (`ESP32 #1` & `ESP32 #2`) | PN532 SPI (`fw=0x32010607`), TLS CA pinning (`hub.focustriggerautomation.com:8443`), `HTTP 200` heartbeat & tap | **PASS** on hardware |
| Production Secure Boot V2 & Flash Encryption | `sdkconfig.security.example` (ESP-IDF Release Mode) | **Deferred** until production eFuse ceremony |
