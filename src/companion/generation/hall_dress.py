"""What fills the floors of a dwarf delving (owner 2026-12-25: "the dwarf maps look so barren"; and of the first try, scenes
dropped wherever the floor was open: "oddly positioned and kind of unnatural"). As EA's Erebor is furnished (its rooms'
measures, 2026-12-25): every hall has a purpose, its furniture stands against the walls, evenly in the bay between two
torches, and what stands on the floor stands in the middle of it, on a carpet or an inlay.

halls()  a purpose to each hall (feasting, arms, treasure, stores, the dead, craft): wall bays and a middle to suit
mine()   where they still dig: miners' camps, timber stacks, spoil, ore set out to be carted, loose stone.

Scenery only. Nearly all of it is the kind armies walk through and a building clears away; nothing is set on a base's
ground, a farm site, a site, a lair, a carpet or in the water."""
import math
import random

import numpy as np

CELL = 10.0
SCENE_START = 720.0       # the diggings' scenes keep this far from a base
FARM = 230.0              # how the farm sites come in `objectives`; furniture may stand closer (building clears it away):
FARM_ROOM = 95.0
SIZE = 1.0


def _some(rng, *names):
    from companion.biomes.ecology import _installed
    names = _installed(list(names))
    return rng.choice(names) if names else None


def _goods(rng):
    return _some(rng, 'IthilienSupplies01', 'IthilienSupplies02', 'IthilienSupplies03', 'IthilienSupplies04',
                 'IthilienSupplies05', 'Barrel02', 'BarrelKeg')


def _builder(m, t, b, objectives, seed, farm=FARM_ROOM):
    """A builder of our own: the columns, shrines and carpets already there, but the farm sites kept only FARM_ROOM clear."""
    from companion.generation.features import _Builder
    from mapworkshop.mapkit.relief import distance_to
    from companion.generation.terrain import resample
    shut = t.rock | (t.start_dist < 560) | (distance_to(t.rock) * CELL < 18)
    keep = [(x, y, farm if r == FARM else r) for x, y, r in objectives]
    keep += [(x, y, r + 25) for x, y, r in b.placed]
    halls = t.masonry
    keep += [(*halls['dais'], 420)] if halls.get('dais') else []
    keep += [(*p, 190) for p, _ in halls['shrines']]
    keep += [(*p, 70) for line in getattr(t, 'rugs', None) or () for p in resample(list(line), 30.0)]
    for x, y, r in keep:
        (rs, cs), d = t.window(x, y, r)
        shut[rs, cs] |= d < r
    return _Builder(m, t, shut, random.Random(seed), seed)


# --- The walls. A bay is the stretch between two torches: `n` tiles of 100. Each motif lists its pieces in the bay's own
# frame: u along the wall from the bay's middle, v out from the wall tile's middle toward the wall (EA's cupboards stand at
# 19, its ovens at 14), the turn from the way the wall lies (0: as EA turns its cupboards and vats), height, scale.

def _tiers(u, v, rows=3, wide=5):
    """Vats stacked as EA's cellars have them: five, four and three."""
    return [('WineVat', u + (i - (wide - k - 1) / 2) * 17.5, v, 0.0, k * 15.0, None) for k in range(rows) for i in range(wide - k)]


def _w_vats(rng, n):
    m = max(1, min(3, n - rng.randint(0, 2)))
    return [q for i in range(m) for q in _tiers((i - (m - 1) / 2) * 100, 6, rng.choice((2, 3, 3)))]


def _w_cupboards(rng, n):
    every = rng.choice((1, 1, 2))
    name = ['EreborRack02', 'EreborRack02', 'EreborRack01']
    at = [i for i in range(n) if (min(i, n - 1 - i)) % every == 0]
    return [(rng.choice(name), (i - (n - 1) / 2) * 100 + s * 14.5, 19, 0.0, 0.0, None) for i in at for s in (-1, 1)]


def _w_arms(rng, n):
    out = [('EreborRack02', s * ((n - 1) / 2 * 100 + d), 19, 0.0, 0.0, None) for s in (-1, 1) for d in (-15, 14)]
    m = max(1, (n - 2) * 2)
    return out + [('IthilienWeapRackSprs', (i - (m - 1) / 2) * 42, 17, math.pi / 2, 0.0, None) for i in range(m)]


def _w_gold(rng, n):
    half = max(60.0, n * 50 - rng.uniform(40, 90))
    k = max(3, int(half * 2 / 42))
    out = [('EreborGold01', -half + 2 * half * i / (k - 1) + rng.uniform(-7, 7), 14 - rng.uniform(0, 12), rng.random() * math.tau, 0.0, None) for i in range(k)]
    out += [('EreborGold01', rng.uniform(-.5, .5) * half, -28 + rng.uniform(-8, 8), rng.random() * math.tau, 0.0, None) for _ in range(k // 2)]
    return out


def _w_fathers(rng, n):
    who, urn = _some(rng, 'Statue01', 'Statue02', 'Statue03'), _some(rng, 'Urn01', 'Urn02')
    at = [0.0] if n < 4 else [-(n // 2 - .5) * 100 + 100 * (n % 2) / 2, (n // 2 - .5) * 100 - 100 * (n % 2) / 2] + ([0.0] if n >= 6 else [])
    return [(who, u, 8, math.pi, 0.0, 1.1) for u in at] + [(urn, u + s * 34, 16, 0.0, 0.0, 1.3) for u in at for s in (-1, 1)]


def _w_kitchen(rng, n):
    m = max(1, (n + 1) // 2)
    out = [('EreborBBQ01', (i - (m - 1) / 2) * 120, 14, -math.pi / 2, 0.0, None) for i in range(m)]
    k = min(4, 2 * m)
    out += [('FirePit', (i - (k - 1) / 2) * 41, -95 - 41 * j, 0.0, 0.0, None) for i in range(k) for j in (0, 1)]
    return out + [(_goods(rng), s * (m * 60 + 25 + 24 * i), 14, rng.uniform(-.2, .2), 0.0, None) for s in (-1, 1) for i in range(2)]


def _w_goods(rng, n):
    out = []
    for s in (-1, 1):                               # a pile at each end of the bay, tight to the wall
        u0 = s * ((n - 1) / 2 * 100 + 10)
        for i in range(rng.randint(3, 5)):
            out.append((_goods(rng), u0 - s * i * 30, 15 + rng.uniform(-3, 3), rng.choice((0.0, math.pi / 2)) + rng.uniform(-.1, .1), 0.0, None))
        out.append((_goods(rng), u0 - s * rng.uniform(5, 25), -16, rng.uniform(-.3, .3), 0.0, None))
    return out


def _w_craft(rng, n):
    out = [('EreborBBQ01', 0, 14, -math.pi / 2, 0.0, None)]
    out += [('EreborCutter01', s * 85, 6, -math.pi / 2, 0.0, None) for s in (-1, 1)] if n >= 3 else []
    out += [('Table01', s * 28, -42, 0.0, 0.0, None) for s in (-1, 1)]
    if n >= 5:
        out += [('EreborCart02', -180, 4, 0.0, 0.0, None), ('IthilienWeapRackSprs', 160, 17, math.pi / 2, 0.0, None), ('IthilienWeapRackSprs', 205, 17, math.pi / 2, 0.0, None)]
    return out + [(_some(rng, 'MoriaHammerA', 'MoriaHammerB', 'MoriaBucketA'), s * 28, -20, rng.random() * 6, 0.0, None) for s in (-1, 1)]


def _w_tombs(rng, n):
    m = max(1, (n + 1) // 2)
    out = [('PMTomb01', (i - (m - 1) / 2) * 170, -6, math.pi / 2, 0.0, None) for i in range(m)]
    return out + [('TombColumn01', (i - m / 2) * 170, 10, 0.0, 0.0, 1.5) for i in range(m + 1)]


def _w_urns(rng, n):
    urn, k = _some(rng, 'Urn01', 'Urn02'), n * 2 - 1
    return [('Bench02' if i % 4 == k // 2 % 4 else urn, (i - (k - 1) / 2) * 50, 17, 0.0, 0.0, 1.2) for i in range(k)]


# --- The middle of a hall: (how far it reaches from its middle, inlays, pieces). An inlay is (road type, corners the way
# round EA draws them); pieces (template, x, y, turn, scale).
def _ring(name, r, sides=8, at=(0.0, 0.0), first=.5):
    return name, [(at[0] + r * math.cos((i + first) * math.tau / sides), at[1] + r * math.sin((i + first) * math.tau / sides)) for i in range(sides)]


def _mat(name, at, a, hu, hv):
    c, s = math.cos(a), math.sin(a)
    return name, [(at[0] + u * c - v * s, at[1] + u * s + v * c) for u, v in ((hu, hv), (-hu, hv), (-hu, -hv), (hu, -hv))]


def _f_feast(rng):
    """EA's feasting hall: a fire on a great round carpet, and tables in twos on carpets of their own round about."""
    n = rng.choice((4, 4, 6))
    d = 205.0 if n == 4 else 245.0
    inlays, out = [_ring('EreborRug02', 118.0)], [('FirePit', 0, 0, 0.0, 1.7)]
    out += [('Bench02', 62 * math.cos(a), 62 * math.sin(a), a, None) for a in (k * math.tau / 8 for k in range(8))]
    for k in range(n):
        a = k * math.tau / n
        at = d * math.cos(a), d * math.sin(a)
        inlays.append(_mat('EreborRug02', at, a, 48, 62))
        out += [('EreborTable01', at[0] - s * 29 * math.sin(a), at[1] + s * 29 * math.cos(a), a, None) for s in (-1, 1)]
    return d + 60, inlays, out


def _f_tables(rng):
    """Long tables end to end on red carpets, side by side."""
    rows, n = rng.choice((1, 2, 2)), rng.choice((3, 4, 5))
    inlays, out = [], []
    for j in range(rows):
        v = (j - (rows - 1) / 2) * 150
        half = n * 27 + 32
        inlays.append(('EreborRug01', [(-half, v), (half, v)]))
        out += [('EreborTable01', (i - (n - 1) / 2) * 54, v, 0.0, None) for i in range(n)]
    return max(n * 27 + 60, rows * 75 + 20), inlays, out


def _f_gold(rng):
    """The counting floor: gold in a square of inlay, urns at its corners."""
    out = [('EreborGold01', x * 34 + rng.uniform(-6, 6), y * 34 + rng.uniform(-6, 6), rng.random() * 6, rng.uniform(.9, 1.2)) for x, y in ((0, 0), (-1, 0), (1, 0), (0, 1), (0, -1))]
    out += [('Urn01', sx * 92, sy * 92, 0.0, 1.4) for sx in (-1, 1) for sy in (-1, 1)]
    return 190, [_ring('EreborRoad01', 160.0, 4, first=0), _ring('EreborRoad01', 92.0, 4, first=0)], out


def _f_statue(rng):
    who = _some(rng, 'Statue01', 'Statue02', 'Statue03')
    out = [(who, 0, 0, rng.randrange(4) * math.pi / 2, 1.8)]
    out += [('EreborTorch', 105 * sx, 105 * sy, 0.0, None) for sx in (-1, 1) for sy in (-1, 1)]
    return 150, [_ring('EreborRoad01', 95.0)], out


def _f_fire(rng):
    """A fire to sit round. (Not EreborWell: its model hangs beside its place, off the floor.)"""
    out = [('FirePit', 0, 0, 0.0, 2.0)] + [('Bench02', 56 * math.cos(a), 56 * math.sin(a), a, 1.3) for a in (k * math.pi / 4 for k in range(8))]
    out += [('EreborTorch', 118 * sx, 118 * sy, 0.0, None) for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    return 150, [_ring('EreborRoad01', 95.0)], out


def _f_stores(rng):
    """Vats and crates in ranks, a lane between."""
    n, out = rng.choice((2, 3)), []
    for j in (-1, 1):
        for i in range(n):
            u = (i - (n - 1) / 2) * 105
            if rng.random() < .5:
                out += [(a, u + b, j * 52 + c, math.pi / 2, None, z) for a, b, c, _, z, _ in _tiers(0, 0, 2)]
            else:
                out += [('IthilienSupplies01', u + d, j * 52, 0.0, None) for d in (-26, 26)]
    return n * 52 + 30, [], out


def _f_tombs(rng):
    """The kings of old, two and two down an aisle of carpet."""
    n = rng.choice((2, 3))
    out = [('PMTomb01', (i - (n - 1) / 2) * 130, s * 95, math.pi / 2, None) for i in range(n) for s in (-1, 1)]
    out += [('TombColumn01', (i - n / 2) * 130, s * 95, 0.0, 1.6) for i in range(n + 1) for s in (-1, 1)]
    return n * 65 + 40, [('EreborRug01', [(-n * 65 - 10, 0), (n * 65 + 10, 0)])], out


# What a hall is for: (chance, wall motifs, middles)
PURPOSES = {
    'feast': (1.2, {_w_kitchen: 1.2, _w_vats: 1.2, _w_goods: .7, _w_fathers: .4}, {_f_feast: 3.0, _f_tables: 1.4}),
    'arms': (1.0, {_w_cupboards: 1.2, _w_arms: 1.4, _w_craft: .5, _w_fathers: .4}, {_f_statue: 1.0, _f_fire: .5, _f_tables: .3}),
    'treasure': (.6, {_w_gold: 1.3, _w_cupboards: .7, _w_fathers: .6, _w_urns: .5}, {_f_gold: 1.5, _f_statue: .6}),
    'stores': (.9, {_w_vats: 1.4, _w_goods: 1.3, _w_cupboards: .5}, {_f_stores: 1.4, _f_fire: .7}),
    'dead': (.6, {_w_tombs: 1.2, _w_fathers: 1.0, _w_urns: .7}, {_f_tombs: 1.4, _f_statue: .7}),
    'craft': (.9, {_w_craft: 1.5, _w_arms: .7, _w_goods: .8, _w_cupboards: .4}, {_f_fire: .9, _f_stores: .9}),
}
HALL_WIDE = 1150.0        # about how far one hall's purpose reaches
BARE = .14                # wall bays left bare
MIDDLES_APART = 500.0


def _pick(rng, weights):
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def _inlay(m, name, corners, n):
    """Inlay or carpet through `corners` (closed, but for a strip of two), as EA lays them."""
    from mapworkshop.mapkit.roads import ALPHA_JOIN, ANGLED, END, START
    option = ALPHA_JOIN if len(corners) == 2 else ANGLED
    out, made = [], []
    for k, (p, q) in enumerate([tuple(corners)] if len(corners) == 2 else zip(corners, corners[1:] + corners[:1])):
        for point, flag, end in ((p, START, 'start'), (q, END, 'end')):
            made.append(point)
            out.append(m.encode_object(dict(template=name, x=point[0], y=point[1], z=0.0, angle=0.0, flags=flag | option,
                                            properties=[('originalOwner', 3, '/team'), ('uniqueID', 3, f'Hall floor {n}_{k}_{end}'),
                                                        ('objectLayer', 3, 'DwarfFloors')])).encode())
    m.chunk('ObjectsList').data += b''.join(out)


# What stands in pairs down both sides of a carpet, by turns: (template, scale)
AVENUES = [[('Statue01', 1.6), ('EreborTorch', None)], [('EreborTorch', None)], [('Statue02', 1.6), ('EreborTorch', None)],
           [('TombColumn01', 1.8), ('EreborTorch', None)], [('Statue03', 1.6), ('EreborTorch', None)]]


def halls(m, t, outer, objectives, seed):
    """Furnish the finished halls. Returns {what: how many}."""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    from mapworkshop.mapkit.relief import distance_to
    rng = random.Random(seed + 9961)
    grid = t.masonry['grid']
    b = _builder(m, t, outer, objectives, seed)
    free = ~(t.rock | t.water | t.abyss | b.blocked) & (t.slope < .2)
    raw = getattr(t, 'raw', None)
    if raw is not None:
        free &= ~raw
    laid = ~(t.rock | t.water | t.abyss | _builder(m, t, outer, objectives, seed, 0.0).blocked) & (t.slope < .2)    # carpets may lie under a farm site
    if raw is not None:
        laid &= ~raw
    has, counts, made = {}, {}, 0
    ex, ey = t.extent

    def ok(x, y):
        return 80 < x < ex - 80 and 80 < y < ey - 80 and bool(free[t.cell(x, y)])

    def put(name, x, y, turn, z=0.0, scale=None, layer='HallDress'):
        if name not in has:
            has[name] = bool(_installed([name]))
        if has[name]:
            add_object(m, name, x, y, angle=math.remainder(turn, math.tau), layer=layer, z=z,
                       extra=[('objectPrototypeScale', 2, round(scale, 3))] if scale else [])
            return 1
        return 0

    def close(x, y, r):
        (rs, cs), d = t.window(x, y, r)
        free[rs, cs] &= d >= r
        laid[rs, cs] &= d >= r

    # Down the carpets, in whole pairs only and evenly from the middle
    avenues = 0
    for a, e in getattr(t, 'rugs', None) or ():
        length, way = math.dist(a, e), math.atan2(e[1] - a[1], e[0] - a[0])
        if rng.random() < .2 or length < 260:
            continue
        kinds, step = rng.choice(AVENUES), rng.choice((130.0, 160.0))
        n = int((length / 2 - 40) / step)
        for k in range(-n, n + 1):
            name, scale = kinds[abs(k) % len(kinds)]
            mid = a[0] + (length / 2 + k * step) * math.cos(way), a[1] + (length / 2 + k * step) * math.sin(way)
            pair = [(mid[0] + 84 * math.cos(way + s * math.pi / 2), mid[1] + 84 * math.sin(way + s * math.pi / 2), way - s * math.pi / 2) for s in (-1, 1)]
            if all(ok(x, y) for x, y, _ in pair):
                for x, y, turn in pair:
                    avenues += put(name, x, y, turn, scale=scale)
                    close(x, y, 34)
    counts['avenues'] = avenues

    # Each hall's purpose: seeds a hall apart over the floor, every purpose once before any comes twice
    rows, cols = np.nonzero(free)
    seeds, deck = [], []
    for k in rng.sample(range(len(rows)), min(len(rows), 1500)):
        q = float(t.x[rows[k], cols[k]]), float(t.y[rows[k], cols[k]])
        if all(math.dist(q, s[0]) > HALL_WIDE for s in seeds):
            if not deck:
                deck = sorted(PURPOSES, key=lambda f: rng.random() ** (1 / PURPOSES[f][0]))
            seeds.append((q, deck.pop()))
    if not seeds:
        return counts
    purpose = lambda q: PURPOSES[min(seeds, key=lambda s: math.dist(q, s[0]))[1]]      # noqa: E731

    # The middles: midway between the walls, the columns and what is let into the floor - what a player sees of the hall
    # (centred on the open ground by farm sites too, they stood out of true for no reason to be seen)
    from companion.generation.terrain import resample
    solid = t.rock | t.water | t.abyss
    if raw is not None:
        solid |= raw
    for x, y, r in outer.placed:
        solid[t.cell(x, y)] = True
    for line in getattr(t, 'inlaid', None) or ():
        for p in resample(list(line), 10.0):
            solid[t.cell(*p)] = True
    room = distance_to(solid) * CELL
    far = lambda x, y, d: ok(x, y) and room[t.cell(x, y)] >= d               # noqa: E731
    spots = []
    for k in sorted(range(0, len(rows), 7), key=lambda k: -room[rows[k], cols[k]]):
        r0 = float(room[rows[k], cols[k]])
        if r0 < 100 or len(spots) > 60:
            break
        q = float(t.x[rows[k], cols[k]]), float(t.y[rows[k], cols[k]])
        u, v = grid.uv(*q)
        q = grid.xy(round(u / 50) * 50, round(v / 50) * 50)
        if any(math.dist(q, s) < MIDDLES_APART for s in spots) or not ok(*q) or t.start_dist[t.cell(*q)] < 800:
            continue
        middles = purpose(q)[2]
        for kind in sorted(middles, key=lambda f: -rng.random() ** (1 / middles[f])):         # noqa: B023
            reach, inlays, pieces = kind(rng)
            turn = grid.theta + rng.randrange(4) * math.pi / 2
            ca, sa = math.cos(turn), math.sin(turn)
            to = lambda x, y: (q[0] + x * ca - y * sa, q[1] + x * sa + y * ca)          # noqa: E731, B023
            lines = [p for _, cs in inlays for a, e in zip(cs, cs[1:] + cs[:1]) for p in resample([to(*a), to(*e)], 25.0)]
            if all(far(*to(p[1], p[2]), 45) for p in pieces) and all(laid[t.cell(*p)] and room[t.cell(*p)] >= 60 for p in lines):
                break
        else:
            continue
        for name, corners in inlays:
            if _installed(['EreborTable01']):
                _inlay(m, name, [to(*c) for c in corners], made)
            made += 1
        for p in pieces:
            put(p[0], *to(p[1], p[2]), turn + p[3], scale=p[4], z=p[5] if len(p) > 5 else 0.0)
        close(*q, reach)
        spots.append(q)
        counts[kind.__name__[3:]] = counts.get(kind.__name__[3:], 0) + 1

    # The walls: every straight run, cut at its torches into bays, each bay furnished from its middle out
    runs, lit = {}, t.masonry.get('lit') or []
    for r, c, k, p, h in t.masonry.get('runs') or ():
        runs.setdefault((k, c if k in (0, 2) else r), []).append((r if k in (0, 2) else c, p, h))
    for key in sorted(runs):
        bay, last = [], None
        for along, p, h in [*sorted(runs[key]), (None, None, None)]:
            whole = p is not None and ok(*p) and t.start_dist[t.cell(*p)] > 560 and all(math.dist(p, q) > 30 for q in lit)
            if bay and (not whole or along != last + 1 or len(bay) == 7):
                n, mid, way = len(bay), [sum(q[0][i] for q in bay) / len(bay) for i in (0, 1)], bay[0][1]
                if rng.random() > BARE:
                    motif = _pick(rng, purpose(mid)[1])
                    for name, u, v, turn, z, scale in motif(rng, n):
                        side = way - math.pi / 2
                        q = mid[0] + u * math.cos(side) + v * math.cos(way), mid[1] + u * math.sin(side) + v * math.sin(way)
                        if name and abs(u) <= n * 50 + 8 and ok(*q):
                            put(name, *q, way + turn, z=z, scale=scale)
                    word = 'wall ' + motif.__name__[3:]
                    counts[word] = counts.get(word, 0) + 1
                bay = []
            if whole:
                bay.append((p, h))
            last = along
    outer.blocked |= ~free & ~t.rock & (t.start_dist > 560) & ~b.blocked
    return counts


def _open(t, b, rough):
    """The floor a scene may stand on: finished paving, or (rough) where they still dig."""
    raw = getattr(t, 'raw', None)
    raw = np.zeros(t.rock.shape, bool) if raw is None else raw
    free = ~(t.rock | t.water | t.abyss | b.blocked) & (t.slope < .3) & (t.start_dist > SCENE_START) & (raw if rough else ~raw)
    return free


def _set(t, b, free, at, turn, pieces, layer):
    ca, sa = math.cos(turn), math.sin(turn)
    n = 0
    for name, u, v, a, scale in pieces:
        u, v = u * SIZE, v * SIZE
        x, y = at[0] + u * ca - v * sa, at[1] + u * sa + v * ca
        if name and free[t.cell(x, y)]:
            n += bool(b.put(name, x, y, layer, radius=2, angle=math.remainder(turn + a, math.tau), max_slope=.4,
                            scale=(scale or 1.0) * SIZE))
    return n


def _clear(t, free, at, turn, hu, hv):
    ca, sa = math.cos(turn), math.sin(turn)
    us, vs = np.linspace(-hu, hu, max(3, int(hu / 14))), np.linspace(-hv, hv, max(3, int(hv / 14)))
    ex, ey = t.extent
    for u in us:
        for v in vs:
            x, y = at[0] + u * ca - v * sa, at[1] + u * sa + v * ca
            if not (100 < x < ex - 100 and 100 < y < ey - 100) or not free[t.cell(x, y)]:
                return False
    return True


def _scenes(t, b, rng, free, kinds, most, turn, layer, apart, extra=None, limit=None):
    """Lay the scenes out where they fit, every kind once before any comes twice, none more often than `limit` says.
    Returns {kind: how many}."""
    from mapworkshop.mapkit.relief import distance_to
    counts, spots, deck = {}, [], []
    room = distance_to(~free) * CELL
    rows, cols = np.nonzero(room > 70)
    for k in rng.sample(range(len(rows)), min(len(rows), 2500)):
        if len(spots) >= most:
            break
        at = float(t.x[rows[k], cols[k]]), float(t.y[rows[k], cols[k]])
        if any(math.dist(at, q) < apart for q in spots):
            continue
        if not deck:
            left = [f for f in kinds if counts.get(f.__name__.strip('_'), 0) < (limit or {}).get(f, 99)]
            deck = sorted(left, key=lambda f: rng.random() ** (1 / kinds[f]))
        for kind in deck[-3:]:                 # (the next one that fits here)
            hu, hv, pieces = kind(rng)
            hu, hv = hu * SIZE, hv * SIZE
            a = turn + rng.randrange(4) * math.pi / 2 if turn is not None else rng.random() * math.tau
            if _clear(t, free, at, a, hu, hv) and _set(t, b, free, at, a, pieces, layer):
                spots.append(at)
                if extra:
                    extra(at, a, hu, hv)
                deck.remove(kind)
                counts[kind.__name__.strip('_')] = counts.get(kind.__name__.strip('_'), 0) + 1
                (rs, cs), d = t.window(*at, math.hypot(hu, hv))
                b.blocked[rs, cs] |= d < min(hu, hv)
                free[rs, cs] &= d >= min(hu, hv)
                break
    return counts



def _camp(rng):
    out = [('FirePit' if rng.random() < .5 else 'FireCampfireNight', 0, 0, 0, None)]
    n = rng.randint(3, 5)
    out += [(rng.choice(('Bench02', 'LogBlock01', 'MoriaBoxA')), 52 * math.cos(a), 52 * math.sin(a), a, None) for a in (k * math.tau / n + rng.uniform(-.2, .2) for k in range(n))]
    a0 = rng.random() * math.tau
    out += [(_goods(rng), rng.uniform(80, 105) * math.cos(a0 + k * .4), rng.uniform(80, 105) * math.sin(a0 + k * .4), rng.random() * 6, None) for k in range(4)]
    out += [(_some(rng, 'MoriaPickA', 'MoriaShovelA', 'MoriaBucketA', 'MoriaHammerA'), rng.uniform(-75, 75), rng.uniform(-75, 75), rng.random() * 6, None) for _ in range(4)]
    return 105, 105, out


def _timber(rng):
    out = [(_some(rng, 'TimberPile01', 'LogBlock01', 'Beams', 'WoodBeams02'), u + rng.uniform(-6, 6), v + rng.uniform(-6, 6), rng.uniform(-.15, .15), None)
           for u in (-60, 0, 60) for v in (-38, 38) if rng.random() < .85]
    return 90, 65, out + [('EreborCart03', 0, 0, rng.uniform(-.3, .3), None)]


def _spoil(rng):
    out = []
    for _ in range(rng.randint(9, 14)):
        a, d = rng.random() * math.tau, abs(rng.gauss(0, 42))
        out.append((_some(rng, 'BlueMtnRubble', 'BlueMtnRubble2', 'MoriaDebrisPileB'), d * math.cos(a), d * math.sin(a), rng.random() * 6, rng.uniform(.6, 1.0)))
    out += [('EreborCart01', 85, 0, rng.uniform(-.5, .5), None), ('MoriaShovelA', 60, 25, 1.0, None)]
    return 95, 80, out


def _won(rng):
    out = [('EreborGold01', (i - 1) * 50 + rng.uniform(-8, 8), rng.uniform(-10, 10), rng.random() * 6, rng.uniform(.7, 1.0)) for i in range(3)]
    out += [(_some(rng, 'EreborCart01', 'EreborCart02', 'EreborCart03'), (i - .5) * 90, 62, rng.uniform(-.2, .2), None) for i in range(2)]
    out += [('EreborCutter01', 0, -62, 0, None), ('MoriaBoxA', 55, -48, .4, None), ('MoriaBucketA', -48, -50, 0, None), ('MoriaPickA', -70, -35, 2, None)]
    return 105, 85, out


MINE = {_camp: 1.0, _timber: 1.0, _spoil: 1.2, _won: .8}


def mine(m, t, outer, objectives, seed):
    """Furnish the diggings. Returns {kind: how many}."""
    if getattr(t, 'raw', None) is None or not t.raw.any():
        return {}
    rng = random.Random(seed + 9962)
    b = _builder(m, t, outer, objectives, seed + 1)
    free = _open(t, b, rough=True)
    share = float(t.raw.sum()) / 2500                                  # (stretches of 500 x 500)
    counts = _scenes(t, b, rng, free, MINE, int(min(36, 3 + share * 1.7)), None, 'MineScenes', 330.0)
    rows, cols = np.nonzero(free)
    n = 0
    for k in rng.sample(range(len(rows)), min(len(rows), int(min(260, share * 11)))):       # loose stone, a few together
        x, y = float(t.x[rows[k], cols[k]]), float(t.y[rows[k], cols[k]])
        for _ in range(rng.randint(1, 4)):
            q = x + rng.gauss(0, 26), y + rng.gauss(0, 26)
            if free[t.cell(*q)]:
                n += bool(b.put(_some(rng, 'BlueMtnRubble', 'BlueMtnRubble2'), *q, 'MineStone', radius=6, max_slope=.6,
                                scale=rng.uniform(.3, .75)))
    counts['loose stone'] = n
    return counts
