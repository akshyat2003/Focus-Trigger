# FocusTag ESP32 NFC Reader Firmware (SPI + LED/Buzzer)

## Hardware Pinout (`include/board_config.h`)
- **PN532 (SPI):** `SCK=18`, `MISO=19`, `MOSI=23`, `SS=5`, `VCC=3.3V`, `GND=GND`
- **Feedback (Common GND, Active-High):** `Green LED=25`, `Red LED=26`, `Buzzer=27`
  - **Tap Accepted (`result == "ACCEPTED"`):** Green LED + 1 beep
  - **Tap Rejected / Unreachable:** Red LED + 2 beeps

## Setup & Build (PlatformIO)
1. Copy `include/secrets.example.h` to `include/secrets.h` and fill in your Wi-Fi credentials, `READER_ID`, `READER_TOKEN`, `PI_BASE_URL`, and `LOCAL_CA_CERT_PEM` (from `tools/gen_site_ca.py`).
2. Run native unit tests:
   ```bash
   pio test -e native
   ```
3. When ready to flash physical hardware, confirm LED resistors, buzzer type (`BUZZER_IS_PASSIVE`), and PN532 SPI jumpers, then build with `-DHARDWARE_PINS_VERIFIED=1`:
   ```bash
   pio run -e esp32dev --target upload
   ```
