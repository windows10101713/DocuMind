param(
  [string]$ResourceGroup = "rg-vpr-test-krc-01",
  [string]$AppName = "lps-scheduler-ai-krc01"
)

$ErrorActionPreference = "Stop"

Write-Host "[deploy] syntax check..."
node --check main.js
node --check db.js
node --check llm-proxy-server.js

Write-Host "[deploy] building zip package..."
$zipPath = "deploy.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

$exclude = @(
  "node_modules", ".git", ".copilot-azure",
  "data.sqlite3", "data.sqlite3-shm", "data.sqlite3-wal",
  ".env", "usage.json", "deploy.zip"
)
$items = Get-ChildItem -Path . -Force | Where-Object { $exclude -notcontains $_.Name }
Compress-Archive -Path $items.FullName -DestinationPath $zipPath -Force

Write-Host "[deploy] deploying to $AppName ($ResourceGroup)..."
az webapp deploy --resource-group $ResourceGroup --name $AppName --src-path $zipPath --type zip

Write-Host "[deploy] health check..."
Start-Sleep -Seconds 5
Invoke-RestMethod -Uri "https://$AppName.azurewebsites.net/health" | ConvertTo-Json

Remove-Item $zipPath -Force
Write-Host "[deploy] done"
