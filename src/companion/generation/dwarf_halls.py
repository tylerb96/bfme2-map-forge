"""Dwarf halls built from the game's own masonry (owner 2026-12-23: the dwarf delvings "don't look like real dwarf
underground areas"; goblin and natural ones are fine and don't come here).

EA's Erebor and Blue Mountains, and the 1.09 community's Moria, Arenas of Durin, Deepforge Cistern and Stonespindle
Core (read from the player's install, 2026-12-23), are all laid out the same way: square-cut halls on a grid of
100-unit tiles, every edge lined with a wall piece, big masoned piers left standing in the floor, chambers opening off
the walls, chasms with a stone kerb, a stepped platform, rugs along the ways. Ours were caves with straighter sides
and used none of those pieces.

plan()    fits the delving's drawn plan (rooms and ways) to a tile grid turned to the map: rooms become square-cut
          halls, ways run straight and share one avenue where they would run side by side.
square()  cuts any mask to whole tiles, without slivers: no rock or floor thinner than two tiles.
furnish() lines it: walls, corners, kerbs, steps, banners, torches, shrines, rugs.

The pieces' own frames (measured on EA's Erebor): each stands on a floor tile's middle. A wall's rock lies towards its
+y; an inner corner's towards +x and +y; an outer corner ("niche") covers rock that touches the tile only at its
+x +y corner; a kerb's floor lies towards +y and its drop towards -y; a step rises 10 towards +y."""
import heapq
import math
import random

import numpy as np

TILE = 100.0
WALL_TOP = 108.0        # the rock behind the masonry (its pieces stand 104)
SETS = {
    'erebor': dict(wall=['EreborWall01'], inner=['EreborCorner02'], outer=['EreborNiche01'], step=['EreborStep'],
                   banner=['EreborBanner'], torch=['EreborTorch'], throne=['EreborThrone']),
    'blue': dict(wall=['BlueMtnWall01'], inner=['BlueMtnCorner2', 'BlueMtnCorner'], outer=['BlueMtnNiche'],
                 step=['BlueMtnStep', 'EreborStep'], banner=['BlueMtnBanner'], torch=['EreborTorch'],
                 throne=['EreborThrone']),
}
KERB, KERB_OUTER = 'EreborEdge', 'EreborEdgeCorner'
RAW = ('mine', 'pit', 'grotto')        # where they still dig: rough rock, no masonry


def kit_installed():
    from companion.biomes.ecology import _installed
    return len(_installed(['EreborWall01', 'EreborCorner02', 'EreborNiche01', 'EreborStep'])) == 4


class Grid:
    """A tile grid over the map, turned by `theta` about `origin`."""

    def __init__(self, extent, origin, theta):
        self.o, self.theta = origin, theta
        self.ca, self.sa = math.cos(theta), math.sin(theta)
        self.n = int(math.hypot(*extent) / TILE) + 6
        self.n += self.n % 2
        self.extent = extent

    def uv(self, x, y):
        dx, dy = x - self.o[0], y - self.o[1]
        return dx * self.ca + dy * self.sa, -dx * self.sa + dy * self.ca

    def xy(self, u, v):
        return self.o[0] + u * self.ca - v * self.sa, self.o[1] + u * self.sa + v * self.ca

    def tile(self, x, y):
        u, v = self.uv(x, y)
        return int(math.floor(v / TILE)) + self.n // 2, int(math.floor(u / TILE)) + self.n // 2

    def middle(self, r, c):
        return self.xy((c - self.n // 2 + .5) * TILE, (r - self.n // 2 + .5) * TILE)

    def tiles_of(self, x, y):
        """Every height cell's (row, column) of tiles."""
        u, v = self.uv(x, y)
        n = self.n
        return (np.clip(np.floor(v / TILE).astype(int) + n // 2, 0, n - 1),
                np.clip(np.floor(u / TILE).astype(int) + n // 2, 0, n - 1))

    def inside(self, margin, step=3):
        """The tiles that lie `margin` clear of the map's edge, in blocks of `step` (a turned grid's edge is stepped
        like a hall's, not a saw)."""
        c, r = np.meshgrid(np.arange(self.n), np.arange(self.n))
        X, Y = self.xy((c - self.n // 2 + .5) * TILE, (r - self.n // 2 + .5) * TILE)
        ok = (X > margin) & (Y > margin) & (X < self.extent[0] - margin) & (Y < self.extent[1] - margin)
        k = self.n // step
        out = np.zeros_like(ok)
        whole = ok[:k * step, :k * step].reshape(k, step, k, step).mean((1, 3)) > .6
        out[:k * step, :k * step] = np.repeat(np.repeat(whole, step, 0), step, 1)
        return out & (X > margin - 60) & (Y > margin - 60) & (X < self.extent[0] - margin + 60) & \
            (Y < self.extent[1] - margin + 60)

    def raster(self, outline):
        """The tiles whose middle lies in an outline."""
        from PIL import Image, ImageDraw
        img = Image.new('L', (self.n, self.n), 0)
        pts = [self.uv(*p) for p in outline]
        ImageDraw.Draw(img).polygon([(u / TILE + self.n // 2 - .5, v / TILE + self.n // 2 - .5) for u, v in pts], fill=1)
        return np.asarray(img) > 0


def _blocks(mask, k=2):
    """mask, kept only where a k x k block of it fits (an opening)."""
    m = mask
    fits = np.ones_like(m)
    for i in range(k):
        for j in range(k):
            s = np.zeros_like(m)
            s[:m.shape[0] - i, :m.shape[1] - j] = m[i:, j:]
            fits &= s
    out = np.zeros_like(m)
    for i in range(k):
        for j in range(k):
            out[i:, j:] |= fits[:m.shape[0] - i, :m.shape[1] - j]
    return out


def clean(tiles, floor=2, rock=2):
    """No slivers: rock thinner than `rock` tiles is opened, then floor thinner than `floor` closed."""
    for _ in range(4):
        was = tiles
        tiles = ~_blocks(~tiles, rock)
        tiles = _blocks(tiles, floor)
        if (tiles == was).all():
            break
    return tiles


def orientation(starts, teams, center, seed):
    """The way the halls lie: square to the line between two sides; to the bases where they make a square; else any."""
    rng = random.Random(seed + 9950)
    if teams and len(teams) == 2:
        a, b = starts[:teams[0]], starts[teams[0]:]
        mean = lambda pts: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))   # noqa: E731
        (ax, ay), (bx, by) = mean(a), mean(b)
        return math.atan2(by - ay, bx - ax) % (math.pi / 2)
    s = starts[0]
    base = math.atan2(s[1] - center[1], s[0] - center[0])
    if len(starts) in (2, 4):
        return (base + rng.choice((0.0, math.pi / 4))) % (math.pi / 2)
    return rng.choice((0.0, math.pi / 4, base)) % (math.pi / 2)


def _hall(grid, outline, kind, seed):
    """A room's tiles: a rectangle, one with stepped corners or a cross, of the drawn room's floor area. Rooms of a
    size are cut alike, so a fair map's matching rooms match."""
    cx = sum(p[0] for p in outline) / len(outline)
    cy = sum(p[1] for p in outline) / len(outline)
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, outline[1:] + outline[:1]))) / 2
    rng = random.Random(f'{seed} {kind} {round(math.sqrt(max(area, 1.0)) / 60)}')
    side = math.sqrt(max(area, 1.0)) / TILE
    aspect = rng.uniform(1.0, 1.55) ** rng.choice((-1, 1))
    w, h = max(4, round(side * aspect ** .5)), max(4, round(side / aspect ** .5))
    r0, c0 = grid.tile(cx, cy)
    r0, c0 = r0 - h // 2, c0 - w // 2
    out = np.zeros((grid.n, grid.n), bool)
    if not (0 < r0 and r0 + h < grid.n and 0 < c0 and c0 + w < grid.n):
        return out
    out[r0:r0 + h, c0:c0 + w] = True
    shape = rng.choices(('plain', 'stepped', 'cross'), weights=(.35, .4, .25))[0]
    cut = min(w, h) // (4 if shape == 'stepped' else 3)
    if shape != 'plain' and min(w, h) >= 7 and cut:
        for rs in (slice(r0, r0 + cut), slice(r0 + h - cut, r0 + h)):
            for cs in (slice(c0, c0 + cut), slice(c0 + w - cut, c0 + w)):
                out[rs, cs] = False
        if shape == 'stepped' and cut >= 3:          # a corner in two steps, as Erebor's
            k = cut // 2
            for r, c in ((r0 + cut - k, c0 + cut - k), (r0 + cut - k, c0 + w - cut), (r0 + h - cut, c0 + cut - k),
                         (r0 + h - cut, c0 + w - cut)):
                out[r:r + k, c:c + k] = True
    return out


def _base_hall(grid, outline, starts):
    """A base's hall as drawn (a team's may be one long cavern), cut in steps of three tiles, with a full square of
    floor round every base in it."""
    k = 3
    fine = grid.raster(outline)
    n = grid.n // k
    coarse = fine[:n * k, :n * k].reshape(n, k, n, k).mean((1, 3)) >= .4
    out = np.zeros_like(fine)
    out[:n * k, :n * k] = np.repeat(np.repeat(coarse, k, 0), k, 1)
    for s in starts:
        r, c = grid.tile(*s)
        if fine[r, c]:
            out[r - 6:r + 7, c - 6:c + 7] = True
    return out


def _route(cost, a, b, turn=6.0):
    """Tiles from a to b along the grid (no diagonals), few turns."""
    H, W = cost.shape
    best = {(a, 0): 0.0, (a, 1): 0.0}
    came, heap = {}, [(0.0, a, 0), (0.0, a, 1)]
    while heap:
        g, p, way = heapq.heappop(heap)
        if g > best.get((p, way), 1e18):
            continue
        if p == b:
            out, key = [p], (p, way)
            while key in came:
                key = came[key]
                out.append(key[0])
            return out[::-1]
        for w2, dr, dc in ((0, 0, 1), (0, 0, -1), (1, 1, 0), (1, -1, 0)):
            q = (p[0] + dr, p[1] + dc)
            if not (0 <= q[0] < H and 0 <= q[1] < W) or not np.isfinite(cost[q]):
                continue
            g2 = g + cost[q] + (turn if w2 != way else 0.0)
            if g2 < best.get((q, w2), 1e18):
                best[(q, w2)] = g2
                came[(q, w2)] = (p, way)
                heapq.heappush(heap, (g2, q, w2))
    return None


def _spread(mask, k):
    out = mask.copy()
    for _ in range(k):
        n = out.copy()
        n[1:] |= out[:-1]; n[:-1] |= out[1:]; n[:, 1:] |= out[:, :-1]; n[:, :-1] |= out[:, 1:]
        out = n
    return out


def plan(chambers, tunnels, starts, center, extent, theta, seed, main_w):
    """The drawn plan on the grid: (grid, open tiles, ways as [(line, width)], shrines [(middle, heading out)],
    halls' middles)."""
    rng = random.Random(seed + 9951)
    grid = Grid(extent, center, theta)
    inside = grid.inside(360.0)
    tiles = np.zeros((grid.n, grid.n), bool)
    halls = []
    for outline, kind in chambers:
        if kind in RAW or len(outline) < 3:
            continue
        room = _base_hall(grid, outline, starts) if kind == 'start' else _hall(grid, outline, kind, seed)
        room &= inside
        halls.append((room, kind))
        tiles |= room
    tiles = clean(tiles, floor=3)
    lines = []
    dug = np.zeros_like(tiles)
    for line, w in sorted(tunnels, key=lambda tn: -tn[1]):
        a, b = line[0], line[-1]
        wide = 4 if w >= main_w * .95 else 3
        if math.dist(a, b) < 60 and len(line) > 8:              # a ring street: a square one
            rr = max(4, round(sum(math.dist(p, center) for p in line) / len(line) * .9 / TILE))
            r0, c0 = grid.tile(*center)
            path = [(r0 - rr, c) for c in range(c0 - rr, c0 + rr)] + [(r, c0 + rr) for r in range(r0 - rr, r0 + rr)] + \
                   [(r0 + rr, c) for c in range(c0 + rr, c0 - rr, -1)] + [(r, c0 - rr) for r in range(r0 + rr, r0 - rr - 1, -1)]
        else:
            ta, tb = grid.tile(*a), grid.tile(*b)
            if ta == tb:
                continue
            cost = np.full(tiles.shape, 1.6)
            cost[_spread(tiles | dug, 3)] = 4.0                  # not just the other side of a wall...
            cost[tiles] = .8
            cost[dug] = .5                                       # ...but along a way already there
            cost[~inside] = np.inf
            cost[ta] = cost[tb] = 1.0
            path = _route(cost, ta, tb)
            if not path:
                continue
        for r, c in path:
            r1, c1 = r - (wide - 1) // 2, c - (wide - 1) // 2
            dug[max(0, r1):r1 + wide, max(0, c1):c1 + wide] = True
        off = 0.0 if wide % 2 else .5 * TILE
        corners = [path[0]] + [path[k] for k in range(1, len(path) - 1)
                               if (path[k][0] - path[k - 1][0], path[k][1] - path[k - 1][1])
                               != (path[k + 1][0] - path[k][0], path[k + 1][1] - path[k][1])] + [path[-1]]
        pts = []
        for r, c in corners:
            mx, my = grid.middle(r, c)
            pts.append((mx + off * (grid.ca - grid.sa), my + off * (grid.sa + grid.ca)))
        lines.append((pts, wide * TILE))
    tiles = clean((tiles | dug) & inside)
    way = _spread(dug, 1)

    # Piers: masoned blocks standing in the bigger halls (never a base's own floor), in pairs either side of the middle.
    for room, kind in halls:
        if kind == 'start' or kind == 'great' or room.sum() < 80 or rng.random() < .3:
            continue
        rows, cols = np.nonzero(room)
        rm, cm = int(rows.mean()), int(cols.mean())
        k = rng.choice((2, 2, 3))
        dr, dc = max(3, (rows.max() - rows.min()) // 4), max(3, (cols.max() - cols.min()) // 4)
        for sr in (-1, 1):
            for sc in (-1, 1):
                r, c = rm + sr * dr - k // 2, cm + sc * dc - k // 2
                near = (slice(max(0, r - 2), r + k + 2), slice(max(0, c - 2), c + k + 2))
                if tiles[near].all() and not way[r:r + k, c:c + k].any():
                    tiles[r:r + k, c:c + k] = False
    shrines = _shrines(grid, tiles, halls, inside, rng, theta)
    middles = [grid.middle(*(float(k.mean()) for k in np.nonzero(room))) for room, kind in halls
               if kind not in ('start', 'great') and room.any()]
    return grid, tiles, lines, shrines, middles


def _shrines(grid, tiles, halls, inside, rng, theta):
    """Shrines: small square chambers let into the halls' walls, a few to a hall, where the rock behind is thick enough."""
    shrines = []
    for room, kind in halls:
        want = rng.choice((1, 2, 2, 3)) if kind in ('start', 'great') else rng.choice((0, 1, 1))
        edge = []
        for r, c in zip(*np.nonzero(room & tiles)):
            for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                if 0 <= r + dr < grid.n and 0 <= c + dc < grid.n and not tiles[r + dr, c + dc]:
                    edge.append((int(r), int(c), dr, dc))
        rng.shuffle(edge)
        for r, c, dr, dc in edge:
            if want <= 0:
                break
            half, deep = 2, rng.choice((3, 4))
            rr = sorted((r + dr, r + dr * (deep + 2))) if dr else (r - half - 2, r + half + 2)
            cc = sorted((c + dc, c + dc * (deep + 2))) if dc else (c - half - 2, c + half + 2)
            if rr[0] < 1 or cc[0] < 1 or rr[1] >= grid.n - 1 or cc[1] >= grid.n - 1:
                continue
            need = (slice(rr[0], rr[1] + 1), slice(cc[0], cc[1] + 1))
            if tiles[need].any() or not inside[need].all():
                continue
            rr = sorted((r + dr, r + dr * deep)) if dr else (r - half + 1, r + half - 1)
            cc = sorted((c + dc, c + dc * deep)) if dc else (c - half + 1, c + half - 1)
            tiles[rr[0]:rr[1] + 1, cc[0]:cc[1] + 1] = True
            mr, mc = (rr[0] + rr[1]) / 2, (cc[0] + cc[1]) / 2
            shrines.append((grid.middle(mr, mc), math.atan2(dr, dc) + theta))
            want -= 1
    return shrines


def drawn(plan, doors, extent, seed):
    """A delving drawn whole (delve_designs) on the grid: (grid, open tiles, shrines, halls' middles). `doors`: second ways
    to cut (delve_plan.second_doors), square to the halls."""
    rng = random.Random(seed + 9951)
    at = round(extent[0] / 2 / TILE) * TILE
    grid = Grid(extent, (at, at), 0.0)
    c, r = np.meshgrid(np.arange(grid.n), np.arange(grid.n))
    X, Y = grid.xy((c - grid.n // 2 + .5) * TILE, (r - grid.n // 2 + .5) * TILE)
    k = plan.f.shape[0]
    cell = extent[0] / k
    i, j = np.floor(Y / cell).astype(int), np.floor(X / cell).astype(int)
    inside = (X > 360) & (Y > 360) & (X < extent[0] - 360) & (Y < extent[1] - 360)
    tiles = inside & (plan.f & ~plan.raw)[np.clip(i, 0, k - 1), np.clip(j, 0, k - 1)]
    for line in doors:
        ta, tb = grid.tile(*line[0]), grid.tile(*line[-1])
        path = _route(np.where(inside, np.where(tiles, .8, 1.6), np.inf), ta, tb) if ta != tb else None
        for r_, c_ in path or ():
            tiles[max(0, r_ - 1):r_ + 2, max(0, c_ - 1):c_ + 2] = True
    tiles = clean(tiles & inside)
    halls = [(tiles & (np.hypot(X - u, Y - v) < 1100), 'start') for u, v in plan.starts]
    halls += [(tiles & (np.hypot(X - u, Y - v) < w), 'hall') for (u, v), w, _ in plan.open_ground(5)]
    shrines = _shrines(grid, tiles, halls, inside, rng, 0.0)
    return grid, tiles, shrines, [at_ for at_, _, _ in plan.open_ground(5)]


def square(grid, x, y, mask, share=.5, floor=2, rock=2, tidy=True):
    """A cell mask cut to whole tiles (the ones at least `share` full); returns (cell mask, tile mask)."""
    rows, cols = grid.tiles_of(x, y)
    idx = rows * grid.n + cols
    full = np.bincount(idx.ravel(), weights=mask.ravel().astype(float), minlength=grid.n ** 2)
    total = np.maximum(np.bincount(idx.ravel(), minlength=grid.n ** 2), 1)
    tiles = (full / total >= share).reshape(grid.n, grid.n)
    if tidy:
        tiles = clean(tiles, floor, rock)
    return tiles[rows, cols], tiles


def meet(grid, x, y, tiles, raw):
    """Rough diggings (`raw`, a cell mask) where they meet the cut halls (`tiles`): a tile beside a hall is all floor or
    all rock. Half dug, it left the hall's wall standing free with a strip of floor behind it (26 such places on
    g2813, 2026-12-24)."""
    near = np.zeros_like(tiles)
    near[1:-1, 1:-1] = np.any([tiles[1 + dr:tiles.shape[0] - 1 + dr, 1 + dc:tiles.shape[1] - 1 + dc]
                               for dr in (-1, 0, 1) for dc in (-1, 0, 1)], axis=0)
    near &= ~tiles
    rows, cols = grid.tiles_of(x, y)
    dug = square(grid, x, y, raw, share=.42, tidy=False)[1]
    dug = _blocks(dug & ~tiles, 2)           # (a lone dug tile was a hole in the wall's face, not a way into the digging)
    return np.where(near[rows, cols], dug[rows, cols], raw)


DAIS_HALF, DAIS_RISE = 260.0, 20.0


def dais(z, x, y, grid, at):
    """A platform two steps high at `at`, its sides rising as the step pieces do (10 in 20)."""
    u, v = grid.uv(x, y)
    u0, v0 = grid.uv(*at)
    d = np.maximum(np.abs(u - u0), np.abs(v - v0)) - DAIS_HALF
    return z + np.clip(DAIS_RISE - d / 2, 0, DAIS_RISE)


def furnish(m, t, objectives, seed):
    """Line the halls with masonry. Returns {layer: how many}."""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    grid, tiles = t.masonry['grid'], t.masonry['tiles']
    rng = random.Random(seed + 9952)
    kit = {k: (_installed(v) or [None])[0] for k, v in SETS[t.masonry['set']].items()}
    if not kit['wall']:
        return {}
    from companion.generation.underground import _raised_rock, fit_scale
    walls = _raised_rock(t)
    counts = {}
    ex, ey = t.extent
    ways = [(0, 1), (1, 0), (0, -1), (-1, 0)]              # (row, column) steps, each a quarter turn on from the last

    def at(p, d=0.0, heading=0.0):
        return p[0] + d * math.cos(heading), p[1] + d * math.sin(heading)

    def cell(p):
        return t.cell(min(max(p[0], 0.0), ex), min(max(p[1], 0.0), ey))

    def put(name, p, angle, layer, z=0.0, scale=None):
        if not name or not (20 < p[0] < ex - 20 and 20 < p[1] < ey - 20):
            return
        extra = [('objectPrototypeScale', 2, round(scale, 3))] if scale else []
        add_object(m, name, p[0], p[1], angle=math.remainder(angle, math.tau), layer=layer, extra=extra, z=z)
        counts[layer] = counts.get(layer, 0) + 1

    def sunk(p, heading):
        """How far below the tile's middle the floor lies along a wall's foot (a ramp): the piece is let down to it."""
        here = float(t.z[cell(p)])
        side = heading + math.pi / 2
        low = min(float(t.z[cell(at(at(p, 15, heading), s, side))]) for s in (-45, 0, 45))
        return min(0.0, low - here)

    runs = []
    for r, c in zip(*np.nonzero(tiles)):
        p = grid.middle(r, c)
        if not (60 < p[0] < ex - 60 and 60 < p[1] < ey - 60) or t.rock[cell(p)] or any(
                math.dist(p, (f['x'], f['y'])) < 150 for f in t.falls):
            continue
        heads = [math.atan2(dr, dc) + grid.theta for dr, dc in ways]
        wall = [bool(walls[cell(at(p, 68, h))]) for h in heads]
        drop = [bool(t.abyss[cell(at(p, 68, h))]) for h in heads]
        diag = [at(at(p, 68, heads[k]), 68, heads[(k + 1) % 4]) for k in range(4)]
        used = [False] * 4
        for k in range(4):
            j = (k + 1) % 4
            if wall[k] and wall[j] and not used[k] and not used[j]:
                put(kit['inner'], p, heads[k], 'DwarfWalls', z=min(sunk(p, heads[k]), sunk(p, heads[j])))
                used[k] = used[j] = True
        for k in range(4):
            j = (k + 1) % 4
            if wall[k] and not used[k]:
                put(kit['wall'], p, heads[k] - math.pi / 2, 'DwarfWalls', z=sunk(p, heads[k]))
                runs.append((r, c, k, p, heads[k]))
            if not wall[k] and not wall[j] and walls[cell(diag[k])]:
                put(kit['outer'], p, heads[k], 'DwarfWalls')
            if drop[k]:
                put(KERB, at(p, 50, heads[k]), heads[k] + math.pi / 2, 'DwarfKerbs')
    t.masonry['runs'] = runs                                 # (hall_dress sets furniture along them)
    # Banners and torches on the long walls, evenly: every fourth tile along, banner and torch by turns.
    lit = []
    wet = lambda p: t.water is not None and bool(t.water[cell(p)])      # noqa: E731
    for r, c, k, p, h in runs:
        along = c if k in (1, 3) else r
        if along % 4 or t.start_dist[cell(p)] < 300:
            continue
        if (along // 4) % 2:
            put(kit['banner'], at(p, 11, h), h + math.pi / 2, 'DwarfBanners', scale=fit_scale(kit['banner'], .95))
        elif not wet(p) and all(math.dist(p, q) > 330 for q in lit):
            put(kit['torch'], at(p, -12, h), h, 'Torches')
            lit.append(p)
    t.masonry['lit'] = lit
    clear = lambda p, r_: all(math.dist(p, (x0, y0)) > r_ + min(r0, 150) for x0, y0, r0 in objectives)   # noqa: E731
    # Shrines: a pair of guardians at the mouth of each, and what the chamber was for.
    statues = _installed(['Statue01', 'Statue02', 'Statue03'])
    gold, rack = _installed(['EreborGold01']), _installed(['EreborRack01', 'EreborRack02'])
    urns, work = _installed(['Urn01', 'Urn02', 'WineVat']), _installed(['EreborCart01', 'EreborCart03', 'EreborCutter01'])
    for p, h in t.masonry['shrines']:
        if t.rock[cell(p)] or wet(p) or not clear(p, 60):
            continue
        if getattr(t, 'raw', None) is not None:
            (rs, cs), d = t.window(*p, 260)
            if (t.raw[rs, cs] & (d < 260)).any():              # (dug into since: a working face, no shrine)
                continue
        kind = rng.choices(('statue', 'hoard', 'armoury', 'store', 'workshop'), weights=(.35, .15, .2, .2, .1))[0]
        side = h + math.pi / 2
        if statues:
            if kind == 'statue':
                name = rng.choice(statues)
                put(name, at(p, 60, h), h + math.pi, 'DwarfShrines', scale=1.35)
            else:
                name = rng.choice(statues)
                for s in (-1, 1):
                    put(name, at(at(p, -105, h), s * 105, side), h + math.pi, 'DwarfShrines')
        stock = {'hoard': gold, 'armoury': rack, 'store': urns, 'workshop': work}.get(kind) or []
        if stock:
            for s in (-1, 1):
                for d in ((-20, 45) if kind in ('armoury', 'workshop') else (-40, 0, 40)):
                    q = at(at(p, d, h), s * rng.uniform(70, 95), side)
                    name = rng.choice(stock)
                    if not wet(q):                  # (a chamber by the lake: no wine vats standing in it)
                        put(name, q, side + (math.pi if s > 0 else 0), 'DwarfShrines')
        if kit['torch']:
            for s in (-1, 1):
                if not wet(at(at(p, 75, h), s * 100, side)):
                    put(kit['torch'], at(at(p, 75, h), s * 100, side), h, 'Torches')
    # The dais: two flights of steps on every side, and the throne where nothing else stands on it.
    seat = t.masonry.get('dais')
    if seat:
        for k in range(4):
            h = grid.theta + k * math.pi / 2
            for row, z in ((DAIS_HALF + 40, 0.0), (DAIS_HALF + 20, 10.0)):
                span = 2 * row
                n = math.ceil(span / 200.0)
                for i in range(n):
                    s = (i + .5) * span / n - span / 2
                    q = at(at(seat, row, h), s, h + math.pi / 2)
                    base = float(t.z[cell(seat)]) - DAIS_RISE
                    put(kit['step'], q, h + math.pi / 2, 'DwarfDais', z=base + z - float(t.z[cell(q)]))
        if clear(seat, 170):
            h = grid.theta + rng.randrange(4) * math.pi / 2
            put(kit['throne'], seat, h, 'DwarfDais')
            for s in (-1, 1):
                if statues:
                    put(statues[0], at(at(seat, -190, h + math.pi / 2), s * 190, h), h - math.pi / 2, 'DwarfDais', scale=1.35)
    counts['rugs'] = _rugs(m, t, grid)
    return counts


def _rugs(m, t, grid):
    """The floors' inlay as EA's Erebor has it, all of it the game's own road types: a gold border squared round each
    base and the great hall, red carpets down the ways, gold medallions in the side halls."""
    from mapworkshop.mapkit.roads import ALPHA_JOIN, ANGLED, END, START
    rng = random.Random(t.masonry['seed'] + 9955)
    made, encoded = 0, []
    t.inlaid = []            # every line let into the floor (hall_dress lays none across them)
    t.rugs = []              # the carpets as laid [(from, to)]: nothing is strewn on them (underground.decorate)

    def floor_at(p):
        spots = [t.cell(p[0] + dx, p[1] + dy) for dx, dy in ((0, 0), (32, 0), (-32, 0), (0, 32), (0, -32))]
        laid = getattr(t, 'floor', None)          # a hold in the open: its own paving only (a carpet ran out of the
        if laid is not None and not all(laid[q] for q in spots):      # gate onto the grass, seen 2026-12-24)
            return False
        if getattr(t, 'raw', None) is not None and any(t.raw[q] for q in spots):       # (none laid where they still dig)
            return False
        return not any(t.rock[q] or (t.water is not None and t.water[q]) for q in spots)      # (never up a wall)

    def segment(name, p, q, option):
        nonlocal made
        made += 1
        t.inlaid.append((p, q))
        for point, flag, end in ((p, START, 'start'), (q, END, 'end')):       # (mapkit.roads.add_segment, in one go)
            encoded.append(m.encode_object(dict(
                template=name, x=point[0], y=point[1], z=0.0, angle=0.0, flags=flag | option,
                properties=[('originalOwner', 3, '/team'), ('uniqueID', 3, f'Dwarf floor {made}_{end}'),
                            ('objectLayer', 3, 'DwarfFloors')])).encode())

    def lay(name, a, b, option=ANGLED, least=120.0, free=lambda p: True):
        """The stretches of a-b that lie on open floor."""
        length = math.dist(a, b)
        n = max(2, int(length / 20))
        pts = [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]
        ok = [floor_at(p) and free(p) for p in pts]
        k = 0
        while k <= n:
            e = k
            while ok[k] and e < n and ok[e + 1]:
                e += 1
            if ok[k] and math.dist(pts[k], pts[e]) >= least:
                segment(name, pts[k], pts[e], option)
                if name == 'EreborRug01':
                    t.rugs.append((pts[k], pts[e]))
            k = e + 1

    def border(at, half):
        u, v = grid.uv(*at)
        q = [grid.xy(u + du * half, v + dv * half) for du, dv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for a, b in zip(q, q[1:] + q[:1]):
            lay('EreborRoad01', a, b)

    def medallion(at):
        """Three gold diamonds, one inside another."""
        u, v = grid.uv(*at)
        for half in (50.0, 150.0, 190.0):
            q = [grid.xy(u + du * half, v + dv * half) for du, dv in ((-1, 0), (0, -1), (1, 0), (0, 1))]
            if not all(floor_at(p) for p in q):
                return
            for a, b in zip(q, q[1:] + q[:1]):
                segment('EreborRoad01', a, b, ANGLED)

    def room(at, half=190.0):
        """Open floor for a medallion there, clear of the inlaid squares and of other carpets."""
        u, v = grid.uv(*at)
        return free(at) and all(floor_at(grid.xy(u + du * half, v + dv * half)) and
                                free(grid.xy(u + du * half, v + dv * half))
                                for du, dv in ((-1, 0), (0, -1), (1, 0), (0, 1)))

    (cx, cy), great = t.great_hall
    squares = [(s, BASE_FIELD) for s in t.starts] + [((cx, cy), great * GREAT_FIELD)]
    for at, half in squares:
        border(at, half)
    squares = [(grid.uv(*at), half + 40) for at, half in squares]
    laid = []

    def free(p):
        u, v = grid.uv(*p)
        return all(max(abs(u - a), abs(v - b)) > half for (a, b), half in squares) and \
            all(math.dist(p, q) > 260 for q in laid)
    if getattr(t, 'plan', None) is not None:
        # gold lines let into the floor the length of a hall, where the plan draws them, broken for the squares
        for a, b in t.plan.inlay:
            lay('EreborRoad01', a, b, ANGLED, 200.0, lambda p: all(
                max(abs(grid.uv(*p)[0] - x), abs(grid.uv(*p)[1] - y)) > half + 40 for (x, y), half in squares))
    # Carpets meet round a medallion where one fits, whether one of them turns there or several come together: each kept
    # away from the other as from a stranger's carpet, and left a bare gap at every corner (g65, 2026-12-24).
    lines, nodes = [line for line in sorted(t.corridors, key=len) if rng.random() >= .4], []
    for line in lines:
        for p in line:
            if not any(math.dist(p, q) < 60 for q, _ in nodes):
                met = sum(any(math.dist(p, q) < 60 for q in other) for other in lines)
                nodes.append((p, (met > 1 or p not in (line[0], line[-1])) and room(p)
                              and all(math.dist(p, q) > 420 for q, ringed in nodes if ringed)))
    strips = []
    ringed = lambda p: any(fits for q, fits in nodes if math.dist(p, q) < 60)     # noqa: E731
    for line in lines:
        mine = []
        for a, b in zip(line, line[1:]):
            full = math.dist(a, b)
            trim_a, trim_b = (215.0 if ringed(q) else 0.0 if q in (line[0], line[-1]) else RUG_HALF for q in (a, b))
            if full < trim_a + trim_b + 300:
                continue
            at = lambda d: (a[0] + (b[0] - a[0]) * d / full, a[1] + (b[1] - a[1]) * d / full)    # noqa: E731

            def clear(p):
                u, v = grid.uv(*p)
                return all(max(abs(u - x), abs(v - y)) > half for (x, y), half in squares) and not any(
                    math.dist(p, q) < 260 and not any(math.dist(p, e) < 300 and math.dist(q, e) < 330 for e in (a, b))
                    for q in laid)
            before = len(encoded)
            lay('EreborRug01', at(trim_a), at(full - trim_b), ALPHA_JOIN, 300.0, clear)
            if len(encoded) > before:
                n = max(1, int(full / 100))
                mine += [at(full * k / n) for k in range(n + 1)]
                strips += [at(trim_a + (full - trim_a - trim_b) * k / n) for k in range(n + 1)]
        laid += mine
    for p, fits in nodes:
        if fits and 200 < min((math.dist(p, q) for q in strips), default=0) < 320:       # (none across another's carpet)
            medallion(p)
    for at in t.masonry['halls']:
        if rng.random() < .6 and room(at) and all(math.dist(at, q) > 200 for q in strips):
            medallion(at)
    m.chunk('ObjectsList').data += b''.join(encoded)
    return made


RUG_HALF = 45.0      # a carpet's half width
BASE_FIELD, GREAT_FIELD = 430.0, .55       # half the inlaid square round a base; the great hall's, a share of its size


def floor_paint(t, labels, ri, great):
    """Laid stone, not blotches: a border course along every wall, the halls' field, a square of finer stone round
    each base and in the great hall."""
    from mapworkshop.mapkit.relief import distance_to
    grid = t.masonry['grid']
    rows, cols = grid.tiles_of(t.x, t.y)
    labels[:] = ri['grass']
    wall_ = distance_to(t.rock) * 10.0
    labels[wall_ < 130] = ri['grass_lush']
    if getattr(t, 'plan', None) is not None:
        # paved as the hall is built: a course along every wall and round every pier, a band of darker stone inside it,
        # and the field beyond laid in great squares by single courses
        near = [_spread(~t.masonry['tiles'], k)[rows, cols] for k in (1, 2, 3)]          # (square round every corner)
        labels[near[0]] = ri['grass_lush']
        labels[near[2] & ~near[1]] = ri['grass_alt']
        labels[((rows % 8 == 0) | (cols % 8 == 0)) & ~near[2]] = ri['grass_alt']
        labels[(rows % 8 == 0) & (cols % 8 == 0) & ~near[2]] = ri['grass_lush']
    else:
        _checker(labels, rows, cols, ri)
    u, v = grid.uv(t.x, t.y)
    for s in t.starts:
        us, vs = grid.uv(*s)
        labels[np.maximum(np.abs(u - us), np.abs(v - vs)) < BASE_FIELD] = ri['field']
    uc, vc = grid.uv(*great[0])
    labels[np.maximum(np.abs(u - uc), np.abs(v - vc)) < great[1] * GREAT_FIELD] = ri['litter']
    if getattr(t, 'raw', None) is not None:
        # where they still dig: broken ground, the paving giving out in ragged courses at its edge
        from mapworkshop.mapkit.earth import fbm
        seed = t.masonry['seed']
        patch = fbm(t.x, t.y, scale=260, seed=seed + 9956, octaves=4)
        labels[t.raw] = np.where(patch[t.raw] > .2, ri['bed'], ri['dirt'])
        labels[t.raw & (_ore(t) > 0)] = ri['shore']        # (the ore's own colour: underground.palette)
        frayed = (distance_to(t.raw) * 10.0 < 60 + 420 * np.clip(patch, 0, 1)) & ~t.rock & ~t.raw
        labels[frayed] = ri['dirt']
    return labels


def _ore(t):
    """Above 0 where ore stains the ground: streaks at the foot of the rough walls, in a few places."""
    from mapworkshop.mapkit.earth import fbm
    from mapworkshop.mapkit.relief import distance_to
    seed = t.masonry['seed']
    where = fbm(t.x, t.y, scale=900, seed=seed + 9958, octaves=2)
    vein = fbm(t.x, t.y, scale=150, seed=seed + 9959, octaves=4)
    return where + .9 * vein - .12 - distance_to(t.rock) * 10.0 / 420


def workings(m, t, b, seed):
    """A mine still being worked (delve_designs: raw floor): track down its galleries with carts on it, ore in the walls
    and what it's won with beside it, timber along the sides, cut stone stacked where the halls begin."""
    from companion.biomes.ecology import _installed
    from companion.generation.terrain import chaikin, resample
    from companion.generation.underground import wall_spot
    from mapworkshop.mapkit.blank import add_object
    from mapworkshop.mapkit.relief import distance_to
    rng = random.Random(seed + 9957)
    some = lambda *names: rng.choice(_installed(list(names)) or [None])                      # noqa: E731
    made = 0

    def put(name, x, y, layer, radius=16, angle=None):
        nonlocal made
        if name and b.put(name, x, y, layer, radius=radius, angle=angle, max_slope=.9):
            made += 1
            return True
        return False
    raw = lambda x, y: bool(t.raw[t.cell(x, y)])                                             # noqa: E731
    room = distance_to(t.rock) * 10.0
    # Track: straight lengths end to end, a cart or two standing on each run.
    lines = t.plan.digs or [line for line in t.corridors if any(raw(*p) for p in line)]
    track, carts = some('EreborPropTrack'), ('EreborCart01', 'EreborCart02', 'EreborCart03')
    laid = []
    for line in lines:
        pts = resample(chaikin(line, 2) if len(line) > 2 else line, 100.0)
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            h = math.atan2(y1 - y0, x1 - x0)
            for x, y in [((x0 + x1) / 2, (y0 + y1) / 2)]:
                if not track or not raw(x, y) or b.blocked[t.cell(x, y)] or room[t.cell(x, y)] < 70 or t.start_dist[t.cell(x, y)] < 700 or \
                        any(math.dist((x, y), z) < 92 for z in laid):
                    continue
                add_object(m, track, x, y, angle=h - math.pi / 2, layer='MineTrack')
                laid.append((x, y))
                made += 1
                if rng.random() < .16:
                    add_object(m, some(*carts), x, y, angle=h - math.pi / 2, layer='MineTrack', z=4.0)
    for x, y in laid:
        (rs, cs), d = t.window(x, y, 40)
        b.blocked[rs, cs] |= d < 40
    # The face: seams of ore along the walls, each with its scaffold, timber and spoil.
    ys, xs = np.nonzero(t.raw & (room > 25) & (room < 75) & (t.start_dist > 760))
    seams, order = [], list(range(len(ys)))
    rng.shuffle(order)
    ore = _ore(t)
    order.sort(key=lambda k: ore[ys[k], xs[k]] < 0)              # (the stained places first)
    for k in order[:4000]:
        x, y = float(t.x[ys[k], xs[k]]), float(t.y[ys[k], xs[k]])
        if any(math.dist((x, y), z) < 620 for z in seams):
            continue
        w = wall_spot(t, x, y, reach=110, gap=(12.0, 40.0))
        if not w:
            continue
        seams.append((x, y))
        px, py, h = w
        side = h + math.pi / 2
        spot = lambda s, d: (px + s * math.cos(side) + d * math.cos(h), py + s * math.sin(side) + d * math.sin(h))    # noqa: E731
        kind = rng.choices(('ore', 'scaffold', 'timber'), weights=(.8, .12, .08) if ore[ys[k], xs[k]] > 0 else (.15, .45, .4))[0]
        if kind == 'ore':
            for s in (-55, 0, 55):
                put('EreborGold01', *spot(s + rng.uniform(-12, 12), rng.uniform(0, 24)), 'MineFace', 14, rng.random() * math.tau)
            put(some('MoriaHammerA', 'MoriaHammerB', 'MoriaBucketA'), *spot(rng.uniform(-60, 60), 62), 'MineFace', 8)
        elif kind == 'scaffold':
            put(some('IsengardScaffolding01', 'IsengardScaffolding03', 'IsengardScaffolding05'), *spot(0, 26), 'MineFace', 30, side)
            put(some('EreborWheel', 'EreborWheel2'), *spot(rng.choice((-130, 130)), 60), 'MineFace', 50, side) if rng.random() < .35 else None
        for _ in range(rng.randint(2, 4)):
            put(some('TimberPile01', 'Beams', 'WoodBeams02', 'LogBlock01', 'BlueMtnRubble', 'BlueMtnRubble2', 'DarkRockGrey05', 'DarkRockGrey16'),
                *spot(rng.uniform(-130, 130), rng.uniform(25, 95)), 'MineFace', 18)
        put(some('GenericTorch2', 'EreborTorch'), *spot(rng.choice((-80, 80)), 40), 'Torches', 14)
    # Cut stone and the mason's bench where the finished floor begins.
    near = t.raw & (distance_to(t.masonry['tiles'][t.masonry['grid'].tiles_of(t.x, t.y)] & ~t.rock) * 10.0 < 170) & (room > 90) & (t.start_dist > 760)
    ys, xs = np.nonzero(near)
    benches, order = [], list(range(len(ys)))
    rng.shuffle(order)
    for k in order[:1500]:
        x, y = float(t.x[ys[k], xs[k]]), float(t.y[ys[k], xs[k]])
        if len(benches) >= 8 or any(math.dist((x, y), z) < 900 for z in benches) or any(math.dist((x, y), z) < 110 for z in laid):
            continue
        if put('EreborCutter01', x, y, 'MineFace', 30, rng.randrange(4) * math.pi / 2):
            benches.append((x, y))
            for _ in range(3):
                a = rng.random() * math.tau
                put(some('BlueMtnRubble', 'BlueMtnRubble2', 'TimberPile01', 'EreborCart03'), x + 75 * math.cos(a), y + 75 * math.sin(a), 'MineFace', 18)
    return made


def _checker(labels, rows, cols, ri):
    labels[((rows // 6) + (cols // 6)) % 2 == 0] = np.where(
        labels[((rows // 6) + (cols // 6)) % 2 == 0] == ri['grass'], ri['grass_alt'],
        labels[((rows // 6) + (cols // 6)) % 2 == 0])
