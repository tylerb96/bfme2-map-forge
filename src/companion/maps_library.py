"""The maps installed in the game's Maps folder: list them, read their
details, change a few things after the fact (camera zoom-out, falling
weather), and install a map a friend sent as a .zip.

Maps this app forges carry their settings in map.ini (a `; forge-settings:`
comment line, see app.generate), so "Use these settings" can forge again
from any of them - including one a friend made and sent.

Every path comes from the Maps folder itself (a folder's own name, checked
to be a plain name directly inside it), and a zip is only unpacked after
every entry in it is checked, so nothing can be written outside the map's
own folder.
"""
import io
import json
import re
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path

SETTINGS_TAG = '; forge-settings: '
ALLOWED_SUFFIXES = {'.map', '.tga', '.ini', '.str', '.txt'}   # what a map folder holds (README.txt from our zips)
MAX_ZIP_BYTES = 64 * 1024 * 1024             # a compressed map with its pictures is a few MB
MAX_UNPACKED_BYTES = 256 * 1024 * 1024
FOLDER_NAME = re.compile(r"^[^\\/:*?\"<>|]{1,120}$")


class MapError(ValueError):
    """A request about a map that can't be done (shown to the user as is)."""


def inactive_dir() -> Path:
    """Where deactivated maps stay on this PC: safe and editable, hidden from BFME2's lobby."""
    from companion import config
    return config.STORE / 'inactive-maps'


def _valid_name(name: str) -> str:
    if not FOLDER_NAME.match(name or '') or name in ('.', '..') or name.strip() != name:
        raise MapError('Not a map folder name.')
    return name


def _folder_in(base: Path, name: str) -> Path | None:
    _valid_name(name)
    if not base.is_dir():
        return None
    path = base / name
    if path.resolve().parent != base.resolve() or not path.is_dir():
        return None
    return path


def _folder(root: Path, name: str) -> Path:
    """A map folder directly inside the Maps folder, by its own name."""
    path = _folder_in(root, name)
    if path is None:
        raise MapError(f'No map folder "{name}" in the Maps folder.')
    return path


def _folder_anywhere(root: Path, name: str) -> tuple[Path, bool]:
    """Find a map folder in the active Maps folder or the PC's inactive vault. Returns (path, active)."""
    path = _folder_in(root, name)
    if path is not None:
        return path, True
    stored = _folder_in(inactive_dir(), name)
    if stored is not None:
        return stored, False
    raise MapError(f'No map folder "{name}" in the Maps folder or inactive vault.')


def _map_file(folder: Path) -> Path:
    files = sorted(folder.glob('*.map'))
    if not files:
        raise MapError(f'"{folder.name}" holds no .map file.')
    return files[0]


def _ini_text(folder: Path) -> str:
    ini = folder / 'map.ini'
    return ini.read_text(encoding='cp1252', errors='replace') if ini.is_file() else ''


def settings_of(ini_text: str):
    """The forge settings a map.ini carries, or None."""
    for line in ini_text.splitlines():
        if line.startswith(SETTINGS_TAG):
            try:
                return json.loads(line[len(SETTINGS_TAG):])
            except ValueError:
                return None
    return None


def settings_line(settings: dict) -> str:
    """The map.ini comment line that records a map's forge settings."""
    return SETTINGS_TAG + json.dumps(settings, separators=(',', ':')) + '\n'


def _scan_dir(base: Path, active: bool):
    out = []
    if not base.is_dir():
        return out
    for folder in base.iterdir():
        if not folder.is_dir():
            continue
        maps = list(folder.glob('*.map'))
        if not maps:
            continue
        ini = _ini_text(folder)
        first = ini.splitlines()[0] if ini else ''
        title = first[2:].strip() if first.startswith('; ') else folder.name
        cfg = settings_of(ini)
        out.append(dict(
            folder=folder.name,
            title=title,
            forged=cfg is not None,
            active=active,
            modified=max(p.stat().st_mtime for p in maps),
            players=cfg.get('player_count') if isinstance(cfg, dict) else None,
            teams=cfg.get('teams') if isinstance(cfg, dict) else None,
            landform=cfg.get('landform') if isinstance(cfg, dict) else None,
            realm=cfg.get('realm') if isinstance(cfg, dict) else None,
        ))
    return out


def list_maps(root: Path, include_inactive: bool = True):
    """Every map folder in BFME2's Maps folder (active) and the PC's inactive vault, newest first."""
    out = _scan_dir(root, True)
    if include_inactive:
        seen = {m['folder'].lower() for m in out}
        for item in _scan_dir(inactive_dir(), False):
            if item['folder'].lower() not in seen:
                out.append(item)
    by_folder = _groups_by_folder()
    for item in out:
        item['groups'] = by_folder.get(item['folder'].lower(), [])
    return sorted(out, key=lambda m: -m['modified'])


def _minimap_rgba_in_folder(folder: Path):
    """The map's raw RGBA minimap drawing (preserving transparency for parchment display), or None."""
    from PIL import Image
    stem = _map_file(folder).stem
    ini = _ini_text(folder)
    forged = settings_of(ini) is not None or 'Procedurally generated' in ini or ini.startswith('; ')
    for candidate in (f'{stem}_art.tga', f'{stem}.tga', f'{stem}_pic.tga'):
        path = folder / candidate
        if path.is_file():
            try:
                with Image.open(path) as im:
                    art = im.convert('RGBA')
            except OSError:
                continue
            # This app stores its pictures north row first, as the game reads
            # them (bridge.build.write_minimap), under a header that says
            # bottom-up - so PIL, which follows the header, shows ours upside
            # down. Other maps' pictures are left as they come.
            if forged:
                art = art.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            return art
    return None


def _picture_in_folder(folder: Path):
    """The map's minimap drawing on parchment (a PIL RGB image) from a map folder, or None."""
    from PIL import Image
    art = _minimap_rgba_in_folder(folder)
    if art is None:
        return None
    sheet = Image.new('RGBA', art.size, (232, 216, 172, 255))
    sheet.alpha_composite(art)
    return sheet.convert('RGB')


def _render_minimap_from_map(m, starts, below: bool = False):
    """Render an authentic sepia-ink RGBA lobby minimap straight from a parsed .map
    when a loose .map upload has no accompanying .tga file."""
    import numpy as np
    from types import SimpleNamespace
    from companion.generation import minimap as minimap_module
    from companion import studio_terrain as st, studio_editor as se
    hm = m.heightmap()
    z = np.asarray(hm['elevations'], dtype=np.float32) * 0.0390625
    b = int(hm['border'])
    H, W = z.shape
    x, y = st.world_coords(H, W, b)
    sl = st.slope_of(z)
    sd = np.full((H, W), 1e9, dtype=np.float32)
    for sx, sy in (starts or ()):
        sd = np.minimum(sd, np.hypot(x - sx, y - sy))
    wl, has_w = se._read_water_level(m)
    eff_wl = float(wl) if (has_w and wl is not None) else None
    rock = None
    if below:
        _, rock, _ = st.underground_masks(z, np.zeros((H, W), dtype=np.int8))
    objs = list(m.objects())
    road_lines = se._extract_minimap_roads(objs)
    mini_t = SimpleNamespace(
        z=z, slope=sl, border=b,
        width=max(1, W - 2 * b), height=max(1, H - 2 * b),
        start_dist=sd, water_level=eff_wl, rock=rock,
        corridors=[], road_lines=road_lines,
    )
    return minimap_module.render(mini_t, size=minimap_module.SIZE)


def picture(root: Path, name: str):
    """The map's minimap drawing on parchment (a PIL image), or None."""
    folder, _ = _folder_anywhere(root, name)
    return _picture_in_folder(folder)


def _read_map(path: Path):
    from mapworkshop.formats.map import Map
    return Map(path.read_bytes())


def _world(m):
    from mapworkshop.formats import sections
    value = sections.read(m, 'WorldInfo')
    props = value['properties'] if isinstance(value, dict) and 'properties' in value else value
    return {k: v for k, _, v in props}


def _falling(ini_text: str) -> str:
    """What falls from the sky in a map.ini: none, rain or snow."""
    from mapworkshop.mapkit.weather import WEATHER_BLOCK
    block = re.search(WEATHER_BLOCK, ini_text)
    if not block or not re.search(r'(?im)^\s*IsSnowing\s*=\s*yes', block.group(1)):
        return 'none'
    return 'rain' if re.search(r'(?i)raindrop', block.group(1)) else 'snow'


def details(root: Path, name: str):
    folder, active = _folder_anywhere(root, name)
    path = _map_file(folder)
    m = _read_map(path)
    world = _world(m)
    hm = m.heightmap()
    players = sum(1 for o in m.objects()
                  if re.fullmatch(r'Player_\d+_Start', str({k: v for k, _, v in o['properties']}.get('waypointName', ''))))
    ini = _ini_text(folder)
    first = ini.splitlines()[0] if ini else ''
    return dict(folder=folder.name, file=path.name, title=first[2:].strip() if first.startswith('; ') else folder.name,
                active=active, players=players, width=hm['width'] - 2 * hm['border'],
                height=hm['height'] - 2 * hm['border'], camera_height=world.get('cameraMaxHeight'),
                falling=_falling(ini), settings=settings_of(ini),
                groups=_groups_by_folder().get(folder.name.lower(), []))


def edit(root: Path, name: str, camera_height=None, falling=None):
    """Change a map in place: its camera zoom-out limit (in the .map's
    WorldInfo) and/or what falls from the sky (the map.ini Weather block's
    rain or snow; fog kept). The light baked in when it was forged is left
    as it is. Returns the new details."""
    from mapworkshop.mapkit import weather
    from mapworkshop.mapkit.blank import set_world
    from companion.bridge.refpack import pack_map
    folder, _ = _folder_anywhere(root, name)
    path = _map_file(folder)
    if camera_height is not None:
        camera_height = float(camera_height)
        if not 200 <= camera_height <= 2000:
            raise MapError('Camera height must be 200-2000.')
        m = _read_map(path)
        set_world(m, cameraMaxHeight=camera_height, compression=1)
        _replace(path, pack_map(m.encode()))
    if falling is not None:
        if falling not in ('none', 'rain', 'snow'):
            raise MapError('Weather must be none, rain or snow.')
        from companion.generation import atmosphere
        atmosphere.light_rain()            # the light shower, not the old downpour
        ini = _ini_text(folder)
        block = re.search(weather.WEATHER_BLOCK, ini)
        fog = re.findall(r'(?im)^\s*HardwareFog\w+\s*=.*$', block.group(1)) if block else []
        lines = ['Weather'] + [f'  {f.strip()}' for f in fog]
        if falling != 'none':
            preset = weather.ini_block(falling).splitlines()
            lines += [ln for ln in preset[1:-1] if 'HardwareFog' not in ln]
        new_block = '\n'.join(lines + ['End']) + '\n'
        ini = re.sub(weather.WEATHER_BLOCK, '', ini).rstrip('\n') + '\n' if block else ini
        if ini and not ini.endswith('\n'):
            ini += '\n'
        _replace(folder / 'map.ini', (ini + new_block).encode('cp1252', errors='replace'))
    return details(root, name)


def _replace(path: Path, data: bytes):
    """Write a file whole or not at all."""
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(data)
    tmp.replace(path)


def import_zip(root: Path, data: bytes, overwrite=False):
    """Install the map folder(s) in a .zip - one map as Export makes it
    (<folder>/<folder>.map, map.ini, pictures, README.txt), or a pack of
    several, each in its own folder. Every entry is checked first: map files
    only, each inside its map's folder, no paths that climb out, sizes
    within limits; nothing is written unless all of it can be. Returns the
    installed folders' names."""
    if len(data) > MAX_ZIP_BYTES:
        raise MapError('That file is too big to be a map.')
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise MapError('That is not a .zip file.')
    entries = [e for e in archive.infolist() if not e.is_dir()]
    if sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
        raise MapError('That zip unpacks too big to be a map.')
    maps = [e for e in entries if e.filename.lower().endswith('.map')]
    if not maps:
        raise MapError('The zip holds no map (.map file).')
    if len(maps) > MAX_PACK:
        raise MapError(f'The zip holds {len(maps)} maps - at most {MAX_PACK} at a time.')
    folders = {}                                     # the folder in the zip -> the installed name
    for e in maps:
        parts = e.filename.replace('\\', '/').split('/')
        prefix = '/'.join(parts[:-1])
        if prefix in folders:
            raise MapError(f'Two maps share one folder in the zip: {prefix or "(the top)"}.')
        name = parts[-2] if len(parts) > 1 else Path(parts[-1]).stem
        if not FOLDER_NAME.match(name) or name in ('.', '..') or name.strip() != name:
            raise MapError(f'A map folder in the zip has an unusable name: {name!r}.')
        folders[prefix] = name
    if '' in folders and len(folders) > 1:
        raise MapError('With several maps in a zip, each must be in its own folder.')
    plan = {prefix: [] for prefix in folders}
    for e in entries:
        path = e.filename.replace('\\', '/')
        if path.rsplit('/', 1)[-1].lower() in ('readme.txt', 'readme.md') and path.count('/') <= 1 \
                and path.rsplit('/', 1)[0] not in folders:
            continue                                  # a share zip's own note, not part of a map
        prefix = path.rsplit('/', 1)[0] if '/' in path else ''
        if prefix not in folders:
            raise MapError(f'The zip holds a file outside its map folders: {path}')
        rest = path[len(prefix) + 1:] if prefix else path
        if rest in ('', '.', '..') or Path(rest).suffix.lower() not in ALLOWED_SUFFIXES:
            raise MapError(f'The zip holds a file a map does not need: {path}')
        plan[prefix].append((e, rest))
    names = list(folders.values())
    if len(set(n.lower() for n in names)) < len(names):
        raise MapError('Two maps in the zip have the same folder name.')
    there = [n for n in names if (root / n).exists()]
    if there and not overwrite:
        raise MapError(f'Already installed: {", ".join(there)}.')
    for prefix, name in folders.items():
        target = root / name
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        for e, rest in plan[prefix]:
            (target / rest).write_bytes(archive.read(e))
    return names


# Managing maps (the map manager: rename, prefixes, delete, restore, export several) -------------------------

MAX_PACK = 200                                       # maps in one import or export


def _new_name(name: str) -> str:
    """A folder name the game and Windows both accept, or MapError."""
    name = (name or '').strip()
    if not FOLDER_NAME.match(name) or name in ('.', '..') or name.endswith('.'):
        raise MapError(f'"{name}" can\'t be a map name (no \\ / : * ? " < > |, and not ending in a dot).')
    return name


def rename(root: Path, name: str, new_name: str) -> str:
    """Rename a map (active or inactive): its folder, the files named after it
    (the .map and its pictures) and the title line Map Forge keeps in map.ini.
    Returns the new folder name."""
    folder, active = _folder_anywhere(root, name)
    base = root if active else inactive_dir()
    other = inactive_dir() if active else root
    new = _new_name(new_name)
    if new == folder.name:
        return new
    target = base / new
    if target.exists() and target.resolve() != folder.resolve():
        raise MapError(f'A map named "{new}" already exists.')
    if other.is_dir() and (other / new).exists():
        raise MapError(f'A map named "{new}" already exists in {"inactive vault" if active else "BFME2 Maps"}.')
    stem = _map_file(folder).stem
    for f in list(folder.iterdir()):
        if f.suffix.lower() in ('.map', '.tga') and (f.stem == stem or f.stem.startswith(stem + '_')):
            f.rename(folder / (new + f.name[len(stem):]))
    ini = folder / 'map.ini'
    if ini.is_file():
        text = ini.read_text(encoding='cp1252', errors='replace')
        if text.startswith('; ') and SETTINGS_TAG not in text.splitlines()[0]:
            lines = text.splitlines(keepends=True)
            lines[0] = f'; {new}\n'
            _replace(ini, ''.join(lines).encode('cp1252', errors='replace'))
    if target.exists():                                # only the case changes: Windows needs a step between
        step = base / (new + '.renaming')
        folder.rename(step)
        folder = step
    folder.rename(target)
    _sync_group_rename(name, new)
    return new


def deactivate(root: Path, names):
    """Move map(s) out of BFME2's Maps folder into Map Forge's local inactive vault,
    so they stay safely on this PC without cluttering the in-game skirmish list."""
    vault = inactive_dir()
    vault.mkdir(parents=True, exist_ok=True)
    moved, problems = [], []
    for name in names:
        try:
            _valid_name(name)
        except MapError as error:
            problems.append(f'{name}: {error}')
            continue
        src = _folder_in(root, name)
        if src is None:
            if _folder_in(vault, name) is not None:
                continue                               # already inactive
            problems.append(f'{name}: not found in Maps folder')
            continue
        dst = vault / src.name
        if dst.exists():
            problems.append(f'{name}: a deactivated copy already exists')
            continue
        shutil.move(str(src), str(dst))
        moved.append(src.name)
    return moved, problems


def activate(root: Path, names):
    """Move deactivated map(s) from the PC's inactive vault back into BFME2's Maps folder."""
    vault = inactive_dir()
    root.mkdir(parents=True, exist_ok=True)
    moved, problems = [], []
    for name in names:
        try:
            _valid_name(name)
        except MapError as error:
            problems.append(f'{name}: {error}')
            continue
        src = _folder_in(vault, name)
        if src is None:
            if _folder_in(root, name) is not None:
                continue                               # already active
            problems.append(f'{name}: not found in inactive vault')
            continue
        dst = root / src.name
        if dst.exists():
            problems.append(f'{name}: an active map with that name is already installed')
            continue
        shutil.move(str(src), str(dst))
        moved.append(src.name)
    return moved, problems


def prefix(root: Path, names, text: str, remove=False):
    """Add a prefix to each map's name (or, with remove, take it off where it
    is there). Returns ({old: new}, [problems])."""
    if not text or not text.strip() and not remove:
        raise MapError('Type the prefix first.')
    done, problems = {}, []
    for name in names:
        if remove:
            if not name.startswith(text):
                continue
            new = name[len(text):].lstrip() or name
        else:
            if name.startswith(text):
                continue
            new = text + name
        try:
            done[name] = rename(root, name, new)
        except MapError as error:
            problems.append(f'{name}: {error}')
    return done, problems


def trash_dir() -> Path:
    """Where deleted maps wait (Map Forge's own folder - not the game's), for 30 days."""
    from companion import config
    return config.STORE / 'deleted-maps'


TRASH_DAYS = 30


def delete(root: Path, names):
    """Move active or inactive maps into Map Forge's trash, where they can
    be restored for 30 days (or permanently deleted from Trash). Every name
    is checked before anything moves. Returns their trash ids."""
    import time
    folders = [_folder_anywhere(root, n)[0] for n in names]
    if len(folders) > MAX_PACK:
        raise MapError(f'At most {MAX_PACK} maps at a time.')
    trash = trash_dir()
    trash.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y-%m-%d %H%M%S')
    ids = []
    for folder in folders:
        dest = trash / f'{stamp} {folder.name}'
        k = 2
        while dest.exists():
            dest = trash / f'{stamp} {folder.name} ({k})'
            k += 1
        shutil.move(str(folder), str(dest))
        ids.append(dest.name)
    return ids


def trash_list():
    """Maps in the trash, newest first: [{id, folder, deleted}]; ones older
    than 30 days are cleared out first."""
    import time
    trash = trash_dir()
    if not trash.is_dir():
        return []
    out = []
    for entry in trash.iterdir():
        if not entry.is_dir():
            continue
        age = time.time() - entry.stat().st_mtime
        if age > TRASH_DAYS * 86400:
            shutil.rmtree(entry, ignore_errors=True)
            continue
        parts = entry.name.split(' ', 2)
        folder = parts[2] if len(parts) == 3 else entry.name
        folder = re.sub(r' \(\d+\)$', '', folder)
        out.append(dict(id=entry.name, folder=folder, deleted=entry.stat().st_mtime))
    return sorted(out, key=lambda e: -e['deleted'])


def restore(root: Path, trash_id: str) -> str:
    """Put a deleted map back in the Maps folder (numbered if its name is taken). Returns its folder."""
    trash = trash_dir()
    if not FOLDER_NAME.match(trash_id or '') or trash_id in ('.', '..'):
        raise MapError('Not a deleted map.')
    entry = trash / trash_id
    if entry.resolve().parent != trash.resolve() or not entry.is_dir():
        raise MapError('That map is no longer in the trash.')
    item = next((e for e in trash_list() if e['id'] == trash_id), None)
    name = item['folder'] if item else trash_id
    target, k = root / name, 2
    while target.exists():
        target = root / f'{name} ({k})'
        k += 1
    shutil.move(str(entry), str(target))
    if target.name != name:                           # the files follow the folder's new name
        stem = _map_file(target).stem
        if stem != target.name:
            for f in list(target.iterdir()):
                if f.suffix.lower() in ('.map', '.tga') and (f.stem == stem or f.stem.startswith(stem + '_')):
                    f.rename(target / (target.name + f.name[len(stem):]))
    return target.name


def purge_trash(trash_id: str) -> str:
    """Permanently delete one map from Map Forge's trash."""
    trash = trash_dir()
    if not FOLDER_NAME.match(trash_id or '') or trash_id in ('.', '..'):
        raise MapError('Not a deleted map.')
    entry = trash / trash_id
    if entry.resolve().parent != trash.resolve() or not entry.is_dir():
        raise MapError('That map is no longer in the trash.')
    shutil.rmtree(entry)
    return trash_id


def empty_trash() -> int:
    """Permanently delete every map waiting in Map Forge's trash. Returns count removed."""
    trash = trash_dir()
    if not trash.is_dir():
        return 0
    removed = 0
    for entry in list(trash.iterdir()):
        if entry.is_dir() and entry.resolve().parent == trash.resolve():
            shutil.rmtree(entry)
            removed += 1
    return removed


PACK_README = """Maps from Map Forge
===================

{count} map(s), each in its own folder. Install them with Map Forge (Map Library -> Import .zip(s)),
or copy the folders into your BFME2 Maps folder (paste %APPDATA% into the Explorer address bar, then
My Battle for Middle-earth II Files\\Maps). Everyone in an online game needs the same copy.
"""


def export_many(root: Path, names):
    """Several maps (active or inactive) as one .zip, each in its own folder. Returns (file name, bytes)."""
    folders = [_folder_anywhere(root, n)[0] for n in names]
    if not folders:
        raise MapError('Pick the maps to export first.')
    if len(folders) > MAX_PACK:
        raise MapError(f'At most {MAX_PACK} maps at a time.')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for folder in folders:
            for f in sorted(folder.iterdir()):
                if f.is_file() and f.suffix.lower() in ALLOWED_SUFFIXES:
                    archive.write(f, f'{folder.name}/{f.name}')
        archive.writestr('README.txt', PACK_README.format(count=len(folders)).replace(chr(10), chr(13) + chr(10)))
    filename = f'{folders[0].name}.zip' if len(folders) == 1 else f'{len(folders)} maps.zip'
    return filename, buffer.getvalue()


# Studio inspection: load any custom or forged map into Forged Maps Studio ------------------------

_SITE_ALIASES = {
    'Outpost': 'Outpost', 'NeutralOutpost': 'Outpost', 'OutpostNeutral': 'Outpost',
    'Inn': 'Inn', 'InnNeutral': 'Inn', 'NeutralInn': 'Inn',
    'SignalFire': 'SignalFire', 'SignalFireNeutral': 'SignalFire', 'NeutralSignalFire': 'SignalFire',
    'ShipWright': 'ShipWright', 'ShipWrightNeutral': 'ShipWright', 'NeutralShipWright': 'ShipWright',
    'RuinedTower': 'RuinedTower', 'RuinedTowerSnow': 'RuinedTowerSnow',
}
_PLACE_LAYERS = {
    'Hamlet': 'settlement', 'Camp': 'camp', 'Ruins': 'ruin',
    'Monument': 'monument', 'Landmark': 'monument', 'Battlefield': 'battlefield',
}


def _clean_world_text(value: str | None) -> str:
    txt = str(value or '').strip()
    if not txt or txt.upper().startswith('MAP:'):
        return ''
    return txt


def _analyze_folder_for_studio(project_dir: Path, folder_name: str, source: str = 'library',
                               library_folder: str | None = None, library_active: bool | None = None):
    """Parse any BFME2 map folder inside a scratch project_dir into a Studio-compatible
    result object, and write preview.png and minimap.png beside it."""
    import math
    from types import SimpleNamespace
    import numpy as np
    from PIL import Image
    from companion import overlays
    from companion.biomes.ecology import kind as obj_kind
    from companion.generation import fastflood, preview as preview_module

    map_path = _map_file(project_dir)
    try:
        m = _read_map(map_path)
    except Exception as error:
        raise MapError(f'Could not read "{map_path.name}" as a BFME2 map ({error}).')

    hm = m.heightmap()
    border = int(hm['border'])
    w_cells = max(1, int(hm['width']) - 2 * border)
    h_cells = max(1, int(hm['height']) - 2 * border)
    ex, ey = w_cells * 10.0, h_cells * 10.0
    world = _world(m)
    ini = _ini_text(project_dir)
    cfg = settings_of(ini)
    first = ini.splitlines()[0] if ini else ''
    ini_title = first[2:].strip() if first.startswith('; ') and not first.startswith(SETTINGS_TAG) else ''
    title = ini_title or _clean_world_text(world.get('mapName')) or folder_name or map_path.stem
    cam_height = world.get('cameraMaxHeight')

    # Scan objects: starts, farms, lairs, capturable sites, places, trees/shrubs/rocks/ambience
    raw_starts = []
    raw_farms = []
    raw_lairs = []
    raw_sites = []
    raw_places = []
    trees = shrubs = boulders = houses = sounds = crows = 0
    sound_bed = None

    for o in m.objects():
        tpl = str(o.get('template', ''))
        x, y = float(o.get('x', 0.0)), float(o.get('y', 0.0))
        props = {k: v for k, _, v in o.get('properties', ())}
        layer = str(props.get('objectLayer', ''))
        tl = tpl.lower()
        if tpl == '*Waypoints/Waypoint':
            match = re.fullmatch(r'Player_(\d+)_Start', str(props.get('waypointName', '')))
            if match:
                raw_starts.append((int(match.group(1)), x, y))
            continue
        if tl == 'farmtemplate' or tl.startswith('farmtemplate'):
            raw_farms.append((x, y))
        elif tpl.endswith('Lair') or tpl.endswith('LairSnow'):
            raw_lairs.append((tpl, x, y))
        elif tpl in _SITE_ALIASES:
            raw_sites.append((_SITE_ALIASES[tpl], x, y))
        else:
            if layer in _PLACE_LAYERS:
                pkind = _PLACE_LAYERS[layer]
                if pkind == 'settlement':
                    houses += 1
                raw_places.append((pkind, x, y))
            k = obj_kind(tpl)
            if k == 'tree' or layer == 'FeatureTrees':
                trees += 1
            elif k == 'shrub' or layer == 'GroundCover':
                shrubs += 1
            elif 'Rock' in layer or 'Scree' in layer or 'Boulder' in layer or 'Stones' in layer or 'rock' in tl or 'boulder' in tl:
                boulders += 1
            if tl.startswith('ambstream_'):
                sound_bed = tpl
            elif tl.startswith('amb') or 'sound' in layer.lower():
                sounds += 1
            if 'crow' in tl:
                crows += 1

    raw_starts.sort()
    starts = [(x, y) for _, x, y in raw_starts]

    def nearest_start(x, y):
        if not starts:
            return 0
        return min(range(len(starts)), key=lambda i: math.dist((x, y), starts[i]))

    farms = [(x, y, nearest_start(x, y)) for x, y in raw_farms]
    placed_lairs = [(k, x, y, nearest_start(x, y)) for k, x, y in raw_lairs]
    placed_sites = [(k, x, y, nearest_start(x, y)) for k, x, y in raw_sites]

    # Cluster scenery places so a hamlet of 8 houses becomes one hover marker
    places = []
    for pkind, x, y in raw_places:
        if all(pk != pkind or math.dist((x, y), (px, py)) > 360.0 for pk, px, py in places):
            places.append((pkind, x, y))

    # Water areas (StandingWaterAreas -> lakes, RiverAreas -> rivers/streams)
    lakes = []
    placed_rivers = []
    try:
        from mapworkshop.mapkit.graphics import records
        chunk_names = {m.names[c.name_id] for c in m.chunks}
        if 'StandingWaterAreas' in chunk_names:
            for area in records(m, 'StandingWaterAreas'):
                pts = area.get('points') or []
                if len(pts) >= 3:
                    xs = [float(p[0]) for p in pts]
                    ys = [float(p[1]) for p in pts]
                    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
                    rad = max(80.0, sum(math.dist((cx, cy), (px, py)) for px, py in zip(xs, ys)) / len(pts))
                    lakes.append(dict(center=(cx, cy), radius=rad))
        if 'RiverAreas' in chunk_names:
            for area in records(m, 'RiverAreas'):
                cs = area.get('cross_sections') or []
                if len(cs) >= 2:
                    line = [((float(p[0]) + float(p[2])) / 2.0, (float(p[1]) + float(p[3])) / 2.0) for p in cs]
                    widths = [math.hypot(float(p[2]) - float(p[0]), float(p[3]) - float(p[1])) for p in cs]
                    avg_w = sum(widths) / len(widths) if widths else 120.0
                    placed_rivers.append(dict(kind='stream' if avg_w < 140 else 'river', width=avg_w, line=line))
    except Exception:
        pass

    # Playability & territory balance checks read directly from the map's grids
    z_play, depth_play, imp_play = overlays._grids(m)
    dy, dx = np.gradient(z_play, 10.0)
    slope = np.hypot(dx, dy)
    wet = depth_play > 0
    deep = depth_play > overlays.DEEP
    blocked = imp_play | deep | (slope > overlays.IMPASSABLE_SLOPE)
    walk = ~blocked

    def cell_of(wx, wy):
        r = max(0, min(z_play.shape[0] - 1, int(round(wy / 10.0))))
        c = max(0, min(z_play.shape[1] - 1, int(round(wx / 10.0))))
        return r, c

    def snap_walk(r, c):
        if walk[r, c]:
            return r, c
        for rad in range(1, 14):
            r0, r1 = max(0, r - rad), min(z_play.shape[0], r + rad + 1)
            c0, c1 = max(0, c - rad), min(z_play.shape[1], c + rad + 1)
            ys, xs = np.nonzero(walk[r0:r1, c0:c1])
            if ys.size:
                return int(r0 + ys[0]), int(c0 + xs[0])
        return r, c

    checks = {}
    warnings = []
    if starts:
        start_cells = [snap_walk(*cell_of(x, y)) for x, y in starts]
        reached0 = fastflood.flood(walk, [start_cells[0]])
        connected = all(bool(reached0[r, c]) for r, c in start_cells)
        checks['starts_connected'] = connected
        if not connected and len(starts) > 1:
            ports = sum(1 for k, *_ in placed_sites if k == 'ShipWright')
            if ports:
                warnings.append(f'Bases are separated by deep water ({ports} port{"s" if ports != 1 else ""} available for naval crossings).')
            else:
                warnings.append('Some player starts cannot reach each other over walkable land.')
        own_reach = {}
        for i, rc in enumerate(start_cells):
            own_reach[i] = reached0 if reached0[rc] else fastflood.flood(walk, [rc])
        unreachable = sum(1 for fx, fy, s in farms if not own_reach[s][snap_walk(*cell_of(fx, fy))])
        checks['farm_sites'] = len(farms)
        checks['farm_sites_unreachable'] = unreachable
        if not farms:
            warnings.append('No FarmTemplate AI farm markers found — skirmish AI players may struggle to build an economy.')
        elif unreachable:
            warnings.append(f'{unreachable} AI farm marker{"s" if unreachable != 1 else ""} cannot be reached on foot from their nearest fortress.')
        buildable_fracs = []
        yy, xx = np.ogrid[:z_play.shape[0], :z_play.shape[1]]
        for x, y in starts:
            r, c = cell_of(x, y)
            disk = ((yy - r) ** 2 + (xx - c) ** 2) <= 45 ** 2
            if disk.any():
                ok_cells = (~blocked & ~wet & (slope <= overlays.MAX_BUILD_SLOPE))[disk]
                buildable_fracs.append(float(ok_cells.mean()))
        checks['start_buildable'] = round(min(buildable_fracs), 3) if buildable_fracs else 1.0
        if len(starts) > 1:
            try:
                from mapworkshop.mapkit.checks import strategy
                analysis, *_ = strategy.analyse(m)
                shares = [p['territory_share'] for p in analysis['players']]
                if shares:
                    ideal = 1.0 / len(shares)
                    checks['territory_spread'] = round(max(abs(s - ideal) for s in shares) / ideal, 3)
            except Exception:
                pass
    else:
        checks['starts_connected'] = True
        checks['start_buildable'] = 1.0
        checks['farm_sites'] = len(farms)
        checks['farm_sites_unreachable'] = 0
        warnings.append('No Player_N_Start skirmish waypoints were found in this map.')

    if trees > 1200:
        warnings.append(f'{trees:,} trees placed (BFME2 draws up to 1,200 trees at once).')
    if shrubs > 2000:
        warnings.append(f'{shrubs:,} shrubs placed (BFME2 draws up to 2,000 shrubs at once).')

    # Recover region mix when the custom map was originally forged by Map Forge
    weights = {}
    origin = None
    if isinstance(cfg, dict) and isinstance(cfg.get('polygon'), list) and len(cfg['polygon']) >= 3:
        try:
            from shapely.geometry import Polygon
            from companion.biomes import blend
            poly = Polygon(cfg['polygon'])
            if not poly.is_valid or poly.area <= 0:
                poly = poly.buffer(0)
            if poly.area > 0:
                raw_w = blend.overlap_weights(poly)
                tot_w = sum(raw_w.values())
                if tot_w > 0:
                    weights = {k: v / tot_w for k, v in raw_w.items() if v > 0}
                c_pt = poly.centroid
                origin = (float(c_pt.x), float(c_pt.y))
        except Exception:
            pass

    falling = _falling(ini)
    atmo = (cfg.get('atmosphere') if isinstance(cfg, dict) and cfg.get('atmosphere') not in (None, 'auto') else None) or (
        falling if falling != 'none' else 'clear'
    )
    realm = (cfg.get('realm') if isinstance(cfg, dict) and cfg.get('realm') in ('surface', 'underground') else 'surface')
    landform = (cfg.get('landform') if isinstance(cfg, dict) and cfg.get('landform') not in (None, 'auto') else 'custom')
    landmass = (cfg.get('landmass') if isinstance(cfg, dict) and cfg.get('landmass') not in (None, 'auto') else 'continent')
    waterform = (cfg.get('water') if isinstance(cfg, dict) and cfg.get('water') not in (None, 'auto') else 'auto')
    features = dict(
        landform=landform, realm=realm, waterform=waterform, landmass=landmass,
        rock=(cfg.get('rock') if isinstance(cfg, dict) and cfg.get('rock') else 'auto'),
        atmosphere=atmo, houses=houses, set_pieces=0, planned={}, pocket=0,
        farm_min=(cfg.get('farm_min') if isinstance(cfg, dict) else None),
        width_cells=w_cells, height_cells=h_cells, camera_height=cam_height,
    )
    for pkind, _, _ in places:
        features[pkind] = features.get(pkind, 0) + 1

    world_desc = _clean_world_text(world.get('mapDescription'))
    if not world_desc:
        origin_lbl = 'Map Forge map' if cfg else 'Custom BFME2 map'
        where_lbl = (
            ('active in BFME2' if library_active else 'stored on PC')
            if source == 'library' else 'loaded from file'
        )
        world_desc = f'{origin_lbl} ({w_cells} × {h_cells} cells, {len(starts)} player{"s" if len(starts) != 1 else ""}) — {where_lbl}.'

    # Render crisp top-down Plan image & lobby minimap into project_dir
    preview_img = preview_module.render_map(m, size=900)
    preview_img.convert('RGB').save(project_dir / 'preview.png')
    minimap_img = _minimap_rgba_in_folder(project_dir)
    if minimap_img is None:
        try:
            minimap_img = _render_minimap_from_map(m, starts, below=(realm == 'underground'))
        except Exception:
            minimap_img = preview_img.convert('RGBA').resize((256, 256), Image.Resampling.LANCZOS)
    minimap_img.convert('RGBA').save(project_dir / 'minimap.png')

    return SimpleNamespace(
        title=title,
        description=world_desc,
        map=m,
        profile=SimpleNamespace(weights=weights, origin=origin),
        starts=starts,
        lair_counts={},
        placed_lairs=placed_lairs,
        lair_fairness=[],
        site_counts={},
        placed_sites=placed_sites,
        site_fairness=[],
        placed_rivers=placed_rivers,
        farms=farms,
        features=features,
        roads=dict(road=None, road_segments=0, trail_segments=0),
        vegetation=dict(
            tree_buffer=trees, shrub_buffer=shrubs, BoulderGroups=boulders,
            ambience=dict(sounds=sounds, stream=sound_bed, crows=crows),
        ),
        schematic_image=None,
        preview_image=preview_img,
        minimap_image=minimap_img,
        seed=cfg.get('seed') if isinstance(cfg, dict) else None,
        ini=ini,
        checks=checks,
        warnings=warnings,
        lakes=lakes,
        places=places,
        fords=[],
        extent=(ex, ey),
        odds=[],
        facts={},
        custom=True,
        source=source,
        library_folder=library_folder,
        library_active=library_active,
        recipe_settings=cfg if isinstance(cfg, dict) else None,
        has_origin=False,
    )


def load_for_studio(root: Path, folder_name: str, project_dir: Path):
    """Copy a map from the Map Library (active or stored on PC) into a scratch Studio
    project_dir and analyze it for full Forged Maps Studio inspection."""
    src_folder, active = _folder_anywhere(root, folder_name)
    project_dir.mkdir(parents=True, exist_ok=True)
    for f in src_folder.iterdir():
        if f.is_file() and f.suffix.lower() in ALLOWED_SUFFIXES:
            shutil.copy2(f, project_dir / f.name)
    return _analyze_folder_for_studio(
        project_dir, src_folder.name, source='library',
        library_folder=src_folder.name, library_active=active,
    )


def load_upload_for_studio(filename: str, data: bytes, project_dir: Path):
    """Load an uploaded .zip map archive or raw .map file into a scratch Studio
    project_dir for inspection without installing it into BFME2."""
    if not data:
        raise MapError('That file is empty.')
    fname = Path(filename or 'CustomMap.map').name
    is_zip = fname.lower().endswith('.zip') or data[:4] == b'PK\x03\x04'
    if is_zip:
        if len(data) > MAX_ZIP_BYTES:
            raise MapError('That zip is too big to be a map.')
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise MapError('That is not a valid .zip file.')
        entries = [e for e in archive.infolist() if not e.is_dir()]
        if sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
            raise MapError('That zip unpacks too big to be a map.')
        maps = [e for e in entries if e.filename.lower().endswith('.map')]
        if not maps:
            raise MapError('The zip holds no map (.map file).')
        first_parts = maps[0].filename.replace('\\', '/').split('/')
        prefix = '/'.join(first_parts[:-1])
        folder_name = first_parts[-2] if len(first_parts) > 1 else Path(first_parts[-1]).stem
        if not FOLDER_NAME.match(folder_name) or folder_name in ('.', '..'):
            folder_name = 'CustomMap'
        selected = []
        for e in entries:
            path = e.filename.replace('\\', '/')
            entry_prefix = path.rsplit('/', 1)[0] if '/' in path else ''
            if entry_prefix != prefix:
                continue
            rest = path[len(prefix) + 1:] if prefix else path
            if rest in ('', '.', '..') or '/' in rest or Path(rest).suffix.lower() not in ALLOWED_SUFFIXES:
                continue
            selected.append((e, rest))
        project_dir.mkdir(parents=True, exist_ok=True)
        for e, rest in selected:
            (project_dir / rest).write_bytes(archive.read(e))
        return _analyze_folder_for_studio(project_dir, folder_name, source='upload')

    # Raw .map file upload
    if len(data) > MAX_UNPACKED_BYTES:
        raise MapError('That .map file is too large.')
    stem = Path(fname).stem.strip() or 'CustomMap'
    if not FOLDER_NAME.match(stem) or stem in ('.', '..') or stem.endswith('.'):
        stem = 'CustomMap'
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / f'{stem}.map').write_bytes(data)
    return _analyze_folder_for_studio(project_dir, stem, source='upload')


def install_studio_copy(root: Path, project_dir: Path, target_name: str) -> Path:
    """Install a custom map inspected in Studio into BFME2's active Maps folder without
    re-encoding its .map bytes, preserving all scripts and custom assets."""
    clean = _new_name(target_name)
    stem = _map_file(project_dir).stem
    root.mkdir(parents=True, exist_ok=True)
    target = root / clean
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for f in project_dir.iterdir():
        if not f.is_file() or f.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        dest_name = f.name
        if f.suffix.lower() in ('.map', '.tga') and (f.stem == stem or f.stem.startswith(stem + '_')):
            dest_name = clean + f.name[len(stem):]
        shutil.copy2(f, target / dest_name)
    return target


def remove_inactive_shadow(folder_name: str) -> None:
    """If an installed map also had an earlier Stored-on-PC copy under the same
    folder name, remove the stale inactive copy so active/inactive stay unique."""
    vault = inactive_dir()
    if not vault.is_dir():
        return
    low = (folder_name or '').lower()
    for entry in list(vault.iterdir()):
        if entry.is_dir() and entry.name.lower() == low:
            shutil.rmtree(entry, ignore_errors=True)


def store_for_later(root: Path, project_dir: Path, target_name: str, is_custom: bool = False) -> Path:
    """Save a forged or uploaded map straight to Map Forge's local inactive vault
    (Stored on PC) without installing it into BFME2's live Maps folder."""
    vault = inactive_dir()
    vault.mkdir(parents=True, exist_ok=True)
    if is_custom:
        clean = _new_name(target_name)
    else:
        clean = ''.join(c for c in (target_name or '') if c.isalnum()) or 'GeneratedMap'
        clean = _new_name(clean)
    if root.is_dir():
        for existing in root.iterdir():
            if existing.is_dir() and existing.name.lower() == clean.lower():
                raise MapError(f'"{existing.name}" is already active in BFME2 — choose another name or deactivate it in Map Library first.')
    if is_custom:
        return install_studio_copy(vault, project_dir, clean)
    from companion.bridge import build
    return build.install(project_dir, clean, target_dir=vault)


# Map groups (many-to-many collections stored in Map Forge's own data folder) -------------------

GROUP_COLORS = ['#d48a28', '#c94d3b', '#5a9650', '#4e8eb8', '#9b6bc2', '#b58c58']
_PREFIX_FORBIDDEN = re.compile(r'[\\/:*?"<>|]')
_HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')
_GROUPS_LOCK = threading.RLock()


def groups_file() -> Path:
    """Where user-defined Map Library groups are stored on this PC."""
    from companion import config
    return config.STORE / 'map-groups.json'


def _load_groups_raw() -> list[dict]:
    with _GROUPS_LOCK:
        path = groups_file()
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return []
    raw = data.get('groups') if isinstance(data, dict) else (data if isinstance(data, list) else [])
    out = []
    for g in raw or []:
        if not isinstance(g, dict) or not g.get('id') or not g.get('name'):
            continue
        maps = []
        seen = set()
        for m in g.get('maps') or []:
            if isinstance(m, str) and m.strip() and m.lower() not in seen:
                seen.add(m.lower())
                maps.append(m)
        color = g.get('color') if isinstance(g.get('color'), str) and _HEX_COLOR.match(g['color']) else GROUP_COLORS[0]
        out.append(dict(
            id=str(g['id']),
            name=str(g['name']).strip(),
            prefix=str(g.get('prefix') or ''),
            color=color,
            maps=maps,
        ))
    return out


def _save_groups_raw(groups: list[dict]) -> None:
    with _GROUPS_LOCK:
        path = groups_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({'version': 1, 'groups': groups}, indent=2).encode('utf-8')
        tmp = path.with_name(f'{path.name}.{uuid.uuid4().hex[:8]}.tmp')
        try:
            tmp.write_bytes(payload)
            for attempt in range(6):
                try:
                    tmp.replace(path)
                    return
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.02 * (attempt + 1))
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)


def _groups_by_folder() -> dict[str, list[str]]:
    by_folder: dict[str, list[str]] = {}
    for g in _load_groups_raw():
        gid = g['id']
        for m in g['maps']:
            by_folder.setdefault(m.lower(), []).append(gid)
    return by_folder


def _sync_group_rename(old_name: str, new_name: str) -> None:
    """Keep every group pointing at a map when that map is renamed or prefixed."""
    if not old_name or old_name == new_name:
        return
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        if not groups:
            return
        old_low = old_name.lower()
        changed = False
        for g in groups:
            updated = []
            seen = set()
            hit = False
            for m in g['maps']:
                cand = new_name if m.lower() == old_low else m
                if m.lower() == old_low:
                    hit = True
                if cand.lower() not in seen:
                    seen.add(cand.lower())
                    updated.append(cand)
            if hit:
                g['maps'] = updated
                changed = True
        if changed:
            _save_groups_raw(groups)


def _valid_group_name(name: str) -> str:
    clean = (name or '').strip()
    if not clean or len(clean) > 60:
        raise MapError('Group name must be 1 to 60 characters.')
    return clean


def _valid_group_prefix(prefix_text: str) -> str:
    text = str(prefix_text or '')
    if len(text) > 40:
        raise MapError('Prefix must be 40 characters or fewer.')
    if text and _PREFIX_FORBIDDEN.search(text):
        raise MapError('Prefix cannot include \\ / : * ? " < > |.')
    return text


def _valid_group_color(color: str | None) -> str:
    if isinstance(color, str) and _HEX_COLOR.match(color.strip()):
        return color.strip()
    return GROUP_COLORS[0]


def _existing_maps_index(root: Path) -> dict[str, dict]:
    out = {}
    for item in _scan_dir(root, True):
        out[item['folder'].lower()] = item
    for item in _scan_dir(inactive_dir(), False):
        out.setdefault(item['folder'].lower(), item)
    return out


def _enrich_group(g: dict, index: dict[str, dict]) -> dict:
    existing = []
    active_count = 0
    inactive_count = 0
    for m in g['maps']:
        info = index.get(m.lower())
        if info is None:
            continue
        existing.append(info['folder'])
        if info['active']:
            active_count += 1
        else:
            inactive_count += 1
    return dict(
        id=g['id'],
        name=g['name'],
        prefix=g.get('prefix', ''),
        color=g.get('color', GROUP_COLORS[0]),
        maps=existing,
        count=len(existing),
        active_count=active_count,
        inactive_count=inactive_count,
    )


def _find_group(groups: list[dict], group_id: str) -> dict:
    for g in groups:
        if g['id'] == group_id:
            return g
    raise MapError('No such map group.')


def list_groups(root: Path) -> list[dict]:
    """Every map group with live member lists and active/stored counts."""
    index = _existing_maps_index(root)
    return [_enrich_group(g, index) for g in _load_groups_raw()]


def create_group(root: Path, name: str, prefix: str = '', color: str | None = None,
                 maps: list[str] | None = None) -> dict:
    clean = _valid_group_name(name)
    pref = _valid_group_prefix(prefix)
    col = _valid_group_color(color)
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        if any(g['name'].lower() == clean.lower() for g in groups):
            raise MapError(f'A group named "{clean}" already exists.')
        index = _existing_maps_index(root)
        members = []
        seen = set()
        for folder in maps or []:
            info = index.get(str(folder).lower())
            if info is not None and info['folder'].lower() not in seen:
                seen.add(info['folder'].lower())
                members.append(info['folder'])
        entry = dict(id='g_' + uuid.uuid4().hex[:10], name=clean, prefix=pref, color=col, maps=members)
        groups.append(entry)
        _save_groups_raw(groups)
        return _enrich_group(entry, index)


def update_group(root: Path, group_id: str, name: str | None = None,
                 prefix: str | None = None, color: str | None = None) -> dict:
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        g = _find_group(groups, group_id)
        if name is not None:
            clean = _valid_group_name(name)
            if any(other['id'] != group_id and other['name'].lower() == clean.lower() for other in groups):
                raise MapError(f'A group named "{clean}" already exists.')
            g['name'] = clean
        if prefix is not None:
            g['prefix'] = _valid_group_prefix(prefix)
        if color is not None:
            g['color'] = _valid_group_color(color)
        _save_groups_raw(groups)
        return _enrich_group(g, _existing_maps_index(root))


def delete_group(root: Path, group_id: str, delete_maps: bool = False) -> dict:
    """Delete a group. With delete_maps=False, only the group is removed and its
    maps stay safe in the Library. With delete_maps=True, its member maps are
    also moved to Map Forge's 30-day Trash."""
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        g = _find_group(groups, group_id)
        index = _existing_maps_index(root)
        members = [index[m.lower()]['folder'] for m in g['maps'] if m.lower() in index]
        trashed = []
        if delete_maps and members:
            trashed = delete(root, members)
        remaining = [other for other in groups if other['id'] != group_id]
        _save_groups_raw(remaining)
        return dict(id=group_id, name=g['name'], deleted_maps=bool(delete_maps), trashed=trashed, count=len(members))


def add_maps_to_group(root: Path, group_id: str, folders: list[str]) -> dict:
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        g = _find_group(groups, group_id)
        index = _existing_maps_index(root)
        seen = {m.lower() for m in g['maps']}
        for folder in folders or []:
            info = index.get(str(folder).lower())
            if info is None:
                raise MapError(f'No map "{folder}" in the library.')
            if info['folder'].lower() not in seen:
                seen.add(info['folder'].lower())
                g['maps'].append(info['folder'])
        _save_groups_raw(groups)
        return _enrich_group(g, index)


def remove_maps_from_group(root: Path, group_id: str, folders: list[str]) -> dict:
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        g = _find_group(groups, group_id)
        drop = {str(f).lower() for f in (folders or [])}
        g['maps'] = [m for m in g['maps'] if m.lower() not in drop]
        _save_groups_raw(groups)
        return _enrich_group(g, _existing_maps_index(root))


def move_maps_between_groups(root: Path, folders: list[str], from_group_id: str | None = None,
                             to_group_id: str | None = None, copy: bool = False) -> dict:
    """Move or copy map(s) between groups (used by drag-and-drop and quick buttons).
    When to_group_id is None, removes from from_group_id (or all groups if from_group_id is also None)."""
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        index = _existing_maps_index(root)
        resolved = []
        for folder in folders or []:
            info = index.get(str(folder).lower())
            if info is None:
                raise MapError(f'No map "{folder}" in the library.')
            resolved.append(info['folder'])
        if not resolved:
            raise MapError('Pick at least one map first.')
        low_set = {f.lower() for f in resolved}

        if to_group_id:
            dst = _find_group(groups, to_group_id)
            seen = {m.lower() for m in dst['maps']}
            for f in resolved:
                if f.lower() not in seen:
                    seen.add(f.lower())
                    dst['maps'].append(f)
            if from_group_id and not copy and from_group_id != to_group_id:
                src = _find_group(groups, from_group_id)
                src['maps'] = [m for m in src['maps'] if m.lower() not in low_set]
        else:
            if from_group_id:
                src = _find_group(groups, from_group_id)
                src['maps'] = [m for m in src['maps'] if m.lower() not in low_set]
            else:
                for g in groups:
                    g['maps'] = [m for m in g['maps'] if m.lower() not in low_set]

        _save_groups_raw(groups)
        return dict(groups=[_enrich_group(g, index) for g in groups], folders=resolved, copied=bool(copy))


def set_map_groups(root: Path, folder: str, group_ids: list[str]) -> list[str]:
    """Assign a single map to an exact set of groups (many-to-many)."""
    target_path, _ = _folder_anywhere(root, folder)
    canonical = target_path.name
    low = canonical.lower()
    want = set(group_ids or [])
    with _GROUPS_LOCK:
        groups = _load_groups_raw()
        valid_ids = {g['id'] for g in groups}
        unknown = want - valid_ids
        if unknown:
            raise MapError('One or more chosen groups no longer exist.')
        for g in groups:
            has_it = any(m.lower() == low for m in g['maps'])
            if g['id'] in want and not has_it:
                g['maps'].append(canonical)
            elif g['id'] not in want and has_it:
                g['maps'] = [m for m in g['maps'] if m.lower() != low]
        _save_groups_raw(groups)
        return [g['id'] for g in groups if g['id'] in want]


def activate_group(root: Path, group_id: str, solo: bool = False) -> dict:
    """Activate every map in a group so it appears in BFME2. With solo=True,
    also deactivates every active map outside this group."""
    groups = _load_groups_raw()
    g = _find_group(groups, group_id)
    index = _existing_maps_index(root)
    members = [index[m.lower()]['folder'] for m in g['maps'] if m.lower() in index]
    member_low = {m.lower() for m in members}
    deactivated, problems = [], []
    if solo:
        others = [info['folder'] for key, info in index.items() if info['active'] and key not in member_low]
        if others:
            deactivated, p_deact = deactivate(root, others)
            problems.extend(p_deact)
    to_activate = [m for m in members if not index[m.lower()]['active']]
    activated, p_act = activate(root, to_activate)
    problems.extend(p_act)
    return dict(group=g['name'], activated=activated, deactivated=deactivated, problems=problems)


def deactivate_group(root: Path, group_id: str) -> dict:
    """Deactivate every active map in a group (moves them to Stored on PC)."""
    groups = _load_groups_raw()
    g = _find_group(groups, group_id)
    index = _existing_maps_index(root)
    members = [index[m.lower()]['folder'] for m in g['maps'] if m.lower() in index and index[m.lower()]['active']]
    deactivated, problems = deactivate(root, members)
    return dict(group=g['name'], deactivated=deactivated, problems=problems)


def apply_group_prefix(root: Path, group_id: str, new_prefix: str | None = None,
                       remove: bool = False, replace_old: bool = True) -> dict:
    """Assign, edit/swap, or remove a lobby prefix for every map in a group.
    When editing a group's prefix from an old prefix to a new one (replace_old=True),
    replaces the old prefix on member maps cleanly instead of stacking prefixes."""
    groups = _load_groups_raw()
    g = _find_group(groups, group_id)
    old_prefix = g.get('prefix') or ''
    index = _existing_maps_index(root)
    members = [index[m.lower()]['folder'] for m in g['maps'] if m.lower() in index]

    if remove:
        target = _valid_group_prefix(new_prefix if new_prefix is not None else old_prefix)
        if not target:
            raise MapError('No prefix to remove.')
        done, problems = prefix(root, members, target, remove=True)
        groups = _load_groups_raw()
        g_fresh = _find_group(groups, group_id)
        if not old_prefix or target == old_prefix:
            g_fresh['prefix'] = ''
            _save_groups_raw(groups)
        return dict(renamed=done, problems=problems, group=_enrich_group(g_fresh, _existing_maps_index(root)))

    target = _valid_group_prefix(new_prefix if new_prefix is not None else old_prefix)
    if not target or not target.strip():
        raise MapError('Type the group prefix first.')

    g['prefix'] = target
    _save_groups_raw(groups)

    done, problems = {}, []
    for name in members:
        if replace_old and old_prefix and old_prefix != target and name.startswith(old_prefix):
            rest = name[len(old_prefix):].lstrip()
            desired = (target + rest) if rest else name
        elif name.startswith(target):
            continue
        else:
            desired = target + name
        if desired == name:
            continue
        try:
            done[name] = rename(root, name, desired)
        except MapError as error:
            problems.append(f'{name}: {error}')
    groups_after = _load_groups_raw()
    g_after = _find_group(groups_after, group_id)
    return dict(renamed=done, problems=problems, group=_enrich_group(g_after, _existing_maps_index(root)))


def export_group(root: Path, group_id: str) -> tuple[str, bytes]:
    """Export every map in a group as a single .zip archive."""
    groups = _load_groups_raw()
    g = _find_group(groups, group_id)
    index = _existing_maps_index(root)
    members = [index[m.lower()]['folder'] for m in g['maps'] if m.lower() in index]
    if not members:
        raise MapError(f'Group "{g["name"]}" has no maps to export.')
    _, data = export_many(root, members)
    safe = _PREFIX_FORBIDDEN.sub('', g['name']).strip().rstrip('.') or 'group'
    return f'{safe}.zip', data


def write_studio_working_files(folder: Path, result, *, write_map: bool = True,
                               write_origin: bool = False, clear_caches: bool = True, write_preview: bool = True):
    """Persist a Studio scratch project's preview, minimap, uncompressed working .map,
    and map.ini, invalidating cached overlays and 3D meshes."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if write_preview and getattr(result, 'preview_image', None) is not None:
        result.preview_image.convert('RGB').save(folder / 'preview.png')
    if getattr(result, 'minimap_image', None) is not None:
        result.minimap_image.save(folder / 'minimap.png')
    if write_origin and getattr(result, 'schematic_image', None) is not None and getattr(result, 'has_origin', True):
        result.schematic_image.convert('RGB').save(folder / 'origin.jpg', quality=85)
    if write_map and getattr(result, 'map', None) is not None:
        existing = sorted(folder.glob('*.map'))
        if existing:
            map_path = existing[0]
        else:
            native = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
            map_path = folder / f'{native}.map'
        _replace(map_path, result.map.encode())
        if getattr(result, 'ini', None) is not None:
            _replace(folder / 'map.ini', result.ini.encode('cp1252', errors='replace'))
    if clear_caches:
        for stale in list(folder.glob('overlay_*.png')) + [folder / 'scene3d.json', folder / 'scene3d.bin']:
            try:
                if stale.exists():
                    stale.unlink()
            except OSError:
                pass
        eng_dir = folder / 'engine'
        if eng_dir.is_dir():
            shutil.rmtree(eng_dir, ignore_errors=True)
