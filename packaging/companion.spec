# PyInstaller spec: builds dist/BFME2MapCompanion/BFME2MapCompanion.exe.
#
# Run on Windows from the repo root:  packaging\build_exe.bat
# (or: local\winvenv\Scripts\pyinstaller packaging\companion.spec --noconfirm)
#
# One-folder build, not one-file: a one-file .exe unpacks ~150 MB of Python,
# numpy, Shapely and Pillow into a temp folder on every launch; the folder
# build starts instantly. Distribute the whole dist\BFME2MapCompanion folder
# (zipped, or via the installer packaging\installer.iss builds).
#
# Game data is never bundled: run.py gives the toolkit a per-user workshop
# folder and the app reads the player's own BFME2 install on first run.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
VENDOR = ROOT / 'vendor' / 'bfme2-map-studio'

datas = [
    (str(ROOT / 'src' / 'companion' / 'web'), 'companion/web'),
    (str(ROOT / 'src' / 'companion' / 'biomes' / 'regions.yaml'), 'companion/biomes'),
    (str(ROOT / 'src' / 'companion' / 'biomes' / 'assets'), 'companion/biomes/assets'),
]
datas += collect_data_files('mapworkshop', excludes=['**/tests/**', '**/native/**', '**/viewer/**'])

hiddenimports = [
    'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on', 'uvicorn.logging',
]
hiddenimports += collect_submodules('companion')
hiddenimports += [m for m in collect_submodules('mapworkshop')
                  if not any(part in m for part in ('.tests', '.native', '.viewer'))]

a = Analysis(
    [str(ROOT / 'run.py')],
    pathex=[str(ROOT / 'src'), str(VENDOR / 'src')],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'IPython', 'pytest'],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='BFME2MapCompanion',
    console=True,   # the console window shows progress and any errors; closing it stops the app
    icon=None,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name='BFME2MapCompanion')
