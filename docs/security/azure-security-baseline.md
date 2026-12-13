# FocusTag Phase 13 — Azure Security Baseline

**Status:** Phase 13 Deliverable  
**Subscription:** Azure for Students (`rg-focustag-pilot-uae`, Region: `uaenorth`)  
**Resources:** `focustag-iothub-pilot-lavbb6` (`F1`), `focustagpilotlavbb6` (`Standard_LRS`), `focustag-logs-pilot-lavbb6` (`PerGB2018`), and [`keyvault.bicep`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/infrastructure/keyvault.bicep)

---

## 1. Identity, MFA & Access Governance (Items 1, 2, 3, 4, 14)

| Control | Baseline Requirement | Implementation in FocusTag Azure |
|---|---|---|
| **Azure Entra ID** | Single tenant directory (`Default Directory`) for all cloud operators; zero shared admin Microsoft accounts. | Separate named Entra ID accounts per administrator; service principals/managed identities for automation. |
| **MFA Enforcement** | Phishing-resistant MFA (Authenticator / FIDO2) mandatory for all users with Azure portal, CLI, or RBAC roles. | Enable **Microsoft Entra Security Defaults** (free tier) or **Conditional Access** requiring MFA on all Azure Management APIs (`Microsoft Azure Management`). |
| **Least-Privilege RBAC** | No standing `Owner` or `Contributor` assignments for daily operations; scope roles to `rg-focustag-pilot-uae` or specific resources. | See [`azure-iam-matrix.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/azure-iam-matrix.md). |
| **Managed Identities** | Eliminate long-lived storage keys and connection strings for Azure-hosted workloads. | Enable System-Assigned Managed Identity on any Azure Function / Container App / VM / Logic App consuming `focustagpilotlavbb6` (`Storage Blob Data Contributor`), `focustag-iothub-pilot-lavbb6`, and Key Vault (`Key Vault Secrets User`). |
| **Periodic Permission Reviews** | Quarterly review of `rg-focustag-pilot-uae` role assignments, service principals, and IoT Hub device identities. | Run `az role assignment list --resource-group rg-focustag-pilot-uae -o table` and prune stale accounts/SAS keys. |

---

## 2. Secrets & Backup Protection (Items 5, 6, 13)

- **Azure Key Vault ([`keyvault.bicep`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/infrastructure/keyvault.bicep)):**
  - `enableRbacAuthorization: true` (no legacy vault access policies).
  - `enableSoftDelete: true` (`softDeleteRetentionInDays: 90`) and `enablePurgeProtection: true`.
  - Store `FOCUSTAG_BACKUP_FERNET_KEY`, storage keys/SAS credentials, and IoT Hub connection/cert references in Key Vault; restrict read access to `Key Vault Secrets User` only for authorized identities.
- **Cloud Backup Protection (`focustagpilotlavbb6`, [`main.bicep`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/infrastructure/main.bicep)):**
  - `minimumTlsVersion: 'TLS1_2'`, `supportsHttpsTrafficOnly: true`, `allowBlobPublicAccess: false`.
  - Both containers (`pi-backups`, `audit-archives`) set `publicAccess: 'None'`.
  - Blob **14-day soft delete** (`deleteRetentionPolicy.days: 14`) protects against accidental or ransomware deletion.
  - Backups uploaded by `azure_sync_worker.py` are **client-side encrypted** (`Fernet` → `*.db.gz.enc`) before leaving the Raspberry Pi, plus Azure Storage server-side AES-256 encryption at rest.
  - **Production Enhancement:** Enable Blob Versioning (`isVersioningEnabled: true`) and **Immutable Blob Storage** (time-based WORM retention policy) on `pi-backups` & `audit-archives` so even a compromised storage key cannot delete recent backups.

---

## 3. Cloud Logging, Defender for Cloud & Azure Monitor (Items 9, 10, 11, 12)

- **Cloud Activity & Diagnostic Logging:**
  - Azure Activity Log (subscription control-plane events: RBAC changes, Key Vault access/modifications, Storage key regeneration, IoT Hub device creation/deletion) routed to `focustag-logs-pilot-lavbb6`.
  - Resource Diagnostic Settings enabled on IoT Hub (`Connections`, `DeviceTelemetry`, `C2DCommands`), Storage (`StorageWrite`, `StorageDelete`), and Key Vault (`AuditEvent`).
- **Microsoft Defender for Cloud:**
  - Enable **Cloud Security Posture Management (CSPM) Foundational** (free) across the subscription to track Secure Score and CIS/Azure Benchmark recommendations.
  - Depending on budget/plan, enable **Defender for Storage** (anomalous access / malware scanning on `focustagpilotlavbb6`) and **Defender for Key Vault** (unusual secret-read alerts). Note: Defender for IoT Hub / paid plans should be sized against the Azure for Students credit budget before enabling.
- **Azure Monitor & Security Alerts:**
  - Leverage [`alerts-and-kql.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/monitoring/alerts-and-kql.md) in `focustag-logs-pilot-lavbb6`:
    - Alert on **Pi gateway heartbeat/telemetry silence** (> 15 minutes).
    - Alert on **IoT Hub authentication failures** (`401`/`403` connection errors).
    - Alert on **Key Vault `SecretGet` from unexpected IPs** or **Storage key listing (`listKeys`)** in Azure Activity Log.
    - Alert on **RBAC role assignment changes** in `rg-focustag-pilot-uae`.
