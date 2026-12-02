"""The map's big idea: one bold shape laid across the whole map before anything else (owner 2026-12-01: twenty
maps "look the same at a glance ... make the concept library extremely thorough and diverse so that 1000 maps
are really unique").

Every map draws a concept - an escarpment, a rift, mesas, a spine with passes, a highland, terraces, a crater
ring, a broken tableland, ... - and every concept draws its own angles, places, sizes, heights, edge kind (a
soft rise, a steep bank or a cliff) and ramps, so each is a family of maps, not one shape. A third of the maps
add a smaller second concept. The shapes are built from a few blocks (lines across the map, lobed blobs, rings,
broken cells, swells) with a common edge profile; a cliff always has ramps cut into it.

On a fair map the concept is drawn in one share (its features placed inside that share) and copied to every
share through the folded coordinates, so it is balanced without being centred. A base's yard stays level, at
the concept's own height where the base stands - so bases stand high and low. Whatever is drawn must leave
every base reaching every other and cut no ground off: if it doesn't, its cliffs are eased to steep banks,
then it is dropped (form['concept']['why'] says so).

Only heights: no rock, no water (the later steps lay those over it). Its own dice (seed + 9100...)."""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

from mapworkshop.mapkit.earth import fbm
from mapworkshop.mapkit.relief import distance_to

CELL = 10.0
SLOPES = {'soft': .2, 'steep': .5, 'cliff': 1.3}     # a cliff is over texturing.IMPASSABLE_SLOPE (.95)
RAMP_SLOPE = .16                                      # where a ramp climbs a wall
EDGE_ODDS = (('soft', .2), ('steep', .4), ('cliff', .4))

# name: (weight, minor?) - a minor concept may also come second, at a smaller scale
CONCEPTS = {
    'escarpment': (1.0, False), 'double_escarpment': (.8, False), 'rift': (1.0, False),
    'canyon_network': (.8, False), 'spine': (1.0, False), 'twin_spines': (.7, False), 'mesas': (1.0, True),
    'buttes': (.7, True), 'highland': (1.0, False), 'terraced_slope': (.8, False), 'terraced_valley': (.8, False),
    'crater_ring': (.7, False), 'broken_tableland': (.9, False), 'sinkholes': (.6, True), 'swells': (.6, True),
    'meander_gorge': (.8, False), 'plateau_heart': (.8, False), 'split_levels': (.9, False), 'plain': (.6, False),
}
SECOND_CHANCE = .33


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


class Ctx:
    """The grid and what a concept may need: world coordinates (border included), the play area, the bases, the
    middle, the dice, and where a feature may be placed (anywhere, or inside the first share on a fair map)."""

    def __init__(self, x, y, extent, center, starts, sx, sy, fair, rng, seed):
        self.x, self.y, self.extent, self.center, self.starts = x, y, extent, center, starts
        self.ex, self.ey = extent
        self.R = min(extent) / 2
        self.rng, self.seed = rng, seed
        self.fair = fair
        inside = (x > 300) & (x < self.ex - 300) & (y > 300) & (y < self.ey - 300)
        if fair:
            inside &= (np.abs(sx - x) < CELL) & (np.abs(sy - y) < CELL)       # the first share's own cells
        rr, cc = np.nonzero(inside[::4, ::4])
        self.spots = list(zip((x[::4, ::4][rr, cc]).tolist(), (y[::4, ::4][rr, cc]).tolist()))
        self.border = int(round(-x[0, 0] / CELL))

    def spot(self, away_from_bases=0.0, near_middle=None):
        """A random place for a feature (inside the first share on a fair map)."""
        for _ in range(60):
            p = self.rng.choice(self.spots)
            if away_from_bases and min(math.dist(p, s) for s in self.starts) < away_from_bases:
                continue
            if near_middle is not None and math.dist(p, self.center) > near_middle * self.R:
                continue
            return p
        return self.rng.choice(self.spots)

    def edge_kind(self):
        return self.rng.choices([k for k, _ in EDGE_ODDS], weights=[w for _, w in EDGE_ODDS])[0]

    def warp(self, scale=900, amount=None, salt=0):
        """Warped coordinates: shapes wander instead of running ruler-straight or round."""
        a = amount if amount is not None else self.rng.uniform(120, 320)
        s = self.seed + 9150 + salt
        return (self.x + a * fbm(self.x, self.y, scale=scale, seed=s, octaves=2),
                self.y + a * fbm(self.x + 3700, self.y - 2900, scale=scale, seed=s + 1, octaves=2))


# ---------------------------------------------------------------------------------------------- blocks
def line_across(ctx, through=None, angle=None, wiggle=None, length=None):
    """A winding polyline through a point at an angle, reaching past the map's edges (or `length` long)."""
    rng = ctx.rng
    px, py = through if through is not None else ctx.spot()
    a = angle if angle is not None else rng.uniform(0, math.pi)
    L = length if length is not None else 2.2 * max(ctx.ex, ctx.ey)
    wig = wiggle if wiggle is not None else rng.uniform(.05, .22) * ctx.R
    n = rng.randint(4, 8)
    pts = []
    for k in range(n + 1):
        t = -.5 + k / n
        off = rng.uniform(-wig, wig) if 0 < k < n else 0.0
        pts.append((px + t * L * math.cos(a) - off * math.sin(a), py + t * L * math.sin(a) + off * math.cos(a)))
    return chaikin(pts, 3)


def seg_dist(ctx, pts, wx=None, wy=None):
    """Distance from every cell to a polyline (optionally in warped coordinates)."""
    X = ctx.x if wx is None else wx
    Y = ctx.y if wy is None else wy
    d = np.full(X.shape, np.inf)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy or 1.0
        t = np.clip(((X - ax) * vx + (Y - ay) * vy) / L2, 0, 1)
        d = np.minimum(d, np.hypot(X - (ax + t * vx), Y - (ay + t * vy)))
    return d


def side_sd(ctx, pts):
    """Signed distance to a polyline crossing the map: + on its left, - on its right."""
    H, W = ctx.x.shape
    b = ctx.border
    (ax, ay), (bx, by) = pts[0], pts[-1]
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L
    far = 4 * max(ctx.ex, ctx.ey)
    poly = pts + [(bx + nx * far, by + ny * far), (ax + nx * far, ay + ny * far)]
    im = Image.new('1', (W, H))
    ImageDraw.Draw(im).polygon([(px / CELL + b, py / CELL + b) for px, py in poly], fill=1)
    left = np.asarray(im)
    return np.where(left, distance_to(~left), -distance_to(left)) * CELL


def ramp_field(ctx, pts_or_spots, count, radius=None):
    """1 near `count` ramp spots on a wall (picked along a line, or from given spots), else 0."""
    rng = ctx.rng
    spots = list(pts_or_spots)
    inside = [p for p in spots if 0 < p[0] < ctx.ex and 0 < p[1] < ctx.ey] or spots
    picks = rng.sample(inside, min(count, len(inside))) if inside else []
    r = radius if radius is not None else rng.uniform(170, 260)
    f = np.zeros(ctx.x.shape)
    for px, py in picks:
        f = np.maximum(f, 1 - smoothstep(r * .6, r, np.hypot(ctx.x - px, ctx.y - py)))
    return f


def wall(sd, height, kind, ramps=None):
    """A step of `height` across signed distance `sd` (0 at the wall): soft, steep or cliff, easing into ramps."""
    width = 1.5 * abs(height) / SLOPES[kind]
    if ramps is not None:
        width = width + (1.5 * abs(height) / RAMP_SLOPE - width) * ramps
    return height * smoothstep(-width / 2, width / 2, sd)


def lobed(ctx, cx, cy, r, lobes=None, salt=0, wx=None, wy=None):
    """A blob's signed distance: + inside, round a centre with a few lobes and a wandering edge."""
    rng = ctx.rng
    X = ctx.x if wx is None else wx
    Y = ctx.y if wy is None else wy
    d = np.hypot(X - cx, Y - cy) / r
    for _ in range(lobes if lobes is not None else rng.randint(1, 3)):
        a, dd, rr = rng.uniform(0, 2 * math.pi), rng.uniform(.4, .9) * r, rng.uniform(.4, .75) * r
        d = np.minimum(d, np.hypot(X - cx - dd * math.cos(a), Y - cy - dd * math.sin(a)) / rr)
    d = d * (1 + .12 * fbm(X, Y, scale=rng.uniform(250, 450), seed=ctx.seed + 9170 + salt, octaves=2))
    return (1 - d) * r


def height(rng, lo=30, hi=110):
    return rng.uniform(lo, hi)


# ---------------------------------------------------------------------------------------------- concepts
def escarpment(ctx, scale=1.0):
    rng = ctx.rng
    pts = line_across(ctx)
    kind = ctx.edge_kind()
    h = height(rng, 35, 110) * scale * rng.choice([1, -1])
    sd = side_sd(ctx, pts)
    return wall(sd, h, kind, ramp_field(ctx, pts[::3], rng.randint(2, 4))), dict(edge=kind, height=round(h))


def double_escarpment(ctx, scale=1.0):
    rng = ctx.rng
    a = rng.uniform(0, math.pi)
    p = ctx.spot()
    gap = rng.uniform(800, 1800)
    sign = rng.choice([1, -1])
    out = np.zeros(ctx.x.shape)
    kinds = []
    for k in (-.5, .5):
        q = (p[0] - k * gap * math.sin(a), p[1] + k * gap * math.cos(a))
        pts = line_across(ctx, through=q, angle=a + rng.uniform(-.25, .25))
        kind = ctx.edge_kind()
        kinds.append(kind)
        h = height(rng, 25, 70) * scale * (sign if rng.random() < .75 else -sign)
        out += wall(side_sd(ctx, pts), h, kind, ramp_field(ctx, pts[::3], rng.randint(2, 3)))
    return out, dict(edges=kinds)


def trench(ctx, pts, depth, floor, kind, ramps, wx=None, wy=None):
    d = seg_dist(ctx, pts, wx, wy)
    return wall(floor / 2 - d, -depth, kind, ramps)


def rift(ctx, scale=1.0):
    rng = ctx.rng
    pts = line_across(ctx)
    kind = rng.choice(['steep', 'cliff', 'cliff'])
    depth = height(rng, 30, 85) * scale
    floor = rng.uniform(300, 850) * scale
    return trench(ctx, pts, depth, floor, kind, ramp_field(ctx, pts[::3], rng.randint(2, 4))), \
        dict(edge=kind, depth=round(depth), floor=round(floor))


def canyon_network(ctx, scale=1.0):
    rng = ctx.rng
    trunk = line_across(ctx)
    lines = [trunk]
    for _ in range(rng.randint(2, 4)):
        root = rng.choice(trunk[len(trunk) // 5: -len(trunk) // 5] or trunk)
        lines.append(line_across(ctx, through=root, angle=rng.uniform(0, math.pi), length=rng.uniform(.5, 1.1) * ctx.R * 2))
    kind = rng.choice(['steep', 'cliff'])
    depth = height(rng, 30, 70) * scale
    out = np.zeros(ctx.x.shape)
    for k, pts in enumerate(lines):
        floor = rng.uniform(180, 420) * scale * (1.4 if k == 0 else 1.0)
        out = np.minimum(out, trench(ctx, pts, depth, floor, kind, ramp_field(ctx, pts[::3], rng.randint(1, 3))))
    return out, dict(edge=kind, branches=len(lines) - 1)


def ridge(ctx, pts, h, width, passes):
    """A ridge along a line, steep-sided (impassable crest), lowered to nothing at its passes."""
    d = seg_dist(ctx, pts)
    body = 1 - smoothstep(width * .5, width * .5 + 1.5 * h / SLOPES['cliff'] + 40, d)
    crest = h * (body * (.75 + .25 * (1 - smoothstep(0, width * .5, d))))
    return crest * (1 - passes)


def spine(ctx, scale=1.0):
    rng = ctx.rng
    pts = line_across(ctx, length=rng.uniform(1.0, 2.2) * ctx.R * 2)
    h = height(rng, 70, 150) * scale
    width = rng.uniform(220, 480) * scale
    passes = ramp_field(ctx, pts[::2], rng.randint(2, 4), radius=rng.uniform(260, 420))
    return ridge(ctx, pts, h, width, passes), dict(height=round(h), passes=int(passes.max() > 0))


def twin_spines(ctx, scale=1.0):
    rng = ctx.rng
    a = rng.uniform(0, math.pi)
    p = ctx.spot()
    gap = rng.uniform(1100, 2200)
    out = np.zeros(ctx.x.shape)
    for k in (-.5, .5):
        q = (p[0] - k * gap * math.sin(a), p[1] + k * gap * math.cos(a))
        pts = line_across(ctx, through=q, angle=a + rng.uniform(-.3, .3), length=rng.uniform(1.0, 1.8) * ctx.R * 2)
        out = np.maximum(out, ridge(ctx, pts, height(rng, 60, 130) * scale, rng.uniform(200, 400) * scale,
                                    ramp_field(ctx, pts[::2], rng.randint(2, 3), radius=rng.uniform(260, 400))))
    return out, dict(gap=round(gap))


def mesas(ctx, scale=1.0):
    rng = ctx.rng
    n = rng.randint(3, 8) if scale >= 1 else rng.randint(2, 4)
    out = np.zeros(ctx.x.shape)
    kind = rng.choice(['steep', 'cliff', 'cliff'])
    for k in range(n):
        cx, cy = ctx.spot(away_from_bases=900)
        r = rng.uniform(260, 850) * scale
        sd = lobed(ctx, cx, cy, r, salt=k)
        edge_pts = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
        h = height(rng, 35, 100) * scale
        out = np.maximum(out, wall(sd, h, kind, ramp_field(ctx, edge_pts, rng.randint(1, 2), radius=rng.uniform(160, 240))))
    return out, dict(count=n, edge=kind)


def buttes(ctx, scale=1.0):
    rng = ctx.rng
    n = rng.randint(8, 20) if scale >= 1 else rng.randint(4, 9)
    out = np.zeros(ctx.x.shape)
    for k in range(n):
        cx, cy = ctx.spot(away_from_bases=800)
        r = rng.uniform(90, 230)
        out = np.maximum(out, wall(lobed(ctx, cx, cy, r, lobes=rng.randint(0, 2), salt=20 + k), height(rng, 30, 80), 'cliff'))
    return out, dict(count=n)


def highland(ctx, scale=1.0):
    rng = ctx.rng
    wx, wy = ctx.warp(scale=rng.uniform(700, 1300), amount=rng.uniform(250, 550))
    a = rng.uniform(0, 2 * math.pi)
    reach = rng.uniform(.1, .55) * ctx.R
    px, py = ctx.center[0] + reach * math.cos(a), ctx.center[1] + reach * math.sin(a)
    if ctx.fair:
        px, py = ctx.spot()
    pts = line_across(ctx, through=(px, py), angle=a + math.pi / 2, wiggle=rng.uniform(.1, .3) * ctx.R)
    sd = side_sd(ctx, pts)
    sd = sd + (wx - ctx.x) * math.cos(a) + (wy - ctx.y) * math.sin(a)
    kind = rng.choice(['steep', 'cliff', 'cliff'])
    h = height(rng, 55, 140) * scale
    return wall(sd, h, kind, ramp_field(ctx, pts[::2], rng.randint(2, 4))), dict(edge=kind, height=round(h))


def terraced_slope(ctx, scale=1.0):
    rng = ctx.rng
    a = rng.uniform(0, 2 * math.pi)
    n = rng.randint(3, 5)
    spacing = rng.uniform(600, 1100)
    p = ctx.spot()
    kind = rng.choice(['soft', 'steep', 'steep', 'cliff'])
    out = np.zeros(ctx.x.shape)
    for k in range(n):
        off = (k - (n - 1) / 2) * spacing
        q = (p[0] + off * math.cos(a), p[1] + off * math.sin(a))
        pts = line_across(ctx, through=q, angle=a + math.pi / 2 + rng.uniform(-.15, .15), wiggle=rng.uniform(.04, .12) * ctx.R)
        out += wall(side_sd(ctx, pts), -height(rng, 18, 40) * scale, kind, ramp_field(ctx, pts[::3], rng.randint(2, 3)))
    return out, dict(steps=n, edge=kind)


def terraced_valley(ctx, scale=1.0):
    rng = ctx.rng
    pts = line_across(ctx)
    d = seg_dist(ctx, pts)
    n = rng.randint(2, 4)
    kind = rng.choice(['soft', 'steep', 'steep', 'cliff'])
    ramps = ramp_field(ctx, pts[::2], rng.randint(3, 5), radius=rng.uniform(260, 380))
    out = np.zeros(ctx.x.shape)
    w = rng.uniform(300, 600)
    for k in range(n):
        w += rng.uniform(350, 750)
        out += wall(d - w, height(rng, 18, 40) * scale, kind, ramps)
    return out - out.max(), dict(steps=n, edge=kind)


def crater_ring(ctx, scale=1.0):
    rng = ctx.rng
    cx, cy = ctx.center if ctx.fair else ctx.spot(near_middle=.45)
    r = rng.uniform(.28, .5) * ctx.R
    wx, wy = ctx.warp(scale=rng.uniform(600, 1000), amount=rng.uniform(120, 260))
    d = np.abs(np.hypot(wx - cx, wy - cy) - r)
    h = height(rng, 50, 120) * scale
    width = rng.uniform(150, 350)
    angles = [rng.uniform(0, 2 * math.pi) for _ in range(rng.randint(2, 5))]
    gaps = ramp_field(ctx, [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in angles], len(angles), radius=rng.uniform(280, 420))
    out = wall(width / 2 - d, h, 'cliff') * (1 - gaps)
    inner = rng.choice([-1, 0, 1]) * height(rng, 20, 50)
    out += inner * (1 - smoothstep(r - width, r, np.hypot(wx - cx, wy - cy)))
    return out, dict(radius=round(r), gaps=len(angles))


def broken_tableland(ctx, scale=1.0):
    rng = ctx.rng
    n = rng.randint(7, 16)
    seeds = [ctx.spot() for _ in range(n)]
    step = rng.uniform(22, 45) * scale
    levels = [rng.randint(0, 3) * step for _ in range(n)]
    wx, wy = ctx.warp(scale=rng.uniform(500, 900), amount=rng.uniform(150, 300))
    d = np.stack([np.hypot(wx - sx, wy - sy) for sx, sy in seeds])
    order = np.argsort(d, axis=0)
    d1 = np.take_along_axis(d, order[:1], 0)[0]
    d2 = np.take_along_axis(d, order[1:2], 0)[0]
    lv = np.asarray(levels)
    h1, h2 = lv[order[0]], lv[order[1]]
    kind = rng.choice(['steep', 'steep', 'cliff'])
    edge = (d2 - d1) / 2
    width = 1.5 * np.maximum(np.abs(h2 - h1), 1) / SLOPES[kind]
    g = fbm(ctx.x, ctx.y, scale=rng.uniform(380, 600), seed=ctx.seed + 9190, octaves=2)
    width = width + (1.5 * np.maximum(np.abs(h2 - h1), 1) / RAMP_SLOPE - width) * smoothstep(.2, .4, g)
    blend = smoothstep(0, 1, .5 + edge / np.maximum(width, 1))      # 1 deep inside a cell, .5 at its edge
    return h2 + (h1 - h2) * blend, dict(cells=n, edge=kind)


def sinkholes(ctx, scale=1.0):
    rng = ctx.rng
    n = rng.randint(3, 8) if scale >= 1 else rng.randint(2, 4)
    out = np.zeros(ctx.x.shape)
    for k in range(n):
        cx, cy = ctx.spot(away_from_bases=900)
        r = rng.uniform(150, 380)
        out = np.minimum(out, wall(lobed(ctx, cx, cy, r, lobes=rng.randint(0, 2), salt=40 + k), -height(rng, 35, 80),
                                   rng.choice(['steep', 'cliff'])))
    return out, dict(count=n)


def swells(ctx, scale=1.0):
    rng = ctx.rng
    a = rng.uniform(0, math.pi)
    wl = rng.uniform(600, 1100)
    wx, wy = ctx.warp(scale=rng.uniform(800, 1400), amount=rng.uniform(200, 500))
    u = (wx * math.cos(a) + wy * math.sin(a)) / wl * 2 * math.pi
    amp = rng.uniform(8, 20) * scale
    return amp * (np.sin(u) ** 2 * 2 - 1), dict(wavelength=round(wl))


def meander_gorge(ctx, scale=1.0):
    rng = ctx.rng
    a = rng.uniform(0, math.pi)
    p = ctx.spot()
    L = 2.4 * max(ctx.ex, ctx.ey)
    amp = rng.uniform(.12, .3) * ctx.R
    waves = rng.uniform(1.5, 3.5)
    pts = []
    for k in range(80):
        t = -.5 + k / 79
        off = amp * math.sin(t * waves * 2 * math.pi + rng.uniform(0, .01))
        pts.append((p[0] + t * L * math.cos(a) - off * math.sin(a), p[1] + t * L * math.sin(a) + off * math.cos(a)))
    kind = rng.choice(['steep', 'cliff'])
    depth = height(rng, 35, 80) * scale
    return trench(ctx, pts, depth, rng.uniform(250, 550), kind, ramp_field(ctx, pts[::6], rng.randint(2, 4))), \
        dict(edge=kind, depth=round(depth))


def plateau_heart(ctx, scale=1.0):
    rng = ctx.rng
    cx, cy = ctx.center if ctx.fair else ctx.spot(near_middle=.4)
    r = rng.uniform(.18, .34) * ctx.R
    sd = lobed(ctx, cx, cy, r, lobes=rng.randint(2, 4))
    kind = rng.choice(['steep', 'cliff', 'cliff'])
    h = height(rng, 50, 120) * scale
    edge_pts = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    return wall(sd, h, kind, ramp_field(ctx, edge_pts, rng.randint(2, 5))), dict(radius=round(r), edge=kind)


def split_levels(ctx, scale=1.0):
    rng = ctx.rng
    pts = line_across(ctx, wiggle=rng.uniform(.2, .4) * ctx.R)
    a = rng.uniform(0, 2 * math.pi)
    tilt = rng.uniform(.004, .012) * scale
    kind = ctx.edge_kind()
    out = wall(side_sd(ctx, pts), height(rng, 40, 100) * scale * rng.choice([1, -1]), kind,
               ramp_field(ctx, pts[::3], rng.randint(2, 4)))
    out += tilt * ((ctx.x - ctx.center[0]) * math.cos(a) + (ctx.y - ctx.center[1]) * math.sin(a))
    return out, dict(edge=kind)


def plain(ctx, scale=1.0):
    return np.zeros(ctx.x.shape), {}


BUILDERS = {name: globals()[name] for name in CONCEPTS}


# ---------------------------------------------------------------------------------------------- apply
def _walkable(z, limit):
    dy, dx = np.gradient(z, CELL)
    return np.hypot(dx, dy) < limit


def apply(z, x, y, sx, sy, starts, center, extent, seed, fair, start_flat, choice=None):
    """The concept laid over `z` (see the module docstring). Returns (z, info)."""
    from companion.generation import odds, texturing
    from companion.generation.fastflood import flood
    rng = random.Random(seed + 9100)
    names = list(CONCEPTS)
    first = choice or odds.draw('concept', names, [CONCEPTS[n][0] for n in names], rng)
    picks = [(first, 1.0)]
    minors = [n for n in names if CONCEPTS[n][1] and n != first]
    if first != 'plain' and rng.random() < SECOND_CHANCE:
        picks.append((rng.choice(minors), rng.uniform(.5, .75)))
    border = int(round(-x[0, 0] / CELL))
    H, W = z.shape
    if fair:
        rows = np.clip(np.round(sy / CELL).astype(int) + border, 0, H - 1)
        cols = np.clip(np.round(sx / CELL).astype(int) + border, 0, W - 1)
    cells = [(int(round(py / CELL)) + border, int(round(px / CELL)) + border) for px, py in starts]
    limit = texturing.IMPASSABLE_SLOPE
    play = (x > 150) & (x < extent[0] - 150) & (y > 150) & (y < extent[1] - 150)   # the border's strips don't count
    before = flood(_walkable(z, limit), cells[:1]) & play
    # Ground already steep (a hill's flank, a landform's wall, the way up a plateau) is left as it is: a concept
    # laid over it tipped the only ramp onto a hill past walking and cut the hill off, whatever the concept.
    dy, dx = np.gradient(z, CELL)
    steep0 = np.hypot(dx, dy)
    from companion.generation.terrain import gaussian
    keep_steep = 1 - smoothstep(.45, .75, gaussian(steep0, 4))

    def build(soften):
        dz = np.zeros(z.shape)
        info = []
        for k, (name, scale) in enumerate(picks):
            ctx = Ctx(x, y, extent, center, starts, sx, sy, fair, random.Random(seed + 9110 + 37 * k), seed + 13 * k)
            if soften:
                ctx.edge_kind = lambda: 'steep'
            d, i = BUILDERS[name](ctx, scale)
            if soften:
                d = np.clip(d, -60, 60)                       # gentler too: no sheer walls left
            dz = dz + d
            info.append(dict(name=name, scale=round(scale, 2), **i))
        if fair:
            dz = dz[rows, cols]                                 # every share the first share's own
        dz = dz * keep_steep
        # A base's yard stays level, at the concept's height where the base stands.
        for (r, c), (px, py) in zip(cells, starts):
            w = 1 - smoothstep(start_flat + 60, start_flat + 380, np.hypot(x - px, y - py))
            dz = dz * (1 - w) + dz[r, c] * w
        return dz, info

    lost_ok = max(300, int(.015 * before.sum()))        # specks of pocketed ground, never a share of the map
    lost = None
    for soften in (False, True):
        dz, info = build(soften)
        out = z + dz
        w = _walkable(out, limit)
        after = flood(w, cells[:1])
        # Ground the concept left where it was must stay reachable; a butte's top or a pit's floor, walled on
        # purpose, is the concept's own (cover and scenery).
        lost = int((before & w & ~after & play & (np.abs(dz) < 4)).sum())
        if all(after[c] for c in cells) and lost < lost_ok:
            return out, dict(name=first, parts=info, softened=soften, lost=lost)
    return z, dict(name='plain', why=f'{first} would cut ground off ({lost} cells)', parts=[])
