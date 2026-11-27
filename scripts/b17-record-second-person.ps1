param(
  [Parameter(Mandatory = $true)]
  [string]$Operator,
  [Parameter(Mandatory = $true)]
  [string]$Notes,
  [switch]$ConfirmReproduced
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$output = Join-Path $root "artifacts\acceptance\B17\second-person-reproduction.json"

if (-not $ConfirmReproduced) {
  throw "Follow docs\runbooks\B17-deploy-runbook.md and re-run with -ConfirmReproduced only after completing every step."
}
if ($Operator.Trim().Length -lt 2 -or $Notes.Trim().Length -lt 10) {
  throw "Operator and reproduction notes are required."
}

New-Item -ItemType Directory -Path (Split-Path -Parent $output) -Force | Out-Null
$record = [ordered]@{
  task_id = "B17"
  operator = $Operator.Trim()
  recorded_at = (Get-Date).ToUniversalTime().ToString("o")
  notes = $Notes.Trim()
  runbook = "docs/runbooks/B17-deploy-runbook.md"
  completed_steps = @(
    "compose config validation",
    "TLS proxy validation",
    "health/readiness probe",
    "metrics scrape",
    "alert rule trigger test",
    "backup and restore procedure review",
    "upgrade and rollback procedure review"
  )
  passed = $true
}
$record | ConvertTo-Json -Depth 5 |
  Set-Content -LiteralPath $output -Encoding utf8
Write-Output $output
