"""Turn a user-drawn polygon into one biome profile.

blend() picks a single random point inside the drawn polygon - "generate a
map from somewhere in this area" - rather than integrating the whole
polygon's overlap with every region. The point still gets a *soft* blend if
it happens to land where two regions' circles overlap (so border areas like
Mordor/Gondor still read as a blend), but a point solidly inside one region's
circle just uses that region - no forced averaging across the whole drawn
area. blend_by_area() is the earlier full-polygon-overlap version, kept for
reference/an eventual alternate mode, but no longer the default.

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


def reference_polygon(region) -> Polygon:
    cx, cy = region.center
    return Polygon([(cx + region.radius * math.cos(a), cy + region.radius * math.sin(a))
                    for a in [i * 0.4487989505 for i in range(14)]])  # 14-gon approximation of a circle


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


def weights_at_point(point: tuple[float, float]) -> dict[str, float]:
    """region id -> weight, for whichever regions' circles contain `point`,
    falling off linearly from 1.0 at the region's center to 0.0 at its
    radius. Only normalized down (never up) when a point sits in overlapping
    circles' shared ground sums to over 1.0 - an uncovered remainder is left
    as the implicit neutral/wilderness share, same as the area-based blend."""
    regions = load_regions()
    px, py = point
    raw = {}
    for region_id, region in regions.items():
        cx, cy = region.center
        distance = math.hypot(px - cx, py - cy)
        if distance <= region.radius:
            raw[region_id] = 1.0 - distance / region.radius
    total = sum(raw.values())
    if total > 1.0:
        raw = {region_id: w / total for region_id, w in raw.items()}
    return raw


def overlap_weights(drawn: Polygon) -> dict[str, float]:
    """region id -> area(drawn ∩ region) / area(drawn), for blend_by_area()."""
    regions = load_regions()
    drawn_area = drawn.area
    if drawn_area <= 0:
        raise ValueError('Drawn polygon has zero area')
    weights = {}
    for region_id, region in regions.items():
        overlap = drawn.intersection(reference_polygon(region)).area
        if overlap > 0:
            weights[region_id] = overlap / drawn_area
    return weights


def _build_profile(weights: dict[str, float], origin=None) -> BlendedProfile:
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


def blend_by_area(drawn: Polygon) -> BlendedProfile:
    """The whole-polygon area-overlap blend (pre-feedback default). Kept for
    an eventual alternate mode; blend() above is what the pipeline uses now."""
    return _build_profile(overlap_weights(drawn))
