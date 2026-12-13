# FocusTag Phase 13 — Azure Cloud Security Assessment

**Scope:** `rg-focustag-pilot-uae` (`uaenorth`) — `focustag-iothub-pilot-lavbb6`, `focustagpilotlavbb6`, `focustag-logs-pilot-lavbb6`, and [`keyvault.bicep`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/infrastructure/keyvault.bicep)

---

## 1. Control Verification Summary

| # | Phase 13 Requirement | Current Status | Evidence / Remediation Action |
|---|---|---|---|
| 1 | Configure Azure Entra ID | **Configured** | Tenant `Default Directory` hosts subscription and resource group `rg-focustag-pilot-uae`. |
| 2 | Require MFA for administrators | **Action Required (Portal)** | Verify Microsoft Entra Security Defaults / Conditional Access MFA is enabled for all admin accounts. |
| 3 | Apply least-privilege RBAC | **Documented** | Defined in [`azure-iam-matrix.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/azure-iam-matrix.md); run quarterly `az role assignment list` audit. |
| 4 | Use managed identities for supported services | **Planned for Cloud Compute** | No Azure VMs/Functions deployed yet; required for any cloud processor accessing Storage/Key Vault. |
| 5 | Store application secrets in Azure Key Vault | **IaC Ready** | [`keyvault.bicep`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/infrastructure/keyvault.bicep) enables RBAC, 90-day soft delete, and purge protection. |
| 6 | Restrict Key Vault access | **Pilot Open / Prod Locked** | RBAC authorization enabled (`enableRbacAuthorization: true`); add `networkAcls` IP allowlist or Private Endpoint in production. |
| 7 | Configure private networking where appropriate | **Roadmap (Campus Prod)** | Mobile hotspot pilot uses dynamic IP; move to VNet + Private Endpoints in [`azure-cloud-network-policy.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/azure-cloud-network-policy.md). |
| 8 | Apply NSGs and firewall restrictions | **PaaS Hardened / VNet NSG Ready** | Storage enforces `allowBlobPublicAccess: false`, `supportsHttpsTrafficOnly: true`, `TLS1_2`; VNet NSG table defined for production. |
| 9 | Enable cloud activity logging | **Configured (Workspace Ready)** | `focustag-logs-pilot-lavbb6` provisioned; verify Diagnostic Settings on IoT Hub, Storage, and Key Vault send logs to workspace. |
| 10 | Enable Microsoft Defender for Cloud | **Foundational CSPM** | Enable free Foundational CSPM; evaluate Defender for Storage & Key Vault against Azure for Students budget. |
| 11 | Configure Azure Monitor | **Configured** | `focustag-logs-pilot-lavbb6` (`PerGB2018`, 30-day retention) deployed in `main.bicep`. |
| 12 | Configure security alerts | **KQL Defined** | Alerts defined in [`alerts-and-kql.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/azure/monitoring/alerts-and-kql.md) and [`azure-security-baseline.md`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/docs/security/azure-security-baseline.md). |
| 13 | Protect cloud backups | **Active** | Private containers (`None`), 14-day soft delete, server-side AES-256 + client-side Fernet encryption (`*.db.gz.enc`). Add immutable WORM policy in production. |
| 14 | Review cloud permissions periodically | **Scheduled** | Quarterly `az role assignment list` & `az iot hub device-identity list` review defined. |
