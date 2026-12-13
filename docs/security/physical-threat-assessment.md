# FocusTag — Physical Threat Assessment (Phase 7)

**Document ID:** `SEC-PHY-002`  
**Date:** 2026-12-13

| Physical Threat | Target | Likelihood | Impact | Controls & Residual Gap |
|---|---|---|---|---|
| **MicroSD Card Removal / Offline Read** | `pi-gateway-01` | Medium | High | Lockable cabinet + tamper seal + `ca.key` removed offline (`shred -u`). *Gap:* Pi 3B+ MicroSD is unencrypted at rest unless LUKS partition is added. |
| **USB / UART / JTAG Firmware Extraction** | `ESP32 #1`, `ESP32 #2` | Medium | Medium | Sealed enclosure + per-reader revocable tokens + production `JTAG_DISABLE` / `DISABLE_DL_*` / Flash Encryption (`Phase 4`). |
| **Rogue USB Device Plugged into Pi** | `pi-gateway-01` | Low | High | Locked cabinet + non-root `focustag` user + `usbguard` / disabled auto-mount in production. |
| **Power Cut / Brownout Corruption** | Pi + ESP32s | Medium | Medium | SQLite WAL mode + `PRAGMA integrity_check` backups + ESP32 LittleFS `/offline_queue.jsonl` + recommended Pi mini-UPS. |
| **Physical Reader Theft or Swap** | `ESP32 #1`, `ESP32 #2` | Low | Medium | Tamper seal + 30s heartbeat (`offline` alert after 90s) + instant `reader_id` revocation. |
