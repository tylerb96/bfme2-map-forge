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

from mapworkshop.mapkit.relief import distance_to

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
def smooth_polyline(pts: list[tuple[float, float]], smoothing: float = 0.0) -> list[tuple[float, float]]:
    """Subdivide & smooth an open polyline using Chaikin corner-cutting controlled by `smoothing` in [0, 1].
    Keeps endpoints pinned exactly; smoothing=0 returns input points unchanged."""
    clean = [(float(p[0]), float(p[1])) for p in (pts or [])]
    s = max(0.0, min(1.0, float(smoothing or 0.0)))
    if len(clean) < 3 or s <= 0.01:
        return clean
    # Corner-cutting weight approaches 0.25 at smoothing=1.0 across 1..3 refinement passes
    passes = 1 if s < 0.35 else (2 if s < 0.72 else 3)
    w = 0.12 + 0.13 * s
    cur = clean
    for _ in range(passes):
        nxt = [cur[0]]
        for i in range(len(cur) - 1):
            p0, p1 = cur[i], cur[i + 1]
            if i > 0:
                nxt.append((p0[0] * (1.0 - w) + p1[0] * w, p0[1] * (1.0 - w) + p1[1] * w))
            if i < len(cur) - 2:
                nxt.append((p0[0] * w + p1[0] * (1.0 - w), p0[1] * w + p1[1] * (1.0 - w)))
        nxt.append(cur[-1])
        cur = nxt
    return cur


def _polyline_projection(x: np.ndarray, y: np.ndarray, pts: list[tuple[float, float]]):
    """Exact projection onto a multi-point polyline: returns (t_norm, dist, along, signed_across, total_len)."""
    if len(pts) <= 2:
        a = pts[0]
        b = pts[-1] if len(pts) >= 2 else (pts[0][0] + 1.0, pts[0][1])
        return _segment_projection(x, y, a, b)
    best_d = np.full(x.shape, 1e9, dtype=np.float32)
    best_along = np.zeros(x.shape, dtype=np.float32)
    best_across = np.zeros(x.shape, dtype=np.float32)
    cum = 0.0
    n_segs = len(pts) - 1
    for idx_s, (a, b) in enumerate(zip(pts, pts[1:])):
        seg_l = math.hypot(b[0] - a[0], b[1] - a[1])
        if seg_l < 1e-3:
            continue
        t_s, d_s, al_s, ac_s, _ = _segment_projection(x, y, a, b)
        closer = d_s < best_d
        best_d = np.where(closer, d_s, best_d)
        # Allow outer overhang ONLY at true start (idx_s == 0) and true end (idx_s == n_segs - 1); clamp interior joints!
        if idx_s == 0:
            seg_along = np.minimum(al_s, seg_l)
        elif idx_s == n_segs - 1:
            seg_along = np.maximum(0.0, al_s)
        else:
            seg_along = np.clip(al_s, 0.0, seg_l)
        best_along = np.where(closer, cum + seg_along, best_along)
        best_across = np.where(closer, ac_s, best_across)
        cum += seg_l
    total_l = max(1.0, cum)
    t_norm = np.clip(best_along / total_l, 0.0, 1.0)
    return t_norm, best_d, best_along, best_across, total_l


def _polyline_distance(x: np.ndarray, y: np.ndarray, strokes: list[tuple[float, float]]) -> np.ndarray:
    """Exact minimum Euclidean distance from every cell to a continuous multi-point brushstroke."""
    if len(strokes) == 1:
        return np.hypot(x - float(strokes[0][0]), y - float(strokes[0][1])).astype(np.float32)
    best = np.full(x.shape, 1e9, dtype=np.float32)
    for a, b in zip(strokes, strokes[1:]):
        _, d, _, _, _ = _segment_projection(x, y, a, b)
        best = np.minimum(best, d)
    return best


def apply_sculpt_brush(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                       mode: str, strokes: list[tuple[float, float]], radius: float,
                       strength: float, starts=(), protect_bases: bool = True,
                       water_level: float | None = None, falloff: str = 'soft',
                       target_height: float | None = None, pass_val: int = 1):
    """Generator-grade ground sculpt brush along a continuous brushstroke polyline.

    Modes: 'raise', 'lower', 'smooth', 'flatten', 'mound', 'carve_water', 'passability'.
    Uses continuous polyline capsules, organic fBm edge/relief variation, natural gentle
    shorelines for carve_water, and real slope relaxation when painting Open (pass_val=-1).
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

    sx0, sy0 = float(strokes[0][0]), float(strokes[0][1])
    seed = int(abs(sx0 * 7 + sy0 * 13 + r)) % 99991
    if target_height is None:
        m0 = np.hypot(x - sx0, y - sy0) <= max(35.0, r * 0.35)
        target_height = float(np.median(out[m0])) if m0.any() else float(np.median(out))

    if mode == 'carve_water' and water_level is None:
        water_level = max(15.0, float(np.percentile(out, 15)) - 6.0)
        new_water = water_level

    # Continuous polyline distance (eliminates disconnected polka-dot strokes!)
    d_line = _polyline_distance(x, y, strokes)
    n1 = fastnoise.fbm(x, y, scale=max(55.0, r * 0.55), seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(28.0, r * 0.22), seed=seed + 41, octaves=2).astype(np.float32)

    # Organic living-terrain edge wobble (kept crisp for passability, richly organic for terrain/water)
    wob_k = 0.08 if mode == 'passability' else (0.24 if mode in ('carve_water', 'mound') else 0.16)
    d_wob = np.maximum(0.0, d_line + (n1 * 0.72 + n2 * 0.28) * (r * wob_k))

    if falloff == 'flat':
        accum = _smoothstep(r, r * 0.52, d_wob)
    elif falloff == 'sharp':
        accum = np.clip(1.0 - d_wob / r, 0.0, 1.0) ** 2.1
    else:
        t = np.clip(1.0 - d_wob / r, 0.0, 1.0)
        accum = t * t * (3.0 - 2.0 * t)

    if prot is not None and mode != 'passability':
        accum = accum * prot

    changed = accum > 0.015
    if not changed.any():
        return out, changed, new_water

    if mode == 'raise':
        # Natural rock/hill character instead of a sterile Gaussian speed-bump
        tex_var = 0.84 + 0.28 * n1 + 0.12 * n2
        out += accum * (52.0 * s) * tex_var
        out = local_thermal_erosion(out, changed, iterations=2, talus=11.0)
    elif mode == 'lower':
        tex_var = 0.86 + 0.24 * n1 + 0.10 * n2
        out -= accum * (50.0 * s) * tex_var
        out = local_thermal_erosion(out, changed, iterations=2, talus=10.5)
    elif mode == 'mound':
        # Organic Middle-earth knoll / rocky rise (inspired by landforms.set_pieces knolls/outcrops)
        ridge = np.clip(0.70 + 0.45 * n1 + 0.25 * n2, 0.25, 1.45)
        u = np.clip(accum, 0.0, 1.0)
        # Subtle stepped shoulder so mounds read with natural relief instead of flat bumps
        stepped = u * 0.72 + (u * u * (3.0 - 2.0 * u)) * 0.28
        out += stepped * ridge * (62.0 * s)
        out = local_thermal_erosion(out, changed, iterations=2, talus=10.5)
    elif mode == 'flatten':
        blend = np.clip(accum * min(1.0, 0.90 * s), 0.0, 1.0)
        out = out * (1.0 - blend) + (target_height + n2 * 1.6) * blend
        out = local_thermal_erosion(out, changed, iterations=2, talus=9.5)
    elif mode == 'smooth':
        ys, xs = np.nonzero(changed)
        r0, r1 = max(2, int(ys.min()) - 5), min(z.shape[0] - 2, int(ys.max()) + 6)
        c0, c1 = max(2, int(xs.min()) - 5), min(z.shape[1] - 2, int(xs.max()) + 6)
        sub = out[r0 - 2:r1 + 2, c0 - 2:c1 + 2].copy()
        passes = max(4, min(16, int(round(8 * s))))
        for _ in range(passes):
            k = (
                sub[:-2, :-2] + 2 * sub[:-2, 1:-1] + sub[:-2, 2:]
                + 2 * sub[1:-1, :-2] + 4 * sub[1:-1, 1:-1] + 2 * sub[1:-1, 2:]
                + sub[2:, :-2] + 2 * sub[2:, 1:-1] + sub[2:, 2:]
            ) / 16.0
            sub[1:-1, 1:-1] = k
        w_sub = np.clip(accum[r0:r1, c0:c1] * min(1.0, 0.95 * s), 0.0, 1.0)
        out[r0:r1, c0:c1] = out[r0:r1, c0:c1] * (1.0 - w_sub) + sub[2:-2, 2:-2] * w_sub
        # Clear stale impassable marks where smoothing made terrain comfortably walkable
        imp_ov[changed & (slope_of(out) < 0.80)] = 0
    elif mode == 'carve_water':
        # Natural river/lake channel with gently shelving beaches (NEVER steep black crater walls!)
        wl = float(water_level)
        # Wide bank feather (1.45 * r) gently slopes surrounding high ground down to shoreline
        bank_d = np.maximum(0.0, d_line + (n1 * 0.72 + n2 * 0.28) * (r * 0.26))
        bank_env = _smoothstep(r * 1.48, r * 0.72, bank_d)
        bed_env = _smoothstep(r * 0.92, r * 0.36, bank_d)
        if prot is not None:
            bank_env = bank_env * prot
            bed_env = bed_env * prot
        bed_depth = 14.0 + 14.0 * min(1.4, s)
        target_shore = wl + 4.0 + 2.0 * n2
        target_bed = np.maximum(MIN_Z, wl - bed_depth + 2.5 * n2)
        target_z = target_shore * (1.0 - bed_env) + target_bed * bed_env
        out = np.where(bank_env > 0.01, np.minimum(out, out * (1.0 - bank_env) + target_z * bank_env), out)
        changed = bank_env > 0.015
        out = local_thermal_erosion(out, changed, iterations=4, talus=8.2)
    elif mode == 'passability':
        if int(pass_val) < 0:
            # Open: clear impassable flags AND physically grade steep cliffs down to walkable slope!
            open_zone = accum > 0.15
            imp_ov[open_zone] = 0
            steep_in = open_zone & (slope_of(out) > 0.75)
            if steep_in.any():
                out = local_thermal_erosion(out, open_zone, iterations=12, talus=6.8)
                # Also gently smooth remaining local ridges inside the opened pass
                ys, xs = np.nonzero(open_zone)
                r0, r1 = max(2, int(ys.min()) - 4), min(z.shape[0] - 2, int(ys.max()) + 5)
                c0, c1 = max(2, int(xs.min()) - 4), min(z.shape[1] - 2, int(xs.max()) + 5)
                sub = out[r0 - 2:r1 + 2, c0 - 2:c1 + 2].copy()
                for _ in range(5):
                    k = (sub[:-2, :-2] + 2 * sub[:-2, 1:-1] + sub[:-2, 2:]
                         + 2 * sub[1:-1, :-2] + 4 * sub[1:-1, 1:-1] + 2 * sub[1:-1, 2:]
                         + sub[2:, :-2] + 2 * sub[2:, 1:-1] + sub[2:, 2:]) / 16.0
                    sub[1:-1, 1:-1] = k
                w_sub = np.clip(accum[r0:r1, c0:c1], 0.0, 1.0)
                out[r0:r1, c0:c1] = out[r0:r1, c0:c1] * (1.0 - w_sub) + sub[2:-2, 2:-2] * w_sub
                imp_ov[open_zone & (slope_of(out) < IMPASSABLE_SLOPE)] = 0
                changed = open_zone
        else:
            imp_ov[accum > 0.25] = 1
            changed = accum > 0.25

    return np.clip(out, MIN_Z, MAX_Z), changed, new_water


# ====================================================================== 2. RAMP, PASS, CHOKE & FORD
def apply_ramp(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
               a: tuple[float, float], b: tuple[float, float], width: float = 130.0,
               starts=(), protect_bases: bool = True, points: list[tuple[float, float]] | None = None):
    """WorldBuilder-style Ramp Tool: grades a natural, guaranteed-walkable organic incline along A->B or a polyline."""
    out = z.astype(np.float32).copy()
    prot = _protect_mask(x, y, starts, protect_bases)
    w_half = max(45.0, float(width) * 0.5)
    feather = w_half * 0.95
    pts = list(points) if (points and len(points) >= 2) else [a, b]
    a0, b0 = pts[0], pts[-1]
    t, dist, along, across, L = _polyline_projection(x, y, pts)
    seed = int(abs(a0[0] * 3 + b0[1] * 7)) % 99991
    n1 = fastnoise.fbm(x, y, scale=max(90.0, w_half * 1.4), seed=seed, octaves=3).astype(np.float32)

    ma = np.hypot(x - a0[0], y - a0[1]) <= max(45.0, w_half * 0.7)
    mb = np.hypot(x - b0[0], y - b0[1]) <= max(45.0, w_half * 0.7)
    za = float(np.median(out[ma])) if ma.any() else float(np.median(out))
    zb = float(np.median(out[mb])) if mb.any() else za

    # Smooth S-curve ramp profile so both top and bottom lips blend organically without sharp breaks
    s_t = t * t * (3.0 - 2.0 * t)
    ramp_z = za + (zb - za) * (0.65 * t + 0.35 * s_t)
    wob_dist = np.maximum(0.0, dist + n1 * (w_half * 0.22))
    w_deck = _smoothstep(w_half + feather, w_half * 0.72, wob_dist)
    end_fade = _smoothstep(-feather, 10.0, along) * _smoothstep(L + feather, L - 10.0, along)
    blend = w_deck * end_fade
    if prot is not None:
        blend = blend * prot
    out = out * (1.0 - blend) + ramp_z * blend

    # Clear forced impassable flags along the graded ramp and gently relax side talus
    changed = blend > 0.02
    out = local_thermal_erosion(out, changed, iterations=4, talus=8.2)
    imp_ov[(wob_dist <= w_half * 0.92) & (along >= -20.0) & (along <= L + 20.0) & (blend > 0.25) & (slope_of(out) < IMPASSABLE_SLOPE)] = 0
    return np.clip(out, MIN_Z, MAX_Z), changed


def apply_carve_pass(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                     a: tuple[float, float], b: tuple[float, float], width: float = 160.0,
                     starts=(), protect_bases: bool = True, points: list[tuple[float, float]] | None = None):
    """Blast a dramatic, naturally winding walkable valley pass through hills/mountains along A->B or a polyline."""
    out = z.astype(np.float32).copy()
    prot = _protect_mask(x, y, starts, protect_bases)
    w_half = max(60.0, float(width) * 0.5)
    feather = w_half * 1.25
    pts = list(points) if (points and len(points) >= 2) else [a, b]
    a0, b0 = pts[0], pts[-1]
    t, dist, along, across, L = _polyline_projection(x, y, pts)

    # Sample the lower valley approaches near A and B (15th percentile) so passes cut cleanly through tall ridges
    ma = np.hypot(x - a0[0], y - a0[1]) <= max(70.0, w_half * 1.1)
    mb = np.hypot(x - b0[0], y - b0[1]) <= max(70.0, w_half * 1.1)
    za = float(np.percentile(out[ma], 15)) if ma.any() else float(np.median(out))
    zb = float(np.percentile(out[mb], 15)) if mb.any() else za

    seed = int(abs(a0[0] + b0[1] * 3)) % 99991
    n1 = fastnoise.fbm(x, y, scale=max(140.0, w_half * 1.8), seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(55.0, w_half * 0.65), seed=seed + 29, octaves=2).astype(np.float32)
    if len(pts) >= 3:
        # User already sculpted the curve: apply organic wall roughness without shifting off their path
        d_eff = np.maximum(0.0, dist + n2 * (w_half * 0.24) + n1 * (w_half * 0.14))
    else:
        # Natural S-bend meander through the ridge so 2-point passes never look like straight bowling alleys
        meander = np.sin(math.pi * t) * (w_half * 0.35 * n1)
        wobbled = np.abs(across + meander) + n2 * (w_half * 0.22)
        end_a = np.hypot(x - a0[0], y - a0[1])
        end_b = np.hypot(x - b0[0], y - b0[1])
        d_eff = np.where(along < 0.0, end_a, np.where(along > L, end_b, wobbled))

    floor_z = za + (zb - za) * t + n2 * 2.5
    blend = _smoothstep(w_half + feather, w_half * 0.65, d_eff) * _smoothstep(-feather, 0.0, along) * _smoothstep(L + feather, L, along)
    if prot is not None:
        blend = blend * prot
    target = np.minimum(out, floor_z)
    out = out * (1.0 - blend) + target * blend
    changed = blend > 0.02
    out = local_thermal_erosion(out, changed, iterations=5, talus=9.2)
    imp_ov[(d_eff <= w_half * 0.90) & (along >= -25.0) & (along <= L + 25.0) & (blend > 0.25) & (slope_of(out) < IMPASSABLE_SLOPE)] = 0
    return np.clip(out, MIN_Z, MAX_Z), changed


def apply_pinch_choke(z: np.ndarray, x: np.ndarray, y: np.ndarray, a: tuple[float, float],
                      b: tuple[float, float], gap_width: float = 150.0, height: float = 115.0,
                      starts=(), protect_bases: bool = True, points: list[tuple[float, float]] | None = None):
    """Raise asymmetric, organically tapered twin mountain crags flanking A->B or a polyline choke."""
    out = z.astype(np.float32).copy()
    prot = _protect_mask(x, y, starts, protect_bases)
    pts = list(points) if (points and len(points) >= 2) else [a, b]
    a0, b0 = pts[0], pts[-1]
    t, dist, along, across, L = _polyline_projection(x, y, pts)
    seed = int(abs(a0[0] * 3 + b0[1] * 5)) % 99991
    n1 = fastnoise.fbm(x, y, scale=210.0, seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=85.0, seed=seed + 43, octaves=3).astype(np.float32)
    # Sharp ridged multifractal peaks so crags read as jagged mountain shoulders, not rectangular bricks!
    crag = np.clip(1.0 - np.abs(n1), 0.15, 1.0) ** 1.35 * (0.80 + 0.35 * n2)

    corridor = max(55.0, float(gap_width) * 0.5)
    if len(pts) >= 3:
        abs_ac = dist
        side_asym = 1.0 + 0.14 * n1
    else:
        meander = np.sin(math.pi * t) * (corridor * 0.28) * n1
        signed_ac = across + meander
        abs_ac = np.abs(signed_ac)
        side_asym = np.where(signed_ac >= 0.0, 1.0 + 0.18 * n1, 0.92 - 0.18 * n1)
    ridge_center = corridor + 125.0 * side_asym
    ridge_half = 125.0 * (0.85 + 0.30 * np.abs(n1))

    # Taper smoothly to natural mountain spurs at both ends (sin curve warped along length, NEVER boxy cut-offs!)
    t_warped = np.clip((along + n1 * 70.0) / max(1.0, L), 0.0, 1.0)
    along_env = np.maximum(0.0, np.sin(math.pi * t_warped)) ** 0.85
    # Keep the central walkable corridor completely clear!
    corridor_clear = _smoothstep(corridor * 0.85, corridor * 1.35, abs_ac)
    ridge_env = np.exp(-(((abs_ac - ridge_center + n2 * 38.0) / np.maximum(45.0, ridge_half)) ** 2))
    delta = ridge_env * along_env * corridor_clear * (float(height) * 1.15) * crag
    if prot is not None:
        delta = delta * prot
    out += delta
    changed = delta > 1.0
    out = local_thermal_erosion(out, changed, iterations=4, talus=11.5)
    return np.clip(out, MIN_Z, MAX_Z), changed


def apply_ford_or_channel(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                          a: tuple[float, float], b: tuple[float, float], width: float,
                          water_level: float | None, deepen: bool = False,
                          starts=(), protect_bases: bool = True, points: list[tuple[float, float]] | None = None):
    """Raise a natural, organically shaped shallow gravel ford across water, or deepen a sinuous channel (supports polylines)."""
    out = z.astype(np.float32).copy()
    prot = _protect_mask(x, y, starts, protect_bases)
    w_half = max(50.0, float(width) * 0.5)
    feather = w_half * 0.95
    pts = list(points) if (points and len(points) >= 2) else [a, b]
    a0, b0 = pts[0], pts[-1]
    t, dist, along, across, L = _polyline_projection(x, y, pts)
    seed = int(abs(a0[0] * 11 + b0[1] * 17)) % 99991
    n1 = fastnoise.fbm(x, y, scale=max(80.0, w_half * 1.3), seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(35.0, w_half * 0.5), seed=seed + 31, octaves=2).astype(np.float32)

    # Organic bank flare + sinuous wobble so fords/channels NEVER look like straight concrete bars!
    flare = 1.0 + 0.35 * ((2.0 * t - 1.0) ** 2) if not deepen else 1.0
    w_eff = w_half * flare
    wob_k = 0.28 if len(pts) >= 3 else 0.42
    d_wob = np.maximum(0.0, dist + (n1 * 0.7 + n2 * 0.3) * (w_eff * wob_k))
    blend = _smoothstep(w_eff + feather, w_eff * 0.58, d_wob) * _smoothstep(-feather, 10.0, along) * _smoothstep(L + feather, L - 10.0, along)
    if prot is not None:
        blend = blend * prot

    wl = float(water_level) if water_level is not None else max(15.0, float(np.percentile(out, 25)) - 4.0)
    new_water = wl if water_level is None else None
    if deepen:
        target = np.maximum(MIN_Z, wl - (22.0 + 4.0 * n2))
        out = np.minimum(out, out * (1.0 - blend) + target * blend)
        out = local_thermal_erosion(out, blend > 0.02, iterations=3, talus=8.5)
    else:
        # Walkable gravel shoal: ~2.6u below water_level with gentle ripples so armies wade cleanly
        target = np.maximum(MIN_Z, wl - 2.6 + 0.9 * n2)
        in_water = out < wl + 4.5
        out = np.where(in_water, out * (1.0 - blend) + np.maximum(out, target) * blend, out)
        # Grade steep riverbanks down into the ford entry/exit so armies walk smoothly off any steep bank!
        bank_collar = (
            (d_wob <= w_eff + feather * 1.45)
            & (along >= -feather * 1.5)
            & (along <= L + feather * 1.5)
            & (out >= wl - 3.8)
        )
        if prot is not None:
            bank_collar = bank_collar & (prot > 0.25)
        out = local_thermal_erosion(out, bank_collar, iterations=18, talus=0.0)
        # Keep the center shoal floor cleanly wadeable even beside steep cut banks
        shoal_core = (blend > 0.45) & (out < target)
        out = np.where(shoal_core, target, out)
        clear_corridor = (
            (d_wob <= w_eff * 1.05)
            & (along >= -feather)
            & (along <= L + feather)
            & (blend > 0.16)
            & (slope_of(out) < IMPASSABLE_SLOPE)
        )
        imp_ov[clear_corridor] = 0
    return np.clip(out, MIN_Z, MAX_Z), (blend > 0.02), new_water


# ====================================================================== 3. LANDFORM STAMPS
LANDFORM_STAMPS = ('canyon', 'hill', 'plateau', 'crater', 'ridge', 'basin', 'lake', 'island', 'dunes', 'pocket')


def _terrace_profile(u: np.ndarray, steps: int = 2, riser: float = 0.32) -> np.ndarray:
    """Stepped hillside profile matching generation/landforms.py:terrace."""
    k = np.floor(u * steps)
    frac = u * steps - k
    return (k + _smoothstep(1.0 - riser, 1.0, frac)) / steps


def apply_landform_stamp(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                         kind: str, cx: float, cy: float, radius: float = 360.0,
                         intensity: float = 1.0, end_pt: tuple[float, float] | None = None,
                         water_level: float | None = None, starts=(),
                         protect_bases: bool = True, seed: int = 101,
                         points: list[tuple[float, float]] | None = None,
                         opening_angle: float | None = None,
                         wall_thickness: float = 1.0,
                         opening_width: float = 60.0):
    """Integrate a generator-grade Middle-earth landform (matching landforms.py silhouettes & playability):
    Canyon, Ridge/Mountain Range (supports multi-point polylines!), Hill, Plateau (with 2 walkable ramps),
    Crater (with caldera breaches), Basin, Lake, Island (smooth buildable interior), Sand Dunes,
    and Fortified Pocket (Helm's Deep with rotatable gateway, scalable hill wall thickness & mouth width).
    Returns (new_z, changed_mask, new_water_level_or_None).
    """
    out = z.astype(np.float32).copy()
    r = max(90.0, min(1400.0, float(radius)))
    amp = max(0.25, min(2.2, float(intensity)))
    prot = _protect_mask(x, y, starts, protect_bases)
    new_water = None

    # Clean macro & medium fBm scales (NO pimply high-frequency cauliflower bumps!)
    n_macro = fastnoise.fbm(x, y, scale=max(180.0, r * 0.90), seed=seed, octaves=3).astype(np.float32)
    n_med = fastnoise.fbm(x, y, scale=max(100.0, r * 0.45), seed=seed + 71, octaves=2).astype(np.float32)

    poly_pts = list(points) if (points and len(points) >= 2) else None
    if poly_pts is not None:
        a_pt, b_pt = poly_pts[0], poly_pts[-1]
    elif end_pt is not None and math.hypot(end_pt[0] - cx, end_pt[1] - cy) >= 40.0:
        a_pt, b_pt = (float(cx), float(cy)), (float(end_pt[0]), float(end_pt[1]))
    else:
        a_pt, b_pt = (float(cx) - r * 0.90, float(cy)), (float(cx) + r * 0.90, float(cy))

    # Organic elongated radial frame (never a stamped geometric circle!)
    ang0 = (seed % 314) / 100.0
    ca, sa = math.cos(ang0), math.sin(ang0)
    rx0, ry0 = x - cx, y - cy
    u_rot = rx0 * ca + ry0 * sa
    v_rot = -rx0 * sa + ry0 * ca
    stretch = 1.28 if kind in ('hill', 'island', 'lake', 'basin', 'plateau') else 1.12
    d_ell = np.hypot(u_rot / stretch, v_rot * math.sqrt(stretch))
    wob_r = np.maximum(0.0, d_ell * (1.0 + 0.24 * n_macro + 0.08 * n_med))
    d_rad = np.hypot(rx0, ry0)

    # Local reference ground elevation (keeps stamps seamlessly seated into surrounding terrain)
    ring_m = (d_rad >= r * 0.65) & (d_rad <= r * 1.25)
    local_base = float(np.median(out[ring_m])) if ring_m.any() else float(np.median(out))
    wl = float(water_level) if water_level is not None else None

    delta = np.zeros(z.shape, dtype=np.float32)
    changed = np.zeros(z.shape, dtype=bool)

    if kind == 'canyon':
        # Sinuous meandering dry rocky gorge with steep canyon walls & walkable ramped mouths at both ends
        use_pts = poly_pts if poly_pts is not None else [a_pt, b_pt]
        t, dist, along, across, L = _polyline_projection(x, y, use_pts)
        gorge_w = max(85.0, min(r * 0.44, 240.0))
        if len(use_pts) >= 3:
            abs_ac = np.maximum(0.0, dist + n_macro * (gorge_w * 0.24) + n_med * (gorge_w * 0.14))
        else:
            s_curve = math.copysign(min(130.0, L * 0.16), (seed % 2) - 0.5) * np.sin(math.pi * 1.4 * t) * np.sin(math.pi * t)
            meander = s_curve + n_macro * (gorge_w * 0.65) + n_med * (gorge_w * 0.20)
            abs_ac = np.abs(across + meander)
        # Smooth walkable ramps down into both canyon mouths over ~240u
        mouth = _smoothstep(-gorge_w * 0.6, gorge_w * 1.1, along) * _smoothstep(L + gorge_w * 0.6, L - gorge_w * 1.1, along)
        wall = _smoothstep(gorge_w * 1.45, gorge_w * 0.68, abs_ac)
        rim = np.exp(-(((abs_ac - gorge_w * 1.75) / (gorge_w * 0.55)) ** 2)) * (0.85 + 0.25 * n_macro)
        # Carve deeply into hills, while keeping the canyon floor walkable & dry above water_level when starting on dry land!
        depth = 74.0 * amp
        carved = out - wall * depth * mouth + rim * (22.0 * amp) * mouth
        if wl is not None and local_base > wl + 12.0:
            # Keep canyon floor a dry rocky gorge (+5u above water) unless the map was already underwater there
            dry_floor = wl + 6.0 + 2.5 * n_med
            carved = np.where((out > wl + 2.0) & (wall * mouth > 0.05), np.maximum(carved, dry_floor), carved)
        w_prot = prot if prot is not None else 1.0
        out = out + (carved - out) * w_prot
        changed = (abs_ac < gorge_w * 2.6) & (mouth > 0.01)
        out = local_thermal_erosion(out, changed, iterations=4, talus=11.0)
        imp_ov[changed & (wall * mouth > 0.55) & (slope_of(out) < IMPASSABLE_SLOPE)] = 0
        return np.clip(out, MIN_Z, MAX_Z), changed, new_water

    elif kind == 'ridge':
        # Sweeping Middle-earth mountain range / ridge spine (supports multi-point curved ranges!)
        use_pts = poly_pts if poly_pts is not None else [a_pt, b_pt]
        t, dist, along, across, L = _polyline_projection(x, y, use_pts)
        ridge_w = max(110.0, min(r * 0.62, 340.0))
        if len(use_pts) >= 3:
            abs_ac = np.maximum(0.0, dist + n_macro * (ridge_w * 0.22) + n_med * (ridge_w * 0.12))
        else:
            s_curve = math.copysign(min(110.0, L * 0.14), (seed % 2) - 0.5) * np.sin(math.pi * t)
            meander = s_curve + n_macro * (ridge_w * 0.45)
            abs_ac = np.abs(across + meander)
        t_w = np.clip((along + n_macro * 75.0) / max(1.0, L), 0.0, 1.0)
        along_env = np.maximum(0.0, np.sin(math.pi * t_w)) ** 0.75
        # Clean triangular mountain ridge profile with macro ridged spine
        cross_p = np.clip(1.0 - abs_ac / (ridge_w * (1.25 + 0.25 * n_macro)), 0.0, 1.0) ** 1.45
        spine = 0.78 + 0.34 * (1.0 - np.abs(n_macro))
        delta = cross_p * along_env * spine * (128.0 * amp)
        changed = delta > 1.2

    elif kind == 'hill':
        # Smooth, walkable Middle-earth tactical hill with broad buildable grassy summit (NO unclimbable bullseye rings!)
        u = np.clip(1.0 - wob_r / r, 0.0, 1.0)
        u_flat = _smoothstep(0.0, 0.72, u)  # broad flat buildable summit over top 28%
        # Gentle organic shoulder variation while keeping slopes comfortably walkable (<0.55) all around
        shoulder = 0.88 + 0.18 * n_macro
        calm_w = (1.0 - _smoothstep(r * 0.85, r * 1.35, wob_r)) * (prot if prot is not None else 1.0)
        out = out * (1.0 - 0.45 * calm_w) + local_base * (0.45 * calm_w)
        delta = (u_flat ** 1.08) * shoulder * (76.0 * amp)
        changed = wob_r < r * 1.20

    elif kind == 'plateau':
        # Flat-topped Middle-earth mesa with steep rocky rim AND 2 natural walkable access ramps on opposite sides!
        edge = wob_r / r
        table = 1.0 - _smoothstep(0.76, 1.0, edge)
        crown = 0.08 * np.clip(1.0 - edge, 0.0, 1.0)
        # Cut 2 opposite natural access ramps into the cliff rim so armies can march onto the mesa!
        ang = np.arctan2(ry0, rx0)
        ramp_a1 = ang0 + 0.3
        ramp_a2 = ramp_a1 + math.pi
        da1 = np.abs(np.arctan2(np.sin(ang - ramp_a1), np.cos(ang - ramp_a1)))
        da2 = np.abs(np.arctan2(np.sin(ang - ramp_a2), np.cos(ang - ramp_a2)))
        ramp_mask = np.maximum(_smoothstep(0.46, 0.16, da1), _smoothstep(0.46, 0.16, da2))
        ramp_slope = 1.0 - _smoothstep(0.32, 1.18, edge)  # gentle climb from outside foot up to flat mesa top
        profile = table * (1.0 - ramp_mask) + np.maximum(table, ramp_slope) * ramp_mask + crown
        calm_w = (1.0 - _smoothstep(r * 0.85, r * 1.30, wob_r)) * (prot if prot is not None else 1.0)
        out = out * (1.0 - 0.55 * calm_w) + local_base * (0.55 * calm_w)
        delta = profile * (78.0 * amp)
        changed = wob_r < r * 1.25

    elif kind == 'crater':
        # Playable Middle-earth caldera (landforms.py:320) with 2 natural breached passes + dry arena floor!
        ring_r = r * 0.74
        ring_w = r * 0.19
        ring = np.exp(-(((wob_r - ring_r) / ring_w) ** 2))
        # Breach 2 opposite passes cleanly through the caldera wall so armies fight inside the crater!
        ang = np.arctan2(ry0, rx0)
        ba1 = ang0
        ba2 = ang0 + math.pi
        da1 = np.abs(np.arctan2(np.sin(ang - ba1), np.cos(ang - ba1)))
        da2 = np.abs(np.arctan2(np.sin(ang - ba2), np.cos(ang - ba2)))
        breach = _smoothstep(0.14, 0.44, np.minimum(da1, da2))
        bowl = 1.0 - _smoothstep(r * 0.45, r * 0.78, wob_r)
        calm_w = (1.0 - _smoothstep(r * 0.90, r * 1.35, wob_r)) * (prot if prot is not None else 1.0)
        out = out * (1.0 - 0.55 * calm_w) + local_base * (0.55 * calm_w)
        bowl_depth = 34.0 * amp
        if wl is not None and local_base > wl + 10.0:
            bowl_depth = min(bowl_depth, max(12.0, local_base - (wl + 5.0)))
        delta = ring * breach * (82.0 * amp) * (0.88 + 0.24 * n_macro) - bowl * bowl_depth
        changed = wob_r < r * 1.20

    elif kind == 'basin':
        # Smooth organic valley bowl (dry walkable hollow unless already near water level)
        bowl = 1.0 - _smoothstep(r * 0.35, r, wob_r)
        depth = 44.0 * amp
        if wl is not None and local_base > wl + 12.0:
            depth = min(depth, max(14.0, local_base - (wl + 4.5)))
        delta = -bowl * depth
        changed = bowl > 0.01

    elif kind == 'lake':
        # Natural sinuous lake with gently shelving sandy shores & deep blue center
        wl_use = float(water_level) if water_level is not None else max(18.0, float(np.percentile(out, 15)) - 5.0)
        if water_level is None:
            new_water = wl_use
        bank_env = _smoothstep(r * 1.35, r * 0.72, wob_r)
        bed_env = _smoothstep(r * 0.88, r * 0.34, wob_r)
        if prot is not None:
            bank_env = bank_env * prot
            bed_env = bed_env * prot
        shore_z = wl_use + 4.0 + 1.5 * n_med
        bed_z = np.maximum(MIN_Z, wl_use - (24.0 * amp) + 2.5 * n_med)
        target_z = shore_z * (1.0 - bed_env) + bed_z * bed_env
        out = np.where(bank_env > 0.01, np.minimum(out, out * (1.0 - bank_env) + target_z * bank_env), out)
        changed = bank_env > 0.015
        out = local_thermal_erosion(out, changed, iterations=4, talus=8.2)
        return np.clip(out, MIN_Z, MAX_Z), changed, new_water

    elif kind == 'island':
        # Smooth, buildable grassy Middle-earth island with organic headlands & sandy beaches!
        if wl is not None:
            env = _smoothstep(r * 1.12, r * 0.42, wob_r)
            crest = _smoothstep(r * 0.65, 0.0, wob_r)
            if prot is not None:
                env = env * prot
            land_h = wl + (22.0 * amp) + crest * (10.0 * amp) + n_macro * (4.5 * amp)
            out = np.maximum(out, out * (1.0 - env) + land_h * env)
            changed = env > 0.015
            imp_ov[(wob_r < r * 0.68) & (env > 0.35)] = 0
            out = local_thermal_erosion(out, changed, iterations=4, talus=7.5)
            return np.clip(out, MIN_Z, MAX_Z), changed, new_water
        # Dry map: create an island surrounded by a clean moat ring without flooding the rest of the map
        wl_use = max(14.0, float(np.percentile(out, 5)) - 6.0)
        new_water = wl_use
        moat = _smoothstep(r * 1.48, r * 1.05, wob_r) * _smoothstep(r * 0.62, r * 0.92, wob_r)
        isl = _smoothstep(r * 0.88, r * 0.46, wob_r)
        if prot is not None:
            moat = moat * prot
            isl = isl * prot
        moat_bed = max(MIN_Z, wl_use - 20.0)
        land_h = wl_use + (24.0 * amp) + n_macro * (4.5 * amp)
        out = np.where(moat > 0.02, np.minimum(out, out * (1.0 - moat) + moat_bed * moat), out)
        out = np.maximum(out, out * (1.0 - isl) + land_h * isl)
        changed = (moat > 0.02) | (isl > 0.02)
        imp_ov[(wob_r < r * 0.62) & (isl > 0.35)] = 0
        out = local_thermal_erosion(out, changed, iterations=4, talus=7.5)
        return np.clip(out, MIN_Z, MAX_Z), changed, new_water

    elif kind == 'dunes':
        # Sweeping, walkable Harad/Rhun wind-built sand dunes (landforms.py:365, ~210u wavelength, zero rock stripes!)
        _, _, _, _, L = _segment_projection(x, y, a_pt, b_pt)
        ux = (b_pt[0] - a_pt[0]) / max(1.0, L)
        uy = (b_pt[1] - a_pt[1]) / max(1.0, L)
        env = _smoothstep(r * 1.25, r * 0.25, d_rad)
        wave_len = max(175.0, min(280.0, r * 0.55))
        u_coord = x * ux + y * uy + 95.0 * n_macro
        crest = np.abs(np.sin(u_coord / wave_len * math.pi)) ** 0.72
        delta = env * (crest - 0.35) * (32.0 * amp)
        changed = env > 0.015

    elif kind == 'pocket':
        # Helm's Deep defensible mountain citadel:
        # - Rotatable opening direction (drag-to-aim OR explicit opening_angle slider)
        # - Scalable hill wall thickness (0.4x thin ridge collar -> 2.2x massive broad mountain bastion)
        # - Configurable gateway width (30..110 deg) with a cleanly graded walkable approach ramp!
        wt = max(0.4, min(2.2, float(wall_thickness or 1.0)))
        open_deg = max(25.0, min(120.0, float(opening_width or 60.0)))
        open_half = math.radians(open_deg) * 0.5
        if opening_angle is not None:
            ang_open = float(opening_angle)
        elif end_pt is not None and math.hypot(end_pt[0] - cx, end_pt[1] - cy) >= 30.0:
            ang_open = math.atan2(end_pt[1] - cy, end_pt[0] - cx)
        else:
            ang_open = 0.0

        # Use gently wobbled true radial distance so the fortress yard stays round & predictable
        wob_p = np.maximum(0.0, d_rad * (1.0 + 0.14 * n_macro + 0.06 * n_med))
        ang = np.arctan2(ry0, rx0)
        da = np.abs(np.arctan2(np.sin(ang - ang_open), np.cos(ang - ang_open)))

        # Wall center expands cleanly outward as thickness increases, preserving full interior buildable space!
        inner_yard_r = r * 0.56
        ring_w = r * 0.22 * wt
        ring_r = inner_yard_r + ring_w * 1.05
        outer_reach = ring_r + ring_w * 2.15

        # Clean gateway mouth opening + tapered flanking bastion cheeks
        mouth = _smoothstep(open_half * 0.52, open_half * 1.18, da)
        ring = np.exp(-(((wob_p - ring_r) / max(32.0, ring_w)) ** 2)) * mouth
        # Smooth organic mountain shoulder extending outward on thicker wall settings
        if wt > 1.05:
            shoulder = np.exp(-(((wob_p - (ring_r + ring_w * 0.65)) / max(45.0, ring_w * 1.15)) ** 2)) * mouth
            ring = np.maximum(ring, shoulder * (0.58 * min(1.0, (wt - 1.0) / 1.0)))

        # Interior buildable flat yard + smoothly graded entrance ramp leading straight out through the opening
        yard = _smoothstep(inner_yard_r * 1.16, inner_yard_r * 0.72, wob_p)
        ux_o, uy_o = math.cos(ang_open), math.sin(ang_open)
        along_o = rx0 * ux_o + ry0 * uy_o
        across_o = np.abs(-rx0 * uy_o + ry0 * ux_o)
        gate_w = max(70.0, r * math.sin(open_half) * 0.85)
        gate_ramp = (
            _smoothstep(gate_w * 1.35, gate_w * 0.65, across_o)
            * _smoothstep(inner_yard_r * 0.3, inner_yard_r * 0.75, along_o)
            * _smoothstep(outer_reach * 1.05, inner_yard_r * 0.95, along_o)
        )
        yard_h = local_base + (14.0 * amp)
        if wl is not None:
            yard_h = max(yard_h, wl + 10.0)
        calm_w = (1.0 - _smoothstep(outer_reach * 0.85, outer_reach * 1.18, wob_p)) * (prot if prot is not None else 1.0)
        out = out * (1.0 - 0.65 * calm_w) + local_base * (0.65 * calm_w)
        # Level interior yard cleanly and grade gateway mouth smoothly from yard_h down to local_base
        gate_t = np.clip((along_o - inner_yard_r * 0.70) / max(1.0, outer_reach * 0.95 - inner_yard_r * 0.70), 0.0, 1.0)
        gate_target = yard_h * (1.0 - gate_t) + local_base * gate_t
        w_prot_arr = prot if prot is not None else 1.0
        out = out * (1.0 - yard * 0.85 * w_prot_arr) + yard_h * (yard * 0.85 * w_prot_arr)
        out = out * (1.0 - gate_ramp * 0.85 * w_prot_arr) + gate_target * (gate_ramp * 0.85 * w_prot_arr)

        # Broad sweeping mountain rampart with organic ridged spine
        rampart = (0.82 + 0.30 * (1.0 - np.abs(n_macro)))
        delta = ring * (116.0 * amp) * rampart
        changed = wob_p < outer_reach * 1.15
        imp_ov[(wob_p < inner_yard_r * 0.96) | (gate_ramp > 0.35)] = 0

    else:
        return out, changed, new_water

    if prot is not None:
        delta = delta * prot
    out = out + delta
    if kind in ('hill', 'plateau', 'basin', 'dunes'):
        out = local_thermal_erosion(out, changed, iterations=4, talus=9.5)
    else:
        out = local_thermal_erosion(out, changed, iterations=4, talus=11.5)
    if kind in ('hill', 'plateau', 'basin', 'crater', 'dunes', 'pocket'):
        imp_ov[changed & (slope_of(out) < IMPASSABLE_SLOPE)] = 0
    return np.clip(out, MIN_Z, MAX_Z), changed, new_water


# ====================================================================== 4. BRIDGES (seat_bridges)
# Verified authentic retail BFME2 WALK_ON_TOP_OF_WALL bridge objects with exact W3D P1/R1/R2 + PIVOT metrics:
# `angle_offset`: 0.0 for local-Y-spanning meshes, +pi/2 for local-X-spanning meshes (ElvenBridge, GenericTreeBridge).
BRIDGE_KITS = {
    'IronHillsBridge01': dict(
        length=474.0, width=167.0, base=-1.0, angle_offset=0.0, style=0,
        label='Iron Hills Stone Bridge', hint='Wide heavy dwarven stone span (474×167u)',
    ),
    'ShireBridge': dict(
        length=258.0, width=124.0, base=9.0, angle_offset=0.0, style=1,
        label='Shire Arched Bridge', hint='Compact country stone arch (258×124u)',
    ),
    'RivBridge': dict(
        length=465.0, width=224.0, base=-106.5, angle_offset=0.0, style=2,
        label='Rivendell Grand Bridge', hint='Broad marble elven causeway (465×224u)',
    ),
    # GondorIthilienBridge left out: its texture (gbithbrdg.tga) is missing from the game's files, so it draws
    # broken in game (tools/test_assets.py).
    'ElvenBridge': dict(
        length=216.0, width=102.0, base=-3.0, angle_offset=math.pi * 0.5, style=4,
        label='Lothlórien Elven Bridge', hint='Slender ornate elven crossing (216×102u)',
    ),
    'GenericTreeBridge': dict(
        length=256.0, width=102.0, base=-37.0, angle_offset=math.pi * 0.5, style=5,
        label='Woodland Timber Bridge', hint='Natural fallen-log / timber crossing (256×102u)',
    ),
    'LavaBridge': dict(
        length=196.0, width=65.0, base=-27.0, angle_offset=0.0, style=6,
        label='Mordor Obsidian Bridge', hint='Dark narrow volcanic arch (196×65u)',
    ),
}


def bridge_geometry(cx: float, cy: float, angle: float, template: str, scale: float = 1.0) -> dict:
    """Compute authentic BFME2 bridge deck axis & ramp endpoints matching underground.seat_bridges & W3D meshes."""
    kit = BRIDGE_KITS.get(template, BRIDGE_KITS['IronHillsBridge01'])
    sc = max(0.5, min(2.0, float(scale or 1.0)))
    # Y-axis bridges store angle = atan2(-ux, uy); X-axis bridges store angle = atan2(-ux, uy) - pi/2.
    eff_angle = float(angle) + float(kit.get('angle_offset', 0.0))
    ux, uy = -math.sin(eff_angle), math.cos(eff_angle)
    length = kit['length'] * sc
    width = kit['width'] * sc
    half = length * 0.5
    return {
        'ux': ux, 'uy': uy, 'eff_angle': eff_angle,
        'length': length, 'width': width, 'half': half, 'hw': width * 0.5,
        'a': (float(cx) - ux * half, float(cy) - uy * half),
        'b': (float(cx) + ux * half, float(cy) + uy * half),
        'base': kit['base'] * sc,
    }


def bridge_deck_mask_xy(x: np.ndarray, y: np.ndarray, cx: float, cy: float, angle: float,
                        template: str, scale: float = 1.0,
                        extra_len: float = 15.0, width_mult: float = 0.95) -> np.ndarray:
    """Boolean mask of grid cells covered by an oriented BFME2 walk-on-top bridge deck."""
    g = bridge_geometry(cx, cy, angle, template, scale)
    rx, ry = x - float(cx), y - float(cy)
    along = np.abs(rx * g['ux'] + ry * g['uy'])
    across = np.abs(-rx * g['uy'] + ry * g['ux'])
    return (along <= g['half'] + float(extra_len)) & (across <= g['hw'] * float(width_mult))


MAX_BRIDGE_SPAN = 1800.0
MAX_BRIDGE_WATER_GAP = 1550.0
BRIDGE_SHORE_SEARCH = 560.0


def add_bridge_between(z: np.ndarray, x: np.ndarray, y: np.ndarray, imp_ov: np.ndarray,
                       a: tuple[float, float], b: tuple[float, float], border: int,
                       water_level: float | None, below: bool = False,
                       template: str = 'auto'):
    """Seat a BFME2 walk-on-top bridge across water, a chasm, or a gully from Bank A to Bank B.

    - Auto-snaps endpoints clicked inside water/chasm outward onto dry banks (up to 560u).
    - Supports 'auto' (ShireBridge <=235u surface, IronHillsBridge01 wide/underground) OR any verified kit in BRIDGE_KITS.
    - Builds sweeping C1 smooth-filleted coastal headlands when the water gap exceeds 82% of the bridge length (up to 1,550u gap / 1,800u bank-to-bank).
    - Grades independent C2 quintic longitudinal approach ramps on BOTH banks (adaptive to height differences so low banks never get flat shelves and high banks never get sunken pits).
    - Clears under-span water/chasm smoothly and marks deck cells walkable (-1).
    Returns (new_z, bridge_obj_dict_or_None, changed_mask, message).
    """
    H, W = z.shape
    ex = float((W - 2 * border) * CELL)
    ey = float((H - 2 * border) * CELL)
    empty = np.zeros(z.shape, dtype=bool)

    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    L = math.hypot(bx - ax, by - ay)
    if L < 60.0:
        return z, None, empty, 'Span too short — drag (or click Bank A then Bank B) at least 60u apart.'
    if L > MAX_BRIDGE_SPAN:
        return z, None, empty, f'Crossing is too wide (>{int(MAX_BRIDGE_SPAN):,}u) — build land closer or pick a narrower strait.'
    edge = 60.0
    if not (edge <= ax <= ex - edge and edge <= ay <= ey - edge and edge <= bx <= ex - edge and edge <= by <= ey - edge):
        return z, None, empty, 'Both bridge banks must stay inside the playable map area.'

    out = z.astype(np.float32).copy()
    ux, uy = (bx - ax) / L, (by - ay) / L
    has_water = (water_level is not None) and (not below)
    wl = float(water_level) if has_water else None

    if below:
        abyss_m = out < (UNDERGROUND_FLOOR - 65.0)
        gap = abyss_m
        dry = (~abyss_m) & (imp_ov != 1) & (slope_of(out) < IMPASSABLE_SLOPE)
        low = UNDERGROUND_CHASM
    elif has_water:
        gap = out < (wl - 0.5)
        dry = out >= (wl + 1.0)
        low = max(MIN_Z, wl - 18.0)
    else:
        gap = np.zeros(z.shape, dtype=bool)
        dry = np.ones(z.shape, dtype=bool)
        low = max(MIN_Z, float(np.percentile(out, 20)) - 18.0)

    def _cell(px: float, py: float):
        rr = int(round(py / CELL)) + border
        cc = int(round(px / CELL)) + border
        return rr, cc

    def _in_play(px: float, py: float) -> bool:
        return edge <= px <= ex - edge and edge <= py <= ey - edge

    def _is_gap(px: float, py: float) -> bool:
        rr, cc = _cell(px, py)
        return 0 <= rr < H and 0 <= cc < W and bool(gap[rr, cc])

    def _is_dry(px: float, py: float) -> bool:
        rr, cc = _cell(px, py)
        return 0 <= rr < H and 0 <= cc < W and bool(dry[rr, cc])

    # Auto-extend if the user clicked an endpoint inside water/chasm, walking outward to find the real shore
    if _is_gap(ax, ay):
        found = None
        for step in np.arange(15.0, BRIDGE_SHORE_SEARCH + 1.0, 15.0):
            tx, ty = ax - ux * step, ay - uy * step
            if not _in_play(tx, ty):
                break
            if _is_dry(tx, ty):
                tx2, ty2 = tx - ux * 40.0, ty - uy * 40.0
                found = (tx2, ty2) if (_in_play(tx2, ty2) and _is_dry(tx2, ty2)) else (tx, ty)
                break
        if found is None:
            return z, None, empty, 'Could not find dry land behind Bank A — start closer to a shore.'
        ax, ay = found

    if _is_gap(bx, by):
        found = None
        for step in np.arange(15.0, BRIDGE_SHORE_SEARCH + 1.0, 15.0):
            tx, ty = bx + ux * step, by + uy * step
            if not _in_play(tx, ty):
                break
            if _is_dry(tx, ty):
                tx2, ty2 = tx + ux * 40.0, ty + uy * 40.0
                found = (tx2, ty2) if (_in_play(tx2, ty2) and _is_dry(tx2, ty2)) else (tx, ty)
                break
        if found is None:
            return z, None, empty, 'Could not find dry land behind Bank B — end closer to a shore.'
        bx, by = found

    L = math.hypot(bx - ax, by - ay)
    if L > MAX_BRIDGE_SPAN:
        return z, None, empty, f'Distance between dry banks ({int(round(L))}u) exceeds {int(MAX_BRIDGE_SPAN):,}u — build land closer first.'
    ux, uy = (bx - ax) / L, (by - ay) / L

    # Sample A -> B and locate the dominant contiguous water/chasm span (never tricked by a tiny puddle behind a bank!)
    samples = np.arange(0.0, L + 1.0, 10.0)
    wet_flags = [_is_gap(ax + ux * float(s), ay + uy * float(s)) for s in samples]
    intervals = []
    run_s = None
    for idx_s, is_w in enumerate(wet_flags):
        if is_w and run_s is None:
            run_s = idx_s
        elif (not is_w) and run_s is not None:
            intervals.append((run_s, idx_s - 1))
            run_s = None
    if run_s is not None:
        intervals.append((run_s, len(wet_flags) - 1))

    if intervals:
        # Merge micro dry bars <= 25u inside the same strait so sandbars don't split one river crossing
        merged = [intervals[0]]
        for s_i, e_i in intervals[1:]:
            ps_i, pe_i = merged[-1]
            if (samples[s_i] - samples[pe_i]) <= 30.0:
                merged[-1] = (ps_i, e_i)
            else:
                merged.append((s_i, e_i))
        # Pick widest contiguous water span (tie-break closest to crossing midpoint)
        best_i = max(
            merged,
            key=lambda iv: (samples[iv[1]] - samples[iv[0]], -abs(0.5 * (samples[iv[0]] + samples[iv[1]]) - 0.5 * L)),
        )
        g0 = float(samples[best_i[0]])
        g1 = float(samples[best_i[1]]) + 10.0
        carved_gully = False
    else:
        # No existing water/chasm along span: carve a clean narrow channel/gully across the middle 46%
        g0 = L * 0.27
        g1 = L * 0.73
        carved_gully = True

    gap_w = max(40.0, g1 - g0)
    if gap_w > MAX_BRIDGE_WATER_GAP:
        return z, None, empty, f'Open water gap ({int(round(gap_w))}u) exceeds {int(MAX_BRIDGE_WATER_GAP):,}u — build an island or narrow the strait first.'

    # Pick requested BFME2 bridge kit or authentic default matching underground.seat_bridges
    req_tpl = str(template or 'auto').strip()
    if req_tpl in BRIDGE_KITS:
        tpl = req_tpl
    elif (not below) and gap_w <= 235.0:
        tpl = 'ShireBridge'
    else:
        tpl = 'IronHillsBridge01'
    kit = BRIDGE_KITS[tpl]
    # Allow gentle scale up to 1.24x so wide rivers need shorter headlands and bridge proportions stay heroic
    sc = max(0.85, min(1.24, gap_w / (0.68 * kit['length'])))
    length = kit['length'] * sc
    half = length * 0.5
    hw = kit['width'] * sc * 0.5
    most_span = 0.82 * length

    mid = 0.5 * (g0 + g1)
    cx = ax + ux * mid
    cy = ay + uy * mid
    lo, hi = mid - half, mid + half
    if gap_w > most_span:
        j0 = mid - most_span * 0.5
        j1 = mid + most_span * 0.5
        used_jetties = True
    else:
        j0, j1 = g0, g1
        used_jetties = False

    # Measure dry walkable terrain height on EACH bank independently (filtering out steep cliff outliers!)
    sl_orig = slope_of(out)

    def _bank_height(s_pos: float, rad: float = 75.0) -> float | None:
        px = ax + ux * max(0.0, min(L, s_pos))
        py = ay + uy * max(0.0, min(L, s_pos))
        dist_m = np.hypot(x - px, y - py) <= rad
        m_walk = dist_m & dry & (sl_orig < CLIFF_SLOPE)
        if m_walk.any():
            return float(np.median(out[m_walk]))
        m_dry = dist_m & dry
        if m_dry.any():
            return float(np.median(out[m_dry]))
        rr, cc = _cell(px, py)
        if 0 <= rr < H and 0 <= cc < W:
            return float(out[rr, cc])
        return None

    ha = _bank_height(max(0.0, g0 - 45.0))
    hb = _bank_height(min(L, g1 + 45.0))
    vals = [v for v in (ha, hb) if v is not None]
    if below:
        bank_h = float(np.mean(vals)) if vals else UNDERGROUND_FLOOR
    else:
        if len(vals) == 2:
            lo_b, hi_b = min(vals), max(vals)
            # Bias slightly toward the lower dry bank when uneven (a gentle cut into a hillside looks far more natural than an earthen tower on a flat meadow!)
            if has_water and lo_b >= wl + 7.5 and (hi_b - lo_b) > 12.0:
                bank_h = lo_b + min(22.0, (hi_b - lo_b) * 0.42)
            else:
                bank_h = 0.5 * (lo_b + hi_b)
        else:
            bank_h = vals[0] if vals else ((wl + 10.0) if has_water else float(np.median(out)))
        if has_water:
            # Ensure bridge banks sit cleanly above the water plane (matching stock river bridges)
            bank_h = max(bank_h, wl + 8.5)
    ha_eff = ha if ha is not None else bank_h
    hb_eff = hb if hb is not None else bank_h

    # Coordinate frame along & signed across the crossing line A -> B
    rx, ry = x - ax, y - ay
    along = rx * ux + ry * uy
    ac_signed = -rx * uy + ry * ux
    across = np.abs(ac_signed)

    # Local bounding window wide enough for full adaptive approach grades & sweeping coastal fillets
    dh_a = abs(bank_h - ha_eff)
    dh_b = abs(bank_h - hb_eff)
    grade_len_a = float(np.clip(110.0 + dh_a / 0.20, 115.0, 340.0))
    grade_len_b = float(np.clip(110.0 + dh_b / 0.20, 115.0, 340.0))
    pad_box = max(420.0, half + max(grade_len_a, grade_len_b) + 220.0)
    win = (np.abs(x - cx) <= pad_box + 0.5 * L) & (np.abs(y - cy) <= pad_box + 0.5 * L)
    ys_w, xs_w = np.nonzero(win)
    r0, r1 = int(ys_w.min()), int(ys_w.max()) + 1
    c0, c1 = int(xs_w.min()), int(xs_w.max()) + 1

    sx_l = x[r0:r1, c0:c1]
    sy_l = y[r0:r1, c0:c1]
    al_l = along[r0:r1, c0:c1]
    ac_s_l = ac_signed[r0:r1, c0:c1]
    ac_l = across[r0:r1, c0:c1]
    orig_l = out[r0:r1, c0:c1].copy()

    seed_b = (int(abs(cx) * 7.3 + abs(cy) * 13.7) % 9000) + 511
    n_macro = fastnoise.fbm(sx_l, sy_l, scale=155.0, seed=seed_b, octaves=2).astype(np.float32)
    n_detail = fastnoise.fbm(sx_l, sy_l, scale=56.0, seed=seed_b + 71, octaves=2).astype(np.float32)
    n_wob = (0.65 * n_macro + 0.35 * n_detail).astype(np.float32)

    # Separate low-frequency terrain form from high-frequency natural surface micro-relief (preserved outside stone ramps!)
    smooth_orig_l = local_thermal_erosion(orig_l, np.ones(orig_l.shape, dtype=bool), iterations=12, talus=0.0)
    micro_relief_l = orig_l - smooth_orig_l

    # Signed distance to the real existing dry shoreline (negative on dry land, positive in water/chasm).
    from mapworkshop.mapkit.relief import distance_to
    gap_l = gap[r0:r1, c0:c1]
    if gap_l.any() and (~gap_l).any():
        dist_from_land = distance_to(~gap_l).astype(np.float32) * CELL
        dist_from_gap = distance_to(gap_l).astype(np.float32) * CELL
        sdf_shore = np.where(gap_l, dist_from_land, -dist_from_gap)
    elif gap_l.any():
        sdf_shore = np.full(orig_l.shape, 999.0, dtype=np.float32)
    else:
        sdf_shore = np.full(orig_l.shape, -999.0, dtype=np.float32)

    drop_h = max(14.0, bank_h - ((wl - 14.0) if has_water else low))
    # Gentle natural coastal slope (~0.28–0.32, well under CLIFF_SLOPE=0.52 so shorelines look lush and gradual!)
    slope_run = max(115.0, min(230.0, drop_h / 0.30))

    def _smin(da: np.ndarray, db: np.ndarray, k: float) -> np.ndarray:
        """C1 polynomial smooth minimum — creates organic sweeping concave coastal fillets."""
        h_s = np.clip(0.5 + 0.5 * (db - da) / max(1.0, k), 0.0, 1.0)
        return db * (1.0 - h_s) + da * h_s - k * h_s * (1.0 - h_s)

    def _quintic(t: np.ndarray) -> np.ndarray:
        t = np.clip(t, 0.0, 1.0)
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)

    def _build_end_approach(s_tip: float, s_ramp: float, s_shore: float, sign: float, grade_len: float):
        """Return (w_land, target_h, hard_seat, w_jetty_fill, d_in_arr) for one bridge end.
        `sign = +1` for End A (inland is smaller `along`), `-1` for End B (inland is larger `along`)."""
        d_in = sign * (s_tip - al_l)   # 0 at abutment nose, >0 moving inland, <0 out over open span
        jetty_len = max(0.0, sign * (s_tip - s_shore))
        ramp_len = max(22.0, sign * (s_tip - s_ramp) + 10.0)

        # 1. Tight flat stone ramp landing pad directly under the bridge mouth
        d_seat_in = np.maximum(0.0, np.maximum(4.0 - d_in, d_in - ramp_len))
        d_seat_ac = np.maximum(0.0, ac_l - max(14.0, hw - 2.0))
        d_seat = np.hypot(d_seat_in, d_seat_ac)
        hard_seat = _smoothstep(18.0, 4.0, d_seat)

        # 2. C2 quintic longitudinal graded roadway funnel tying bank_h smoothly into existing terrain `smooth_orig_l`!
        #    Moving inland past the ramp lip, the target height glides continuously from `bank_h` -> `smooth_orig_l`
        #    while the approach fan widens organically with an adaptive lateral transition (zero ledges, zero pits!).
        u_long = np.clip((d_in - ramp_len) / max(80.0, grade_len), 0.0, 1.0)
        t_long = _quintic(u_long)
        # Longitudinal envelope: 1.0 along ramp, smoothly fading to 0.0 at ramp_len + grade_len
        w_long = (1.0 - t_long) * _smoothstep(-8.0, 12.0, d_in)
        # Flared lateral corridor widens gradually into the landscape + adapts to local elevation delta
        flare_hw = hw * (1.04 + 0.65 * t_long) + 14.0 * n_wob
        local_dh = np.abs(bank_h - smooth_orig_l)
        lat_fade = np.maximum(95.0 + 75.0 * t_long, local_dh / 0.25) + 22.0 * n_wob
        w_lat = _quintic(1.0 - np.clip((ac_l - flare_hw) / np.maximum(45.0, lat_fade), 0.0, 1.0))
        w_approach_fan = w_long * w_lat

        # On dry land behind a bank-to-bank bridge, keep the inland fan strictly on the landward side of the shoreline
        if has_water and not (used_jetties and jetty_len > 4.0):
            # Follows the real (curved) shoreline: a straight cut across the axis left ruler-straight
            # banks wherever the shore ran slantwise to the bridge.
            # Behind the ramp's end the land is always built up, water or not (another channel of a braided
            # river, an inlet): the ramp must come down on dry ground.
            shore_guard = np.maximum(_smoothstep(14.0 + 8.0 * n_wob, -12.0, sdf_shore),
                                     _smoothstep(ramp_len - 30.0, ramp_len + 4.0, d_in))
            w_approach_fan = w_approach_fan * shore_guard
            ramp_soft = _smoothstep(68.0 + 18.0 * n_wob, 6.0, d_seat) * shore_guard
        else:
            ramp_soft = _smoothstep(68.0 + 18.0 * n_wob, 6.0, d_seat)

        w_inland = np.maximum(hard_seat, np.maximum(ramp_soft * 0.85, w_approach_fan))
        # Target height on the inland fan: blends smoothly from `bank_h` at ramp lip into `smooth_orig_l` inland!
        # (So even if Bank B is 25u higher than Bank A, the bridge ramp smoothly climbs up into Bank B like a real road!)
        grade_blend = _quintic(np.clip((d_in - ramp_len * 0.85) / max(85.0, grade_len * 0.92), 0.0, 1.0))
        target_inland = bank_h * (1.0 - grade_blend) + smooth_orig_l * grade_blend
        target_inland = np.where(hard_seat > 0.85, bank_h, target_inland)

        # 3. Sweeping organic coastal headland / peninsula when bridging wide water (`used_jetties`)
        w_jetty = np.zeros(orig_l.shape, dtype=np.float32)
        crown_l = np.zeros(orig_l.shape, dtype=np.float32)
        if used_jetties and jetty_len > 4.0:
            s0, s1 = 10.0, jetty_len + 46.0
            t_j = np.clip((d_in - s0) / max(45.0, s1 - s0), 0.0, 1.0)
            # Subtle organic S-curve spit wobble (strictly 0 at both the bridge lip and coastal root!)
            bend_dir = 1.0 if ((seed_b + (0 if sign > 0 else 1)) % 2 == 0) else -1.0
            bend_amp = min(26.0, jetty_len * 0.11) * bend_dir
            ac_curved = np.abs(ac_s_l - bend_amp * np.sin(math.pi * t_j))
            # Natural progressive coastal flare (narrow near bridge nose, sweeping wider into the shore)
            flare_w = min(105.0, jetty_len * 0.38) * (t_j ** 1.15)
            wob_w = (24.0 + 20.0 * t_j) * n_wob * _smoothstep(4.0, 42.0, d_in)
            jetty_r = (hw + 12.0) + flare_w + wob_w
            d_axis = np.maximum(0.0, np.maximum(s0 - d_in, d_in - s1))
            sdf_jetty = np.hypot(d_axis, ac_curved) - np.maximum(hw + 6.0, jetty_r)

            # Wide C1 smooth-union with the real existing coastline -> graceful sweeping capes & coves!
            fillet_k = min(265.0, max(110.0, jetty_len * 1.15 + 75.0))
            sdf_union = _smin(sdf_shore, sdf_jetty, fillet_k)

            added_delta = np.maximum(0.0, sdf_shore - sdf_union)
            fillet_mask = _smoothstep(2.0, 28.0, added_delta)
            w_profile = _quintic(1.0 - np.clip((sdf_union + 14.0) / np.maximum(55.0, slope_run + 30.0 * n_wob), 0.0, 1.0))
            span_guard = _smoothstep(-28.0, 18.0, d_in)
            w_jetty = w_profile * fillet_mask * span_guard
            w_spine = _quintic(1.0 - np.clip((sdf_jetty + 10.0) / np.maximum(50.0, slope_run * 0.92 + 24.0 * n_wob), 0.0, 1.0)) * span_guard
            w_jetty = np.maximum(w_jetty, w_spine)
            # Subtle natural earth crowning on peninsula flanks (prevents flat tabletop appearance!)
            crown_l = (1.0 - hard_seat) * w_jetty * (1.0 - w_jetty) * (4.5 * n_detail - 1.5)
        elif has_water:
            # Bank-to-bank crossing: softly bolster immediate shoreline dips strictly beneath the ramp footing
            w_jetty = _smoothstep(48.0 + 16.0 * n_wob, 0.0, d_seat) * _smoothstep(10.0 + 8.0 * n_wob, -10.0, sdf_shore)

        # On newly raised coastal headlands (in gap_l), transition smoothly from bank_h at nose to shore height at root
        target_jetty = np.where(gap_l, bank_h + crown_l, target_inland)
        w_tot = np.maximum(w_inland, w_jetty)
        # Weight blend between headland target and graded inland target
        t_mix = np.clip(w_jetty / np.maximum(1e-4, w_jetty + w_inland), 0.0, 1.0)
        target_h = np.where(gap_l, target_jetty, target_inland * (1.0 - t_mix * 0.35) + bank_h * (t_mix * 0.35))
        target_h = np.where(hard_seat > 0.75, bank_h, target_h)
        return w_tot, target_h, hard_seat, w_jetty, d_in

    w_a, th_a, seat_a, jet_a, din_a = _build_end_approach(j0 - 2.0, lo, g0, +1.0, grade_len_a)
    w_b, th_b, seat_b, jet_b, din_b = _build_end_approach(j1 + 2.0, hi, g1, -1.0, grade_len_b)
    w_app_l = np.maximum(w_a, w_b)
    core_l = np.maximum(seat_a, seat_b)
    jet_l = np.maximum(jet_a, jet_b)
    # Pick target elevation from whichever bridge end dominates at each cell (smooth partition of unity)
    w_sum = np.maximum(1e-5, w_a + w_b)
    target_l = (th_a * w_a + th_b * w_b) / w_sum

    if below:
        # Don't bulldoze surrounding Moria cavern rock walls outside the approach corridor
        w_app_l = np.where(orig_l > bank_h + 45.0, w_app_l * _smoothstep(hw + 65.0, hw + 18.0, ac_l), w_app_l)

    blended_l = orig_l * (1.0 - w_app_l) + target_l * w_app_l
    # On existing higher dry coastal terrain along a jetty fillet, avoid carving down hills that sit outside the graded roadbed
    out_l = np.where((~gap_l) & (core_l < 0.05) & (jet_l > w_app_l * 0.55), np.maximum(orig_l, blended_l), blended_l)

    w_approach = np.zeros(z.shape, dtype=np.float32)
    w_approach[r0:r1, c0:c1] = w_app_l
    core_full = np.zeros(z.shape, dtype=np.float32)
    core_full[r0:r1, c0:c1] = core_l
    out[r0:r1, c0:c1] = out_l
    changed = w_approach > 0.015

    # 2. Clearance under the span. Over water or a chasm only what is already water/chasm is deepened (after
    #    any headlands), more the further from the shore, so nothing wades or walks beneath the deck and the
    #    shoreline stays where it was: cutting the deck's whole footprint out of the land left a straight-sided
    #    box of water and a wall at each ramp end. Ground under the deck that stands above the banks is
    #    lowered to them. Only a crossing with no gap at all still gets a gully carved for it.
    under_target = min(low, bank_h - 18.0)
    if carved_gully and has_water and (bank_h - wl > 50.0):
        under_target = max(MIN_Z, bank_h - 24.0)
    span_w = np.zeros(z.shape, dtype=np.float32)
    if carved_gully:
        span_half = max(16.0, 0.5 * (j1 - j0))
        span_mid = 0.5 * (j0 + j1)
        inner_half = max(4.0, span_half - 36.0)
        d_span_cap = np.hypot(
            np.maximum(0.0, np.abs(al_l - span_mid) - inner_half),
            np.maximum(0.0, ac_l - hw * 0.72),
        )
        span_fade = max(76.0, min(125.0, drop_h / 0.38))
        span_w_l = _smoothstep(span_fade + 16.0 * n_detail, 12.0, d_span_cap)
        span_w_l = span_w_l * _smoothstep(26.0, -22.0, np.maximum(din_a, din_b))
    else:
        cur_l = out[r0:r1, c0:c1]
        gap_now = cur_l < ((UNDERGROUND_FLOOR - 65.0) if below else (wl - 0.5))
        if gap_now.any() and (~gap_now).any():
            into_gap = distance_to(~gap_now).astype(np.float32) * CELL
        else:
            into_gap = np.where(gap_now, 999.0, 0.0).astype(np.float32)
        ramp_in = float(np.clip(0.3 * gap_w, 16.0, 44.0))
        foot = (_smoothstep(hw + 60.0 + 22.0 * n_wob, hw + 6.0, ac_l)
                * _smoothstep(lo - 40.0, lo + 10.0, al_l) * _smoothstep(hi + 40.0, hi - 10.0, al_l))
        span_w_l = np.where(gap_now, _smoothstep(0.0, ramp_in + 10.0 * n_wob, into_gap) * foot, 0.0)
        # ground under the deck higher than the banks would poke through it
        hump = (~gap_now) & (cur_l > bank_h + 2.0) & (core_l < 0.5)
        if hump.any():
            under = _smoothstep(hw + 30.0, hw - 6.0, ac_l) * _smoothstep(lo, lo + 30.0, al_l) * _smoothstep(hi, hi - 30.0, al_l)
            cur_l = np.where(hump, cur_l * (1.0 - under) + (bank_h + 2.0) * under, cur_l)
            out[r0:r1, c0:c1] = cur_l
            hump_full = np.zeros(z.shape, dtype=bool)
            hump_full[r0:r1, c0:c1] = hump & (under > 0.02)
            changed |= hump_full
    span_w[r0:r1, c0:c1] = span_w_l
    span_mask = span_w > 0.02
    if span_mask.any():
        carved_z = out * (1.0 - span_w) + under_target * span_w
        out = np.where(span_mask, np.minimum(out, carved_z), out)
        changed |= span_mask

    # 3. Multi-pass organic diffusion strictly on the transition collar + slope-capped talus guard
    #    so both bridge approaches melt invisibly into hills, flats, and shores with zero sharp rims!
    collar = changed & (core_full < 0.85) & (span_w < 0.82)
    out = local_thermal_erosion(out, collar, iterations=18, talus=0.0)
    out = local_thermal_erosion(out, changed & (core_full < 0.92), iterations=4, talus=6.0)
    # Restore natural high-frequency micro-relief on dry banks outside the flat stone ramp seat (zero bald ovals!)
    grain_w = np.where((~gap_l) & (w_app_l > 0.015), 0.85 * (1.0 - core_l) * _smoothstep(0.015, 0.22, w_app_l), 0.0)
    out[r0:r1, c0:c1] = out[r0:r1, c0:c1] + micro_relief_l * grain_w
    out = np.clip(out, MIN_Z, MAX_Z)

    # 4. Clear impassability on approach ramps/headlands and mark the bridge deck explicitly walkable (-1)
    imp_ov[w_approach > 0.35] = 0
    angle = math.atan2(-ux, uy) - float(kit.get('angle_offset', 0.0))
    deck = bridge_deck_mask_xy(x, y, cx, cy, angle, tpl, sc, extra_len=20.0, width_mult=0.95)
    imp_ov[deck] = -1

    mr = max(0, min(H - 1, int(round(cy / CELL)) + border))
    mc = max(0, min(W - 1, int(round(cx / CELL)) + border))
    base_h = bank_h + kit['base'] * sc
    rel_z = float(base_h - float(out[mr, mc]))
    geom = bridge_geometry(cx, cy, angle, tpl, sc)
    obj = dict(
        template=tpl, x=float(cx), y=float(cy), z=rel_z, angle=float(angle), scale=float(round(sc, 3)),
        a=geom['a'], b=geom['b'], length=float(geom['length']), width=float(geom['width']),
    )
    label = kit.get('label', tpl)
    extra_note = ' with natural headlands' if used_jetties else (' over carved gully' if carved_gully else '')
    return out, obj, changed, f'Built {label}{extra_note} ({int(round(length))}u span).'


# ====================================================================== 5. MOVE ISLAND & CAVERN TOOLS
def move_island(z: np.ndarray, labels: np.ndarray, imp_ov: np.ndarray,
                x: np.ndarray, y: np.ndarray, border: int,
                src: tuple[float, float], dst: tuple[float, float],
                water_level: float | None, objects: list[dict]):
    """Flood-select a connected island (+ coastal shelf & shoreline ports) and relocate it smoothly."""
    if water_level is None:
        return z, labels, objects, 'Move Island requires a map with water (use Water Level or Carve Water first).'

    H, W = z.shape
    wl = float(water_level)
    sr = int(round(src[1] / CELL)) + border
    sc = int(round(src[0] / CELL)) + border
    if not (0 <= sr < H and 0 <= sc < W):
        return z, labels, objects, 'Pick a point inside the map.'

    above = z > (wl + 0.5)
    if not above[sr, sc]:
        return z, labels, objects, 'Click directly on an island (above water) to lift it.'

    island = fastflood.flood(above, [(sr, sc)])
    inner = np.zeros((H, W), dtype=bool)
    if border > 0:
        inner[border:H - border, border:W - border] = True
    else:
        inner[:] = True

    total_playable = max(1, int(inner.sum()))
    play_area = int((island & inner).sum())
    total_land = max(1, int((above & inner).sum()))
    if play_area > total_playable * 0.54 or (play_area > total_land * 0.78 and play_area > total_playable * 0.28):
        return z, labels, objects, 'That landmass is a main continent — click a distinct island instead.'
    if play_area < 12:
        return z, labels, objects, 'That islet is too small to relocate.'

    dr = int(round((dst[1] - src[1]) / CELL))
    dc = int(round((dst[0] - src[0]) / CELL))
    if abs(dr) < 2 and abs(dc) < 2:
        return z, labels, objects, 'Drag the island further to move it.'

    # Guard against dragging a player fortress off the playable map edge
    ex = float((W - 2 * border) * CELL)
    ey = float((H - 2 * border) * CELL)
    dx_u, dy_u = dc * CELL, dr * CELL
    d_coast = distance_to(island) * CELL
    for o in objects:
        props = {k: v for k, _, v in o.get('properties', ())}
        if str(props.get('waypointName') or '').startswith('Player_'):
            ox, oy = float(o['x']), float(o['y'])
            orr = int(round(oy / CELL)) + border
            occ = int(round(ox / CELL)) + border
            if 0 <= orr < H and 0 <= occ < W and island[orr, occ]:
                nx, ny = ox + dx_u, oy + dy_u
                margin = min(220.0, min(ex, ey) * 0.12)
                if not (margin <= nx <= ex - margin and margin <= ny <= ey - margin):
                    return z, labels, objects, 'Target destination would push a player fortress too close to the map border.'

    # Lift the island PLUS its natural shallow underwater shelf (55u) for seamless shoreline blending
    shelf_w = 55.0
    carry = d_coast <= shelf_w
    w_carry = _smoothstep(shelf_w, 0.0, d_coast)

    # Natural undulating seabed depth matching existing ocean floor
    deep_water = z < (wl - 4.0)
    base_bed = float(np.median(z[deep_water])) if deep_water.any() else (wl - 18.0)
    base_bed = max(MIN_Z, min(wl - 10.0, max(wl - 24.0, base_bed)))
    bed_n = fastnoise.fbm(x, y, scale=260.0, seed=71, octaves=2)
    seabed_field = np.clip(base_bed + 2.5 * bed_n, MIN_Z, wl - 6.0).astype(np.float32)

    ys, xs = np.nonzero(carry)
    r0, r1 = int(ys.min()), int(ys.max()) + 1
    c0, c1 = int(xs.min()), int(xs.max()) + 1
    patch_w = w_carry[r0:r1, c0:c1].copy()
    patch_dry = island[r0:r1, c0:c1].copy()
    patch_z = z[r0:r1, c0:c1].copy()
    patch_lbl = labels[r0:r1, c0:c1].copy()
    patch_imp = imp_ov[r0:r1, c0:c1].copy()

    # If the lifted island was clipped by a map edge and gets dragged INWARD into open water,
    # sculpt an organic fBm-warped natural coastline along that newly exposed edge instead of a straight knife-cut!
    ph, pw = patch_z.shape
    pr_grid, pc_grid = np.meshgrid(np.arange(ph, dtype=np.float32), np.arange(pw, dtype=np.float32), indexing='ij')
    px_sub, py_sub = x[r0:r1, c0:c1], y[r0:r1, c0:c1]
    exposed_taper = np.ones((ph, pw), dtype=np.float32)
    taper_lo = max(25.0, float(border) * CELL * 0.45)
    taper_hi_x = float(border) * CELL + min(135.0, max(60.0, pw * CELL * 0.28))
    taper_hi_y = float(border) * CELL + min(135.0, max(60.0, ph * CELL * 0.28))
    coast_n1 = fastnoise.fbm(px_sub, py_sub, scale=320.0, seed=131, octaves=3)
    coast_n2 = fastnoise.fbm(px_sub + 900.0, py_sub - 600.0, scale=115.0, seed=132, octaves=2)
    coast_jit = 85.0 * coast_n1 + 32.0 * coast_n2
    has_exposed = False
    if c1 >= W - 2 and dc < 0:
        e_dist = (float(W - 1 - c0) - pc_grid) * CELL
        exposed_taper = np.minimum(exposed_taper, _smoothstep(taper_lo, taper_hi_x, e_dist + coast_jit))
        has_exposed = True
    if c0 <= 1 and dc > 0:
        e_dist = (pc_grid + float(c0)) * CELL
        exposed_taper = np.minimum(exposed_taper, _smoothstep(taper_lo, taper_hi_x, e_dist + coast_jit))
        has_exposed = True
    if r1 >= H - 2 and dr < 0:
        e_dist = (float(H - 1 - r0) - pr_grid) * CELL
        exposed_taper = np.minimum(exposed_taper, _smoothstep(taper_lo, taper_hi_y, e_dist + coast_jit))
        has_exposed = True
    if r0 <= 1 and dr > 0:
        e_dist = (pr_grid + float(r0)) * CELL
        exposed_taper = np.minimum(exposed_taper, _smoothstep(taper_lo, taper_hi_y, e_dist + coast_jit))
        has_exposed = True
    if has_exposed:
        bed_sub = seabed_field[r0:r1, c0:c1]
        patch_z = bed_sub + (patch_z - bed_sub) * exposed_taper
        patch_w = patch_w * np.clip(exposed_taper * 1.35, 0.0, 1.0)
        patch_dry = patch_dry & (patch_z > wl + 0.5)
        patch_imp = np.where(patch_dry, patch_imp, 0)

    # Check destination overlaps map bounds meaningfully
    nr0, nc0 = r0 + dr, c0 + dc
    pr0 = max(0, -nr0)
    pc0 = max(0, -nc0)
    pr1 = min(r1 - r0, H - nr0)
    pc1 = min(c1 - c0, W - nc0)
    if pr1 <= pr0 or pc1 <= pc0 or not patch_dry[pr0:pr1, pc0:pc1].any():
        return z, labels, objects, 'Target position is outside the map bounds.'

    out_z = z.astype(np.float32).copy()
    out_lbl = labels.copy()

    # Smoothly sink old island + shelf without pulling down any adjacent neighbor island across a strait
    other_land = above & (~island)
    if other_land.any():
        other_guard = _smoothstep(14.0, 52.0, distance_to(other_land) * CELL)
    else:
        other_guard = np.ones((H, W), dtype=np.float32)
    w_vac = w_carry * other_guard
    vac_z = out_z * (1.0 - w_vac) + seabed_field * w_vac
    out_z = np.where(carry, np.minimum(out_z, vac_z), out_z)
    imp_ov[island] = 0

    # Paste island + smooth coastal shelf at destination
    tr0, tr1 = nr0 + pr0, nr0 + pr1
    tc0, tc1 = nc0 + pc0, nc0 + pc1
    w_sub = patch_w[pr0:pr1, pc0:pc1]
    dry_sub = patch_dry[pr0:pr1, pc0:pc1]
    pz_sub = patch_z[pr0:pr1, pc0:pc1]
    pl_sub = patch_lbl[pr0:pr1, pc0:pc1]
    pi_sub = patch_imp[pr0:pr1, pc0:pc1]

    dst_z = out_z[tr0:tr1, tc0:tc1]
    blended_z = dst_z * (1.0 - w_sub) + pz_sub * w_sub
    out_z[tr0:tr1, tc0:tc1] = np.where(w_sub > 0.01, np.maximum(dst_z, blended_z), dst_z)
    # Preserve the island's original authentic interior textures verbatim!
    lbl_keep = dry_sub | ((w_sub > 0.58) & (out_z[tr0:tr1, tc0:tc1] > wl - 1.5))
    out_lbl[tr0:tr1, tc0:tc1] = np.where(lbl_keep, pl_sub, out_lbl[tr0:tr1, tc0:tc1])
    imp_ov[tr0:tr1, tc0:tc1] = np.where(dry_sub, pi_sub, imp_ov[tr0:tr1, tc0:tc1])

    # Gently relax ONLY the vacated seabed & new coastal shelf seam (keep island interior untouched!)
    dst_shelf = np.zeros((H, W), dtype=bool)
    dst_shelf[tr0:tr1, tc0:tc1] = (w_sub > 0.01) & (~dry_sub)
    relax_ring = carry | dst_shelf
    out_z = local_thermal_erosion(out_z, relax_ring, iterations=3, talus=9.5)

    # Translate enclosed objects (plus shoreline ports & docks sitting right at the island's water edge!)
    moved_objs = 0
    for o in objects:
        ox, oy = float(o['x']), float(o['y'])
        orr = int(round(oy / CELL)) + border
        occ = int(round(ox / CELL)) + border
        if not (0 <= orr < H and 0 <= occ < W):
            continue
        tpl = str(o.get('template', ''))
        is_shore_dock = tpl in ('ShipWright', 'CaptureFlag', 'LB_LightHouse', 'LBBoatRepairShack', 'ElvenShipwreck01', 'ElvenShipwreck02')
        on_island = bool(island[orr, occ]) or (is_shore_dock and float(d_coast[orr, occ]) <= 34.0)
        if on_island:
            o['x'] = max(20.0, min(ex - 20.0, ox + dx_u))
            o['y'] = max(20.0, min(ey - 20.0, oy + dy_u))
            moved_objs += 1

    return np.clip(out_z, MIN_Z, MAX_Z), out_lbl, objects, f'Moved island ({play_area} cells, {moved_objs} objects).'


def underground_masks(z: np.ndarray, imp_ov: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute true (open_floor, rock_wall, abyss) masks on any flat or multi-level Moria map."""
    sl = slope_of(z)
    abyss = z < (UNDERGROUND_FLOOR - 65.0)
    imp = (sl > IMPASSABLE_SLOPE) | abyss
    imp = np.where(imp_ov == 1, True, np.where(imp_ov == -1, False, imp))
    open_mask = (~imp) & (~abyss)
    rock_mask = (~open_mask) & (~abyss)
    return open_mask, rock_mask, abyss


def _estimate_floor_field(z: np.ndarray, open_mask: np.ndarray) -> np.ndarray:
    """Smoothly estimate local cavern floor elevation everywhere (even under rock walls) for multi-level Moria maps."""
    H, W = z.shape
    if not open_mask.any():
        return np.full((H, W), UNDERGROUND_FLOOR, dtype=np.float32)
    step = 4
    ch, cw = max(8, H // step), max(8, W // step)
    ht, wt = ch * step, cw * step
    om = open_mask[:ht, :wt].reshape(ch, step, cw, step)
    zm = z[:ht, :wt].reshape(ch, step, cw, step)
    cnt = om.sum(axis=(1, 3)).astype(np.float32)
    val = np.where(om, zm, 0.0).sum(axis=(1, 3)).astype(np.float32)
    known = cnt > 0
    default_h = float(np.median(z[open_mask]))
    grid = np.where(known, val / np.maximum(cnt, 1.0), default_h).astype(np.float32)
    # Fast Jacobi diffusion of known open-floor heights into rock regions
    for _ in range(36):
        pad = np.pad(grid, 1, mode='edge')
        avg = 0.25 * (pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:])
        grid = np.where(known, grid, avg)
    # One gentle smoothing pass so rock-buried floor transitions are smooth ramps
    for _ in range(3):
        pad = np.pad(grid, 1, mode='edge')
        grid = (4 * grid + pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:]) / 8.0
    im = Image.fromarray(grid, mode='F').resize((W, H), Image.Resampling.BILINEAR)
    return np.asarray(im, dtype=np.float32)


def _underground_palette_roles(palette: list[str], labels: np.ndarray,
                               open_mask: np.ndarray, rock_mask: np.ndarray,
                               abyss_mask: np.ndarray) -> dict[str, int]:
    """Read this Moria map's ACTUAL floor, rock, cliff, and black-abyss texture indices."""
    n = len(palette)
    if n == 0:
        return {'floor1': 0, 'floor2': 0, 'floor3': 0, 'rock': 0, 'cliff': 0, 'abyss': 0}
    low = [p.lower() for p in palette]
    cliff_i = next((i for i in range(n - 1, -1, -1) if 'cliff' in low[i]), n - 1)
    abyss_i = next((i for i, p in enumerate(low) if 'parking' in p), None)
    if abyss_i is None and abyss_mask.any():
        vals, cnts = np.unique(labels[abyss_mask], return_counts=True)
        abyss_i = int(vals[int(np.argmax(cnts))])
    rock_i = None
    if rock_mask.any():
        rm = labels[rock_mask]
        rm_nc = rm[rm != cliff_i]
        src = rm_nc if rm_nc.size else rm
        vals, cnts = np.unique(src, return_counts=True)
        rock_i = int(vals[int(np.argmax(cnts))])
    if rock_i is None:
        rock_i = abyss_i if abyss_i is not None else cliff_i
    if abyss_i is None:
        abyss_i = rock_i

    floor_list = []
    if open_mask.any():
        vals, cnts = np.unique(labels[open_mask], return_counts=True)
        order = np.argsort(-cnts)
        for idx in order:
            li = int(vals[idx])
            if li not in (cliff_i, abyss_i, rock_i) or len(vals) <= 2:
                floor_list.append(li)
            if len(floor_list) >= 3:
                break
    if not floor_list:
        floor_list = [next((i for i in range(n) if i not in (cliff_i, rock_i, abyss_i)), 0)]
    while len(floor_list) < 3:
        floor_list.append(floor_list[-1])
    return {
        'floor1': floor_list[0], 'floor2': floor_list[1], 'floor3': floor_list[2],
        'rock': rock_i, 'cliff': cliff_i, 'abyss': abyss_i,
    }


def _carve_organic_tunnel_mask(x: np.ndarray, y: np.ndarray, a: tuple[float, float],
                               b: tuple[float, float], half_w: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Meandering living-rock Moria gallery mask + progress t in [0, 1] along A -> B."""
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    dx, dy = bx - ax, by - ay
    L = max(1.0, math.hypot(dx, dy))
    ux, uy = dx / L, dy / L
    rx, ry = x - ax, y - ay
    along = rx * ux + ry * uy
    across = -rx * uy + ry * ux
    t = np.clip(along / L, 0.0, 1.0)
    # Gentle natural S-bend + organic living-rock wall roughness (matches underground.py tunnels)
    bend_amp = min(130.0, L * 0.14) * (1.0 if (seed % 2 == 0) else -1.0)
    bend_freq = 1.0 if L < 650.0 else 1.5
    centerline_off = bend_amp * np.sin(math.pi * bend_freq * t) * np.sin(math.pi * t)
    n1 = fastnoise.fbm(x, y, scale=max(90.0, half_w * 1.4), seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(40.0, half_w * 0.55), seed=seed + 37, octaves=2).astype(np.float32)
    w_var = half_w * (1.0 + 0.24 * n1 + 0.14 * n2)
    d_lat = np.abs(across - centerline_off)
    # Rounded organic end caps at A and B (never square brick corners!)
    end_a = np.hypot(x - ax, y - ay) <= w_var * 1.05
    end_b = np.hypot(x - bx, y - by) <= w_var * 1.05
    body = (along >= 0.0) & (along <= L) & (d_lat <= w_var)
    return (body | end_a | end_b), t.astype(np.float32)


def _carve_organic_polyline_mask(x: np.ndarray, y: np.ndarray, pts: list[tuple[float, float]],
                                 half_w: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Meandering living-rock Moria gallery/chasm mask following a multi-point polyline."""
    if len(pts) <= 2:
        return _carve_organic_tunnel_mask(x, y, pts[0], pts[-1], half_w, seed)
    t, dist, _along, _across, _L = _polyline_projection(x, y, pts)
    n1 = fastnoise.fbm(x, y, scale=max(90.0, half_w * 1.4), seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(40.0, half_w * 0.55), seed=seed + 37, octaves=2).astype(np.float32)
    w_var = half_w * (1.0 + 0.24 * n1 + 0.14 * n2)
    return (dist <= w_var), t.astype(np.float32)


def _rebuild_cavern_region(z: np.ndarray, labels: np.ndarray, imp_ov: np.ndarray,
                           x: np.ndarray, y: np.ndarray, palette: list[str],
                           old_open: np.ndarray, new_open: np.ndarray,
                           old_abyss: np.ndarray, new_abyss: np.ndarray,
                           floor_field: np.ndarray, dirty: np.ndarray, seed: int,
                           preserve_labels: np.ndarray | None = None):
    """Rebuild living-rock walls (45u smoothstep), floor micro-relief, black abysses (85u ramp),
    impassability, and authentic Moria palette textures inside `dirty`."""
    from mapworkshop.mapkit.relief import distance_to

    out_z = z.astype(np.float32).copy()
    out_lbl = labels.copy()
    if not dirty.any():
        return out_z, out_lbl

    H, W = z.shape
    old_rock = (~old_open) & (~old_abyss)
    roles = _underground_palette_roles(palette, labels, old_open, old_rock, old_abyss)

    ys, xs = np.nonzero(dirty)
    pad = 12
    r0, r1 = max(0, int(ys.min()) - pad), min(H, int(ys.max()) + pad + 1)
    c0, c1 = max(0, int(xs.min()) - pad), min(W, int(xs.max()) + pad + 1)

    sx, sy = x[r0:r1, c0:c1], y[r0:r1, c0:c1]
    sub_z = out_z[r0:r1, c0:c1]
    sub_lbl = out_lbl[r0:r1, c0:c1]
    sub_imp = imp_ov[r0:r1, c0:c1]
    sub_old_o = old_open[r0:r1, c0:c1]
    sub_new_o = new_open[r0:r1, c0:c1]
    sub_new_a = new_abyss[r0:r1, c0:c1]
    sub_fl = floor_field[r0:r1, c0:c1]
    sub_dirty = dirty[r0:r1, c0:c1]

    # Exact underground.py living-rock height equation (underground.py:1367-1371, 1493)
    depth_rock = distance_to(sub_new_o) * CELL
    crown = fastnoise.fbm(sx, sy, scale=650.0, seed=seed + 940, octaves=3).astype(np.float32)
    micro = fastnoise.fbm(sx, sy, scale=210.0, seed=seed + 941, octaves=2).astype(np.float32)
    z_open = sub_fl + 2.5 + 1.5 * micro
    z_rock = sub_fl + _smoothstep(0.0, 45.0, depth_rock) * (70.0 + 30.0 * crown)
    z_target = np.where(sub_new_o, z_open, z_rock)

    if sub_new_a.any():
        depth_ab = distance_to(~sub_new_a) * CELL
        z_ab = sub_fl - 300.0 * _smoothstep(0.0, 85.0, depth_ab)
        z_target = np.where(sub_new_a, z_ab, z_target)

    # Blend smoothly only on unchanged border cells; flipped cells and their 45u wall lip take full target height
    flipped = (sub_new_o != sub_old_o) | (sub_new_a != old_abyss[r0:r1, c0:c1])
    dist_flip = distance_to(flipped) * CELL if flipped.any() else np.full(sub_z.shape, 999.0, dtype=np.float32)
    wall_zone = dist_flip <= 65.0
    fade_outer = _smoothstep(95.0, 45.0, dist_flip)
    w_blend = np.where(wall_zone, 1.0, fade_outer) * sub_dirty.astype(np.float32)
    # Keep untouched existing open floor smooth over a wide 110u transition so tunnels never form steep step creases
    keep_old_floor = sub_old_o & sub_new_o & (~sub_new_a) & (~flipped)
    w_blend = np.where(keep_old_floor, w_blend * _smoothstep(120.0, 15.0, dist_flip), w_blend)
    sub_z_new = sub_z * (1.0 - w_blend) + z_target * w_blend
    # Relax newly opened floor gently so multi-level ramps & former abyss crossings NEVER leave steep impassable creases
    open_edit = sub_dirty & sub_new_o & (~sub_new_a) & (dist_flip <= 95.0)
    if open_edit.any():
        op_mask = sub_new_o & (~sub_new_a)
        op_pad = np.pad(op_mask, 1, mode='edge')
        for _ in range(8):
            pad_z = np.pad(sub_z_new, 1, mode='edge')
            sm = (4.0 * sub_z_new
                  + np.where(op_pad[:-2, 1:-1], pad_z[:-2, 1:-1], sub_z_new)
                  + np.where(op_pad[2:, 1:-1], pad_z[2:, 1:-1], sub_z_new)
                  + np.where(op_pad[1:-1, :-2], pad_z[1:-1, :-2], sub_z_new)
                  + np.where(op_pad[1:-1, 2:], pad_z[1:-1, 2:], sub_z_new)) / 8.0
            sub_z_new = np.where(open_edit, sm, sub_z_new)
    out_z[r0:r1, c0:c1] = np.clip(sub_z_new, MIN_Z, MAX_Z)

    # Update imp_ov cleanly inside edited area
    upd_imp = sub_dirty & (wall_zone | flipped)
    sub_imp[upd_imp & sub_new_o & (~sub_new_a)] = 0
    sub_imp[upd_imp & ((~sub_new_o) | sub_new_a)] = 1
    imp_ov[r0:r1, c0:c1] = sub_imp

    # Authentic Moria multi-role texture repaint (underground.paint_labels:1958-1987)
    sub_sl = slope_of(out_z[r0:r1, c0:c1])
    mid = fastnoise.fbm(sx, sy, scale=280.0, seed=seed + 980, octaves=3)
    fine = fastnoise.fbm(sx, sy, scale=85.0, seed=seed + 981, octaves=2)
    mottled_floor = np.full(sub_lbl.shape, roles['floor1'], dtype=np.int16)
    mottled_floor[mid > 0.15] = roles['floor2']
    mottled_floor[(mid < -0.25) & (fine > 0.0)] = roles['floor3']

    repaint = sub_dirty & (wall_zone | flipped)
    # 1. Newly opened floor gets mottled cavern floor (or preserved moved-room floor labels if provided)
    new_floor = repaint & sub_new_o & (~sub_new_a) & (~sub_old_o)
    if preserve_labels is not None:
        sub_pres = preserve_labels[r0:r1, c0:c1]
        sub_lbl = np.where(new_floor & (sub_pres >= 0), sub_pres, np.where(new_floor, mottled_floor, sub_lbl))
    else:
        sub_lbl = np.where(new_floor, mottled_floor, sub_lbl)
    # Also fix any former cliff lip that is now flat open floor
    flat_now = repaint & sub_new_o & (~sub_new_a) & (sub_sl < 0.65) & (
        (sub_lbl == roles['cliff']) | (sub_lbl == roles['rock']) | (sub_lbl == roles['abyss'])
    )
    sub_lbl = np.where(flat_now, mottled_floor, sub_lbl)
    # 2. Solid rock tops get rock texture
    sub_lbl = np.where(repaint & (~sub_new_o) & (~sub_new_a), roles['rock'], sub_lbl)
    # 3. Steep walls & chasm lips get cliff texture
    sub_lbl = np.where(repaint & (sub_sl >= 0.78), roles['cliff'], sub_lbl)
    # 4. Abyss void gets jet-black ParkingLotType1a from DARK_BELOW (85u) down (underground.py:1984)
    sub_lbl = np.where(
        repaint & sub_new_a & ((sub_sl <= 0.78) | (out_z[r0:r1, c0:c1] < sub_fl - 85.0)),
        roles['abyss'], sub_lbl,
    )
    out_lbl[r0:r1, c0:c1] = sub_lbl
    return out_z, out_lbl


def apply_cavern_sculpt(z: np.ndarray, labels: np.ndarray, imp_ov: np.ndarray,
                        x: np.ndarray, y: np.ndarray, border: int,
                        mode: str, a: tuple[float, float], b: tuple[float, float] | None,
                        radius: float, objects: list[dict], palette: list[str] | None = None,
                        points: list[tuple[float, float]] | None = None):
    """Underground Moria Cavern Sculptor (living-rock architecture matching underground.py):
    carve_hall, carve_tunnel, fill_wall, carve_chasm, move_room.
    Works seamlessly on flat AND multi-level (shelves/terraces/sunken) Moria maps.
    """
    from mapworkshop.mapkit.relief import distance_to

    H, W = z.shape
    pal = list(palette or [])
    r = max(65.0, min(650.0, float(radius)))
    ax, ay = float(a[0]), float(a[1])
    seed = int(abs(ax * 5 + ay * 9 + r * 3)) % 99991

    open_mask, rock_mask, abyss_mask = underground_masks(z, imp_ov)
    floor_field = _estimate_floor_field(z, open_mask)

    n1 = fastnoise.fbm(x, y, scale=max(85.0, r * 0.55), seed=seed, octaves=3).astype(np.float32)
    n2 = fastnoise.fbm(x, y, scale=max(38.0, r * 0.22), seed=seed + 53, octaves=2).astype(np.float32)

    if mode == 'move_room':
        if b is None or math.dist(a, b) < 40.0:
            return z, labels, objects, 'Drag from an open cavern chamber to its new location (at least 40u).'
        sr = int(round(ay / CELL)) + border
        sc = int(round(ax / CELL)) + border
        if not (0 <= sr < H and 0 <= sc < W):
            return z, labels, objects, 'Pick a point inside the cavern.'
        if not open_mask[sr, sc]:
            return z, labels, objects, 'Click directly on an open cavern floor to move that chamber.'

        # Smart living-rock chamber segmentation: follow the chamber's TRUE walls and break ONLY at narrow tunnel necks!
        wall_d = distance_to(~open_mask) * CELL
        center_wd = float(wall_d[sr, sc])
        dist_click = np.hypot(x - ax, y - ay)
        probe_mask = open_mask & (dist_click <= max(r, center_wd * 1.25))
        local_peak = float(wall_d[probe_mask].max()) if probe_mask.any() else center_wd
        max_r = max(240.0, r * 1.35, local_peak * 2.05)

        total_open = max(1, int(open_mask.sum()))
        room = None
        for cut_frac in (0.42, 0.50, 0.58):
            neck_cut = max(62.0, min(local_peak * cut_frac, 155.0))
            core_cand = open_mask & (dist_click <= max_r) & (
                (wall_d >= neck_cut) | (dist_click <= max(65.0, center_wd * 0.55))
            )
            core_room = fastflood.flood(core_cand, [(sr, sc)])
            if int(core_room.sum()) < 20:
                continue
            d_core = distance_to(core_room) * CELL
            other_cores = open_mask & (wall_d >= neck_cut) & (~core_room)
            if other_cores.any():
                d_other = distance_to(other_cores) * CELL
                cand_room = open_mask & (d_core <= neck_cut + 45.0) & (d_core <= d_other + 15.0)
            else:
                cand_room = open_mask & (d_core <= neck_cut + 45.0)
            cand_room = fastflood.flood(cand_room, [(sr, sc)])
            if int(cand_room.sum()) <= total_open * 0.54:
                room = cand_room
                break
        if room is None:
            # Narrow gallery fallback: organically warped pocket (never punching a doughnut hole in a mega-cavern)
            if local_peak >= 220.0:
                return z, labels, objects, 'That cavern is too wide/open to lift as one room — pinch its entrances with Fill Wall first.'
            warped_d = dist_click + n1 * (r * 0.22) + n2 * (r * 0.10)
            room = fastflood.flood(open_mask & (warped_d <= max(180.0, r * 1.15)), [(sr, sc)])
        if int(room.sum()) < 16:
            return z, labels, objects, 'Cavern pocket is too small to relocate.'
        # Absorb tiny isolated rim pockets (< 180 cells) around the chamber perimeter so sealing leaves ZERO ring slivers
        rem_open = open_mask & (~room)
        if rem_open.any():
            rim_cand = rem_open & (distance_to(room) * CELL <= 60.0)
            ry_rim, rx_rim = np.nonzero(rim_cand)
            checked = np.zeros((H, W), dtype=bool)
            for rr_i, cc_i in zip(ry_rim[::4], rx_rim[::4]):
                if not checked[rr_i, cc_i]:
                    comp = fastflood.flood(rem_open, [(int(rr_i), int(cc_i))])
                    checked |= comp
                    if int(comp.sum()) < 180:
                        room |= comp

        # Remember entrance neck points where this room connected to the rest of the mine
        rest_open = open_mask & (~room)
        neck_mask = room & (distance_to(rest_open) * CELL <= 28.0) if rest_open.any() else np.zeros((H, W), bool)

        dr = int(round((b[1] - ay) / CELL))
        dc = int(round((b[0] - ax) / CELL))
        ys, xs = np.nonzero(room)
        r0, r1, c0, c1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        pmask = room[r0:r1, c0:c1]
        pl = labels[r0:r1, c0:c1].copy()

        nr0, nc0 = r0 + dr, c0 + dc
        pr0, pc0 = max(0, -nr0), max(0, -nc0)
        pr1, pc1 = min(r1 - r0, H - nr0), min(c1 - c0, W - nc0)
        if pr1 <= pr0 or pc1 <= pc0:
            return z, labels, objects, 'Target location is outside the cavern bounds.'
        tr0, tr1, tc0, tc1 = nr0 + pr0, nr0 + pr1, nc0 + pc0, nc0 + pc1
        msub = pmask[pr0:pr1, pc0:pc1]

        shifted_room = np.zeros((H, W), dtype=bool)
        shifted_room[tr0:tr1, tc0:tc1] = msub
        pres_lbl = np.full((H, W), -1, dtype=np.int16)
        pres_lbl[tr0:tr1, tc0:tc1] = np.where(msub, pl[pr0:pr1, pc0:pc1], -1)

        new_open = rest_open | shifted_room
        new_abyss = abyss_mask & (~shifted_room)
        dirty = room | shifted_room

        # Auto-reconnect: if the moved chamber became detached from the rest of the cavern, carve a natural gallery!
        auto_linked = False
        if rest_open.any():
            touches = (distance_to(rest_open) * CELL <= 25.0) & shifted_room
            if not touches.any():
                # Find closest point in rest_open (preferring original neck entrance if close!)
                dst_cx, dst_cy = float(b[0]), float(b[1])
                cand_mask = (rest_open & (distance_to(neck_mask) * CELL <= 45.0)) if neck_mask.any() else rest_open
                ry_c, rx_c = np.nonzero(cand_mask)
                if not ry_c.size:
                    ry_c, rx_c = np.nonzero(rest_open)
                if ry_c.size:
                    cx_all = (rx_c - border) * CELL
                    cy_all = (ry_c - border) * CELL
                    d_all = np.hypot(cx_all - dst_cx, cy_all - dst_cy)
                    best_i = int(np.argmin(d_all))
                    if float(d_all[best_i]) <= 1050.0:
                        nx_p, ny_p = float(cx_all[best_i]), float(cy_all[best_i])
                        tun_m, tun_t = _carve_organic_tunnel_mask(x, y, (dst_cx, dst_cy), (nx_p, ny_p), 95.0, seed + 19)
                        new_open = new_open | tun_m
                        new_abyss = new_abyss & (~tun_m)
                        dirty = dirty | tun_m
                        # Smoothly ramp tunnel floor between moved room height and anchor floor height
                        hr_a = float(floor_field[max(0, min(H - 1, int(round(dst_cy / CELL)) + border)),
                                                 max(0, min(W - 1, int(round(dst_cx / CELL)) + border))])
                        hr_b = float(floor_field[int(ry_c[best_i]), int(rx_c[best_i])])
                        floor_field = np.where(tun_m, hr_a + (hr_b - hr_a) * tun_t, floor_field)
                        auto_linked = True

        # Expand dirty slightly so 45u wall lips around both vacated & pasted rooms rebuild seamlessly
        dirty_exp = distance_to(dirty) * CELL <= 95.0
        out_z, out_lbl = _rebuild_cavern_region(
            z, labels, imp_ov, x, y, pal,
            open_mask, new_open, abyss_mask, new_abyss,
            floor_field, dirty_exp, seed, preserve_labels=pres_lbl,
        )

        # Translate enclosed objects cleanly
        dx_u, dy_u = dc * CELL, dr * CELL
        moved = 0
        for o in objects:
            orr = int(round(float(o['y']) / CELL)) + border
            occ = int(round(float(o['x']) / CELL)) + border
            if 0 <= orr < H and 0 <= occ < W and room[orr, occ]:
                o['x'] = max(40.0, min((W - 2 * border) * CELL - 40.0, float(o['x']) + dx_u))
                o['y'] = max(40.0, min((H - 2 * border) * CELL - 40.0, float(o['y']) + dy_u))
                moved += 1
        link_txt = ' + connected gallery' if auto_linked else ''
        return out_z, out_lbl, objects, f'Relocated cavern chamber ({int(room.sum())} cells, {moved} objects{link_txt}).'

    if mode == 'carve_tunnel':
        poly_pts = list(points) if (points and len(points) >= 2) else ([a, b] if b is not None else [])
        total_len = sum(math.dist(p0, p1) for p0, p1 in zip(poly_pts, poly_pts[1:])) if len(poly_pts) >= 2 else 0.0
        if len(poly_pts) < 2 or total_len < 40.0:
            return z, labels, objects, 'Drag a line or chain points (at least 40u) to carve a cavern tunnel.'
        half_w = max(60.0, min(200.0, r * 0.52))
        tun_m, _tun_t = _carve_organic_polyline_mask(x, y, poly_pts, half_w, seed)
        # floor_field already smoothly interpolates every real terrace/shelf height across the cavern,
        # so carved tunnels match every floor they meet with zero step cliffs!
        new_open = open_mask | tun_m
        new_abyss = abyss_mask & (~tun_m)
        dirty = distance_to(tun_m) * CELL <= 110.0
        out_z, out_lbl = _rebuild_cavern_region(
            z, labels, imp_ov, x, y, pal,
            open_mask, new_open, abyss_mask, new_abyss,
            floor_field, dirty, seed,
        )
        return out_z, out_lbl, objects, f'Carved winding cavern tunnel ({int(round(total_len))}u).'

    # Organic radial / fissure shape for Carve Hall, Fill Wall, Carve Chasm
    if mode == 'carve_hall':
        # Slightly asymmetric organic living-rock cavern hall (never a plain circle!)
        ang = (seed % 314) / 100.0
        ca, sa = math.cos(ang), math.sin(ang)
        rx, ry = x - ax, y - ay
        u_e = (rx * ca + ry * sa) / (r * 1.12)
        v_e = (-rx * sa + ry * ca) / (r * 0.88)
        d_norm = np.hypot(u_e, v_e) + 0.24 * n1 + 0.13 * n2
        blob = d_norm < 1.0
        new_open = open_mask | blob
        new_abyss = abyss_mask & (~blob)
        dirty = distance_to(blob) * CELL <= 95.0
        out_z, out_lbl = _rebuild_cavern_region(
            z, labels, imp_ov, x, y, pal,
            open_mask, new_open, abyss_mask, new_abyss,
            floor_field, dirty, seed,
        )
        return out_z, out_lbl, objects, 'Carved living-rock cavern hall.'

    if mode == 'fill_wall':
        d_norm = np.hypot(x - ax, y - ay) / r + 0.26 * n1 + 0.14 * n2
        blob = d_norm < 1.0
        new_open = open_mask & (~blob)
        new_abyss = abyss_mask & (~blob)
        dirty = distance_to(blob) * CELL <= 95.0
        out_z, out_lbl = _rebuild_cavern_region(
            z, labels, imp_ov, x, y, pal,
            open_mask, new_open, abyss_mask, new_abyss,
            floor_field, dirty, seed,
        )
        return out_z, out_lbl, objects, 'Filled solid living-rock wall.'

    if mode == 'carve_chasm':
        # Jagged abyss rift/fissure (follows multi-point polyline, drag segment, or organic jagged pit)
        poly_pts = list(points) if (points and len(points) >= 2) else ([a, b] if (b is not None and math.dist(a, b) >= 40.0) else [])
        if len(poly_pts) >= 2 and sum(math.dist(p0, p1) for p0, p1 in zip(poly_pts, poly_pts[1:])) >= 40.0:
            ch_m, _ = _carve_organic_polyline_mask(x, y, poly_pts, max(55.0, r * 0.42), seed + 7)
        else:
            ang = (seed % 314) / 100.0
            ca, sa = math.cos(ang), math.sin(ang)
            rx, ry = x - ax, y - ay
            u_e = (rx * ca + ry * sa) / (r * 1.38)
            v_e = (-rx * sa + ry * ca) / (r * 0.58)
            d_norm = np.hypot(u_e, v_e) + 0.30 * n1 + 0.16 * n2
            ch_m = d_norm < 1.0
        new_abyss = abyss_mask | ch_m
        new_open = open_mask & (~ch_m)
        dirty = distance_to(ch_m) * CELL <= 115.0
        out_z, out_lbl = _rebuild_cavern_region(
            z, labels, imp_ov, x, y, pal,
            open_mask, new_open, abyss_mask, new_abyss,
            floor_field, dirty, seed,
        )
        return out_z, out_lbl, objects, 'Carved jagged abyss chasm.'

    return z, labels, objects, 'No cavern action applied.'


# ====================================================================== 6. BIOME TEXTURE PAINTING & RE-TEXTURING
PALETTE_MAX = 34          # textures one map can hold (SAGE BlendTileData budget, as paint_biome_textures)


def _compact_palette(labels: np.ndarray, palette: list[str]) -> tuple[np.ndarray, list[str]]:
    """Drop textures no cell uses any more (the cliff texture, kept last, always stays)."""
    used = set(np.unique(labels).tolist())
    keep = [i for i in range(len(palette)) if i in used or i == len(palette) - 1]
    if len(keep) == len(palette):
        return labels, list(palette)
    remap = np.zeros(len(palette), dtype=labels.dtype)
    for new, old in enumerate(keep):
        remap[old] = new
    return remap[labels], [palette[i] for i in keep]


def paint_texture(labels: np.ndarray, palette: list[str], z: np.ndarray, x: np.ndarray, y: np.ndarray,
                  strokes: list[tuple[float, float]], radius: float, name: str, edge: str = 'soft',
                  only: str | None = None, seed: int = 7):
    """One ground texture painted along a brush stroke (Worldbuilder's texture brush): `edge` 'hard' (a clean circle)
    or 'soft' (a broken, natural fringe); `only` limits it to cells that now have that texture. Steep cliff cells keep
    the cliff texture (the game draws a cliff from one texture). A new texture joins the palette before the cliff one;
    when the palette is full, textures no cell uses are dropped first. Returns (labels, palette, cells painted)."""
    if not strokes or not name:
        return labels, list(palette), 0
    pal = list(palette)
    out = labels.copy()
    if name not in pal:
        if len(pal) >= PALETTE_MAX:
            out, pal = _compact_palette(out, pal)
        if len(pal) >= PALETTE_MAX:
            raise ValueError(f'This map already uses {PALETTE_MAX} ground textures, the most it can hold; paint with '
                             'one it already has (its textures are listed first).')
        if pal:
            cliff = len(pal) - 1
            out[out == cliff] = cliff + 1
            pal.insert(cliff, name)
        else:
            pal.append(name)
    idx = pal.index(name)
    r = max(20.0, min(1200.0, float(radius)))
    d = _polyline_distance(x, y, strokes)
    if edge == 'hard':
        mask = d <= r
    else:
        broad = fastnoise.fbm(x, y, scale=max(90.0, r * 0.9), seed=seed, octaves=3)
        fine = fastnoise.fbm(x + 1700.0, y - 600.0, scale=45.0, seed=seed + 1, octaves=2)
        d_eff = d + r * 0.22 * broad
        mask = (d_eff <= r * 0.78) | ((d_eff <= r * 1.18) & ((r * 1.18 - d_eff) / max(1.0, r * 0.4) + 0.5 * fine > 0.55))
    mask &= slope_of(z) < CLIFF_SLOPE
    if only:
        mask &= (out == pal.index(only)) if only in pal else np.zeros_like(mask)
    out[mask] = idx
    out, pal = _compact_palette(out, pal) if len(pal) >= PALETTE_MAX else (out, pal)
    return out, pal, int(mask.sum())


def paint_biome_textures(labels: np.ndarray, palette: list[str], z: np.ndarray,
                         x: np.ndarray, y: np.ndarray, strokes: list[tuple[float, float]],
                         radius: float, region_id: str, water_level: float | None = None,
                         below: bool = False):
    """Paint a chosen Middle-earth region's layered ground textures organically along a polyline brush."""
    from companion.biomes.ecology import ECOLOGIES

    if not strokes:
        return labels, list(palette)

    eco = ECOLOGIES.get(region_id) or ECOLOGIES['rohan']
    pal = list(palette)
    out_lbl = labels.copy()
    cliff_idx = len(pal) - 1 if pal else 0

    def ensure_tex(name: str | None) -> int | None:
        nonlocal cliff_idx
        if not name:
            return None
        if name in pal:
            return pal.index(name)
        if len(pal) < 34:  # SAGE BlendTileData budget; keep the map's cliff texture strictly LAST!
            if pal:
                ins_at = len(pal) - 1
                pal.insert(ins_at, name)
                out_lbl[out_lbl == cliff_idx] = cliff_idx + 1
                cliff_idx += 1
                return ins_at
            pal.append(name)
            return 0
        return 0

    r = max(35.0, min(900.0, float(radius)))
    d = _polyline_distance(x, y, strokes)
    # Multi-scale fBm organic edge warp & broken dappled transition fringe (matches texturing.py)
    seed_b = (abs(hash(region_id)) % 97) + 41
    broad = fastnoise.fbm(x, y, scale=max(140.0, r * 1.15), seed=seed_b, octaves=3)
    mid = fastnoise.fbm(x + 2400.0, y - 900.0, scale=max(75.0, r * 0.45), seed=seed_b + 1, octaves=3)
    fine = fastnoise.fbm(x - 1100.0, y + 2900.0, scale=65.0, seed=seed_b + 2, octaves=2)

    d_eff = d + r * (0.28 * broad + 0.16 * mid)
    core = d_eff <= r * 0.72
    edge_u = np.clip((r * 1.28 - d_eff) / max(1.0, r * 0.56), 0.0, 1.0)
    dapple = (edge_u + 0.42 * fine + 0.22 * mid) > 0.52
    mask = core | ((d_eff <= r * 1.34) & dapple)

    sl = slope_of(z)
    # Never overwrite sheer cliffs, underground black abyss pits, or deep underwater seabed
    mask = mask & (sl <= 0.82)
    if below:
        mask = mask & (z >= UNDERGROUND_FLOOR - 65.0)
    if water_level is not None and not below:
        mask = mask & (z >= float(water_level) - 0.6)
    if not mask.any():
        return labels, list(palette)

    g_idx = ensure_tex(eco.textures.get('grass') or eco.textures.get('dirt'))
    g_alt = ensure_tex(eco.textures.get('grass_alt') or eco.textures.get('litter'))
    g_lush = ensure_tex(eco.textures.get('grass_lush'))
    d_idx = ensure_tex(eco.textures.get('dirt') or eco.textures.get('rock'))
    r_idx = ensure_tex(eco.textures.get('rock'))
    sh_idx = ensure_tex(eco.textures.get('shore')) if water_level is not None else None
    s_idx = ensure_tex(eco.textures.get('snow')) if eco.textures.get('snow') else None

    chosen = np.full(z.shape, g_idx if g_idx is not None else 0, dtype=np.int16)
    if g_alt is not None:
        chosen = np.where((broad + 0.45 * mid) > 0.14, g_alt, chosen)
    if g_lush is not None:
        chosen = np.where((mid + 0.35 * fine) > 0.34, g_lush, chosen)
    if d_idx is not None:
        chosen = np.where((mid < -0.24) & (fine > -0.14), d_idx, chosen)
    if r_idx is not None:
        chosen = np.where(sl > (0.42 + 0.08 * fine), r_idx, chosen)
    if s_idx is not None:
        if eco.snowline is not None and float(eco.snowline) <= 75.0:
            # Snowy tundra biomes (e.g. Ettenmoors): natural broken snow drifts even on lowlands
            z_lo = float(np.percentile(z[mask], 35))
            snow_m = ((z >= z_lo) | ((broad + 0.45 * mid) > 0.22)) & (sl < 0.72) & (fine > -0.28)
        else:
            hi = float(np.percentile(z, 68))
            snow_m = (z > hi + 20.0 * mid) & (sl < 0.72) & (mid > -0.30)
        chosen = np.where(snow_m, s_idx, chosen)
    if water_level is not None and sh_idx is not None:
        wl = float(water_level)
        shore_m = (z < wl + 4.0 + 2.2 * fine) & (sl < 0.65)
        chosen = np.where(shore_m, sh_idx, chosen)

    out_lbl[mask] = chosen[mask]
    return out_lbl, pal


def apply_global_biome(z: np.ndarray, labels: np.ndarray, palette: list[str],
                       x: np.ndarray, y: np.ndarray, region_id: str,
                       water_level: float | None = None, below: bool = False,
                       imp_ov: np.ndarray | None = None, starts=(), sites=()) -> tuple[np.ndarray, list[str]]:
    """Reskin the ENTIRE map's terrain palette & BlendTileData to a chosen Middle-earth biome.
    Preserves topography, waterbeds, shorelines, cliffs (strictly LAST in palette!), worn fortress/site
    yards, and Moria black abysses cleanly."""
    from companion.biomes.ecology import ECOLOGIES

    eco = ECOLOGIES.get(region_id) or ECOLOGIES['rohan']
    tex = eco.textures or {}
    sl = slope_of(z)

    # Build a crisp, authentic palette for the target biome with cliff strictly LAST!
    bed_name = tex.get('bed') or tex.get('dirt') or tex.get('rock') or 'DirtMordor04'
    cliff_name = tex.get('cliff') or tex.get('rock') or 'CliffEttenmoors01'
    pal: list[str] = []

    def add_t(name: str | None, fallback: str | None = None) -> int:
        chosen_name = name or fallback
        if not chosen_name:
            return 0
        if chosen_name in pal:
            return pal.index(chosen_name)
        pal.append(chosen_name)
        return len(pal) - 1

    bed_i = add_t(bed_name)
    shore_i = add_t(tex.get('shore'), bed_name)
    dirt_i = add_t(tex.get('dirt'), bed_name)
    grass_i = add_t(tex.get('grass'), tex.get('dirt') or bed_name)
    grass_alt_i = add_t(tex.get('grass_alt') or tex.get('litter'), tex.get('grass') or dirt_i)
    grass_lush_i = add_t(tex.get('grass_lush'), tex.get('grass')) if tex.get('grass_lush') else None
    rock_i = add_t(tex.get('rock'), cliff_name)
    snow_i = add_t(tex.get('snow')) if tex.get('snow') else None

    # Preserve black abyss texture on underground maps if present in original palette
    abyss_i = None
    if below:
        abyss_orig = next((t for t in palette if any(w in t.lower() for w in ('black', 'abyss', 'void', 'shadow', 'dark'))), None)
        abyss_i = add_t(abyss_orig or 'CliffMordor01')

    # Ensure cliff is strictly the final entry in `pal` (required by BFME2 cliff UV mapping!)
    if cliff_name in pal:
        if pal[-1] != cliff_name:
            # Duplicate slot? Better: move cliff to end cleanly by appending distinct or swapping
            old_idx = pal.index(cliff_name)
            pal.pop(old_idx)
            # Recompute indices after pop cleanly via dictionary lookup below
    pal.append(cliff_name)

    def idx_of(name: str | None, default_idx: int = 0) -> int:
        if name and name in pal:
            return pal.index(name)
        return default_idx

    cliff_i = len(pal) - 1
    bed_i = idx_of(bed_name, 0)
    shore_i = idx_of(tex.get('shore') or bed_name, bed_i)
    dirt_i = idx_of(tex.get('dirt') or bed_name, bed_i)
    grass_i = idx_of(tex.get('grass') or tex.get('dirt') or bed_name, dirt_i)
    grass_alt_i = idx_of(tex.get('grass_alt') or tex.get('litter') or tex.get('grass'), grass_i)
    grass_lush_i = idx_of(tex.get('grass_lush'), grass_i) if tex.get('grass_lush') else None
    rock_i = idx_of(tex.get('rock') or cliff_name, cliff_i)
    snow_i = idx_of(tex.get('snow'), grass_i) if tex.get('snow') else None
    if below:
        abyss_orig = next((t for t in palette if any(w in t.lower() for w in ('black', 'abyss', 'void', 'shadow', 'dark'))), None)
        abyss_i = idx_of(abyss_orig or 'CliffMordor01', bed_i)

    seed_b = (abs(hash(region_id)) % 97) + 17
    broad = fastnoise.fbm(x, y, scale=380.0, seed=seed_b, octaves=3)
    mid = fastnoise.fbm(x + 2100.0, y - 900.0, scale=160.0, seed=seed_b + 1, octaves=3)
    fine = fastnoise.fbm(x - 1100.0, y + 2900.0, scale=65.0, seed=seed_b + 2, octaves=2)

    if below:
        io = imp_ov if imp_ov is not None else np.zeros(z.shape, dtype=np.int8)
        open_m, rock_m, abyss_m = underground_masks(z, io)
        out_lbl = np.full(z.shape, rock_i, dtype=np.int16)
        floor_tex = np.where((broad + 0.45 * mid) > 0.16, grass_alt_i, dirt_i)
        floor_tex = np.where((mid < -0.25) & (fine > -0.10), bed_i, floor_tex)
        out_lbl[open_m] = floor_tex[open_m]
        out_lbl[rock_m] = np.where(fine[rock_m] > 0.25, dirt_i, rock_i)
        out_lbl[sl >= CLIFF_SLOPE] = cliff_i
        if abyss_i is not None:
            out_lbl[abyss_m & ((sl < CLIFF_SLOPE) | (z < UNDERGROUND_FLOOR - 85.0))] = abyss_i
        return out_lbl, pal

    # Surface global biome painting (matches generation/texturing.py layered biome look)
    out_lbl = np.full(z.shape, grass_i, dtype=np.int16)
    out_lbl = np.where((broad + 0.45 * mid) > 0.14, grass_alt_i, out_lbl)
    if grass_lush_i is not None:
        out_lbl = np.where((mid + 0.35 * fine) > 0.34, grass_lush_i, out_lbl)
    out_lbl = np.where((mid < -0.24) & (fine > -0.14), dirt_i, out_lbl)
    out_lbl = np.where((sl >= 0.42 + 0.08 * fine) & (sl < CLIFF_SLOPE), rock_i, out_lbl)

    if snow_i is not None:
        if eco.snowline is not None and float(eco.snowline) <= 75.0:
            z_lo = float(np.percentile(z, 35))
            snow_m = ((z >= z_lo) | ((broad + 0.45 * mid) > 0.22)) & (sl < 0.72) & (fine > -0.28)
        else:
            hi = float(np.percentile(z, 68))
            snow_m = (z > hi + 20.0 * mid) & (sl < 0.72) & (mid > -0.30)
        if water_level is not None:
            snow_m = snow_m & (z > float(water_level) + 3.0)
        out_lbl = np.where(snow_m, snow_i, out_lbl)

    if water_level is not None:
        wl = float(water_level)
        wdist = water_distance(z, wl, below=False)
        shore_m = (wdist < 24.0 + 16.0 * fine) & (sl < 0.65) & (z >= wl - 0.4)
        shallow_m = (z >= wl - 4.2) & (z < wl - 0.4) & (sl < 0.45)
        bed_m = z < wl - 4.2
        out_lbl[shore_m | shallow_m] = shore_i
        out_lbl[bed_m] = bed_i

    out_lbl[sl >= CLIFF_SLOPE] = cliff_i

    # Re-apply natural worn dirt around fortresses and neutral sites so the reskinned map feels lived-in!
    for sx, sy in (starts or ()):
        out_lbl = paint_worn_spot(out_lbl, pal, z, x, y, float(sx), float(sy), 240.0, water_level, False)
    for ox, oy in (sites or ()):
        out_lbl = paint_worn_spot(out_lbl, pal, z, x, y, float(ox), float(oy), 120.0, water_level, False)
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
        open_m, rock_m, abyss_m = underground_masks(z, np.zeros(z.shape, dtype=np.int8))
        ug_roles = _underground_palette_roles(palette, labels, open_m, rock_m, abyss_m)
        out[changed & (sl >= CLIFF_SLOPE)] = ug_roles['cliff']
        out[changed & abyss_m & ((sl < CLIFF_SLOPE) | (z < UNDERGROUND_FLOOR - 85.0))] = ug_roles['abyss']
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

    # Shoreline, shallow gravel fords, and deep seabed (texturing.py:89-91)
    if water_level is not None:
        wl = float(water_level)
        wdist = water_distance(z, wl, below=False)[r0:r1, c0:c1]
        shore = sub_ch & (wdist < 24.0 + 16.0 * fine) & (sub_sl < 0.65) & (sub_z >= wl - 0.4)
        shallow_ford = sub_ch & (sub_z >= wl - 4.2) & (sub_z < wl - 0.4) & (sub_sl < 0.45)
        bed = sub_ch & (sub_z < wl - 4.2)
        sub_lbl[shore | shallow_ford] = shore_i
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

    # Effective impassable matching studio_editor._effective_impassable (multi-level Moria safe!)
    imp = sl > IMPASSABLE_SLOPE
    if below:
        imp = imp | (z < UNDERGROUND_FLOOR - 65.0)
    imp = np.where(imp_ov == 1, True, np.where(imp_ov == -1, False, imp))

    rows = []
    gap_rows = []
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
        gchars = []
        for gc in range(size):
            u = (gc + 0.5) / size
            wx = u * ex
            cc = max(0, min(W - 1, int(round(wx / CELL)) + border))
            if below:
                is_g = bool(z[rr, cc] < (UNDERGROUND_FLOOR - 65.0))
                is_d = (not is_g) and (imp_ov[rr, cc] != 1) and (sl[rr, cc] < IMPASSABLE_SLOPE)
                gchars.append('1' if is_g else ('0' if is_d else '2'))
            elif wl is not None:
                is_g = bool(z[rr, cc] < (wl - 0.5))
                is_d = bool(z[rr, cc] >= (wl + 1.0))
                gchars.append('1' if is_g else ('0' if is_d else '2'))
            else:
                gchars.append('0')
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
        gap_rows.append(''.join(gchars))
    return {'size': size, 'rows': rows, 'gap_rows': gap_rows}


# ====================================================================== 7. 16-BIT HEIGHTMAP PNG I/O
def export_heightmap_png(z: np.ndarray, border: int) -> bytes:
    """Export playable-area elevation as a 16-bit grayscale PNG (north up, 0..65535 -> 0..1024u)."""
    crop = z[border:-border, border:-border] if border else z
    # Flip north up for intuitive Photoshop/GIMP editing
    img_arr = np.flipud(np.clip(crop / 1024.0 * 65535.0, 0, 65535).astype(np.uint16))
    buf = io.BytesIO()
    Image.fromarray(img_arr).save(buf, format='PNG')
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
