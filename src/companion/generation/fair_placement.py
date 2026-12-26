"""Fairness-by-construction placement, shared by generation/lairs.py (creep
lairs) and generation/capturable_sites.py (neutral outposts/inns/signal
fires/shipwrights) - this is the exact algorithm that caught and fixed two
real bugs during lair-fairness testing (count-balance vs. actual-distance
drift, and the retry loop erasing its own fallback). Sharing it means a fix
to one placement kind benefits both instead of risking silent drift between
two copies of the same logic.

`fairness` (0-100, the GUI's slider) is the single dial controlling how hard
this tries to balance gameplay-relevant placement across starts - not a
cosmetic setting:
- 100: as close to perfectly balanced as the discrete item counts allow.
  Target-start selection always picks the currently least-served start, and
  the retry loop searches hard (many attempts, near-zero tolerance) for a
  low-spread arrangement.
- 0: genuinely random, no fairness consideration at all. Target-start
  selection is uniform-random per item (not "least-served"), and the retry
  loop doesn't retry (one attempt, whatever it produces is kept).
- in between: linearly blended on both axes - target selection is biased
  toward least-served with probability fairness/100 (else uniform-random),
  and tolerance/attempts interpolate between the two extremes.
"""
import math
import random

NUDGE = 200         # how far place_mirrored may move a copy to find usable ground
MIN_TOLERANCE = 0.02  # fairness=100: essentially as tight as discrete counts allow
MAX_TOLERANCE = 1.0  # fairness=0: accept effectively anything on the first try
MIN_ATTEMPTS = 1
MAX_ATTEMPTS = 20


def tolerance_for(fairness: float) -> float:
    f = min(max(fairness, 0), 100) / 100
    return MAX_TOLERANCE + (MIN_TOLERANCE - MAX_TOLERANCE) * f


def attempts_for(fairness: float) -> int:
    f = min(max(fairness, 0), 100) / 100
    return round(MIN_ATTEMPTS + (MAX_ATTEMPTS - MIN_ATTEMPTS) * f)


ELBOW_ROOM = .8            # how far from an item of another kind a spot is preferred, as a share of `apart`


def place_fair(items, starts, candidates_fn, place_fn, min_separation_fn, clear_from_starts=400, seed=None,
               avoid_points=(), avoid_clearance=0, fairness=85, groups=None, apart=0.0, own=False):
    """items: a list with one entry per thing to place (already expanded to
    the right count - e.g. ['WargLair', 'WargLair', 'Outpost', ...]).
    candidates_fn(sx, sy) -> candidate (x, y) points near a start, already
    inset from the border and banded to a reasonable distance (caller's job
    - what's "reasonable" differs between a guarded lair and a friendly
    outpost).
    place_fn(kind, x, y) -> actually writes the object into the map.
    min_separation_fn(kind_a, kind_b) -> required distance between two
    already-placed/about-to-be-placed items of these kinds.
    avoid_points/avoid_clearance: extra points (e.g. already-placed lairs
    from a different placement pass) to also stay clear of - so a friendly
    outpost doesn't land inside a hostile lair's guarded zone.
    groups: each start's team (even teams): at a fair dial kinds are shared
    out team by team, then base by base within a team.
    apart: a spot at least this far from every item of its own kind, and ELBOW_ROOM of that from every other item
    and `avoid_points` (other bases' sites, lairs), is preferred where there is one, else the one that comes nearest
    to it (never required: nothing is left out). A third of our maps had two capturable buildings almost touching,
    the official ones none (visual survey, 2026-12-24).
    own: at a fair dial a spot nearer its own base than any other is preferred where there is one - the band round a
    base reaches past its neighbours' ground, and a lair given to one base but standing at another's door is that
    other's (combination sweep S5: six lairs at one base, none at the next, on Balanced maps). A number: that much
    farther from its own base than from the nearest will do too (sites: contested ground between two bases).
    Returns (placed, report); placed: [(kind, x, y, start_index), ...].
    """
    rng = random.Random(seed)
    group = groups or list(range(len(starts)))
    items = list(items)
    rng.shuffle(items)
    placed = []
    fairness_fraction = min(max(fairness, 0), 100) / 100

    def nearest_distance(start_index, kind=None):
        distances = [math.dist(starts[start_index], (x, y)) for k, x, y, _ in placed if kind is None or k == kind]
        return min(distances) if distances else float('inf')

    # At a fair dial each kind is shared out on its own: the next inn goes to
    # the base given fewest inns (then the one with no inn near it), not to
    # whichever base has least of anything
    # (that gave one base two inns and its neighbour the outpost).
    by_kind = fairness >= 55             # Balanced (60) and up: every share the same kinds

    for kind in items:
        if rng.random() < fairness_fraction or by_kind:
            # Serve whichever start is currently least-covered - directly
            # minimizes the eventual nearest-distance spread.
            if by_kind:
                given = [sum(1 for k, *_, si in placed if si == i and k == kind) for i in range(len(starts))]
                team_given = [sum(given[j] for j in range(len(starts)) if group[j] == group[i]) for i in range(len(starts))]
                target = max(range(len(starts)), key=lambda i: (-team_given[i], -given[i], nearest_distance(i, kind),
                                                                nearest_distance(i), rng.random()))
            else:
                target = max(range(len(starts)), key=lambda i: (nearest_distance(i), rng.random()))
        else:
            # fairness pulls toward uniform-random target selection - at
            # fairness=0 this is the only path taken, by construction.
            target = rng.randrange(len(starts))
        def legal(i):
            sx, sy = starts[i]
            return [
                (x, y) for x, y in (candidates_fn(sx, sy, kind) if getattr(candidates_fn, 'by_kind', False)
                                    else candidates_fn(sx, sy))
                if all(math.dist((x, y), s) >= clear_from_starts for s in starts)
                and all(math.dist((x, y), (px, py)) >= min_separation_fn(kind, pk) for pk, px, py, _ in placed)
                and all(math.dist((x, y), p) >= avoid_clearance for p in avoid_points)
            ]
        candidates = legal(target)
        if not candidates and by_kind:
            # No room left round that base: the next base short of this kind takes it.
            for i in sorted(range(len(starts)), key=lambda i: (team_given[i], given[i], -nearest_distance(i, kind))):
                if i != target and team_given[i] <= team_given[target] + 1:
                    candidates = legal(i)
                    if candidates:
                        target = i
                        break
        if not candidates:
            continue  # no legal site left under the spacing rules - skip rather than violate them (never optional)
        if own and by_kind:
            home = [p for p in candidates
                    if math.dist(p, starts[target]) <= min(math.dist(p, s) for s in starts) + (0 if own is True else own)]
            candidates = home or candidates
        mine = [(px, py) for pk, px, py, si in placed if si == target]
        same = [(px, py) for pk, px, py, _ in placed if pk == kind] if apart else []
        every = [(px, py) for _, px, py, _ in placed] + list(avoid_points) if apart else []
        x, y = max(candidates, key=lambda p: (min([1.0] + [math.dist(p, q) / apart for q in same]
                                                   + [math.dist(p, q) / (apart * ELBOW_ROOM) for q in every]),
                                               min((math.dist(p, o) for o in mine), default=1e9)))
        place_fn(kind, x, y)
        placed.append((kind, x, y, target))

    return placed, fairness_report(starts, placed)


def fairness_report(starts, placed):
    """Per start: how many items were assigned there (bookkeeping only),
    and - the actual fairness-relevant number - distance to the *nearest*
    item overall, since any site can matter to any player who reaches it
    first, not just the one it was assigned to for placement purposes."""
    report = []
    for i, s in enumerate(starts):
        distances = sorted(math.dist(s, (x, y)) for _, x, y, _ in placed)
        report.append(dict(start=i, items_assigned=sum(1 for _, _, _, si in placed if si == i),
                            nearest_distance=distances[0] if distances else None,
                            items_within_band=sum(1 for d in distances if d <= 1300)))
    return report


def spread_of(report):
    distances = [r['nearest_distance'] for r in report if r['nearest_distance'] is not None]
    if len(distances) < 2:
        return 0.0
    mean = sum(distances) / len(distances)
    return (max(distances) - min(distances)) / mean if mean else 0.0


def check_fairness(report, tolerance=0.35):
    """Raise if nearest-distance spread across starts exceeds `tolerance`
    (fraction of the mean) - some player would be meaningfully closer to
    (or farther from) these sites than the others. A strict assertion tool,
    separate from the retrying placement functions' best-effort-by-default
    behavior (those never raise; call this yourself if you need a hard gate)."""
    spread = spread_of(report)
    if spread > tolerance:
        raise ValueError(f'Unfair placement: nearest-distance spread {spread:.2f} exceeds tolerance {tolerance}')


def kind_gap(placed, n, groups=None):
    """How unevenly the kinds were shared out: for each kind, the most any base
    (any team, with groups) was given less the fewest, summed (0 when every
    share has the same kinds)."""
    group = groups or list(range(n))
    ids = sorted(set(group))
    kinds = {k for k, *_ in placed}
    return sum(max(c) - min(c) for c in ([sum(1 for k2, *_, si in placed if k2 == k and group[si] == g) for g in ids]
                                         for k in kinds))


def crowding(placed, apart):
    """How many pairs of one kind stand nearer each other than `apart`."""
    return sum(1 for i, (k, x, y, _) in enumerate(placed) for k2, x2, y2, _ in placed[:i]
               if k == k2 and math.dist((x, y), (x2, y2)) < apart)


def place_fair_retrying(items, starts, candidates_fn, place_fn, min_separation_fn, get_objects, set_objects,
                         clear_from_starts=400, seed=None, fairness=85, tolerance=None, attempts=None,
                         avoid_points=(), avoid_clearance=0, groups=None, apart=0.0, own=False, twins=True):
    """place_fair(), retried with perturbed seeds until the fairness dial's
    tolerance is met, keeping the fairest attempt seen as a fallback - never
    a hard error with nothing placed. tolerance/attempts default to
    tolerance_for(fairness)/attempts_for(fairness); pass them explicitly to
    override the dial's mapping. get_objects/set_objects: the map's own
    objects()/set_objects(), used to roll back a rejected attempt before the
    next trial (a trial's placements must not leak into the next attempt).
    twins: whether two of one kind nearer than `apart` are worth another try (sites) or not (lairs)."""
    tolerance = tolerance_for(fairness) if tolerance is None else tolerance
    attempts = attempts_for(fairness) if attempts is None else attempts
    base_seed = seed if seed is not None else random.randrange(2**31)
    starting_objects = list(get_objects())
    best = None
    for attempt in range(attempts):
        set_objects(starting_objects)
        placed, report = place_fair(items, starts, candidates_fn, place_fn, min_separation_fn,
                                     clear_from_starts, seed=base_seed + attempt, fairness=fairness,
                                     avoid_points=avoid_points, avoid_clearance=avoid_clearance, groups=groups,
                                     apart=apart, own=own)
        spread = spread_of(report)
        result_objects = list(get_objects())
        # Rank attempts by how many items they placed first, then by fairness:
        # an attempt that drops most of the items is trivially "even" and
        # must never beat one that places them all. Then the fewest twins side by side: judged on evenness alone, three
        # signal fires stood in one clump and a well spaced attempt was thrown away (g685, 2026-12-24).
        crowd = crowding(placed, apart) if apart and twins else 0
        rank = (-len(placed), kind_gap(placed, len(starts), groups) if fairness >= 55 else 0, crowd, spread)
        if best is None or rank < best[3]:
            best = (placed, report, result_objects, rank)
        if spread <= tolerance and len(placed) == len(items) and not crowd and (fairness < 70 or rank[1] == 0):
            return placed, report
    set_objects(best[2])
    return best[0], best[1]


def place_mirrored(items, starts, center, frames, base_candidates, accept, place_fn, min_separation_fn,
                   clear_from_starts=400, seed=None, avoid_points=(), avoid_clearance=0, exact=False, apart=0.0, most=None):
    """Perfect symmetry (the dial at 100): every share of the map gets the same
    items in the same places relative to its base. `frames` holds one
    (origin, heading) per share - a base and its direction to the middle;
    items are taken in orbits of one per share, all of one kind. A position
    is chosen among `base_candidates` (points near the first share's
    base(s)) and carried into every other share's frame (same distance, same
    angle off the heading), so it works whether or not the bases stand on a
    regular ring. A position is used only if every copy is on acceptable ground
    (`accept(x, y)`), clear of the bases, of each other and of everything
    already placed. What doesn't make a whole orbit goes in the middle if one
    item is left over and the middle is free, and is otherwise left out (a
    lair or site for some bases but not others would not be symmetric).
    apart: as in place_fair - spots with that elbow room are looked for first, any that fit after.
    most: whole orbits are never rounded up past this many items.
    Returns (placed, report, left_out)."""
    rng = random.Random(seed)
    cx, cy = center
    order = len(frames)
    counts = {}
    for kind in items:
        counts[kind] = counts.get(kind, 0) + 1
    # Whole orbits (one of each per share), rounded by chance so the map gets
    # as many as asked on average: 6 lairs for 4 bases is 1 or 2 each, even
    # odds (always rounding up gave mirrored maps ~20% more lairs). Each orbit
    # is of the kind most wanted at that point; one left over may go in the middle.
    total = len(items)
    whole, frac = divmod(total / order, 1) if total else (0, 0)
    if exact:       # counts the player typed: never more than asked (the rest is squeezed in elsewhere)
        n_orbits = int(whole)
    else:
        n_orbits = max(1, int(whole) + (rng.random() < frac)) if total else 0
        if most is not None:
            n_orbits = min(n_orbits, int(most) // order)
    want = dict(counts)
    orbits = []
    for _ in range(n_orbits):
        top = max(want, key=lambda k: (want[k], counts[k], k))
        orbits.append(top)
        want[top] -= order
    spare = total - n_orbits * order
    rest = {}
    if spare > 0:
        top = max(want, key=lambda k: (want[k], k))
        rest = {top: spare}
    rng.shuffle(orbits)
    placed = []

    (ox, oy), h0 = frames[0]
    elbow = [0.0]

    def turned(p, k):
        (bx, by), hk = frames[k]
        a = hk - h0
        dx, dy = p[0] - ox, p[1] - oy
        return bx + dx * math.cos(a) - dy * math.sin(a), by + dx * math.sin(a) + dy * math.cos(a)

    def fits(kind, p, also=()):
        if not accept(*p) or any(math.dist(p, s) < clear_from_starts for s in starts):
            return False
        if any(math.dist(p, q) < avoid_clearance for q in avoid_points):
            return False
        if any(math.dist(p, (px, py)) < max(elbow[0], min_separation_fn(kind, pk)) for pk, px, py, _ in placed):
            return False
        return all(math.dist(p, q) >= max(elbow[0], min_separation_fn(kind, kind)) for q in also)

    def nearby(kind, q, also, base=None):
        """The copy's own spot, or the nearest acceptable one within NUDGE:
        ground that is mirrored only roughly (rock walls, a terrain dial under
        100) would otherwise refuse most copies. At each step out, the ways that
        keep the copy's distance from its own base are tried first (sideways
        round it, not toward or away): a river across a share moved copies
        nearer or further, and the shares no longer played alike."""
        for r in (0.0,) + tuple(float(v) for v in range(40, NUDGE + 1, 40)):
            ring = [(q[0] + r * math.cos(step * math.pi / 6), q[1] + r * math.sin(step * math.pi / 6))
                    for step in range(1 if r == 0 else 12)]
            if base is not None:
                d = math.dist(q, base)
                ring.sort(key=lambda c: abs(math.dist(c, base) - d))
            for c in ring:
                if fits(kind, c, also):
                    return c
        return None

    def owner(p):
        return min(range(len(starts)), key=lambda i: math.dist(p, starts[i]))

    left_out = []
    pool = list(base_candidates)
    for kind in orbits:
        rng.shuffle(pool)
        pool.sort(key=lambda p: -min((math.dist(p, (x, y)) for _, x, y, _ in placed), default=1e9))
        for room, p in [(r, p) for r in ((apart * ELBOW_ROOM, 0.0) if apart else (0.0,)) for p in pool]:
            elbow[0] = room
            if not fits(kind, p):
                continue
            copies = [p]
            for k in range(1, order):
                q = nearby(kind, turned(p, k), copies, frames[k][0])
                if q is None:
                    break
                copies.append(q)
            if len(copies) == order:
                for q in copies:
                    place_fn(kind, *q)
                    placed.append((kind, q[0], q[1], owner(q)))
                break
        else:
            left_out += [kind] * order
        elbow[0] = 0.0
    leftover = [k for k, v in rest.items() for _ in range(v)]
    if len(leftover) == 1 and fits(leftover[0], center):
        place_fn(leftover[0], cx, cy)
        placed.append((leftover[0], cx, cy, owner(center)))
        leftover = []
    left_out += leftover
    return placed, fairness_report(starts, placed), left_out


def even_kinds(counts, fixed, shares, dial, seed, teams=None, most=None):
    """Auto counts by kind rounded to whole sets - one of each kind per share -
    with a chance of dial/100 + .25 from 55 up (Balanced 60: 85% of maps; Mirror 90: all; Natural, Wild: never),
    so at a fair dial every base can have the same kinds. The total stays
    within half a set of the budget; kinds keep their shares of it, largest
    first. Counts in `fixed` (typed by the player) and ports are left as they
    are. `most`: never rounded up past it (3 lairs at most came out as 6, one for each of six bases: settings check,
    2026-12-25); where it hasn't one for every share, the counts stay as drawn. Own random stream. Returns the new
    counts (or the same dict)."""
    import random as _random
    rng = _random.Random(seed)
    auto = {k: v for k, v in counts.items() if k not in fixed and k != 'ShipWright' and v > 0}
    total = sum(auto.values())
    if teams and len(set(teams)) == 1 and total < shares * .5:
        shares = len(teams)          # even teams with far too few for one each: the same kinds for every team
    if dial < 55 or shares < 2 or total < shares * .5 or rng.random() >= min(1.0, dial / 100.0 + .25):   # Natural/Wild stay mixed
        return counts
    sets = max(1, round(total / shares))
    if most is not None:
        sets = min(sets, max(0, int(most) - sum(counts.get(k, 0) for k in fixed)) // shares)
        if sets < 1:
            return counts
    share = {k: v * sets / total for k, v in auto.items()}
    got = {k: int(share[k]) for k in auto}
    order = sorted(auto, key=lambda k: (-(share[k] - got[k]), -auto[k], rng.random()))
    for k in order[:sets - sum(got.values())]:
        got[k] += 1
    out = dict(counts)
    for k in auto:
        out[k] = got[k] * shares
    return out

