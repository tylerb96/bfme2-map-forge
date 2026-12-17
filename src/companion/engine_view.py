"""The game view: pictures of a forged map as the game engine draws it.

The pictures come from the toolkit's Godot viewer on OpenBFME's library
(mapworkshop.render.godot), which reads the game's own models, textures and
water from RotWK 2.01 (with BFME2 1.06 files). It runs off-screen on a hidden
desktop. The map is copied into OpenBFME's own user maps folder (inside the
toolkit's local/openbfme) and removed again: never into the game's folders,
and Map Forge never installs, patches or downloads game files.

Never in the way: the app starts a job only after a map is forged and shown
(start()), in a separate process at below-normal priority; a newer map stops
the running job. The job writes its pictures and a status.json into the
project's `engine/` folder as it goes, so the page shows a spinner, then the
pictures, and a map reopened later shows them at once.

    python -m companion.engine_view <map file> <out folder>     (the job itself)
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

SIZE = (1280, 800)
FOLDER = 'engine'
_job = {'proc': None, 'dir': None}
_lock = threading.Lock()


def status():
    """Whether the game view can be made here: {'state': 'ready' | 'setup' | 'unavailable', 'reason', 'guide'}.
    'setup': the engine isn't built, or the RotWK 2.01 files it reads aren't found; the guide says what to do."""
    if os.environ.get('BFME2_COMPANION_ENGINE') == 'off':      # tests, or a player who doesn't want it
        return dict(state='unavailable', reason='The game view is switched off.', guide=[])
    # RotWK 2.01 first: it is what a player can act on (owner 2026-11-29: "the tab can just show a message
    # about how it needs 2.01 RotWK installed for game engine view if it's missing").
    if rotwk_install() is None:
        return dict(state='setup', reason='The game view needs The Rise of the Witch-king (patch 2.01) installed.',
                    guide=ROTWK_GUIDE)
    if getattr(sys, 'frozen', False):
        return dict(state='unavailable', reason='The game view is coming as an optional add-on in a later version.',
                    guide=["It will show the map with the game engine's own models and water. Meanwhile the 3D tab "
                           'shows the map in 3D, and the Plan shows everything on it.'])
    try:
        from mapworkshop.native import openbfme
    except Exception as error:          # a release build without the toolkit's engine
        return dict(state='unavailable', reason=f'The game view is not part of this build ({error.__class__.__name__}).',
                    guide=[])
    try:
        built = openbfme.is_built()
    except Exception:
        built = False
    if not built:
        return dict(state='setup', reason='The game view engine (OpenBFME) is not set up on this computer.',
                    guide=['The game view is optional: maps, the plan, the minimap and the 3D tab work without it.',
                           'In a development checkout, build it once with the toolkit (about 24 minutes, 7 GB).'])
    try:
        openbfme.user_maps()            # reads the RotWK files' gi.dat: proves the RotWK 2.01 files were found
    except Exception:
        return dict(state='setup', reason='The Rise of the Witch-king (patch 2.01) files were not found.',
                    guide=ROTWK_GUIDE)
    return dict(state='ready', reason='', guide=[])


def rotwk_install():
    """Where The Rise of the Witch-king is installed, or None: ROTWK_INSTALL, else the path the game's own
    installer recorded in the registry (READ only - Map Forge never writes the registry or the game).
    Found means its folder holds the game (lotrbfme2ep1.exe); the patch level isn't checked here."""
    candidates = [os.environ.get('ROTWK_INSTALL')]
    try:
        import winreg
        for root, key in ((winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Electronic Arts\Electronic Arts\The Lord of the Rings, The Rise of the Witch-king'),
                          (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Electronic Arts\Electronic Arts\The Lord of the Rings, The Rise of the Witch-king')):
            try:
                with winreg.OpenKey(root, key) as k:
                    candidates.append(winreg.QueryValueEx(k, 'InstallPath')[0])
            except OSError:
                pass
    except ImportError:
        pass
    for c in candidates:
        if c and (Path(c) / 'lotrbfme2ep1.exe').is_file():
            return Path(c)
    return None


# Kept in one place so it can be updated. Map Forge never installs or patches the game itself.
ROTWK_GUIDE = [
    'The game view draws the map with the game\'s own models and textures, read from The Rise of the '
    'Witch-king at patch 2.01 (and the BFME2 1.06 files a BFME2 1.09 install still has). Only the game view '
    'needs them - maps, the plan, the minimap and the 3D tab work without.',
    'Install The Rise of the Witch-king and patch it to 2.01 - the community launchers (for example the '
    'BFME Workshop launcher, or the T3A:Online launcher) install and patch it for you.',
    'Then press "Check again". Map Forge only reads those files; it never changes the game\'s folders.',
]


def folder(project_dir):
    return Path(project_dir) / FOLDER


def read(project_dir):
    """The job's status for a project: {state: 'none'|'working'|'done'|'failed', done, total, seconds, shots, error}."""
    path = folder(project_dir) / 'status.json'
    if not path.is_file():
        return dict(state='none', done=0, total=0, shots=[])
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(state='working', done=0, total=0, shots=[])
    if data.get('state') == 'working' and not _running(project_dir):
        data['state'] = 'failed' if not data.get('shots') else 'done'       # the job died (app closed, or stopped)
    return data


def _running(project_dir):
    with _lock:
        p = _job['proc']
        return p is not None and p.poll() is None and _job['dir'] == str(project_dir)


def start(project_dir, map_path):
    """Start the game view job for a forged map (stopping any other), unless its pictures are already made."""
    if status()['state'] != 'ready':
        return False
    done = read(project_dir)
    if done.get('state') == 'done' and done.get('shots'):
        return False
    stop()
    out = folder(project_dir)
    out.mkdir(parents=True, exist_ok=True)
    _write(out, dict(state='working', done=0, total=0, shots=[], started=time.time()))
    flags = 0
    if os.name == 'nt':
        flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    args = [sys.executable, '-m', 'companion.engine_view', str(map_path), str(out)]
    if getattr(sys, 'frozen', False):
        return False                    # a packaged build has no engine (the optional add-on, 1.0)
    with _lock:
        _job['proc'] = subprocess.Popen(args, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        cwd=str(Path(__file__).resolve().parents[2]))
        _job['dir'] = str(project_dir)
    return True


def stop():
    """Stop the running job and the viewer it started."""
    with _lock:
        p, _job['proc'], _job['dir'] = _job['proc'], None, None
    if p is not None and p.poll() is None:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True)
        else:
            p.kill()


def _write(out, data):
    tmp = out / 'status.tmp'
    tmp.write_text(json.dumps(data), encoding='utf-8')
    tmp.replace(out / 'status.json')


def shots_for(map_path):
    """The pictures to take, in the order they appear: [(group, [(name, caption, view)])]. The overview and a low
    view first (one run, the quickest to the first picture), then the map from each side, then each base."""
    from mapworkshop.formats.map import Map
    from mapworkshop.render import godot
    from mapworkshop.render.camera import parse_view
    m = Map(Path(map_path).read_bytes())
    starts = [(s['x'], s['y']) for s in godot.starting_positions(m)]
    try:
        w_, h_ = godot.Surface(m).playable
        ex, ey = float(w_), float(h_)           # world units
    except Exception:
        xs, ys = [s[0] for s in starts] or [2500.0], [s[1] for s in starts] or [2500.0]
        ex, ey = max(xs) + min(xs), max(ys) + min(ys)
    cx, cy = ex / 2, ey / 2
    span = max(ex, ey)

    def view(*words):
        return parse_view(list(words))
    first = [('overview', 'Overview', view(f'target={cx:.0f},{cy:.0f}', f'distance={span * 1.0:.0f}', 'elevation=58',
                                           'heading=0')),
             ('low', 'Across the map', view(f'target={cx:.0f},{cy:.0f}', f'distance={span * .5:.0f}', 'elevation=20',
                                            'heading=25'))]
    # A ring round the whole map, a side at a time (owner 2026-11-29: "a few snapshots of the map from
    # different angles and elevations").
    ring = [(f'side{k + 1}', caption, view(f'target={cx:.0f},{cy:.0f}', f'distance={span * .8:.0f}',
                                           f'elevation={elev}', f'heading={heading}'))
            for k, (caption, heading, elev) in enumerate((('From the south', 0, 34), ('From the east', 90, 28),
                                                          ('From the north', 180, 34), ('From the west', 270, 28)))]
    bases = [(f'base{i + 1}', f'Base {i + 1}', view(f'target={x:.0f},{y:.0f}', 'distance=1500', 'elevation=38',
                                                     f'heading={(i * 47) % 360}'))
             for i, (x, y) in enumerate(starts)]
    return [first, ring] + ([bases] if bases else [])


def run(map_path, out):
    """The job: take the shots group by group, updating status.json after each group."""
    from mapworkshop.render import godot
    out = Path(out)
    started = time.time()
    groups = shots_for(map_path)
    total = sum(len(g) for g in groups)
    shots = []
    data = dict(state='working', done=0, total=total, shots=shots, started=started)
    _write(out, data)
    try:
        for group in groups:
            godot.render(Path(map_path), [(n, v) for n, _, v in group], out, size=SIZE, progress=lambda line: None)
            for n, caption, _ in group:
                if (out / f'{n}.png').is_file():
                    shots.append(dict(name=n, caption=caption))
            data.update(done=len(shots), seconds=round(time.time() - started, 1))
            _write(out, data)
        data.update(state='done', seconds=round(time.time() - started, 1))
    except Exception as error:
        data.update(state='failed' if not shots else 'done', error=str(error)[:300])
    _write(out, data)


def snapshots_folder(project_dir):
    return folder(project_dir) / 'snapshots'


_snap_job = {'proc': None, 'dir': None, 'id': None}


def _snap_running(project_dir, snap_id):
    with _lock:
        p = _snap_job['proc']
        return p is not None and p.poll() is None and _snap_job['dir'] == str(project_dir) and _snap_job['id'] == snap_id


def stop_snapshot():
    with _lock:
        p, _snap_job['proc'], _snap_job['dir'], _snap_job['id'] = _snap_job['proc'], None, None, None
    if p is not None and p.poll() is None:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True)
        else:
            p.kill()


def _write_json(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data), encoding='utf-8')
    tmp.replace(path)


def list_snapshots(project_dir):
    sdir = snapshots_folder(project_dir)
    if not sdir.is_dir():
        return []
    out = []
    for meta in sorted(sdir.glob('snap_*.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            d = json.loads(meta.read_text(encoding='utf-8'))
            if d.get('state') == 'done' and (sdir / f"{d['snap_id']}.png").is_file():
                out.append(d)
        except (OSError, ValueError, KeyError):
            continue
    return out[:24]


def read_snapshot(project_dir, snap_id):
    sdir = snapshots_folder(project_dir)
    meta = sdir / f'{snap_id}.json'
    if not meta.is_file():
        return dict(snap_id=snap_id, state='none')
    try:
        data = json.loads(meta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(snap_id=snap_id, state='working')
    if data.get('state') == 'working' and not _snap_running(project_dir, snap_id):
        if (sdir / f'{snap_id}.png').is_file():
            data['state'] = 'done'
        else:
            data['state'] = 'failed'
            data.setdefault('error', 'The game engine snapshot process ended unexpectedly.')
    return data


def start_snapshot(project_dir, map_path, camera_spec, snap_id):
    """Render a single OpenBFME game-engine PNG snapshot matching the exact 3D Builder camera."""
    st = status()
    if st['state'] != 'ready':
        return dict(snap_id=snap_id, state=st['state'], reason=st['reason'], guide=st['guide'])
    if getattr(sys, 'frozen', False):
        return dict(snap_id=snap_id, state='unavailable', reason='Game view engine is not part of this packaged build.', guide=[])
    # Avoid OpenBFME user-map copy collision with any running background batch or previous snapshot
    stop()
    stop_snapshot()
    sdir = snapshots_folder(project_dir)
    sdir.mkdir(parents=True, exist_ok=True)
    spec_path = sdir / f'{snap_id}_spec.json'
    meta_path = sdir / f'{snap_id}.json'
    _write_json(spec_path, camera_spec)
    init = dict(
        snap_id=snap_id, state='working', started=time.time(),
        camera=camera_spec, caption=camera_spec.get('caption') or '3D Builder View',
    )
    _write_json(meta_path, init)
    flags = 0
    if os.name == 'nt':
        flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    args = [sys.executable, '-m', 'companion.engine_view', '--snapshot', str(map_path), str(sdir), snap_id, str(spec_path)]
    with _lock:
        _snap_job['proc'] = subprocess.Popen(
            args, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        _snap_job['dir'] = str(project_dir)
        _snap_job['id'] = snap_id
    return init


def run_snapshot(map_path, out_dir, snap_id, spec_path):
    """Subprocess entrypoint: render one exact OrbitView snapshot via OpenBFME Godot viewer."""
    from mapworkshop.render import godot
    from mapworkshop.render.camera import OrbitView
    out = Path(out_dir)
    meta_path = out / f'{snap_id}.json'
    started = time.time()
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    data = dict(
        snap_id=snap_id, state='working', started=started,
        camera=spec, caption=spec.get('caption') or '3D Builder View',
    )
    _write_json(meta_path, data)
    try:
        tx, ty = float(spec['target'][0]), float(spec['target'][1])
        target = (tx, ty, float(spec['target'][2])) if len(spec['target']) >= 3 else (tx, ty)
        eye = tuple(float(v) for v in spec['eye'][:3]) if spec.get('eye') and len(spec['eye']) >= 3 else None
        dist = max(150.0, min(18000.0, float(spec.get('distance', 1500.0))))
        elev = max(6.0, min(88.0, float(spec.get('elevation', 45.0))))
        heading = float(spec.get('heading', 0.0)) % 360.0
        fov = max(25.0, min(95.0, float(spec.get('fov', 58.0))))
        w = max(640, min(1920, int(spec.get('width', 1280))))
        h = max(400, min(1200, int(spec.get('height', 800))))
        view = OrbitView(target=target, distance=dist, elevation=elev, heading=heading, fov=fov, eye=eye)
        godot.render(Path(map_path), [(snap_id, view)], out, size=(w, h), progress=lambda line: None)
        if (out / f'{snap_id}.png').is_file():
            data.update(state='done', file=f'{snap_id}.png', size=[w, h], seconds=round(time.time() - started, 1))
        else:
            data.update(state='failed', error='OpenBFME finished without writing the snapshot image.', seconds=round(time.time() - started, 1))
    except Exception as error:
        data.update(state='failed', error=str(error)[:320], seconds=round(time.time() - started, 1))
    _write_json(meta_path, data)


if __name__ == '__main__':
    import companion  # noqa: F401  (the toolkit's import paths)
    if len(sys.argv) >= 6 and sys.argv[1] == '--snapshot':
        run_snapshot(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
    else:
        run(sys.argv[1], sys.argv[2])
