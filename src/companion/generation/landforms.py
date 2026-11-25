"""Landform archetypes: the big shape of a map, before the noise detail.

Official skirmish maps are rarely "noise everywhere". Each has one idea in
its layout: a hill in the middle worth holding (Fords of Isen's crossing,
Helm's Deep's approach), a basin round a lake or marsh, ridges walling each
player's valley off with passes between them, or stepped mesa country.
Foundation-style generators start the same way - a macro shape chosen
first, then detail laid over it - and that is what makes two maps from the
same region feel like different places.

Every archetype here is fair by construction. Radial shapes depend only on
the distance from the map centre, and the ridge network follows the
boundaries between the starts' territories (each cell's nearest-minus-
second-nearest start distance), so every base sees the same shape whatever
the layout. Each fades out around the bases (start plateaus stay level).

  open      no macro shape: the region's own rolling noise
  hill      a stepped hill at the centre, flat-topped; corridors cut ramps
  basin     the centre sinks into a bowl, holding a lake if the map has water
  ridges    a ridge between each pair of neighbouring territories, with a
            pass where the road between them crosses
  terraces  mesa country: the land between the bases is stepped into flat
            terraces with cliff risers; roads grade ramps through them
"""
import math
import random

import numpy as np

from mapworkshop.mapkit.earth import fbm

FORMS = ('open', 'hill', 'basin', 'ridges', 'terraces')
CHOICES = ('auto',) + FORMS

# Regional leanings, on top of what the relief suggests.
REGION_BIAS = {
    'rohan': dict(open=2.0, hill=1.5),
    'shire': dict(open=1.5, hill=1.2, basin=1.0),
    'gondor': dict(hill=1.6, terraces=1.3),
    'isengard': dict(basin=1.6, terraces=1.3),
    'mordor': dict(terraces=1.8, ridges=1.4, basin=1.0),
    'ettenmoors': dict(ridges=2.0, terraces=1.2),
    'erebor': dict(ridges=1.6, terraces=1.4),
    'moria': dict(ridges=1.4, terraces=1.4),
    'harad': dict(terraces=1.6, open=1.2),
    'rhun': dict(open=1.6, basin=1.2),
    'lothlorien': dict(open=1.3, basin=1.2),
    'mirkwood': dict(open=1.2, basin=1.2, hill=1.0),
    'fangorn': dict(hill=1.2, ridges=1.1),
    'fornost': dict(hill=1.5, ridges=1.0),
    'dale': dict(open=1.3, hill=1.1),
}


def smoothstep(a, b, v):
    t = np.clip((v - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def choose(weights, roughness, option, seed):
    if option in FORMS:
        return option
    rng = random.Random(seed + 1500)
    rough = float(np.clip(roughness, 0, 1))
    pool = dict(open=1.4 - rough, hill=.8, basin=.6 + .2 * (1 - rough), ridges=.15 + 1.1 * rough,
                terraces=.1 + .9 * rough)
    for region, share in weights.items():
        for form, factor in REGION_BIAS.get(region, {}).items():
            pool[form] *= 1 + (factor - 1) * share
    forms = list(pool)
    return rng.choices(forms, weights=[max(pool[f], .01) for f in forms])[0]


def terrace(u, steps, riser=.28):
    """Stepped profile of 0..1 `u`: flat treads, steep risers."""
    k = np.floor(u * steps)
    frac = u * steps - k
    return (k + smoothstep(1 - riser, 1.0, frac)) / steps


def apply(form, z, x, y, sx, sy, starts, center, extent, start_dist, level, rough, seed, start_blend):
    """The landform laid over height array `z`. Returns (z, info): info
    carries what later steps need ('central_lake' for the basin). Noise is
    sampled at (sx, sy), the mirror-folded coordinates in free-for-all, so
    every wedge gets the same shape."""
    info = dict(form=form)
    if form == 'open':
        return z, info
    rng = random.Random(seed + 1501)
    cx, cy = center
    ex = min(extent)
    r = np.hypot(x - cx, y - cy)
    # Every archetype leaves the bases and their first farm ring alone.
    keep = smoothstep(start_blend * .85, start_blend + 450, start_dist)

    if form == 'hill':
        radius = ex * rng.uniform(.15, .2)
        height = 95 + 80 * rough + rng.uniform(0, 30)
        wob = 1 + .14 * fbm(sx, sy, scale=600, seed=seed + 1510, octaves=2)
        u = np.clip(1 - r / (radius * wob), 0, 1)
        u = smoothstep(0, .75, u)                        # a flat summit over the last quarter
        steps = 2 if height < 110 else 3
        shape = terrace(u, steps, riser=.32) * .75 + u * .25
        z = z + height * shape * keep
        info.update(summit=(cx, cy), summit_radius=radius * .25)
    elif form == 'basin':
        radius = ex * rng.uniform(.2, .26)
        depth = 45 + 45 * rough
        wob = 1 + .18 * fbm(sx, sy, scale=700, seed=seed + 1520, octaves=2)
        bowl = 1 - smoothstep(radius * .35, radius, r * wob)
        # Flatten the bowl floor towards one level so a lake reads as a lake.
        floor = level - depth
        z = z * (1 - bowl * keep) + np.minimum(z, floor + (z - level) * .25) * bowl * keep
        info.update(central_lake=True, lake_radius=radius * rng.uniform(.42, .55))
    elif form == 'ridges':
        z = z + _ridges(x, y, sx, sy, starts, center, ex, rough, seed, rng) * keep
    elif form == 'terraces':
        step = rng.uniform(34, 46) + 14 * rough
        mask = smoothstep(-.15, .3, fbm(sx, sy, scale=1100, seed=seed + 1530, octaves=3))
        # Step the open ground, not the steep rim (stepping a steep slope
        # makes a staircase of thin stripes rather than mesas).
        gy, gx = np.gradient(z, 10.0)
        mask *= 1 - smoothstep(.18, .35, np.hypot(gx, gy))
        cx_, cy_ = center
        edge = np.minimum(np.minimum(x, extent[0] - x), np.minimum(y, extent[1] - y))
        mask *= smoothstep(500, 900, edge)
        mask *= keep
        base = z - level
        stepped = level + step * (np.floor(base / step) + smoothstep(.7, 1.0, base / step - np.floor(base / step)))
        lift = (35 + 40 * rough) * mask
        z = z * (1 - mask) + (stepped + lift) * mask
    return z, info


def _ridges(x, y, sx, sy, starts, center, ex, rough, seed, rng):
    """Ridges along the boundaries between neighbouring territories, each
    broken by a pass midway between the two starts it separates."""
    pts = np.asarray(starts, float)
    d = np.stack([np.hypot(x - px, y - py) for px, py in pts])          # (n, H, W)
    order = np.argsort(d, axis=0)
    first, second = order[0], order[1]
    d1 = np.take_along_axis(d, order[:1], 0)[0]
    d2 = np.take_along_axis(d, order[1:2], 0)[0]
    gap = d2 - d1                                                        # 0 on a boundary
    # The boundary between two territories is a mirror line of the layout, so
    # a fair ridge can't wander across it; instead it swells and narrows,
    # and breaks into separate peaks, which reads as a natural ridge, not a bar.
    gap = np.maximum(0.0, gap - 110 * (fbm(sx, sy, scale=900, seed=seed + 1541, octaves=3) + .6))
    width = (260 + 120 * rough) * (.75 + .5 * (fbm(sx, sy, scale=700, seed=seed + 1542, octaves=2) + 1) / 2)
    crest = 1 - smoothstep(0, width, gap)
    crest = crest ** 1.4
    height = 120 + 110 * rough + rng.uniform(0, 30)
    # Rough crests with saddles, not a uniform wall.
    crest *= np.clip(.55 + .6 * fbm(sx, sy, scale=520, seed=seed + 1540, octaves=3), .15, 1.1)
    # Teammates' (close) starts have no wall between them.
    n = len(pts)
    pair_dist = np.hypot(pts[first, 0] - pts[second, 0], pts[first, 1] - pts[second, 1])
    crest *= smoothstep(1300, 1700, pair_dist)
    # A pass through each wall at the midpoint of the two starts.
    pass_shape = np.ones_like(crest)
    for i in range(n):
        for j in range(i + 1, n):
            mx, my = (pts[i] + pts[j]) / 2
            on = ((first == i) & (second == j)) | ((first == j) & (second == i))
            p = smoothstep(260, 620, np.hypot(x - mx, y - my))
            pass_shape = np.where(on, np.minimum(pass_shape, p), pass_shape)
    # Open the middle too: the centre stays a meeting ground.
    cx, cy = center
    middle = smoothstep(ex * .07, ex * .16, np.hypot(x - cx, y - cy))
    return height * crest * pass_shape * middle
