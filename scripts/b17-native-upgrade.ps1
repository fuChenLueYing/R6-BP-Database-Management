param(
  [switch]$ConfirmUpgrade,
  [switch]$RoundTripLastMigration,
  [switch]$InjectMigrationFailure
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

if (-not $ConfirmUpgrade) {
  throw "Native upgrade is high risk. Re-run with -ConfirmUpgrade."
}
$settings = Import-NativeSettings
$backup = & (Join-Path $PSScriptRoot "b17-native-backup.ps1")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$evidenceDir = Join-Path $NativeRoot "artifacts\acceptance\B17\native\upgrade"
New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$evidence = Join-Path $evidenceDir "upgrade-$stamp.json"
$startedAt = (Get-Date).ToUniversalTime()
$record = [ordered]@{
  status = "in_progress"
  database_engine = "postgresql"
  database_url = "postgresql://127.0.0.1:$($settings['POSTGRES_PORT'])/mapbp"
  started_at = $startedAt.ToString("o")
  backup = $backup
  round_trip_last_migration = [bool]$RoundTripLastMigration
}

function Invoke-UpgradeRollback {
  param([string]$Reason)
  try {
    $rollbackEvidence = & (Join-Path $PSScriptRoot "b17-native-restore.ps1") `
      -BackupFile $backup `
      -ConfirmRestore `
      -SkipSafetyBackup
    return [ordered]@{
      success = $true
      reason = $Reason
      evidence = $rollbackEvidence
    }
  } catch {
    return [ordered]@{
      success = $false
      reason = $Reason
      error = $_.Exception.Message
    }
  }
}

foreach ($name in @("caddy", "api")) {
  Stop-NativeProcess -Name $name
}
$python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $NativeRoot "backend")
try {
  $before = & $python -m alembic current
  $record.before_revision = ($before | Select-Object -Last 1)
  if ($RoundTripLastMigration) {
    & $python -m alembic downgrade -1
    if ($LASTEXITCODE -ne 0) { throw "Alembic downgrade round-trip failed." }
    $record.downgraded_revision = (& $python -m alembic current | Select-Object -Last 1)
  }
  if ($InjectMigrationFailure) {
    throw "Injected migration failure for rollback verification."
  }
  & $python -m alembic upgrade head
  if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade head failed." }
  $record.after_revision = (& $python -m alembic current | Select-Object -Last 1)
} catch {
  $upgradeError = $_.Exception.Message
  $rollback = Invoke-UpgradeRollback -Reason $upgradeError
  $record.status = if ($rollback.success) { "failed_rolled_back" } else { "failed_rollback_error" }
  $record.error = $upgradeError
  $record.rollback = $rollback
  $record.finished_at = (Get-Date).ToUniversalTime().ToString("o")
  $record | ConvertTo-Json -Depth 6 |
    Set-Content -LiteralPath $evidence -Encoding utf8
  throw "Upgrade failed and rollback $(if ($rollback.success) { 'succeeded' } else { 'failed' }): $evidence"
} finally {
  if ((Get-Location).Path -eq (Join-Path $NativeRoot "backend")) {
    Pop-Location
  }
}

Start-NativeApplication | Out-Null
$ready = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['API_PORT'])/readyz"
$httpsReady = Wait-NativeHttp -Url "https://127.0.0.1:8443/readyz" -Insecure
if (-not $ready -or -not $httpsReady) {
  $rollback = Invoke-UpgradeRollback -Reason "Upgrade health gate failed."
  $record.status = if ($rollback.success) { "failed_rolled_back" } else { "failed_rollback_error" }
  $record.rollback = $rollback
  $record.finished_at = (Get-Date).ToUniversalTime().ToString("o")
  $record | ConvertTo-Json -Depth 6 |
    Set-Content -LiteralPath $evidence -Encoding utf8
  throw "Upgrade health gate failed and rollback $(if ($rollback.success) { 'succeeded' } else { 'failed' }): $evidence"
}
$record.status = "passed"
$record.api_ready = $ready
$record.https_ready = $httpsReady
$record.finished_at = (Get-Date).ToUniversalTime().ToString("o")
$record | ConvertTo-Json -Depth 6 |
  Set-Content -LiteralPath $evidence -Encoding utf8
Write-Output $evidence
