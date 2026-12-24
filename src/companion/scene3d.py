"""The 3D view's scene: what the page's WebGL viewer (web/static/view3d.js)
needs to draw a generated map, read back from the map's own .map file.

Built from the saved .map rather than from the generator's in-memory state,
so it shows exactly what was written (what the game will load) and works for
any map file. Everything is read from the map and the player's own install;
nothing here touches the network or writes outside the app's data folder.

- Ground: the height map (downsampled so the mesh stays near 512 x 512
  vertices: one mesh, smooth on integrated graphics) and, per cell, which of
  the map's terrain textures it shows. The page splats the game's own
  texture images (terrain_texture(), read from the install by the toolkit,
  cached as JPEGs in the app's data folder) by world position, as the game
  does: each texture repeats every 8 cells (BlendTileData: a texture class is
  a 4 x 4 grid of tiles, each covering 2 x 2 cells).
- Light: the map's own GlobalLighting for its time of day (the sun's
  direction and colours the game lights it with), and the weather preset's
  fog (mapkit.weather), by the map's atmosphere.
- Water: the standing water level (every lake, sea and river of a generated
  map stands at one level; rivers sit a unit above it).
- Objects: bases, farm sites, lairs, capturable sites, buildings and ruins,
  trees (by species shape), shrubs and rocks, as compact arrays the page
  draws as instanced low-poly shapes. Grass, footprints, sounds and other
  things drawn flat or not at all are left out.

The scene is cached beside the project (scene3d.json + scene3d.bin) and
built again when the .map is newer.
"""
import json
import re
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

SCENE_VERSION = 5                 # 5: pools (water areas above the main water: tarns, the editor's ponds)
MAX_MESH = 512                      # vertices along the longer side of the ground mesh
PLAYER_COLORS = ['#e35548', '#438fe5', '#55bd56', '#e3cb51', '#b56bea', '#42c6c3', '#f08a3c', '#e8e8e8']
SITES = ('Outpost', 'Inn', 'SignalFire', 'ShipWright', 'RuinedTower', 'RuinedTowerSnow')
BUILDING_LAYERS = {'Hamlet': 'house', 'Camp': 'camp', 'Ruins': 'ruin', 'RuinRubble': 'ruin', 'Monument': 'monument',
                   'Landmark': 'monument', 'PassRuins': 'ruin'}
ROCK_LAYERS = ('Scree', 'SteepScree', 'BoulderGroups', 'Boulders', 'Stones', 'Rocks', 'RockOutcrops')
SAFE_NAME = re.compile(r'^[A-Za-z0-9_]{1,64}$')


def _catalog():
    """Object name (lower case) -> its catalog entry (radius, size, type),
    from the toolkit's index of the install's objects (prewarmed at startup)."""
    try:
        from companion.biomes.library import _catalog_index
        return {e['name'].lower(): e for e in _catalog_index().get('objects', []) if isinstance(e, dict) and 'name' in e}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _catalog_cached():
    return _catalog()


def _tree_shape(name):
    """0 conifer (cone), 1 broadleaf (round crown), 2 dead or bare (trunk only),
    3 palm/tall (thin crown high up), by the template's name."""
    n = name.lower()
    if any(s in n for s in ('dead', 'burnt', 'snag', 'stump', 'bare', 'barren')):
        return 2
    if any(s in n for s in ('palm', 'mallorn', 'mellyrn', 'lorien')):
        return 3
    if any(s in n for s in ('evergreen', 'pine', 'ptree', 'fir', 'spruce', 'conifer', 'cedar', 'cypress', 'snowtree')):
        return 0
    return 1


def _size(name, catalog, default):
    entry = catalog.get(name.lower())
    r = entry.get('radius') if entry else None
    try:
        r = float(r)
    except (TypeError, ValueError):
        r = None
    return r if r and 2.0 <= r <= 400.0 else default


def _lighting(m):
    """The map's sun for its time of day: ambient and diffuse colours and the
    direction the light travels (x, y, z; z down), for the terrain and for
    objects. A neutral afternoon if the map has none."""
    sun = dict(time=2, terrain=dict(ambient=[.25, .25, .27], diffuse=[.75, .72, .65], direction=[.6, .5, -.6]),
               objects=dict(ambient=[.25, .25, .27], diffuse=[.8, .77, .7], direction=[.6, .5, -.6]))
    try:
        from mapworkshop.formats import lighting
        c = m.chunk('GlobalLighting')
        value = lighting.decode(c.data, c.version)
        tod = int(value.get('time_of_day') or 2)
        configs = value['configurations']
        config = configs[max(0, min(len(configs) - 1, tod - 1))]
        for light in config:
            if light.get('light_index') == 0 and light.get('target') in ('terrain', 'objects'):
                sun[light['target']] = dict(ambient=[float(v) for v in light['ambient']],
                                            diffuse=[float(v) for v in light['diffuse']],
                                            direction=[float(v) for v in light['direction']])
        sun['time'] = tod
    except Exception:
        pass
    return sun


def _weather(atmosphere):
    """Fog colour (0-1 rgb) and its start/end distances for the map's
    atmosphere, from the toolkit's weather presets; a light distance haze for
    a clear sky, darkness for the underworld."""
    name = str(atmosphere or 'clear')
    try:
        from mapworkshop.mapkit import weather
        if name.startswith('sun:'):
            preset = weather.SUNS.get(name[4:], {})
        else:
            preset = weather.PRESETS.get(name, {})
        fog = preset.get('fog')
    except Exception:
        fog = None
    if name == 'underground':
        fog = ((12, 11, 10), 2500, 9000)
    if not fog:
        fog = ((176, 196, 214), 6000, 22000)
    (r, g, b), start, end = fog
    return dict(name=name, color=[r / 255, g / 255, b / 255], near=float(start), far=float(end))


def _water_level(m):
    try:
        from mapworkshop.mapkit.checks.analyze import records
        areas = list(records(m, 'StandingWaterAreas'))
        for a in areas:
            if (a.get('id') == 1 or str(a.get('name', '')).lower() in ('water', 'editorwater')) and 'water_height' in a:
                return float(a['water_height'])
        if areas:
            best = max(
                (a for a in areas if 'water_height' in a and not str(a.get('name', '')).startswith('EditorPond')),
                key=lambda a: (
                    (max(p[0] for p in a['points']) - min(p[0] for p in a['points']))
                    * (max(p[1] for p in a['points']) - min(p[1] for p in a['points']))
                    if len(a.get('points') or ()) >= 3 else 0.0
                ),
                default=None,
            )
            if best is not None:
                return float(best['water_height'])
        rivers = [float(a['water_height']) - 1.0 for a in records(m, 'RiverAreas') if 'water_height' in a]
        return min(rivers) if rivers else None
    except Exception:
        return None


def _pools(m, main):
    """Water areas other than the main plane (falls' tarns and streams, the editor's lakes and ponds), each
    {'level', 'points'}: the 3D view draws them at their own heights."""
    try:
        from mapworkshop.mapkit.checks.analyze import records
        out = []
        for a in records(m, 'StandingWaterAreas'):
            pts = a.get('points') or ()
            if 'water_height' not in a or len(pts) < 3:
                continue
            if a.get('id') == 1 or str(a.get('name', '')).lower() in ('water', 'editorwater'):
                continue
            if main is not None and abs(float(a['water_height']) - main) < 0.5 and len(pts) == 4:
                continue                                   # the main plane under another name
            out.append(dict(level=float(a['water_height']), points=[[round(float(p[0]), 1), round(float(p[1]), 1)] for p in pts]))
        return out[:200]
    except Exception:
        return []


def build(map_source, atmosphere=None):
    """(scene dict, binary payload) for a .map Path or in-memory Map object. The payload holds
    the ground mesh's heights (Float32, world units, row-major from the south-
    west corner of the whole grid, border included) then each cell's texture
    index (Uint8); the dict says where."""
    from mapworkshop.formats.map import Map
    from mapworkshop.formats.terrain import decode_blend, playable_extent
    from companion.biomes.ecology import kind
    m = map_source if hasattr(map_source, 'heightmap') else Map(Path(map_source).read_bytes())
    hm = m.heightmap()
    border = int(hm['border'])
    z = (hm['elevations'] * 0.0390625).astype(np.float32)          # rows = y (south first), columns = x
    rows, cols = z.shape
    step = max(1, -(-max(rows, cols) // MAX_MESH))
    mesh = np.ascontiguousarray(z[::step, ::step])
    # Texture per cell: tile values are (class tile * 4 + quadrant); a class
    # covers cell_count class tiles from cell_start.
    chunk = m.chunk('BlendTileData')
    blend = decode_blend(chunk.data, chunk.version, m)
    tiles = blend['arrays']['tiles'].astype(np.int32) // 4
    starts = np.array([t['cell_start'] for t in blend['textures']] or [0])
    classes = np.clip(np.searchsorted(starts, tiles, side='right') - 1, 0, max(len(starts) - 1, 0)).astype(np.uint8)
    names = [t['name'] for t in blend['textures']]
    width, height = playable_extent(hm)

    from companion.studio_terrain import BRIDGE_KITS
    catalog = _catalog_cached()
    out = dict(starts=[], farms=[], lairs=[], sites=[], bridges=[], roads=[], buildings=[], trees=[], shrubs=[], rocks=[])
    pending_road = None
    for o in m.objects():
        template, x, y = o['template'], float(o['x']), float(o['y'])
        flags = int(o.get('flags', 0))
        if flags & 2:  # roads.START
            pending_road = (round(x), round(y), template)
            continue
        if flags & 4:  # roads.END
            if pending_road is not None:
                rx0, ry0, rtpl = pending_road
                rk = 1 if 'trail' in rtpl.lower() or 'foot' in rtpl.lower() else (2 if 'mordor' in rtpl.lower() else 0)
                out['roads'].append([rx0, ry0, round(x), round(y), rk])
                pending_road = None
            continue
        pending_road = None
        props = {k: v for k, _, v in o['properties']}
        layer = props.get('objectLayer', '')
        angle = round(float(o.get('angle') or 0.0), 3)
        if template == '*Waypoints/Waypoint':
            match = re.fullmatch(r'Player_(\d+)_Start', str(props.get('waypointName', '')))
            if match:
                n = int(match[1])
                out['starts'].append(dict(n=n, x=round(x), y=round(y), color=PLAYER_COLORS[(n - 1) % len(PLAYER_COLORS)]))
            continue
        if template == 'FarmTemplate':
            out['farms'].append([round(x), round(y)])
        elif template.endswith('Lair') or template.endswith('LairSnow'):
            out['lairs'].append(dict(x=round(x), y=round(y), name=template))
        elif template in SITES:
            out['sites'].append(dict(x=round(x), y=round(y), name=template))
        elif template in BRIDGE_KITS:
            kit = BRIDGE_KITS[template]
            sc = max(0.5, min(2.0, float(props.get('objectPrototypeScale', 1.0) or 1.0)))
            rr = max(0, min(rows - 1, int(round(y / 10.0)) + border))
            cc = max(0, min(cols - 1, int(round(x / 10.0)) + border))
            ground_z = float(z[rr, cc])
            # Stored object Z is terrain-relative; reconstruct actual bank/deck surface height.
            deck_z = ground_z + float(o.get('z') or 0.0) - kit['base'] * sc
            eff_angle = round(float(o.get('angle') or 0.0) + float(kit.get('angle_offset', 0.0)), 3)
            out['bridges'].append([
                round(x), round(y), round(deck_z, 1), eff_angle,
                round(kit['length'] * sc), round(kit['width'] * sc), int(kit.get('style', 0)),
            ])
        elif layer in BUILDING_LAYERS:
            r = _size(template, catalog, 25.0)
            if r >= 12:                                    # buildings, tents, walls - not barrels and benches
                out['buildings'].append([round(x), round(y), angle, round(r), list(BUILDING_LAYERS).index(layer)])
        elif kind(template) == 'tree':
            out['trees'].append([round(x), round(y), round(_size(template, catalog, 45.0)), _tree_shape(template)])
        elif kind(template) == 'shrub':
            if 'grass' not in template.lower():
                out['shrubs'].append([round(x), round(y), round(min(_size(template, catalog, 14.0), 30))])
        elif any(s in layer for s in ROCK_LAYERS) or 'rock' in template.lower() or 'boulder' in template.lower():
            out['rocks'].append([round(x), round(y), round(_size(template, catalog, 18.0)), angle])
        elif layer.startswith('SceneGrp:') or layer in ('EditorAsset', 'EditorWalls'):
            if template != 'CaptureFlag' and (int(o.get('flags', 0)) & 6) == 0 and 'sky' not in template.lower():
                r = _size(template, catalog, 24.0)
                if r >= 10 or layer == 'EditorWalls':           # the editor's walls and fences, every piece
                    tl = template.lower()
                    if any(w in tl for w in ('tent', 'camp', 'pavilion', 'awning')):
                        bkind = 1
                    elif any(w in tl for w in ('tower', 'statue', 'monument', 'obelisk', 'pillar', 'spire', 'banner', 'torch', 'brazier')):
                        bkind = 4
                    elif any(w in tl for w in ('ruin', 'wall', 'arch', 'gate', 'stone', 'fort', 'keep', 'rubble', 'tomb', 'barrow',
                                               'fence', 'barricade', 'hedge')):
                        bkind = 2
                    else:
                        bkind = 0
                    out['buildings'].append([round(x), round(y), angle, round(r), bkind])
    out['starts'].sort(key=lambda s: s['n'])

    heights = mesh.astype('<f4').tobytes()
    scene = dict(version=SCENE_VERSION, border=border, cell=10.0, grid=[cols, rows], playable=[width, height],
                 mesh=dict(step=step, columns=mesh.shape[1], rows=mesh.shape[0], offset=0, bytes=len(heights)),
                 classes=dict(columns=cols, rows=rows, offset=len(heights), bytes=classes.size),
                 textures=names, texture_repeat=80.0, water=_water_level(m), pools=_pools(m, _water_level(m)),
                 height_range=[float(z.min()), float(z.max())], sun=_lighting(m), fog=_weather(atmosphere), **out)
    return scene, heights + classes.tobytes()


def cached(project_dir, atmosphere=None, map_obj=None, edit_rev=0):
    """The project's scene, built once and kept beside it (built again when
    its .map is newer or `edit_rev` advances). Returns (scene dict, path of the binary payload)."""
    project_dir = Path(project_dir)
    with _lock_for(project_dir):          # the warm-up after Forge and a tab click may ask at once
        return _cached(project_dir, atmosphere, map_obj=map_obj, edit_rev=int(edit_rev or 0))


_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(project_dir):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(str(project_dir), threading.Lock())


def _cached(project_dir, atmosphere, map_obj=None, edit_rev=0):
    meta, data = project_dir / 'scene3d.json', project_dir / 'scene3d.bin'
    if map_obj is not None and edit_rev > 0:
        if meta.exists() and data.exists():
            try:
                scene = json.loads(meta.read_text(encoding='utf-8'))
                if scene.get('version') == SCENE_VERSION and int(scene.get('edit_rev', -1)) == edit_rev:
                    return scene, data
            except (OSError, ValueError):
                pass
        scene, payload = build(map_obj, atmosphere)
        scene['edit_rev'] = edit_rev
        data.write_bytes(payload)
        meta.write_text(json.dumps(scene, separators=(',', ':')), encoding='utf-8')
        return scene, data
    maps = sorted(project_dir.glob('*.map'))
    if not maps:
        raise FileNotFoundError('This project has no map file')
    map_path = maps[0]
    if meta.exists() and data.exists() and meta.stat().st_mtime >= map_path.stat().st_mtime:
        try:
            scene = json.loads(meta.read_text(encoding='utf-8'))
            if scene.get('version') == SCENE_VERSION and int(scene.get('edit_rev', 0)) == edit_rev:
                return scene, data
        except (OSError, ValueError):
            pass
    scene, payload = build(map_path, atmosphere)
    scene['edit_rev'] = edit_rev
    data.write_bytes(payload)
    meta.write_text(json.dumps(scene, separators=(',', ':')), encoding='utf-8')
    return scene, data


def terrain_texture(name, cache_dir):
    """The game's terrain texture `name` (a texture class of the map's
    BlendTileData) as a JPEG, read from the install through the toolkit and
    kept in `cache_dir` (the app's data folder - never committed: the images
    are the game's). Returns the file's path, or None for an unknown name."""
    if not SAFE_NAME.match(name or ''):
        return None
    cache_dir = Path(cache_dir)
    path = cache_dir / f'{name.lower()}.jpg'
    if path.exists():
        return path
    from mapworkshop.assets.library import GameAssets
    from PIL import Image
    assets = GameAssets.shared()
    file = assets.terrain_textures.get(name.lower())
    if not file:
        return None
    image = assets.image(file)
    if image is None:               # named in terrain.ini, but the game doesn't ship the picture
        return None
    pixels = np.asarray(image)[..., :3]
    cache_dir.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix('.part')
    Image.fromarray(np.ascontiguousarray(pixels.astype(np.uint8))).save(part, format='JPEG', quality=90)
    part.replace(path)
    return path

