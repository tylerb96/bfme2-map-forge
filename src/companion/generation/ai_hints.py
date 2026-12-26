"""Help the computer players find fortress sites (roadmap 0.7-k).

The brutal AI rarely builds a new fortress except where a beaten player's
stood. The game has an AI-only marker for such places: ExpansionLocatorTemplate
(object/neutral/expansionlocatortemplate.ini - Side Neutral, TACTICAL_MARKER
NO_COLLIDE UNATTACKABLE IMMOBILE INERT; drawn only in WorldBuilder, as a
fortress), the same family as the FarmTemplate markers placed for the AI's
farms. Stock maps place none, so whether 1.09's AI uses them is untested: the
owner chose to ship it (on by default, the "AI fortress sites" setting turns it
off) and revert if it does harm.

A post-pass, after every other object: it adds markers only - terrain, objects
and fairness are untouched. Per base up to two sites on flat, dry, open ground
with room for a fortress and its build-out (no object within reach, so trees,
farm pads, lairs, sites and buildings are clear), beyond the base's own yard but
nearer it than any other base, away from roads' middles and a pocket's passes,
and on land the base can walk to. Its own random stream.
"""
import math
import random
import re

import numpy as np

from mapworkshop.mapkit.blank import add_object

TEMPLATE = 'ExpansionLocatorTemplate'
ROOM = 280.0            # flat, open ground this far round a site (a fortress and its walls)
FLAT = 60.0             # most rise and fall allowed within ROOM
CLEAR = 290.0           # no object nearer than this (pads, lairs, sites, buildings, rocks, fences)
OWN_MIN, OWN_MAX = 1300.0, 3400.0     # from its own base: past the yard and farms, within reach
OTHER_MIN = 1500.0      # from every other base (it is nearer its own anyway)
APART = 1500.0          # between two sites
PER_BASE = 2
# A base with no such ground takes the best there is, a step looser each time: (own_min, other_min, edge, room, clear).
# Maps have been sized by their playable land since 2026-12-15, and on them hardly any ground lies 1,300 from its own
# base and 1,500 from every other: 1 marker in 90 maps with the setting On (2026-12-26). A base's own buildings stand
# within 500 of its fortress, so 950 still leaves both their yards.
LOOSER = ((1100.0, 1300.0, 450.0, 260.0, 240.0), (950.0, 1100.0, 380.0, 230.0, 210.0))


def place(m, t, starts, seed, passes=()):
    """Add the markers; returns their positions [(x, y, base)]."""
    from companion.generation.fastflood import flood
    from companion.generation import texturing
    rng = random.Random(seed + 7700)
    # Ground cover - grass, footprints, shrubs, flowers, bones, road pieces, small debris - doesn't stand in
    # a building's way; trees are counted on their own (a tree or two is fine).
    cover = re.compile(r'(?i)grass|footprint|ftprint|shrub|flower|weed|fern|debris|leaves|pebble|bush|decal|scorch|road|bones'
                       r'|^(duck|egret|chicken|sheep|goat|cow|pig|deer|elk|horse|crow|butterfl|fish|wolf|boar|rabbit|bear|bat)|ambient|sound'
                       r'|waypoint|emitter')
    objs = [o for o in m.objects() if not cover.search(o['template'])]
    tree = re.compile(r'(?i)tree')
    objects = np.array([(o['x'], o['y']) for o in objs if not tree.search(o['template'])] or [(-1e9, -1e9)], float)
    trees = np.array([(o['x'], o['y']) for o in objs if tree.search(o['template'])] or [(-1e9, -1e9)], float)
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.water
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    hard = getattr(t, 'hard', None)
    # Each base's reachable ground - one flood per connected piece of land,
    # not one per base (on a joined map they are all the same: 8 floods of the
    # full-size map were ~2 s of a forge).
    reach = []
    for s in starts:
        c = t.cell(*s)
        same = next((r for r in reach if r[c]), None)
        reach.append(same if same is not None else flood(walk, [c]))
    chosen = []
    for own_min, other_min, rim, room, clear in ((OWN_MIN, OTHER_MIN, 600.0, ROOM, CLEAR), *LOOSER):
        bare = {i for i in range(len(starts)) if all(b != i for *_, b in chosen)}
        if not bare:
            break
        cand = _spots(t, starts, bare, reach, walk, hard, passes, objects, trees, rng, own_min, other_min, rim, room, clear)
        for score, x, y, own in sorted(cand, reverse=True):
            if sum(1 for *_, b in chosen if b == own) >= (PER_BASE if own_min == OWN_MIN else 1):
                continue
            if any(math.dist((x, y), (cx, cy)) < APART for cx, cy, _ in chosen):
                continue
            chosen.append((x, y, own))
    for n, (x, y, _) in enumerate(chosen, 1):
        add_object(m, TEMPLATE, float(x), float(y), angle=0.0, layer='AIExpansion',
                   extra=[('originalOwner', 3, 'PlyrNeutral/teamPlyrNeutral'), ('uniqueID', 3, f'{TEMPLATE} {n}')])
    return [(round(float(x)), round(float(y)), b) for x, y, b in chosen]


def _spots(t, starts, bare, reach, walk, hard, passes, objects, trees, rng, own_min, other_min, rim, room, clear):
    """Every place a fortress fits for the bases in `bare`: [(score, x, y, base)]."""
    ex, ey = t.extent
    cand = []
    step = 120.0
    for y in np.arange(rim, ey - rim, step):
        for x in np.arange(rim, ex - rim, step):
            d = [math.dist((x, y), s) for s in starts]
            own = int(np.argmin(d))
            if own not in bare or not own_min <= d[own] <= OWN_MAX:
                continue
            if any(d[i] < other_min for i in range(len(starts)) if i != own):
                continue
            r, c = t.cell(x, y)
            if not reach[own][r, c] or t.corridor_dist[r, c] < 110:
                continue
            if hard is not None and hard[r, c]:
                continue
            if any(math.dist((x, y), p) < 700 for p in passes):
                continue
            (rs, cs), dd = t.window(x, y, room)
            inside = dd < room
            if float(walk[rs, cs][inside].mean()) < .95:        # a stray steep cell or two is fine
                continue
            if float(np.ptp(t.z[rs, cs][inside])) > FLAT:
                continue
            if float(np.min(np.hypot(objects[:, 0] - x, objects[:, 1] - y))) < clear:
                continue
            # A tree or two stands in plenty of good spots (the maps are wooded); more is a wood, not a site.
            dt = np.hypot(trees[:, 0] - x, trees[:, 1] - y)
            if int((dt < 220).sum()) > 2:
                continue
            # Flatter, fewer trees and a little nearer home is better; a dash of chance among the equals.
            score = (-float(np.ptp(t.z[rs, cs][inside])) - 8 * int((dt < room).sum()) - .004 * d[own]
                     + rng.uniform(0, 6))
            cand.append((score, x, y, own))
    return cand
