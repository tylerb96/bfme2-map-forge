@echo off
rem Builds dist\BFME2MapCompanion\BFME2MapCompanion.exe (and an installer if Inno Setup is installed).
setlocal
cd /d "%~dp0\.."
set "PY=local\winvenv\Scripts\python.exe"
if not exist "%PY%" (
    py -3 -m venv local\winvenv || python -m venv local\winvenv
    "%PY%" -m pip install --quiet -e . -e vendor\bfme2-map-studio
)
"%PY%" -m pip install --quiet pyinstaller
"%PY%" -m PyInstaller packaging\companion.spec --noconfirm --distpath dist --workpath local\build-exe || exit /b 1
rem Inno Setup installs per-machine (Program Files) or per-user (winget's default: %LOCALAPPDATA%\Programs).
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" ("%ISCC%" packaging\installer.iss || exit /b 1) else (echo Inno Setup not found - skipping the installer.)
echo.
echo Built: dist\BFME2MapCompanion\BFME2MapCompanion.exe
