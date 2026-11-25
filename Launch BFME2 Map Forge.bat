@echo off
rem Double-click to start BFME2 Map Forge: it opens in its own window.
rem First run creates a private Python environment (local\winvenv) and installs
rem what the app needs - that takes a few minutes once; later starts are quick.
setlocal
cd /d "%~dp0"
set "PY=local\winvenv\Scripts\python.exe"
if not exist "%PY%" (
    echo Setting up the app for the first time - this takes a few minutes...
    where py >nul 2>nul && (py -3 -m venv local\winvenv) || (python -m venv local\winvenv)
    if not exist "%PY%" (
        echo Could not create a Python environment. Install Python 3.11+ from python.org
        echo ^(tick "Add python.exe to PATH"^) and run this again.
        pause
        exit /b 1
    )
    "%PY%" -m pip install --quiet --upgrade pip
    "%PY%" -m pip install --quiet -e . -e vendor\bfme2-map-studio
)
rem A checkout updated since the environment was made may need new packages.
"%PY%" -c "import webview, markdown" 2>nul || "%PY%" -m pip install --quiet -e . -e vendor\bfme2-map-studio
"%PY%" run.py
if errorlevel 1 pause
