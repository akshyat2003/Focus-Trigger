# Initial Repository Audit

**Date:** 2026-12-12  
**Workspace:** `c:\Users\aksha\OneDrive\Desktop\Focus-Trigger`  
**Remote:** `https://github.com/akshyat2003/Focus-Trigger.git`

## 1. Repository State Prior to Initialization
- Directory was completely empty (0 files, 0 subdirectories).
- No `.git` repository, branches, remotes, or commit history existed.
- `FocusTag_Product_PRD_v1.1.pdf` was not present in the workspace; baseline requirements were derived from the FocusTag v1.2 Complete System Documentation & Master Implementation Prompt.

## 2. User-Approved Scope Adjustment
- The System Owner confirmed `https://github.com/akshyat2003/Focus-Trigger.git` as the target repository.
- The System Owner directed that **physical hardware and testing-device verification (ESP32, PN532, Raspberry Pi 3B+, iQOO Neo 10) be deferred** until after the full software system is built. Recorded in [ADR-001](../adr/ADR-001-deferred-hardware-and-device-testing.md).

## 3. Initial Requirements Traceability Matrix

| Req ID | Domain | Requirement Summary | Artifact / Module | Verification Status |
|---|---|---|---|---|
| `REQ-LOC-01` | Location (NFC) | Authoritative indoor check-in, same-zone checkout, direct transfer, hold dedupe, stable `event_id`, audit-only offline replay | Pending (`backend/`, `firmware/`) | Not started |
| `REQ-LOC-02` | Location (GPS) | Separate permissioned campus-perimeter geofence; never classroom proof; never overwrites recent accepted NFC zone | Pending (`backend/`, `android-contracts/`) | Not started |
| `REQ-BYOD-01` | Android BYOD | Soft-mode status, guidance, notifications, focus timer, policy receipt/ACK; no whole-device suspension claim | Pending (`android-contracts/`) | Not started |
| `REQ-BYOD-02` | Managed DPC | Separate Device Owner profile (deferred unless institutionally provisioned & ADR-approved) | Deferred | N/A |
| `REQ-HW-01` | Hardware | 2 ESP32 + 2 PN532-described modules + 1 Pi 3B+; physical verification deferred to post-build stage per ADR-001 | `docs/adr/ADR-001-deferred-hardware-and-device-testing.md` | Deferred (ADR-001) |
| `REQ-FW-01` | Firmware | PlatformIO/Arduino C++, unique `reader_id`, revocable credential, TLS validation, debounce, flash offline queue, ~30s heartbeat | Pending (`firmware/esp32-reader/`) | Not started |
| `REQ-BE-01` | Pi Backend | Python/FastAPI/Pydantic, SQLite WAL single writer, versioned migrations, freshness/expiry (`<30m` RECENT, `30m–12h` STALE, `12h` expiry), desired/applied policy state | Pending (`backend/app/`) | Not started |
| `REQ-RBAC-01` | Dashboards & Auth | Deny-by-default server-side RBAC with `institution_id`/`campus_id` scope; separate dashboards for Super Admin, College Admin, Campus Admin, Operator, Auditor/Viewer, Support Tech, Student | Pending (`backend/`, `admin-ui/`) | Not started |
| `REQ-CLD-01` | Azure Sync | IoT Hub telemetry, Blob Storage encrypted archive/backups, Azure Monitor; transactional outbox; data minimization; offline-resilient local core | Pending (`backend/`, `azure/`) | Not started |
| `REQ-AND-01` | Android Handoff | OpenAPI, WebSocket protocol, fixtures & mock server for Person A; iQOO Neo 10 verification deferred per ADR-001 | Pending (`android-contracts/`) | Not started |
| `REQ-SEC-01` | Security & Ops | TLS everywhere, no secrets in Git, LAN-only Pi, daily backups (7+ copies, `<26h` alert), restore drill | Pending (`deployment/`, `docs/security/`) | Not started |

## 4. Prioritized Phase 0 Gap List

| Priority | Gap | Severity | Target Location | Verification Step |
|---|---|---|---|---|
| P0 | Original `FocusTag_Product_PRD_v1.1.pdf` not committed in repo | Medium | `docs/PRD_v1.1_original.pdf` | Copy PDF into `docs/` once provided |
| P0 | Phase 0 ADRs (Location precedence/GPS, BYOD soft mode, Azure data-minimization, RBAC scope) | High | `docs/adr/` | Draft and review with System Owner |
| P0 | System architecture, data schemas, threat model, network topology, privacy checklist | High | `docs/architecture/`, `docs/security/`, `docs/privacy/` | Document & review before Phase 1 |
| P1 | Dashboard sitemap, role-permission matrix, and API authorization contracts | High | `docs/architecture/api-contract.md`, `docs/admin-ui/` | Review before Phase 1/4 |
| Deferred | Physical hardware wiring/photos & iQOO Neo 10 OEM validation | High (Post-build) | `docs/hardware/`, `docs/android-handoff/` | Execute post-build per ADR-001 |
