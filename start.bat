@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%VENV_PYTHON%" (
    echo [..] Creating virtual env...
    python -m venv .venv
)
"%VENV_PYTHON%" -m pip install -r requirements.txt --quiet

netstat -ano | findstr ":8000 " | findstr "LISTENING" >nul
if not errorlevel 1 (
    echo [..] Closing port 8000...
    for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do (
        taskkill /f /pid %%a >nul 2>&1
    )
    timeout /t 2 /nobreak >nul
)

echo [..] Starting server...
start "AI-Copilot" "%VENV_PYTHON%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
timeout /t 3 /nobreak >nul
echo === Started: http://127.0.0.1:8000 ===
start http://127.0.0.1:8000
