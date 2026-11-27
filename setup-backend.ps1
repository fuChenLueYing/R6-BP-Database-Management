$ErrorActionPreference = "Stop"
$backendDir = Join-Path $PSScriptRoot "backend"
$venvDir = Join-Path $backendDir ".venv"
$venvPython = Join-Path $venvDir "Scripts\python.exe"
$runtimePython = "C:\Users\LLJ\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
  if (Test-Path -LiteralPath $runtimePython) {
    & $runtimePython -m venv $venvDir
  } else {
    & python -m venv $venvDir
  }
}

$env:PIP_CACHE_DIR = Join-Path $PSScriptRoot ".pip-cache"
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -e "$backendDir[dev,postgres]"

Push-Location $backendDir
try {
  $env:MAPBP_ENVIRONMENT = "development"
  $env:MAPBP_SEED_DEMO_DATA = "true"
  & $venvPython -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $venvPython -m app.seed
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $venvPython -m app.ml.cli
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
