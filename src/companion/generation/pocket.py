"""Uneven teams (3 v 5, 1 v 3...): a defensible pocket for the smaller side.

An uneven match is usually a few people against more computer players. The
smaller team starts behind a wall of mountain - an arc round its bases,
beyond their farm rings, ending at the map's edge - crossed by only a few
passes, so a small army can hold the way in while the larger side has more
ground to cover. The wall is "hard" rock: roads go through its passes and
never cut new ones.

How strong the help is follows the Terrain symmetry dial (the fairness the
player asked for): at Balanced and above the pocket closes to one to three
narrow passes - fewer the steeper the odds; at low symmetry it opens up, and
under ~30 there's none (a raw, wild map).
"""
import math
import random

import numpy as np

from mapworkshop.mapkit.earth import fbm


def strength(terrain_symmetry):
    """0 (no pocket) .. 1 (a tight one) from the Terrain symmetry dial: none
    at Wild (10), a loose one at Natural (30), tight from Balanced (60) up."""
    return float(np.clip((terrain_symmetry - 10) / 50.0, 0, 1))


def small_team(teams):
    """(indices of the smaller team's bases, the odds against it), or (None, 1)."""
    if not teams or len(teams) < 2 or len(set(teams)) == 1:
        return None, 1.0
    k = min(range(len(teams)), key=lambda i: teams[i])
    first = sum(teams[:k])
    others = [s for i, s in enumerate(teams) if i != k]
    return list(range(first, first + teams[k])), max(others) / teams[k]


def passes_for(odds, how_strong):
    """How many ways into the pocket: fewer as the odds steepen; more (an
    easier pocket to break) as the help weakens."""
    n = 3 if odds < 1.4 else 2 if odds < 2.2 else 1
    if how_strong < .5:
        n += 1
    return n


def build(z, x, y, sx, sy, starts, teams, center, extent, start_dist, seed, how_strong, reach, rough, sea=None):
    """Raise the pocket's wall. Returns (z, hard rock mask, lift, gap mask, info)."""
    none = (z, np.zeros(z.shape, bool), np.zeros(z.shape), np.zeros(z.shape, bool), None)
    mine, odds = small_team(teams)
    if mine is None or how_strong <= 0:
        return none
    from companion.generation.landforms import smoothstep
    rng = random.Random(seed + 6700)
    pts = [starts[i] for i in mine]
    others = [p for i, p in enumerate(starts) if i not in mine]
    cx = float(np.mean([p[0] for p in pts]))
    cy = float(np.mean([p[1] for p in pts]))
    # The pocket: the ground nearer the small team's bases than anyone
    # else's, out to just beyond their farm rings. Its edge follows the farms
    # where the other side is far, the halfway line where it is near - so it
    # never cuts into the team's own base yards.
    own = np.full(z.shape, np.inf)
    for px, py in pts:
        own = np.minimum(own, np.hypot(x - px, y - py))
    foe = np.full(z.shape, np.inf)
    for px, py in others:
        foe = np.minimum(foe, np.hypot(x - px, y - py))
    reach_r = reach + 200.0
    wob = fbm(x, y, scale=rng.uniform(300, 500), seed=seed + 6701, octaves=3)
    edge = np.maximum(own - reach_r * (1 + .05 * wob), (own - foe) / 2 + 40 * wob)   # < 0 inside the pocket
    if float((own < 1200).mean()) <= 0 or not (edge < 0).any():
        return none
    thick = rng.uniform(170, 250) * (.75 + .25 * how_strong)
    field = thick / 2 - np.abs(edge + thick / 2) + 40 * wob     # a band just outside the pocket's edge
    # The passes: on the pocket's edge, in the directions facing the others.
    n = passes_for(odds, how_strong)
    spread = {1: [0.0], 2: [-.62, .62], 3: [-.95, 0.0, .95], 4: [-1.2, -.4, .4, 1.2]}[n]
    inward = math.atan2(center[1] - cy, center[0] - cx)
    # How wide a pass is. A lone pass (steep odds, e.g. 1v7) is the outnumbered
    # side's only door: wide enough for real battles with armies passing
    # (~550-700 of open ground), never a single-file slot; with more passes
    # each may be narrower, and narrower again when the pocket's help is strong.
    if n == 1:
        gap_half = rng.uniform(360, 430)        # the wall's slopes eat ~80 a side
    else:
        gap_half = rng.uniform(130, 180) * (1.3 - .25 * how_strong)
    gaps = np.zeros(z.shape, bool)
    walls = np.full(z.shape, -1e9)              # a defile's flanks: ridges drawn out along the way
    saddle = np.zeros(z.shape)                  # a high pass: the way rises over a saddle
    passes = []
    ex, ey = extent
    spots = []
    step_x, step_y = x[0, 1] - x[0, 0], y[1, 0] - y[0, 0]

    def cell(px, py):
        return int(round((py - y[0, 0]) / step_y)), int(round((px - x[0, 0]) / step_x))

    def onto_land(a):
        """Whether a pass this way opens onto land: the ground just past the
        wall (out to 500 beyond the pocket's edge) isn't sea."""
        if sea is None or not sea.any():
            return True
        for rr in np.arange(300.0, 6000.0, 40.0):
            px, py = cx + rr * math.cos(a), cy + rr * math.sin(a)
            if not (0 <= px < ex and 0 <= py < ey):
                return False
            if edge[cell(px, py)] >= 0:
                for more in np.arange(0.0, 520.0, 40.0):
                    qx, qy = px + more * math.cos(a), py + more * math.sin(a)
                    if not (0 <= qx < ex and 0 <= qy < ey) or sea[cell(qx, qy)]:
                        return False
                return True
        return False

    for s_ in spread:
        a = inward + s_ + rng.uniform(-.08, .08)
        # Facing the middle may face an inland sea: turn to the nearest way
        # that opens onto land.
        for turn in (0.0, .15, -.15, .3, -.3, .45, -.45, .6, -.6, .8, -.8, 1.0, -1.0, 1.25, -1.25, 1.5, -1.5,
                     1.8, -1.8, 2.2, -2.2, 2.6, -2.6, math.pi):
            if onto_land(a + turn):
                a += turn
                break
        for rr in np.arange(300.0, 6000.0, 20.0):
            px, py = cx + rr * math.cos(a), cy + rr * math.sin(a)
            if not (0 <= px < ex and 0 <= py < ey):
                break
            k = (int(round(py / (y[1, 0] - y[0, 0]) - y[0, 0] / (y[1, 0] - y[0, 0]))),
                 int(round(px / (x[0, 1] - x[0, 0]) - x[0, 0] / (x[0, 1] - x[0, 0]))))
            if edge[k] >= 0:
                spots.append((px, py))
                # Each pass its own kind, by chance: a plain gap in the wall;
                # a defile (the wall drawn out along a longer, winding way); a
                # saddle (the way climbs over a low rise); or a gap framed by an
                # old ruined wall (placed later, features.pass_ruins). Width
                # and length vary too; a lone pass never narrower than above.
                style = rng.choices(('gap', 'defile', 'saddle', 'ruin'), weights=(.3, .25, .2, .25))[0]
                half = gap_half * rng.uniform(.95, 1.25) if n == 1 else gap_half * rng.uniform(.85, 1.3)
                length = thick * 1.6 if style in ('gap', 'ruin') else rng.uniform(380, 780)
                along = math.cos(a) * (x - px) + math.sin(a) * (y - py)
                across_s = -math.sin(a) * (x - px) + math.cos(a) * (y - py)
                # The way wanders and swells a little along its length.
                # A defile winds: its line swings by up to about its own width.
                bend = (rng.uniform(.6, 1.1) * half) * fbm(along / rng.uniform(450, 700), np.full_like(along, 1.3),
                                                            scale=1.0, seed=seed + 6710 + len(spots),
                                                            octaves=3) if style == 'defile' else 0.0
                wide = half * (1 + .18 * fbm(along / 300.0, np.full_like(along, 3.7), scale=1.0,
                                             seed=seed + 6720 + len(spots), octaves=2))
                off = np.abs(across_s - bend)
                # Rounded, ragged ends: a square-ended cut leaves ruler-straight
                # edges where the way runs into rock.
                end = np.maximum(np.abs(along) - length * .7, 0) / (length * .3)
                ragged = 1 + .15 * fbm(x, y, scale=120, seed=seed + 6725 + len(spots), octaves=2)
                way = (off / wide) ** 2 + end ** 2 < ragged
                gaps |= way
                if style == 'defile':
                    # Ridges either side, crested not flat, thicker and thinner
                    # along their length and tapering out at both ends.
                    wall_t = thick * .5 * (1 + .45 * fbm(x, y, scale=rng.uniform(180, 300), seed=seed + 6730 + len(spots),
                                                          octaves=2))
                    reach_ = length * (.75 + .2 * fbm(x, y, scale=350, seed=seed + 6740 + len(spots), octaves=2))
                    taper = 1 - smoothstep(reach_ * .55, reach_, np.abs(along))
                    walls = np.maximum(walls, (wall_t - np.abs(off - wide - wall_t)) * taper - 25 * (1 - taper))
                if style == 'saddle':
                    rise = rng.uniform(35, 80)
                    saddle = np.maximum(saddle, rise * np.exp(-(along / (length * .6)) ** 2)
                                        * np.clip(1 - (off / (wide + 250)) ** 2, 0, 1))
                passes.append(dict(at=(round(px), round(py)), angle=round(a, 3), style=style,
                                   width=round(2 * half), length=round(2 * length)))
                break
    field = np.where(~gaps, np.maximum(field, walls), field)
    field = np.where(gaps, -1e9, field)
    # Never through another team's base yard (a base standing near the edge
    # just gets an opening there).
    field = np.where(foe < 1100.0, -1e9, field)
    hard = field > 0
    from companion.generation.landforms import smoothstep
    lift = (120 + 110 * rough) * smoothstep(-40, 60, field)
    info = dict(team=mine, odds=round(odds, 2), passes=n, center=(cx, cy), passes_at=[(round(a), round(b)) for a, b in spots],
                reach=round(reach_r), gap_half=round(gap_half), strength=round(how_strong, 2), ways=passes,
                band=np.abs(edge + thick / 2) < thick / 2 - 30)      # the wall's core: any walkable patch in it is a way through
    return z + lift + saddle, hard, lift, gaps, info


def count_passes(walk, band, least=40):
    """Ways through a pocket's wall: separate patches of walkable ground
    along the wall's band (its passes, and any other gap)."""
    from collections import deque
    open_ = band & walk
    seen = np.zeros(open_.shape, bool)
    count = 0
    for r0, c0 in zip(*np.nonzero(open_)):
        if seen[r0, c0]:
            continue
        q, size = deque([(r0, c0)]), 0
        seen[r0, c0] = True
        while q:
            r, c = q.popleft()
            size += 1
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                rr, cc = r + dr, c + dc
                if 0 <= rr < open_.shape[0] and 0 <= cc < open_.shape[1] and open_[rr, cc] and not seen[rr, cc]:
                    seen[rr, cc] = True
                    q.append((rr, cc))
        count += size >= least
    return count
