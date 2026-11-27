$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

$backendRoot = [System.IO.Path]::GetFullPath((Join-Path $root "backend"))
$e2eData = [System.IO.Path]::GetFullPath((Join-Path $backendRoot ".e2e-data"))
if (-not $e2eData.StartsWith($backendRoot + [System.IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to clear E2E data outside the backend directory: $e2eData"
}
if (Test-Path -LiteralPath $e2eData) {
  Remove-Item -LiteralPath $e2eData -Recurse -Force
}

$e2eArtifactRoot = [System.IO.Path]::GetFullPath((Join-Path $root "artifacts\e2e"))
$e2eModels = [System.IO.Path]::GetFullPath((Join-Path $e2eArtifactRoot "models"))
if (-not $e2eModels.StartsWith($e2eArtifactRoot + [System.IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to clear E2E model artifacts outside artifacts/e2e: $e2eModels"
}
if (Test-Path -LiteralPath $e2eModels) {
  Remove-Item -LiteralPath $e2eModels -Recurse -Force
}

$b15Root = [System.IO.Path]::GetFullPath((Join-Path $root "artifacts\acceptance\B15"))
$printEvidence = [System.IO.Path]::GetFullPath((Join-Path $b15Root "print"))
if (-not $printEvidence.StartsWith($b15Root + [System.IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to clear print evidence outside B15: $printEvidence"
}
if (Test-Path -LiteralPath $printEvidence) {
  Remove-Item -LiteralPath $printEvidence -Recurse -Force
}
New-Item -ItemType Directory -Path $printEvidence -Force | Out-Null
foreach ($name in @(
  "llj-automated-observation.json",
  "llj-signed-bp.png",
  "nado-automated-observation.json",
  "nado-signed-bp.png"
)) {
  $path = Join-Path (Join-Path $b15Root "uat") $name
  if (Test-Path -LiteralPath $path) {
    Remove-Item -LiteralPath $path -Force
  }
}

$e2eDatabase = Join-Path $e2eData "mapbp-e2e.db"
New-Item -ItemType Directory -Path $e2eData -Force | Out-Null
New-Item -ItemType Directory -Path $e2eModels -Force | Out-Null
$python = Join-Path $backendRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
  throw "Backend environment is missing. Run .\setup-backend.ps1 first."
}

$env:MAPBP_ENVIRONMENT = "test"
$env:MAPBP_DATABASE_URL = "sqlite:///$($e2eDatabase.Replace('\', '/'))"
$env:MAPBP_ARTIFACTS_DIR = $e2eModels
$env:MAPBP_SEED_DEMO_DATA = "true"
$env:MAPBP_AUTO_CREATE_SCHEMA = "true"
$env:MAPBP_LIQUIPEDIA_MODE = "manual_only"
$env:MAPBP_LIQUIPEDIA_API_URL = ""
$env:MAPBP_LIQUIPEDIA_API_KEY = ""
$env:PYTHONPATH = $backendRoot
Push-Location $backendRoot
try {
  & $python -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python -m app.seed
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python (Join-Path $root "scripts\prepare-uat-users.py")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python -m app.ml.cli
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $root ".playwright-browsers"
& (Join-Path $root "node_modules\.bin\playwright.cmd") test
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $root "node_modules\.bin\playwright.cmd") test -c playwright.cross-browser.config.ts
exit $LASTEXITCODE
