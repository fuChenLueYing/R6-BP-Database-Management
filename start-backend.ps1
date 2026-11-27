$ErrorActionPreference = "Stop"
$backendDir = Join-Path $PSScriptRoot "backend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
  throw "Backend environment is missing. Run .\setup-backend.ps1 first."
}

Push-Location $backendDir
try {
  $env:MAPBP_ENVIRONMENT = "development"
  $env:MAPBP_SEED_DEMO_DATA = "true"
  & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --reload
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
