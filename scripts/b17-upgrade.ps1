param(
  [string]$EnvFile = ".env.docker",
  [string]$ComposeFile = "docker-compose.yml",
  [string]$PreviousApiImage,
  [string]$PreviousWebImage,
  [switch]$ConfirmUpgrade
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envPath = [System.IO.Path]::GetFullPath((Join-Path $root $EnvFile))
$composePath = [System.IO.Path]::GetFullPath((Join-Path $root $ComposeFile))
$evidenceDir = Join-Path $root "artifacts\acceptance\B17\upgrade"

if (-not $ConfirmUpgrade) {
  throw "Upgrade is a high-risk operation. Re-run with -ConfirmUpgrade."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  throw "Docker is unavailable on this host; upgrade cannot be executed here."
}
if (-not (Test-Path -LiteralPath $envPath)) {
  throw "Missing Docker environment file: $envPath"
}

New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$evidencePath = Join-Path $evidenceDir "upgrade-$stamp.json"

$backup = & (Join-Path $PSScriptRoot "b17-postgres-backup.ps1") `
  -EnvFile $EnvFile `
  -ComposeFile $ComposeFile
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$beforeApi = & docker compose --env-file $envPath -f $composePath ps -q api
$beforeWeb = & docker compose --env-file $envPath -f $composePath ps -q web
$record = [ordered]@{
  status = "in_progress"
  started_at = (Get-Date).ToUniversalTime().ToString("o")
  backup = $backup
  previous_api_container = $beforeApi
  previous_web_container = $beforeWeb
  previous_api_image = $PreviousApiImage
  previous_web_image = $PreviousWebImage
}

try {
  & docker compose --env-file $envPath -f $composePath build
  if ($LASTEXITCODE -ne 0) { throw "Image build failed." }
  & docker compose --env-file $envPath -f $composePath up -d
  if ($LASTEXITCODE -ne 0) { throw "Compose rollout failed." }

  $siteAddress = (Get-Content -LiteralPath $envPath |
    Where-Object { $_ -match "^MAPBP_SITE_ADDRESS=" } |
    Select-Object -First 1) -replace "^MAPBP_SITE_ADDRESS=", ""
  $readyUrl = "https://$siteAddress/readyz"
  $ready = $null
  for ($attempt = 0; $attempt -lt 60; $attempt += 1) {
    try {
      $ready = Invoke-WebRequest -Uri $readyUrl -SkipCertificateCheck -TimeoutSec 5
      if ($ready.StatusCode -eq 200) { break }
    } catch {
      Start-Sleep -Seconds 2
    }
  }
  if (-not $ready -or $ready.StatusCode -ne 200) {
    throw "Upgrade health gate failed at $readyUrl"
  }
  $record.status = "passed"
  $record.ready_url = $readyUrl
  $record.finished_at = (Get-Date).ToUniversalTime().ToString("o")
} catch {
  $record.status = "rollback_required"
  $record.error = $_.Exception.Message
  & docker compose --env-file $envPath -f $composePath stop api web caddy

  & (Join-Path $PSScriptRoot "b17-postgres-restore.ps1") `
    -BackupFile $backup `
    -EnvFile $EnvFile `
    -ComposeFile $ComposeFile `
    -ConfirmRestore `
    -SkipSafetyBackup
  $restoreExit = $LASTEXITCODE

  if ($PreviousApiImage -and $PreviousWebImage) {
    $env:MAPBP_API_IMAGE = $PreviousApiImage
    $env:MAPBP_WEB_IMAGE = $PreviousWebImage
    & docker compose --env-file $envPath -f $composePath up -d api web caddy
  }
  $record.restore_exit_code = $restoreExit
  $record.finished_at = (Get-Date).ToUniversalTime().ToString("o")
  $record | ConvertTo-Json -Depth 6 |
    Set-Content -LiteralPath $evidencePath -Encoding utf8
  throw
}

$record | ConvertTo-Json -Depth 6 |
  Set-Content -LiteralPath $evidencePath -Encoding utf8
Write-Output $evidencePath
