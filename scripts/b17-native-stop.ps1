$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

foreach ($name in @("caddy", "api", "prometheus", "blackbox", "alertmanager", "redis", "seaweedfs")) {
  Stop-NativeProcess -Name $name
}

& (Join-Path $PostgresBin "pg_ctl.exe") -D $PostgresData status *> $null
if ($LASTEXITCODE -eq 0) {
  & (Join-Path $PostgresBin "pg_ctl.exe") -D $PostgresData -m fast -w stop
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Write-Output "Native B17 stack stopped."
