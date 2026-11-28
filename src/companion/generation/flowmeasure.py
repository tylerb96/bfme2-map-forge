"""Map flow measured: how wide the ground between two neighbouring enemies
really is (roadmap F0/F0b; the route plan F2 records it on every map).

FRONTAGE is the narrowest cross-section between two bases: of every line
that separates one base from the other (from the map's edge, through
cliffs, rock and deep water, round and back to the edge - or a ring through
obstacles round one base), the one that cuts the least passable ground. It
is a minimum cut, found as the cheapest barrier in the plane's dual: a
barrier walks freely through obstacles and pays for the passable ground it
crosses, by length - dry ground in full, shallow water (fords, sandbars,
marsh) at SHALLOW of its width, because armies wading in single file are
not a front. Separating means crossing the straight line between the two
bases an odd number of times, so the search runs on two copies of the grid
and switches copy whenever it crosses that line (a "double cover"); a
barrier that starts and ends at the same point on different copies
separates the bases. Each base's own yard is off limits, or the cheapest
"cut" would be a ring hugging the base on open ground.

From the barrier:
  frontage  world units of passable width (OPEN_AT and over: open ground);
  lanes     separate passable stretches along it, each >= LANE_MIN wide
            (stretches split by under ~300 of obstacle count as one);
  water     share of its obstacle length that is water: high = the two are
            parted by a river, channel or sea, crossed at fords or bars;
  norm      frontage / the distance between the two bases.
  sea       (sea_pairs) both sides have a port on the same water: the sea is
            another way round (owner, 2026-11-28: "if both teams have a port
            that can count as getting around the meat grinder rule because ...
            that opens up other avenues of attack").
classify() turns a map's pairs into G (meat grinder: one narrow way), M
(mixed) or D (dynamic: open ground or several real ways); a pair with a sea
lane, or with two or more narrow lanes LANES_APART apart, is never G.

Pure measurement: reads the terrain, changes nothing, draws no dice.
"""
import heapq
import math

import numpy as np

FLOW = 100.0         # world units per measuring cell
SHALLOW = .3         # a wading cell counts this much of its width
YARD = 600.0         # each base's own ground: a barrier may not pass within this
OPEN_AT = 3600.0     # this wide is open ground: no narrower than the ring round a base's own yard (~3,750)
LANE_MIN = 200.0     # a passable stretch narrower than this isn't a lane
LANE_JOIN = 3        # cells of obstacle (~300) that don't split a lane
_N8 = ((0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0),
       (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142))


def _pool(a, k):
    h, w = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    return a[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def grids(t):
    """(passability cost per measuring cell, water share per cell), from the
    terrain the game will see: walkable = not too steep, not deep water, not
    impassable rock."""
    from companion.generation import terrain, texturing
    walk = (t.slope < texturing.IMPASSABLE_SLOPE)
    if t.deep is not None:
        walk &= ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    water = t.water if t.water is not None else np.zeros(walk.shape, bool)
    k = max(1, int(round(FLOW / terrain.CELL)))
    cost = _pool(walk & ~water, k) + SHALLOW * _pool(walk & water, k)
    return cost, _pool(water, k), k


def _components_zero(zero):
    """Labels of the obstacle cells' 8-connected components (0 = not obstacle)."""
    h, w = zero.shape
    lab = np.zeros(zero.shape, np.int32)
    sizes = [0]
    for r0, c0 in zip(*np.nonzero(zero)):
        if lab[r0, c0]:
            continue
        n = len(sizes)
        lab[r0, c0] = n
        stack = [(r0, c0)]
        size = 0
        while stack:
            r, c = stack.pop()
            size += 1
            for dr, dc, _ in _N8:
                u, v = r + dr, c + dc
                if 0 <= u < h and 0 <= v < w and zero[u, v] and not lab[u, v]:
                    lab[u, v] = n
                    stack.append((u, v))
        sizes.append(size)
    return lab, sizes


def barrier(cost, a, b, limit=OPEN_AT / FLOW, seeds=3):
    """The cheapest barrier separating cell points a and b (row, col floats)
    on a cost grid (inf = forbidden, 0 = obstacle). Returns (cost, [cells])
    or (inf, None) when nothing under `limit` separates them."""
    h, w = cost.shape
    H, W = h + 4, w + 4
    # Two rings round the grid: the inner one obstacle (the map's edge is a
    # wall), the outer one forbidden (the search never leaves the array).
    c = np.full((H, W), np.inf)
    c[1:-1, 1:-1] = 0.0
    c[2:-2, 2:-2] = cost
    ay, ax = a[0] + 2 + 1.37e-3, a[1] + 2 + 2.11e-3      # off the cell centres: no ties on the line
    by, bx = b[0] + 2, b[1] + 2
    yy, xx = np.mgrid[0:H, 0:W]
    dy, dx = by - ay, bx - ax
    side = ((dx * (yy - ay) - dy * (xx - ax)) > 0).ravel().tolist()
    tt = ((xx - ax) * dx + (yy - ay) * dy) / (dx * dx + dy * dy)
    inseg = ((tt > 0) & (tt < 1)).ravel().tolist()
    zero = c == 0
    lab, sizes = _components_zero(zero)
    ring = int(lab[1, 1])
    starts = [(1, 1)]
    # Rings through obstacles that never touch the edge (a base walled in by
    # a crater rim or a pocket wall): seeded from the biggest inner masses.
    inner = sorted((n for n in range(1, len(sizes)) if n != ring and sizes[n] >= 12), key=lambda n: -sizes[n])
    for n in inner[:seeds - 1]:
        r, q = np.argwhere(lab == n)[0]
        starts.append((int(r), int(q)))
    flat = c.ravel().tolist()
    N = H * W
    steps = [(dr * W + dc, f) for dr, dc, f in _N8]
    best, best_path = math.inf, None
    for r0, q0 in starts:
        s0 = r0 * W + q0
        lim = min(limit, best)
        dist = {s0: 0.0}
        par = {}
        goal = s0 + N
        pq = [(0.0, s0)]
        while pq:
            d, st = heapq.heappop(pq)
            if d >= lim:
                break
            if st == goal:
                break
            if d > dist.get(st, math.inf):
                continue
            sheet, i = (1, st - N) if st >= N else (0, st)
            si, gi = side[i], inseg[i]
            for off, f in steps:
                j = i + off
                cj = flat[j]
                if cj == math.inf:
                    continue
                nd = d + cj * f
                if nd >= lim:
                    continue
                ns = sheet ^ 1 if (side[j] != si and (gi or inseg[j])) else sheet
                nst = j + N if ns else j
                if nd < dist.get(nst, math.inf):
                    dist[nst] = nd
                    par[nst] = st
                    heapq.heappush(pq, (nd, nst))
        if dist.get(goal, math.inf) < best:
            best = dist[goal]
            path, st = [], goal
            while st != s0:
                i = st - N if st >= N else st
                path.append((i // W - 2, i % W - 2))
                st = par[st]
            best_path = path[::-1]
    return best, best_path


def _lane_runs(cost, path):
    """Passable stretches along a barrier (dry or wading, at full width),
    joined across small obstacles: the cells of each, those >= LANE_MIN only."""
    h, w = cost.shape
    runs, cur, gap = [], [], LANE_JOIN + 1
    for r, q in path:
        v = cost[r, q] if 0 <= r < h and 0 <= q < w else 0.0
        if v > .2:
            if gap > LANE_JOIN and cur:
                runs.append(cur)
                cur = []
            cur.append((r, q))      # its full width: a ford is a lane, if a slow one
            gap = 0
        else:
            gap += 1
    if cur:
        runs.append(cur)
    return [run for run in runs if len(run) * FLOW >= LANE_MIN]


def _lanes(cost, path):
    return len(_lane_runs(cost, path))


def _apart(cost, path):
    """The farthest two lanes on a barrier are from each other (world units,
    middle to middle): two fords side by side are one fight, not two ways."""
    mids = [(sum(r for r, _ in run) / len(run), sum(q for _, q in run) / len(run)) for run in _lane_runs(cost, path)]
    return int(max((math.dist(a, b) for k, a in enumerate(mids) for b in mids[k + 1:]), default=0.0) * FLOW)


def team_ids(players, teams):
    """Team of each start: teams are consecutive blocks of starts (pipeline's share order)."""
    if not teams:
        return list(range(players))
    return [k for k, n in enumerate(teams) for _ in range(n)]


def pairs_of(starts, tid):
    """Each base and its nearest enemy (deduplicated)."""
    out = set()
    for i in range(len(starts)):
        foes = [j for j in range(len(starts)) if tid[j] != tid[i]]
        if foes:
            j = min(foes, key=lambda q: math.dist(starts[i], starts[q]))
            out.add(tuple(sorted((i, j))))
    return sorted(out)


def measure(t, starts, tid, keep_cut=False):
    """Per neighbouring-enemy pair: frontage, lanes, water, norm, open (and
    with keep_cut, 'cut': the barrier as world points, for a debug overlay)."""
    cost, water, k = grids(t)
    cells = []
    for x, y in starts:
        r, q = t.cell(x, y)
        cells.append((r / k, q / k))
    out = measure_grid(cost, water, cells, starts, tid, keep_cut=keep_cut)
    if keep_cut:
        from companion.generation import terrain
        for p in out:
            p['cut'] = [(((q + .5) * k - t.border) * terrain.CELL, ((r + .5) * k - t.border) * terrain.CELL)
                        for r, q in p.get('cut') or ()]
    return out


def measure_grid(cost, water, cells, starts, tid, keep_cut=False):
    """measure() on ready grids: cells = each base's (row, col) on them."""
    h, w = cost.shape
    yy, xx = np.mgrid[0:h, 0:w]
    out = []
    for i, j in pairs_of(starts, tid):
        c = cost.copy()
        for s in (i, j):
            c[np.hypot(yy - cells[s][0], xx - cells[s][1]) * FLOW < YARD] = np.inf
        length, path = barrier(c, cells[i], cells[j])
        spacing = math.dist(starts[i], starts[j]) or 1.0
        if path is None:
            out.append(dict(pair=[i, j], frontage=int(OPEN_AT), lanes=None, water=None,
                            norm=round(OPEN_AT / spacing, 3), open=True))
            continue
        inside = [(r, q) for r, q in path if 0 <= r < h and 0 <= q < w]
        obst = [(r, q) for r, q in inside if cost[r, q] <= .2]
        wet = (sum(1 for p in obst if water[p] > .5) / len(obst)) if obst else 0.0
        front = min(length * FLOW, OPEN_AT)
        out.append(dict(pair=[i, j], frontage=int(round(front)), lanes=_lanes(cost, path), apart=_apart(cost, path),
                        water=round(wet, 2),
                        norm=round(front / spacing, 3), open=front >= OPEN_AT))
        if keep_cut:
            out[-1]['cut'] = [p for p in inside if cost[p] > .2]
    return out


G_BELOW, D_FROM = 250.0, 2200.0      # frontage bands: best agreement with the 40 F0 eye ratings (30/40, provisional)
LANES_APART = 700.0                  # two narrow lanes this far apart are two ways; side by side (fords touch at ~520), still one fight (owner)
PORT_REACH = 250.0                   # a port's water: the nearest water cell within this of it


def sea_pairs(t, starts, tid, ports):
    """The neighbouring-enemy pairs (pairs_of) whose two sides can meet by
    sea: each side has a port - one nearer its own bases than any other
    side's - and the two ports float on the same connected water. `ports`:
    world points of the ShipWrights. Returns a set of (i, j)."""
    if not ports:
        return set()
    from mapworkshop.mapkit.walkable import flood
    water = np.asarray(t.water, bool)
    from companion.generation.terrain import CELL as cell
    reach = int(PORT_REACH / cell) + 1
    side_ports = {}
    for x, y in ports:
        owner = min(range(len(starts)), key=lambda q: math.dist(starts[q], (x, y)))
        r0, c0 = t.cell(x, y)
        rs, cs = slice(max(0, r0 - reach), r0 + reach + 1), slice(max(0, c0 - reach), c0 + reach + 1)
        wr, wc = np.nonzero(water[rs, cs])
        if not len(wr):
            continue
        k = int(np.argmin((wr + rs.start - r0) ** 2 + (wc + cs.start - c0) ** 2))
        side_ports.setdefault(tid[owner], []).append((int(wr[k] + rs.start), int(wc[k] + cs.start)))
    bodies = {}                      # side -> list of water masks its ports float on
    for side, cells in side_ports.items():
        bodies[side] = [flood(water, [c]) for c in cells]
    out = set()
    for i, j in pairs_of(starts, tid):
        a, b = side_ports.get(tid[i]), side_ports.get(tid[j])
        if not a or not b:
            continue
        if any(mask[c] for mask in bodies[tid[i]] for c in b):
            out.add((i, j))
    return out


def classify(pairs):
    """G / M / D for a map from its pairs (the narrowest pair decides). A meat
    grinder is ONE narrow way: a narrow pair with two or more lanes at least
    LANES_APART apart (two fords far apart: a choice of where to cross - owner,
    2026-11-28: two chokes "right next to each other" is "cheating the rule")
    or one the sea joins (p['sea']: ports on both sides) counts as mixed at worst."""
    if not pairs:
        return None

    def worst(p):
        if p.get('sea') or ((p.get('lanes') or 0) >= 2 and (p.get('apart') or 0) >= LANES_APART):
            return max(p['frontage'], G_BELOW)
        return p['frontage']
    f = min(worst(p) for p in pairs)
    return 'G' if f < G_BELOW else ('M' if f < D_FROM else 'D')
