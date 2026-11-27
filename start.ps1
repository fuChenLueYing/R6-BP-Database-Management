$ErrorActionPreference = "Stop"
$vite = Join-Path $PSScriptRoot "node_modules\vite\bin\vite.js"

if (-not (Test-Path -LiteralPath $vite)) {
  throw "Dependencies are missing. Run pnpm install in $PSScriptRoot first."
}

& node $vite --host 0.0.0.0 --port 4175
