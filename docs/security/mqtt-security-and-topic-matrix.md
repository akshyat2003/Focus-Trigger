# FocusTag — MQTT Security & Topic Authorization Matrix (Phase 9)

**Document ID:** `SEC-MQTT-001`  
**Date:** 2026-12-13

---

## 1. Architecture & Anti-Impersonation Design
- **Azure IoT Hub (`focustag-iothub-pilot-lavbb6`, Port `8883` MQTTS):**
  - Pi gateway (`pi-gateway-01`) connects outbound over TLS 1.2 (`azure-iot-device`) using its unique gateway identity.
- **Local Campus MQTT Profile (`deployment/mqtt/mosquitto.conf`, Port `8883` MQTTS):**
  - **No Plaintext Listener:** Only MQTTS (`8883`) is enabled; `1883` is disabled and blocked by UFW.
  - **Zero Anonymous Access:** `allow_anonymous false`.
  - **mTLS Identity Binding:** `require_certificate true` + `use_identity_as_username true` binds the MQTT session identity to the verified X.509 client certificate Common Name (`CN`) issued by `tools/pki_manager.py`. Changing the MQTT `client_id` cannot impersonate another ESP32 or the Pi backend.
  - **CRL Enforcement:** `crlfile /var/lib/focustag/tls/crl.pem` blocks revoked device certificates immediately.
  - **DoS & Rate Controls:** `max_connections 128`, `message_size_limit 16384` (16 KB), `max_inflight_messages 20`, `max_queued_messages 100`.
  - **Key & Config Protection:** `/etc/mosquitto/conf.d/*` (`0640`, `root:mosquitto`), `/var/lib/focustag/tls/server.key` (`0640`), failed auth logged to `syslog` (`journald`).

---

## 2. Topic Authorization Matrix (`deployment/mqtt/acl.conf`)

| Identity (X.509 CN) | Write Permissions (`PUB`) | Read Permissions (`SUB`) | Denied Examples |
|---|---|---|---|
| **ESP32 #1 (`reader-classroom-01`)** | `focustag/devices/reader-classroom-01/events/#` | `focustag/devices/reader-classroom-01/commands/#` | Writing to `reader-library-01`, reading other devices' events, publishing gateway topics |
| **ESP32 #2 (`reader-library-01`)** | `focustag/devices/reader-library-01/events/#` | `focustag/devices/reader-library-01/commands/#` | Writing to `reader-classroom-01`, reading other devices' events, publishing gateway topics |
| **Pi Backend (`pi-gateway-01`)** | `focustag/devices/+/commands/#`, `focustag/gateway/pi-gateway-01/events/#` | `focustag/devices/+/events/#` | Arbitrary wildcard `#` write, unauthorized system `$SYS` mutation |
