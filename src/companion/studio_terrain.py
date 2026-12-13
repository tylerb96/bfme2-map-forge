"""Terrain sculpting, landform stamping, bridges, roads, island & cavern relocation,
biome painting, and heightmap I/O for the Forged Maps Studio Editor.

Pure NumPy height/label/mask transforms operating on a working copy of a BFME2 map.
All world coordinates are in BFME2 game units (1 cell = 10.0 world units) with
playable origin (0, 0) at bottom-left (south-west), matching Map / HeightMapData.
"""
import io
import math
import numpy as np
from PIL import Image

from companion.generation import fastflood, fastnoise

CELL = 10.0
MIN_Z = 2.0
MAX_Z = 2400.0
IMPASSABLE_SLOPE = 0.95
CLIFF_SLOPE = 0.80              # texturing.CLIFF_SLOPE
MAX_BUILD_SLOPE = 0.55          # terrain.MAX_BUILD_SLOPE
DEEP_WATER = 6.0
UNDERGROUND_FLOOR = 500.0
UNDERGROUND_WALL = 570.0
UNDERGROUND_CHASM = 200.0


def world_coords(h: int, w: int, border: int):
    """2D arrays (x, y) of world-unit coordinates for every cell in (h, w)."""
    xs = (np.arange(w, dtype=np.float32) - border) * CELL
    ys = (np.arange(h, dtype=np.float32) - border) * CELL
    return np.meshgrid(xs, ys)


def slope_of(z: np.ndarray) -> np.ndarray:
    dy, dx = np.gradient(z.astype(np.float32), CELL)
    return np.hypot(dx, dy)


def _protect_mask(x: np.ndarray, y: np.ndarray, starts, protect_bases: bool, radius: float = 340.0):
    """Smooth 0..1 weight that is 0 inside fortress start yards when protect_bases is True."""
    if not protect_bases or not starts:
        return None
    w = np.ones(x.shape, dtype=np.float32)
    inner = radius * 0.72
    span = max(1.0, radius - inner)
    for sx, sy in starts:
        d = np.hypot(x - sx, y - sy)
        m = np.clip((d - inner) / span, 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        w = np.minimum(w, m)
    return w


def _smoothstep(edge0: float, edge1: float, val: np.ndarray) -> np.ndarray:
    t = np.clip((val - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def local_thermal_erosion(z: np.ndarray, mask: np.ndarray, iterations: int = 4, talus: float = 11.5) -> np.ndarray:
    """Fast local thermal relaxation inside `mask` so stamped landforms settle naturally."""
    out = z.copy()
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return out
    r0, r1 = max(1, int(ys.min()) - 2), min(z.shape[0] - 1, int(ys.max()) + 3)
    c0, c1 = max(1, int(xs.min()) - 2), min(z.shape[1] - 1, int(xs.max()) + 3)
    sub = out[r0 - 1:r1 + 1, c0 - 1:c1 + 1]
    sub_mask = mask[r0:r1, c0:c1]
    for _ in range(iterations):
        cur = sub[1:-1, 1:-1]
        nb = (
            sub[:-2, 1:-1] + sub[2:, 1:-1] + sub[1:-1, :-2] + sub[1:-1, 2:]
            + 0.5 * (sub[:-2, :-2] + sub[:-2, 2:] + sub[2:, :-2] + sub[2:, 2:])
        ) / 6.0
        diff = cur - nb
        excess = np.where(np.abs(diff) > talus, np.sign(diff) * (np.abs(diff) - talus) * 0.36, 0.0)
        sub[1:-1, 1:-1] = np.where(sub_mask, cur - excess, cur)
    out[r0 - 1:r1 + 1, c0 - 1:c1 + 1] = sub
    return np.clip(out, MIN_Z, MAX_Z)


def _wobble(dx: np.ndarray, dy: np.ndarray, seed: int) -> np.ndarray:
    """Organic directional wobble matching terrain._wobble so pads never look like stamped discs."""
    rng = np.random.default_rng(seed & 0x7FFFFFFF)
    ang = np.arctan2(dy, dx)
    w = np.zeros_like(ang, dtype=np.float32)
    for k, amp in ((2, 0.35), (3, 0.30), (5, 0.20)):
        ph = float(rng.uniform(0.0, 2.0 * math.pi))
        w += amp * np.cos(k * ang + ph)
    return w


def water_distance(z: np.ndarray, water_level: float | None, below: bool = False) -> np.ndarray:
    """Distance in BFME2 world units from every cell to the nearest water cell (1e6 if dry)."""
    if water_level is None or below:
        return np.full(z.shape, 1e6, dtype=np.float32)
    wet = z < (float(water_level) + 0.5)
    if not wet.any():
        return np.full(z.shape, 1e6, dtype=np.float32)
    from mapworkshop.mapkit.relief import distance_to
    return (distance_to(wet) * CELL).astype(np.float32)


def flatten_pad(z: np.ndarray, x: np.ndarray, y: np.ndarray, cx: float, cy: float,
                flat_r: float, blend_r: float, target_z: float | None = None,
                imp_ov: np.ndarray | None = None,
                water_level: float | None = None, below: bool = False) -> tuple[np.ndarray, float, np.ndarray]:
    """Generator-grade organic pad leveling (matching generation/terrain.py:flatten_pad):
    - Directionally wobbled outline so pads blend naturally into hillsides instead of round shelves.
    - Never fills or dams water: banks within 60u of water ease smoothly back to their real height.
    Returns (new_z, target_z, changed_mask).
    """
    out = z.astype(np.float32).copy()
    dx = x - cx
    dy = y - cy
    d = np.hypot(dx, dy)
    patch_mask = d <= (blend_r * 1.15)
    if not patch_mask.any():
        return out, float(np.median(out)), patch_mask

    ys, xs = np.nonzero(patch_mask)
    r0, r1 = int(ys.min()), int(ys.max()) + 1
    c0, c1 = int(xs.min()), int(xs.max()) + 1
    sub_z = out[r0:r1, c0:c1]
    sub_d = d[r0:r1, c0:c1]
    sub_dx = dx[r0:r1, c0:c1]
    sub_dy = dy[r0:r1, c0:c1]

    if target_z is None:
        core = sub_z[sub_d < max(flat_r * 0.6, 40.0)]
        target_z = float(np.median(core)) if core.size else float(np.median(sub_z))
    if water_level is not None and not below:
        target_z = max(float(target_z), float(water_level) + 2.5)

    shape = _wobble(sub_dx, sub_dy, int(abs(cx * 7.3 + cy * 13.1)))
    reach = sub_d - ((blend_r - flat_r) * 0.5 + flat_r * 0.15) * np.clip(shape, -1.0, 1.0) * _smoothstep(flat_r * 0.7, flat_r, sub_d)
    wgt = 1.0 - _smoothstep(flat_r, blend_r, reach)
    wgt = wgt * (1.0 - 0.30 * _smoothstep(flat_r * 0.75, flat_r * 1.1, sub_d) * (shape * 0.5 + 0.5))

    if water_level is not None and not below:
        wet = sub_z < (float(water_level) + 0.5)
        if wet.any():
            from mapworkshop.mapkit.relief import distance_to
            near_water = distance_to(wet) * CELL
            wgt = wgt * _smoothstep(0.0, 60.0, near_water) * (~wet)

    out[r0:r1, c0:c1] = sub_z * (1.0 - wgt) + float(target_z) * wgt
    changed = np.zeros(z.shape, dtype=bool)
    changed[r0:r1, c0:c1] = wgt > 0.015
    if imp_ov is not None:
        inner = np.zeros(z.shape, dtype=bool)
        inner[r0:r1, c0:c1] = (sub_d <= flat_r * 0.92) & (wgt > 0.45)
        imp_ov[inner] = 0
    return np.clip(out, MIN_Z, MAX_Z), float(target_z), changed


def relax_vacated_pad(z: np.ndarray, x: np.ndarray, y: np.ndarray,
                      cx: float, cy: float, radius: float,
                      water_level: float | None = None, below: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Gently soften a vacated object footprint so moving an outpost/base leaves natural ground."""
    out = z.astype(np.float32).copy()
    r = max(80.0, float(radius))
    d = np.hypot(x - cx, y - cy)
    mask = d <= r
    if not mask.any():
        return out, mask
    if water_level is not None and not below:
        mask = mask & (out >= float(water_level) + 1.5)
    out = local_thermal_erosion(out, mask, iterations=3, talus=6.5)
    return out, mask


def _segment_projection(x: np.ndarray, y: np.ndarray, a: tuple[float, float], b: tuple[float, float]):
    """Returns (t in [0,1], dist_to_segment, along, signed_across, length)."""
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    dx, dy = bx - ax, by - ay
    L = max(1.0, math.hypot(dx, dy))
    ux, uy = dx / L, dy / L
    rx, ry = x - ax, y - ay
    along = rx * ux + ry * uy
    across = -rx * uy + ry * ux
    t = np.clip(along / L, 0.0, 1.0)
    px = ax + dx * t
    py = ay + dy * t
    dist = np.hypot(x - px, y - py)
    return t, dist, along, across, L


# ====================================================================== 1. SCULPT BRUSHES
def apply_sculpt_brush(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                       mode: str, strokes: list[tuple[float, float]], radius: float,
                       strength: float, starts=(), protect_bases: bool = True,
                       water_level: float | None = None, falloff: str = 'soft',
                       target_height: float | None = None, pass_val: int = 1):
    """Apply a ground brush along one or more stroke centers (each mirrored externally).

    Modes: 'raise', 'lower', 'smooth', 'flatten', 'mound', 'carve_water', 'passability'.
    Returns (new_z, changed_mask, created_water_level_or_None).
    """
    out = z.astype(np.float32).copy()
    r = max(25.0, min(900.0, float(radius)))
    s = max(0.05, min(2.0, float(strength)))
    prot = _protect_mask(x, y, starts, protect_bases)
    changed = np.zeros(z.shape, dtype=bool)
    new_water = None

    if not strokes:
        return out, changed, new_water

    # Sample reference height from the very first stroke point for flatten / carve_water
    sx0, sy0 = strokes[0]
    if target_height is None:
        m0 = np.hypot(x - sx0, y - sy0) <= max(30.0, r * 0.35)
        target_height = float(np.median(out[m0])) if m0.any() else float(np.median(out))

    if mode == 'carve_water' and water_level is None:
        # Establish a sensible global water level slightly below surrounding ground
        water_level = max(15.0, float(np.percentile(out, 25)) - 6.0)
        new_water = water_level

    # Combine stroke influence mask (max across all stroke points so drags feel silky & non-spiky)
    accum = np.zeros(z.shape, dtype=np.float32)
    for px, py in strokes:
        d = np.hypot(x - px, y - py)
        if falloff == 'flat':
            w = _smoothstep(r, r * 0.55, d)
        elif falloff == 'sharp':
            w = np.clip(1.0 - d / r, 0.0, 1.0) ** 2.2
        else:
            t = np.clip(1.0 - d / r, 0.0, 1.0)
            w = t * t * (3.0 - 2.0 * t)
        accum = np.maximum(accum, w)

    if prot is not None and mode != 'passability':
        accum = accum * prot

    changed = accum > 0.01
    if not changed.any():
        return out, changed, new_water

    if mode == 'raise':
        out += accum * (46.0 * s)
    elif mode == 'lower':
        out -= accum * (46.0 * s)
    elif mode == 'mound':
        noise = fastnoise.fbm(x, y, scale=max(60.0, r * 0.65), seed=int(abs(sx0 * 7 + sy0 * 13)) % 99991, octaves=3)
        bump = (0.65 + 0.55 * noise) * (34.0 * s)
        out += accum * bump
    elif mode == 'flatten':
        blend = np.clip(accum * min(1.0, 0.85 * s), 0.0, 1.0)
        out = out * (1.0 - blend) + target_height * blend
    elif mode == 'smooth':
        ys, xs = np.nonzero(changed)
        r0, r1 = max(2, int(ys.min()) - 4), min(z.shape[0] - 2, int(ys.max()) + 5)
        c0, c1 = max(2, int(xs.min()) - 4), min(z.shape[1] - 2, int(xs.max()) + 5)
        sub = out[r0 - 2:r1 + 2, c0 - 2:c1 + 2].copy()
        passes = max(2, min(10, int(round(4 * s))))
        for _ in range(passes):
            k = (
                sub[:-2, :-2] + 2 * sub[:-2, 1:-1] + sub[:-2, 2:]
                + 2 * sub[1:-1, :-2] + 4 * sub[1:-1, 1:-1] + 2 * sub[1:-1, 2:]
                + sub[2:, :-2] + 2 * sub[2:, 1:-1] + sub[2:, 2:]
            ) / 16.0
            sub[1:-1, 1:-1] = k
        w_sub = np.clip(accum[r0:r1, c0:c1] * min(1.0, 0.9 * s), 0.0, 1.0)
        out[r0:r1, c0:c1] = out[r0:r1, c0:c1] * (1.0 - w_sub) + sub[2:-2, 2:-2] * w_sub
    elif mode == 'carve_water':
        target_bed = max(MIN_Z, float(water_level) - (16.0 + 14.0 * s))
        blend = np.clip(accum, 0.0, 1.0)
        out = np.minimum(out, out * (1.0 - blend) + target_bed * blend)
    elif mode == 'passability':
        imp_ov[accum > 0.25] = int(pass_val)

    return np.clip(out, MIN_Z, MAX_Z), changed, new_water


# ====================================================================== 2. RAMP, PASS, CHOKE & FORD
def apply_ramp(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
               a: tuple[float, float], b: tuple[float, float], width: float = 130.0):
    """WorldBuilder-style Ramp Tool: grades a guaranteed-walkable incline from A to B."""
    out = z.astype(np.float32).copy()
    w_half = max(40.0, float(width) * 0.5)
    feather = w_half * 0.75
    t, dist, along, across, L = _segment_projection(x, y, a, b)

    # Sample heights cleanly at A and B
    ma = np.hypot(x - a[0], y - a[1]) <= max(30.0, w_half * 0.5)
    mb = np.hypot(x - b[0], y - b[1]) <= max(30.0, w_half * 0.5)
    za = float(np.median(out[ma])) if ma.any() else float(np.median(out))
    zb = float(np.median(out[mb])) if mb.any() else za

    ramp_z = za + (zb - za) * t
    w_deck = _smoothstep(w_half + feather, w_half * 0.8, dist)
    # Keep ends slightly feathered beyond [0, L]
    end_fade = _smoothstep(-feather, 0.0, along) * _smoothstep(L + feather, L, along)
    blend = w_deck * end_fade
    out = out * (1.0 - blend) + ramp_z * blend

    # Clear impassability along the ramp deck itself
    imp_ov[(dist <= w_half * 0.9) & (along >= -20.0) & (along <= L + 20.0)] = -1
    changed = blend > 0.02
    out = local_thermal_erosion(out, changed, iterations=2, talus=9.0)
    return np.clip(out, MIN_Z, MAX_Z), changed


def apply_carve_pass(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                     a: tuple[float, float], b: tuple[float, float], width: float = 160.0):
    """Blast a natural walkable valley pass through hills/mountains from A to B."""
    out = z.astype(np.float32).copy()
    w_half = max(55.0, float(width) * 0.5)
    feather = w_half * 1.1
    t, dist, along, across, L = _segment_projection(x, y, a, b)

    ma = np.hypot(x - a[0], y - a[1]) <= max(45.0, w_half * 0.6)
    mb = np.hypot(x - b[0], y - b[1]) <= max(45.0, w_half * 0.6)
    za = float(np.percentile(out[ma], 35)) if ma.any() else float(np.median(out))
    zb = float(np.percentile(out[mb], 35)) if mb.any() else za

    noise = fastnoise.fbm(x, y, scale=220.0, seed=int(abs(a[0] + b[1])) % 99991, octaves=3)
    wobbled = dist + noise * (w_half * 0.25)
    floor_z = za + (zb - za) * t
    blend = _smoothstep(w_half + feather, w_half * 0.72, wobbled) * _smoothstep(-feather, 0.0, along) * _smoothstep(L + feather, L, along)
    # Only carve downward (don't raise deep water into a bridge; ramp/ford handles that)
    target = np.minimum(out, floor_z)
    out = out * (1.0 - blend) + target * blend
    imp_ov[(wobbled <= w_half * 0.85) & (along >= -20.0) & (along <= L + 20.0)] = 0
    changed = blend > 0.02
    out = local_thermal_erosion(out, changed, iterations=3, talus=10.5)
    return np.clip(out, MIN_Z, MAX_Z), changed


def apply_pinch_choke(z: np.ndarray, x: np.ndarray, y: np.ndarray, a: tuple[float, float],
                      b: tuple[float, float], gap_width: float = 150.0, height: float = 115.0,
                      starts=(), protect_bases: bool = True):
    """Raise twin flanking ridges along A->B, funneling armies through a dramatic corridor."""
    out = z.astype(np.float32).copy()
    prot = _protect_mask(x, y, starts, protect_bases)
    t, dist, along, across, L = _segment_projection(x, y, a, b)
    abs_across = np.abs(across)
    corridor = max(55.0, float(gap_width) * 0.5)
    ridge_center = corridor + 115.0
    ridge_half = 110.0

    noise = fastnoise.fbm(x, y, scale=200.0, seed=int(abs(a[0] * 3 + b[1] * 5)) % 99991, octaves=3)
    ridge = np.exp(-(((abs_across - ridge_center + noise * 32.0) / ridge_half) ** 2))
    along_env = _smoothstep(-40.0, 60.0, along) * _smoothstep(L + 40.0, L - 60.0, along)
    delta = ridge * along_env * (float(height) * (0.85 + 0.35 * noise))
    if prot is not None:
        delta = delta * prot
    out += delta
    changed = delta > 1.0
    out = local_thermal_erosion(out, changed, iterations=3, talus=12.5)
    return np.clip(out, MIN_Z, MAX_Z), changed


def apply_ford_or_channel(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                          a: tuple[float, float], b: tuple[float, float], width: float,
                          water_level: float | None, deepen: bool = False):
    """Raise a walkable shallow ford across water, or deepen a channel to naval-only."""
    out = z.astype(np.float32).copy()
    w_half = max(45.0, float(width) * 0.5)
    feather = w_half * 0.85
    _, dist, along, _, L = _segment_projection(x, y, a, b)
    blend = _smoothstep(w_half + feather, w_half * 0.7, dist) * _smoothstep(-feather, 0.0, along) * _smoothstep(L + feather, L, along)

    wl = float(water_level) if water_level is not None else max(15.0, float(np.percentile(out, 25)) - 4.0)
    new_water = wl if water_level is None else None
    if deepen:
        target = max(MIN_Z, wl - 24.0)
        out = np.minimum(out, out * (1.0 - blend) + target * blend)
    else:
        # Walkable ford: shallow (~3u below water_level), smoothly blending up to banks
        target = max(MIN_Z, wl - 3.2)
        in_water = out < wl + 4.0
        out = np.where(in_water, out * (1.0 - blend) + np.maximum(out, target) * blend, out)
        imp_ov[(dist <= w_half * 0.9) & (along >= -20.0) & (along <= L + 20.0)] = 0
    return np.clip(out, MIN_Z, MAX_Z), (blend > 0.02), new_water


# ====================================================================== 3. LANDFORM STAMPS
LANDFORM_STAMPS = ('canyon', 'hill', 'plateau', 'crater', 'ridge', 'basin', 'lake', 'island', 'dunes', 'pocket')


def apply_landform_stamp(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                         kind: str, cx: float, cy: float, radius: float = 360.0,
                         intensity: float = 1.0, end_pt: tuple[float, float] | None = None,
                         water_level: float | None = None, starts=(),
                         protect_bases: bool = True, seed: int = 101):
    """Integrate a localized landform (Canyon, Hill, Plateau, Crater, Ridge, Basin, Lake, Island, Dunes, Pocket).

    For linear stamps (canyon, ridge, dunes), `end_pt` sets the end of the stroke; otherwise uses angle/radius.
    Returns (new_z, changed_mask, new_water_level_or_None).
    """
    out = z.astype(np.float32).copy()
    r = max(80.0, min(1400.0, float(radius)))
    amp = max(0.25, min(2.2, float(intensity)))
    prot = _protect_mask(x, y, starts, protect_bases)
    new_water = None

    n1 = fastnoise.fbm(x, y, scale=max(90.0, r * 0.45), seed=seed, octaves=4).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(45.0, r * 0.18), seed=seed + 71, octaves=3).astype(np.float32)

    if end_pt is not None and math.hypot(end_pt[0] - cx, end_pt[1] - cy) >= 40.0:
        a_pt, b_pt = (cx, cy), (float(end_pt[0]), float(end_pt[1]))
    else:
        a_pt, b_pt = (cx - r * 0.85, cy), (cx + r * 0.85, cy)

    d_rad = np.hypot(x - cx, y - cy)
    warped_r = d_rad + n1 * (r * 0.22)
    delta = np.zeros(z.shape, dtype=np.float32)
    changed = np.zeros(z.shape, dtype=bool)

    if kind == 'canyon':
        # Deep meandering gorge with dramatic steep walls and flat floor
        _, dist, along, across, L = _segment_projection(x, y, a_pt, b_pt)
        gorge_w = max(70.0, min(r * 0.48, 280.0))
        meander = n1 * (gorge_w * 0.55)
        abs_ac = np.abs(across + meander)
        end_env = _smoothstep(-gorge_w, gorge_w * 0.35, along) * _smoothstep(L + gorge_w, L - gorge_w * 0.35, along)
        wall = _smoothstep(gorge_w * 1.45, gorge_w * 0.62, abs_ac)
        rim = np.exp(-(((abs_ac - gorge_w * 1.65) / (gorge_w * 0.55)) ** 2))
        depth = 88.0 * amp
        delta = (-wall * depth + rim * (24.0 * amp) + wall * n2 * 10.0) * end_env
        changed = (abs_ac < gorge_w * 2.5) & (end_env > 0.01)
    elif kind == 'ridge':
        _, dist, along, across, L = _segment_projection(x, y, a_pt, b_pt)
        ridge_w = max(85.0, min(r * 0.55, 340.0))
        meander = n1 * (ridge_w * 0.45)
        abs_ac = np.abs(across + meander)
        end_env = _smoothstep(-ridge_w * 0.6, ridge_w * 0.5, along) * _smoothstep(L + ridge_w * 0.6, L - ridge_w * 0.5, along)
        crest = _smoothstep(ridge_w * 1.35, 0.0, abs_ac) ** 1.35
        delta = crest * end_env * (128.0 * amp) * (0.85 + 0.35 * n2)
        changed = delta > 1.0
    elif kind == 'dunes':
        _, _, along, across, L = _segment_projection(x, y, a_pt, b_pt)
        ux = (b_pt[0] - a_pt[0]) / max(1.0, L)
        uy = (b_pt[1] - a_pt[1]) / max(1.0, L)
        env = _smoothstep(r * 1.1, r * 0.2, d_rad)
        wave = np.sin((x * ux + y * uy) / 55.0 + n1 * 2.4)
        # Asymmetric wind-blown dune profile
        dune = np.where(wave > 0, wave ** 0.75, -((-wave) ** 1.4))
        delta = env * dune * (26.0 * amp)
        changed = env > 0.02
    elif kind == 'hill':
        env = _smoothstep(r, r * 0.05, warped_r)
        delta = env * (95.0 * amp) * (0.88 + 0.28 * n2)
        changed = env > 0.01
    elif kind == 'plateau':
        # Flat-topped mesa with steep flanks + buildable top
        top = _smoothstep(r, r * 0.68, warped_r)
        delta = top * (82.0 * amp) + (top * (1.0 - top)) * n2 * 18.0
        changed = top > 0.01
    elif kind == 'crater':
        rim = np.exp(-(((warped_r - r * 0.72) / (r * 0.2)) ** 2))
        bowl = _smoothstep(r * 0.62, r * 0.12, warped_r)
        delta = rim * (74.0 * amp) * (0.85 + 0.3 * n2) - bowl * (52.0 * amp)
        changed = warped_r < r * 1.15
    elif kind == 'basin':
        env = _smoothstep(r, r * 0.12, warped_r)
        delta = -env * (64.0 * amp) * (0.88 + 0.25 * n2)
        changed = env > 0.01
    elif kind == 'lake':
        wl = float(water_level) if water_level is not None else max(18.0, float(np.percentile(out, 25)) - 5.0)
        if water_level is None:
            new_water = wl
        env = _smoothstep(r, r * 0.42, warped_r)
        target_bed = max(MIN_Z, wl - (26.0 * amp))
        if prot is not None:
            env = env * prot
        out = np.minimum(out, out * (1.0 - env) + target_bed * env)
        changed = env > 0.02
        out = local_thermal_erosion(out, changed, iterations=2, talus=9.5)
        return np.clip(out, MIN_Z, MAX_Z), changed, new_water
    elif kind == 'island':
        wl = float(water_level) if water_level is not None else max(18.0, float(np.percentile(out, 25)) - 5.0)
        if water_level is None:
            new_water = wl
        env = _smoothstep(r, r * 0.45, warped_r)
        land_h = wl + (32.0 * amp) + n2 * (14.0 * amp)
        if prot is not None:
            env = env * prot
        out = np.maximum(out, out * (1.0 - env) + land_h * env)
        changed = env > 0.02
        imp_ov[warped_r < r * 0.55] = 0
        out = local_thermal_erosion(out, changed, iterations=3, talus=9.0)
        return np.clip(out, MIN_Z, MAX_Z), changed, new_water
    elif kind == 'pocket':
        # Fortified citadel pocket: raised flat interior ringed by steep cliffs with an open mouth toward end_pt
        ang_open = math.atan2(b_pt[1] - a_pt[1], b_pt[0] - a_pt[0]) if end_pt else 0.0
        ang = np.arctan2(y - cy, x - cx)
        da = np.abs(np.arctan2(np.sin(ang - ang_open), np.cos(ang - ang_open)))
        mouth = _smoothstep(0.28, 0.62, da)
        ring = np.exp(-(((warped_r - r * 0.78) / (r * 0.22)) ** 2)) * mouth
        yard = _smoothstep(r * 0.68, r * 0.48, warped_r)
        delta = ring * (112.0 * amp) * (0.85 + 0.3 * n2) + yard * (28.0 * amp)
        changed = warped_r < r * 1.15
        imp_ov[warped_r < r * 0.46] = 0
    else:
        return out, changed, new_water

    if prot is not None:
        delta = delta * prot
    out = out + delta
    if kind in ('canyon', 'plateau', 'basin'):
        imp_ov[changed & (slope_of(out) < IMPASSABLE_SLOPE)] = 0
    out = local_thermal_erosion(out, changed, iterations=3, talus=11.5)
    return np.clip(out, MIN_Z, MAX_Z), changed, new_water


# ====================================================================== 4. BRIDGES (seat_bridges)
def add_bridge_between(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                       a: tuple[float, float], b: tuple[float, float], border: int,
                       water_level: float | None, below: bool = False):
    """Seat a BFME2 walk-on-top bridge across water or a chasm from Bank A to Bank B.

    Uses generation.underground.seat_bridges directly when a gap exists, or builds
    a gentle channel/chasm under the bridge if placed across a shallow river.
    Returns (new_z, bridge_obj_dict_or_None, message).
    """
    from companion.generation import underground

    L = math.dist(a, b)
    if L < 60.0:
        return z, None, 'Drag a longer span (at least 60 units) from Bank A to Bank B.'

    out = z.astype(np.float32).copy()
    if below:
        gap = out < UNDERGROUND_FLOOR - 35.0
        level = np.abs(out - UNDERGROUND_FLOOR) < 35.0
        low = UNDERGROUND_CHASM
    else:
        wl = float(water_level) if water_level is not None else float(np.percentile(out, 25)) - 6.0
        gap = out < wl - 2.0
        level = (~gap) & (slope_of(out) < 0.75)
        low = max(MIN_Z, wl - 18.0)

    # Check whether the A->B line actually crosses a gap; if not, check if user dragged across a dry dip
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    H, W = out.shape
    has_gap = False
    for s in np.arange(0, L, 10.0):
        rr = int(round((a[1] + uy * s) / CELL)) + border
        cc = int(round((a[0] + ux * s) / CELL)) + border
        if 0 <= rr < H and 0 <= cc < W and gap[rr, cc]:
            has_gap = True
            break
    if not has_gap:
        # Carve a local narrow depression along the middle 50% of the span so the bridge seats cleanly
        _, dist, along, _, _ = _segment_projection(x, y, a, b)
        mid_mask = (dist < 48.0) & (along > L * 0.24) & (along < L * 0.76)
        out[mid_mask] = np.minimum(out[mid_mask], low)
        gap = gap | mid_mask
        level = (~gap) & (slope_of(out) < 0.85)

    new_z, deck, placed, _filled = underground.seat_bridges(
        out, x, y, [(a, b)], gap, level, low, border, below=below
    )
    if not placed:
        # Fallback: seat a direct centered bridge with ramp pads leveled cleanly
        tpl = 'IronHillsBridge01' if below or L > 190.0 else 'ShireBridge'
        kit = underground.BRIDGE_KITS[tpl]
        sc = max(0.85, min(1.25, L / kit['length']))
        mx, my = (a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5
        angle = math.atan2(-ux, uy)
        ma = np.hypot(x - a[0], y - a[1]) <= 60.0
        mb = np.hypot(x - b[0], y - b[1]) <= 60.0
        bank_h = 0.5 * ((float(np.median(out[ma])) if ma.any() else 50.0) + (float(np.median(out[mb])) if mb.any() else 50.0))
        new_z, _, _ = flatten_pad(out, x, y, a[0], a[1], 45.0, 85.0, target_z=bank_h, imp_ov=imp_ov)
        new_z, _, _ = flatten_pad(new_z, x, y, b[0], b[1], 45.0, 85.0, target_z=bank_h, imp_ov=imp_ov)
        _, dist, along, _, _ = _segment_projection(x, y, a, b)
        deck = (dist <= kit['width'] * sc * 0.55) & (along >= -20.0) & (along <= L + 20.0)
        imp_ov[deck] = -1
        new_z = np.clip(new_z, MIN_Z, MAX_Z)
        mr = max(0, min(H - 1, int(round(my / CELL)) + border))
        mc = max(0, min(W - 1, int(round(mx / CELL)) + border))
        rel_z = float(bank_h + kit['base'] * sc - float(new_z[mr, mc]))
        obj = dict(template=tpl, x=float(mx), y=float(my), z=rel_z, angle=float(angle), scale=float(sc))
        return new_z, obj, f'Placed {tpl} bridge.'

    tpl, bx, by, ang, sc, base_h, *_ = placed[0]
    imp_ov[deck] = -1
    new_z = np.clip(new_z, MIN_Z, MAX_Z)
    mr = max(0, min(H - 1, int(round(by / CELL)) + border))
    mc = max(0, min(W - 1, int(round(bx / CELL)) + border))
    rel_z = float(base_h - float(new_z[mr, mc]))
    obj = dict(template=tpl, x=float(bx), y=float(by), z=rel_z, angle=float(ang), scale=float(sc))
    return new_z, obj, f'Seated {tpl} bridge ({round(sc, 2)}x).'


# ====================================================================== 5. MOVE ISLAND & CAVERN TOOLS
def move_island(z: np.ndarray, labels: np.ndarray, imp_ov: np.ndarray,
                x: np.ndarray, y: np.ndarray, border: int,
                src: tuple[float, float], dst: tuple[float, float],
                water_level: float | None, objects: list[dict]):
    """Flood-select a connected landmass blob above water_level and relocate it + enclosed objects."""
    if water_level is None:
        return z, labels, objects, 'Move Island requires a map with water (use Water Level or Carve Water first).'

    H, W = z.shape
    sr = int(round(src[1] / CELL)) + border
    sc = int(round(src[0] / CELL)) + border
    if not (0 <= sr < H and 0 <= sc < W):
        return z, labels, objects, 'Pick a point inside the map.'

    above = z > (float(water_level) + 0.5)
    if not above[sr, sc]:
        return z, labels, objects, 'Click directly on an island (above water) to lift it.'

    island = fastflood.flood(above, [(sr, sc)])
    total_playable = max(1, (H - 2 * border) * (W - 2 * border))
    area = int(island.sum())
    if area > total_playable * 0.42:
        return z, labels, objects, 'That landmass is a main continent (>42% of the map) — click a distinct island instead.'
    if area < 12:
        return z, labels, objects, 'That islet is too small to relocate.'

    dr = int(round((dst[1] - src[1]) / CELL))
    dc = int(round((dst[0] - src[0]) / CELL))
    if abs(dr) < 2 and abs(dc) < 2:
        return z, labels, objects, 'Drag the island further to move it.'

    ys, xs = np.nonzero(island)
    r0, r1 = int(ys.min()), int(ys.max()) + 1
    c0, c1 = int(xs.min()), int(xs.max()) + 1
    patch_mask = island[r0:r1, c0:c1]
    patch_z = z[r0:r1, c0:c1].copy()
    patch_lbl = labels[r0:r1, c0:c1].copy()
    patch_imp = imp_ov[r0:r1, c0:c1].copy()

    out_z = z.astype(np.float32).copy()
    out_lbl = labels.copy()

    # Sink old island cleanly below water_level
    seabed = max(MIN_Z, float(water_level) - 20.0)
    out_z[island] = seabed
    imp_ov[island] = 0

    # Paste patch at destination (clamped to grid)
    nr0, nc0 = r0 + dr, c0 + dc
    pr0 = max(0, -nr0)
    pc0 = max(0, -nc0)
    pr1 = min(r1 - r0, H - nr0)
    pc1 = min(c1 - c0, W - nc0)
    if pr1 <= pr0 or pc1 <= pc0:
        return z, labels, objects, 'Target position is outside the map bounds.'

    tr0, tr1 = nr0 + pr0, nr0 + pr1
    tc0, tc1 = nc0 + pc0, nc0 + pc1
    m_sub = patch_mask[pr0:pr1, pc0:pc1]
    out_z[tr0:tr1, tc0:tc1] = np.where(m_sub, np.maximum(out_z[tr0:tr1, tc0:tc1], patch_z[pr0:pr1, pc0:pc1]), out_z[tr0:tr1, tc0:tc1])
    out_lbl[tr0:tr1, tc0:tc1] = np.where(m_sub, patch_lbl[pr0:pr1, pc0:pc1], out_lbl[tr0:tr1, tc0:tc1])
    imp_ov[tr0:tr1, tc0:tc1] = np.where(m_sub, patch_imp[pr0:pr1, pc0:pc1], imp_ov[tr0:tr1, tc0:tc1])

    # Smooth edges of both vacated and pasted footprints
    changed = island.copy()
    changed[tr0:tr1, tc0:tc1] |= m_sub
    out_z = local_thermal_erosion(out_z, changed, iterations=2, talus=11.0)

    # Translate enclosed objects
    dx_u, dy_u = dc * CELL, dr * CELL
    moved_objs = 0
    for o in objects:
        ox, oy = float(o['x']), float(o['y'])
        orr = int(round(oy / CELL)) + border
        occ = int(round(ox / CELL)) + border
        if 0 <= orr < H and 0 <= occ < W and island[orr, occ]:
            o['x'] = ox + dx_u
            o['y'] = oy + dy_u
            moved_objs += 1

    return np.clip(out_z, MIN_Z, MAX_Z), out_lbl, objects, f'Moved island ({area} cells, {moved_objs} objects).'


def apply_cavern_sculpt(z: np.ndarray, labels: np.ndarray, imp_ov: np.ndarray,
                        x: np.ndarray, y: np.ndarray, border: int,
                        mode: str, a: tuple[float, float], b: tuple[float, float] | None,
                        radius: float, objects: list[dict]):
    """Underground Moria Cavern Sculptor: carve_hall, carve_tunnel, fill_wall, carve_chasm, move_room."""
    out_z = z.astype(np.float32).copy()
    out_lbl = labels.copy()
    r = max(55.0, min(650.0, float(radius)))
    ax, ay = float(a[0]), float(a[1])
    n1 = fastnoise.fbm(x, y, scale=max(60.0, r * 0.45), seed=int(abs(ax * 5 + ay * 9)) % 99991, octaves=3).astype(np.float32)

    if mode == 'move_room':
        if b is None:
            return out_z, out_lbl, objects, 'Drag from a cavern room to its new location.'
        H, W = out_z.shape
        sr = int(round(ay / CELL)) + border
        sc = int(round(ax / CELL)) + border
        if not (0 <= sr < H and 0 <= sc < W):
            return out_z, out_lbl, objects, 'Pick a point inside the cavern.'
        floor_mask = (out_z >= UNDERGROUND_FLOOR - 28.0) & (out_z <= UNDERGROUND_FLOOR + 28.0)
        if not floor_mask[sr, sc]:
            return out_z, out_lbl, objects, 'Click on an open cavern floor to move that chamber.'
        # Restrict selection radius around the click so we don't lift the whole interconnected mine
        local_floor = floor_mask & (np.hypot(x - ax, y - ay) <= max(260.0, r * 1.4))
        room = fastflood.flood(local_floor, [(sr, sc)])
        if int(room.sum()) < 16:
            return out_z, out_lbl, objects, 'Cavern pocket too small to move.'
        dr = int(round((b[1] - ay) / CELL))
        dc = int(round((b[0] - ax) / CELL))
        ys, xs = np.nonzero(room)
        r0, r1, c0, c1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        pmask = room[r0:r1, c0:c1]
        pz = out_z[r0:r1, c0:c1].copy()
        pl = out_lbl[r0:r1, c0:c1].copy()
        out_z[room] = UNDERGROUND_WALL
        imp_ov[room] = 1
        nr0, nc0 = r0 + dr, c0 + dc
        pr0, pc0 = max(0, -nr0), max(0, -nc0)
        pr1, pc1 = min(r1 - r0, H - nr0), min(c1 - c0, W - nc0)
        if pr1 <= pr0 or pc1 <= pc0:
            return z, labels, objects, 'Target location is outside the cavern bounds.'
        tr0, tr1, tc0, tc1 = nr0 + pr0, nr0 + pr1, nc0 + pc0, nc0 + pc1
        msub = pmask[pr0:pr1, pc0:pc1]
        out_z[tr0:tr1, tc0:tc1] = np.where(msub, pz[pr0:pr1, pc0:pc1], out_z[tr0:tr1, tc0:tc1])
        out_lbl[tr0:tr1, tc0:tc1] = np.where(msub, pl[pr0:pr1, pc0:pc1], out_lbl[tr0:tr1, tc0:tc1])
        imp_ov[tr0:tr1, tc0:tc1] = np.where(msub, 0, imp_ov[tr0:tr1, tc0:tc1])
        moved = 0
        for o in objects:
            orr = int(round(float(o['y']) / CELL)) + border
            occ = int(round(float(o['x']) / CELL)) + border
            if 0 <= orr < H and 0 <= occ < W and room[orr, occ]:
                o['x'] = float(o['x']) + dc * CELL
                o['y'] = float(o['y']) + dr * CELL
                moved += 1
        return np.clip(out_z, MIN_Z, MAX_Z), out_lbl, objects, f'Relocated cavern chamber ({int(room.sum())} cells, {moved} objects).'

    if mode == 'carve_tunnel' and b is not None and math.dist(a, b) >= 30.0:
        _, dist, along, _, L = _segment_projection(x, y, a, b)
        w = max(55.0, r * 0.55)
        wob = dist + n1 * (w * 0.22)
        env = _smoothstep(w + 35.0, w * 0.78, wob) * _smoothstep(-35.0, 0.0, along) * _smoothstep(L + 35.0, L, along)
        out_z = out_z * (1.0 - env) + UNDERGROUND_FLOOR * env
        imp_ov[env > 0.6] = 0
        return np.clip(out_z, MIN_Z, MAX_Z), out_lbl, objects, 'Carved cavern tunnel.'

    d = np.hypot(x - ax, y - ay) + n1 * (r * 0.22)
    env = _smoothstep(r + 35.0, r * 0.78, d)
    if mode == 'carve_hall':
        out_z = out_z * (1.0 - env) + UNDERGROUND_FLOOR * env
        imp_ov[env > 0.6] = 0
        msg = 'Carved cavern hall.'
    elif mode == 'fill_wall':
        out_z = out_z * (1.0 - env) + UNDERGROUND_WALL * env
        imp_ov[env > 0.55] = 1
        msg = 'Filled solid rock wall.'
    elif mode == 'carve_chasm':
        out_z = out_z * (1.0 - env) + UNDERGROUND_CHASM * env
        imp_ov[env > 0.45] = 1
        msg = 'Carved abyss chasm.'
    else:
        msg = 'No cavern action applied.'
    return np.clip(out_z, MIN_Z, MAX_Z), out_lbl, objects, msg


# ====================================================================== 6. BIOME TEXTURE PAINTING & RE-TEXTURING
def paint_biome_textures(labels: np.ndarray, palette: list[str], z: np.ndarray,
                         x: np.ndarray, y: np.ndarray, strokes: list[tuple[float, float]],
                         radius: float, region_id: str, water_level: float | None = None):
    """Paint a chosen Middle-earth region's ground textures inside the brush stroke."""
    from companion.biomes.ecology import ECOLOGIES

    eco = ECOLOGIES.get(region_id) or ECOLOGIES['rohan']
    pal = list(palette)

    def ensure_tex(name: str | None) -> int | None:
        if not name:
            return None
        if name in pal:
            return pal.index(name)
        if len(pal) < 28:  # keep comfortably inside SAGE BlendTileData safe palette budget
            pal.append(name)
            return len(pal) - 1
        return 0

    g_idx = ensure_tex(eco.textures.get('grass') or eco.textures.get('dirt'))
    g_alt = ensure_tex(eco.textures.get('grass_alt') or eco.textures.get('litter'))
    d_idx = ensure_tex(eco.textures.get('dirt') or eco.textures.get('rock'))
    r_idx = ensure_tex(eco.textures.get('rock') or eco.textures.get('cliff'))
    s_idx = ensure_tex(eco.textures.get('snow')) if eco.textures.get('snow') else None

    r = max(35.0, min(900.0, float(radius)))
    mask = np.zeros(z.shape, dtype=bool)
    for px, py in strokes:
        mask |= np.hypot(x - px, y - py) <= r
    if not mask.any():
        return labels, pal

    out_lbl = labels.copy()
    n = fastnoise.fbm(x, y, scale=180.0, seed=42, octaves=3)
    sl = slope_of(z)

    chosen = np.full(z.shape, g_idx if g_idx is not None else 0, dtype=np.int16)
    if g_alt is not None:
        chosen = np.where(n > 0.12, g_alt, chosen)
    if d_idx is not None:
        chosen = np.where(n < -0.22, d_idx, chosen)
    if r_idx is not None:
        chosen = np.where(sl > 0.48, r_idx, chosen)
    if s_idx is not None:
        hi = np.percentile(z, 72)
        chosen = np.where((z > hi) & (sl < 0.72), s_idx, chosen)
    if water_level is not None:
        # Don't overwrite underwater seabed with dry grass
        mask = mask & (z >= float(water_level) - 2.0)

    out_lbl[mask] = chosen[mask]
    return out_lbl, pal


def _palette_roles(palette: list[str]) -> dict[str, int]:
    """Map semantic terrain roles (bed, shore, grass, grass_alt, dirt, rock, cliff)
    onto actual indices of any forged or custom map's BlendTileData palette."""
    from companion.generation import texturing
    n = len(palette)
    if n == 0:
        return dict(bed=0, shore=0, grass=0, grass_alt=0, dirt=0, rock=0, cliff=0)
    cliff_i = n - 1
    by_kind = {'grass': [], 'dirt': [], 'rock': [], 'sand': [], 'cliff': [], 'other': []}
    for i, name in enumerate(palette):
        k = texturing.texture_kind(name)
        by_kind.setdefault(k, []).append(i)
    grass_i = by_kind['grass'][0] if by_kind['grass'] else min(2, cliff_i)
    grass_alt_i = by_kind['grass'][1] if len(by_kind['grass']) > 1 else grass_i
    dirt_i = by_kind['dirt'][0] if by_kind['dirt'] else (by_kind['sand'][0] if by_kind['sand'] else min(1, cliff_i))
    shore_i = by_kind['sand'][0] if by_kind['sand'] else (by_kind['dirt'][0] if by_kind['dirt'] else min(1, cliff_i))
    bed_i = 0
    rock_i = by_kind['rock'][0] if by_kind['rock'] else (cliff_i - 1 if cliff_i > 0 else 0)
    return dict(
        bed=bed_i, shore=shore_i, grass=grass_i, grass_alt=grass_alt_i,
        dirt=dirt_i, rock=rock_i, cliff=cliff_i,
    )


def paint_worn_spot(labels: np.ndarray, palette: list[str], z: np.ndarray,
                    x: np.ndarray, y: np.ndarray, px: float, py: float, radius: float,
                    water_level: float | None = None, below: bool = False) -> np.ndarray:
    """Organic warped bare/trampled ground around a fortress, site, or lair (texturing.py:_wear)."""
    if below or not palette:
        return labels
    roles = _palette_roles(palette)
    d = np.hypot(x - px, y - py)
    mask = d <= radius * 1.85
    if not mask.any():
        return labels
    ys, xs = np.nonzero(mask)
    r0, r1, c0, c1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    out = labels.copy()
    sx, sy = x[r0:r1, c0:c1], y[r0:r1, c0:c1]
    sl = slope_of(z)[r0:r1, c0:c1]
    h = (math.sin(px * 12.9898 + py * 78.233) * 43758.5453) % 1.0
    ang, stretch = h * math.pi, 1.0 + 0.55 * ((h * 7.31) % 1.0)
    ca, sa = math.cos(ang), math.sin(ang)
    u = ((sx - px) * ca + (sy - py) * sa) / stretch
    v = (-(sx - px) * sa + (sy - py) * ca) * (stretch ** 0.5)
    scale = max(60.0, radius * 1.3)
    wx = fastnoise.fbm(sx, sy, scale=scale, seed=41, octaves=2)
    wy = fastnoise.fbm(sx + 700, sy - 300, scale=scale, seed=42, octaves=2)
    fine = fastnoise.fbm(sx, sy + 3000, scale=85.0, seed=3, octaves=2)
    mid = fastnoise.fbm(sx + 3000, sy, scale=280.0, seed=2, octaves=2)
    dd = np.hypot(u + 0.65 * radius * wx, v + 0.65 * radius * wy) / max(1.0, radius)
    score = 1.0 - dd + 0.50 * fine + 0.25 * mid
    flat = sl < 0.48
    if water_level is not None:
        flat = flat & (z[r0:r1, c0:c1] > float(water_level) + 3.0)
    sub = out[r0:r1, c0:c1]
    sub[(score > 0.28) & flat] = roles['dirt']
    sub[(score > 0.0) & (score <= 0.28) & (fine > 0.0) & flat] = roles['grass_alt']
    out[r0:r1, c0:c1] = sub
    return out


def heal_worn_spot(labels: np.ndarray, palette: list[str], z: np.ndarray,
                   x: np.ndarray, y: np.ndarray, px: float, py: float, radius: float,
                   water_level: float | None = None, below: bool = False) -> np.ndarray:
    """Restore natural grass/rock blend over a vacated spot after an object moves away."""
    if below or not palette:
        return labels
    d = np.hypot(x - px, y - py)
    mask = d <= radius * 1.85
    if not mask.any():
        return labels
    return auto_retexture_changed(labels, palette, z, mask, water_level, below=below, x=x, y=y, force_land=True)


def auto_retexture_changed(labels: np.ndarray, palette: list[str], z: np.ndarray,
                           changed: np.ndarray, water_level: float | None,
                           below: bool = False, x: np.ndarray | None = None,
                           y: np.ndarray | None = None, force_land: bool = False) -> np.ndarray:
    """Generator-grade multi-role terrain re-texturing (matching generation/texturing.py)
    applied locally to changed cells: seabed, shoreline, noise-varied grass, steep rock, and cliff UVs."""
    if not changed.any() or not palette:
        return labels
    out = labels.copy()
    sl = slope_of(z)
    roles = _palette_roles(palette)
    cliff_i = roles['cliff']
    rock_i = roles['rock']
    bed_i = roles['bed']
    shore_i = roles['shore']
    grass_i = roles['grass']
    grass_alt_i = roles['grass_alt']

    if below:
        out[changed & (sl >= CLIFF_SLOPE)] = cliff_i
        out[changed & (z > UNDERGROUND_FLOOR + 35.0)] = cliff_i
        out[changed & (z < UNDERGROUND_FLOOR - 35.0)] = cliff_i
        out[changed & (np.abs(z - UNDERGROUND_FLOOR) <= 35.0) & (sl < CLIFF_SLOPE)] = bed_i
        return out

    ys, xs = np.nonzero(changed)
    r0, r1 = int(ys.min()), int(ys.max()) + 1
    c0, c1 = int(xs.min()), int(xs.max()) + 1
    sub_ch = changed[r0:r1, c0:c1]
    sub_z = z[r0:r1, c0:c1]
    sub_sl = sl[r0:r1, c0:c1]
    sub_lbl = out[r0:r1, c0:c1]

    if x is not None and y is not None:
        sx, sy = x[r0:r1, c0:c1], y[r0:r1, c0:c1]
    else:
        sy, sx = np.mgrid[r0:r1, c0:c1].astype(np.float32) * CELL
    fine = fastnoise.fbm(sx, sy + 3000, scale=85.0, seed=3, octaves=2)
    mid = fastnoise.fbm(sx + 3000, sy, scale=280.0, seed=2, octaves=2)

    # Multi-tone natural dry land texture
    land_tex = np.where(mid + 0.45 * fine > 0.14, grass_alt_i, grass_i)
    dry = sub_ch & (sub_sl < 0.42 + 0.10 * fine)
    if water_level is not None:
        wl = float(water_level)
        dry = dry & (sub_z > wl + 3.5)
    needs_land = dry if force_land else (dry & ((sub_lbl == cliff_i) | (sub_lbl == bed_i) | (sub_lbl == shore_i) | (sub_lbl == rock_i)))
    sub_lbl[needs_land] = land_tex[needs_land]

    # Rocky transition on steeper hills (texturing.py:80)
    rocky = sub_ch & (sub_sl >= 0.42 + 0.10 * fine) & (sub_sl < CLIFF_SLOPE)
    if water_level is not None:
        rocky = rocky & (sub_z > float(water_level) + 1.0)
    sub_lbl[rocky] = rock_i

    # Shoreline & seabed (texturing.py:89-91)
    if water_level is not None:
        wl = float(water_level)
        wdist = water_distance(z, wl, below=False)[r0:r1, c0:c1]
        shore = sub_ch & (wdist < 24.0 + 16.0 * fine) & (sub_sl < 0.65) & (sub_z >= wl - 0.4)
        bed = sub_ch & (sub_z < wl - 0.4)
        sub_lbl[shore] = shore_i
        sub_lbl[bed] = bed_i

    # Cliff faces (last palette entry for BFME2 cliff UV mapping)
    sub_lbl[sub_ch & (sub_sl >= CLIFF_SLOPE)] = cliff_i
    out[r0:r1, c0:c1] = sub_lbl
    return out


def build_playability_grid(z: np.ndarray, imp_ov: np.ndarray, water_level: float | None,
                           below: bool, border: int, ex: float, ey: float,
                           size: int = 80) -> dict:
    """Compact 80x80 playability classification grid (north-up) for 60fps canvas validation:
      '0' = flat buildable dry ground (valid for fortresses, sites, lairs, farms, scenes)
      '1' = walkable sloped dry ground (valid for sites/lairs with local pad leveling, rough for farms)
      '2' = water or within 90u of water (invalid for land sites/lairs/fortresses)
      '3' = impassable cliff, impassable rock, or underground cavern rock wall / chasm
      '4' = map edge margin (<260u from border; off-limits for bases/sites/lairs)
      '5' = valid Port (ShipWright) shoreline cell
    """
    H, W = z.shape
    ph = max(1, H - 2 * border)
    pw = max(1, W - 2 * border)
    sl = slope_of(z)
    wdist = water_distance(z, water_level, below=below)

    # Effective impassable matching studio_editor._effective_impassable
    imp = sl > IMPASSABLE_SLOPE
    if below:
        imp = imp | (z > UNDERGROUND_FLOOR + 35.0) | (z < UNDERGROUND_FLOOR - 35.0)
    imp = np.where(imp_ov == 1, True, np.where(imp_ov == -1, False, imp))

    rows = []
    wl = float(water_level) if (water_level is not None and not below) else None
    shore_mask = np.zeros(z.shape, dtype=bool)
    if wl is not None:
        wet = z < (wl - 1.5)
        if wet.any():
            wet_nb = np.zeros_like(wet)
            wet_nb[1:, :] |= wet[:-1, :]
            wet_nb[:-1, :] |= wet[1:, :]
            wet_nb[:, 1:] |= wet[:, :-1]
            wet_nb[:, :-1] |= wet[:, 1:]
            shore_mask = (np.abs(z - wl) <= 6.0) | ((z >= wl - 1.5) & (z <= wl + 24.0) & wet_nb)

    edge_m = min(240.0, min(ex, ey) * 0.12)
    for gr in range(size):
        # v in [0, 1], north up (gr=0 -> north -> highest world y)
        v = (gr + 0.5) / size
        wy = (1.0 - v) * ey
        rr = max(0, min(H - 1, int(round(wy / CELL)) + border))
        chars = []
        for gc in range(size):
            u = (gc + 0.5) / size
            wx = u * ex
            cc = max(0, min(W - 1, int(round(wx / CELL)) + border))
            if wx < edge_m or wx > ex - edge_m or wy < edge_m or wy > ey - edge_m:
                chars.append('4')
            elif imp[rr, cc]:
                chars.append('3')
            elif wl is not None and shore_mask[rr, cc]:
                chars.append('5')
            elif wl is not None and (z[rr, cc] < wl + 0.5 or wdist[rr, cc] < 80.0):
                chars.append('2')
            elif sl[rr, cc] > MAX_BUILD_SLOPE:
                chars.append('1')
            else:
                chars.append('0')
        rows.append(''.join(chars))
    return {'size': size, 'rows': rows}


# ====================================================================== 7. 16-BIT HEIGHTMAP PNG I/O
def export_heightmap_png(z: np.ndarray, border: int) -> bytes:
    """Export playable-area elevation as a 16-bit grayscale PNG (north up, 0..65535 -> 0..1024u)."""
    crop = z[border:-border, border:-border] if border else z
    # Flip north up for intuitive Photoshop/GIMP editing
    img_arr = np.flipud(np.clip(crop / 1024.0 * 65535.0, 0, 65535).astype(np.uint16))
    buf = io.BytesIO()
    Image.fromarray(img_arr, mode='I;16').save(buf, format='PNG')
    return buf.getvalue()


def import_heightmap_png(z: np.ndarray, border: int, png_bytes: bytes,
                         z_min: float = 10.0, z_max: float = 360.0) -> np.ndarray:
    """Import an 8-bit or 16-bit grayscale PNG into the playable area, padding borders smoothly."""
    im = Image.open(io.BytesIO(png_bytes))
    H, W = z.shape
    ph, pw = (H - 2 * border, W - 2 * border) if border else (H, W)
    if im.mode in ('I;16', 'I;16B', 'I;16L', 'I'):
        im = im.resize((pw, ph), Image.Resampling.BILINEAR)
        arr = np.asarray(im, dtype=np.float32)
        if arr.max() > 256.0:
            # Matches our 0..1024u 16-bit export scale cleanly
            vals = arr / 65535.0 * 1024.0
        else:
            vals = z_min + (arr / max(1.0, float(arr.max()))) * (z_max - z_min)
    else:
        im = im.convert('L').resize((pw, ph), Image.Resampling.BILINEAR)
        arr = np.asarray(im, dtype=np.float32) / 255.0
        vals = z_min + arr * (z_max - z_min)

    vals = np.flipud(vals)
    out = z.astype(np.float32).copy()
    if border:
        out[border:-border, border:-border] = vals
        out[:border, border:-border] = vals[0:1, :]
        out[-border:, border:-border] = vals[-1:, :]
        out[:, :border] = out[:, border:border + 1]
        out[:, -border:] = out[:, -border - 1:-border]
    else:
        out = vals
    return np.clip(out, MIN_Z, MAX_Z)
