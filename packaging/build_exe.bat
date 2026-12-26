@echo off
rem Builds dist\BFME2MapForge\BFME2MapForge.exe (and an installer if Inno Setup is installed).
setlocal
cd /d "%~dp0\.."
set "PY=local\winvenv\Scripts\python.exe"
if not exist "%PY%" (
    py -3 -m venv local\winvenv || python -m venv local\winvenv
    "%PY%" -m pip install --quiet -e . -e vendor\bfme2-map-studio
)
"%PY%" -m pip install --quiet pyinstaller
rem The generator's heaviest arithmetic, compiled (17 KB): the same maps in less time. The app works without it.
"%PY%" tools\build_kernels.py || echo The kernels are not compiled here - this build makes maps more slowly.
"%PY%" -m PyInstaller packaging\companion.spec --noconfirm --distpath dist --workpath local\build-exe || exit /b 1
rem Inno Setup installs per-machine (Program Files) or per-user (winget's default: %LOCALAPPDATA%\Programs).
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
rem The game engine view's engine, its own download (packaging\engine_archive.py): dist\engine.iss tells the
rem installer which engine to fetch. Without a built engine here the installer is made without that choice.
"%PY%" packaging\engine_archive.py || (del /q dist\engine.iss 2>nul & echo The OpenBFME engine is not built here - the installer is made without the game engine view.)
if exist "%ISCC%" ("%ISCC%" packaging\installer.iss || exit /b 1) else (echo Inno Setup not found - skipping the installer.)
echo.
echo Built: dist\BFME2MapForge\BFME2MapForge.exe
