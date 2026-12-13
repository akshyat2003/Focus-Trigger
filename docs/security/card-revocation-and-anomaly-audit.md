# FocusTag — Card Revocation & Anomaly Audit System

**Document ID:** `SEC-NFC-003`  
**Date:** 2026-12-13

---

## 1. Lost / Stolen / Compromised Card Revocation
- **Immediate Revocation:** In the Admin Console (`https://hub.focustriggerautomation.com:8443` → **Students** → select student → **Revoke card**, or `POST /api/v1/admin/cards/{card_id}/revoke`), the card's status is immediately set to `REVOKED` with timestamp and actor recorded in `audit_events`.
- **Enforcement on Tap:** Any subsequent tap with a revoked card immediately returns `REJECTED` (`REJECTED_REVOKED_CARD`, `"led": "RED"` → **Red LED blink + 2 beeps** on the ESP32) and logs a `tap_events` security record.
- **Replacement:** Issue a new unique card credential via the **Enrollment** workflow; old revoked credentials remain permanently in `card_credentials` for audit traceability (never deleted).

---

## 2. Auditing Unusual Card Usage
The Pi hub records all anomalies in `tap_events` and `audit_events` for operator/auditor review (**Event log** page & `audit-archives/live-snapshot.json`):

| Anomaly Pattern | Detection Signal | Audit / Response Action |
|---|---|---|
| **Revoked Card Presentation** | `tap_events.result == 'REJECTED'` & `reason == 'CARD_REVOKED'` | Alert operator; inspect physical zone for unauthorized access |
| **Unknown-Card Probing** | Burst of `UNKNOWN_CARD` rejections (> 5 in 5 min on one reader) | Inspect reader for card-skimming/fuzzing |
| **Counter Regression / Replay** | `reason == 'COUNTER_REGRESSION'` (`OFFLINE_REPLAY_AUDIT_ONLY`) | Investigate rogue ESP32 or network replay attempt |
| **Impossible Cross-Zone Travel** | Same student tapping two distant zones within < 10 seconds | Flag potential cloned UID card; verify student presence and revoke card if cloned |
