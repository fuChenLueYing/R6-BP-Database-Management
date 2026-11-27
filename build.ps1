$ErrorActionPreference = "Stop"
$tsc = Join-Path $PSScriptRoot "node_modules\typescript\bin\tsc"
$vite = Join-Path $PSScriptRoot "node_modules\vite\bin\vite.js"

if (-not (Test-Path Env:VITE_API_BASE_URL)) {
  $env:VITE_API_BASE_URL = "/"
}

& node $tsc -b --pretty false
if ($LASTEXITCODE -ne 0) {
  exit $LASTEXITCODE
}

& node $vite build
exit $LASTEXITCODE
