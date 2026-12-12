# ADR-001: Defer Physical Hardware and Device Testing Until Post-Build

**Status:** Approved by System Owner (2026-12-12)  
**Date:** 2026-12-12  
**Owners:** System Owner

## Context
The FocusTag baseline documentation (Phase 0, Phase 1, Phase 2, and Phase 5) requires physical hardware inspection (2 ESP32 boards, 2 PN532-described NFC modules, 1 Raspberry Pi 3B+) and on-device testing on an iQOO Neo 10 Android phone prior to advancing through software milestones.

On 2026-12-12, the System Owner explicitly instructed:
> "remove testing device requirment.. once we built the whole system then we will proceed to that stage"

## Decision
1. **Defer physical device gates during software construction:** Physical hardware inspection, bench wiring, ESP32/PN532 hardware-in-loop tests, Raspberry Pi hardware deployment, and physical iQOO Neo 10 testing are deferred to a dedicated **Post-Build Hardware & Device Verification Stage** after the software system is built.
2. **Preserve safety and honesty constraints:**
   - Do **not** fabricate hardware pinouts, voltage levels, NFC chip revisions, or iQOO Neo 10 OEM/background test results.
   - Firmware (`firmware/esp32-reader/`) will isolate board/driver/pin configuration in a clearly documented hardware-abstraction/config header so exact verified pins and PN532 driver selection (I2C/SPI/UART) can be plugged in during the post-build hardware stage.
   - Software milestones will be verified using automated unit/integration tests (`pytest`, frontend tests, contract/mock-server tests, and static builds/checks) and must clearly label hardware-in-loop behavior as **unverified on physical hardware until post-build stage**.
3. **Post-build exit gate remains mandatory before pilot:** Before any controlled pilot (Phase 6), all deferred physical checks (NFC IC/voltage/pinout verification, enclosure tests, Pi 3B+ soak/restore tests, and iQOO Neo 10 background/permission/Doze tests) must be executed and recorded with real evidence.

## Consequences
- **Positive:** Software architecture, backend, RBAC admin console, Android contracts/mock server, firmware logic, and Azure outbox/sync can be built and automated-tested end-to-end without waiting on physical bench access.
- **Negative / Risk:** Hardware-specific pinouts, NFC module interface quirks, and iQOO Neo 10 OEM battery restrictions remain unverified until the post-build stage and may require configuration or minor adapter updates at that time.
