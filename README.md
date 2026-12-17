# FocusTag (`Focus-Trigger`)

Local-first campus focus-management and presence system with Azure cloud telemetry, archiving, and monitoring.

## Architecture Summary
- **Local Edge Authority:** Raspberry Pi 3B+ running FastAPI + SQLite (WAL mode).
- **Physical Zone Readers:** ESP32 + PN532 NFC reader modules (SPI, PlatformIO / Arduino C++) with Green/Red LED + Buzzer tap feedback.
- **Admin Console:** React + Vite + TypeScript dashboard (`dashboard/`).
- **Student Endpoint:** Android Kotlin / Jetpack Compose app (`android/`). It also has a **Personal mode** for individual buyers: their own NFC tag locks and unlocks the apps they choose, with analytics kept on the phone (see `android/README.md`).
- **Cloud Layer (Azure Only):** Azure IoT Hub (telemetry), Azure Blob Storage (encrypted archives & backups), and Azure Monitor / Log Analytics (`azure/`). Local campus operations remain independent of internet/Azure availability.

## Repository Structure
- `firmware/esp32-reader/` — ESP32 SPI NFC reader firmware, LED/buzzer feedback controller, and Unity native tests.
- `backend/` — FastAPI edge service, SQLite WAL persistence, and pytest suite.
- `dashboard/` — Admin web dashboard (React + Vite + TypeScript).
- `android/` — Android application (Kotlin + Jetpack Compose).
- `azure/` — Azure Bicep infrastructure, data-minimization/retention policies, and Monitor/KQL alerts.
- `tools/` — Local site CA generator and reader/device simulators.
- `docs/` — PRD baseline, ADRs (`ADR-001`, `ADR-002`, `ADR-009`), hardware/wiring/enclosure specs, network topology, and Azure outbox contract.
