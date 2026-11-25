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


def place_fair(items, starts, candidates_fn, place_fn, min_separation_fn, clear_from_starts=400, seed=None,
               avoid_points=(), avoid_clearance=0, fairness=85):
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
    Returns (placed, report); placed: [(kind, x, y, start_index), ...].
    """
    rng = random.Random(seed)
    items = list(items)
    rng.shuffle(items)
    placed = []
    fairness_fraction = min(max(fairness, 0), 100) / 100

    def nearest_distance(start_index):
        distances = [math.dist(starts[start_index], (x, y)) for _, x, y, _ in placed]
        return min(distances) if distances else float('inf')

    for kind in items:
        if rng.random() < fairness_fraction:
            # Serve whichever start is currently least-covered - directly
            # minimizes the eventual nearest-distance spread.
            target = max(range(len(starts)), key=lambda i: (nearest_distance(i), rng.random()))
        else:
            # fairness pulls toward uniform-random target selection - at
            # fairness=0 this is the only path taken, by construction.
            target = rng.randrange(len(starts))
        sx, sy = starts[target]
        candidates = [
            (x, y) for x, y in (candidates_fn(sx, sy, kind) if getattr(candidates_fn, 'by_kind', False)
                                else candidates_fn(sx, sy))
            if all(math.dist((x, y), s) >= clear_from_starts for s in starts)
            and all(math.dist((x, y), (px, py)) >= min_separation_fn(kind, pk) for pk, px, py, _ in placed)
            and all(math.dist((x, y), p) >= avoid_clearance for p in avoid_points)
        ]
        if not candidates:
            continue  # no legal site left under the spacing rules - skip rather than violate them (never optional)
        own = [(px, py) for pk, px, py, si in placed if si == target]
        x, y = max(candidates, key=lambda p: min((math.dist(p, o) for o in own), default=1e9))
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


def place_fair_retrying(items, starts, candidates_fn, place_fn, min_separation_fn, get_objects, set_objects,
                         clear_from_starts=400, seed=None, fairness=85, tolerance=None, attempts=None,
                         avoid_points=(), avoid_clearance=0):
    """place_fair(), retried with perturbed seeds until the fairness dial's
    tolerance is met, keeping the fairest attempt seen as a fallback - never
    a hard error with nothing placed. tolerance/attempts default to
    tolerance_for(fairness)/attempts_for(fairness); pass them explicitly to
    override the dial's mapping. get_objects/set_objects: the map's own
    objects()/set_objects(), used to roll back a rejected attempt before the
    next trial (a trial's placements must not leak into the next attempt)."""
    tolerance = tolerance_for(fairness) if tolerance is None else tolerance
    attempts = attempts_for(fairness) if attempts is None else attempts
    base_seed = seed if seed is not None else random.randrange(2**31)
    starting_objects = list(get_objects())
    best = None
    for attempt in range(attempts):
        set_objects(starting_objects)
        placed, report = place_fair(items, starts, candidates_fn, place_fn, min_separation_fn,
                                     clear_from_starts, seed=base_seed + attempt, fairness=fairness,
                                     avoid_points=avoid_points, avoid_clearance=avoid_clearance)
        spread = spread_of(report)
        result_objects = list(get_objects())
        if best is None or spread < best[3]:
            best = (placed, report, result_objects, spread)
        if spread <= tolerance:
            return placed, report
    set_objects(best[2])
    return best[0], best[1]
