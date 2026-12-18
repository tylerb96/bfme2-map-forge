"""Getting the game engine view from inside Map Forge: the engine downloaded, checked and unpacked.

The same engine the installer's "Game engine view" choice downloads (packaging/installer.iss): OpenBFME's runtime
(Godot, the OpenBFME library and its Godot project; no game files), from this project's own GitHub release at the
fixed address below, checked against the fixed SHA-256 below before anything is unpacked. Nothing else is
downloaded, and nothing from the download runs while it is installed.

It goes into the app's data folder (%LOCALAPPDATA%\\BFME2MapCompanion\\engine), not the app's own folder: the
installer manages that one, and an update of an install made without the engine clears it. The uninstaller removes
this folder too.

install(), on a thread of its own (start()), step by step; any failure or a cancel leaves the engine that was there
before and removes the partial files:
1. download to engine-download\\<zip>.part, counting the bytes and hashing them as they come;
2. check the size and the SHA-256 against the values below;
3. unpack into a fresh folder beside the target, refusing any entry that would land outside it and any zip that
   unpacks to more than UNPACKED_MAX;
4. check the unpacked engine file by file against its manifest (the toolkit's engine_bundle.load) and the manifest
   against ENGINE_HASH;
5. put it in place of any older engine (which is removed).
"""
import hashlib
import os
import shutil
import threading
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

# The engine this version of Map Forge uses: the values of the build's dist/engine.iss (packaging/engine_archive.py
# writes it; the installer downloads the same file).
ENGINE_ID = 'a97e8c77717d'
ENGINE_HASH = 'a97e8c77717d88dcf297c2a9d344b97de0e52999d635fd525e86d3899e8cccee'   # SHA-256 of its runtime.json
ZIP_NAME = f'BFME2MapForge-Engine-{ENGINE_ID}.zip'
URL = f'https://github.com/tylerb96/bfme2-map-forge/releases/download/engine-{ENGINE_ID}/{ZIP_NAME}'
ZIP_SHA256 = 'd5eb3bee5c9926665dc385eb85be7f00e209f569355b77885101696880346277'
ZIP_SIZE = 101754106
UNPACKED_MAX = 400_000_000          # bytes; the engine unpacks to about 218 MB
SPACE_NEEDED = ZIP_SIZE + UNPACKED_MAX
USER_AGENT = 'BFME2-Map-Forge'
TIMEOUT = 30                        # seconds without data before the download gives up
CHUNK = 1 << 20


def data_root():
    """The app's data folder (as run.py's): %LOCALAPPDATA%\\BFME2MapCompanion."""
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'BFME2MapCompanion'


def target():
    """Where the engine goes: <data folder>\\engine."""
    return data_root() / 'engine'


def installed():
    """The engine folder when an engine of this version is in it (its runtime.json is the expected one), else None.
    Each file is checked against the manifest when the engine is first used (engine_view._use_bundled)."""
    manifest = target() / 'runtime.json'
    if not manifest.is_file():
        return None
    with manifest.open('rb') as stream:
        return target() if hashlib.file_digest(stream, 'sha256').hexdigest() == ENGINE_HASH else None


def outdated():
    """An engine for another version of Map Forge is in the folder (offer to update it rather than to get it)."""
    return (target() / 'runtime.json').is_file() and installed() is None


class Cancelled(Exception):
    pass


_lock = threading.Lock()
_progress = {'state': 'idle', 'done': 0, 'total': ZIP_SIZE, 'error': ''}
_cancel = threading.Event()


def progress():
    """{'state': idle | downloading | checking | unpacking | done | failed | cancelled, 'done', 'total', 'error'}."""
    with _lock:
        return dict(_progress)


def _set(**values):
    with _lock:
        _progress.update(values)


def start(before_swap=None):
    """install() on a thread of its own, unless one is running. False when one already is."""
    with _lock:
        if _progress['state'] in ('downloading', 'checking', 'unpacking'):
            return False
        _progress.update(state='downloading', done=0, total=ZIP_SIZE, error='')
    _cancel.clear()
    threading.Thread(target=install, kwargs=dict(before_swap=before_swap), name='engine-install', daemon=True).start()
    return True


def cancel():
    _cancel.set()


def install(before_swap=None):
    """Download, check, unpack and put the engine in place (the steps in this module's docstring). `before_swap`
    is called just before an older engine is replaced (the app closes it if it is running)."""
    root = data_root()
    downloads = root / 'engine-download'
    part = downloads / (ZIP_NAME + '.part')
    fresh = root / 'engine.new'
    try:
        root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(root).free < SPACE_NEEDED:
            raise RuntimeError(f'Not enough free space on the drive of {root}: the engine needs about '
                               f'{SPACE_NEEDED // 1_000_000} MB while it is installed.')
        downloads.mkdir(exist_ok=True)
        _set(state='downloading')
        _download(part)
        _set(state='checking')
        _check_zip(part)
        _set(state='unpacking')
        shutil.rmtree(fresh, ignore_errors=True)
        _unpack(part, fresh)
        _check_engine(fresh)
        if before_swap is not None:
            before_swap()
        _swap(fresh, target())
        outcome = dict(state='done')
    except Cancelled:
        outcome = dict(state='cancelled', error='')
    except Exception as error:
        outcome = dict(state='failed', error=str(error)[:400])
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(fresh, ignore_errors=True)
        try:
            downloads.rmdir()
        except OSError:
            pass
    _set(**outcome)                    # only once the partial files are gone: a new start() may follow at once


def _download(part):
    """The zip from URL to `part`; raises when it is cancelled or longer than ZIP_SIZE."""
    request = urllib.request.Request(URL, headers={'User-Agent': USER_AGENT, 'Accept': 'application/octet-stream'})
    done = 0
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response, open(part, 'wb') as out:
        while chunk := response.read(CHUNK):
            if _cancel.is_set():
                raise Cancelled()
            done += len(chunk)
            if done > ZIP_SIZE:
                raise RuntimeError('The download is larger than the engine should be; it was stopped.')
            out.write(chunk)
            _set(done=done)


def _check_zip(part):
    size = part.stat().st_size
    if size != ZIP_SIZE:
        raise RuntimeError(f'The download is {size} bytes, not the {ZIP_SIZE} expected; try again.')
    with part.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != ZIP_SHA256:
            raise RuntimeError('The download is not the expected file (its SHA-256 does not match); nothing was '
                               'installed.')


def _unpack(part, folder):
    """Every entry of the zip into `folder`: each name a plain relative path that stays inside it, the total no
    more than UNPACKED_MAX."""
    folder.mkdir(parents=True)
    inside = folder.resolve()
    with zipfile.ZipFile(part) as archive:
        entries = archive.infolist()
        if sum(entry.file_size for entry in entries) > UNPACKED_MAX:
            raise RuntimeError('The engine archive unpacks to more than it should; nothing was installed.')
        for entry in entries:
            if _cancel.is_set():
                raise Cancelled()
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (not name or '\\' in name or ':' in name or name.startswith('/')
                    or any(p in ('', '.', '..') for p in name.rstrip('/').split('/'))):
                raise RuntimeError(f'The engine archive has an unsafe entry ({name!r}); nothing was installed.')
            destination = folder.joinpath(*parts)
            if not destination.resolve().is_relative_to(inside):
                raise RuntimeError(f'The engine archive has an unsafe entry ({name!r}); nothing was installed.')
            if entry.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, open(destination, 'wb') as out:
                shutil.copyfileobj(source, out, CHUNK)


def _check_engine(folder):
    """The unpacked engine is the expected one (its manifest's SHA-256) and complete (every file it lists, by size
    and SHA-256: the toolkit's engine_bundle.load)."""
    from mapworkshop.native import engine_bundle
    with (folder / 'runtime.json').open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != ENGINE_HASH:
            raise RuntimeError('The unpacked engine is not the expected one; nothing was installed.')
    engine_bundle.load(folder)


def _swap(fresh, final):
    """`fresh` in place of `final`; an older engine there is moved aside first and removed after."""
    old = final.with_name('engine.old')
    shutil.rmtree(old, ignore_errors=True)
    if final.exists():
        final.rename(old)
    try:
        fresh.rename(final)
    except OSError:
        if old.exists() and not final.exists():
            old.rename(final)                  # the older engine back as it was
        raise
    shutil.rmtree(old, ignore_errors=True)
