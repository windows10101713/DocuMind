$ErrorActionPreference = 'Stop'

$projectRoot = $PSScriptRoot
$backendRoot = Join-Path $projectRoot 'backend'
$runtimeRoot = Join-Path $env:TEMP 'documind'
$pidFile = Join-Path $runtimeRoot 'processes.json'
$backendLog = Join-Path $runtimeRoot 'backend.log'
$backendErrorLog = Join-Path $runtimeRoot 'backend-error.log'
$webLog = Join-Path $runtimeRoot 'web.log'
$webErrorLog = Join-Path $runtimeRoot 'web-error.log'

$resourceName = 'lpsaoai6683krc01'
$resourceGroup = 'rg-vpr-test-krc-01'
$endpoint = 'https://lpsaoai6683krc01.openai.azure.com/'
$deployment = 'gpt-4.1-mini-gs'

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw 'Azure CLI (az) is required. Install it and run az login first.'
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw 'Python is required but was not found on PATH.'
}

$account = az account show --output json 2>$null | ConvertFrom-Json
if (-not $account) {
    throw 'Azure CLI is not signed in. Run az login, then retry.'
}

$occupiedPorts = @(8000, 5500) | Where-Object {
    Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue
}
if ($occupiedPorts.Count -gt 0) {
    throw "Required port(s) already in use: $($occupiedPorts -join ', '). Run .\stop.ps1 or stop the existing process first."
}

New-Item -ItemType Directory -Force -Path $runtimeRoot | Out-Null
$key = az cognitiveservices account keys list --name $resourceName --resource-group $resourceGroup --query key1 --output tsv
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($key)) {
    throw 'Could not retrieve the Azure OpenAI key. Check Azure login and Cognitive Services account access.'
}

$env:AZURE_OPENAI_ENDPOINT = $endpoint
$env:AZURE_OPENAI_API_KEY = $key
$env:AZURE_OPENAI_API_VERSION = '2024-10-21'
$env:AZURE_OPENAI_CHAT_DEPLOYMENT = $deployment
$env:AZURE_OPENAI_USE_ENTRA = 'false'

$backendProcess = Start-Process -FilePath 'python' `
    -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000') `
    -WorkingDirectory $backendRoot `
    -RedirectStandardOutput $backendLog `
    -RedirectStandardError $backendErrorLog `
    -PassThru

$env:AZURE_OPENAI_API_KEY = $null
$env:AZURE_OPENAI_ENDPOINT = $null
$env:AZURE_OPENAI_API_VERSION = $null
$env:AZURE_OPENAI_CHAT_DEPLOYMENT = $null
$env:AZURE_OPENAI_USE_ENTRA = $null
$key = $null

$webProcess = Start-Process -FilePath 'python' `
    -ArgumentList @('-m', 'http.server', '5500', '--directory', (Join-Path $projectRoot 'web'), '--bind', '127.0.0.1') `
    -WorkingDirectory $projectRoot `
    -RedirectStandardOutput $webLog `
    -RedirectStandardError $webErrorLog `
    -PassThru

@{
    backendPid = $backendProcess.Id
    webPid = $webProcess.Id
    startedAt = (Get-Date).ToString('o')
} | ConvertTo-Json | Set-Content -Path $pidFile -Encoding utf8

Write-Host 'DocuMind is starting.' -ForegroundColor Green
Write-Host 'Web:    http://127.0.0.1:5500'
Write-Host 'API:    http://127.0.0.1:8000'
Write-Host 'Health: http://127.0.0.1:8000/api/health'
Write-Host "Logs:   $runtimeRoot"
Write-Host 'Azure OpenAI key was read from Azure CLI and was not written to a file.'
