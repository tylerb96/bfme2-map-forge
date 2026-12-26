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
- coast: the sea at every side's back - a coastline of headlands and bays
  along part of the map's edge, land reaching the edge between (Harlindon,
  Rhun), now and then a few skerries offshore.
- isthmus: seas reaching in from the edge between the sides, so the land is
  a neck: for two sides a land bridge between two seas (Gondor between the
  Bay of Belfalas and the Anduin mouths), for more a hub every side's ground
  joins by its own neck.
- bay: a long winding inlet between every two sides, its banks rising in
  cliffs (the Gulf of Lune at the Grey Havens); the land goes round its head.

All but islands keep every base joined by land.

The sea is carved below the map's one water plane (pipeline writes a single
plane at t.water_level); its bed falls away from a narrow wadeable shelf like
the lakes' (terrain._bed). On a fair map every share gets the same coast:
the shapes are built round the bases (which stand on a regular ring) and
their outlines come from folded noise. No coast is an arc round the middle
(tools/natural.py shore_spread measures it): shores swing in and out with
broad noise, gulfs and headlands, their size set by their middle value so
the noise's luck can't leave a disc.
"""
import math
import random

import numpy as np

from companion.generation.feature_scale import fbm, m
# A coast's broad swings in and out stay at full size on a smaller map (only its bays and coves shrink): shorter
# waves averaged out round the middle and the shore read as one arc (knobs shore-coast-2p, nat-7, 2026-12-16).
from mapworkshop.mapkit.earth import fbm as broad_fbm

from companion.generation import odds, region_odds

KINDS = ('continent', 'island_realm', 'inland_sea', 'islands', 'island_chain', 'coast', 'isthmus', 'bay')
# Left to the map at Geography 0: every land kind about as likely as the others.
# From there the dial brings in the region's own odds (region_odds.LAND), all of
# them at 50, and what is really around the spot (geo_odds). Islands with deep
# straits only when chosen (the AI can't fight across water).
AUTO_WEIGHTS = {'continent': .165, 'coast': .131, 'bay': .137, 'isthmus': .143,
                'island_realm': .147, 'inland_sea': .130, 'island_chain': .147}
STRAIT = 420.0                 # the narrowest deep water between two islands
FREE = 0.0                     # set by terrain.build: 0 mirrored .. 1 Wild - how far each side's sea goes its own way
LOOSE = False                  # set by terrain.build: Natural/Wild - the inland sea well off the middle
DIAL = 60.0                    # set by terrain.build: the Terrain dial (the inland sea's chance and reach off the middle)
PATTERN = False                # set by terrain.build: the bases stand off the ring (an island then lies away from its
                               # nearest neighbours, not from the middle)
INNER_LAND = 920.0             # an island's land from its base towards a neighbour (yard and inner farms)
SHORE_MARGIN = 380.0           # land kept beyond a base's farthest farm ring


# Land kinds whose middle - where a great lake goes - is a neck, a bay's head or a strait.
GREAT_LAKE_CLASH = ('isthmus', 'bay', 'islands', 'island_chain')


# A 1v1's two sides walled apart by water (owner 2026-12-01: 1v1s "rarely ... nice open maps, they are
# typically 1-3 lanes"): of 40 Auto 1v1s, island chains (7) and inland seas (6) made 10 of the 12 whose
# narrowest front was under 500 (medians 271 and 326; continent 2,945, coast 2,318) - local/scratch/
# grinder_probe.py. Still drawn for a 1v1, just less often; other player counts unchanged.
ONE_V_ONE = {'island_chain': .4, 'inland_sea': .45, 'island_realm': .7}


def choose(option, seed, water='auto', players=None, teams=None, regions=None, dial=0):
    """The land against the sea. `regions`: how much of each region the spot is, `dial` the Geography setting."""
    if option and option != 'auto':
        return option
    rng = random.Random(seed + 6300)
    weights = region_odds.land(AUTO_WEIGHTS, regions or {}, dial)
    if players == 2 and water != 'lake':            # (a great lake asked for shapes the map itself)
        weights = {k: w * ONE_V_ONE.get(k, 1.0) for k, w in weights.items()}
    if water in ('lake', 'lakes'):
        # The player asked for a lake (or lakes): an inland sea on top would
        # be two water systems fighting - one shape that is neither.
        weights.pop('inland_sea', None)
    if water == 'lake':
        # A great lake fills the middle of a fair map: just where an
        # isthmus has its neck and the bays their heads - it would drown the
        # one land route - and where islands have the strait between them
        # (it only widened the sea: a "great lake" nobody could see).
        for kind in GREAT_LAKE_CLASH:
            weights.pop(kind, None)
    return odds.draw('land_kind', list(weights), list(weights.values()), rng)


def farm_reach(farm_min):
    """How far out a base's farm rings go for a farm-site minimum
    (economy.FARM_RINGS: 3 sites to 700, 7 to 1,100, 10 to 1,460)."""
    from companion.generation.economy import wanted
    n = wanted(farm_min)
    return 700.0 if n <= 3 else 1100.0 if n <= 7 else 1460.0


def start_radius(kind, base):
    """The bases' ring radius (as a share of the map's width) for a kind."""
    # A coast's bases stand a little in from the edge: the sea at their backs.
    return {'island_realm': .27, 'inland_sea': .40, 'islands': .36, 'island_chain': .35,
            'coast': base - .08}.get(kind, base)


def size_factor(kind, owners, bases=0):
    """How much bigger an Auto map is made so the sea fits (islands are
    sized from their geometry instead: island_cells)."""
    if kind == 'island_realm' and max(owners, bases) >= 6:
        # Crowded: room for every base's farms with a coast that still
        # wanders (a tighter realm left 6-8 bases 4-5 farm sites).
        return 1.15
    return {'inland_sea': 1.1, 'island_realm': 1.05, 'coast': 1.12, 'isthmus': 1.1, 'bay': 1.06}.get(kind, 1.0)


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


SCRAP = 250.0 ** 2          # sea pieces smaller than this (world units squared) are scraps, not water


def _no_scraps(water, x):
    """The sea less the scraps of it cut off between the bases' kept ground: one left between two bases' discs came out
    a small, perfectly round pond (review set 2, ettenmoors_2v3 - FAULTS T-12). Unchanged when there are none."""
    from companion.generation.fastflood import flood
    cell = float(x[0, 1] - x[0, 0]) or 10.0
    least = SCRAP / cell ** 2
    left, out = water.copy(), water
    while left.any():
        r, c = np.argwhere(left)[0]
        piece = flood(left, [(r, c)])
        left &= ~piece
        if piece.sum() < least:
            out = out & ~piece
    return out


def sea(kind, x, y, sx, sy, starts, center, extent, seed, fair, teams, farm_min, second_bars=False):
    """Where the sea is (bool), where sandbars cross it (bool), and notes.
    Built round the bases so every base keeps its level ground and farm rings."""
    none = np.zeros(x.shape, bool)
    if kind == 'continent':
        return none, none, dict(kind=kind)
    rng = random.Random(seed + 6310)
    nx, ny = (sx, sy) if fair else (x, y)
    ex, ey = extent
    R = min(ex, ey) / 2
    # On a rectangle the sea's shapes (island, inland sea, coasts, bays) are drawn on the square of the same
    # area and stretched onto it, as the bases were (pipeline: symmetry.stretch) - else a round island in an
    # oblong map leaves the bases at its long ends on the shore. Distances to the bases stay true.
    stretch = (1.0, 1.0)
    X, Y, ring_starts = x, y, starts
    if ex != ey:
        k = math.sqrt(ex * ey)
        stretch, R = (ex / k, ey / k), k / 2
        X, Y = center[0] + (x - center[0]) / stretch[0], center[1] + (y - center[1]) / stretch[1]
        ring_starts = [(center[0] + (px - center[0]) / stretch[0], center[1] + (py - center[1]) / stretch[1])
                       for px, py in starts]
    rho = np.hypot(X - center[0], Y - center[1])
    ang = np.arctan2(Y - center[1], X - center[0])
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

    base_r = float(np.mean([math.dist(s, center) for s in ring_starts]))
    folds = len(teams) if teams else len(starts)
    if kind in ('island_realm', 'inland_sea'):
        # A real coast, not a ring round the middle (Lune, Belfalas, the Sea
        # of Rhun): the shore's radius swings with broad folded noise (great
        # lobes, long headlands), gulfs cut deep into it, finer fray on top,
        # and the whole may lean into an oval or sit off-centre where the map
        # allows (a fair map of 3+ shares must stay n-fold alike).
        rr = _stretched(rng, X, Y, rho, ang, center, R, fair, folds)
        big = broad_fbm(nx, ny, scale=rng.uniform(1200, 2100), seed=seed + 6319, octaves=2)
        gulf = _smooth(.05, .45, broad_fbm(nx, ny, scale=rng.uniform(600, 950), seed=seed + 6320, octaves=2))
        fray = fbm(nx, ny, scale=rng.uniform(200, 300), seed=seed + 6321, octaves=2)
        lobe_fold = folds if fair else rng.choice((1, 2, 2, 3))           # broad lobes for _unround

    if kind == 'island_realm':
        # A fair map's noise is folded into one share's half-wedge, so the
        # lobes must be smaller than that wedge to swing within it; with many
        # shares each lobe repeats 2n times - fewer, softer ones, or the
        # island turns into a cogwheel. (fbm swings about +-.2: these weights
        # move the shore by about a fifth of the map's radius.)
        lobes = fbm(nx, ny, scale=rng.uniform(550, 900), seed=seed + 6322, octaves=2)
        soft = min(1.0, 4 / (folds if fair else 4))
        shore = R * rng.uniform(.8, .9) * (1 + .95 * big + .3 * soft * lobes + .2 * coast + .03 * fray) \
            - R * rng.uniform(.3, .5) * gulf
        # Folded noise barely changes across a narrow share (6-8 players), so
        # the sea also pushes in between the sides (teams, or players - never
        # between teammates): by chance far, or hardly.
        _, gaps = _ring(ring_starts, teams, center)
        toward = np.min([np.abs(_wrap(ang - a)) / max(half, .05) for a, half in gaps], axis=0)
        between = (1 - np.clip(toward, 0, 1)) ** 1.5                                     # 1 mid-gap, 0 at a side's edge
        shore = shore - R * rng.uniform(.12, .3) * between * (1 + 2.5 * np.clip(coast, -.2, .5))
        # The noise's overall level is luck: a low one would sink the shore
        # to the floor below and leave a round island. Keep the shape, set
        # the size: the shore's middle value sits at the island's radius -
        # out beyond the bases' kept ground (which ends ~.8 of the way out),
        # or the two coincide and the island is that ring again.
        band = (rho > R * .55) & (rho < R * .95)
        size = R * rng.uniform(.86, .98)
        shore = _unround(shore + (size - float(np.median(shore[band]))), x, y, ang, center, size, rng, lobe_fold,
                         stretch)
        # Great gulfs run deep into every side's coast (Lune, Belfalas) - one
        # mostly, now and then two, rarely none: the same turn off each
        # side's heading on a fair map, each its own way otherwise.
        sides, _ = _ring(ring_starts, teams, center)
        for _ in range(rng.choices((0, 1, 2), weights=(.1, .65, .25))[0]):
            wide, deep = rng.uniform(.1, .2) * R, rng.uniform(.45, .7) * R
            turn = rng.uniform(-1, 1)
            for h, lo, hi in sides:
                off = turn if fair else rng.uniform(-1, 1)
                a = h + off * math.pi / len(sides) * .9
                along = rho * np.cos(ang - a)
                lat = np.abs(rho * np.sin(ang - a))
                taper = np.sqrt(np.clip((along - deep) / max(R - deep, 1.0), 0, 1))     # a rounded head
                shore = np.where((lat < wide * taper * (1 + 1.5 * np.clip(coast, -.3, .3))) & (along > deep),
                                 np.minimum(shore, along - 1.0), shore)
        # (no hard cap: a shore held at one radius is the very arc to avoid)
        # Never so deep a gulf that a base's ground is cut off from the middle.
        shore = np.maximum(shore, base_r * .72)
        # Kept land: a base's yard and inner farms, as round an inland sea -
        # not its whole farm margin, or the island is only the bases' rings
        # joined: a circle of circles. The farms take the sides and front.
        # Behind a base (away from the middle) only its yard is kept: the
        # sea may come right up to its back, so the bases' kept ground can't
        # trace the island's outline for it.
        behind = np.full(x.shape, np.inf)
        bend = start_dist - np.min([np.hypot(x - px, y - py) for px, py in starts], axis=0)
        for px, py in starts:
            ux, uy = px - center[0], py - center[1]
            u = math.hypot(ux, uy) or 1.0
            d = np.hypot(x - px, y - py)
            out = np.clip(((x - px) * ux + (y - py) * uy) / (u * np.maximum(d, 1.0)), 0, 1)
            behind = np.minimum(behind, d + 260 * out)
        back = 880 + 150 * np.clip(coast / .2, 0, 2)
        if teams and len(starts) >= 6:
            # Teammates side by side take each other's flanks, so a crowded
            # team realm keeps ground behind its bases for their farms too
            # (7 of 30 left a base 5 sites) - out to a noisy distance, so
            # the kept edge wanders and doesn't trace a circle.
            back = np.maximum(back, farm_reach(farm_min) - 60 + 300 * np.clip(coast / .2, -1, 1))
        keep = (behind + bend < back) | (start_dist - bend < 680)   # (the yard, always)
        water = _from_edge((rr > shore) & ~keep)
        # One island: scraps of land the shore left offshore go under (no
        # unreachable ground for a lair or a site).
        from companion.generation.fastflood import flood
        cell = float(x[0, 1] - x[0, 0]) or 10.0
        main = flood(~water, [(int(py // cell), int(px // cell)) for px, py in starts])
        water = ~main
        return water, none, info

    if kind == 'inland_sea':
        # The sea comes up to the bases' inner farm ring (their farms lie to
        # the sides and rear), and a ring of land stays round it.
        sea_r = max(R * .18, base_r - 800.0)
        keep = start_dist < 800.0
        if FREE > 0:
            # Below the fold the sea needn't sit in the middle: off towards one side
            # (the bases' kept ground still holds it back; own dice).
            # Owner 2026-12-12: "inland sea is fine for being roughly centered even at balanced, but could be off center
            # more and more likely as we have lower fairness. the more fair the less likely it is off center": by the
            # Terrain dial, the chance it moves well off (none at Mirror, ~3 in 8 at Balanced, 5 in 8 at Natural, all at
            # Wild) and how far (a fifth of its radius up to most of it, farther the lower); else only a nudge.
            frng = random.Random(seed + 6391)
            low = float(np.clip((90.0 - DIAL) / 80.0, 0, 1))
            off, turn_ = frng.uniform(0, .1) * low * sea_r, frng.uniform(-math.pi, math.pi)
            if frng.random() < low:
                off = sea_r * frng.uniform(.2, .3 + .5 * low)
            ocx, ocy = center[0] + off * math.cos(turn_), center[1] + off * math.sin(turn_)
            rho_off = np.hypot(X - ocx, Y - ocy)
            rr = rr * rho_off / np.maximum(rho, 1.0)          # the stretched distance, from the new middle
            rho = rho_off
            ang = np.arctan2(Y - ocy, X - ocx)
        coast = coast + .6 * fbm(nx, ny, scale=rng.uniform(300, 450), seed=seed + 6313, octaves=3)
        # The sea reaches out between the bases in bays (n lobes on a fair map).
        n = max(2, len(starts))
        heads = [math.atan2(py - center[1], px - center[0]) for px, py in ring_starts]
        toward = np.full(x.shape, np.inf)
        for h in heads:
            toward = np.minimum(toward, np.abs((ang - h + math.pi) % (2 * math.pi) - math.pi))
        bay = np.clip(toward / (math.pi / n), 0, 1)                                     # 0 facing a base, 1 between
        edge = sea_r * (1 + .25 * bay + .8 * big + .35 * coast + .1 * fray) + sea_r * rng.uniform(.4, .7) * gulf
        # (the noise's overall level is luck: set the sea's size by its
        # middle value, or a high one fills it out to the cap below - a disc)
        band = (rho > sea_r * .5) & (rho < sea_r * 1.5)
        size = sea_r * rng.uniform(.82, 1.0)        # (a little inside the bases' kept ground, so the shore is its own)
        edge = _unround(edge + (size - float(np.median(edge[band]))), x, y, ang, center, size, rng, lobe_fold,
                        stretch)
        edge = np.maximum(edge, sea_r * .55)
        edge = np.minimum(edge, R - 800.0 + 400 * fray + 300 * coast)         # a ring of land stays round it
        reach = rr
        if len(ring_starts) == 2:
            # Two sides face each other across a narrow middle - the sea there was a pond (knobs 3.7% of the map) -
            # but the gaps between them are each half the map: the sea runs long across, between the two sides,
            # its reach towards each base unchanged (own dice; on a fair map the same either way, as it is symmetric).
            h2 = math.atan2(ring_starts[1][1] - ring_starts[0][1], ring_starts[1][0] - ring_starts[0][0])
            k2 = random.Random(seed + 6392).uniform(1.6, 2.2)
            reach = rr * np.sqrt(np.cos(ang - h2) ** 2 + (np.sin(ang - h2) / k2) ** 2)
            edge = np.minimum(edge, (R - 650.0 + 300 * coast) * reach / np.maximum(rr, 1.0))   # land still rings it
        water = (reach < edge) & ~keep
        isle = sea_r * rng.uniform(.22, .32)
        if sea_r > 900:
            # an island in the middle, with a shore of its own: the sea's noise alone is as wide as the island, so it
            # came out a round disc with a cliff rim (verification set 2026-12-11, harad_ffa4, ettenmoors_ffa3).
            # The shore breaks at the island's own scale (own dice, so the sea's other draws keep); on a fair map the
            # folded noise is the same from every base already (added lobes made a stamped star of four points).
            irng = random.Random(seed + 6396)
            shore = (1 + .3 * big + .2 * coast
                     + irng.uniform(.3, .45) * fbm(nx, ny, scale=max(120.0, isle * .5), seed=seed + 6397, octaves=3))
            water &= rho > isle * shore
            info['isle'] = isle
        info['sea_r'] = sea_r
        return _no_scraps(water, x), none, info

    if kind in ('coast', 'isthmus', 'bay'):
        shape = {'coast': _coast, 'isthmus': _isthmus, 'bay': _bay}[kind]
        water = shape(rng, x, y, nx, ny, rho, ang, R, start_dist, coast, ring_starts, center, teams, seed, info)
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
    owned, near = [], []
    # Islands of many shapes (owner 2026-12-01: "why are islands still so circular and uniform looking?"): the
    # round core that holds the base and its farms, grown by 2-4 lobes out to the sides and back (headlands,
    # long or crescent islands), bitten by inlets beyond the farms, the whole warped. On a fair map every
    # island takes the same draws, turned with its base, so each is the same shape.
    wx = x + rng.uniform(150, 330) * fbm(nx, ny, scale=rng.uniform(500, 800), seed=seed + 6321, octaves=2)
    wy = y + rng.uniform(150, 330) * fbm(nx + 4100, ny - 2700, scale=rng.uniform(500, 800), seed=seed + 6322, octaves=2)
    if not fair:
        # Below the fold the straits bend: cut along the halfway line between two islands they were ruled, and three
        # or four of them met in a triangle or a diamond of sea (g3458, g3192, visual survey 2026-12-24).
        far = random.Random(seed + 6323)
        wx = wx + far.uniform(600, 1100) * fbm(nx, ny, scale=far.uniform(800, 1300), seed=seed + 6324, octaves=1)
        wy = wy + far.uniform(600, 1100) * fbm(nx - 3300, ny + 5200, scale=far.uniform(800, 1300), seed=seed + 6325, octaves=1)
    for k_, g in enumerate(groups):
        irng = random.Random(seed + 6330 + (0 if fair else 31 * k_))
        d = np.full(x.shape, np.inf)
        bites = []
        others = [s_ for s_ in starts if s_ not in g]
        for px, py in g:
            away = math.atan2(py - center[1], px - center[0])
            if PATTERN and len(others) >= 2:
                # Bases off the ring: away from the middle put every island on the map's rim round one sea - a ring
                # again (owner 2026-12-12). Away from its two nearest neighbours instead: the straits run between them,
                # and the middle may hold an island as well as the sea.
                n2 = sorted(others, key=lambda s_: math.dist(s_, (px, py)))[:2]
                mx_, my_ = sum(s_[0] for s_ in n2) / 2, sum(s_[1] for s_ in n2) / 2
                if math.dist((mx_, my_), (px, py)) > 1.0:
                    away = math.atan2(py - my_, px - mx_)
            qx, qy = px + shift * math.cos(away), py + shift * math.sin(away)
            d = np.minimum(d, np.hypot(wx - qx, wy - qy))
            for _ in range(irng.randint(2, 4)):
                turn = away + irng.uniform(-2.0, 2.0)                  # to the sides and back, never toward the middle
                dist = land_r * irng.uniform(.45, 1.0)
                rad = land_r * irng.uniform(.35, .7)
                lx, ly = qx + dist * math.cos(turn), qy + dist * math.sin(turn)
                d = np.minimum(d, np.hypot(wx - lx, wy - ly) * land_r / rad)
            for _ in range(irng.randint(0, 3)):
                turn = away + irng.uniform(-2.6, 2.6)
                dist = land_r * irng.uniform(.95, 1.25)
                bites.append((qx + dist * math.cos(turn), qy + dist * math.sin(turn), land_r * irng.uniform(.18, .35), px, py))
        for bx, by, br, px, py in bites:                              # inlets, clear of the base's farms
            inlet = (np.hypot(wx - bx, wy - by) < br) & (np.hypot(x - px, y - py) > reach * .95)
            d = np.where(inlet, np.inf, d)
        if len(g) > 1:                                                                   # a team's island joins its bases
            for (ax, ay), (bx, by) in zip(g, g[1:]):
                vx, vy = bx - ax, by - ay
                L2 = vx * vx + vy * vy or 1.0
                tt = np.clip(((wx - ax) * vx + (wy - ay) * vy) / L2, 0, 1)        # (bent as its shores are)
                d = np.minimum(d, np.hypot(wx - (ax + tt * vx), wy - (ay + tt * vy)) * 1.15)
        owned.append(d < land_r * (1 + .24 * coast))
        near.append(d)
    # Where islands overlap (a small map for its bases: 8 players on 580 cells) the ground goes to the nearer one;
    # each kept the overlap before, so the strait below was never cut there and the islands came out one land
    # round a lake (combination sweep S11). Ground only one island reaches is unchanged.
    if len(owned) > 1:
        nearest = np.argmin(np.stack(near), axis=0)
        owned = [mine & (nearest == k) for k, mine in enumerate(owned)]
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
    if not fair:                                # no crumbs of land off its shores, no puddles of sea inside them
        from companion.generation.fastflood import flood
        water = _no_scraps(~flood(~water, [(int(py // cell), int(px // cell)) for px, py in starts]), x)
        land = ~water
    hearts = _hearts(groups, center, (x[0, 0], y[0, 0], x[0, -1], y[-1, 0]), gap, fair, seed) \
        if kind == 'island_chain' and second_bars and len(groups) >= 3 else []
    if hearts:
        heart_land = np.zeros(x.shape, bool)
        for k_, heart in enumerate(hearts):
            shape = _heart_land(x, y, nx, ny, heart, center, len(groups), fair, seed + (0 if fair else 37 * k_))
            heart_land |= shape & (start_dist > 650.0 + gap)
        land &= distance_to(heart_land) * cell > gap        # a strait round it: the islands' inner shores give way
        water = ~(land | heart_land) & ~keep
        land = ~water
        info['hearts'] = [(round(h['x']), round(h['y']), round(h['r']), h['kind']) for h in hearts]
    islets = _islets(x, y, wx, wy, land, groups, center, R, fair, gap, seed)
    if islets:
        for ix, iy, ir, _ in islets:
            water &= ~((np.hypot(wx - ix, wy - iy) < ir * (1 + .25 * coast)) & (distance_to(land) * cell > gap))
        info['islets'] = [(round(ix), round(iy), round(ir), k) for ix, iy, ir, k in islets]
        info['islets_fair'] = bool(fair)
    if hearts:                                  # what each heart holds, as an islet does (HEART_PRIZES)
        prng = random.Random(seed + 6420)
        info['heart_prizes'] = [(round(h['x']), round(h['y']), round(min(h['r'], 560.0)), k) for h in hearts for k in
                                [prng.choices([k for k, _ in HEART_PRIZES], weights=[w for _, w in HEART_PRIZES])[0]]]
        info['islets_fair'] = bool(fair)
    bars = np.zeros(x.shape, bool)
    if kind == 'island_chain':
        # Sandbars: between each island and the next round the map, a shallow
        # wadeable bar where they come closest, winding a little.
        cents = [(float(np.mean([p[0] for p in g])), float(np.mean([p[1] for p in g]))) for g in groups]
        order = sorted(range(len(cents)), key=lambda k: math.atan2(cents[k][1] - center[1], cents[k][0] - center[0]))
        pairs = list(zip(order, order[1:] + order[:1])) if len(order) > 2 else [(order[0], order[1])]
        width = rng.uniform(140, 200)
        wind = fbm(nx, ny, scale=500, seed=seed + 6312, octaves=2) * 90
        # A natural shoal, not a ruled stripe (owner 2026-12-08: "too many and too long of fords ... like spaghetti";
        # the bars were even bands with straight edges, side by side across the strait): each bows with the current,
        # swells and narrows along its length (never under .75 of its width: an army's way), its edges frayed; carve()
        # shelves its sides below wading depth and lifts stretches of its crest nearer the surface, pale sand under a
        # hand of water (_bar_lift) - never above it: dry islets on a bar, or a bar broader than before, read as a
        # narrow lane in the flow measure and turned two crossings into 'one way'. Own dice; on a mirrored map every
        # bar bows alike.
        brng = random.Random(seed + 6341)
        swell = np.clip(1 + 1.6 * fbm(nx, ny, scale=brng.uniform(260, 380), seed=seed + 6342, octaves=2), .75, 1.1)
        fray = 110 * fbm(nx, ny, scale=brng.uniform(90, 140), seed=seed + 6343, octaves=2)
        info['_bar_lift'] = np.clip((fbm(nx, ny, scale=brng.uniform(130, 190), seed=seed + 6344, octaves=2) + .02) * 20, 0, 1.6)
        fair_bow = brng.uniform(-.14, .14)
        for a, b in pairs:
            (ax, ay), (bx, by) = min(((p, q) for p in groups[a] for q in groups[b]), key=lambda pq: math.dist(*pq))
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy or 1.0
            length = math.sqrt(L2)
            raw = ((x - ax) * vx + (y - ay) * vy) / L2
            tt = np.clip(raw, 0, 1)
            bow = (fair_bow if fair else brng.uniform(-.14, .14)) * length * np.sin(tt * math.pi)
            across = ((x - ax) * vy - (y - ay) * vx) / length - bow       # from the bowed line, signed
            beyond = (raw - tt) * length                                   # past either end
            off = np.hypot(across, beyond)
            bars |= off + wind * np.sin(tt * math.pi) < width / 2 * swell + fray     # the whole line; only water on it is raised
        info['bars'] = len(pairs)
        for heart in hearts:
            # Every island by a heart has its own bar to it: the way across the map, and a second way to a neighbour.
            for a in heart['groups']:
                p = min(groups[a], key=lambda s_: math.dist(s_, (heart['x'], heart['y'])))
                bow = fair_bow if fair else _bow_clear(brng.uniform(-.14, .14), p, (heart['x'], heart['y']), starts)
                bars |= _bar_band(x, y, p, (heart['x'], heart['y']), bow, width / 2, (swell, fray))
                info['bars'] += 1
        joined = []
        for i_, h in enumerate(hearts):
            if h['kind'] in ('stones', 'lagoon'):            # shoals between the stones; a lagoon armies can wade
                bars |= np.hypot(x - h['x'], y - h['y']) < h['r'] * .8 + fray
            for h2 in hearts[:i_]:                           # hearts side by side: a bar between, so the way goes on
                if math.dist((h['x'], h['y']), (h2['x'], h2['y'])) - h['r'] - h2['r'] < HEARTS_APART \
                        and len(set(h['groups']) & set(h2['groups'])) >= 2:
                    ends = (h['x'], h['y']), (h2['x'], h2['y'])
                    bars |= _bar_band(x, y, *ends, _bow_clear(brng.uniform(-.14, .14), *ends, starts), width / 2, (swell, fray))
                    info['bars'] += 1
                    joined.append((i_, hearts.index(h2)))
        if hearts and not fair:
            for p, q in _missing_ways(groups, hearts, pairs, joined, center):
                bars |= _bar_band(x, y, p, q, _bow_clear(brng.uniform(-.1, .1), p, q, starts), width / 2, (swell, fray))
                info['bars'] += 1
        if second_bars and not hearts:
            more = _second_bars(x, y, land, owned, groups, pairs, bars, center, fair, width, seed, (swell, fray))
            bars |= more
            info['bars'] += int(more.any())
        water, spits = _spits(x, y, nx, ny, water, bars, seed)
        if spits:
            info['spits'] = spits
    return water, bars, info


HEART_LEAST = 260.0      # a heart's smallest radius: room for a site and a fight round it
HEART_MOST = 1050.0
HEART_DOOR = 1150.0      # a bar to a heart keeps this far from every other island's bases
HEARTS_APART = 1700.0    # two hearts with this much sea between, or less, are joined (_spits reach out along a long bar)
HEART_PRIZES = (('site', .55), ('lair', .15), ('nest', .15), ('expansion', .15))      # (what stands on a heart, chance)
HEART_KINDS = (('isle', .4, 0.0), ('lagoon', .3, 520.0), ('stones', .3, 430.0))     # (kind, chance, least radius)


def _hearts(groups, center, box, gap, fair, seed):
    """No one's islands, where three or more players' islands meet (owner 2026-12-26: "focus on the island chain
    issue"). The sandbars ran only from each island to the next round the map, round an empty sea: nobody could reach
    a player across it but through a neighbour's base (88 of 98 failures of flowmeasure.across in the stress test),
    and every chain was the same wheel. A heart has a bar to each island round it: a way across, and ground to fight for.
    The places are the corners of the bases' Voronoi cells - the points as far as can be from three bases: the middle
    of a ring, the crossings of a grid, the gaps round a dice's middle base. Returns [dict(x, y, r, kind, groups)]."""
    rng = random.Random(seed + 6400)
    bases = [(p, k) for k, g in enumerate(groups) for p in g]
    x0, y0, x1, y1 = box
    found = []
    for i in range(len(bases)):
        for j in range(i + 1, len(bases)):
            for k in range(j + 1, len(bases)):
                (ax, ay), (bx, by), (cx, cy) = bases[i][0], bases[j][0], bases[k][0]
                d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
                if abs(d) < 1e-6 or len({bases[i][1], bases[j][1], bases[k][1]}) < 3:
                    continue
                a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
                px = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
                py = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
                far = math.dist((px, py), (ax, ay))
                if min(math.dist((px, py), p) for p, _ in bases) < far - 1:
                    continue
                if min(px - x0, py - y0, x1 - px, y1 - py) > 900:
                    found.append((far, px, py))
    if fair:                                    # the shares are turned copies: one heart, in the very middle
        found = [(min(math.dist(center, p) for p, _ in bases), *center)]
    out = []
    for far, px, py in sorted(found, reverse=True):
        most = min(far - 650.0 - gap - 40, HEART_MOST)
        if most < HEART_LEAST or any(math.dist((px, py), (h['x'], h['y'])) < h['r'] + most * .6 + gap for h in out):
            continue
        kinds = [(k, w) for k, w, least in HEART_KINDS if most * .8 >= least and not (fair and k == 'lagoon' and len(groups) > 4)]
        kind = rng.choices([k for k, _ in kinds], weights=[w for _, w in kinds])[0]
        r = max(HEART_LEAST, most * rng.uniform(.62, .9) if kind == 'isle' else most * rng.uniform(.8, 1.0))
        near = sorted({k for p, k in bases if math.dist(p, (px, py)) < far * 1.3})
        out.append(dict(x=px, y=py, r=r, kind=kind, groups=near, at=bases[0][0]))
    # An island in a corner may have no heart of its own (its place was taken by a bigger one nearby): a bar to the
    # nearest it can reach without passing another's door.
    for k, g in enumerate(groups):
        if out and not any(k in h['groups'] for h in out):
            ways = [(math.dist(p, (h['x'], h['y'])) - h['r'], n) for n, h in enumerate(out) for p in g
                    if all(_off_line(q, p, (h['x'], h['y'])) > HEART_DOOR for q, k2 in bases if k2 != k)]
            if ways:
                out[min(ways)[1]]['groups'].append(k)
    return out


def _missing_ways(groups, hearts, ring, joined, center):
    """The bars a free-for-all's chain still lacks: for every two players who aren't neighbours, a way over the bars that
    keeps out of everyone else's core and isn't too long (the rule flowmeasure.across judges the finished map by). A pair
    with none gets the shortest bars that make one. Returns [(point, point)]."""
    from companion.generation import flowmeasure as fm
    if len(groups) < 4 or any(len(g) > 1 for g in groups):
        return []
    at = [g[0] for g in groups] + [(h['x'], h['y']) for h in hearts]
    n, core = len(groups), fm.core_radii([g[0] for g in groups])
    have = {tuple(sorted(e)) for e in ring} | {(g, n + k) for k, h in enumerate(hearts) for g in h['groups']}
    have |= {tuple(sorted((n + a, n + b))) for a, b in joined}
    s = np.linspace(0, 1, 25)[:, None]
    line = {(a, b): np.array(at[a]) * (1 - s) + np.array(at[b]) * s for b in range(len(at)) for a in range(b)}
    away = {e: np.stack([np.hypot(*(l - at[q]).T) for q in range(n)]) for e, l in line.items()}     # from every base
    out = []
    for i, j in sorted(fm.far_pairs(at[:n], center), key=lambda p: math.dist(at[p[0]], at[p[1]])):
        cost = {}
        for (a, b), d in away.items():
            if any(e < n and e not in (i, j) for e in (a, b)):
                continue                                                    # never through someone else's base
            near = np.minimum(d[i], d[j])
            if any(((d[q] < core[q] + 60) & (d[q] < near)).any() for q in range(n) if q not in (i, j)):
                continue
            length = math.dist(at[a], at[b])
            # a new bar costs more than one that is there; one straight from base to base, a causeway, the most
            cost[a, b] = (length, length if (a, b) in have else length * 1.6 + (2500 if b < n else 300))
        best = {i: (0.0, 0.0, [i])}
        todo = {i}
        while todo:
            a = min(todo, key=lambda k: best[k][0])
            todo.discard(a)
            for e, (length, price) in cost.items():
                if a in e:
                    b = e[0] if e[1] == a else e[1]
                    c, l, way = best[a][0] + price, best[a][1] + length, best[a][2] + [b]
                    if l < 1.5 * math.dist(at[i], at[j]) and (b not in best or c < best[b][0]):
                        best[b] = (c, l, way)
                        todo.add(b)
        if j in best:
            for a, b in zip(best[j][2], best[j][2][1:]):
                e = (min(a, b), max(a, b))
                if e not in have:
                    have.add(e)
                    out.append((at[a], at[b]))
    return out


def _off_line(q, a, b):
    """How far q lies from the line a-b."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    s = min(1.0, max(0.0, ((q[0] - a[0]) * vx + (q[1] - a[1]) * vy) / (vx * vx + vy * vy or 1.0)))
    return math.dist(q, (a[0] + s * vx, a[1] + s * vy))


def _heart_land(x, y, nx, ny, heart, center, shares, fair, seed):
    """A heart's ground: an 'isle' of lobes and coves; a 'lagoon', a broken ring of land round shallow water; or
    'stones', a loose cluster of small isles on one shoal. On a fair map its shores come from the folded noise."""
    rng = random.Random(seed + 6410)
    hx, hy, r = heart['x'], heart['y'], heart['r']
    # (A fair map's folded noise repeats round the middle: broad and soft there, or the isle is a paper snowflake.)
    wob = fbm(nx, ny, scale=max(260.0, r * 1.2) if fair else max(150.0, r * .7), seed=seed + 6411, octaves=2 if fair else 3)
    fine = fbm(nx + 1900, ny - 800, scale=max(90.0, r * .3), seed=seed + 6412, octaves=2) * (.4 if fair else 1)
    if fair and heart['kind'] == 'isle':
        # The one isle everybody shares needn't be a turned copy of itself: with folded shores it was a drawn circle or a
        # snowflake, with six and seven players (2026-12-26). Coves and capes of its own, small enough to favour no one.
        wob = .3 * wob + .75 * fbm(x, y, scale=max(240.0, r * .8), seed=seed + 6413, octaves=3)
        fine = .3 * fine + .6 * fbm(x, y, scale=max(100.0, r * .28), seed=seed + 6414, octaves=2)
    dx, dy = x - hx, y - hy
    if not fair:                                # an oval, turned any way
        turn, squeeze = rng.uniform(0, math.pi), rng.uniform(1.0, 1.45)
        u, v = dx * math.cos(turn) + dy * math.sin(turn), -dx * math.sin(turn) + dy * math.cos(turn)
        rho = np.hypot(u / math.sqrt(squeeze), v * math.sqrt(squeeze))
    else:
        rho = np.hypot(dx, dy)
    shore = r * (1 + .9 * wob + .35 * fine)
    if heart['kind'] == 'isle':
        return rho < shore
    ang = np.arctan2(dy, dx)
    if heart['kind'] == 'lagoon':
        n = shares if fair else rng.randint(2, 3)
        first = rng.uniform(-math.pi, math.pi)
        if fair:                                # the breaks between the bars' landfalls, the same for every share
            first = math.atan2(*reversed([c - o for c, o in zip(heart['at'], (hx, hy))])) + math.pi / n
        gate = np.min([np.abs(_wrap(ang - first - 2 * math.pi * k / n)) for k in range(n)], axis=0) * rho
        inner = r * (.42 + .5 * wob)
        return (rho < shore) & (rho > inner) & (gate > rng.uniform(90, 130) * (1 + 1.5 * fine))
    n = shares if fair else rng.randint(3, 5)
    first = math.atan2(heart['at'][1] - hy, heart['at'][0] - hx) if fair else rng.uniform(-math.pi, math.pi)
    land = np.zeros(x.shape, bool)
    for k in range(n):
        a = first + 2 * math.pi * k / n + (0 if fair else rng.uniform(-.3, .3))
        out_, size = (.68, .32) if fair else (rng.uniform(.5, .8), rng.uniform(.24, .42))
        size = min(size, .62 * out_ * math.sin(math.pi / n) + .06) if fair else size
        land |= np.hypot(x - hx - out_ * r * math.cos(a), y - hy - out_ * r * math.sin(a)) \
            < max(170.0, size * r) * (1 + 1.1 * wob + .5 * fine)
    return land


BAR_LONG = 900.0     # a sandbar wades at most this far: a longer strait gets spits of land out from both shores


def _spits(x, y, nx, ny, water, bars, seed):
    """Roadmap P1.W3 (owner: "too many and too long of fords"; use bridges or require boats): a bar across a wide
    strait waded 2,500 and more - a 6-player chain's two rows of islands, joined at the row ends across the middle
    channel (local/scratch/island_fords.py). Where a bar's water runs longer than BAR_LONG, the land reaches out
    along it from both shores - a spit, broad at its root and narrowing - and the sandbar is the last stretch between
    the two tips (a tombolo's shape). The islands are joined as before, by the same bars. Noise on the folded
    coordinates, so a mirrored map's spits match. Returns (water, the spits made)."""
    from companion.generation.terrain import distance_to
    from companion.generation.fastflood import flood
    cell = float(x[0, 1] - x[0, 0]) or 10.0
    wet = bars & water
    if not wet.any():
        return water, 0
    fray = fbm(nx, ny, scale=150.0, seed=seed + 6351, octaves=2)
    land = ~water
    near_land = land.copy()
    near_land[1:] |= land[:-1]; near_land[:-1] |= land[1:]; near_land[:, 1:] |= land[:, :-1]; near_land[:, :-1] |= land[:, 1:]
    left, made = wet.copy(), 0
    add = np.zeros(water.shape, bool)
    while left.any():
        r0, c0 = np.argwhere(left)[0]
        comp = flood(wet, [(int(r0), int(c0))])
        left &= ~comp
        rr, cc = np.nonzero(comp)
        if len(rr) < 20:
            continue
        r1, r2, c1, c2 = max(rr.min() - 40, 0), rr.max() + 41, max(cc.min() - 40, 0), cc.max() + 41
        sub = comp[r1:r2, c1:c2]
        d = np.full(sub.shape, np.inf)
        front = sub & near_land[r1:r2, c1:c2]
        k = 0
        while front.any():
            d[front] = k
            k += 1
            g = front.copy()
            g[1:] |= front[:-1]; g[:-1] |= front[1:]; g[:, 1:] |= front[:, :-1]; g[:, :-1] |= front[:, 1:]
            front = g & sub & np.isinf(d)
        half = (k - 1) * cell                       # the farthest a bar cell lies from either shore
        if 2 * half <= BAR_LONG:
            continue
        cut = half - BAR_LONG / 2
        dd = d * cell
        grow = np.zeros(sub.shape, bool)
        for frac, w in ((1 / 3, 300.0), (2 / 3, 220.0), (1.0, 140.0)):     # broad at the root, narrowing to the tip
            core = sub & (dd <= frac * cut)
            if core.any():
                grow |= distance_to(core) * cell < w + 70 * fray[r1:r2, c1:c2]
        add[r1:r2, c1:c2] |= grow & ~(sub & (dd > cut))    # never over the bar's own last stretch
        made += 1
    return water & ~add, made



ISLET_COUNTS = ((0, .3), (1, .3), (2, .25), (3, .15))   # a free map's islets (a fair map: one per strait, or one mid-sea)
# What an islet holds (owner 2026-12-01: "They can also have lairs or nests on them or just be a good spot for
# another fortress"), its chance and its size: a capturable site, a lair, a nest of lairs, or room to build.
ISLET_KINDS = (('site', .4, (230.0, 420.0)), ('lair', .25, (260.0, 420.0)), ('nest', .15, (420.0, 600.0)),
               ('expansion', .2, (550.0, 750.0)))


def _islets(x, y, wx, wy, land, groups, center, R, fair, gap, seed):
    """Islets with no base (owner 2026-12-01: "why aren't there ever islands generated that don't have a fortress,
    like smallish islands with an outpost or something?"): small islands out in the open sea, each kept a strait
    from every island, for a prize to stand on (pipeline: islet_prizes). A fair map puts one in each strait
    between neighbouring islands, at the same distance from the middle - or one in the middle - so every side is
    as near one as the others. Returns [(x, y, radius, kind)]."""
    from companion.generation.terrain import distance_to
    rng = random.Random(seed + 6350)
    cell = float(x[0, 1] - x[0, 0]) or 10.0
    sea_d = distance_to(land) * cell
    h, w = land.shape

    def room(px, py, r):
        c, rr = int(round(px / cell)), int(round(py / cell))
        if not (0 <= rr < h and 0 <= c < w):
            return False
        # a whole strait from every island (half of one left wadeable water round an islet in a 2-player strait: the
        # islands joined on foot - knobs sea-islands-2p)
        return sea_d[rr, c] > r + gap + 60 and min(px, py, x[0, -1] - px, y[-1, 0] - py) > r + 250

    def kind_and_r():
        k = rng.choices([k for k, _, _ in ISLET_KINDS], weights=[wt for _, wt, _ in ISLET_KINDS])[0]
        return k, rng.uniform(*dict((k_, r_) for k_, _, r_ in ISLET_KINDS)[k])

    cents = [(float(np.mean([p[0] for p in g])), float(np.mean([p[1] for p in g]))) for g in groups]
    out = []
    if fair:
        style = rng.choices(['straits', 'middle', 'none'], weights=[.5, .35, .15])[0]
        kind, r = kind_and_r()
        if style == 'straits' and len(cents) >= 2:
            heads = sorted(math.atan2(cy - center[1], cx - center[0]) for cx, cy in cents)
            mids = [(a + ((b if b > a else b + 2 * math.pi) - a) / 2) for a, b in zip(heads, heads[1:] + heads[:1])]
            if len(cents) == 2:
                mids = mids[:2]
            frac = rng.uniform(.35, .6)
            spots = [(center[0] + frac * R * math.cos(a), center[1] + frac * R * math.sin(a)) for a in mids]
            if all(room(px, py, r) for px, py in spots):
                out = [(px, py, r, kind) for px, py in spots]
        if style != 'none' and not out and room(center[0], center[1], r):     # no room in the straits: mid-sea
            out.append((center[0], center[1], r, kind))
        return out
    n = rng.choices([c for c, _ in ISLET_COUNTS], weights=[wt for _, wt in ISLET_COUNTS])[0]
    for _ in range(n):
        kind, r = kind_and_r()
        for _try in range(40):
            px, py = rng.uniform(.1, .9) * x[0, -1], rng.uniform(.1, .9) * y[-1, 0]
            if room(px, py, r) and all(math.dist((px, py), (qx, qy)) > r + qr + gap for qx, qy, qr, _ in out):
                out.append((px, py, r, kind))
                break
    return out


SECOND_BAR_APART = 600.0     # a second bar's crossing at least this far from every first bar's
SECOND_BAR_TRIES = 24       # crossings tried, nearest first, for one clear of every first bar
SECOND_BAR_MIN = 350.0      # failing that the clearest, if at least this far from every first bar


def _second_bars(x, y, land, owned, groups, pairs, bars, center, fair, width, seed, edge=(1.0, 0.0)):
    """Map flow F3 (step 23d; owner: 1v1 and FFA almost never meat grinders):
    a second, short sandbar between two neighbouring islands, where their
    shores come close a second time - SECOND_BAR_APART from every first bar
    along its whole length (failing that the clearest, SECOND_BAR_MIN at
    least: never alongside one), its mirrored copies too, up to 2,500 along. A real bar: a short
    wading strip from shore to shore across the strait, never a line ruled
    across open sea. On a mirrored map the first pair's bar is turned to
    every pair (a 1v1: to the far side too). Own dice. Returns its mask."""
    from companion.generation.terrain import distance_to
    rng = random.Random(seed + 6330)
    cell = float(x[0, 1] - x[0, 0]) or 10.0
    water = ~land
    shore = land & (np.roll(water, 1, 0) | np.roll(water, -1, 0) | np.roll(water, 1, 1) | np.roll(water, -1, 1))
    out = np.zeros(x.shape, bool)
    first = bars & water
    from_first = distance_to(first) * cell if first.any() else np.full(x.shape, 1e9)
    todo = pairs[:1] if fair else pairs
    for a, b in todo:
        crossing = bars & water
        mine, theirs = shore & owned[a], shore & owned[b]
        ra, ca = np.nonzero(mine)
        rb, cb = np.nonzero(theirs)
        if not len(ra) or not len(rb) or not crossing.any():
            continue
        # The first bar's crossing nearest these two islands.
        rc, cc = np.nonzero(crossing)
        pa = np.stack([x[ra, ca], y[ra, ca]], 1)[::3]
        pb = np.stack([x[rb, cb], y[rb, cb]], 1)[::3]
        pc = np.stack([x[rc, cc], y[rc, cc]], 1)
        mid = pa.mean(0) / 2 + pb.mean(0) / 2
        c0 = pc[np.argmin(np.hypot(*(pc - mid).T))]
        # Clear of every first bar along its whole length, at both shores: measured from the bar's middle alone, a
        # long bar's own landfall lay inside the 700 and the second bar came ashore right beside it - two bands
        # side by side, one way across (owner 2026-12-08: "parallel adjacent fords right next to each other").
        first_gap = float(np.min(np.hypot(*(pb - c0).T)))      # the strait's width at the first bar
        from_bars = distance_to(crossing) * cell
        far = np.hypot(*(pa - c0).T)
        pa = pa[(from_bars[ra, ca][::3] > SECOND_BAR_MIN) & (far < 2500)]
        pb = pb[from_bars[rb, cb][::3] > SECOND_BAR_MIN]
        if not len(pa) or not len(pb):
            continue
        d = np.hypot(pa[:, None, 0] - pb[None, :, 0], pa[:, None, 1] - pb[None, :, 1])
        j = np.argmin(d, axis=1)
        gap = d[np.arange(len(pa)), j]
        ok = gap < max(600.0, 2.5 * first_gap)
        if not ok.any():
            continue
        score = gap + np.array([rng.uniform(0, 80) for _ in range(len(gap))])
        order = [int(k) for k in np.argsort(np.where(ok, score, np.inf)) if ok[k]]
        # Never beside a first bar (owner 2026-12-08: "parallel adjacent fords right next to each other ... either
        # make one wide one or just use one"), and on a mirrored map not its turned copies either: the nearest
        # crossing whose every copy keeps SECOND_BAR_APART from every first bar. Dropping a copy instead left the
        # pair one way across, and terrain._second_ways then laid long shoals round it - spaghetti.
        fallback = None                                        # (clearance, bands): the clearest, if none is clear
        for k in order[:SECOND_BAR_TRIES]:
            p, q = pa[k], pb[j[k]]
            u = (q - p) / max(float(np.hypot(*(q - p))), 1.0)
            p, q = p - 90 * u, q + 90 * u                      # a little onto each shore
            cand = [(p, q)]
            if fair:
                n = len(groups) if len(groups) > 2 else 2
                cand = []
                for m_ in range(n):
                    ang = 2 * math.pi * m_ / n
                    c_, s_ = math.cos(ang), math.sin(ang)
                    turn = lambda v: np.array((center[0] + (v[0] - center[0]) * c_ - (v[1] - center[1]) * s_,  # noqa: E731
                                               center[1] + (v[0] - center[0]) * s_ + (v[1] - center[1]) * c_))
                    cand.append((turn(p), turn(q)))
            bow = rng.uniform(-.25, .25)                       # a bar bows with the current (the copies alike)
            bands = [_bar_band(x, y, p_, q_, bow, width * .6, edge) for p_, q_ in cand]   # a little broader than the first
            clear = min((float(from_first[band & water].min()) if (band & water).any() else 1e9) for band in bands)
            if clear >= SECOND_BAR_APART:
                fallback = (clear, bands)
                break
            if clear >= SECOND_BAR_MIN and (fallback is None or clear > fallback[0]):
                fallback = (clear, bands)
        # None clear by SECOND_BAR_APART: the clearest still well apart (a 1v1 left with one bar otherwise).
        if fallback is not None:
            for band in fallback[1]:
                out |= band
    return out


def _bow_clear(bow, p, q, starts):
    """A bar's bow, turned away from the base it passes nearest, and less of it where even so it would come nearer than
    a straight one: a bar bowed into someone's yard is no way across (island chains, 8 players, 2026-12-26)."""
    vx, vy = q[0] - p[0], q[1] - p[1]

    def room(b):
        line = [(p[0] + s * vx - vy * b * math.sin(s * math.pi), p[1] + s * vy + vx * b * math.sin(s * math.pi))
                for s in (.2, .35, .5, .65, .8)]
        return min((math.dist(a, s_) for a in line for s_ in starts if s_ not in (p, q)), default=1e9)
    straight = room(0.0)
    for b in (bow, -bow, bow / 2, -bow / 2, bow / 4, -bow / 4):
        if room(b) >= min(straight, 1550.0):
            return b
    return 0.0


def _bar_band(x, y, p, q, bow, half, edge=(1.0, 0.0)):
    """A sandbar's band from p to q, bowed sideways by `bow` of its length at the middle, `half` either side -
    times edge[0] (its swell) plus edge[1] (its fray), as the first bars are: not a ruled stripe."""
    vx, vy = q[0] - p[0], q[1] - p[1]
    L2 = vx * vx + vy * vy or 1.0
    tt = np.clip(((x - p[0]) * vx + (y - p[1]) * vy) / L2, 0, 1)
    b = bow * math.sqrt(L2)
    cx_ = p[0] + tt * vx - vy / math.sqrt(L2) * b * np.sin(tt * math.pi)
    cy_ = p[1] + tt * vy + vx / math.sqrt(L2) * b * np.sin(tt * math.pi)
    return np.hypot(x - cx_, y - cy_) < half * edge[0] + edge[1]


def _smooth(a, b, v):
    t = np.clip((v - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _stretched(rng, x, y, rho, ang, center, R, fair, folds):
    """The distance from the middle as a shore sees it: squeezed across a
    turned axis (an oval, never larger than the plain distance) and, on a
    map that needn't be shared alike, measured from a point a little off
    the middle. A fair map of 3+ shares keeps the plain distance (an oval
    would favour some shares); a 1v1's two halves still match an oval."""
    squeeze, turn = rng.uniform(1.1, 1.5), rng.uniform(0, math.pi)
    ox, oy = rng.uniform(-1, 1) * .06 * R, rng.uniform(-1, 1) * .06 * R
    if fair and folds != 2:
        return rho
    if not fair:
        rho = np.hypot(x - center[0] - ox, y - center[1] - oy)
        ang = np.arctan2(y - center[1] - oy, x - center[0] - ox)
    return rho * np.sqrt(np.cos(ang - turn) ** 2 + (np.sin(ang - turn) * squeeze) ** 2)


def _unround(field, x, y, ang, center, radius, rng, fold, stretch=(1.0, 1.0)):
    """A shore radius field made to swing at large scale: sampled round a
    circle at `radius` and smoothed over ~30 degrees (fray and small bays
    don't count), its spread (std / mean) is raised to a target drawn
    between .1 and .16 by adding broad lobes - `fold` of them round the map
    (a fair map's share count, so each share gets the same), at a turn set
    by chance. Whatever luck the noise had, the shore is never near an arc."""
    want = rng.uniform(.1, .16)
    turn = rng.uniform(0, 2 * math.pi)
    cell = float(x[0, 1] - x[0, 0]) or 10.0
    h, w = field.shape
    a = np.linspace(0, 2 * math.pi, 180, endpoint=False)
    cols = np.clip(((center[0] + radius * stretch[0] * np.cos(a)) / cell).astype(int), 0, w - 1)
    rows = np.clip(((center[1] + radius * stretch[1] * np.sin(a)) / cell).astype(int), 0, h - 1)
    ring = field[rows, cols]
    k = np.ones(15) / 15
    broad = np.convolve(np.concatenate([ring[-7:], ring, ring[:7]]), k, mode='valid')
    spread = float(broad.std() / max(float(broad.mean()), 1.0))
    if spread >= want:
        return field
    amp = radius * math.sqrt(2 * (want * want - spread * spread))
    return field + amp * np.cos(fold * (ang - turn))


def _ring(starts, teams, center):
    """The sides round the ring in turn - [(heading, -span, +span)], a team's
    bases spread either side of its heading - and the gaps between
    neighbouring sides: [(angle, half its width)], gap k after side k."""
    cx, cy = center
    sides = []
    for o in owners_of(starts, teams):
        angs = [math.atan2(starts[i][1] - cy, starts[i][0] - cx) for i in o]
        h = math.atan2(sum(math.sin(a) for a in angs), sum(math.cos(a) for a in angs))
        offs = [_wrap(a - h) for a in angs]
        sides.append((h, min(offs), max(offs)))
    sides.sort(key=lambda s: s[0])
    gaps = []
    for k, (h, lo, hi) in enumerate(sides):
        h2, lo2, _ = sides[(k + 1) % len(sides)]
        span = (h2 + lo2 - (h + hi)) % (2 * math.pi) or 2 * math.pi
        gaps.append((h + hi + span / 2, span / 2))
    return sides, gaps


def _from_edge(water):
    """Only the sea that comes in from the map's edge: a piece cut off by the
    bases' kept ground would be a lake in the middle (the inland sea's look,
    not this one's)."""
    from companion.generation.fastflood import flood
    h, w = water.shape
    rim = [(r, c) for r in (0, h - 1) for c in range(w)] + [(r, c) for c in (0, w - 1) for r in range(h)]
    return flood(water, [p for p in rim if water[p]])


def _coast(rng, x, y, nx, ny, rho, ang, R, start_dist, coast, starts, center, teams, seed, info):
    """The sea at every side's back: a coastline a little behind the bases'
    ring, turning out to the map's edge part way into each gap, so land
    reaches the edge between two sides' coasts (not an island realm)."""
    sides, gaps = _ring(starts, teams, center)
    base_r = float(np.mean([math.dist(s, center) for s in starts]))
    cover = rng.uniform(.2, .42)              # of each gap, from either side: under half, so the coasts never meet
    inner = base_r + rng.uniform(350, 750)    # the shore behind the bases
    bays = coast + .55 * fbm(nx, ny, scale=rng.uniform(320, 480), seed=seed + 6315, octaves=3)
    shore = np.full(x.shape, np.inf)
    # Below the fold each side's coast goes its own way: nearer or farther
    # behind its base, wider or narrower along the edge (own dice).
    frng = random.Random(seed + 6390)
    side_k = [(1 + FREE * frng.uniform(-.3, .45), 1 + FREE * frng.uniform(-.6, .6)) for _ in sides]
    for k, (h, lo, hi) in enumerate(sides):
        d = _wrap(ang - h)
        far, wide = side_k[k]
        ck = min(.48, max(.05, cover * wide))
        w = np.where(d >= 0, hi + ck * 2 * gaps[k][1], -lo + ck * 2 * gaps[k - 1][1])
        turn = _smooth(.45, 1.0, np.abs(d) / np.maximum(w, 1e-6) + .18 * bays)
        ik = base_r + (inner - base_r) * far
        shore = np.minimum(shore, ik + (R * 1.6 - ik) * turn)
    shore = shore + rng.uniform(220, 340) * bays    # (full height: the bays' waves shrink, their reach in and out doesn't)                                      # headlands and bays
    # ...and the shore behind the bases no arc round the middle: broad swings
    # in and out, and now and then a deep gulf.
    big = broad_fbm(nx, ny, scale=rng.uniform(1200, 2000), seed=seed + 6319, octaves=2)
    gulf = _smooth(.2, .65, broad_fbm(nx, ny, scale=rng.uniform(600, 900), seed=seed + 6320, octaves=2))
    shore = shore + rng.uniform(1400, 2400) * big - rng.uniform(400, 800) * gulf   # (full size: broad_fbm)
    # (never into the middle: a coast, not an inland sea - its floor wandering too, else a shore pushed down onto it
    # is one arc round the middle: knobs shore-coast-4p once maps varied in size)
    floor = base_r * (1.02 + .14 * fbm(nx, ny, scale=rng.uniform(700, 1100), seed=seed + 6321, octaves=2))
    shore = np.maximum(shore, floor)
    # Yard and inner farms stay land; the farms take the sides and front.
    # A base may stand on a headland: the land kept round it bent by the bays' noise too.
    water = _from_edge((rho > shore) & ~(start_dist + 120 * np.clip(bays, -.5, 1) < 780.0))
    info['cover'] = round(cover, 2)
    if water.any() and rng.random() < .5:
        # Skerries: a few rocky islets offshore, the same off every side.
        from companion.generation.terrain import distance_to
        cell = float(x[0, 1] - x[0, 0]) or 10.0
        out = distance_to(~water) * cell
        ex, ey = float(x.max()), float(y.max())
        isles, crest = np.zeros(x.shape, bool), np.zeros(x.shape)
        made, want = 0, rng.choice((1, 2, 2, 3))
        rows, cols = np.nonzero(out > 260)
        h0 = sides[0][0]
        for _ in range(40):
            if made >= want or not len(rows):
                break
            k = rng.randrange(len(rows))           # a spot well out to sea, its copies off every other side
            qx, qy = float(x[rows[k], cols[k]]) - center[0], float(y[rows[k], cols[k]]) - center[1]
            r, off = math.hypot(qx, qy), _wrap(math.atan2(qy, qx) - h0)
            size = rng.uniform(70, 130)
            pts = [(center[0] + r * math.cos(h + off), center[1] + r * math.sin(h + off)) for h, _, _ in sides]
            cells = [(int(py // cell), int(px // cell)) for px, py in pts]
            if all(320 < px < ex - 320 and 320 < py < ey - 320 for px, py in pts) and \
                    all(out[rc] > size + 180 for rc in cells):
                bend = 1 + .35 * fbm(nx, ny, scale=90, seed=seed + 6318 + made, octaves=2)
                # (drawn out along a ridge and craggy: a round one rose from the sea a turned cone, g2549, 2026-12-26;
                # own dice, so the coast's other draws stay as they were)
                sr = random.Random(seed + 6330 + made)
                drawn, lean, cut = sr.uniform(1.25, 1.9), sr.uniform(0, math.pi), sr.uniform(.2, .45)
                turn = sr.uniform(0, math.tau)
                for (px, py), (h, _, _) in zip(pts, sides):
                    a = h + lean
                    u = ((x - px) * math.cos(a) + (y - py) * math.sin(a)) / drawn ** .5
                    v = (-(x - px) * math.sin(a) + (y - py) * math.cos(a)) * drawn ** .5
                    way = np.arctan2(v, u)
                    crag = 1 - cut * np.exp(-(np.angle(np.exp(1j * (way - turn))) / .45) ** 2) + .1 * np.sin(3 * way + turn)
                    d = np.hypot(u, v) / (size * bend * crag)
                    isles |= d < 1
                    # its top stands to one side, a lower shoulder on the other
                    peak = np.clip(1 - np.hypot(u / size - .3 * math.cos(turn + 2), v / size - .3 * math.sin(turn + 2)) / .8, 0, 1)
                    crest = np.where(d < 1, np.maximum(crest, .3 + peak * (1 + .5 * bend)), crest)
                made += 1
        if made:
            water &= ~isles
            info['_skerries'], info['_crest'] = isles, crest
            info['skerries'] = made * len(sides)
    return water


def _isthmus(rng, x, y, nx, ny, rho, ang, R, start_dist, coast, starts, center, teams, seed, info):
    """Seas reaching in from the edge between the sides, the land left a band
    from each side to the middle: narrow there (the neck), flaring out to
    the bases. Two sides: a land bridge between two seas; more: a hub each
    side's ground joins by its own neck. The band's wander stays under half
    its width, so the neck never closes."""
    sides, _ = _ring(starts, teams, center)
    n = len(sides)
    neck = rng.triangular(850, 1900, 1200) * (1 if n == 2 else .8)   # the narrowest the land gets
    # The band's widening, a share of each side's sector: for two sides the
    # land fans out to the bases; for more, the seas reach in further.
    flare = math.tan(math.pi / n * (rng.uniform(.3, .55) if n == 2 else rng.uniform(.18, .4)))
    wander = np.clip(coast + .5 * fbm(nx, ny, scale=rng.uniform(300, 450), seed=seed + 6315, octaves=3), -1, 1)
    # The land as a field (< 0 on land): the hub and a band per side, joined
    # by a smooth union so each sea ends in a rounded head, not a sharp V.
    land = rho - neck * (.55 + .12 * wander)
    for h, lo, hi in sides:
        along = rho * np.cos(ang - h)
        lat = np.abs(rho * np.sin(ang - h))
        spread = np.maximum(along, 0) * (np.sin(max(hi, -lo)) + flare)       # a team's band spans its bases
        out = neck / 2 * (1 + .45 * wander) + spread * (1 + .3 * wander) + 200 * wander * _smooth(neck * .6, neck * 1.6, along)
        band = np.where(along > -neck / 2, lat - out, 1e6)
        k = np.clip(800 - np.abs(land - band), 0, None) / 800
        land = np.minimum(land, band) - k * k * 200                                     # smooth min, 800 wide
    info['neck'] = round(neck)
    return _from_edge((land > 0) & ~(start_dist < 800.0))


def _bay(rng, x, y, nx, ny, rho, ang, R, start_dist, coast, starts, center, teams, seed, info):
    """A long winding inlet into every gap between two sides, narrowing to
    its head; the land goes round the heads. Its banks rise in cliffs along
    stretches (carve: '_cliffs'), gentler coves between for the ports."""
    sides, gaps = _ring(starts, teams, center)
    n = len(sides)
    reach = rng.triangular(.35, .9, .65)                # how far in, edge to middle
    neck = rng.uniform(900, 1400)
    head = max(neck / 2 / math.sin(min(math.pi / n, math.pi / 2)), R * (1 - reach))
    mouth, tip = rng.uniform(280, 500), rng.uniform(100, 190)          # half-widths
    # The same windings in every inlet (a function of the distance in), so
    # every gap is a turned copy of the first on a fair map.
    l1 = m(rng.uniform(1800, 3200))
    amp = l1 * rng.uniform(.04, .11)                    # gentle bends, never a zigzag
    l2, p1, p2 = l1 * rng.uniform(.45, .6), rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi)
    edge = fbm(nx, ny, scale=rng.uniform(220, 340), seed=seed + 6316, octaves=3)
    # Where the room runs short (crowded maps) the windings ease out and an even-width
    # channel ran ruler-straight like a canal: the inlet also swells and narrows along its
    # length, and its banks wobble on their own (own dice, so nothing else moves).
    srng = random.Random(seed + 6319)
    l3, p3 = m(srng.uniform(650, 1100)), srng.uniform(0, 2 * math.pi)
    wobble = srng.uniform(70, 120) * fbm(nx, ny, scale=srng.uniform(420, 620), seed=seed + 6318, octaves=2)
    water = np.zeros(x.shape, bool)
    for a, half in gaps:
        d = _wrap(ang - a)
        along = rho * np.cos(d)
        lat = rho * np.sin(d)
        t = np.clip((along - head) / max(R - head, 1.0), 0, 1)
        swell = 1 + .28 * np.sin(2 * math.pi * along / l3 + p3)
        width = (tip + (mouth - tip) * t ** .8) * np.sqrt(np.clip((along - head) / 220, 0, 1)) * (1 + .4 * edge) * swell
        room = np.maximum(np.abs(rho) * math.sin(min(half, math.pi / 2)) - 760 - width, 0)  # clear of the bases' yards
        want = amp * (np.sin(2 * math.pi * along / l1 + p1) + .3 * np.sin(2 * math.pi * along / l2 + p2))
        wind = room * np.tanh(want / np.maximum(room, 1.0)) + wobble  # eased in where the room runs short
        water |= (np.abs(lat - wind) < width) & (along > head - 60) & (np.abs(d) < math.pi / 2)
    water = _from_edge(water & ~(start_dist < 700.0))
    cliffy = _smooth(-.1, .35, fbm(nx, ny, scale=rng.uniform(450, 700), seed=seed + 6317, octaves=3))
    info['_cliffs'] = rng.uniform(55, 110) * cliffy * _smooth(1000, 1500, start_dist)
    info['reach'] = round(reach, 2)
    return water


def carve(z, water, bars, L, cell=10.0, info=None):
    """Sink the sea below the water plane: a narrow wadeable shelf, then deep
    water (terrain._bed); sandbars stay just under the surface. `info` (from
    sea()) may carry a bay's cliffs and a coast's skerries."""
    from companion.generation.terrain import _bed, distance_to
    if not water.any():
        return z
    info = info or {}
    inward = distance_to(~water) * cell              # how far out to sea
    bed = _bed(L, inward, 26.0, shelf=40.0, drop=110.0)
    sea = np.minimum(z, bed)
    # The land meets the sea in a short shore, not a cliff: ground near the
    # water eases down to just above it.
    out = distance_to(water) * cell
    near = np.clip(1 - out / 260.0, 0, 1) ** 1.5
    shore = L + 1.5 + out * .12
    cliffs = info.get('_cliffs')
    lift = 0.0
    if cliffs is not None and cliffs.any():
        # ...except where a bay's banks rise in cliffs: the land climbs
        # straight from the water and settles back further in.
        steep = np.clip(cliffs / max(float(cliffs.max()), 1.0), 0, 1)
        near = near * (1 - steep)
        lift = cliffs * _smooth(0, 110, out) * (1 - _smooth(450, 1300, out))
    z = np.where(water, sea, z * (1 - near) + np.minimum(z, shore) * near + lift)
    isles = info.get('_skerries')
    if isles is not None and isles.any():
        # Skerries are sea stacks: steep rock, no room to build on.
        inland = np.clip(distance_to(~isles) * cell / 45, 0, 1)
        z = np.where(isles, L + 10 + 52 * inland * info['_crest'], z)
    if bars.any():
        # Wadeable (the game blocks water over 5-6 deep), its crest rising here and there into sandbank islets, and
        # its sides shelving into the deep rather than a sheer step from wading depth to the sea floor.
        lift = info.get('_bar_lift')
        z = np.where(bars & water, L - 2.0 + (lift if lift is not None else 0.0), z)
        from_bar = distance_to(bars) * cell
        side = L - 3.4 - 22.0 * np.clip(from_bar / 170.0, 0, 1) ** 1.4
        z = np.where(water & ~bars & (from_bar < 170), np.maximum(z, side), z)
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


def on_sea(t, x, y, reach=250.0):
    """Whether a port at (x, y) floats on the sea: deep sea water within
    `reach` (as flowmeasure.PORT_REACH), not just a lake or pond."""
    sea = getattr(t, 'sea', None)
    if sea is None:
        return False
    r0, c0 = t.cell(x, y)
    k = int(reach / 10.0) + 1
    rs, cs = slice(max(0, r0 - k), r0 + k + 1), slice(max(0, c0 - k), c0 + k + 1)
    return bool((sea[rs, cs] & t.deep[rs, cs]).any())


def ensure_ports(m, t, starts, teams, placed_sites, farms, lairs, symmetric=False, center=None, start_angle=0.0,
                 even=False):
    """A port for every island (every team's, or every player's) - and on the
    other sea maps one near every base where a fleet is worth having there
    (harbours.py) - unless one already stands on that land within reach. `even`
    (Balanced and Mirror): off the islands, every side such a port or none.
    Returns the ports added, as placed-site entries (kind, x, y, owner)."""
    from mapworkshop.mapkit.sites import shipwright
    from companion.generation.fastflood import flood
    from companion.generation.economy import PAD_CLEAR
    kind = (getattr(t, 'form', None) or {}).get('landmass', {}).get('kind')
    if kind in (None, 'continent'):
        return []
    # A sea often meets the land in a bank (the bases' raised ground runs out
    # to it): a guaranteed port may stand on one, cut down to a landing.
    from companion.generation.terrain import LANDING_RISE, landing_rise

    def with_rise(at):
        return [(*s, float(r)) for s, r in zip(at, landing_rise(t, at))] if at else []
    spots, tall = with_rise(shore_spots(t, bank=30.0, steep=.6)), None
    if not spots:
        return []
    owners = owners_of(starts, teams) if kind in ('islands', 'island_chain') else [[i] for i in range(len(starts))]
    walk = ~t.deep & (t.slope < .95) & ~t.rock          # the rock is flagged impassable in the map
    taken = [(x, y) for _, x, y, *_ in placed_sites] + [tuple(p) for p in lairs]
    farm_points = [(x, y) for x, y, _ in farms]
    added = []
    from companion.generation import harbours as harbours_
    harbours = harbours_.of(t, starts)
    # Islands are reached by ship alone: every one gets its port, wherever it can (a useful one first). Elsewhere the
    # land joins the bases, and a port goes only where a fleet can take an army somewhere a march can't match
    # (harbours.py; W2, owner 2026-12-03: ports "in useless areas ... pointless a lot of the time" - a probe of 40
    # maps: bays, coasts and isthmuses gave every base a port on an arm of the sea 0.04-1.5 km2 across).
    needed = kind == 'islands'
    ports_at = [(x, y) for kd, x, y, *_ in placed_sites if kd == 'ShipWright']
    if even and not needed:
        # Every side a port or none: one side's fleet and not its neighbour's is a gift, not variety.
        for group in owners:
            mine_ = lambda p: min(range(len(starts)), key=lambda i: math.dist(p, starts[i])) in group   # noqa: E731
            if not any(mine_((x, y)) and 650 < min(math.dist((x, y), starts[i]) for i in group) < 3200
                       and harbours.useful(x, y, a) for x, y, a, _ in spots):
                return []
    for k, group in enumerate(owners):
        bases = [starts[i] for i in group]
        land = flood(walk, [t.cell(*bases[0])])
        near = lambda p: min(math.dist(p, b) for b in bases)                      # noqa: E731
        mine = lambda p: min(range(len(starts)), key=lambda i: math.dist(p, starts[i])) in group   # noqa: E731
        # Only a port on the sea counts: one on a pond or lake inside the island (Auto sites
        # may put one there) can't take ships to anyone.
        have = [p for kd, *p, _ in placed_sites + added if kd == 'ShipWright'
                and land[t.cell(*p)] and near(p) < 2600 and mine(p) and on_sea(t, *p)]
        if have:
            continue
        best = None
        # First by the base and well clear of its farms; if its whole shore is farmed or built on
        # (a lake nearby pushes the farm rings out), a little farther out and closer in between -
        # a base is left without a port only when its shore truly has no room.
        for reach, farm_gap, gap, high in ((2600, PAD_CLEAR + 80, 350, False), (3200, PAD_CLEAR + 10, 250, False),
                                           (3200, PAD_CLEAR + 10, 250, True)):
            if high:
                # Its whole shore stands high (cliffs, a raised landform): a deeper landing is cut.
                if tall is None:
                    tall = with_rise(shore_spots(t, bank=75.0, steep=.95))
            for x, y, angle, rise in (tall if high else spots):
                if not land[t.cell(x, y)]:
                    continue
                d = near((x, y))
                if not 650 < d < reach or not mine((x, y)):
                    continue
                if any(math.dist((x, y), f) < farm_gap for f in farm_points):
                    continue
                if any(math.dist((x, y), q) < gap for q in taken):
                    continue
                if any(math.dist((x, y), q) < harbours_.PORT_APART for q in ports_at):
                    continue                # ports spread along the water, not three in a row on one beach
                # by the base, not in its yard; and not in a cleft: the cut below clears a bank, not a cliff
                score = abs(d - 1200) + 12 * max(0.0, rise - LANDING_RISE)
                worth = harbours.useful(x, y, angle)
                if not needed and not worth:
                    continue                # land joins the bases: a port only where a fleet goes somewhere
                if not worth:
                    score += 10000          # an island's port where a fleet goes somewhere, if its shore has one
                if best is None or score < best[0]:
                    best = (score, x, y, angle)
            if best is not None:
                break
        if best is None:
            continue
        _, x, y, angle = best
        # The landing: the ground under the port down to just above the water.
        t.flatten_pad(x, y, 120.0, 260.0, target=t.water_level + 2.0)
        t.regrade()
        shipwright(m, x, y, water=angle)
        added.append(('ShipWright', x, y, group[0]))
        taken.append((x, y))
        ports_at.append((x, y))
    return added
