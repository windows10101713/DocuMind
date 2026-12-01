targetScope = 'resourceGroup'

@description('AZD environment name used to generate a deterministic site name.')
param environmentName string = 'documind'

@description('Azure region for the new Web App; defaults to the existing resource group region.')
param location string = resourceGroup().location

@description('Dedicated minimum paid Linux App Service Plan for DocuMind.')
param appServicePlanName string = 'azasp${uniqueString(subscription().id, resourceGroup().id, location, environmentName)}'

@description('Existing Azure OpenAI account used by DocuMind.')
param azureOpenAiAccountName string = 'lpsaoai6683krc01'

@description('Azure OpenAI deployment name.')
param azureOpenAiDeployment string = 'gpt-4.1-mini-gs'

@description('Persistent App Service home directory for account and application data.')
param dataDirectory string = '/home/data'

var resourceToken = uniqueString(subscription().id, resourceGroup().id, location, environmentName)
var appName = 'azapp${resourceToken}'
var openAiUserRoleId = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'

resource appServicePlan 'Microsoft.Web/serverfarms@2025-03-01' = {
  name: appServicePlanName
  location: location
  kind: 'linux'
  sku: {
    name: 'B1'
    tier: 'Basic'
    size: 'B1'
    family: 'B'
    capacity: 1
  }
  properties: {
    reserved: true
  }
}

resource azureOpenAi 'Microsoft.CognitiveServices/accounts@2026-09-01' existing = {
  name: azureOpenAiAccountName
}

resource webApp 'Microsoft.Web/sites@2025-03-01' = {
  name: appName
  location: location
  kind: 'app,linux'
  tags: {
    'azd-service-name': 'web'
  }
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
    }
  }
}

resource appSettings 'Microsoft.Web/sites/config@2025-03-01' = {
  parent: webApp
  name: 'appsettings'
  properties: {
    AZURE_OPENAI_ENDPOINT: azureOpenAi.properties.endpoint
    AZURE_OPENAI_API_VERSION: '2024-10-21'
    AZURE_OPENAI_CHAT_DEPLOYMENT: azureOpenAiDeployment
    AZURE_OPENAI_USE_ENTRA: 'true'
    DOCUMIND_DATA_DIR: dataDirectory
    DOCUMIND_COOKIE_SECURE: 'true'
    WEBSITE_ENABLE_APP_SERVICE_STORAGE: 'true'
    SCM_DO_BUILD_DURING_DEPLOYMENT: 'true'
  }
}

resource openAiUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(azureOpenAi.id, webApp.id, openAiUserRoleId)
  scope: azureOpenAi
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', openAiUserRoleId)
    principalId: webApp.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

output SERVICE_WEB_NAME string = webApp.name
output SERVICE_WEB_URI string = 'https://${webApp.properties.defaultHostName}'
