"""The shape of the land against the sea - the map types the official maps
show besides plain country (studied 2026-11-25, local/wip/OFFICIAL_NOTES.md):

- continent: land to every edge (the default; most maps).
- island_realm: one great island ringed by sea, a shore behind every base,
  with bays and headlands (Harlindon, Enedwaith: sea on the map's edges).
- inland_sea: a sea in the middle with a port for every player and an
  island in it (Evendim; Mordor's Sea of Nurnen).
- islands: every team - or every player in a free-for-all - on its own
  island across deep straits, each with a port from the start (the computer
  players are weak at sea; the result says so).
- island_chain: the same islands joined by shallow sandbars an army can
  wade, so the land war and the AI still work.

The sea is carved below the map's one water plane (pipeline writes a single
plane at t.water_level); its bed falls away from a narrow wadeable shelf like
the lakes' (terrain._bed). On a fair map every share gets the same coast:
the shapes are built round the bases (which stand on a regular ring) and
their outlines come from folded noise.
"""
import math
import random

import numpy as np

from mapworkshop.mapkit.earth import fbm

KINDS = ('continent', 'island_realm', 'inland_sea', 'islands', 'island_chain')
# Left to the map: mostly continents, now and then a sea map. Islands with
# deep straits only when chosen (the AI can't fight across water).
AUTO_WEIGHTS = {'continent': .74, 'island_realm': .09, 'inland_sea': .09, 'island_chain': .08}
STRAIT = 420.0                 # the narrowest deep water between two islands
INNER_LAND = 920.0             # an island's land from its base towards a neighbour (yard and inner farms)
SHORE_MARGIN = 380.0           # land kept beyond a base's farthest farm ring


def choose(option, seed, water='auto'):
    if option and option != 'auto':
        return option
    rng = random.Random(seed + 6300)
    weights = dict(AUTO_WEIGHTS)
    if water in ('lake', 'lakes'):
        # The player asked for a lake (or lakes): an inland sea on top would
        # be two water systems fighting - one shape that is neither.
        weights.pop('inland_sea', None)
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def farm_reach(farm_min):
    """How far out a base's farm rings go for a farm-site minimum
    (economy.FARM_RINGS: 3 sites to 700, 7 to 1,100, 10 to 1,460)."""
    from companion.generation.economy import wanted
    n = wanted(farm_min)
    return 700.0 if n <= 3 else 1100.0 if n <= 7 else 1460.0


def start_radius(kind, base):
    """The bases' ring radius (as a share of the map's width) for a kind."""
    return {'island_realm': .27, 'inland_sea': .40, 'islands': .36, 'island_chain': .35}.get(kind, base)


def size_factor(kind, owners):
    """How much bigger an Auto map is made so the sea fits (islands are
    sized from their geometry instead: island_cells)."""
    return {'inland_sea': 1.1, 'island_realm': 1.05}.get(kind, 1.0)


MAX_CELLS = 800                # the largest map the islands may ask for


def island_cells(kind, player_count, teams, farm_min, radius_share):
    """The map size (cells) that keeps every island its farm rings and a
    strait between neighbours, and the island radius that fits in it. The
    bases are laid out on a unit circle as the pipeline will lay them out,
    to find how close two islands' bases come."""
    from companion.generation import symmetry
    gap = STRAIT if kind == 'islands' else 260.0
    # Each island lies mostly behind its base (see sea()): towards a
    # neighbour it needs only its base's yard and inner farms.
    need = 2 * INNER_LAND + gap                              # world units between two islands' bases
    radius = 2000.0
    for _ in range(6):            # teammates stand a fixed distance apart, so find the ring radius by trying
        ring = (symmetry.mirrored_positions((0.0, 0.0), radius, teams, 0.0) if teams
                else symmetry.rotational_positions((0.0, 0.0), radius, player_count, 0.0))
        groups = [[ring[i] for i in o] for o in owners_of(ring, teams)]
        closest = min((min(math.dist(a, b) for a in ga for b in gb)
                       for k, ga in enumerate(groups) for gb in groups[k + 1:]), default=need)
        radius = min(radius * max(.5, min(2.0, need / max(closest, 1.0))), 60000.0)
    return int(math.ceil(radius / radius_share / 10.0 / 10) * 10)


def owners_of(starts, teams):
    """Who gets an island: [[start indices], ...] - a team each, or a player each."""
    if teams:
        out, k = [], 0
        for size in teams:
            out.append(list(range(k, k + size)))
            k += size
        return out
    return [[i] for i in range(len(starts))]


def sea(kind, x, y, sx, sy, starts, center, extent, seed, fair, teams, farm_min):
    """Where the sea is (bool), where sandbars cross it (bool), and notes.
    Built round the bases so every base keeps its level ground and farm rings."""
    none = np.zeros(x.shape, bool)
    if kind == 'continent':
        return none, none, dict(kind=kind)
    rng = random.Random(seed + 6310)
    nx, ny = (sx, sy) if fair else (x, y)
    ex, ey = extent
    R = min(ex, ey) / 2
    rho = np.hypot(x - center[0], y - center[1])
    ang = np.arctan2(y - center[1], x - center[0])
    reach = farm_reach(farm_min) + SHORE_MARGIN
    coast = fbm(nx, ny, scale=rng.uniform(700, 1100), seed=seed + 6311, octaves=4)       # bays and headlands
    start_dist = np.full(x.shape, np.inf)
    for px, py in starts:
        start_dist = np.minimum(start_dist, np.hypot(x - px, y - py))
    # The land kept round each base, measured with a noise-bent distance: a
    # plain one makes every shore near a base a perfect circular arc (eight
    # bases round an inland sea scalloped it like a pie crust).
    start_dist = start_dist + 230 * fbm(nx, ny, scale=rng.uniform(420, 620), seed=seed + 6314, octaves=3)
    keep = start_dist < reach                                                            # never sea here
    info = dict(kind=kind)

    if kind == 'island_realm':
        shore = R * rng.uniform(.82, .9) * (1 + .13 * coast)
        water = (rho > shore) & ~keep
        return water, none, info

    if kind == 'inland_sea':
        # The sea comes up to the bases' inner farm ring (their farms lie to
        # the sides and rear), and a ring of land stays round it.
        base_r = float(np.mean([math.dist(s, center) for s in starts]))
        sea_r = max(R * .18, base_r - 800.0)
        keep = start_dist < 800.0
        coast = coast + .6 * fbm(nx, ny, scale=rng.uniform(300, 450), seed=seed + 6313, octaves=3)
        # The sea reaches out between the bases in bays (n lobes on a fair map).
        n = max(2, len(starts))
        heads = [math.atan2(py - center[1], px - center[0]) for px, py in starts]
        toward = np.full(x.shape, np.inf)
        for h in heads:
            toward = np.minimum(toward, np.abs((ang - h + math.pi) % (2 * math.pi) - math.pi))
        bay = np.clip(toward / (math.pi / n), 0, 1)                                     # 0 facing a base, 1 between
        edge = np.minimum(sea_r * (1 + .3 * bay + .14 * coast), R - 650.0)
        water = (rho < edge) & ~keep
        isle = sea_r * rng.uniform(.22, .32)
        if sea_r > 900:
            water &= rho > isle * (1 + .2 * coast)                                       # an island in the middle
            info['isle'] = isle
        info['sea_r'] = sea_r
        return water, none, info

    # islands and island_chain: land round each owner's bases, sea between.
    owners = owners_of(starts, teams)
    groups = [[starts[i] for i in o] for o in owners]
    # Each island lies mostly behind its base (away from the middle): the
    # base near its inner shore, its farm rings round the sides and back,
    # where economy.plan puts them first. Towards a neighbour it reaches
    # half the way less a strait (deep water to cross by ship; a chain's
    # narrower, for its sandbars to bridge).
    gap = STRAIT if kind == 'islands' else 260.0
    closest = min((min(math.dist(a, b) for a in ga for b in gb)
                   for k, ga in enumerate(groups) for gb in groups[k + 1:]), default=1e9)
    front = max(700.0, min(reach, (closest - gap) / 2))
    land_r = (front + reach) / 2                         # the island's radius
    shift = land_r - front                               # its centre, that far behind the base
    info['island_r'] = round(land_r)
    if (closest - gap) / 2 < 700.0:
        info['tight'] = True
    from companion.generation.terrain import distance_to
    keep = start_dist < 650.0                            # only a base's own yard is never sea here
    owned = []
    for g in groups:
        d = np.full(x.shape, np.inf)
        for px, py in g:
            away = math.atan2(py - center[1], px - center[0])
            qx, qy = px + shift * math.cos(away), py + shift * math.sin(away)
            d = np.minimum(d, np.hypot(x - qx, y - qy))
        if len(g) > 1:                                                                   # a team's island joins its bases
            for (ax, ay), (bx, by) in zip(g, g[1:]):
                vx, vy = bx - ax, by - ay
                L2 = vx * vx + vy * vy or 1.0
                tt = np.clip(((x - ax) * vx + (y - ay) * vy) / L2, 0, 1)
                d = np.minimum(d, np.hypot(x - (ax + tt * vx), y - (ay + tt * vy)) * 1.15)
        owned.append(d < land_r * (1 + .16 * coast))
    # However the shores wander, a strait stays between any two islands.
    cell = float(x[0, 1] - x[0, 0]) or 10.0
    land = np.zeros(x.shape, bool)
    for k, mine in enumerate(owned):
        others = np.zeros(x.shape, bool)
        for j, theirs in enumerate(owned):
            if j != k:
                others |= theirs
        if others.any():
            mine = mine & (distance_to(others & ~mine) * cell > gap * .5 + 10)
        land |= mine
    water = ~land & ~keep
    bars = np.zeros(x.shape, bool)
    if kind == 'island_chain':
        # Sandbars: between each island and the next round the map, a shallow
        # wadeable bar where they come closest, winding a little.
        cents = [(float(np.mean([p[0] for p in g])), float(np.mean([p[1] for p in g]))) for g in groups]
        order = sorted(range(len(cents)), key=lambda k: math.atan2(cents[k][1] - center[1], cents[k][0] - center[0]))
        pairs = list(zip(order, order[1:] + order[:1])) if len(order) > 2 else [(order[0], order[1])]
        width = rng.uniform(140, 200)
        wind = fbm(nx, ny, scale=500, seed=seed + 6312, octaves=2) * 90
        for a, b in pairs:
            (ax, ay), (bx, by) = min(((p, q) for p in groups[a] for q in groups[b]), key=lambda pq: math.dist(*pq))
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy or 1.0
            tt = np.clip(((x - ax) * vx + (y - ay) * vy) / L2, 0, 1)
            off = np.hypot(x - (ax + tt * vx), y - (ay + tt * vy))
            bars |= off + wind * np.sin(tt * math.pi) < width / 2     # the whole line; only water on it is raised
        info['bars'] = len(pairs)
    return water, bars, info


def carve(z, water, bars, L, cell=10.0):
    """Sink the sea below the water plane: a narrow wadeable shelf, then deep
    water (terrain._bed); sandbars stay just under the surface."""
    from companion.generation.terrain import _bed, distance_to
    if not water.any():
        return z
    inward = distance_to(~water) * cell              # how far out to sea
    bed = _bed(L, inward, 26.0, shelf=40.0, drop=110.0)
    sea = np.minimum(z, bed)
    # The land meets the sea in a short shore, not a cliff: ground near the
    # water eases down to just above it.
    out = distance_to(water) * cell
    near = np.clip(1 - out / 260.0, 0, 1) ** 1.5
    shore = L + 1.5 + out * .12
    z = np.where(water, sea, z * (1 - near) + np.minimum(z, shore) * near)
    if bars.any():
        z = np.where(bars & water, L - 2.0, z)       # wadeable (the game blocks water over 5-6 deep)
    return z


def shore_spots(t, step=40.0, bank=6.0, steep=.35):
    """Places for a port on the sea's shore: (x, y, angle facing the water),
    on gentle ground at most `bank` above the waterline, with deep water
    before it. A higher bank (ensure_ports) is cut down to a landing."""
    if t.water_level is None or getattr(t, 'sea', None) is None or not t.sea.any():
        return []
    L = t.water_level
    gy, gx = np.gradient(t.water_dist)
    out = []
    s = max(1, int(step / 10))
    rows, cols = np.nonzero((t.water_dist > 8) & (t.water_dist < 30) & (t.slope < steep) & (t.z < L + bank)
                            & (t.corridor_dist > 60))
    for r, c in zip(rows[::s], cols[::s]):
        ax, ay = -gx[r, c], -gy[r, c]                # towards the water
        n = math.hypot(ax, ay)
        if n == 0:
            continue
        ax, ay = ax / n, ay / n
        px, py = float(t.x[r, c]), float(t.y[r, c])
        wr, wc = t.cell(px + ax * 160, py + ay * 160)     # past the wadeable shelf
        if not (t.sea[wr, wc] and t.deep[wr, wc]):
            continue
        out.append((px, py, math.atan2(ay, ax)))
    return out


def ensure_ports(m, t, starts, teams, placed_sites, farms, lairs, symmetric=False, center=None, start_angle=0.0):
    """A port for every island (every team's, or every player's) - and on an
    island realm or inland sea, one near every base - unless one already
    stands on that land within reach. Returns the ports added, as placed-site
    entries (kind, x, y, owner)."""
    from mapworkshop.mapkit.sites import shipwright
    from mapworkshop.mapkit.walkable import flood
    from companion.generation.economy import PAD_CLEAR
    kind = (getattr(t, 'form', None) or {}).get('landmass', {}).get('kind')
    if kind in (None, 'continent'):
        return []
    # A sea often meets the land in a bank (the bases' raised ground runs out
    # to it): a guaranteed port may stand on one, cut down to a landing.
    spots = shore_spots(t, bank=30.0, steep=.6)
    if not spots:
        return []
    owners = owners_of(starts, teams) if kind in ('islands', 'island_chain') else [[i] for i in range(len(starts))]
    walk = ~t.deep & (t.slope < .95) & ~t.rock          # the rock is flagged impassable in the map
    taken = [(x, y) for _, x, y, *_ in placed_sites] + [tuple(p) for p in lairs]
    farm_points = [(x, y) for x, y, _ in farms]
    added = []
    for k, group in enumerate(owners):
        bases = [starts[i] for i in group]
        land = flood(walk, [t.cell(*bases[0])])
        near = lambda p: min(math.dist(p, b) for b in bases)                      # noqa: E731
        mine = lambda p: min(range(len(starts)), key=lambda i: math.dist(p, starts[i])) in group   # noqa: E731
        have = [p for kd, *p, _ in placed_sites + added if kd == 'ShipWright'
                and land[t.cell(*p)] and near(p) < 2600 and mine(p)]
        if have:
            continue
        best = None
        for x, y, angle in spots:
            if not land[t.cell(x, y)]:
                continue
            d = near((x, y))
            if not 650 < d < 2600 or not mine((x, y)):
                continue
            if any(math.dist((x, y), f) < PAD_CLEAR + 80 for f in farm_points):
                continue
            if any(math.dist((x, y), q) < 350 for q in taken):
                continue
            score = abs(d - 1200)                                                  # by the base, not in its yard
            if best is None or score < best[0]:
                best = (score, x, y, angle)
        if best is None:
            continue
        _, x, y, angle = best
        # The landing: the ground under the port down to just above the water.
        t.flatten_pad(x, y, 120.0, 260.0, target=t.water_level + 2.0)
        t.regrade()
        shipwright(m, x, y, water=angle)
        added.append(('ShipWright', x, y, group[0]))
        taken.append((x, y))
    return added
