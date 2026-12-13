@description('Azure region for FocusTag Key Vault.')
param location string = resourceGroup().location

@description('Environment suffix (dev, pilot, prod).')
@allowed([
  'dev'
  'pilot'
  'prod'
])
param environment string = 'pilot'

@description('Globally unique prefix.')
param namePrefix string = 'focustag'

var uniqueSuffix = substring(uniqueString(resourceGroup().id), 0, 6)
var vaultName = take(toLower('${namePrefix}-kv-${environment}-${uniqueSuffix}'), 24)

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: vaultName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: true
    publicNetworkAccess: 'Enabled'
  }
}

output keyVaultName string = keyVault.name
output keyVaultUri string = keyVault.properties.vaultUri
