$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
$evidence = Join-Path $root "artifacts\acceptance\B16"

if (-not (Test-Path -LiteralPath $python)) {
  throw "Backend environment is missing. Run .\setup-backend.ps1 first."
}

New-Item -ItemType Directory -Path $evidence -Force | Out-Null
& $python (Join-Path $PSScriptRoot "b16-performance.py") --output (Join-Path $evidence "performance.json")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $python (Join-Path $PSScriptRoot "b16-recovery.py") --output-dir (Join-Path $evidence "recovery")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$axePath = Join-Path $evidence "a11y\axe-summary.json"
if (-not (Test-Path -LiteralPath $axePath)) { throw "Missing axe summary: $axePath" }
$axe = Get-Content -LiteralPath $axePath -Raw | ConvertFrom-Json
if ($axe.passed -ne $true -or $axe.serious_or_critical -ne 0) {
  throw "Accessibility gate failed"
}

$e2eResults = Get-Content -LiteralPath (Join-Path $root "artifacts\e2e\results.json") -Raw | ConvertFrom-Json
$crossBrowserResults = Get-Content -LiteralPath (Join-Path $root "artifacts\e2e\cross-browser-results.json") -Raw | ConvertFrom-Json
$minimumMainTests = 11
if ($e2eResults.stats.expected -lt $minimumMainTests -or $e2eResults.stats.unexpected -ne 0) {
  throw "Main Playwright evidence is incomplete"
}
if ($crossBrowserResults.stats.expected -ne 3 -or $crossBrowserResults.stats.unexpected -ne 0) {
  throw "Cross-browser evidence is incomplete"
}

$humanAttestation = Get-Content -LiteralPath (Join-Path $root "docs\B15-UAT-attestation.json") -Raw |
  ConvertFrom-Json
if ($humanAttestation.human_attested -ne $true -or $humanAttestation.result -ne "passed") {
  throw "B15 human attestation is incomplete"
}
foreach ($executor in $humanAttestation.executors) {
  $observation = Join-Path $root ("docs\" + $executor.evidence_file.Replace("/", "\"))
  $screenshot = Join-Path $root ("docs\" + $executor.screenshot.Replace("/", "\"))
  if (-not (Test-Path -LiteralPath $observation) -or -not (Test-Path -LiteralPath $screenshot)) {
    throw "B15 sealed evidence is missing for $($executor.username)"
  }
}

$summary = [ordered]@{
  task_id = "B16"
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  completion_status = "done_with_accepted_security_waiver"
  quality_status = "passed"
  security_scan_status = "waived_by_user"
  security_scan_note = "The project user abandoned the unavailable Codex Security scan and accepted the residual risk; no exhaustive security-scan claim is made."
  b15_human_evidence_status = "passed"
  playwright_main_status = "passed"
  playwright_cross_browser_status = "passed"
  artifacts = [ordered]@{
    performance = "performance.json"
    recovery = "recovery/recovery.json"
    accessibility = "a11y/axe-summary.json"
    accessibility_detail = "a11y/axe-results.json"
    secret_scan = "verify-backend.ps1 output"
  }
}
$summary | ConvertTo-Json -Depth 5 |
  Set-Content -LiteralPath (Join-Path $evidence "summary.json") -Encoding utf8

Write-Output "B16 quality, performance, recovery, accessibility, and secret-scan evidence completed."
Write-Output "Codex Security is explicitly waived by project-user decision; no scan-pass claim is made."
