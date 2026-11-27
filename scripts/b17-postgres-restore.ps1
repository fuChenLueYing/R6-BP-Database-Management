param(
  [Parameter(Mandatory = $true)]
  [string]$BackupFile,
  [string]$EnvFile = ".env.docker",
  [string]$ComposeFile = "docker-compose.yml",
  [switch]$ConfirmRestore,
  [switch]$SkipSafetyBackup
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backup = [System.IO.Path]::GetFullPath((Join-Path $root $BackupFile))
$envPath = [System.IO.Path]::GetFullPath((Join-Path $root $EnvFile))
$composePath = [System.IO.Path]::GetFullPath((Join-Path $root $ComposeFile))
$evidenceDir = Join-Path $root "artifacts\acceptance\B17\recovery"

if (-not $ConfirmRestore) {
  throw "Restore is destructive. Re-run with -ConfirmRestore after resolving the exact backup."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  throw "Docker is unavailable on this host; PostgreSQL restore cannot be executed here."
}
if (-not (Test-Path -LiteralPath $backup)) {
  throw "Backup not found: $backup"
}
if (-not (Test-Path -LiteralPath $envPath)) {
  throw "Missing Docker environment file: $envPath"
}

$hashFile = "$backup.sha256"
if (Test-Path -LiteralPath $hashFile) {
  $expectedHash = (Get-Content -LiteralPath $hashFile -Raw).Trim().ToLowerInvariant()
  $actualHash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($expectedHash -ne $actualHash) {
    throw "Backup hash verification failed."
  }
}

if (-not $SkipSafetyBackup) {
  $safetyBackup = & (Join-Path $PSScriptRoot "b17-postgres-backup.ps1") `
    -EnvFile $EnvFile `
    -ComposeFile $ComposeFile
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  $safetyBackup = $null
}

New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$evidencePath = Join-Path $evidenceDir "postgres-restore-$stamp.json"
$startedAt = (Get-Date).ToUniversalTime()

try {
  & docker compose --env-file $envPath -f $composePath stop api web caddy
  if ($LASTEXITCODE -ne 0) { throw "Failed to stop application services." }

  $restoreStderr = Join-Path $evidenceDir "pg_restore-$stamp.stderr.log"
  $process = Start-Process `
    -FilePath "docker" `
    -ArgumentList @(
      "compose",
      "--env-file", $envPath,
      "-f", $composePath,
      "exec", "-T", "db",
      "pg_restore",
      "--clean", "--if-exists", "--no-owner", "--no-acl",
      "-U", "mapbp", "-d", "mapbp"
    ) `
    -RedirectStandardInput $backup `
    -RedirectStandardError $restoreStderr `
    -NoNewWindow `
    -Wait `
    -PassThru
  if ($process.ExitCode -ne 0) {
    $detail = Get-Content -LiteralPath $restoreStderr -Raw -ErrorAction SilentlyContinue
    throw "pg_restore failed with exit code $($process.ExitCode): $detail"
  }

  & docker compose --env-file $envPath -f $composePath up -d db redis api web caddy
  if ($LASTEXITCODE -ne 0) { throw "Failed to restart application services." }

  $siteAddress = (Get-Content -LiteralPath $envPath |
    Where-Object { $_ -match "^MAPBP_SITE_ADDRESS=" } |
    Select-Object -First 1) -replace "^MAPBP_SITE_ADDRESS=", ""
  if (-not $siteAddress) { throw "MAPBP_SITE_ADDRESS is missing." }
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
    throw "Restored deployment did not become ready at $readyUrl"
  }

  $result = [ordered]@{
    status = "passed"
    started_at = $startedAt.ToString("o")
    finished_at = (Get-Date).ToUniversalTime().ToString("o")
    backup = $backup
    backup_sha256 = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
    safety_backup = $safetyBackup
    ready_url = $readyUrl
    ready_status = $ready.StatusCode
  }
  $result | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath $evidencePath -Encoding utf8
  Write-Output $evidencePath
} catch {
  $failure = [ordered]@{
    status = "failed"
    started_at = $startedAt.ToString("o")
    finished_at = (Get-Date).ToUniversalTime().ToString("o")
    backup = $backup
    error = $_.Exception.Message
  }
  $failure | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath $evidencePath -Encoding utf8
  throw
}
