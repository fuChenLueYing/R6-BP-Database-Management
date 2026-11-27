$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$settings = Ensure-NativeObjectStoreSettings
Start-NativeObjectStore -Settings $settings
$env:AWS_ACCESS_KEY_ID = $settings["SEAWEED_ACCESS_KEY"]
$env:AWS_SECRET_ACCESS_KEY = $settings["SEAWEED_SECRET_KEY"]
$env:AWS_DEFAULT_REGION = "us-east-1"
$env:AWS_EC2_METADATA_DISABLED = "true"
$endpoint = "http://127.0.0.1:$($settings['SEAWEED_S3_PORT'])"
$evidenceDir = Join-Path $NativeRoot "artifacts\acceptance\B17\native\object-storage"
New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$tempDir = Join-Path $NativeRuntime "temp\object-store-test"
New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
$first = Join-Path $tempDir "version-one.txt"
$second = Join-Path $tempDir "version-two.txt"
$retrieved = Join-Path $tempDir "version-one-retrieved.txt"
Set-Content -LiteralPath $first -Value "mapbp-version-one" -Encoding ascii -NoNewline
Set-Content -LiteralPath $second -Value "mapbp-version-two" -Encoding ascii -NoNewline
$key = "versioning-probe-$(Get-Date -Format 'yyyyMMdd-HHmmss').txt"

$versionOne = & $AwsCli -m awscli --endpoint-url $endpoint s3api put-object `
  --bucket mapbp-backups --key $key --body $first | ConvertFrom-Json
$versionTwo = & $AwsCli -m awscli --endpoint-url $endpoint s3api put-object `
  --bucket mapbp-backups --key $key --body $second | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw "Object storage version upload failed." }
$versions = & $AwsCli -m awscli --endpoint-url $endpoint s3api list-object-versions `
  --bucket mapbp-backups --prefix $key | ConvertFrom-Json
$matchingVersions = @($versions.Versions | Where-Object Key -eq $key)
if ($matchingVersions.Count -lt 2) {
  throw "Object storage returned fewer than two versions."
}
& $AwsCli -m awscli --endpoint-url $endpoint s3api get-object `
  --bucket mapbp-backups --key $key --version-id $versionOne.VersionId $retrieved *> $null
if ($LASTEXITCODE -ne 0) { throw "Historical object version retrieval failed." }
if ((Get-Content -LiteralPath $retrieved -Raw) -ne "mapbp-version-one") {
  throw "Historical object version content mismatch."
}

$bucketVersioning = [ordered]@{}
foreach ($bucket in @("mapbp-backups", "mapbp-artifacts")) {
  $status = & $AwsCli -m awscli --endpoint-url $endpoint s3api get-bucket-versioning `
    --bucket $bucket | ConvertFrom-Json
  $bucketVersioning[$bucket] = $status.Status
}
$report = [ordered]@{
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  provider = "SeaweedFS S3"
  endpoint = $endpoint
  bucket_versioning = $bucketVersioning
  key = $key
  versions = @($matchingVersions | ForEach-Object {
    [ordered]@{
      version_id = $_.VersionId
      is_latest = $_.IsLatest
      last_modified = $_.LastModified
    }
  })
  historical_version_readable = $true
  passed = (
    $bucketVersioning["mapbp-backups"] -eq "Enabled" -and
    $bucketVersioning["mapbp-artifacts"] -eq "Enabled" -and
    $matchingVersions.Count -ge 2
  )
}
$report | ConvertTo-Json -Depth 8 |
  Set-Content -LiteralPath (Join-Path $evidenceDir "versioning.json") -Encoding utf8
if (-not $report.passed) { throw "Object storage versioning verification failed." }
Write-Output (Join-Path $evidenceDir "versioning.json")
