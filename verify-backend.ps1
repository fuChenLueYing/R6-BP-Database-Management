$ErrorActionPreference = "Stop"
$backendDir = Join-Path $PSScriptRoot "backend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
  throw "Backend environment is missing. Run .\setup-backend.ps1 first."
}

Push-Location $backendDir
try {
  $env:PYTHONDONTWRITEBYTECODE = "1"
  $env:TMP = Join-Path $backendDir ".pytest-data"
  $env:TEMP = $env:TMP
  New-Item -ItemType Directory -Path $env:TMP -Force | Out-Null
  & $python -m ruff check app tests
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python -m pyright
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python -m pytest
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & (Join-Path $PSScriptRoot "scripts\secret-scan.ps1")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python -m app.export_openapi
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
