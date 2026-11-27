$ErrorActionPreference = "Stop"
$backendScript = Join-Path $PSScriptRoot "start-backend.ps1"
$frontendScript = Join-Path $PSScriptRoot "start.ps1"

if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"))) {
  throw "Backend environment is missing. Run .\setup-backend.ps1 first."
}

$backend = Start-Process `
  -FilePath "powershell" `
  -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$backendScript`"") `
  -WorkingDirectory $PSScriptRoot `
  -WindowStyle Hidden `
  -PassThru

Write-Host "Backend started in background (PID $($backend.Id)): http://127.0.0.1:8002/docs"
Write-Host "Starting frontend on http://127.0.0.1:4175 ..."
& $frontendScript
