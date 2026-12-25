"""Delving planner (owner 2026-12-03: 4v4 delvings were "one big open area with a bunch of random paths like a messy
web"; "really unique and intelligent delving would fix these issues").

underground._build draws a plan - halls, rooms and the tunnels between them - from its layouts. Drawn as it was, every
room stood where its dice put it and every tunnel ran straight to its end whatever lay between: with many bases the
halls ran together, rooms sat inside other halls, and tunnels crossed halls and each other until the delving was one
open floor scored with lines. This module fits that plan to the rock before it is carved:

- crowded halls: a base's hall that would run into a neighbour's is drawn narrower across and longer towards the
  middle, so a wall of rock always stands between two bases' halls (its floor, for building and farms, kept);
- rooms fit the rock that is free: a room that would sit in a hall or on another room moves aside to where there's
  room, shrinks to fit, or isn't dug at all;
- tunnels are dug through the rock, not ruled across the map: each is routed round the halls and rooms it doesn't
  serve, and where an earlier tunnel already runs its way it joins it rather than running beside it or across it -
  a branching network of galleries, as miners dig, not a web of crossing lines.

Designed geometry (a city's streets, the deep roads' processional ways, the caverns' cave chains, closed galleries)
is left as drawn. On a mirrored delving rooms are fitted only against the halls (the same for every share) and
tunnels aren't rerouted, so the shares stay true copies."""
import heapq
import math

import numpy as np
from shapely.geometry import LineString

WALL = 260.0          # rock left between two bases' halls, and about between rooms
HALL_MIN = 480.0      # a squeezed hall keeps at least this half-width across (longer outward for its floor)
ROOM_MIN = 170.0      # a room smaller than this isn't worth digging
GRID = 50.0           # the router's cell (world units)


def _centre(outline):
    xs, ys = zip(*outline)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def _radius(outline, c):
    return sum(math.dist(p, c) for p in outline) / len(outline)


def _scale(outline, c, k):
    return [(c[0] + (p[0] - c[0]) * k, c[1] + (p[1] - c[1]) * k) for p in outline]


def _shift(outline, dx, dy):
    return [(p[0] + dx, p[1] + dy) for p in outline]


def squeeze_halls(chambers, starts, center, hall_r, extent=None, team_of=None):
    """Narrow each lone base's hall across where an enemy stands close, and lengthen it outward to keep its floor
    (a team's shared cavern is fitted to its side already: team_caverns). Returns each start's half-width across
    (the rock other rooms must keep clear of)."""
    team_of = team_of or {i: i for i in range(len(starts))}
    mates = {i: sum(1 for j in team_of if team_of[j] == team_of[i]) for i in range(len(starts))}
    widths = []
    for i, s in enumerate(starts):
        if mates[i] > 1:
            widths.append(float(hall_r))
            continue
        near = min((math.dist(s, o) for j, o in enumerate(starts) if team_of[j] != team_of[i]), default=1e9)
        widths.append(float(np.clip((near - WALL) / 2, HALL_MIN, hall_r)))
    for k, (outline, kind) in enumerate(chambers):
        if kind != 'start':
            continue
        c = _centre(outline)
        i = min(range(len(starts)), key=lambda j: math.dist(c, starts[j]))
        if mates[i] > 1:
            continue
        s = starts[i]
        ang = math.atan2(s[1] - center[1], s[0] - center[0])
        ux, uy = math.cos(ang), math.sin(ang)
        # the hall's widest reach across (a rough cave's bulges count, and the wall's roughing beyond them)
        reach_ = max(abs(-(p[0] - s[0]) * uy + (p[1] - s[1]) * ux) for p in outline) + 40.0
        across = min(1.0, widths[i] / max(reach_, 1.0))
        if across > .98:
            continue
        along = min(1.35, 1 / across)
        R = max(math.dist(s, center), 1.0)
        out = []
        for p in outline:
            dx, dy = p[0] - s[0], p[1] - s[1]
            a, b = dx * ux + dy * uy, -dx * uy + dy * ux
            a *= along if a > 0 else min(1.0, .5 + across)     # longer outward; the inner end (where the halls
                                                                 # converge on the middle) pulled in
            # a fan: the gap between two bases' halls widens outward as the bases' angles part, so the hall may too
            b *= min(1.0, across * max(.6, (R + a) / R))
            q = (s[0] + a * ux - b * uy, s[1] + a * uy + b * ux)
            if extent is not None:
                q = (min(max(q[0], 200.0), extent[0] - 200.0), min(max(q[1], 200.0), extent[1] - 200.0))
            out.append(q)
        chambers[k] = (out, kind)
    return widths


def fit_rooms(chambers, starts, widths, extent, rng, mirrored, keep=('start', 'great')):
    """Move, shrink or drop rooms that would sit in a base's hall or (not mirrored) on another room.
    'cave' rooms (battle caverns, cave chains - meant to run together) are fitted only against the halls.
    Returns the kept chambers, the dropped rooms' (centre, radius) and the moved rooms' (from, to, radius)."""
    from shapely.geometry import Point as _P, Polygon as _Poly
    from shapely.ops import unary_union as _union
    hall_polys = []
    for outline, kind in chambers:
        if kind in keep:
            try:
                hall_polys.append(_Poly(outline).buffer(0))
            except Exception:
                pass
    hall_shape = _union(hall_polys) if hall_polys else None
    placed = []            # (centre, radius) of rooms kept so far (side rooms only)
    out, dropped, moves = [], [], []
    for outline, kind in chambers:
        if kind in keep:
            out.append((outline, kind))
            continue
        c = _centre(outline)
        r = _radius(outline, c)

        def room_at(p, r_):
            """The radius a room may have at p (against halls, and other rooms unless mirrored or a cave)."""
            if not (r_ < p[0] < extent[0] - r_ and r_ < p[1] < extent[1] - r_):
                return -1.0
            best = r_
            if hall_shape is not None:
                q = _P(p)
                d_ = -1.0 if hall_shape.contains(q) else hall_shape.distance(q)
                best = min(best, d_ - WALL * .5)
            if not mirrored and kind != 'cave':
                for q, rq in placed:
                    best = min(best, math.dist(p, q) - rq - WALL * .4)
            return best

        fit = room_at(c, r)
        where = c
        if fit < r * .9 and not mirrored:
            # look round for a spot nearby with more room (the room keeps its kind and outline)
            for _ in range(28):
                a, d = rng.uniform(0, math.tau), rng.uniform(.3, 1.4) * r
                p = (c[0] + d * math.cos(a), c[1] + d * math.sin(a))
                f = room_at(p, r)
                if f > fit:
                    fit, where = f, p
        if fit < ROOM_MIN:
            dropped.append((c, r))
            continue
        if where != c:
            moves.append((c, where, r))
        new = _shift(outline, where[0] - c[0], where[1] - c[1])
        if fit < r:
            new = _scale(new, where, fit / r)
        out.append((new, kind))
        if kind != 'cave':
            placed.append((where, min(r, fit)))
    return out, dropped, moves


def _astar(cost, a, b):
    """Cheapest 8-way path on the cost grid from cell a to cell b (None if cut off)."""
    H, W = cost.shape
    sq2 = math.sqrt(2)
    steps = [(-1, 0, 1), (1, 0, 1), (0, -1, 1), (0, 1, 1), (-1, -1, sq2), (-1, 1, sq2), (1, -1, sq2), (1, 1, sq2)]
    lo = float(cost[np.isfinite(cost)].min()) if np.isfinite(cost).any() else 1.0
    g = np.full(cost.shape, np.inf)
    came = np.full(cost.shape + (2,), -1, np.int32)
    g[a] = 0.0
    heap = [(0.0, a)]
    while heap:
        f, (r, c) = heapq.heappop(heap)
        if (r, c) == b:
            break
        gr = g[r, c]
        if f - lo * math.hypot(r - b[0], c - b[1]) > gr + 1e-6:
            continue
        for dr, dc, w in steps:
            nr, nc = r + dr, c + dc
            if 0 <= nr < H and 0 <= nc < W:
                step = w * .5 * (cost[r, c] + cost[nr, nc])
                if not math.isfinite(step):
                    continue
                ng = gr + step
                if ng < g[nr, nc]:
                    g[nr, nc] = ng
                    came[nr, nc] = (r, c)
                    heapq.heappush(heap, (ng + lo * math.hypot(nr - b[0], nc - b[1]), (nr, nc)))
    if not math.isfinite(g[b]):
        return None
    path = [b]
    while path[-1] != a:
        r, c = came[path[-1]]
        if r < 0:
            return None
        path.append((int(r), int(c)))
    return path[::-1]


def _astar_turns(cost, a, b, turn=3.0):
    """As _astar, but a path pays `turn` for every 45 degrees it turns: a planned gallery runs straight, turning
    seldom and squarely (0/45/90-degree runs), not a staircase."""
    H, W = cost.shape
    sq2 = math.sqrt(2)
    dirs = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
    lens = [1, sq2] * 4
    lo = float(cost[np.isfinite(cost)].min())
    g = np.full((8, H, W), np.inf)
    came = {}
    heap = []
    for d in range(8):
        g[d][a] = 0.0
        heapq.heappush(heap, (0.0, d, a))
    end = None
    while heap:
        f, d, (r, c) = heapq.heappop(heap)
        if (r, c) == b:
            end = (d, r, c)
            break
        gr = g[d, r, c]
        if f - lo * math.hypot(r - b[0], c - b[1]) > gr + 1e-6:
            continue
        for nd in (d, (d + 1) % 8, (d - 1) % 8, (d + 2) % 8, (d - 2) % 8):
            dr, dc = dirs[nd]
            nr, nc = r + dr, c + dc
            if not (0 <= nr < H and 0 <= nc < W):
                continue
            step = lens[nd] * .5 * (cost[r, c] + cost[nr, nc])
            if not math.isfinite(step):
                continue
            k = min((nd - d) % 8, (d - nd) % 8)
            ng = gr + step + turn * k
            if ng < g[nd, nr, nc]:
                g[nd, nr, nc] = ng
                came[(nd, nr, nc)] = (d, r, c)
                heapq.heappush(heap, (ng + lo * math.hypot(nr - b[0], nc - b[1]), nd, (nr, nc)))
    if end is None:
        return None
    path = []
    node = end
    while node is not None:
        path.append((node[1], node[2]))
        node = came.get(node)
        if node is not None and (node[1], node[2]) == a and g[node] == 0.0:
            path.append(a)
            break
    return path[::-1]


def route_tunnels(tunnels, routable, chambers, extent, planned, rng, distinct=(), branches=()):
    """Dig the routable tunnels through the rock: round the rooms they don't serve, joining earlier tunnels rather
    than running beside or across them. The widest (the main ways) are dug first. Returns the new tunnel list."""
    ex, ey = extent
    H, W = int(math.ceil(ey / GRID)) + 1, int(math.ceil(ex / GRID)) + 1
    gy, gx = np.mgrid[0:H, 0:W]
    px, py = gx * GRID, gy * GRID
    from PIL import Image, ImageDraw
    room_cells = []
    for outline, kind in chambers:
        img = Image.new('L', (W, H), 0)
        ImageDraw.Draw(img).polygon([(p[0] / GRID, p[1] / GRID) for p in outline], fill=255)
        room_cells.append(np.asarray(img) > 0)
    in_room = np.zeros((H, W), bool)
    for m_ in room_cells:
        in_room |= m_
    margin = 260.0
    edge = (px < margin) | (py < margin) | (px > ex - margin) | (py > ey - margin)
    dug = np.zeros((H, W), bool)               # centre lines of tunnels dug so far
    dug_near = np.full((H, W), np.inf)         # distance to them (cells), updated as we go

    def cell(p):
        return (int(np.clip(round(p[1] / GRID), 0, H - 1)), int(np.clip(round(p[0] / GRID), 0, W - 1)))

    def rooms_at(p):
        r, c = cell(p)
        return [k for k, m_ in enumerate(room_cells) if m_[r, c]]

    # the main ways first (widest first), then the side rooms' passages: each branches off the nearest way already
    # dug - a short passage to a room off the road, a dead end you may or may not look down - not a road of its own
    order = sorted([k for k in routable if k not in branches], key=lambda k: -tunnels[k][1]) +         sorted([k for k in routable if k in branches], key=lambda k: -tunnels[k][1])
    out = list(tunnels)
    for k in order:
        if tunnels[k] is None:
            continue
        line, w = tunnels[k]
        a, b = line[0], line[-1]
        if k in branches and dug.any():
            rr, cc = np.nonzero(dug)
            cb_ = cell(b)
            j = int(np.argmin((rr - cb_[0]) ** 2 + (cc - cb_[1]) ** 2))
            near_ = (float(cc[j] * GRID), float(rr[j] * GRID))
            if math.dist(near_, b) < math.dist(a, b):
                a = near_
        if math.dist(a, b) < 400:
            out[k] = ([a, b], w) if k in branches else out[k]
            continue
        ends = set(rooms_at(a)) | set(rooms_at(b))
        own = np.zeros((H, W), bool)
        for e in ends:
            own |= room_cells[e]
        half = w / 2 / GRID
        cost = np.ones((H, W))
        cost[in_room & ~own] = 7.0                        # round other halls and rooms, not through them
        cost[own] = .8
        beside = (dug_near > .6) & (dug_near < half + 4.5)
        cost[beside & ~own] = np.maximum(cost[beside & ~own], 8.0)   # never alongside another gallery...
        cost[dug_near <= .6] = 8.0 if k in distinct else .45     # ...but along it, sharing the way (a way between
                                                                  # neighbours keeps to itself: a second lane)
        cost[edge & ~own] = np.inf
        ca, cb = cell(a), cell(b)
        cost[ca] = cost[cb] = 1.0
        path = _astar_turns(cost, ca, cb) if planned else _astar(cost, ca, cb)
        if path is None:
            continue
        # a way that would only run along galleries already dug and through other rooms adds nothing: not dug
        fresh = sum(1 for r_, c_ in path if dug_near[r_, c_] > .6 + half and not in_room[r_, c_])
        if fresh * GRID < 250 and k != order[0] and k not in distinct:
            out[k] = None
            continue
        world = [(c_ * GRID, r_ * GRID) for r_, c_ in path]
        if planned:
            # the corners only: straight runs between them
            corners = [world[0]]
            for j in range(1, len(world) - 1):
                d0 = (path[j][0] - path[j - 1][0], path[j][1] - path[j - 1][1])
                d1 = (path[j + 1][0] - path[j][0], path[j + 1][1] - path[j][1])
                if d0 != d1:
                    corners.append(world[j])
            corners.append(world[-1])
            new = corners
            new[0], new[-1] = a, b
            out[k] = (new, w)
            for r_, c_ in path:
                dug[r_, c_] = True
            dug_near = _dist_cells(dug)
            continue
        world[0], world[-1] = a, b
        ls = LineString(world).simplify(GRID * .9)
        new = list(ls.coords)
        if not planned:
            # a dug way wanders between its turns (a slow sideways meander, fading out at its ends) - not ruled
            from companion.generation.terrain import chaikin, resample
            from mapworkshop.mapkit.earth import gradient_noise
            pts_ = resample(new, 60.0)
            if len(pts_) > 3:
                arr = np.asarray(pts_)
                seg = np.diff(arr, axis=0)
                along = np.concatenate([[0.0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))])
                tang = np.gradient(arr, axis=0)
                tang /= np.maximum(np.hypot(tang[:, 0], tang[:, 1]), 1e-6)[:, None]
                normal = np.stack([-tang[:, 1], tang[:, 0]], axis=1)
                amp = rng.uniform(60, 130) * min(1.0, along[-1] / 900)
                off = amp * gradient_noise(along, np.full_like(along, .5), rng.uniform(380, 700), rng.randrange(1 << 30))
                taper = np.minimum(1, np.minimum(along, along[-1] - along) / 220.0)
                arr = arr + normal * (off * taper)[:, None]
                pts_ = [tuple(p) for p in arr]
            new = chaikin(pts_[::2] + [pts_[-1]], 2)
            new[0], new[-1] = a, b
        out[k] = (new, w)
        for r_, c_ in path:
            dug[r_, c_] = True
        # distance to dug centre lines (cells) - small grid, brute force by dilation rings
        dug_near = _dist_cells(dug)
    return out


def _dist_cells(mask):
    from mapworkshop.mapkit.relief import distance_to
    return distance_to(mask)


def drop_dead_ends(tunnels, chambers, dropped):
    """A tunnel whose end lay in a room that wasn't dug (and in no room that was) leads nowhere: None in its place,
    so the indices of the rest hold."""
    from PIL import Image, ImageDraw     # noqa: F401  (kept rooms tested by polygon below)
    from shapely.geometry import Point, Polygon
    kept = []
    for outline, _ in chambers:
        try:
            kept.append(Polygon(outline).buffer(30))
        except Exception:
            pass
    out = []
    for tn in tunnels:
        if tn is None:
            out.append(None)
            continue
        line = tn[0]
        dead = False
        for e in (line[0], line[-1]):
            if any(math.dist(e, c) < r * .8 for c, r in dropped) and not any(pg.contains(Point(e)) for pg in kept):
                dead = True
        out.append(None if dead else tn)
    return out


HALL_STYLES = ('round', 'long', 'lobed', 'twin', 'pillared')
HALL_ODDS = (.3, .24, .14, .14, .18)


def base_hall(si, r, rng, wobble, center, blob):
    """A base's own cavern, by chance (owner 2026-12-03: "more variation in the caverns the bases are in... they all
    look the same"): a round hall; a long hall turned any way; a hall with one or two lobes off it; twin caverns run
    together; or a hall with rock pillars standing in it. Every direction is taken from the base's way to the middle,
    so a mirrored map's bases, drawn with the same dice, get the same hall turned to each. The base's own floor (its
    fortress and the first farms, ~450 round it) is always open.
    Returns (outlines, pillars as (x, y, radius), style)."""
    inward = math.atan2(center[1] - si[1], center[0] - si[0])
    style = rng.choices(HALL_STYLES, weights=HALL_ODDS)[0]
    at = lambda a, d: (si[0] + d * math.cos(inward + a), si[1] + d * math.sin(inward + a))     # noqa: E731
    pillars = []
    if style == 'round':
        return [blob(si, r, rng, wobble)], pillars, style
    if style == 'long':
        # stretched along a line turned from the way in: area kept about the same
        turn = rng.uniform(-math.pi / 2, math.pi / 2)
        k = rng.uniform(1.35, 1.8)
        out = blob(si, r, rng, wobble * .8)
        ca, sa = math.cos(inward + turn), math.sin(inward + turn)
        res = []
        for p in out:
            dx, dy = p[0] - si[0], p[1] - si[1]
            a, b = dx * ca + dy * sa, -dx * sa + dy * ca
            a, b = a * k ** .5, b / k ** .5
            res.append((si[0] + a * ca - b * sa, si[1] + a * sa + b * ca))
        return [res], pillars, style
    if style == 'lobed':
        main = blob(si, r * rng.uniform(.8, .9), rng, wobble)
        outs = [main]
        for _ in range(rng.choice((1, 1, 2))):
            a = rng.uniform(-math.pi, math.pi)
            if abs(math.remainder(a, math.tau)) < .6:
                a += math.pi * rng.choice((-.4, .4))           # not straight towards the middle (the way in is there)
            outs.append(blob(at(a, r * rng.uniform(.72, .9)), r * rng.uniform(.42, .58), rng, wobble * 1.2))
        return outs, pillars, style
    if style == 'twin':
        a = rng.uniform(-math.pi, math.pi)
        d = r * rng.uniform(.32, .42)
        rr = r * rng.uniform(.74, .82)
        return [blob(at(a, d), rr, rng, wobble), blob(at(a + math.pi, d * rng.uniform(.8, 1.1)), rr * rng.uniform(.85, 1.0),
                                                      rng, wobble)], pillars, style
    # pillared: a round hall with rock left standing in its outer part
    out = [blob(si, r * 1.04, rng, wobble)]
    count = rng.randint(3, 6)
    phase = rng.uniform(0, math.tau)
    for j in range(count):
        a = phase + j / count * math.tau + rng.uniform(-.25, .25)
        pillars.append(at(a, r * rng.uniform(.66, .8)) + (rng.uniform(45, 85),))
    return out, pillars, style


def follow_moves(tunnels, moves):
    """A tunnel that ended in a room moved aside ends in it where it now stands."""
    out = []
    for tn in tunnels:
        if tn is None:
            out.append(None)
            continue
        line, w = tn
        line = list(line)
        for j in (0, -1):
            for frm, to, r in moves:
                if math.dist(line[j], frm) < r * .6:
                    line[j] = (line[j][0] + to[0] - frm[0], line[j][1] + to[1] - frm[1])
                    break
        out.append((line, w))
    return out


def alcoves(chambers, starts, center, widths, hall_r, extent, blob, rng, team_of=None):
    """A hall squeezed by close neighbours (widths[i] well under hall_r) loses the floor its farms stand on: dig one
    or two alcoves off it into the rock behind and to the sides, where the gap between halls widens - each kept a
    wall's width from every other base's hall and the great hall. Rooms are added as part of the base's hall."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    halls = {}
    for outline, kind in chambers:
        if kind in ('start', 'great'):
            c = _centre(outline)
            i = min(range(len(starts)), key=lambda j: math.dist(c, starts[j])) if kind == 'start' else -1
            try:
                halls.setdefault(i, []).append(Polygon(outline).buffer(0))
            except Exception:
                pass
    merged = {i: unary_union(p) for i, p in halls.items()}
    added = []
    team_of = team_of or {i: i for i in range(len(starts))}
    for i, s in enumerate(starts):
        if widths[i] > hall_r * .85 or sum(1 for j in team_of if team_of[j] == team_of[i]) > 1:
            continue
        others = [g for j, g in merged.items() if j != i]
        inward = math.atan2(center[1] - s[1], center[0] - s[0])
        want = 2 if widths[i] < hall_r * .7 else 1
        side = rng.choice((-1, 1))
        for deg in (125, 150, 100, 170):
            if want <= 0:
                break
            for sgn in (side, -side):
                if want <= 0:
                    break
                a = inward + sgn * math.radians(deg + rng.uniform(-10, 10))
                d = widths[i] * rng.uniform(.95, 1.15)
                rr = rng.uniform(320, 400)
                c = (s[0] + d * math.cos(a), s[1] + d * math.sin(a))
                if not (rr + 200 < c[0] < extent[0] - rr - 200 and rr + 200 < c[1] < extent[1] - rr - 200):
                    continue
                outline = blob(c, rr, rng, .22)
                pg = Polygon(outline).buffer(0)
                if any(pg.distance(g) < WALL * .8 for g in others):
                    continue
                added.append((outline, 'start'))
                merged[i] = unary_union([merged.get(i, pg), pg])
                want -= 1
    chambers.extend(added)
    return len(added)


def team_groups(teams, n):
    """The bases of each team, in start order (no teams: every base alone)."""
    if not teams:
        return [[i] for i in range(n)]
    out, k = [], 0
    for size in teams:
        out.append(list(range(k, k + size)))
        k += size
    return out


def _outline_of(geom, step=40.0):
    """The outer ring of a (multi)polygon's largest part, as a point list every `step`."""
    from companion.generation.terrain import resample
    if geom.is_empty:
        return None
    if geom.geom_type == 'MultiPolygon':
        geom = max(geom.geoms, key=lambda g: g.area)
    pts = list(geom.exterior.coords)
    return resample(pts, step)[:-1]


def _cell(starts, i, whole):
    """The ground nearer to base i than to any other: `whole` cut along the midline to each. (shapely's voronoi_diagram
    lost a base's cell at some coordinates, so its team's cavern was dug without it and the fortress stood in solid
    rock, 2026-12-25.)"""
    from shapely.geometry import Polygon
    x0, y0 = starts[i]
    for j, (x1, y1) in enumerate(starts):
        d = math.dist((x0, y0), (x1, y1))
        if j == i or d < 1:
            continue
        ux, uy, far = (x1 - x0) / d, (y1 - y0) / d, 40000.0
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        near = [(mx - uy * far, my + ux * far), (mx + uy * far, my - ux * far),
                (mx + uy * far - ux * far, my - ux * far - uy * far), (mx - uy * far - ux * far, my + ux * far - uy * far)]
        whole = whole.intersection(Polygon(near))
    return whole


def team_caverns(chambers, tunnels, starts, groups, center, hall_r, planned, rng, extent, solid, great=0.0):
    """Each team of two or more holds one great cavern on its side (owner 2026-12-03: "for underground teams i would
    expect to see one big cavern on each side holding each team"), in place of a hall apiece: in a dwarf delving a
    planned hall laid along the team's line of bases - straight walls, square ends, now and then an apse behind or a
    row of piers between the bases; in goblin and natural delvings one rough cavern swelling round each base. Each is
    kept within its own side (the bases' Voronoi cells, a wall's half-width in from the line between enemies).
    Tunnels lying wholly inside a team's cavern (its own links between teammates) go. Returns the tunnel list (None
    for those taken out, so indices hold)."""
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import unary_union
    multi = [g for g in groups if len(g) > 1]
    if not multi:
        return tunnels
    ex, ey = extent
    box = Polygon([(0, 0), (ex, 0), (ex, ey), (0, ey)])
    cell_of = [_cell(starts, i, box.buffer(2000)) for i in range(len(starts))]
    team_set = {i for g in multi for i in g}
    # the halls drawn for these bases go (and the pillars standing in them)
    keep = []
    for outline, kind in chambers:
        if kind == 'start':
            c = _centre(outline)
            i = min(range(len(starts)), key=lambda j: math.dist(c, starts[j]))
            if i in team_set:
                continue
        keep.append((outline, kind))
    chambers[:] = keep
    solid[:] = [p for p in solid if min(range(len(starts)), key=lambda j: math.dist(p[:2], starts[j])) not in team_set]
    margin = box.buffer(-260)
    caverns = []
    for g in multi:
        ang = [math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]) for i in g]
        mean = math.atan2(sum(math.sin(a) for a in ang), sum(math.cos(a) for a in ang))
        order = sorted(g, key=lambda i: math.remainder(ang[g.index(i)] - mean, math.tau))
        path = [starts[i] for i in order]
        r = hall_r * rng.uniform(.74, .82)
        side = unary_union([cell_of[i].buffer(2.0) for i in g]).buffer(-2.0 - WALL * .7, join_style=2)
        if planned:
            shape = LineString(path).buffer(r, cap_style=3, join_style=2, mitre_limit=2.5)
            style = rng.choices(('nave', 'apse', 'piers'), weights=(.4, .3, .3))[0]
            out_ang = mean
            if style == 'apse':
                # a square-ended bay behind the middle of the hall (towards the rock at the map's edge)
                mid = path[len(path) // 2] if len(path) % 2 else ((path[len(path) // 2 - 1][0] + path[len(path) // 2][0]) / 2,
                                                                (path[len(path) // 2 - 1][1] + path[len(path) // 2][1]) / 2)
                back = (mid[0] + r * .95 * math.cos(out_ang), mid[1] + r * .95 * math.sin(out_ang))
                bay = LineString([mid, back]).buffer(r * .5, cap_style=3, join_style=2)
                shape = shape.union(bay)
            elif style == 'piers':
                # piers of living rock between the bases, in pairs across the hall: aisles, not one bare floor
                for a_, b_ in zip(path, path[1:]):
                    m_ = ((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2)
                    dx, dy = b_[0] - a_[0], b_[1] - a_[1]
                    L = math.hypot(dx, dy) or 1.0
                    nx, ny = -dy / L, dx / L
                    for sgn in (-1, 1):
                        solid.append((m_[0] + sgn * nx * r * .55, m_[1] + sgn * ny * r * .55, rng.uniform(70, 95)))
        else:
            from companion.generation.underground import _blob
            parts = [Polygon(_blob(p, r * rng.uniform(.9, 1.05), rng, .22, raw=True)).buffer(0) for p in path]
            for a_, b_ in zip(path, path[1:]):
                m_ = ((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2)
                parts.append(Polygon(_blob(m_, r * rng.uniform(.7, .9), rng, .3, raw=True)).buffer(0))
            shape = unary_union(parts)
        # a bay behind every base, dug outward into the rock at the hall's back: its own ground for farms (a dwarf
        # hall's are square transepts, a cave's rough pockets)
        bays = []
        for p in path:
            o = math.atan2(p[1] - center[1], p[0] - center[0]) + rng.uniform(-.25, .25)
            ln = r * rng.uniform(.9, 1.25)
            tip = (p[0] + ln * math.cos(o), p[1] + ln * math.sin(o))
            if planned:
                bays.append(LineString([p, tip]).buffer(r * rng.uniform(.5, .62), cap_style=3, join_style=2))
            else:
                from companion.generation.underground import _blob
                bays.append(Polygon(_blob(tip, r * rng.uniform(.5, .65), rng, .3, raw=True)).buffer(0))
        shape = unary_union([shape] + bays)
        shape = shape.intersection(side).intersection(margin)
        shape = shape.difference(Point(center).buffer(great + WALL, 8))       # a wall's width from the great hall
        outline = _outline_of(shape)
        if outline:
            chambers.append((outline, 'start'))
            caverns.append((set(g), Polygon(outline).buffer(60)))
    out = []
    for tn in tunnels:
        if tn is None:
            out.append(None)
            continue
        a, b = Point(tn[0][0]), Point(tn[0][-1])
        inside = any(pg.contains(a) and pg.contains(b) for _, pg in caverns)
        out.append(None if inside else tn)
    # a team's main ways to the middle: one or two (from its middle bases), not one from every base
    for g in multi:
        spokes = [k for k, tn in enumerate(out) if tn is not None and math.dist(tn[0][-1], center) < 60
                  and any(math.dist(tn[0][0], starts[i]) < 60 for i in g)]
        if len(spokes) <= 1:
            continue
        mid = (sum(starts[i][0] for i in g) / len(g), sum(starts[i][1] for i in g) / len(g))
        spokes.sort(key=lambda k: math.dist(out[k][0][0], mid))
        keep_n = 2 if len(g) >= 3 or rng.random() < .5 else 1
        if keep_n == 2 and len(spokes) >= 3:
            spokes = [spokes[0]] + sorted(spokes[1:], key=lambda k: -math.dist(out[k][0][0], out[spokes[0]][0][0]))
            # the second way from the far end of the hall, so the two don't run side by side
        for k in spokes[keep_n:]:
            out[k] = None
    return out


DOORS_APART = 1000.0   # a team cavern's ways out all within this of each other are one way out (flowmeasure: one lane)


def back_doors(out, chambers, starts, groups):
    """A team cavern whose every way out leaves from one corner gets a back door (roadmap P1.U1: a 2v2 rift's team
    held its whole cavern through two tunnels side by side - a meat grinder; local/scratch/rift_cut.py, seed 8004):
    from the base farthest from those ways, a tunnel to the nearest open ground on its own side that is well away
    from them. Run on the routed tunnels (a side room's passage is re-dug off the nearest way). Own dice, so maps that
    need none are unchanged."""
    import random
    from shapely.geometry import LineString, Point, Polygon
    from companion.generation.underground import _wander
    halls = [Polygon(o).buffer(60) for o, kind in chambers if kind == 'start' and len(o) >= 3]
    for g in groups:
        if len(g) < 2:
            continue
        own = [h for h in halls if sum(h.contains(Point(starts[i])) for i in g) >= 2]
        if not own or own[0].geom_type != 'Polygon':
            continue
        pg = own[0]
        ring = pg.exterior
        exits, width = [], None
        for tn in out:
            if tn is None or len(tn[0]) < 2:
                continue
            line = LineString(tn[0])
            if not line.intersects(ring) or pg.contains(line):
                continue
            cut = line.intersection(ring)
            exits += [(q.x, q.y) for q in getattr(cut, 'geoms', [cut]) if q.geom_type == 'Point']
            width = max(width or 0, tn[1])
        if not exits or max(math.dist(a, b) for a in exits for b in exits) >= DOORS_APART:
            continue
        foes = [s for i, s in enumerate(starts) if i not in g]
        targets = [p for tn in out if tn is not None for p in tn[0]]
        targets += [_centre(o) for o, kind in chambers if kind != 'start']
        targets = [p for p in targets if not pg.contains(Point(p)) and min(math.dist(p, e) for e in exits) >= DOORS_APART
                   and all(math.dist(p, f) > 900 for f in foes)]
        if not targets:
            continue
        base = max(g, key=lambda i: min(math.dist(starts[i], e) for e in exits))
        to = min(targets, key=lambda p: math.dist(p, starts[base]))
        rng = random.Random(int(starts[base][0] * 7 + starts[base][1] * 13))
        out.append((_wander(starts[base], to, rng, 160.0), width))


DOOR_CLEAR = 950.0      # a second door keeps this far from the way it is second to (DOORS_APART, middle to middle)
DOOR_ROCK = 3000.0      # ...and is dug through at most this much rock
DOOR_LONG = 3.0         # ...on a way round at most this much longer than the straight line


def lone_bases(teams):
    """A lone player facing bigger teams keeps one door: it's what makes their ground worth holding (the rule a lone
    player's pocket has above ground, terrain._second_ways)."""
    if not teams or len(set(teams)) < 2 or max(teams) < 3:
        return set()
    return {g[0] for g in team_groups(teams, sum(teams)) if len(g) == 1}


def second_doors(t, pairs, starts, teams, center, wander, seed, dug=()):
    """Two neighbouring enemies who meet through one way only (flowmeasure.single_way) get a second one, well clear of
    the first: 162 of 1,092 such pairs underground had a single way in the 0.9.9.9 stress test, a gate or a tunnel mouth
    both armies had to use. Read from the finished rock, because it's what is cut after the plan - a chasm across a
    passage, a lake, a side room walled off - that leaves one way of the three planned (`pairs`: ways()). The cheapest way round goes
    through rooms and passages already there and digs only what's missing; it never crosses water or the wall that
    keeps a descent's sides apart. Where the bases stand on a turned pattern every share gets its copy.
    Returns the lines to dig (underground.build plans the delving again with them), none where nothing is wrong."""
    import random
    from companion.generation import flowmeasure
    from companion.generation.terrain import CELL
    from companion.generation.underground import _wander
    C = flowmeasure.FLOW
    cost, water, k = flowmeasure.grids(t)
    h, w = cost.shape
    lone = lone_bases(teams)
    cells = [(r / k, c / k) for r, c in (t.cell(px, py) for px, py in starts)]

    def world(r, c):
        return ((c + .5) * k - t.border) * CELL, ((r + .5) * k - t.border) * CELL
    yy, xx = np.mgrid[0:h, 0:w]
    rim = t.border / k
    edge = np.minimum(np.minimum(xx, w - 1 - xx), np.minimum(yy, h - 1 - yy)) - rim
    keep = getattr(t, 'spine', None)
    wall = flowmeasure._pool(keep.astype(float), k) > .1 if keep is not None else np.zeros(cost.shape, bool)
    rng = random.Random(seed + 9460 + len(dug))
    new, cuts = [], []
    for p in pairs:
        i, j = p['pair']
        if not flowmeasure.single_way(p) or not p.get('cut') or {i, j} & lone:
            continue
        way = [q for q in p['cut'] if cost[q] > .2]
        mid = (sum(r for r, _ in way) / max(1, len(way)), sum(c for _, c in way) / max(1, len(way)))
        if not way or any(math.dist(mid, m) * C < DOOR_CLEAR for m in cuts):
            continue                                   # the same way in as a pair given its door already
        cuts.append(mid)
        shut = np.zeros(cost.shape, bool)
        for r, c in way:                               # the way in, and all round it
            shut |= np.hypot(yy - r, xx - c) * C < DOOR_CLEAR
        for q in (i, j):
            shut &= np.hypot(yy - cells[q][0], xx - cells[q][1]) * C > flowmeasure.YARD
        rock = cost <= .75
        step = np.where(rock, 5.0, 1.0)
        for q in range(len(cells)):                    # not through another base's yard
            if q not in (i, j):
                step[np.hypot(yy - cells[q][0], xx - cells[q][1]) * C < 450] += 6.0
        step[shut | wall | (rock & ((edge * C < 400) | (water > .3)))] = np.inf
        path = _astar(step, *(tuple(int(v) for v in cells[q]) for q in (i, j)))
        if path is None or len(path) * C > DOOR_LONG * math.dist(starts[i], starts[j]) + 1500:
            continue
        solid = [bool(rock[q]) for q in path]
        if sum(solid) * C > DOOR_ROCK:
            continue
        e = 0
        while e < len(path):                           # each stretch of rock on the way: a passage, floor to floor
            f = e
            while f < len(path) and solid[f]:
                f += 1
            if f > e:
                pts = [world(*q) for q in [path[max(0, e - 2)]] + path[e:f][2:-2:5] + [path[min(len(path) - 1, f + 1)]]]
                new.append(_wander(pts[0], pts[-1], rng, wander * .5) if len(pts) == 2 else _smooth(pts))
            e = f + 1
    out = []
    for line in new:
        for ang in _turns(starts, center):
            ca, sa = math.cos(ang), math.sin(ang)
            out.append([(center[0] + (px - center[0]) * ca - (py - center[1]) * sa,
                         center[1] + (px - center[0]) * sa + (py - center[1]) * ca) for px, py in line])
    return out


def ways(t, starts, teams):
    """The ways between neighbouring enemies in a finished delving (flowmeasure's pairs, each with its cut)."""
    from companion.generation import flowmeasure
    cost, water, k = flowmeasure.grids(t)
    cells = [(r / k, c / k) for r, c in (t.cell(px, py) for px, py in starts)]
    return flowmeasure.measure_grid(cost, water, cells, starts, flowmeasure.team_ids(len(starts), teams), keep_cut=True)


def single_ways(pairs, teams):
    """How many pairs of neighbouring enemies have one way only between them."""
    from companion.generation import flowmeasure
    lone = lone_bases(teams)
    return sum(flowmeasure.single_way(p) and not set(p['pair']) & lone for p in pairs)


def _smooth(pts):
    from companion.generation.underground import chaikin
    return chaikin(pts, 2)


def _turns(starts, center):
    """The turns about the middle that carry every base onto a base (0 always; more on a Mirror ring)."""
    out = [0.0]
    a0 = math.atan2(starts[0][1] - center[1], starts[0][0] - center[0])
    for s in starts[1:]:
        ang = math.atan2(s[1] - center[1], s[0] - center[0]) - a0
        ca, sa = math.cos(ang), math.sin(ang)
        if all(min(math.dist((center[0] + (x - center[0]) * ca - (y - center[1]) * sa,
                              center[1] + (x - center[0]) * sa + (y - center[1]) * ca), q) for q in starts) < 40
               for x, y in starts):
            out.append(ang)
    return out
