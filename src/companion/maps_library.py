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


def _folder(root: Path, name: str) -> Path:
    """A map folder directly inside the Maps folder, by its own name."""
    if not FOLDER_NAME.match(name or '') or name in ('.', '..') or name.strip() != name:
        raise MapError('Not a map folder name.')
    path = (root / name)
    if path.resolve().parent != root.resolve() or not path.is_dir():
        raise MapError(f'No map folder "{name}" in the Maps folder.')
    return path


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


def list_maps(root: Path):
    """Every map folder in the Maps folder, newest first."""
    out = []
    if not root.is_dir():
        return out
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        maps = list(folder.glob('*.map'))
        if not maps:
            continue
        ini = _ini_text(folder)
        first = ini.splitlines()[0] if ini else ''
        title = first[2:].strip() if first.startswith('; ') else folder.name
        out.append(dict(folder=folder.name, title=title, forged=settings_of(ini) is not None,
                        modified=max(p.stat().st_mtime for p in maps)))
    return sorted(out, key=lambda m: -m['modified'])


def picture(root: Path, name: str):
    """The map's minimap drawing on parchment (a PIL image), or None."""
    from PIL import Image
    folder = _folder(root, name)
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
    folder = _folder(root, name)
    path = _map_file(folder)
    m = _read_map(path)
    world = _world(m)
    hm = m.heightmap()
    players = sum(1 for o in m.objects()
                  if re.fullmatch(r'Player_\d+_Start', str({k: v for k, _, v in o['properties']}.get('waypointName', ''))))
    ini = _ini_text(folder)
    first = ini.splitlines()[0] if ini else ''
    return dict(folder=folder.name, file=path.name, title=first[2:].strip() if first.startswith('; ') else folder.name,
                players=players, width=hm['width'] - 2 * hm['border'], height=hm['height'] - 2 * hm['border'],
                camera_height=world.get('cameraMaxHeight'), falling=_falling(ini), settings=settings_of(ini))


def edit(root: Path, name: str, camera_height=None, falling=None):
    """Change a map in place: its camera zoom-out limit (in the .map's
    WorldInfo) and/or what falls from the sky (the map.ini Weather block's
    rain or snow; fog kept). The light baked in when it was forged is left
    as it is. Returns the new details."""
    from mapworkshop.mapkit import weather
    from mapworkshop.mapkit.blank import set_world
    from companion.bridge.refpack import pack_map
    folder = _folder(root, name)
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
    """Install a map folder from a .zip (as Download for friends makes:
    <folder>/<folder>.map, map.ini, pictures, README.txt). Every entry is
    checked first: map files only, all inside one folder, no paths that
    climb out, sizes within limits. Returns the installed folder's name."""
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
    if len(maps) != 1:
        raise MapError('The zip must hold exactly one map (.map file).')
    parts = maps[0].filename.replace('\\', '/').split('/')
    prefix = '/'.join(parts[:-1])
    name = parts[-2] if len(parts) > 1 else Path(parts[-1]).stem
    if not FOLDER_NAME.match(name) or name in ('.', '..'):
        raise MapError('The map folder in the zip has an unusable name.')
    plan = []
    for e in entries:
        p = e.filename.replace('\\', '/')
        if p == 'README.txt':
            continue                                      # our share zips' own note, not part of the map
        if prefix and not p.startswith(prefix + '/'):
            raise MapError('The zip holds files outside the map folder.')
        rest = p[len(prefix) + 1:] if prefix else p
        if '/' in rest or rest in ('', '.', '..') or Path(rest).suffix.lower() not in ALLOWED_SUFFIXES:
            raise MapError(f'The zip holds a file a map does not need: {p}')
        plan.append((e, rest))
    target = root / name
    if target.exists():
        if not overwrite:
            raise MapError(f'A map folder "{name}" is already installed.')
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for e, rest in plan:
        (target / rest).write_bytes(archive.read(e))
    return name
