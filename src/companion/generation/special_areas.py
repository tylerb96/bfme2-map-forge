"""Special areas (roadmap 0.9.8-1, "places worth taking"): capturable sites on the ground that suits them, the way a
map-maker would set them - a signal fire on the high ground where its beacon would be seen, an outpost on a rise
ringed by the broken walls of an old hold.

Lairs and sites augment a map, never drive it (owner): nothing is reshaped for them. A site is moved only to a rise
already near it, on its own base's side, and only on maps where the sites aren't evened per base (below Balanced) -
at the fair presets a site keeps its evened spot and an outpost already on a rise only gets the ruined walls."""
import math
import random

import numpy as np

from mapworkshop.mapkit.blank import add_object
from mapworkshop.mapkit.sites import FLAG, flag_position, neutral_site

from companion.biomes import asset_rules
from companion.biomes.ecology import _installed

HOLD_RUINS = ['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11', 'DwarvishRuinSnow05', 'DwarvishRuinSnow07']


def _lift(t):
    from companion.generation.terrain import gaussian
    return t.z - gaussian(t.z, 60)          # high ground against the land ~600 round (a tier's top reads as high)


def _remove_site(m, kind, x, y):
    """Take a site and its own flag off the map (the flag where neutral_site put it)."""
    fx, fy = flag_position(kind, x, y, 0.0)
    objs = m.objects()
    keep = [o for o in objs if not ((o['template'] == kind and math.dist((o['x'], o['y']), (x, y)) < 2)
                                    or (o['template'] == FLAG and math.dist((o['x'], o['y']), (fx, fy)) < 6))]
    m.set_objects(keep)
    return len(objs) - len(keep)


def place(m, t, placed_sites, starts, accept, seed, move=True):
    """Signal fires to nearby high ground (move=True: below Balanced); outposts on rises get a broken ring of hold
    walls. Returns (placed_sites, report)."""
    rng = random.Random(seed + 8901)
    lift = _lift(t)
    report = dict(beacons_moved=0, holds=0)
    others = [(x, y) for _, x, y, *_ in placed_sites]
    out = []
    for site in placed_sites:
        kind, x, y = site[0], site[1], site[2]
        if move and kind == 'SignalFire':
            r0, c0 = t.cell(x, y)
            if lift[r0, c0] < 10:
                home = min(range(len(starts)), key=lambda j: math.dist((x, y), starts[j]))
                best = None
                for _ in range(260):
                    a, d = rng.random() * math.tau, rng.uniform(120, 520)
                    nx_, ny_ = x + d * math.cos(a), y + d * math.sin(a)
                    if not (0 < nx_ < t.extent[0] and 0 < ny_ < t.extent[1]):
                        continue
                    r, c = t.cell(nx_, ny_)
                    if lift[r, c] < 12 or t.slope[r, c] > .15 or t.water[r, c]:
                        continue
                    if min(range(len(starts)), key=lambda j: math.dist((nx_, ny_), starts[j])) != home:
                        continue
                    if any(math.dist((nx_, ny_), o) < 300 for o in others if o != (x, y)) or not accept(nx_, ny_):
                        continue
                    if best is None or lift[r, c] > best[0]:
                        best = (float(lift[r, c]), nx_, ny_)
                if best is not None and _remove_site(m, kind, x, y) >= 1:
                    _, x, y = best
                    neutral_site(m, kind, x, y, angle=0.0)
                    site = (kind, x, y) + tuple(site[3:])
                    report['beacons_moved'] += 1
        if kind == 'Outpost':
            r0, c0 = t.cell(x, y)
            ruins = _installed(HOLD_RUINS)
            if ruins and lift[r0, c0] > 12 and rng.random() < .7:
                # a broken ring of old walls round the outpost, gaps left for the ways in
                start = rng.random() * math.tau
                pieces = rng.randint(6, 8)
                for k in range(pieces):
                    if rng.random() < .25:
                        continue                                    # a gap
                    a = start + k / pieces * math.tau + rng.uniform(-.15, .15)
                    d = rng.uniform(150, 200)
                    px, py = x + d * math.cos(a), y + d * math.sin(a)
                    r, c = t.cell(px, py)
                    if t.water[r, c] or t.slope[r, c] > .5:
                        continue
                    from companion.generation.terrain import CORRIDOR_HALF
                    if t.corridor_dist[r, c] < CORRIDOR_HALF + 30:
                        continue                                    # never on a route
                    tpl = rng.choice(ruins)
                    z = asset_rules.seat(t, tpl, px, py, a + math.pi / 2)     # sunk to the ground, never hanging
                    if z is None:
                        continue
                    add_object(m, tpl, px, py, a + math.pi / 2, layer='HoldRuins', z=z)
                report['holds'] += 1
        out.append(site)
    return out, report
