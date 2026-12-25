"""Mountain holds: a dwarf hall cut into a mountain on an open map, walked into from the land outside.

Owner 2026-12-23: "There's also maps that have both underground and surface together and that would be cool to add to
the generator to be able to procedurally make". EA's Erebor (its halls open on Dale) and the community's Mithril Hills
II are made this way. A stony mount is raised clear of the roads, a square-cut hall laid inside it on the tile grid of
the game's masonry (dwarf_halls), and two or three gates cut through to the land outside, so it is never a dead end.
Its floor is level, so farms, lairs and outposts can stand in it like any other ground: a place worth taking.

By chance, by region; never on a mirrored map (the land is copied there), and on a fair one only about as far from one
side as from the other."""
import math
import random
from types import SimpleNamespace

import numpy as np

from mapworkshop.mapkit.earth import fbm
from mapworkshop.mapkit.relief import distance_to

from companion.generation import dwarf_halls
from companion.generation.dwarf_halls import TILE, WALL_TOP

ODDS = {'erebor': .7, 'moria': .7, 'dale': .4, 'ettenmoors': .4, 'fornost': .2, 'neutral': .15, 'isengard': .15,
        'gondor': .12, 'rohan': .12, 'rhun': .12, 'mirkwood': .08, 'mordor': .1}
MORE = 2.5                # the player asks for more signature places: this many times as likely
FORCE = [None]            # tests: True / False
MOUNT = 270.0             # how thick the mountain stands round the hall
FAR_FROM_BASE = 1100.0    # (its rock, not its middle)
ROOM = 380.0              # clear ground round its middle; off the map's edge counts, a mountain may back onto it
GATE_CLEAR = 260.0        # lairs and sites keep this far from the way through a gate...
GATE_DEEP = 450.0         # ...which runs this far in from the ground before it
FAIR = .15                # on a fair map: the two nearest sides' distances differ by no more than this share


def odds(weights):
    return sum(w * ODDS.get(r, 0.0) for r, w in weights.items())


def _smooth(a, b, v):
    s = np.clip((v - a) / (b - a), 0, 1)
    return s * s * (3 - 2 * s)


def _shape(rng):
    """The hall's tiles about (0, 0) as (row, column) and its gates [(side, offset)]."""
    w, h = rng.choice(((6, 5), (7, 5), (7, 6), (8, 6), (9, 6), (7, 7)))
    tiles = {(r, c) for r in range(h) for c in range(w)}
    if rng.random() < .7:                                  # stepped corners
        k = 2 if min(w, h) > 6 else 1
        for r in range(k):
            for c in range(k):
                tiles -= {(r, c), (h - 1 - r, c), (r, w - 1 - c), (h - 1 - r, w - 1 - c)} if k > 1 else set()
    if min(w, h) >= 7 and rng.random() < .5:               # a pier each side of the middle
        r = h // 2 - 1
        tiles -= {(r + i, 1 + j) for i in (0, 1) for j in (1, 2)} if w >= 9 else set()
    return tiles, w, h


def plan(t, starts, teams, weights, seed, fair, mirrored, want='auto'):
    """Choose a site and shape the ground for a hold. Returns t.hold (a dict) or None."""
    rng = random.Random(seed + 9970)
    t.hold = None
    if want == 'none':
        return None
    chance = odds(weights) * (MORE if want == 'more' else 1.0)
    if getattr(t, 'no_rock', False) or mirrored or FORCE[0] is False or (rng.random() >= chance and not FORCE[0]):
        return None
    if not dwarf_halls.kit_installed():
        return None
    ex, ey = t.extent
    side = {}
    k = 0
    for i, size in enumerate(teams or [1] * len(starts)):
        for j in range(size):
            side[k + j] = i
        k += size
    dry = t.water_dist > 160
    ok = dry & (t.corridor_dist > 130) & (t.start_dist > FAR_FROM_BASE) & (t.slope < 1.6)
    rock = getattr(t, 'rock', None)
    falls = getattr(t, 'fall_clear', None)
    if falls is not None:
        ok &= ~falls
    off = (t.x < 60) | (t.y < 60) | (t.x > ex - 60) | (t.y > ey - 60)
    ok |= off
    clear = distance_to(~ok) * 10.0
    rows_, cols_ = np.nonzero((clear > ROOM) & (t.x > 480) & (t.y > 480) & (t.x < ex - 480) & (t.y < ey - 480))
    if not len(rows_):
        return None
    for _ in range(400):
        i = rng.randrange(len(rows_))
        cx, cy = float(t.x[rows_[i], cols_[i]]), float(t.y[rows_[i], cols_[i]])
        if fair:
            by_side = {}
            for i, s in enumerate(starts):
                d = math.dist(s, (cx, cy))
                by_side[side[i]] = min(d, by_side.get(side[i], 1e9))
            near = sorted(by_side.values())
            if len(near) > 1 and near[1] - near[0] > FAIR * near[1]:
                continue
        theta = rng.uniform(0, math.pi / 2)
        shape, w, h = _shape(rng)
        grid = dwarf_halls.Grid(t.extent, (cx, cy), theta)
        r0, c0 = grid.n // 2 - h // 2, grid.n // 2 - w // 2
        tiles = np.zeros((grid.n, grid.n), bool)
        for r, c in shape:
            tiles[r0 + r, c0 + c] = True
        # the mount's own ground: clear of roads, water and bases all over
        rows = [(r0 + r, c0 + c) for r in (-1, h // 2, h) for c in (-1, w // 2, w)]
        rows += [(r0 - 2, c0 + w // 2), (r0 + h + 1, c0 + w // 2), (r0 + h // 2, c0 - 2), (r0 + h // 2, c0 + w + 1)]
        spots = [grid.middle(r, c) for r, c in rows]
        floor_ = [grid.middle(r0 + r, c0 + c) for r in (0, h - 1) for c in (0, w - 1)]
        if not all(110 < x < ex - 110 and 110 < y < ey - 110 for x, y in floor_) or not all(
                ok[t.cell(x, y)] for x, y in spots):
            continue
        # gates: the sides whose way out is open ground; two at least, on different sides
        gates = []
        for name, (dr, dc), row, col in (('n', (1, 0), r0 + h, c0 + w // 2), ('s', (-1, 0), r0 - 1, c0 + w // 2),
                                         ('e', (0, 1), r0 + h // 2, c0 + w), ('w', (0, -1), r0 + h // 2, c0 - 1)):
            out = [grid.middle(row + dr * k, col + dc * k) for k in (4, 6)]
            if all(200 < x < ex - 200 and 200 < y < ey - 200 for x, y in out) and all(
                    t.slope[t.cell(*p)] < .5 and not t.water[t.cell(*p)] and (rock is None or not rock[t.cell(*p)])
                    for p in out):
                gates.append((float(t.corridor_dist[t.cell(*out[1])]), name, (dr, dc), row, col))
        if len(gates) < 2:
            continue
        gates = sorted(gates)[:rng.choice((2, 2, 3))]
        ends = []
        for _, name, (dr, dc), row, col in gates:
            for k in range(4):
                for s in (-1, 0, 1):
                    tiles[row + dr * k + (s if dc else 0), col + dc * k + (s if dr else 0)] = True
            ends.append(grid.middle(row + dr * 3.5, col + dc * 3.5))
        ground = [float(t.z[t.cell(*p)]) for p in ends]
        if max(ground) - min(ground) > 75:
            continue
        # --- shape the ground
        floor = sum(ground) / len(ground)
        if t.water_level is not None:
            floor = max(floor, t.water_level + 6)
        rr, cc = grid.tiles_of(t.x, t.y)
        inside = tiles[rr, cc]
        hall = np.zeros_like(tiles)
        for r, c in shape:
            hall[r0 + r, c0 + c] = True
        solid = np.zeros_like(tiles)                        # the hall's whole block, piers and cut corners too
        solid[r0:r0 + h, c0:c0 + w] = True
        d = distance_to(solid[rr, cc]) * 10.0
        ragged = fbm(t.x, t.y, scale=260, seed=seed + 9971, octaves=3)
        thick = MOUNT * (1 + .22 * ragged)
        crown = WALL_TOP + 70 * np.sin(np.clip(d / thick, 0, 1) * math.pi) * (1 + .6 * ragged)
        mount = d < thick
        top = floor + crown
        rise = 1 - _smooth(thick - 75, thick, d)
        z = np.where(mount, np.maximum(t.z, t.z + (top - t.z) * rise), t.z)
        out = np.full(t.z.shape, np.inf)
        for p in ends:
            out = np.minimum(out, np.hypot(t.x - p[0], t.y - p[1]))
        apron = (1 - _smooth(170, 460, out)) * (d > MOUNT * .9) * ~(mount & ~inside)
        z = z * (1 - apron) + floor * apron
        near_wall = distance_to(~inside | ~mount) * 10.0
        z = np.where(inside & (mount | (d < MOUNT)), floor, z)
        del near_wall
        t.z = z
        t.refresh()
        reach = math.hypot(w, h) * TILE / 2 + MOUNT
        t.hold = dict(grid=grid, tiles=tiles, hall=hall, center=(cx, cy), theta=theta, floor=floor, reach=reach,
                      size=(w, h), gates=ends, inside=inside & (d < MOUNT), mount=mount & ~inside, seed=seed,
                      set=rng.choices(('erebor', 'blue'), weights=(.6, .4))[0])
        return t.hold
    return None


def circles(t):
    """The hold as clearances [(x, y, r)] for whatever grows or is built outside."""
    h = getattr(t, 'hold', None)
    return [(*h['center'], h['reach'])] if h else []


def in_gateway(t, x, y):
    """Is (x, y) in the way through one of the hold's gates? A beacon, then an outpost, stood on the carpet of its only
    open door (g3318, 2026-12-25)."""
    h = getattr(t, 'hold', None)
    for gx, gy in h['gates'] if h else ():
        dx, dy = h['center'][0] - gx, h['center'][1] - gy
        far = math.hypot(dx, dy) or 1.0
        along = min(max(((x - gx) * dx + (y - gy) * dy) / far, 0.0), GATE_DEEP)        # from outside the gate inwards
        if math.hypot(x - gx - along * dx / far, y - gy - along * dy / far) < GATE_CLEAR:
            return True
    return False


def furnish(m, t, seed):
    """The masonry, floors and carpets (dwarf_halls.furnish on the hold's own tiles)."""
    h = t.hold
    if not h:
        return {}
    rock = h['mount'] & (t.z > h['floor'] + 40)
    grid = h['grid']
    lines = [[h['center'], g] for g in h['gates']]
    view = SimpleNamespace(
        masonry=dict(grid=grid, tiles=h['tiles'], set=h['set'], shrines=[], halls=[], seed=seed),
        extent=t.extent, cell=t.cell, z=t.z, rock=rock, floor=h['inside'], abyss=np.zeros(t.z.shape, bool), falls=[], water=t.water,
        start_dist=np.full(t.z.shape, 1e6), starts=[], corridors=lines, x=t.x, y=t.y,
        great_hall=(h['center'], min(h['size']) * TILE / 2 / dwarf_halls.GREAT_FIELD * .62))
    return dwarf_halls.furnish(m, view, [], seed)


FLOORS = ('StoneErebor05', 'StoneErebor12')


def floors(t, palette, labels, cliff_last):
    """The hold's stone floors put into the painted ground: (palette, labels). The cliff stays the palette's last."""
    h = getattr(t, 'hold', None)
    if not h:
        return palette, labels
    from mapworkshop.assets.library import GameAssets
    have = GameAssets.shared().terrain_textures
    if any(n.lower() not in have for n in FLOORS):
        return palette, labels
    palette, labels = list(palette), labels.copy()
    at = len(palette) - (1 if cliff_last else 0)
    if cliff_last:
        labels[labels == at] = at + 2
    palette[at:at] = FLOORS
    u, v = h['grid'].uv(t.x, t.y)
    fine = np.maximum(np.abs(u), np.abs(v)) < min(h['size']) * TILE / 2 * .62
    labels[h['inside']] = at
    labels[h['inside'] & fine] = at + 1
    return palette, labels
