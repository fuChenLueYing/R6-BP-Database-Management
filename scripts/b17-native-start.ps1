$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$settings = Ensure-NativeObjectStoreSettings
$env:TMP = $NativeTemp
$env:TEMP = $NativeTemp

& (Join-Path $PostgresBin "pg_ctl.exe") -D $PostgresData status *> $null
if ($LASTEXITCODE -ne 0) {
  & (Join-Path $PostgresBin "pg_ctl.exe") `
    -D $PostgresData `
    -l (Join-Path $NativeLogDir "postgres.log") `
    -o "-p $($settings['POSTGRES_PORT']) -h 127.0.0.1" `
    -w start
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Import-NativeSettings | Out-Null
$python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $NativeRoot "backend")
try {
  & $python -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) {
    throw "Native database migration failed."
  }
} finally {
  Pop-Location
}

Start-NativeProcess `
  -Name "redis" `
  -FilePath (Join-Path $RedisRoot "redis-server.exe") `
  -ArgumentList @("redis.conf") `
  -WorkingDirectory (Join-Path $NativeRuntime "redis") | Out-Null
Start-NativeObjectStore -Settings $settings
Start-NativeMonitoring
Start-NativeApplication | Out-Null

if (-not (Wait-NativeHttp -Url "http://127.0.0.1:$($settings['API_PORT'])/readyz")) {
  throw "Native API did not become ready."
}
if (-not (Wait-NativeHttp -Url "https://127.0.0.1:8443/readyz" -Insecure)) {
  throw "Native HTTPS proxy did not become ready."
}
if (-not (Wait-NativeHttp -Url "http://127.0.0.1:4176/readyz")) {
  throw "Native local GUI proxy did not become ready."
}
Write-Output "Native B17 stack started."
