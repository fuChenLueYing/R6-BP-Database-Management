param(
  [string]$EnvFile = ".env.docker",
  [string]$OutputDirectory = "artifacts\backups\postgres",
  [string]$ComposeFile = "docker-compose.yml"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envPath = [System.IO.Path]::GetFullPath((Join-Path $root $EnvFile))
$composePath = [System.IO.Path]::GetFullPath((Join-Path $root $ComposeFile))
$backupDir = [System.IO.Path]::GetFullPath((Join-Path $root $OutputDirectory))

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  throw "Docker is unavailable on this host; PostgreSQL backup cannot be executed here."
}
if (-not (Test-Path -LiteralPath $envPath)) {
  throw "Missing Docker environment file: $envPath"
}
if (-not (Test-Path -LiteralPath $composePath)) {
  throw "Missing Compose file: $composePath"
}

New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = Join-Path $backupDir "mapbp-postgres-$stamp.dump"
$temporary = "$backup.partial"
$stderr = "$backup.stderr.log"

$process = Start-Process `
  -FilePath "docker" `
  -ArgumentList @(
    "compose",
    "--env-file", $envPath,
    "-f", $composePath,
    "exec", "-T", "db",
    "pg_dump", "-U", "mapbp", "-d", "mapbp", "-Fc"
  ) `
  -RedirectStandardOutput $temporary `
  -RedirectStandardError $stderr `
  -NoNewWindow `
  -Wait `
  -PassThru

if ($process.ExitCode -ne 0) {
  $errorText = Get-Content -LiteralPath $stderr -Raw -ErrorAction SilentlyContinue
  throw "pg_dump failed with exit code $($process.ExitCode): $errorText"
}
if (-not (Test-Path -LiteralPath $temporary) -or (Get-Item -LiteralPath $temporary).Length -eq 0) {
  throw "pg_dump produced an empty backup."
}

Move-Item -LiteralPath $temporary -Destination $backup -Force
$hash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
$metadata = [ordered]@{
  backup_file = $backup
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  bytes = (Get-Item -LiteralPath $backup).Length
  sha256 = $hash
  format = "PostgreSQL custom format"
  database = "mapbp"
  note = "Daily backups should be copied to versioned object storage with separated credentials."
}
$metadata | ConvertTo-Json -Depth 5 |
  Set-Content -LiteralPath "$backup.json" -Encoding utf8
$hash | Set-Content -LiteralPath "$backup.sha256" -Encoding ascii

Remove-Item -LiteralPath $stderr -Force -ErrorAction SilentlyContinue
Write-Output $backup
