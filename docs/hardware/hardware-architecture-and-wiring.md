# FocusTag Hardware Architecture, Connections & Verification Spec

**Status:** Design complete (physical pinouts & IC markings deferred to post-build verification per [ADR-001](../adr/ADR-001-deferred-hardware-and-device-testing.md))  
**Target Inventory:**
- 2× ESP32 development boards (Zone A & Zone B readers)
- 2× NFC modules (described as PN532; exact IC, breakout revision, voltage, and interface jumpers to be verified post-build)
- 2× Buzzer + Red/Green LED feedback indicators (1 set per reader: 1 beep + Green LED on tap success; 2 beeps + Red LED on tap failure)
- 1× Raspberry Pi 3B+ (local edge authority)
- NFC cards/tags (technology—UID-only vs. cryptographic—to be verified post-build; UID-only is treated as prototype-grade/cloneable)

---

## 1. System Hardware Connection Overview

```text
[NFC Card / Tag]
       │  13.56 MHz RF
       ▼
[PN532-class NFC Module]  ◄── Dedicated 3.3V or 5V (per verified breakout spec; NEVER ESP32 GPIO)
       │  I2C / SPI / HSU UART (per verified module jumper & logic level)
       ▼
[ESP32 Reader Node (Zone A / Zone B)] ──► [Green LED + Red LED + Buzzer] (via resistors / driver)
       │  2.4 GHz Private Wi-Fi LAN (HTTPS/TLS + per-reader revocable credential)
       ▼
[Private Router / AP]  ◄── Ethernet (recommended)
       │
       ▼
[Raspberry Pi 3B+ Edge Hub]
```

---

## 2. Electrical & Wiring Safety Rules (Non-Negotiable)
1. **Never power the NFC module from an ESP32 GPIO pin.** Use the board's regulated `3V3` or `5V`/`VIN` power rail only after verifying the breakout's onboard regulator and logic-level tolerance.
2. **Verify logic levels before connecting data lines:** ESP32 GPIOs are **3.3 V** and are not 5 V tolerant. If a breakout operates at 5 V I/O without onboard level shifting, a bidirectional level shifter is mandatory.
3. **Common ground:** Connect `GND` of the ESP32, NFC module, and external power supply (if used) together.
4. **Do not assume pinouts:** Common ESP32 I2C pins (e.g., GPIO 21/22) or SPI pins must **not** be assumed until the exact ESP32 board silkscreen and schematic are inspected.
5. **One reader per physical zone:** Reader A is permanently bound to Zone A; Reader B to Zone B.

---

## 3. Interface Connection Templates (Select One After Module Inspection)

Each PN532-class breakout typically exposes a 2-bit jumper/DIP switch (`SEL0` / `SEL1` or `I0` / `I1`) to select the host interface:

### Option A — I2C (Preferred if short wire run < 15 cm & pull-ups verified)
| PN532 Pin | ESP32 Connection | Notes |
|---|---|---|
| `VCC` / `3.3V` | Regulated `3.3V` (or `5V` if 5 V-only board with 3.3 V I2C pull-ups) | Verify regulator on PCB |
| `GND` | `GND` | Common ground |
| `SDA` | Configurable `PIN_NFC_SDA` | Confirm 3.3 V pull-up resistors |
| `SCL` | Configurable `PIN_NFC_SCL` | Confirm 3.3 V pull-up resistors |
| `IRQ` (optional) | Configurable `PIN_NFC_IRQ` | Reduces polling overhead |
| `RSTPDN` / `RST` (optional) | Configurable `PIN_NFC_RST` | Hardware reset recovery |

### Option B — SPI (Selected by System Owner)
| PN532 Pin | ESP32 Connection | Notes |
|---|---|---|
| `VCC` | `3V3` (+3.3 V) | Confirm PN532 breakout operates cleanly on 3.3 V rail |
| `GND` | `GND` | Common ground |
| `SCK` | `GPIO 18` | ESP32 VSPI SCK |
| `MISO` | `GPIO 19` | ESP32 VSPI MISO |
| `MOSI` | `GPIO 23` | ESP32 VSPI MOSI |
| `SS` / `CS` | `GPIO 5` | ESP32 VSPI CS |

### Confirmed Feedback Connections (Common GND / Active-High)
| Component | ESP32 Connection | Notes |
|---|---|---|
| **Green LED** | `GPIO 25` (+ 220 Ω–330 Ω resistor to `GND`) | Active-high; lights on tap success |
| **Red LED** | `GPIO 26` (+ 220 Ω–330 Ω resistor to `GND`) | Active-high; lights on tap failure |
| **Buzzer** | `GPIO 27` (to `GND`) | 1 beep on success, 2 beeps on failure |

### Option C — HSU (High-Speed UART)
| PN532 Pin | ESP32 Connection | Notes |
|---|---|---|
| `VCC` / `GND` | Regulated rail & `GND` | 3.3 V logic required |
| `TXD` | Configurable `PIN_NFC_RX` | Cross-connect TX → RX |
| `RXD` | Configurable `PIN_NFC_TX` | Cross-connect RX → TX |

---

## 4. Local Visual & Acoustic Feedback (Red/Green LED + Buzzer)

| Component | ESP32 Connection | Electrical & Behavior Notes |
|---|---|---|
| **Green LED** | Configurable `PIN_LED_GREEN` + 220 Ω–330 Ω series resistor to `GND` | Active-high (or active-low if common-anode module). Lights on **tap success** (Pi accepted event). |
| **Red LED** | Configurable `PIN_LED_RED` + 220 Ω–330 Ω series resistor to `GND` | Active-high (or active-low if common-anode module). Lights on **tap failure** (Pi rejected event, invalid/revoked card, or failed submission). |
| **Buzzer** | Configurable `PIN_BUZZER` (direct GPIO only if ≤ 12 mA active module; otherwise NPN transistor / MOSFET driver) | **1 beep** on tap success; **2 beeps** on tap failure. Supports active (DC) or passive (PWM tone) buzzer via `BUZZER_IS_PASSIVE` flag. |

## 5. Raspberry Pi 3B+ Hardware Connections
- **Network:** Wired 100BASE-TX Ethernet to the private LAN router/AP (preferred over Wi-Fi for deterministic latency and reliability).
- **Power:** Official/certified 5 V 2.5 A (minimum) micro-USB power supply to prevent undervoltage throttling.
- **Storage:** High-endurance MicroSD card (32 GB+ Class 10 / A1/A2) for Raspberry Pi OS, SQLite WAL database, and local backups.
- **Outbound Internet:** Routed through the private LAN gateway solely for approved Azure IoT Hub / Blob Storage sync and OS security updates; **no inbound WAN port forwarding**.

---

## 6. Post-Build Physical Verification Checklist (Deferred per ADR-001)
Before powering or flashing production readers in the post-build stage:
- [ ] Photograph front and back of both NFC modules.
- [ ] Record exact IC marking, PCB silkscreen revision, and seller/manufacturer datasheet.
- [ ] Record `SEL0`/`SEL1` interface jumper positions and measure `VCC`/logic voltage.
- [ ] Record exact ESP32 board model and pin labels; populate `firmware/esp32-reader/include/board_config.h` and set `HARDWARE_PINS_VERIFIED=1`.
- [ ] Verify buzzer type (active vs. passive) and current draw; verify Red/Green LED polarity (common cathode vs. common anode) and series resistor values.
- [ ] Identify NFC card/tag type (e.g., MIFARE Classic / Ultralight / DESFire / NTAG) and confirm UID-only vs. cryptographic support.
- [ ] Run single-reader bench test (card read, debounce, dedupe, TLS handshake, offline queue replay, and Green/1-beep vs. Red/2-beep feedback).
