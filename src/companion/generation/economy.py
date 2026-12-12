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
PAD_FLAT, PAD_BLEND = 165.0, 300.0    # the ground round a marker judged for a farm: its broad lie, and the frame
# The farm itself: the game builds only where its footprint (a 56 x 75 box, ini FarmInterface; any turn: within
# FOOT of the marker) rises and falls no more than AllowedHeightVariationForBuilding (gamedata.ini: 10). Farm
# sites go where the ground already allows it - moved a little to find such ground, or left out (owner
# 2026-12-11: "don't change for farm sites except for core farms and even then err on the side of not leveling the
# ground and just moving the farm a bit or not adding it"). Only a core site taken to reach a base's farm minimum
# (plan's last, rough pass) may have its own footprint levelled - no wider than FOOT_LEVEL, eased over
# FOOT_EASE. (Every pad was levelled to 165 and eased over 300 before: round terraces cut into the slopes.)
FOOT = 55.0                           # the footprint's reach from the marker
FOOT_RELIEF = 7.0                     # most rise and fall within FOOT for a site left as it is (the game: 10)
FOOT_ROUGH = 30.0                     # ...for a core site levelled to reach the minimum
FOOT_LEVEL, FOOT_EASE = 75.0, 130.0      # (flatten_pad is fully level to ~3/4 of its flat radius: FOOT)
PAD_CLEAR = 270.0                     # no trees, rocks or lairs within this of a marker


def foot_relief(t, x, y):
    """How far the ground rises and falls under a farm at (x, y) (within FOOT)."""
    (rs, cs), d = t.window(x, y, FOOT)
    patch = t.z[rs, cs][d < FOOT]
    return float(np.ptp(patch)) if patch.size else 999.0


def _valid(t, starts, own, x, y, strict=True, hard=False, level=False):
    """Can base `own` have a farm marker at (x, y)? strict: the first
    choice's ground rules; not strict: relaxed for a crowded base; hard: the
    last resort for a base short of its minimum - rougher ground nearer roads
    and water; level: (a core site, hard) its footprint may be levelled
    (FOOT_ROUGH), else the ground under the farm must already suit it."""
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
    if not getattr(t, 'below', False) and foot_relief(t, x, y) > (FOOT_ROUGH if level else FOOT_RELIEF):
        return False                  # the farm couldn't be built here as the ground lies (underground: its own
                                      # hall floors, every pad levelled - see level_pads)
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
                if _valid(t, starts, i, *p, strict=False, hard=hard, level=hard) and spaced([p]):
                    chosen.append((p[0], p[1], i))
                    have += 1
    return chosen


# The engine AI farms only on FarmTemplate markers - the free one nearest its own start, never within 900
# of its enemy's fortress - and Hard and Brutal have no farm cap, so the markers are its economy's ceiling
# (local/wip/DEEP_DIVE_AI_AND_CHARACTER.md). Official multiplayer maps give 4-14 a base (2 players: 8, 11,
# 13-14), the farthest 850-2,420 from the start; forged maps gave 8, all inside 1,460, and the Brutal AI ran
# out of things to build (owner 2026-11-30: "give them way more farm locations, even if the farm is a 40-50%
# farm that's okay").
MORE_TARGET = 14                      # the most markers a base is given in all (Withered Heath 13-14)
MORE_OVER_MIN = 5                     # ...and the farm-site setting plus this (6, the default: 11)
OUTER_BAND = (1450.0, 2400.0)         # expansion farms out towards the flanks and the middle
OUTER_MAX = 4                         # of the target, at most this many out in the expansion band
OUTER_GAP = 420.0                     # spacing out there
TIGHT_GAP = 360.0                     # packed home farms: closer than the stock 480 (a 40-50% farm is fine)
ENEMY_CLEAR = 900.0                   # the AI never farms this near an enemy fortress


def plan_more(t, starts, center, symmetric, seed, chosen, minimum=6, avoid=()):
    """Markers added to `chosen` (plan's [(x, y, start)]) until each base has `target`: first up to
    OUTER_MAX expansion farms in OUTER_BAND (to the flanks first, then towards the middle; never within
    ENEMY_CLEAR of another start), then packed home farms in the rings at TIGHT_GAP. On a fair map every
    base gets the same positions in its own frame. Returns the added markers."""
    target = min(MORE_TARGET, minimum + MORE_OVER_MIN)   # a lean setting stays lean
    rng = random.Random(seed + 509)
    # Only ground the base can walk to (the pipeline's own reachability rule).
    from companion.generation import texturing
    from companion.generation.fastflood import flood
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    if getattr(t, 'deck', None) is not None:
        walk |= t.deck
    reach = [flood(walk, [t.cell(*s)]) for s in starts]
    frames = [math.atan2(center[1] - sy, center[0] - sx) for sx, sy in starts]
    added = []

    def position(i, r, theta):
        sx, sy = starts[i]
        a = frames[i] + theta
        return sx + r * math.cos(a), sy + r * math.sin(a)

    def clear_of_others(i, p):
        return reach[i][t.cell(*p)] and all(math.dist(p, s) >= ENEMY_CLEAR for k, s in enumerate(starts) if k != i) and             all(math.dist(p, q) >= PAD_CLEAR + 60 for q in avoid)       # clear of the lairs and sites

    def spaced(points, gap):
        allm = [(x, y) for x, y, _ in chosen + added]
        return all(math.dist(p, q) >= gap for p in points for q in allm) and \
            all(math.dist(a, b) >= gap for k, a in enumerate(points) for b in points[k + 1:])

    def count(i):
        return sum(1 for *_, s in chosen + added if s == i)

    groups = [list(range(len(starts)))] if symmetric else [[i] for i in range(len(starts))]
    passes = (
        # (radii, gap, cap per base for this pass, score: flanks first for the outer band, sides/rear at home)
        (np.arange(OUTER_BAND[0], OUTER_BAND[1] + 1, 50.0), OUTER_GAP, OUTER_MAX,
         lambda th: -abs(abs(th) - math.pi / 3) + rng.uniform(0, .6)),
        (np.arange(520.0, OUTER_BAND[0], 35.0), TIGHT_GAP, target,
         lambda th: abs(th) / math.pi + rng.uniform(0, .4)),
    )
    for radii, gap, cap, score in passes:
        cands = sorted(((score(math.radians(deg)), float(r), math.radians(deg))
                        for r in radii for deg in range(-180, 180, 6)), reverse=True)
        for group in groups:
            got = {i: 0 for i in group}
            for _, r, theta in cands:
                if all(count(i) >= target or got[i] >= cap for i in group):
                    break
                points = [position(i, r, theta) for i in group]
                if not all(clear_of_others(i, p) and _valid(t, starts, i, *p, strict=False)
                           for i, p in zip(group, points)):
                    continue
                if not spaced(points, gap):
                    continue
                for i, p in zip(group, points):
                    added.append((p[0], p[1], i))
                    got[i] += 1
    # Before the fairness trim, the bases still short of the target look again on rougher ground, nearer water
    # and roads, a little tighter (where the farm's own ground suits it; nothing is levelled for these) - so the
    # trim below takes less from the others
    # (owner 2026-12-01: "there should be more farms placed around a few of the fortresses. There's empty areas
    # that appear to be able to have a farm and yet nothing is there" - the trim had cut them to the poorest + 2).
    short = [i for i in range(len(starts)) if count(i) < target]
    if short:
        cands = sorted(((abs(math.radians(deg)) / math.pi + rng.uniform(0, .5), float(r), math.radians(deg))
                        for r in np.arange(480.0, OUTER_BAND[1] + 1, 35.0) for deg in range(-180, 180, 5)), reverse=True)
        for i in short:
            for _, r, theta in cands:
                if count(i) >= target:
                    break
                p = position(i, r, theta)
                if clear_of_others(i, p) and _valid(t, starts, i, *p, strict=False, hard=True) and spaced([p], TIGHT_GAP * .9):
                    added.append((p[0], p[1], i))
    # Fair: no base more than 2 markers richer than the poorest (the last added go first).
    least = min(count(i) for i in range(len(starts)))
    for i in range(len(starts)):
        while count(i) > least + 2 and any(s == i for *_, s in added):
            added.remove(next(a for a in reversed(added) if a[2] == i))
    return added


# Field farms (owner 2026-11-30: "put farm locations all over the map so the AI teams aren't just limited to
# around the fortress locations. Don't need to change a map to make them work"): markers out across the map,
# beyond the home rings, only where the ground already suits a farm - no pad levelled. The AI takes the free
# marker nearest its own start, so these are where it spreads once its home farms are taken.
FIELD_FROM = 1450.0       # beyond the home rings and outer farms' inner edge
FIELD_GAP = 480.0         # apart from every other marker (the official minimum)
FIELD_PER_BASE = 5        # at most this many for each base
FIELD_RELIEF = 30.0       # most rise and fall within FIELD_FLAT round a field farm (none is levelled)
FIELD_FLAT = 140.0


def _field_ok(t, x, y, reach_any, avoid, start_from=FIELD_FROM):
    ex, ey = t.extent
    if not (320 < x < ex - 320 and 320 < y < ey - 320):
        return False
    r, c = t.cell(x, y)
    if not reach_any[r, c] or t.slope[r, c] > .25 or t.water_dist[r, c] < 150 or t.corridor_dist[r, c] < 150:
        return False
    if t.start_dist[r, c] < start_from:
        return False
    (rs, cs), d = t.window(x, y, FIELD_FLAT)
    inside = d < FIELD_FLAT
    if float(np.ptp(t.z[rs, cs][inside])) > FIELD_RELIEF or \
            (not getattr(t, 'below', False) and foot_relief(t, x, y) > FOOT_RELIEF):
        return False
    rock = getattr(t, 'rock', None)
    if rock is not None and rock[rs, cs][inside].any():
        return False
    frame = getattr(t, 'frame', None)
    if frame is not None and frame[rs, cs][inside].max() > .02:
        return False
    return all(math.dist((x, y), q) >= PAD_CLEAR + 60 for q in avoid)


def plan_field(t, starts, center, symmetric, seed, chosen, avoid=()):
    """Field farms (see FIELD_FROM): [(x, y, nearest start)]. On a fair map every base gets the same ones in
    its own frame; otherwise no base more than two ahead of another."""
    from companion.generation import texturing
    from companion.generation.fastflood import flood
    rng = random.Random(seed + 513)
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    if getattr(t, 'deck', None) is not None:
        walk |= t.deck
    reach_any = flood(walk, [t.cell(*s) for s in starts])
    # Crowded maps: most ground lies within FIELD_FROM of some base, so begin just past half the way to the
    # nearest other base (1,000 at least).
    gaps = [min((math.dist(a, b) for b in starts if b is not a), default=9e9) for a in starts]
    start_from = min(FIELD_FROM, max(1000.0, .55 * min(gaps)))
    taken = [(x, y) for x, y, _ in chosen]
    out = []

    def spaced(points):
        return all(math.dist(p, q) >= FIELD_GAP for p in points for q in taken + [(a, b) for a, b, _ in out]) and             all(math.dist(a, b) >= FIELD_GAP for k, a in enumerate(points) for b in points[k + 1:])

    def nearest(p):
        return min(range(len(starts)), key=lambda i: math.dist(p, starts[i]))
    ex, ey = t.extent
    far = math.hypot(ex, ey) / 2
    if symmetric:
        frames = [math.atan2(center[1] - sy, center[0] - sx) for sx, sy in starts]
        cands = [(float(r), math.radians(deg)) for r in np.arange(start_from, far, 60.0) for deg in range(-180, 180, 5)]
        rng.shuffle(cands)
        for r, th in cands:
            if len(out) >= FIELD_PER_BASE * len(starts):
                break
            pts = [(sx + r * math.cos(f + th), sy + r * math.sin(f + th)) for (sx, sy), f in zip(starts, frames)]
            if not all(nearest(p) == i for i, p in enumerate(pts)):
                continue                                    # each copy must lie on its own base's side
            if not all(_field_ok(t, *p, reach_any, avoid, start_from) for p in pts) or not spaced(pts):
                continue
            out += [(p[0], p[1], i) for i, p in enumerate(pts)]
        return out
    cands = [(float(x), float(y)) for x in np.arange(320, ex - 320, 120.0) for y in np.arange(320, ey - 320, 120.0)]
    rng.shuffle(cands)
    count = [0] * len(starts)
    for p in cands:
        if all(n >= FIELD_PER_BASE for n in count):
            break
        i = nearest(p)
        if count[i] >= FIELD_PER_BASE or count[i] > min(count) + 1:    # keep the bases within two of each other
            continue
        if not _field_ok(t, *p, reach_any, avoid, start_from) or not spaced([p]):
            continue
        out.append((p[0], p[1], i))
        count[i] += 1
    return out


def level_pads(t, farms):
    """Level the footprint of each core site (plan's) whose ground the farm couldn't be built on as it lies - the
    few taken on rough ground to reach a base's minimum; the rest are left alone. Underground (the designed hall
    floors, their own rules) every pad is levelled as before. Returns how many."""
    if getattr(t, 'below', False):
        for x, y, _ in farms:
            t.flatten_pad(x, y, PAD_FLAT, PAD_BLEND)
        return len(farms)
    n = 0
    for x, y, _ in farms:
        if foot_relief(t, x, y) > FOOT_RELIEF:
            t.flatten_pad(x, y, FOOT_LEVEL, FOOT_EASE)
            n += 1
    return n


FOOT_GAME = 9.0                       # the game's AllowedHeightVariationForBuilding (10), a little in hand


def settle(t, farms, n_core):
    """Once the heights are final: each farm site whose ground rises and falls more than FOOT_GAME under the farm -
    tilted since it was planned, by a pad easing out beside it - is levelled again under its own footprint if it is
    one of the first n_core (the core sites, plan's), else left out (owner 2026-12-11: "just moving the farm a bit
    or not adding it"). Returns (the farms kept, {'levelled': n, 'dropped': n})."""
    kept, levelled, dropped = [], 0, 0
    for k, (x, y, s) in enumerate(farms):
        if foot_relief(t, x, y) <= FOOT_GAME:
            kept.append((x, y, s))
        elif k < n_core:
            t.flatten_pad(x, y, FOOT_LEVEL, FOOT_EASE)
            kept.append((x, y, s))
            levelled += 1
        else:
            dropped += 1
    return kept, dict(levelled=levelled, dropped=dropped)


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
