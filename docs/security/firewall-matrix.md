# FocusTag Phase 10 — Firewall Matrix (Pi UFW, Campus VLAN/Router, and Egress Rules)

**Applies to:** Raspberry Pi Edge Hub (`raspfta`), ESP32 Readers (`reader-classroom-01`, `reader-library-01`), Android App, and Azure Pilot (`rg-focustag-pilot-uae`)

---

## 1. Raspberry Pi Host Firewall (`ufw`) Policy

Default posture:
- `sudo ufw default deny incoming`
- `sudo ufw default deny outgoing` (production egress-locked profile; pilot uses `allow outgoing` until DNS/IP allowlist is pinned)
- `sudo ufw logging medium`

### 1.1 Inbound Rules (Pi `raspfta`)

| Rule ID | Interface | Source | Dest Port / Proto | Service | Action | Notes / Production Tightening |
|---|---|---|---|---|---|---|
| `IN-01` | `lo` | `127.0.0.1` | `8000/tcp` | `focustag-hub` (Uvicorn) | **ALLOW** (loopback only) | Never bound to `0.0.0.0`; unreachable from LAN. |
| `IN-02` | `wg0` | `10.99.0.0/24` | `22/tcp` | OpenSSH (`sshd`) | **ALLOW** | Production target: SSH allowed **only** on `wg0`. |
| `IN-03` | `eth0` / `wlan0` | `10.0.0.0/8`, `192.168.0.0/16` | `22/tcp` | OpenSSH (`sshd`) | **ALLOW (Pilot only)** | Remove once `wg0` is verified; Fail2Ban active (`maxretry=5`). |
| `IN-04` | `eth0` / `wlan0` / `wg0` | `10.0.0.0/8`, `192.168.0.0/16`, `10.99.0.0/24` | `8443/tcp` | Caddy Reverse Proxy (HTTPS) | **ALLOW** | Caddy rejects raw IP with `403`; serves `hub.focustriggerautomation.com` only. |
| `IN-05` | `eth0` / `wlan0` | `10.0.0.0/8`, `192.168.0.0/16` | `80/tcp` | Caddy HTTP→HTTPS Redirect | **ALLOW** | Redirects `hub.focustriggerautomation.com` to `:8443`; raw IP → `403`. |
| `IN-06` | `eth0` / `wlan0` | IoT Subnet (`VLAN 20` / `10.246.199.0/24`) | `8883/tcp` | Mosquitto MQTTS (Phase 9) | **ALLOW (when enabled)** | Mutual TLS required (`require_certificate true`), ACL per device CN. |
| `IN-07` | `eth0` / `wlan0` | Admin Peer WAN/LAN IP | `51820/udp` | WireGuard (`wg0`) | **ALLOW** | Encrypted UDP tunnel; drops unauthenticated packets silently. |
| `IN-08` | Any | `0.0.0.0/0` (Internet / Public) | `22, 1883, 8883, 8000, 8443` | Any | **DENY** | No WAN port forwarding; internet access to SSH & MQTT blocked. |
| `IN-09` | Any | Any | `5353/udp`, `5355/udp`, `631/tcp` | mDNS / LLMNR / CUPS | **DENY + Disabled** | Services masked/disabled to prevent LAN discovery/spoofing. |

---

### 1.2 Outbound Rules (Pi `raspfta` Egress Control)

| Rule ID | Destination | Dest Port / Proto | Purpose | Action |
|---|---|---|---|---|
| `OUT-01` | `focustag-iothub-pilot-lavbb6.azure-devices.net` | `8883/tcp` (or `443/tcp`) | Azure IoT Hub telemetry (`focustag-azure-sync`) | **ALLOW** |
| `OUT-02` | `focustagpilotlavbb6.blob.core.windows.net` | `443/tcp` | Encrypted SQLite & snapshot backup upload | **ALLOW** |
| `OUT-03` | Approved DNS Resolver (Hotspot/Campus DNS) | `53/udp`, `53/tcp` | Name resolution (`hub`, Azure endpoints, NTP, APT) | **ALLOW** |
| `OUT-04` | Campus / Debian NTP Pool | `123/udp` | `systemd-timesyncd` (required for TLS & TOTP/session validity) | **ALLOW** |
| `OUT-05` | `deb.debian.org` / `security.debian.org` / `archive.raspberrypi.com` | `443/tcp`, `80/tcp` | `unattended-upgrades` security patching | **ALLOW** |
| `OUT-06` | Any other internet IP (`0.0.0.0/0`) | Any | Arbitrary outbound / reverse shell / unauthorized exfiltration | **DENY** |

---

## 2. Network / VLAN / Hotspot Router Matrix

| Source Segment | Destination Segment | Allowed Ports / Protocols | Blocked Traffic |
|---|---|---|---|
| **IoT Readers (`VLAN 20`)** | **Pi Hub (`10.246.199.246`)** | `8443/tcp` (HTTPS), `8883/tcp` (MQTTS) | SSH (`22`), HTTP (`8000`), ICMP sweep, all other LAN/WAN IPs |
| **IoT Readers (`VLAN 20`)** | **Internet (`0.0.0.0/0`)** | None (0 ports) | All internet egress blocked |
| **Student BYOD (`VLAN 30`)** | **Pi Hub (`10.246.199.246`)** | `8443/tcp` (`hub.focustriggerautomation.com` only) | SSH (`22`), MQTTS (`8883`), peer-to-peer Wi-Fi (Client Isolation ON) |
| **Admin / WireGuard (`wg0`)** | **Pi Hub (`10.99.0.1`)** | `22/tcp` (SSH), `8443/tcp` (Admin UI) | Forwarding to IoT VLAN (`ip_forward=0`) |
| **Public Internet (WAN)** | **Any Campus / Hotspot Device** | None (0 inbound ports) | Direct SSH (`22`), MQTT (`1883`/`8883`), Hub (`8443`) |

---

## 3. Applying Production UFW Egress & WireGuard Rules on the Pi

Run only after verifying `wg0` connectivity so you do not lock yourself out:

```bash
# 1. Enable UFW logging for suspicious connection monitoring
sudo ufw logging medium

# 2. Allow WireGuard UDP
sudo ufw allow 51820/udp comment "WireGuard VPN"

# 3. Allow SSH & Admin strictly on wg0 (remove broad LAN SSH rule once wg0 works)
sudo ufw allow in on wg0 to any port 22 proto tcp comment "SSH via WireGuard only"
sudo ufw allow in on wg0 to any port 8443 proto tcp comment "Hub Admin via WireGuard"

# 4. Verify active rules
sudo ufw status numbered
```
