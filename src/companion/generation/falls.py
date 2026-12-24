"""Waterfalls on surface maps: a stream on high ground pouring over a real cliff into a pool below.

Owner 2026-12-11: "a lot of the really special terrain and water features seem to not show up anymore". Surface
maps had no falls of their own: the only ones came inside scenes copied from stock maps, onto any ground ("waterfalls
to nowhere", FAULTS O-1), and the scene filter rightly took them all out. These are built for the ground they stand
on, as the stock maps and the toolkit's Water Lab build them (vendor docs/game/water.md, maps/water_lab/falls.py):

- Water is flat. The map's one water plane fills the pool at the cliff's foot; the stream above is its own standing
  water area at the lip's height, with a flowing strip over it, fed by a tarn at its head - water above the fall
  and water below it, never a fall out of dry rock.
- A fall's model stands at its foot, in the lower water, its lip reaching back over the upper level; the drop sets
  its scale (72 at scale 1, and a fall twice as high is twice as wide), so the step is cut sheer where it stands.
- Only where the land already makes a cliff: a face rising from low ground near the water level to a level top
  (a plateau's rim, a terrace, a bluff, a mesa, the frame), clear of the bases and the roads.

By chance, like everything else: most maps with such a cliff get one or two, some none. A fair map gets the same
falls in every share (the same cliff, turned); a loose one wherever they fit.
"""
import math
import random

import numpy as np

from companion.generation import odds

LIP = 72.0                         # a stock small fall's drop at scale 1
# (template, width at scale 1, weight, the most drop it's used for): narrow falls for tall cliffs, the broad one
# only on low ones (at scale 2 it would be 380 wide)
TEMPLATES = (('WaterfallC04', 40.0, .35, 999.0), ('WaterfallC02', 70.0, .4, 999.0), ('WideWaterfall01', 190.0, .25, 95.0))
COUNT = ((0, .3), (1, .42), (2, .22), (3, .06))
DROP = (40.0, 170.0)               # the drops a fall is made for
FAR_FROM_BASE = 1150.0             # from a base's start (its yard and first farm ring stay as they are)
FAR_FROM_ROAD = 220.0
REACH = 300 + 95 * 1.6               # a fall's stream and tarn reach this far inland at most (plan's look: run, tarn)
APART = 800.0
SOUND = 'Amb_WaterfallMoria'
SPARES = 6            # sites planned beyond the falls wanted
SIZES = (1.0, .75, .55)    # of the stream and tarn drawn, tried in turn where the land falls away under them


def _at(t, a, x, y):
    r, c = t.cell(x, y)
    return a[r, c]


def _site(t, px, py, ux, uy, L):
    """A fall where the land rises inland (ux, uy) from (px, py) on a cliff face: dict(lip point, inward heading,
    top height, drop, foot) or None. The top must be level for a stream's length, the foot near the water's level."""
    ex, ey = t.extent
    def inside(x, y):
        return 300 < x < ex - 300 and 300 < y < ey - 300
    # up to the top: the first point where the ground has levelled out (three steps running)
    top, calm = None, 0
    for k in range(0, 260, 10):
        x, y = px + ux * k, py + uy * k
        if not inside(x, y):
            return None
        calm = calm + 1 if _at(t, t.slope, x, y) < .2 else 0
        if calm >= 3:
            top = (x - ux * 20, y - uy * 20)
            break
    if top is None:
        return None
    H = float(_at(t, t.z, *top))
    # down to the foot
    foot = None
    for k in range(0, 260, 10):
        x, y = px - ux * k, py - uy * k
        if not inside(x, y):
            return None
        if _at(t, t.slope, x, y) < .25:
            foot = (x, y)
            break
    if foot is None:
        return None
    zf = float(_at(t, t.z, *foot))
    drop = H - 9.0 - L
    run = math.dist(top, foot)
    if not (DROP[0] <= drop <= DROP[1]) or zf - L > 25 or run > .9 * drop + 60:
        return None
    # the top level and dry for a stream's length inland, off the roads and the bases
    for k in range(20, 200, 20):
        x, y = top[0] + ux * k, top[1] + uy * k
        if (not inside(x, y) or abs(float(_at(t, t.z, x, y)) - H) > 16 or _at(t, t.slope, x, y) > .3
                or _at(t, t.water, x, y) or _at(t, t.corridor_dist, x, y) < FAR_FROM_ROAD * .6
                or _at(t, t.start_dist, x, y) < FAR_FROM_BASE):
            return None
    # ...and its whole stream and the tarn at its head (the look's longest run and widest tarn: carve) clear of the
    # roads - the upper water is deep, and no ford is laid on it (knobs wm-streams-8p, 2026-12-16: a road ran through
    # a tarn 300 inland, past the first 200 looked at)
    for k in range(200, int(REACH) + 1, 20):
        x, y = top[0] + ux * k, top[1] + uy * k
        if inside(x, y) and _at(t, t.corridor_dist, x, y) < FAR_FROM_ROAD:
            return None
    if (_at(t, t.start_dist, *foot) < FAR_FROM_BASE or _at(t, t.corridor_dist, *foot) < FAR_FROM_ROAD
            or _at(t, t.corridor_dist, *top) < FAR_FROM_ROAD):
        return None
    rock = getattr(t, 'rock', None)
    if rock is not None and _at(t, rock, *foot):
        return None
    return dict(lip=top, heading=math.atan2(uy, ux), top=H, drop=drop, foot=foot)


def plan(t, seed, center, fold=1, fair=False):
    """The falls this map gets: a list of sites (see _site) with their look drawn, each copy of a fair map's in
    turn. Draws only from its own dice."""
    if t.water_level is None:
        return []
    L = float(t.water_level)
    rng = random.Random(seed + 7300)
    want = odds.draw('falls', [k for k, _ in COUNT], [w for _, w in COUNT], rng)
    if not want:
        return []
    gy, gx = np.gradient(t.z, 10.0)
    face = (t.slope > .6) & (t.start_dist > FAR_FROM_BASE) & (t.corridor_dist > FAR_FROM_ROAD) & ~t.water
    rows, cols = np.nonzero(face)
    if not len(rows):
        return []
    order = list(range(len(rows)))
    rng.shuffle(order)
    copies = fold if fair and fold > 1 else 1
    chosen = []
    t.falls_want = want
    for i in order[:6000]:
        if len(chosen) >= (want + SPARES) * copies:    # spares: carve() takes the next where one can't be carved
            break
        r_, c_ = rows[i], cols[i]
        s = float(t.slope[r_, c_])
        ux, uy = float(gx[r_, c_]) / s, float(gy[r_, c_]) / s
        px, py = float(t.x[r_, c_]), float(t.y[r_, c_])
        group = []
        for k in range(copies):
            a = 2 * math.pi * k / copies
            ca, sa = math.cos(a), math.sin(a)
            qx = center[0] + (px - center[0]) * ca - (py - center[1]) * sa
            qy = center[1] + (px - center[0]) * sa + (py - center[1]) * ca
            site = _site(t, qx, qy, ux * ca - uy * sa, ux * sa + uy * ca, L)
            if site is None:
                break
            group.append(site)
        if len(group) < copies:
            continue
        if any(math.dist(g['lip'], f['lip']) < APART for g in group for f in chosen + group if f is not g):
            continue
        # the look, one draw for every copy: the model (by the drop), the stream and the tarn at its head
        drop = min(g['drop'] for g in group)
        fits = [(n, w, wt) for n, w, wt, most in TEMPLATES if drop <= most]
        name, width, _ = fits[odds.draw('fall_kind', list(range(len(fits))), [f[2] for f in fits], rng)]
        look = dict(template=name, width=width, run=rng.uniform(170, 300), tarn=rng.uniform(55, 95), wide=rng.uniform(1.0, 1.45),
                    bend=rng.uniform(-1, 1), phase=rng.uniform(0, math.tau))
        for g in group:
            g.update(look, group=len(chosen) // copies)
            g['drop'] = g['top'] - 9.0 - L
        chosen += group
    return chosen


def _half(f, half, wide, along):
    """The stream's half-width at `along`: the fall's own at the lip, easing out to its width further back, wider
    and narrower by turns."""
    back = np.clip((np.asarray(along, float) - 10) / 80, 0, 1)
    back = back * back * (3 - 2 * back)
    return half + (wide * (1 + .22 * np.sin(np.asarray(along, float) / 90 + 1.7 * f['phase'])) - half) * back


def _bend(f, along):
    """How far the stream's line swings off straight at `along` (its own two waves, the same on every copy)."""
    return f['bend'] * 45 * np.sin(along / 110 + f['phase']) + 15 * np.sin(along / 47 + 2 * f['phase'])


def carve(t, sites):
    """Cut each fall's place: a sheer step and a plunge pool at the foot (below the water plane, so it fills), the
    stream's channel inland from the lip and the tarn at its head. Returns the upper water areas
    [(name, points, height)] and the streams' centre lines [(points, width, height)]; sets t.upper_water."""
    L = float(t.water_level)
    upper = np.zeros(t.z.shape, bool)
    areas, streams = [], []
    kept = []
    clear = np.zeros(t.z.shape, bool)
    groups = {}
    for f in sites:
        groups.setdefault(f.get('group', id(f)), []).append(f)
    want = getattr(t, 'falls_want', len(groups))
    for group in groups.values():
        if len(kept) >= want * len(group):
            break
        before = t.z.copy()
        looks = [(f['run'], f['tarn']) for f in group]
        for size in SIZES:                  # a hilltop too small for the stream and tarn drawn may hold smaller ones
            for f, (run, tarn) in zip(group, looks):
                f['run'], f['tarn'] = run * size, max(tarn * size, 42.0)
            g_areas, g_streams, g_wet, g_clear, ok = [], [], np.zeros(t.z.shape, bool), np.zeros(t.z.shape, bool), True
            for f in group:
                ok = ok and _carve_one(t, f, L, g_areas, g_streams, g_wet, g_clear)
            if ok:
                break
            t.z = before.copy()             # a fair map's copies stand or go together
        if not ok:
            continue
        upper |= g_wet
        clear |= g_clear
        for name, pts, hgt in g_areas:
            areas.append((f'Fall {name} {len(areas) // 2 + 1}', pts, hgt))
        streams += g_streams
        kept += group
    sites[:] = kept
    t.upper_water = upper
    t.fall_clear = clear
    return areas, streams


def _carve_one(t, f, L, areas, streams, wet_all, clear_all):
    """One fall carved into t.z (see carve); False when its water would show outside its channel and tarn."""
    lx, ly = f['lip']
    h = f['heading']
    ux, uy = math.cos(h), math.sin(h)
    vx, vy = -uy, ux
    scale = f['drop'] / LIP
    # The stream is as wide as the fall where it pours over (owner 2026-12-11: falls "too small for how wide the
    # river leading to them is"), and may widen further back, as a brook narrows before it drops.
    half = max(14.0, f['width'] * scale / 2 * .85)      # at the lip
    wide = half * f['wide']                             # further back
    w = L + f['drop']                                   # the stream's water: the lip's height
    dx, dy = t.x - lx, t.y - ly
    along = dx * ux + dy * uy                           # inland +
    lat = dx * vx + dy * vy
    bend = _bend(f, along) * np.clip(along / 80, 0, 1)
    lat_s = np.abs(lat - bend)
    half_a = _half(f, half, wide, along)
    run, tarn = f['run'], f['tarn']
    # the plunge pool and the sheer step: everything in front of the lip across the fall's width goes down to
    # the pool's bed; the pool reaches out from the foot
    pool_r = max(70.0, half + 40)
    pcx, pcy = lx - ux * pool_r * .75, ly - uy * pool_r * .75
    dp = np.hypot(t.x - pcx, t.y - pcy)
    bed = L - 11.0
    # the notch the fall stands in: widening outwards like a gorge's mouth, its walls ragged, not a box
    notch = (half + 26) * (1 + .14 * np.sin(-along / 38 + f['phase']) + .08 * np.sin(lat / 23)) + .4 * np.clip(-along, 0, None)
    in_front = (along < -4) & (np.abs(lat) < notch) & (along > -pool_r * (1.35 + .2 * np.sin(lat / 37 + f['phase'])
                                                                          + .1 * np.sin(lat / 13)))
    pa = np.arctan2(t.y - pcy, t.x - pcx)
    pr = pool_r * (1 + .2 * np.sin(3 * pa + f['phase']) + .1 * np.sin(5 * pa + 2.3 * f['phase']))   # never round
    pool = dp < pr
    shore = (dp >= pr) & (dp < pr + 60)
    t.z = np.where(pool | in_front, np.minimum(t.z, bed + 6 * np.clip(dp / pr, 0, 1) ** 2), t.z)
    # ...and its sides and mouth lean back into the land, uneven, instead of standing sheer: where the land in front of
    # the fall was high they were a quarry, a pit with ruler-straight walls 150 high (visual survey, 2026-12-24)
    reach = pool_r * (1.35 + .2 * np.sin(lat / 37 + f['phase']) + .1 * np.sin(lat / 13))
    out = np.hypot(np.clip(np.abs(lat) - notch, 0, None), np.clip(-along - reach, 0, None))
    out = np.minimum(out, np.clip(dp - pr, 0, None))
    out = np.clip(out + 11 * np.sin(along / 19 + f['phase']) + 8 * np.sin(lat / 14 + 2 * f['phase']), 0, None)
    lean = 1.25 + .3 * np.sin(along / 29 + 2 * f['phase']) + .2 * np.sin(lat / 21 + f['phase']) + 3 * np.clip(1 + along / 70, 0, 1)
    t.z = np.where((along < -4) & (out < 260), np.minimum(t.z, L + 2.0 + out * lean), t.z)
    t.z = np.where(shore & (t.z < L + 1.5), np.minimum(t.z, L + 1.0 + (dp - pr) * .05), t.z)
    # the stream: a channel 10 deep below its water, banks rising to the top
    on = (along > -4) & (along < run) & (lat_s < half_a + 30)
    t.z = np.where(on, np.minimum(t.z, np.where(lat_s < half_a, w - 10, w + .5 + 11.5 * np.clip((lat_s - half_a) / 25, 0, 1))), t.z)
    # the tarn at its head
    tx, ty = lx + ux * (run + tarn * .6), ly + uy * (run + tarn * .6)
    dt = np.hypot(t.x - tx, t.y - ty)
    ang = np.arctan2(t.y - ty, t.x - tx)
    rim = tarn * (1 + .18 * np.sin(3 * ang + f['phase']) + .1 * np.sin(5 * ang + 2 * f['phase']))
    t.z = np.where(dt < rim + 30, np.minimum(t.z, np.where(dt < rim, w - 12 + 6 * (dt / rim) ** 2,
                                                               w + .5 + 11.5 * np.clip((dt - rim) / 30, 0, 1))), t.z)
    # Banks where the land falls a little short of the water (a brook on a ridge runs in its own raised bed): built
    # up to the bank's height and sloping away outside, but only by a little - where the land falls away further
    # the guard below drops the fall.
    LEVEE = 20.0
    bank_s = w + .5 + 11.5 * np.clip((lat_s - half_a) / 25, 0, 1) - .4 * np.clip(lat_s - half_a - 25, 0, None)
    bank_t = w + .5 + 11.5 * np.clip((dt - rim) / 30, 0, 1) - .4 * np.clip(dt - rim - 30, 0, None)
    channel = (along > -4) & (along < run) & (lat_s < half_a)
    # (each bank kept out of the other's water: the tarn's bank across the channel's end cut the stream off its tarn)
    for zone, target in (((along > -4) & (along < run + 10) & (lat_s >= half_a) & (lat_s < half_a + 75) & (dt >= rim), bank_s),
                         ((dt >= rim) & (dt < rim + 80) & ~channel, bank_t)):
        lift = (target - t.z) * zone
        t.z = np.where((lift > 0) & (lift <= LEVEE), target, t.z)
    # where the upper water stands: channel and tarn below their water, the lip's last stretch left to the model
    wet = ((on & (along > 15)) | (dt < rim + 25)) & (t.z < w)
    # its water areas: the stream as a strip, the tarn as a ring of points
    def P(a, b):
        return (lx + ux * a + vx * b, ly + uy * a + vy * b)
    # outlines that follow the water: the stream's banks a few units out either side of its wandering line, the
    # tarn's own rim - the ground there already stands above the water
    def edge(a_, sgn):
        hw = float(_half(f, half, wide, a_)) + 8
        return P(a_, float(_bend(f, a_)) * min(1.0, max(a_ / 80, 0.0)) + sgn * hw)
    steps = np.linspace(15, run, max(4, int((run - 15) / 20)))
    strip = [edge(a_, -1) for a_ in steps] + [edge(a_, 1) for a_ in steps[::-1]]
    ring = []
    for a_ in np.linspace(0, math.tau, 28, endpoint=False):
        rr = tarn * (1 + .18 * math.sin(3 * a_ + f['phase']) + .1 * math.sin(5 * a_ + 2 * f['phase'])) + 10
        ring.append((tx + rr * math.cos(a_), ty + rr * math.sin(a_)))
    # The game draws water wherever the ground is under its height inside an area's outline: a cliff edge
    # curving into the outline would show a sheet of water hanging in the air. Any such cell, and the fall is
    # undone.
    inside = _fill(t, strip) | _fill(t, ring)
    # (only the channel and the tarn themselves may lie under the water: the banks are carved down, never built up,
    # so where the land already fell away - a coast, a hill's far side - they stayed low and the stream's water lay
    # over them as a sheet; counted as wet, they had passed - Erebor 1v1, north review 2026-12-11)
    core = ((on & (along > 15) & (lat_s < half_a)) | (dt < rim)) & (t.z < w)
    bad = inside & (t.z < round(w)) & ~_grow(core, 2)
    if 0 < bad.sum() <= 6:
        # a stray pit or two at the notch's edge: filled, not worth the fall
        t.z = np.where(bad, round(w) + 1.0, t.z)
        bad = np.zeros_like(bad)
    # ...and the land must hold it in: the banks all round stand over the water. Where the hill already fell away under
    # the tarn's place, everything in its outline had counted as its own water: whole lakes hung up to 120 over the
    # meadows (29 of 133 surveyed maps, 2026-12-24).
    band = _grow(inside, 2) & ~inside & (along > 25)
    low = band & (t.z < round(w))
    if low.sum() > 6:
        return False
    t.z = np.where(low, round(w) + 1.0, t.z)
    if bad.any():
        return False
    wet_all |= wet
    clear_all |= _grow((pool | in_front | (dp < pr + 40) | on | (dt < rim + 30)), 3)
    areas += [('stream', strip, round(w)), ('tarn', ring, round(w))]
    line = [P(a_, float(_bend(f, a_)) * min(1.0, max(a_ / 80, 0.0))) for a_ in np.linspace(run + tarn * .3, 12, 11)]
    streams.append((line, 2 * wide * 1.22 + 16, round(w) + 1))      # (its banks rise over the strip's edges)
    f['water_height'] = round(w)
    return True


def _fill(t, points):
    """The grid cells inside a polygon of world points."""
    from PIL import Image, ImageDraw
    h, w = t.z.shape
    x0, y0 = float(t.x[0, 0]), float(t.y[0, 0])
    im = Image.new('1', (w, h), 0)
    ImageDraw.Draw(im).polygon([((px - x0) / 10.0, (py - y0) / 10.0) for px, py in points], fill=1)
    return np.asarray(im, bool)


def _grow(mask, n):
    out = mask.copy()
    for _ in range(n):
        out = out | np.roll(out, 1, 0) | np.roll(out, -1, 0) | np.roll(out, 1, 1) | np.roll(out, -1, 1)
    return out


def place(m, t, sites, seed):
    """Each fall's model at its foot in the pool, lip turned back over the stream, scaled to the drop; and its
    sound. Returns how many."""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    sound = _installed([SOUND])
    made = 0
    L = float(t.water_level)
    for f in sites:
        if not _installed([f['template']]):
            continue
        h = f['heading']
        fx, fy = f['lip'][0] - math.cos(h) * 6, f['lip'][1] - math.sin(h) * 6
        ground = float(_at(t, t.z, fx, fy))
        # the model's lip is its +y: turned towards the stream (inland)
        add_object(m, f['template'], fx, fy, angle=h - math.pi / 2, layer='Falls',
                   extra=[('objectPrototypeScale', 2, round(f['drop'] / LIP, 3))], z=L - ground)
        if sound:
            add_object(m, sound[0], fx - math.cos(h) * 60, fy - math.sin(h) * 60, layer='Sounds')
        made += 1
    return made
