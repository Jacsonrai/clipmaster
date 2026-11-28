@echo off
setlocal EnableDelayedExpansion

title AI YouTube Clip Selection Engine - Windows Setup ^& Launcher

echo ========================================================================
echo   AI YouTube Video Analysis ^& Clip Selection Engine (Windows Setup)
echo ========================================================================
echo.

cd /d "%~dp0"

if "%QWEN_MODEL%"=="" set "QWEN_MODEL=qwen2.5:0.5b"
if "%HOST%"=="" set "HOST=127.0.0.1"
if "%PORT%"=="" set "PORT=8000"

set "NEED_RESTART=0"

:: ------------------------------------------------------------------------
:: 1. Check winget availability
:: ------------------------------------------------------------------------
where winget >nul 2>&1
if errorlevel 1 (
    set "HAS_WINGET=0"
) else (
    set "HAS_WINGET=1"
)

:: ------------------------------------------------------------------------
:: 2. Check Python
:: ------------------------------------------------------------------------
echo [1/6] Checking Python...
set "PYTHON_CMD="
where python >nul 2>&1
if not errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=python"
    )
)
if "!PYTHON_CMD!"=="" (
    where py >nul 2>&1
    if not errorlevel 1 (
        py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON_CMD=py -3"
        )
    )
)

if "!PYTHON_CMD!"=="" (
    echo [!] Python 3.10+ not found.
    if "!HAS_WINGET!"=="1" (
        echo     Installing Python 3.11 via winget...
        winget install --id Python.Python.3.11 -e --accept-package-agreements --accept-source-agreements
        set "NEED_RESTART=1"
    ) else (
        echo [ERROR] Please install Python 3.10+ from https://www.python.org/downloads/
        echo         Make sure to check "Add Python to PATH" during installation.
        pause
        exit /b 1
    )
) else (
    for /f "delims=" %%v in ('!PYTHON_CMD! --version 2^>^&1') do echo     Found: %%v
)

:: ------------------------------------------------------------------------
:: 3. Check FFmpeg and FFprobe
:: ------------------------------------------------------------------------
echo [2/6] Checking FFmpeg and FFprobe...
set "HAS_FFMPEG=0"
where ffmpeg >nul 2>&1
if not errorlevel 1 (
    where ffprobe >nul 2>&1
    if not errorlevel 1 (
        set "HAS_FFMPEG=1"
    )
)

if "!HAS_FFMPEG!"=="0" (
    echo [!] FFmpeg / FFprobe not found on PATH.
    if "!HAS_WINGET!"=="1" (
        echo     Installing FFmpeg via winget...
        winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements
        set "NEED_RESTART=1"
    ) else (
        echo [ERROR] Please install FFmpeg from https://www.gyan.dev/ffmpeg/builds/
        echo         and add its bin folder to your System PATH.
        pause
        exit /b 1
    )
) else (
    echo     Found: FFmpeg and FFprobe
)

:: ------------------------------------------------------------------------
:: 4. Check Ollama
:: ------------------------------------------------------------------------
echo [3/6] Checking Ollama...
where ollama >nul 2>&1
if errorlevel 1 (
    echo [!] Ollama not found.
    if "!HAS_WINGET!"=="1" (
        echo     Installing Ollama via winget...
        winget install --id Ollama.Ollama -e --accept-package-agreements --accept-source-agreements
        set "NEED_RESTART=1"
    ) else (
        echo [ERROR] Please install Ollama from https://ollama.com/download/windows
        pause
        exit /b 1
    )
) else (
    for /f "delims=" %%v in ('ollama --version 2^>^&1') do echo     Found: %%v
)

:: Refresh PATH from Registry if we installed anything
if "!NEED_RESTART!"=="1" (
    echo.
    echo Refreshing environment PATH...
    for /f "tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYS_PATH=%%b"
    for /f "tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USR_PATH=%%b"
    set "PATH=!SYS_PATH!;!USR_PATH!;!PATH!"

    :: Re-verify tools after PATH refresh
    where python >nul 2>&1 && set "PYTHON_CMD=python"
    if "!PYTHON_CMD!"=="" where py >nul 2>&1 && set "PYTHON_CMD=py -3"

    where ffmpeg >nul 2>&1
    if errorlevel 1 (
        echo.
        echo [ACTION REQUIRED] New tools were installed, but Windows needs a fresh terminal to load PATH.
        echo Please close this window and run setup_and_run_windows.bat again.
        pause
        exit /b 0
    )
    where ollama >nul 2>&1
    if errorlevel 1 (
        echo.
        echo [ACTION REQUIRED] Ollama was installed, but Windows needs a fresh terminal to load PATH.
        echo Please close this window and run setup_and_run_windows.bat again.
        pause
        exit /b 0
    )
    if "!PYTHON_CMD!"=="" (
        echo.
        echo [ACTION REQUIRED] Python was installed, but Windows needs a fresh terminal to load PATH.
        echo Please close this window and run setup_and_run_windows.bat again.
        pause
        exit /b 0
    )
)

:: ------------------------------------------------------------------------
:: 5. Create Virtual Environment & Install Python Dependencies
:: ------------------------------------------------------------------------
echo [4/6] Setting up Python virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    echo     Creating .venv...
    !PYTHON_CMD! -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo     Reusing existing .venv
)

echo     Installing/verifying Python dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install Python dependencies from requirements.txt.
    pause
    exit /b 1
)

:: ------------------------------------------------------------------------
:: 6. Ensure Ollama Service is Running & Model is Downloaded
:: ------------------------------------------------------------------------
echo [5/6] Checking Ollama server and model (%QWEN_MODEL%)...
powershell -NoProfile -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 -UseBasicParsing | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo     Starting Ollama service in background...
    start "" /B ollama serve >nul 2>&1
    timeout /t 4 /nobreak >nul
)

ollama list 2>nul | findstr /I /C:"%QWEN_MODEL%" >nul 2>&1
if errorlevel 1 (
    echo     Pulling Ollama model %QWEN_MODEL% (first-time download)...
    ollama pull %QWEN_MODEL%
    if errorlevel 1 (
        echo [WARNING] Could not pull %QWEN_MODEL%. You can pull it manually with: ollama pull %QWEN_MODEL%
    )
) else (
    echo     Model %QWEN_MODEL% is ready.
)

:: ------------------------------------------------------------------------
:: 7. Launch Application
:: ------------------------------------------------------------------------
echo [6/6] Starting AI YouTube Clip Selection Engine...
echo.
echo     Web UI:       http://%HOST%:%PORT%
echo     Health Check: http://%HOST%:%PORT%/api/health
echo     Press Ctrl+C to stop the server.
echo ========================================================================
echo.

:: Open browser after a short delay in the background
start "" /B cmd /c "timeout /t 3 /nobreak >nul && start http://%HOST%:%PORT%"

".venv\Scripts\python.exe" app.py

echo.
echo Server stopped.
pause
endlocal
