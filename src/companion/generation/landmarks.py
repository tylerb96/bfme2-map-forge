"""Landmarks: the recognisable pieces that give a map a story - Bag End in a Shire hillside, a lighthouse on a lake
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

from companion.biomes.ecology import _installed

# (template, tier, {region: weight}, spot kind, clearance radius)
LANDMARKS = [
    # Bag End is only its front (mw item ShireBagend --footprint: an arc of walls 275 x 225, roof 44 up): it stands on
    # level ground and the hill is raised behind it (owner 2026-12-02: slight terrain changes are fine to seat a
    # landmark if gameplay isn't hurt) - see _seat.
    # ('ShireBagend', 'famous', {'shire': 1.0}, 'level_hamlet', 200),   PARKED (owner 2026-12-02: 'don't worry about bag
    # end now. We can try again later' - its seat (_seat) is not right yet; when it is, also 'the large tree on top of
    # the hill like in the movie'). Only landmarks that fit the land with minimal reshaping meanwhile.
    ('ShireMaggotsFarm', 'famous', {'shire': 1.0}, 'fields', 150),
    ('ShireLongbottomFarm', 'famous', {'shire': 1.0}, 'fields', 150),
    ('ShireMill', 'regional', {'shire': 1.0, 'fornost': .3}, 'stream_hamlet', 170),
    ('LB_LightHouse', 'regional', {'dale': 1.0, 'gondor': .6, 'erebor': .4}, 'shore', 90),
    ('LBBoatRepairShack', 'regional', {'dale': 1.0, 'gondor': .3}, 'shore', 90),
    ('TowerHills_TowerA', 'regional', {'shire': .5, 'fornost': 1.0, 'ettenmoors': .6, 'neutral': .3}, 'rise', 90),
    ('TowerHills_TowerC', 'regional', {'shire': .5, 'fornost': 1.0, 'ettenmoors': .6}, 'rise', 90),
    ('DragonsEntrance', 'regional', {'erebor': 1.0, 'moria': .5, 'ettenmoors': .4}, 'cliff', 160),
    ('ElvenShipWreck01', 'regional', {'lothlorien': .5, 'gondor': .6, 'harad': .4, 'neutral': .5, 'fornost': .5}, 'sea_shore', 120),
    ('ElvenShipWreck02', 'regional', {'lothlorien': .5, 'gondor': .6, 'harad': .4, 'neutral': .5, 'fornost': .5}, 'sea_shore', 120),
    ('CatapultWreck01', 'regional', {'gondor': 1.0, 'rohan': .7, 'mordor': .7, 'isengard': .7, 'neutral': .4}, 'battlefield', 70),
    ('DragonBones', 'regional', {'erebor': 1.0, 'ettenmoors': .8, 'mordor': .5, 'rhun': .5, 'harad': .4}, 'waste', 160),
    ('GiantSkull01', 'regional', {'ettenmoors': 1.0, 'erebor': .5, 'moria': .5, 'mordor': .3}, 'waste', 80),
    ('DaleFountain', 'regional', {'dale': 1.0}, 'village', 50),
    ('UmbarHouse02', 'regional', {'harad': 1.0}, 'shore_hamlet', 90),
    ('ElvenCivilianFarm04', 'regional', {'lothlorien': 1.0, 'mirkwood': .3}, 'fields', 120),
]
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


def _spot(kind, t, places, rng, taken, radius):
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
    if kind == 'level_hamlet':
        # a wide level patch by a hamlet (the piece brings its own mound)
        from companion.generation.terrain import gaussian
        level = gaussian((t.slope < .1).astype(float), 8) > .97
        mask = base & dry & level & near_home & (to_water > 250)
        # its hill reaches ~430 out: routes and the bases' ground keep clear of all of it
        mask &= (t.corridor_dist > CORRIDOR_HALF + 330) & (t.start_dist > 1300 + 330)
    elif kind == 'fields':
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
        if all(math.dist((x, y), (a, b)) > radius + r for a, b, r in taken):
            return x, y
    return None


def _facing(kind, t, x, y):
    """Which way the landmark turns: away from the slope behind (Bag End), towards the water (a lighthouse, a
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


def _seat(tpl, t, x, y, angle):
    """Shape the ground a landmark needs: Bag End's hill behind its front - level before the door, rising to the
    roof line behind the walls, easing out into a gentle grassy slope (at most ~.4: walkable, no new impassable
    ground). Its spot is off the routes and out of the bases' ground already."""
    if tpl != 'ShireBagend':
        return
    from companion.generation.terrain import smoothstep
    c, s_ = math.cos(angle), math.sin(angle)
    dx, dy = t.x - x, t.y - y
    lx, ly = dx * c + dy * s_, -dx * s_ + dy * c            # the model's own frame
    # Buried in the side of a large hill (owner 2026-12-02: 'way too much of the back of it visible ... It's supposed
    # to be in the side of a large hill'). Seen alone (mw items ShireBagend --views): the walls and roofs run in an
    # arc along the model's south (y -160..-82) and west (x -138..-77); the round door, path and garden face out of
    # the arc (south and west), the chimneys stand inside it. So the hill fills the inside of the arc up to the
    # roofs (~60) and rolls away behind to the north-east (walkable); the outside - door, path, garden - stays as
    # the ground is.
    inside = smoothstep(-170.0, -78.0, ly) * smoothstep(-165.0, -74.0, lx)      # (wide: the hill's ends taper, not a rock bank)
    near = 1 - smoothstep(170.0, 260.0, np.hypot(lx + 10.0, ly + 50.0))     # the cut only at the house itself
    cut = (1 - inside) * near
    d = np.hypot(lx - 70.0, ly - 70.0)                                      # the hill's crown behind the arc
    back = smoothstep(-230.0, -70.0, lx + ly)            # the door looks south-west: none of the hill in front of it
    rise = 62.0 * (1 - smoothstep(130.0, 430.0, d)) * (1 - cut) * back       # it rolls away behind and to the sides
    t.z = np.maximum(t.z, t.z + rise)


def place(m, t, weights, places, seed):
    """Roll for a famous and a regional landmark; place each only where its kind of spot is found. Returns
    [(template, tier, x, y)] - for the report and the map's description."""
    rng = random.Random(seed + 8801)
    # what is already there keeps its room: buildings their footprint, small things a little
    taken = [(o['x'], o['y'], 90.0 if _structure(o['template']) else 30.0) for o in m.objects()]
    out = []
    for tier, odds in (('famous', FAMOUS_ODDS), ('regional', REGIONAL_ODDS)):
        pool = []
        for tpl, tr, regions, kind, radius in LANDMARKS:
            if tr != tier or not _installed([tpl]):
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
            spot = _spot(kind, t, places, rng, taken, radius)
            if spot is None:
                continue
            x, y = spot
            face = _facing(kind, t, x, y)
            if tpl == 'ShireBagend':
                # its front (the model's -y) towards the nearest hamlet: the door on the village
                homes = [(hx, hy) for k, hx, hy in places if k == 'settlement']
                if homes:
                    hx, hy = min(homes, key=lambda h: math.dist(h, (x, y)))
                    face = math.atan2(hy - y, hx - x) + math.pi / 2 + math.pi / 8   # (the door looks out to the model's south, a little west)
            _seat(tpl, t, x, y, face)
            add_object(m, tpl, x, y, face, layer='Landmark')
            taken.append((x, y, radius))
            out.append((tpl, tier, round(x), round(y)))
            break
    return out
