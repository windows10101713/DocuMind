param location string
param tags object
param appServiceName string
param appServicePlanName string
param azureOpenAiAccountName string
param azureOpenAiDeployment string
param dataDirectory string

resource appServicePlan 'Microsoft.Web/serverfarms@2026-08-01' existing = {
  name: appServicePlanName
}

resource azureOpenAi 'Microsoft.CognitiveServices/accounts@2026-11-01' existing = {
  name: azureOpenAiAccountName
}

resource webApp 'Microsoft.Web/sites@2026-08-01' = {
  name: appServiceName
  location: location
  kind: 'app,linux'
  tags: union(tags, {
    'azd-service-name': 'web'
  })
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: appServicePlan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --proxy-headers'
      alwaysOn: true
      healthCheckPath: '/api/health'
      ftpsState: 'Disabled'
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      http20Enabled: true
      appSettings: [
        { name: 'AZURE_OPENAI_ENDPOINT', value: azureOpenAi.properties.endpoint }
        { name: 'AZURE_OPENAI_API_VERSION', value: '2024-10-21' }
        { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: azureOpenAiDeployment }
        { name: 'AZURE_OPENAI_USE_ENTRA', value: 'true' }
        { name: 'DOCUMIND_DATA_DIR', value: dataDirectory }
        { name: 'DOCUMIND_COOKIE_SECURE', value: 'true' }
        { name: 'WEBSITE_ENABLE_APP_SERVICE_STORAGE', value: 'true' }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'ORYX_DISABLE_COMPRESSION', value: 'true' }
        { name: 'WEBSITES_CONTAINER_START_TIME_LIMIT', value: '1800' }
      ]
    }
  }
}

resource scmPublishingCredentials 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: webApp
  name: 'scm'
  properties: {
    allow: true
  }
}

resource ftpPublishingCredentials 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: webApp
  name: 'ftp'
  properties: {
    allow: false
  }
}

output appServiceName string = webApp.name
output appServiceUrl string = 'https://${webApp.properties.defaultHostName}'
output appServiceId string = webApp.id
output principalId string = webApp.identity.principalId
