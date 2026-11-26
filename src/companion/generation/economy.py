"""What the skirmish AI needs to run an economy: FarmTemplate markers on
level ground around each base, plus Gollum's spawn points.

Why this exists: generated maps had no FarmTemplate objects at all, and the
computer players never built farms (or much of anything past a barracks).
Every working map checked carries them - measured off this install:

    map mp tournament hills (stock, 8p)  36 markers, 9 within 1,500 of each
                                         start, in rings at ~500-650,
                                         ~950-1,050 and ~1,200-1,480;
                                         never closer than 478 to each other
    Trollshaws (community, 4p)           45 markers, 11-17 per start
    The Eastfarthing hills (8p)          64 markers, 12-21 per start

Each is a plain `FarmTemplate` object owned by PlyrNeutral on a layer of
its own ("Farms"/"FarmTemplates"): the AI's base planner builds its resource
buildings on them. A marker is only useful on ground a farm can actually
stand on, so each gets a levelled pad, and the vegetation pass keeps pads
clear.

Layout is mirrored per start: candidates are expressed relative to each
start's own frame (distance, and angle from the direction to the map
centre), and in free-for-all a candidate is used only if it is valid for
every start - so every player gets the same ring of farm sites.
"""
import math
import random

import numpy as np

from mapworkshop.mapkit.blank import add_object
from mapworkshop.mapkit.sites import gollum_spawns

FARM_TEMPLATE = 'FarmTemplate'
FARM_GAP = 480.0                      # the stock minimum spacing between markers
# (inner radius, outer radius, how many) per ring, from the stock map's rings.
FARM_RINGS = ((540.0, 700.0, 3), (860.0, 1100.0, 4), (1180.0, 1460.0, 3))
PAD_FLAT, PAD_BLEND = 165.0, 300.0    # levelled radius around a marker, and where it eases out
PAD_CLEAR = 270.0                     # no trees, rocks or lairs within this of a marker


def _valid(t, starts, own, x, y, strict=True, hard=False):
    """Can base `own` have a farm marker at (x, y)? strict: the first
    choice's ground rules; not strict: relaxed for a crowded base; hard: the
    last resort for a base short of its minimum - rougher ground (its pad is
    levelled anyway) nearer roads and water."""
    ex, ey = t.extent
    inset = 320.0
    if not (inset < x < ex - inset and inset < y < ey - inset):
        return False
    d_own = math.dist((x, y), starts[own])
    others = [math.dist((x, y), s) for i, s in enumerate(starts) if i != own]
    # Closer to its own base than to any other (the stock 8-player map's rings
    # sit ~1,500 from the neighbouring base, so a stricter rule starves
    # crowded maps of farm sites), and never inside another base's yard.
    if others and (min(others) < d_own + (120 if strict else 40) or min(others) < 760):
        return False
    r, c = t.cell(x, y)
    frame = getattr(t, 'frame', None)
    if frame is not None:
        (rs, cs), d = t.window(x, y, PAD_BLEND)
        if frame[rs, cs][d < PAD_BLEND].max() > .02:
            return False              # on or against the mountain frame (terrain.build 3c)
    rock = getattr(t, 'rock', None)
    # Underground the halls are small and tunnels leave each one on several
    # sides, so a farm may stand closer to a tunnel's line (it is wide).
    if t.corridor_dist[r, c] < ((175 if strict else 90 if hard else 120) if not getattr(t, 'below', False) else 105):
        return False
    if t.water_dist[r, c] < (230 if strict else 120 if hard else 170):
        return False
    if rock is not None:
        (rs, cs), d = t.window(x, y, 150)
        if rock[rs, cs][d < 150].any():
            return False              # off the rock (underground: on the hall floor)
    (rs, cs), d = t.window(x, y, PAD_FLAT)
    patch = t.z[rs, cs][d < PAD_FLAT]
    relief = float(np.ptp(patch)) if patch.size else 999.0
    return relief < (55 if strict else 140 if hard else 95)


def wanted(minimum):
    """How many farm sites a base is given for a minimum of `minimum`: two
    more where they fit (the stock maps give about 9; the official ones a
    median of 7), at most 10."""
    return max(1, min(10, minimum + 2))


def plan(t, starts, center, symmetric, seed, rings=FARM_RINGS, gap=FARM_GAP, minimum=6):
    """Choose marker positions. Returns [(x, y, start_index), ...]. Every
    base gets wanted(minimum) where the ground allows, and at least
    `minimum` if there is any way to fit them (a last, rougher pass);
    fewer only when there isn't (the pipeline warns)."""
    total = wanted(minimum)
    # Only as many of the rings (inner first) as the total needs.
    kept, left = [], total
    for inner, outer, want in rings:
        if left <= 0:
            break
        kept.append((inner, outer, min(want, left)))
        left -= want
    rings = tuple(kept)
    rng = random.Random(seed + 501)
    frames = [math.atan2(center[1] - sy, center[0] - sx) for sx, sy in starts]

    def position(i, r, theta):
        sx, sy = starts[i]
        a = frames[i] + theta
        return sx + r * math.cos(a), sy + r * math.sin(a)

    chosen = []                       # (x, y, start)
    # The most hemmed-in bases (inner teammates, flanked by allies) choose
    # first, so the bases with open ground around them can't take theirs.
    def crowding(i):
        return min((math.dist(starts[i], q) for k, q in enumerate(starts) if k != i), default=1e9)
    by_need = sorted(range(len(starts)), key=crowding)

    def spaced(points):
        return all(math.dist(p, (cx, cy)) >= gap for p in points for cx, cy, _ in chosen) and \
            all(math.dist(a, b) >= gap for k, a in enumerate(points) for b in points[k + 1:])

    for strict in (True, False):
        for inner, outer, want in rings:
            candidates = []
            for r in np.arange(inner, outer + 1, 40.0):
                for deg in range(-180, 180, 8):
                    theta = math.radians(deg)
                    # Farms sit to the sides and rear of a base, not out in front towards the enemy.
                    score = abs(theta) / math.pi + rng.uniform(0, .35)
                    candidates.append((score, float(r), theta))
            candidates.sort(reverse=True)
            groups = [list(range(len(starts)))] if symmetric else [[i] for i in by_need]
            for group in groups:
                have = {i: sum(1 for *_, s in chosen if s == i) for i in group}
                target = {i: sum(w for *_, w in rings[:rings.index((inner, outer, want)) + 1]) for i in group}
                for _, r, theta in candidates:
                    if all(have[i] >= target[i] for i in group):
                        break
                    points = [position(i, r, theta) for i in group]
                    if not all(_valid(t, starts, i, *p, strict=strict) for i, p in zip(group, points)):
                        continue
                    if not spaced(points):
                        continue
                    for i, p in zip(group, points):
                        chosen.append((p[0], p[1], i))
                        have[i] += 1
        counts = [sum(1 for *_, s in chosen if s == i) for i in range(len(starts))]
        if min(counts) >= min(total, 8):
            break
    # Fill passes: a base still short takes the best remaining spots anywhere
    # out to the rings' edge with relaxed ground rules - and, if still under
    # its minimum, further out on rougher ground (the hard pass).
    for want, reach, hard in ((total, rings[-1][1] + 100.0, False), (minimum, rings[-1][1] + 450.0, True)):
        for i in by_need:
            have = sum(1 for *_, s in chosen if s == i)
            if have >= want:
                continue
            spots = []
            for r in np.arange(480.0, reach, 35.0):
                for deg in range(-180, 180, 6):
                    spots.append((abs(math.radians(deg)) / math.pi + rng.uniform(0, .5), float(r), math.radians(deg)))
            spots.sort(reverse=True)
            for _, r, theta in spots:
                if have >= want:
                    break
                p = position(i, r, theta)
                if _valid(t, starts, i, *p, strict=False, hard=hard) and spaced([p]):
                    chosen.append((p[0], p[1], i))
                    have += 1
    return chosen


def level_pads(t, farms):
    for x, y, _ in farms:
        t.flatten_pad(x, y, PAD_FLAT, PAD_BLEND)


def place(m, farms):
    for n, (x, y, _) in enumerate(farms, 1):
        add_object(m, FARM_TEMPLATE, x, y, angle=0.0, layer='FarmTemplates',
                   extra=[('originalOwner', 3, 'PlyrNeutral/teamPlyrNeutral'), ('uniqueID', 3, f'FarmTemplate {n}')])


def gollum_points(t, starts, center):
    """4-8 spawn points between neighbouring bases and at the centre, on dry
    walkable ground, 800-2,000 from the starts like the stock maps."""
    order = sorted(starts, key=lambda s: math.atan2(s[1] - center[1], s[0] - center[0]))
    raw = [center]
    pairs = list(zip(order, order[1:] + order[:1])) if len(order) > 2 else [(order[0], order[-1])]
    for a, b in pairs:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        raw.append((mx + (center[0] - mx) * .2, my + (center[1] - my) * .2))
    points = []
    for x, y in raw:
        best = None
        for k in range(40):
            ang, rad = k * 2.4, 25.0 * k
            px, py = x + rad * math.cos(ang), y + rad * math.sin(ang)
            r, c = t.cell(px, py)
            if t.water[r, c] or t.slope[r, c] > .5 or t.start_dist[r, c] < 800:
                continue
            best = (px, py)
            break
        if best and all(math.dist(best, p) > 400 for p in points):
            points.append(best)
    return points[:8]


def place_gollum(m, points):
    if points:
        gollum_spawns(m, points)
