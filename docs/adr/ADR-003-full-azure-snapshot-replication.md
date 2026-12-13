# ADR-003: Full Hub State Replication to Azure Blob Storage

**Status:** Proposed per System Owner request (2026-12-13)  
**Date:** 2026-12-13  
**Amends:** [ADR-002](ADR-002-azure-architecture-and-data-minimization.md)

## Context
Under `ADR-002`, Azure received only minimized aggregate telemetry (IoT Hub) and encrypted SQLite backups (`pi-backups`). On 2026-12-13, the System Owner requested that all hub data—students, card credential records, live presence, zones, readers, policies, devices, tap events, and audit events—be replicated to Azure as well.

## Decision
1. **Opt-in Full Hub Snapshot (`AZURE_FULL_SNAPSHOT_SYNC=true`):**
   - On each sync cycle, `azure/sync/azure_sync_worker.py` exports a read-only JSON snapshot (`live-snapshot.json`) of all non-secret hub tables (`students`, `card_credentials`, `zones`, `readers`, `policies`, `policy_versions`, `policy_packages`, `devices`, `presence_sessions`, `tap_events`, `audit_events`) to the private `audit-archives` Blob container (`focustagpilotlavbb6`).
   - **Secrets remain excluded:** `admin_users` password hashes, `admin_sessions`, `readers.secret_hash`, `devices.token_hash`, and `pairing_tokens` are **never** included in `live-snapshot.json`.
   - **Credential representation:** The Pi stores hashed/fingerprinted card credentials (`card_credentials`); raw plaintext NFC UIDs are not stored in SQLite or uploaded.
2. **Local Authority Preserved:**
   - The Raspberry Pi remains the sole write authority for live presence and policy decisions; Azure Blob Storage holds an asynchronous read-only replica alongside encrypted full `.db.gz.enc` backups in `pi-backups`.

## Consequences
- **Positive:** All operational hub, dashboard, and app-facing state is inspectable in Azure (`audit-archives/live-snapshot.json` and `pi-backups/*.db.gz.enc`).
- **Negative / Risk:** Storing student names and presence history in `audit-archives/live-snapshot.json` increases cloud privacy scope; ensure `allowBlobPublicAccess: false`, Azure RBAC least privilege, and institutional privacy notice coverage before pilot.
