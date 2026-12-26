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

### The compiled kernels
`build_exe.bat` first runs `tools\build_kernels.py`, which compiles `src/companion/generation/kernels.c` (noise, blur,
distances) to `kernels.dll` with the toolkit's llvm-mingw, or a clang or gcc on the PATH; the spec packs it with the app.
With no compiler the build goes on without it: the same maps, more slowly. A release should have it: check that
`dist\BFME2MapForge\_internal\companion\generation\kernels.dll` is there.

### The game engine view's engine (its own download)
`build_exe.bat` also runs `packaging\engine_archive.py`: it exports the OpenBFME runtime built in the
toolkit (Godot, the OpenBFME library and its Godot project - no game files) to `dist\engine`, packs it as
`dist\BFME2MapForge-Engine-<id>.zip` (made the same way every time, so the same engine gives the same
bytes) and writes `dist\engine.iss`, from which the installer offers **Game engine view**: it downloads the
zip from the GitHub release `engine-<id>`, checks its SHA-256, and unpacks it into `{app}\engine` - only
when the engine isn't installed already at that id. `<id>` is the first 12 hex of the SHA-256 of the
engine's `runtime.json` (its manifest of every file and hash).

So before publishing an app release whose `engine.iss` names an id not yet on GitHub, publish the engine
first, as a **pre-release** (so the app's update check, which reads the latest release, never takes it
for an app version):

    gh release create engine-<id> dist\BFME2MapForge-Engine-<id>.zip --prerelease --title "Game engine view engine <id>" --notes "..."

Releases whose engine is unchanged reuse it. Without a built engine on the build machine the installer is
made without the engine choice.

The frozen app keeps its data in `%LOCALAPPDATA%\BFME2MapCompanion` (a toolkit
workshop folder with the extracted game data, settings and scratch projects).
Game data is never bundled: each player's own install is read on first run.
