# FocusTag Phase 10 — Network Topology & Segmentation Design

**Status:** Phase 10 Deliverable  
**Applies to:** FocusTag Edge Hub (`raspfta`, Raspberry Pi 3B+ on Debian 13 `trixie`), ESP32-D0WD-V3 NFC Readers (`reader-classroom-01`, `reader-library-01`), Android Companion App, and Azure Pilot (`rg-focustag-pilot-uae`)

---

## 1. Purpose
Prevent an attacker who compromises one segment (for example, a student phone on campus Wi-Fi, an exposed hotspot client, or a single ESP32 reader) from pivoting laterally to the Raspberry Pi OS, the SQLite database, the MQTT broker, or cloud credentials.

---

## 2. Network Topology (Current Bench vs. Target Campus Production)

| Environment | Topology | Addressing & DNS |
|---|---|---|
| **Current Pilot / Mobile Hotspot Bench** | Mobile hotspot (`private` SSID) connects Pi (`raspfta`), Windows admin PC, Android phone, and 2× ESP32 readers on a flat `/24` (`10.246.199.0/24`). | Pi: `10.246.199.246`, DNS `hub.focustriggerautomation.com` → `10.246.199.246` (DNS-only A record). Caddy serves `:8443` for `hub.focustriggerautomation.com` and returns `403` on raw IP requests. |
| **Target Campus Production** | Segmented VLANs + Wired Pi Ethernet + WireGuard Admin VPN (`wg0`). | **VLAN 10 (Admin/MGMT):** `10.99.10.0/24` + WireGuard `10.99.0.0/24`<br>**VLAN 20 (IoT Readers):** `10.99.20.0/24` (ESP32s, no internet egress)<br>**VLAN 30 (Student BYOD Wi-Fi):** `10.99.30.0/24` (client isolation enabled, `:8443` only to Hub)<br>**Pi Wired Trunk/Access:** `eth0` in dedicated server/hub port. |

```text
                       +-------------------------------------------+
                       |        Azure Cloud (uaenorth)             |
                       |  focustag-iothub-pilot-lavbb6 (MQTT/TLS)  |
                       |  focustagpilotlavbb6.blob.core.windows.net|
                       +---------------------+---------------------+
                                             ^
                                             | Outbound TLS 1.2+ / mTLS or SAS-over-TLS (:8883 / :443)
                                             | (No inbound WAN ports opened)
+----------------------------+    +----------+-----------+    +------------------------------+
|  Admin / WireGuard Net     |    |  Raspberry Pi Hub    |    |   IoT Reader Segment         |
|  wg0: 10.99.0.0/24         +--->|  raspfta (eth0/wlan0)|<---+   ESP32 #1 classroom-01      |
|  SSH (:22) + Admin UI      |    |  Caddy :8443 (TLS)   |    |   ESP32 #2 library-01        |
+----------------------------+    |  Mosquitto :8883     |    |   HTTPS :8443 / MQTTS :8883  |
                                  |  Uvicorn 127.0.0.1   |    +------------------------------+
                                  +----------+-----------+
                                             ^
                                             | HTTPS :8443 (SNI: hub.focustriggerautomation.com)
                                             | Client Isolation ON (no peer-to-peer Wi-Fi)
                                  +----------+-----------+
                                  |  Student BYOD Wi-Fi  |
                                  |  Android App (TLS CA)|
                                  +----------------------+
```

---

## 3. Segmentation & Isolation Controls (Items 1–11)

### 3.1 Separate Administrative and IoT Networks
- **Campus Production:** Place ESP32 readers on an isolated **IoT VLAN / SSID (`VLAN 20`)** with no access to campus staff workstations, student Wi-Fi, or the internet. Place Pi SSH (`22/tcp`) and administrative dashboard access on the **Management VLAN (`VLAN 10`) / WireGuard (`wg0`, `10.99.0.0/24`)**.
- **Hotspot Pilot Mitigation:** Where VLANs are unavailable on a phone hotspot, host-based controls on `raspfta` enforce separation: Caddy blocks raw-IP HTTP/HTTPS access (`403`), Uvicorn binds strictly to `127.0.0.1:8000`, and UFW limits inbound ports to `22`, `80`, and `8443` from RFC1918 LAN ranges only.

### 3.2 Restrict Hotspot Access
- Use a dedicated WPA2/WPA3-Personal passphrase (≥ 16 random characters) solely for FocusTag devices; never use an open hotspot or shared guest Wi-Fi.
- Enable **AP / Client Isolation** whenever supported by the router/AP so a compromised student device cannot scan or ARP-spoof ESP32 readers or the Pi's management services.
- Disable WPS, UPnP, and hotspot auto-tethering when the pilot is not actively running.
- Bind static DHCP reservations (or static IPs) for `raspfta` (`10.246.199.246`) and ESP32 MAC addresses.

### 3.3 Configure Ethernet Firewall Policies
- When connected via wired Ethernet (`eth0`) on campus:
  - Enforce 802.1X / MAC port-security on the switch port feeding the Pi.
  - Apply interface-scoped UFW rules (`in on eth0` / `in on wg0`) rather than blanket any-interface rules.
  - Disable `wlan0` on the Pi when `eth0` is connected in production so the Pi cannot accidentally bridge Wi-Fi and Ethernet (`net.ipv4.ip_forward = 0`).

### 3.4 Allow Only Required Communication Ports
- Inbound to Pi: `8443/tcp` (Caddy TLS for API/Dashboard), `80/tcp` (HTTP→HTTPS redirect for `hub.focustriggerautomation.com`), `8883/tcp` (MQTTS when MQTT profile is active), `51820/udp` (WireGuard), and `22/tcp` (SSH restricted to Admin IP / `wg0`).
- All other inbound ports (`8000`, `1883`, `5353`, `631`, etc.) are denied by UFW default-deny (`ufw default deny incoming`) and/or bound to `127.0.0.1`.

### 3.5 Disable Unnecessary Network Discovery Services
Disable broadcast/multicast discovery daemons on the Pi so attackers on the LAN cannot enumerate services or exploit mDNS/LLMNR/NetBIOS spoofing:
```bash
sudo systemctl disable --now avahi-daemon avahi-daemon.socket
sudo systemctl disable --now cups cups-browsed
sudo systemctl disable --now bluetooth hciuart
# Ensure systemd-resolved does not advertise LLMNR or mDNS
# In /etc/systemd/resolved.conf: LLMNR=no, MulticastDNS=no
```

### 3.6 Prevent Direct Internet Access to MQTT and SSH
- **Zero router port-forwarding:** Never forward ports `22`, `1883`, `8883`, `8000`, or `8443` on the campus WAN router or mobile carrier gateway.
- **UFW source restriction:** Allow `22/tcp` and `8883/tcp` only from private RFC1918 subnets (`10.0.0.0/8`, `192.168.0.0/16`) or `wg0` (`10.99.0.0/24`).
- **DNS A record (`hub.focustriggerautomation.com → 10.246.199.246`):** Resolves to a private RFC1918 IP, which is non-routable on the public internet (Cloudflare proxy disabled / DNS-only).

### 3.7 WireGuard for Remote Administration
- Remote SSH and dashboard maintenance use **WireGuard (`wg0`, `10.99.0.0/24`, UDP `51820`)** configured via [`wg0.conf.example`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/deployment/network/wg0.conf.example).
- Once WireGuard peers are provisioned, remove LAN-wide `22/tcp` access and allow SSH solely via `in on wg0`.
- `net.ipv4.ip_forward = 0` ensures WireGuard only terminates admin sessions on the Pi and does not route external traffic into the IoT segment.

### 3.8 TLS for Device-to-Gateway Communication
- **ESP32 ↔ Pi Hub (`:8443`):** HTTPS over TLS 1.2+ with `WiFiClientSecure` pinning the site root CA (`ca.pem`) and verifying `hub.focustriggerautomation.com`.
- **ESP32 ↔ Mosquitto (`:8883`, Phase 9 profile):** MQTTS with `tls_version tlsv1.2` and mandatory client certificates (`require_certificate true`, `use_identity_as_username true`).
- **Android App ↔ Pi Hub (`:8443`):** HTTPS pinning `FOCUSTAG_SITE_CA_PEM` built into the APK.

### 3.9 Mutual TLS (mTLS) for Gateway-to-Cloud Communication
- **Azure IoT Hub (`focustag-iothub-pilot-lavbb6.azure-devices.net:8883`):** Currently authenticated via device SAS connection string over TLS 1.2+. Target production upgrade: switch `pi-gateway-01` authentication from symmetric SAS key to **X.509 CA-signed / self-signed mTLS certificate** stored in `/etc/focustag/certs/` (chmod `600`, owned by `focustag`) or TPM/hardware key element, matching the IoT Hub X.509 authentication mode.
- **Azure Blob Storage (`focustagpilotlavbb6.blob.core.windows.net:443`):** TLS 1.2+ (`minTlsVersion: TLS1_2`), encrypted payload (`*.db.gz.enc`), migrating from shared account key to **Microsoft Entra / Managed Identity or short-lived SAS tokens** retrieved via Azure Key Vault.

### 3.10 Outbound Network Restrictions (Egress Control)
- **ESP32 Readers:** Zero internet access required. On campus firewall/AP, block all outbound WAN traffic (`0.0.0.0/0`) from the IoT VLAN; permit only traffic to `10.246.199.246:8443` (and `:8883` if MQTT is enabled) plus local DHCP (`67/udp`) and DNS (`53/udp`) if needed.
- **Raspberry Pi Hub:** Restrict outbound UFW/egress to required destinations only:
  - `443/tcp` → Azure Blob Storage (`focustagpilotlavbb6.blob.core.windows.net`), Debian `apt` security mirrors (or internal mirror), and NTP (`123/udp` via `systemd-timesyncd`).
  - `8883/tcp` (or `443/tcp` WebSockets) → Azure IoT Hub (`focustag-iothub-pilot-lavbb6.azure-devices.net`).
  - `53/udp,tcp` → Approved campus/hotspot DNS resolver.
  - Deny arbitrary outbound connections (preventing reverse shells or C2 callbacks).

### 3.11 Monitor Suspicious Connections
- **Host IDS / Auth:** `fail2ban` (`sshd` jail) + `auditd` (`/etc/focustag/`, `/var/lib/focustag/tls/`, `sudoers`) deployed in `deployment/raspberry-pi/harden.sh`.
- **Connection & Firewall Telemetry:**
  - Enable `ufw logging medium` (`/var/log/ufw.log`) to capture blocked inbound/outbound connection attempts.
  - Review active sockets (`ss -tunap`) and Caddy access logs (`journalctl -u caddy`) for repeated `403` hits (raw-IP probing) or unknown client IPs.
  - Forward Pi security & sync events to **Azure Log Analytics (`focustag-logs-pilot-lavbb6`)** for alerting on brute-force SSH, unexpected outbound egress, or certificate failures.
