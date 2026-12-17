"""Authentic BFME2 3D W3D asset & multi-piece scene diorama previewer for Studio Editor.

Reads the player's own installed BFME2 .BIG archives read-only via mapworkshop's
GameAssets + ModelCache, returning compact base64 binary vertex/index buffers and
cached PNG textures so Three.js can render any selected bridge, port, lair, tower,
prop, tree, rock, or multi-piece curated scene in real 3D before placement or while
inspecting/moving an object on the map.
"""
from __future__ import annotations

import base64
import io
import math
import re
import threading
from functools import lru_cache

import numpy as np
from PIL import Image

_INIT_LOCK = threading.Lock()
_ASSETS = None
_MODELS = None
_INIT_ERROR: str | None = None

_SAFE_TEX = re.compile(r'^[A-Za-z0-9_.-]{1,120}$')

# Visible retail proxies for invisible WorldBuilder/gameplay marker templates
_MARKER_PROXY = {
    'farmtemplate': 'GondorFarm',
    'fortress': 'MenFortress',
    'player_start': 'MenFortress',
}


def _ensure_assets():
    """Lazily open GameAssets.shared() + ModelCache once per process."""
    global _ASSETS, _MODELS, _INIT_ERROR
    if _ASSETS is not None:
        return _ASSETS, _MODELS
    with _INIT_LOCK:
        if _ASSETS is not None:
            return _ASSETS, _MODELS
        try:
            from mapworkshop.assets.library import GameAssets
            from mapworkshop.assets.models import ModelCache
            _ASSETS = GameAssets.shared()
            _MODELS = ModelCache(_ASSETS)
            _INIT_ERROR = None
        except Exception as err:
            _INIT_ERROR = str(err)
            return None, None
    return _ASSETS, _MODELS


def _resolve_proxy_template(template: str) -> str:
    tpl = str(template or '').strip()
    low = tpl.lower()
    if re.fullmatch(r'player_\d+_start', low):
        return 'MenFortress'
    return _MARKER_PROXY.get(low, tpl)


def _b64_f32(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype='<f4').tobytes()).decode('ascii')


def _b64_u32(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype='<u4').tobytes()).decode('ascii')


@lru_cache(maxsize=384)
def model_payload(template: str) -> dict:
    """Extract a BFME2 template's real W3D mesh parts as compact base64 geometry + texture refs."""
    raw_tpl = str(template or '').strip()
    if not raw_tpl:
        return {'ok': False, 'template': '', 'reason': 'No template specified'}
    tpl = _resolve_proxy_template(raw_tpl)

    assets, mc = _ensure_assets()
    if assets is None or mc is None:
        return {'ok': False, 'template': raw_tpl, 'proxy': tpl, 'reason': _INIT_ERROR or 'Game assets unavailable'}

    try:
        tm = assets.template_model(tpl)
    except Exception as err:
        return {'ok': False, 'template': raw_tpl, 'proxy': tpl, 'reason': f'Template lookup failed: {err}'}

    if not tm or not tm.get('model'):
        return {'ok': False, 'template': raw_tpl, 'proxy': tpl, 'reason': f'No 3D model defined for {tpl}'}

    try:
        mdl = mc.load(tm['model'])
    except Exception as err:
        return {'ok': False, 'template': raw_tpl, 'proxy': tpl, 'reason': f'W3D parse failed: {err}'}

    if not mdl or not mdl.get('parts'):
        return {'ok': False, 'template': raw_tpl, 'proxy': tpl, 'reason': f'Empty W3D mesh for {tpl}'}

    scale = float(tm.get('scale') or 1.0)
    is_tree = bool(tm.get('tree'))
    is_snow = 'snow' in tpl.lower()
    tm_tex = str(tm.get('texture') or '').strip()

    parts_out = []
    total_tris = 0
    bmin = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    bmax = np.array([-1e9, -1e9, -1e9], dtype=np.float64)

    for p in mdl['parts']:
        pos = np.asarray(p['positions'], dtype=np.float32)
        idx = np.asarray(p['indices'], dtype=np.uint32).reshape(-1)
        if pos.size == 0 or idx.size == 0:
            continue
        if p.get('camera'):
            # Camera-oriented sprite particles/glows look odd as static planes; keep only if no solid parts exist later
            pivot = np.asarray(p.get('pivot', (0.0, 0.0, 0.0)), dtype=np.float32)
            pos = pos + pivot

        # Skip helper/bounding boxes that some W3D models leave unhidden
        pname = str(p.get('name') or '').lower()
        if any(tok in pname for tok in ('obb', 'aabox', 'bound', 'hit', 'pick', 'collision', 'muzzle')):
            continue

        nrm = np.asarray(p['normals'], dtype=np.float32)
        if nrm.shape != pos.shape:
            nrm = np.zeros_like(pos, dtype=np.float32)
        uv = np.asarray(p['uv'], dtype=np.float32)
        if len(uv) != len(pos):
            uv = np.zeros((len(pos), 2), dtype=np.float32)

        # W3DTreeDraw and Snow templates replace the mesh's own texture; regular structures keep their own diffuse texture.
        part_tex = str(p.get('texture') or '').strip()
        if is_tree and tm_tex:
            tex = tm_tex
        elif is_snow and tm_tex:
            tex = tm_tex
        else:
            tex = part_tex or tm_tex

        # Clean texture basename for safe URL serving
        tex_clean = tex.replace('\\', '/').rsplit('/', 1)[-1] if tex else ''
        if tex_clean and not _SAFE_TEX.fullmatch(tex_clean):
            tex_clean = ''

        mat = p.get('material') or {}
        diff = mat.get('diffuse') or (1.0, 1.0, 1.0)
        opacity = float(mat.get('opacity', 1.0))

        bmin = np.minimum(bmin, pos.min(axis=0))
        bmax = np.maximum(bmax, pos.max(axis=0))
        tris = len(idx) // 3
        total_tris += tris

        parts_out.append({
            'name': pname,
            'vcount': int(len(pos)),
            'tcount': int(tris),
            'positions': _b64_f32(pos),
            'normals': _b64_f32(nrm),
            'uv': _b64_f32(uv),
            'indices': _b64_u32(idx),
            'texture': tex_clean,
            'mode': str(p.get('mode') or 'opaque'),
            'two_sided': bool(p.get('two_sided')) or is_tree or (str(p.get('mode')) == 'alphatest'),
            'diffuse': [round(float(c), 3) for c in diff[:3]],
            'opacity': round(opacity, 3),
        })

    if not parts_out:
        return {'ok': False, 'template': raw_tpl, 'proxy': tpl, 'reason': f'No renderable geometry in {tpl}'}

    return {
        'ok': True,
        'template': raw_tpl,
        'proxy': tpl,
        'model': str(tm['model']),
        'scale': round(scale, 4),
        'tree': is_tree,
        'triangles': int(total_tris),
        'bounds': [
            [round(float(v), 2) for v in bmin.tolist()],
            [round(float(v), 2) for v in bmax.tolist()],
        ],
        'parts': parts_out,
    }


@lru_cache(maxsize=384)
def texture_png(name: str) -> bytes | None:
    """Decode a BFME2 texture (.dds/.tga/.jpg) from the game's BIG archives into PNG bytes."""
    clean = str(name or '').strip()
    if not clean or not _SAFE_TEX.fullmatch(clean) or '..' in clean:
        return None
    assets, _ = _ensure_assets()
    if assets is None:
        return None
    try:
        rgba = assets.image(clean)
    except Exception:
        return None
    if rgba is None:
        return None
    im = Image.fromarray(rgba, mode='RGBA')
    max_side = 512
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def _prioritize_scene_pieces(items: list[dict], max_pieces: int = 34) -> list[dict]:
    """Keep the most visually prominent structures/trees/rocks first when a scene has many tiny grass tufts."""
    if len(items) <= max_pieces:
        return items

    def _score(it):
        tl = str(it['template']).lower()
        if any(w in tl for w in ('grass', 'fern', 'flower', 'ripple', 'decal', 'footprint', 'bush', 'shrub')):
            return 1
        if any(w in tl for w in ('house', 'building', 'tower', 'mill', 'bridge', 'tent', 'ruin', 'statue', 'wall', 'gate', 'dock', 'pier', 'ship', 'farm')):
            return 4
        if any(w in tl for w in ('tree', 'rock', 'cart', 'wagon', 'camp', 'fire', 'fence', 'barricade')):
            return 3
        return 2

    ranked = sorted(enumerate(items), key=lambda pair: (-_score(pair[1]), pair[0]))
    chosen_idx = sorted(i for i, _ in ranked[:max_pieces])
    return [items[i] for i in chosen_idx]


def scene_diorama_payload(label: str, items: list[dict], radius: float = 120.0) -> dict:
    """Build a multi-piece 3D diorama payload for either a Curated Scene or a placed Scene Group."""
    if not items:
        return {'ok': False, 'label': label, 'reason': 'Scene has no pieces'}

    picked = _prioritize_scene_pieces(items, max_pieces=34)
    models: dict[str, dict] = {}
    pieces_out = []
    total_tris = 0

    for it in picked:
        tpl = str(it['template'])
        if tpl not in models:
            mp = model_payload(tpl)
            models[tpl] = mp
        mp = models[tpl]
        if not mp.get('ok'):
            continue
        sc = float(it.get('scale') or 1.0)
        pieces_out.append({
            'template': tpl,
            'x': round(float(it.get('x', 0.0)), 2),
            'y': round(float(it.get('y', 0.0)), 2),
            'z': round(float(it.get('z', 0.0)), 2),
            'angle': round(float(it.get('angle', 0.0)), 4),
            'scale': round(sc, 3),
        })
        total_tris += int(mp.get('triangles', 0))

    usable_models = {k: v for k, v in models.items() if v.get('ok')}
    if not pieces_out or not usable_models:
        return {'ok': False, 'label': label, 'reason': 'No 3D models available for this scene'}

    return {
        'ok': True,
        'kind': 'diorama',
        'label': label,
        'radius': round(float(radius), 1),
        'total_pieces': len(items),
        'shown_pieces': len(pieces_out),
        'triangles': total_tris,
        'pieces': pieces_out,
        'models': usable_models,
    }
