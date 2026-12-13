# FocusTag Phase 19 — Alert Escalation & Incident Log

---

## 1. Alert Severity & Escalation Matrix

| Severity | Examples | Initial Triage SLA | Escalation Path | Immediate Containment |
|---|---|---|---|---|
| **Sev 0 (Critical)** | Unauthorized MQTT topic access, unexpected firmware change, unexpected outbound C2 connection, confirmed credential/CA key leak | **15 minutes** | Primary Admin → Security Lead → Campus IT / Faculty Sponsor | Isolate Pi network (`ufw` / unplug WAN), revoke compromised reader/device/admin session, rotate keys |
| **Sev 1 (High)** | `>= 5` failed logins, unknown device registration, MQTT auth failures, off-hours `SUPER_ADMIN` mutation, suspicious CSV export, repeated service restarts | **1 hour** | Primary Admin → Security Lead | Verify Fail2Ban ban, inspect `audit_events` & `journalctl`, suspend suspect user/reader |
| **Sev 2 (Medium)** | Abnormal `UNKNOWN_CARD` / `STALE_OFFLINE_EVENT` burst, cert `< 14 days` to expiry, Pi telemetry silence `> 15 min` | **4 hours** | On-call System Admin | Inspect physical reader & PN532 logs, renew cert, check hotspot/campus Wi-Fi |
| **Sev 3 (Low)** | Single raw-IP `403` probe on Caddy, single user typo login | **24 hours** | Logged for weekly review | No immediate action unless pattern escalates |

---

## 2. Incident Log

Record all `Sev 0`–`Sev 2` security events, containment actions, and root-cause remediation below (or in the corresponding Azure Monitor Incident ticket):

| Incident ID | Timestamp (UTC) | Severity | Rule Triggered | Affected Asset(s) | Summary & Root Cause | Containment & Remediation | Status |
|---|---|---|---|---|---|---|---|
| `INC-2026-000` | `2026-12-13T00:00:00Z` | `Sev 3` | Baseline Template | `raspfta` | Example baseline entry — no active security incident. | Verified `fail2ban`, `auditd`, `ufw`, and Caddy raw-IP `403`. | `CLOSED` |
