"""Landmarks: the recognisable pieces that give a map a story - Farmer Maggot's farm in the Shire, a lighthouse on a lake
shore, a tower on the Tower Hills, a dragon's lair in a northern cliff, a shipwreck on a coast (owner 2026-12-02:
"use as many of those sort of things as you can because those things give a map a story when used properly").

Two tiers, by chance (owner: "use those special ones sparingly so that maps that get them feel extra special. Those
recognizable ones ... should be extremely rare since players know what they are"):
- famous: about 1 map in 50 of its region, never two on a map;
- regional: uncommon, at most one a map.
A winning roll is only permission (owner: "if they hit the chance then they also need to be placed in an
appropriate manner"): each landmark has the kind of spot it belongs on, and without one it isn't placed - the land
is never bent and nothing is squeezed in.

Only scenery and civilian buildings: no faction buildings, nothing that attacks or upgrades (the Mordor mumakil
'ForGI' models are fighting units; the Green Dragon and Gondor's forge carry game commands - checked in the game's
INI, KindOf and modules)."""
import math
import random

import numpy as np

from mapworkshop.mapkit.blank import add_object

from companion.biomes import asset_rules
from companion.biomes.ecology import _installed

# (template, tier, {region: weight}, spot kind, clearance radius)
LANDMARKS = [
    ('ShireMaggotsFarm', 'famous', {'shire': 1.0}, 'fields', 150),
    ('ShireLongbottomFarm', 'famous', {'shire': 1.0}, 'fields', 150),
    ('ShireMill', 'regional', {'shire': 1.0, 'fornost': .3}, 'stream_hamlet', 170),
    ('LB_LightHouse', 'regional', {'dale': 1.0, 'gondor': .6, 'erebor': .4}, 'shore', 90),
    ('LBBoatRepairShack', 'regional', {'dale': 1.0, 'gondor': .3}, 'shore', 90),
    ('TowerHills_TowerA', 'regional', {'shire': .5, 'fornost': 1.0, 'ettenmoors': .6, 'neutral': .3}, 'rise', 90),
    ('TowerHills_TowerC', 'regional', {'shire': .5, 'fornost': 1.0, 'ettenmoors': .6}, 'rise', 90),
    ('DragonsEntrance', 'regional', {'erebor': 1.0, 'moria': .5, 'ettenmoors': .4}, 'cliff', 240),
    ('ElvenShipWreck01', 'regional', {'lothlorien': .5, 'gondor': .6, 'harad': .4, 'neutral': .5, 'fornost': .5}, 'sea_shore', 120),
    ('ElvenShipWreck02', 'regional', {'lothlorien': .5, 'gondor': .6, 'harad': .4, 'neutral': .5, 'fornost': .5}, 'sea_shore', 120),
    ('CatapultWreck01', 'regional', {'gondor': 1.0, 'rohan': .7, 'mordor': .7, 'isengard': .7, 'neutral': .4}, 'battlefield', 70),
    ('DragonBones', 'regional', {'erebor': 1.0, 'ettenmoors': .8, 'mordor': .5, 'rhun': .5, 'harad': .4}, 'waste', 160),
    ('GiantSkull01', 'regional', {'ettenmoors': 1.0, 'erebor': .5, 'moria': .5, 'mordor': .3}, 'waste', 80),
    ('DaleFountain', 'regional', {'dale': 1.0}, 'village', 50),
    ('UmbarHouse02', 'regional', {'harad': 1.0}, 'shore_hamlet', 90),
    ('ElvenCivilianFarm04', 'regional', {'lothlorien': 1.0, 'mirkwood': .3}, 'fields', 120),
]
OPEN_WATER = 100.0     # a shore landmark's water: this far from dry land somewhere near it
FAMOUS_ODDS = .02      # a map of the right region, all famous ones together
REGIONAL_ODDS = .35    # a map, all regional ones together (then only if it has the spot)


_STRUCT = {}


def _structure(name):
    """Whether a template is a building (KindOf STRUCTURE, its own or its parent's)."""
    if name not in _STRUCT:
        import re
        from companion.biomes.ecology import _assets
        T, key, out = _assets().templates, name.lower(), False
        for _ in range(4):
            e = T.get(key)
            if not e:
                break
            k = re.search(r'^\s*KindOf\s*=\s*(.*)$', e.get('body') or '', re.M)
            if k:
                out = 'STRUCTURE' in k.group(1).split(';')[0].split()
                break
            key = (e.get('parent') or '').lower()
        _STRUCT[name] = out
    return _STRUCT[name]


def _spot(kind, t, places, rng, taken, radius, fits=None):
    """A fitting spot for a landmark of `kind`, or None. Spots: open of objects and routes, out of the bases' ground."""
    from companion.generation.terrain import CORRIDOR_HALF, distance_to, CELL
    ex, ey = t.extent
    base = (t.start_dist > 1300) & (t.corridor_dist > CORRIDOR_HALF + radius * .6)
    edge = 300 + radius * 1.5                       # big pieces well inside the map (a lair hung over its edge)
    base &= (t.x > edge) & (t.x < ex - edge) & (t.y > edge) & (t.y < ey - edge)
    if getattr(t, 'frame', None) is not None:
        base &= t.frame < .02
    dry = ~t.water if t.water is not None else np.ones(t.z.shape, bool)
    homes = [(x, y) for k, x, y in places if k == 'settlement']
    near_home = np.zeros(t.z.shape, bool)
    for hx, hy in homes:
        d = np.hypot(t.x - hx, t.y - hy)
        near_home |= (d > 220) & (d < 650)
    wet = t.water if t.water is not None else np.zeros(t.z.shape, bool)
    sea = getattr(t, 'sea', None)
    to_water = distance_to(wet) * CELL if wet.any() else np.full(t.z.shape, 1e6)
    flat = t.slope < .12
    if kind == 'fields':
        mask = base & dry & flat & near_home & (to_water > 120)
    elif kind == 'stream_hamlet':
        streams = [rv for rv in (t.rivers or []) if rv.get('kind') != 'river']
        if not streams:
            return None
        mask = base & dry & flat & near_home & (to_water > 25) & (to_water < 90)
    elif kind in ('shore', 'shore_hamlet'):
        fresh = wet & ~sea if sea is not None else wet
        if kind == 'shore_hamlet':
            fresh = wet
        if not fresh.any():
            return None
        d_fresh = distance_to(fresh) * CELL
        mask = base & dry & (t.slope < .2) & (d_fresh > 20) & (d_fresh < 80)
        if kind == 'shore_hamlet':
            mask &= near_home
        else:
            # A lighthouse or a boat shed looks out over open water, not a marsh's pools or a pond (eye review
            # 2026-12-10: a lighthouse on a Gondor marsh's lace): near water OPEN_WATER from any dry land.
            open_ = fresh & (distance_to(dry) * CELL > OPEN_WATER)
            if not open_.any():
                return None
            mask &= distance_to(open_) * CELL < OPEN_WATER + 120
    elif kind == 'sea_shore':
        if sea is None or not sea.any():
            return None
        d_sea = distance_to(sea) * CELL
        mask = base & dry & (t.slope < .25) & (d_sea > 10) & (d_sea < 70)
    elif kind == 'rise':
        # the top of a local rise, level enough to stand on, looking out over the land
        from companion.generation.terrain import gaussian
        lift = t.z - gaussian(t.z, 40)
        mask = base & dry & flat & (lift > 12) & (to_water > 200)
    elif kind == 'cliff':
        cliff = t.slope > 1.0
        if not cliff.any():
            return None
        mask = base & dry & flat & (distance_to(cliff) * CELL < 50) & (to_water > 200)
    elif kind == 'battlefield':
        mask = np.zeros(t.z.shape, bool)
        for k, x, y in places:
            if k == 'battlefield':
                d = np.hypot(t.x - x, t.y - y)
                mask |= (d > 80) & (d < 300)
        mask &= base & dry & flat
    elif kind == 'waste':
        mask = base & dry & flat & (to_water > 300) & (t.start_dist > 1800)
        for hx, hy in homes:
            mask &= np.hypot(t.x - hx, t.y - hy) > 900
    elif kind == 'village':
        if not homes:
            return None
        mask = np.zeros(t.z.shape, bool)
        for hx, hy in homes:
            mask |= np.hypot(t.x - hx, t.y - hy) < 90
        mask &= dry & flat & (t.corridor_dist > CORRIDOR_HALF)
    else:
        return None
    rows, cols = np.nonzero(mask)
    if not len(rows):
        return None
    for i in rng.sample(range(len(rows)), min(len(rows), 400)):
        x, y = float(t.x[rows[i], cols[i]]), float(t.y[rows[i], cols[i]])
        if all(math.dist((x, y), (a, b)) > radius + r for a, b, r in taken) and (fits is None or fits(x, y)):
            return x, y
    return None


def _facing(kind, t, x, y):
    """Which way the landmark turns: away from the cliff behind (a dragon's lair), towards the water (a lighthouse, a
    wreck), otherwise towards the map's middle."""
    r, c = t.cell(x, y)
    if kind == 'cliff':
        # its mouth away from the cliff behind it, out over the open ground
        win = t.z[max(r - 10, 0):r + 11, max(c - 10, 0):c + 11]
        gy, gx = np.gradient(win)
        if gx.size:
            return math.atan2(-float(gy.mean()), -float(gx.mean()))
    ex, ey = t.extent
    return math.atan2(ey / 2 - y, ex / 2 - x)


def _backed(t, x, y, face, rise=65.0):
    """High ground stands behind it, as wide as it is, and open ground before it: a dragon's lair is an open shell, and on a
    knoll no bigger than itself one saw into its back (g1330, 2026-12-25)."""
    for d in (190, 300):
        for a in (-.4, 0.0, .4):
            q = t.cell(x + d * math.cos(face + a), y + d * math.sin(face + a))
            if t.slope[q] > .6 or t.water[q]:
                return False
    z0, high = float(t.z[t.cell(x, y)]), 0
    for d in (150, 230, 310):
        for a in (-.55, 0.0, .55):
            high += float(t.z[t.cell(x - d * math.cos(face + a), y - d * math.sin(face + a))]) > z0 + rise
    return high >= 6


def place(m, t, weights, places, seed):
    """Roll for a famous and a regional landmark; place each only where its kind of spot is found. Returns
    [(template, tier, x, y)] - for the report and the map's description."""
    rng = random.Random(seed + 8801)
    # what is already there keeps its room: buildings their footprint, small things a little
    taken = [(o['x'], o['y'], 90.0 if _structure(o['template']) else 30.0) for o in m.objects()]
    # (and the whole of a signature place, not only its pieces: a tower stood in a ring of stones, g1829, 2026-12-24)
    taken += [(x, y, r + 60.0) for x, y, r in getattr(t, 'signature_places', ())]
    present = {o['template'] for o in m.objects()}      # one of each: no second mill or tower beside a hamlet's own
    out = []
    for tier, odds in (('famous', FAMOUS_ODDS), ('regional', REGIONAL_ODDS)):
        pool = []
        for tpl, tr, regions, kind, radius in LANDMARKS:
            if tr != tier or tpl in present or not _installed([tpl]):
                continue
            w = sum(share * regions.get(region, 0.0) for region, share in weights.items())
            if w > 0:
                pool.append((w, tpl, kind, radius))
        if not pool:
            continue
        fit = sum(w for w, *_ in pool)
        # the odds scale with how much the map is of the landmarks' regions (a map half Shire: half the chance)
        if rng.random() >= odds * min(1.0, fit):
            continue
        order = sorted(pool, key=lambda p: -p[0] * rng.random())
        for w, tpl, kind, radius in order:
            # on level ground under its whole footprint (a probe of 48 maps, 2026-12-08: dragon bones across a slope
            # rising 88 from end to end - the slope was read at the centre only), sat on its low side
            def level(x_, y_, tpl=tpl, kind=kind):
                if kind == 'cliff' and not _backed(t, x_, y_, _facing(kind, t, x_, y_)):
                    return False
                return asset_rules.unevenness(t, tpl, x_, y_, _facing(kind, t, x_, y_)) <= asset_rules.LANDMARK_LEVEL
            spot = _spot(kind, t, places, rng, taken, radius, level)
            if spot is None:
                continue
            x, y = spot
            face = _facing(kind, t, x, y)
            z = asset_rules.seat(t, tpl, x, y, face)
            if z is None:
                continue
            add_object(m, tpl, x, y, face, layer='Landmark', z=z)
            taken.append((x, y, radius))
            out.append((tpl, tier, round(x), round(y)))
            break
    return out
