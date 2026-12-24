"""Ruined towers to garrison (roadmap 0.9.9.4; owner 2026-12-11/12: "yes to ruined towers for 1.0").

A neutral ruined tower any player can fill with their own units (the game's RuinedTower - RuinedTowerSnow on
snow - GARRISONABLE_UNTIL_DESTROYED, CAN_ATTACK). EA's own (Tournament Hills; Cair Andros, Osgiliath, Celduin,
Buckland and more of the War of the Ring maps) stand empty, by bridges, fords and the ways between - never in open
ground. Here too, only where one means something:

- a bridgehead or a ford: the end of a crossing;
- a pass: the mouth of a narrow way between rock, cliff or deep water (beside it, never in it - it would narrow it);
- a rise over a route: high ground looking down on a way armies take.

Never inside a base (a free tower for one player), never on a farm site, a lair or another objective. Fair maps
(objectives dial Balanced and up): one per base at about the same distance from it, or none at all. Below it they
fall where the land offers. Auto: by chance (one map in two, where the land has such places); a number:
that many as far as they fit, said plainly when fewer do.
"""
import math
import random

import numpy as np

TOWER, TOWER_SNOW = 'RuinedTower', 'RuinedTowerSnow'
AUTO_CHANCE = .5           # Auto: maps that get towers, where the land offers places for them
CLEAR_OF_BASE = 950.0      # never in a base's own ground (a free defence for one player; its buildings reach ~600)
STEP = 80.0                # candidate spots every this far
NEAR_CROSSING = 550.0      # a bridgehead or ford tower stands within this of the crossing's end
NARROW = 320.0             # a route cell with blocked ground (rock, cliff, deep water) closer than this is a pass
NEAR_PASS = 650.0
RISE = 20.0                # this much above the route it looks down on
FAIR_SLACK = 450.0         # fair maps: the towers' distances from their own bases within this (knobs _same_play)
APART = 900.0              # two towers at least this far apart
FAIR_APART = 600.0         # ... on fair maps (team camps' paired bases stand close: 900 refused them all)
SNAP = 320.0               # fair maps: a turned copy settles on a usable spot this near
REASON_WEIGHT = dict(bridge=3.0, ford=2.5, pass_=2.5, rise=1.5)
TYPED_CLEAR = 900.0        # a typed count that doesn't fit so: this near a base (its own ground still kept) ...
TYPED_ROUTE = 800.0        # ... and this far from a route
ROADSIDE = .3               # a typed count past the places that mean something: beside a route between bases


def _walk(t):
    from companion.generation import texturing
    walk = t.slope < texturing.IMPASSABLE_SLOPE
    if t.deep is not None:
        walk &= ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    return walk


def candidates(t, starts, avoid, farms, clear=CLEAR_OF_BASE, far=500.0):
    """[(x, y, reasons, score)]: level dry ground beside a route (not on it), clear of bases, farms and
    objectives; `reasons` empty where nothing but the route itself makes it a place (typed counts only)."""
    from companion.generation import economy, terrain
    walk = _walk(t)
    clearance = terrain.distance_to(~walk) * terrain.CELL      # how far to rock, cliff or deep water
    route = t.corridor_dist < 60
    narrow = route & (clearance < NARROW)
    nr, nc = np.nonzero(narrow[::4, ::4])
    pass_pts = np.column_stack([t.x[::4, ::4][nr, nc], t.y[::4, ::4][nr, nc]]) if nr.size else np.zeros((0, 2))
    ends = [p for ab in (getattr(t, 'bridges', None) or []) for p in ab]
    fords = list(getattr(t, 'fords', None) or [])
    ex, ey = t.extent
    out = []
    for y in np.arange(STEP, ey - STEP + 1, STEP):
        for x in np.arange(STEP, ex - STEP + 1, STEP):
            r, c = t.cell(x, y)
            if t.water[r, c] or t.water_dist[r, c] < 120 or not walk[r, c]:
                continue
            cd = t.corridor_dist[r, c]
            if not 140 <= cd <= far or clearance[r, c] < 120:
                continue
            if min(math.dist((x, y), s) for s in starts) < clear:
                continue
            if any(math.dist((x, y), (ax, ay)) < ar for ax, ay, ar in avoid):
                continue
            if any(math.dist((x, y), (fx, fy)) < economy.PAD_CLEAR + 30 for fx, fy in farms):
                continue
            (rs, cs), d = t.window(x, y, 100)
            under = t.z[rs, cs][d < 100]
            if under.size == 0 or float(np.ptp(under)) > 60:      # (as level as a lair or site wants: pipeline accept)
                continue
            if getattr(t, 'rock', None) is not None and t.rock[max(0, r - 10):r + 11, max(0, c - 10):c + 11].any():
                continue
            reasons = []
            if any(math.dist((x, y), e) < NEAR_CROSSING for e in ends):
                reasons.append('bridge')
            elif any(math.dist((x, y), f) < NEAR_CROSSING for f in fords):
                reasons.append('ford')
            if len(pass_pts) and float(np.min(np.hypot(pass_pts[:, 0] - x, pass_pts[:, 1] - y))) < NEAR_PASS:
                reasons.append('pass_')
            (rs, cs), d = t.window(x, y, 500)
            near_route = route[rs, cs] & (d < 500)
            if near_route.any() and float(t.z[r, c]) - float(np.median(t.z[rs, cs][near_route])) >= RISE:
                reasons.append('rise')
            out.append((float(x), float(y), reasons, sum(REASON_WEIGHT[k] for k in reasons) if reasons else ROADSIDE))
    return out


def plan(count, fair, n_bases, rng):
    """How many towers: a typed count as asked; Auto by chance - fair maps one per base, others 1 to a base each."""
    if count == 'auto':
        if rng.random() >= AUTO_CHANCE:
            return 0
        return n_bases if fair else rng.randint(1, max(1, n_bases))
    return max(0, int(count))


def choose(spots, starts, want, fair, rng, typed, center=None):
    """The towers: fair maps one per base at about the same distance from it (all or none, unless typed);
    otherwise the best spots, spread round the bases."""
    if want <= 0 or not spots:
        return []
    center = center or (sum(x for x, _ in starts) / len(starts), sum(y for _, y in starts) / len(starts))
    owner = [min(range(len(starts)), key=lambda i: math.dist((x, y), starts[i])) for x, y, _, _ in spots]
    dist = [math.dist((s[0], s[1]), starts[o]) for s, o in zip(spots, owner)]
    jitter = [rng.random() * .5 for _ in spots]
    if fair:
        # Each base the same tower (fair_placement.place_mirrored's way): a spot that means something by one base,
        # turned into every other base's frame - same distance, same angle off its heading to the middle - and
        # settled on the nearest usable spot within SNAP. (A common distance alone failed on shares that are alike
        # but not copies: 3 of 27 Balanced/Mirror maps, 2026-12-15.)
        frames = [(b, math.atan2(center[1] - b[1], center[0] - b[0])) for b in starts]

        def copies(p, b0, b):
            """p carried from base b0's frame to b's: turned, and reflected (team camps stand in mirrored pairs)."""
            (ox, oy), h0 = frames[b0]
            (bx, by), hb = frames[b]
            r, a = math.dist(p, (ox, oy)), math.atan2(p[1] - oy, p[0] - ox) - h0
            return [(bx + r * math.cos(hb + s_ * a), by + r * math.sin(hb + s_ * a)) for s_ in (1, -1)]
        best = None
        sources = sorted((i for i in range(len(spots)) if spots[i][2]), key=lambda i: -(spots[i][3] + jitter[i]))
        for i in sources[:60]:
            b0 = owner[i]
            picks = [i]
            for b in range(len(starts)):
                if b == b0:
                    continue
                near = [(math.dist(spots[j][:2], q) - 60 * spots[j][3], j) for q in copies(spots[i][:2], b0, b)
                        for j in range(len(spots)) if j not in picks and math.dist(spots[j][:2], q) <= SNAP
                        and all(math.dist(spots[j][:2], spots[k][:2]) >= FAIR_APART for k in picks)]
                if not near:
                    break
                picks.append(min(near)[1])
            else:
                if sum(1 for j in picks if spots[j][2]) * 2 < len(picks):
                    continue
                d = [min(math.dist(spots[j][:2], st) for j in picks) for st in starts]
                if max(d) - min(d) > FAIR_SLACK:
                    continue                    # no base nearer its tower than the others by much
                score = sum(spots[j][3] for j in picks)
                if best is None or score > best[0]:
                    best = (score, picks)
        if best is not None:
            rounds = max(1, want // len(starts)) if typed else 1
            chosen = list(best[1])
            if rounds > 1 or (typed and want > len(chosen)):
                chosen += _spread(spots, owner, [i for i in range(len(spots)) if i not in chosen], chosen,
                                  want - len(chosen), jitter)
            return [spots[i] for i in chosen[:want]]
        if not typed:
            return []            # a fair map: one for every base, or none
    return [spots[i] for i in _spread(spots, owner, range(len(spots)), [], want, jitter)]


def _spread(spots, owner, pool, taken, want, jitter):
    """Best spots in turn round the bases, each far enough from the others."""
    pool = sorted(pool, key=lambda i: -(spots[i][3] + jitter[i]))
    chosen, held = [], list(taken)
    counts = {}
    for i in held:
        counts[owner[i]] = counts.get(owner[i], 0) + 1
    while len(chosen) < want:
        ok = [i for i in pool if i not in chosen and
              all(math.dist(spots[i][:2], spots[j][:2]) >= APART for j in held + chosen)]
        if not ok:
            break
        least = min(counts.get(owner[i], 0) for i in ok)
        i = next(i for i in ok if counts.get(owner[i], 0) == least)
        chosen.append(i)
        counts[owner[i]] = counts.get(owner[i], 0) + 1
    return chosen


def place(m, t, starts, count, fair, avoid, farms, seed, snowy=False, center=None):
    """Put the towers on the map. Returns (placed [(template, x, y, nearest base, reasons)], note or None)."""
    from mapworkshop.mapkit.blank import add_object
    rng = random.Random(seed + 7311)
    typed = count != 'auto'
    want = plan(count, fair, len(starts), rng)
    if want <= 0:
        return [], None
    spots = candidates(t, starts, avoid, farms)
    if not typed and not fair:
        spots = [s for s in spots if s[2]]          # Auto: only where a tower means something
    dice = rng.getstate()
    chosen = choose(spots, starts, want, fair, rng, typed, center)
    if typed and len(chosen) < want:
        # A typed count is placed as far as it fits: a small map's bases and roads leave no room by the usual rules
        rng.setstate(dice)
        more = choose(candidates(t, starts, avoid, farms, TYPED_CLEAR, TYPED_ROUTE), starts, want, fair, rng, typed, center)
        if len(more) > len(chosen):
            chosen = more
    placed = []
    for x, y, reasons, _ in chosen:
        template = TOWER_SNOW if snowy else TOWER       # (asset_rules.thaw makes it plain where the ground has no snow)
        (rs, cs), d = t.window(x, y, 500)
        route = (t.corridor_dist[rs, cs] < 60) & (d < 500)
        if route.any():                         # it faces the way it watches
            rr, cc = np.nonzero(route)
            k = int(np.argmin(d[route]))
            angle = math.atan2(float(t.y[rs, cs][rr[k], cc[k]]) - y, float(t.x[rs, cs][rr[k], cc[k]]) - x)
        else:
            angle = rng.uniform(-math.pi, math.pi)
        add_object(m, template, x, y, angle, layer='Objectives',
                   extra=[('originalOwner', 3, 'PlyrNeutral/teamPlyrNeutral')])
        near = min(range(len(starts)), key=lambda j: math.dist((x, y), starts[j]))
        placed.append((template, x, y, near, reasons))
    note = None
    if typed and len(placed) < want:
        note = (f'Only {len(placed)} of the {want} ruined tower(s) you asked for fitted: towers stand only by a '
                f'crossing, a pass or on a rise over a route, never in open ground or a base.')
    return placed, note
