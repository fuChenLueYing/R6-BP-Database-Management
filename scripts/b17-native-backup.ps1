$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$settings = Ensure-NativeObjectStoreSettings
$backupDir = Join-Path $NativeRuntime "backups"
$evidenceDir = Join-Path $NativeRoot "artifacts\acceptance\B17\native\backups"
New-Item -ItemType Directory -Path $backupDir, $evidenceDir -Force | Out-Null

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = Join-Path $backupDir "mapbp-native-$stamp.dump"
$env:PGPASSWORD = $settings["POSTGRES_PASSWORD"]
& (Join-Path $PostgresBin "pg_dump.exe") `
  -h 127.0.0.1 `
  -p $settings["POSTGRES_PORT"] `
  -U mapbp `
  -d mapbp `
  -Fc `
  -f $backup
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$hash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
$hash | Set-Content -LiteralPath "$backup.sha256" -Encoding ascii
Start-NativeObjectStore -Settings $settings
$env:AWS_ACCESS_KEY_ID = $settings["SEAWEED_ACCESS_KEY"]
$env:AWS_SECRET_ACCESS_KEY = $settings["SEAWEED_SECRET_KEY"]
$env:AWS_DEFAULT_REGION = "us-east-1"
$env:AWS_EC2_METADATA_DISABLED = "true"
$endpoint = "http://127.0.0.1:$($settings['SEAWEED_S3_PORT'])"
$versionIds = [ordered]@{}
foreach ($file in @($backup, "$backup.sha256")) {
  $key = "postgres/$stamp/$([System.IO.Path]::GetFileName($file))"
  $upload = & $AwsCli -m awscli --endpoint-url $endpoint s3api put-object `
    --bucket mapbp-backups `
    --key $key `
    --body $file | ConvertFrom-Json
  if ($LASTEXITCODE -ne 0) { throw "Failed to upload $file to object storage." }
  $versionIds[$key] = $upload.VersionId
}
$versioning = & $AwsCli -m awscli --endpoint-url $endpoint s3api get-bucket-versioning `
  --bucket mapbp-backups | ConvertFrom-Json
if ($versioning.Status -ne "Enabled") {
  throw "Object storage bucket versioning is not enabled."
}
$metadata = [ordered]@{
  backup_file = $backup
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  bytes = (Get-Item -LiteralPath $backup).Length
  sha256 = $hash
  database = "mapbp"
  engine = "PostgreSQL 16.10"
  database_url = "127.0.0.1:$($settings['POSTGRES_PORT'])"
  object_storage = [ordered]@{
    provider = "SeaweedFS S3"
    endpoint = $endpoint
    bucket = "mapbp-backups"
    versioning = $versioning.Status
    versions = $versionIds
  }
}
$metadata | ConvertTo-Json -Depth 5 |
  Set-Content -LiteralPath "$backup.json" -Encoding utf8
$metadataKey = "postgres/$stamp/$([System.IO.Path]::GetFileName("$backup.json"))"
$metadataUpload = & $AwsCli -m awscli --endpoint-url $endpoint s3api put-object `
  --bucket mapbp-backups `
  --key $metadataKey `
  --body "$backup.json" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw "Failed to upload backup metadata." }
$versionIds[$metadataKey] = $metadataUpload.VersionId
$metadata.object_storage.versions = $versionIds
$metadata | ConvertTo-Json -Depth 5 |
  Set-Content -LiteralPath "$backup.json" -Encoding utf8
Copy-Item -LiteralPath $backup -Destination (Join-Path $evidenceDir "$stamp.dump") -Force
Copy-Item -LiteralPath "$backup.sha256" -Destination (Join-Path $evidenceDir "$stamp.dump.sha256") -Force
Copy-Item -LiteralPath "$backup.json" -Destination (Join-Path $evidenceDir "$stamp.dump.json") -Force
Write-Output $backup
