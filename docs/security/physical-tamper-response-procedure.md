# FocusTag — Physical Tamper Response Procedure (Phase 7)

**Document ID:** `SEC-PHY-003`  
**Date:** 2026-12-13

---

## 1. Tamper Detection Triggers
- Broken, peeled, or mismatched tamper-evident seal on the Pi cabinet or an ESP32 enclosure.
- Reader heartbeat drops (`OFFLINE` > 90s in **Readers** dashboard) without scheduled maintenance.
- Unexpected Pi reboot (`uptime` reset), missing MicroSD, or unauthorized cable/USB device attached.

---

## 2. Immediate Response Steps
1. **Isolate & Revoke:**
   - **If an ESP32 reader was tampered with:** Immediately click **Revoke** on that `reader_id` in **`https://hub.focustriggerautomation.com:8443` → Readers** and revoke its certificate in `pki_manager.py`.
   - **If the Raspberry Pi was tampered with:** Disconnect the Pi from the network, disable `pi-gateway-01` in Azure IoT Hub (`az iot hub device-identity update --hub-name focustag-iothub-pilot-lavbb6 --device-id pi-gateway-01 --status disabled`), and rotate Azure Storage keys.
2. **Inspect & Preserve Evidence:**
   - Photograph the broken seal, enclosure, and connected wiring before touching hardware.
   - Export `tap_events` and `audit_events` from the Pi (or `audit-archives/live-snapshot.json` in Azure) covering the suspected window.
3. **Recover:**
   - **ESP32:** Follow the replacement procedure in `docs/hardware/esp32-secure-provisioning-and-replacement.md` with a fresh `READER_TOKEN`.
   - **Raspberry Pi:** Re-image a clean MicroSD card, run `install.sh` + `harden.sh`, restore `focustag.db` from the latest verified Azure `pi-backups/*.db.gz.enc`, issue fresh TLS certs, and rotate all reader/admin credentials.
4. **Reseal & Log:** Apply a new numbered tamper seal, update `physical-hardware-security-checklist.md`, and record the incident in `audit_events`.
