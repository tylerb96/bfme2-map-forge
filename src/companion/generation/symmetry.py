"""Start-position layouts. FFA: N-fold rotational. Team: mirrored pairs."""
import math

import numpy as np


def rotational_positions(center, radius, count, start_angle=-math.pi / 2):
    """FFA: `count` positions evenly spaced on a circle around `center`."""
    cx, cy = center
    return [
        (cx + radius * math.cos(start_angle + 2 * math.pi * i / count),
         cy + radius * math.sin(start_angle + 2 * math.pi * i / count))
        for i in range(count)
    ]


def mirrored_positions(center, radius, teams, start_angle=-math.pi / 2):
    """Team: `teams` clusters evenly spaced on a circle (one per team), each
    cluster's own players stacked tightly together so the team starts
    adjacent rather than opposite each other. `teams` is a list of player
    counts, one per team, e.g. [2, 2] for 2v2."""
    cx, cy = center
    n = len(teams)
    positions = []
    # Teammates stand side by side along the start circle, about as far apart
    # as on the stock team maps (~900-1,200): close enough to help each other,
    # far enough that each has its own ring of farm ground for the AI.
    spread = min(max(radius * .5, 900.0), 1200.0) * (1.32 if max(teams) >= 3 else 1.0)
    # Each team's sector of the ring: equal for equal teams; for uneven
    # teams (1v6, 3v5) in proportion to its size, or the big team is packed
    # into the small team's share - bases ~700 apart with no farm ground.
    if len(set(teams)) > 1:
        weight = [size ** .85 for size in teams]
        sectors = [2 * math.pi * w / sum(weight) for w in weight]
        mids = [start_angle + sum(sectors[:t]) + sectors[t] / 2 - sectors[0] / 2 for t in range(n)]
    else:
        sectors = [2 * math.pi / n] * n
        mids = [start_angle + 2 * math.pi * t / n for t in range(n)]
    for t, size in enumerate(teams):
        base_angle = mids[t]
        step = spread / radius
        # Never let one team's wing reach into the next team's sector.
        step = min(step, sectors[t] * .7 / max(1, size - 1)) if size > 1 else step
        mid = (size - 1) / 2
        for i in range(size):
            a = base_angle + (i - mid) * step
            # Inner teammates step towards the centre (a shallow V): flanked
            # by allies on both sides and the map's rim behind, they need the
            # extra room for their farms.
            inner = 1 - abs(i - mid) / mid if mid else 0.0
            r = radius * (1 - .16 * inner)
            positions.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return positions


def stretch(starts, teams, center, scale):
    """A layout drawn on a square stretched onto a rectangle (`scale` = the
    x and y factors): each team's middle moves with the stretch and its
    bases keep their places round it, so teammates stay as far apart as on
    a square map (a free-for-all base is its own team)."""
    cx, cy = center
    sx, sy = scale
    groups, k = [], 0
    for size in (teams or [1] * len(starts)):
        groups.append(list(range(k, k + size)))
        k += size
    out = list(starts)
    for g in groups:
        mx = sum(starts[i][0] for i in g) / len(g)
        my = sum(starts[i][1] for i in g) / len(g)
        dx, dy = cx + (mx - cx) * sx - mx, cy + (my - cy) * sy - my
        for i in g:
            out[i] = (starts[i][0] + dx, starts[i][1] + dy)
    return out


def mirror_fold(xs, ys, center, count, start_angle=-math.pi / 2):
    """Kaleidoscope fold for `count`-player FFA terrain: every point maps into
    one half-wedge, mirrored across each start's ray and each gap's bisector.
    Unlike a plain modulo fold (which leaves a visible seam where each wedge
    meets the next), mirroring is continuous, so noise sampled
    through it has no seams - and each player's wedge is exactly the same
    ground, reflected, so no start gets better terrain than another."""
    import numpy as np
    cx, cy = center
    dx, dy = xs - cx, ys - cy
    radius = np.hypot(dx, dy)
    wedge = 2 * math.pi / count
    rel = np.mod(np.arctan2(dy, dx) - start_angle, wedge)
    folded = np.minimum(rel, wedge - rel) + start_angle
    return cx + radius * np.cos(folded), cy + radius * np.sin(folded)


def scatter(starts, center, extent, loose, rng, min_gap=2300.0, strength=1.0):
    """The bases moved off their regular layout by `loose` (0 = untouched, 1 =
    as irregular as a map allows): each turned round the centre by up to most
    of the gap to its neighbours and pushed in or out by up to ~30%, and the
    whole layout shifted off-centre a little. Every base keeps `min_gap` from
    the others (or as much as the regular layout had, for teammates) and
    room for its farm rings inside the map; if a draw breaks that, the
    scatter is redrawn a little gentler."""
    if loose <= 0 or len(starts) < 2:
        return list(starts)
    ex, ey = extent
    cx, cy = center
    n = len(starts)
    gap = min(min_gap, .92 * min(math.dist(a, b) for i, a in enumerate(starts) for b in starts[i + 1:]))
    # A base's level ground and first farm ring stay inside the map - as far
    # in as the regular layout already has them, or 1,300.
    margin = min(1300.0, .97 * min(min(x, ex - x, y, ey - y) for x, y in starts))
    k = loose * strength
    for attempt in range(40):
        # The whole layout off-centre, then each base in turn, redrawn until
        # it keeps its distance from the ones already moved. A loose layout
        # (Wild) goes well off the ring - in and out by up to ~55% and the
        # whole of it shifted; a failed draw tries again a little gentler
        # (never straight back to the perfect ring).
        wild = k * k
        ox = rng.uniform(-1, 1) * (k * .07 + wild * .08) * ex
        oy = rng.uniform(-1, 1) * (k * .07 + wild * .08) * ey
        moved = []
        for sx, sy in starts:
            for _ in range(40):
                a = math.atan2(sy - cy, sx - cx) + rng.uniform(-1, 1) * k * .85 * math.pi / max(n, 2)
                r = math.dist((sx, sy), center) * (1 + rng.uniform(-1, 1) * (k * .3 + wild * .25))
                p = (cx + ox + r * math.cos(a), cy + oy + r * math.sin(a))
                if margin <= p[0] <= ex - margin and margin <= p[1] <= ey - margin and                         all(math.dist(p, q) >= gap for q in moved):
                    moved.append(p)
                    break
            else:
                break
        if len(moved) == n:
            return moved
        k *= .93
    return list(starts)


def scatter_teams(starts, teams, center, extent, loose, rng, min_gap=2300.0):
    """scatter() for team games: each team's arc is turned and shifted as a
    whole, then every base nudged on its own (up to ~300 at 0), so the
    layout loosens however Fortress positions is set while teammates keep
    most of their spacing (their farm rings need it). A draw that breaks the
    map's margin or crowds two bases is redrawn a little gentler each time,
    so a big team (a 4v4's arcs) still moves instead of staying exact."""
    if loose <= 0:
        return list(starts)
    cx, cy = center
    ex, ey = extent
    groups, i = [], 0
    for size in teams:
        groups.append(list(range(i, i + size)))
        i += size
    hubs = [(sum(starts[j][0] for j in g) / len(g), sum(starts[j][1] for j in g) / len(g)) for g in groups]
    closest = min(math.dist(a, b) for k, a in enumerate(starts) for b in starts[k + 1:])
    mates = {j: min((math.dist(starts[j], starts[q]) for q in g if q != j), default=None) for g in groups for j in g}
    margin = min(1300.0, .97 * min(min(x, ex - x, y, ey - y) for x, y in starts))
    for attempt in range(80):
        k = loose * (1 - attempt / 90)                 # gentler each time round
        new_hubs = scatter(hubs, center, extent, k, rng, min_gap=min_gap)
        out = list(starts)
        for g, (hx, hy), (nx, ny) in zip(groups, hubs, new_hubs):
            turn = math.atan2(ny - cy, nx - cx) - math.atan2(hy - cy, hx - cx)
            ct, st = math.cos(turn), math.sin(turn)
            for j in g:
                dx, dy = starts[j][0] - hx, starts[j][1] - hy
                a = rng.uniform(0, 2 * math.pi)
                wiggle = rng.uniform(0, 1) * k * 300.0
                out[j] = (nx + dx * ct - dy * st + wiggle * math.cos(a), ny + dx * st + dy * ct + wiggle * math.sin(a))
        inside = all(margin <= x <= ex - margin and margin <= y <= ey - margin for x, y in out)
        apart = min(math.dist(a, b) for k_, a in enumerate(out) for b in out[k_ + 1:]) >= closest * .9
        spaced = all(mates[j] is None or min(math.dist(out[j], out[q]) for g in groups if j in g for q in g if q != j)
                     >= mates[j] * .8 for j in range(len(out)))
        if inside and apart and spaced:
            return out
    return list(starts)


def even_out(starts, extent, strength, min_gap=2300.0, iterations=12, grid=64):
    """Nudge scattered bases so each one's own ground - the part of the map
    nearer to it than to any other base - is about the same size, without
    putting them back on a ring: a few Lloyd steps (each base a share of the
    way towards the middle of its own ground), scaled by `strength` (0..1),
    keeping every base `min_gap` apart and its farm room inside the map.
    Balanced maps no longer copy the land, so their fairness starts here;
    the balance check then measures the real (walkable) shares."""
    n = len(starts)
    if strength <= 0 or n < 2:
        return list(starts)
    ex, ey = extent
    ys, xs = np.mgrid[0:grid, 0:grid]
    px, py = (xs + .5) / grid * ex, (ys + .5) / grid * ey
    pts = np.array(starts, float)
    margin = min(1300.0, .97 * min(min(x, ex - x, y, ey - y) for x, y in starts))
    gap = min(min_gap, .92 * min(math.dist(a, b) for i, a in enumerate(starts) for b in starts[i + 1:]))
    for _ in range(iterations):
        d = (px[None] - pts[:, 0, None, None]) ** 2 + (py[None] - pts[:, 1, None, None]) ** 2
        own = d.argmin(axis=0)
        areas = np.bincount(own.ravel(), minlength=n) / own.size
        if areas.min() > 0 and areas.max() / areas.min() < 1.08:
            break
        for i in range(n):
            mine = own == i
            if not mine.any():
                continue
            cand = pts[i] + .5 * strength * (np.array([px[mine].mean(), py[mine].mean()]) - pts[i])
            if margin <= cand[0] <= ex - margin and margin <= cand[1] <= ey - margin and \
                    all(math.dist(cand, pts[j]) >= gap for j in range(n) if j != i):
                pts[i] = cand
    return [(float(x), float(y)) for x, y in pts]
