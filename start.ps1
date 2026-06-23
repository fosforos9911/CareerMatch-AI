param([int]$Port = 8000, [switch]$NoBrowser)

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

Write-Host "=== AI 应用开发求职系统 ===" -ForegroundColor Cyan

# Check Python
try { $null = Get-Command "python" -ErrorAction Stop }
catch { Write-Host "[Error] Python not found"; pause; exit 1 }

# Virtual env
if (-not (Test-Path ".venv")) {
    Write-Host "[..] Creating virtual env..." -ForegroundColor Yellow
    python -m venv .venv
    if ($LASTEXITCODE) { pause; exit 1 }
}

$venvPython = Join-Path $ProjectRoot ".venv/Scripts/python.exe"
if (-not (Test-Path $venvPython)) { pause; exit 1 }

# Install deps
Write-Host "[..] Installing dependencies..." -ForegroundColor Yellow
& $venvPython -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE) { Write-Host "[Error] pip install failed"; pause; exit 1 }

# Kill existing
$existing = netstat -ano | Select-String ":$Port " | Select-String "LISTENING"
if ($existing) {
    Write-Host "[..] Closing port $Port ..." -ForegroundColor Yellow
    $existing | ForEach-Object {
        $pid = $_ -replace '.*\s+(\d+)\s*$', '$1'
        Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep 1
}

# Start server
Write-Host "[..] Starting server http://127.0.0.1:$Port ..." -ForegroundColor Yellow
$logFile = Join-Path $ProjectRoot "server.log"
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $venvPython
$psi.Arguments = "-m uvicorn app.main:app --host 0.0.0.0 --port $Port"
$psi.WorkingDirectory = $ProjectRoot
$psi.UseShellExecute = $false
$psi.CreateNoWindow = $true
$psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"
$proc = [System.Diagnostics.Process]::Start($psi)

Start-Sleep 3
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 5
    Write-Host "=== Started OK ===" -ForegroundColor Green
    Write-Host "  URL: http://127.0.0.1:$Port" -ForegroundColor Green
    if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$Port" }
} catch {
    Write-Host "  Server starting at http://127.0.0.1:$Port" -ForegroundColor Green
    if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$Port" }
}

Write-Host "Press any key to stop..."
pause
$proc.Kill()
