param(
  [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "b17-native-common.ps1")

$guiUrl = "http://127.0.0.1:4176/#/pre-match"
$guiReady = Wait-NativeHttp -Url "http://127.0.0.1:4176/readyz" -Attempts 1
if (-not $guiReady) {
  & (Join-Path $PSScriptRoot "b17-native-stop.ps1")
  & (Join-Path $PSScriptRoot "b17-native-start.ps1")
  if ($LASTEXITCODE -ne 0) {
    throw "Unable to start the local R6-MAPBP stack."
  }
}

$distIndex = Join-Path $NativeRoot "dist\index.html"
$sourceRoot = Join-Path $NativeRoot "src"
$latestSource = Get-ChildItem -LiteralPath $sourceRoot -Recurse -File |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1
$needsBuild = (
  -not (Test-Path -LiteralPath $distIndex) -or
  ($null -ne $latestSource -and
    $latestSource.LastWriteTime -gt (Get-Item -LiteralPath $distIndex).LastWriteTime)
)
if ($needsBuild) {
  & powershell -NoProfile -ExecutionPolicy Bypass `
    -File (Join-Path $NativeRoot "build.ps1")
  if ($LASTEXITCODE -ne 0) {
    throw "Frontend build failed."
  }
}

if (-not (Wait-NativeHttp -Url "http://127.0.0.1:4176/" -Attempts 20)) {
  throw "Local graphical interface did not become ready."
}

if ($NoLaunch) {
  Write-Output "R6-MAPBP local GUI smoke passed: http://127.0.0.1:4176/"
  exit 0
}

$profileDir = Join-Path $NativeRuntime "gui-edge-profile"
New-Item -ItemType Directory -Path $profileDir -Force | Out-Null
$edgeCandidates = @(
  (Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"),
  (Join-Path $env:ProgramFiles "Microsoft\Edge\Application\msedge.exe"),
  "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
  "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -Unique
$edge = $edgeCandidates | Select-Object -First 1
if ($edge) {
  Start-Process `
    -FilePath $edge `
    -ArgumentList @(
      "--app=$guiUrl",
      "--user-data-dir=$profileDir",
      "--no-first-run",
      "--disable-features=msEdgeSidebarV2",
      "--start-maximized"
    ) | Out-Null
} else {
  Start-Process $guiUrl
}

Write-Output "R6-MAPBP local GUI opened: $guiUrl"
