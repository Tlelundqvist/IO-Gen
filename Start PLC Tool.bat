@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=.venv\Scripts\python.exe"
set "TAILWIND_CSS=plc_tool\backend\static\vendor\tailwind.css"
set "TAILWIND_CLI=node_modules\.bin\tailwindcss.cmd"
set "APP_URL=http://127.0.0.1:8000"

if not exist "%PYTHON_EXE%" (
    echo Missing %PYTHON_EXE%
    echo Create the virtual environment and install dependencies first.
    pause
    exit /b 1
)

if not exist "%TAILWIND_CSS%" (
    echo Frontend assets missing. Building bundled assets...
    if not exist "%TAILWIND_CLI%" (
        echo Missing %TAILWIND_CLI%
        echo Run npm install in the repo root first.
        pause
        exit /b 1
    )
    "%PYTHON_EXE%" build.py --build-css
    if errorlevel 1 (
        echo Failed to build frontend assets.
        pause
        exit /b 1
    )
) else (
    "%PYTHON_EXE%" build.py --offline-only
    if errorlevel 1 (
        echo Offline asset validation failed. Rebuilding bundled assets...
        if not exist "%TAILWIND_CLI%" (
            echo Missing %TAILWIND_CLI%
            echo Run npm install in the repo root first.
            pause
            exit /b 1
        )
        "%PYTHON_EXE%" build.py --build-css
        if errorlevel 1 (
            echo Failed to rebuild frontend assets.
            pause
            exit /b 1
        )
    )
)

REM Open browser after 2s (background) while server starts in foreground
start /B cmd /c "timeout /t 2 /nobreak >nul && start %APP_URL%"

echo PLC Tool starting at %APP_URL%
echo Press Ctrl+C to stop.
echo.

"%PYTHON_EXE%" -m uvicorn plc_tool.backend.main:app --host 127.0.0.1 --port 8000
pause
