$ErrorActionPreference = "Stop"

$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edge)) {
  $edge = "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
}
if (-not (Test-Path $edge)) {
  throw "Microsoft Edge was not found."
}

$profile = Join-Path (Resolve-Path ".") ".browser-profile"
New-Item -ItemType Directory -Force $profile | Out-Null

Start-Process -FilePath $edge -ArgumentList @(
  "--remote-debugging-address=127.0.0.1",
  "--remote-debugging-port=9222",
  "--user-data-dir=$profile",
  "--no-first-run",
  "--window-size=1440,1000",
  "--new-window",
  "http://127.0.0.1:8000"
)

Write-Host "Edge debug browser opened at http://127.0.0.1:8000"
Write-Host "DevTools endpoint: http://127.0.0.1:9222/json/version"
