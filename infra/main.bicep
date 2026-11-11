targetScope = 'subscription'

@minLength(1)
@maxLength(64)
param environmentName string

@minLength(1)
param location string

param sessionId string
param deployedBy string
param createdAt string
param resourceGroupName string
param appServiceName string
param appServicePlanName string
param azureOpenAiAccountName string
param azureOpenAiDeployment string
param dataDirectory string

var tags = {
  'app-onboard-skill': 'true'
  'app-onboard-session-id': sessionId
  'created-at': createdAt
  environment: environmentName
  'deployed-by': deployedBy
}

resource targetResourceGroup 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: resourceGroupName
  location: location
  tags: tags
}

module appService './modules/app-service.bicep' = {
  name: 'app-service'
  scope: targetResourceGroup
  params: {
    location: location
    tags: tags
    appServiceName: appServiceName
    appServicePlanName: appServicePlanName
    azureOpenAiAccountName: azureOpenAiAccountName
    azureOpenAiDeployment: azureOpenAiDeployment
    dataDirectory: dataDirectory
  }
}

module roleAssignments './modules/role-assignments.bicep' = {
  name: 'role-assignments'
  scope: targetResourceGroup
  params: {
    azureOpenAiAccountName: azureOpenAiAccountName
    appServiceId: appService.outputs.appServiceId
    appPrincipalId: appService.outputs.principalId
  }
}

output webAppName string = appService.outputs.appServiceName
output webAppUrl string = appService.outputs.appServiceUrl
