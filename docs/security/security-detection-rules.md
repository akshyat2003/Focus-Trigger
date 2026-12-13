# FocusTag Phase 19 — Security Detection Rules (12 Scenarios)

**Workspace:** `focustag-logs-pilot-lavbb6` (Azure Log Analytics) + Local Pi `auditd`/`journald`  
Builds on operational alerts in [`alerts-and-kql.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/monitoring/alerts-and-kql.md).

---

| # | Detection Rule | Data Source | Trigger Threshold / Condition | Severity |
|---|---|---|---|---|
| 1 | **Multiple failed logins** | `audit_events` (`LOGIN_FAILED`) + `auth.log` (`sshd`) | `>= 5` failed admin web logins or SSH attempts from same IP/username within **5 minutes** | **Sev 1 (High)** |
| 2 | **Unknown device registration** | `audit_events` (`DEVICE_ENROLLED`) + Azure IoT Hub `Connections` | Device enrolled outside maintenance window or IoT Hub connection from unapproved `deviceId` | **Sev 1 (High)** |
| 3 | **MQTT authentication failures** | `mosquitto.log` + IoT Hub `Connections` (`ResultType != "Success"`) | `>= 3` TLS/SAS/client-cert auth failures within **5 minutes** | **Sev 1 (High)** |
| 4 | **Unauthorized topic access** | `mosquitto.log` (`Denied PUBLISH` / `Denied SUBSCRIBE`) | Any `>= 1` ACL denial (possible compromised ESP32 attempting cross-device topic spoofing) | **Sev 0 (Critical)** |
| 5 | **Unexpected firmware changes** | `readers.firmware_version` / `tap_events` | `firmware_version` changes without an approved signed OTA deployment record | **Sev 0 (Critical)** |
| 6 | **Expired or revoked certificates** | `openssl x509 -checkend`, `mosquitto.log`, `caddy` | Cert `< 14 days` to expiry (`Sev 2`) or handshake rejected for expired/revoked cert (`Sev 1`) | **Sev 1 / Sev 2** |
| 7 | **Unusual administrator actions** | `audit_events` (`USER_CREATED`, `USER_UPDATED`, `CONFIG_UPDATED`, `READER_SECRET_ROTATED`) | Admin privilege change or config mutation outside business hours (`22:00–06:00` local) | **Sev 1 (High)** |
| 8 | **Suspicious data exports** | `focustag-hub` (`GET /api/v1/admin/audit/export.csv`) + Azure Storage `StorageRead` | `>= 3` CSV exports in 1 hour or `BlobGet` from an unrecognized IP | **Sev 1 (High)** |
| 9 | **Abnormal attendance activity** | `tap_events` (`UNKNOWN_CARD`, `STALE_OFFLINE_EVENT`) | `>= 10` unknown card taps or stale offline replays on one reader in **5 minutes** (card fuzzing / replay probe) | **Sev 2 (Medium)** |
| 10 | **Unexpected outbound connections** | `/var/log/ufw.log` (`[UFW BLOCK]` `OUT=`) + `ss -tunap` | Any outbound attempt to non-Azure / non-APT / non-NTP external IP | **Sev 0 (Critical)** |
| 11 | **Repeated service restarts** | `systemd` journal (`focustag-hub`, `caddy`, `focustag-azure-sync`, `mosquitto`) | `>= 3` restarts of any FocusTag unit within **10 minutes** | **Sev 1 (High)** |
| 12 | **Abnormal API traffic** | `caddy` / `focustag-hub` (`401`, `403`, `422`, `5xx`) | `>= 30` `401`/`403` responses from one IP in **1 minute** (scanning / brute-force) | **Sev 1 (High)** |

---

## Sample KQL Queries (Azure Log Analytics)

### Rule 3 & 6 — IoT Hub Auth / TLS Failures
```kusto
AzureDiagnostics
| where ResourceProvider == "MICROSOFT.DEVICES"
| where Category == "Connections" and ResultType != "Success"
| summarize Failures = count() by bin(TimeGenerated, 5m), OperationName, ResultType, ResultDescription
| where Failures >= 3
```

### Rule 1 & 12 — Pi Syslog SSH / Caddy / UFW Anomalies (when AMA is attached)
```kusto
Syslog
| where Facility in ("auth", "authpriv", "kern", "daemon")
| where SyslogMessage has_any ("Failed password", "BAN", "UFW BLOCK", "CSRF_FAILED", "READER_ID_MISMATCH")
| summarize Hits = count() by bin(TimeGenerated, 5m), HostName, Facility, ProcessName
| where Hits >= 5
```

### Rule 8 — Azure Storage Unusual Blob Reads / Key Listing
```kusto
AzureActivity
| where ResourceGroup =~ "rg-focustag-pilot-uae"
| where OperationNameValue has_any ("listKeys", "roleAssignments/write", "vaults/secrets")
| project TimeGenerated, Caller, CallerIpAddress, OperationNameValue, ActivityStatusValue
| order by TimeGenerated desc
```
