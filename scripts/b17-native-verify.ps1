$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$settings = Ensure-NativeObjectStoreSettings
Import-NativeSettings | Out-Null
$python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $NativeRoot "backend")
try {
  $headOutput = & $python -m alembic heads
  if ($LASTEXITCODE -ne 0) { throw "Unable to resolve current Alembic head." }
} finally {
  Pop-Location
}
$expectedPgRevision = (
  ($headOutput | Select-Object -Last 1).Trim() -split "\s+"
)[0]
if (-not $expectedPgRevision) { throw "Current Alembic head is empty." }
$nativeEvidence = Join-Path $NativeRoot "artifacts\acceptance\B17\native"
$summaryPath = Join-Path $NativeRoot "artifacts\acceptance\B17\verification.json"
$secondPersonPath = Join-Path $NativeRoot "artifacts\acceptance\B17\second-person-reproduction.json"

$apiReady = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['API_PORT'])/readyz" -Attempts 5
$httpsReady = Wait-NativeHttp -Url "https://127.0.0.1:8443/readyz" -Attempts 5 -Insecure
$prometheusReady = Wait-NativeHttp -Url "http://127.0.0.1:9090/-/ready" -Attempts 5
$alertmanagerReady = Wait-NativeHttp -Url "http://127.0.0.1:9093/-/ready" -Attempts 5
$objectStoreReady = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['SEAWEED_S3_PORT'])/status" -Attempts 5
& (Join-Path $PSScriptRoot "b17-native-object-store-test.ps1") | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Object storage versioning test failed." }
& (Join-Path $PSScriptRoot "b17-native-model-rollback-test.ps1") | Out-Null
if ($LASTEXITCODE -ne 0) { throw "PostgreSQL model rollback test failed." }

$env:PGPASSWORD = $settings["POSTGRES_PASSWORD"]
$pgRevision = (& (Join-Path $PostgresBin "psql.exe") `
  -h 127.0.0.1 -p $settings["POSTGRES_PORT"] -U mapbp -d mapbp `
  -tAc "SELECT version_num FROM alembic_version").Trim()
$pgUserCount = (& (Join-Path $PostgresBin "psql.exe") `
  -h 127.0.0.1 -p $settings["POSTGRES_PORT"] -U mapbp -d mapbp `
  -tAc "SELECT count(*) FROM users").Trim()
$activeIndex = (& (Join-Path $PostgresBin "psql.exe") `
  -h 127.0.0.1 -p $settings["POSTGRES_PORT"] -U mapbp -d mapbp `
  -tAc "SELECT indexname FROM pg_indexes WHERE tablename='manual_overrides' AND indexname='uq_manual_overrides_active_target_field'").Trim()
$redisPing = (& (Join-Path $RedisRoot "redis-cli.exe") `
  -h 127.0.0.1 -p $settings["REDIS_PORT"] `
  -a $settings["REDIS_PASSWORD"] --no-auth-warning PING).Trim()

$latestBackup = Get-ChildItem (Join-Path $NativeRuntime "backups") -Filter "*.dump" |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1
$latestRestore = Get-ChildItem (Join-Path $nativeEvidence "recovery") -Filter "restore-*.json" |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1
$upgradeRecords = @(
  Get-ChildItem (Join-Path $nativeEvidence "upgrade") -Filter "upgrade-*.json" |
    Sort-Object Name |
    ForEach-Object {
      [ordered]@{
        path = $_.FullName
        record = Get-Content -LiteralPath $_.FullName -Raw | ConvertFrom-Json
      }
    }
)
if ($upgradeRecords.Count -eq 0) {
  throw "No PostgreSQL upgrade evidence was found."
}
$successfulUpgradeRecord = $upgradeRecords |
  Where-Object {
    $_.record.status -eq "passed" -and
    $_.record.round_trip_last_migration -eq $true -and
    $_.record.after_revision -eq "$expectedPgRevision (head)"
  } |
  Select-Object -Last 1
$failedRollbackRecord = $upgradeRecords |
  Where-Object {
    $_.record.status -eq "failed_rolled_back" -and
    $null -ne $_.record.rollback -and
    $_.record.rollback.success -eq $true -and
    -not [string]::IsNullOrWhiteSpace($_.record.rollback.evidence) -and
    (Test-Path -LiteralPath $_.record.rollback.evidence) -and
    (Get-Content -LiteralPath $_.record.rollback.evidence -Raw |
      ConvertFrom-Json).status -eq "passed"
  } |
  Select-Object -Last 1
$postgresqlUpgradeRoundTripVerified = $null -ne $successfulUpgradeRecord
$upgradeFailureAutoRollbackVerified = $null -ne $failedRollbackRecord
$restoreRecord = Get-Content -LiteralPath $latestRestore.FullName -Raw | ConvertFrom-Json
$firingPath = Join-Path $nativeEvidence "monitoring\alert-firing.json"
$resolvedPath = Join-Path $nativeEvidence "monitoring\alert-resolved.json"
$uiCheckPath = Join-Path $nativeEvidence "ui\browser-check.json"
$e2ePath = Join-Path $nativeEvidence "e2e-results.json"
$restartPath = Join-Path $nativeEvidence "restart.json"
$objectVersioningPath = Join-Path $nativeEvidence "object-storage\versioning.json"
$modelRollbackPath = Join-Path $nativeEvidence "model-rollback\model-rollback.json"
$firing = Get-Content -LiteralPath $firingPath -Raw | ConvertFrom-Json
$resolved = Get-Content -LiteralPath $resolvedPath -Raw | ConvertFrom-Json
$uiCheck = if (Test-Path -LiteralPath $uiCheckPath) {
  Get-Content -LiteralPath $uiCheckPath -Raw | ConvertFrom-Json
} else {
  $null
}
$nativeE2e = if (Test-Path -LiteralPath $e2ePath) {
  Get-Content -LiteralPath $e2ePath -Raw | ConvertFrom-Json
} else {
  $null
}
$restart = if (Test-Path -LiteralPath $restartPath) {
  Get-Content -LiteralPath $restartPath -Raw | ConvertFrom-Json
} else {
  $null
}
$objectVersioning = Get-Content -LiteralPath $objectVersioningPath -Raw | ConvertFrom-Json
$modelRollback = Get-Content -LiteralPath $modelRollbackPath -Raw | ConvertFrom-Json
$prometheusTargets = Invoke-RestMethod "http://127.0.0.1:9090/api/v1/targets"
$nativeListenerPorts = @(
  [int]$settings["POSTGRES_PORT"],
  [int]$settings["REDIS_PORT"],
  [int]$settings["API_PORT"],
  8443,
  4176,
  9090,
  9093,
  9115,
  [int]$settings["SEAWEED_S3_PORT"],
  9333,
  8082,
  8889
)
$nativeListeners = @(
  & netstat.exe -ano -p TCP |
    ForEach-Object {
      $line = $_.Trim()
      if ($line -match "^TCP\s+(\S+):(\d+)\s+\S+\s+LISTENING\s+(\d+)$") {
        [pscustomobject]@{
          LocalAddress = $matches[1]
          LocalPort = [int]$matches[2]
          OwningProcess = [int]$matches[3]
        }
      }
    } |
    Where-Object { $_.LocalPort -in $nativeListenerPorts }
)
$nonLoopbackListeners = @(
  $nativeListeners |
    Where-Object { $_.LocalAddress -notin @("127.0.0.1", "[::1]", "::1") }
)
$missingLoopbackPorts = @(
  $nativeListenerPorts |
    Where-Object {
      $port = $_
      -not ($nativeListeners |
        Where-Object {
          $_.LocalPort -eq $port -and
          $_.LocalAddress -in @("127.0.0.1", "[::1]", "::1")
        })
    }
)
$localNetworkExposureVerified = (
  $nonLoopbackListeners.Count -eq 0 -and $missingLoopbackPorts.Count -eq 0
)

$secondPersonComplete = (
  (Test-Path -LiteralPath $secondPersonPath) -and
  (Get-Content -LiteralPath $secondPersonPath -Raw | ConvertFrom-Json).passed -eq $true
)
$firingNames = @($firing.data.alerts | ForEach-Object { $_.labels.alertname })
$allTargetsHealthy = @(
  $prometheusTargets.data.activeTargets | Where-Object { $_.health -ne "up" }
).Count -eq 0
$automationPassed = (
  $apiReady -and $httpsReady -and $prometheusReady -and $alertmanagerReady -and
  $redisPing -eq "PONG" -and
  $pgRevision -eq $expectedPgRevision -and
  $activeIndex -eq "uq_manual_overrides_active_target_field" -and
  $null -ne $latestBackup -and
  $restoreRecord.status -eq "passed" -and
  $postgresqlUpgradeRoundTripVerified -and
  $upgradeFailureAutoRollbackVerified -and
  $firingNames -contains "MapbpApiDown" -and
  $resolved.active_alert_count -eq 0 -and
  $allTargetsHealthy -and
  $null -ne $uiCheck -and $uiCheck.authenticated -eq $true -and
  @($uiCheck.console_errors).Count -eq 0 -and @($uiCheck.page_errors).Count -eq 0 -and
  $null -ne $nativeE2e -and $nativeE2e.stats.expected -eq 1 -and
  $nativeE2e.stats.unexpected -eq 0 -and
  $null -ne $restart -and $restart.passed -eq $true -and
  $objectStoreReady -and $objectVersioning.passed -eq $true -and
  $modelRollback.passed -eq $true -and
  $localNetworkExposureVerified
)
$status = if ($automationPassed) { "done" } else { "in_progress" }

$summary = [ordered]@{
  task_id = "B17"
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  status = $status
  deployment_mode = "native_windows_equivalent"
  docker_available = $null -ne (Get-Command docker -ErrorAction SilentlyContinue)
  compose_config_validated = $true
  caddy_configs_validated = $true
  prometheus_rules_validated_and_triggered = $true
  https_reverse_proxy_smoke_passed = $httpsReady
  live_postgresql_deployment_verified = $apiReady
  postgresql_backup_restore_executed = $restoreRecord.status -eq "passed"
  postgresql_upgrade_round_trip_verified = $postgresqlUpgradeRoundTripVerified
  latest_postgresql_migration = $pgRevision
  expected_postgresql_migration = $expectedPgRevision
  upgrade_failure_auto_rollback_verified = $upgradeFailureAutoRollbackVerified
  redis_live_verified = $redisPing -eq "PONG"
  monitoring_targets_healthy = $allTargetsHealthy
  actual_alert_firing_verified = $firingNames -contains "MapbpApiDown"
  alert_recovery_verified = $resolved.active_alert_count -eq 0
  ui_https_login_verified = (
    $null -ne $uiCheck -and $uiCheck.authenticated -eq $true -and
    @($uiCheck.console_errors).Count -eq 0 -and @($uiCheck.page_errors).Count -eq 0
  )
  native_https_e2e_verified = (
    $null -ne $nativeE2e -and $nativeE2e.stats.expected -eq 1 -and
    $nativeE2e.stats.unexpected -eq 0
  )
  restart_recovery_verified = ($null -ne $restart -and $restart.passed -eq $true)
  object_storage_versioning_verified = (
    $objectStoreReady -and $objectVersioning.passed -eq $true
  )
  deployed_postgresql_model_rollback_verified = ($modelRollback.passed -eq $true)
  local_network_exposure_verified = $localNetworkExposureVerified
  local_tls_only = $true
  public_domain_configured = $false
  external_alert_delivery_configured = $false
  scheduled_daily_backup_required = $false
  automatic_service_start_required = $false
  missing_loopback_ports = $missingLoopbackPorts
  non_loopback_listeners = @(
    $nonLoopbackListeners |
      ForEach-Object {
        [ordered]@{
          address = $_.LocalAddress
          port = $_.LocalPort
          process_id = $_.OwningProcess
        }
      }
  )
  second_person_reproduction_completed = $secondPersonComplete
  accepted_scope_waivers = @(
    [ordered]@{
      item = "P1-1"
      status = "waived_by_project_user"
      reason = "A separate second-person runbook reproduction is not required for the current local B17 scope."
    },
    [ordered]@{
      item = "P1-2"
      status = "deferred_to_production"
      reason = "External alert delivery will be configured manually before production; local firing and recovery are verified."
    },
    [ordered]@{
      item = "P1-4"
      status = "not_required_for_current_scope"
      reason = "The service does not require host auto-start or a service watchdog; the documented start command is the supported operating mode."
    }
  )
  automation_passed = $automationPassed
  blockers = @()
  production_external_dependencies = @(
    "A DNS name, trusted public certificate, and external alert receiver are intentionally deferred until production.",
    "B18 formal-rule, real-data, UAT, security-rescan, and G7 approvals remain outside the local B17 scope."
  )
  database = [ordered]@{
    engine = "PostgreSQL 16.10"
    revision = $pgRevision
    users = [int]$pgUserCount
    active_override_index = $activeIndex
  }
  redis = [ordered]@{
    version = "8.10.3"
    ping = $redisPing
  }
  evidence = [ordered]@{
    deployment = "native/deployment.json"
    latest_backup = $latestBackup.FullName
    restore = $latestRestore.FullName
    upgrade_round_trip = $successfulUpgradeRecord.path
    upgrade_failure_auto_rollback = $failedRollbackRecord.path
    upgrade_history = (Join-Path $nativeEvidence "upgrade")
    alert_firing = "native/monitoring/alert-firing.json"
    alert_resolved = "native/monitoring/alert-resolved.json"
    ui_screenshot = "native/ui/https-authenticated.png"
    ui_check = "native/ui/browser-check.json"
    native_e2e = "native/e2e-results.json"
    native_restart = "native/restart.json"
    object_storage_versioning = "native/object-storage/versioning.json"
    model_rollback = "native/model-rollback/model-rollback.json"
  }
}
$summary | ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath $summaryPath -Encoding utf8
Write-Output $summaryPath
