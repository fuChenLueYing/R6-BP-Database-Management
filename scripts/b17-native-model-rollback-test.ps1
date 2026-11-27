$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$settings = Import-NativeSettings
$env:PGPASSWORD = $settings["POSTGRES_PASSWORD"]
$stamp = Get-Date -Format "yyyyMMddHHmmss"
$database = "mapbp_model_rollback_$stamp"
$evidenceDir = Join-Path $NativeRoot "artifacts\acceptance\B17\native\model-rollback"
$evidence = Join-Path $evidenceDir "model-rollback.json"
New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$databaseUrl = "postgresql+psycopg://mapbp:$($settings['POSTGRES_PASSWORD'])@127.0.0.1:$($settings['POSTGRES_PORT'])/$database"
$python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
$created = $false

try {
  & (Join-Path $PostgresBin "createdb.exe") `
    -h 127.0.0.1 -p $settings["POSTGRES_PORT"] -U mapbp $database
  if ($LASTEXITCODE -ne 0) { throw "Failed to create model rollback verification database." }
  $created = $true

  $oldDatabaseUrl = $env:MAPBP_DATABASE_URL
  $env:MAPBP_DATABASE_URL = $databaseUrl
  Push-Location (Join-Path $NativeRoot "backend")
  try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Failed to migrate model rollback verification database." }
  } finally {
    Pop-Location
  }
  & $python (Join-Path $PSScriptRoot "b17-native-model-rollback-test.py") `
    --database-url $databaseUrl `
    --output $evidence
  if ($LASTEXITCODE -ne 0) { throw "Model rollback verification failed." }
  $env:MAPBP_DATABASE_URL = $oldDatabaseUrl
  Write-Output $evidence
} finally {
  if ($created) {
    & (Join-Path $PostgresBin "dropdb.exe") `
      -h 127.0.0.1 -p $settings["POSTGRES_PORT"] -U mapbp --if-exists $database
  }
}
