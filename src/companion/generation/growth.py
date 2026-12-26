"""Grown features: bold land shapes found in the land itself and grown out of it (owner 2026-12-01: twenty maps
"look the same at a glance"; essentially every map should be unique - but procedurally, from the place, not a
catalogue of named map types: "Can the library concepts be themselves procedurally generated and then placed?").

The relief (steps 1-3b) is read first - its broad shape, where it rises steeply, its valleys, its highs and lows
- and 0-3 features grow where the land already leans that way:
  step    an existing rise exaggerated into a bank or cliff line, along a contour where the land climbs most
  trench  a rift or gorge cut along the low ground, from one side of the map to the other
  ridge   a mountain ridge raised along the high ground, crossed at passes
  raise   flat-topped heights (mesas, plateaus) grown from the land's local highs
  sink    hollows and pits sunk into its local lows
  ring    a broken crater wall round its strongest high or low
  cells   the land broken into tables at different heights
  swells  long low waves across the land's own slope
Each feature draws its own size, height, edge (a soft rise, a steep bank, a cliff), wander and ramps; a cliff
always has ramps cut into it. The region leans the odds (the mountains to ridges and trenches, Rohan to long
steps and swells, Harad to tablelands, the forests to hollows) - by chance, never by rule.

On a fair map the features are grown in the first share and copied to every share (folded coordinates). A base's
yard stays level at the height of the ground under it (bases stand high and low). Ground already steep is left
alone, and whatever grows must leave every base reaching every other and cut no ground off: else its cliffs
are eased, then features are dropped, last first. Heights only; its own dice (seed + 9300...)."""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

from mapworkshop.mapkit.earth import fbm
from mapworkshop.mapkit.relief import distance_to

from companion.generation.fastflood import scraps

CELL = 10.0
SLOPES = {'soft': .13, 'steep': .5, 'cliff': 1.3}   # a soft rise stays buildable (< .2)     # a cliff is over texturing.IMPASSABLE_SLOPE (.95)
SLOPES_NOW = dict(SLOPES)                             # what this map's walls use (grow: no cliffs at Rock: None)
RAMP_SLOPE = .16
EDGES = (('soft', .55), ('steep', .05), ('cliff', .4))   # owner 2026-12-02: buildable ground and smooth movement as on the designed maps (local/scratch/playcompare.py)   # cliffs the exception: thin cliff bands paint as dark streaks
COUNTS = ((0, .2), (1, .5), (2, .25), (3, .05))   # (playcompare 2026-12-02: each feature costs buildable ground)   # a few big shapes, not many lines
KINDS = {'step': 1.0, 'trench': 1.0, 'ridge': .8, 'raise': 1.0, 'sink': .6, 'ring': .35, 'cells': .5, 'swells': .45}
# The region's lean (multipliers, blended by the region mix): what its land tends to grow.
LEAN = {
    'rohan': {'step': 1.6, 'swells': 1.6, 'ridge': .6}, 'shire': {'swells': 1.5, 'step': 1.2, 'cells': .5, 'ridge': .6},
    'gondor': {'step': 1.4, 'raise': 1.3}, 'dale': {'ridge': 1.2, 'step': 1.2},
    'mordor': {'trench': 1.5, 'cells': 1.4, 'ridge': 1.3, 'sink': 1.3}, 'isengard': {'trench': 1.3, 'sink': 1.3, 'cells': 1.2},
    'moria': {'ridge': 1.7, 'trench': 1.4, 'cells': 1.2}, 'erebor': {'ridge': 1.6, 'trench': 1.3, 'raise': 1.2},
    'ettenmoors': {'ridge': 1.6, 'trench': 1.4, 'sink': 1.2}, 'fornost': {'sink': 1.5, 'step': 1.2},
    'mirkwood': {'sink': 1.4, 'swells': 1.2, 'ridge': .7}, 'fangorn': {'sink': 1.3, 'swells': 1.2, 'ridge': .7},
    'lothlorien': {'sink': 1.3, 'swells': 1.3, 'cells': .6}, 'harad': {'raise': 1.6, 'cells': 1.5, 'swells': 1.3},
    'rhun': {'step': 1.3, 'raise': 1.2},
}
SCRAP = 2500                   # cells: a table or bank smaller than this is a stray lump (it stood as a round stone stump or a ringed bowl: g258, 2026-12-24)
STRIDE = 8                     # the coarse grid features are routed on (80 units)


def smoothstep(a, b, v):
    t = np.clip((v - a) / np.maximum(np.asarray(b - a, float), 1e-6), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def chaikin(points, rounds):
    for _ in range(rounds):
        out = [points[0]]
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            out += [(.75 * ax + .25 * bx, .75 * ay + .25 * by), (.25 * ax + .75 * bx, .25 * ay + .75 * by)]
        out.append(points[-1])
        points = out
    return points


def wall(sd, height, kind, ramps=None):
    """A step of `height` across signed distance `sd` (0 at the wall), soft/steep/cliff, easing into ramps."""
    if kind == 'steep' and abs(height) >= 55:
        kind = 'cliff'          # a tall steep bank is a wide band units crawl up and nothing is built on (playcompare)
    width = 1.5 * abs(height) / SLOPES_NOW[kind]
    if ramps is not None:
        width = width + (1.5 * abs(height) / RAMP_SLOPE - width) * ramps
    return height * smoothstep(-width / 2, width / 2, sd)


class Land:
    """What the features read and grow on: the grid, the broad relief and its slope, the bases, the dice, and
    where a feature may take root (anywhere inside the map, or inside the first share on a fair map)."""

    def __init__(self, z, x, y, sx, sy, starts, center, extent, fair, rng, seed):
        from companion.generation.terrain import gaussian
        self.x, self.y, self.starts, self.center = x, y, starts, center
        self.ex, self.ey = extent
        self.R = min(extent) / 2
        self.rng, self.seed, self.fair = rng, seed, fair
        self.border = int(round(-x[0, 0] / CELL))
        self.zb = gaussian(z, 25)                          # the land's broad shape
        dy, dx = np.gradient(self.zb, CELL)
        self.grad = np.hypot(dx, dy)
        self.gx, self.gy = dx, dy
        inside = (x > 400) & (x < self.ex - 400) & (y > 400) & (y < self.ey - 400)
        self.inside = inside
        self.root = inside & ((np.abs(sx - x) < CELL) & (np.abs(sy - y) < CELL) if fair else True)
        self.gaussian = gaussian
        self.dry = None                                     # the height a pit must stay above, where it stays dry

    def above(self, px, py):
        """How far the ground at a spot stands over the height a pit may be dug to."""
        return math.inf if self.dry is None else float(self.zb[self.cell(px, py)]) - self.dry

    def edge_kind(self, weights=None):
        ks = [k for k, _ in EDGES]
        return self.rng.choices(ks, weights=weights or [w for _, w in EDGES])[0]

    def cell(self, px, py):
        return int(round(py / CELL)) + self.border, int(round(px / CELL)) + self.border

    def world(self, r, c):
        return (c - self.border) * CELL, (r - self.border) * CELL

    def extremes(self, sign, count, spacing, away=900.0):
        """Up to `count` spots of the land's local highs (sign +1) or lows (-1), `spacing` apart, clear of bases."""
        local = sign * (self.zb - self.gaussian(self.zb, 60))
        ok = self.root.copy()
        for px, py in self.starts:
            ok &= np.hypot(self.x - px, self.y - py) > away
        cand = np.where(ok, local, -np.inf)
        flat = cand[::6, ::6]
        order = np.argsort(flat, axis=None)[::-1]
        out = []
        for i in order[:4000]:
            if not np.isfinite(flat.flat[i]):
                break
            r, c = np.unravel_index(i, flat.shape)
            p = (float(self.x[r * 6, c * 6]), float(self.y[r * 6, c * 6]))
            if all(math.dist(p, q) > spacing for q in out):
                out.append(p)
            if len(out) >= count * 3:
                break
        self.rng.shuffle(out)                              # among the stronger ones, by chance
        return out[:count]

    def route(self, prefer, a, b):
        """A winding path from a to b over the coarse grid, along the low ground (prefer -1) or the high (+1)."""
        from companion.generation.terrain import astar
        zc = self.zb[::STRIDE, ::STRIDE]
        lo, hi = np.percentile(zc, [5, 95])
        u = np.clip((zc - lo) / max(hi - lo, 1.0), 0, 1)
        u = u if prefer < 0 else 1 - u
        wob = fbm(self.x[::STRIDE, ::STRIDE], self.y[::STRIDE, ::STRIDE], scale=900, seed=self.seed + 9310, octaves=2)
        cost = 1 + 14 * u ** 2 + 2.5 * (wob + 1)
        h, w = cost.shape
        ca = (min(max(int(round(a[1] / CELL / STRIDE)) + self.border // STRIDE, 0), h - 1),
              min(max(int(round(a[0] / CELL / STRIDE)) + self.border // STRIDE, 0), w - 1))
        cb = (min(max(int(round(b[1] / CELL / STRIDE)) + self.border // STRIDE, 0), h - 1),
              min(max(int(round(b[0] / CELL / STRIDE)) + self.border // STRIDE, 0), w - 1))
        path = astar(cost, ca, {cb})
        pts = [((c * STRIDE - self.border) * CELL, (r * STRIDE - self.border) * CELL) for r, c in path[::3]]
        return chaikin(pts, 3) if len(pts) >= 3 else pts

    def ends(self, prefer):
        """Two points near opposite sides of the map, each where the ground is lowest (prefer -1) or highest."""
        a = self.rng.uniform(0, 2 * math.pi)
        b = a + math.pi + self.rng.uniform(-.7, .7)
        out = []
        for ang in (a, b):
            px = self.center[0] + .95 * self.R * math.cos(ang)
            py = self.center[1] + .95 * self.R * math.sin(ang)
            best, score = (px, py), None
            for _ in range(40):
                qx, qy = px + self.rng.uniform(-700, 700), py + self.rng.uniform(-700, 700)
                if not (0 < qx < self.ex and 0 < qy < self.ey):
                    continue
                r, c = self.cell(qx, qy)
                s = prefer * self.zb[r, c]
                if score is None or s > score:
                    best, score = (qx, qy), s
            out.append(best)
        return out


def seg_dist(land, pts):
    d = np.full(land.x.shape, np.inf)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy or 1.0
        t = np.clip(((land.x - ax) * vx + (land.y - ay) * vy) / L2, 0, 1)
        d = np.minimum(d, np.hypot(land.x - (ax + t * vx), land.y - (ay + t * vy)))
    return d


def wander(land, d, amount, salt):
    """A distance from a trench's path (seg_dist) bent by broad noise, so its banks wander in and out. The path runs
    over the coarse grid, straight for long stretches on open ground, and banks at a fixed distance from it were two
    ruler-straight cliffs, 40-50 high, dark with rock, through the open land (the owner's black streaks, Dol Hirnor
    Highlands, 2026-12-14; combination sweep S10). `amount` ~ the floor's width: it never pinches shut. No dice drawn:
    the features after it come out as before. (Tried on ridges too: a ridge along the frame then drew a longer crease
    parallel to the map's edge - knobs nat-5 - so ridges keep their own flanks.)"""
    return d + amount * fbm(land.x, land.y, scale=800.0, seed=land.seed + salt, octaves=2)


def ramps_at(land, spots, count, radius=None):
    inside = [p for p in spots if 0 < p[0] < land.ex and 0 < p[1] < land.ey] or list(spots)
    picks = land.rng.sample(inside, min(count, len(inside))) if inside else []
    r = radius if radius is not None else land.rng.uniform(170, 260)
    f = np.zeros(land.x.shape)
    for px, py in picks:
        f = np.maximum(f, 1 - smoothstep(r * .6, r, np.hypot(land.x - px, land.y - py)))
    return f


def ramps_across(land, pts, every, count, reach, radius=None):
    """Ramps (0..1) for a long feature along `pts` (a trench, a ridge): like ramps_at at every `every`-th point, but
    each a band straight across the feature - `radius` along it, out to `reach` either side of its line - not a disc.
    A disc on a trench wider than itself was a round mound in the floor ringed by its banks, and on a thick ridge a
    round bowl, not a way through (2026-12-11, a 3v3's two perfect rings). The same dice as ramps_at."""
    spots = list(pts[::every])
    inside = [k for k, p in enumerate(spots) if 0 < p[0] < land.ex and 0 < p[1] < land.ey] or list(range(len(spots)))
    picks = [inside[i] for i in land.rng.sample(range(len(inside)), min(count, len(inside)))] if inside else []
    r = radius if radius is not None else land.rng.uniform(170, 260)
    f = np.zeros(land.x.shape)
    # its sides wander and fade over a wide band: a band with straight sides read as a cut made with a ruler
    wob = fbm(land.x, land.y, scale=230.0, seed=land.seed + 9331, octaves=2)
    wob2 = fbm(land.x + 900, land.y - 400, scale=300.0, seed=land.seed + 9332, octaves=2)
    for k in picks:
        j = k * every
        a, c = pts[max(0, j - 1)], pts[min(len(pts) - 1, j + 1)]
        tx, ty = c[0] - a[0], c[1] - a[1]
        L = math.hypot(tx, ty) or 1.0
        tx, ty = tx / L, ty / L
        px, py = pts[j]
        along = np.abs((land.x - px) * tx + (land.y - py) * ty)
        across = np.abs(-(land.x - px) * ty + (land.y - py) * tx)
        along = along + .45 * r * wob
        across = across + 160 * wob2
        f = np.maximum(f, (1 - smoothstep(r * .35, r * 1.3, along)) * (1 - smoothstep(reach, reach + 300, across)))
    return f


def lobed(land, cx, cy, r, salt=0):
    rng = land.rng
    d = np.hypot(land.x - cx, land.y - cy) / r
    for _ in range(rng.randint(1, 3)):
        a, dd, rr = rng.uniform(0, 2 * math.pi), rng.uniform(.4, .9) * r, rng.uniform(.4, .75) * r
        d = np.minimum(d, np.hypot(land.x - cx - dd * math.cos(a), land.y - cy - dd * math.sin(a)) / rr)
    d = d * (1 + .12 * fbm(land.x, land.y, scale=rng.uniform(250, 450), seed=land.seed + 9320 + salt, octaves=2))
    # Bays and spurs to its own size: noise broader than a small pit left it a near-perfect circle (2026-12-24)
    d = d * (1 + .45 * fbm(land.x, land.y, scale=max(80.0, .7 * r), seed=land.seed + 9360 + salt, octaves=2)
             + .16 * fbm(land.x, land.y, scale=max(40.0, .22 * r), seed=land.seed + 9380 + salt, octaves=2))
    return (1 - d) * r


# ---------------------------------------------------------------------------------------------- features
def step(land):
    """An existing rise made bold: the contour where the land climbs most steeply, cut into a bank or cliff."""
    rng = land.rng
    zi = land.zb[land.inside]
    levels = np.quantile(zi, np.linspace(.25, .8, 12))
    # The land rises toward its frame, so many contours run along the map's edges: a step there would be a square
    # line round the map. A contour counts by its run through the interior only.
    edge = np.minimum(np.minimum(land.x, land.ex - land.x), np.minimum(land.y, land.ey - land.y))
    deep = edge > 1100
    scores = []
    for lv in levels:
        band = land.inside & (np.abs(land.zb - lv) < 3)
        inner = band & deep
        if not inner.any():
            scores.append(0.0)
            continue
        scores.append(float(land.grad[inner].mean()) ** 2 * (inner.sum() / band.sum()) ** 3)
    if sum(scores) <= 0:
        return None
    level = rng.choices(list(levels), weights=[s + 1e-9 for s in scores])[0]
    mask = land.gaussian((land.zb > level).astype(float), 14) > .5
    mask &= ~scraps(mask, SCRAP)
    mask |= scraps(~mask, SCRAP)
    if mask.all() or not mask.any() or max(scores) <= 0:
        return None
    sd = np.where(mask, distance_to(~mask), -distance_to(mask)) * CELL
    line = np.abs(sd) < 25                                 # (named `edge` it hid the frame distance below: no step ever showed, 2026-12-24)
    rr, cc = np.nonzero(line[::8, ::8])
    spots = [land.world(r * 8, c * 8) for r, c in zip(rr, cc)]
    kind = land.edge_kind()
    h = rng.triangular(25, 95, 40)        # mostly low, now and then a tall bluff (designed maps: steps ~37-55)
    fade = smoothstep(500, 1100, edge)                     # the bluff dies away toward the frame
    return wall(sd, h, kind, ramps_at(land, spots, rng.randint(3, 6))) * fade,         dict(kind='step', edge=kind, height=round(h))


def trench(land):
    """A rift or gorge along the low ground, from one side of the map to the other."""
    rng = land.rng
    pts = land.route(-1, *land.ends(-1))
    if len(pts) < 3:
        return None
    kind = rng.choices(['soft', 'steep', 'cliff'], weights=[.45, .05, .5])[0]   # steep banks are walkable but unbuildable: rare (designed maps: flat ground, sharp edges)
    depth = rng.triangular(25, 80, 35)
    floor = rng.uniform(350, 950)
    d = wander(land, seg_dist(land, pts), .55 * floor, 9341)
    reach = floor / 2 + .75 * depth / RAMP_SLOPE + 60           # past the banks either side, eased as a ramp
    # Its ends rise and close like a valley's head: cut off square, a wet one ended in a straight-sided wedge of water
    # (FAULTS T-11). Past the map's edge they don't show.
    end = np.minimum(np.hypot(land.x - pts[0][0], land.y - pts[0][1]), np.hypot(land.x - pts[-1][0], land.y - pts[-1][1]))
    d = d + .5 * floor * (1 - smoothstep(0, 520, end))
    return wall(floor / 2 - d, -depth, kind, ramps_across(land, pts, 4, rng.randint(2, 4), reach)) \
        * (.3 + .7 * smoothstep(0, 520, end)), \
        dict(kind='trench', edge=kind, depth=round(depth), floor=round(floor))


def ridge(land):
    """A mountain ridge along the high ground, steep-sided, crossed at passes."""
    rng = land.rng
    a, b = land.ends(+1)
    if rng.random() < .5:                                  # sometimes a shorter ridge, not edge to edge
        t = rng.uniform(.25, .45)
        a = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    pts = land.route(+1, a, b)
    if len(pts) < 3:
        return None
    h = rng.uniform(70, 150)
    width = rng.uniform(320, 650)
    d = seg_dist(land, pts)
    body = 1 - smoothstep(width * .5, width * .5 + 1.5 * h / SLOPES_NOW['cliff'] + 40, d)
    crest = h * body * (.75 + .25 * (1 - smoothstep(0, width * .5, d)))
    passes = ramps_across(land, pts, 3, rng.randint(2, 4), width * .5 + 1.5 * h / SLOPES_NOW['cliff'] + 100,
                          radius=rng.uniform(260, 420))
    return crest * (1 - passes), dict(kind='ridge', height=round(h))


def raise_(land):
    """Flat-topped heights grown from the land's local highs: one broad plateau, or a few mesas."""
    rng = land.rng
    n = rng.choice([1, 1, 1, 2, 3, 4])
    spots = land.extremes(+1, n, spacing=1300)
    if not spots:
        return None
    kind = rng.choices(['soft', 'steep', 'cliff'], weights=[.45, .05, .5])[0]   # steep banks are walkable but unbuildable: rare (designed maps: flat ground, sharp edges)
    out = np.zeros(land.x.shape)
    for k, (cx, cy) in enumerate(spots):
        r = rng.uniform(900, 1500) if n == 1 else rng.uniform(400, 900)
        sd = lobed(land, cx, cy, r, salt=k)
        rim = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 14, endpoint=False)]
        out = np.maximum(out, wall(sd, rng.uniform(35, 110), kind, ramps_at(land, rim, rng.randint(1, 3))))
    return out, dict(kind='raise', count=len(spots), edge=kind)


def sink(land):
    """Hollows and pits sunk into the land's local lows."""
    rng = land.rng
    n = rng.choice([1, 2, 3, 4, 6])
    spots = land.extremes(-1, n, spacing=1100)
    if not spots:
        return None
    out = np.zeros(land.x.shape)
    walled = rng.random() < .4
    for k, (cx, cy) in enumerate(spots):
        r = rng.uniform(250, 900) if n <= 2 else rng.uniform(160, 450)
        sd = lobed(land, cx, cy, r, salt=30 + k)
        rim = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
        kind = 'cliff' if walled else rng.choices(['soft', 'steep'], weights=[.9, .1])[0]
        # Only as deep as the ground stands above the water; a pit with no depth for a wall is a grassy bowl. (Cut off
        # at the water's height it was a dead-flat stage with a thin cliff drawn round it like a line: 2026-12-24.)
        room = land.above(cx, cy)
        depth = min(rng.uniform(25, 75), max(12.0, room))
        if depth < 34:
            kind = 'soft'
        out = np.minimum(out, wall(sd, -depth, kind, ramps_at(land, rim, rng.randint(1, 2))))
    return out, dict(kind='sink', count=len(spots), walled=walled)


def ring(land):
    """A broken crater wall round the land's strongest high or low."""
    rng = land.rng
    sign = rng.choice([1, -1])
    spots = land.extremes(sign, 1, spacing=1, away=1200)
    if not spots:
        return None
    cx, cy = spots[0]
    r = rng.uniform(.22, .42) * land.R
    wob = 1 + .1 * fbm(land.x, land.y, scale=rng.uniform(500, 900), seed=land.seed + 9340, octaves=2)
    rho = np.hypot(land.x - cx, land.y - cy) * wob
    width = rng.uniform(150, 330)
    h = rng.triangular(40, 110, 55)
    gaps_at = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in [rng.uniform(0, 2 * math.pi) for _ in range(rng.randint(2, 5))]]
    gaps = ramps_at(land, gaps_at, len(gaps_at), radius=rng.uniform(280, 420))
    out = wall(width / 2 - np.abs(rho - r), h, 'cliff') * (1 - gaps)
    out += -sign * rng.uniform(15, 45) * (1 - smoothstep(r - width, r, rho))
    return out, dict(kind='ring', radius=round(r))


def cells(land):
    """The land broken into tables at different heights, their edges steep with ramps here and there."""
    rng = land.rng
    roots = np.argwhere(land.root[::10, ::10])
    if len(roots) < 10:
        return None
    n = rng.randint(6, 14)
    seeds = [land.world(*(roots[rng.randrange(len(roots))] * 10)) for _ in range(n)]
    st = rng.uniform(22, 45)
    lv = np.asarray([rng.randint(0, 3) * st for _ in range(n)])
    wob = rng.uniform(150, 300)
    wx = land.x + wob * fbm(land.x, land.y, scale=rng.uniform(500, 900), seed=land.seed + 9350, octaves=2)
    wy = land.y + wob * fbm(land.x + 3100, land.y - 1700, scale=rng.uniform(500, 900), seed=land.seed + 9351, octaves=2)
    d = np.stack([np.hypot(wx - px, wy - py) for px, py in seeds])
    order = np.argsort(d, axis=0)
    d1 = np.take_along_axis(d, order[:1], 0)[0]
    d2 = np.take_along_axis(d, order[1:2], 0)[0]
    h1, h2 = lv[order[0]], lv[order[1]]
    kind = rng.choices(['soft', 'steep', 'cliff'], weights=[.45, .05, .5])[0]   # steep banks are walkable but unbuildable: rare (designed maps: flat ground, sharp edges)
    rise = np.maximum(np.abs(h2 - h1), 1)
    soft = SLOPES_NOW[kind] <= SLOPES['soft']
    wall_ = SLOPES['cliff'] if soft else np.where((rise >= 55) & (kind == 'steep'), SLOPES_NOW['cliff'], SLOPES_NOW[kind])
    blend = smoothstep(0, 1, .5 + (d2 - d1) / 2 / np.maximum(1.5 * rise / wall_, 1))
    sharp = h2 + (h1 - h2) * blend
    # A soft edge, and the ramps up a wall, are the finished ground smoothed out, further for a taller step: away from a
    # wall that changes nothing. (Ramps drawn by widening the wall's own band acted deep inside the tables too, and jumped
    # where a third table came near: half-height stumps and stone-rimmed bowls about the open ground - g258, 2026-12-24.)
    g = fbm(land.x, land.y, scale=rng.uniform(380, 600), seed=land.seed + 9352, octaves=2)
    ramp = np.ones(g.shape) if soft else smoothstep(.2, .4, g)
    tall = np.clip(land.gaussian(rise, 10) / st, 1, 3)
    eased = [land.gaussian(sharp, .4 * k * st / RAMP_SLOPE / CELL) for k in (1, 2, 3)]
    gentle = np.where(tall < 2, eased[0] + (eased[1] - eased[0]) * (tall - 1), eased[1] + (eased[2] - eased[1]) * (tall - 2))
    return sharp + (gentle - sharp) * ramp, dict(kind='cells', count=n, edge=kind)


def swells(land):
    """Long low waves running across the land's own slope."""
    rng = land.rng
    gx, gy = float(land.gx[land.inside].mean()), float(land.gy[land.inside].mean())
    a = math.atan2(gy, gx) if abs(gx) + abs(gy) > 1e-4 else rng.uniform(0, math.pi)
    a += rng.uniform(-.4, .4)
    wl = rng.uniform(600, 1100)
    warp = rng.uniform(200, 500)
    wx = land.x + warp * fbm(land.x, land.y, scale=rng.uniform(800, 1400), seed=land.seed + 9360, octaves=2)
    wy = land.y + warp * fbm(land.x - 2300, land.y + 900, scale=rng.uniform(800, 1400), seed=land.seed + 9361, octaves=2)
    u = (wx * math.cos(a) + wy * math.sin(a)) / wl * 2 * math.pi
    amp = rng.uniform(8, 20)
    # Swells in patches at their own wavelength (owner 2026-12-11, of a 1v1 striped edge to edge: "Those maps with
    # the 'waves' look weird"): sin^2 ran at half the wavelength drawn (~300-550) over the whole map - rows of
    # stripes. Now a full wave per wavelength, fading in and out over the land. Own dice (seed + 9362).
    srng = random.Random(land.seed + 9362)
    patch = smoothstep(-.1, .35, fbm(land.x, land.y, scale=srng.uniform(1300, 1900), seed=land.seed + 9363, octaves=2))
    return amp * np.sin(u) * patch, dict(kind='swells', wavelength=round(wl))


GROWERS = dict(step=step, trench=trench, ridge=ridge, raise_=raise_, sink=sink, ring=ring, cells=cells, swells=swells)


# ---------------------------------------------------------------------------------------------- grow
def _walkable(z, limit):
    dy, dx = np.gradient(z, CELL)
    return np.hypot(dx, dy) < limit


YARD_EASE = 150.0        # the land's shapes come back past a base's yard over this much more


def _shores(z, out, sx, sy, level, seed):
    """A shore for the water in a rift or hollow. Its wall went straight down to the bed, 50 deep one step from dry land, so
    the water's edge was the wall's own clean arc with no shallows (g520, visual survey 2026-12-26). The bed now shelves
    up to the land, steeper here and gentler there, and the edge wanders in and out of the old one. Only ever raises."""
    under = out < level
    new = under & (z >= level)
    if not new.any():
        return out
    off = distance_to(~under) * CELL
    reach = 85 * np.clip(.42 + 1.3 * fbm(sx, sy, scale=250, seed=seed + 7795, octaves=3), 0, 1)
    fall = np.clip(.3 + .5 * fbm(sx, sy, scale=330, seed=seed + 7796, octaves=2), .13, .6)
    return np.where(new, np.maximum(out, np.minimum(level + 1.5 - (off - reach) * fall, level + 2.0)), out)


def grow(z, x, y, sx, sy, starts, center, extent, seed, fair, start_flat, weights=None, force=None, avoid=None,
         road=None, water_level=None, no_cliffs=False, yard=None):
    """Grow the map's features over `z` (see the module docstring). Returns (z, info)."""
    from companion.generation import odds, texturing
    from companion.generation.fastflood import flood
    rng = random.Random(seed + 9300)
    SLOPES_NOW.clear()
    SLOPES_NOW.update(SLOPES)
    n = rng.choices([c for c, _ in COUNTS], weights=[w for _, w in COUNTS])[0] if force is None else len(force)
    if n == 0:
        return z, dict(features=[])
    lean = dict(KINDS)
    total = sum((weights or {}).values()) or 1.0
    for region, share in (weights or {}).items():
        for k, f in LEAN.get(region, {}).items():
            lean[k] *= 1 + (f - 1) * share / total
    names = list(lean)
    kinds = list(force) if force is not None else [odds.draw('grow_kind', names, [lean[k] for k in names], rng) for _ in range(n)]
    border = int(round(-x[0, 0] / CELL))
    H, W = z.shape
    if fair:
        rows = np.clip(np.round(sy / CELL).astype(int) + border, 0, H - 1)
        cols = np.clip(np.round(sx / CELL).astype(int) + border, 0, W - 1)
    cells_ = [(int(round(py / CELL)) + border, int(round(px / CELL)) + border) for px, py in starts]
    limit = texturing.IMPASSABLE_SLOPE
    play = (x > 150) & (x < extent[0] - 150) & (y > 150) & (y < extent[1] - 150)
    before = flood(_walkable(z, limit), cells_[:1]) & play
    from companion.generation.terrain import gaussian
    dy, dx = np.gradient(z, CELL)
    steep0 = np.hypot(dx, dy)
    base_dist = np.min([np.hypot(x - px, y - py) for px, py in starts], axis=0)
    keep_steep = 1 - smoothstep(.45, .75, gaussian(steep0, 4))
    lost_ok = max(300, int(.015 * before.sum()))

    wet = rng.random() < .25                                # now and then a rift or hollow holds water
    grown = []
    for k, kind in enumerate(kinds):
        land = Land(z, x, y, sx, sy, starts, center, extent, fair, random.Random(seed + 9310 + 41 * k), seed + 17 * k)
        if no_cliffs:
            SLOPES_NOW['cliff'] = SLOPES['soft']              # Rock: None - a cliff is drawn as a soft rise
        land.dry = water_level + 4.0 if water_level is not None and not wet else None
        got = GROWERS['raise_' if kind == 'raise' else kind](land)
        if got is not None:
            grown.append(got)

    def assemble(parts, soften):
        dz = np.zeros(z.shape)
        for d, _ in parts:
            dz = dz + (np.clip(d, -60, 60) if soften else d)
        dz = dz * keep_steep
        if avoid is not None:
            dz = dz * avoid                                 # water and the frame left as they are
        if road is not None:
            dz = dz * (1 - road) + gaussian(dz, 14) * road  # where a road crosses a wall, it climbs a ramp
        if fair:
            dz = dz[rows, cols]                             # every share the first share's own, exactly
        if water_level is not None:
            # A rift or hollow stays a dry floor above the water (dug below it, the water level made it a lake);
            # now and then one is let fill (wet) - never near a base (a base's yard drowned: inspect1.png).
            dry = water_level + 4.0
            hold = ~wet | (base_dist < 1700)
            over = z + dz - dry
            # (Ground lower than the dry height but above the water stays as it is: it was left out, and a trench across it
            # was dug 57 below the water with a sheer edge - g520, 2026-12-26.)
            # It comes down to the dry height softly, and its floor rolls (held dead level, it was a sunk stage: 2026-12-24).
            floor = 8 * np.logaddexp(0, np.clip(over / 8, -60, 60)) \
                + 12 * np.clip(-over / 20, 0, 1) * np.clip(.4 + fbm(sx, sy, scale=260, seed=seed + 7791, octaves=3), 0, 1)
            dz = np.where(hold & (z >= water_level) & (dz < 0) & (over < 24), np.minimum(dry + floor - z, 0), dz)
        # The levelled ground's edge wanders outward (a plain distance cut every feature off in a circle round each
        # base - crowded maps read as fields of rings: local/scratch/crowd2.png); the yard itself stays level.
        # Folded noise: a fair map's shares keep the same outline.
        # (owner 2026-12-15: a fortress's ground "just needs to be buildable for the AI to build the core buildings
        # right around it" - level to ~510-690 and back to the land by ~780, as EA's maps; was 660-980, eased to 1,150)
        # (the noise swings about .2 either way: at 60 + 120 of it the edge hardly wandered, and every shape near a base
        # was cut off by a round bank 90 wide - g778, visual survey 2026-12-25)
        wob = np.clip(110 + 520 * fbm(sx, sy, scale=420, seed=seed + 7781, octaves=2), 0, 280)
        for (r, c), (px, py) in zip(cells_, starts):
            far = yard or start_flat + 380
            w = 1 - smoothstep(max(start_flat + 60, far - 320), far + YARD_EASE, np.hypot(x - px, y - py) - wob)   # level to the yard, then a short blend
            # the height most of the base's ground takes - not the lift under its own spot, which left the base in a
            # pit or on a plateau with a bank all round it (local/scratch/slopeview.png)
            disc = w > .5
            at = float(np.median(dz[disc])) if disc.any() else dz[r, c]
            if water_level is not None:
                at = max(at, water_level + 12.0 - z[r, c])      # a base's yard never sinks to the water
            dz = dz * (1 - w) + at * w
        if avoid is not None:
            dz = dz * avoid           # the water stays as it is, even inside a base's levelled ground (a pool dried)
        if no_cliffs:
            # Rock: None - no new impassable ground at all: where a bank on ground already sloping would pass the
            # game's limit, its rise is spread more gently (knobs: Rock None still had 3.4% cliff).
            cap = .72
            for sigma in (6, 10, 16, 24, 36, 50):
                gy, gx = np.gradient(z + dz, CELL)
                bad = (np.hypot(gx, gy) > cap) & (steep0 <= cap)
                if not bad.any():
                    break
                near = gaussian(bad.astype(float), sigma * .7) > .02
                dz = np.where(near, gaussian(dz, sigma), dz)
            if avoid is not None:
                dz = dz * avoid       # softening blurs the rise outward: the water and frame stay as they were
        return dz

    while grown:
        for soften in (False, True):
            dz = assemble(grown, soften)
            out = z + dz
            w = _walkable(out, limit)
            after = flood(w, cells_[:1])
            lost = int((before & w & ~after & play & (np.abs(dz) < 4)).sum())
            if all(after[c] for c in cells_) and lost < lost_ok:
                if water_level is not None and wet:
                    out = _shores(z, out, sx, sy, water_level, seed)
                return out, dict(features=[i for _, i in grown], softened=soften, lost=lost, wet=wet)
        grown = grown[:-1]                                  # drop the last feature and try again
    return z, dict(features=[], why='every feature would cut ground off')
