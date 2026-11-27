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

$scanFiles = foreach ($scanRoot in $scanRoots) {
  if (-not (Test-Path -LiteralPath $scanRoot)) {
    throw "Secret scan root does not exist: $scanRoot"
  }
  Get-ChildItem -LiteralPath $scanRoot -File -Recurse | Where-Object {
    $_.FullName -notmatch "[\\/](node_modules|\.venv)[\\/]"
  }
}

foreach ($pattern in $patterns) {
  $matches = $scanFiles | Select-String -Pattern $pattern
  if ($matches) {
    $rendered = $matches | ForEach-Object {
      "$($_.Path):$($_.LineNumber):$($_.Line)"
    }
    throw "Potential secret pattern detected: $pattern`n$($rendered -join "`n")"
  }
}

$envExample = Get-Content -LiteralPath (Join-Path $root "backend\.env.example") -Raw
if ($envExample -notmatch "MAPBP_LIQUIPEDIA_API_URL=\s*(\r?\n|$)" -or
    $envExample -notmatch "MAPBP_LIQUIPEDIA_API_KEY=\s*(\r?\n|$)") {
  throw "Liquipedia URL/key placeholders must remain blank in the current phase."
}

Write-Output "Secret scan passed; Liquipedia API placeholders are blank."
