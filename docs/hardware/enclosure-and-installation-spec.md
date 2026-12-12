# FocusTag Reader Enclosure & Installation Specification

**Status:** Design specification (3D printer availability and physical fit testing deferred to post-build stage per [ADR-001](../adr/ADR-001-deferred-hardware-and-device-testing.md))

## 1. Mechanical & RF Requirements
- **Material:** Non-metal, indoor-rated enclosure (e.g., PETG, ABS, or PLA+); **never place metal between the PN532 PCB antenna and the student's NFC card**.
- **Front Panel:** Flat front face with the NFC antenna mounted parallel and as close as possible to the inner front surface (ideally ≤ 3 mm wall thickness) to maximize read reliability. Include a diffused light-pipe/window for the **Green/Red status LEDs** and a small acoustic aperture for the **buzzer**.
- **Ventilation:** Passive ventilation slots on side/bottom walls for ESP32 heat dissipation; avoid top slots if mounted near doorways/condensation.
- **Ports (Bottom Face):** Cutouts for power/USB-C (or barrel jack, per verified ESP32 board), debug access, and cable strain relief.
- **Gasket & Mounting:** Perimeter gasket provision for dust protection and a detachable clip-on wall-mounting bracket for easy maintenance/replacement.
- **Battery Compartment:** Include a separate removable battery compartment **only** if a battery + charging/protection circuit is explicitly designed and approved; default MVP is mains/USB-powered.
- **Branding:** Engraved/embossed `FocusTag` mark on the front panel to indicate the tap target zone.

## 2. Installed-Location Acceptance Tests (Post-Build)
- Measure read distance and tap reliability with the reader **mounted inside the final enclosure on the target wall** (not only on an open bench).
- Verify no RF detuning from nearby metal door frames, conduit, or mounting screws.
- Verify tap-to-Pi acceptance latency remains ≤ 2 seconds at p95 on the healthy private LAN.
