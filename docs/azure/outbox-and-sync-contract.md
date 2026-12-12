# Azure Transactional Outbox & Synchronization Contract

**Related ADR:** [ADR-002](../adr/ADR-002-azure-architecture-and-data-minimization.md)

## 1. Transactional Outbox Pattern
Every local mutation that requires cloud telemetry or archiving writes a `CloudOutboxItem` row **inside the same SQLite transaction** as the domain state change:

| Field | Type | Description |
|---|---|---|
| `outbox_id` | UUID string | Primary key |
| `idempotency_key` | string (unique) | Stable key (`<entity_type>:<event_id>:<schema_version>`) |
| `destination` | enum | `IOT_HUB_TELEMETRY`, `BLOB_AUDIT_ARCHIVE`, `BLOB_BACKUP` |
| `institution_id` | string | Scoped institution identifier |
| `campus_id` | string \| null | Optional campus scope |
| `payload_json` | text | Pre-minimized JSON payload (no PII/secrets/raw UIDs) |
| `status` | enum | `PENDING`, `IN_FLIGHT`, `SUCCEEDED`, `DEAD_LETTER` |
| `attempt_count` | integer | Retry counter |
| `next_attempt_at` | ISO-8601 UTC | Scheduled retry timestamp |
| `last_error` | text \| null | Redacted error summary |
| `created_at` | ISO-8601 UTC | Local commit timestamp |
| `synced_at` | ISO-8601 UTC \| null | Cloud acknowledgement timestamp |

## 2. Background Sync Worker Rules
- **Bounded Exponential Backoff + Jitter:** `delay = min(base * 2^attempt, 900s) + jitter(0..30s)`.
- **Idempotency:** Retries always send the exact same `idempotency_key` and `event_id`.
- **Health Metrics Exposed Locally:**
  - `last_successful_sync_at`
  - `oldest_pending_item_at`
  - `pending_outbox_count`
  - `cloud_connectivity_state` (`ONLINE`, `DEGRADED`, `OFFLINE`)
- **Non-Blocking Guarantee:** Outbox worker runs asynchronously; API endpoints and NFC event ingestion never wait on Azure network I/O.
- **Reconciliation:** Cloud data is read-only archive/telemetry; reconciliation never overwrites active local `PresenceSession` rows on the Pi.

## 3. Minimized Telemetry Payload (IoT Hub)
```json
{
  "schema_version": "1.0",
  "event_id": "evt-0192...",
  "correlation_id": "corr-...",
  "institution_id": "inst-demo",
  "campus_id": "campus-main",
  "source_type": "READER_HEARTBEAT",
  "source_id": "reader-zone-a-01",
  "status": "ONLINE",
  "offline_queue_depth": 0,
  "pi_commit_time": "2026-12-12T08:00:00Z"
}
```
Notice: No student names, no raw NFC card UIDs, no reader tokens, and no GPS coordinates.
