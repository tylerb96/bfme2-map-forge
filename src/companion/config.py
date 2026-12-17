"""Settings and scratch-project storage for the companion app.

Kept separate from the vendored toolkit's own `mapworkshop.config`: our
settings (install-path overrides, camera height, scratch projects) never
live inside `vendor/bfme2-map-studio/`.
"""
import json
import os
from pathlib import Path

STORE = Path(os.environ.get('BFME2_COMPANION_HOME') or Path.home() / '.bfme2-companion')
PROJECTS = STORE / 'projects'
SETTINGS_FILE = STORE / 'settings.json'

DEFAULTS = {
    # None means "use the toolkit's own mapworkshop.game.find() autodetection".
    'game_dir_override': None,
    # None means "detect the Maps folder the game is actually using" (user_maps_dir).
    'user_maps_override': None,
    # The camera's zoom-out limit written into each map (WorldInfo cameraMaxHeight);
    # None: 650 (pipeline.DEFAULT_CAMERA_HEIGHT). Stock maps store 300.
    'camera_height': None,
    # Install a newer release by itself after a countdown (the installed .exe only; see updates.py). Off unless
    # the player turns it on: by default a new version is only offered, and installs when they click Update
    # now (owner 2026-12-01: "I dont want to force an update"). A new key, so the old 'auto_update' (on by
    # default, and saved by every Save settings) doesn't carry the countdown over.
    'auto_install': False,
    # Interactive Studio Map Editor inside Forged Maps Studio. Toggle off in Settings to hide editor tools cleanly.
    'studio_editor_enabled': True,
    # GUI text & layout scaling: 'auto' adapts automatically from 1080p up to 4K displays, or an explicit percent
    # ('90', '100', '115', '130', '150', '175', '200').
    'ui_scale': 'auto',
    # Set right before launching an in-app update installer so the newly updated app pops open an in-app changelog once.
    'pending_changelog': None,
}

# BFME2 has shipped under both of these user-data folder names; which one the
# game writes to depends on the installer/launcher (an AIO install here uses
# the one without "(tm)", while the toolkit only knows the other).
_USER_DATA_NAMES = ('My Battle for Middle-earth(tm) II Files', 'My Battle for Middle-earth II Files')


def load():
    STORE.mkdir(parents=True, exist_ok=True)
    if SETTINGS_FILE.exists():
        try:
            return {**DEFAULTS, **json.loads(SETTINGS_FILE.read_text())}
        except ValueError:
            pass
    return dict(DEFAULTS)


def save(settings):
    STORE.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps({**load(), **settings}, indent=2))


def detect_user_maps():
    """The Maps folder of whichever BFME2 user-data folder the game used most
    recently (its Options.ini / Maps folder were written last)."""
    appdata = Path(os.environ.get('APPDATA', Path.home() / 'AppData' / 'Roaming'))
    best = None
    for name in _USER_DATA_NAMES:
        folder = appdata / name
        if not folder.is_dir():
            continue
        stamps = [p.stat().st_mtime for p in (folder / 'Options.ini', folder / 'Maps', folder / 'Maps' / 'MapCache.ini')
                  if p.exists()]
        stamp = max(stamps, default=0.0)
        if best is None or stamp > best[0]:
            best = (stamp, folder / 'Maps')
    return best[1] if best else None


def user_maps_dir():
    """Where generated maps are installed: the override if set, else the
    detected active folder, else the toolkit's default."""
    override = load().get('user_maps_override')
    if override:
        return Path(override)
    detected = detect_user_maps()
    if detected:
        return detected
    from mapworkshop.config import USER_MAPS
    return USER_MAPS
