# FocusTag Phase 10 — Network Isolation & Penetration Test Plan

**Target Environment:** `raspfta` (`10.246.199.246` / `hub.focustriggerautomation.com:8443`), ESP32 Readers (`reader-classroom-01`, `reader-library-01`), and Azure Pilot (`rg-focustag-pilot-uae`)

> [!IMPORTANT]
> Run these tests only from an authorized administrative workstation on the FocusTag test network. Record actual command outputs in the Verification Record table (Section 3) after execution.

---

## 1. Test Cases & Expected Isolation Outcomes

| Test ID | Control Tested | Command / Procedure (Run from Test Host on Same Wi-Fi/LAN) | Expected Secure Result |
|---|---|---|---|
| `NET-01` | Port exposure & UFW default-deny | `nmap -Pn -sT -p 1-10000 10.246.199.246` | Only `22/tcp` (pilot only; closed on LAN once `wg0` is enforced), `80/tcp`, `8443/tcp` (and `8883/tcp` if MQTT enabled) appear open. Port `8000` (Uvicorn) and `1883` (plaintext MQTT) are **closed/filtered**. |
| `NET-02` | Raw-IP access blocking (Caddy) | `curl -skI https://10.246.199.246:8443/api/v1/health` | HTTP `403 Forbidden` (no dashboard or API leakage via raw IP). |
| `NET-03` | Domain TLS & health endpoint | `curl --cacert ca.pem -sI https://hub.focustriggerautomation.com:8443/api/v1/health` | HTTP `200 OK` with HSTS (`Strict-Transport-Security`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`. |
| `NET-04` | Discovery service disablement | `nmap -sU -p 5353,5355 10.246.199.246` and on Pi: `systemctl is-active avahi-daemon cups bluetooth` | UDP `5353` (mDNS) and `5355` (LLMNR) closed/filtered; services `inactive` / `disabled`. |
| `NET-05` | Internet exposure check (SSH & MQTT) | From external cellular/WAN network (not on hotspot): `nc -zv -w 3 <PUBLIC_WAN_IP> 22 1883 8883 8443` | Connection timed out / refused on all ports. `hub.focustriggerautomation.com` resolves to `10.246.199.246` (non-routable RFC1918). |
| `NET-06` | MQTTS client certificate enforcement | `mosquitto_pub -h hub.focustriggerautomation.com -p 8883 --cafile ca.pem -t "focustag/readers/reader-classroom-01/events" -m "{}"` (no client cert) | TLS handshake rejected (`tlsv1 alert handshake failure` / connection refused). |
| `NET-07` | Hotspot / Wi-Fi client isolation | From a student test phone on the same Wi-Fi/hotspot, attempt `ping` or TCP connect to ESP32 #1 IP (`10.246.199.36`) | Blocked / timed out when AP Client Isolation is enabled on the campus AP/router. |
| `NET-08` | SSH brute-force protection (`fail2ban`) | Attempt 6 failed SSH logins from a disposable test IP, then run `sudo fail2ban-client status sshd` on Pi | Test IP appears in `Banned IP list` and further TCP `22` attempts drop. (Unban afterward with `sudo fail2ban-client set sshd unbanip <IP>`.) |
| `NET-09` | Outbound egress restriction (Pi) | With egress allowlist active, run on Pi: `curl -I --max-time 5 https://example.com` | Blocked by UFW outbound deny rule; logged in `/var/log/ufw.log`. Azure IoT Hub (`:8883`) and Blob (`:443`) remain reachable. |
| `NET-10` | No IP forwarding / lateral bridging | On Pi: `sysctl net.ipv4.ip_forward` | Returns `net.ipv4.ip_forward = 0`. |

---

## 2. Suspicious Connection & Socket Audit Commands (Pi)

Run periodically or via scheduled audit on `raspfta`:

```bash
# Check listening sockets (expect only 127.0.0.1:8000, *:8443, *:80, *:22, optional *:8883, *:51820)
sudo ss -tulnp

# Check active established outbound/inbound connections
sudo ss -tunap state established

# Review recent UFW blocked packets
sudo grep -i '\[UFW BLOCK\]' /var/log/ufw.log | tail -n 20

# Review Caddy 403/401/5xx anomalies
sudo journalctl -u caddy -n 50 --no-pager
```

---

## 3. Execution & Sign-Off Record

| Test ID | Date Tested | Tester | Result (`PASS` / `FAIL` / `PENDING`) | Notes / Remediation |
|---|---|---|---|---|
| `NET-01` | — | — | `PENDING` | Run `nmap` from admin PC after `harden.sh` |
| `NET-02` | 2026-12-13 | Pilot Verification | `PASS` (pre-hardening) | Caddy configured to return `403` on raw IP |
| `NET-03` | 2026-12-13 | Pilot Verification | `PASS` | `sudo focustag pairing-check` & `curl.exe` returned `200 OK` |
| `NET-04` | — | — | `PENDING` | Verify after disabling `avahi-daemon` & LLMNR |
| `NET-05` | — | — | `PENDING` | Verify from external mobile data |
| `NET-06` | — | — | `PENDING` | Verify when Mosquitto `:8883` profile is active |
| `NET-07` | — | — | `PENDING` | Requires campus AP with Client Isolation |
| `NET-08` | — | — | `PENDING` | Verify via `fail2ban-client status sshd` |
| `NET-09` | — | — | `PENDING` | Verify after enabling UFW default-deny outgoing |
| `NET-10` | — | — | `PENDING` | Verify `sysctl net.ipv4.ip_forward` equals `0` |
