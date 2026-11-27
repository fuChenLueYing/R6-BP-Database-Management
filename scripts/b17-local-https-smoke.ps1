$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$caddy = Join-Path $root ".tools\caddy-2.8.4\caddy.exe"
$evidenceDir = Join-Path $root "artifacts\acceptance\B17\tls"
$stdout = Join-Path $evidenceDir "caddy.stdout.log"
$stderr = Join-Path $evidenceDir "caddy.stderr.log"

if (-not (Test-Path -LiteralPath $caddy)) {
  throw "Portable Caddy is missing: $caddy"
}
if (-not (Test-Path -LiteralPath (Join-Path $root "dist\index.html"))) {
  throw "Production frontend build is missing. Run .\build.ps1 first."
}

New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null
$env:MAPBP_LOCAL_ROOT = (Join-Path $root "dist").Replace("\", "/")
$env:MAPBP_LOCAL_API = if ($env:MAPBP_B17_API_ADDRESS) {
  $env:MAPBP_B17_API_ADDRESS
} else {
  "127.0.0.1:8002"
}

& $caddy validate --config (Join-Path $root "deploy\Caddyfile.local") --adapter caddyfile
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$process = Start-Process `
  -FilePath $caddy `
  -ArgumentList @(
    "run",
    "--config", (Join-Path $root "deploy\Caddyfile.local"),
    "--adapter", "caddyfile"
  ) `
  -WorkingDirectory $root `
  -RedirectStandardOutput $stdout `
  -RedirectStandardError $stderr `
  -WindowStyle Hidden `
  -PassThru

try {
  function Invoke-InsecureHttp {
    param(
      [Parameter(Mandatory = $true)]
      [string]$Url,
      [Parameter(Mandatory = $true)]
      [string]$OutputPath
    )
    $status = & curl.exe `
      --insecure `
      --silent `
      --show-error `
      --max-time 10 `
      --output $OutputPath `
      --write-out "%{http_code}" `
      $Url
    if ($LASTEXITCODE -ne 0) {
      throw "curl.exe failed for $Url"
    }
    return [pscustomobject]@{
      StatusCode = [int]$status
      Body = Get-Content -LiteralPath $OutputPath -Raw
    }
  }

  $ready = $false
  for ($attempt = 0; $attempt -lt 60; $attempt += 1) {
    try {
      $probe = Invoke-InsecureHttp `
        -Url "https://127.0.0.1:8443/readyz" `
        -OutputPath (Join-Path $evidenceDir "readyz.body.json")
      if ($probe.StatusCode -eq 200) {
        $ready = $true
        break
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  if (-not $ready) {
    throw "Caddy HTTPS listener did not become ready."
  }

  $page = Invoke-InsecureHttp `
    -Url "https://127.0.0.1:8443/" `
    -OutputPath (Join-Path $evidenceDir "index.html")
  $metrics = Invoke-InsecureHttp `
    -Url "https://127.0.0.1:8443/metrics/prometheus" `
    -OutputPath (Join-Path $evidenceDir "metrics.prom")
  if ($page.StatusCode -ne 200 -or $metrics.StatusCode -ne 200) {
    throw "HTTPS proxy smoke failed."
  }
  if ($metrics.Body -notmatch "mapbp_http_requests_total") {
    throw "Prometheus metrics were not available through HTTPS."
  }

  $report = [ordered]@{
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    caddy_version = (& $caddy version | Select-Object -First 1)
    url = "https://127.0.0.1:8443/"
    page_status = $page.StatusCode
    ready_status = $probe.StatusCode
    metrics_status = $metrics.StatusCode
    metrics_visible = $true
    tls_internal_ca = $true
    passed = $true
  }
  $report | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath (Join-Path $evidenceDir "https-smoke.json") -Encoding utf8
  Write-Output "HTTPS reverse-proxy smoke passed."
} finally {
  if ($process -and -not $process.HasExited) {
    Stop-Process -Id $process.Id -Force
    $process.WaitForExit()
  }
}
