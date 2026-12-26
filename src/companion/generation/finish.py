"""The finishing stage (roadmap P0.3, P1.O1): after every placer, on the ground as the game will have it, each object
is checked against its kind's rule and set right - or taken away when it has no good seat there."""
import math
import re

from companion.biomes import asset_rules
from companion.biomes.rock_shapes import ROCK_SHAPES

TURNS = 12      # a rock with no seat as it lies is tried turned this many ways (a slab's short side down the slope) ...
NUDGE = (25.0, 50.0)    # ... then moved this far (8 ways, 4 turns each) onto a ledge or the cliff's foot - off houses
                        # and paths; a rock with no seat even so is taken away (a slab on a cliff face stood out
                        # level from it like a shelf: models turn but never tilt)


def _free(t, occupied, x, y):
    if (x, y) in occupied:
        return False
    rc = t.cell(x, y)
    for grid, limit in ((getattr(t, 'track', None), .35), (getattr(t, 'paint_track', None), .5)):
        if grid is not None and grid[rc] >= limit:
            return False
    return True


def _nudged(t, tpl, x, y, angle, scale, occupied, built=None):
    for r in NUDGE + ((90.0, 130.0) if built else ()):
        for k in range(8):
            nx, ny = x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4)
            if not _free(t, occupied, nx, ny):
                continue
            for j in range(4):
                a = angle + j * math.pi / 4
                if built and _into(built, tpl, nx, ny, a, scale):
                    continue
                z = asset_rules.seat_rock(t, tpl, nx, ny, a, scale)
                if z is not None:
                    return nx, ny, a, z
    return None


# A rock is placed by its middle, and a cluster is 150 across: 70 on 52 maps reached into an inn, a ruin's wall or a tent
# (visual survey, 2026-12-24). Rocks scattered by the land's own passes keep clear of what was built; those a scene
# set down are where it wants them, and ferns, bones and rubble among the stones are as they should be.
WILD_ROCKS = re.compile(r'Habitat_|(WallRocks|BoulderGroups|BankStones|SteepScree|Scree|MarshRocks)$')
NOT_BUILT = re.compile(r'Fern|Root|Bush|Grass|Shrub|Bones|Skeleton|Rubble|Debris|Web|Tree', re.I)


def _into(built, tpl, x, y, angle, scale):
    """Whether a rock's body reaches into something built."""
    shape = asset_rules._rock_grids(tpl)
    if shape is None:
        return (x, y) in built
    u, v, ca, sa = shape[3], shape[4], math.cos(angle) * scale, math.sin(angle) * scale
    return sum((x + ca * a - sa * b, y + sa * a + ca * b) in built for a, b in zip(u, v)) >= 2


# Pieces cleared off the painted path: the shrubs, grass and loose rocks the vegetation pass set down before the
# trails were drawn (features.roads_and_trails runs after it; placement audit 2026-12-09: 9 on 10 maps, rushes and
# drifts on a path). Trees keep off every route already (t.track).
PATH_CLEAR = .5
LOOSE_LAYERS = {'ForestEdgeShrubs', 'Understory', 'Rushes', 'MeadowDrifts', 'MarshShrubs', 'MarshFerns', 'GroundCover',
                'MarshRocks', 'BankStones', 'Scree', 'SteepScree', 'BoulderGroups', 'Deadwood'}


# Tufts and shrubs stand upright: on a face this steep they stick out of the rock (about one a map did, some on
# walls of 80 degrees: g356, g354, visual survey 2026-12-26). Trees may cling where they were put.
CLIFF_PLANT = 1.25
PLANTS = ('grass', 'shrub', 'bush', 'flower', 'fern')


def _steep(t, x, y):
    """The slope of the very square of ground a point stands in (t.slope is smoothed over two squares, and the nearest
    corner of a cliff's foot may be flat)."""
    h, w = t.z.shape
    r, c = min(max(int(y // 10) + t.border, 0), h - 2), min(max(int(x // 10) + t.border, 0), w - 2)
    a, b, d, e = (float(v) for v in (t.z[r, c], t.z[r, c + 1], t.z[r + 1, c], t.z[r + 1, c + 1]))
    return math.hypot(b + e - a - d, d + e - a - b) / 20


def clear_paths(t, objs):
    """Shrubs, grass and loose rocks standing on the painted path, and plants on sheer rock, taken away. Returns (the
    rest, how many went)."""
    paint = getattr(t, 'paint_track', None)
    falls = getattr(t, 'fall_clear', None)
    keep = []
    for o in objs:
        if any(w in (o.get('template') or '').lower() for w in PLANTS) and _steep(t, o['x'], o['y']) > CLIFF_PLANT:
            continue
        layer = next((v for k, _, v in o.get('properties') or () if k == 'objectLayer'), '')
        loose = layer in LOOSE_LAYERS or (layer.startswith('Habitat_') and o.get('template') in ROCK_SHAPES)
        if loose and paint is not None and paint[t.cell(o['x'], o['y'])] > PATH_CLEAR:   # (a habitat's beasts may stand on a path)
            continue
        if falls is not None and falls[t.cell(o['x'], o['y'])] and (
                loose or any(w in o.get('template', '').lower() for w in ('tree', 'shrub', 'bush', 'rock', 'log', 'fern'))):
            continue          # a waterfall's pool, notch, stream and tarn stay clear (falls.py)
        keep.append(o)
    return keep, len(objs) - len(keep)


FLAG_ROOM = 100.0       # the ground an army needs round a capture flag ...
FLAG_OPEN = .9          # ... and how much of it must be open; EA's own flags: .87 at the least, nearly all above .95
PORT_OPEN = .4          # (a port's flag has the shore beside it)
FLAG_STEP = 8.0         # a flag this far above or below its building stands on another ledge (24 of 2,280 stood 16+ off)


def open_flags(t, objs, starts):
    """Every capture flag where an army can stand round it: a flag hemmed in by a cliff, water or walls goes to the
    openest side of its structure (it was always due east; a signal fire by a waterfall couldn't be captured - owner
    2026-12-23; EA's own flags stand on every side). Moves the objects in `objs`; returns how many."""
    from companion.generation import texturing
    from companion.generation.fastflood import flood
    from mapworkshop.mapkit.sites import FLAG, LINKED
    flags = [o for o in objs if o['template'] == FLAG]
    if not flags:
        return 0
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep & ~t.water
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    if getattr(t, 'deck', None) is not None:
        walk |= t.deck
    reached = flood(walk, [t.cell(x, y) for x, y in starts])
    solid = asset_rules.Occupied(objs, margin=5)
    ring = [(r * math.cos(k * math.tau / n), r * math.sin(k * math.tau / n))
            for r, n in ((0, 1), (30, 6), (60, 10), (FLAG_ROOM, 16)) for k in range(n)]
    ex, ey = t.extent

    def room(x, y, ground):
        good = 0
        for dx, dy in ring:
            p = (x + dx, y + dy)
            good += 0 < p[0] < ex and 0 < p[1] < ey and bool(ground[t.cell(*p)]) and p not in solid
        return good / len(ring) if ground[t.cell(x, y)] and (x, y) not in solid else 0.0
    moved = 0
    sites = [o for o in objs if o['template'] in LINKED]

    def step(x, y, site):
        return abs(float(t.z[t.cell(x, y)]) - float(t.z[t.cell(site['x'], site['y'])]))
    for f in flags:
        near = min(sites, key=lambda o: math.dist((o['x'], o['y']), (f['x'], f['y'])), default=None)
        if near is None or math.dist((near['x'], near['y']), (f['x'], f['y'])) > 200:
            continue
        far = LINKED[near['template']][0]
        a0 = math.atan2(f['y'] - near['y'], f['x'] - near['x'])
        for ground in (reached, walk):           # (an island's site is reached by ship: judged on its own ground)
            now = room(f['x'], f['y'], ground)
            if now >= (PORT_OPEN if near['template'] == 'ShipWright' else FLAG_OPEN):
                break
            best = max(((room(near['x'] + d * math.cos(a0 + k * math.tau / 24),
                              near['y'] + d * math.sin(a0 + k * math.tau / 24), ground),
                         -abs(d - far), -min(k, 24 - k), d, a0 + k * math.tau / 24)
                        for d in (far, far + 25) for k in range(24)))
            if best[0] > 0:
                break
        if now >= (PORT_OPEN if near['template'] == 'ShipWright' else FLAG_OPEN):
            if near['template'] != 'ShipWright' and step(f['x'], f['y'], near) > FLAG_STEP:
                # open, but over the edge of the ledge its building stands on: to the nearest open side on the level
                for k in sorted(range(1, 24), key=lambda k: min(k, 24 - k)):
                    x, y = (near['x'] + far * math.cos(a0 + k * math.tau / 24),
                            near['y'] + far * math.sin(a0 + k * math.tau / 24))
                    if 0 < x < ex and 0 < y < ey and step(x, y, near) <= FLAG_STEP / 2 and room(x, y, ground) >= FLAG_OPEN:
                        f['x'], f['y'] = x, y
                        moved += 1
                        break
            continue
        if best[0] > now + .03:
            f['x'], f['y'] = near['x'] + best[3] * math.cos(best[4]), near['y'] + best[3] * math.sin(best[4])
            moved += 1
    return moved


def seat_rocks(m, t, objs=None, dirty=False):
    """Every rock sat on the final ground (asset_rules.seat_rock): sunk where an edge would hang, turned or moved a
    little where that finds it a seat, removed where it has none. Returns (sunk, moved, removed). `objs`: the map's
    objects as just read (one read of the object list costs ~0.7 s on a big map: roadmap P1.C2); `dirty`: that list
    differs from the map's already, so it is written back even if no rock moves."""
    keep, sunk, turned, removed = [], 0, 0, 0
    occupied = None
    objs = objs if objs is not None else m.objects()
    built = asset_rules.Occupied([o for o in objs if o.get('template') not in ROCK_SHAPES
                                  and not NOT_BUILT.search(o.get('template') or '')], margin=4)
    before = [dict(o) for o in objs]          # as they lie before any is moved (what stands where, for nudges)
    for o in objs:
        tpl = o.get('template')
        if tpl not in ROCK_SHAPES:
            keep.append(o)
            continue
        scale = next((float(v) for k, _, v in o.get('properties') or () if k == 'objectPrototypeScale'), 1.0)
        angle = float(o.get('angle') or 0.0)
        layer = next((v for k, _, v in o.get('properties') or () if k == 'objectLayer'), '')
        if WILD_ROCKS.match(layer) and _into(built, tpl, o['x'], o['y'], angle, scale):
            if occupied is None:
                occupied = asset_rules.Occupied(before, margin=10)
            found = _nudged(t, tpl, o['x'], o['y'], angle, scale, occupied, built)
            if found is None:
                removed += 1
                continue
            o['x'], o['y'], angle, _ = found
            o['angle'] = angle
            turned += 1
        z = asset_rules.seat_rock(t, tpl, o['x'], o['y'], angle, scale)
        if z is None:
            for k in range(1, TURNS):
                z = asset_rules.seat_rock(t, tpl, o['x'], o['y'], angle + k * 2 * math.pi / TURNS, scale)
                if z is not None:
                    o['angle'] = angle + k * 2 * math.pi / TURNS
                    turned += 1
                    break
        if z is None:
            if occupied is None:
                occupied = asset_rules.Occupied(before, margin=10)
            found = _nudged(t, tpl, o['x'], o['y'], angle, scale, occupied)
            if found is not None:
                o['x'], o['y'], o['angle'], z = found
                turned += 1
        if z is None:
            removed += 1
            continue
        if z < 0:
            o['z'] = min(float(o.get('z') or 0.0), z)
            sunk += 1
        keep.append(o)
    if sunk or turned or removed or dirty:
        m.set_objects(keep)
    return sunk, turned, removed
