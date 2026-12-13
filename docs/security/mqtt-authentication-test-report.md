# FocusTag — MQTT Authentication & ACL Test Report (Phase 9)

**Document ID:** `SEC-MQTT-002`  
**Date:** 2026-12-13  
**Status:** Configuration & test suite defined; live Mosquitto broker execution is pending (current active reader transport is HTTPS `:8443` via Caddy, while Azure IoT Hub MQTTS `:8883` is verified live for `pi-gateway-01`).

---

## 1. Azure IoT Hub MQTTS (`8883`) Live Evidence
- **`pi-gateway-01` (`focustag-iothub-pilot-lavbb6`):** Verified live via `azure_sync_worker.py` (`run_once()` returned `{'telemetry_sent': True, ...}` over TLS 1.2).

---

## 2. Local Mosquitto mTLS & ACL Verification Matrix

| Test Case | Command / Condition | Expected Result |
|---|---|---|
| **TC-MQTT-01: Plaintext 1883 Blocked** | `mosquitto_pub -h <PI_IP> -p 1883 -t test -m hi` | Connection refused (no listener on 1883 + UFW deny) |
| **TC-MQTT-02: Anonymous Rejected** | Connect on `8883` without client certificate | TLS handshake fails (`alert certificate required`) |
| **TC-MQTT-03: Revoked Cert Rejected** | Connect with cert listed in `crl.pem` | TLS handshake fails (`certificate revoked`) |
| **TC-MQTT-04: Valid ESP32 #1 Publish** | `reader-classroom-01` cert publishes to `focustag/devices/reader-classroom-01/events/tap` | **ALLOW** (`PUBACK`) |
| **TC-MQTT-05: Client-ID Spoof Blocked** | `reader-classroom-01` cert sets `-i reader-library-01` and publishes to `focustag/devices/reader-library-01/events/tap` | **DENY** (`use_identity_as_username` binds ACL to `reader-classroom-01`) |
| **TC-MQTT-06: Cross-Device Read Blocked** | `reader-library-01` cert subscribes to `focustag/devices/reader-classroom-01/events/#` | **DENY** (ACL rejects unauthorized topic) |
| **TC-MQTT-07: Oversized Payload Blocked** | Publish > 16 KB (`message_size_limit 16384`) | Broker disconnects / rejects message |
