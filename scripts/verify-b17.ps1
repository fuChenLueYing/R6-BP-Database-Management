$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
$evidence = Join-Path $root "artifacts\acceptance\B17"
$tools = Join-Path $root ".tools"
$caddy = Join-Path $tools "caddy-2.8.4\caddy.exe"
$compose = Join-Path $tools "docker-compose.exe"
$envFile = Join-Path $root ".env.docker"
$backend = Join-Path $root "backend"
$database = Join-Path $backend ".e2e-data\mapbp-e2e.db"
$apiPort = 8004
$apiProcess = $null

New-Item -ItemType Directory -Path $evidence -Force | Out-Null

if (-not (Test-Path -LiteralPath $compose)) {
  throw "Portable Docker Compose CLI is missing: $compose"
}
if (-not (Test-Path -LiteralPath $caddy)) {
  throw "Portable Caddy is missing: $caddy"
}
if (-not (Test-Path -LiteralPath $database)) {
  throw "B17 API fixture is missing. Run scripts\test-e2e.ps1 first."
}
if (-not (Test-Path -LiteralPath $envFile)) {
  Copy-Item -LiteralPath (Join-Path $root ".env.docker.example") -Destination $envFile -Force
}

try {
  & $compose -f (Join-Path $root "docker-compose.yml") --env-file $envFile config --quiet
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $compose -f (Join-Path $root "docker-compose.yml") --env-file $envFile config |
    Set-Content -LiteralPath (Join-Path $evidence "compose-rendered.yml") -Encoding utf8
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Remove-Item -LiteralPath $envFile -Force -ErrorAction SilentlyContinue
}

$env:MAPBP_SITE_ADDRESS = "mapbp.example.internal"
& $caddy validate --config (Join-Path $root "deploy\Caddyfile") --adapter caddyfile
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:MAPBP_LOCAL_ROOT = (Join-Path $root "dist").Replace("\", "/")
& $caddy validate --config (Join-Path $root "deploy\Caddyfile.local") --adapter caddyfile
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$nativeRuntimeEnv = Join-Path $root "runtime\runtime.env"
$nativeVerifier = Join-Path $PSScriptRoot "b17-native-verify.ps1"
if ((Test-Path -LiteralPath $nativeRuntimeEnv) -and (Test-Path -LiteralPath $nativeVerifier)) {
  & $nativeVerifier
  exit $LASTEXITCODE
}

$env:MAPBP_ENVIRONMENT = "test"
$env:MAPBP_DATABASE_URL = "sqlite:///$($database.Replace('\', '/'))"
$env:MAPBP_ARTIFACTS_DIR = Join-Path $root "artifacts\e2e\models"
$env:MAPBP_SEED_DEMO_DATA = "false"
$env:MAPBP_AUTO_CREATE_SCHEMA = "false"
$env:MAPBP_LIQUIPEDIA_MODE = "manual_only"
$env:MAPBP_LIQUIPEDIA_API_URL = ""
$env:MAPBP_LIQUIPEDIA_API_KEY = ""
$env:PYTHONPATH = $backend
$apiStdout = Join-Path $evidence "api.stdout.log"
$apiStderr = Join-Path $evidence "api.stderr.log"
$apiProcess = Start-Process `
  -FilePath $python `
  -ArgumentList @(
    "-m", "uvicorn", "app.main:app",
    "--host", "127.0.0.1",
    "--port", "$apiPort"
  ) `
  -WorkingDirectory $backend `
  -RedirectStandardOutput $apiStdout `
  -RedirectStandardError $apiStderr `
  -WindowStyle Hidden `
  -PassThru
try {
  $apiReady = $false
  for ($attempt = 0; $attempt -lt 60; $attempt += 1) {
    try {
      $probe = Invoke-WebRequest "http://127.0.0.1:$apiPort/readyz" -UseBasicParsing -TimeoutSec 3
      if ($probe.StatusCode -eq 200) {
        $apiReady = $true
        break
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  if (-not $apiReady) {
    throw "Isolated B17 API did not become ready."
  }

  $env:MAPBP_B17_BASE_URL = "http://127.0.0.1:$apiPort"
  $env:MAPBP_B17_API_ADDRESS = "127.0.0.1:$apiPort"
  & $python (Join-Path $PSScriptRoot "b17-monitoring-smoke.py") `
    --base-url $env:MAPBP_B17_BASE_URL `
    --output (Join-Path $evidence "monitoring.json")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  & (Join-Path $PSScriptRoot "b17-local-https-smoke.ps1")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  if ($apiProcess -and -not $apiProcess.HasExited) {
    Stop-Process -Id $apiProcess.Id -Force
    $apiProcess.WaitForExit()
  }
}

$dockerAvailable = $null -ne (Get-Command docker -ErrorAction SilentlyContinue)
$secondPersonFile = Join-Path $evidence "second-person-reproduction.json"
$secondPersonComplete = (
  (Test-Path -LiteralPath $secondPersonFile) -and
  (Get-Content -LiteralPath $secondPersonFile -Raw | ConvertFrom-Json).passed -eq $true
)

$summary = [ordered]@{
  task_id = "B17"
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  status = "in_progress"
  docker_available = $dockerAvailable
  compose_config_validated = $true
  caddy_configs_validated = $true
  prometheus_rules_validated_and_triggered = $true
  https_reverse_proxy_smoke_passed = $true
  postgres_live_deployment_verified = $false
  postgres_backup_restore_executed = $false
  second_person_reproduction_completed = $secondPersonComplete
  blockers = @(
    "Docker daemon is not installed on this host.",
    "Live PostgreSQL, Redis, Caddy container, and monitoring stack deployment cannot be executed locally.",
    "The runbook must be reproduced by a second person before B17 can be marked Done."
  )
  evidence = [ordered]@{
    compose_rendered = "compose-rendered.yml"
    monitoring = "monitoring.json"
    tls = "tls/https-smoke.json"
    second_person = "second-person-reproduction.json"
  }
}
$summary | ConvertTo-Json -Depth 6 |
  Set-Content -LiteralPath (Join-Path $evidence "verification.json") -Encoding utf8

Write-Output "B17 static production configuration, alert trigger, and local HTTPS proxy checks passed."
Write-Output "Live Docker/PostgreSQL deployment and second-person reproduction remain pending."
