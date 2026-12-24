"""Forged Maps Studio Interactive Map Editor backend.

Self-contained, non-destructive editing engine for any BFME2 map open in Studio
(both freshly forged maps and loaded custom maps, Surface and Underground).

Design notes:
- Keeps a fast in-memory working copy + 25-step Undo/Redo stack (~1.7 MB/step).
- Re-commits edits directly to the project's in-memory `Map` + writes an
  uncompressed `.map` (~4 ms) so 3D view & overlays stay in sync immediately.
- RefPack compression + in-game `.tga` minimap regeneration happen lazily on
  Install / Save for later / Export / Clone (`flush_to_disk`).
- Feature-gated via `config.load()['studio_editor_enabled']` so the editor can
  be disabled cleanly inside Settings at any time.
"""
from __future__ import annotations

import copy
import hashlib
import pickle
import math
import random
import functools
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from companion import studio_terrain as st
from companion.generation import camps, fastflood, minimap, preview

TREE_CAP = 1200
SHRUB_CAP = 2000
ROCK_CAP = 900
MAX_UNDO = 40

_UID_CTX = threading.local()


def _next_uid(prefix: str = 'Ed') -> str:
    """Deterministic UID during seeded edit execution/replay, falling back to uuid4."""
    rng = getattr(_UID_CTX, 'rng', None)
    if rng is not None:
        return f'{prefix}_{rng.getrandbits(32):08x}'
    return f'{prefix}_{uuid.uuid4().hex[:8]}'


SITE_TEMPLATES = ('Outpost', 'Inn', 'SignalFire', 'ShipWright')
GARRISON_TEMPLATES = ('RuinedTower', 'RuinedTowerSnow')
LAIR_TEMPLATES = (
    'WargLair', 'CaveTrollLair', 'CaveTrollLairSnow', 'BarrowWightLair',
    'SpiderLair', 'FireDrakeLair', 'MoriarGoblinLair', 'MoriarGoblinLairSnow',
)
BRIDGE_TEMPLATES = set(st.BRIDGE_KITS.keys())
WATER_TEMPLATES_PREFIX = ('Water', 'wtr_')

# Curated single-asset library grouped by category (all standard retail BFME2 templates)
SINGLE_ASSET_LIBRARY = [
    # Structures & ruins
    {'template': 'RuinedTower', 'label': 'Ruined Watchtower', 'category': 'Ruins & Forts'},
    {'template': 'TowerHills_TowerA', 'label': 'Tower Hills Spire', 'category': 'Ruins & Forts'},
    {'template': 'TowerHills_TowerC', 'label': 'Tower Hills Keep', 'category': 'Ruins & Forts'},
    {'template': 'ShireMill', 'label': 'Shire Watermill', 'category': 'Landmarks'},
    {'template': 'LB_LightHouse', 'label': 'Harbour Lighthouse', 'category': 'Landmarks'},
    {'template': 'LBBoatRepairShack', 'label': 'Boat Repair Shack', 'category': 'Landmarks'},
    {'template': 'DaleFountain', 'label': 'Dale Stone Fountain', 'category': 'Landmarks'},
    {'template': 'ShireMaggotsFarm', 'label': "Farmer Maggot's Farm", 'category': 'Landmarks'},
    {'template': 'ShireLongbottomFarm', 'label': 'Longbottom Farm', 'category': 'Landmarks'},
    {'template': 'DragonsEntrance', 'label': "Dragon's Cavern Entrance", 'category': 'Landmarks'},
    {'template': 'ElvenShipWreck01', 'label': 'Elven Shipwreck', 'category': 'Landmarks'},
    {'template': 'CatapultWreck01', 'label': 'Catapult Wreckage', 'category': 'Battlefield'},
    {'template': 'DragonBones', 'label': 'Great Dragon Bones', 'category': 'Battlefield'},
    {'template': 'GiantSkull01', 'label': 'Giant Skull', 'category': 'Battlefield'},
    {'template': 'UmbarHouse02', 'label': 'Harad / Umbar House', 'category': 'Landmarks'},
    {'template': 'ElvenCivilianFarm04', 'label': 'Elven Homestead', 'category': 'Landmarks'},
    # Trees & Rocks
    {'template': 'TreeShire01', 'label': 'Shire Oak', 'category': 'Trees'},
    {'template': 'TreeLothlorien08', 'label': 'Lothlorien Mallorn', 'category': 'Trees'},
    {'template': 'TreeMirkwood03', 'label': 'Mirkwood Dark Pine', 'category': 'Trees'},
    {'template': 'TreeOldForest01', 'label': 'Fangorn Ancient Oak', 'category': 'Trees'},
    {'template': 'TreeEvergreen03', 'label': 'Northern Evergreen', 'category': 'Trees'},
    {'template': 'TreeDead01', 'label': 'Withered Dead Tree', 'category': 'Trees'},
    {'template': 'DarkRockGrey05', 'label': 'Large Crag Boulder', 'category': 'Rocks'},
    {'template': 'RockGrey16', 'label': 'Grey Granite Outcrop', 'category': 'Rocks'},
    {'template': 'OldForestRock05', 'label': 'Mossy Forest Boulder', 'category': 'Rocks'},
    # Props & Camps
    {'template': 'FireCampfire', 'label': 'Campfire', 'category': 'Props & Camps'},
    {'template': 'Tent01', 'label': 'Campaign Tent', 'category': 'Props & Camps'},
    {'template': 'TreeLog', 'label': 'Fallen Timber Log', 'category': 'Props & Camps'},
    {'template': 'Barrel', 'label': 'Supply Barrel', 'category': 'Props & Camps'},
    {'template': 'Bones04', 'label': 'Scattered Bones', 'category': 'Battlefield'},
]
SINGLE_ASSET_BY_TEMPLATE = {a['template']: a for a in SINGLE_ASSET_LIBRARY}

# Region road/trail templates (fallback-safe retail SAGE road names)
ROAD_TEMPLATES = {
    'paved': 'RoadGondor01',
    'dirt': 'RoadShire01',
    'mordor': 'RoadMordor01',
    'trail': 'RoadRohan01',
}

_SCENE_CACHE: dict | None = None
_SCENE_INDEX_CACHE: list[dict] | None = None
_ASSET_CATALOG_CACHE: list[dict] | None = None
_SCENE_LOCK = threading.Lock()


def _humanize_tpl(tpl: str) -> str:
    s = re.sub(r'^(Opt|PT|PB|PM|CB|LB_|MMBMM|MBMM)', '', str(tpl or ''))
    s = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', s)
    s = re.sub(r'(?<=[A-Za-z])(?=\d)', ' ', s).replace('_', ' ').strip()
    return s or str(tpl)


def _expanded_asset_catalog() -> list[dict]:
    """Curated SINGLE_ASSET_LIBRARY plus regional houses, ruins, statues, camps, trees, shrubs, and rocks."""
    global _ASSET_CATALOG_CACHE
    with _SCENE_LOCK:
        if _ASSET_CATALOG_CACHE is not None:
            return _ASSET_CATALOG_CACHE
        seen = {a['template'].lower() for a in SINGLE_ASSET_LIBRARY}
        out = [dict(a) for a in SINGLE_ASSET_LIBRARY]
        # Add snowy watchtower explicitly alongside RuinedTower
        if 'ruinedtowersnow' not in seen:
            out.insert(1, {'template': 'RuinedTowerSnow', 'label': 'Ruined Watchtower (Snow)', 'category': 'Ruins & Forts'})
            seen.add('ruinedtowersnow')

        def _add(tpl: str, cat: str, prefix: str = ''):
            if not tpl:
                return
            low = str(tpl).lower()
            if low in seen:
                return
            seen.add(low)
            lbl = _humanize_tpl(tpl)
            if prefix and prefix.lower() not in lbl.lower():
                lbl = f'{prefix} {lbl}'
            out.append({'template': str(tpl), 'label': lbl, 'category': cat})

        try:
            from companion.generation import features as feat_mod
            for rid, kit in feat_mod.KITS.items():
                rtag = '' if rid == 'neutral' else rid.title()
                s = kit.get('settlement') or {}
                for t in (s.get('houses') or ())[:4]:
                    _add(t, 'Houses & Towns', rtag)
                for t in (s.get('fences') or ())[:2]:
                    _add(t, 'Props & Camps', rtag)
                c = camps.pieces(kit.get('camp'))
                for t in (c.get('tents') or ())[:2]:
                    _add(t, 'Props & Camps', rtag)
                for t in (c.get('fences') or ())[:2]:
                    _add(t, 'Props & Camps', rtag)
                r = kit.get('ruin') or {}
                for t in (r.get('main') or ())[:3]:
                    _add(t, 'Ruins & Forts', rtag)
                for t in (r.get('rubble') or ())[:2]:
                    _add(t, 'Ruins & Forts', rtag)
                for t in (kit.get('monument') or ())[:3]:
                    _add(t, 'Statues & Monuments', rtag)
                for t in (kit.get('battle') or ())[:2]:
                    _add(t, 'Battlefield', rtag)
        except Exception:
            pass

        try:
            from companion.biomes.ecology import ECOLOGIES
            for rid, eco in ECOLOGIES.items():
                rtag = rid.title()
                for stand in (eco.canopy or ())[:1]:
                    for t in stand[:2]:
                        _add(t, 'Trees', rtag)
                for t in (eco.feature_trees or ())[:2]:
                    _add(t, 'Trees', rtag)
                for t in (eco.edge_shrubs or ())[:2]:
                    _add(t, 'Shrubs', rtag)
                for t in (eco.rocks_large or ())[:2]:
                    _add(t, 'Rocks', rtag)
                for t in (eco.deadwood or ())[:1]:
                    _add(t, 'Props & Camps', '')
        except Exception:
            pass

        _ASSET_CATALOG_CACHE = out
        return out


def _get_scene_index() -> list[dict]:
    """Flat searchable index of every validated curated scene in _get_scene_library()."""
    global _SCENE_INDEX_CACHE
    if _SCENE_INDEX_CACHE is not None:
        return _SCENE_INDEX_CACHE
    lib = _get_scene_library()
    with _SCENE_LOCK:
        if _SCENE_INDEX_CACHE is not None:
            return _SCENE_INDEX_CACHE
        rows = []
        for (kind, culture), entries in sorted(lib.items()):
            for idx, entry in enumerate(entries):
                _weight, radius, items = entry
                counts: dict[str, int] = {}
                for it in items:
                    tpl = str(it[0])
                    counts[tpl] = counts.get(tpl, 0) + 1
                # Highlight the most prominent non-grass templates in the summary label
                def _prom(pair):
                    tl = pair[0].lower()
                    w = 0 if any(x in tl for x in ('grass', 'fern', 'flower', 'bush', 'shrub', 'ripple')) else 2
                    if any(x in tl for x in ('house', 'building', 'tower', 'mill', 'tent', 'ruin', 'statue', 'dock', 'pier', 'farm')):
                        w = 4
                    return (-w, -pair[1], pair[0])

                top_tpls = [t for t, _ in sorted(counts.items(), key=_prom)[:3]]
                summary = ', '.join(_humanize_tpl(t) for t in top_tpls)
                label = f'{culture.title()} {kind.title()} #{idx + 1}'
                search_blob = f'{culture} {kind} {label} {summary} ' + ' '.join(counts.keys())
                rows.append({
                    'id': f'{kind}|{culture}|{idx}',
                    'kind': kind,
                    'culture': culture,
                    'variant': idx,
                    'label': label,
                    'summary': summary,
                    'pieces': len(items),
                    'radius': round(float(radius), 0),
                    'search': search_blob.lower(),
                })
        _SCENE_INDEX_CACHE = rows
        return rows


def search_scenes(cultures: list[str] | None = None, kinds: list[str] | None = None,
                  q: str = '', limit: int = 120) -> dict:
    """Search and filter the curated scene library with multi-select cultures/kinds and keyword search."""
    rows = _get_scene_index()
    c_set = {str(c).strip().lower() for c in (cultures or ()) if str(c).strip()}
    k_set = {str(k).strip().lower() for k in (kinds or ()) if str(k).strip()}
    tokens = [tok for tok in str(q or '').strip().lower().split() if tok]

    matched = []
    for r in rows:
        if c_set and r['culture'].lower() not in c_set:
            continue
        if k_set and r['kind'].lower() not in k_set:
            continue
        if tokens and not all(tok in r['search'] for tok in tokens):
            continue
        matched.append(r)

    lim = max(1, min(3500, int(limit or 120)))
    items = [
        {k: v for k, v in r.items() if k != 'search'}
        for r in matched[:lim]
    ]
    return {
        'total_matches': len(matched),
        'total_scenes': len(rows),
        'showing': len(items),
        'items': items,
    }


def scene_preview_data(scene_id: str | None = None, project_id: str | None = None,
                       project: dict | None = None, group_id: str | None = None) -> dict:
    """Return a 3D multi-piece diorama payload for a curated scene ID or a placed map scene group."""
    from companion import asset3d

    if group_id and project is not None and project_id:
        sess = _ensure_session(project_id, project)
        with sess.lock:
            grp = sess.scene_groups.get(group_id)
            cx = float(grp['cx']) if grp else 0.0
            cy = float(grp['cy']) if grp else 0.0
            rad = float(grp.get('radius', 120.0)) if grp else 120.0
            lbl = grp.get('label', 'Scene Group') if grp else 'Scene Group'
            pieces = []
            for o in sess.objects:
                if _object_group(o) == group_id:
                    sc = float(_prop_dict(o).get('objectPrototypeScale', 1.0) or 1.0)
                    pieces.append({
                        'template': o['template'],
                        'x': float(o['x']) - cx,
                        'y': float(o['y']) - cy,
                        'z': float(o.get('z', 0.0)),
                        'angle': float(o.get('angle', 0.0)),
                        'scale': sc,
                    })
            return asset3d.scene_diorama_payload(lbl, pieces, radius=rad)

    sid = str(scene_id or '').strip()
    parts = sid.split('|')
    if len(parts) != 3:
        return {'ok': False, 'reason': 'Invalid scene_id (expected kind|culture|variant)'}
    kind, culture, idx_str = parts
    try:
        idx = int(idx_str)
    except ValueError:
        return {'ok': False, 'reason': 'Invalid scene variant index'}
    lib = _get_scene_library()
    entries = lib.get((kind, culture))
    if not entries:
        return {'ok': False, 'reason': f'No scene found for {culture} / {kind}'}
    _weight, radius, raw_items = entries[idx % len(entries)]
    pieces = [
        {
            'template': str(it[0]),
            'x': float(it[1]),
            'y': float(it[2]),
            'z': 0.0,
            'angle': float(it[3]),
            'scale': float(it[4]) if len(it) > 4 and it[4] else 1.0,
        }
        for it in raw_items
    ]
    return asset3d.scene_diorama_payload(f'{culture.title()} {kind.title()} #{(idx % len(entries)) + 1}', pieces, radius=float(radius))


def _get_scene_library() -> dict:
    """Cached curated scene library from companion.generation.scenes._library()."""
    global _SCENE_CACHE
    with _SCENE_LOCK:
        if _SCENE_CACHE is not None:
            return _SCENE_CACHE
        try:
            from companion.generation import scenes as scenes_mod
            raw = scenes_mod._library()
            index = {}
            for (kind, culture), entries in raw.items():
                if not entries:
                    continue
                index[(kind, culture)] = list(entries)
            _SCENE_CACHE = index
        except Exception:
            _SCENE_CACHE = {}
        return _SCENE_CACHE


def _prop_dict(obj: dict) -> dict:
    return {k: v for k, _, v in obj.get('properties', ())}


def _set_prop(obj: dict, key: str, ptype: int, value):
    props = list(obj.get('properties', ()))
    for i, (k, t, _v) in enumerate(props):
        if k == key:
            props[i] = (key, t, value)
            obj['properties'] = props
            return
    props.append((key, ptype, value))
    obj['properties'] = props


def _is_road_obj(obj: dict) -> bool:
    return bool(int(obj.get('flags', 0)) & 6)  # roads.START (2) | roads.END (4)


def _classify_template(tpl: str) -> str:
    """Fast deterministic classification of a template for live budgets & selective erase."""
    low = tpl.lower()
    if tpl == '*Waypoints/Waypoint':
        return 'waypoint'
    if tpl == 'CaptureFlag':
        return 'flag'
    if tpl in SITE_TEMPLATES:
        return 'site'
    if tpl in LAIR_TEMPLATES or (low.endswith('lair') or 'lair' in low):
        return 'lair'
    if tpl == 'FarmTemplate':
        return 'farm'
    if tpl in BRIDGE_TEMPLATES or 'bridge' in low:
        return 'bridge'
    if 'skydome' in low or 'skybox' in low or 'waterreflection' in low:
        return 'sky'
    # Try ecology.kind if game data is available, otherwise reliable name heuristics
    try:
        from companion.biomes import ecology
        k = ecology.kind(tpl)
        if k == 'tree':
            return 'tree'
        if k == 'shrub':
            return 'shrub'
    except Exception:
        pass
    if low.startswith(('tree', 'ptree', 'mallorn')) and 'stump' not in low and 'log' not in low:
        return 'tree'
    if any(tok in low for tok in ('shrub', 'bush', 'grass', 'fern', 'flower', 'reed', 'hedge')):
        return 'shrub'
    if any(tok in low for tok in ('rock', 'boulder', 'stone', 'cliff', 'crag', 'pebble')):
        return 'rock'
    return 'prop'


def _object_uid(obj: dict) -> str:
    return str(_prop_dict(obj).get('uniqueID') or '')


def _object_group(obj: dict) -> str | None:
    layer = str(_prop_dict(obj).get('objectLayer') or '')
    if layer.startswith('SceneGrp:'):
        return layer[len('SceneGrp:'):]
    return None


def _new_obj(template: str, x: float, y: float, z: float = 0.0, angle: float = 0.0,
             layer: str = 'Editor', owner: str = 'PlyrCivilian/teamPlyrCivilian',
             flags: int = 0, uid: str | None = None, scale: float | None = None,
             extra: list[tuple] | None = None) -> dict:
    uid = uid or _next_uid('Ed')
    props = [
        ('objectInitialHealth', 1, 100),
        ('objectEnabled', 0, 1),
        ('objectIndestructible', 0, 0),
        ('objectUnsellable', 0, 0),
        ('objectPowered', 0, 1),
        ('objectRecruitableAI', 0, 1),
        ('objectTargetable', 0, 0),
        ('objectBasePriority', 1, 40),
        ('objectBasePhase', 1, 1),
        ('uniqueID', 3, uid),
        ('objectLayer', 3, layer),
        ('originalOwner', 3, owner),
    ]
    if scale is not None and abs(float(scale) - 1.0) > 1e-3:
        props.append(('objectPrototypeScale', 2, float(scale)))
    if extra:
        overrides = {f[0] for f in extra}
        props = [f for f in props if f[0] not in overrides] + list(extra)
    return {
        'template': template,
        'x': float(x),
        'y': float(y),
        'z': float(z),
        'angle': float(angle),
        'flags': int(flags),
        'properties': props,
    }


def _decode_palette_and_labels(m) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Extract (palette, labels[H,W], impassable[H,W]) cleanly from any BFME2 Map."""
    from mapworkshop.formats import sections

    h = m.heightmap()
    shape = (h['height'], h['width'])
    try:
        bl = m.blend(inspection=True)
        textures = bl['textures']
        palette = [t['name'] for t in textures] or ['DirtMordor04']
        tiles = bl['arrays']['tiles']
        starts = np.array([t['tile_start'] for t in textures], dtype=np.int32)
        labels = np.clip(np.searchsorted(starts, tiles, side='right') - 1, 0, len(palette) - 1).astype(np.int16)
        imp = bl['arrays'].get('impassable')
        imp = imp.astype(bool) if imp is not None and imp.shape == shape else np.zeros(shape, bool)
        return palette, labels, imp
    except Exception:
        try:
            raw = sections.read(m, 'BlendTileData')
            palette = [t['name'] for t in raw.get('textures', [])] or ['DirtMordor04']
        except Exception:
            palette = ['DirtMordor04']
        return palette, np.zeros(shape, dtype=np.int16), np.zeros(shape, dtype=bool)


def _primary_water_index(areas: list[dict]) -> int | None:
    """Index of the map's main water plane, ignoring elevated waterfall tarns/streams (0.9.9.2 falls.py)."""
    if not areas:
        return None
    for i, a in enumerate(areas):
        if a.get('id') == 1 or str(a.get('name', '')).lower() in ('water', 'editorwater'):
            if 'water_height' in a:
                return i
    best_i, best_span = None, -1.0
    for i, a in enumerate(areas):
        if 'water_height' not in a or str(a.get('name', '')).startswith('EditorPond'):
            continue                                  # the editor's ponds are never the map's own water
        pts = a.get('points') or ()
        if len(pts) >= 3:
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
            span = (max(xs) - min(xs)) * (max(ys) - min(ys))
        else:
            span = 0.0
        if span > best_span:
            best_span = span
            best_i = i
    return best_i


def _read_water_level(m) -> tuple[float | None, bool]:
    """Read the primary water plane elevation if map has StandingWaterAreas (safe on 0.9.9.2 waterfalls)."""
    from mapworkshop.mapkit.graphics import records

    names = {m.names[c.name_id] for c in m.chunks}
    if 'StandingWaterAreas' not in names:
        return None, False
    try:
        areas = records(m, 'StandingWaterAreas')
        idx = _primary_water_index(areas)
        if idx is not None:
            return float(areas[idx]['water_height']), True
    except Exception:
        pass
    return None, False


def _write_water_level(m, water_level: float | None):
    """Update the map's primary StandingWaterAreas plane while preserving waterfall pools/streams."""
    from mapworkshop.formats.water import standing_water
    from mapworkshop.mapkit import blank
    from mapworkshop.mapkit.graphics import records

    names = {m.names[c.name_id] for c in m.chunks}
    if water_level is None:
        if 'StandingWaterAreas' in names:
            m.chunk('StandingWaterAreas').data = standing_water([])
        return
    new_h = int(round(float(water_level)))
    if 'StandingWaterAreas' in names:
        try:
            areas = [dict(a) for a in records(m, 'StandingWaterAreas')]
            idx = _primary_water_index(areas)
            if idx is not None:
                areas[idx]['water_height'] = new_h
                m.chunk('StandingWaterAreas').data = standing_water(areas)
                return
        except Exception:
            pass
    else:
        blank.add_chunk(m, 'StandingWaterAreas', version=2, data=standing_water([]))
    others = [dict(a) for a in records(m, 'StandingWaterAreas')]
    blank.water_plane(m, 'Water', new_h, uv_speed=0.035, shader='wtr_Riv_pond.W3D')
    if others:                                        # ponds drawn on a dry map stay when water is added
        plane = [dict(a) for a in records(m, 'StandingWaterAreas')]
        taken = {int(a.get('id', 0)) for a in others}
        for a in plane:
            if int(a.get('id', 0)) in taken:
                a['id'] = max(taken) + 1
        m.chunk('StandingWaterAreas').data = standing_water(plane + others)


def _raw_mirror_points(x: float, y: float, angle: float, mode: str,
                       ex: float, ey: float, n_players: int = 4) -> list[tuple[float, float, float]]:
    """Expand a point/angle into mirrored symmetry coordinates WITHOUT deduplication (used by mirror_segments)."""
    pts = [(float(x), float(y), float(angle))]
    if not mode or mode == 'off':
        return pts
    cx, cy = ex * 0.5, ey * 0.5
    if mode == '2way':
        pts.append((ex - x, ey - y, angle + math.pi))
    elif mode == 'mirror_x':
        pts.append((ex - x, y, math.pi - angle))
    elif mode == 'mirror_y':
        pts.append((x, ey - y, -angle))
    elif mode == 'mirror_diag':
        pts.append((y * (ex / max(1.0, ey)), x * (ey / max(1.0, ex)), (math.pi * 0.5) - angle))
    elif mode == 'rotational':
        # Aspect-safe normalized rotational symmetry (matches studio_editor.js ghost preview to the pixel!)
        k = max(2, min(8, int(n_players) if n_players >= 2 else 4))
        du = (x - cx) / max(1.0, ex)
        dv = (y - cy) / max(1.0, ey)
        for i in range(1, k):
            th = (2.0 * math.pi * i) / k
            ca, sa = math.cos(th), math.sin(th)
            nx = cx + (du * ca - dv * sa) * ex
            ny = cy + (du * sa + dv * ca) * ey
            pts.append((nx, ny, angle + th))
    return [(max(20.0, min(ex - 20.0, px)), max(20.0, min(ey - 20.0, py)), pa) for px, py, pa in pts]


def mirror_points(x: float, y: float, angle: float, mode: str,
                  ex: float, ey: float, n_players: int = 4) -> list[tuple[float, float, float]]:
    """Expand a point/angle into mirrored symmetry coordinates, deduplicating near-overlaps."""
    raw = _raw_mirror_points(x, y, angle, mode, ex, ey, n_players)
    out = []
    for px, py, pa in raw:
        if all(math.hypot(px - ox, py - oy) > 20.0 for ox, oy, _ in out):
            out.append((px, py, pa))
    return out


def mirror_segments(a: tuple[float, float], b: tuple[float, float], mode: str,
                    ex: float, ey: float, n_players: int = 4) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Expand a line segment (A -> B) under the selected symmetry mirror mode (works even if A or B is at center!)."""
    a_pts = _raw_mirror_points(a[0], a[1], 0.0, mode, ex, ey, n_players)
    b_pts = _raw_mirror_points(b[0], b[1], 0.0, mode, ex, ey, n_players)
    out = []
    for (ax, ay, _), (bx, by, _) in zip(a_pts, b_pts):
        if all(math.hypot(ax - oa[0], ay - oa[1]) > 20.0 or math.hypot(bx - ob[0], by - ob[1]) > 20.0
               for oa, ob in out):
            out.append(((ax, ay), (bx, by)))
    return out or [(a, b)]


def _chunk_bytes(m, chunk_name: str) -> bytes | None:
    """Safely read raw bytes of a named top-level chunk if present in Map `m`."""
    try:
        names = {m.names[c.name_id] for c in m.chunks}
        if chunk_name in names:
            return bytes(m.chunk(chunk_name).data)
    except Exception:
        pass
    return None


def _restore_chunk_bytes(m, chunk_name: str, data: bytes | None, default_version: int = 2):
    """Restore raw bytes of a named chunk in Map `m` (used on Undo/Redo/Reset/Revert)."""
    if data is None:
        return
    try:
        from mapworkshop.mapkit import blank
        names = {m.names[c.name_id] for c in m.chunks}
        if chunk_name in names:
            m.chunk(chunk_name).data = bytes(data)
        else:
            blank.add_chunk(m, chunk_name, version=default_version, data=bytes(data))
    except Exception:
        pass


def _copy(value):
    """A deep copy of plain data (dicts, lists, tuples, numbers, strings, arrays) through pickle: the same result
    as copy.deepcopy, several times faster on a map's thousands of objects (undo snapshots are taken every edit)."""
    return pickle.loads(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))


@dataclass
class _Snapshot:
    label: str
    z: np.ndarray
    labels: np.ndarray
    imp_ov: np.ndarray
    palette: list[str]
    water_level: float | None
    has_water: bool
    atmosphere: str
    ini: str
    objects: list[dict]
    scene_groups: dict
    scenery_stash: dict = field(default_factory=lambda: {'trees': [], 'shrubs': [], 'rocks': []})
    primary_region_override: str | None = None
    fords: list[tuple[float, float]] = field(default_factory=list)
    lighting_bytes: bytes | None = None
    water_chunk_bytes: bytes | None = None
    profile_weights: dict | None = None
    areas: list = field(default_factory=list)
    wp_links: list = field(default_factory=list)


@dataclass
class EditorSession:
    project_id: str
    lock: threading.RLock = field(default_factory=threading.RLock)
    z: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), np.float32))
    x: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), np.float32))
    y: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), np.float32))
    border: int = 10
    ex: float = 4000.0
    ey: float = 4000.0
    palette: list[str] = field(default_factory=list)
    labels: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), np.int16))
    imp_ov: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), np.int8))
    water_level: float | None = None
    has_water: bool = False
    below: bool = False
    atmosphere: str = 'clear'
    ini: str = ''
    objects: list[dict] = field(default_factory=list)
    scene_groups: dict = field(default_factory=dict)
    scenery_base: dict = field(default_factory=lambda: {'trees': 0, 'shrubs': 0, 'rocks': 0})
    scenery_stash: dict = field(default_factory=lambda: {'trees': [], 'shrubs': [], 'rocks': []})
    primary_region_override: str | None = None
    fords: list[tuple[float, float]] = field(default_factory=list)
    lighting_bytes: bytes | None = None
    water_chunk_bytes: bytes | None = None
    profile_weights: dict | None = None
    areas: list = field(default_factory=list)
    wp_links: list = field(default_factory=list)
    baseline: _Snapshot | None = None
    history_base: _Snapshot | None = None
    history: list[dict] = field(default_factory=list)
    redo_entries: list[dict] = field(default_factory=list)
    next_entry_id: int = 1
    undo_stack: list[_Snapshot] = field(default_factory=list)
    redo_stack: list[_Snapshot] = field(default_factory=list)
    rev: int = 0
    edit_count: int = 0
    dirty: bool = False
    last_message: str = ''
    guardrail: dict = field(default_factory=dict)
    budgets: dict = field(default_factory=dict)
    baseline_metrics: dict = field(default_factory=dict)

    def snapshot(self, label: str) -> _Snapshot:
        return _Snapshot(
            label=label,
            z=self.z.copy(),
            labels=self.labels.copy(),
            imp_ov=self.imp_ov.copy(),
            palette=list(self.palette),
            water_level=self.water_level,
            has_water=self.has_water,
            atmosphere=self.atmosphere,
            ini=self.ini,
            objects=_copy(self.objects),
            scene_groups=_copy(self.scene_groups),
            scenery_stash=_copy(self.scenery_stash),
            primary_region_override=self.primary_region_override,
            fords=list(self.fords),
            lighting_bytes=self.lighting_bytes,
            water_chunk_bytes=self.water_chunk_bytes,
            profile_weights=dict(self.profile_weights) if self.profile_weights is not None else None,
            areas=_copy(self.areas),
            wp_links=list(self.wp_links),
        )

    def restore(self, snap: _Snapshot):
        self.z = snap.z.copy()
        self.labels = snap.labels.copy()
        self.imp_ov = snap.imp_ov.copy()
        self.palette = list(snap.palette)
        self.water_level = snap.water_level
        self.has_water = snap.has_water
        self.atmosphere = snap.atmosphere
        self.ini = snap.ini
        self.objects = _copy(snap.objects)
        self.scene_groups = _copy(snap.scene_groups)
        self.scenery_stash = _copy(snap.scenery_stash)
        self.primary_region_override = snap.primary_region_override
        self.fords = list(snap.fords)
        self.lighting_bytes = snap.lighting_bytes
        self.water_chunk_bytes = snap.water_chunk_bytes
        self.profile_weights = dict(snap.profile_weights) if snap.profile_weights is not None else None
        self.areas = _copy(getattr(snap, 'areas', None) or [])
        self.wp_links = list(getattr(snap, 'wp_links', None) or [])

    def push_undo(self, label: str):
        self.undo_stack.append(self.snapshot(label))
        if len(self.undo_stack) > MAX_UNDO:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def cell(self, wx: float, wy: float) -> tuple[int, int]:
        r = max(0, min(self.z.shape[0] - 1, int(round(wy / st.CELL)) + self.border))
        c = max(0, min(self.z.shape[1] - 1, int(round(wx / st.CELL)) + self.border))
        return r, c

    def z_at(self, wx: float, wy: float) -> float:
        r, c = self.cell(wx, wy)
        return float(self.z[r, c])

    def primary_region(self, result) -> str:
        if self.primary_region_override:
            return self.primary_region_override
        weights = getattr(getattr(result, 'profile', None), 'weights', None) or {}
        if weights:
            return max(weights.items(), key=lambda kv: kv[1])[0]
        return 'rohan'

    def starts(self) -> list[tuple[float, float]]:
        found = []
        for o in self.objects:
            wp = str(_prop_dict(o).get('waypointName') or '')
            m = re.fullmatch(r'Player_(\d+)_Start', wp)
            if m:
                found.append((int(m.group(1)), float(o['x']), float(o['y'])))
        found.sort()
        return [(x, y) for _, x, y in found]


def _ensure_session(project_id: str, project: dict) -> EditorSession:
    """Create or return the EditorSession attached to a Studio project."""
    sess = project.get('editor')
    if sess is not None:
        return sess
    result = project['result']
    m = result.map
    hm = m.heightmap()
    z = np.asarray(hm['elevations'], dtype=np.float32) * 0.0390625
    border = int(hm['border'])
    H, W = z.shape
    ex = float((W - 2 * border) * st.CELL)
    ey = float((H - 2 * border) * st.CELL)
    x, y = st.world_coords(H, W, border)
    palette, labels, imp = _decode_palette_and_labels(m)
    sl = st.slope_of(z)
    # Preserve explicit impassable flags that weren't just steep slopes
    imp_ov = np.where(imp & (sl < st.IMPASSABLE_SLOPE), 1, 0).astype(np.int8)
    wl, has_w = _read_water_level(m)
    below = (result.features.get('realm') == 'underground') or (
        float(np.median(z)) > 460.0 and float(np.percentile(z, 92)) > 550.0
    )
    objs = copy.deepcopy(m.objects())
    # Ensure every object has a uniqueID so selection/move/delete is always unambiguous
    seen_ids = set()
    for idx, o in enumerate(objs):
        uid = _object_uid(o)
        if not uid or uid in seen_ids:
            uid = f'Obj_{idx + 1}_{uuid.uuid4().hex[:5]}'
            _set_prop(o, 'uniqueID', 3, uid)
        seen_ids.add(uid)

    # Mark any existing bridges walkable in imp_ov so guardrails & overlays recognize them immediately
    for o in objs:
        if o.get('template') in BRIDGE_TEMPLATES:
            p = _prop_dict(o)
            sc = float(p.get('objectPrototypeScale', 1.0) or 1.0)
            deck = st.bridge_deck_mask_xy(x, y, float(o['x']), float(o['y']), float(o.get('angle', 0.0)), o['template'], sc)
            imp_ov[deck] = -1

    sess = EditorSession(
        project_id=project_id,
        z=z, x=x, y=y, border=border, ex=ex, ey=ey,
        palette=palette, labels=labels, imp_ov=imp_ov,
        water_level=wl, has_water=has_w, below=below,
        atmosphere=str(result.features.get('atmosphere') or 'clear'),
        ini=str(getattr(result, 'ini', None) or ''),
        objects=objs,
        scene_groups={},
        fords=[(float(fx), float(fy)) for fx, fy in (getattr(result, 'fords', None) or [])],
        lighting_bytes=_chunk_bytes(m, 'GlobalLighting'),
        water_chunk_bytes=_chunk_bytes(m, 'StandingWaterAreas'),
        profile_weights=dict(getattr(getattr(result, 'profile', None), 'weights', None) or {}),
        areas=_read_areas(m),
        wp_links=_read_links(m),
    )
    sess.guardrail = _run_guardrail(sess)
    sess.budgets = _compute_budgets(sess)
    sess.scenery_base = _scenery_counts(sess)
    sess.baseline = sess.snapshot('Original')
    sess.history_base = sess.snapshot('Original')
    sess.baseline_metrics = _quick_metrics(sess)
    project['editor'] = sess
    return sess


@functools.lru_cache(maxsize=4096)
def _buffer_kind(tpl: str) -> str | None:
    """'tree' / 'shrub' when the game draws the template from its 1,200-tree or 2,000-shrub buffer, else None.
    Ferns, grass and flowers that the game draws as full models are shrubs to the editor's tools (erase, thin)
    but take no room in the buffer, so the budget leaves them out, as the generator's cap does. A template the
    game data does not know keeps the editor's guess."""
    k = _classify_template(tpl)
    try:
        from companion.biomes import ecology
        if ecology._assets().template_model(tpl):
            return ecology.kind(tpl)
    except Exception:
        pass
    return k if k in ('tree', 'shrub') else None


def _compute_budgets(sess: EditorSession) -> dict:
    trees = shrubs = rocks = props = sites_n = lairs_n = farms_n = bridges_n = 0
    for o in sess.objects:
        if _is_road_obj(o):
            continue
        k = _classify_template(o['template'])
        if k in ('tree', 'shrub'):
            b = _buffer_kind(o['template'])
            trees += b == 'tree'
            shrubs += b == 'shrub'
        elif k == 'rock':
            rocks += 1
        elif k == 'site':
            sites_n += 1
        elif k == 'lair':
            lairs_n += 1
        elif k == 'farm':
            farms_n += 1
        elif k == 'bridge':
            bridges_n += 1
        elif k == 'prop':
            props += 1
    return {
        'trees': trees,
        'tree_cap': TREE_CAP,
        'shrubs': shrubs,
        'shrub_cap': SHRUB_CAP,
        'rocks': rocks,
        'props': props,
        'sites': sites_n,
        'lairs': lairs_n,
        'farms': farms_n,
        'bridges': bridges_n,
        'total_objects': len(sess.objects),
    }


def _effective_impassable(sess: EditorSession) -> np.ndarray:
    sl = st.slope_of(sess.z)
    imp = sl > st.IMPASSABLE_SLOPE
    if sess.below:
        # Never clip raised Moria terraces/shelves! Only abyss pits + BlendTileData rock mask (imp_ov==1) + steep cliffs.
        imp = imp | (sess.z < st.UNDERGROUND_FLOOR - 65.0)
    imp = np.where(sess.imp_ov == 1, True, np.where(sess.imp_ov == -1, False, imp))
    return imp


def _walkable_grid(sess: EditorSession) -> np.ndarray:
    imp = _effective_impassable(sess)
    if sess.water_level is not None and not sess.below:
        deep = (float(sess.water_level) - sess.z) > st.DEEP_WATER
        # Explicit passable bridge decks override deep water
        deep = deep & (sess.imp_ov != -1)
        return ~(imp | deep)
    return ~imp


def _run_guardrail(sess: EditorSession) -> dict:
    """Fast (<15 ms) connectivity & playability check via fastflood.flood."""
    walk = _walkable_grid(sess)
    H, W = walk.shape
    starts = sess.starts()
    b = sess.border
    inner_walk = walk[b:H - b, b:W - b] if b else walk
    ih, iw = inner_walk.shape

    def to_inner(wx: float, wy: float) -> tuple[int, int]:
        r = max(0, min(ih - 1, int(round(wy / st.CELL))))
        c = max(0, min(iw - 1, int(round(wx / st.CELL))))
        return r, c

    def nearest_walk(r: int, c: int) -> tuple[int, int] | None:
        if inner_walk[r, c]:
            return r, c
        for rad in range(1, 14):
            r0, r1 = max(0, r - rad), min(ih, r + rad + 1)
            c0, c1 = max(0, c - rad), min(iw, c + rad + 1)
            ys, xs = np.nonzero(inner_walk[r0:r1, c0:c1])
            if ys.size:
                return int(r0 + ys[0]), int(c0 + xs[0])
        return None

    warnings = []
    isolated_bases = []
    stranded = []
    connected = True

    if len(starts) >= 2:
        seed0 = nearest_walk(*to_inner(*starts[0]))
        if seed0 is None:
            connected = False
            isolated_bases = list(range(1, len(starts) + 1))
            warnings.append('Player 1 fortress sits on impassable terrain.')
        else:
            reached = fastflood.flood(inner_walk, [seed0])
            for idx, (sx, sy) in enumerate(starts[1:], start=2):
                pt = nearest_walk(*to_inner(sx, sy))
                if pt is None or not reached[pt]:
                    connected = False
                    isolated_bases.append(idx)
            if isolated_bases:
                has_ports = any(o['template'] == 'ShipWright' for o in sess.objects)
                note = ' (naval crossing needed)' if has_ports else ''
                warnings.append(
                    f'Fortress {", ".join(f"P{i}" for i in isolated_bases)} cannot reach P1 on foot{note}.'
                )

            # Check capturable sites & lairs reachability + dry/buildable playability
            sl_g = st.slope_of(sess.z)
            imp_g = _effective_impassable(sess)
            for o in sess.objects:
                k = _classify_template(o['template'])
                if k not in ('site', 'lair'):
                    continue
                if o['template'] == 'ShipWright':
                    continue
                rr, cc = sess.cell(float(o['x']), float(o['y']))
                wet_bad = sess.water_level is not None and not sess.below and sess.z[rr, cc] < float(sess.water_level) + 0.5
                steep_bad = bool(imp_g[rr, cc]) or float(sl_g[rr, cc]) > 0.68
                pt = nearest_walk(*to_inner(o['x'], o['y']))
                if wet_bad or steep_bad or pt is None or not reached[pt]:
                    stranded.append({'uid': _object_uid(o), 'template': o['template'],
                                     'x': float(o['x']), 'y': float(o['y'])})
            if stranded:
                warnings.append(f'{len(stranded)} objective(s)/lair(s) stranded on unplayable or unreachable ground.')

    # Check buildable fraction around bases
    build_ok = 0.0
    if starts:
        from companion import buildable
        r0, c0 = sess.cell(0.0, 0.0)
        build_ok = min(buildable.share_near(sess.z, ~walk, starts, 500.0, border=max(r0, 0)))
        if build_ok < 0.25:
            warnings.append(f'Tight build space near a fortress ({round(build_ok * 100)}% buildable).')

    return {
        'connected': connected,
        'isolated_bases': isolated_bases,
        'stranded_count': len(stranded),
        'stranded': stranded[:8],
        'start_buildable': round(build_ok, 3),
        'warnings': warnings,
    }


def _quick_metrics(sess: EditorSession) -> dict:
    """Lightweight tactical metrics for instant Compare vs Original diff."""
    starts = sess.starts()
    min_dist = 0.0
    if len(starts) >= 2:
        dists = [math.dist(starts[i], starts[j]) for i in range(len(starts)) for j in range(i + 1, len(starts))]
        min_dist = min(dists) if dists else 0.0
    bud = _compute_budgets(sess)
    gr = _run_guardrail(sess)
    return {
        'connected': gr['connected'],
        'start_buildable': gr['start_buildable'],
        'min_base_dist': round(min_dist),
        'infantry_sec': round(min_dist / 60.0) if min_dist else 0,
        'cavalry_sec': round(min_dist / 100.0) if min_dist else 0,
        'trees': bud['trees'],
        'shrubs': bud['shrubs'],
        'sites': bud['sites'],
        'lairs': bud['lairs'],
        'farms': bud['farms'],
        'bridges': bud['bridges'],
    }


def _find_shoreline_snap(sess: EditorSession, wx: float, wy: float,
                         search_r: float = 550.0) -> tuple[float, float, float, bool]:
    """Find nearest valid Port (ShipWright) spot near (wx, wy) along a land-water shoreline.

    Returns (snap_x, snap_y, water_angle, valid).
    """
    if sess.water_level is None or sess.below:
        return wx, wy, 0.0, False
    wl = float(sess.water_level)
    d = np.hypot(sess.x - wx, sess.y - wy)
    wet = sess.z < (wl - 1.5)
    if not wet.any():
        return wx, wy, 0.0, False
    # True shoreline: land or waterline cell immediately adjacent to wet water (handles both gentle beaches and steeper banks)
    wet_nb = np.zeros_like(wet)
    wet_nb[1:, :] |= wet[:-1, :]
    wet_nb[:-1, :] |= wet[1:, :]
    wet_nb[:, 1:] |= wet[:, :-1]
    wet_nb[:, :-1] |= wet[:, 1:]
    shore = (d <= search_r) & ((np.abs(sess.z - wl) <= 5.5) | ((sess.z >= wl - 1.5) & (sess.z <= wl + 24.0) & wet_nb))
    inset = _edge_inset(sess, 'port')
    shore &= (sess.x >= inset) & (sess.x <= sess.ex - inset) & (sess.y >= inset) & (sess.y <= sess.ey - inset)
    ys, xs = np.nonzero(shore)
    if ys.size == 0:
        return wx, wy, 0.0, False
    # Sort candidate shoreline cells by proximity to click (subsample for speed)
    step = max(1, ys.size // 240)
    ys, xs = ys[::step], xs[::step]
    cx = sess.x[ys, xs]
    cy = sess.y[ys, xs]
    order = np.argsort(np.hypot(cx - wx, cy - wy))

    for idx in order[:55]:
        px, py = float(cx[idx]), float(cy[idx])
        best_ang, best_depth = None, 0.0
        for k in range(16):
            ang = (2.0 * math.pi * k) / 16.0
            tx, ty = px + 115.0 * math.cos(ang), py + 115.0 * math.sin(ang)
            bx, by = px - 105.0 * math.cos(ang), py - 105.0 * math.sin(ang)
            if not (40.0 <= tx <= sess.ex - 40.0 and 40.0 <= ty <= sess.ey - 40.0):
                continue
            if not (40.0 <= bx <= sess.ex - 40.0 and 40.0 <= by <= sess.ey - 40.0):
                continue
            depth = wl - sess.z_at(tx, ty)
            back_h = sess.z_at(bx, by) - wl
            if 6.5 <= depth <= 45.0 and back_h >= 1.5 and depth > best_depth:
                best_depth = depth
                best_ang = ang
        if best_ang is not None:
            return px, py, best_ang, True
    # Fallback: closest shoreline point facing steepest descent
    i0 = order[0]
    px, py = float(cx[i0]), float(cy[i0])
    dy, dx = np.gradient(sess.z, st.CELL)
    rr, cc = int(ys[i0]), int(xs[i0])
    ang = math.atan2(-float(dy[rr, cc]), -float(dx[rr, cc]))
    return px, py, ang, True


def _cull_overlapping_scenery(sess: EditorSession, cx: float, cy: float, radius: float,
                              exclude_uid: str | None = None):
    """Remove trees/shrubs/rocks inside a newly leveled building pad."""
    r2 = float(radius) ** 2
    kept = []
    for o in sess.objects:
        if exclude_uid and _object_uid(o) == exclude_uid:
            kept.append(o)
            continue
        k = _classify_template(o['template'])
        if k in ('tree', 'shrub', 'rock') and not _is_road_obj(o):
            dx = float(o['x']) - cx
            dy = float(o['y']) - cy
            if dx * dx + dy * dy <= r2:
                continue
        kept.append(o)
    sess.objects = kept


def _cull_invalid_vegetation_and_reseat(sess: EditorSession, changed: np.ndarray | None = None):
    """Generator finish hygiene pass (finish.py / vegetation.py rules):
    - Removes trees, shrubs, and loose rocks that ended up underwater or on impassable cliffs.
    - Prunes broken road pairs that ended up submerged or on sheer cliffs (>1.0) and reseats road Z.
    - Keeps every gameplay object grounded cleanly.
    """
    sl = st.slope_of(sess.z)
    imp = _effective_impassable(sess)
    wl = sess.water_level

    # Track broken road segment pair indices (works for BOTH forged generator roads AND editor roads!)
    n_objs = len(sess.objects)
    drop_road_idx = set()
    for i, o in enumerate(sess.objects):
        if not _is_road_obj(o):
            continue
        rr, cc = sess.cell(float(o['x']), float(o['y']))
        in_change = changed is None or bool(changed[rr, cc])
        if not in_change:
            continue
        bad_slope = sl[rr, cc] > 1.02
        bad_water = wl is not None and not sess.below and sess.z[rr, cc] < float(wl) - 4.0
        if bad_slope or bad_water:
            drop_road_idx.add(i)
            fl = int(o.get('flags', 0))
            if (fl & 2) and i + 1 < n_objs and (int(sess.objects[i + 1].get('flags', 0)) & 4):
                drop_road_idx.add(i + 1)
            elif (fl & 4) and i - 1 >= 0 and (int(sess.objects[i - 1].get('flags', 0)) & 2):
                drop_road_idx.add(i - 1)

    kept = []
    for i, o in enumerate(sess.objects):
        if i in drop_road_idx:
            continue
        k = _classify_template(o['template'])
        if k == 'sky':
            kept.append(o)
            continue
        rr, cc = sess.cell(float(o['x']), float(o['y']))
        in_change = changed is None or bool(changed[rr, cc])
        if _is_road_obj(o):
            if in_change:
                o['z'] = float(sess.z[rr, cc])
            kept.append(o)
            continue
        if in_change and k in ('tree', 'shrub', 'rock', 'prop'):
            if sl[rr, cc] > st.IMPASSABLE_SLOPE or (k not in ('rock', 'prop') and imp[rr, cc]):
                continue
            if wl is not None and not sess.below and sess.z[rr, cc] < float(wl) - (1.2 if k != 'rock' else 5.0):
                # Never delete player-placed scene groups automatically? Still cull submerged loose props/ruins!
                continue
        kept.append(o)
    sess.objects = kept


def _paired_flag_index(sess: EditorSession, site_obj: dict) -> int | None:
    """Locate the CaptureFlag object paired with a capturable neutral site (within 260u)."""
    sx, sy = float(site_obj['x']), float(site_obj['y'])
    best_i, best_d = None, 260.0
    for i, o in enumerate(sess.objects):
        if o['template'] == 'CaptureFlag':
            d = math.hypot(float(o['x']) - sx, float(o['y']) - sy)
            if d < best_d:
                best_d = d
                best_i = i
    return best_i


def _sync_result_and_commit(project: dict, sess: EditorSession, terrain_changed: bool = True,
                            water_changed: bool = False, restore_chunks: bool = False):
    """Commit EditorSession into `result.map`, refresh fast preview + plain `.map` + metadata."""
    from mapworkshop.mapkit import blank

    result = project['result']
    m = result.map

    if restore_chunks:
        _restore_chunk_bytes(m, 'GlobalLighting', sess.lighting_bytes, default_version=3)
        if sess.water_chunk_bytes is not None:
            _restore_chunk_bytes(m, 'StandingWaterAreas', sess.water_chunk_bytes, default_version=2)
        elif water_changed:
            _write_water_level(m, sess.water_level if sess.has_water else None)
        elif not sess.has_water and 'StandingWaterAreas' in {m.names[c.name_id] for c in m.chunks}:
            from mapworkshop.formats.water import standing_water
            m.chunk('StandingWaterAreas').data = standing_water([])     # back before a first pond on a dry map
    elif water_changed:
        _write_water_level(m, sess.water_level if sess.has_water else None)
        sess.water_chunk_bytes = _chunk_bytes(m, 'StandingWaterAreas')

    _write_markers(m, sess)

    if terrain_changed:
        blank.set_heights(m, sess.z)
        imp = _effective_impassable(sess)
        sl = st.slope_of(sess.z)
        cliffs = sl >= st.CLIFF_SLOPE
        try:
            blank.set_materials(
                m, sess.palette, sess.labels,
                blocked=imp, blend_edges=True, corner_blends=True, cliffs=cliffs,
            )
        except Exception:
            # Fallback if a custom map has non-standard texture sizes
            blank.set_materials(m, sess.palette, sess.labels, blocked=imp, blend_edges=True)

    if sess.profile_weights is not None and getattr(result, 'profile', None) is not None:
        try:
            result.profile.weights = dict(sess.profile_weights)
        except Exception:
            pass

    m.set_objects(sess.objects)

    # Sync GenerationResult summary lists straight from live edited objects
    starts = sess.starts()
    placed_lairs = []
    placed_sites = []
    farms = []
    for o in sess.objects:
        if _is_road_obj(o):
            continue
        tpl = o['template']
        ox, oy = float(o['x']), float(o['y'])
        if tpl in LAIR_TEMPLATES:
            placed_lairs.append((tpl, ox, oy, 1))
        elif tpl in SITE_TEMPLATES or tpl in GARRISON_TEMPLATES:
            placed_sites.append((tpl, ox, oy))
        elif tpl == 'FarmTemplate':
            owner_i = 0
            if starts:
                owner_i = min(range(len(starts)), key=lambda i: math.hypot(ox - starts[i][0], oy - starts[i][1]))
            farms.append((ox, oy, owner_i))

    result.starts = starts
    result.placed_lairs = placed_lairs
    result.placed_sites = placed_sites
    result.farms = farms
    result.fords = list(sess.fords)
    result.editor_scenes = {gid: dict(g) for gid, g in sess.scene_groups.items()}
    lair_cnt = {}
    for tpl_l, *_ in placed_lairs:
        lair_cnt[tpl_l] = lair_cnt.get(tpl_l, 0) + 1
    site_cnt = {}
    for tpl_s, *_ in placed_sites:
        site_cnt[tpl_s] = site_cnt.get(tpl_s, 0) + 1
    result.lair_counts = lair_cnt
    result.site_counts = site_cnt
    road_nodes = sum(1 for o in sess.objects if _is_road_obj(o))
    if isinstance(getattr(result, 'roads', None), dict):
        result.roads['road_segments'] = road_nodes // 2
    result.ini = sess.ini
    result.features['atmosphere'] = sess.atmosphere
    # Invalidate cached pathing / clash heatmap so overlays & tactics reflect edits immediately!
    if hasattr(result, '_tactics_cache'):
        result._tactics_cache = None

    sess.guardrail = _run_guardrail(sess)
    sess.budgets = _compute_budgets(sess)
    result.checks['starts_connected'] = sess.guardrail['connected']
    result.checks['start_buildable'] = sess.guardrail['start_buildable']
    result.checks.pop('core_farms', None)
    result.checks['farm_sites'] = len(farms)
    result.checks['farm_sites_unreachable'] = 0
    result.vegetation['tree_buffer'] = sess.budgets['trees']
    result.vegetation['shrub_buffer'] = sess.budgets['shrubs']
    result.vegetation['BoulderGroups'] = sess.budgets['rocks']

    # The Plan preview (900px) is drawn after the edit returns (_preview_later): not on screen while working in
    # 3D, and the next request for it waits for it (wait_preview). The lobby minimap is drawn now.
    from companion import maps_library

    # Render authentic sepia-ink RGBA lobby minimap from current z/slope/starts/water/roads/trees
    mini_t, mini_forest = _make_minimap_terrain(sess)
    mini_img = minimap.render(mini_t, size=minimap.SIZE, forest=mini_forest)
    result.minimap_image = mini_img

    # Persist preview, minimap, uncompressed working .map (~4 ms), and invalidate cached overlays/3D
    maps_library.write_studio_working_files(Path(project['dir']), result, write_map=True, clear_caches=True,
                                            write_preview=False)
    project['objects_signature'] = objects_signature(m)
    _preview_later(project, sess)

    sess.rev += 1
    sess.dirty = True
    project['editor_dirty'] = True


OBJECT_CHUNKS = ('ObjectsList', 'GlobalLighting', 'WorldInfo', 'SidesList')


def objects_signature(m) -> str:
    """A fingerprint of everything in map `m` but its ground: objects, light, world settings and players. The live
    engine picture builds only the terrain again when it is unchanged (app: live/open)."""
    return hashlib.sha256(b''.join((_chunk_bytes(m, name) or b'-') for name in OBJECT_CHUNKS)).hexdigest()


def _preview_later(project: dict, sess: EditorSession):
    """Draw the Plan preview of the edited map on a thread of its own and save it as preview.png. It takes the
    session's lock, so it starts once the edit that asked for it has finished and the next edit waits for it."""
    result = project['result']
    folder = Path(project['dir'])

    def work():
        with sess.lock:
            try:
                image = preview.render_map(result.map, size=900)
            except Exception:
                return
            result.preview_image = image
            from companion import maps_library
            part = folder / 'preview.png.part'
            try:
                image.convert('RGB').save(part, format='PNG')
                maps_library._replace(folder / 'preview.png', part.read_bytes())
                part.unlink(missing_ok=True)
            except OSError:            # the project was closed (its folder removed) meanwhile
                pass

    job = threading.Thread(target=work, name='plan-preview', daemon=True)
    project['_preview_job'] = job
    job.start()


def wait_preview(project: dict, timeout: float = 30.0):
    """Until the Plan preview of the last edit is drawn (_preview_later). Call without holding the session's lock."""
    job = project.get('_preview_job')
    if job is not None and job.is_alive() and job is not threading.current_thread():
        job.join(timeout)


def _extract_minimap_roads(objects: list[dict]) -> list[list[tuple[float, float]]]:
    """Chain paired BFME2 road segment objects (flags 2=START -> 4=END) into world-space polylines."""
    polylines: list[list[tuple[float, float]]] = []
    n = len(objects)
    for i in range(n - 1):
        oa = objects[i]
        if not (int(oa.get('flags', 0)) & 2):
            continue
        ob = objects[i + 1]
        if not (int(ob.get('flags', 0)) & 4):
            continue
        pa = (float(oa.get('x', 0.0)), float(oa.get('y', 0.0)))
        pb = (float(ob.get('x', 0.0)), float(ob.get('y', 0.0)))
        if polylines and math.hypot(pa[0] - polylines[-1][-1][0], pa[1] - polylines[-1][-1][1]) <= 15.0:
            polylines[-1].append(pb)
        else:
            polylines.append([pa, pb])
    return polylines


def _extract_minimap_forest(sess: EditorSession):
    """Build a lightweight 0..1 canopy field from surface tree objects for lobby-minimap stippling."""
    if sess.below:
        return None
    H, W = sess.z.shape
    b = sess.border
    rows: list[int] = []
    cols: list[int] = []
    for o in sess.objects:
        if _is_road_obj(o):
            continue
        tpl = str(o.get('template', ''))
        layer = str(_prop_dict(o).get('objectLayer', ''))
        if preview.kind(tpl) == 'tree' or layer in ('FeatureTrees', 'Trees'):
            r = round(float(o.get('y', 0.0)) / st.CELL) + b
            c = round(float(o.get('x', 0.0)) / st.CELL) + b
            if 0 <= r < H and 0 <= c < W:
                rows.append(r)
                cols.append(c)
    if not rows:
        return None
    forest = np.zeros((H, W), dtype=np.float32)
    rr = np.asarray(rows, dtype=np.int32)
    cc = np.asarray(cols, dtype=np.int32)
    for dr in range(-3, 4):
        for dc in range(-3, 4):
            if dr * dr + dc * dc <= 10:
                forest[np.clip(rr + dr, 0, H - 1), np.clip(cc + dc, 0, W - 1)] = 1.0
    return forest


def _make_minimap_terrain(sess: EditorSession):
    """Terrain duck-type + canopy field compatible with companion.generation.minimap.render."""
    sl = st.slope_of(sess.z)
    H, W = sess.z.shape
    play_w = max(1, W - 2 * sess.border)
    play_h = max(1, H - 2 * sess.border)
    starts = sess.starts()
    if starts:
        sd = np.full(sess.z.shape, 1e9, dtype=np.float32)
        for sx, sy in starts:
            sd = np.minimum(sd, np.hypot(sess.x - sx, sess.y - sy))
    else:
        sd = np.full(sess.z.shape, 1e9, dtype=np.float32)
    wl = float(sess.water_level) if (sess.has_water and sess.water_level is not None) else None
    if wl is not None:
        water = sess.z < wl
        depth = np.maximum(0.0, wl - sess.z)
    else:
        water = np.zeros(sess.z.shape, dtype=bool)
        depth = np.zeros(sess.z.shape, dtype=np.float32)
    if sess.below:
        _, rock_m, abyss_m = st.underground_masks(sess.z, sess.imp_ov)
        rock = rock_m
        abyss = abyss_m
    else:
        rock = None
        abyss = np.zeros(sess.z.shape, dtype=bool)
    road_lines = _extract_minimap_roads(sess.objects)
    forest = _extract_minimap_forest(sess)
    mini_t = SimpleNamespace(
        z=sess.z, slope=sl, border=sess.border,
        width=play_w, height=play_h, start_dist=sd,
        water=water, depth=depth, water_level=wl,
        rock=rock, abyss=abyss, extent=(sess.ex, sess.ey),
        corridors=[], road_lines=road_lines,
    )
    return mini_t, forest


def flush_to_disk(project: dict, pack=None):
    """Persist edited map with RefPack compression + regenerated in-game `.tga` minimap.

    Called lazily before Install, Save for later, Export, or Play so interactive edits stay fast.
    Works both for active editor sessions and freshly cloned variants (where `project['editor']`
    may not be initialized yet).
    """
    if not project.get('editor_dirty'):
        return
    wait_preview(project)
    import contextlib
    from companion.bridge import build
    from companion import maps_library

    sess = project.get('editor')
    guard = sess.lock if sess is not None else contextlib.nullcontext()
    with guard:
        result = project['result']
        folder = Path(project['dir'])
        existing = sorted(folder.glob('*.map'))
        native_name = existing[0].stem if existing else (''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap')
        ini_raw = getattr(result, 'ini', None) or ''
        lines = ini_raw.splitlines(keepends=True)
        if lines and lines[0].startswith('; ') and maps_library.SETTINGS_TAG not in lines[0]:
            ini_body = ''.join(lines[1:])
        else:
            ini_body = ini_raw
        full_ini = f'; {result.title}\n{ini_body}' if ini_body else f'; {result.title}\n'
        try:
            full_ini.encode('ascii')
            build.write_map(result.map, folder, native_name, result.title, ini=ini_body, pack=pack)
        except UnicodeEncodeError:
            safe_title = result.title.encode('ascii', errors='replace').decode('ascii')
            build.write_map(result.map, folder, native_name, safe_title, ini='', pack=pack)
            maps_library._replace(folder / 'map.ini', full_ini.encode('cp1252', errors='replace'))
        build.write_minimap(folder, native_name, result.minimap_image, picture=result.preview_image)
        project['editor_dirty'] = False


# ====================================================================== EDITABLE OBJECTS LIST
def editable_objects_payload(sess: EditorSession) -> list[dict]:
    """Return all selectable/draggable objects & grouped scenes on the Plan canvas (normalized u, v)."""
    ex = max(1.0, sess.ex)
    ey = max(1.0, sess.ey)
    out = []
    seen_groups = set()

    for o in sess.objects:
        if _is_road_obj(o):
            continue
        uid = _object_uid(o)
        tpl = o['template']
        ox, oy = float(o['x']), float(o['y'])
        ang = float(o.get('angle', 0.0))
        u = round(ox / ex, 5)
        v = round(1.0 - oy / ey, 5)
        props = _prop_dict(o)

        grp = _object_group(o)
        if grp and grp in sess.scene_groups:
            if grp not in seen_groups:
                seen_groups.add(grp)
                g = sess.scene_groups[grp]
                out.append({
                    'id': f'grp:{grp}',
                    'kind': 'scene',
                    'template': g['kind'],
                    'label': g['label'],
                    'u': round(g['cx'] / ex, 5),
                    'v': round(1.0 - g['cy'] / ey, 5),
                    'x': round(g['cx'], 1),
                    'y': round(g['cy'], 1),
                    'angle': round(g.get('angle', 0.0), 3),
                    'radius': round(g.get('radius', 120.0), 1),
                })
            continue

        wp = str(props.get('waypointName') or '')
        m_start = re.fullmatch(r'Player_(\d+)_Start', wp)
        if m_start:
            pnum = int(m_start.group(1))
            out.append({
                'id': uid, 'kind': 'base', 'template': wp, 'player': pnum,
                'label': f'Player {pnum} Fortress', 'u': u, 'v': v,
                'x': round(ox, 1), 'y': round(oy, 1), 'angle': round(ang, 3),
            })
            continue

        if tpl in SITE_TEMPLATES or tpl in GARRISON_TEMPLATES:
            lbl = {
                'Outpost': 'Outpost', 'Inn': 'Inn', 'SignalFire': 'Signal Fire',
                'ShipWright': 'Port', 'RuinedTower': 'Ruined Watchtower',
                'RuinedTowerSnow': 'Ruined Watchtower (Snow)',
            }.get(tpl, tpl)
            out.append({
                'id': uid, 'kind': 'site', 'template': tpl, 'label': lbl,
                'u': u, 'v': v, 'x': round(ox, 1), 'y': round(oy, 1), 'angle': round(ang, 3),
            })
        elif tpl in LAIR_TEMPLATES:
            out.append({
                'id': uid, 'kind': 'lair', 'template': tpl, 'label': tpl.replace('Lair', ' Lair'),
                'u': u, 'v': v, 'x': round(ox, 1), 'y': round(oy, 1), 'angle': round(ang, 3),
            })
        elif tpl == 'FarmTemplate':
            out.append({
                'id': uid, 'kind': 'farm', 'template': tpl, 'label': 'AI Farm Site',
                'u': u, 'v': v, 'x': round(ox, 1), 'y': round(oy, 1), 'angle': round(ang, 3),
            })
        elif tpl in BRIDGE_TEMPLATES:
            sc = float(props.get('objectPrototypeScale', 1.0) or 1.0)
            geom = st.bridge_geometry(ox, oy, ang, tpl, sc)
            kit = st.BRIDGE_KITS.get(tpl, {})
            au = round(geom['a'][0] / max(1.0, sess.ex), 4)
            av = round(1.0 - geom['a'][1] / max(1.0, sess.ey), 4)
            bu = round(geom['b'][0] / max(1.0, sess.ex), 4)
            bv = round(1.0 - geom['b'][1] / max(1.0, sess.ey), 4)
            out.append({
                'id': uid, 'kind': 'bridge', 'template': tpl,
                'label': kit.get('label') or tpl,
                'u': u, 'v': v, 'x': round(ox, 1), 'y': round(oy, 1), 'angle': round(ang, 3),
                'eff_angle': round(geom['eff_angle'], 3),
                'scale': round(sc, 3), 'length': round(geom['length'], 1), 'width': round(geom['width'], 1),
                'a_uv': [au, av], 'b_uv': [bu, bv],
            })
        elif str(props.get('objectLayer') or '') in ('EditorAsset', 'Landmarks'):
            meta_a = SINGLE_ASSET_BY_TEMPLATE.get(tpl)
            out.append({
                'id': uid, 'kind': 'asset', 'template': tpl,
                'label': meta_a['label'] if meta_a else tpl,
                'u': u, 'v': v, 'x': round(ox, 1), 'y': round(oy, 1), 'angle': round(ang, 3),
            })

    return out


# ====================================================================== OBJECT INSPECTOR
# Every object on the map, not only the gameplay ones the Plan's Select tool moves: find them by place or name, edit
# their template, position, height, angle and scale by typing, copy and paste them, delete them (Worldbuilder's
# object properties, in the Forge). Gameplay objects (fortresses, sites, lairs, farms, flags, bridges), road nodes
# and the AI's waypoints are shown but not edited here: their own tools keep their rules (pads, pairing, renumbering).

INSPECT_LIMIT = 400
_LOCKED_KINDS = {
    'base': 'a fortress: use Select to move it',
    'site': 'a capturable site: use Select to move it',
    'lair': 'a creep lair: use Select to move it',
    'farm': 'an AI farm site: use Select or Refit AI Farms',
    'flag': "a site's capture flag: it moves with its site",
    'bridge': 'a bridge: use Select to move it or swap its style',
    'waypoint': "one of the AI's waypoints",
    'road': 'part of a road: draw roads with the Road tool',
    'sky': "the map's sky",
}


def _inspect_kind(o: dict) -> str:
    if _is_road_obj(o):
        return 'road'
    props = _prop_dict(o)
    if re.fullmatch(r'Player_\d+_Start', str(props.get('waypointName') or '')):
        return 'base'
    tpl = o['template']
    if tpl in GARRISON_TEMPLATES:
        return 'site'
    return _classify_template(tpl)


def _inspect_row(o: dict) -> dict:
    props = _prop_dict(o)
    kind = _inspect_kind(o)
    row = {
        'id': _object_uid(o), 'template': o['template'], 'kind': kind,
        'x': round(float(o['x']), 1), 'y': round(float(o['y']), 1), 'z': round(float(o.get('z', 0.0)), 1),
        'angle': round(float(o.get('angle', 0.0)), 4),
        'scale': round(float(props.get('objectPrototypeScale', 1.0) or 1.0), 3),
        'owner': str(props.get('originalOwner') or '').split('/')[0],
        'layer': str(props.get('objectLayer') or ''),
    }
    if kind in _LOCKED_KINDS:
        row['locked'] = _LOCKED_KINDS[kind]
    return row


def inspect_objects(project_id: str, project: dict, *, x: float | None = None, y: float | None = None,
                    r: float | None = None, box: tuple | None = None, q: str | None = None,
                    ids: list | None = None, limit: int = INSPECT_LIMIT) -> dict:
    """Objects on the map: near (x, y) within r (nearest first), inside box (x0, y0, x1, y1), whose template contains
    q, or with the given ids. Returns {'objects': rows, 'total': matches, 'templates': [{template, kind, count}]}."""
    sess = _ensure_session(project_id, project)
    limit = max(1, min(int(limit or INSPECT_LIMIT), 5000))
    with sess.lock:
        found = []
        if ids is not None:
            want = {str(i) for i in ids}
            found = [(0.0, o) for o in sess.objects if _object_uid(o) in want]
        elif x is not None and y is not None:
            r = float(r or 60.0)
            for o in sess.objects:
                d = math.hypot(float(o['x']) - x, float(o['y']) - y)
                if d <= r:
                    found.append((d, o))
            found.sort(key=lambda t: t[0])
        elif box is not None:
            x0, y0, x1, y1 = (float(b) for b in box)
            x0, x1 = min(x0, x1), max(x0, x1)
            y0, y1 = min(y0, y1), max(y0, y1)
            found = [(0.0, o) for o in sess.objects if x0 <= float(o['x']) <= x1 and y0 <= float(o['y']) <= y1]
        elif q is not None:
            words = [w for w in str(q).lower().split() if w]
            found = [(0.0, o) for o in sess.objects if all(w in o['template'].lower() for w in words)]
        counts: dict[str, list] = {}
        for _, o in found:
            c = counts.setdefault(o['template'], [0, None])
            c[0] += 1
        rows = [_inspect_row(o) for _, o in found[:limit]]
        kinds = {r_['template']: r_['kind'] for r_ in rows}
        templates = sorted(({'template': t, 'count': c[0], 'kind': kinds.get(t) or _classify_template(t)}
                            for t, c in counts.items()), key=lambda t: (-t['count'], t['template']))
        return {'objects': rows, 'total': len(found), 'templates': templates[:200]}


def _known_template(tpl: str, sess: EditorSession) -> bool:
    """A template the game has (its object list), not one the asset audit found broken; without the game's files,
    one already on this map or in the editor's catalog."""
    from companion.biomes import asset_rules
    if not tpl or tpl in getattr(asset_rules, 'BROKEN', ()):
        return False
    try:
        from companion import asset3d
        assets, _ = asset3d._ensure_assets()
    except Exception:
        assets = None
    if assets is not None:
        try:
            entry = assets.templates.get(tpl.lower())
            return entry is not None and entry.get('kind') in ('Object', 'ObjectReskin')
        except Exception:
            pass
    low = tpl.lower()
    return any(o['template'].lower() == low for o in sess.objects) or any(
        a['template'].lower() == low for a in _expanded_asset_catalog())


def _inspect_targets(sess: EditorSession, ids) -> tuple[list[dict], int]:
    want = {str(i) for i in (ids or [])}
    if not want:
        raise ValueError('Select one or more objects first.')
    hits = [o for o in sess.objects if _object_uid(o) in want]
    if not hits:
        raise ValueError('The selected objects are no longer on the map.')
    free = [o for o in hits if _inspect_kind(o) not in _LOCKED_KINDS]
    return free, len(hits) - len(free)


def _do_inspect_edit(sess: EditorSession, params: dict) -> str:
    """Set (`set`) or shift (`delta`) the selected objects' template, x, y, z, angle and scale."""
    free, locked = _inspect_targets(sess, params.get('ids'))
    if not free:
        raise ValueError('The selection holds only gameplay objects; move those with their own tools.')
    put = dict(params.get('set') or {})
    shift = dict(params.get('delta') or {})
    tpl = str(put.pop('template', '') or '').strip()
    if tpl and not _known_template(tpl, sess):
        raise ValueError(f'The game has no usable object called {tpl}.')
    if tpl and _classify_template(tpl) in ('site', 'lair', 'farm', 'bridge', 'flag', 'waypoint', 'sky'):
        raise ValueError(f'{tpl} is a gameplay object: place it with its own tool.')
    for o in free:
        nx = float(put['x']) if 'x' in put else float(o['x']) + float(shift.get('x', 0.0))
        ny = float(put['y']) if 'y' in put else float(o['y']) + float(shift.get('y', 0.0))
        if not (0.0 <= nx <= sess.ex and 0.0 <= ny <= sess.ey):
            raise ValueError('That would move an object off the map.')
        o['x'], o['y'] = nx, ny
        if 'z' in put or 'z' in shift:
            o['z'] = float(put['z']) if 'z' in put else float(o.get('z', 0.0)) + float(shift.get('z', 0.0))
        if 'angle' in put or 'angle' in shift:
            a = float(put['angle']) if 'angle' in put else float(o.get('angle', 0.0)) + float(shift.get('angle', 0.0))
            o['angle'] = math.atan2(math.sin(a), math.cos(a))
        if 'scale' in put or 'scale' in shift:
            sc = float(put['scale']) if 'scale' in put else float(_prop_dict(o).get('objectPrototypeScale', 1.0) or 1.0) * float(shift.get('scale', 1.0))
            sc = max(0.1, min(10.0, sc))
            if abs(sc - 1.0) < 1e-3:
                o['properties'] = [p_ for p_ in o.get('properties', ()) if p_[0] != 'objectPrototypeScale']
            else:
                _set_prop(o, 'objectPrototypeScale', 2, sc)
        if tpl:
            o['template'] = tpl
    what = f'{len(free)} object' + ('s' if len(free) != 1 else '')
    return f'Changed {what}.' + (f' {locked} gameplay object{"s" if locked != 1 else ""} left as they were.' if locked else '')


def _do_inspect_delete(sess: EditorSession, params: dict) -> str:
    free, locked = _inspect_targets(sess, params.get('ids'))
    if not free:
        raise ValueError('The selection holds only gameplay objects; delete those with Select.')
    gone = {id(o) for o in free}
    sess.objects = [o for o in sess.objects if id(o) not in gone]
    return f'Deleted {len(free)} object' + ('s' if len(free) != 1 else '') + '.' + (
        f' {locked} gameplay object{"s" if locked != 1 else ""} kept.' if locked else '')


def _do_inspect_paste(sess: EditorSession, params: dict) -> str:
    """New copies of `items` ({template, dx, dy, z, angle, scale}: places relative to the copied group's centre)
    around (x, y); each gets a new id. Gameplay objects are not pasted."""
    items = list(params.get('items') or [])[:2000]
    if not items:
        raise ValueError('Nothing copied yet: select objects and press Ctrl+C.')
    cx, cy = float(params['x']), float(params['y'])
    placed, skipped = [], 0
    for it in items:
        tpl = str(it.get('template') or '')
        if _classify_template(tpl) in ('site', 'lair', 'farm', 'bridge', 'flag', 'waypoint', 'sky') or not _known_template(tpl, sess):
            skipped += 1
            continue
        px, py = cx + float(it.get('dx', 0.0)), cy + float(it.get('dy', 0.0))
        if not (0.0 <= px <= sess.ex and 0.0 <= py <= sess.ey):
            skipped += 1
            continue
        sc = float(it.get('scale', 1.0) or 1.0)
        placed.append(_new_obj(tpl, px, py, z=float(it.get('z', 0.0)), angle=float(it.get('angle', 0.0)),
                               layer='EditorAsset', scale=sc))
    if not placed:
        raise ValueError('Nothing could be pasted there (off the map, or only gameplay objects were copied).')
    sess.objects.extend(placed)
    sess.last_pasted = [_object_uid(o) for o in placed]
    return f'Pasted {len(placed)} object' + ('s' if len(placed) != 1 else '') + '.' + (f' {skipped} left out.' if skipped else '')


# ====================================================================== LAKES AND PONDS
POND_SHADER = 'wtr_Riv_pond.W3D'      # the nearly still pond water (as the generator's lakes)


def _polygon_mask(x: np.ndarray, y: np.ndarray, pts: list[tuple[float, float]]) -> np.ndarray:
    """Grid cells whose centre lies inside the polygon (even-odd rule)."""
    inside = np.zeros(x.shape, dtype=bool)
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if y1 == y2:
            continue
        crosses = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
        inside ^= crosses
    return inside


def _point_in(pts: list[tuple[float, float]], x: float, y: float) -> bool:
    on = False
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            on = not on
    return on


def _edge_distance(mask: np.ndarray, cell: float, reach: int) -> np.ndarray:
    """Distance (world units, up to reach cells) of each cell inside `mask` from the nearest cell outside it, and of
    each outside cell from the nearest inside one (negative): a cheap chamfer pass, no scipy."""
    inf = float(reach + 1)
    din = np.where(mask, inf, 0.0)
    dout = np.where(mask, 0.0, inf)
    for d in (din, dout):
        for _ in range(reach):
            p = np.pad(d, 1, mode='edge')
            nb = np.minimum.reduce([p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]]) + 1.0
            diag = np.minimum.reduce([p[:-2, :-2], p[:-2, 2:], p[2:, :-2], p[2:, 2:]]) + 1.4142
            np.minimum(d, np.minimum(nb, diag), out=d)
    return np.where(mask, din, -dout) * cell


def _do_add_pond(project: dict, sess: EditorSession, polys: list[list[tuple[float, float]]], depth: float,
                 level: float | None) -> str:
    """A lake or pond inside each outline: its own water area at `level` (or a level its banks hold: a quarter of
    the rim lower), the ground inside carved into a basin with a shallow shore, a dry lip round it so the water's
    edge never shows, and its deep middle impassable, as in the game."""
    from mapworkshop.formats.water import standing_water
    from mapworkshop.mapkit import blank
    from mapworkshop.mapkit.graphics import records
    if sess.below:
        raise ValueError('Lakes and ponds are for surface maps; underground maps keep their own water.')
    m = project['result'].map
    names = {m.names[c.name_id] for c in m.chunks}
    areas = [dict(a) for a in records(m, 'StandingWaterAreas')] if 'StandingWaterAreas' in names else []
    cell = float(abs(sess.x[0, 1] - sess.x[0, 0])) or 10.0
    depth = max(6.0, min(80.0, float(depth)))
    made = []
    for pts in polys:
        inside = _polygon_mask(sess.x, sess.y, pts)
        if inside.sum() < 12:
            continue
        for o in sess.objects:                       # gameplay objects (and their pads) stay dry
            kind = _inspect_kind(o)
            if kind in ('base', 'site', 'lair', 'farm', 'bridge', 'flag'):
                pad = 230.0 if kind == 'base' else 90.0
                ring_pts = [(float(o['x']) + pad * math.cos(a), float(o['y']) + pad * math.sin(a))
                            for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)] + [(float(o['x']), float(o['y']))]
                if any(_point_in(pts, px, py) for px, py in ring_pts):
                    what = {'base': 'a fortress', 'site': o['template'], 'lair': o['template'], 'farm': 'an AI farm site',
                            'bridge': 'a bridge', 'flag': "a site's flag"}[kind]
                    raise ValueError(f'The outline takes in {what} (or the ground it needs); draw the pond round it.')
        dist = _edge_distance(inside, cell, reach=12)
        rim = (dist < 0) & (dist >= -2.5 * cell)
        lvl = float(level) if level is not None else float(np.percentile(sess.z[rim], 25)) - 2.0 if rim.any() else float(sess.z[inside].mean())
        if sess.has_water and sess.water_level is not None and lvl <= float(sess.water_level) + 2.0:
            raise ValueError('That pond would sit at or below the map\'s own water: carve water with the Sculpt '
                             'brush\'s Carve Water instead, or draw it on higher ground.')
        # the basin: a shallow shore 0-60 units in from the edge, then the full depth
        t = np.clip((dist - 15.0) / 60.0, 0.0, 1.0)
        floor = lvl - 2.0 - (depth - 2.0) * (t * t * (3 - 2 * t))
        z = sess.z.copy()
        z = np.where(inside & (dist >= 15.0), np.minimum(z, floor), z)
        # the lip: ground just inside and round the edge stands above the water so the area's edge stays hidden
        lip = (inside & (dist < 15.0)) | ((dist < 0) & (dist >= -3.0 * cell))
        rise = np.clip(1.0 - np.abs(dist) / (3.0 * cell), 0.0, 1.0)
        z = np.where(lip, np.maximum(z, lvl + 1.5 * rise + 0.5 * (dist >= 0)), z)
        sess.z = z.astype(sess.z.dtype)
        deep = inside & ((lvl - sess.z) > st.DEEP_WATER)
        sess.imp_ov[deep] = 1
        # trees, rocks and props now under the water go (gameplay objects were kept out above)
        wet = inside & (sess.z < lvl - 2.0)
        def _under(o):
            if _inspect_kind(o) in _LOCKED_KINDS or not _point_in(pts, float(o['x']), float(o['y'])):
                return False
            c = int(np.argmin(np.abs(sess.x[0] - float(o['x']))))
            r = int(np.argmin(np.abs(sess.y[:, 0] - float(o['y']))))
            return bool(wet[r, c])
        sess.objects = [o for o in sess.objects if not _under(o)]
        made.append((pts, lvl))
    if not made:
        raise ValueError('Draw a bigger outline: a pond needs room for its water.')
    template = next((a for a in areas if 'water_height' in a), None)
    next_id = max([int(a.get('id', 0)) for a in areas] + [1]) + 1
    taken = {str(a.get('name')) for a in areas}
    for pts, lvl in made:
        k = 1
        while f'EditorPond{k}' in taken:
            k += 1
        taken.add(f'EditorPond{k}')
        row = dict(id=next_id, name=f'EditorPond{k}', layer='Water', uv_speed=0.001, additive=0,
                   bump_texture='WaterRippleBump.tga', sky_texture='SkyEnv.tga', points=[(float(px), float(py)) for px, py in pts],
                   water_height=int(round(lvl)), shader=POND_SHADER, depth_colors='LUTDepthTint.tga')
        if template is not None:
            for key in template:
                row.setdefault(key, template[key])
        areas.append(row)
        next_id += 1
    data = standing_water(areas)
    if 'StandingWaterAreas' in names:
        m.chunk('StandingWaterAreas').data = data
    else:
        blank.add_chunk(m, 'StandingWaterAreas', version=2, data=data)
    sess.water_chunk_bytes = _chunk_bytes(m, 'StandingWaterAreas')
    levels = ', '.join(str(int(round(l))) for _, l in made)
    return f'Made {len(made)} pond{"s" if len(made) != 1 else ""} (water at {levels}).'


# ====================================================================== WAYPOINTS AND AREAS
# Named waypoints (one, or a path of linked ones), Gollum's spawn points and named areas, as Worldbuilder writes them
# (ObjectsList waypoints, WaypointsList links, TriggerAreas). They matter to scripts; skirmish itself reads the
# players' starts (locked here) and Gollum's spawn points.
WAYPOINT_TEMPLATE = '*Waypoints/Waypoint'
_MARKER_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_ ]{0,47}$')
GOLLUM_SPAWN = 'SpawnPoint_SkirmishGollum_'


def _read_areas(m) -> list:
    from mapworkshop.formats import sections
    try:
        return [dict(name=str(a['name']), layer=str(a.get('layer') or ''), id=int(a['id']),
                     points=[(float(x), float(y)) for x, y in a['points']], unknown_u32=int(a.get('unknown_u32') or 0))
                for a in sections.read(m, 'TriggerAreas')]
    except Exception:
        return []


def _read_links(m) -> list:
    from mapworkshop.formats import sections
    try:
        return [(int(l['start_id']), int(l['end_id'])) for l in sections.read(m, 'WaypointsList')]
    except Exception:
        return []


def _write_markers(m, sess: EditorSession):
    """TriggerAreas and WaypointsList from the session (added when missing and there is something to write)."""
    from mapworkshop.formats import sections
    from mapworkshop.mapkit import blank
    names = {m.names[c.name_id] for c in m.chunks}
    for chunk, value in (('TriggerAreas', [dict(name=a['name'], layer=a.get('layer') or '', id=int(a['id']),
                                                points=[tuple(p) for p in a['points']],
                                                unknown_u32=int(a.get('unknown_u32') or 0)) for a in sess.areas]),
                         ('WaypointsList', [dict(start_id=int(a), end_id=int(b)) for a, b in sess.wp_links])):
        if chunk not in names:
            if not value:
                continue
            blank.add_chunk(m, chunk, version=1, data=b'\0\0\0\0')
        try:
            if sections.read(m, chunk) != value:
                sections.write(m, chunk, value)
        except Exception:
            sections.write(m, chunk, value)


def _waypoints(sess: EditorSession) -> list:
    return [o for o in sess.objects if o.get('template') == WAYPOINT_TEMPLATE]


def markers_payload(sess: EditorSession) -> dict:
    wps = []
    for o in _waypoints(sess):
        p = _prop_dict(o)
        name = str(p.get('waypointName') or '')
        wps.append(dict(name=name, id=int(p.get('waypointID') or 0), x=round(float(o['x']), 1), y=round(float(o['y']), 1),
                        locked=bool(re.fullmatch(r'Player_\d+_Start', name)), gollum=name.startswith(GOLLUM_SPAWN)))
    return dict(waypoints=wps, links=[list(l) for l in sess.wp_links],
                areas=[dict(name=a['name'], points=[[round(x, 1), round(y, 1)] for x, y in a['points']]) for a in sess.areas])


def _unique_marker(name: str, taken: set) -> str:
    if name not in taken:
        return name
    base = re.sub(r'[_ ]?\d+$', '', name) or name
    n = 2
    while f'{base} {n}' in taken:
        n += 1
    return f'{base} {n}'


def _do_add_waypoints(sess: EditorSession, pts: list, name: str, kind: str, link: bool) -> str:
    pts = [(float(x), float(y)) for x, y in pts][:64]
    if not pts:
        raise ValueError('Click on the map to place a waypoint.')
    if any(not (0.0 <= x <= sess.ex and 0.0 <= y <= sess.ey) for x, y in pts):
        raise ValueError('Waypoints go inside the playable map.')
    taken = {str(_prop_dict(o).get('waypointName') or '') for o in _waypoints(sess)}
    next_id = max([int(_prop_dict(o).get('waypointID') or 0) for o in _waypoints(sess)], default=0) + 1
    names = []
    if kind == 'gollum':
        k = 1
        for _ in pts:
            while f'{GOLLUM_SPAWN}{k}' in taken:
                k += 1
            names.append(f'{GOLLUM_SPAWN}{k}')
            taken.add(names[-1])
        link = False
    else:
        name = re.sub(r'\s+', ' ', str(name or '').strip()) or 'Waypoint'
        if not _MARKER_NAME.match(name):
            raise ValueError('A waypoint name is letters, digits, spaces and _ (starting with a letter, 48 at most).')
        if re.fullmatch(r'Player_\d+_Start', name) or name.startswith(GOLLUM_SPAWN):
            raise ValueError('That name belongs to the game (player starts, Gollum); choose another.')
        for i in range(len(pts)):
            nm = _unique_marker(name if len(pts) == 1 else f'{name} {i + 1}', taken)
            names.append(nm)
            taken.add(nm)
    ids = []
    for (x, y), nm in zip(pts, names):
        o = _new_obj(WAYPOINT_TEMPLATE, x, y, layer='EditorWaypoints', owner='/team', uid=nm,
                     extra=[('waypointID', 1, next_id), ('waypointName', 3, nm), ('waypointTypeOption', 3, '')])
        sess.objects.append(o)
        ids.append(next_id)
        next_id += 1
    if link and len(ids) > 1:
        sess.wp_links.extend(zip(ids[:-1], ids[1:]))
    if kind == 'gollum':
        return f'Placed {len(ids)} Gollum spawn point' + ('s' if len(ids) != 1 else '') + '.'
    return (f'Placed a path of {len(ids)} waypoints ({names[0]} to {names[-1]}).' if len(ids) > 1 and link
            else f'Placed waypoint{"s" if len(ids) != 1 else ""} {", ".join(names[:4])}{" ..." if len(names) > 4 else ""}.')


def _do_add_area(sess: EditorSession, pts: list, name: str) -> str:
    pts = [(max(0.0, min(sess.ex, float(x))), max(0.0, min(sess.ey, float(y)))) for x, y in pts][:256]
    if len(pts) < 3:
        raise ValueError('An area needs at least three corners.')
    area = 0.5 * abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1])))
    if area < 400.0:
        raise ValueError('That area is too small.')
    name = re.sub(r'\s+', ' ', str(name or '').strip()) or 'Area'
    if not _MARKER_NAME.match(name):
        raise ValueError('An area name is letters, digits, spaces and _ (starting with a letter, 48 at most).')
    name = _unique_marker(name, {a['name'] for a in sess.areas})
    sess.areas.append(dict(name=name, layer='', id=max([int(a['id']) for a in sess.areas], default=0) + 1,
                           points=pts, unknown_u32=0))
    return f'Drew area {name} ({len(pts)} corners).'


def _do_delete_marker(sess: EditorSession, kind: str, name: str) -> str:
    if kind == 'area':
        before = len(sess.areas)
        sess.areas = [a for a in sess.areas if a['name'] != name]
        if len(sess.areas) == before:
            raise ValueError(f'No area named {name}.')
        return f'Removed area {name}.'
    hit = [o for o in _waypoints(sess) if str(_prop_dict(o).get('waypointName') or '') == name]
    if not hit:
        raise ValueError(f'No waypoint named {name}.')
    if re.fullmatch(r'Player_\d+_Start', name):
        raise ValueError("A player's start stays; move the fortress instead.")
    wid = int(_prop_dict(hit[0]).get('waypointID') or 0)
    sess.objects = [o for o in sess.objects if o is not hit[0]]
    sess.wp_links = [(a, b) for a, b in sess.wp_links if wid not in (a, b)]
    return f'Removed waypoint {name}.'


# ====================================================================== SUN AND LIGHT
# Worldbuilder's global lighting, simply: where the sun stands (compass bearing, height above the horizon), its colour
# and the shade's (ambient) colour, written to the map's GlobalLighting for its time of day; the fill lights stay.
LIGHT_PRESETS = {
    'dawn': dict(azimuth=90, elevation=14, sun=(1.00, 0.72, 0.50), ambient=(0.22, 0.20, 0.25)),
    'morning': dict(azimuth=120, elevation=35, sun=(0.95, 0.88, 0.75), ambient=(0.22, 0.23, 0.26)),
    'noon': dict(azimuth=180, elevation=64, sun=(0.86, 0.85, 0.80), ambient=(0.26, 0.27, 0.30)),
    'afternoon': dict(azimuth=230, elevation=38, sun=(0.78, 0.72, 0.62), ambient=(0.20, 0.21, 0.24)),
    'dusk': dict(azimuth=272, elevation=11, sun=(1.00, 0.56, 0.36), ambient=(0.20, 0.16, 0.22)),
    'night': dict(azimuth=300, elevation=48, sun=(0.34, 0.42, 0.62), ambient=(0.10, 0.12, 0.19)),
}


def _sun_vector(azimuth: float, elevation: float) -> tuple[float, float, float]:
    """The direction sunlight travels (map x east, y north, z up) from a sun at that compass bearing and height."""
    a, e = math.radians(azimuth), math.radians(max(2.0, min(89.0, elevation)))
    return (-math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), -math.sin(e))


def _lighting_value(m):
    from mapworkshop.formats import lighting
    c = m.chunk('GlobalLighting')
    return lighting.decode(c.data, c.version), c.version


def lighting_payload(project_id: str, project: dict) -> dict:
    """The sun of the map's time of day: bearing, height, sun and shade colours (0-1), and the presets."""
    sess = _ensure_session(project_id, project)
    with sess.lock:
        try:
            value, _ = _lighting_value(project['result'].map)
            tod = int(value.get('time_of_day') or 2)
            cfg = value['configurations'][max(0, min(3, tod - 1))]
            sun = next(l for l in cfg if l['target'] == 'terrain' and l['light_index'] == 0)
            dx, dy, dz = (float(v) for v in sun['direction'])
            flat = math.hypot(dx, dy)
            az = (math.degrees(math.atan2(-dx, -dy)) + 360.0) % 360.0
            el = math.degrees(math.atan2(-dz, flat)) if flat or dz else 45.0
            out = dict(azimuth=round(az), elevation=round(el), sun=[round(float(v), 3) for v in sun['diffuse']],
                       ambient=[round(float(v), 3) for v in sun['ambient']], time_of_day=tod)
        except Exception:
            out = dict(azimuth=230, elevation=38, sun=[0.78, 0.72, 0.62], ambient=[0.2, 0.21, 0.24], time_of_day=2)
    out['presets'] = {k: dict(v, sun=list(v['sun']), ambient=list(v['ambient'])) for k, v in LIGHT_PRESETS.items()}
    return out


def _do_set_lighting(project: dict, sess: EditorSession, params: dict) -> str:
    from mapworkshop.formats import lighting
    m = project['result'].map
    names = {m.names[c.name_id] for c in m.chunks}
    if 'GlobalLighting' not in names:
        raise ValueError('This map has no lighting to change.')
    preset = LIGHT_PRESETS.get(str(params.get('preset') or ''))
    pick = lambda key, default: params[key] if params.get(key) is not None else (preset or {}).get(key, default)
    az = float(pick('azimuth', 230)) % 360.0
    el = max(2.0, min(89.0, float(pick('elevation', 38))))
    sun = [max(0.0, min(1.0, float(v))) for v in pick('sun', (0.78, 0.72, 0.62))][:3]
    amb = [max(0.0, min(1.0, float(v))) for v in pick('ambient', (0.2, 0.21, 0.24))][:3]
    if len(sun) != 3 or len(amb) != 3:
        raise ValueError('A colour needs red, green and blue.')
    value, version = _lighting_value(m)
    direction = _sun_vector(az, el)
    for cfg in value['configurations']:                 # every time slot: the map looks the same whichever is used
        for light in cfg:
            if light['light_index'] != 0:
                continue
            light['direction'] = direction
            light['ambient'] = tuple(amb)
            light['diffuse'] = tuple(sun) if light['target'] == 'terrain' else tuple(min(1.0, v * 1.1) for v in sun)
    m.chunk('GlobalLighting').data = lighting.encode(value, version)
    sess.lighting_bytes = _chunk_bytes(m, 'GlobalLighting')
    return f'Sun set: bearing {round(az)}°, {round(el)}° up.'


# ====================================================================== WALLS AND FENCES
# Worldbuilder's wall and fence lines: a chain wall (the game's own wall kits, mapkit.walls: segments end to end, a
# hub at every corner, a gate where asked) or a fence (any of the game's fences, barricades and hedges, end to end).
WALL_KITS = {'men': 'Men of the West wall', 'dwarves': 'Dwarven wall', 'elves': 'Elven wall',
             'dol_guldur': 'Dol Guldur wall'}
_FENCES = None
_FENCE_SPANS: dict[str, tuple[float, bool]] = {}


def fence_list() -> list[dict]:
    """The game's drawable fences, barricades and hedges (faction build pieces left out)."""
    global _FENCES
    if _FENCES is not None:
        return _FENCES
    out = []
    try:
        from companion import asset3d
        from companion.biomes import asset_rules
        assets, _ = asset3d._ensure_assets()
        broken = set(getattr(asset_rules, 'BROKEN', ()))
        for key, entry in (assets.templates.items() if assets is not None else ()):
            name = entry['name']
            if (entry.get('kind') not in ('Object', 'ObjectReskin') or name in broken
                    or not re.search(r'fence|barricade|palisade|hedge', key)
                    or re.search(r'structure|foundation|expansion', key)):
                continue
            info = assets.template_model(name)
            if info and not info.get('editor') and not info.get('unit'):
                out.append({'template': name, 'label': _humanize_tpl(name)})
    except Exception:
        out = []
    out.sort(key=lambda f: f['label'].lower())
    if out:
        _FENCES = out
    return out


def _fence_span(template: str) -> tuple[float, bool]:
    """(length along the fence, whether its model runs along its x axis), from the model's bounds."""
    if template not in _FENCE_SPANS:
        from companion import asset3d
        b = (asset3d.model_payload(template) or {}).get('bounds')
        if b:
            dx, dy = float(b[1][0] - b[0][0]), float(b[1][1] - b[0][1])
            _FENCE_SPANS[template] = (max(12.0, max(dx, dy) * 0.97), dx >= dy)
        else:
            _FENCE_SPANS[template] = (30.0, True)
    return _FENCE_SPANS[template]


def _fence_line(points: list[tuple[float, float]], template: str) -> list[tuple[float, float, float]]:
    """(x, y, angle) of fence pieces end to end along the polyline."""
    span, along_x = _fence_span(template)
    face = 0.0 if along_x else math.pi / 2
    out = []
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        length = math.hypot(bx - ax, by - ay)
        if length < span * 0.5:
            continue
        n = max(1, round(length / span))
        step = length / n
        dx, dy = (bx - ax) / length, (by - ay) / length
        heading = math.atan2(dy, dx)
        for i in range(n):
            t = step * (i + 0.5)
            out.append((ax + dx * t, ay + dy * t, heading + face))
    return out


def _bases_still_connected(sess: EditorSession, blocked: np.ndarray) -> bool:
    """Whether every fortress still reaches the first with `blocked` cells closed (a wall's line)."""
    walk = _walkable_grid(sess) & ~blocked
    starts = sess.starts()
    if len(starts) < 2:
        return True
    b = sess.border
    inner = walk[b:walk.shape[0] - b, b:walk.shape[1] - b] if b else walk
    ih, iw = inner.shape

    def cell(wx, wy):
        r = max(0, min(ih - 1, int(round(wy / st.CELL))))
        c = max(0, min(iw - 1, int(round(wx / st.CELL))))
        for rad in range(0, 14):
            r0, r1, c0, c1 = max(0, r - rad), min(ih, r + rad + 1), max(0, c - rad), min(iw, c + rad + 1)
            ys, xs = np.nonzero(inner[r0:r1, c0:c1])
            if ys.size:
                return int(r0 + ys[0]), int(c0 + xs[0])
        return None
    first = cell(*starts[0])
    if first is None:
        return False
    reached = fastflood.flood(inner, [first])
    return all((pt := cell(sx, sy)) is not None and reached[pt] for sx, sy in starts[1:])


def _do_draw_wall(sess: EditorSession, lines: list[list[tuple[float, float]]], kind: str, gate: bool) -> str:
    """A chain wall or a fence along each line; pieces on water or cliffs are left out; never in a fortress's yard or
    on a site, and never closing a fortress off from the others."""
    from mapworkshop.mapkit import walls
    is_wall = kind.startswith('wall:')
    name = kind.split(':', 1)[1] if ':' in kind else kind
    if is_wall and name not in WALL_KITS:
        raise ValueError(f'No wall kit called {name}.')
    if not is_wall and name not in {f['template'] for f in fence_list()} and not _known_template(name, sess):
        raise ValueError(f'The game has no fence called {name}.')
    for line in lines:
        for o in sess.objects:
            k = _inspect_kind(o)
            if k in ('base', 'site', 'lair', 'farm', 'flag'):
                pad = 240.0 if k == 'base' else 70.0
                d = float(st._polyline_distance(np.array([[float(o['x'])]]), np.array([[float(o['y'])]]), line)[0, 0])
                if d < pad:
                    what = {'base': 'a fortress\'s yard', 'farm': 'an AI farm site', 'flag': 'a site'}.get(k, o['template'])
                    raise ValueError(f'The line runs through {what}; draw it further off.')
    band = np.zeros(sess.z.shape, dtype=bool)
    for line in lines:
        band |= st._polyline_distance(sess.x, sess.y, line) <= 14.0
    if _bases_still_connected(sess, np.zeros_like(band)) and not _bases_still_connected(sess, band):
        raise ValueError('That line would close a fortress off from the others; leave a gap.')
    sl = st.slope_of(sess.z)
    wl = sess.water_level if (sess.has_water and not sess.below) else None
    placed, skipped = [], 0
    for line in lines:
        if is_wall:
            pts = [line[0]] + [p for a, p in zip(line, line[1:]) if math.dist(a, p) >= 60.0]
            if len(pts) < 2:
                continue
            at = None
            if gate and 'gate' in walls.KITS[name].pieces:
                runs = list(zip(pts, pts[1:]))
                ra, rb = max(runs, key=lambda r: math.dist(*r))
                at = {'gate': [((ra[0] + rb[0]) / 2, (ra[1] + rb[1]) / 2)]}
            try:
                pieces = [(p.template, p.x, p.y, p.angle) for p in walls.wall_line(pts, kit=name, at=at)]
            except ValueError:
                pieces = [(p.template, p.x, p.y, p.angle) for p in walls.wall_line(pts, kit=name)]
        else:
            pieces = [(name, x_, y_, a_) for x_, y_, a_ in _fence_line(line, name)]
        for tpl, px, py, pa in pieces:
            c = int(np.argmin(np.abs(sess.x[0] - px)))
            r = int(np.argmin(np.abs(sess.y[:, 0] - py)))
            if not (0 <= px <= sess.ex and 0 <= py <= sess.ey) or sl[r, c] > st.IMPASSABLE_SLOPE or (
                    wl is not None and sess.z[r, c] < float(wl) - 3.0):
                skipped += 1
                continue
            placed.append(_new_obj(tpl, px, py, angle=pa, layer='EditorWalls',
                                   owner='PlyrCivilian/teamPlyrCivilian'))
    if not placed:
        raise ValueError('Nothing could stand there (water or cliffs all along, or the line is too short).')
    sess.objects.extend(placed)
    label = WALL_KITS[name] if is_wall else _humanize_tpl(name)
    return f'Built {len(placed)} pieces of {label}.' + (f' {skipped} left out on water or cliffs.' if skipped else '')


def walls_payload() -> dict:
    return {'walls': [{'id': f'wall:{k}', 'label': v} for k, v in WALL_KITS.items()],
            'fences': [{'id': f'fence:{f["template"]}', 'label': f['label'], 'template': f['template']} for f in fence_list()]}


# ====================================================================== GROUND TEXTURES
_TEXTURE_LIST = None


def _texture_there(assets, name):
    """Whether the texture's picture is in the game's files (looked up, not decoded)."""
    file = getattr(assets, 'terrain_textures', {}).get(name.lower())
    return bool(file) and assets.texture_key(file) is not None


def terrain_texture_list() -> list[dict]:
    """Every ground texture the game has (terrain.ini), [{name, group}], group from the name's first word (Grass,
    Dirt, Rock, Cliff, Snow, ...). Empty without the game's files."""
    global _TEXTURE_LIST
    if _TEXTURE_LIST is not None:
        return _TEXTURE_LIST
    try:
        from companion import asset3d
        assets, _ = asset3d._ensure_assets()
        text = assets.ini_text('terrain.ini') if assets is not None else ''
    except Exception:
        text = ''
    seen, out = set(), []
    for name in re.findall(r'(?m)^Terrain\s+(\w+)', text or ''):
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        # terrain.ini names ~40 textures (Fangorn's grasses among them) whose picture the game doesn't ship: painted,
        # they would have nothing to draw
        if not _texture_there(assets, name):
            continue
        m = re.match(r'[A-Z]?[a-z]+', name)
        out.append({'name': name, 'group': (m.group(0).title() if m else 'Other')})
    out.sort(key=lambda t: (t['group'], t['name'].lower()))
    if out:
        _TEXTURE_LIST = out
    return out


def textures_payload(project_id: str, project: dict) -> dict:
    """The map's own textures (its palette, the cliff one last, with how much ground each covers) and the game's."""
    sess = _ensure_session(project_id, project)
    with sess.lock:
        counts = np.bincount(sess.labels.ravel().astype(np.int64), minlength=len(sess.palette))
        total = max(1, int(sess.labels.size))
        mine = [{'name': n, 'share': round(float(counts[i]) / total, 4), 'cliff': i == len(sess.palette) - 1}
                for i, n in enumerate(sess.palette)]
    return {'map': mine, 'game': terrain_texture_list(), 'max': st.PALETTE_MAX}


def texture_at(project_id: str, project: dict, x: float, y: float) -> str | None:
    """The ground texture at world (x, y)."""
    sess = _ensure_session(project_id, project)
    with sess.lock:
        col = int(np.argmin(np.abs(sess.x[0] - x)))
        row = int(np.argmin(np.abs(sess.y[:, 0] - y)))
        i = int(sess.labels[row, col])
        return sess.palette[i] if 0 <= i < len(sess.palette) else None


# ====================================================================== AMBIENT SOUND
# The game's own sound objects, as the official maps use them (generation/ambience.py): one AmbStream_* bed at the
# centre with its range stretched over the map, and Amb_* point sounds where their source would be.
SOUND_GROUPS = (
    ('Water', ('water', 'ocean', 'wave', 'river', 'creek', 'lake', 'splash', 'waterfall', 'surf')),
    ('Birds', ('bird', 'crow', 'owl', 'falcon', 'buzzard', 'gull', 'eagle')),
    ('Wind', ('wind', 'storm', 'thunder', 'rain')),
    ('Creatures', ('creature', 'critter', 'howl', 'wolf', 'insect', 'cricket', 'fly', 'frog', 'swamp', 'ronk', 'bat')),
    ('Villages and camps', ('village', 'dog', 'chicken', 'stable', 'camp', 'fire', 'smith', 'mill', 'walla', 'cow', 'sheep', 'horse')),
    ('Stone, wood and metal', ('rock', 'dirt', 'creak', 'shutter', 'metal', 'chain', 'tree')),
    ('Fire and magic', ('lava', 'steam', 'hiss', 'magic', 'chime', 'torch')),
)


def _sound_group(name: str) -> str:
    low = name.lower()
    for group, words in SOUND_GROUPS:
        if any(w in low for w in words):
            return group
    return 'Other'


def _is_sound(tpl: str) -> bool:
    low = str(tpl or '').lower()
    return low.startswith('amb_') or low.startswith('ambstream_')


def sound_list() -> dict:
    """The game's ambient sounds: the beds (AmbStream_*) and the point sounds (Amb_*) by group."""
    try:
        from companion.biomes import ecology        # every game object (the 3D list holds only drawable ones)
        templates = ecology._assets().templates
    except Exception:
        return dict(beds=[], groups=[])
    names = sorted({t['name'] for t in templates.values() if _is_sound(t.get('name', ''))}, key=str.lower)
    beds = [n for n in names if n.lower().startswith('ambstream_')]
    groups: dict[str, list] = {}
    for n in names:
        if not n.lower().startswith('ambstream_'):
            groups.setdefault(_sound_group(n), []).append(n)
    order = [g for g, _ in SOUND_GROUPS] + ['Other']
    return dict(beds=beds, groups=[dict(name=g, sounds=groups[g]) for g in order if g in groups])


def sounds_payload(sess: EditorSession) -> dict:
    """The map's sound bed and its point sounds (with their range where it's set)."""
    bed, points = None, []
    for o in sess.objects:
        tpl = str(o.get('template') or '')
        if not _is_sound(tpl):
            continue
        p = _prop_dict(o)
        rng = float(p.get('objectSoundAmbientMaxRange') or 0.0) if p.get('objectSoundAmbientCustomized') else 0.0
        if tpl.lower().startswith('ambstream_'):
            bed = tpl
        else:
            points.append(dict(id=_object_uid(o), template=tpl, x=round(float(o['x']), 1), y=round(float(o['y']), 1),
                               range=round(rng)))
    return dict(bed=bed, points=points)


def _sound_known(tpl: str) -> bool:
    try:
        from companion.biomes import ecology
        return str(tpl).lower() in ecology._assets().templates
    except Exception:
        return False


def _do_set_sound_bed(sess: EditorSession, tpl: str) -> str:
    tpl = str(tpl or '').strip()
    if tpl and (not tpl.lower().startswith('ambstream_') or not _sound_known(tpl)):
        raise ValueError(f'{tpl} is not one of the game\'s sound beds.')
    sess.objects = [o for o in sess.objects if not str(o.get('template') or '').lower().startswith('ambstream_')]
    if not tpl:
        return 'The map has no sound bed now (only its point sounds).'
    reach = math.hypot(sess.ex, sess.ey) / 2
    sess.objects.append(_new_obj(tpl, sess.ex / 2, sess.ey / 2, layer='Ambience', extra=[
        ('objectSoundAmbientCustomized', 0, 1),
        ('objectSoundAmbientMinRange', 2, float(round(reach * .95))),
        ('objectSoundAmbientMaxRange', 2, float(round(reach * 1.05)))]))
    return f'Sound bed: {tpl}.'


def _do_add_sound(sess: EditorSession, pts: list, tpl: str, reach: float) -> str:
    tpl = str(tpl or '').strip()
    if not tpl.lower().startswith('amb_') or not _sound_known(tpl):
        raise ValueError('Choose one of the game\'s point sounds first.')
    extra = None
    if reach and reach > 0:
        reach = max(50.0, min(3000.0, float(reach)))
        extra = [('objectSoundAmbientCustomized', 0, 1), ('objectSoundAmbientMinRange', 2, float(round(reach * .6))),
                 ('objectSoundAmbientMaxRange', 2, float(round(reach)))]
    placed = 0
    for x, y in pts:
        if 0.0 <= x <= sess.ex and 0.0 <= y <= sess.ey:
            sess.objects.append(_new_obj(tpl, x, y, layer='EditorSound', extra=extra))
            placed += 1
    if not placed:
        raise ValueError('Sounds go inside the playable map.')
    return f'Placed {tpl}' + (f' x{placed}' if placed > 1 else '') + (f', heard to {round(reach)}' if extra else '') + '.'


# ====================================================================== MEASURE AND HEIGHT PROBE
FOOT_SPEED, HORSE_SPEED = 60.0, 100.0          # game units a second, as the plan's Measure (soldiers, cavalry)


def _cell_of(sess: EditorSession, x: float, y: float) -> tuple[int, int]:
    return sess.cell(float(x), float(y))


def _ground_at(sess: EditorSession, walk: np.ndarray, sl: np.ndarray, r: int, c: int) -> str:
    z = float(sess.z[r, c])
    if sess.water_level is not None and not sess.below and float(sess.water_level) - z > 0:
        return 'deep water' if not walk[r, c] else 'shallow water'
    if not walk[r, c]:
        return 'cliff' if sl[r, c] > st.IMPASSABLE_SLOPE else 'impassable'
    return 'flat ground' if sl[r, c] < st.CLIFF_SLOPE * 0.5 else 'sloped ground'


def _walk_distance(walk: np.ndarray, a: tuple[int, int], b: tuple[int, int], cell: float) -> float | None:
    """Length of the shortest walk from cell a to b over walkable cells (octagonal steps on a grid at most ~220 a
    side), or None when b can't be reached."""
    k = max(1, int(np.ceil(max(walk.shape) / 220)))
    h, w = walk.shape[0] // k, walk.shape[1] // k
    g = walk[:h * k, :w * k].reshape(h, k, w, k).mean(axis=(1, 3)) >= 0.5
    a2 = (min(h - 1, a[0] // k), min(w - 1, a[1] // k))
    b2 = (min(h - 1, b[0] // k), min(w - 1, b[1] // k))
    g[a2] = g[b2] = True
    seen = np.zeros_like(g)
    seen[a2] = True
    front = seen.copy()
    for step in range(1, h * w):
        grow = front.copy()
        grow[1:, :] |= front[:-1, :]
        grow[:-1, :] |= front[1:, :]
        grow[:, 1:] |= front[:, :-1]
        grow[:, :-1] |= front[:, 1:]
        if step % 2:                                     # every other step diagonals too: octagonal distance
            grow[1:, 1:] |= front[:-1, :-1]
            grow[1:, :-1] |= front[:-1, 1:]
            grow[:-1, 1:] |= front[1:, :-1]
            grow[:-1, :-1] |= front[1:, 1:]
        front = grow & g & ~seen
        if not front.any():
            return None
        seen |= front
        if seen[b2]:
            return step * k * cell * 1.04               # the octagon's small shortfall to a true circle
    return None


def probe_payload(project_id: str, project: dict, x0: float, y0: float, x1: float | None = None,
                  y1: float | None = None) -> dict:
    """At a point: height, slope, ground and texture. Along a line: its length, rise, a 48-point height profile, the
    steepest stretch, the walk round obstacles, and march times."""
    sess = _ensure_session(project_id, project)
    with sess.lock:
        walk = _walkable_grid(sess)
        sl = st.slope_of(sess.z)

        def point(x, y):
            r, c = _cell_of(sess, x, y)
            i = int(sess.labels[r, c])
            depth = (float(sess.water_level) - float(sess.z[r, c])) if sess.water_level is not None and not sess.below else 0.0
            return dict(x=round(x, 1), y=round(y, 1), z=round(float(sess.z[r, c]), 1),
                        slope=round(float(np.degrees(np.arctan(sl[r, c]))), 1), ground=_ground_at(sess, walk, sl, r, c),
                        water_depth=round(depth, 1) if depth > 0 else 0.0,
                        texture=sess.palette[i] if 0 <= i < len(sess.palette) else None)
        out = dict(a=point(float(x0), float(y0)))
        if x1 is None or y1 is None:
            return out
        out['b'] = point(float(x1), float(y1))
        dist = float(np.hypot(float(x1) - float(x0), float(y1) - float(y0)))
        n = 48
        prof, blocked = [], 0
        for t in np.linspace(0.0, 1.0, n):
            r, c = _cell_of(sess, float(x0) + (float(x1) - float(x0)) * t, float(y0) + (float(y1) - float(y0)) * t)
            prof.append(round(float(sess.z[r, c]), 1))
            blocked += int(not walk[r, c])
        steep = max((abs(prof[i + 1] - prof[i]) / max(1e-6, dist / (n - 1)) for i in range(n - 1)), default=0.0)
        walk_d = _walk_distance(walk, _cell_of(sess, x0, y0), _cell_of(sess, x1, y1), float(st.CELL)) if dist > 1 else 0.0
        if walk_d is not None:
            walk_d = max(walk_d, dist)
        out.update(distance=round(dist), rise=round(out['b']['z'] - out['a']['z'], 1), profile=prof,
                   steepest=round(float(np.degrees(np.arctan(steep))), 1), blocked_share=round(blocked / n, 2),
                   walk=round(walk_d) if walk_d is not None else None,
                   foot_s=round((walk_d if walk_d is not None else dist) / FOOT_SPEED),
                   horse_s=round((walk_d if walk_d is not None else dist) / HORSE_SPEED))
        return out


# ====================================================================== CATALOG PAYLOAD
def catalog_payload() -> dict:
    """Return Studio Editor palettes (regions, landforms, lairs, sites, scenes, assets, atmospheres)."""
    from companion.biomes.ecology import ECOLOGIES
    from companion.biomes.library import load_regions

    reg_meta = load_regions()
    regions = [
        {'id': rid, 'name': reg_meta[rid].display if rid in reg_meta else rid.title(),
         'color': reg_meta[rid].color if rid in reg_meta else '#7a6c50'}
        for rid in ECOLOGIES
    ]
    lib = _get_scene_library()
    kinds = sorted({k for k, _ in lib})
    cultures = sorted({c for _, c in lib})
    counts = {f'{k}|{c}': len(v) for (k, c), v in lib.items()}

    assets = _expanded_asset_catalog()
    asset_categories = list(dict.fromkeys(a['category'] for a in assets))

    return {
        'sites': [
            {'template': 'Outpost', 'label': 'Outpost'},
            {'template': 'Inn', 'label': 'Inn'},
            {'template': 'SignalFire', 'label': 'Signal Fire'},
            {'template': 'ShipWright', 'label': 'Port (Shore Snap)'},
        ],
        'lairs': [
            {'template': t, 'label': t.replace('Moriar', '').replace('Lair', ' Lair').replace('Snow', ' (Snow)')}
            for t in LAIR_TEMPLATES
        ],
        'bridges': [
            {
                'template': tpl,
                'label': kit['label'],
                'hint': kit['hint'],
                'length': kit['length'],
                'width': kit['width'],
                'style': kit.get('style', 0),
            }
            for tpl, kit in st.BRIDGE_KITS.items()
        ],
        'landforms': [
            {'id': 'canyon', 'label': 'Canyon', 'drag': 'line', 'hint': 'Drag or left-click chain points (right-click to smooth) to carve a meandering gorge'},
            {'id': 'ridge', 'label': 'Mountain Range', 'drag': 'line', 'hint': 'Drag or left-click chain points (right-click to smooth) to raise a mountain range'},
            {'id': 'hill', 'label': 'Hill', 'drag': 'radial', 'hint': 'Click or drag radius to raise a natural hill'},
            {'id': 'plateau', 'label': 'Plateau', 'drag': 'radial', 'hint': 'Flat-topped mesa with walkable ramps'},
            {'id': 'crater', 'label': 'Crater', 'drag': 'radial', 'hint': 'Ringed crater rim with breached passes'},
            {'id': 'basin', 'label': 'Basin', 'drag': 'radial', 'hint': 'Sunken valley bowl'},
            {'id': 'lake', 'label': 'Lake', 'drag': 'radial', 'hint': 'Carve a water-filled lake'},
            {'id': 'island', 'label': 'Island', 'drag': 'radial', 'hint': 'Raise a dry island above the water'},
            {'id': 'dunes', 'label': 'Sand Dunes', 'drag': 'line', 'hint': 'Wind-swept directional dunes'},
            {'id': 'pocket', 'label': 'Fortified Pocket', 'drag': 'pocket', 'hint': 'Drag center toward opening direction (or dial angle/wall thickness) for a mountain citadel'},
        ],
        'regions': regions,
        'assets': assets,
        'asset_categories': asset_categories,
        'scene_kinds': kinds,
        'scene_cultures': cultures,
        'scene_counts': counts,
        'total_scenes': sum(counts.values()),
        'atmospheres': [
            {'id': 'clear', 'label': 'Sunny / Clear'},
            {'id': 'haze', 'label': 'Misty Haze'},
            {'id': 'dusk', 'label': 'Golden Dusk'},
            {'id': 'rain', 'label': 'Light Rain'},
            {'id': 'snow', 'label': 'Northern Snow'},
            {'id': 'shadow', 'label': 'Shadow of Mordor'},
        ],
        'mirror_modes': [
            {'id': 'off', 'label': 'Off'},
            {'id': '2way', 'label': '2-Way (180°)'},
            {'id': 'rotational', 'label': 'N-Way Rotational'},
            {'id': 'mirror_x', 'label': 'Left ↔ Right'},
            {'id': 'mirror_y', 'label': 'Top ↕ Bottom'},
            {'id': 'mirror_diag', 'label': 'Diagonal'},
        ],
    }


def _scenery_counts(sess: EditorSession) -> dict:
    """Every tree, shrub and rock on the map as the editor's tools see them (ferns, grass and flowers are
    shrubs, whether or not the game draws them from its shrub buffer): what the frequency sliders scale."""
    out = {'trees': 0, 'shrubs': 0, 'rocks': 0}
    names = {'tree': 'trees', 'shrub': 'shrubs', 'rock': 'rocks'}
    for o in sess.objects:
        if not _is_road_obj(o):
            k = names.get(_classify_template(o['template']))
            if k:
                out[k] += 1
    return out


def _scenery_freq_payload(sess: EditorSession) -> dict:
    bud = _scenery_counts(sess)
    buf = sess.budgets or _compute_budgets(sess)
    caps = {'trees': TREE_CAP, 'shrubs': SHRUB_CAP, 'rocks': ROCK_CAP}
    fallbacks = {'trees': 240, 'shrubs': 360, 'rocks': 120}
    out = {}
    for cat in ('trees', 'shrubs', 'rocks'):
        cur = int(bud.get(cat, 0))
        base = int(sess.scenery_base.get(cat, 0))
        ref = base if base > 0 else fallbacks[cat]
        pct = int(round((cur / max(1, ref)) * 100)) if (base > 0 or cur > 0) else 0
        out[cat] = {
            'count': cur,
            'base': base,
            'ref': ref,
            'pct': max(0, min(200, pct)),
            # the most the slider can reach: rocks their own cap; trees and shrubs as far as the game's buffer has room
            'cap': caps[cat] if cat == 'rocks' else cur + max(0, caps[cat] - int(buf.get(cat, 0))),
        }
    return out


def state_payload(project_id: str, project: dict) -> dict:
    """Return full Studio Editor live state payload for the frontend."""
    sess = _ensure_session(project_id, project)
    with sess.lock:
        return {
            'project_id': project_id,
            'rev': sess.rev,
            'dirty': sess.dirty,
            'edit_count': sess.edit_count,
            'can_undo': len(sess.history) > 0,
            'last_pasted': list(getattr(sess, 'last_pasted', None) or []),
            'marks': markers_payload(sess),
            'sounds': sounds_payload(sess),
            'can_redo': len(sess.redo_entries) > 0,
            'undo_label': sess.history[-1]['label'] if sess.history else '',
            'redo_label': sess.redo_entries[-1]['label'] if sess.redo_entries else '',
            'history': [
                {
                    'id': e['id'],
                    'seq': i + 1,
                    'label': e['label'],
                    'summary': e['summary'],
                    'time': e['time'],
                    'action': e['action'],
                }
                for i, e in enumerate(sess.history)
            ],
            'message': sess.last_message,
            'extent': [round(sess.ex, 1), round(sess.ey, 1)],
            'water_level': round(sess.water_level, 1) if sess.water_level is not None else None,
            'has_water': sess.has_water,
            'below': sess.below,
            'atmosphere': sess.atmosphere,
            'primary_region': sess.primary_region(project['result']),
            'z_range': [round(float(sess.z.min()), 1), round(float(sess.z.max()), 1)],
            'guardrail': sess.guardrail,
            'budgets': sess.budgets,
            'scenery_freq': _scenery_freq_payload(sess),
            'editable_objects': editable_objects_payload(sess),
            'play_grid': st.build_playability_grid(
                sess.z, sess.imp_ov, sess.water_level, sess.below, sess.border, sess.ex, sess.ey, size=80,
            ),
            'edge_insets': {
                'base': round(_edge_inset(sess, 'base'), 1),
                'site': round(_edge_inset(sess, 'site'), 1),
                'port': round(_edge_inset(sess, 'port'), 1),
                'lair': round(_edge_inset(sess, 'lair'), 1),
                'farm': round(_edge_inset(sess, 'farm'), 1),
                'scene': round(_edge_inset(sess, 'scene'), 1),
                'asset': round(_edge_inset(sess, 'asset'), 1),
            },
        }


# ====================================================================== GENERATOR PLACEMENT RULES & RESCULPTING
def _uv_to_world(sess: EditorSession, u: float, v: float) -> tuple[float, float]:
    return (
        max(10.0, min(sess.ex - 10.0, float(u) * sess.ex)),
        max(10.0, min(sess.ey - 10.0, (1.0 - float(v)) * sess.ey)),
    )


def _uv_to_world_strict(sess: EditorSession, u: float, v: float) -> tuple[float, float]:
    """Reject coordinates outside [0, 1] rather than clamping objects onto the map edge."""
    fu, fv = float(u), float(v)
    if not (0.0 <= fu <= 1.0 and 0.0 <= fv <= 1.0):
        raise ValueError('Cannot place or move outside the playable map boundary.')
    return fu * sess.ex, (1.0 - fv) * sess.ey


def _edge_inset(sess: EditorSession, kind: str, radius: float = 110.0) -> float:
    """Playable edge margin matching pipeline / economy / capturable_sites insets."""
    span = min(sess.ex, sess.ey)
    if kind == 'base':
        return min(480.0, span * 0.18)
    if kind == 'farm':
        return min(280.0, span * 0.14)
    if kind in ('site', 'lair'):
        return min(260.0, span * 0.13)
    if kind == 'port':
        return min(200.0, span * 0.11)
    if kind == 'scene':
        return min(max(200.0, float(radius) + 40.0), span * 0.18)
    return min(140.0, span * 0.08)


def _spot_is_dry_walkable(sess: EditorSession, wx: float, wy: float,
                          imp: np.ndarray, wdist: np.ndarray,
                          inset: float, min_water: float, foot_r: float = 65.0) -> tuple[bool, str]:
    """Check bounds, impassability, water clearance, and underground rock/chasm over a footprint."""
    if not (inset <= wx <= sess.ex - inset and inset <= wy <= sess.ey - inset):
        return False, f'Too close to the map border (keep at least {int(round(inset))}u inside playable edge).'
    rr, cc = sess.cell(wx, wy)
    if sess.below:
        if sess.z[rr, cc] < st.UNDERGROUND_FLOOR - 65.0:
            return False, 'Blocked: underground abyss chasm.'
        if imp[rr, cc]:
            return False, 'Blocked: solid underground cavern rock wall (carve a hall here first).'
    if sess.water_level is not None and not sess.below:
        if sess.z[rr, cc] < float(sess.water_level) + 0.5:
            return False, 'Blocked: underwater (land structures require dry ground).'
        if wdist[rr, cc] < min_water:
            return False, f'Too close to water (needs at least {int(round(min_water))}u dry shoreline clearance).'
    # Check local footprint cells for impassable cliffs / rock / cave walls
    r_cells = max(1, int(round(foot_r / st.CELL)))
    H, W = imp.shape
    r0, r1 = max(0, rr - r_cells), min(H, rr + r_cells + 1)
    c0, c1 = max(0, cc - r_cells), min(W, cc + r_cells + 1)
    imp_patch = imp[r0:r1, c0:c1]
    if imp_patch.size and float(imp_patch.mean()) > 0.18:
        return False, 'Blocked: impassable cliff or rock wall (smooth or carve terrain first).'
    return True, ''


def _validate_placement(sess: EditorSession, kind: str, template: str,
                        wx: float, wy: float, angle: float = 0.0,
                        exclude_id: str | None = None, radius: float = 110.0) -> tuple[bool, float, str]:
    """Validate placement against the generator's real playability rules (pipeline/economy/capturable_sites).

    Returns (valid, adjusted_angle, error_reason).
    """
    from mapworkshop.mapkit import sites as mk_sites

    imp = _effective_impassable(sess)
    wdist = st.water_distance(sess.z, sess.water_level, below=sess.below)
    span = min(sess.ex, sess.ey)

    # Ports (ShipWright) have dedicated shoreline rules — never placed inland or off-map
    if template == 'ShipWright' or kind == 'port':
        if sess.below:
            return False, angle, 'Ports (ShipWright) are Surface only and cannot be placed underground.'
        if sess.water_level is None:
            return False, angle, 'Ports require water on the map (enable Water Level or Carve Water first).'
        inset = _edge_inset(sess, 'port')
        if not (inset <= wx <= sess.ex - inset and inset <= wy <= sess.ey - inset):
            return False, angle, f'Port too close to the map border (keep {int(round(inset))}u inside playable bounds).'
        fx, fy = mk_sites.flag_position('ShipWright', wx, wy, angle)
        f_inset = min(140.0, span * 0.08)
        if not (f_inset <= fx <= sess.ex - f_inset and f_inset <= fy <= sess.ey - f_inset):
            return False, angle, 'Port Capture Flag would land outside the playable map border.'
        fr, fc = sess.cell(fx, fy)
        if sess.z[fr, fc] < float(sess.water_level) + 0.5 or imp[fr, fc]:
            return False, angle, 'Port Capture Flag needs dry, walkable land behind the dock.'
        return True, angle, ''

    inset = _edge_inset(sess, kind, radius=radius)
    min_water = {'base': 180.0, 'farm': 105.0, 'site': 80.0, 'lair': 80.0, 'scene': 75.0}.get(kind, 35.0)
    foot_r = {'base': 180.0, 'farm': 95.0, 'site': 85.0, 'lair': 85.0, 'scene': max(80.0, radius * 0.65)}.get(kind, 45.0)

    # Shore landmarks/docks are allowed near water
    is_shore_asset = template in ('LB_LightHouse', 'LBBoatRepairShack', 'ElvenShipWreck01', 'ElvenShipWreck02', 'ShireMill') or kind == 'dock'
    if is_shore_asset:
        min_water = 0.0

    ok_spot, reason = _spot_is_dry_walkable(sess, wx, wy, imp, wdist, inset, min_water, foot_r=foot_r)
    if not ok_spot:
        return False, angle, reason

    # Local relief limit matching pipeline.py:578 (prevents slapping an Outpost on a sheer mountain face)
    if kind in ('site', 'lair', 'farm', 'base', 'scene'):
        rr, cc = sess.cell(wx, wy)
        r_chk = max(3, int(round((110.0 if kind != 'base' else 180.0) / st.CELL)))
        H, W = sess.z.shape
        patch = sess.z[max(0, rr - r_chk):min(H, rr + r_chk + 1), max(0, cc - r_chk):min(W, cc + r_chk + 1)]
        max_relief = 145.0 if kind != 'base' else 185.0
        if patch.size and float(np.ptp(patch)) > max_relief:
            return False, angle, 'Ground is too steep/rugged here (smooth or flatten terrain first).'

    # Clearance from other Fortresses / Sites / Lairs (generator separation rules)
    base_clear = min(480.0, span * 0.19) if kind in ('site', 'lair') else (min(850.0, span * 0.32) if kind == 'base' else 0.0)
    for o in sess.objects:
        uid = _object_uid(o)
        if exclude_id and (uid == exclude_id or (exclude_id.startswith('grp:') and _object_group(o) == exclude_id[4:])):
            continue
        if _is_road_obj(o):
            continue
        okind = _classify_template(o['template'])
        ox, oy = float(o['x']), float(o['y'])
        dist = math.hypot(wx - ox, wy - oy)
        if okind == 'waypoint' and str(_prop_dict(o).get('waypointName') or '').startswith('Player_'):
            if base_clear and dist < base_clear:
                return False, angle, f'Too close to a player fortress (keep at least {int(round(base_clear))}u clear).'
        elif okind in ('site', 'lair') and kind in ('site', 'lair'):
            min_sep = min(220.0, span * 0.10)
            if dist < min_sep:
                return False, angle, f'Too close to another site or lair (keep {int(round(min_sep))}u apart).'
        elif okind == 'farm' and kind == 'farm':
            if dist < min(210.0, span * 0.10):
                return False, angle, 'Too close to another AI farm site.'

    # Paired CaptureFlag check for Outpost / Inn / SignalFire: ensure the flag also lands cleanly on dry walkable ground!
    final_angle = float(angle)
    if template in ('Outpost', 'Inn', 'SignalFire'):
        f_inset = min(180.0, span * 0.09)
        flag_ok = False
        tried = [final_angle] + [final_angle + (2.0 * math.pi * k) / 12.0 for k in range(1, 12)]
        for cand_ang in tried:
            fx, fy = mk_sites.flag_position(template, wx, wy, cand_ang)
            ok_f, _ = _spot_is_dry_walkable(sess, fx, fy, imp, wdist, f_inset, 35.0, foot_r=35.0)
            if ok_f:
                final_angle = cand_ang
                flag_ok = True
                break
        if not flag_ok:
            return False, angle, f'No dry walkable space around this spot for the {template} Capture Flag.'

    return True, final_angle, ''


def _resculpt_object_spot(sess: EditorSession, kind: str, template: str,
                          wx: float, wy: float, angle: float,
                          old_xy: tuple[float, float] | None = None,
                          radius: float = 110.0, exclude_uid: str | None = None):
    """Apply generator-grade organic pad leveling, old-spot healing, warped worn-earth texturing,
    and scenery clearance matching terrain.py / pipeline.py / economy.py / texturing.py."""
    from mapworkshop.mapkit import sites as mk_sites

    changed = np.zeros(sess.z.shape, dtype=bool)
    span = min(sess.ex, sess.ey)

    # 1. Heal vacated spot when an object is moved
    if old_xy is not None:
        ox, oy = old_xy
        heal_r = 260.0 if kind == 'base' else (110.0 if kind in ('site', 'lair') else 90.0)
        sess.z, ch_old = st.relax_vacated_pad(sess.z, sess.x, sess.y, ox, oy, heal_r, sess.water_level, sess.below)
        sess.labels = st.heal_worn_spot(sess.labels, sess.palette, sess.z, sess.x, sess.y, ox, oy, heal_r, sess.water_level, sess.below)
        changed |= ch_old

    # 2. Organic pad leveling at the new spot (never fills water!)
    if template == 'ShipWright' or kind == 'port':
        # pipeline.py:1049: never level waterline under a Port; clear overlapping trees/rocks only
        _cull_overlapping_scenery(sess, wx, wy, 145.0, exclude_uid=exclude_uid)
        fx, fy = mk_sites.flag_position('ShipWright', wx, wy, angle)
        _cull_overlapping_scenery(sess, fx, fy, 80.0, exclude_uid=exclude_uid)
    elif kind == 'base':
        flat_r = min(450.0, span * 0.22)     # terrain.START_FLAT
        blend_r = min(750.0, span * 0.34)    # terrain.START_BLEND
        sess.z, _, ch_new = st.flatten_pad(sess.z, sess.x, sess.y, wx, wy, flat_r, blend_r,
                                           imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
        changed |= ch_new
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed, sess.water_level, sess.below, sess.x, sess.y)
        sess.labels = st.paint_worn_spot(sess.labels, sess.palette, sess.z, sess.x, sess.y, wx, wy, min(270.0, flat_r * 0.65), sess.water_level, sess.below)
        _cull_overlapping_scenery(sess, wx, wy, min(420.0, flat_r * 0.95), exclude_uid=exclude_uid)
    elif kind in ('site', 'lair'):
        # pipeline.py:1050: exact 110 / 210 organic pad
        sess.z, pad_z, ch_new = st.flatten_pad(sess.z, sess.x, sess.y, wx, wy, 110.0, 210.0,
                                               imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
        changed |= ch_new
        if template in ('Outpost', 'Inn', 'SignalFire'):
            fx, fy = mk_sites.flag_position(template, wx, wy, angle)
            sess.z, _, ch_f = st.flatten_pad(sess.z, sess.x, sess.y, fx, fy, 50.0, 105.0, target_z=pad_z,
                                             imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
            changed |= ch_f
            _cull_overlapping_scenery(sess, fx, fy, 85.0, exclude_uid=exclude_uid)
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed, sess.water_level, sess.below, sess.x, sess.y)
        sess.labels = st.paint_worn_spot(sess.labels, sess.palette, sess.z, sess.x, sess.y, wx, wy, 85.0, sess.water_level, sess.below)
        _cull_overlapping_scenery(sess, wx, wy, 190.0 if kind == 'site' else 210.0, exclude_uid=exclude_uid)
    elif kind == 'farm':
        # economy.py:38: PAD_FLAT=165, PAD_BLEND=300 (scaled on small maps)
        fr = min(165.0, span * 0.12)
        br = min(300.0, span * 0.21)
        sess.z, _, ch_new = st.flatten_pad(sess.z, sess.x, sess.y, wx, wy, fr, br,
                                           imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
        changed |= ch_new
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed, sess.water_level, sess.below, sess.x, sess.y)
        _cull_overlapping_scenery(sess, wx, wy, min(240.0, fr * 1.45), exclude_uid=exclude_uid)
    elif kind == 'scene':
        sess.z, _, ch_new = st.flatten_pad(sess.z, sess.x, sess.y, wx, wy, radius * 0.78, radius * 1.25,
                                           imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
        changed |= ch_new
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed, sess.water_level, sess.below, sess.x, sess.y)
        _cull_overlapping_scenery(sess, wx, wy, radius * 0.95, exclude_uid=exclude_uid)
    else:
        sess.z, _, ch_new = st.flatten_pad(sess.z, sess.x, sess.y, wx, wy, 55.0, 105.0,
                                           imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
        changed |= ch_new
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed, sess.water_level, sess.below, sess.x, sess.y)
        _cull_overlapping_scenery(sess, wx, wy, 80.0, exclude_uid=exclude_uid)

    if changed.any():
        _cull_invalid_vegetation_and_reseat(sess, changed)
    return changed


# ---------------------------------------------------------------- Fix up the map: the generator's corrections
def _edited_mask(sess: EditorSession, grow: int = 3) -> np.ndarray:
    """The cells changed since the map was opened (height, texture, or the water line moving over them), grown by
    a few cells: the fix-ups that judge the land work only here, so they never second-guess what the generator (or
    the map's maker) chose on ground nobody has touched."""
    base = sess.baseline
    edited = np.abs(sess.z - base.z) > 0.5
    if list(sess.palette) == list(base.palette) and sess.labels.shape == base.labels.shape:
        edited |= sess.labels != base.labels
    else:
        edited[:] = True
    if not sess.below and (sess.water_level != base.water_level or sess.has_water != base.has_water):
        levels = [float(v) for v in (sess.water_level, base.water_level) if v is not None]
        if levels:
            edited |= (sess.z >= min(levels) - 6.0) & (sess.z <= max(levels) + 6.0)
    for _ in range(max(0, grow)):
        g = edited.copy()
        g[1:, :] |= edited[:-1, :]
        g[:-1, :] |= edited[1:, :]
        g[:, 1:] |= edited[:, :-1]
        g[:, :-1] |= edited[:, 1:]
        edited = g
    return edited


def _scenery_key(o: dict) -> tuple:
    return (o['template'], round(float(o['x']), 1), round(float(o['y']), 1))


def _do_fix_tidy(sess: EditorSession) -> tuple[bool, str]:
    """The generator's finish hygiene where the map was edited, and on scenery added since it was opened: trees,
    shrubs and loose rocks in water or on cliffs, or on a fortress's yard or a site's or lair's pad."""
    edited = _edited_mask(sess)
    known = {_scenery_key(o) for o in sess.baseline.objects}
    for o in sess.objects:
        if _classify_template(o['template']) in ('tree', 'shrub', 'rock') and _scenery_key(o) not in known:
            rr, cc = sess.cell(float(o['x']), float(o['y']))
            edited[rr, cc] = True
    before = len(sess.objects)
    if edited.any():
        _cull_invalid_vegetation_and_reseat(sess, edited)
    span = min(sess.ex, sess.ey)
    pads = [(sx, sy, min(420.0, min(450.0, span * 0.22) * 0.95)) for sx, sy in sess.starts()]
    for o in sess.objects:
        k = _classify_template(o['template'])
        if k in ('site', 'lair') and o['template'] != 'ShipWright':
            pads.append((float(o['x']), float(o['y']), 190.0 if k == 'site' else 210.0))
    kept = []
    for o in sess.objects:
        if _classify_template(o['template']) in ('tree', 'shrub', 'rock') and not _is_road_obj(o):
            ox, oy = float(o['x']), float(o['y'])
            rr, cc = sess.cell(ox, oy)
            if edited[rr, cc] and any((ox - px) ** 2 + (oy - py) ** 2 <= r * r for px, py, r in pads):
                continue
        kept.append(o)
    sess.objects = kept
    removed = before - len(sess.objects)
    if not removed:
        return False, 'Nothing to tidy where the map was edited: no trees or rocks in water, on cliffs, or on yards and pads.'
    return True, f'Tidied {removed} tree(s), shrub(s) and rock(s) from water, cliffs, yards and pads.'


_HARD_GROUND = re.compile(r'cliff|rock|stone|snow|ice|lava|ash', re.I)


def _do_fix_cliffs(sess: EditorSession) -> tuple[bool, str, np.ndarray]:
    """Cliff texture where the map was edited on every slope steep enough to be a cliff that still shows soft
    ground (grass, dirt, crops: what a sculpt leaves when it raises a wall); cliff, rock, stone and snow stay, as
    the generator mixes them on its faces."""
    roles = st._palette_roles(sess.palette)
    soft = np.array([not _HARD_GROUND.search(t or '') for t in sess.palette], dtype=bool)
    steep = st.slope_of(sess.z) >= st.CLIFF_SLOPE
    if sess.water_level is not None and not sess.below:
        steep &= sess.z > float(sess.water_level) + 1.0
    labels = np.clip(sess.labels.astype(np.int64), 0, max(0, len(sess.palette) - 1))
    changed = steep & soft[labels] & _edited_mask(sess)
    n = int(changed.sum())
    if not n:
        return False, 'Every cliff where the map was edited already has cliff or rock texture.', changed
    sess.labels = sess.labels.copy()
    sess.labels[changed] = roles['cliff']
    return True, f'Gave {n} steep cell(s) cliff texture.', changed


def _do_fix_reconnect(sess: EditorSession) -> tuple[bool, str]:
    """A way cut from each fortress that can't reach Player 1 on foot to the nearest ground that can: the Carve
    Pass tool's pass through a ridge, or its Ramp across a gorge. A fortress across water gets none (it needs a
    bridge or a port)."""
    gr = _run_guardrail(sess)
    if gr['connected']:
        return False, 'Every fortress already reaches the others on foot.'
    starts = sess.starts()
    walk = _walkable_grid(sess)
    H, W = walk.shape
    b = sess.border
    inner = walk[b:H - b, b:W - b] if b else walk
    ih, iw = inner.shape
    p1r = max(0, min(ih - 1, int(round(starts[0][1] / st.CELL))))
    p1c = max(0, min(iw - 1, int(round(starts[0][0] / st.CELL))))
    ys, xs = np.nonzero(inner)
    if not ys.size:
        return False, 'No walkable ground to connect to.'
    seed = min(zip(ys.tolist(), xs.tolist()), key=lambda rc: (rc[0] - p1r) ** 2 + (rc[1] - p1c) ** 2)
    reached = fastflood.flood(inner, [seed])
    rys, rxs = np.nonzero(reached)
    done, skipped, all_changed = [], [], np.zeros(sess.z.shape, dtype=bool)
    for idx in gr['isolated_bases']:
        if idx == 1 or idx > len(starts):
            continue
        sx, sy = starts[idx - 1]
        d2 = (rxs * st.CELL - sx) ** 2 + (rys * st.CELL - sy) ** 2
        k = int(np.argmin(d2))
        tx, ty = float(rxs[k] * st.CELL), float(rys[k] * st.CELL)
        dist = math.hypot(tx - sx, ty - sy)
        steps = max(2, int(dist / 20.0))
        wet = False
        if sess.water_level is not None and not sess.below:
            for i in range(steps + 1):
                rr, cc = sess.cell(sx + (tx - sx) * i / steps, sy + (ty - sy) * i / steps)
                if sess.z[rr, cc] < float(sess.water_level) - 2.0:
                    wet = True
                    break
        if wet:
            skipped.append(f'P{idx} (across water: add a bridge or a port)')
            continue
        ux, uy = (tx - sx) / max(1.0, dist), (ty - sy) / max(1.0, dist)
        a = (sx + ux * min(260.0, dist * 0.4), sy + uy * min(260.0, dist * 0.4))
        bpt = (tx + ux * 120.0, ty + uy * 120.0)
        # a pass where a ridge is in the way (it only lowers); where that leaves a gorge or a trench, a graded
        # ramp across it (it fills as well)
        z_before = sess.z.copy()
        sess.z, ch = st.apply_carve_pass(sess.z, sess.x, sess.y, sess.imp_ov, a, bpt, width=220.0,
                                         starts=starts, protect_bases=True)
        if idx in _run_guardrail(sess)['isolated_bases']:
            sess.z = z_before
            sess.z, ch = st.apply_ramp(sess.z, sess.x, sess.y, sess.imp_ov, a, bpt, width=200.0,
                                       starts=starts, protect_bases=True)
        all_changed |= ch
        done.append(f'P{idx}')
    if all_changed.any():
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, all_changed, sess.water_level,
                                                sess.below, sess.x, sess.y)
        _cull_invalid_vegetation_and_reseat(sess, all_changed)
    if not done:
        return False, 'Could not carve a pass: ' + '; '.join(skipped)
    after = _run_guardrail(sess)
    tail = ' All fortresses now connect.' if after['connected'] else \
        f" Still cut off: {', '.join(f'P{i}' for i in after['isolated_bases'])} (try Carve Pass by hand, a bridge or a port)."
    return True, f"Carved a pass for {', '.join(done)}." + (f" Skipped {'; '.join(skipped)}." if skipped else '') + tail


def _do_auto_fix_objectives(sess: EditorSession) -> tuple[bool, str]:
    """Repair stranded, flooded, or cliff-stuck objectives/lairs by re-leveling or nudging onto nearest valid ground."""
    from mapworkshop.mapkit import sites as mk_sites

    walk = _walkable_grid(sess)
    H, W = walk.shape
    b = sess.border
    inner_walk = walk[b:H - b, b:W - b] if b else walk
    starts = sess.starts()
    reached = None
    if starts:
        sr = max(0, min(inner_walk.shape[0] - 1, int(round(starts[0][1] / st.CELL))))
        sc = max(0, min(inner_walk.shape[1] - 1, int(round(starts[0][0] / st.CELL))))
        if inner_walk[sr, sc]:
            reached = fastflood.flood(inner_walk, [(sr, sc)])

    fixed = 0
    for o in list(sess.objects):
        tpl = o['template']
        if tpl not in ('Outpost', 'Inn', 'SignalFire') and tpl not in LAIR_TEMPLATES:
            continue
        kind = 'site' if tpl in SITE_TEMPLATES else 'lair'
        uid = _object_uid(o)
        ox, oy = float(o['x']), float(o['y'])
        ang = float(o.get('angle', 0.0))
        ok_here, adj_ang, _ = _validate_placement(sess, kind, tpl, ox, oy, ang, exclude_id=uid)
        ir = max(0, min(inner_walk.shape[0] - 1, int(round(oy / st.CELL))))
        ic = max(0, min(inner_walk.shape[1] - 1, int(round(ox / st.CELL))))
        reach_ok = reached is None or bool(reached[ir, ic])
        if ok_here and reach_ok:
            continue

        # Spiral search for nearest valid reachable dry ground
        found = None
        for rad in range(40, 960, 45):
            for k in range(16):
                th = (2.0 * math.pi * k) / 16.0
                cx, cy = ox + rad * math.cos(th), oy + rad * math.sin(th)
                ok_c, cand_ang, _ = _validate_placement(sess, kind, tpl, cx, cy, ang, exclude_id=uid)
                if not ok_c:
                    continue
                cr = max(0, min(inner_walk.shape[0] - 1, int(round(cy / st.CELL))))
                cc = max(0, min(inner_walk.shape[1] - 1, int(round(cx / st.CELL))))
                if reached is not None and not reached[cr, cc]:
                    continue
                found = (cx, cy, cand_ang)
                break
            if found is not None:
                break
        if found is None:
            continue
        nx, ny, nang = found
        o['x'], o['y'], o['angle'] = nx, ny, nang
        if kind == 'site':
            fi = _paired_flag_index(sess, o)
            if fi is not None:
                fx, fy = mk_sites.flag_position(tpl, nx, ny, nang)
                sess.objects[fi]['x'], sess.objects[fi]['y'], sess.objects[fi]['angle'] = fx, fy, nang
        _resculpt_object_spot(sess, kind, tpl, nx, ny, nang, old_xy=(ox, oy), exclude_uid=uid)
        fixed += 1

    if fixed == 0:
        return False, 'All objectives are already on valid playable ground.'
    return True, f'Repaired and re-graded terrain under {fixed} stranded objective(s).'


def _find_obj_by_id(sess: EditorSession, oid: str) -> tuple[int, dict] | tuple[None, None]:
    for i, o in enumerate(sess.objects):
        if _object_uid(o) == oid:
            return i, o
    return None, None


def _do_add_site_or_lair(sess: EditorSession, template: str, wx: float, wy: float, angle: float):
    """Add a capturable site (+ paired CaptureFlag), creep lair, farm, base, or asset following generator rules."""
    from mapworkshop.mapkit import sites as mk_sites

    if template == 'Player_Start':
        existing_nums = []
        for o in sess.objects:
            m = re.fullmatch(r'Player_(\d+)_Start', str(_prop_dict(o).get('waypointName') or ''))
            if m:
                existing_nums.append(int(m.group(1)))
        if len(existing_nums) >= 8:
            return False, 'BFME2 supports at most 8 player fortresses.'
        ok_p, adj_ang, reason = _validate_placement(sess, 'base', template, wx, wy, angle)
        if not ok_p:
            return False, reason
        nxt = next(i for i in range(1, 9) if i not in existing_nums)
        wp_name = f'Player_{nxt}_Start'
        _resculpt_object_spot(sess, 'base', template, wx, wy, adj_ang)
        obj = _new_obj(
            '*Waypoints/Waypoint', wx, wy, 0.0, adj_ang,
            layer='Starts', owner='/team', uid=wp_name,
            extra=[('waypointID', 1, nxt), ('waypointName', 3, wp_name), ('waypointTypeOption', 3, '')],
        )
        sess.objects.append(obj)
        farms_ok, _ = _do_refit_farms(sess, wp_name)     # its own AI farm sites, as a forged base has
        return True, (f'Added Player {nxt} Fortress: graded its yard' +
                      (' and laid out its AI farm sites.' if farms_ok else '; no room for AI farm sites here yet.'))

    if template == 'ShipWright':
        sx, sy, sang, snap_ok = _find_shoreline_snap(sess, wx, wy)
        if not snap_ok:
            return False, 'No valid shoreline found near click — add water or click closer to a shore.'
        ok_p, sang, reason = _validate_placement(sess, 'port', 'ShipWright', sx, sy, sang)
        if not ok_p:
            return False, reason
        _resculpt_object_spot(sess, 'port', 'ShipWright', sx, sy, sang)
        obj = _new_obj('ShipWright', sx, sy, 0.0, sang, layer='Objectives', owner='PlyrNeutral/teamPlyrNeutral')
        fx, fy = mk_sites.flag_position('ShipWright', sx, sy, sang)
        flg = _new_obj('CaptureFlag', fx, fy, 0.0, sang, layer='Objectives', owner='PlyrNeutral/teamPlyrNeutral')
        sess.objects.extend([obj, flg])
        return True, 'Snapped Port (ShipWright) to shoreline facing open water.'

    if template in SITE_TEMPLATES:
        ok_p, adj_ang, reason = _validate_placement(sess, 'site', template, wx, wy, angle)
        if not ok_p:
            return False, reason
        _resculpt_object_spot(sess, 'site', template, wx, wy, adj_ang)
        obj = _new_obj(template, wx, wy, 0.0, adj_ang, layer='Objectives', owner='PlyrNeutral/teamPlyrNeutral')
        fx, fy = mk_sites.flag_position(template, wx, wy, adj_ang)
        flg = _new_obj('CaptureFlag', fx, fy, 0.0, adj_ang, layer='Objectives', owner='PlyrNeutral/teamPlyrNeutral')
        sess.objects.extend([obj, flg])
        return True, f'Placed {template} + Capture Flag and leveled organic pad.'

    if template in GARRISON_TEMPLATES:
        ok_p, adj_ang, reason = _validate_placement(sess, 'site', template, wx, wy, angle)
        if not ok_p:
            return False, reason
        _resculpt_object_spot(sess, 'site', template, wx, wy, adj_ang)
        obj = _new_obj(template, wx, wy, 0.0, adj_ang, layer='Objectives', owner='PlyrNeutral/teamPlyrNeutral')
        sess.objects.append(obj)
        lbl = SINGLE_ASSET_BY_TEMPLATE.get(template, {}).get('label', template)
        return True, f'Placed {lbl} (garrisonable tower) and leveled organic pad.'

    if template in LAIR_TEMPLATES:
        ok_p, adj_ang, reason = _validate_placement(sess, 'lair', template, wx, wy, angle)
        if not ok_p:
            return False, reason
        _resculpt_object_spot(sess, 'lair', template, wx, wy, adj_ang)
        obj = _new_obj(template, wx, wy, 0.0, adj_ang, layer='Objectives', owner='PlyrCreeps/teamPlyrCreeps')
        sess.objects.append(obj)
        return True, f'Placed {template} and leveled organic pad.'

    if template == 'FarmTemplate':
        ok_p, adj_ang, reason = _validate_placement(sess, 'farm', template, wx, wy, angle)
        if not ok_p:
            return False, reason
        _resculpt_object_spot(sess, 'farm', template, wx, wy, adj_ang)
        obj = _new_obj('FarmTemplate', wx, wy, 0.0, adj_ang, layer='AI', owner='PlyrNeutral/teamPlyrNeutral')
        sess.objects.append(obj)
        return True, 'Placed AI Farm Site and leveled farm pad.'

    # Single asset / landmark
    ok_p, adj_ang, reason = _validate_placement(sess, 'asset', template, wx, wy, angle)
    if not ok_p:
        return False, reason
    _resculpt_object_spot(sess, 'asset', template, wx, wy, adj_ang)
    obj = _new_obj(template, wx, wy, 0.0, adj_ang, layer='EditorAsset', owner='PlyrCivilian/teamPlyrCivilian')
    sess.objects.append(obj)
    return True, f'Placed {template}.'


def _do_refit_farms(sess: EditorSession, base_id: str | None, count: int = 6) -> tuple[bool, str]:
    """Regenerate clean, buildable, evenly spaced AI FarmTemplate markers around 1 or all bases."""
    count = max(1, min(10, int(count)))
    targets = []
    for o in sess.objects:
        wp = str(_prop_dict(o).get('waypointName') or '')
        if re.fullmatch(r'Player_\d+_Start', wp):
            if base_id is None or _object_uid(o) == base_id or wp == base_id:
                targets.append((wp, float(o['x']), float(o['y'])))
    if not targets:
        return False, 'No fortress found to refit AI farms around.'

    # Remove old FarmTemplate objects belonging to target bases
    all_starts = sess.starts()
    target_xy = {(round(x, 1), round(y, 1)) for _, x, y in targets}
    kept = []
    for o in sess.objects:
        if o['template'] == 'FarmTemplate' and all_starts:
            ox, oy = float(o['x']), float(o['y'])
            nearest = min(all_starts, key=lambda s: math.hypot(ox - s[0], oy - s[1]))
            if (round(nearest[0], 1), round(nearest[1], 1)) in target_xy:
                continue
        kept.append(o)
    sess.objects = kept

    walk = _walkable_grid(sess)
    sl = st.slope_of(sess.z)
    buildable = walk & (sl <= 0.55)
    span_m = min(sess.ex, sess.ey)
    obj_clear = min(175.0, span_m * 0.12)
    base_sep = min(300.0, span_m * 0.22)
    farm_sep = min(240.0, span_m * 0.18)
    avoid_objs = [
        (float(o['x']), float(o['y']), obj_clear)
        for o in sess.objects
        if _classify_template(o['template']) in ('site', 'lair', 'bridge')
    ]
    placed_total = 0

    for wp, sx, sy in targets:
        placed_pts = []
        # Search concentric rings around fortress (matches economy.py rings)
        for ring_r in (340.0, 480.0, 640.0, 820.0):
            if len(placed_pts) >= count:
                break
            steps = 24
            for k in range(steps):
                if len(placed_pts) >= count:
                    break
                ang = (2.0 * math.pi * k) / steps + 0.17 * ring_r
                fx = sx + ring_r * math.cos(ang)
                fy = sy + ring_r * math.sin(ang)
                if not (140.0 <= fx <= sess.ex - 140.0 and 140.0 <= fy <= sess.ey - 140.0):
                    continue
                if any(math.hypot(fx - ox, fy - oy) < farm_sep for ox, oy in placed_pts):
                    continue
                if any(math.hypot(fx - bsx, fy - bsy) < base_sep for bsx, bsy in all_starts if (bsx, bsy) != (sx, sy)):
                    continue
                if any(math.hypot(fx - ax, fy - ay) < ar for ax, ay, ar in avoid_objs):
                    continue
                rr, cc = sess.cell(fx, fy)
                if not buildable[rr, cc]:
                    continue
                if sess.water_level is not None and not sess.below and sess.z[rr, cc] < float(sess.water_level) + 4.0:
                    continue
                sess.z, _, ch_f = st.flatten_pad(sess.z, sess.x, sess.y, fx, fy, 110.0, 210.0,
                                                 imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
                sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, ch_f, sess.water_level, sess.below, sess.x, sess.y)
                _cull_overlapping_scenery(sess, fx, fy, 150.0)
                sess.objects.append(_new_obj('FarmTemplate', fx, fy, 0.0, ang, layer='AI', owner='PlyrNeutral/teamPlyrNeutral'))
                placed_pts.append((fx, fy))
                placed_total += 1

    return True, f'Refit {placed_total} AI farm sites across {len(targets)} fortress(es).'


def _do_paint_grove(sess: EditorSession, mode: str, strokes: list[tuple[float, float]],
                    radius: float, density: float, region_id: str) -> tuple[bool, str]:
    """WorldBuilder Grove Tool upgraded: paint trees, shrubs, or rocks respecting BFME2 draw caps."""
    from companion.biomes.ecology import ECOLOGIES

    eco = ECOLOGIES.get(region_id) or ECOLOGIES['rohan']
    r = max(40.0, min(750.0, float(radius)))
    dens = max(0.15, min(2.0, float(density)))
    rng = random.Random(int(sess.rev * 97 + strokes[0][0] * 13 + strokes[0][1] * 7))

    if mode == 'trees':
        canopy_flat = [t for stand in eco.canopy for t in stand] or ['TreeShire01', 'TreeShire02']
        edge_pool = eco.margin_trees or canopy_flat
        gap = max(36.0, 62.0 / dens)
        cap_left = max(0, TREE_CAP - _compute_budgets(sess)['trees'])
        if cap_left <= 0:
            return False, f'Tree limit reached ({TREE_CAP}/{TREE_CAP}) — erase some trees first so BFME2 draws them.'
    elif mode == 'shrubs':
        pool = (eco.edge_shrubs + eco.under_shrubs + eco.ground_cover + eco.meadow) or ['OptBushLG06', 'Fern01', 'OptGrass09']
        gap = max(24.0, 44.0 / dens)
        cap_left = max(0, SHRUB_CAP - _compute_budgets(sess)['shrubs'])
        if cap_left <= 0:
            return False, f'Shrub limit reached ({SHRUB_CAP}/{SHRUB_CAP}) — erase some shrubs first.'
    else:
        pool = (eco.rocks_large + eco.rocks_small) or ['DarkRockGrey05', 'DarkRockGrey07', 'RockGrey16']
        gap = max(42.0, 74.0 / dens)
        cap_left = 120

    # Keep clear of fortresses, sites, lairs, and existing nearby same-kind scenery
    avoid = [(float(o['x']), float(o['y']), 320.0 if _classify_template(o['template']) == 'waypoint' else 130.0)
             for o in sess.objects if _classify_template(o['template']) in ('waypoint', 'site', 'lair', 'bridge')]
    existing = [(float(o['x']), float(o['y'])) for o in sess.objects
                if _classify_template(o['template']) == ('tree' if mode == 'trees' else ('shrub' if mode == 'shrubs' else 'rock'))]
    sl = st.slope_of(sess.z)
    imp_now = _effective_impassable(sess) if sess.below else None
    wl = sess.water_level
    added = 0
    per_stroke = max(4, min(60, int((math.pi * r * r) / (gap * gap) * 0.72)))

    for sx, sy in strokes:
        for _ in range(per_stroke * 2):
            if added >= cap_left:
                break
            ang = rng.uniform(0, 2.0 * math.pi)
            dist = r * math.sqrt(rng.random())
            px, py = sx + dist * math.cos(ang), sy + dist * math.sin(ang)
            if not (40.0 <= px <= sess.ex - 40.0 and 40.0 <= py <= sess.ey - 40.0):
                continue
            rr, cc = sess.cell(px, py)
            if imp_now is not None and imp_now[rr, cc]:
                continue
            if sl[rr, cc] > (0.72 if mode != 'rocks' else 0.92):
                continue
            if wl is not None and not sess.below and sess.z[rr, cc] < float(wl) + 2.0:
                continue
            if any(math.hypot(px - ax, py - ay) < ar for ax, ay, ar in avoid):
                continue
            if any(math.hypot(px - ex_, py - ey_) < gap * 0.85 for ex_, ey_ in existing):
                continue

            if mode == 'trees':
                is_core = dist < r * 0.62
                tpl = rng.choice(canopy_flat if is_core else edge_pool)
                sc = rng.uniform(1.05, 1.45) if is_core else rng.uniform(0.78, 1.08)
                layer = 'Trees'
            elif mode == 'shrubs':
                tpl = rng.choice(pool)
                sc = rng.uniform(0.8, 1.2)
                layer = 'Shrubs'
            else:
                tpl = rng.choice(pool)
                sc = rng.uniform(0.8, 1.25)
                layer = 'Rocks'

            sess.objects.append(_new_obj(tpl, px, py, 0.0, rng.uniform(0, 2.0 * math.pi), layer=layer, scale=sc))
            existing.append((px, py))
            added += 1

    if added == 0:
        return False, f'No open dry space found in brush for {mode}.'
    return True, f'Painted {added} {mode} ({region_id.title()} palette).'


def _do_erase_scenery(sess: EditorSession, strokes: list[tuple[float, float]],
                      radius: float, categories: set[str]) -> tuple[bool, bool, str]:
    """Selective Eraser Brush: remove checked categories cleanly (including paired road nodes & bridge decks)."""
    r = max(30.0, min(850.0, float(radius)))
    r2 = r * r
    removed = 0
    kept = []
    removed_groups = set()
    cleared_bridge = False

    # Collect complete road pair indices when either START or END falls in the brush
    drop_road_idx = set()
    if 'roads' in categories:
        n_objs = len(sess.objects)
        for i, o in enumerate(sess.objects):
            if not _is_road_obj(o):
                continue
            ox, oy = float(o['x']), float(o['y'])
            if any((ox - sx) ** 2 + (oy - sy) ** 2 <= r2 for sx, sy in strokes):
                drop_road_idx.add(i)
                flags = int(o.get('flags', 0))
                if (flags & 2) and i + 1 < n_objs and (int(sess.objects[i + 1].get('flags', 0)) & 4):
                    drop_road_idx.add(i + 1)
                elif (flags & 4) and i - 1 >= 0 and (int(sess.objects[i - 1].get('flags', 0)) & 2):
                    drop_road_idx.add(i - 1)

    for idx, o in enumerate(sess.objects):
        if idx in drop_road_idx:
            removed += 1
            continue
        if _is_road_obj(o):
            kept.append(o)
            continue
        ox, oy = float(o['x']), float(o['y'])
        in_brush = any((ox - sx) ** 2 + (oy - sy) ** 2 <= r2 for sx, sy in strokes)
        if not in_brush:
            kept.append(o)
            continue
        k = _classify_template(o['template'])
        cat_map = {
            'tree': 'trees', 'shrub': 'shrubs', 'rock': 'rocks',
            'prop': 'props', 'farm': 'farms', 'bridge': 'bridges',
        }
        if cat_map.get(k) in categories:
            if k == 'bridge' and o['template'] in BRIDGE_TEMPLATES:
                sc = float(_prop_dict(o).get('objectPrototypeScale', 1.0) or 1.0)
                deck = st.bridge_deck_mask_xy(
                    sess.x, sess.y, ox, oy, float(o.get('angle', 0.0)),
                    o['template'], sc, extra_len=35.0, width_mult=1.25,
                )
                sess.imp_ov[deck] = 0
                cleared_bridge = True
            grp = _object_group(o)
            if grp:
                removed_groups.add(grp)
            removed += 1
            continue
        kept.append(o)

    if removed == 0:
        return False, False, 'Nothing matching the selected erase filters inside brush.'
    sess.objects = kept
    for gid in removed_groups:
        if not any(_object_group(o) == gid for o in sess.objects):
            sess.scene_groups.pop(gid, None)
    return True, cleared_bridge, f'Erased {removed} object(s).'


def _do_stamp_scene(sess: EditorSession, wx: float, wy: float, angle: float,
                    kind: str, culture: str, variant_index: int | None = None) -> tuple[bool, str]:
    """Stamp one of the 2,957 validated multi-piece scenes from scenes._library()."""
    lib = _get_scene_library()
    entries = lib.get((kind, culture))
    if not entries:
        # Fallback to any culture for that kind, or any kind for that culture
        entries = [e for (k, c), lst in lib.items() if k == kind for e in lst] or [
            e for (k, c), lst in lib.items() if c == culture for e in lst
        ]
    if not entries:
        return False, f'No scenes available for {culture} / {kind}.'

    rng = random.Random(int(sess.rev * 53 + wx * 3 + wy * 7))
    idx = (int(variant_index) % len(entries)) if variant_index is not None else rng.randrange(len(entries))
    _weight, radius, items = entries[idx]
    rad = max(70.0, float(radius))
    ok_sc, adj_ang, reason = _validate_placement(sess, 'dock' if kind == 'dock' else 'scene', kind, wx, wy, angle, radius=rad)
    if not ok_sc:
        return False, reason

    # Level the footprint organically and clear trees/rocks underneath
    _resculpt_object_spot(sess, 'scene', kind, wx, wy, adj_ang, radius=rad)
    angle = adj_ang

    gid = _next_uid('Sc')
    ca, sa = math.cos(angle), math.sin(angle)
    placed = 0
    for it in items:
        tpl, dx, dy, iang = it[0], float(it[1]), float(it[2]), float(it[3])
        sc = float(it[4]) if len(it) > 4 and it[4] else 1.0
        px = wx + dx * ca - dy * sa
        py = wy + dx * sa + dy * ca
        if not (20.0 <= px <= sess.ex - 20.0 and 20.0 <= py <= sess.ey - 20.0):
            continue
        sess.objects.append(_new_obj(
            tpl, px, py, 0.0, iang + angle,
            layer=f'SceneGrp:{gid}', owner='PlyrCivilian/teamPlyrCivilian', scale=sc,
        ))
        placed += 1

    label = f'{culture.title()} {kind.title()}'
    sess.scene_groups[gid] = {
        'id': gid, 'kind': kind, 'culture': culture, 'label': label,
        'cx': float(wx), 'cy': float(wy), 'angle': float(angle), 'radius': rad,
    }
    return True, f'Stamped {label} scene ({placed} pieces).'


def _do_draw_road(sess: EditorSession, points: list[tuple[float, float]], style: str = 'paved',
                  auto_smooth: bool = True) -> tuple[bool, str]:
    """Chain authentic BFME2 road segment pairs along a smoothly curved polyline."""
    from companion.generation.terrain import chaikin
    from mapworkshop.mapkit import roads as mk_roads

    if len(points) < 2:
        return False, 'Drag a line to draw a road.'
    tpl = ROAD_TEMPLATES.get(style, ROAD_TEMPLATES['paved'])
    step = 105.0 if style != 'trail' else 62.0

    # Smooth sharp polyline corners when auto_smooth is enabled (explicit smoothing=0 keeps sharp user vertices)
    smooth_pts = chaikin(points, 2) if (auto_smooth and len(points) >= 3) else list(points)

    # Resample smoothly
    dense = [smooth_pts[0]]
    for a, b in zip(smooth_pts, smooth_pts[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 8.0:
            continue
        n = max(1, int(round(L / step)))
        for k in range(1, n + 1):
            t = k / n
            dense.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))

    sl = st.slope_of(sess.z)
    wl = sess.water_level
    segs = 0
    placed_pts = []
    tag = _next_uid('EdRoad')
    for idx, (a, b) in enumerate(zip(dense, dense[1:]), start=1):
        ra, ca = sess.cell(*a)
        rb, cb = sess.cell(*b)
        if max(sl[ra, ca], sl[rb, cb]) > 0.98:
            continue
        if wl is not None and not sess.below and (sess.z[ra, ca] < float(wl) - 4.0 or sess.z[rb, cb] < float(wl) - 4.0):
            continue
        sess.objects.append(_new_obj(
            tpl, a[0], a[1], float(sess.z[ra, ca]), 0.0,
            layer='Roads', owner='/team', flags=mk_roads.START, uid=f'{tag}_{idx}_s',
        ))
        sess.objects.append(_new_obj(
            tpl, b[0], b[1], float(sess.z[rb, cb]), 0.0,
            layer='Roads', owner='/team', flags=mk_roads.END, uid=f'{tag}_{idx}_e',
        ))
        placed_pts.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5))
        segs += 1
    if segs == 0:
        return False, 'Road skipped (over cliffs or deep water).'
    # Clear trees/rocks standing in the road corridor
    if placed_pts:
        r2 = 55.0 * 55.0
        kept = []
        for o in sess.objects:
            if not _is_road_obj(o) and _classify_template(o['template']) in ('tree', 'rock'):
                ox, oy = float(o['x']), float(o['y'])
                if any((ox - px) ** 2 + (oy - py) ** 2 <= r2 for px, py in placed_pts):
                    continue
            kept.append(o)
        sess.objects = kept
    return True, f'Laid {segs} {style} road segment(s).'


def _do_set_atmosphere(project: dict, sess: EditorSession, mood_choice: str) -> tuple[bool, str]:
    """Switch live atmosphere, sky dome, lighting, and map.ini Weather block."""
    from companion.generation import atmosphere as atmo_mod
    from mapworkshop.mapkit import weather as mk_weather

    result = project['result']
    m = result.map
    mood = 'sun:ember' if mood_choice == 'shadow' else mood_choice
    if mood_choice == 'shadow':
        mood = atmo_mod.choose({'mordor': 1.0}, 'shadow', seed=int(sess.rev + 42))

    # Strip old skydome objects first
    sess.objects = [o for o in sess.objects if _classify_template(o['template']) != 'sky']
    m.set_objects(sess.objects)

    t_stub = SimpleNamespace(extent=(sess.ex, sess.ey), border=sess.border, z=sess.z, cell=sess.cell)
    try:
        weather_block = atmo_mod.apply(m, t_stub, mood)
    except Exception:
        # Fallback if game archive isn't mounted (e.g. sandboxed unit test)
        weather_block = ''
        try:
            mk_weather.apply_weather(m, 'clear' if mood.startswith('sun:') else mood)
        except Exception:
            pass

    # Sync newly added skydome (if any) back into sess.objects
    sess.objects = copy.deepcopy(m.objects())
    # Replace Weather block inside map.ini cleanly
    ini = sess.ini or ''
    ini = re.sub(mk_weather.WEATHER_BLOCK, '', ini).rstrip('\n')
    if weather_block:
        ini = (ini + '\n\n' + weather_block.strip() + '\n').lstrip('\n')
    sess.ini = ini
    sess.atmosphere = mood_choice
    sess.lighting_bytes = _chunk_bytes(m, 'GlobalLighting')
    return True, f'Switched atmosphere to {mood_choice}.'


def _scenery_spatial_rank(o: dict) -> float:
    """Deterministic uniform [0, 1) rank per scenery object so global thinning reduces density
    evenly across the entire map (never biased to one side) and stays stable on slider drag."""
    key = f"{o.get('template', '')}|{round(float(o.get('x', 0.0)) / 5.0)}|{round(float(o.get('y', 0.0)) / 5.0)}|{_object_uid(o)}"
    h = int(hashlib.md5(key.encode('utf-8')).hexdigest()[:8], 16)
    return h / 0x100000000


def _do_set_scenery_frequency(sess: EditorSession, category: str, scale: float,
                              region_id: str, seed: int = 101) -> tuple[bool, str]:
    """Globally reduce or increase trees, shrubs, or rocks evenly across the whole map.
    Reducing stashes removed original objects so sliding back right restores them cleanly;
    increasing beyond originals scatters biome-authentic regional objects across valid ground."""
    from companion.biomes.ecology import ECOLOGIES

    cat = str(category or '').lower()
    if cat not in ('trees', 'shrubs', 'rocks'):
        raise ValueError(f'Unknown scenery category: {category}')
    cls_key = {'trees': 'tree', 'shrubs': 'shrub', 'rocks': 'rock'}[cat]
    cap = {'trees': TREE_CAP, 'shrubs': SHRUB_CAP, 'rocks': ROCK_CAP}[cat]
    fallback_ref = {'trees': 240, 'shrubs': 360, 'rocks': 120}[cat]
    sc = max(0.0, min(2.5, float(scale)))

    base = int(sess.scenery_base.get(cat, 0))
    ref = base if base > 0 else fallback_ref
    target = max(0, int(round(ref * sc)))

    cur_objs = [o for o in sess.objects if (not _is_road_obj(o)) and _classify_template(o['template']) == cls_key]
    other_objs = [o for o in sess.objects if _is_road_obj(o) or _classify_template(o['template']) != cls_key]
    cur_n = len(cur_objs)
    if cat == 'rocks':
        target = min(cap, target)
    elif target > cur_n:
        # growing: no further than the game's buffer has room (ferns and the like outside it are counted in, so
        # this errs on the safe side); thinning is never held back
        room = cap - int(_compute_budgets(sess)[cat])
        target = min(target, cur_n + max(0, room))

    if target == cur_n:
        return False, f'{cat.title()} already at {cur_n}.'

    stash = sess.scenery_stash.setdefault(cat, [])
    if target < cur_n:
        # Uniform global spatial thinning: sort by deterministic hash rank, keep lowest `target`
        ranked = sorted(cur_objs, key=_scenery_spatial_rank)
        keep = ranked[:target]
        removed = ranked[target:]
        # Stash removed objects (deduped by UID) so sliding back up restores exact original placement
        seen_s = {_object_uid(o) for o in stash}
        for ro in removed:
            uid = _object_uid(ro)
            if uid not in seen_s:
                stash.append(copy.deepcopy(ro))
                seen_s.add(uid)
        sess.objects = other_objs + keep
        pct = int(round(sc * 100))
        return True, f'Global {cat} set to {pct}% ({cur_n} → {len(keep)}).'

    # target > cur_n: first restore stashed originals that still sit on valid dry/walkable ground
    keep = list(cur_objs)
    sl = st.slope_of(sess.z)
    imp_now = _effective_impassable(sess)
    wl = sess.water_level
    avoid = [
        (float(o['x']), float(o['y']),
         340.0 if _classify_template(o['template']) == 'waypoint' else 135.0)
        for o in other_objs
        if _classify_template(o['template']) in ('waypoint', 'site', 'lair', 'bridge', 'farm')
    ]
    bridge_decks = np.zeros(sess.z.shape, dtype=bool)
    for o in other_objs:
        if o['template'] in BRIDGE_TEMPLATES:
            p_b = _prop_dict(o)
            sc_b = float(p_b.get('objectPrototypeScale', 1.0) or 1.0)
            bridge_decks |= st.bridge_deck_mask_xy(
                sess.x, sess.y, float(o['x']), float(o['y']),
                float(o.get('angle', 0.0)), o['template'], sc_b, extra_len=70.0, width_mult=1.35,
            )

    def _valid_spot(px: float, py: float) -> bool:
        if not (55.0 <= px <= sess.ex - 55.0 and 55.0 <= py <= sess.ey - 55.0):
            return False
        rr, cc = sess.cell(px, py)
        if bridge_decks[rr, cc]:
            return False
        if sess.below and imp_now[rr, cc]:
            return False
        if sl[rr, cc] > (0.72 if cat != 'rocks' else 0.94):
            return False
        if (not sess.below) and imp_now[rr, cc] and cat != 'rocks':
            return False
        if wl is not None and not sess.below and sess.z[rr, cc] < float(wl) + (2.5 if cat != 'rocks' else 0.5):
            return False
        for ax, ay, ar in avoid:
            if (px - ax) ** 2 + (py - ay) ** 2 < ar * ar:
                return False
        return True

    if stash:
        # Restore lowest-rank stashed items first so slider transitions are seamless
        stash.sort(key=_scenery_spatial_rank)
        rem_stash = []
        for so in stash:
            if len(keep) < target and _valid_spot(float(so['x']), float(so['y'])):
                keep.append(so)
            else:
                rem_stash.append(so)
        sess.scenery_stash[cat] = rem_stash

    # Scatter additional biome-authentic regional objects evenly across the map if still below target
    need = target - len(keep)
    if need > 0:
        eco = ECOLOGIES.get(region_id) or ECOLOGIES['rohan']
        if cat == 'trees':
            pool = ([t for stand in eco.canopy for t in stand] + list(eco.margin_trees or ())) or ['TreeShire01', 'TreeShire02']
            gap = 46.0
            layer = 'Trees'
            sc_rng = (0.85, 1.38)
        elif cat == 'shrubs':
            pool = (eco.edge_shrubs + eco.under_shrubs + eco.ground_cover + eco.meadow) or ['OptBushLG06', 'Fern01', 'OptGrass09']
            gap = 28.0
            layer = 'Shrubs'
            sc_rng = (0.80, 1.22)
        else:
            pool = (eco.rocks_large + eco.rocks_small) or ['DarkRockGrey05', 'DarkRockGrey07', 'RockGrey16']
            gap = 52.0
            layer = 'Rocks'
            sc_rng = (0.78, 1.28)

        # Fast spatial hash grid for O(1) neighbor spacing checks
        cell_sz = gap
        occ: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for o in keep:
            ox, oy = float(o['x']), float(o['y'])
            occ.setdefault((int(ox // cell_sz), int(oy // cell_sz)), []).append((ox, oy))

        def _clear_neighbors(px: float, py: float) -> bool:
            gx, gy = int(px // cell_sz), int(py // cell_sz)
            g2 = (gap * 0.85) ** 2
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for ex_, ey_ in occ.get((gx + dx, gy + dy), ()):
                        if (px - ex_) ** 2 + (py - ey_) ** 2 < g2:
                            return False
            return True

        rng = random.Random(int(seed) + sum(ord(c) for c in cat) * 37)
        tries = min(need * 18, 12000)
        for _ in range(tries):
            if len(keep) >= target:
                break
            px = rng.uniform(60.0, sess.ex - 60.0)
            py = rng.uniform(60.0, sess.ey - 60.0)
            if not _valid_spot(px, py):
                continue
            if not _clear_neighbors(px, py):
                continue
            tpl = rng.choice(pool)
            obj_sc = rng.uniform(*sc_rng)
            keep.append(_new_obj(tpl, px, py, 0.0, rng.uniform(0.0, 2.0 * math.pi), layer=layer, scale=obj_sc))
            occ.setdefault((int(px // cell_sz), int(py // cell_sz)), []).append((px, py))

    sess.objects = other_objs + keep
    pct = int(round(sc * 100))
    return True, f'Global {cat} set to {pct}% ({cur_n} → {len(keep)}).'


def _global_biome_role_tables():
    """Build reverse template -> semantic role lookup across all regional kits in features.KITS & ecology.ECOLOGIES."""
    from companion.biomes.ecology import ECOLOGIES
    from companion.generation import features as feat_mod

    role_of: dict[str, str] = {}

    def _add(names, role: str):
        for n in (names or ()):
            if n:
                role_of.setdefault(str(n).lower(), role)

    for kit in feat_mod.KITS.values():
        s = kit.get('settlement') or {}
        _add(s.get('houses'), 'house')
        _add(s.get('fences'), 'fence')
        _add(s.get('animals'), 'critter')
        _add([x for x in (s.get('clutter') or ()) if x not in feat_mod._COMMON_CLUTTER], 'clutter')
        c = camps.pieces(kit.get('camp'))
        _add(c.get('tents'), 'tent')
        _add(c.get('fences'), 'fence')
        r = kit.get('ruin') or {}
        _add(r.get('main'), 'ruin_main')
        _add(r.get('rubble'), 'ruin_rubble')
        _add(kit.get('monument'), 'monument')
        _add(kit.get('battle'), 'battle')

    for eco in ECOLOGIES.values():
        _add(eco.deadwood, 'deadwood')
        _add(eco.critters, 'critter')
        _add(eco.remains, 'remains')
        _add(eco.riparian, 'riparian')

    return role_of


_REGION_BRIDGE_PREF = {
    'shire': ('ShireBridge', 'GenericTreeBridge', 'IronHillsBridge01'),
    'lothlorien': ('ElvenBridge', 'RivBridge'),
    'mirkwood': ('GenericTreeBridge', 'ElvenBridge', 'RivBridge'),
    'fangorn': ('GenericTreeBridge', 'ShireBridge', 'IronHillsBridge01'),
    'gondor': ('RivBridge', 'ShireBridge'),
    'fornost': ('RivBridge', 'ShireBridge'),
    'dale': ('ShireBridge', 'IronHillsBridge01'),
    'rohan': ('GenericTreeBridge', 'ShireBridge', 'IronHillsBridge01'),
    'mordor': ('LavaBridge', 'IronHillsBridge01'),
    'isengard': ('LavaBridge', 'IronHillsBridge01'),
    'moria': ('IronHillsBridge01', 'LavaBridge'),
    'erebor': ('IronHillsBridge01', 'ShireBridge'),
    'ettenmoors': ('IronHillsBridge01', 'LavaBridge'),
    'harad': ('GenericTreeBridge', 'IronHillsBridge01'),
    'rhun': ('IronHillsBridge01', 'GenericTreeBridge'),
}


def _do_set_global_biome(project: dict, sess: EditorSession, region_id: str,
                         restyle_scenery: bool = True, seed: int = 101) -> tuple[bool, str]:
    """Reskin the entire map's ground biome palette and optionally remap trees, shrubs, rocks,
    snow variants, regional buildings/ruins/monuments/camps/fences, roads, and bridges to fit."""
    from companion.biomes.ecology import ECOLOGIES, _installed
    from companion.generation import features as feat_mod

    rid = str(region_id or 'rohan')
    if rid not in ECOLOGIES:
        raise ValueError(f'Unknown biome region: {rid}')
    eco = ECOLOGIES[rid]
    kit = feat_mod.KITS.get(rid, feat_mod.KITS['neutral'])

    site_xy = [
        (float(o['x']), float(o['y']))
        for o in sess.objects
        if (not _is_road_obj(o)) and o['template'] in (*SITE_TEMPLATES, *LAIR_TEMPLATES)
    ]
    sess.labels, sess.palette = st.apply_global_biome(
        sess.z, sess.labels, sess.palette, sess.x, sess.y, rid,
        water_level=sess.water_level, below=sess.below, imp_ov=sess.imp_ov,
        starts=sess.starts(), sites=site_xy,
    )
    sess.primary_region_override = rid

    swapped_nat = 0
    swapped_arch = 0
    swapped_roads = 0
    swapped_bridges = 0

    def _pick_installed(candidates, fallback=()):
        pool = list(candidates or ())
        try:
            valid = _installed(pool)
            if valid:
                return valid
        except Exception:
            pass
        return pool or list(fallback)

    if restyle_scenery:
        is_snowy = (eco.snowline is not None) or (rid in ('moria', 'erebor', 'ettenmoors'))
        tree_pool = _pick_installed([t for stand in eco.canopy for t in stand] + list(eco.margin_trees or ()), ['TreeShire01'])
        shrub_pool = _pick_installed(list(eco.edge_shrubs) + list(eco.under_shrubs) + list(eco.ground_cover) + list(eco.meadow), ['OptBushLG06'])
        rock_pool = _pick_installed(list(eco.rocks_large) + list(eco.rocks_small), ['DarkRockGrey05'])
        deadwood_pool = _pick_installed(eco.deadwood)
        critter_pool = _pick_installed(eco.critters)
        remains_pool = _pick_installed(eco.remains)
        riparian_pool = _pick_installed(eco.riparian)

        # Target region architectural/cultural asset pools
        t_sett = kit.get('settlement') or {}
        t_camp = camps.pieces(kit.get('camp'))
        t_ruin = kit.get('ruin') or {}
        house_pool = _pick_installed(
            t_sett.get('houses') or t_ruin.get('main') or t_camp.get('tents')
        )
        fence_pool = _pick_installed(
            (t_sett.get('fences') or []) + (t_camp.get('fences') or [])
        )
        tent_pool = _pick_installed(t_camp.get('tents') or ['Tent01'])
        ruin_main_pool = _pick_installed(t_ruin.get('main'))
        ruin_rubble_pool = _pick_installed(t_ruin.get('rubble'))
        monument_pool = _pick_installed(kit.get('monument'))
        clutter_pool = _pick_installed(t_sett.get('clutter') or t_camp.get('clutter'))
        battle_pool = _pick_installed(kit.get('battle') or t_ruin.get('rubble'))

        target_road = kit.get('road') or kit.get('trail') or 'DirtRoadTracks3'
        target_trail = kit.get('trail') or kit.get('road') or 'Footprints'
        role_of = _global_biome_role_tables()

        snow_pairs = {
            'CaveTrollLair': 'CaveTrollLairSnow',
            'MoriarGoblinLair': 'MoriarGoblinLairSnow',
            'RuinedTower': 'RuinedTowerSnow',
        }
        unsnow_pairs = {v: k for k, v in snow_pairs.items()}

        rng = random.Random(int(seed) + 77)
        bridge_ids_to_swap: list[tuple[str, str]] = []

        for o in sess.objects:
            tpl = o['template']
            if _is_road_obj(o):
                tl = tpl.lower()
                new_rt = target_trail if ('foot' in tl or 'ftprint' in tl or 'trail' in tl) else target_road
                if new_rt and new_rt != tpl:
                    o['template'] = new_rt
                    swapped_roads += 1
                continue

            # 1. Snow <-> Non-snow gameplay lairs & garrison towers
            if is_snowy and tpl in snow_pairs:
                o['template'] = snow_pairs[tpl]
                swapped_arch += 1
                continue
            if (not is_snowy) and tpl in unsnow_pairs:
                o['template'] = unsnow_pairs[tpl]
                swapped_arch += 1
                continue

            # 2. Bridges -> collect for span-safe swap after scan
            if tpl in BRIDGE_TEMPLATES:
                prefs = _REGION_BRIDGE_PREF.get(rid, ())
                sc = float(_prop_dict(o).get('objectPrototypeScale', 1.0) or 1.0)
                cur_len = st.BRIDGE_KITS[tpl]['length'] * sc
                best_b = None
                for cand in prefs:
                    if cand == tpl or cand not in st.BRIDGE_KITS:
                        continue
                    ratio = cur_len / max(1.0, st.BRIDGE_KITS[cand]['length'])
                    if 0.72 <= ratio <= 1.38:
                        best_b = cand
                        break
                if best_b:
                    oid = _obj_id(o)
                    if oid:
                        bridge_ids_to_swap.append((oid, best_b))
                continue

            # Skip player starts, farm markers, and core neutral capturable sites
            if tpl in SITE_TEMPLATES or tpl in LAIR_TEMPLATES or tpl == 'FarmTemplate':
                continue
            if str(_prop_dict(o).get('waypointName') or '').startswith('Player_'):
                continue

            # 3. Natural ecology: trees, shrubs, rocks
            k = _classify_template(tpl)
            if k == 'tree' and tree_pool:
                o['template'] = rng.choice(tree_pool)
                swapped_nat += 1
                continue
            if k == 'shrub' and shrub_pool:
                o['template'] = rng.choice(shrub_pool)
                swapped_nat += 1
                continue
            if k == 'rock' and rock_pool:
                o['template'] = rng.choice(rock_pool)
                swapped_nat += 1
                continue

            # 4. Regional structures, ruins, monuments, camps, fences, deadwood, critters, remains
            tl = tpl.lower()
            role = role_of.get(tl)
            if role is None:
                if any(p in tl for p in ('house', 'hobbitbldg', 'buildinggeneric', 'buildingfarm', 'civilianfarm', 'dalebuilding', 'dwarvenbuilding', 'lbhouses')):
                    role = 'house'
                elif 'ruin' in tl and 'rubble' not in tl and 'tower' not in tl:
                    role = 'ruin_main'
                elif 'rubble' in tl:
                    role = 'ruin_rubble'
                elif 'statue' in tl or 'fountain' in tl:
                    role = 'monument'
                elif 'fence' in tl or 'barricade' in tl:
                    role = 'fence'
                elif 'tent' in tl or 'camponly' in tl:
                    role = 'tent'

            pool = {
                'house': house_pool,
                'fence': fence_pool,
                'tent': tent_pool,
                'ruin_main': ruin_main_pool,
                'ruin_rubble': ruin_rubble_pool,
                'monument': monument_pool,
                'clutter': clutter_pool,
                'battle': battle_pool,
                'deadwood': deadwood_pool,
                'critter': critter_pool,
                'remains': remains_pool,
                'riparian': riparian_pool,
            }.get(role)
            if pool:
                o['template'] = rng.choice(pool)
                if role in ('deadwood', 'critter', 'remains', 'riparian'):
                    swapped_nat += 1
                else:
                    swapped_arch += 1

        for bid, new_b in bridge_ids_to_swap:
            try:
                ok_b, _ = _do_swap_bridge(sess, bid, new_b)
                if ok_b:
                    swapped_bridges += 1
            except Exception:
                pass

    # Sync profile region weights so summary tags / future grove defaults reflect the new global biome
    sess.profile_weights = {rid: 1.0}
    res = project.get('result')
    if res is not None and getattr(res, 'profile', None) is not None:
        try:
            res.profile.weights = {rid: 1.0}
        except Exception:
            pass

    bits = []
    if swapped_nat:
        bits.append(f'{swapped_nat} foliage/rocks')
    if swapped_arch:
        bits.append(f'{swapped_arch} regional assets')
    if swapped_bridges:
        bits.append(f'{swapped_bridges} bridge{"s" if swapped_bridges != 1 else ""}')
    if swapped_roads:
        bits.append(f'{swapped_roads} road segments')
    note = f' and restyled {", ".join(bits)}' if (restyle_scenery and bits) else ''
    return True, f'Changed whole-map biome to {rid.title()}{note}.'


def _do_swap_bridge(sess: EditorSession, oid: str, new_tpl: str) -> tuple[bool, str]:
    """Swap a selected bridge's BFME2 asset template in-place while preserving its crossing heading & deck height."""
    if new_tpl not in st.BRIDGE_KITS:
        raise ValueError(f'Unknown bridge asset: {new_tpl}')
    _i, obj = _find_obj_by_id(sess, oid)
    if obj is None or obj['template'] not in BRIDGE_TEMPLATES:
        raise ValueError('Bridge not found.')
    old_tpl = obj['template']
    if old_tpl == new_tpl:
        return False, f'Bridge is already {st.BRIDGE_KITS[new_tpl]["label"]}.'

    old_kit = st.BRIDGE_KITS[old_tpl]
    new_kit = st.BRIDGE_KITS[new_tpl]
    ox, oy = float(obj['x']), float(obj['y'])
    old_ang = float(obj.get('angle', 0.0))
    old_sc = float(_prop_dict(obj).get('objectPrototypeScale', 1.0) or 1.0)

    # Recover exact span direction & bank deck height from the existing bridge
    eff_ang = old_ang + float(old_kit.get('angle_offset', 0.0))
    rr, cc = sess.cell(ox, oy)
    ground_z = float(sess.z[rr, cc])
    bank_h = ground_z + float(obj.get('z', 0.0)) - old_kit['base'] * old_sc

    # Keep span length close to the current crossing within official scale bounds (0.85..1.15)
    old_len = old_kit['length'] * old_sc
    new_sc = max(0.85, min(1.15, old_len / new_kit['length']))
    new_ang = eff_ang - float(new_kit.get('angle_offset', 0.0))
    new_rel_z = float(bank_h + new_kit['base'] * new_sc - ground_z)

    # Clear old deck impassability override and stamp the new deck footprint
    old_deck = st.bridge_deck_mask_xy(sess.x, sess.y, ox, oy, old_ang, old_tpl, old_sc, extra_len=35.0, width_mult=1.25)
    sess.imp_ov[old_deck] = 0
    obj['template'] = new_tpl
    obj['angle'] = float(new_ang)
    obj['z'] = new_rel_z
    _set_prop(obj, 'objectPrototypeScale', 2, float(round(new_sc, 3)))
    new_deck = st.bridge_deck_mask_xy(sess.x, sess.y, ox, oy, new_ang, new_tpl, new_sc, extra_len=20.0, width_mult=0.95)
    sess.imp_ov[new_deck] = -1
    return True, f'Swapped bridge to {new_kit["label"]}.'


def _extract_mirrored_polylines(sess: EditorSession, params: dict, mirror: str, n_players: int) -> list[list[tuple[float, float]]]:
    """Read multi-point `points` (or fallback `u0,v0,u1,v1` / `u,v,u1,v1`), apply optional smoothing,
    and expand cleanly across symmetry mirroring."""
    raw_pts = params.get('points')
    if raw_pts and len(raw_pts) >= 2:
        world_pts = [_uv_to_world(sess, p['u'], p['v']) for p in raw_pts]
    elif params.get('u0') is not None and params.get('u1') is not None:
        world_pts = [_uv_to_world(sess, params['u0'], params['v0']), _uv_to_world(sess, params['u1'], params['v1'])]
    elif params.get('u') is not None and params.get('u1') is not None:
        world_pts = [_uv_to_world(sess, params['u'], params['v']), _uv_to_world(sess, params['u1'], params['v1'])]
    else:
        return []
    smoothing = float(params.get('smoothing', 0.0) or 0.0)
    if smoothing > 0.01 and len(world_pts) >= 3:
        world_pts = st.smooth_polyline(world_pts, smoothing)
    if len(world_pts) == 2:
        return [[a, b] for a, b in mirror_segments(world_pts[0], world_pts[1], mirror, sess.ex, sess.ey, n_players)]
    first_m = _raw_mirror_points(world_pts[0][0], world_pts[0][1], 0.0, mirror, sess.ex, sess.ey, n_players)
    paths = [[] for _ in range(len(first_m))]
    for wx_p, wy_p in world_pts:
        mp = _raw_mirror_points(wx_p, wy_p, 0.0, mirror, sess.ex, sess.ey, n_players)
        for mi in range(min(len(paths), len(mp))):
            paths[mi].append((mp[mi][0], mp[mi][1]))
    # Deduplicate identical mirrored polylines
    out: list[list[tuple[float, float]]] = []
    for p in paths:
        if all(
            math.hypot(p[0][0] - q[0][0], p[0][1] - q[0][1]) > 20.0
            or math.hypot(p[-1][0] - q[-1][0], p[-1][1] - q[-1][1]) > 20.0
            for q in out
        ):
            out.append(p)
    return out or [world_pts]


# ====================================================================== PUBLIC DISPATCHER & HISTORY ENGINE
def _execute_edit(project: dict, sess: EditorSession, action: str, params: dict) -> tuple[bool, str, str, bool, bool]:
    """Execute one atomic edit against `sess` without touching history or committing to disk.
    Returns (ok, message, history_label, terrain_changed, water_changed)."""
    mirror = str(params.get('mirror') or 'off')
    protect = bool(params.get('protect_bases', True))
    n_players = max(2, len(sess.starts()))
    edit_seed = int(params.get('_seed') or (101 + sess.rev * 19))
    sess.last_pasted = []          # the ids a paste made (state_payload), only for the edit that made them

    terrain_changed = False
    water_changed = False
    ok = True
    msg = ''
    label = action.replace('_', ' ').title()

    prev_rng = getattr(_UID_CTX, 'rng', None)
    _UID_CTX.rng = random.Random(edit_seed)
    try:
        # -------------------- MOVE / ROTATE / DELETE / SWAP / FIX OBJECTS --------------------
        if action == 'move_object':
            oid = str(params.get('id') or '')
            u, v = float(params.get('u', 0.5)), float(params.get('v', 0.5))
            wx, wy = _uv_to_world_strict(sess, u, v)

            if oid.startswith('grp:'):
                gid = oid[4:]
                g = sess.scene_groups.get(gid)
                if not g:
                    raise ValueError('Scene group not found.')
                ok_m, _, reason = _validate_placement(sess, 'dock' if g['kind'] == 'dock' else 'scene', g['kind'], wx, wy, g.get('angle', 0.0), exclude_id=oid, radius=g['radius'])
                if not ok_m:
                    raise ValueError(reason)
                old_xy = (float(g['cx']), float(g['cy']))
                label = f"Move {g['label']}"
                dx, dy = wx - g['cx'], wy - g['cy']
                for o in sess.objects:
                    if _object_group(o) == gid:
                        o['x'] = max(40.0, min(sess.ex - 40.0, float(o['x']) + dx))
                        o['y'] = max(40.0, min(sess.ey - 40.0, float(o['y']) + dy))
                g['cx'], g['cy'] = wx, wy
                _resculpt_object_spot(sess, 'scene', g['kind'], wx, wy, g.get('angle', 0.0), old_xy=old_xy, radius=g['radius'], exclude_uid=oid)
                terrain_changed = True
                msg = f"Moved {g['label']} and re-graded terrain."
            else:
                idx, obj = _find_obj_by_id(sess, oid)
                if obj is None:
                    raise ValueError('Object not found.')
                from mapworkshop.mapkit import sites as mk_sites

                tpl = obj['template']
                if tpl in BRIDGE_TEMPLATES:
                    sc = float(_prop_dict(obj).get('objectPrototypeScale', 1.0) or 1.0)
                    old_ang = float(obj.get('angle', 0.0))
                    geom = st.bridge_geometry(wx, wy, old_ang, tpl, sc)
                    label = f'Move {st.BRIDGE_KITS.get(tpl, {}).get("label", tpl)}'
                    old_deck = st.bridge_deck_mask_xy(
                        sess.x, sess.y, float(obj['x']), float(obj['y']),
                        old_ang, tpl, sc, extra_len=35.0, width_mult=1.25,
                    )
                    sess.imp_ov[old_deck] = 0
                    new_z, b_obj, b_changed, b_msg = st.add_bridge_between(
                        sess.z, sess.x, sess.y, sess.imp_ov, geom['a'], geom['b'],
                        border=sess.border, water_level=sess.water_level, below=sess.below,
                        template=tpl,
                    )
                    if b_obj is None:
                        raise ValueError(b_msg)
                    sess.z = new_z
                    obj['x'], obj['y'], obj['z'] = b_obj['x'], b_obj['y'], b_obj['z']
                    obj['angle'] = b_obj['angle']
                    obj['template'] = b_obj['template']
                    _set_prop(obj, 'objectPrototypeScale', 2, float(b_obj['scale']))
                    if b_changed.any():
                        sess.labels = st.auto_retexture_changed(
                            sess.labels, sess.palette, sess.z, b_changed, sess.water_level, sess.below, sess.x, sess.y,
                        )
                    b_len = max(1.0, math.hypot(b_obj['b'][0] - b_obj['a'][0], b_obj['b'][1] - b_obj['a'][1]))
                    b_ux = (b_obj['b'][0] - b_obj['a'][0]) / b_len
                    b_uy = (b_obj['b'][1] - b_obj['a'][1]) / b_len
                    for end_pt, sgn in ((b_obj['a'], -1.0), (b_obj['b'], 1.0)):
                        for step_d, spot_r in ((8.0, 56.0), (58.0, 44.0), (108.0, 32.0)):
                            sess.labels = st.paint_worn_spot(
                                sess.labels, sess.palette, sess.z, sess.x, sess.y,
                                end_pt[0] + sgn * b_ux * step_d, end_pt[1] + sgn * b_uy * step_d,
                                spot_r, sess.water_level, sess.below,
                            )
                    clear_mask_m = st.bridge_deck_mask_xy(
                        sess.x, sess.y, b_obj['x'], b_obj['y'], b_obj['angle'],
                        b_obj['template'], b_obj['scale'], extra_len=110.0, width_mult=1.50,
                    )
                    sess.objects = [
                        o for o in sess.objects
                        if not (_classify_template(o['template']) in ('tree', 'shrub', 'rock')
                                and clear_mask_m[sess.cell(float(o['x']), float(o['y']))])
                    ]
                    if b_changed.any():
                        _cull_invalid_vegetation_and_reseat(sess, b_changed)
                    terrain_changed = True
                    msg = f'Moved bridge: {b_msg}'
                else:
                    is_base = str(_prop_dict(obj).get('waypointName') or '').startswith('Player_')
                    kind = 'base' if is_base else ('port' if tpl == 'ShipWright' else ('site' if (tpl in SITE_TEMPLATES or tpl in GARRISON_TEMPLATES) else ('lair' if tpl in LAIR_TEMPLATES else ('farm' if tpl == 'FarmTemplate' else 'asset'))))
                    old_xy = (float(obj['x']), float(obj['y']))
                    cur_ang = float(obj.get('angle', 0.0))

                    if tpl == 'ShipWright':
                        sx, sy, sang, snap_ok = _find_shoreline_snap(sess, wx, wy)
                        if not snap_ok:
                            raise ValueError('No valid shoreline found near drop spot for Port (ShipWright).')
                        wx, wy, cur_ang = sx, sy, sang

                    ok_m, adj_ang, reason = _validate_placement(sess, kind, tpl, wx, wy, cur_ang, exclude_id=oid)
                    if not ok_m:
                        raise ValueError(reason)

                    label = f'Move {"Fortress" if is_base else tpl}'
                    obj['x'], obj['y'], obj['angle'] = wx, wy, adj_ang
                    if tpl in SITE_TEMPLATES:
                        fi = _paired_flag_index(sess, obj)
                        fx, fy = mk_sites.flag_position(tpl, wx, wy, adj_ang)
                        if fi is not None:
                            sess.objects[fi]['x'], sess.objects[fi]['y'] = fx, fy
                            sess.objects[fi]['angle'] = adj_ang
                    _resculpt_object_spot(sess, kind, tpl, wx, wy, adj_ang, old_xy=old_xy, exclude_uid=oid)
                    terrain_changed = True
                    msg = (f'Moved fortress and graded start yard (click Refit AI Farms Here to update farms).'
                           if is_base else f'Moved {tpl} and re-graded terrain to generator rules.')

        elif action == 'rotate_object':
            oid = str(params.get('id') or '')
            ang = float(params.get('angle', 0.0))
            if oid.startswith('grp:'):
                gid = oid[4:]
                g = sess.scene_groups.get(gid)
                if not g:
                    raise ValueError('Scene group not found.')
                label = f"Rotate {g['label']}"
                delta = ang - float(g.get('angle', 0.0))
                ca, sa = math.cos(delta), math.sin(delta)
                cx, cy = g['cx'], g['cy']
                for o in sess.objects:
                    if _object_group(o) == gid:
                        dx, dy = float(o['x']) - cx, float(o['y']) - cy
                        o['x'] = cx + dx * ca - dy * sa
                        o['y'] = cy + dx * sa + dy * ca
                        o['angle'] = float(o.get('angle', 0.0)) + delta
                g['angle'] = ang
                msg = f"Rotated {g['label']}."
            else:
                _i, obj = _find_obj_by_id(sess, oid)
                if obj is None:
                    raise ValueError('Object not found.')
                from mapworkshop.mapkit import sites as mk_sites
                if obj['template'] in BRIDGE_TEMPLATES:
                    tpl_b = obj['template']
                    sc = float(_prop_dict(obj).get('objectPrototypeScale', 1.0) or 1.0)
                    old_ang = float(obj.get('angle', 0.0))
                    ox, oy = float(obj['x']), float(obj['y'])
                    label = f'Rotate {st.BRIDGE_KITS.get(tpl_b, {}).get("label", tpl_b)}'
                    old_deck = st.bridge_deck_mask_xy(sess.x, sess.y, ox, oy, old_ang, tpl_b, sc, extra_len=35.0, width_mult=1.25)
                    sess.imp_ov[old_deck] = 0
                    obj['angle'] = ang
                    new_deck = st.bridge_deck_mask_xy(sess.x, sess.y, ox, oy, ang, tpl_b, sc, extra_len=20.0, width_mult=0.95)
                    sess.imp_ov[new_deck] = -1
                    terrain_changed = True
                    msg = f'Rotated {tpl_b} and updated walkable deck.'
                else:
                    if obj['template'] in SITE_TEMPLATES:
                        fx, fy = mk_sites.flag_position(obj['template'], float(obj['x']), float(obj['y']), ang)
                        imp = _effective_impassable(sess)
                        wdist = st.water_distance(sess.z, sess.water_level, below=sess.below)
                        f_inset = min(140.0, min(sess.ex, sess.ey) * 0.08)
                        ok_f, f_reason = _spot_is_dry_walkable(sess, fx, fy, imp, wdist, f_inset, 20.0, foot_r=30.0)
                        if not ok_f:
                            raise ValueError(f'Cannot rotate there — Capture Flag would land on invalid ground ({f_reason})')
                    label = f"Rotate {obj['template']}"
                    obj['angle'] = ang
                    if obj['template'] in SITE_TEMPLATES:
                        fi = _paired_flag_index(sess, obj)
                        if fi is not None:
                            fx, fy = mk_sites.flag_position(obj['template'], float(obj['x']), float(obj['y']), ang)
                            sess.objects[fi]['x'], sess.objects[fi]['y'] = fx, fy
                            sess.objects[fi]['angle'] = ang
                            if obj['template'] != 'ShipWright':
                                sess.z, _, ch_f = st.flatten_pad(sess.z, sess.x, sess.y, fx, fy, 45.0, 95.0,
                                                                 imp_ov=sess.imp_ov, water_level=sess.water_level, below=sess.below)
                                sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, ch_f, sess.water_level, sess.below, sess.x, sess.y)
                                terrain_changed = True
                    msg = f"Rotated {obj['template']}."

        elif action == 'auto_fix_objectives':
            label = 'Fix Stranded Objectives'
            ok, msg = _do_auto_fix_objectives(sess)
            if ok:
                terrain_changed = True

        elif action == 'fix_tidy':
            label = 'Tidy Scenery'
            ok, msg = _do_fix_tidy(sess)
            if not ok:
                raise ValueError(msg)

        elif action == 'fix_cliffs':
            label = 'Texture Cliffs'
            ok, msg, _ = _do_fix_cliffs(sess)
            if not ok:
                raise ValueError(msg)
            terrain_changed = True

        elif action == 'fix_reconnect':
            label = 'Reconnect Fortresses'
            ok, msg = _do_fix_reconnect(sess)
            if not ok:
                raise ValueError(msg)
            terrain_changed = True

        elif action == 'fix_all':
            # every fix-up in turn as one undo step: ways in first (the others then see the land as it will be)
            label = 'Fix Up the Map'
            done = []
            ok, m1 = _do_fix_reconnect(sess)
            if ok:
                done.append(m1)
                terrain_changed = True
            ok, m2 = _do_auto_fix_objectives(sess)
            if ok:
                done.append(m2)
                terrain_changed = True
            ok, m3, _ = _do_fix_cliffs(sess)
            if ok:
                done.append(m3)
                terrain_changed = True
            ok, m4 = _do_fix_tidy(sess)
            if ok:
                done.append(m4)
            if not done:
                raise ValueError('Nothing to fix: fortresses connect, sites stand on good ground, cliffs are textured '
                                 'and no scenery is in water, on cliffs or on yards.')
            ok, msg = True, ' '.join(done)      # (ok was the last fix's own answer)

        elif action == 'delete_object':
            oid = str(params.get('id') or '')
            if oid.startswith('grp:'):
                gid = oid[4:]
                g = sess.scene_groups.get(gid)
                if not g:
                    raise ValueError('Scene group not found.')
                label = f"Delete {g['label']}"
                sess.objects = [o for o in sess.objects if _object_group(o) != gid]
                sess.scene_groups.pop(gid, None)
                msg = f"Deleted {g['label']}."
            else:
                idx, obj = _find_obj_by_id(sess, oid)
                if obj is None:
                    raise ValueError('Object not found.')
                tpl = obj['template']
                is_base = bool(re.fullmatch(r'Player_\d+_Start', str(_prop_dict(obj).get('waypointName') or '')))
                if is_base and len(sess.starts()) <= 2:
                    raise ValueError('BFME2 requires at least 2 player fortresses on a skirmish map.')
                label = f'Delete {"Fortress" if is_base else st.BRIDGE_KITS.get(tpl, {}).get("label", tpl)}'
                drop_indices = {idx}
                if tpl in SITE_TEMPLATES:
                    fi = _paired_flag_index(sess, obj)
                    if fi is not None:
                        drop_indices.add(fi)
                if tpl in BRIDGE_TEMPLATES:
                    sc = float(_prop_dict(obj).get('objectPrototypeScale', 1.0) or 1.0)
                    deck = st.bridge_deck_mask_xy(
                        sess.x, sess.y, float(obj['x']), float(obj['y']),
                        float(obj.get('angle', 0.0)), tpl, sc, extra_len=35.0, width_mult=1.25,
                    )
                    sess.imp_ov[deck] = 0
                    terrain_changed = True
                elif tpl in SITE_TEMPLATES or tpl in GARRISON_TEMPLATES or tpl in LAIR_TEMPLATES or is_base:
                    ox, oy = float(obj['x']), float(obj['y'])
                    rad_h = 220.0 if is_base else 110.0
                    sess.z, _ = st.relax_vacated_pad(sess.z, sess.x, sess.y, ox, oy, rad_h, sess.water_level, sess.below)
                    sess.labels = st.heal_worn_spot(sess.labels, sess.palette, sess.z, sess.x, sess.y, ox, oy, rad_h, sess.water_level, sess.below)
                    terrain_changed = True
                sess.objects = [o for i, o in enumerate(sess.objects) if i not in drop_indices]
                if is_base:
                    base_objs = []
                    for o in sess.objects:
                        m_b = re.fullmatch(r'Player_(\d+)_Start', str(_prop_dict(o).get('waypointName') or ''))
                        if m_b:
                            base_objs.append((int(m_b.group(1)), o))
                    base_objs.sort(key=lambda t: t[0])
                    for new_n, (_, bo) in enumerate(base_objs, start=1):
                        wp_n = f'Player_{new_n}_Start'
                        _set_prop(bo, 'waypointID', 1, new_n)
                        _set_prop(bo, 'waypointName', 3, wp_n)
                        _set_prop(bo, 'uniqueID', 3, wp_n)
                msg = f'Deleted {("fortress and renumbered players" if is_base else tpl)}.'

        elif action == 'inspect_edit':
            label = 'Edit Objects'
            msg = _do_inspect_edit(sess, params)

        elif action == 'inspect_delete':
            label = 'Delete Objects'
            msg = _do_inspect_delete(sess, params)

        elif action == 'inspect_paste':
            label = 'Paste Objects'
            msg = _do_inspect_paste(sess, params)

        elif action == 'add_object':
            tpl = str(params.get('template') or 'Outpost')
            u, v = float(params.get('u', 0.5)), float(params.get('v', 0.5))
            ang = float(params.get('angle', 0.0))
            wx, wy = _uv_to_world_strict(sess, u, v)
            pts = mirror_points(wx, wy, ang, mirror, sess.ex, sess.ey, n_players)
            label = f'Add {tpl}'
            placed_n = 0
            ok_msg = ''
            skip_msg = ''
            for px, py, pa in pts:
                s_ok, s_msg = _do_add_site_or_lair(sess, tpl, px, py, pa)
                if s_ok:
                    placed_n += 1
                    ok_msg = s_msg
                else:
                    skip_msg = s_msg
            if placed_n == 0:
                raise ValueError(skip_msg or f'Cannot place {tpl} here.')
            terrain_changed = True
            if placed_n == len(pts):
                msg = ok_msg if placed_n == 1 else f'Added {placed_n}x {tpl} (mirrored).'
            else:
                skipped = len(pts) - placed_n
                msg = f'Added {placed_n}/{len(pts)}x {tpl} ({skipped} mirrored skipped: {skip_msg})'

        elif action == 'swap_lair':
            oid = str(params.get('id') or '')
            new_tpl = str(params.get('template') or '')
            if new_tpl not in LAIR_TEMPLATES:
                raise ValueError(f'Unknown lair template: {new_tpl}')
            _i, obj = _find_obj_by_id(sess, oid)
            if obj is None:
                raise ValueError('Lair not found.')
            label = f'Swap Lair → {new_tpl}'
            obj['template'] = new_tpl
            msg = f'Swapped lair to {new_tpl}.'

        elif action == 'swap_bridge':
            oid = str(params.get('id') or '')
            new_tpl = str(params.get('template') or '')
            ok, msg = _do_swap_bridge(sess, oid, new_tpl)
            label = f'Bridge → {st.BRIDGE_KITS.get(new_tpl, {}).get("label", new_tpl)}'
            if ok:
                terrain_changed = True

        elif action == 'refit_farms':
            base_id = params.get('id')
            cnt = int(params.get('count', 6))
            label = f'Refit AI Farms ({cnt}/base)'
            ok, msg = _do_refit_farms(sess, base_id, count=cnt)
            if ok:
                terrain_changed = True

        # -------------------- VEGETATION, GLOBAL FREQUENCY, ERASER & SCENE STAMPER --------------------
        elif action == 'paint_grove':
            mode = str(params.get('mode') or 'trees')
            raw_pts = params.get('points') or [{'u': params.get('u', 0.5), 'v': params.get('v', 0.5)}]
            radius = float(params.get('radius', 200.0))
            density = float(params.get('density', 1.0))
            region_id = str(params.get('region') or sess.primary_region(project['result']))
            strokes = []
            for p in raw_pts:
                wx, wy = _uv_to_world(sess, p['u'], p['v'])
                for mx, my, _ in mirror_points(wx, wy, 0.0, mirror, sess.ex, sess.ey, n_players):
                    strokes.append((mx, my))
            label = f'Paint {mode.title()}'
            ok, msg = _do_paint_grove(sess, mode, strokes, radius, density, region_id)

        elif action == 'set_scenery_frequency':
            category = str(params.get('category') or 'trees')
            scale = float(params.get('scale', 1.0))
            region_id = str(params.get('region') or sess.primary_region(project['result']))
            label = f'Global {category.title()} ({int(round(scale * 100))}%)'
            ok, msg = _do_set_scenery_frequency(sess, category, scale, region_id, seed=edit_seed)

        elif action == 'erase_scenery':
            raw_pts = params.get('points') or [{'u': params.get('u', 0.5), 'v': params.get('v', 0.5)}]
            radius = float(params.get('radius', 220.0))
            cats = set(params.get('categories') or ['trees', 'shrubs', 'rocks', 'props'])
            strokes = []
            for p in raw_pts:
                wx, wy = _uv_to_world(sess, p['u'], p['v'])
                for mx, my, _ in mirror_points(wx, wy, 0.0, mirror, sess.ex, sess.ey, n_players):
                    strokes.append((mx, my))
            label = 'Erase Scenery'
            ok, cleared_br, msg = _do_erase_scenery(sess, strokes, radius, cats)
            if ok and cleared_br:
                terrain_changed = True

        elif action == 'stamp_scene':
            u, v = float(params.get('u', 0.5)), float(params.get('v', 0.5))
            ang = float(params.get('angle', 0.0))
            sid = str(params.get('scene_id') or '').strip()
            if sid and len(sid.split('|')) == 3:
                kind, culture, v_str = sid.split('|')
                try:
                    var_i = int(v_str)
                except ValueError:
                    var_i = params.get('variant')
            else:
                kind = str(params.get('kind') or 'village')
                culture = str(params.get('culture') or 'rohan')
                var_i = params.get('variant')
            wx, wy = _uv_to_world_strict(sess, u, v)
            pts = mirror_points(wx, wy, ang, mirror, sess.ex, sess.ey, n_players)
            label = f'Stamp {culture.title()} {kind.title()}'
            stamped = 0
            ok_msg = ''
            skip_msg = ''
            for px, py, pa in pts:
                s_ok, s_msg = _do_stamp_scene(sess, px, py, pa, kind, culture, variant_index=var_i)
                if s_ok:
                    stamped += 1
                    ok_msg = s_msg
                else:
                    skip_msg = s_msg
            if stamped == 0:
                raise ValueError(skip_msg or 'Cannot stamp scene here.')
            terrain_changed = True
            if stamped == len(pts):
                msg = ok_msg if stamped == 1 else f'Stamped {stamped}x {culture.title()} {kind} (mirrored).'
            else:
                msg = f'Stamped {stamped}/{len(pts)}x {culture.title()} {kind} ({len(pts) - stamped} mirrored skipped: {skip_msg})'

        # -------------------- GROUND BRUSHES, RAMP, PASS, CHOKE, FORD (POLYLINE-READY!) --------------------
        elif action == 'sculpt_brush':
            mode = str(params.get('mode') or 'raise')
            if sess.below and mode == 'carve_water':
                raise ValueError('Carve Water is Surface only — use Carve Chasm in the Underground Cavern Sculptor (World tab).')
            raw_pts = params.get('points') or [{'u': params.get('u', 0.5), 'v': params.get('v', 0.5)}]
            radius = float(params.get('radius', 180.0))
            strength = float(params.get('strength', 0.7))
            falloff = str(params.get('falloff') or 'soft')
            pass_val = int(params.get('pass_val', 1))
            world_pts = [_uv_to_world(sess, p['u'], p['v']) for p in raw_pts]
            mir_paths = []
            if world_pts:
                first_m = mirror_points(world_pts[0][0], world_pts[0][1], 0.0, mirror, sess.ex, sess.ey, n_players)
                mir_paths = [[] for _ in range(len(first_m))]
                for wx_p, wy_p in world_pts:
                    mp = mirror_points(wx_p, wy_p, 0.0, mirror, sess.ex, sess.ey, n_players)
                    for mi in range(min(len(mir_paths), len(mp))):
                        mir_paths[mi].append((mp[mi][0], mp[mi][1]))
            pretty_mode = 'Open Pass' if (mode == 'passability' and pass_val < 0) else ('Block Area' if mode == 'passability' else mode.replace('_', ' ').title())
            label = f'Brush: {pretty_mode}'
            all_changed = np.zeros(sess.z.shape, dtype=bool)
            for path_pts in mir_paths:
                new_z, changed, new_wl = st.apply_sculpt_brush(
                    sess.z, sess.x, sess.y, sess.imp_ov, mode, path_pts, radius, strength,
                    starts=sess.starts(), protect_bases=protect, water_level=sess.water_level,
                    falloff=falloff, pass_val=pass_val,
                )
                sess.z = new_z
                all_changed |= changed
                if new_wl is not None:
                    sess.water_level = new_wl
                    sess.has_water = True
                    water_changed = True
            if mode != 'passability' or pass_val < 0:
                sess.labels = st.auto_retexture_changed(
                    sess.labels, sess.palette, sess.z, all_changed, sess.water_level, sess.below, sess.x, sess.y,
                    force_land=(mode == 'passability' and pass_val < 0),
                )
                _cull_invalid_vegetation_and_reseat(sess, all_changed)
            terrain_changed = True
            msg = f'Applied {pretty_mode.lower()} brush.'

        elif action in ('ramp_tool', 'carve_pass', 'pinch_choke', 'carve_ford', 'deepen_channel'):
            if sess.below and action in ('carve_ford', 'deepen_channel'):
                raise ValueError('Fords and river channels are Surface only — use Carve Tunnel or Carve Chasm underground.')
            paths = _extract_mirrored_polylines(sess, params, mirror, n_players)
            total_l = sum(math.dist(p0, p1) for p0, p1 in zip(paths[0], paths[0][1:])) if paths and len(paths[0]) >= 2 else 0.0
            if not paths or total_l < 40.0:
                raise ValueError(f"Drag a line or chain points (at least 40u) to apply {action.replace('_', ' ')}.")
            width = float(params.get('width', 145.0))
            height = float(params.get('height', 110.0))
            label = action.replace('_', ' ').title()
            all_changed = np.zeros(sess.z.shape, dtype=bool)
            for path_pts in paths:
                sa_pt, sb_pt = path_pts[0], path_pts[-1]
                poly_arg = path_pts if len(path_pts) >= 3 else None
                if action == 'ramp_tool':
                    sess.z, ch = st.apply_ramp(sess.z, sess.x, sess.y, sess.imp_ov, sa_pt, sb_pt, width=width,
                                               starts=sess.starts(), protect_bases=protect, points=poly_arg)
                elif action == 'carve_pass':
                    sess.z, ch = st.apply_carve_pass(sess.z, sess.x, sess.y, sess.imp_ov, sa_pt, sb_pt, width=width,
                                                     starts=sess.starts(), protect_bases=protect, points=poly_arg)
                elif action == 'pinch_choke':
                    sess.z, ch = st.apply_pinch_choke(sess.z, sess.x, sess.y, sa_pt, sb_pt, gap_width=width, height=height,
                                                      starts=sess.starts(), protect_bases=protect, points=poly_arg)
                else:
                    sess.z, ch, new_wl = st.apply_ford_or_channel(
                        sess.z, sess.x, sess.y, sess.imp_ov, sa_pt, sb_pt, width=width,
                        water_level=sess.water_level, deepen=(action == 'deepen_channel'),
                        starts=sess.starts(), protect_bases=protect, points=poly_arg,
                    )
                    if new_wl is not None:
                        sess.water_level = new_wl
                        sess.has_water = True
                        water_changed = True
                    if action == 'carve_ford':
                        mid_i = len(path_pts) // 2
                        if len(path_pts) >= 3:
                            mx, my = path_pts[mid_i]
                        else:
                            mx, my = 0.5 * (sa_pt[0] + sb_pt[0]), 0.5 * (sa_pt[1] + sb_pt[1])
                        if all(math.hypot(mx - fx, my - fy) > 90.0 for fx, fy in sess.fords):
                            sess.fords.append((float(mx), float(my)))
                all_changed |= ch
            sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, all_changed, sess.water_level, sess.below, sess.x, sess.y)
            _cull_invalid_vegetation_and_reseat(sess, all_changed)
            terrain_changed = True
            msg = f"Applied {action.replace('_', ' ')} ({int(round(total_l))}u)."

        # -------------------- LANDFORM STAMPS (POLYLINE CANYON/RANGE + UPGRADED FORTIFIED POCKET) --------------------
        elif action == 'stamp_landform':
            if sess.below:
                raise ValueError('Surface Landform Stamps are Surface only — use the Underground Cavern Sculptor (World tab) for Moria halls, tunnels, and chasms.')
            kind = str(params.get('kind') or 'canyon')
            radius = float(params.get('radius', 380.0))
            intensity = float(params.get('intensity', 1.0))
            wall_thickness = float(params.get('wall_thickness', 1.0) or 1.0)
            opening_width = float(params.get('opening_width', 60.0) or 60.0)
            angle_deg = params.get('angle_deg')
            open_ang_base = math.radians(float(angle_deg)) if angle_deg is not None else None
            label = f'Stamp {"Mountain Range" if kind == "ridge" else ("Fortified Pocket" if kind == "pocket" else kind.title())}'
            all_changed = np.zeros(sess.z.shape, dtype=bool)

            raw_poly = params.get('points')
            if kind in ('canyon', 'ridge') and raw_poly and len(raw_poly) >= 2:
                paths = _extract_mirrored_polylines(sess, params, mirror, n_players)
                for idx_p, path_pts in enumerate(paths):
                    sess.z, ch, new_wl = st.apply_landform_stamp(
                        sess.z, sess.x, sess.y, sess.imp_ov, kind, path_pts[0][0], path_pts[0][1],
                        radius=radius, intensity=intensity, end_pt=path_pts[-1],
                        water_level=sess.water_level, starts=sess.starts(),
                        protect_bases=protect, seed=int(edit_seed + idx_p * 31),
                        points=path_pts,
                    )
                    if new_wl is not None:
                        sess.water_level = new_wl
                        sess.has_water = True
                        water_changed = True
                    if action == 'carve_ford':
                        mid_i = len(path_pts) // 2
                        if len(path_pts) >= 3:
                            mx, my = path_pts[mid_i]
                        else:
                            mx, my = 0.5 * (sa_pt[0] + sb_pt[0]), 0.5 * (sa_pt[1] + sb_pt[1])
                        if all(math.hypot(mx - fx, my - fy) > 90.0 for fx, fy in sess.fords):
                            sess.fords.append((float(mx), float(my)))
                    all_changed |= ch
            else:
                a = _uv_to_world(sess, params['u'], params['v'])
                end_pt = _uv_to_world(sess, params['u1'], params['v1']) if 'u1' in params and params['u1'] is not None else None
                if end_pt is not None:
                    pairs = [(sp, ep, None) for sp, ep in mirror_segments(a, end_pt, mirror, sess.ex, sess.ey, n_players)]
                else:
                    ang_in = open_ang_base if open_ang_base is not None else 0.0
                    pairs = [((px, py), None, pa if open_ang_base is not None else None)
                             for px, py, pa in mirror_points(a[0], a[1], ang_in, mirror, sess.ex, sess.ey, n_players)]
                for idx_p, (sp, ep, pa) in enumerate(pairs):
                    sess.z, ch, new_wl = st.apply_landform_stamp(
                        sess.z, sess.x, sess.y, sess.imp_ov, kind, sp[0], sp[1],
                        radius=radius, intensity=intensity, end_pt=ep,
                        water_level=sess.water_level, starts=sess.starts(),
                        protect_bases=protect, seed=int(edit_seed + idx_p * 31),
                        opening_angle=pa, wall_thickness=wall_thickness, opening_width=opening_width,
                    )
                    if new_wl is not None:
                        sess.water_level = new_wl
                        sess.has_water = True
                        water_changed = True
                    if action == 'carve_ford':
                        mid_i = len(path_pts) // 2
                        if len(path_pts) >= 3:
                            mx, my = path_pts[mid_i]
                        else:
                            mx, my = 0.5 * (sa_pt[0] + sb_pt[0]), 0.5 * (sa_pt[1] + sb_pt[1])
                        if all(math.hypot(mx - fx, my - fy) > 90.0 for fx, fy in sess.fords):
                            sess.fords.append((float(mx), float(my)))
                    all_changed |= ch
            sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, all_changed, sess.water_level, sess.below, sess.x, sess.y)
            _cull_invalid_vegetation_and_reseat(sess, all_changed)
            terrain_changed = True
            msg = f'Integrated {("mountain ridge range" if kind == "ridge" else ("fortified pocket" if kind == "pocket" else kind))} into map terrain.'

        # -------------------- BRIDGES, ROADS & WATER LEVEL --------------------
        elif action == 'add_bridge':
            a = _uv_to_world_strict(sess, params['u0'], params['v0'])
            b = _uv_to_world_strict(sess, params['u1'], params['v1'])
            br_tpl = str(params.get('template') or 'auto')
            segs = mirror_segments(a, b, mirror, sess.ex, sess.ey, n_players)
            kit_lbl = st.BRIDGE_KITS[br_tpl]['label'] if br_tpl in st.BRIDGE_KITS else 'Bridge'
            label = f'Add {kit_lbl}'
            built = 0
            ok_msg = ''
            skip_msg = ''
            starts = sess.starts()
            base_clear = min(165.0, min(sess.ex, sess.ey) * 0.11)
            for sa_pt, sb_pt in segs:
                imp_copy = sess.imp_ov.copy()
                new_z, b_obj, b_changed, b_msg = st.add_bridge_between(
                    sess.z, sess.x, sess.y, imp_copy, sa_pt, sb_pt,
                    border=sess.border, water_level=sess.water_level, below=sess.below,
                    template=br_tpl,
                )
                if b_obj is not None:
                    b_pts = [(b_obj['x'], b_obj['y']), b_obj['a'], b_obj['b']]
                    if any(math.hypot(px - sx, py - sy) < base_clear for px, py in b_pts for sx, sy in starts):
                        skip_msg = f'Too close to a player fortress (keep bridge decks at least {int(base_clear)}u away).'
                        continue
                    if any(math.hypot(b_obj['x'] - float(o['x']), b_obj['y'] - float(o['y'])) < 110.0
                           for o in sess.objects if o['template'] in BRIDGE_TEMPLATES):
                        skip_msg = 'Overlaps an existing bridge — pick a clear stretch of bank.'
                        continue
                    sess.z = new_z
                    sess.imp_ov = imp_copy
                    if b_changed.any():
                        sess.labels = st.auto_retexture_changed(
                            sess.labels, sess.palette, sess.z, b_changed, sess.water_level, sess.below, sess.x, sess.y,
                        )
                    b_len = max(1.0, math.hypot(b_obj['b'][0] - b_obj['a'][0], b_obj['b'][1] - b_obj['a'][1]))
                    b_ux = (b_obj['b'][0] - b_obj['a'][0]) / b_len
                    b_uy = (b_obj['b'][1] - b_obj['a'][1]) / b_len
                    for end_pt, sgn in ((b_obj['a'], -1.0), (b_obj['b'], 1.0)):
                        # Organic tapered worn-earth approach track funneling smoothly onto the bridge ramp
                        for step_d, spot_r in ((8.0, 56.0), (58.0, 44.0), (108.0, 32.0)):
                            sess.labels = st.paint_worn_spot(
                                sess.labels, sess.palette, sess.z, sess.x, sess.y,
                                end_pt[0] + sgn * b_ux * step_d, end_pt[1] + sgn * b_uy * step_d,
                                spot_r, sess.water_level, sess.below,
                            )
                    clear_mask = st.bridge_deck_mask_xy(
                        sess.x, sess.y, b_obj['x'], b_obj['y'], b_obj['angle'],
                        b_obj['template'], b_obj['scale'], extra_len=110.0, width_mult=1.50,
                    )
                    kept = []
                    for o in sess.objects:
                        k = _classify_template(o['template'])
                        if k in ('tree', 'shrub', 'rock'):
                            rr, cc = sess.cell(float(o['x']), float(o['y']))
                            if clear_mask[rr, cc]:
                                continue
                        kept.append(o)
                    sess.objects = kept
                    if b_changed.any():
                        _cull_invalid_vegetation_and_reseat(sess, b_changed)
                    sess.objects.append(_new_obj(
                        b_obj['template'], b_obj['x'], b_obj['y'], b_obj['z'], b_obj['angle'],
                        layer='Bridges', owner='PlyrCivilian/teamPlyrCivilian', scale=b_obj['scale'],
                        extra=[('objectIndestructible', 0, 1)],
                    ))
                    built += 1
                    ok_msg = b_msg
                else:
                    skip_msg = b_msg
            if built == 0:
                ok = False
                msg = skip_msg
            else:
                terrain_changed = True
                if built == len(segs):
                    msg = ok_msg if built == 1 else f'Built {built} mirrored bridges.'
                else:
                    msg = f'Built {built}/{len(segs)} bridges ({len(segs) - built} mirrored skipped: {skip_msg})'

        elif action == 'draw_road':
            style = str(params.get('style') or 'paved')
            mir_paths = _extract_mirrored_polylines(sess, params, mirror, n_players)
            auto_sm = params.get('smoothing') is None
            label = f'Draw {style.title()} Road'
            laid_paths = 0
            ok_m = ''
            skip_m = 'Drag or chain points to draw a road.'
            for path_pts in mir_paths:
                r_ok, r_msg = _do_draw_road(sess, path_pts, style=style, auto_smooth=auto_sm)
                if r_ok:
                    laid_paths += 1
                    ok_m = r_msg
                else:
                    skip_m = r_msg
            if laid_paths == 0:
                ok = False
                msg = skip_m
            elif laid_paths == 1:
                msg = ok_m
            else:
                msg = f'Laid {laid_paths} mirrored {style} roads.'

        elif action == 'set_water_level':
            if sess.below:
                raise ValueError('Global Water Level is Surface only (Underground halls use dry stone floors and chasms).')
            enabled = bool(params.get('enabled', True))
            lvl = float(params.get('level', 35.0)) if enabled else None
            label = f'Water Level → {round(lvl, 1)}u' if enabled else 'Drain Water Plane'
            sess.water_level = lvl
            sess.has_water = enabled
            water_changed = True
            terrain_changed = True
            changed_all = np.ones(sess.z.shape, dtype=bool)
            sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed_all, sess.water_level, sess.below, sess.x, sess.y)
            _cull_invalid_vegetation_and_reseat(sess, changed_all)
            msg = f'Water level set to {round(lvl, 1)}u.' if enabled else 'Drained global water plane.'

        # -------------------- PHASE 3: MOVE ISLAND, CAVERNS, BIOME (BRUSH + GLOBAL), ATMOSPHERE --------------------
        elif action == 'move_island':
            if sess.below:
                raise ValueError('Move Island is for Surface maps with water (use Move Room in Underground Cavern Sculptor).')
            src = _uv_to_world(sess, params['u0'], params['v0'])
            dst = _uv_to_world(sess, params['u1'], params['v1'])
            label = 'Move Island'
            old_z = sess.z.copy()
            new_z, new_lbl, new_objs, m_msg = st.move_island(
                sess.z, sess.labels, sess.imp_ov, sess.x, sess.y, sess.border,
                src, dst, sess.water_level, sess.objects,
            )
            if new_z is sess.z:
                ok = False
                msg = m_msg
            else:
                sess.z, sess.labels, sess.objects = new_z, new_lbl, new_objs
                for gid, g in sess.scene_groups.items():
                    g_objs = [o for o in sess.objects if _object_group(o) == gid]
                    if g_objs:
                        g['cx'] = float(sum(float(o['x']) for o in g_objs) / len(g_objs))
                        g['cy'] = float(sum(float(o['y']) for o in g_objs) / len(g_objs))
                ch_isl = np.abs(sess.z - old_z) > 0.4
                wl_f = float(sess.water_level) if sess.water_level is not None else 0.0
                retex = ch_isl & ((sess.z < wl_f + 4.8) | (old_z > wl_f + 0.5) & (sess.z < wl_f + 0.5))
                if retex.any():
                    sess.labels = st.auto_retexture_changed(
                        sess.labels, sess.palette, sess.z, retex, sess.water_level, sess.below, sess.x, sess.y,
                    )
                if ch_isl.any():
                    _cull_invalid_vegetation_and_reseat(sess, ch_isl)
                terrain_changed = True
                msg = m_msg

        elif action == 'cavern_sculpt':
            if not sess.below:
                raise ValueError('Underground Cavern Sculptor is for Underground realms (use Sculpt & Stamps on Surface maps).')
            mode = str(params.get('mode') or 'carve_hall')
            raw_poly = params.get('points')
            poly_pts = None
            if raw_poly and len(raw_poly) >= 2:
                poly_pts = [_uv_to_world(sess, p['u'], p['v']) for p in raw_poly]
                sm = float(params.get('smoothing', 0.0) or 0.0)
                if sm > 0.01 and len(poly_pts) >= 3:
                    poly_pts = st.smooth_polyline(poly_pts, sm)
                a, b = poly_pts[0], poly_pts[-1]
            else:
                a = _uv_to_world(sess, params['u'], params['v'])
                b = _uv_to_world(sess, params['u1'], params['v1']) if params.get('u1') is not None else None
            radius = float(params.get('radius', 220.0))
            label = f'Cavern: {mode.replace("_", " ").title()}'
            old_z = sess.z.copy()
            new_z, new_lbl, new_objs, c_msg = st.apply_cavern_sculpt(
                sess.z, sess.labels, sess.imp_ov, sess.x, sess.y, sess.border,
                mode, a, b, radius, sess.objects, palette=sess.palette, points=poly_pts,
            )
            if new_z is sess.z:
                ok = False
                msg = c_msg
            else:
                sess.z, sess.labels, sess.objects = new_z, new_lbl, new_objs
                ch_cav = np.abs(sess.z - old_z) > 1.0
                if ch_cav.any():
                    imp_now = _effective_impassable(sess)
                    kept = []
                    for o in sess.objects:
                        k = _classify_template(o['template'])
                        if k in ('tree', 'shrub', 'rock', 'prop', 'farm'):
                            rr, cc = sess.cell(float(o['x']), float(o['y']))
                            if ch_cav[rr, cc] and imp_now[rr, cc]:
                                continue
                        kept.append(o)
                    sess.objects = kept
                terrain_changed = True
                msg = c_msg

        elif action == 'biome_brush':
            raw_pts = params.get('points') or [{'u': params.get('u', 0.5), 'v': params.get('v', 0.5)}]
            radius = float(params.get('radius', 240.0))
            region_id = str(params.get('region') or 'rohan')
            world_pts = [_uv_to_world(sess, p['u'], p['v']) for p in raw_pts]
            mir_paths = []
            if world_pts:
                first_m = mirror_points(world_pts[0][0], world_pts[0][1], 0.0, mirror, sess.ex, sess.ey, n_players)
                mir_paths = [[] for _ in range(len(first_m))]
                for wx_p, wy_p in world_pts:
                    mp = mirror_points(wx_p, wy_p, 0.0, mirror, sess.ex, sess.ey, n_players)
                    for mi in range(min(len(mir_paths), len(mp))):
                        mir_paths[mi].append((mp[mi][0], mp[mi][1]))
            label = f'Biome Brush ({region_id.title()})'
            for path_pts in mir_paths:
                sess.labels, sess.palette = st.paint_biome_textures(
                    sess.labels, sess.palette, sess.z, sess.x, sess.y, path_pts, radius, region_id,
                    sess.water_level, below=sess.below,
                )
            terrain_changed = True
            msg = f'Painted {region_id.title()} biome terrain.'

        elif action == 'set_sound_bed':
            label = 'Sound Bed'
            msg = _do_set_sound_bed(sess, str(params.get('template') or ''))

        elif action == 'add_sound':
            label = 'Sound'
            sx, sy = _uv_to_world(sess, params['u'], params['v'])
            pts = [(px, py) for px, py, _ in mirror_points(sx, sy, 0.0, str(params.get('mirror') or 'off'),
                                                           sess.ex, sess.ey, max(2, len(sess.starts())))]
            msg = _do_add_sound(sess, pts, str(params.get('template') or ''), float(params.get('range') or 0))

        elif action == 'add_waypoints':
            pts = [_uv_to_world(sess, p['u'], p['v']) for p in (params.get('points') or [])]
            kind = 'gollum' if params.get('kind') == 'gollum' else 'custom'
            label = 'Gollum Spawn' if kind == 'gollum' else 'Waypoint'
            msg = _do_add_waypoints(sess, pts, str(params.get('name') or ''), kind, bool(params.get('link', True)))

        elif action == 'add_area':
            pts = [_uv_to_world(sess, p['u'], p['v']) for p in (params.get('points') or [])]
            label = 'Area'
            msg = _do_add_area(sess, pts, str(params.get('name') or ''))

        elif action == 'delete_marker':
            label = 'Remove ' + ('Area' if params.get('kind') == 'area' else 'Waypoint')
            msg = _do_delete_marker(sess, 'area' if params.get('kind') == 'area' else 'waypoint', str(params.get('name') or ''))

        elif action == 'set_lighting':
            label = 'Sun & Light' + (f" ({str(params.get('preset')).title()})" if params.get('preset') else '')
            msg = _do_set_lighting(project, sess, params)

        elif action == 'draw_wall':
            raw = params.get('points') or []
            if len(raw) < 2:
                raise ValueError('Draw the wall\'s line: at least two points.')
            world = [_uv_to_world(sess, p['u'], p['v']) for p in raw]
            per_point = [mirror_points(wx_p, wy_p, 0.0, mirror, sess.ex, sess.ey, n_players) for wx_p, wy_p in world]
            n_copies = min(len(mp) for mp in per_point)
            lines = [[(mp[k][0], mp[k][1]) for mp in per_point] for k in range(n_copies)]
            kind = str(params.get('kind') or 'wall:men')
            label = 'Wall' if kind.startswith('wall:') else 'Fence'
            msg = _do_draw_wall(sess, lines, kind, bool(params.get('gate', True)))

        elif action == 'add_pond':
            raw = params.get('points') or []
            if len(raw) < 3:
                raise ValueError('Draw the pond\'s outline: at least three points.')
            world = [_uv_to_world(sess, p['u'], p['v']) for p in raw]
            per_point = [mirror_points(wx_p, wy_p, 0.0, mirror, sess.ex, sess.ey, n_players) for wx_p, wy_p in world]
            n_copies = min(len(mp) for mp in per_point)
            polys = [[(mp[k][0], mp[k][1]) for mp in per_point] for k in range(n_copies)]
            lvl = params.get('level')
            label = 'Lake / Pond'
            msg = _do_add_pond(project, sess, polys, float(params.get('depth', 28.0)),
                               float(lvl) if lvl not in (None, '', 'auto') else None)
            terrain_changed = True

        elif action == 'paint_texture':
            raw_pts = params.get('points') or [{'u': params.get('u', 0.5), 'v': params.get('v', 0.5)}]
            radius = float(params.get('radius', 160.0))
            name = str(params.get('texture') or '')
            if name not in sess.palette and name.lower() not in {t['name'].lower() for t in terrain_texture_list()}:
                raise ValueError(f'The game has no ground texture called {name}.')
            if name not in sess.palette:      # the game's own spelling
                name = next(t['name'] for t in terrain_texture_list() if t['name'].lower() == name.lower())
            only = str(params.get('only') or '') or None
            edge = 'hard' if params.get('edge') == 'hard' else 'soft'
            world_pts = [_uv_to_world(sess, p['u'], p['v']) for p in raw_pts]
            paths = []
            if world_pts:
                first_m = mirror_points(world_pts[0][0], world_pts[0][1], 0.0, mirror, sess.ex, sess.ey, n_players)
                paths = [[] for _ in range(len(first_m))]
                for wx_p, wy_p in world_pts:
                    mp = mirror_points(wx_p, wy_p, 0.0, mirror, sess.ex, sess.ey, n_players)
                    for mi in range(min(len(paths), len(mp))):
                        paths[mi].append((mp[mi][0], mp[mi][1]))
            label = f'Paint {name}'
            painted = 0
            for path_pts in paths:
                sess.labels, sess.palette, n_cells = st.paint_texture(
                    sess.labels, sess.palette, sess.z, sess.x, sess.y, path_pts, radius, name, edge=edge, only=only,
                    seed=edit_seed % 9973)
                painted += n_cells
            if not painted:
                raise ValueError('Nothing to paint there (only steep cliffs, which keep their cliff texture'
                                 + (f', or no {only} under the brush' if only else '') + ').')
            terrain_changed = True
            msg = f'Painted {name} on {painted} ground cells.'

        elif action == 'set_global_biome':
            region_id = str(params.get('region') or 'rohan')
            restyle = bool(params.get('restyle_scenery', True))
            label = f'Global Biome → {region_id.title()}'
            ok, msg = _do_set_global_biome(project, sess, region_id, restyle_scenery=restyle, seed=edit_seed)
            if ok:
                terrain_changed = True

        elif action == 'set_atmosphere':
            mood = str(params.get('atmosphere') or 'clear')
            label = f'Atmosphere → {mood.title()}'
            ok, msg = _do_set_atmosphere(project, sess, mood)

        else:
            raise ValueError(f'Unknown Studio Editor action: {action}')

        return ok, msg, label, terrain_changed, water_changed
    finally:
        _UID_CTX.rng = prev_rng


def _record_history_entry(sess: EditorSession, action: str, params: dict, label: str, summary: str,
                          raw_png: bytes | None = None):
    """Append a chronological edit entry with its post-edit snapshot (folding oldest if > MAX_UNDO)."""
    entry = {
        'id': sess.next_entry_id,
        'action': action,
        'params': copy.deepcopy(params),
        'label': label,
        'summary': summary,
        'time': time.strftime('%H:%M:%S'),
        'snap': sess.snapshot(label),
    }
    if raw_png is not None:
        entry['raw_png'] = raw_png
    sess.next_entry_id += 1
    sess.history.append(entry)
    if len(sess.history) > MAX_UNDO:
        dropped = sess.history.pop(0)
        sess.history_base = dropped['snap']
    sess.redo_entries.clear()


def apply_action(project_id: str, project: dict, action: str, params: dict) -> dict:
    """Execute one Studio Editor action, maintain chronological history + selective revert, and commit."""
    sess = _ensure_session(project_id, project)

    with sess.lock:
        if action == 'undo':
            if not sess.history:
                sess.last_message = 'Nothing to undo.'
                return state_payload(project_id, project)
            popped = sess.history.pop()
            sess.redo_entries.append(popped)
            prev_snap = sess.history[-1]['snap'] if sess.history else (sess.history_base or sess.baseline)
            if prev_snap is not None:
                sess.restore(prev_snap)
            sess.last_message = f"Undid: {popped['label']}"
            _sync_result_and_commit(project, sess, terrain_changed=True, water_changed=True, restore_chunks=True)
            return state_payload(project_id, project)

        if action == 'redo':
            if not sess.redo_entries:
                sess.last_message = 'Nothing to redo.'
                return state_payload(project_id, project)
            entry = sess.redo_entries.pop()
            sess.history.append(entry)
            sess.restore(entry['snap'])
            sess.last_message = f"Redid: {entry['label']}"
            _sync_result_and_commit(project, sess, terrain_changed=True, water_changed=True, restore_chunks=True)
            return state_payload(project_id, project)

        if action == 'reset_all':
            if sess.baseline is None:
                return state_payload(project_id, project)
            sess.restore(sess.baseline)
            sess.history.clear()
            sess.redo_entries.clear()
            sess.history_base = sess.baseline
            sess.edit_count = 0
            sess.last_message = 'Restored map to its original pre-edit state.'
            _sync_result_and_commit(project, sess, terrain_changed=True, water_changed=True, restore_chunks=True)
            return state_payload(project_id, project)

        if action == 'revert_edit':
            entry_id = int(params.get('entry_id') or 0)
            idx = next((i for i, e in enumerate(sess.history) if e['id'] == entry_id), None)
            if idx is None:
                raise ValueError('Edit entry not found in history.')
            target = sess.history[idx]
            removed_label = target['label']

            # Fast path: reverting the most recent edit needs zero replay
            if idx == len(sess.history) - 1:
                sess.history.pop()
                sess.redo_entries.clear()
                prev_snap = sess.history[-1]['snap'] if sess.history else (sess.history_base or sess.baseline)
                if prev_snap is not None:
                    sess.restore(prev_snap)
                sess.last_message = f'Reverted edit: {removed_label}'
                _sync_result_and_commit(project, sess, terrain_changed=True, water_changed=True, restore_chunks=True)
                return state_payload(project_id, project)

            # Selective replay: restore snapshot before `idx`, then replay entries idx+1..N cleanly!
            prev_snap = sess.history[idx - 1]['snap'] if idx > 0 else (sess.history_base or sess.baseline)
            prefix = sess.history[:idx]
            tail = sess.history[idx + 1:]
            if prev_snap is not None:
                sess.restore(prev_snap)
                _restore_chunk_bytes(project['result'].map, 'GlobalLighting', sess.lighting_bytes, default_version=3)
                _restore_chunk_bytes(project['result'].map, 'StandingWaterAreas', sess.water_chunk_bytes, default_version=2)
            new_history = list(prefix)
            skipped = 0
            for ent in tail:
                try:
                    if ent['action'] == '__heightmap_import__' and ent.get('raw_png') is not None:
                        sess.z = st.import_heightmap_png(sess.z, sess.border, ent['raw_png'])
                        ch_all = np.ones(sess.z.shape, dtype=bool)
                        sess.labels = st.auto_retexture_changed(
                            sess.labels, sess.palette, sess.z, ch_all, sess.water_level, sess.below, sess.x, sess.y,
                        )
                        _cull_invalid_vegetation_and_reseat(sess, ch_all)
                        replayed_ok = True
                    else:
                        replayed_ok, _m, _l, _tc, _wc = _execute_edit(project, sess, ent['action'], copy.deepcopy(ent['params']))
                        if replayed_ok and _wc:
                            _write_water_level(project['result'].map, sess.water_level if sess.has_water else None)
                            sess.water_chunk_bytes = _chunk_bytes(project['result'].map, 'StandingWaterAreas')
                    if replayed_ok:
                        ent_copy = dict(ent)
                        ent_copy['snap'] = sess.snapshot(ent['label'])
                        new_history.append(ent_copy)
                    else:
                        skipped += 1
                except Exception:
                    skipped += 1
            sess.history = new_history
            sess.redo_entries.clear()
            skip_note = f' ({skipped} dependent edit{"s" if skipped != 1 else ""} skipped)' if skipped else ''
            sess.last_message = f'Reverted edit: {removed_label}{skip_note}'
            _sync_result_and_commit(project, sess, terrain_changed=True, water_changed=True, restore_chunks=True)
            return state_payload(project_id, project)

        # Normal edit action: stamp deterministic seed so future selective replays match identically
        call_params = copy.deepcopy(params or {})
        if '_seed' not in call_params:
            call_params['_seed'] = int(101 + sess.next_entry_id * 7919 + sess.rev * 31)
        pre_snap = sess.snapshot('pre')
        try:
            ok, msg, label, terrain_changed, water_changed = _execute_edit(project, sess, action, call_params)
        except Exception:
            sess.restore(pre_snap)
            _restore_chunk_bytes(project['result'].map, 'GlobalLighting', sess.lighting_bytes, default_version=3)
            _restore_chunk_bytes(project['result'].map, 'StandingWaterAreas', sess.water_chunk_bytes, default_version=2)
            raise

        if ok:
            if water_changed:
                _write_water_level(project['result'].map, sess.water_level if sess.has_water else None)
                sess.water_chunk_bytes = _chunk_bytes(project['result'].map, 'StandingWaterAreas')
            sess.edit_count += 1
            sess.last_message = msg
            _record_history_entry(sess, action, call_params, label, msg)
            _sync_result_and_commit(project, sess, terrain_changed=terrain_changed, water_changed=False)
        else:
            sess.restore(pre_snap)
            _restore_chunk_bytes(project['result'].map, 'GlobalLighting', sess.lighting_bytes, default_version=3)
            _restore_chunk_bytes(project['result'].map, 'StandingWaterAreas', sess.water_chunk_bytes, default_version=2)
            sess.last_message = msg

        return state_payload(project_id, project)


def export_heightmap(project_id: str, project: dict) -> bytes:
    sess = _ensure_session(project_id, project)
    with sess.lock:
        return st.export_heightmap_png(sess.z, sess.border)


def import_heightmap(project_id: str, project: dict, png_bytes: bytes) -> dict:
    sess = _ensure_session(project_id, project)
    with sess.lock:
        sess.z = st.import_heightmap_png(sess.z, sess.border, png_bytes)
        changed = np.ones(sess.z.shape, dtype=bool)
        sess.labels = st.auto_retexture_changed(sess.labels, sess.palette, sess.z, changed, sess.water_level, sess.below, sess.x, sess.y)
        _cull_invalid_vegetation_and_reseat(sess, changed)
        sess.edit_count += 1
        sess.last_message = 'Imported custom heightmap PNG.'
        _record_history_entry(sess, '__heightmap_import__', {}, 'Import Heightmap PNG', sess.last_message, raw_png=png_bytes)
        _sync_result_and_commit(project, sess, terrain_changed=True, water_changed=False)
        return state_payload(project_id, project)


def compare_original(project_id: str, project: dict) -> dict:
    """Compare current edited state against original baseline metrics."""
    sess = _ensure_session(project_id, project)
    with sess.lock:
        cur = _quick_metrics(sess)
        orig = sess.baseline_metrics or cur
        return {
            'original': orig,
            'current': cur,
            'deltas': {
                'infantry_sec': cur['infantry_sec'] - orig['infantry_sec'],
                'cavalry_sec': cur['cavalry_sec'] - orig['cavalry_sec'],
                'trees': cur['trees'] - orig['trees'],
                'shrubs': cur['shrubs'] - orig['shrubs'],
                'sites': cur['sites'] - orig['sites'],
                'lairs': cur['lairs'] - orig['lairs'],
                'farms': cur['farms'] - orig['farms'],
                'bridges': cur['bridges'] - orig['bridges'],
                'buildable_pct': round((cur['start_buildable'] - orig['start_buildable']) * 100),
            },
        }


def clone_variant_result(project_id: str, project: dict, new_title: str | None = None):
    """Clone the current edited map into a fresh independent GenerationResult + scratch dir."""
    from mapworkshop.formats.map import Map
    from mapworkshop.mapkit import blank

    sess = _ensure_session(project_id, project)
    wait_preview(project)
    with sess.lock:
        src = project['result']
        raw_bytes = src.map.encode()
        cloned_map = Map(raw_bytes)
        title = (new_title or '').strip() or f'{src.title} Variant'
        blank.set_world(cloned_map, mapName=title)

        cloned = copy.copy(src)
        cloned.map = cloned_map
        cloned.title = title
        if getattr(src, 'profile', None) is not None:
            cloned.profile = copy.copy(src.profile)
            if getattr(src.profile, 'weights', None) is not None:
                cloned.profile.weights = dict(src.profile.weights)
        cloned.starts = list(src.starts)
        cloned.placed_lairs = list(src.placed_lairs)
        cloned.placed_sites = list(src.placed_sites)
        cloned.farms = list(src.farms)
        cloned.places = list(src.places)
        cloned.fords = list(src.fords)
        cloned.roads = copy.deepcopy(getattr(src, 'roads', {}))
        cloned.editor_scenes = copy.deepcopy(getattr(src, 'editor_scenes', {}))
        cloned.features = copy.deepcopy(src.features)
        cloned.checks = copy.deepcopy(src.checks)
        cloned.vegetation = copy.deepcopy(src.vegetation)
        cloned.warnings = list(src.warnings)
        cloned.preview_image = src.preview_image.copy()
        cloned.minimap_image = src.minimap_image.copy()
        if getattr(src, 'schematic_image', None) is not None:
            cloned.schematic_image = src.schematic_image.copy()
        return cloned
