# Running and building

## Just use it
Double-click **`Launch BFME2 Map Forge.bat`** in the repo root. The first run creates
`local\winvenv` and installs the app's packages (a few minutes, once); then the
app opens in its own window. Or run **`dist\BFME2MapForge\BFME2MapForge.exe`**.

The .exe has no console: the interface is shown in a native window (pywebview over the Edge
WebView2 runtime that ships with Windows 10/11), and anything the app prints goes to
`%LOCALAPPDATA%\BFME2MapCompanion\companion.log`.

On first start the app finds BFME2 (registry, usual folders, `C:\BFME2`) and reads its
game data automatically; if it can't, the page shows a Set up box for the folder.
Maps install into whichever `My Battle for Middle-earth(tm) II Files` / `My Battle for
Middle-earth II Files` folder the game used most recently.

## Build the .exe (and installer)
`packaging\build_exe.bat` builds `dist\BFME2MapForge\BFME2MapForge.exe`
(one-folder PyInstaller build, ~85 MB). If Inno Setup 6 is installed
(`winget install JRSoftware.InnoSetup`) it also builds `dist\BFME2MapForge-<version>-Setup.exe` (the version from installer.iss)
from `packaging\installer.iss`. Ship the folder (zipped) or the setup exe.

The frozen app keeps its data in `%LOCALAPPDATA%\BFME2MapCompanion` (a toolkit
workshop folder with the extracted game data, settings and scratch projects).
Game data is never bundled: each player's own install is read on first run.
