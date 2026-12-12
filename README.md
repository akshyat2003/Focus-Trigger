# FocusTag (`Focus-Trigger`)

Local-first campus focus-management and presence system.

## Architecture Summary
- **Local Edge Authority:** Raspberry Pi 3B+ running FastAPI + SQLite (WAL mode).
- **Physical Zone Readers:** ESP32 + NFC reader modules (PlatformIO / Arduino C++), one per physical zone.
- **Student Endpoint:** Android application (Kotlin / Jetpack Compose, soft-enforcement BYOD mode), implemented by Person A after API contract handoff.
- **Cloud Layer:** Azure IoT Hub (telemetry), Azure Blob Storage (encrypted archives & backups), Azure Monitor. Local operations remain independent of internet/Azure availability.

## Repository Layout
- `docs/` — PRD baseline, proposed PRD v1.2, ADRs, architecture, security, privacy, and audit records.
- `firmware/` — ESP32 reader firmware (added in Phase 1).
- `backend/` — FastAPI edge service, migrations, and pytest suite (added in Phase 1+).
- `admin-ui/` — Role-based React + Vite + TypeScript admin console (added in Phase 4).
- `android-contracts/` — OpenAPI, WebSocket specs, fixtures, and mock server for Person A (added in Phase 2).
- `deployment/` — Raspberry Pi OS, systemd, reverse proxy/TLS, and backup scripts (added in Phase 1+/5).
- `azure/` — Infrastructure, policies, and monitoring definitions (added in Phase 5).

## Current Status
- **Phase 0:** Repository initialized; `ADR-001` defers physical hardware and iQOO Neo 10 device testing until after the full software system is built.
