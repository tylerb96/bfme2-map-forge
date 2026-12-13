"""Free-for-all layouts beyond the ring (owner 2026-12-01: "I don't love the idea of using a ring for ffa every single
time ... if the map is a rectangle why can't the teams be placed in a pattern like on a dice and using natural barriers
like mountains or rivers or lakes or canyons to create barriers to ensure each team has roughly the same amount of
neighbors able to attack them directly").

layout(kind, n, extent, rng): base positions - 'ring', 'grid' (each base in the middle of its own equal cell: 2x2, 2x3,
2x4, 3x3), 'dice' (corners, side middles, one in the middle when odd), 'stagger' (two rows set like bricks), 'free'
(drawn anywhere on the map, kept apart, then nudged till each base has about the same ground - no ring, no grid).
links(starts): who faces whom directly (a Gabriel graph: no other base in the circle on their line).
even(starts, links, rng): which links to block - by a barrier the terrain lays on their shared border (terrain
barriers) - so every base has about as many fronts, never fewer than two, the graph kept whole.
choose(n, extent, rng): the layout drawn by chance for a free-for-all (pipeline)."""
import math
import random

KINDS = ('ring', 'grid', 'dice', 'stagger', 'free')
WEIGHTS = {'ring': .35, 'grid': .25, 'dice': .2, 'stagger': .2, 'free': .35}
# The ring's weight by the Bases dial: a third of it at 50 and below, all of it from 90 (owner 2026-12-12: "balanced is
# still far too symmetrical and ring like ... The constant rings and symmetry is not the point of the procedural
# generation").
RING_LOW = .3
FORCE = None           # tests and studies: always this kind where it fits


def _grid(n, ex, ey):
    """rows x cols for n bases on an ex x ey map: the shape closest to the map's own."""
    best = None
    for rows in range(1, n + 1):
        if n % rows:
            continue
        cols = n // rows
        if rows > cols:
            continue
        aspect = cols / rows
        err = abs(math.log(aspect / (max(ex, ey) / min(ex, ey))))
        if best is None or err < best[0]:
            best = (err, rows, cols)
    return best[1], best[2]


def layout(kind, n, extent, rng, margin=.2):
    """Base positions for a layout kind: 'ring', 'grid', 'dice', 'stagger'."""
    ex, ey = extent
    cx, cy = ex / 2, ey / 2
    wide = ex >= ey
    if kind == 'ring':
        r = min(ex, ey) * rng.uniform(.3, .37)
        a0 = rng.uniform(-math.pi, math.pi)
        return [(cx + r * math.cos(a0 + 2 * math.pi * i / n), cy + r * math.sin(a0 + 2 * math.pi * i / n)) for i in range(n)]
    lo_x, hi_x = ex * margin, ex * (1 - margin)
    lo_y, hi_y = ey * margin, ey * (1 - margin)
    if kind == 'grid':
        if n not in (4, 6, 8, 9):
            raise ValueError('a grid needs 4, 6, 8 or 9 bases')
        rows, cols = _grid(n, ex, ey)
        if not wide:
            rows, cols = cols, rows
        # each base in the middle of its own equal cell: equal ground for every base
        xs = [ex * (c + .5) / cols for c in range(cols)]
        ys = [ey * (r + .5) / rows for r in range(rows)]
        return [(x, y) for y in ys for x in xs]
    if kind == 'dice':
        # corners (and side middles when there are enough), one in the middle when the count is odd
        corners = [(lo_x, lo_y), (hi_x, lo_y), (hi_x, hi_y), (lo_x, hi_y)]
        sides = [(cx, lo_y), (hi_x, cy), (cx, hi_y), (lo_x, cy)]
        pts = []
        odd = n % 2 == 1
        k = n - (1 if odd else 0)
        if k == 2:
            pts = [corners[0], corners[2]]
        elif k == 4:
            pts = corners
        elif k == 6:
            pts = corners + ([sides[0], sides[2]] if wide else [sides[1], sides[3]])
        elif k == 8:
            pts = corners + sides
        if odd:
            pts.append((cx, cy))
        return pts
    if kind == 'stagger':
        # two rows, the second shifted half a step (bricks)
        top = (n + 1) // 2
        bottom = n - top
        pts = []
        for i in range(top):
            pts.append((lo_x + (hi_x - lo_x) * (i + .25) / max(top - .5, 1), hi_y))
        for i in range(bottom):
            pts.append((lo_x + (hi_x - lo_x) * (i + .75) / max(top - .5, 1), lo_y))
        if not wide:
            pts = [(cx + (y - cy) * ex / ey, cy + (x - cx) * ey / ex) for x, y in pts]
        return pts
    if kind == 'free':
        return _free(n, extent, rng, margin * .85)
    raise ValueError(kind)


def _free(n, extent, rng, margin):
    """n bases anywhere on the map: random spots kept apart (at least min(2,300, .65 of the even spacing)), drawn again
    until every base's own ground - the part of the map nearer to it than to any other - is within a quarter of the
    others' (the closest of 300 draws otherwise). No step towards the middle of each one's ground: that settles 3-6
    bases into an even triangle, square or ring round the middle every time (local/scratch/freelay/ringness2.py: the
    spread of their distances from the middle .05 -> ~.2); past six, a gentle one evens the shares."""
    from companion.generation import symmetry
    import numpy as np
    ex, ey = extent
    lo_x, hi_x, lo_y, hi_y = ex * margin, ex * (1 - margin), ey * margin, ey * (1 - margin)
    # (7-8 bases stand on a map 15% wider - pipeline.BIG_ROOM - and keep the spacing they'd have had on the plain one)
    gap = min(2300.0, (.65 if n <= 6 else .65 / 1.15) * math.sqrt(ex * ey / n))
    g = 48
    ys, xs = np.mgrid[0:g, 0:g]
    px, py = (xs + .5) / g * ex, (ys + .5) / g * ey

    def ratio(pts):
        p = np.array(pts)
        own = ((px[None] - p[:, 0, None, None]) ** 2 + (py[None] - p[:, 1, None, None]) ** 2).argmin(0)
        a = np.bincount(own.ravel(), minlength=n)
        return a.max() / max(a.min(), 1)
    best = None
    for _ in range(300):
        pts = []
        for _ in range(n):
            for _ in range(30):
                p = (rng.uniform(lo_x, hi_x), rng.uniform(lo_y, hi_y))
                if all(math.dist(p, q) >= gap for q in pts):
                    pts.append(p)
                    break
        if len(pts) < n:
            continue
        r = ratio(pts)
        if best is None or r < best[0]:
            best = (r, pts)
        if r <= 1.25:
            break
    if best is None:                         # no room to keep them apart at random: the ring's places
        return layout('ring', n, extent, rng)
    pts = best[1]
    return symmetry.even_out(pts, extent, .3, min_gap=gap) if n > 6 else pts


def links(starts):
    """The neighbour graph: i and j face each other directly when no other base stands in the circle on their line
    (a Gabriel graph) - the bases an army meets first."""
    n = len(starts)
    out = set()
    for i in range(n):
        for j in range(i + 1, n):
            mx, my = (starts[i][0] + starts[j][0]) / 2, (starts[i][1] + starts[j][1]) / 2
            r = math.dist(starts[i], starts[j]) / 2
            if all(math.dist((mx, my), starts[k]) > r * .98 for k in range(n) if k not in (i, j)):
                out.add((i, j))
    return sorted(out)


def even(starts, ls, rng):
    """Links to block so every base faces about as many bases directly: from the base with the most fronts, block its
    longest link to another base with more than the fewest, keeping the graph whole. Returns (open, blocked)."""
    open_ = set(ls)
    blocked = []

    def degree(i):
        return sum(1 for a, b in open_ if i in (a, b))

    def whole(edges):
        n = len(starts)
        seen, todo = {0}, [0]
        while todo:
            i = todo.pop()
            for a, b in edges:
                for p, q in ((a, b), (b, a)):
                    if p == i and q not in seen:
                        seen.add(q)
                        todo.append(q)
        return len(seen) == n

    for _ in range(len(ls)):
        degs = [degree(i) for i in range(len(starts))]
        lo, hi = min(degs), max(degs)
        if hi - lo <= 1:
            break
        top = max(range(len(starts)), key=lambda i: (degs[i], rng.random()))
        # block one of the busiest base's links - to the busiest neighbour first, the longest among them - never leaving
        # a base with fewer than two fronts
        cands = [(a, b) for a, b in open_ if top in (a, b) and degs[a if b == top else b] > 2]
        cands.sort(key=lambda e: (-degs[e[0] if e[1] == top else e[1]], -math.dist(starts[e[0]], starts[e[1]])))
        done = False
        for e in cands:
            trial = open_ - {e}
            if whole(trial):
                open_ = trial
                blocked.append(e)
                done = True
                break
        if not done:
            break
    return sorted(open_), blocked


def choose(n, extent, rng, dial=60.0, middle_free=False, want=None, rows=True):
    """A free-for-all's layout, by chance among those that suit n bases on this map's shape: (kind, starts, open
    links, blocked links). A rectangle leans to grids and staggered rows, a square to rings and dice. want: the
    player's pick, taken where it fits (else drawn as Auto; the pipeline says so)."""
    from companion.generation import odds
    ex, ey = extent
    oblong = max(ex, ey) / min(ex, ey) > 1.15
    kinds = ['ring', 'free'] if not (n >= 6 and max(ex, ey) / min(ex, ey) > 1.05) else ['free']   # (a ring of 6+ squashed: one narrow way)
    if n in (4, 6, 8) or (n == 9 and not middle_free):
        kinds.append('grid')
    if 4 <= n <= 8 and not (middle_free and n % 2):
        kinds.append('dice')
    if n >= 4 and rows:
        kinds.append('stagger')
    ring = RING_LOW + (1 - RING_LOW) * min(max((dial - 50.0) / 40.0, 0.0), 1.0)
    # ...and the free layout the likelier the lower the dial (1.7 times its weight at 50 and below, plain from 90)
    weights = [WEIGHTS[k] * (ring if k == 'ring' else 2 - ring if k == 'free' else 1.0) * (
        1.5 if oblong and k in ('grid', 'stagger') else 1.3 if not oblong and k in ('ring', 'dice') else 1.0)
        for k in kinds]
    kind = odds.draw('layout', kinds, weights, rng)
    if FORCE in kinds:
        kind = FORCE
    if want in kinds:           # the player's pick (Base layout), where it fits this many bases on this land
        kind = want
    if kind == 'ring':
        return 'ring', None, None, []
    starts = layout(kind, n, extent, rng)
    for _ in range(8 if middle_free and kind == 'free' else 0):
        if min(math.dist(p, (ex / 2, ey / 2)) for p in starts) > .26 * min(ex, ey):
            break
        starts = layout(kind, n, extent, rng)
    else:
        if middle_free and kind == 'free':
            return 'ring', None, None, []
    open_, blocked = even(starts, links(starts), rng)
    if n == 4 and kind in ('grid', 'dice') and not blocked and rng.random() < .6:
        # Four bases round an open middle face each other across it too; often the middle holds a barrier (a mass of
        # rock) so each meets just its two neighbours (owner's 2x2 idea: "a lake, mountain or chasm in the centre").
        diagonals = sorted(open_, key=lambda e: -math.dist(starts[e[0]], starts[e[1]]))[:2]
        open_ = [e for e in open_ if e not in diagonals]
        blocked = diagonals
    return kind, starts, open_, blocked
