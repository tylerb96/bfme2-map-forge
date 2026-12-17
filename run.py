"""Double-click entry point: the app in its own window.

The interface is the same web page as ever, served by a small local server,
but shown in a native window (pywebview over Windows' Edge WebView2) - no
browser tab and, in the .exe, no console. Closing the window stops the app.

Used these ways:
- `python run.py` from a checkout (Launch BFME2 Map Forge.bat does this);
- as the PyInstaller target for BFME2MapForge.exe (packaging/companion.spec);
- `python run.py --browser` for the old behaviour: serve and open a browser tab;
- `python run.py --no-browser` to only serve (for development);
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
TITLE = 'BFME2 Map Forge'          # the window's title adds the version (_title), once the paths are set up


def _home():
    return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'BFME2MapCompanion'


def _quiet_streams():
    """A windowed .exe has no console: Python's stdout/stderr are None, and
    anything that prints (uvicorn's logging, setup progress) would crash.
    Send it all to a log file instead."""
    if sys.stdout is None or sys.stderr is None:
        _home().mkdir(parents=True, exist_ok=True)
        log = open(_home() / 'companion.log', 'a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def _title():
    try:
        from companion import __version__
        return f'{TITLE} {__version__}'
    except ImportError:
        return TITLE


def _free_port(preferred):
    """The usual port, or any free one if another copy (or program) has it."""
    import socket
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((HOST, port))
                return probe.getsockname()[1]
            except OSError:
                continue
    return preferred


def _prepare_paths():
    if FROZEN:
        base = _home()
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


def _wait_until_up(url, seconds=60):
    import urllib.request
    for _ in range(int(seconds / .2)):
        try:
            urllib.request.urlopen(url, timeout=0.5)
            return True
        except Exception:
            time.sleep(0.2)
    return False


def _open_browser_when_ready(url):
    if _wait_until_up(url):
        webbrowser.open(url)


SPLASH = """<!doctype html><html><head><meta charset="utf-8"><style>
body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;flex-direction:column;
background:#15130f;color:#e9dfc7;font:16px Georgia,serif}
h1{font-weight:normal;letter-spacing:.06em;color:#d8b35a;margin:0 0 .6em}
p{opacity:.75;margin:.3em}</style></head><body>
<h1>BFME2 Map Forge</h1><p>Starting&hellip;</p><p style="font-size:13px">%s</p></body></html>"""

FULLSCREEN_KEY = ("document.addEventListener('keydown', function (e) { if (e.key === 'F11') { "
                  "e.preventDefault(); if (window.pywebview) window.pywebview.api.fullscreen(); } });")


def _needs_setup():
    try:
        from mapworkshop import game
        found = game.find()
        return not (found and game.extracted(found))
    except Exception:
        return True


def _run_window(port):
    """The app in its own maximized window; F11 toggles full screen. The
    server and (on first run) reading the game data happen behind a short
    splash, and closing the window ends everything."""
    import uvicorn
    import webview

    url = f'http://{HOST}:{port}/'
    note = 'First run: reading your BFME2 game data - about a minute.' if _needs_setup() else ''

    class Api:
        """Calls the page makes into the app window (window.pywebview.api)."""
        def fullscreen(self):
            window.toggle_fullscreen()

        def export_map(self, project_id, name=None):
            """Export a forged map: the web view inside the window doesn't
            download files, so ask where to save the .zip (Downloads first).
            Returns {'path'} or {'error'}, or None if the player cancelled."""
            try:
                from companion.app import export_zip
                filename, data = export_zip(project_id, name)
                downloads = Path.home() / 'Downloads'
                chosen = window.create_file_dialog(webview.SAVE_DIALOG,
                                                   directory=str(downloads if downloads.is_dir() else Path.home()),
                                                   save_filename=filename, file_types=('Zip file (*.zip)',))
                if not chosen:
                    return None
                path = chosen if isinstance(chosen, str) else chosen[0]
                if not path.lower().endswith('.zip'):
                    path += '.zip'
                Path(path).write_bytes(data)
                return {'path': path}
            except Exception as error:                      # shown to the player as is
                return {'error': str(getattr(error, 'detail', error))}

        def export_maps(self, folders):
            """The map manager's Export: several installed maps as one .zip,
            saved where the player chooses. {'path'} / {'error'} / None."""
            try:
                from companion import config, maps_library
                filename, data = maps_library.export_many(config.user_maps_dir(), list(folders))
                downloads = Path.home() / 'Downloads'
                chosen = window.create_file_dialog(webview.SAVE_DIALOG,
                                                   directory=str(downloads if downloads.is_dir() else Path.home()),
                                                   save_filename=filename, file_types=('Zip file (*.zip)',))
                if not chosen:
                    return None
                path = chosen if isinstance(chosen, str) else chosen[0]
                if not path.lower().endswith('.zip'):
                    path += '.zip'
                Path(path).write_bytes(data)
                return {'path': path}
            except Exception as error:                      # shown to the player as is
                return {'error': str(getattr(error, 'detail', error))}

        def show_in_folder(self, path):
            """Open Explorer at a file, selected."""
            import subprocess
            subprocess.Popen(['explorer', '/select,', os.path.normpath(path)])

    window = webview.create_window(_title(), html=SPLASH % note, js_api=Api(), maximized=True,
                                   min_size=(1100, 700), background_color='#15130f')

    def start():
        _auto_setup()
        from companion.app import app
        server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level='warning'))
        threading.Thread(target=server.run, daemon=True).start()
        if _wait_until_up(url):
            window.load_url(url)
        else:
            window.load_html(SPLASH % ('The app could not start - see companion.log in '
                                       '%LOCALAPPDATA%\\BFME2MapCompanion.'))

    window.events.loaded += lambda: window.evaluate_js(FULLSCREEN_KEY)
    webview.start(start, storage_path=str(_home() / 'webview'))


def main():
    """Start the app: by default the server plus its own window (pywebview);
    --browser / --no-browser for a tab or the server alone; --check and
    --setup-only for the setup scripts."""
    _quiet_streams()
    _prepare_paths()
    if '--check' in sys.argv:
        import companion.app  # noqa: F401 - import check only
        from mapworkshop import game
        found = game.find()
        print('OK: app imports; game', found, 'data ready' if found and game.extracted(found) else 'data NOT ready')
        return
    if '--setup-only' in sys.argv:
        _auto_setup()
        # Setup.bat: find the game and read its data, then stop. Exit code 0
        # only if the data is ready, so the script knows to ask for the folder.
        from mapworkshop import game
        found = game.find()
        ready = bool(found) and game.extracted(found)
        print(f'Game: {found or "not found"}; data {"ready" if ready else "NOT ready"}', flush=True)
        sys.exit(0 if ready else 3)
    port = _free_port(PORT)
    if '--browser' not in sys.argv and '--no-browser' not in sys.argv:
        try:
            import webview  # noqa: F401
        except ImportError:
            print('pywebview is not installed - opening in your browser instead.', flush=True)
        else:
            _run_window(port)
            return
    _auto_setup()
    import uvicorn
    from companion.app import app

    url = f'http://{HOST}:{port}/'
    if '--no-browser' not in sys.argv:
        threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()
    print(f'BFME2 Map Forge running at {url} - your browser will open automatically.', flush=True)
    print('Close this window (or press Ctrl+C) to stop it.', flush=True)
    uvicorn.run(app, host=HOST, port=port, log_level='warning')


if __name__ == '__main__':
    # The app compresses map files in a worker process (app._pack_in_worker);
    # in the frozen .exe that worker is this program started again, and this
    # call turns it into the worker instead of a second app.
    import multiprocessing
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == '--engine-view':
        # The game engine view's picture job (companion.engine_view): in the installed app it is this program
        # started again with --engine-view, not a second app.
        _quiet_streams()
        _prepare_paths()
        from companion import engine_view
        engine_view.main(sys.argv[2:])
        sys.exit(0)
    main()
