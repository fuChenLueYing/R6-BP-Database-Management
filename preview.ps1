$ErrorActionPreference = "Stop"
$vite = Join-Path $PSScriptRoot "node_modules\vite\bin\vite.js"

if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot "dist"))) {
  throw "Production bundle is missing. Run .\build.ps1 first."
}

& node $vite preview --host 0.0.0.0 --port 4175
