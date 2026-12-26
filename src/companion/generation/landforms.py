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
  plateau   a raised table in the middle, walled by cliffs, climbed by ramps
  highground every base sits on raised country; the land between
            territories falls away into valleys where streams gather
  canyon    a gorge with steep walls winds between the territories, open at
            the centre and the edge, crossed where the roads ramp into it
  crater    a ring wall round a sunken middle (a caldera), breached by a
            pass facing every base
  vales     every base lies in its own valley that opens towards the
            centre, walled from its neighbours by broad high shoulders
  dunes     wind-built sand ridges in long parallel waves (Harad, Rhun)
  drumlins  a field of smooth, elongated hills all aligned one way, as if
            an old glacier had passed over (the north)
  badlands  ground cut by a branching network of dry gullies, with rock
            spires standing among them

On top of the archetype come set pieces (set_pieces): lone buttes, rocky
outcrops and hollows scattered through the open ground - repeated in every
player's wedge when the terrain is mirrored, placed freely otherwise.
"""
import math
import random

import numpy as np

from companion.generation.feature_scale import fbm, m

from companion.generation import odds, region_odds

FOLD = .92            # = terrain.FOLD: exact copies from Terrain ~85 up (kept equal; terrain imports this module)

FORMS = ('open', 'hill', 'basin', 'ridges', 'terraces', 'plateau', 'highground', 'canyon', 'crater', 'vales',
         'dunes', 'drumlins', 'badlands')

# Regional leanings, on top of what the relief suggests.
REGION_BIAS = {
    'rohan': dict(open=2.0, hill=1.5, highground=1.4, drumlins=1.5),
    'shire': dict(open=1.5, hill=1.3, highground=1.2),
    'gondor': dict(hill=1.6, terraces=1.3, plateau=1.5, highground=1.2, vales=1.3),
    'isengard': dict(basin=1.6, terraces=1.3, canyon=1.3, crater=1.6),
    'mordor': dict(terraces=1.8, ridges=1.4, basin=1.0, canyon=1.6, plateau=1.4, crater=2.5, badlands=2.2),
    'ettenmoors': dict(ridges=2.0, terraces=1.2, canyon=1.5, highground=1.3, drumlins=2.0, vales=1.5),
    'erebor': dict(ridges=1.6, terraces=1.4, plateau=1.4, canyon=1.3, vales=1.8, crater=1.3),
    'moria': dict(ridges=1.4, terraces=1.4),
    'harad': dict(terraces=1.6, open=1.2, canyon=1.8, plateau=1.5, dunes=40.0, badlands=2.5),
    'rhun': dict(open=1.6, canyon=1.2, plateau=1.1, dunes=12.0, drumlins=1.3),
    'lothlorien': dict(open=1.3, highground=1.2, hill=1.1),
    'mirkwood': dict(open=1.2, ridges=1.1, highground=1.2),
    'fangorn': dict(hill=1.2, ridges=1.1, vales=1.6),
    'fornost': dict(hill=1.5, ridges=1.0, highground=1.5, plateau=1.2, drumlins=2.0),
    'dale': dict(open=1.3, hill=1.1, vales=1.4, drumlins=1.3),
}


REGION_ADD = {
    'harad': dict(dunes=1.6, badlands=.6, canyon=.6),
    'rhun': dict(dunes=.6, canyon=.2),
    'mordor': dict(crater=.9, badlands=.7, canyon=.6),
    'isengard': dict(crater=.5, canyon=.3, badlands=.2),
    'erebor': dict(crater=.25, canyon=.4),
    'ettenmoors': dict(canyon=.5, badlands=.2),
    'moria': dict(canyon=.4, badlands=.3, crater=.15),
    'gondor': dict(canyon=.15),
}


def smoothstep(a, b, v):
    t = np.clip((v - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


RADIAL = ('hill', 'basin', 'plateau', 'crater')      # shapes built round the map's middle
PAIRED = RADIAL                                      # ...that may be built as a pair or a set instead (apply)
# Where a two-sided map's (two teams, or a 1v1) hill, plateau or basin stands (terrain.build, own dice): in the middle,
# a pair on the flanks (across the line between the sides) or a pair forward, one before each side. Owner 2026-12-10:
# team maps all had "a central feature".
SPOTS = (('middle', .4), ('flanks', .35), ('forward', .25))


# Extra main features (owner 2026-12-11: "having multiple main features in a map is great ... larger maps can
# handle more of them"; "seems like we just get one hill or one pond in the middle"). Beside the landform, a map
# may hold one to three more big shapes - a hill, a mesa-like plateau, a crater, a lake basin - smaller than a
# landform's, away from the bases and from each other. A fair map repeats each in every share (the same shape,
# turned); a loose one places each where it fits. Bigger maps draw more of them.
EXTRA_KINDS = (('hill', .28), ('plateau', .24), ('crater', .24), ('basin', .24))
EXTRA_COUNT = ((6500, (.3, .5, .2, 0.0)), (9000, (.15, .45, .3, .1)), (1e9, (.1, .3, .4, .2)))   # by the map's side
EXTRA_COPIES = 8           # never more shapes than this in all (a fair 8-player map: one feature, eight copies)


def extras(starts, center, extent, seed, fold, start_angle, fair, start_blend, taken, farm_reach=1100.0):
    """[(kind, spots, scale)] - the extra features (EXTRA_KINDS), each at its spots: `fold` turned copies on a fair
    map, one spot otherwise. `taken`: [(point, radius)] already used (the landform's own shape). Own dice.
    Never in the middle - that is the landform's (owner 2026-12-10: team maps all "a central feature"; with the
    extras free to go there, 16 of 48 team maps had something in the middle, main 1) - and clear of each base's
    farm rings (`farm_reach`; nearer, three 4v4s and 3v3s lost farm sites - local/scratch play probe 2026-12-11)."""
    rng = random.Random(seed + 1630)
    ex, ey = extent
    side = math.sqrt(ex * ey)
    weights = next(w for top, w in EXTRA_COUNT if side < top)
    count = odds.draw('extra_count', [0, 1, 2, 3], list(weights), rng)
    copies = fold if fair and fold > 1 else 1
    count = min(count, EXTRA_COPIES // copies)
    out, taken = [], list(taken)
    R = min(ex, ey) / 2
    for _ in range(count):
        kind = odds.draw('extra_form', [k for k, _ in EXTRA_KINDS], [w for _, w in EXTRA_KINDS], rng)
        scale = rng.uniform(.38, .55)
        rad = min(ex, ey) * .2 * scale * (1.15 if kind == 'basin' else 1.0)
        for _ in range(40):
            if copies > 1:
                a = start_angle + rng.uniform(0, 2 * math.pi / copies)
                rr = rng.uniform(.18, 1.0) * max(R - rad - 450, 1.0)
                pts = [(center[0] + rr * math.cos(a + 2 * math.pi * k / copies),
                        center[1] + rr * math.sin(a + 2 * math.pi * k / copies)) for k in range(copies)]
            else:
                pts = [(rng.uniform(rad + 450, ex - rad - 450), rng.uniform(rad + 450, ey - rad - 450))]
            if all(min(math.dist(p, s) for s in starts) > max(start_blend + 550, farm_reach + 100) + rad * .85
                   and math.dist(p, center) > .3 * R + .6 * rad
                   and rad + 400 < p[0] < ex - rad - 400 and rad + 400 < p[1] < ey - rad - 400
                   and all(math.dist(p, q) > rad + rq + 300 for q, rq in taken)
                   for p in pts) and all(math.dist(p, q) > 2 * rad + 300 for i, p in enumerate(pts) for q in pts[i + 1:]):
                out.append((kind, pts, scale))
                taken += [(p, rad) for p in pts]
                break
    return out


def choose(weights, roughness, option, seed, radial=1.0, dial=50):
    """The map's landform (FORMS) by chance from the region; `radial` scales the shapes built round the middle
    (a team pattern other than the arcs: its fight isn't round one middle). `dial`: how far the region counts
    (Geography; region_odds)."""
    if option in FORMS:
        return option
    rng = random.Random(seed + 1500)
    rough = float(np.clip(roughness, 0, 1))
    pool = dict(open=1.0 - .6 * rough, hill=.8, basin=.35 + .1 * (1 - rough), ridges=.15 + 1.1 * rough,
                terraces=.1 + .9 * rough, plateau=.35 + .6 * rough, highground=.5 + .3 * rough,
                canyon=.12 + .2 * rough, crater=.15, vales=.4 + .4 * rough, dunes=0.0,
                drumlins=.3 + .2 * (1 - rough), badlands=.02)
    anywhere = dict(pool)
    for region, share in weights.items():
        for form, factor in REGION_BIAS.get(region, {}).items():
            if form not in REGION_ADD.get(region, {}):
                pool[form] *= 1 + (factor - 1) * share
        # Signature landforms that only make sense in some lands (dunes in the
        # southern deserts, craters and badlands in the volcanic or ruined
        # east) are added by those regions alone, never by chance elsewhere.
        for form, extra in REGION_ADD.get(region, {}).items():
            pool[form] += extra * share
    pool = region_odds.leaned({k: max(v, .02) for k, v in anywhere.items()}, {k: max(v, .02) for k, v in pool.items()}, dial)
    for form in RADIAL:
        pool[form] *= radial
    forms = list(pool)
    return odds.draw('landform', forms, [max(pool[f], .002) for f in forms], rng)


def choose_water(weights, seed, dial=50):
    """The map's water character when Water is Auto: the usual rivers and
    ponds ('auto'), or a braided river, scattered pools, marshland or a great
    lake, by the region's own odds (region_odds.WATER) as far as the Geography
    dial brings them in."""
    pool = region_odds.water(weights, dial)
    return odds.draw('water_form', list(pool), list(pool.values()), random.Random(seed + 1650))


def terrace(u, steps, riser=.28):
    """Stepped profile of 0..1 `u`: flat treads, steep risers."""
    k = np.floor(u * steps)
    frac = u * steps - k
    return (k + smoothstep(1 - riser, 1.0, frac)) / steps


def apply(form, z, x, y, sx, sy, starts, center, extent, start_dist, level, rough, seed, start_blend, moat=False,
          pair=None, spots=None, scale=None):
    """The landform laid over height array `z`. Returns (z, info): info
    carries what later steps need ('central_lake' for the basin). Noise is
    sampled at (sx, sy), the mirror-folded coordinates in free-for-all, so
    every wedge gets the same shape. moat: a great lake will ring the
    central hill or plateau, so keep it small enough for the water to pass
    between it and the bases' level ground. pair=(vx, vy): a hill, plateau, crater or basin built twice, smaller, at
    center +- (vx, vy) - a point mirror, so a fair two-sided map stays fair - and the middle left open. spots: the
    same shape at each of these points instead (extra features, `extras`), `scale` its size."""
    info = dict(form=form)
    if form == 'open':
        return z, info
    rng = random.Random(seed + 1501)
    cx, cy = center
    ex = min(extent)
    r = np.hypot(x - cx, y - cy)
    shrink = 1.0
    if spots is None and pair is not None:
        spots = [(cx + pair[0], cy + pair[1]), (cx - pair[0], cy - pair[1])]
    near_x = near_y = None
    if spots and form in PAIRED:
        d_ = np.stack([np.hypot(x - px, y - py) for px, py in spots])
        nearest = d_.argmin(axis=0)
        r = d_.min(axis=0)
        near_x, near_y = np.asarray(spots, float)[nearest, 0], np.asarray(spots, float)[nearest, 1]
        shrink = .62 if scale is None else scale
        moat = False
    else:
        spots = pair = None
    # Every archetype leaves the bases and their first farm ring alone.
    # The bases and their farm rings (out to ~960) stay as they are; the shape
    # comes in fully soon after, so a crater wall or a plateau's edge still
    # stands where it passes between two bases on a crowded map.
    keep = smoothstep(start_blend * .8, start_blend + 250, start_dist)

    def calm(radius, amount=.7):
        # A big shaped feature quiets the noise across its footprint, so
        # rough country can't drown out the crater rim or the hill's steps.
        zone = (1 - smoothstep(radius * .9, radius * 1.5, r)) * keep
        return level + (z - level) * (1 - amount * zone)

    def ragged(radius, salt):
        # A single middle shape's outline: noise as big as the shape itself, or it's a circle (rims strayed 2-4% from one: the
        # round hill of g354, 2026-12-26). In a great lake's ring it stays tighter, to leave the water its room.
        amount = .25 if moat else .55
        return np.clip(1 + amount * fbm(sx, sy, scale=max(260.0, radius * .75), seed=seed + salt, octaves=3), .7, 1.12 if moat else 1.28)

    moat_cap = (min(math.dist(s, center) for s in starts) - start_blend * .9 - 30) if moat else 1e9
    if form == 'hill':
        radius = min(ex * rng.uniform(.15, .2) * shrink, moat_cap)
        height = 95 + 80 * rough + rng.uniform(0, 30)
        wob = ragged(radius, 1510)
        if spots:
            # a smaller hill of a pair or set: a few even terraces on a small round read as stamped rings - so
            # one step or two, on a more ragged, lopsided outline
            # (the wobble's scale with the hill's: its wall stands at half the radius, and a small one was a clean drum, g433)
            small = radius < 600
            wob = np.clip(1 + (.8 if small else .26) * fbm(sx, sy, scale=radius * .7 if small else 380, seed=seed + 1511, octaves=3), .55, 1.6)
        u = np.clip(1 - r / (radius * wob), 0, 1)
        u = smoothstep(0, .75, u)                        # a flat summit over the last quarter
        z = calm(radius)
        steps = 2 if height < 110 else 3
        if spots:
            steps = 1 if height < 125 else 2
        shape = terrace(u, steps, riser=.32) * .75 + u * .25
        z = z + height * shape * keep
        info.update(summit=(cx, cy), summit_radius=radius * .25, radius=radius)
    elif form == 'basin':
        radius = ex * rng.uniform(.2, .26) * shrink
        depth = 45 + 45 * rough
        # (the wobble's scale with the bowl's size: at 700 a small one - a pair's, an extra - stayed a circle)
        wob = 1 + .26 * fbm(sx, sy, scale=min(700.0, max(220.0, radius * 1.1)), seed=seed + 1520, octaves=2) if spots \
            else ragged(radius, 1520)
        bowl = 1 - smoothstep(radius * .35, radius, r * wob)
        # Flatten the bowl floor towards one level so a lake reads as a lake.
        floor = level - depth
        z = z * (1 - bowl * keep) + np.minimum(z, floor + (z - level) * .25) * bowl * keep
        info.update(central_lake=True, lake_radius=radius * rng.uniform(.42, .55))
    elif form == 'ridges':
        z = z + _ridges(x, y, sx, sy, starts, center, ex, rough, seed, rng) * keep
    elif form == 'plateau':
        reach = min(math.dist(s, p) for s in starts for p in (spots or [center]))
        radius = min(ex * rng.uniform(.17, .24) * shrink, reach * .58, moat_cap / 1.12)
        height = 60 + 60 * rough + rng.uniform(0, 25)
        # (the wobble's scale with the table's size, as the bowl's)
        small = radius < 520
        wob = np.clip(1 + (.8 if small else .2) * fbm(sx, sy, scale=radius * 1.4 if small else 520, seed=seed + 1550, octaves=3), .55, 1.6) \
            if spots else ragged(radius, 1550)
        z = calm(radius)
        edge = r / (radius * wob)
        table = 1 - smoothstep(.86, 1.0, edge)           # a cliff band at the rim
        crown = .1 * (1 - np.clip(edge, 0, 1))           # a gentle crown on top
        z = z + height * (table + crown) * keep
        info.update(summit=(cx, cy), summit_radius=radius * .6, radius=radius)
    elif form == 'highground':
        pts = np.asarray(starts, float)
        # The valleys run where two bases' country meets - bent by noise, so
        # they meander like real valleys instead of ruling straight lines
        # between the bases (between four bases on a square: a "+").
        bend = 380 + 160 * rough
        wx = x + bend * fbm(sx, sy, scale=1400, seed=seed + 1561, octaves=3)
        wy = y + bend * fbm(sx, sy, scale=1400, seed=seed + 1562, octaves=3)
        d = np.sort(np.stack([np.hypot(wx - px, wy - py) for px, py in pts]), axis=0)
        gap = d[1] - d[0] if len(pts) > 1 else np.full_like(z, 1e4)
        drop = 55 + 60 * rough + rng.uniform(0, 25)
        # Each base's country stays high; the ground between territories
        # falls into valleys (streams and rivers find them on their own).
        valley = 1 - smoothstep(120, 700 + 200 * fbm(sx, sy, scale=800, seed=seed + 1560, octaves=2), gap)
        z = z - drop * valley * smoothstep(start_blend * .7, start_blend + 200, start_dist)
    elif form == 'canyon':
        z = z - _canyon(x, y, sx, sy, starts, center, ex, rough, seed, rng) * keep
        info.update(canyon=True)
    elif form == 'crater':
        # Sized from the start ring, so the walls stand clear of every base.
        radius = min(math.dist(starts[0], center) * rng.uniform(.42, .55), ex * .22) * shrink
        wall = 70 + 60 * rough + rng.uniform(0, 25)
        width = radius * rng.uniform(.13, .2)
        z = calm(radius * 1.15, .75)
        wob = 1 + .2 * fbm(sx, sy, scale=min(500.0, max(200.0, radius * .9)), seed=seed + 1580, octaves=2) if spots \
            else ragged(radius, 1580)
        ring = np.exp(-((r - radius * wob) / width) ** 2)
        # A breach facing every base (fair), so each can march in.
        ox, oy = (cx, cy) if near_x is None else (near_x, near_y)     # each crater of a pair or set its own middle
        ang = np.arctan2(y - oy, x - ox)
        arc = np.full_like(z, 1e9)
        for px, py in starts:
            a = np.arctan2(py - oy, px - ox)
            arc = np.minimum(arc, np.abs(np.angle(np.exp(1j * (ang - a)))) * r)
        gap = smoothstep(140, 360, arc)
        floor = (30 + 25 * rough) * (1 - smoothstep(radius * .55, radius * .95, r))
        z = z + (wall * ring * gap * (.85 + .3 * fbm(sx, sy, scale=260, seed=seed + 1581, octaves=2)) - floor) * keep
        info.update(summit=(cx, cy), summit_radius=radius * .4, radius=radius)
    elif form == 'vales':
        pts = np.asarray(starts, float)
        # Each base's valley runs from it towards the middle. Where two valleys meet, the
        # ground used to switch from one's shoulder to the other's along the straight line
        # halfway between the bases: on a free layout (bases and middle off the ring) the two
        # shoulders differ there, and the switch drew a ruler-straight crease across the map.
        # Now the valleys blend over a few hundred units, and off a mirrored map the meeting
        # line wanders with the land (the plane warped by noise before it is shared out).
        # A mirrored map's valleys already matched where they met, and stay exact.
        qx, qy = x, y
        if sx is x:                                    # free (not folded): let the divides wander
            qx = x + 380 * fbm(x, y, scale=1100, seed=seed + 1591, octaves=3)
            qy = y + 380 * fbm(x, y, scale=1100, seed=seed + 1592, octaves=3)
        d = np.stack([np.hypot(qx - px, qy - py) for px, py in pts])
        share = np.exp(-(d - d.min(axis=0)) / 260.0)
        share = share / share.sum(axis=0)
        across = np.zeros_like(z)
        for i, (px, py) in enumerate(pts):
            ux, uy = cx - px, cy - py
            length = math.hypot(ux, uy) or 1.0
            ux, uy = ux / length, uy / length
            dist_line = np.abs((x - px) * uy - (y - py) * ux)
            across = across + share[i] * dist_line
        half = (520 + 160 * fbm(sx, sy, scale=900, seed=seed + 1590, octaves=2)) * rng.uniform(.85, 1.15)
        shoulder = (60 + 70 * rough + rng.uniform(0, 25)) * smoothstep(half, half + 520, across)
        z = z + shoulder * smoothstep(ex * .1, ex * .2, r) * keep
    elif form == 'dunes':
        heading = rng.uniform(0, math.pi)
        wave = m(rng.uniform(240, 420))
        u = sx * math.cos(heading) + sy * math.sin(heading)
        u = u + 120 * fbm(sx, sy, scale=900, seed=seed + 1595, octaves=2)
        crest = np.abs(np.sin(u / wave * math.pi)) ** .7
        field = smoothstep(-.3, .25, fbm(sx, sy, scale=1400, seed=seed + 1596, octaves=2))
        z = z + (34 + 22 * rough) * rng.uniform(.9, 1.4) * crest * field * keep
    elif form == 'drumlins':
        heading = rng.uniform(0, math.pi)
        # A drumlin field, not rows of waves (owner 2026-12-11, of a 1v1 striped edge to edge: "Those maps with the
        # 'waves' look weird"): the hills were one field stretched 3.2x along one heading over the whole map, 60-130
        # high - parallel ridges whose steep sides took the rock texture. Now less stretched, their lines bending
        # (the frame warped), in swarms over part of the land, and lower. Own dice (seed + 1601), so the landform's
        # other draws keep.
        drng = random.Random(seed + 1601)
        wu = sx + drng.uniform(300, 500) * fbm(sx, sy, scale=drng.uniform(1300, 1900), seed=seed + 1602, octaves=2)
        wv = sy + drng.uniform(300, 500) * fbm(sx + 1700, sy - 900, scale=drng.uniform(1300, 1900), seed=seed + 1603, octaves=2)
        u = wu * math.cos(heading) + wv * math.sin(heading)
        v = -wu * math.sin(heading) + wv * math.cos(heading)
        hills = np.clip(2 * fbm(u / drng.uniform(1.9, 2.5), v, scale=rng.uniform(220, 330), seed=seed + 1597, octaves=2),
                        0, 1.2) ** 1.3
        swarm = smoothstep(-.15, .3, fbm(sx, sy, scale=drng.uniform(1400, 2000), seed=seed + 1604, octaves=2))
        z = z + (42 + 30 * rough) * rng.uniform(.9, 1.3) * hills * swarm * keep
    elif form == 'badlands':
        gullies = (1 - np.abs(fbm(sx, sy, scale=rng.uniform(420, 650), seed=seed + 1598, octaves=4))) ** 5
        z = z - (28 + 25 * rough) * gullies * keep
        z = z + 14 * np.clip(fbm(sx, sy, scale=160, seed=seed + 1599, octaves=2), 0, None) * keep
        info.update(extra_pieces=('spire', 4))
    elif form == 'terraces':
        step = rng.uniform(34, 46) + 14 * rough
        mask = smoothstep(-.15, .3, fbm(sx, sy, scale=1100, seed=seed + 1530, octaves=3))
        # Step the open ground, not the steep rim (stepping a steep slope
        # makes a staircase of thin stripes rather than mesas).
        gy, gx = np.gradient(z, 10.0)
        mask *= 1 - smoothstep(.18, .35, np.hypot(gx, gy))
        edge = np.minimum(np.minimum(x, extent[0] - x), np.minimum(y, extent[1] - y))
        mask *= smoothstep(500, 900, edge)
        mask *= keep
        base = z - level
        stepped = level + step * (np.floor(base / step) + smoothstep(.7, 1.0, base / step - np.floor(base / step)))
        lift = (35 + 40 * rough) * mask
        z = z * (1 - mask) + (stepped + lift) * mask
    if spots:
        # two or more shapes, no one summit or centre-piece: the middle is open ground (the landmark keeps the centre)
        for k in ('summit', 'summit_radius', 'radius'):
            info.pop(k, None)
        info.update(spots=spots, spot_radius=radius)
        if pair is not None:
            info.update(pair=pair)
    return z, info


CANYON_SWIRL = 260.0     # how far a canyon's line wanders across the boundary it follows (about, either way)


def _canyon(x, y, sx, sy, starts, center, ex, rough, seed, rng):
    """A gorge along the boundaries between territories, meandering, with
    walls steep enough to read as cliffs. Open at the centre and the map
    edge, so it reads as a gorge rather than a moat."""
    pts = np.asarray(starts, float)
    # The gorge winds across the territory boundaries, not along them (eye review 2026-12-09: ruler-straight
    # arms from the corners to the middle, FAULTS T-9): the ground is swirled about the middle by an angle that
    # grows and shrinks with the distance out. On a mirrored map the swirl is the same at every angle, so every
    # share is still the others turned (the boundaries are mirror lines there - folded noise can't move them);
    # elsewhere each arm bends its own way.
    cx, cy = center
    rho = np.hypot(x - cx, y - cy)
    if np.array_equal(sx, x):
        wander = 2 * CANYON_SWIRL * fbm(x, y, scale=ex * .22, seed=seed + 1573, octaves=3)
    else:
        wander = 2 * CANYON_SWIRL * fbm(rho, np.zeros_like(rho), scale=ex * .22, seed=seed + 1573, octaves=3)
    turn = wander / np.maximum(rho, ex * .12)
    c, s_ = np.cos(turn), np.sin(turn)
    wx, wy = cx + (x - cx) * c - (y - cy) * s_, cy + (x - cx) * s_ + (y - cy) * c
    d = np.sort(np.stack([np.hypot(wx - px, wy - py) for px, py in pts]), axis=0)
    gap = (d[1] - d[0]) if len(pts) > 1 else np.full_like(x, 1e4)
    gap = np.abs(gap - 90 * fbm(sx, sy, scale=650, seed=seed + 1571, octaves=2))
    width = rng.uniform(110, 170) * (.8 + .4 * (fbm(sx, sy, scale=900, seed=seed + 1572, octaves=2) + 1) / 2)
    depth = 55 + 45 * rough + rng.uniform(0, 20)
    floor = 1 - smoothstep(width * .55, width, gap)
    reach = smoothstep(ex * .09, ex * .16, rho) * (1 - smoothstep(ex * .43, ex * .5, rho))
    return depth * floor * reach


# Set pieces that look different but play alike: in a varied fair map each
# share takes its own member of the piece's group, at the same place and size.
LOOKALIKES = {
    'butte': ('butte', 'crags', 'outcrop'),     # rock that blocks a patch of ground
    'outcrop': ('outcrop', 'gully'),            # a long barrier to walk round
    'gully': ('gully', 'outcrop'),
    'spire': ('spire', 'crags'),
    'mesa': ('mesa',),
    'knolls': ('knolls', 'dell', 'hollow'),     # gentle ground, walkable
    'dell': ('dell', 'knolls', 'hollow'),
    'hollow': ('hollow', 'knolls', 'dell'),
}


def set_pieces(z, x, y, sx, sy, starts, center, extent, start_dist, rough, seed, mirror, start_blend, extra=None,
               varied=False):
    """Scatter buttes, outcrops and hollows through the open ground. In a
    mirrored layout each piece is repeated in every player's wedge (so it
    stays fair); otherwise each is placed freely. varied: on a fair map each
    wedge's copy is drawn from the piece's look-alike group (LOOKALIKES) and
    turned its own way - the same footprint for play, a different look.
    Returns (z, pieces)."""
    rng = random.Random(seed + 1600)
    ex, ey = extent
    cx, cy = center
    n = len(starts)
    count = rng.randint(1, 3) + int(rough * 3)
    forced = list(extra or [])   # e.g. badlands: ('spire', 4) -> four extra spires
    pieces = []
    kinds = ['butte', 'outcrop', 'hollow', 'spire', 'mesa', 'gully', 'knolls', 'dell']
    kind_w = [1 + rough, 1 + rough, 1.2 - rough * .6, .5 + rough, .4 + .6 * rough, .4 + .8 * rough, 1.0, .8]
    free = mirror < FOLD or n < 2
    a0 = math.atan2(starts[0][1] - cy, starts[0][0] - cx)
    if forced:
        forced = [forced[0]] * forced[1]
        count += len(forced)
    for k in range(count):
        kind = forced.pop() if forced else rng.choices(kinds, weights=kind_w)[0]
        found = False
        for _ in range(40):
            if free:
                px, py = rng.uniform(600, ex - 600), rng.uniform(600, ey - 600)
            else:
                ang = a0 + rng.uniform(.25, .75) * 2 * math.pi / n
                rr = rng.uniform(.15, .45) * min(ex, ey)
                px, py = cx + rr * math.cos(ang), cy + rr * math.sin(ang)
            if (min(math.dist((px, py), s) for s in starts) > start_blend + 450
                    and 400 < px < ex - 400 and 400 < py < ey - 400):
                found = True
                break
        if not found:
            continue
        size = m(dict(spire=rng.uniform(45, 75), mesa=rng.uniform(280, 400), gully=rng.uniform(50, 80),
                      knolls=rng.uniform(70, 110), dell=rng.uniform(200, 300)).get(kind, rng.uniform(130, 260)))
        height = dict(spire=rng.uniform(70, 120), mesa=rng.uniform(40, 60), gully=-rng.uniform(25, 40),
                      knolls=rng.uniform(20, 35), dell=-rng.uniform(18, 30)).get(kind, rng.uniform(35, 75)) * (.7 + .6 * rough)
        turn = rng.uniform(0, math.pi)
        # Soft hollows and rises are never round: a near-circle with a raised
        # lip reads as a crater stamped into the ground.
        stretch = dict(outcrop=rng.uniform(1.4, 2.8), gully=rng.uniform(4.0, 7.0),
                       hollow=rng.uniform(1.3, 2.0), dell=rng.uniform(1.3, 2.0),
                       knolls=rng.uniform(1.2, 1.9)).get(kind, rng.uniform(1.0, 1.5))
        offsets = [(0.0, 0.0)]
        if kind == 'knolls':
            offsets += [(rng.uniform(-2.6, 2.6) * size, rng.uniform(-2.6, 2.6) * size) for _ in range(rng.randint(2, 4))]
        if free:
            spots = [(px, py, 0.0)]
        else:
            spots = []
            for i in range(n):
                a = 2 * math.pi * i / n
                spots.append((cx + (px - cx) * math.cos(a) - (py - cy) * math.sin(a),
                              cy + (px - cx) * math.sin(a) + (py - cy) * math.cos(a), a))
        looks = [kind] * len(spots)
        turns = [turn] * len(spots)
        if varied and not free:
            share_rng = random.Random(seed + 1650 + 31 * k)
            group = LOOKALIKES.get(kind, (kind,))
            looks = [group[(i + share_rng.randrange(len(group))) % len(group)] for i in range(len(spots))]
            turns = [share_rng.uniform(0, math.pi) for _ in spots]
        for (qx0, qy0, a), (ox, oy) in [(sp, o) for sp in spots for o in offsets]:
            share = next(i for i, sp in enumerate(spots) if sp[2] == a)
            look = looks[share]
            rot = turns[share] + a
            qx = qx0 + ox * math.cos(a) - oy * math.sin(a)
            qy = qy0 + ox * math.sin(a) + oy * math.cos(a)
            dx, dy = x - qx, y - qy
            u = (dx * math.cos(rot) + dy * math.sin(rot)) / (size * stretch)
            w = (-dx * math.sin(rot) + dy * math.cos(rot)) / size
            rr = np.hypot(u, w) * (1 + (.38 if kind in ('hollow', 'dell', 'knolls') else .18) * fbm(sx if look == kind else x, sy if look == kind else y,
                                                   scale=180, seed=seed + 1610 + k, octaves=2))
            h_ = height
            if look != kind:
                # A look-alike keeps the piece's footprint; its height suits its own kind.
                h_ = abs(height) * (-1 if look in ('gully', 'dell', 'hollow') else 1)
            if look in ('butte', 'mesa'):
                # cliff-sided and high-topped, but not a stamped disc (FAULTS T-10): a ragged outline, a cliff band
                # that widens and narrows, a talus skirt round the foot, a top that isn't a table
                nx_, ny_ = (sx, sy) if look == kind else (x, y)
                rr = rr * (1 + .22 * fbm(nx_, ny_, scale=max(50.0, size * .45), seed=seed + 1630 + k, octaves=2))
                # ...and bays and shoulders: the noise alone left a clean round drum now and then (g433, visual survey)
                lobe, th = random.Random(seed + 1633 + k), np.arctan2(w, u)
                rr = rr * 1.12 / (1 + sum(lobe.uniform(lo, hi) * np.sin(n_ * th + lobe.uniform(0, math.tau))
                                          for n_, lo, hi in ((2, .1, .2), (3, .1, .18), (5, .04, .09))))
                lip = (.55 if look == 'butte' else .65) + .25 * np.clip(
                    fbm(nx_, ny_, scale=110, seed=seed + 1631 + k, octaves=2) + .5, 0, 1)
                top = .9 + .1 * np.clip(fbm(nx_, ny_, scale=70, seed=seed + 1632 + k, octaves=2) * 2, -1, 1)
                shape = np.maximum((1 - smoothstep(lip, 1.0, rr)) * top, .22 * (1 - smoothstep(.95, 1.45, rr)))
            elif look == 'spire':
                shape = (1 - smoothstep(.0, 1.0, rr)) ** .6           # a steep rock needle
            elif look == 'crags':
                # A cluster of rock needles filling the same footprint.
                c = rr * (1 + .55 * np.clip(fbm(x, y, scale=max(40.0, size * .45), seed=seed + 1620 + k, octaves=2), -1, 1))
                shape = (1 - smoothstep(.0, 1.0, c)) ** .7
                h_ = abs(height) * 1.3
            elif look == 'gully':
                shape = (1 - smoothstep(.2, 1.0, rr)) ** 1.2         # a narrow ravine (height is negative)
            elif look == 'knolls':
                shape = (1 - smoothstep(.0, 1.0, rr)) ** 1.6
            elif look == 'dell':
                shape = (1 - smoothstep(.3, 1.0, rr)) ** 1.5         # a sheltered hollow (negative)
            elif look == 'outcrop':
                shape = (1 - smoothstep(.3, 1.0, rr)) ** 1.5          # a rocky spine
            else:
                shape = -(1 - smoothstep(.2, 1.0, rr)) ** 2 * .6      # a soft hollow
                h_ = abs(h_)
            z = z + h_ * shape
            pieces.append((look, qx, qy, size * stretch))
    return z, pieces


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


def hero(z, x, y, sx, sy, starts, center, extent, start_dist, rough, seed, mirror, start_blend):
    """One big asymmetric feature for maps that aren't mirrored (Fairness
    under 50, or team layouts): a mountain massif standing off to one side,
    so the map has a lopsided, memorable geography. Returns (z, info)."""
    rng = random.Random(seed + 1700)
    if mirror >= FOLD or rng.random() > .7:
        return z, None
    ex, ey = extent
    for _ in range(60):
        px, py = rng.uniform(.2, .8) * ex, rng.uniform(.2, .8) * ey
        if min(math.dist((px, py), s) for s in starts) > start_blend + 700:
            break
    else:
        return z, None
    heading = rng.uniform(0, math.pi)
    length = min(ex, ey) * rng.uniform(.22, .36)
    width = m(rng.uniform(260, 420))
    height = (130 + 90 * rough) * rng.uniform(.85, 1.2)
    dx, dy = x - px, y - py
    u = (dx * math.cos(heading) + dy * math.sin(heading)) / length
    v = (-dx * math.sin(heading) + dy * math.cos(heading)) / width
    v = v + .35 * fbm(x, y, scale=700, seed=seed + 1701, octaves=2)          # a bent spine
    body = np.clip(1 - u * u - v * v, 0, 1) ** .8
    crags = (1 - np.abs(fbm(x, y, scale=260, seed=seed + 1702, octaves=3))) ** 2
    keep = smoothstep(start_blend, start_blend + 500, start_dist)
    z = z + height * body * (.65 + .5 * crags) * keep
    return z, dict(kind='massif', at=(px, py))


# Impassable rock that composes the map, as the stock maps' cliffs do: on the
# official skirmish maps a median 23% of the ground is cliff (5-45%), against
# ~2% on ours before this (measured: local/wip/OFFICIAL_NOTES.md). The stock
# maps compose with a few deliberate shapes, not noise: spurs reaching in from
# the edge between the bases (Grey Mountains, Buckland, Minhiriath), a ring of
# outcrops round the middle (Tournament Hills), a long ridge between two
# sides with gaps (Weather Hills), an inner ring of heights broken where the
# roads come in. The kinds are drawn per map, and some maps stay open
# (Tournament Udun), so maps stay unalike.
MASSIF_KINDS = {            # kind: weight when the amount is left to the map
    'none': .12,
    'spurs': .26,
    'outcrops': .16,
    'crown': .10,
    'divide': .10,          # two-sided maps only (a 1v1, two teams); else spurs
    'rim': .08,             # a ragged mountain border, nothing inside
    'spurs+outcrops': .12,
    'crown+spurs': .06,
}
MASSIF_AMOUNT = {'none': None, 'some': (.4, .65), 'lots': (.95, 1.2)}
# Lots is Some and more: a second kind of rock beside the first, and never less than MASSIF_LEAST of the open ground. By
# the amount alone Lots came out with no more rock than Some (2.8% of the map against 3.0%, 6 line-ups, 2026-12-26): one
# kind of shape, a little broader, on ground the bases and roads had already taken.
MASSIF_MORE = {'spurs': 'outcrops', 'outcrops': 'spurs', 'crown': 'spurs', 'divide': 'outcrops', 'rim': 'spurs'}
MASSIF_LEAST = {'some': .13, 'lots': .42}
MASSIF_SWELL = 260.0        # the outlines swell at most this much to reach it
ROCK_NEAR = 650.0           # the rock's least distance from a fortress (its buildings reach ~500)
ROCK_LEAN = 500.0           # and how much further it stands, varying round the base


def _gap_angles(starts, center, fold, start_angle, fair, team_ids=None):
    """Directions from the centre that run between neighbouring bases (or
    teams): on a fair map the ideal ones, so every share gets the same.
    With teams (team_ids, one per start) only the gaps between bases of two
    different teams: rock between teammates split allies, and a two-sided
    team map below Balanced or with uneven teams could never have its divide
    (owner 2026-12-11: team maps all play alike, more so at low fairness)."""
    if fair and fold > 1:
        return [start_angle + 2 * math.pi * (k + .5) / fold for k in range(fold)]
    a = sorted((math.atan2(y - center[1], x - center[0]), (team_ids[k] if team_ids else k))
               for k, (x, y) in enumerate(starts))
    if len(a) < 2:
        return [a[0][0] + math.pi] if a else [0.0]
    pairs = list(zip(a, a[1:] + a[:1]))
    if team_ids and len(set(team_ids)) > 1:
        pairs = [(p, q) for p, q in pairs if p[1] != q[1]]
    return [(p + (q if q > p else q + 2 * math.pi)) / 2 for (p, _), (q, _) in pairs]


def _local(x, y, center, angle):
    """Coordinates along (from the centre outwards) and across a direction."""
    c, s_ = math.cos(angle), math.sin(angle)
    dx, dy = x - center[0], y - center[1]
    return dx * c + dy * s_, -dx * s_ + dy * c


def massifs(z, x, y, sx, sy, starts, center, extent, start_dist, rough, seed, mirror, fold=1,
            start_angle=0.0, choice='auto', farm_min=6, vary=False, crown_at=None, team_ids=None):
    """Raise impassable rock masses. Returns (z, rock mask, lift, info).
    Kept off every base's level ground (its farm sites are found round the
    rock afterwards); on a fair map (mirror >= FOLD) every share gets the same
    rock - the same shapes turned, their outlines from folded noise. Roads
    later cut passes where they must cross (terrain._corridors)."""
    rng = random.Random(seed + 5100)
    none = (z, np.zeros(z.shape, bool), np.zeros(z.shape), dict(kind='none', amount=0.0))
    if choice == 'none':
        return none
    kinds = list(MASSIF_KINDS)
    weights = list(MASSIF_KINDS.values())
    if fold == 2 or (team_ids and len(set(team_ids)) == 2):
        # Two sides (a 1v1, two teams): the divide - a ridge between them with
        # its passes, the official two-sided maps' classic - comes up more often
        # (~24% instead of ~10%; elsewhere it can't be built and turns to spurs). Halving it was tried for open
        # 1v1s (2026-12-01) and broke a great lake on a 1v1 (knobs); the land kind and flank rivers do the work.
        weights = [w * (2.5 if k == 'divide' else 1.0) for k, w in zip(kinds, weights)]
    kind = odds.draw('massif', kinds, weights, rng)
    if choice.startswith('kind:'):                 # a test hook: one kind, a middling amount
        kind, choice = choice[5:], 'some'
    if choice in ('some', 'lots') and kind == 'none':
        kind = odds.draw('massif_some', kinds[1:], weights[1:], rng)
    lo, hi = MASSIF_AMOUNT.get(choice) or (.3, 1.05)
    amount = rng.uniform(lo, hi)
    if kind == 'none':
        return none
    if choice == 'lots' and kind in MASSIF_MORE:
        kind = f'{kind}+{MASSIF_MORE[kind]}'
    fair = mirror >= FOLD and fold > 1
    gaps = _gap_angles(starts, center, fold, start_angle, fair, team_ids)
    if not fair:
        # Below the fold the rock needn't follow the ring of bases: its
        # directions wander and its middle moves off the map's middle, the
        # more the lower the Terrain dial (own dice: the other draws keep).
        free = float(np.clip((FOLD - mirror) / FOLD, 0, 1)) ** 2
        frng = random.Random(seed + 5190)
        step = 2 * math.pi / max(2, len(gaps))
        gaps = [g + frng.uniform(-.45, .45) * step * free for g in gaps]
        off, turn = frng.uniform(0, .22) * free * min(extent), frng.uniform(-math.pi, math.pi)
        center = (center[0] + off * math.cos(turn), center[1] + off * math.sin(turn))
    parts = kind.split('+')
    if 'divide' in parts and len(gaps) != 2:
        parts = ['spurs' if p_ == 'divide' else p_ for p_ in parts]
    nx, ny = (sx, sy) if fair else (x, y)
    ex, ey = extent
    R = min(ex, ey) / 2
    rho = np.hypot(x - center[0], y - center[1])
    base_r = float(np.mean([math.dist(s_, center) for s_ in starts]))
    wob = fbm(nx, ny, scale=rng.uniform(260, 420), seed=seed + 5101, octaves=3)      # outline roughness
    field = np.full(z.shape, -1e9)

    def jit():
        return 1.0 if fair else rng.uniform(.75, 1.25)
    pieces = []

    # A finer break for the rim's inner edge and the spurs' sides: the longer wobbles alone left them straight for
    # ~700 where a band ran thin (natural.py, on its own dice per outline, 2026-12-01). No draw from rng, so the
    # other dice stay put.
    fine = fbm(nx, ny, scale=200.0, seed=seed + 5114, octaves=2)
    if 'rim' in parts or 'spurs' in parts:
        # A ragged border: the map's edge rises into mountains, deeper here, shallower there.
        edge = R - rho if fair else np.minimum(np.minimum(x, ex - x), np.minimum(y, ey - y))
        depth = (150 + 300 * amount) * (1 + .9 * fbm(nx, ny, scale=900, seed=seed + 5102, octaves=2))
        # its inner edge broken at a shorter scale as well, or it runs parallel
        # to the map's border for long, ruler-straight stretches
        # ...and it stands back in bays and comes forward in shoulders, or its foot boxes the map in (2026-12-25)
        depth = depth + 380 * fbm(nx, ny, scale=760.0, seed=seed + 5123, octaves=2)
        field = np.maximum(field, depth - edge + 90 * wob + 70 * fine + 150 * fbm(nx, ny, scale=rng.uniform(420, 600),
                                                                                  seed=seed + 5109, octaves=3))
    if 'spurs' in parts:
        # From the edge towards the middle, between neighbouring bases.
        length = (.3 + .32 * amount) * R
        width = m(rng.uniform(260, 420)) * (.8 + .4 * amount)
        bend = rng.uniform(-.25, .25)
        # (its line swings up to about 200 either way: +-60 on a spur of 1,500 was still a ruled bar, 2026-12-26)
        swing = fbm(nx, ny, scale=1050.0, seed=seed + 5124, octaves=2)
        girth = fbm(nx, ny, scale=430.0, seed=seed + 5125, octaves=2)
        for g in gaps:
            L_, w_ = length * jit(), width * jit()
            u, v = _local(x, y, center, g + (0 if fair else rng.uniform(-.2, .2)))
            inward = R * 1.05 - u                        # 0 at the rim, growing towards the middle
            t_ = np.clip(inward / max(L_, 1), 0, 1)
            # tapering to a point, with shoulders and necks on the way
            half = w_ * (1 - .75 * t_ ** 1.5) * np.clip(1 + 1.2 * girth, .55, 1.6)
            # curving a little, all the same way, and wandering on the way
            # (a straight-sided spur reads as drawn; folded noise keeps a fair map fair)
            off = bend * inward * t_ + 120 * fbm(nx, ny, scale=650, seed=seed + 5106, octaves=2) + 420 * swing
            spur = np.where((inward > -400) & (inward < L_) & (u > 0), half - np.abs(v - off), -1e9)
            # ...and broken at a shorter scale too: the long wobble alone left straight sides ~700 long (natural.py,
            # measured on its own dice per outline, 2026-12-01)
            field = np.maximum(field, spur + 110 * wob + 80 * fine)
            pieces.append(('spur', g))
    if 'outcrops' in parts:
        # Big outcrops on a ring round the middle (Tournament Hills).
        ring = base_r * rng.uniform(.42, .62)
        size = m(rng.uniform(220, 330)) * (.8 + .45 * amount)
        per = 1 if amount < .5 else 2
        offs = [rng.uniform(-.5, .5) for _ in range(per)]
        turn = rng.uniform(0, math.pi)
        for g in gaps:
            for o in offs:
                a = g + o * math.pi / max(len(gaps), 2) + (0 if fair else rng.uniform(-.25, .25))
                rr = ring * jit()
                px, py = center[0] + rr * math.cos(a), center[1] + rr * math.sin(a)
                u, v = _local(x, y, (px, py), a + (turn if fair else rng.uniform(0, math.pi)))
                field = np.maximum(field, size * jit() - np.hypot(u / 1.5, v) + 120 * wob)
                pieces.append(('outcrop', a))
    if 'crown' in parts:
        # An inner ring of heights round the middle, open where each base's road comes in.
        cr = base_r * rng.uniform(.38, .5)
        thick = m(rng.uniform(140, 210)) * (.8 + .4 * amount)
        cc = crown_at or center              # Natural/Wild: round the landform's off-centre middle (terrain.build)
        ang = np.arctan2(y - cc[1], x - cc[0])
        rho_c = rho if crown_at is None else np.hypot(x - cc[0], y - cc[1])
        if fair:
            heads = [g - math.pi / len(gaps) for g in gaps]
        else:
            heads = [math.atan2(sy_ - cc[1], sx_ - cc[0]) for sx_, sy_ in starts]
        opening = rng.uniform(.28, .42) * 2 * math.pi / max(len(heads), 2)
        near = np.full(z.shape, np.inf)
        for b in heads:
            near = np.minimum(near, np.abs((ang - b + math.pi) % (2 * math.pi) - math.pi))
        # its radius and girth wander (one radius drew arcs of a circle - roadmap P1.T3; own dice, the rest keep)
        crng = random.Random(seed + 5119)
        cr_ = cr * (1 + .22 * fbm(nx, ny, scale=crng.uniform(500, 800), seed=seed + 5117, octaves=2))
        thick_ = thick * (.75 + .5 * np.clip(fbm(nx, ny, scale=300, seed=seed + 5118, octaves=2) + .5, 0, 1))
        field = np.maximum(field, np.where(near > opening / 2, thick_ - np.abs(rho_c - cr_), -1e9) + 90 * wob)
        pieces.append(('crown', cr))
    if 'divide' in parts:
        # A long ridge between the two sides, with two or three gaps.
        # Map flow F3 (step 23c, `vary`; own dice, seed + 8630): the ridge turns up to 40 degrees off the
        # line between the sides, and half the time breaks into two offset spurs that overlap - a way
        # weaving between them - so the divide isn't the same wall across the middle on every map. Both
        # keep a fair map fair: a line through the middle and an offset that flips sign across it are
        # both their own half-turn.
        turn, stagger = 0.0, 0.0
        if vary:
            vr = random.Random(seed + 8630)
            turn = vr.choice((-1, 1)) * math.radians(vr.uniform(0, 40))
            stagger = vr.uniform(160, 320) if vr.random() < .5 else 0.0
        u, v = _local(x, y, center, gaps[0] + turn)    # u runs along the ridge line
        if stagger:
            v = v - stagger * np.tanh(u / 250.0)       # two spurs, offset either side of the middle
        thick = m(rng.uniform(120, 190)) * (.8 + .4 * amount)
        # A ridge is never a ruler line: it wanders (folded on a fair map, so
        # both sides still get the same ridge).
        bend = fbm(nx, ny, scale=1400, seed=seed + 5103, octaves=2) * (170 if fair else 260)
        # Thicker and thinner along its length, its line wandering at a
        # shorter scale too - parallel straight sides read as a drawn band.
        girth = thick * (1 + .4 * fbm(nx, ny, scale=rng.uniform(320, 480), seed=seed + 5107, octaves=2))
        ridge = girth - np.abs(v - bend - 75 * fbm(nx, ny, scale=rng.uniform(420, 620), seed=seed + 5108, octaves=2))
        cuts = rng.choice((2, 3))
        span = R * .95
        hole = np.full(z.shape, 1e9)                    # how far along the ridge from the nearest gap's side
        for k in range(cuts):
            at = -span + 2 * span * (k + .5) / cuts
            wide = m(rng.uniform(180, 280))
            if fair:
                hole = np.minimum(hole, np.abs(np.abs(u) - abs(at)) - wide)     # the same gaps either side of the middle
            else:
                hole = np.minimum(hole, np.abs(u - at - rng.uniform(-200, 200)) - wide)
        if vary and random.Random(seed + 8631).random() < .4:
            # Now and then one more gap, anywhere along it (own dice: the shared ones stay as they were).
            er = random.Random(seed + 8632)
            at, wide = er.uniform(-span * .8, span * .8), m(er.uniform(180, 280))
            hole = np.minimum(hole, (np.abs(np.abs(u) - abs(at)) if fair else np.abs(u - at)) - wide)
        # The ridge comes to a rough point at each gap: cut across, its ends were ruled lines (2026-12-25).
        point = 1.3 * thick * np.clip(1 - (hole + 60 * fine) / (1.2 * thick), 0, None) ** 2
        field = np.maximum(field, np.where(hole < -60, -1e9, ridge + 80 * wob - point))
        pieces.append(('divide', gaps[0]))

    # Never on a base's building ground: the AI's base plans put every building within ~500 of the fortress
    # (Bases.big, the 86 general plans: median 250, the farthest 496), so the rock stays ROCK_NEAR and more away.
    # Past that the land comes first (owner 2026-12-11: "make a map and then place the farm sites as best we can
    # ... not dictate the map according to it"; "not always have an empty ring"): the rock's distance wanders round
    # each base, close on one side, further on another, and the farm sites are found round it afterwards. (It was
    # held off the farm rings: 780-1,250 all round, by the farm setting - the same empty ring on every map.) A base
    # left short of its farm minimum gets the rock pulled back round it (terrain.ease_rock).
    lean = np.clip(fbm(nx, ny, scale=900.0, seed=seed + 5122, octaves=2) + .5, 0, 1)
    near = ROCK_NEAR + (100.0 if farm_min >= 8 else 0.0) + ROCK_LEAN * lean
    # (the line wanders: a plain distance cut a spur's end into an arc of a circle round the base, too steep for the
    # outline's own noise to break - natural.py, knobs nat-7/nat-9)
    near = near + 150 * np.clip(fbm(nx, ny, scale=320.0, seed=seed + 5121, octaves=2) + .5, 0, 1)   # (outward only)
    keep = smoothstep(near, near + 300, start_dist)
    field = np.where(keep > 0, field * keep - 60 * (1 - keep), -1e9)
    # Leave room for the lairs, sites and hamlets: the rock takes at most a
    # share of the open ground beyond the farm rings (a crown with spurs on a
    # 4-player map took a third of the whole map and left room for 3 of 6
    # lairs). Over that, the thinnest rock goes first.
    inside = (x > 0) & (y > 0) & (x < ex) & (y < ey)
    free = inside & (start_dist > near + 300)
    cap = {'some': .22, 'lots': .6}.get(choice, .45) * float(free.sum())
    thr = 30.0
    if float(((field > thr) & inside).sum()) > cap:
        vals = field[inside & (field > thr)]
        thr = float(np.quantile(vals, 1 - cap / len(vals)))
        field = field - (thr - 30.0)
    elif choice in MASSIF_LEAST and free.any():
        most = field[free]
        short = 30.0 - float(np.quantile(most, 1 - MASSIF_LEAST[choice]))
        if short > 0:
            field = field + min(short, MASSIF_SWELL) * (keep > .5)
    # Every outline broken at a short scale too: the longer wobbles alone still left stretches ruled straight for 700+
    # (natural.py: rock straight edges, 8 in 60 maps - roadmap P1.T3)
    field = field + 40 * fbm(nx, ny, scale=90.0, seed=seed + 5120, octaves=2)
    core = field > 30
    # (100 + 110 * rough) until 2026-12-09: inner high ground stood a median 136 above the highest walkable ground,
    # EA's 57 and the community maps' 46 (P1.T1, local/scratch/peak_ref.py); the rock reads as rock by its mask
    # and texture, not its height.
    height = (70 + 80 * rough) * (.85 + .3 * (fbm(nx, ny, scale=260, seed=seed + 5105, octaves=3) + .5))
    # Not a flat-topped block on an 80-unit wall (FAULTS T-1): an uneven steep foot, the body climbing inward to
    # crags (local/scratch/massif_proto.py: Mirkwood 3v3 sheer walls 23 -> 5.5, block .42 -> .04).
    foot_w = 80 * (.75 + .5 * np.clip(fbm(nx, ny, scale=180, seed=seed + 5115, octaves=2) + .5, 0, 1))
    foot = smoothstep(0, foot_w, field)
    body = smoothstep(60, 420, field)
    crag = np.clip(1 - 2 * np.abs(fbm(nx, ny, scale=170, seed=seed + 5116, octaves=3)), 0, 1)
    lift = height * foot * (.8 + .2 * body) * (.8 + .4 * crag * (.3 + .7 * body))
    # (softly: on a mirrored map the folded field kinks along the mirror lines, and a body that climbs shows it as
    # a straight crease - natural.py, ground creases 2 -> 6 in 60 maps)
    from companion.generation.terrain import gaussian      # (here: terrain imports this module)
    lift = gaussian(lift, 2.5)
    return z + lift, core, lift, dict(kind='+'.join(parts), amount=round(amount, 2), pieces=len(pieces))
