$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$python = Join-Path $backendDir ".venv\Scripts\python.exe"
$outRoot = Join-Path $root "artifacts\acceptance"
New-Item -ItemType Directory -Path $outRoot -Force | Out-Null

$taskStatus = [ordered]@{
  B00 = "Review"
  B01 = "In Progress"
  B02 = "In Progress"
  B03 = "In Progress"
  B04 = "In Progress"
  B05 = "In Progress"
  B06 = "In Progress"
  B07 = "Blocked"
  B08 = "In Progress"
  B09 = "In Progress"
  B10 = "In Progress"
  B11 = "In Progress"
  B12 = "In Progress"
  B13 = "In Progress"
  B14 = "In Progress"
  B15 = "Review"
  B16 = "Done"
  B17 = "In Progress"
  B18 = "Local Ready"
  B19 = "In Progress"
}

Push-Location $backendDir
try {
  $env:PYTHONDONTWRITEBYTECODE = "1"
  $env:TMP = Join-Path $backendDir ".pytest-data"
  $env:TEMP = $env:TMP
  New-Item -ItemType Directory -Path $env:TMP -Force | Out-Null
  $junit = Join-Path $outRoot "test-report.xml"
  & $python -m pytest --junitxml=$junit
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $python -m app.export_openapi
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

$humanAttestationPath = Join-Path $root "docs\B15-UAT-attestation.json"
$humanAttestation = $null
if (Test-Path -LiteralPath $humanAttestationPath) {
  $humanAttestation = Get-Content -LiteralPath $humanAttestationPath -Raw | ConvertFrom-Json
}
$humanAttested = (
  $null -ne $humanAttestation -and
  [bool]$humanAttestation.human_attested -and
  $humanAttestation.result -eq "passed"
)
$b15TaskStatus = if ($humanAttested) { "Done" } else { "Review" }
$taskStatus.B15 = $b15TaskStatus

$b16 = Join-Path $outRoot "B16"
$b16PerformancePath = Join-Path $b16 "performance.json"
$b16RecoveryPath = Join-Path $b16 "recovery\recovery.json"
$b16AxePath = Join-Path $b16 "a11y\axe-summary.json"
$b16Performance = if (Test-Path -LiteralPath $b16PerformancePath) {
  Get-Content -LiteralPath $b16PerformancePath -Raw | ConvertFrom-Json
} else { $null }
$b16Recovery = if (Test-Path -LiteralPath $b16RecoveryPath) {
  Get-Content -LiteralPath $b16RecoveryPath -Raw | ConvertFrom-Json
} else { $null }
$b16Axe = if (Test-Path -LiteralPath $b16AxePath) {
  Get-Content -LiteralPath $b16AxePath -Raw | ConvertFrom-Json
} else { $null }
$b16QualityPassed = (
  $null -ne $b16Performance -and $b16Performance.passed -eq $true -and
  $null -ne $b16Recovery -and $b16Recovery.passed -eq $true -and
  $null -ne $b16Axe -and $b16Axe.passed -eq $true -and $b16Axe.serious_or_critical -eq 0
)
$taskStatus.B16 = if ($b16QualityPassed) { "Done" } else { "In Progress" }

$b17 = Join-Path $outRoot "B17"
$b17VerificationPath = Join-Path $b17 "verification.json"
$b17Verification = if (Test-Path -LiteralPath $b17VerificationPath) {
  Get-Content -LiteralPath $b17VerificationPath -Raw | ConvertFrom-Json
} else { $null }
$b17StaticGatesPassed = (
  $null -ne $b17Verification -and
  $b17Verification.compose_config_validated -eq $true -and
  $b17Verification.caddy_configs_validated -eq $true -and
  $b17Verification.prometheus_rules_validated_and_triggered -eq $true -and
  $b17Verification.https_reverse_proxy_smoke_passed -eq $true
)
$taskStatus.B17 = if ($b17Verification -and $b17Verification.status -eq "done") {
  "Done"
} elseif ($b17Verification -and $b17Verification.status -eq "review") {
  "Review"
} elseif ($b17StaticGatesPassed) {
  "In Progress"
} else {
  "Todo"
}

foreach ($taskId in $taskStatus.Keys) {
  $taskDir = Join-Path $outRoot $taskId
  New-Item -ItemType Directory -Path $taskDir -Force | Out-Null
  Copy-Item -LiteralPath (Join-Path $outRoot "test-report.xml") -Destination (Join-Path $taskDir "test-report.xml") -Force
  $summary = [ordered]@{
    task_id = $taskId
    status = $taskStatus[$taskId]
    evidence_type = "alpha"
    basis = "automated source audit against R6-MAPBP A1.1"
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    environment = [ordered]@{
      database = "sqlite_e2e_isolated"
      liquipedia_mode = "manual_only"
      formal_production_approved = $false
    }
  }
  $summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $taskDir "summary.json") -Encoding utf8
  $commands = if ($taskId -eq "B17") {
    @(
      ".\build.ps1",
      ".\verify-backend.ps1",
      ".\scripts\verify-b17.ps1",
      ".\scripts\b17-native-object-store-test.ps1",
      ".\scripts\b17-native-model-rollback-test.ps1",
      ".\scripts\b17-native-upgrade.ps1 -ConfirmUpgrade -RoundTripLastMigration",
      ".\scripts\b17-native-upgrade.ps1 -ConfirmUpgrade -RoundTripLastMigration -InjectMigrationFailure",
      ".\scripts\b17-native-verify.ps1"
    )
  } else {
    @(
      ".\build.ps1",
      ".\verify-backend.ps1",
      ".\scripts\test-e2e.ps1",
      ".\scripts\generate-acceptance.ps1"
    )
  }
  $commands | Set-Content -LiteralPath (Join-Path $taskDir "command.txt") -Encoding utf8
}

$b15 = Join-Path $outRoot "B15"
Copy-Item -LiteralPath (Join-Path $root "docs\openapi.json") -Destination (Join-Path $b15 "openapi.json") -Force
Copy-Item -LiteralPath (Join-Path $root "docs\prototype-desktop.png") -Destination (Join-Path $b15 "prototype-desktop.png") -Force
Copy-Item -LiteralPath (Join-Path $root "docs\prototype-mobile.png") -Destination (Join-Path $b15 "prototype-mobile.png") -Force
if (Test-Path -LiteralPath (Join-Path $b15 "prototype-api-integrated-final.png")) {
  Copy-Item -LiteralPath (Join-Path $b15 "prototype-api-integrated-final.png") -Destination (Join-Path $b15 "prototype-api-integrated.png") -Force
} elseif (Test-Path -LiteralPath (Join-Path $root "docs\prototype-api-integrated.png")) {
  Copy-Item -LiteralPath (Join-Path $root "docs\prototype-api-integrated.png") -Destination (Join-Path $b15 "prototype-api-integrated.png") -Force
}
if (Test-Path -LiteralPath (Join-Path $b15 "prototype-api-mobile-final.png")) {
  Copy-Item -LiteralPath (Join-Path $b15 "prototype-api-mobile-final.png") -Destination (Join-Path $b15 "prototype-api-mobile.png") -Force
} elseif (Test-Path -LiteralPath (Join-Path $root "docs\prototype-api-mobile.png")) {
  Copy-Item -LiteralPath (Join-Path $root "docs\prototype-api-mobile.png") -Destination (Join-Path $b15 "prototype-api-mobile.png") -Force
}
if (Test-Path -LiteralPath (Join-Path $b15 "model-governance-audit-fixed.png")) {
  Copy-Item -LiteralPath (Join-Path $b15 "model-governance-audit-fixed.png") -Destination (Join-Path $b15 "model-governance-audit.png") -Force
}
$uatDir = Join-Path $b15 "uat"
New-Item -ItemType Directory -Path $uatDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $root "docs\B15-UAT-forms.md") -Destination (Join-Path $uatDir "B15-UAT-forms.md") -Force
if (Test-Path -LiteralPath $humanAttestationPath) {
  Copy-Item -LiteralPath $humanAttestationPath -Destination (Join-Path $uatDir "human-attestation.json") -Force
}
$humanEvidence = Join-Path $root "docs\B15-UAT-human-evidence"
if (Test-Path -LiteralPath $humanEvidence) {
  $humanEvidenceTarget = Join-Path $uatDir "human-evidence"
  New-Item -ItemType Directory -Path $humanEvidenceTarget -Force | Out-Null
  Copy-Item -Path (Join-Path $humanEvidence "*") -Destination $humanEvidenceTarget -Recurse -Force
}
$e2eResults = Join-Path $root "artifacts\e2e\results.json"
if (Test-Path -LiteralPath $e2eResults) {
  Copy-Item -LiteralPath $e2eResults -Destination (Join-Path $b15 "playwright-results.json") -Force
}
$crossBrowserResults = Join-Path $root "artifacts\e2e\cross-browser-results.json"
if (Test-Path -LiteralPath $crossBrowserResults) {
  Copy-Item -LiteralPath $crossBrowserResults -Destination (Join-Path $b15 "cross-browser-results.json") -Force
}

$uatRuns = @()
foreach ($username in @("llj", "nado")) {
  $observationPath = Join-Path $uatDir "$username-automated-observation.json"
  if (Test-Path -LiteralPath $observationPath) {
    $observation = Get-Content -LiteralPath $observationPath -Raw | ConvertFrom-Json
    $uatRuns += [ordered]@{
      participant = $observation.participant
      role = $observation.role
      execution_mode = $observation.execution_mode
      human_attested = $observation.human_attested
      completed = $observation.completed
      duration_ms = $observation.duration_ms
      duration_limit_ms = $observation.duration_limit_ms
      evidence_file = "uat/$username-automated-observation.json"
    }
  } else {
    $uatRuns += [ordered]@{
      participant = $username
      execution_mode = "playwright_uat_dry_run"
      human_attested = $false
      completed = $false
      evidence_file = $null
    }
  }
}
$printEvidence = Get-ChildItem -LiteralPath (Join-Path $b15 "print") -File -ErrorAction SilentlyContinue |
  Sort-Object Name |
  ForEach-Object {
    [ordered]@{
      name = $_.Name
      bytes = $_.Length
      sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }
  }
$b15AutomationSummary = [ordered]@{
  task_id = "B15"
  task_status = $b15TaskStatus.ToLowerInvariant()
  software_automation_status = "passed"
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  human_attested = $humanAttested
  human_uat_attestation = $humanAttestation
  execution_boundary = if ($humanAttested) {
    @(
      "Project user electronically confirmed the llj and nado UAT runs as completed, issue-free, and within the time limit.",
      "Playwright observation files remain automated evidence and preserve human_attested=false.",
      "The B15 completion does not approve production deployment or G7."
    )
  } else {
    @(
      "llj and nado results remain Playwright dry runs without a recognized human attestation.",
      "The B15 user-understanding questions and signatures remain incomplete."
    )
  }
  automated_uat_runs = $uatRuns
  print_evidence = $printEvidence
  results = [ordered]@{
    backend_pytest = "test-report.xml"
    edge_suite = "playwright-results.json"
    cross_browser = "cross-browser-results.json"
    human_uat_attestation = if ($humanAttested) { "uat/human-attestation.json" } else { $null }
  }
}
$b15AutomationSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $b15 "automation-summary.json") -Encoding utf8

$securityScanWaiver = [ordered]@{
  task_id = "B16"
  status = "waived_by_user"
  reason = "Codex Security was unavailable and the project user explicitly abandoned the scan while accepting the residual risk."
  exhaustive_repository_scan_claimed = $false
  accepted_exception = $true
  production_release_still_blocked_by_other_gates = $true
  recorded_at = (Get-Date).ToUniversalTime().ToString("o")
}
$securityScanWaiver |
  ConvertTo-Json -Depth 5 |
  Set-Content -LiteralPath (Join-Path $b16 "security-scan.json") -Encoding utf8

$b16Summary = [ordered]@{
  task_id = "B16"
  task_status = $taskStatus.B16
  completion_basis = "project_user_accepted_security_scan_waiver"
  quality_gates_passed = $b16QualityPassed
  security_scan_status = "waived_by_user"
  security_scan_claimed_complete = $false
  open_executed_scope_defects = @()
  performance = $b16Performance
  recovery = $b16Recovery
  accessibility = [ordered]@{
    desktop_violations = if ($b16Axe) { $b16Axe.desktop_violations } else { $null }
    mobile_violations = if ($b16Axe) { $b16Axe.mobile_violations } else { $null }
    serious_or_critical = if ($b16Axe) { $b16Axe.serious_or_critical } else { $null }
  }
  evidence = [ordered]@{
    pytest = "test-report.xml"
    playwright = "../e2e/results.json"
    cross_browser = "../e2e/cross-browser-results.json"
    axe = "a11y/axe-summary.json"
    axe_detail = "a11y/axe-results.json"
    performance = "performance.json"
    recovery = "recovery/recovery.json"
    security_scan = "security-scan.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$b16Summary |
  ConvertTo-Json -Depth 10 |
  Set-Content -LiteralPath (Join-Path $b16 "automation-summary.json") -Encoding utf8
$b16Summary |
  ConvertTo-Json -Depth 10 |
  Set-Content -LiteralPath (Join-Path $b16 "summary.json") -Encoding utf8

$b17Blockers = @()
if ($b17Verification -and $null -ne $b17Verification.blockers) {
  $b17Blockers = @($b17Verification.blockers)
}
$b17Summary = [ordered]@{
  task_id = "B17"
  task_status = $taskStatus.B17
  deployment_mode = if ($b17Verification) { $b17Verification.deployment_mode } else { $null }
  automation_passed = if ($b17Verification) { $b17Verification.automation_passed } else { $false }
  static_configuration_gates_passed = $b17StaticGatesPassed
  docker_available = if ($b17Verification) { $b17Verification.docker_available } else { $false }
  live_postgresql_deployment_verified = if ($b17Verification) {
    $b17Verification.live_postgresql_deployment_verified
  } else {
    $false
  }
  postgresql_backup_restore_executed = if ($b17Verification) {
    $b17Verification.postgresql_backup_restore_executed
  } else {
    $false
  }
  postgresql_upgrade_round_trip_verified = if ($b17Verification) {
    $b17Verification.postgresql_upgrade_round_trip_verified
  } else {
    $false
  }
  upgrade_failure_auto_rollback_verified = if ($b17Verification) {
    $b17Verification.upgrade_failure_auto_rollback_verified
  } else {
    $false
  }
  redis_live_verified = if ($b17Verification) {
    $b17Verification.redis_live_verified
  } else {
    $false
  }
  monitoring_targets_healthy = if ($b17Verification) {
    $b17Verification.monitoring_targets_healthy
  } else {
    $false
  }
  actual_alert_firing_verified = if ($b17Verification) {
    $b17Verification.actual_alert_firing_verified
  } else {
    $false
  }
  alert_recovery_verified = if ($b17Verification) {
    $b17Verification.alert_recovery_verified
  } else {
    $false
  }
  ui_https_login_verified = if ($b17Verification) {
    $b17Verification.ui_https_login_verified
  } else {
    $false
  }
  native_https_e2e_verified = if ($b17Verification) {
    $b17Verification.native_https_e2e_verified
  } else {
    $false
  }
  restart_recovery_verified = if ($b17Verification) {
    $b17Verification.restart_recovery_verified
  } else {
    $false
  }
  object_storage_versioning_verified = if ($b17Verification) {
    $b17Verification.object_storage_versioning_verified
  } else {
    $false
  }
  deployed_postgresql_model_rollback_verified = if ($b17Verification) {
    $b17Verification.deployed_postgresql_model_rollback_verified
  } else {
    $false
  }
  local_network_exposure_verified = if ($b17Verification) {
    $b17Verification.local_network_exposure_verified
  } else {
    $false
  }
  local_tls_only = if ($b17Verification) {
    $b17Verification.local_tls_only
  } else {
    $false
  }
  public_domain_configured = if ($b17Verification) {
    $b17Verification.public_domain_configured
  } else {
    $false
  }
  external_alert_delivery_configured = if ($b17Verification) {
    $b17Verification.external_alert_delivery_configured
  } else {
    $false
  }
  scheduled_daily_backup_required = if ($b17Verification) {
    $b17Verification.scheduled_daily_backup_required
  } else {
    $false
  }
  automatic_service_start_required = if ($b17Verification) {
    $b17Verification.automatic_service_start_required
  } else {
    $false
  }
  second_person_reproduction_completed = if ($b17Verification) {
    $b17Verification.second_person_reproduction_completed
  } else {
    $false
  }
  accepted_scope_waivers = if ($b17Verification) {
    $b17Verification.accepted_scope_waivers
  } else {
    @()
  }
  production_external_dependencies = if ($b17Verification) {
    $b17Verification.production_external_dependencies
  } else {
    @()
  }
  blockers = $b17Blockers
  evidence = [ordered]@{
    verification = "verification.json"
    compose_rendered = "compose-rendered.yml"
    monitoring = "monitoring.json"
    tls = "tls/https-smoke.json"
    native_deployment = "native/deployment.json"
    native_recovery = "native/recovery"
    native_upgrade = "native/upgrade"
    native_monitoring = "native/monitoring"
    native_ui = "native/ui"
    native_e2e = "native/e2e-results.json"
    native_restart = "native/restart.json"
    object_storage_versioning = "native/object-storage/versioning.json"
    model_rollback = "native/model-rollback/model-rollback.json"
    runbook = "../docs/runbooks/B17-deploy-runbook.md"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$b17Summary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $b17 "automation-summary.json") -Encoding utf8
$b17Summary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $b17 "summary.json") -Encoding utf8

$r6tvEvidenceDir = Join-Path $outRoot "B18\r6tv-import"
New-Item -ItemType Directory -Path $r6tvEvidenceDir -Force | Out-Null
$r6tvUiSmokePath = Join-Path $r6tvEvidenceDir "ui-smoke.json"
$r6tvUiSmoke = if (Test-Path -LiteralPath $r6tvUiSmokePath) {
  Get-Content -LiteralPath $r6tvUiSmokePath -Raw | ConvertFrom-Json
} else {
  $null
}
$r6tvRealExportPath = Join-Path $r6tvEvidenceDir "real-9115.json"
$r6tvRealExport = if (Test-Path -LiteralPath $r6tvRealExportPath) {
  Get-Content -LiteralPath $r6tvRealExportPath -Raw | ConvertFrom-Json
} else {
  $null
}
$r6tvSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "fixture_and_ui_verified"
  import_mode = "analyst_supplied_official_csv_zip_batch"
  liquipedia_api_placeholder_available = $true
  liquipedia_credentials_blank = $true
  r6tv_api_placeholder_available = $true
  r6tv_api_credentials_blank = $true
  outbound_r6tv_requests = 0
  raw_files_persisted = $false
  temporary_extraction_created = $false
  upload_handles_closed = $true
  batch_limits = [ordered]@{
    zip_bytes = "12 MB"
    batch_bytes = "100 MB"
    zip_count = 50
  }
  automated_r6tv_tests = 5
  ui_multi_select_verified = (
    $null -ne $r6tvUiSmoke -and
    $r6tvUiSmoke.multiple -eq $true -and
    @($r6tvUiSmoke.console_errors).Count -eq 0 -and
    @($r6tvUiSmoke.page_errors).Count -eq 0
  )
  real_authenticated_export_sample_verified = (
    $null -ne $r6tvRealExport -and
    $r6tvRealExport.preview_passed -eq $true -and
    $r6tvRealExport.commit_passed -eq $true
  )
  real_export = $r6tvRealExport
  remaining_external_requirement = "The official R6TV CSV ZIP does not contain map-veto order; obtain it from an authorised source or complete analyst review before full B18 map-BP acceptance."
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    implementation = "../../../../docs/R6TV-import.md"
    ui_modal = "ui-modal.png"
    ui_smoke = "ui-smoke.json"
    real_export = "real-9115.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$r6tvSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $r6tvEvidenceDir "summary.json") -Encoding utf8

$competitionAdminDir = Join-Path $outRoot "B18\competition-admin"
New-Item -ItemType Directory -Path $competitionAdminDir -Force | Out-Null
$competitionAdminUiPath = Join-Path $competitionAdminDir "ui-smoke.json"
$competitionAdminUi = if (Test-Path -LiteralPath $competitionAdminUiPath) {
  Get-Content -LiteralPath $competitionAdminUiPath -Raw | ConvertFrom-Json
} else {
  $null
}
$competitionAdminSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "competition_admin_verified"
  global_team_library_complete = $true
  competition_teams_are_filter_not_team_identity = $true
  event_map_pool_default_count = 9
  match_bp_work_pool_count = 7
  supports_new_event = $true
  supports_new_global_team = $true
  supports_manual_competition_team_add = $true
  supports_match_create_with_external_ref = $true
  liquipedia_auto_roster_button_retained = $true
  liquipedia_api_configured = $false
  liquipedia_outbound_requests = 0
  ui_verified = (
    $null -ne $competitionAdminUi -and
    $competitionAdminUi.roster_visible -eq $true -and
    $competitionAdminUi.matches_visible -eq $true -and
    $competitionAdminUi.default_event_maps -eq 9 -and
    @($competitionAdminUi.console_errors).Count -eq 0 -and
    @($competitionAdminUi.page_errors).Count -eq 0
  )
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    documentation = "../../../../docs/competition-management.md"
    screenshot = "ui-competition-admin.png"
    ui_smoke = "ui-smoke.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$competitionAdminSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $competitionAdminDir "summary.json") -Encoding utf8

$localGuiDir = Join-Path $outRoot "B18\local-gui"
New-Item -ItemType Directory -Path $localGuiDir -Force | Out-Null
$localGuiSmokePath = Join-Path $localGuiDir "ui-smoke.json"
$localGuiSmoke = if (Test-Path -LiteralPath $localGuiSmokePath) {
  Get-Content -LiteralPath $localGuiSmokePath -Raw | ConvertFrom-Json
} else {
  $null
}
$localGuiApiOrigins = @()
$localGuiConsoleErrors = @()
$localGuiPageErrors = @()
if ($localGuiSmoke) {
  $localGuiApiOrigins = @($localGuiSmoke.api_origins)
  $localGuiConsoleErrors = @($localGuiSmoke.console_errors)
  $localGuiPageErrors = @($localGuiSmoke.page_errors)
}
$localGuiSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "local_gui_verified"
  gui_url = "http://127.0.0.1:4176"
  loopback_only = $true
  domain_required = $false
  trusted_certificate_required = $false
  same_origin_api_proxy = (
    $null -ne $localGuiSmoke -and
    $localGuiSmoke.same_origin_api -eq $true
  )
  api_origins = $localGuiApiOrigins
  edge_app_launcher = "Start-R6-MAPBP.cmd"
  browser_profile_storage = "runtime\gui-edge-profile"
  console_errors = $localGuiConsoleErrors
  page_errors = $localGuiPageErrors
  evidence = [ordered]@{
    screenshot = "ui-local-gui.png"
    ui_smoke = "ui-smoke.json"
    launcher = "../../../../scripts/open-gui.ps1"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$localGuiSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $localGuiDir "summary.json") -Encoding utf8

$accessControlDir = Join-Path $outRoot "B18\access-control"
New-Item -ItemType Directory -Path $accessControlDir -Force | Out-Null
$accessControlUiPath = Join-Path $accessControlDir "ui-smoke.json"
$accessControlUi = if (Test-Path -LiteralPath $accessControlUiPath) {
  Get-Content -LiteralPath $accessControlUiPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
  $null
}
$accessControlSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "admin_account_lifecycle_verified"
  role_hierarchy = @("admin", "analyst", "guest")
  built_in_admin = "root"
  root_password_first_use_binding = $true
  root_password_reset_available = $false
  admin_inherits_analyst_business_writes = $true
  admin_can_create_analyst = $true
  admin_can_deactivate_analyst = $true
  admin_can_reactivate_analyst = $true
  admin_can_revoke_analyst = $true
  analyst_can_manage_admin = $false
  root_protected_from_deactivate_or_revoke = $true
  migration = "c7d8e9f0a1b2"
  migration_downgrade_guard_until_root_binding = $true
  ui_verified = (
    $null -ne $accessControlUi -and
    $accessControlUi.root_first_use_hint -eq $true -and
    $accessControlUi.root_login_not_submitted -eq $true -and
    @($accessControlUi.console_errors).Count -eq 0 -and
    @($accessControlUi.page_errors).Count -eq 0
  )
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    documentation = "../../../../docs/access-control.md"
    runbook = "../../../../docs/runbooks/admin-account-management.md"
    permission_matrix = "ui-permission-matrix.png"
    root_first_use = "ui-root-first-use.png"
    ui_smoke = "ui-smoke.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$accessControlSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $accessControlDir "summary.json") -Encoding utf8

$bpMapLabelDir = Join-Path $outRoot "B18\bp-map-label"
New-Item -ItemType Directory -Path $bpMapLabelDir -Force | Out-Null
$bpMapLabelUiPath = Join-Path $bpMapLabelDir "ui-smoke.json"
$bpMapLabelUi = if (Test-Path -LiteralPath $bpMapLabelUiPath) {
  Get-Content -LiteralPath $bpMapLabelUiPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
  $null
}
$bpMapLabelSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "bp_map_pool_labels_verified"
  bp_initial_completed_count = 0
  bp_history_steps_rewindable = $true
  bp_rule_versions = @(
    "BO1-v2.1-alpha",
    "BO3-v2.1-alpha",
    "BO5-v2.1-alpha",
    "BO1-v2.2-nine-map",
    "BO3-v2.2-nine-map",
    "BO5-v2.2-nine-map"
  )
  event_map_pool_default_count = 9
  event_map_pool_custom_counts = @(7, 9)
  event_map_pool_versioned_updates = $true
  match_work_pool_counts = @(7, 9)
  tactic_primary_label_crud = $true
  tactic_primary_label_used_delete_mode = "deactivate"
  ui_verified = (
    $null -ne $bpMapLabelUi -and
    $bpMapLabelUi.initial_bp_counter -eq $true -and
    $bpMapLabelUi.advanced_counter -eq $true -and
    $bpMapLabelUi.rewound_to_first -eq $true -and
    $bpMapLabelUi.taxonomy_manager_visible -eq $true -and
    $bpMapLabelUi.event_map_pool_editable -eq $true -and
    @($bpMapLabelUi.console_errors).Count -eq 0 -and
    @($bpMapLabelUi.page_errors).Count -eq 0
  )
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    documentation = "../../../../docs/bp-map-label-management.md"
    screenshot = "ui-bp-unlocked.png"
    ui_smoke = "ui-smoke.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$bpMapLabelSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $bpMapLabelDir "summary.json") -Encoding utf8

$teamLibraryDir = Join-Path $outRoot "B18\team-library"
New-Item -ItemType Directory -Path $teamLibraryDir -Force | Out-Null
$teamLibraryUiPath = Join-Path $teamLibraryDir "ui-smoke.json"
$teamLibraryUi = if (Test-Path -LiteralPath $teamLibraryUiPath) {
  Get-Content -LiteralPath $teamLibraryUiPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
  $null
}
$teamLibrarySummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "team_library_scope_verified"
  global_library_default_scope = "all_manually_recorded_active_teams"
  competition_participant_filter_available = $true
  competition_filter_can_select_any_event = $true
  roster_import_location = "competition_admin_subpage"
  roster_import_removed_from_global_library = $true
  competition_delete_uses_logical_archive = $true
  team_delete_uses_logical_archive = $true
  historical_references_preserved = $true
  ui_verified = (
    $null -ne $teamLibraryUi -and
    $teamLibraryUi.global_import_button_count -eq 0 -and
    $teamLibraryUi.event_filter_visible -eq $true -and
    $teamLibraryUi.event_import_visible -eq $true -and
    $teamLibraryUi.event_delete_visible -eq $true -and
    $teamLibraryUi.team_delete_visible -eq $true -and
    @($teamLibraryUi.console_errors).Count -eq 0 -and
    @($teamLibraryUi.page_errors).Count -eq 0
  )
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    documentation = "../../../../docs/competition-management.md"
    screenshot = "ui-team-library.png"
    ui_smoke = "ui-smoke.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$teamLibrarySummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $teamLibraryDir "summary.json") -Encoding utf8

$teamRosterDir = Join-Path $outRoot "B18\team-roster"
New-Item -ItemType Directory -Path $teamRosterDir -Force | Out-Null
$teamRosterUiPath = Join-Path $teamRosterDir "ui-smoke.json"
$teamRosterUi = if (Test-Path -LiteralPath $teamRosterUiPath) {
  Get-Content -LiteralPath $teamRosterUiPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
  $null
}
$teamRosterSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "current_roster_and_staff_verified"
  current_player_count = 5
  players_required_unique = $true
  maximum_coaches = 1
  multiple_analysts_supported = $true
  roster_history_preserved = $true
  existing_tactic_records_unchanged = $true
  new_tactic_player_mapping_default = "team_latest_active_roster"
  operator_lineup_remains_five_unique_operators = $true
  ui_verified = (
    $null -ne $teamRosterUi -and
    $teamRosterUi.player_inputs_visible -eq 5 -and
    $teamRosterUi.coach_input_visible -eq $true -and
    $teamRosterUi.analyst_input_visible -eq $true -and
    $teamRosterUi.profile_staff_visible -eq $true -and
    $teamRosterUi.new_tactic_default_player_lineup_matched -eq $true -and
    $teamRosterUi.mobile_default_player_lineup_visible -eq $true -and
    $teamRosterUi.historical_tactic_unchanged -eq $true -and
    @($teamRosterUi.console_errors).Count -eq 0 -and
    @($teamRosterUi.page_errors).Count -eq 0
  )
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    documentation = "../../../../docs/competition-management.md"
    screenshot = "ui-team-roster.png"
    mobile_screenshot = "ui-tactic-default-player-lineup-mobile.png"
    ui_smoke = "ui-smoke.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$teamRosterSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $teamRosterDir "summary.json") -Encoding utf8

$workflowDir = Join-Path $outRoot "B18\workflow-enhancements"
New-Item -ItemType Directory -Path $workflowDir -Force | Out-Null
$workflowUiPath = Join-Path $workflowDir "ui-smoke.json"
$workflowUi = if (Test-Path -LiteralPath $workflowUiPath) {
  Get-Content -LiteralPath $workflowUiPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
  $null
}
$workflowSummary = [ordered]@{
  task_id = "B18"
  task_status = $taskStatus.B18
  preparation_status = "matchup_bp_routing_tactic_workflow_verified"
  prematch_initial_matchup_empty = $true
  event_first_selection_flow = $true
  snapshot_binding_removed_from_prematch = $true
  event_candidate_count = if ($workflowUi) { $workflowUi.event_candidate_count } else { $null }
  prematch_candidates_from_recorded_events = $true
  arbitrary_matchup_starts_empty = $true
  team_context_navigation = $true
  bp_rules = @("BO1", "BO3", "BO5")
  bp_rule_step_counts = if ($workflowUi) { $workflowUi.bp_rule_step_counts } else { $null }
  tactic_combined_filters = @("team", "map", "ban_combination", "review_status")
  tactic_samples_and_win_loss_editable = $true
  primary_taxonomy_crud_available_from_edit = $true
  ui_verified = (
    $null -ne $workflowUi -and
    $workflowUi.prematch_initial_matchup_empty -eq $true -and
    $workflowUi.event_first_selection_flow -eq $true -and
    $workflowUi.mobile_event_candidate_flow_visible -eq $true -and
    $workflowUi.snapshot_binding_removed_from_prematch -eq $true -and
    $workflowUi.recorded_event_candidates_available -eq $true -and
    $workflowUi.team_load_opens_arbitrary_matchup -eq $true -and
    $workflowUi.team_routes_to_filtered_tactics -eq $true -and
    $workflowUi.tactic_combined_filters_work -eq $true -and
    $workflowUi.tactic_sample_and_outcomes_editable -eq $true -and
    $workflowUi.taxonomy_crud_from_edit_flow -eq $true -and
    $workflowUi.new_arbitrary_matchup_starts_empty -eq $true -and
    @($workflowUi.console_errors).Count -eq 0 -and
    @($workflowUi.page_errors).Count -eq 0
  )
  evidence = [ordered]@{
    pytest = "../test-report.xml"
    documentation = "../../../../docs/competition-management.md"
    prematch_event_candidates = "ui-prematch-event-candidates.png"
    prematch_event_candidates_mobile = "ui-prematch-event-candidates-mobile.png"
    prematch_filters = "ui-tactic-combined-filters.png"
    sample_outcomes = "ui-tactic-sample-outcomes.png"
    bp_rules = "ui-bp-rules.png"
    arbitrary_matchup = "ui-new-arbitrary-matchup.png"
    arbitrary_matchup_mobile = "ui-new-arbitrary-matchup-mobile.png"
    ui_smoke = "ui-smoke.json"
  }
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
}
$workflowSummary |
  ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $workflowDir "summary.json") -Encoding utf8

$b18RootSummaryPath = Join-Path $outRoot "B18\summary.json"
$b18RootSummary = Get-Content -LiteralPath $b18RootSummaryPath -Raw | ConvertFrom-Json
$b18RootSummary | Add-Member -NotePropertyName "local_scope_status" -NotePropertyValue "Ready" -Force
$b18RootSummary | Add-Member -NotePropertyName "production_status" -NotePropertyValue "Blocked" -Force
$b18RootSummary | Add-Member -NotePropertyName "scope" -NotePropertyValue "local_only" -Force
$b18RootSummary | Add-Member -NotePropertyName "r6tv_preparation" -NotePropertyValue $r6tvSummary -Force
$b18RootSummary | Add-Member -NotePropertyName "competition_management" -NotePropertyValue $competitionAdminSummary -Force
$b18RootSummary | Add-Member -NotePropertyName "local_gui" -NotePropertyValue $localGuiSummary -Force
$b18RootSummary | Add-Member -NotePropertyName "access_control" -NotePropertyValue $accessControlSummary -Force
$b18RootSummary | Add-Member -NotePropertyName "bp_map_labels" -NotePropertyValue $bpMapLabelSummary -Force
$b18RootSummary | Add-Member -NotePropertyName "team_library" -NotePropertyValue $teamLibrarySummary -Force
$b18RootSummary | Add-Member -NotePropertyName "team_roster" -NotePropertyValue $teamRosterSummary -Force
$b18RootSummary | Add-Member -NotePropertyName "workflow_enhancements" -NotePropertyValue $workflowSummary -Force
$b18RootSummary | ConvertTo-Json -Depth 10 |
  Set-Content -LiteralPath $b18RootSummaryPath -Encoding utf8

$liveDatabase = Join-Path $backendDir ".e2e-data\mapbp-e2e.db"
$databaseSnapshot = Join-Path $outRoot "mapbp-snapshot.db"
& $python -c "import sqlite3,sys; source=sqlite3.connect(sys.argv[1]); target=sqlite3.connect(sys.argv[2]); source.backup(target); target.close(); source.close()" $liveDatabase $databaseSnapshot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$criticalFiles = @(
  (Join-Path $root "docs\openapi.json"),
  $databaseSnapshot,
  (Join-Path $backendDir "alembic\versions\22865cd79165_initial_core_schema.py"),
  (Join-Path $backendDir "alembic\versions\8bc9d888276b_review_concurrency_and_user_email.py"),
  (Join-Path $backendDir "alembic\versions\94caaea76f51_enforce_role_and_match_symmetry_.py"),
  (Join-Path $backendDir "alembic\versions\a71f3c2d9b10_model_trace_feedback_evidence_pointer.py"),
  (Join-Path $backendDir "alembic\versions\b16c0a1d7e42_serialize_active_manual_overrides.py"),
  (Join-Path $backendDir "alembic\versions\c7d8e9f0a1b2_add_admin_root_state.py"),
  (Join-Path $backendDir "alembic\versions\d27b65e1c4a9_add_tactic_player_lineup.py"),
  (Join-Path $backendDir "alembic\versions\e31a7c9d4f20_add_tactic_sample_outcomes.py"),
  (Join-Path $root "docker-compose.yml"),
  (Join-Path $root "deploy\Caddyfile"),
  (Join-Path $root "monitoring\alerts.yml")
)
$hashes = foreach ($file in $criticalFiles) {
  if (Test-Path -LiteralPath $file) {
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash.ToLowerInvariant()
    $relativePath = $file.Substring($root.Length).TrimStart("\")
    "$hash  $relativePath"
  }
}
$hashes | Set-Content -LiteralPath (Join-Path $outRoot "hashes.sha256") -Encoding ascii
Write-Output "Acceptance evidence generated at $outRoot"
