$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$scanRoots = @(
  (Join-Path $root "src"),
  (Join-Path $root "backend\app"),
  (Join-Path $root "docs")
)
$patterns = @(
  "BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY",
  "AKIA[0-9A-Z]{16}",
  "ghp_[A-Za-z0-9]{30,}",
  "sk-[A-Za-z0-9]{24,}",
  "AIza[0-9A-Za-z_-]{35}"
)

foreach ($pattern in $patterns) {
  $matches = & rg -n --hidden -g "!node_modules/**" -g "!.venv/**" $pattern $scanRoots
  if ($LASTEXITCODE -eq 0) {
    throw "Potential secret pattern detected: $pattern`n$matches"
  }
  if ($LASTEXITCODE -gt 1) {
    throw "Secret scan failed for pattern: $pattern"
  }
}

$envExample = Get-Content -LiteralPath (Join-Path $root "backend\.env.example") -Raw
if ($envExample -notmatch "MAPBP_LIQUIPEDIA_API_URL=\s*(\r?\n|$)" -or
    $envExample -notmatch "MAPBP_LIQUIPEDIA_API_KEY=\s*(\r?\n|$)") {
  throw "Liquipedia URL/key placeholders must remain blank in the current phase."
}

Write-Output "Secret scan passed; Liquipedia API placeholders are blank."
$global:LASTEXITCODE = 0
