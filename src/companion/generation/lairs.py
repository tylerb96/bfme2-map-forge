"""Creep-lair placement: candidate pool (grid sample, inset from the map
border) filtered by distance from starts and each other, chosen fairly
(fair_placement), then placed with sites.creep_lair().
Guardrail 3 (template existence) runs before anything is placed - a BT2DC/AIO
install can rename templates (Milestone 1 found exactly one case of this), so
a missing template must fail loudly, not place nothing silently.

Per-type counts: the user picks an exact count for any lair type, or leaves it
"Random" (resolve_counts below). Explicit counts are honored even against a
region's climate_forbidden list (that's a thematic default for *random*
rolls, not a hard technical rule - the user asking for a snow lair in Mordor
is a creative choice, not a guardrail violation like an unknown template).

Fair placement (place_lairs_fair_retrying) is a thin wrapper
around generation/fair_placement.py, shared with capturable_sites.py so a fix
to the placement algorithm (two real bugs were caught here) benefits both.
"""
import random

from mapworkshop.mapkit.sites import LAIRS, creep_lair

from companion.generation import fair_placement, guardrails
from companion.generation import odds

RANDOM = 'random'  # sentinel for "resolve this type's count automatically"

BASE_LAIRS_PER_PLAYER = 1.1   # stock maps: 4-6 lairs on 2-player maps, 12 on 8-player ones
REFERENCE_AREA = 400 * 400  # the map size resolve_counts' density target was tuned against

MIN_TOTAL_LAIRS = 0
MAX_TOTAL_LAIRS = 16  # Auto's cap across every type combined (the Max lairs setting; typed counts aren't capped)


LAIR_AFFINITY_POWER = 1.0   # how strongly a region's lair affinities tilt the Auto kinds (was 2)

def is_random(value) -> bool:
    return value is None or (isinstance(value, str) and value.lower() == RANDOM)


def resolve_counts(requested: dict, profile, player_count: int, width: int, height: int,
                    seed=None, base_lairs_per_player=BASE_LAIRS_PER_PLAYER,
                    reference_area=REFERENCE_AREA, max_total=MAX_TOTAL_LAIRS) -> dict:
    """requested: {template: int} for an explicit count, or omitted/None/"random"
    for auto-resolved types - any of the 8 LAIRS templates not mentioned at
    all defaults to "random" too. Returns a fully-resolved {template: count}
    covering every LAIRS template (0 where neither requested nor rolled).

    Auto-resolved types share one map-size/player-count-scaled budget (after
    subtracting whatever the explicit counts already used), distributed one
    lair at a time by the blended profile's lair_affinity weights (climate-
    forbidden types get zero weight and are excluded from the random roll,
    but are still placeable if the user gave them an explicit count above).
    """
    rng = random.Random(seed)
    explicit = {t: int(requested[t]) for t in LAIRS if t in requested and not is_random(requested[t])}
    guardrails.check_templates_exist(explicit.keys())
    if any(v < 0 for v in explicit.values()):
        raise ValueError('Lair counts cannot be negative')
    explicit_total = sum(explicit.values())
    # No cap on counts the player typed: a map crowded with lairs is their
    # choice (squeeze() fits them in). MAX_TOTAL_LAIRS limits Auto only.

    # Grows with the square root of the area: a bigger map spreads its lairs
    # out more than it multiplies them (the stock maps' density).
    total_budget = round(base_lairs_per_player * player_count * ((width * height) / reference_area) ** .5 + .5)
    if player_count >= 7:
        total_budget = round(total_budget * .8)     # crowded: less free ground between the bases
    total_budget = min(max(total_budget, MIN_TOTAL_LAIRS), max(0, int(max_total)))
    remaining = max(0, total_budget - explicit_total)

    random_pool = [t for t in LAIRS if t not in explicit and t not in profile.climate_forbidden]
    # A region's signature creatures come first (Mirkwood's spiders, the Barrow-downs' wights) without taking every
    # lair: squared, the Shire's wights drew 3 lairs in 4 and whole maps held nothing else (open-lands review
    # 2026-12-10: 16 of 16, 8 of 8). As the regions give them, about 45% there - flavour, not the whole pick.
    weights = [max(profile.lair_affinity.get(t, 1.0), 0.0) ** LAIR_AFFINITY_POWER for t in random_pool]

    resolved = {t: 0 for t in LAIRS}
    resolved.update(explicit)
    if remaining > 0 and random_pool and sum(weights) > 0:
        for template in odds.draw_many('lair_kinds', random_pool, weights, rng, remaining):
            resolved[template] += 1
    return resolved


def candidate_grid(width, height, border, spacing, inset):
    """Grid of candidate points in map units, inset from the playable
    border, for spread() to choose evenly-covering lair sites from."""
    # (width and height are the playable size - the heightmap adds the border round it - so the far edges are
    # inset like the near ones; taking the border off again kept every lair and site out of a strip 600 deeper
    # along two edges of every map: FAULTS O-33)
    lo = inset
    hi_x, hi_y = width * 10 - inset, height * 10 - inset
    xs = range(int(lo), int(hi_x), int(spacing))
    ys = range(int(lo), int(hi_y), int(spacing))
    return [(x, y) for x in xs for y in ys]


# mapkit.sites.LAIRS -> gamedata.ini TIER_{1,2,3}_LAIR_GUARDMAXRANGE, grouped by
# that file's own comments ("BARROWS WIGHTS, GOBLINS" / "WARGS, TROLLS, SPIDERS"
# / "DRAKES"): how far a lair's guards will travel from it to engage a target.
GUARD_RANGE = {
    'BarrowWightLair': 200, 'MoriarGoblinLair': 200, 'MoriarGoblinLairSnow': 200,
    'WargLair': 250, 'CaveTrollLair': 250, 'CaveTrollLairSnow': 250, 'SpiderLair': 250,
    'FireDrakeLair': 300,
}


def min_separation(template_a, template_b):
    """How far apart single lairs are spread: both guard ranges, so each is
    a fight of its own and they cover the map like the stock maps' do. Not
    because guards would fight - every lair is the creeps' (PlyrCreeps) and
    they are allies; the stock and community maps put lairs 80-400 apart in
    clusters (see clusters())."""
    return GUARD_RANGE.get(template_a, 250) + GUARD_RANGE.get(template_b, 250)


def _candidates_near(width, height, border, clear_from_starts, local_band, spacing=100, accept=None):
    """candidates_fn for fair_placement: every border-inset grid point within
    [clear_from_starts, clear_from_starts+local_band] of the given start.
    accept(x, y) -> bool, if given, drops points on unusable ground (water,
    steep slopes, farm pads, travel corridors) before fairness ever sees them,
    so a "fair" placement is never fair only on paper."""
    all_candidates = candidate_grid(width, height, border, spacing, inset=max(clear_from_starts, 300))
    if accept is not None:
        all_candidates = [(x, y) for x, y in all_candidates if accept(x, y)]

    def candidates_fn(sx, sy):
        import math
        return [(x, y) for x, y in all_candidates
                if clear_from_starts <= math.dist((x, y), (sx, sy)) <= clear_from_starts + local_band]
    return candidates_fn


# A lair looks for a spot this far from the others of its kind, and .8 of it from the rest, where there is one. Each base
# spread only its own, so neighbours' lairs met: four or more within 600 of each other on 61 of 705 maps (visual survey,
# 2026-12-25). Nests (plan_clusters) are bunched on purpose and grow afterwards.
LAIR_ELBOW = 900.0


def place_lairs_fair_retrying(m, starts, counts, width, height, border, clear_from_starts=400,
                               spacing=100, local_band=900, seed=None, fairness=85, tolerance=None, attempts=None,
                               accept=None, groups=None, others=()):
    """Lairs placed fairly, retried until the fairness dial's tolerance is
    met - see fair_placement.place_fair_retrying(). others: lairs placed already, given elbow room too."""
    guardrails.check_templates_exist([t for t, c in counts.items() if c > 0])
    items = [t for t, c in counts.items() for _ in range(c)]
    candidates_fn = _candidates_near(width, height, border, clear_from_starts, local_band, spacing, accept)
    return fair_placement.place_fair_retrying(
        items, starts, candidates_fn,
        place_fn=lambda template, x, y: creep_lair(m, template, x, y, angle=0.0),
        min_separation_fn=min_separation, get_objects=m.objects, set_objects=m.set_objects,
        clear_from_starts=clear_from_starts, seed=seed, fairness=fairness, tolerance=tolerance, attempts=attempts,
        groups=groups, own=True, apart=LAIR_ELBOW, twins=False, avoid_points=others)


fairness_report = fair_placement.fairness_report
check_fairness = fair_placement.check_fairness


def share_candidates(width, height, border, starts, share, clear_from_starts, local_band, accept, spacing=100):
    """Grid points on usable ground near the bases of the first share of the
    map (`share`: their indices) - where place_mirrored picks positions that
    it then turns into every other share."""
    import math
    grid = candidate_grid(width, height, border, spacing, inset=max(clear_from_starts, 300))
    near = [(x, y) for x, y in grid
            if any(clear_from_starts <= math.dist((x, y), starts[i]) <= clear_from_starts + local_band for i in share)]
    return [p for p in near if accept is None or accept(*p)]


def place_lairs_mirrored(m, starts, center, frames, share, counts, width, height, border, seed=None, accept=None,
                         clear_from_starts=900, local_band=1500, exact=False, most=None):
    """Lair symmetry at 100: the same lairs in the same places for every
    share of the map - see fair_placement.place_mirrored."""
    guardrails.check_templates_exist([t for t, c in counts.items() if c > 0])
    items = [t for t, c in counts.items() for _ in range(c)]
    return fair_placement.place_mirrored(
        items, starts, center, frames,
        share_candidates(width, height, border, starts, share, clear_from_starts, local_band, accept),
        accept or (lambda x, y: True),
        place_fn=lambda template, x, y: creep_lair(m, template, x, y, angle=0.0),
        min_separation_fn=min_separation, clear_from_starts=clear_from_starts, seed=seed, exact=exact,
        most=most)


# Lairs squeezed in, or in a cluster, stand at least this far from any other
# lair: room for the buildings, not for the guards (they are allies). The
# official maps' tightest pair is 255 apart; community maps go to 80.
LOOK_GAP = 250.0
CLUSTER_GAP = (160.0, 380.0)          # a cluster's lairs from its first one

# How far a lair must stand from a base, on top of its guard range: the
# fortress and the units it starts with (stock maps' closest lair is 618 from
# a start, with guards of 200-250).
START_SAFE = 400.0


def squeeze(m, starts, items, width, height, border, placed, accept=None, spacing=50):
    """Fit in lairs the player asked for that the fair placement couldn't:
    anywhere on usable ground, as far from everything as it can be, but
    never where a guard could reach a base at the start (START_SAFE plus its
    guard range), and LOOK_GAP from other lairs (their guards are allies).
    Returns the ones placed, as
    (kind, x, y, nearest start); those that still don't fit are left out."""
    import math
    grid = candidate_grid(width, height, border, spacing, inset=200)
    if accept is not None:
        grid = [p for p in grid if accept(*p)]
    have = [(k, x, y) for k, x, y, *_ in placed]
    near = [min(range(len(starts)), key=lambda i: math.dist(p, starts[i])) for p in grid]
    # Shared out as evenly as they'll go: each goes nearest the base with the
    # fewest lairs so far, where there's room.
    owned = [0] * len(starts)
    for _, x, y in have:
        owned[min(range(len(starts)), key=lambda i: math.dist((x, y), starts[i]))] += 1
    out = []
    for kind in sorted(items, key=lambda k: -GUARD_RANGE.get(k, 250)):      # the widest guards first
        reach = START_SAFE + GUARD_RANGE.get(kind, 250)
        best, rank = None, None
        for (x, y), i in zip(grid, near):
            to_base = min(math.dist((x, y), s) for s in starts) - reach
            if to_base < 0:
                continue
            to_lair = min((math.dist((x, y), (hx, hy)) - LOOK_GAP for hk, hx, hy in have), default=1e9)
            if to_lair < 0:
                continue
            score = (-owned[i], min(to_base, to_lair, 600.0))     # past 600 clear, room no longer matters
            if rank is None or score > rank:
                best, rank = (x, y), score
        if best is None:
            continue
        creep_lair(m, kind, *best, angle=0.0)
        have.append((kind, *best))
        owner = min(range(len(starts)), key=lambda i: math.dist(best, starts[i]))
        owned[owner] += 1
        out.append((kind, best[0], best[1], owner))
    return out


NEST_COUNTS = (0, 1, 2, 3, 4)
NEST_COUNT_ODDS = (.78, .13, .05, .03, .01)     # most maps none; more nests rarer still
NEST_SIZES = (2, 3, 4, 5)                        # lairs in a nest, its first one included
NEST_SIZE_ODDS = (.25, .45, .2, .1)              # three the most likely


def plan_clusters(counts, seed, copies, nests='auto', max_nests=4):
    """Nests of lairs: how many, and how many extra lairs each brings
    (clusters, [extras per nest]), or (0, []).

    Auto (the default): something special - most maps have none; one now and
    then, more rarely two to four (never more than max_nests); each 2-5 lairs,
    three the most likely. Auto nests come out of the map's count (taken here,
    from the most numerous kind), so they never add to what suits the map, and
    are dropped if the count can't spare them. A number (the player requires
    nests): that many, added on top of the count. copies > 1: a mirrored map,
    where every share gets the same nest."""
    rng = random.Random(seed + 7300)
    plan_clusters.taken = []
    required = nests not in (None, 'auto')
    if required:
        n = max(0, int(nests))
    else:
        n = min(rng.choices(NEST_COUNTS, weights=NEST_COUNT_ODDS)[0], max(0, int(max_nests)))
    if n == 0:
        return 0, []
    extras = [rng.choices(NEST_SIZES, weights=NEST_SIZE_ODDS)[0] - 1 for _ in range(n)]
    if required:
        return n, extras
    total = sum(counts.values())
    while extras and (sum(extras) * copies > total * (1.3 if copies > 1 else 1) - len(extras) * copies):
        extras.pop()          # the count can't spare it: a smaller map has fewer (or no) nests
    if not extras:
        return 0, []
    taken = []
    for _ in range(min(sum(extras) * copies, total - len(extras) * copies)):     # from the most numerous kind
        k = max(counts, key=lambda t: (counts[t], t))
        counts[k] -= 1
        taken.append(k)
    plan_clusters.taken = taken       # the caller places these as plain lairs if a nest doesn't grow
    return len(extras), extras


def clusters(m, starts, placed, n, extra, seed, accept=None, affinity=None, frames=None, extent=None,
             required=False, sides=None):
    """Grow `n` of the placed lairs into nests: `extra` more of the same kind
    each, CLUSTER_GAP from it - lairs belong to the creeps, so a nest never
    fights itself (stock Evendim has three barrow-wight lairs 354-391 apart;
    community maps far closer). The first lair of a nest is the one most
    contested (farthest from every base: more danger, so more reward), the
    region's own creatures preferred. With `frames` (a mirrored map) every
    share gets the same nest, or none does. `extra` may be a list (each
    nest's own). required: the player asked for nests - every placed lair may
    anchor one, with more tries and a closer pack. sides: each base's side (a fair dial): each nest grows by the side
    with fewest lairs a head so far, so the nests don't all gather at one side (combination sweep S5).
    Returns the lairs added."""
    import math
    rng = random.Random(seed + 7310)
    affinity = affinity or {}
    ex, ey = extent

    def safe(kind, q, nest):
        if not (200 < q[0] < ex - 200 and 200 < q[1] < ey - 200):
            return False
        if accept is not None and not accept(*q):
            return False
        if min(math.dist(q, s) for s in starts) < START_SAFE + GUARD_RANGE.get(kind, 250):
            return False
        for k, x, y, *_ in placed + added:
            d = math.dist(q, (x, y))
            if d < (150.0 if (x, y) in nest else LOOK_GAP):
                return False
        return True

    def owner(q):
        return min(range(len(starts)), key=lambda i: math.dist(q, starts[i]))

    added, used = [], set()
    if frames:
        (ox, oy), h0 = frames[0]
        mine = [p for p in placed if owner((p[1], p[2])) == owner((ox, oy))] or placed
    else:
        mine = placed

    def rank(p):
        return min(math.dist((p[1], p[2]), s) for s in starts) * (1 + .4 * affinity.get(p[0], 1.0))
    heads = {k: sides.count(k) for k in set(sides)} if sides else {}
    load = dict.fromkeys(heads, 0)
    for p in placed if sides else ():
        load[sides[owner((p[1], p[2]))]] += 1

    def side_load(p):
        k = sides[owner((p[1], p[2]))]
        return load[k] / heads[k]
    extras = list(extra) if isinstance(extra, (list, tuple)) else [extra] * n
    for idx in range(n):
        extra_n = extras[min(idx, len(extras) - 1)]
        pool = sorted((p for p in mine if (p[1], p[2]) not in used), key=rank, reverse=True)
        if sides:
            pool.sort(key=side_load)                    # stable: the most contested first within a side
        # A nest asked for that finds no room at its size is made smaller, down to two lairs together, before it is given
        # up (4 asked for came out 1.8 on average, settings check 2026-12-26).
        steps = [(p, extra_n, 150) for p in pool] + [(p, k, 60) for k in range(extra_n - 1, 0, -1) for p in pool] \
            if required else [(p, extra_n, 60) for p in pool[:4]]
        for anchor, extra_n, tries in steps:
            kind = anchor[0]
            if frames:
                # the same lair in every share: the placed one of its kind nearest its turned copy
                copies = []
                for (bx, by), hk in frames:
                    a = hk - h0
                    dx, dy = anchor[1] - ox, anchor[2] - oy
                    t_ = (bx + dx * math.cos(a) - dy * math.sin(a), by + dx * math.sin(a) + dy * math.cos(a))
                    near = min((p for p in placed if p[0] == kind), key=lambda p: math.dist((p[1], p[2]), t_))
                    copies.append(((near[1], near[2]), a))
            else:
                copies = [((anchor[1], anchor[2]), 0.0)]
            done = False
            for _try in range(tries):
                offs = []
                for _k in range(extra_n):
                    r_, th = rng.uniform(*CLUSTER_GAP), rng.uniform(0, 2 * math.pi)
                    if offs:
                        th = math.atan2(offs[-1][1], offs[-1][0]) + rng.choice((-1, 1)) * rng.uniform(1.0, 2.2)
                    offs.append((r_ * math.cos(th), r_ * math.sin(th)))
                spots, ok = [], True
                for (ax, ay), a in copies:
                    nest = [(ax, ay)]
                    for dx, dy in offs:
                        q = (ax + dx * math.cos(a) - dy * math.sin(a), ay + dx * math.sin(a) + dy * math.cos(a))
                        if not safe(kind, q, nest) or any(math.dist(q, s_) < LOOK_GAP for s_, _ in spots):
                            ok = False
                            break
                        nest.append(q)
                        spots.append((q, kind))
                    if not ok:
                        break
                if ok:
                    for q, k in spots:
                        creep_lair(m, k, *q, angle=0.0)
                        added.append((k, q[0], q[1], owner(q)))
                    used.update(c for c, _ in copies)
                    if sides:
                        load[sides[owner((anchor[1], anchor[2]))]] += len(spots)
                    done = True
                    break
            if done:
                break
    return added
