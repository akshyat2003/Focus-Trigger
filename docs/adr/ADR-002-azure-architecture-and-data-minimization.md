# ADR-002: Azure Architecture, Data Minimization, and Outage Resilience

**Status:** Proposed for System Owner approval (2026-12-12)  
**Date:** 2026-12-12  
**Owners:** System Owner

## Context
FocusTag requires cloud connectivity for approved telemetry, encrypted audit archives, protected backup copies, and operational monitoring while keeping the Raspberry Pi 3B+ as the sole local authority for campus presence and policy decisions.

## Decision

### 1. Approved Azure Services (Minimal Footprint)
- **Azure IoT Hub:** Gateway/reader/device telemetry and connectivity health.
- **Azure Blob Storage:** Encrypted audit archive exports and protected SQLite/configuration backup copies (two separate containers: `audit-archives` and `pi-backups`).
- **Azure Monitor (Log Analytics + Alerts):** Cloud integration health, backup-age alerting (> 26 hours), and sync-backlog alerts.
- **Excluded Services:** No AKS/Kubernetes, Redis, Azure SQL, Cosmos DB, or microservices without a separate ADR and measured justification.

### 2. Local Authority & Outage Independence
- The Raspberry Pi writes every accepted NFC event, presence transition, and audit record to its local SQLite WAL database **first**.
- Within the same local transaction, the Pi inserts a durable `CloudOutboxItem` record.
- If internet or Azure is unavailable, local NFC check-ins, checkouts, transfers, policy selection, and the local admin console continue operating normally.
- Cloud reconciliation must **never** blindly overwrite local live presence state on the Pi.

### 3. Cloud Data Minimization (Non-Negotiable)
By default, the Pi **must not** upload:
- Raw NFC UIDs or card secrets.
- Reader, device, or admin authentication secrets/tokens.
- Full student PII (names, emails, phone numbers) when a pseudonymous `student_ref` suffices.
- Continuous GPS location histories or raw trails.
- Unnecessary hardware/phone identifiers.
- Sensitive internal policy details not required for cloud monitoring/archiving.

### 4. Region, Budget, Encryption & Access Controls
- **Region:** Single approved region closest to the campus (default placeholder: `centralindia` or `eastus`, set at deployment via parameter).
- **Budget & SKU Guardrail:** Start with Free/Basic IoT Hub tier (`F1` for dev/pilot, `B1`/`S1` only when device count/C2D needs justify it) and Standard_LRS Blob Storage with lifecycle expiry. Configure an Azure Budget alert before provisioning.
- **Encryption:** TLS 1.2+ in transit; AES-256 encryption at rest on Blob Storage; client-side/Pi-side encryption for SQLite backup archives before upload.
- **RBAC & Network:** Least-privilege RBAC (no shared Contributor keys in app code); Pi connects outbound over HTTPS (`443`) / MQTTS (`8883`) only. Public blob anonymous access is disabled.

## Consequences
- **Positive:** Cloud costs remain minimal, student privacy is protected by design, and campus operations are immune to internet/Azure outages.
- **Negative / Trade-off:** Cross-campus analytics requiring raw PII cannot be performed in Azure without a future privacy-approved ADR.
