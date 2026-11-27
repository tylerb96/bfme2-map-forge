"""Turn a user-drawn polygon into one biome profile.

blend() picks a single random point inside the drawn polygon - "generate a
map from somewhere in this area" - rather than integrating the whole
polygon's overlap with every region. The point still gets a *soft* blend if
it happens to land where two regions' circles overlap (so border areas like
Mordor/Gondor still read as a blend), but a point solidly inside one region's
circle just uses that region - no forced averaging across the whole drawn
area.

Numeric fields (height, lair affinity) blend by weighted average over
whichever regions cover the sampled point; categorical fields (texture,
vegetation, naming) blend by weighted *sampling* downstream using the
resulting `weights`, not averaging.
"""
import math
import random

from shapely.geometry import Point, Polygon

from companion.biomes.library import load_regions
from companion.biomes.model import BlendedProfile, HeightStyle

NEUTRAL_HEIGHT = HeightStyle(roughness=0.3, ridge=0.1, billow=0.3, elevation_bias=100.0, water_frequency=0.3)


def _aspect():
    """Image height / width: normalized y spans fewer pixels than x, so a
    region's circle (radius in image-width units) is taller in y. The board
    and its drawn fallback share one aspect, so no image needs loading."""
    from companion.biomes.board import ASPECT
    return ASPECT


def sample_point(drawn: Polygon, rng: random.Random, max_tries=1000) -> tuple[float, float]:
    """A uniformly random point inside `drawn` (rejection sampling against
    its bounding box - simple and exact for the small, roughly-convex
    freehand polygons this is drawn for)."""
    minx, miny, maxx, maxy = drawn.bounds
    for _ in range(max_tries):
        x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
        if drawn.contains(Point(x, y)):
            return (x, y)
    raise ValueError('Could not sample a point inside the drawn polygon - is it degenerate (zero area)?')


REACH = 0.10        # every region's influence scale (image-width units), so each gets a fair share
SHARPNESS = 3.0     # higher = crisper borders between neighbouring regions
WILD_FROM, WILD_TO = 1.5, 2.6   # remote ground (in REACH units from every pin) fades to the wilds


# Random spot (the GUI's Random, and the test tools): by chance -
#   region      one region, each with the same chance, big or small (a
#               spot anywhere on the board would be wilds a quarter of the
#               time and small Moria or Lorien almost never), anywhere
#               within most of its reach;
#   borderland  between two neighbouring regions: a true mix of the two;
#   anywhere    a spot anywhere on the board, wilds or not;
#   wilds       deliberately far from every region.
# The wilds lead as often as any one region (~1 in 16): the 'wilds' draw
# plus the share of 'anywhere' spots that land in them.
SPOT_ODDS = {'region': .785, 'borderland': .12, 'anywhere': .05, 'wilds': .045}


def random_spot(rng=random):
    """A random spot: (how it was drawn, the leading region or None for
    the wilds, (x, y)). /api/random-spot serves it to the GUI."""
    regions = list(load_regions().values())
    clamp = lambda v: min(.98, max(.02, v))                     # noqa: E731
    how = rng.choices(list(SPOT_ODDS), weights=list(SPOT_ODDS.values()))[0]
    if how == 'region':
        r = regions[rng.randrange(len(regions))]
        a, d = rng.uniform(0, 2 * math.pi), math.sqrt(rng.random()) * .9 * r.radius
        pt = (clamp(r.center[0] + math.cos(a) * d), clamp(r.center[1] + math.sin(a) * d / _aspect()))
    elif how == 'borderland':
        r = regions[rng.randrange(len(regions))]
        near = sorted((o for o in regions if o.id != r.id),
                      key=lambda o: math.hypot(o.center[0] - r.center[0], (o.center[1] - r.center[1]) * _aspect()))
        o = rng.choice(near[:3])
        f = rng.uniform(.35, .65)
        pt = (clamp(r.center[0] + f * (o.center[0] - r.center[0]) + rng.gauss(0, .012)),
              clamp(r.center[1] + f * (o.center[1] - r.center[1]) + rng.gauss(0, .012)))
    else:
        pt = (rng.uniform(.03, .97), rng.uniform(.03, .97))
        for _ in range(200 if how == 'wilds' else 0):
            if sum(weights_at_point(pt).values()) < .5:
                break
            pt = (rng.uniform(.03, .97), rng.uniform(.03, .97))
    w = weights_at_point(pt)
    return how, (max(w, key=w.get) if w and sum(w.values()) >= .5 else None), pt

def weights_at_point(point: tuple[float, float]) -> dict[str, float]:
    """region id -> weight at `point`. Every point belongs to the regions
    whose pins are nearest it - weighted by a soft nearest-neighbour rule,
    so a point near one pin is that region, and a point between two pins is
    a mix of both. Each region gets the same influence (REACH, nudged a
    little by its own radius), so a big region can't swamp a small
    neighbour; the wilds only take ground far from every pin."""
    regions = load_regions()
    px, py = point
    scores = {}
    for region_id, region in regions.items():
        cx, cy = region.center
        distance = math.hypot(px - cx, (py - cy) * _aspect())
        scale = .75 * REACH + .25 * region.radius
        scores[region_id] = distance / scale
    nearest = min(scores.values())
    raw = {k: math.exp(-SHARPNESS * (v * v - nearest * nearest)) for k, v in scores.items()}
    raw = {k: w for k, w in raw.items() if w > .02}
    total = sum(raw.values())
    u = min(1.0, max(0.0, (nearest - WILD_FROM) / (WILD_TO - WILD_FROM)))
    wild = u * u * (3 - 2 * u)
    return {k: w / total * (1 - wild) for k, w in raw.items() if w / total * (1 - wild) > .01}


def overlap_weights(drawn: Polygon) -> dict[str, float]:
    """region id -> average weight over the drawn shape (sampled on a grid),
    the same rule blend() applies at its one sampled point."""
    if drawn.area <= 0:
        raise ValueError('Drawn polygon has zero area')
    minx, miny, maxx, maxy = drawn.bounds
    totals, count = {}, 0
    steps = 24
    for i in range(steps):
        for j in range(steps):
            x = minx + (i + .5) / steps * (maxx - minx)
            y = miny + (j + .5) / steps * (maxy - miny)
            if not drawn.contains(Point(x, y)):
                continue
            count += 1
            for k, w in weights_at_point((x, y)).items():
                totals[k] = totals.get(k, 0.0) + w
    if not count:
        c = drawn.representative_point()
        return weights_at_point((c.x, c.y))
    return {k: v / count for k, v in totals.items()}


def _build_profile(weights: dict[str, float], origin=None) -> BlendedProfile:
    """Mix the regions' profiles by weight; whatever weight is left (a spot
    between regions) goes to a neutral profile, so the edge of a region
    fades rather than snaps."""
    regions = load_regions()
    covered = sum(weights.values())
    neutral_weight = max(0.0, 1.0 - covered)

    def field(name):
        total = neutral_weight * getattr(NEUTRAL_HEIGHT, name)
        for region_id, w in weights.items():
            total += w * getattr(regions[region_id].height, name)
        return total

    height = HeightStyle(**{f: field(f) for f in HeightStyle.model_fields})

    lair_affinity: dict[str, float] = {}
    lair_weight_total: dict[str, float] = {}
    for region_id, w in weights.items():
        for template, affinity in regions[region_id].lair_affinity.items():
            lair_affinity[template] = lair_affinity.get(template, 0.0) + w * affinity
            lair_weight_total[template] = lair_weight_total.get(template, 0.0) + w
    for template in lair_affinity:
        remaining = max(0.0, 1.0 - lair_weight_total[template])
        lair_affinity[template] += remaining * 1.0  # neutral affinity for the uncovered share
        lair_affinity[template] /= lair_weight_total[template] + remaining

    climate_forbidden = set()
    for region_id, w in weights.items():
        if w > 0:
            climate_forbidden |= set(regions[region_id].climate_forbidden)

    total_weight = covered + neutral_weight
    normalized = {rid: w / total_weight for rid, w in weights.items()}
    if neutral_weight > 0:
        normalized['neutral'] = neutral_weight / total_weight

    return BlendedProfile(weights=normalized, height=height, lair_affinity=lair_affinity,
                           climate_forbidden=climate_forbidden, origin=origin)


def blend(drawn: Polygon, seed=None) -> BlendedProfile:
    """Pick one random point inside `drawn` (seeded, so the same seed always
    picks the same point) and blend whichever regions' circles cover it.
    `profile.origin` carries the sampled point, e.g. for a preview to mark
    where on the map the generator actually drew from."""
    rng = random.Random(seed)
    point = sample_point(drawn, rng)
    return _build_profile(weights_at_point(point), origin=point)
