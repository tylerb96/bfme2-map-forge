"""Double-click entry point: starts the local server and opens your browser.

Used three ways:
- `python run.py` from a checkout (Launch BFME2 Map Companion.bat does this);
- as the PyInstaller target for BFME2MapCompanion.exe (packaging/companion.spec);
- `python run.py --check` to verify the install without starting the server;
- `python run.py --setup-only` to find the game and read its data, then exit (Setup.bat).

The vendored toolkit (mapworkshop) finds its working folder by walking up
from its own source to a checkout's pyproject.toml. Inside a frozen .exe
there is no checkout, so the app gives it a per-user workshop folder
(%LOCALAPPDATA%\\BFME2MapCompanion\\workshop) holding a stub pyproject.toml,
its config.toml and the game data extracted by Set up. That has to happen
before anything imports mapworkshop.
"""
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

HOST = '127.0.0.1'
PORT = int(os.environ.get('BFME2_COMPANION_PORT', '8420'))
FROZEN = getattr(sys, 'frozen', False)


def _prepare_paths():
    if FROZEN:
        base = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'BFME2MapCompanion'
        workshop = base / 'workshop'
        workshop.mkdir(parents=True, exist_ok=True)
        stub = workshop / 'pyproject.toml'
        if not stub.exists():
            stub.write_text('[project]\nname = "bfme2-map-workshop"\nversion = "0"\n', encoding='utf-8')
        os.environ.setdefault('MAP_WORKSHOP_ROOT', str(workshop))
        os.environ.setdefault('BFME2_COMPANION_HOME', str(base))
        return
    root = Path(__file__).resolve().parent
    vendor = root / 'vendor' / 'bfme2-map-studio'
    for path in (root / 'src', vendor / 'src', vendor):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def _auto_setup():
    """First run: if the game can be found but its data hasn't been read,
    read it now (a minute or so) so the first Create just works."""
    try:
        from mapworkshop import game
        found = game.find()
        if not found:
            for guess in (Path('C:/BFME2'), Path('C:/Program Files (x86)/EA Games/The Battle for Middle-earth II'),
                          Path('C:/Program Files/EA Games/The Battle for Middle-earth II')):
                if game.is_game(guess):
                    found = guess
                    break
        if found and not game.extracted(found):
            print(f'First run: reading game data from {found} (about a minute)...', flush=True)
            game.setup(found, progress=lambda *a: None)
            print('Game data ready.', flush=True)
    except Exception as error:
        print(f'Automatic setup skipped ({error}) - use the Set up box in the browser.', flush=True)


def _open_browser_when_ready():
    import urllib.request
    url = f'http://{HOST}:{PORT}/'
    for _ in range(300):
        try:
            urllib.request.urlopen(url, timeout=0.5)
            break
        except Exception:
            time.sleep(0.2)
    webbrowser.open(url)


def main():
    _prepare_paths()
    if '--check' in sys.argv:
        import companion.app  # noqa: F401 - import check only
        from mapworkshop import game
        found = game.find()
        print('OK: app imports; game', found, 'data ready' if found and game.extracted(found) else 'data NOT ready')
        return
    _auto_setup()
    if '--setup-only' in sys.argv:
        # Setup.bat: find the game and read its data, then stop. Exit code 0
        # only if the data is ready, so the script knows to ask for the folder.
        from mapworkshop import game
        found = game.find()
        ready = bool(found) and game.extracted(found)
        print(f'Game: {found or "not found"}; data {"ready" if ready else "NOT ready"}', flush=True)
        sys.exit(0 if ready else 3)
    import uvicorn
    from companion.app import app

    if '--no-browser' not in sys.argv:
        threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    print(f'BFME2 Map Companion running at http://{HOST}:{PORT} - your browser will open automatically.', flush=True)
    print('Close this window (or press Ctrl+C) to stop it.', flush=True)
    uvicorn.run(app, host=HOST, port=PORT, log_level='warning')


if __name__ == '__main__':
    main()
