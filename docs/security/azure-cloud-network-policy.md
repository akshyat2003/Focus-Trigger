# FocusTag Phase 13 — Azure Cloud Network Policy (Firewalls, NSGs, and Private Networking)

**Scope:** `rg-focustag-pilot-uae` (`focustag-iothub-pilot-lavbb6`, `focustagpilotlavbb6`, `focustag-logs-pilot-lavbb6`, Key Vault)

---

## 1. Current Pilot vs. Campus Production Network Architecture

- **Current Mobile Hotspot Pilot:** Because the Raspberry Pi (`raspfta`) connects over a dynamic mobile carrier IP, Azure PaaS services (`IoT Hub`, `Storage`, `Key Vault`) allow TLS-authenticated connections without a static campus egress IP.
- **Target Campus Production:** Once the Raspberry Pi moves behind a campus/institute gateway with a static public egress IP (or Azure VPN Gateway / ExpressRoute):
  1. **Storage Account (`focustagpilotlavbb6`) & Key Vault Firewall:** Set `publicNetworkAccess: 'Enabled'` with `defaultAction: 'Deny'`, allowing **only** the campus static public IP CIDR (and trusted Azure services bypass for Backup/Monitor), or disable public access completely and route over **Private Endpoints**.
  2. **Private Networking (VNet + Private Endpoints):**
     - Provision `vnet-focustag-prod` (`10.98.0.0/16`) with:
       - `snet-private-endpoints` (`10.98.1.0/24`): Private Endpoints for Blob Storage (`privatelink.blob.core.windows.net`), Key Vault (`privatelink.vaultcore.azure.net`), and IoT Hub (`privatelink.azure-devices.net`).
       - `snet-compute` (`10.98.2.0/24`): Any Azure Functions / Container Apps processing telemetry.
       - `GatewaySubnet` (`10.98.255.0/27`) or WireGuard hub VM for site-to-site VPN from the campus.

---

## 2. Network Security Group (NSG) Rules (For VNet Subnets)

When deploying VNet subnets (`snet-compute` / `snet-private-endpoints`), attach NSGs with default-deny inbound posture:

| Priority | Direction | Name | Source | Destination | Port / Proto | Action |
|---|---|---|---|---|---|---|
| `100` | Inbound | `Allow-Campus-VPN-HTTPS` | Campus VPN / Gateway | `snet-private-endpoints` | `443/tcp` | **Allow** |
| `110` | Inbound | `Allow-Campus-VPN-MQTTS` | Campus VPN / Gateway | `snet-private-endpoints` (IoT Hub PE) | `8883/tcp` | **Allow** |
| `4096` | Inbound | `Deny-All-Inbound` | `*` | `*` | `*` | **Deny** |
| `100` | Outbound | `Allow-Compute-To-PE` | `snet-compute` | `snet-private-endpoints` | `443/tcp`, `8883/tcp` | **Allow** |
| `110` | Outbound | `Allow-AzureMonitor` | `snet-compute` | `AzureMonitor` service tag | `443/tcp` | **Allow** |
| `4096` | Outbound | `Deny-Internet-Egress` | `snet-compute` | `Internet` | `*` | **Deny** |

---

## 3. Hardening Key Vault & Storage Network Access (`keyvault.bicep` / `main.bicep`)

- **Key Vault (`keyvault.bicep`):** Currently `publicNetworkAccess: 'Enabled'` for pilot bootstrap; in production add `networkAcls: { bypass: 'AzureServices', defaultAction: 'Deny', ipRules: [{ value: '<CAMPUS_STATIC_IP>/32' }] }` or attach a Private Endpoint (`publicNetworkAccess: 'Disabled'`).
- **Storage Account (`main.bicep`):** Keep `allowBlobPublicAccess: false`, `supportsHttpsTrafficOnly: true`, `minimumTlsVersion: 'TLS1_2'`, and add `networkAcls` IP allowlist / Private Endpoint when moving off dynamic mobile carrier IPs.
