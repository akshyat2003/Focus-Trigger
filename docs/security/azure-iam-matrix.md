# FocusTag Phase 13 — Azure IAM & RBAC Matrix

**Scope:** Subscription / Resource Group `rg-focustag-pilot-uae` (`uaenorth`)

---

## 1. Human & Automation Role Matrix (Least Privilege)

| Principal / Persona | Scope | Assigned Azure RBAC Role | Allowed Actions | Explicitly Prohibited |
|---|---|---|---|---|
| **Break-Glass / Subscription Owner** | Subscription | `Owner` (Emergency only, MFA + hardware key, offline alert on login) | Disaster recovery, billing, initial RBAC delegation | Daily operational use |
| **Cloud Infrastructure Admin** | `rg-focustag-pilot-uae` | `Contributor` (or `User Access Administrator` only during setup) | Deploy Bicep templates (`main.bicep`, `keyvault.bicep`) | Accessing Key Vault secret values unless explicitly granted `Key Vault Secrets Officer` |
| **Security / Audit Reviewer** | `rg-focustag-pilot-uae` | `Reader` + `Log Analytics Reader` + `Security Reader` | View resource configs, Defender Secure Score, KQL logs, alerts | Modifying IoT Hub devices, Storage, Key Vault secrets, or RBAC |
| **Key Vault Custodian** | Key Vault (`focustag-kv-*`) | `Key Vault Secrets Officer` (scoped to KV only) | Create/rotate `FOCUSTAG_BACKUP_FERNET_KEY` and cloud secrets | Modifying network firewalls or IoT Hub routing |
| **Pi Sync Worker (`pi-gateway-01`)** | IoT Hub (`focustag-iothub-pilot-lavbb6`) & Storage (`pi-backups`, `audit-archives`) | **IoT Hub Device Identity (`pi-gateway-01`)** + **Container-scoped SAS / Entra App (`Storage Blob Data Contributor` on containers only)** | Send telemetry for `pi-gateway-01`; upload blobs to `pi-backups` & `audit-archives` | Listing all storage keys (`listKeys`), deleting other containers, registering new IoT devices |
| **Azure Cloud Function / Processor (Future)** | Storage + Key Vault + Log Analytics | **System-Assigned Managed Identity** (`Storage Blob Data Reader`, `Key Vault Secrets User`) | Read encrypted snapshots/metadata, fetch secrets | Writing to Key Vault or modifying RBAC |
| **GitHub Actions CI/CD (IaC Deploy)** | `rg-focustag-pilot-uae` | **OIDC Federated Service Principal** (`Contributor` scoped to RG) | Validate/deploy Bicep without static client secrets | Subscription-wide `Owner` |

---

## 2. Quarterly Permission Review Checklist

```powershell
# 1. List all RBAC assignments on the FocusTag resource group
az role assignment list --resource-group rg-focustag-pilot-uae --query "[].{Principal:principalName, Role:roleDefinitionName, Scope:scope}" -o table

# 2. List IoT Hub devices and verify only approved gateways exist
az iot hub device-identity list --hub-name focustag-iothub-pilot-lavbb6 -o table

# 3. Verify Key Vault RBAC mode is enabled
az keyvault show --name <keyvault-name> --query "properties.enableRbacAuthorization"
```
