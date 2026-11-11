param azureOpenAiAccountName string
param appServiceId string
param appPrincipalId string

var cognitiveServicesOpenAiUserRoleId = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'

resource azureOpenAi 'Microsoft.CognitiveServices/accounts@2026-11-01' existing = {
  name: azureOpenAiAccountName
}

resource appOpenAiUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(azureOpenAi.id, appServiceId, cognitiveServicesOpenAiUserRoleId)
  scope: azureOpenAi
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAiUserRoleId)
    principalId: appPrincipalId
    principalType: 'ServicePrincipal'
  }
}
