"""Underground realms: Moria-style delvings carved out of solid rock.

The surface generator shapes open country; this one starts from the
opposite end - everything is rock - and carves the playable space out of
it, the way Khazad-dum was delved:

- a hall for every base, big enough for a fortress and its farm ring;
- a great central hall (the Twenty-first Hall), its floor set with rows of
  dwarven columns;
- side chambers (guard-rooms, mine workings, tombs, troll pits) that hold
  lairs, capturable sites and treasure-strewn ruins;
- tunnels linking neighbouring halls, each hall to the centre, and each
  side chamber to the network, wandering as old mine roads do;
- either abyss fissures - chasms too deep to see the bottom of, crossed
  only on natural rock causeways where the tunnels pass (the Bridge of
  Khazad-dum, many times over) - or a still, black underground lake.

Free-for-all layouts are carved for one player's wedge and rotated to every
other, so each player's halls, tunnels and chambers are the same.

The camera: underground walls want to push the game camera up as it passes
near them (it follows a smoothed maximum of the terrain). Walls here are
kept modest (WALL_HEIGHT) and the map's cameraGroundMaxHeight is clamped to
the hall floor (camera_ground()), so the camera stays at floor level and
zooms the same everywhere - the "tricky zoom" of cave maps.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

from mapworkshop.mapkit.earth import fbm, gradient_noise
from mapworkshop.mapkit.relief import distance_to

from companion.generation.terrain import CELL, Terrain, _bed, chaikin, resample, smoothstep

FLOOR = 100.0
WALL_HEIGHT = 70.0
ABYSS_DEPTH = 150.0
START_HALL = 980.0
START_RADIUS = .32   # starts sit closer in than on the surface, so every hall is walled in by rock
SIZE_BONUS = 60      # extra cells per side: delvings need rock around them
# Farm rings that fit inside a start hall (the surface rings reach 1,460).
FARM_RINGS = ((430.0, 570.0, 4), (610.0, 760.0, 5), (780.0, 860.0, 4))
FARM_GAP = 400.0     # a little tighter than the surface's 480: cave halls are smaller


def _rotate(p, center, angle):
    dx, dy = p[0] - center[0], p[1] - center[1]
    c, s = math.cos(angle), math.sin(angle)
    return center[0] + dx * c - dy * s, center[1] + dx * s + dy * c


def _blob(center, radius, rng, wobble=.22, points=28):
    """An irregular closed outline (a chamber's wall line)."""
    phase = rng.uniform(0, 100)
    out = []
    for k in range(points):
        a = 2 * math.pi * k / points
        n = gradient_noise(np.array([math.cos(a) * 1.7 + phase]), np.array([math.sin(a) * 1.7 + phase]), 1.0,
                           int(phase * 1000) % 99991)[0]
        r = radius * (1 + wobble * n)
        out.append((center[0] + r * math.cos(a), center[1] + r * math.sin(a)))
    return out


def _wander(a, b, rng, amount):
    """A tunnel from a to b that wanders sideways like an old mine road."""
    pts = resample([a, b], 60.0)
    if len(pts) < 3:
        return [a, b]
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    nx, ny = -uy, ux
    s = np.linspace(0, length, len(pts))
    seed = rng.randrange(1 << 30)
    off = amount * gradient_noise(s, np.full_like(s, .5), max(500.0, length / 2.2), seed)
    taper = np.minimum(1, np.minimum(s, length - s) / 250.0)
    return chaikin([(p[0] + nx * o * tp, p[1] + ny * o * tp) for p, o, tp in zip(pts, off, taper)][::2] + [b], 2)


def build(profile, eco, starts, width, height, border, seed, symmetric=True, start_angle=-math.pi / 2,
          variant='auto', warnings=None):
    rng = random.Random(seed + 900)
    H, W = height + 2 * border, width + 2 * border
    yy, xx = np.indices((H, W))
    x = (xx - border) * CELL
    y = (yy - border) * CELL
    ex, ey = width * CELL, height * CELL
    center = (ex / 2, ey / 2)
    n = len(starts)
    if variant == 'auto':
        variant = rng.choices(['abyss', 'lake', 'halls'], weights=[.5, .25, .25])[0]

    # --- Plan one wedge (start 0), then rotate it to every start --------------------------------
    s0 = starts[0]
    to_center = math.atan2(center[1] - s0[1], center[0] - s0[0])
    hall_r = START_HALL * (1 if n <= 4 else .88)
    chambers = []      # (outline, kind)
    tunnels = []       # (polyline, width)
    side_specs = []
    # Chambers in the rock between this base and the next: an outer working
    # (mine, tomb or troll pit) out towards the map edge, and an inner guard
    # room between the bases and the great hall.
    reach = math.dist(s0, center)
    from_center = math.atan2(s0[1] - center[1], s0[0] - center[0])
    gap = from_center + math.pi / n * rng.choice((-1, 1))
    outer = (center[0] + reach * rng.uniform(1.05, 1.2) * math.cos(gap), center[1] + reach * rng.uniform(1.05, 1.2) * math.sin(gap))
    inner = (center[0] + reach * rng.uniform(.5, .62) * math.cos(gap), center[1] + reach * rng.uniform(.5, .62) * math.sin(gap))
    side_specs.append((outer, rng.uniform(420, 600), rng.choice(['mine', 'tomb', 'pit'])))
    side_specs.append((inner, rng.uniform(320, 460), 'guard'))
    hall_wobble = rng.uniform(.12, .2)
    tunnel_w = rng.uniform(300, 380)
    wander = rng.uniform(140, 260)
    plan_rng_state = rng.getstate()

    def for_start(i):
        angle = (2 * math.pi * i / n) if symmetric else 0.0
        local = random.Random()
        local.setstate(plan_rng_state)
        si = starts[i]
        out_ch, out_tn = [], []
        if symmetric:
            out_ch.append((_blob(si, hall_r, local, hall_wobble), 'start'))
            for (c, r, kind) in side_specs:
                cc = _rotate(c, center, angle)
                out_ch.append((_blob(cc, r, local, .25), kind))
                out_tn.append((_wander(si, cc, local, wander * .6), tunnel_w * .8))
        else:
            out_ch.append((_blob(si, hall_r, local, hall_wobble), 'start'))
            to_c = math.atan2(center[1] - si[1], center[0] - si[0])
            for (c, r, kind) in side_specs:
                rel = math.atan2(c[1] - s0[1], c[0] - s0[0]) - to_center
                d = math.dist(c, s0)
                cc = (si[0] + d * math.cos(to_c + rel), si[1] + d * math.sin(to_c + rel))
                out_ch.append((_blob(cc, r, local, .25), kind))
                out_tn.append((_wander(si, cc, local, wander * .6), tunnel_w * .8))
        out_tn.append((_wander(si, center, local, wander), tunnel_w))
        return out_ch, out_tn

    spokes = []        # each base's tunnel into the middle
    for i in range(n):
        ch, tn = for_start(i)
        chambers += ch
        tunnels += tn
        spokes.append(tn[-1][0])
    order = sorted(range(n), key=lambda i: math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]))
    ring_rng = random.Random(seed + 911)
    ring_state = ring_rng.getstate()
    for a, b in (zip(order, order[1:] + order[:1]) if n > 2 else [(order[0], order[1])]):
        r_ = random.Random()
        r_.setstate(ring_state)    # same wander for every ring tunnel: rotationally identical
        tunnels.append((_wander(starts[a], starts[b], r_, wander), tunnel_w))
    great = min(ex, ey) * rng.uniform(.09, .115)
    # The heart of the delving varies: a pillared great hall, a ring gallery
    # circling a small central shrine, or a warren of crossing tunnels.
    layout = rng.choices(['great', 'gallery', 'warren'], weights=[.45, .3, .25])[0]
    if layout == 'great':
        chambers.append((_blob(center, great, rng, .15, 36), 'great'))
    elif layout == 'gallery':
        ring_r = reach * rng.uniform(.42, .5)
        ring = [(center[0] + ring_r * math.cos(k / 48 * math.tau), center[1] + ring_r * math.sin(k / 48 * math.tau))
                for k in range(49)]
        tunnels.append((ring, tunnel_w * .9))
        great = great * .55
        chambers.append((_blob(center, great, rng, .15, 28), 'great'))
    else:
        great = great * .5
        chambers.append((_blob(center, great, rng, .2, 24), 'great'))
        wrng = random.Random(seed + 931)
        wstate = wrng.getstate()
        for i in range(n):
            r_ = random.Random()
            r_.setstate(wstate)
            a0 = math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]) + math.pi / n
            p0 = (center[0] + reach * .3 * math.cos(a0), center[1] + reach * .3 * math.sin(a0))
            p1 = (center[0] + reach * .75 * math.cos(a0 + .5), center[1] + reach * .75 * math.sin(a0 + .5))
            tunnels.append((_wander(p0, p1, r_, wander * .5), tunnel_w * .7))
            chambers.append((_blob(p1, r_.uniform(240, 320), r_, .25), 'guard'))
    if variant == 'lake':
        # The underground lake needs a big cavern to fill, whatever the layout.
        lake_hall = max(great, reach * random.Random(seed + 960).uniform(.36, .44))
        chambers.append((_blob(center, lake_hall, random.Random(seed + 961), .15, 36), 'great'))
        great = lake_hall

    # --- Carve --------------------------------------------------------------------------------
    img = Image.new('L', (W, H), 0)
    draw = ImageDraw.Draw(img)
    for outline, _ in chambers:
        draw.polygon([(px / CELL + border, py / CELL + border) for px, py in outline], fill=255)
    centre_img = Image.new('L', (W, H), 0)
    cdraw = ImageDraw.Draw(centre_img)
    for line, w in tunnels:
        pts = [(px / CELL + border, py / CELL + border) for px, py in line]
        draw.line(pts, fill=255, width=max(3, int(w / CELL)), joint='curve')
        cdraw.line(pts, fill=255, width=1)
    chasm_img = Image.new('L', (W, H), 0)
    if variant == 'abyss':
        cdraw2 = ImageDraw.Draw(chasm_img)
        shape_seed = seed + 955
        srng = random.Random(shape_seed)
        length, breadth = srng.uniform(800, 1150), srng.uniform(240, 340)
        dist_frac = srng.uniform(.72, .85)
        for i in range(n if symmetric else 1):
            # The same crack in every wedge: one seed, laid out in the wedge's own frame.
            crng = random.Random(shape_seed)
            a = math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]) + math.pi / n
            mid = (center[0] + math.dist(starts[i], center) * dist_frac * math.cos(a),
                   center[1] + math.dist(starts[i], center) * dist_frac * math.sin(a))
            cavern = _blob(mid, length * .55, crng, .2)
            draw.polygon([(px / CELL + border, py / CELL + border) for px, py in cavern], fill=255)
            for crack in _crack(mid, a, length, breadth, crng):
                cdraw2.polygon([(px / CELL + border, py / CELL + border) for px, py in crack], fill=255)
    open_mask = np.asarray(img) > 0
    # Rough the walls: noise eats into and out of the edge by up to ~60 units.
    rough = fbm(x, y, scale=160, seed=seed + 920, octaves=3)
    to_rock = distance_to(~open_mask) * CELL
    to_open = distance_to(open_mask) * CELL
    signed = np.where(open_mask, to_rock, -to_open) + 55 * rough
    open_mask = signed > 0

    # Rock pillars inside big open spaces (never on tunnels, starts or the hall centre).
    tunnel_core = distance_to(np.asarray(centre_img) > 0) * CELL
    start_dist = np.full((H, W), np.inf)
    for px, py in starts:
        start_dist = np.minimum(start_dist, np.hypot(x - px, y - py))
    # Sparse, distinct rock pillars: only the peaks of a broad noise field.
    pillar_noise = fbm(x, y, scale=340, seed=seed + 930, octaves=1)
    pillars = (pillar_noise > (.42 if variant == 'halls' else .52)) & (tunnel_core > 200)
    pillars &= (start_dist > hall_r + 60) & (np.hypot(x - center[0], y - center[1]) > great * .55)
    open_mask &= ~pillars

    # Heights: floor with a little texture, walls rising steeply to the rock mass.
    depth_into_rock = distance_to(open_mask) * CELL
    crown = fbm(x, y, scale=700, seed=seed + 940, octaves=3)
    z = FLOOR + 2.5 + 1.5 * fbm(x, y, scale=220, seed=seed + 941, octaves=2)   # always above a lake's water plane
    z = np.where(open_mask, z, FLOOR + smoothstep(0, 45, depth_into_rock) * (WALL_HEIGHT + 30 * crown))
    rock = ~open_mask

    abyss = np.zeros((H, W), bool)
    water_level = None
    fords = []
    if variant == 'abyss':
        crack = (np.asarray(chasm_img) > 0)
        signed_crack = np.where(crack, distance_to(~crack), -distance_to(crack)) * CELL
        crack = (signed_crack + 40 * fbm(x, y, scale=120, seed=seed + 956, octaves=2)) > 0
        crack &= open_mask & (start_dist > hall_r + 100)
        bridge = tunnel_core < 85
        abyss = crack & ~bridge
        fords = []
        ys_, xs_ = np.nonzero(crack & bridge)
        for r_, c_ in zip(ys_[::15], xs_[::15]):
            p_ = (float(x[r_, c_]), float(y[r_, c_]))
            if all(math.dist(p_, q) > 250 for q in fords):
                fords.append(p_)
        z = np.where(abyss, FLOOR - ABYSS_DEPTH * smoothstep(0, 60, distance_to(~abyss) * CELL), z)
    elif variant == 'lake':
        water_level = FLOOR - 1.0
        d = np.hypot(x - center[0], y - center[1])
        lake_r = great * .82
        warp = 1 + .25 * fbm(x, y, scale=300, seed=seed + 950, octaves=2)
        u = d / (lake_r * warp)
        bed = _bed(water_level, np.clip(1 - u, 0, 1) * lake_r, 14.0, shelf=28.0, drop=60.0)
        # A causeway across the lake for each tunnel into the hall.
        spoke_img = Image.new('L', (W, H), 0)
        sdraw = ImageDraw.Draw(spoke_img)
        for line in spokes:
            sdraw.line([(px / CELL + border, py / CELL + border) for px, py in line], fill=255, width=1)
        causeway = distance_to(np.asarray(spoke_img) > 0) * CELL < 80
        lake = (u < 1) & open_mask & ~causeway
        z = np.where(lake, bed, z)
        z = np.where(causeway & (u < 1.05), np.maximum(z, water_level + 2.0), z)

    t = Terrain(z=z, x=x, y=y, sx=x, sy=y, border=border, width=width, height=height, starts=list(starts),
                start_level=FLOOR, water_level=water_level)
    t.start_dist = start_dist
    t.corridors = [line for line, _ in tunnels]
    t.fords = fords
    t.corridor_dist = tunnel_core
    t.rock = rock | abyss
    t.below = True
    t.abyss = abyss
    t.chambers = chambers
    t.variant = variant
    t.great_hall = (center, great)
    t.layout = layout
    t.refresh()
    worn = 1 - smoothstep(30, 90, tunnel_core)
    t.track = worn * (smoothstep(400, 600, start_dist) * .7 + .3)
    return t


def _crack(mid, angle, length, breadth, rng):
    """A chasm outline: a jagged rift that is widest in the middle and
    pinches out to points at both ends, with a branch or two splitting off -
    the shape of a real fissure, not a drawn bar. Returns polygons (world)."""
    def rift(origin, heading, span, width, steps=18, jag=.35):
        ca, sa = math.cos(heading), math.sin(heading)
        nx, ny = -sa, ca
        left, right, spine = [], [], []
        drift = 0.0
        for k in range(steps + 1):
            f = k / steps * 2 - 1                                    # -1 .. 1 along the rift
            drift += rng.uniform(-1, 1) * span * .03
            drift *= .85
            along = f * span / 2
            cx = origin[0] + along * ca + drift * nx
            cy = origin[1] + along * sa + drift * ny
            w = width / 2 * max(0.0, 1 - f * f) ** .6 * (1 + rng.uniform(-jag, jag))
            sk = rng.uniform(-.25, .25) * w                         # the two lips don't mirror each other
            left.append((cx + nx * (w + sk), cy + ny * (w + sk)))
            right.append((cx - nx * (w - sk), cy - ny * (w - sk)))
            spine.append((cx, cy))
        return left + right[::-1], spine

    bend = rng.uniform(-.35, .35)
    main, spine = rift(mid, angle + bend * .3, length, breadth)
    polys = [main]
    for _ in range(rng.choice((1, 1, 2))):
        k = rng.randrange(len(spine) // 4, 3 * len(spine) // 4)
        side = rng.choice((-1, 1))
        heading = angle + side * rng.uniform(.6, 1.1)
        span = length * rng.uniform(.3, .45)
        base = spine[k]
        origin = (base[0] + math.cos(heading) * span * .45, base[1] + math.sin(heading) * span * .45)
        branch, _ = rift(origin, heading, span, breadth * rng.uniform(.4, .6), steps=10)
        polys.append(branch)
    return polys


def _fissures(x, y, open_mask, tunnel_core, start_dist, hall_r, center, starts, rng, seed, symmetric):
    """Chasms across the open caverns, cut wherever a tunnel needs to pass."""
    H, W = open_mask.shape
    img = Image.new('L', (W, H), 0)
    draw = ImageDraw.Draw(img)
    border = int(round(-x[0, 0] / CELL))
    n = len(starts)
    count = rng.randint(1, 2)
    angles = [rng.uniform(0, 2 * math.pi / n) for _ in range(count)]
    reach = math.dist(starts[0], center)
    for k, a0 in enumerate(angles):
        width = rng.uniform(170, 280)
        for i in range(n if symmetric else 1):
            a = a0 + 2 * math.pi * i / n + math.atan2(starts[0][1] - center[1], starts[0][0] - center[0]) + math.pi / n
            p0 = (center[0] + reach * .35 * math.cos(a), center[1] + reach * .35 * math.sin(a))
            p1 = (center[0] + reach * 1.2 * math.cos(a), center[1] + reach * 1.2 * math.sin(a))
            local = random.Random(seed + 960 + k)
            line = _wander(p0, p1, local, 160)
            draw.line([(px / CELL + border, py / CELL + border) for px, py in line], fill=255,
                      width=int(width / CELL), joint='curve')
    chasm = (np.asarray(img) > 0) & open_mask
    edge = fbm(x, y, scale=90, seed=seed + 970, octaves=2)
    chasm &= start_dist > hall_r + 120 + 60 * edge
    bridge = tunnel_core < 85
    crossings = chasm & bridge
    fords = []
    if crossings.any():
        ys, xs = np.nonzero(crossings)
        for r, c in zip(ys[::25], xs[::25]):
            p = (float(x[r, c]), float(y[r, c]))
            if all(math.dist(p, q) > 250 for q in fords):
                fords.append(p)
    return chasm & ~bridge, fords


def camera_ground():
    """(cameraGroundMinHeight, cameraGroundMaxHeight) keeping the camera's
    ground level on the hall floor, so walls never lift it."""
    return FLOOR - 10.0, FLOOR + 25.0


UNDERGROUND_PALETTE = dict(bed='RocksMud05', shore='RocksMud05', grass='RockMordor07', grass_alt='DirtMordor03',
                           grass_lush='RocksMud05', litter='StoneErebor08', field='StoneErebor05', dirt='StoneDG01',
                           track='StoneErebor05', rock='RockMordor01', snow='CliffErebor06', cliff='CliffErebor03')


def palette(eco):
    """Swap the resolved ecology's terrain palette for carved stone."""
    from companion.biomes import ecology as ecology_module
    names, index = [], {}
    for role in ecology_module.TEXTURE_ROLES:
        name = UNDERGROUND_PALETTE.get(role)
        if name and ecology_module._installed_texture(name):
            if name in names and role != 'cliff':
                index[role] = names.index(name)
                continue
            index[role] = len(names)
            names.append(name)
    for role in ecology_module.TEXTURE_ROLES:
        index.setdefault(role, index.get('rock', 0))
    eco.textures, eco.role_index, eco.snowline = names, index, None
    return eco


def paint_labels(t, eco, seed):
    """Floor, paving, worn tunnel floors, rough rock, walls and the abyss."""
    ri = eco.role_index
    mid = fbm(t.x, t.y, scale=300, seed=seed + 980, octaves=3)
    fine = fbm(t.x, t.y, scale=80, seed=seed + 981, octaves=2)
    labels = np.full(t.z.shape, ri['grass'], np.int32)
    labels[mid > .15] = ri['grass_alt']
    labels[(mid < -.25) & (fine > 0)] = ri['grass_lush']
    labels[(t.track > .35 + .1 * fine)] = ri['track']
    for sx_, sy_ in t.starts:                                   # paved yards round each fortress
        (rs, cs), d = t.window(sx_, sy_, 520)
        labels[rs, cs][d < 430 + 60 * fine[rs, cs]] = ri['field']
    center, great = t.great_hall
    hall = np.hypot(t.x - center[0], t.y - center[1]) < great * (.75 + .1 * fine)
    labels[hall & ~t.rock] = ri['litter']                       # the paved great hall
    labels[t.rock] = ri['rock']
    labels[t.slope > .8] = ri['cliff']
    labels[t.abyss] = ri['snow']                               # the abyss: near-black rock
    if t.water_level is not None:
        labels[t.z < t.water_level - .3] = ri['bed']
    return labels


DECOR = dict(
    columns=['MoriaModuleDwarvenGreatHallColumnA', 'MoriaModuleDwarvenGreatHallColumnB', 'MoriaModuleDwarvenGreatHallColumnC'],
    throne_columns=['MoriaModuleDwarvenThroneColumn'],
    arches=['MoriaModuleDwarvenCorridorArch'],
    torches=['GenericTorch2', 'EreborTorch'],
    remains=['MoriaSkeletonA', 'MoriaSkeletonB', 'MoriaSkeletonC', 'Skeleton', 'Bones04', 'Bones07'],
    furniture=['MoriaTableA', 'MoriaTableB', 'MoriaChairA', 'MoriaBoxA', 'MoriaBoxB', 'MoriaBoxC'],
    rubble=['MoriaRubble01', 'MoriaRubble02', 'DwarvishRuinSnow05', 'DwarvishRuinSnow07', 'BlueMtnRubble', 'BlueMtnRubble2'],
    ruins=['DwarvishRuinSnow02', 'DwarvishRuinSnow03', 'DwarvishRuinSnow04', 'DwarvishRuinSnow01'],
    mine=['EreborCart01', 'EreborCart03', 'EreborWheel', 'TimberPile01', 'Beams', 'LogBlock01'],
    rocks=['DarkRockGrey05', 'DarkRockGrey16', 'DarkRockGrey18', 'DarkRockGrey02', 'DarkRockGrey07', 'DarkRockGrey17'],
    sounds=['Amb_FireMoria1', 'Amb_BatSqueakSkitter1', 'Amb_DirtFall1', 'Amb_RockTumbleMedium', 'Amb_WaterTroughMoria'],
    fungus=['MirkwoodShrub03', 'OptBushLG01'],
)


def decorate(m, t, objectives, seed):
    """Columns in the great hall, arches at tunnel mouths, torches along the
    roads, chamber dressing by kind, rubble and rocks along walls."""
    from companion.biomes.ecology import _installed
    from companion.generation.features import _Builder
    rng = random.Random(seed + 990)
    kit = {k: _installed(v) for k, v in DECOR.items()}
    blocked = t.rock.copy() | (t.start_dist < 680)
    for x0, y0, r in objectives:
        (rs, cs), d = t.window(x0, y0, r)
        blocked[rs, cs] |= d < r
    b = _Builder(m, t, blocked, rng, seed)
    counts = {}

    def put(kind, x0, y0, layer, radius=12, angle=None, max_slope=.6):
        names = kit.get(kind) or []
        if not names:
            return False
        ok = b.put(rng.choice(names), x0, y0, layer, radius=radius, angle=angle, max_slope=max_slope)
        if ok:
            counts[layer] = counts.get(layer, 0) + 1
        return ok

    # The great hall: two or three rows of columns along a random axis.
    (cx, cy), great = t.great_hall
    axis = rng.random() * math.pi
    ux, uy, vx, vy = math.cos(axis), math.sin(axis), -math.sin(axis), math.cos(axis)
    rows = rng.choice((2, 2, 3))
    spacing = rng.uniform(220, 300)
    for rr in range(rows):
        off = (rr - (rows - 1) / 2) * rng.uniform(380, 520)
        for k in range(-6, 7):
            px, py = cx + ux * k * spacing + vx * off, cy + uy * k * spacing + vy * off
            if math.hypot(px - cx, py - cy) < great * .8 and t.corridor_dist[t.cell(px, py)] > 70:
                put('columns', px, py, 'GreatHallColumns', radius=30, angle=axis)
    # Arches where tunnels meet halls; torches along tunnels.
    for line in t.corridors:
        pts = resample(line, 90.0)
        for k, (px, py) in enumerate(pts):
            r, c = t.cell(px, py)
            if t.rock[r, c]:
                continue
            if k % 4 == 0:
                ax, ay = pts[max(0, k - 1)]
                bx, by = pts[min(len(pts) - 1, k + 1)]
                heading = math.atan2(by - ay, bx - ax)
                for side in (-1, 1):
                    # Walk out to the wall and hang a torch just inside it.
                    for d in range(60, 260, 20):
                        tx, ty = px - math.sin(heading) * side * d, py + math.cos(heading) * side * d
                        if t.rock[t.cell(tx, ty)]:
                            back = d - 30
                            put('torches', px - math.sin(heading) * side * back, py + math.cos(heading) * side * back,
                                'Torches', radius=40)
                            break
    # Chamber dressing.
    for outline, kind in t.chambers:
        if kind in ('start', 'great'):
            continue
        cx2 = sum(p[0] for p in outline) / len(outline)
        cy2 = sum(p[1] for p in outline) / len(outline)
        rad = sum(math.dist(p, (cx2, cy2)) for p in outline) / len(outline)
        mix = dict(guard=['furniture', 'remains', 'rubble', 'torches'], mine=['mine', 'mine', 'rubble', 'torches'],
                   tomb=['ruins', 'remains', 'throne_columns', 'rubble'], pit=['remains', 'remains', 'rocks', 'rubble'])[kind]
        for _ in range(rng.randint(8, 16)):
            a, d = rng.random() * math.tau, rng.uniform(.25, .8) * rad
            put(rng.choice(mix), cx2 + d * math.cos(a), cy2 + d * math.sin(a), 'Chamber' + kind.title(), radius=18)
        if kind in ('guard', 'pit') and rng.random() < .6:
            # A goblin camp: tents round a fire, with their clutter.
            from companion.generation.features import _ORC_CAMP
            camp = {k: _installed(v) for k, v in _ORC_CAMP.items()}
            if camp['tents'] and b.put(rng.choice(camp['fire'] or camp['tents']), cx2, cy2, 'GoblinCamp', radius=30):
                for k in range(rng.randint(3, 5)):
                    a = k / 4 * math.tau + rng.uniform(-.3, .3)
                    b.put(rng.choice(camp['tents']), cx2 + 110 * math.cos(a), cy2 + 110 * math.sin(a), 'GoblinCamp',
                          radius=45, angle=a + math.pi)
                for _ in range(6):
                    a, d = rng.random() * math.tau, rng.uniform(60, 180)
                    b.put(rng.choice(camp['clutter']), cx2 + d * math.cos(a), cy2 + d * math.sin(a), 'GoblinCamp', radius=14)
                counts['camps'] = counts.get('camps', 0) + 1
        if kind == 'tomb':
            counts['ruins'] = counts.get('ruins', 0) + 1
        if kit['sounds']:
            from mapworkshop.mapkit.blank import add_object
            add_object(m, rng.choice(kit['sounds']), cx2, cy2, 0.0, layer='Ambience')
    # Fallen rock and rubble along the walls; a few pale fungus clumps.
    wall_band = (~t.rock) & (distance_to(t.rock) * CELL < 90) & (t.start_dist > 700) & (t.corridor_dist > 120)
    ys, xs = np.nonzero(wall_band)
    if len(ys):
        idx = np.random.default_rng(seed + 991).permutation(len(ys))[:900]
        for k in idx:
            px, py = float(t.x[ys[k], xs[k]]), float(t.y[ys[k], xs[k]])
            choice = rng.random()
            if choice < .45:
                put('rocks', px, py, 'WallRocks', radius=35, max_slope=.9)
            elif choice < .7:
                put('rubble', px, py, 'WallRubble', radius=25, max_slope=.9)
            elif choice < .78:
                put('fungus', px, py, 'CaveFungus', radius=20, max_slope=.9)
    return counts


def lighting(m):
    """Dim, warm torchlight from above; deep shadow."""
    from mapworkshop.formats.lighting import decode, encode
    from mapworkshop.mapkit import weather
    chunk = m.chunk('GlobalLighting')
    data = decode(chunk.data, chunk.version)
    weather._apply_light(data, dict(light=(.62, .5, .38, .42), fill=(.18, .09, .03)))
    chunk.data = encode(data, chunk.version)
    return 'Weather\n' + '\n'.join(weather._fog_lines(((14, 10, 8), 2600, 9000))) + '\nEnd\n'


def add_cave_sky(m, t):
    """The retail cave sky dome (WaterReflectionSkydome_Cave): black beyond the rock."""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    if _installed(['WaterReflectionSkydome_Cave']):
        ex, ey = t.extent
        reach = math.hypot(ex / 2 + t.border * CELL, ey / 2 + t.border * CELL) * 1.1
        scale = max(1.0, math.ceil(reach / 3835.0 * 20) / 20)
        add_object(m, 'WaterReflectionSkydome_Cave', ex / 2, ey / 2, 0.0, layer='Sky',
                   extra=[('objectPrototypeScale', 2, scale)], z=-(68.0 * scale + 160.0))
