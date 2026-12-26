"""The game view: pictures of a forged map as the game engine draws it.

The pictures come from the toolkit's Godot viewer on OpenBFME's library
(mapworkshop.render.godot), which reads the game's own models, textures and
water from RotWK 2.01 (with BFME2 1.06 files). It runs off-screen on a hidden
desktop. The map is copied into OpenBFME's own user maps folder (inside the
toolkit's local/openbfme) and removed again: never into the game's folders,
and Map Forge never installs, patches or downloads game files.

Never in the way: the app starts a job only after a map is forged and shown
(start()), in a thread of its own; a newer map stops the job (at its next group
of pictures). The job writes its pictures and a status.json into the project's
`engine/` folder as it goes, so the page shows a spinner, then the pictures,
and a map reopened later shows them at once.

The viewer stays open between pictures (the toolkit's PictureServer, on a
hidden desktop): the first picture starts the engine and builds the map; after
that a new angle comes in about a second, and an edited or another map is
built again in place first (about ten seconds). One picture at a time (_serve);
the 3D tab's snapshot gets in between the job's groups. Left idle for IDLE
seconds the viewer closes, giving back the graphics card's memory; it quits
by itself when Map Forge closes.

    python -m companion.engine_view <map file> <out folder>     (the job in a process of its own)

The installed app carries the engine as an optional part (the installer's "Game engine view" choice): a
prebuilt OpenBFME runtime in <app>/engine (the toolkit's runtime bundle: Godot, the OpenBFME library and its
Godot project, no game files). The toolkit is pointed at it (its openbfme_bundle setting), and on the first
picture it gathers the game files it reads from the player's own installs (hard links where they share a
drive, else copies; never downloaded) and prepares the Godot projects once. The job in a process of its own
is there the app's exe started again (run.py --engine-view ...).
"""
import json
import os
import sys
import threading
import time
from pathlib import Path

SIZE = (1280, 800)
FOLDER = 'engine'
IDLE = 600                 # seconds without a picture before the open viewer is closed
_job = {'thread': None, 'dir': None, 'gen': 0}
_lock = threading.Lock()
_serve = threading.Lock()  # one picture at a time through the open viewer
_server = {'srv': None, 'used': 0.0, 'timer': None}


def _pictures(map_path, views, out, size):
    """views [(name, view)] of the map as out/<name>.png, through the viewer kept open between pictures."""
    from mapworkshop.render import godot
    with _serve:
        srv = _server['srv']
        if srv is None or not srv.alive():
            if bundled_engine() is not None:
                problem = _use_bundled(bundled_engine())
                if problem:
                    raise RuntimeError(problem)
            _game_files()
            srv = _server['srv'] = srv or godot.PictureServer(progress=lambda line: None)
        try:
            return srv.picture(Path(map_path), views, Path(out), size=size)
        finally:
            _server['used'] = time.monotonic()
            _idle_close_later()


def _idle_close_later():
    """Close the open viewer once it has had no picture for IDLE seconds."""
    if _server['timer'] is not None:
        _server['timer'].cancel()

    def close():
        with _serve:
            if _server['srv'] is not None and time.monotonic() - _server['used'] >= IDLE - 1:
                _server['srv'].close()
    _server['timer'] = threading.Timer(IDLE, close)
    _server['timer'].daemon = True
    _server['timer'].start()


# ---------------------------------------------------------------- battle data (battles without a picture)
# Whole games between Brutal computer players on a forged map, without a window (companion/battle_data.py): several at
# once, each a process of its own at a low priority, their logs in the project's battles/ folder and what they add up to
# in its data.json. One map's battles at a time; the live picture and the pictures job go on meanwhile.
BATTLES = 'battles'
BATTLE_COUNTS = (1, 3, 5)
_fight = {'gen': 0, 'dir': None, 'thread': None, 'running': [], 'logs': [], 'done': 0, 'total': 0, 'step': '', 'error': ''}


def battle_data_start(project_dir, map_path, starts, sides, farms, extent, count=3, picks=None, level='brutal', cash=1000):
    """Start `count` battles on the map (stopping any others). `sides`, `picks`: battle_data.seats. True when started."""
    if status()['state'] != 'ready':
        return False
    battle_data_stop()
    with _lock:
        gen = _fight['gen']
        _fight.update(dir=str(Path(project_dir)), running=[], logs=[], done=0, total=count, step='packing the map', error='')
        _fight['thread'] = threading.Thread(target=_battle_data, name='battle-data', daemon=True, args=(
            gen, Path(project_dir), Path(map_path), [list(p[:2]) for p in starts], list(sides), [list(f) for f in farms], list(extent), count,
            list(picks) if picks else None, level, cash))
        _fight['thread'].start()
    return True


def battle_data_stop():
    """Stop the battles going on, if any."""
    with _lock:
        _fight['gen'] += 1
        going, _fight['running'], _fight['thread'], _fight['dir'] = _fight['running'], [], None, None
    for process in going:
        try:
            process.kill()
        except OSError:
            pass


def map_mark(map_path):
    """A short mark of the map file as it is now, so that battles fought before an edit are known as such."""
    import hashlib
    return hashlib.sha256(Path(map_path).read_bytes()).hexdigest()[:16]


def battle_data_read(project_dir, map_path=None):
    """{state: 'none' | 'working' | 'done' | 'failed', ...}: while working, step, done, total and share (0 to 1); done,
    battle_data.combine()'s data, with `stale` when the map was edited since."""
    if _fight['thread'] is not None and _fight['dir'] == str(Path(project_dir)):
        from companion import battle_data
        shares = []
        for log in list(_fight['logs']):
            try:
                with open(log, 'rb') as f:
                    f.seek(max(0, os.path.getsize(log) - 6000))
                    lines = f.read().decode('utf-8', 'replace').splitlines()
                reached = [json.loads(line).get('t', 0) for line in lines[1:] if line.startswith('{') and line.endswith('}')]
                shares.append(min(1.0, max(reached, default=0) / (60.0 * battle_data.MINUTES)))
            except (OSError, ValueError):
                shares.append(0.0)
        return dict(state='working', step=_fight['step'], done=_fight['done'], total=_fight['total'],
                    share=round(sum(shares) / max(1, _fight['total']), 3))
    if _fight['error'] and _fight.get('failed') == str(Path(project_dir)):
        return dict(state='failed', error=_fight['error'])
    path = Path(project_dir) / BATTLES / 'data.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(state='none')
    data['stale'] = bool(map_path) and data.get('mark') != map_mark(map_path)
    return dict(data, state='done')


def battle_rules():
    """The archives that put the player's own BFME2 rules (1.09, on a patched install) under a battle: OpenBFME reads
    The Rise of the Witch-king's, and an archive mounted over them wins. First the patch's own archives (its models
    and textures), then one made here, in the engine's test folder, of the effective rules (data/ini as the player's
    game reads them): the ones only the later game has are emptied (Angmar), and the engine keeps its own list of what
    to load. Made again when the install's files changed. Reads the install, writes nothing there; nothing of it is
    ever shipped."""
    import hashlib
    from mapworkshop.assets.library import GameAssets
    from mapworkshop.formats.big import BigArchive
    from mapworkshop.native import openbfme
    # In the game the first archive by name wins a file, which is how 1.09's '###...' archives override the original's;
    # the toolkit's own reader puts only the official patches over it, so the order is made here: the last one wins.
    theirs = sorted((p for p in map(Path, GameAssets.shared().archive_paths) if p.stat().st_size > 64),      # 1.09 has an empty one
                    key=lambda p: p.name.lower(), reverse=True)
    mark = hashlib.sha256(repr([(p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in theirs]).encode()).hexdigest()[:16]
    rules = openbfme.HOME / 'rules' / f'rules-{mark}.big'
    legend = lambda key: 'subsystemlegend' in key
    is_rule = lambda key: key.startswith('data/ini/') and key.endswith(('.ini', '.inc')) and not legend(key)
    if not rules.is_file():
        newest = {key: archive for archive in map(BigArchive, theirs) for key in archive.entries if is_rule(key)}
        files = {key: archive.read_bytes(key) for key, archive in newest.items()}
        for path in sorted((openbfme.ASSETS / 'rotwk').glob('*.big'), key=lambda p: p.name.lower()):
            archive = BigArchive(path)
            for key in archive.entries:                                       # the first by name wins, as in the game
                if is_rule(key):
                    files.setdefault(key, b'\n')
                elif legend(key) and key not in files:
                    files[key] = archive.read_bytes(key)
        rules.parent.mkdir(parents=True, exist_ok=True)
        for old in rules.parent.glob('rules-*.big'):
            try:
                old.unlink()
            except OSError:
                pass                    # a battle still reads it
        openbfme.write_big(rules, sorted(files.items()))
    known = {p.name.lower() for p in (openbfme.ASSETS / 'bfme2').glob('*.big')}
    return [*(p for p in theirs if p.name.lower() not in known), rules]


BATTLE_MEMORY = 2.0         # GB free for each battle started beside another (one takes 1 to 1.5)


def _battle_data(gen, project_dir, map_path, starts, sides, farms, extent, count, picks, level, cash):
    """The battles' thread: the map packed once, the battles fought (as many at once as the processor and
    the free memory have room for), their logs added up into data.json."""
    import random
    import shutil
    import subprocess
    from companion import battle_data
    from companion.batch import free_gb
    from mapworkshop.native import openbfme
    stopped = lambda: _fight['gen'] != gen
    out = project_dir / BATTLES
    try:
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True, exist_ok=True)
        mark = map_mark(map_path)
        with _serve:                    # the engine's folders are shared with the open viewer
            if bundled_engine() is not None:
                problem = _use_bundled(bundled_engine())
                if problem:
                    raise RuntimeError(problem)
            _fight['step'] = 'getting the engine ready'
            openbfme.assets(lambda *_: None)
            console = openbfme.assemble(lambda *_: None)[1]
            _fight['step'] = 'reading your game\'s rules'
            rules = battle_rules()
            packed = [shutil.copy2(p, out / Path(p).name) for p in openbfme.pack_for_test(map_path, map_path.stem, map_path.stem)]
        script = out / 'battle.gd'
        script.write_text(battle_data.SCRIPT, encoding='utf-8')
        first = random.randrange(len(battle_data.FACTIONS))
        autos = [battle_data.FACTIONS[(first + i) % len(battle_data.FACTIONS)] for i in range(count)]
        waiting, going, logs = list(range(count)), [], []
        room = max(1, min(count, (os.cpu_count() or 2) // 2))          # (a battle keeps one core busy)
        _fight['step'] = 'the armies are fighting'
        while (waiting or going) and not stopped():
            while waiting and len(going) < room and (not going or (free_gb() or 0) > BATTLE_MEMORY * (1 + sum(
                    time.monotonic() - since < 60 for _, since in going))):     # (the ones just started still grow)
                i = waiting.pop(0)
                message, log = out / f'battle{i + 1}.json', out / f'battle{i + 1}.jsonl'
                seed = random.randrange(1, 1 << 30)
                message.write_text(json.dumps(openbfme.skirmish_message(
                    map_path.stem, battle_data.seats(sides, picks, autos[i], level, seed), seed, cash)), encoding='utf-8')
                args = [str(console), '--headless', '--log-file', str(out / f'battle{i + 1}.log'), '--path', str(openbfme.VIEWER),
                        '--script', str(script), '--', f'msg={message.as_posix()}', f'out={log.as_posix()}',
                        f'seconds={60 * battle_data.MINUTES}', f'wall={battle_data.WALL}']
                process = subprocess.Popen(args, env=openbfme.environment([*rules, *packed]), cwd=openbfme.HOME, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           creationflags=openbfme.NO_WINDOW | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
                with _lock:
                    if stopped():
                        process.kill()
                        return
                    _fight['running'].append(process)
                logs.append(log)
                _fight['logs'] = list(logs)
                going.append((process, time.monotonic()))
            time.sleep(0.5)
            for process, since in list(going):
                if process.poll() is None and time.monotonic() - since > battle_data.WALL + 240:
                    process.kill()                  # it never got going
                if process.poll() is not None:
                    going.remove((process, since))
                    _fight['done'] += 1
        if stopped():
            return
        fought, problems = [], []
        for log in logs:
            try:
                fought.append(battle_data.summary(battle_data.read(log), starts, farms))
            except (OSError, RuntimeError) as error:
                problems.append(str(error))
        if not fought:
            raise RuntimeError(problems[0] if problems else 'no battle was fought')
        data = battle_data.combine(fought, starts, sides)
        data.update(factions=autos, picks=picks or ['auto'] * len(starts), level=level, mark=mark, extent=extent, failed=len(problems), when=time.time())
        for path in packed:
            Path(path).unlink(missing_ok=True)
        tmp = out / 'data.tmp'
        tmp.write_text(json.dumps(data), encoding='utf-8')
        _replace(tmp, out / 'data.json')
    except Exception as error:              # shown on the page; the map itself is not touched
        if not stopped():
            _fight['error'], _fight['failed'] = (str(error) or error.__class__.__name__)[:300], str(project_dir)
    finally:
        with _lock:
            if not stopped():
                _fight['thread'], _fight['running'] = None, []


def shutdown():
    """The open viewer closed (Map Forge closing; it would also quit by itself when the link drops), and any battles."""
    battle_data_stop()
    with _serve:
        if _server['srv'] is not None:
            _server['srv'].close()


# ---------------------------------------------------------------- the live view (the 3D Builder's engine picture)
# The editor's 3D view shows the engine's picture live: the open viewer streams its frames (PictureServer.stream)
# at the camera the page sends, and the page draws its tools over them with the camera each frame was drawn from.
# Only the newest frame is kept: a page that falls behind skips frames rather than lagging. While the map is read
# again after an edit (live_show) no frames come; the page shows its own 3D view meanwhile.
LIVE_FPS = 60
LIVE_QUALITY = 0.72
_live = {'cond': threading.Condition(), 'frame': None, 'n': 0, 'map': None, 'size': (1280, 800), 'camera': None,
         'on': False, 'readers': 0, 'views': {}, 'quality': None}
LIVE_VIEWS = ('objects', 'water', 'roads', 'grass', 'shadows', 'fog', 'clouds', 'grid', 'border', 'starts')
LIVE_QUALITIES = ('Very Low', 'Low', 'Medium', 'High', 'Ultra High')


def _open_server():
    """The open viewer's PictureServer, started (not yet on a map) when it isn't running. Call holding _serve."""
    from mapworkshop.render import godot
    srv = _server['srv']
    if srv is None or not srv.alive():
        if bundled_engine() is not None:
            problem = _use_bundled(bundled_engine())
            if problem:
                raise RuntimeError(problem)
        _game_files()
        srv = _server['srv'] = srv or godot.PictureServer(progress=lambda line: None)
    return srv


def _on_frame(message, data):
    with _live['cond']:
        _live['frame'] = (message, data)
        _live['n'] += 1
        _live['cond'].notify_all()


def live_show(map_path, size=None, terrain_only=False):
    """The live view on `map_path` (started, or the map read again when its file changed: about 10 s after an
    edit, a second when nothing changed), streaming. Holds the viewer while it works (_serve)."""
    size = tuple(int(v) for v in (size or _live['size']))
    with _serve:
        srv = _open_server()
        try:
            srv.show(Path(map_path), size=size, terrain_only=terrain_only)
            if _live['views'] or _live['quality']:      # the page's display choices (a new engine starts without)
                srv.views(_live['views'], _live['quality'])
            srv.stream(True, size, LIVE_FPS, LIVE_QUALITY, _on_frame)
            _live.update(map=str(map_path), size=size, on=True)
            if _live['camera'] is not None:            # a new map resets the viewer's camera: the page's again
                srv.camera(**_live['camera'])
        finally:
            _server['used'] = time.monotonic()
            _idle_close_later()


def live_running():
    """The engine is open (so set up and ready): a live picture can go on without checking it again."""
    srv = _server['srv']
    return srv is not None and srv.alive()


def live_camera(number, eye, target, fov, near=10.0, far=50000.0, size=None):
    """The page's camera for the live view; False when the viewer isn't streaming."""
    camera = dict(number=int(number), eye=list(eye), target=list(target), fov=float(fov), near=float(near),
                  far=float(far), size=list(size) if size else None)
    _live['camera'] = dict(camera, size=None)
    if size:
        _live['size'] = tuple(int(v) for v in size)
    srv = _server['srv']
    if srv is None or not _live['on'] or not srv.alive():
        return False
    _server['used'] = time.monotonic()
    try:
        srv.camera(**camera)
    except RuntimeError:
        return False
    return True


def live_views(views=None, quality=None):
    """What the live picture shows ({name: on} of LIVE_VIEWS: shadows, grass, fog (weather), clouds ...) and its
    Quality (LIVE_QUALITIES), kept for the next time the engine opens a map. Whether the open engine took them."""
    _live['views'] = {k: bool(v) for k, v in (views or {}).items() if k in LIVE_VIEWS}
    _live['quality'] = quality if quality in LIVE_QUALITIES else None
    srv = _server['srv']
    if srv is None or not srv.alive() or not _live['on']:
        return False
    with _serve:                                       # not in the middle of a picture
        try:
            srv.views(_live['views'], _live['quality'])
        except RuntimeError:
            return False
        _server['used'] = time.monotonic()
    return True


TEST_FACTIONS = ('Men', 'Mordor')
# Test mode's armies (the toolkit's Test Mode Lab's): (template, metres ahead of the fortress, metres to its side)
TEST_ARMIES = {
    'Men': [('GondorFighterHorde', 420, -110), ('GondorFighterHorde', 420, 110), ('GondorArcherHorde', 330, 0),
            ('RohanRohirrimHorde', 470, 260)],
    'Mordor': [('MordorFighterHorde', 420, -110), ('MordorFighterHorde', 420, 110), ('MordorArcherHorde', 330, 0),
               ('MordorMountainTroll', 470, 260)],
}


def test_slots(players):
    """Test mode's line-up for a map of `players` starts: each player its own side (so any army can attack any
    other), Men and Mordor in turn (their armies are test_copy's), every slot human (no skirmish AI moves an army;
    an order goes out as the owner of the units selected)."""
    n = max(2, min(8, int(players or 2)))
    return [dict(player=f'Player_{i + 1}', faction='Faction' + TEST_FACTIONS[i % len(TEST_FACTIONS)], human=True,
                 team=i, start_index=i) for i in range(n)]


def test_copy(map_path, folder):
    """A copy of the map for Test mode with a small army in front of each fortress, facing the map's middle
    (Gondor and Rohan for odd players, Mordor for even ones), in folder/<name>/ with the files beside the map. The
    map itself is never changed. (the copy's path, the number of players)"""
    import math
    import re
    from mapworkshop.formats.map import Map
    from mapworkshop.mapkit.blank import add_object
    map_path = Path(map_path)
    m = Map(map_path.read_bytes())
    hm = m.heightmap()
    border = int(hm['border'])
    cx, cy = (int(hm['width']) - 2 * border) * 5.0, (int(hm['height']) - 2 * border) * 5.0
    starts = {}
    for o in m.objects():
        props = {p[0]: p[2] for p in o.get('properties', [])} if isinstance(o, dict) else {}
        name = str(props.get('waypointName') or '')
        hit = re.fullmatch(r'Player_(\d+)_Start', name)
        if hit:
            starts[int(hit.group(1))] = (float(o['x']), float(o['y']))
    for n, (sx, sy) in sorted(starts.items()):
        facing = math.atan2(cy - sy, cx - sx)
        ax, ay = math.cos(facing), math.sin(facing)
        for template, ahead, side in TEST_ARMIES[TEST_FACTIONS[(n - 1) % len(TEST_FACTIONS)]]:
            add_object(m, template, sx + ax * ahead - ay * side, sy + ay * ahead + ax * side, angle=facing,
                       layer='TestArmies', extra=[('originalOwner', 3, f'Player_{n}/teamPlayer_{n}')])
    out = Path(folder) / map_path.stem
    out.mkdir(parents=True, exist_ok=True)
    for f in out.iterdir():                       # the last test's copy
        if f.is_file():
            f.unlink(missing_ok=True)
    for f in map_path.parent.iterdir():
        if f.is_file() and f != map_path and (f.suffix.lower() in ('.tga', '.str') or f.name.lower() == 'map.ini'):
            (out / f.name).write_bytes(f.read_bytes())
    copy = out / map_path.name
    copy.write_bytes(m.encode())
    return copy, max(2, len(starts))


BATTLE_SPEEDS = (0.5, 1.0, 2.0, 4.0, 10.0, 20.0)     # test_mode.gd SPEEDS


def live_test(map_path, on=True, players=2, battle=None):
    """Test mode under the live picture: the map run as a game (PictureServer.test; the engine starts again with
    the map packed when it changed since the last test, as long as a first start), or ended. `battle`
    ({ai, speed, cash, picks, sides}: battle_data.seats): a skirmish started as the game starts one, every fortress a computer player of
    that level, the game at that speed (an AI battle to watch); else a small army at each fortress to order about.
    Returns the seconds the game took to load (on), None (off)."""
    from mapworkshop.native import openbfme
    pack = openbfme.pack_for_test
    with _serve:
        srv = _open_server()
        try:
            if not on:
                if srv.alive():
                    srv.test_off()
                return None
            # The map goes to the engine with the player's own rules over The Rise of the Witch-king's (battle_rules).
            openbfme.pack_for_test = lambda *args: [*battle_rules(), *pack(*args)]
            if battle:
                import random
                seed = random.randrange(1, 1 << 30)
                from companion import battle_data
                seats = battle_data.seats(battle.get('sides') or [0] * max(2, min(8, players)), battle.get('picks'), None,
                                          battle.get('ai', 'brutal'), seed)
                message = openbfme.skirmish_message(Path(map_path).stem, seats, seed, battle.get('cash', 1000))
                seconds = srv.test(Path(map_path), [], size=_live['size'], options={'skirmish': message},
                                   speed=battle.get('speed', 10.0))
                _live['battle'] = dict(seats=seats, speed=battle.get('speed', 10.0))
            else:
                copy, players = test_copy(map_path, Path(map_path).parent / 'test')
                seconds = srv.test(copy, test_slots(players), size=_live['size'])
                _live['battle'] = None
            if _live['views'] or _live['quality']:
                srv.views(_live['views'], _live['quality'])
            srv.stream(True, _live['size'], LIVE_FPS, LIVE_QUALITY, _on_frame)
            _live.update(map=str(map_path), on=True)
            if _live['camera'] is not None:
                srv.camera(**_live['camera'])
            return seconds
        finally:
            openbfme.pack_for_test = pack
            _server['used'] = time.monotonic()
            _idle_close_later()


def live_test_speed(speed, paused=None):
    """The test game's speed (BATTLE_SPEEDS) and pause. False when the engine isn't open."""
    srv = _server['srv']
    if srv is None or not srv.alive():
        return False
    _server['used'] = time.monotonic()
    srv.test_speed(speed, paused)
    if _live.get('battle'):
        _live['battle']['speed'] = float(speed)
    return True


def live_test_report():
    """How the test game stands (PictureServer.test_report), with the battle's seats; {} when none runs."""
    with _serve:
        srv = _server['srv']
        if srv is None or not srv.alive():
            return {}
        _server['used'] = time.monotonic()
        report = srv.test_report()
    if report and _live.get('battle'):
        report['seats'] = _live['battle']['seats']
    return report


def live_input(events):
    """The page's mouse and keys for Test mode (PictureServer.input). False when the engine isn't open."""
    srv = _server['srv']
    if srv is None or not srv.alive():
        return False
    _server['used'] = time.monotonic()
    try:
        srv.input(events)
    except RuntimeError:
        return False
    return True


def live_stop():
    """The live frames off (the 3D Builder closed or hidden); the viewer stays open for pictures until idle."""
    _live['on'] = False
    srv = _server['srv']
    if srv is not None and srv.alive():
        try:
            srv.stream(False)
        except RuntimeError:
            pass


def live_frames(stop_after=30.0):
    """The newest frames as they come, each as bytes: its header's length (4 bytes, big-endian), the header JSON
    {camera, w, h, n}, then the JPEG. Ends after `stop_after` seconds without a frame (the page asks again)."""
    import struct
    seen = -1
    with _live['cond']:
        _live['readers'] += 1
    try:
        while True:
            with _live['cond']:
                if not _live['cond'].wait_for(lambda: _live['n'] != seen and _live['frame'] is not None,
                                             timeout=stop_after):
                    return
                seen = _live['n']
                message, data = _live['frame']
            header = json.dumps({k: message.get(k) for k in ('camera', 'w', 'h', 'n', 'bytes')}).encode()
            yield struct.pack('>I', len(header)) + header + data
    finally:
        with _live['cond']:
            _live['readers'] -= 1


def bundled_engine():
    """The installed app's engine folder, or None: the installer's (<app>/engine, with its runtime.json), else one
    Map Forge got itself (engine_install: in the app's data folder, this version's); None when neither is there, or
    in a checkout (which uses the toolkit's own)."""
    if not getattr(sys, 'frozen', False):
        return None
    root = Path(sys.executable).resolve().parent / 'engine'
    if (root / 'runtime.json').is_file():
        return root
    from companion import engine_install
    return engine_install.installed()


_checked = {}


def _use_bundled(root):
    """Point the toolkit at the installed engine and at the player's RotWK install (its settings, in the app's
    own workshop folder), and check the engine's files once per run (each file against its recorded hash).
    Returns an error text, or ''."""
    from mapworkshop.config import save_setting, setting
    from mapworkshop.native import engine_bundle
    if setting('openbfme_bundle') != str(root):
        save_setting('openbfme_bundle', str(root))
    rotwk = rotwk_install()
    if rotwk is not None and not setting('rotwk'):
        save_setting('rotwk', str(rotwk))
    key = (str(root), (root / 'runtime.json').stat().st_mtime_ns)
    if key not in _checked:
        try:
            engine_bundle.load(root)
            _checked[key] = ''
        except Exception as error:
            _checked[key] = str(error)[:300]
    return _checked[key]


NOT_INSTALLED_GUIDE = [
    'The game engine view is an optional part of Map Forge that is not installed yet. Click "Get the game engine '
    'view" to download and install it (about 102 MB, from this project\'s own releases), or run the Map Forge '
    'installer again and tick "Game engine view".',
    'Maps, the plan, the minimap and the 3D tab all work without it.',
]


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
    frozen = getattr(sys, 'frozen', False)
    bundled = bundled_engine()
    if frozen and bundled is None:
        from companion import engine_install
        outdated = engine_install.outdated()
        return dict(state='unavailable', can_get=True, outdated=outdated,
                    size_mb=round(engine_install.ZIP_SIZE / 1_000_000),
                    reason=('The game engine view needs updating for this version of Map Forge.' if outdated else
                            'The game engine view is not installed.'),
                    guide=NOT_INSTALLED_GUIDE)
    try:
        from mapworkshop.native import openbfme
    except Exception as error:          # a release build without the toolkit's engine
        return dict(state='unavailable', reason=f'The game view is not part of this build ({error.__class__.__name__}).',
                    guide=[])
    if bundled is not None:
        problem = _use_bundled(bundled)
        if problem:
            return dict(state='unavailable', reason='The installed game engine is damaged.',
                        guide=[problem, 'Run the Map Forge installer again with "Game engine view" ticked to repair it.'])
        # Prepared on the first picture (the game files gathered, the Godot projects imported): the RotWK
        # install found above is what it needs, with its gi.dat (the profile folder's name).
        if not (rotwk_install() / 'gi.dat').is_file():
            return dict(state='setup', reason='The Rise of the Witch-king (patch 2.01) files were not found.',
                        guide=ROTWK_GUIDE)
        return dict(state='ready', reason='', guide=[])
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
        t = _job['thread']
        return t is not None and t.is_alive() and _job['dir'] == str(project_dir)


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
    with _lock:
        gen = _job['gen']
        _job['thread'] = threading.Thread(target=run, args=(str(map_path), str(out), lambda: _job['gen'] != gen),
                                          name='engine-view', daemon=True)
        _job['dir'] = str(project_dir)
        _job['thread'].start()
    return True


def stop():
    """Stop the running job: it ends before its next group of pictures (the open viewer stays for the next map)."""
    with _lock:
        _job['gen'] += 1
        _job['thread'], _job['dir'] = None, None


def _write(out, data):
    tmp = out / 'status.tmp'
    tmp.write_text(json.dumps(data), encoding='utf-8')
    _replace(tmp, out / 'status.json')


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


def run(map_path, out, stopped=lambda: False):
    """The job: take the shots group by group, updating status.json after each group; `stopped()` true ends it
    before the next group (a newer map)."""
    out = Path(out)
    started = time.time()
    groups = shots_for(map_path)
    total = sum(len(g) for g in groups)
    shots = []
    data = dict(state='working', done=0, total=total, shots=shots, started=started)
    _write(out, data)
    try:
        for group in groups:
            if stopped():
                data.update(state='failed' if not shots else 'done', error='stopped for a newer map')
                break
            _pictures(map_path, [(n, v) for n, _, v in group], out, SIZE)
            for n, caption, _ in group:
                if (out / f'{n}.png').is_file():
                    shots.append(dict(name=n, caption=caption))
            data.update(done=len(shots), seconds=round(time.time() - started, 1))
            _write(out, data)
        else:
            data.update(state='done', seconds=round(time.time() - started, 1))
    except Exception as error:
        data.update(state='failed' if not shots else 'done', error=str(error)[:300])
    _write(out, data)


def snapshots_folder(project_dir):
    return folder(project_dir) / 'snapshots'


_snap_job = {'thread': None, 'dir': None, 'id': None}


def _snap_running(project_dir, snap_id):
    with _lock:
        t = _snap_job['thread']
        return t is not None and t.is_alive() and _snap_job['dir'] == str(project_dir) and _snap_job['id'] == snap_id


def stop_snapshot():
    """Forget the running snapshot (it finishes in the open viewer; its picture is simply not waited for)."""
    with _lock:
        _snap_job['thread'], _snap_job['dir'], _snap_job['id'] = None, None, None


def _write_json(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data), encoding='utf-8')
    _replace(tmp, path)


def _replace(tmp, path):
    """tmp moved over path; Windows refuses while the page is reading path, so a few tries."""
    for attempt in range(20):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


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
    with _lock:                                    # one picture at a time: it waits for a batch group to finish
        _snap_job['thread'] = threading.Thread(target=run_snapshot, args=(str(map_path), str(sdir), snap_id,
                                                                           str(spec_path)), name='engine-snapshot',
                                               daemon=True)
        _snap_job['dir'] = str(project_dir)
        _snap_job['id'] = snap_id
        _snap_job['thread'].start()
    return init


def run_snapshot(map_path, out_dir, snap_id, spec_path):
    """One exact OrbitView snapshot through the open viewer (_pictures)."""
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
        _pictures(map_path, [(snap_id, view)], out, (w, h))
        if (out / f'{snap_id}.png').is_file():
            data.update(state='done', file=f'{snap_id}.png', size=[w, h], seconds=round(time.time() - started, 1))
        else:
            data.update(state='failed', error='OpenBFME finished without writing the snapshot image.', seconds=round(time.time() - started, 1))
    except Exception as error:
        data.update(state='failed', error=str(error)[:320], seconds=round(time.time() - started, 1))
    _write_json(meta_path, data)


def _game_files():
    """The game files the engine reads, gathered into its working folder before a picture (the renderer reads
    RotWK's gi.dat while placing the map, ahead of its own gathering). Already there: a quick check. The first
    time in the installed app: links to the player's own installs (copies across drives), never downloaded."""
    from mapworkshop.native import openbfme
    openbfme.assets(lambda line: None)


def main(argv):
    """The job's entry: `--snapshot <map> <out> <id> <spec>` or `<map> <out>` (python -m, or run.py --engine-view)."""
    if bundled_engine() is not None:
        _use_bundled(bundled_engine())
    if len(argv) >= 5 and argv[0] == '--snapshot':
        run_snapshot(argv[1], argv[2], argv[3], argv[4])
    else:
        run(argv[0], argv[1])


if __name__ == '__main__':
    import companion  # noqa: F401  (the toolkit's import paths)
    main(sys.argv[1:])
