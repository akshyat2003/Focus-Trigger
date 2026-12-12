# Azure Monitor Alerts & KQL Queries

## 1. Recommended Operational Alerts
| Alert Name | Condition | Severity | Notes |
|---|---|---|---|
| **Pi Gateway Disconnected** | No IoT Hub heartbeat / connection event from Pi gateway for > 15 minutes | Sev 2 (Warning) | Distinguishes WAN outage from local Pi failure |
| **Backup Age Exceeded** | No new encrypted backup blob in `pi-backups` for > **26 hours** | Sev 1 (Critical) | Matches PRD baseline 26-hour threshold |
| **Outbox Backlog Spike** | Telemetry reports `pending_outbox_count > 500` or `oldest_pending_item_at > 2 hours` | Sev 2 (Warning) | Indicates prolonged sync stall |
| **Budget Threshold** | Monthly spend exceeds 80% of approved pilot budget | Sev 2 (Warning) | Configured in Azure Cost Management |

## 2. Example Log Analytics KQL Queries

### Recent Gateway Connection Events
```kusto
AzureDiagnostics
| where ResourceProvider == "MICROSOFT.DEVICES"
| where Category == "Connections"
| project TimeGenerated, OperationName, Level, ResultType, properties_s
| order by TimeGenerated desc
| take 50
```

### Telemetry Ingestion Errors
```kusto
AzureDiagnostics
| where ResourceProvider == "MICROSOFT.DEVICES"
| where Category == "DeviceTelemetry" and ResultType != "Success"
| project TimeGenerated, OperationName, ResultType, ResultDescription
| order by TimeGenerated desc
```
