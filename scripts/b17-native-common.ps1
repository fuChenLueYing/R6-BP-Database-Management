$script:NativeRoot = Split-Path -Parent $PSScriptRoot
$script:NativeRuntime = Join-Path $NativeRoot "runtime"
$script:NativePidDir = Join-Path $NativeRuntime "pids"
$script:NativeLogDir = Join-Path $NativeRuntime "logs"
$script:NativeTemp = Join-Path $NativeRuntime "temp"
$script:NativeEnvFile = Join-Path $NativeRuntime "runtime.env"
$script:PostgresRoot = Join-Path $NativeRoot ".tools\postgresql-16.10"
$script:PostgresBin = Join-Path $PostgresRoot "bin"
$script:PostgresData = Join-Path $NativeRuntime "postgres\data"
$script:RedisRoot = Join-Path $NativeRoot ".tools\redis-8.10.3\Redis-8.10.3-Windows-x64-msys2"
$script:CaddyExe = Join-Path $NativeRoot ".tools\caddy-2.8.4\caddy.exe"
$script:PrometheusRoot = Join-Path $NativeRoot ".tools\prometheus-2.55.1"
$script:AlertmanagerRoot = Join-Path $NativeRoot ".tools\alertmanager-0.28.1"
$script:BlackboxRoot = Join-Path $NativeRoot ".tools\blackbox_exporter-0.25.0"
$script:SeaweedRoot = Join-Path $NativeRoot ".tools\seaweedfs-4.55"
$script:AwsCli = Join-Path $NativeRoot ".tools\awscli-venv\Scripts\python.exe"

function New-NativeSecret {
  $rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider
  try {
    $bytes = New-Object byte[] 32
    $rng.GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
  } finally {
    $rng.Dispose()
  }
}

function Get-NativeSettings {
  if (-not (Test-Path -LiteralPath $NativeEnvFile)) {
    throw "Native runtime environment is missing: $NativeEnvFile"
  }
  $settings = @{}
  foreach ($line in Get-Content -LiteralPath $NativeEnvFile) {
    if (-not $line -or $line.StartsWith("#")) { continue }
    $parts = $line.Split("=", 2)
    if ($parts.Count -eq 2) {
      $settings[$parts[0]] = $parts[1]
    }
  }
  return $settings
}

function Import-NativeSettings {
  $settings = Get-NativeSettings
  foreach ($key in $settings.Keys) {
    Set-Item -Path "Env:$key" -Value $settings[$key]
  }
  return $settings
}

function Ensure-NativeObjectStoreSettings {
  $settings = Get-NativeSettings
  if (-not $settings.ContainsKey("SEAWEED_ACCESS_KEY")) {
    $accessKey = ([guid]::NewGuid().ToString("N").Substring(0, 20)).ToUpperInvariant()
    $secretKey = New-NativeSecret
    Add-Content -LiteralPath $NativeEnvFile -Encoding utf8 -Value @(
      "SEAWEED_ACCESS_KEY=$accessKey",
      "SEAWEED_SECRET_KEY=$secretKey",
      "SEAWEED_S3_PORT=8333"
    )
    return Get-NativeSettings
  }
  return $settings
}

function Wait-NativeHttp {
  param(
    [Parameter(Mandatory = $true)][string]$Url,
    [int]$Attempts = 60,
    [switch]$Insecure
  )
  for ($attempt = 0; $attempt -lt $Attempts; $attempt += 1) {
    if ($Insecure) {
      $status = & curl.exe --insecure --silent --max-time 3 --output NUL --write-out "%{http_code}" $Url
      if ($LASTEXITCODE -eq 0 -and [int]$status -eq 200) { return $true }
      $python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
      if (Test-Path -LiteralPath $python) {
        $pythonStatus = & $python -c "import ssl,sys,urllib.request; print(urllib.request.urlopen(sys.argv[1], context=ssl._create_unverified_context(), timeout=3).status)" $Url 2>$null
        if ($LASTEXITCODE -eq 0 -and [int]$pythonStatus -eq 200) { return $true }
      }
    } else {
      try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
        if ($response.StatusCode -eq 200) { return $true }
      } catch {
        # Service is still starting.
      }
    }
    Start-Sleep -Milliseconds 500
  }
  return $false
}

function Start-NativeProcess {
  param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$FilePath,
    [string[]]$ArgumentList = @(),
    [string]$WorkingDirectory = $NativeRoot
  )
  New-Item -ItemType Directory -Path $NativePidDir, $NativeLogDir, $NativeTemp -Force | Out-Null
  $pidPath = Join-Path $NativePidDir "$Name.pid"
  if (Test-Path -LiteralPath $pidPath) {
    $existingPid = [int](Get-Content -LiteralPath $pidPath -Raw)
    $existing = Get-Process -Id $existingPid -ErrorAction SilentlyContinue
    if ($existing) {
      return $existing
    }
    Remove-Item -LiteralPath $pidPath -Force
  }
  $stdout = Join-Path $NativeLogDir "$Name.stdout.log"
  $stderr = Join-Path $NativeLogDir "$Name.stderr.log"
  $process = Start-Process `
    -FilePath $FilePath `
    -ArgumentList $ArgumentList `
    -WorkingDirectory $WorkingDirectory `
    -RedirectStandardOutput $stdout `
    -RedirectStandardError $stderr `
    -WindowStyle Hidden `
    -PassThru
  Set-Content -LiteralPath $pidPath -Value $process.Id -Encoding ascii
  return $process
}

function Stop-NativeProcess {
  param([Parameter(Mandatory = $true)][string]$Name)
  $pidPath = Join-Path $NativePidDir "$Name.pid"
  if (-not (Test-Path -LiteralPath $pidPath)) { return }
  $processId = [int](Get-Content -LiteralPath $pidPath -Raw)
  $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
  if ($process) {
    Stop-Process -Id $processId -Force
    $process.WaitForExit(5000) | Out-Null
  }
  Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
}

function Start-NativeMonitoring {
  $settings = Get-NativeSettings
  Start-NativeProcess `
    -Name "alertmanager" `
    -FilePath (Join-Path $AlertmanagerRoot "alertmanager.exe") `
    -ArgumentList @(
      "--config.file=$(Join-Path $NativeRoot 'monitoring\alertmanager.yml')",
      "--storage.path=$(Join-Path $NativeRuntime 'alertmanager')",
      "--web.listen-address=127.0.0.1:9093"
    )
  Start-NativeProcess `
    -Name "blackbox" `
    -FilePath (Join-Path $BlackboxRoot "blackbox_exporter.exe") `
    -ArgumentList @(
      "--config.file=$(Join-Path $NativeRoot 'monitoring\blackbox.yml')",
      "--web.listen-address=127.0.0.1:9115"
    )
  Start-NativeProcess `
    -Name "prometheus" `
    -FilePath (Join-Path $PrometheusRoot "prometheus.exe") `
    -ArgumentList @(
      "--config.file=$(Join-Path $NativeRoot 'monitoring\prometheus.native.yml')",
      "--storage.tsdb.path=$(Join-Path $NativeRuntime 'prometheus')",
      "--storage.tsdb.retention.time=15d",
      "--web.listen-address=127.0.0.1:9090"
    )
}

function Start-NativeObjectStore {
  param([Parameter(Mandatory = $true)][hashtable]$Settings)

  $objectRoot = Join-Path $NativeRuntime "seaweedfs"
  $configPath = Join-Path $objectRoot "s3-config.json"
  New-Item -ItemType Directory -Path $objectRoot -Force | Out-Null
  $configJson = [ordered]@{
    identities = @(
      [ordered]@{
        name = "mapbp-admin"
        credentials = @(
          [ordered]@{
            accessKey = $Settings["SEAWEED_ACCESS_KEY"]
            secretKey = $Settings["SEAWEED_SECRET_KEY"]
          }
        )
        actions = @("Admin", "Read", "List", "Tagging", "Write")
      }
    )
  } | ConvertTo-Json -Depth 8
  [System.IO.File]::WriteAllText(
    $configPath,
    $configJson,
    [System.Text.UTF8Encoding]::new($false)
  )

  Start-NativeProcess `
    -Name "seaweedfs" `
    -FilePath (Join-Path $SeaweedRoot "weed.exe") `
    -ArgumentList @(
      "server",
      "-dir=$objectRoot",
      "-ip=127.0.0.1",
      "-ip.bind=127.0.0.1",
      "-master.port=9333",
      "-volume.port=8082",
      "-filer.port=8889",
      "-s3",
      "-s3.port=$($Settings['SEAWEED_S3_PORT'])",
      "-s3.config=$configPath"
    ) `
    -WorkingDirectory $SeaweedRoot | Out-Null

  if (-not (Wait-NativeHttp -Url "http://127.0.0.1:$($Settings['SEAWEED_S3_PORT'])/status" -Attempts 80)) {
    throw "SeaweedFS S3 gateway did not become ready."
  }
  $env:AWS_ACCESS_KEY_ID = $Settings["SEAWEED_ACCESS_KEY"]
  $env:AWS_SECRET_ACCESS_KEY = $Settings["SEAWEED_SECRET_KEY"]
  $env:AWS_DEFAULT_REGION = "us-east-1"
  $env:AWS_EC2_METADATA_DISABLED = "true"
  $endpoint = "http://127.0.0.1:$($Settings['SEAWEED_S3_PORT'])"
  foreach ($bucket in @("mapbp-backups", "mapbp-artifacts")) {
    $previousErrorPreference = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    & $AwsCli -m awscli --endpoint-url $endpoint s3api head-bucket --bucket $bucket *> $null
    $bucketExists = $LASTEXITCODE -eq 0
    if (-not $bucketExists) {
      & $AwsCli -m awscli --endpoint-url $endpoint s3api create-bucket --bucket $bucket
      if ($LASTEXITCODE -ne 0) {
        $ErrorActionPreference = $previousErrorPreference
        throw "Failed to create S3 bucket $bucket."
      }
    }
    $ErrorActionPreference = $previousErrorPreference
    & $AwsCli -m awscli --endpoint-url $endpoint s3api put-bucket-versioning `
      --bucket $bucket --versioning-configuration Status=Enabled
    if ($LASTEXITCODE -ne 0) {
      throw "Failed to enable versioning for S3 bucket $bucket."
    }
  }
}

function Start-NativeApplication {
  $settings = Import-NativeSettings
  $python = Join-Path $NativeRoot "backend\.venv\Scripts\python.exe"
  $api = Start-NativeProcess `
    -Name "api" `
    -FilePath $python `
    -ArgumentList @(
      "-m", "uvicorn", "app.main:app",
      "--host", "127.0.0.1",
      "--port", $settings["API_PORT"]
    ) `
    -WorkingDirectory (Join-Path $NativeRoot "backend")
  $env:MAPBP_LOCAL_ROOT = (Join-Path $NativeRoot "dist").Replace("\", "/")
  $env:MAPBP_LOCAL_API = "127.0.0.1:$($settings['API_PORT'])"
  $caddy = Start-NativeProcess `
    -Name "caddy" `
    -FilePath $CaddyExe `
    -ArgumentList @(
      "run",
      "--config", (Join-Path $NativeRoot "deploy\Caddyfile.native"),
      "--adapter", "caddyfile"
    )
  return @{ api = $api; caddy = $caddy }
}
