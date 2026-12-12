# FocusTag Network Topology & Local TLS Architecture

**Status:** Design specification (physical router/AP validation deferred to post-build stage per [ADR-001](../adr/ADR-001-deferred-hardware-and-device-testing.md))

## 1. LAN Topology
- **Dedicated Private 2.4 GHz Wi-Fi LAN:** Serves ESP32 NFC readers (2.4 GHz 802.11 b/g/n) and student Android phones on campus.
- **Raspberry Pi 3B+ Connection:** Wired via Ethernet to the private router/AP.
- **Addressing:** Static IP or DHCP reservations for the Raspberry Pi (e.g., `10.42.0.10/24`) and each registered ESP32 reader.
- **Client Isolation Check:** Router AP/client isolation **must allow** local peers (ESP32 readers and Android clients) to reach the Pi's LAN IP on port `443` (HTTPS/WSS), while optionally isolating peer-to-peer traffic between student phones.
- **Time Synchronization (NTP):** Local NTP or router-provided NTP for rough device timestamps; **Pi server commit time is always authoritative** for event ordering and presence state.

## 2. Firewall & Exposure Rules
- **No WAN Port Forwarding:** Zero inbound ports exposed from the public internet to the Raspberry Pi or readers.
- **Pi Interface Binding:** Admin console, API, and WebSocket endpoints bind only to the trusted private LAN interface (and `127.0.0.1` behind the local reverse proxy).
- **Outbound Internet (Pi Only):** Permitted for:
  - Approved Azure IoT Hub (`8883/TCP` MQTTS or `443/TCP` HTTPS/AMQPS-over-WS).
  - Approved Azure Blob Storage (`443/TCP` HTTPS).
  - Raspberry Pi OS security updates.
- **Outage Behavior:** If WAN/internet or Azure is unreachable, the local LAN, reader-to-Pi event ingestion, presence state machine, and local admin console continue operating normally.

## 3. Local TLS & Credential Strategy
- **Local CA / Certificate:** Provision a private FocusTag local Certificate Authority (CA) on the Pi (or institution-issued internal cert) with a documented renewal schedule.
- **Certificate Pinning / Validation:**
  - ESP32 readers embed the FocusTag local CA root certificate and **validate the Pi's server certificate** on every TLS connection (`WiFiClientSecure`). No insecure `setInsecure()` bypass in release builds.
  - Android client validates the local CA / server certificate per the handoff security spec.
- **Per-Reader Authentication:**
  - Each reader has a unique `reader_id` (e.g., `reader-zone-a-01`) and a unique revocable bearer/API credential (or mTLS client cert) stored outside Git.
  - Compromised or replaced readers can be revoked immediately on the Pi without affecting other readers.
