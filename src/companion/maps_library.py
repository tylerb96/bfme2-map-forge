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
    return sorted(out, key=lambda m: -m['modified'])


def picture(root: Path, name: str):
    """The map's minimap drawing on parchment (a PIL image), or None."""
    from PIL import Image
    folder, _ = _folder_anywhere(root, name)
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
            sheet = Image.new('RGBA', art.size, (232, 216, 172, 255))
            sheet.alpha_composite(art)
            return sheet.convert('RGB')
    return None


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
                falling=_falling(ini), settings=settings_of(ini))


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
