# FocusTag — Proposed PRD v1.2

**Status:** Proposed baseline (pending formal ADR approvals for location/GPS, Azure, and RBAC details)  
**Immutable Source Baseline:** `FocusTag_Product_PRD_v1.1.pdf` (10 December 2026)  
**Date:** 12 December 2026  
**Repository:** `https://github.com/akshyat2003/Focus-Trigger.git`

## 1. Confirmed Decisions
- **Location:** Dual-source model — NFC tap at registered ESP32 readers is authoritative for indoor physical zones; GPS geofence provides separate, permissioned campus-perimeter/outdoor context and never overwrites a more recent accepted NFC zone.
- **BYOD Mode:** Soft enforcement for ordinary student-owned phones (status, guidance, notifications, focus timer, policy receipt/acknowledgement). No claim of arbitrary whole-device app suspension. Optional fully managed Device Owner mode is deferred to a separate deployment profile.
- **Cloud / Azure:** Azure IoT Hub (telemetry), Azure Blob Storage (encrypted archives & backups), and Azure Monitor. Raspberry Pi remains the local source of truth; local operations continue during internet/Azure outages.
- **Role-Based Dashboards:** Dedicated role-specific views enforced server-side with `institution_id` and `campus_id` scoping (Super Admin, College Admin, Campus Admin, Operator, Auditor/Viewer, Support Technician, and Student in Android).
- **Android Ownership:** System Owner delivers OpenAPI, WebSocket protocol, fixtures, and mock server first; Person A implements the Kotlin/Compose Android app after handoff.
- **Build-Time Hardware/Device Testing:** Deferred to post-build verification stage per [ADR-001](adr/ADR-001-deferred-hardware-and-device-testing.md).

## 2. Preserved v1.1 Non-Negotiable Rules
- Raspberry Pi is the sole authority for accepted NFC presence, student-card mapping, reader-zone mapping, and policy selection.
- Same-zone checkout, direct zone transfer, continuous-hold deduplication, stable `event_id`, and audit-only offline replay.
- Presence freshness defaults: `<30 min` RECENT, `30 min–12 h` STALE, `12 h` expiry.
- Separate desired vs. applied policy states (`APPLIED` only after valid device acknowledgement).
- TLS on all network communication, no WAN port forwarding to the Pi, no secrets in Git, and audited admin mutations with mandatory reason.
