$ErrorActionPreference = 'Continue'
$runtimeRoot = Join-Path $env:TEMP 'documind'
$pidFile = Join-Path $runtimeRoot 'processes.json'

if (-not (Test-Path $pidFile)) {
    Write-Host 'No DocuMind process file found.'
    exit 0
}

$processInfo = Get-Content $pidFile -Raw | ConvertFrom-Json
foreach ($processId in @($processInfo.backendPid, $processInfo.webPid)) {
    if ($processId) {
        $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
        if ($process) {
            Stop-Process -Id $processId -Force
            Write-Host "Stopped DocuMind process $processId."
        }
    }
}

Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
Write-Host 'DocuMind stopped.'
