# FocusTag — Physical Hardware Security Checklist (Phase 7)

**Document ID:** `SEC-PHY-001`  
**Date:** 2026-12-13  
**Scope:** Raspberry Pi 3B+ (`pi-gateway-01`), ESP32 #1 (`reader-classroom-01`), ESP32 #2 (`reader-library-01`).

---

## 1. Raspberry Pi 3B+ Gateway Physical Controls
- [ ] **Lockable Enclosure:** Pi 3B+ housed in a ventilated, keyed/screw-locked cabinet or non-accessible ceiling/utility box.
- [ ] **Protected MicroSD Access:** Enclosure physically blocks removal of the MicroSD card without breaking a tamper seal or unlocking the cabinet.
- [ ] **Restricted USB, GPIO & Debug Interfaces:**
  - Unused USB ports blocked (physical port blockers or `usbguard` allowlist in production).
  - Serial console over UART disabled (`enable_uart=0` / `console=` removed from `/boot/firmware/cmdline.txt` in production).
  - `PermitRootLogin no` and UFW LAN-only active (`harden.sh`).
- [ ] **Secure Mounting:** Gateway cabinet bolted/mounted in a staff-only or locked area (never on an open classroom desk).
- [ ] **Power Interruption Protection:** Official 5 V ≥ 2.5 A supply (recommended: mini-UPS/power bank with pass-through) + SQLite WAL mode + hardware watchdog (`RuntimeWatchdogSec=15s`).

---

## 2. ESP32 Reader Nodes (`reader-classroom-01`, `reader-library-01`)
- [ ] **Indoor Non-Metal Enclosure:** Sealed with detachable clip-on wall bracket secured from inside or with security screws (`docs/hardware/enclosure-and-installation-spec.md`).
- [ ] **Controlled ESP32 Programming Ports:** Bottom USB port sealed/covered after provisioning; production units burn `JTAG_DISABLE` and `DISABLE_DL_*` eFuses (`Phase 4`).
- [ ] **Tamper-Evident Seals:** Numbered tamper-evident void sticker placed across the enclosure seam and MicroSD/USB access point; seal IDs recorded in the inventory below.

---

## 3. Device Identity Labels & Physical Inventory

| Asset Tag | Device ID | Zone / Location | Hardware | Seal Serial # | Status |
|---|---|---|---|---|---|
| `FT-GW-01` | `pi-gateway-01` | Locked Utility / Admin Rack | Raspberry Pi 3B+ (`raspfta`) | *Record at install* | Active |
| `FT-RDR-01` | `reader-classroom-01` | Classroom 1 Entry | ESP32-D0WD-V3 (`20:50:0d:8c:1b:3c`) + PN532 SPI | *Record at install* | Active |
| `FT-RDR-02` | `reader-library-01` | Library Entry | ESP32-D0WD-V3 + PN532 SPI | *Record at install* | Active |

---

## 4. Secure Disposal of Retired Devices
- **Raspberry Pi / MicroSD:** Revoke `pi-gateway-01` in Azure IoT Hub (`--status disabled`), `shred` `/var/lib/focustag/focustag.db` & `/etc/focustag/focustag.env`, and overwrite/physically destroy retired MicroSD cards.
- **ESP32 Readers:** Revoke `reader_id` in Admin Console, erase flash (`esptool.py erase_flash` if unlocked) or physically destroy flash chip if eFuse-locked/damaged.
