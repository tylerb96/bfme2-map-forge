"""Habitats read from the land itself, so dressing follows what a place is, not only its region (owner
2026-11-30: "even the marshlands didn't feel like it"; "I want this to apply to every habitat").

The same rules as the study that measured EA's official maps (local/scratch/habitats.py,
local/wip/DEEP_DIVE_AI_AND_CHARACTER.md part 5), from the terrain the generator already has.
"""
import numpy as np

from companion.generation.terrain import CELL

MARSH_REACH = 200.0          # how far round a cell the water is weighed
MARSH_WET = (.2, .85)        # water's share of that ground: a marsh, not a lake or dry land
MARSH_SLOPE = .2


def _box_share(mask, radius_cells):
    """Share of True cells in the square of `radius_cells` round each cell (summed-area table)."""
    c = np.cumsum(np.cumsum(np.pad(mask.astype(np.float64), ((1, 0), (1, 0))), 0), 1)
    h, w = mask.shape
    k = radius_cells
    r0 = np.clip(np.arange(h) - k, 0, h); r1 = np.clip(np.arange(h) + k + 1, 0, h)
    c0 = np.clip(np.arange(w) - k, 0, w); c1 = np.clip(np.arange(w) + k + 1, 0, w)
    total = c[r1][:, c1] - c[r0][:, c1] - c[r1][:, c0] + c[r0][:, c0]
    return total / ((r1 - r0)[:, None] * (c1 - c0)[None, :])


def marsh(t):
    """Marsh ground: low and flat, dry itself but with water close all round (pools, channels, a wet shore).
    Cached on t (t.marsh_ground)."""
    cached = getattr(t, 'marsh_ground', None)
    if cached is not None:
        return cached
    if t.water_level is None or t.water is None or not t.water.any():
        out = np.zeros(t.z.shape, bool)
    else:
        share = _box_share(t.water, int(MARSH_REACH / CELL))
        out = (share > MARSH_WET[0]) & (share < MARSH_WET[1]) & (t.slope < MARSH_SLOPE) & ~t.water \
            & (t.z < t.water_level + 6)
    t.marsh_ground = out
    return out


def climate(eco):
    """'snow', 'ash' (Mordor and the like) or 'temperate', from the region's own grass."""
    grass = (eco.textures[eco.role_index['grass']] if 'grass' in eco.role_index else '').lower()
    if 'snow' in grass:
        return 'snow'
    if any(w in grass for w in ('mordor', 'mordirt', 'ash', 'udun', 'gorgoroth')):
        return 'ash'
    return 'temperate'


def masks(t, forest):
    """{habitat: mask} - the rules of the official-map study (local/scratch/habitats.py), first that applies
    winning as there: yard, cliff, marsh, shore, cliff foot, forest, forest edge, upland, meadow."""
    from companion.generation.terrain import gaussian
    from mapworkshop.mapkit.relief import distance_to
    dry = ~t.water if t.water is not None else np.ones(t.z.shape, bool)
    cliff = t.slope > .6
    cliff_dist = distance_to(cliff) * CELL if cliff.any() else np.full(t.z.shape, 1e9)
    wood = forest > .45
    near_wood = (distance_to(wood) * CELL < 120) if wood.any() else np.zeros(t.z.shape, bool)
    upland = (t.z > gaussian(t.z, 40) + 12) & (t.slope > .12)
    order = [('yard', t.start_dist < 700), ('cliff', cliff), ('marsh', marsh(t)),
             ('shore', (t.water_dist < 60) & dry), ('cliff_foot', (cliff_dist < 90) & (t.slope < .35)),
             ('forest', wood), ('forest_edge', ((forest > .05) | near_wood) & ~wood), ('upland', upland)]
    taken = np.zeros(t.z.shape, bool)
    out = {}
    for name, m in order:
        m = m & dry & ~taken
        out[name] = m
        taken |= m
    out['meadow'] = dry & ~taken
    return out
