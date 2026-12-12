@description('Azure region for FocusTag resources (approved before deployment).')
param location string = resourceGroup().location

@description('Short environment suffix (e.g., dev, pilot, prod).')
@allowed([
  'dev'
  'pilot'
  'prod'
])
param environment string = 'pilot'

@description('Globally unique prefix for FocusTag Azure resources.')
param namePrefix string = 'focustag'

@description('IoT Hub SKU name (F1 for free dev/test, B1/S1 for pilot/prod).')
@allowed([
  'F1'
  'B1'
  'S1'
])
param iotHubSkuName string = 'F1'

@description('Log Analytics retention in days.')
@minValue(30)
@maxValue(365)
param logRetentionDays int = 30

var uniqueSuffix = substring(uniqueString(resourceGroup().id), 0, 6)
var storageName = toLower('${namePrefix}${environment}${uniqueSuffix}')
var iotHubName = '${namePrefix}-iothub-${environment}-${uniqueSuffix}'
var logAnalyticsName = '${namePrefix}-logs-${environment}-${uniqueSuffix}'

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: logAnalyticsName
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: logRetentionDays
  }
}

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: take(storageName, 24)
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
    encryption: {
      services: {
        blob: {
          enabled: true
        }
      }
      keySource: 'Microsoft.Storage'
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-01-01' = {
  parent: storageAccount
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: 14
    }
  }
}

resource auditArchiveContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobService
  name: 'audit-archives'
  properties: {
    publicAccess: 'None'
  }
}

resource piBackupsContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobService
  name: 'pi-backups'
  properties: {
    publicAccess: 'None'
  }
}

resource lifecyclePolicy 'Microsoft.Storage/storageAccounts/managementPolicies@2023-01-01' = {
  parent: storageAccount
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          enabled: true
          name: 'archive-and-backup-retention'
          type: 'Lifecycle'
          definition: {
            actions: {
              baseBlob: {
                tierToCool: {
                  daysAfterModificationGreaterThan: 30
                }
                delete: {
                  daysAfterModificationGreaterThan: 180
                }
              }
            }
            filters: {
              blobTypes: [
                'blockBlob'
              ]
              prefixMatch: [
                'audit-archives/'
                'pi-backups/'
              ]
            }
          }
        }
      ]
    }
  }
}

resource iotHub 'Microsoft.Devices/IotHubs@2023-06-30' = {
  name: iotHubName
  location: location
  sku: {
    name: iotHubSkuName
    capacity: 1
  }
  properties: {
    minTlsVersion: '1.2'
    eventHubEndpoints: {
      events: {
        retentionTimeInDays: 1
        partitionCount: 2
      }
    }
  }
}

resource iotHubDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'iothub-to-loganalytics'
  scope: iotHub
  properties: {
    workspaceId: logAnalytics.id
    logs: [
      {
        category: 'Connections'
        enabled: true
      }
      {
        category: 'DeviceTelemetry'
        enabled: true
      }
    ]
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

output storageAccountName string = storageAccount.name
output iotHubHostName string = iotHub.properties.hostName
output logAnalyticsWorkspaceId string = logAnalytics.id
