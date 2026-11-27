param(
  [Parameter(Mandatory = $true)][string]$BackupFile,
  [switch]$ConfirmRestore,
  [switch]$SkipSafetyBackup
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

if (-not $ConfirmRestore) {
  throw "Native restore is destructive. Re-run with -ConfirmRestore."
}
$backup = if ([System.IO.Path]::IsPathRooted($BackupFile)) {
  [System.IO.Path]::GetFullPath($BackupFile)
} else {
  [System.IO.Path]::GetFullPath((Join-Path $NativeRoot $BackupFile))
}
if (-not (Test-Path -LiteralPath $backup)) {
  throw "Backup not found: $backup"
}
$hashFile = "$backup.sha256"
if (Test-Path -LiteralPath $hashFile) {
  $expected = (Get-Content -LiteralPath $hashFile -Raw).Trim().ToLowerInvariant()
  $actual = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($expected -ne $actual) { throw "Backup hash verification failed." }
}

$safetyBackup = if ($SkipSafetyBackup) {
  $null
} else {
  & (Join-Path $PSScriptRoot "b17-native-backup.ps1")
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
$settings = Import-NativeSettings
$env:PGPASSWORD = $settings["POSTGRES_PASSWORD"]
$evidenceDir = Join-Path $NativeRoot "artifacts\acceptance\B17\native\recovery"
New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$evidence = Join-Path $evidenceDir "restore-$stamp.json"
$startedAt = (Get-Date).ToUniversalTime()

foreach ($name in @("caddy", "api")) {
  Stop-NativeProcess -Name $name
}
try {
  & (Join-Path $PostgresBin "dropdb.exe") `
    -h 127.0.0.1 `
    -p $settings["POSTGRES_PORT"] `
    -U mapbp `
    --if-exists `
    mapbp
  if ($LASTEXITCODE -ne 0) { throw "dropdb failed." }
  & (Join-Path $PostgresBin "createdb.exe") `
    -h 127.0.0.1 `
    -p $settings["POSTGRES_PORT"] `
    -U mapbp `
    mapbp
  if ($LASTEXITCODE -ne 0) { throw "createdb failed." }
  & (Join-Path $PostgresBin "pg_restore.exe") `
    -h 127.0.0.1 `
    -p $settings["POSTGRES_PORT"] `
    -U mapbp `
    -d mapbp `
    --no-owner `
    --no-acl `
    $backup
  if ($LASTEXITCODE -ne 0) { throw "pg_restore failed." }

  $python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
  Push-Location (Join-Path $NativeRoot "backend")
  try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade after restore failed." }
  } finally {
    Pop-Location
  }
  Start-NativeApplication | Out-Null
  $ready = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['API_PORT'])/readyz"
  $httpsReady = Wait-NativeHttp -Url "https://127.0.0.1:8443/readyz" -Insecure
  if (-not $ready -or -not $httpsReady) {
    throw "Restored native stack did not become ready."
  }
  $result = [ordered]@{
    status = "passed"
    database_engine = "postgresql"
    database_url = "postgresql://127.0.0.1:$($settings['POSTGRES_PORT'])/mapbp"
    started_at = $startedAt.ToString("o")
    finished_at = (Get-Date).ToUniversalTime().ToString("o")
    backup = $backup
    backup_sha256 = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
    safety_backup = $safetyBackup
    api_ready = $ready
    https_ready = $httpsReady
  }
  $result | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath $evidence -Encoding utf8
  Write-Output $evidence
} catch {
  Start-NativeApplication | Out-Null
  $failure = [ordered]@{
    status = "failed"
    started_at = $startedAt.ToString("o")
    finished_at = (Get-Date).ToUniversalTime().ToString("o")
    backup = $backup
    error = $_.Exception.Message
  }
  $failure | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath $evidence -Encoding utf8
  throw
}
