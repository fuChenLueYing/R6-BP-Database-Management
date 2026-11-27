$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$settings = Get-NativeSettings
$rows = @()
foreach ($name in @("api", "caddy", "prometheus", "alertmanager", "blackbox", "redis", "seaweedfs")) {
  $pidPath = Join-Path $NativePidDir "$name.pid"
  $processId = if (Test-Path -LiteralPath $pidPath) {
    [int](Get-Content -LiteralPath $pidPath -Raw)
  } else { $null }
  $process = if ($processId) { Get-Process -Id $processId -ErrorAction SilentlyContinue } else { $null }
  $rows += [pscustomobject]@{
    Service = $name
    Pid = $processId
    Running = $null -ne $process
  }
}
$rows | Format-Table -AutoSize | Out-String

$checks = [ordered]@{
  api_ready = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['API_PORT'])/readyz" -Attempts 1
  https_ready = Wait-NativeHttp -Url "https://127.0.0.1:8443/readyz" -Attempts 1 -Insecure
  gui_ready = Wait-NativeHttp -Url "http://127.0.0.1:4176/readyz" -Attempts 1
  prometheus_ready = Wait-NativeHttp -Url "http://127.0.0.1:9090/-/ready" -Attempts 1
  alertmanager_ready = Wait-NativeHttp -Url "http://127.0.0.1:9093/-/ready" -Attempts 1
  object_store_ready = Wait-NativeHttp -Url "http://127.0.0.1:$($settings['SEAWEED_S3_PORT'])/status" -Attempts 1
}
$checks | Format-List | Out-String
