param([switch]$SkipSyntheticSeed)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

foreach ($required in @(
  (Join-Path $PostgresBin "initdb.exe"),
  (Join-Path $RedisRoot "redis-server.exe"),
  $CaddyExe,
  (Join-Path $PrometheusRoot "prometheus.exe"),
  (Join-Path $AlertmanagerRoot "alertmanager.exe"),
  (Join-Path $BlackboxRoot "blackbox_exporter.exe"),
  (Join-Path $NativeRoot "dist\index.html")
)) {
  if (-not (Test-Path -LiteralPath $required)) {
    throw "Required native deployment artifact is missing: $required"
  }
}

$runtimeDirs = @(
  $NativeRuntime,
  $NativePidDir,
  $NativeLogDir,
  $NativeTemp,
  (Join-Path $NativeRuntime "secrets"),
  (Join-Path $NativeRuntime "postgres"),
  (Join-Path $NativeRuntime "redis\data"),
  (Join-Path $NativeRuntime "caddy\data"),
  (Join-Path $NativeRuntime "prometheus"),
  (Join-Path $NativeRuntime "alertmanager"),
  (Join-Path $NativeRuntime "backups"),
  (Join-Path $NativeRuntime "artifacts")
)
foreach ($directory in $runtimeDirs) {
  New-Item -ItemType Directory -Path $directory -Force | Out-Null
}

if (-not (Test-Path -LiteralPath $NativeEnvFile)) {
  $postgresPassword = New-NativeSecret
  $jwtSecret = New-NativeSecret
  $redisPassword = New-NativeSecret
  $databaseUrl = "postgresql+psycopg://mapbp:$postgresPassword@127.0.0.1:5433/mapbp"
  $settings = [ordered]@{
    MAPBP_ENVIRONMENT = "production"
    MAPBP_DATABASE_URL = $databaseUrl
    MAPBP_JWT_SECRET = $jwtSecret
    MAPBP_CORS_ORIGINS = "https://127.0.0.1:8443"
    MAPBP_SEED_DEMO_DATA = "false"
    MAPBP_AUTO_CREATE_SCHEMA = "false"
    MAPBP_LIQUIPEDIA_MODE = "manual_only"
    MAPBP_LIQUIPEDIA_API_URL = ""
    MAPBP_LIQUIPEDIA_API_KEY = ""
    MAPBP_ARTIFACTS_DIR = (Join-Path $NativeRuntime "artifacts").Replace("\", "/")
    PYTHONPATH = (Join-Path $NativeRoot "backend")
    PYTHONDONTWRITEBYTECODE = "1"
    API_PORT = "8005"
    POSTGRES_PORT = "5433"
    REDIS_PORT = "6380"
    POSTGRES_PASSWORD = $postgresPassword
    REDIS_PASSWORD = $redisPassword
  }
  $lines = foreach ($key in $settings.Keys) { "$key=$($settings[$key])" }
  $lines | Set-Content -LiteralPath $NativeEnvFile -Encoding utf8
  $postgresPassword | Set-Content `
    -LiteralPath (Join-Path $NativeRuntime "secrets\postgres-password.txt") `
    -Encoding ascii
  $redisPassword | Set-Content `
    -LiteralPath (Join-Path $NativeRuntime "secrets\redis-password.txt") `
    -Encoding ascii
}

$settings = Ensure-NativeObjectStoreSettings
$env:TMP = $NativeTemp
$env:TEMP = $NativeTemp
$postgresPasswordFile = Join-Path $NativeRuntime "secrets\postgres-password.txt"

if (-not (Test-Path -LiteralPath (Join-Path $PostgresData "PG_VERSION"))) {
  & (Join-Path $PostgresBin "initdb.exe") `
    -D $PostgresData `
    -U mapbp `
    --pwfile=$postgresPasswordFile `
    --encoding=UTF8 `
    --locale=C `
    --auth-local=trust `
    --auth-host=scram-sha-256
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& (Join-Path $PostgresBin "pg_ctl.exe") -D $PostgresData status *> $null
if ($LASTEXITCODE -ne 0) {
  & (Join-Path $PostgresBin "pg_ctl.exe") `
    -D $PostgresData `
    -l (Join-Path $NativeLogDir "postgres.log") `
    -o "-p $($settings['POSTGRES_PORT']) -h 127.0.0.1" `
    -w start
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$env:PGHOST = "127.0.0.1"
$env:PGPORT = $settings["POSTGRES_PORT"]
$env:PGUSER = "mapbp"
$env:PGPASSWORD = $settings["POSTGRES_PASSWORD"]
$databaseExists = & (Join-Path $PostgresBin "psql.exe") `
  -d postgres `
  -tAc "SELECT 1 FROM pg_database WHERE datname='mapbp'"
if (($databaseExists | Out-String).Trim() -ne "1") {
  & (Join-Path $PostgresBin "createdb.exe") mapbp
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $NativeRoot "backend")
try {
  & $python -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  if (-not $SkipSyntheticSeed) {
    & $python -m app.seed
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python -m app.ml.cli
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python (Join-Path $NativeRoot "scripts\prepare-uat-users.py")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  }
} finally {
  Pop-Location
}

$redisConfig = Join-Path $NativeRuntime "redis\redis.conf"
@(
  "bind 127.0.0.1",
  "port $($settings['REDIS_PORT'])",
  "protected-mode yes",
  "requirepass $($settings['REDIS_PASSWORD'])",
  "dir $((Join-Path $NativeRuntime 'redis\data').Replace('\', '/'))",
  "appendonly yes",
  "appendfilename appendonly.aof",
  "daemonize no"
) | Set-Content -LiteralPath $redisConfig -Encoding ascii
Start-NativeProcess `
  -Name "redis" `
  -FilePath (Join-Path $RedisRoot "redis-server.exe") `
  -ArgumentList @("redis.conf") `
  -WorkingDirectory (Join-Path $NativeRuntime "redis") | Out-Null

Start-NativeObjectStore -Settings $settings
Start-NativeMonitoring
Start-NativeApplication | Out-Null

$ready = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['API_PORT'])/readyz"
$httpsReady = Wait-NativeHttp -Url "https://127.0.0.1:8443/readyz" -Insecure
$prometheusReady = Wait-NativeHttp -Url "http://127.0.0.1:9090/-/ready"
if (-not $ready -or -not $httpsReady -or -not $prometheusReady) {
  throw "Native deployment did not become ready."
}

& (Join-Path $RedisRoot "redis-cli.exe") `
  -h 127.0.0.1 `
  -p $settings["REDIS_PORT"] `
  -a $settings["REDIS_PASSWORD"] `
  --no-auth-warning `
  PING | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Redis ping failed." }

$manifestDir = Join-Path $NativeRoot "artifacts\acceptance\B17\native"
New-Item -ItemType Directory -Path $manifestDir -Force | Out-Null
$manifest = [ordered]@{
  deployed_at = (Get-Date).ToUniversalTime().ToString("o")
  runtime_root = $NativeRuntime
  mode = "native_windows_equivalent"
  synthetic_fixture = (-not $SkipSyntheticSeed)
  services = [ordered]@{
    postgresql = "16.10"
    redis = "8.10.3"
    api = "http://127.0.0.1:$($settings['API_PORT'])"
    https = "https://127.0.0.1:8443"
    prometheus = "http://127.0.0.1:9090"
    alertmanager = "http://127.0.0.1:9093"
    blackbox = "http://127.0.0.1:9115"
    s3 = "http://127.0.0.1:$($settings['SEAWEED_S3_PORT'])"
  }
  health = [ordered]@{
    api_ready = $ready
    https_ready = $httpsReady
    prometheus_ready = $prometheusReady
    redis_ready = $true
    object_storage_versioning = $true
  }
  binaries = [ordered]@{
    postgres = (& (Join-Path $PostgresBin "postgres.exe") --version)
    redis = (& (Join-Path $RedisRoot "redis-server.exe") --version | Select-Object -First 1)
    caddy = (& $CaddyExe version | Select-Object -First 1)
    prometheus = (& (Join-Path $PrometheusRoot "prometheus.exe") --version | Select-Object -First 1)
    alertmanager = (& (Join-Path $AlertmanagerRoot "alertmanager.exe") --version | Select-Object -First 1)
    blackbox = (& (Join-Path $BlackboxRoot "blackbox_exporter.exe") --version | Select-Object -First 1)
  }
}
$manifest | ConvertTo-Json -Depth 6 |
  Set-Content -LiteralPath (Join-Path $manifestDir "deployment.json") -Encoding utf8

Write-Output (Join-Path $manifestDir "deployment.json")
