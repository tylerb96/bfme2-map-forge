"""Auto leans toward what is really around the spot: the Geography dial
(roadmap 0.8-b). A spot on the coast makes a coastal map likelier, a spot in
the deep desert makes islands rare, a spot by the Sea of Rhun an inland sea -
by chance, never by rule, and never for anything the player chose.

Each family of Auto draws (land kind, ...) gets RAW multipliers from the
surroundings (biomes/geography.at), clipped to [0.05, 10], then softened by
the dial: m = raw ** (dial / 100). At 100 an island in the deep desert keeps
~1/20 of its usual odds; at 85 (the default) ~1/13; at 50 ~1/4.5; at 0
exactly 1 - the map is the one Auto made before the dial existed. The odds
composer (odds.py) multiplies these with any other tilt and clips the
product again, and logs them: the map can say why it leaned.

No dice here: the tilts change odds, never the number of draws, so every
later choice on the map keeps its own stream.
"""
import math

RAW_MIN, RAW_MAX = 0.05, 10.0
SEA_KINDS = ('coast', 'bay', 'isthmus', 'island_realm', 'island_chain', 'islands')


def _near(dist, reach):
    """1 at the feature, falling to 0 at `reach` (board widths)."""
    return max(0.0, min(1.0, 1.0 - dist / reach))


def radius(strength):
    """How wide around the spot to look: the exact surroundings at 100, the
    wider land at low settings (where it matters less anyway)."""
    return .08 - .06 * strength


def land_kind(g):
    """Raw multipliers for the land kind (landmass.choose) from geography.at."""
    sea = max(_near(g['ocean_dist'], .07), g['share']['ocean'] * 1.5)
    sea = min(1.0, sea)
    inland = _near(min(g['inland_sea_dist'], g['lake_dist'] * 1.6), .05)
    desert = g['share'].get('desert', 0.0)
    far = max(0.0, min(1.0, (g['ocean_dist'] - .10) / .15))     # 0 near the sea .. 1 deep inland
    out = {
        'coast': 1 + 9 * sea, 'bay': 1 + 7 * sea, 'isthmus': 1 + 5 * sea,
        'island_realm': 1 + 4 * sea, 'island_chain': 1 + 4 * sea, 'islands': 1 + 4 * sea,
        'inland_sea': 1 + 9 * inland,
        'continent': 1 - .6 * sea,
    }
    if sea < .05:
        # Inland: sea maps grow rare the farther from any sea (unless there is
        # an inland sea or lake to make one) - an island far inland is odd.
        dry = (1 - inland) * (.4 + .6 * far)
        for k in SEA_KINDS:
            out[k] *= 1 - .55 * dry
        out['inland_sea'] *= 1 - .8 * dry if inland < .05 else 1
    if desert > 0:
        for k in SEA_KINDS + ('inland_sea',):
            out[k] *= 1 - .9 * desert
    return out


def water_form(g):
    """Raw multipliers for the water character (landforms.choose_water: the
    usual rivers and ponds 'auto', or braided, pools, marsh, a great lake)."""
    river = _near(g['river_dist'], .025)
    lake = _near(g['lake_dist'], .03)
    marsh = min(1.0, max(2 * g['share'].get('marsh', 0.0), .8 * _near(g.get('marsh_dist', 1.0), .02)))
    desert = g['share'].get('desert', 0.0)
    forest = g['share'].get('forest', 0.0)
    out = {'auto': 1.0,
           'braided': (1 + 3 * river) * (1 - .5 * (1 - river) * (g['river_dist'] > .08)),
           'lake': 1 + 5 * lake,
           'marsh': (1 + 9 * marsh) * (1 + .5 * forest),
           'pools': 1 + .6 * forest + .5 * marsh}
    if desert > 0:
        # Dry land: wet characters fade; scattered pools (oases) belong there.
        for k, f in (('braided', .85), ('lake', .9), ('marsh', .95)):
            out[k] *= 1 - f * desert
        out['pools'] *= 1 + 1.5 * desert
    if g['share'].get('volcanic', 0.0) > 0:
        out['marsh'] *= 1 - .9 * g['share']['volcanic']
        out['pools'] *= 1 - .6 * g['share']['volcanic']
    return out


def _relief(g):
    """(mountains, plains, desert, volcanic) closeness, each 0..1."""
    high = max(_near(g['mountain_high_dist'], .05), g['share']['mountain_high'])
    mid = _near(g['mountain_mid_dist'], .04)
    low = _near(g['mountain_low_dist'], .03)
    mountains = min(1.0, max(high, .7 * mid, .4 * low))
    plains = (1 - mountains) * (1 - g['share'].get('forest', 0.0) * .3)
    return mountains, plains, g['share'].get('desert', 0.0), g['share'].get('volcanic', 0.0)


def massif(g):
    """Raw multipliers for the rock layout (landforms.massifs)."""
    m, p, d, v = _relief(g)
    big = 1 + 2.5 * m + 1.5 * v                     # layouts built from great rock masses
    return {'none': (1 + 1.5 * p) * (1 - .7 * m), 'outcrops': 1 + .8 * p + d,
            'spurs': 1 + 1.5 * m, 'spurs+outcrops': 1 + m + .5 * d,
            'crown': big, 'crown+spurs': big, 'rim': 1 + 2 * m + v, 'divide': 1 + 2 * m}


def landform(g):
    """Raw multipliers for the landform (landforms.choose)."""
    m, p, d, v = _relief(g)
    wet = max(g['share'].get('marsh', 0.0) * 2, _near(g['lake_dist'], .02))
    out = {'open': 1 + 1.2 * p, 'hill': 1 + .6 * p, 'drumlins': 1 + .8 * p, 'basin': 1 + .5 * p + wet,
           'ridges': 1 + 2.5 * m, 'highground': 1 + 1.5 * m, 'terraces': 1 + 2 * m, 'plateau': 1 + m + d,
           'canyon': 1 + 1.5 * m + 1.5 * d, 'vales': 1 + 2 * m,
           'dunes': 1 + 9 * d, 'badlands': 1 + 4 * d + 6 * v, 'crater': 1 + 9 * v}
    if m > .3:                                       # among ranges, flat open ground is rarer
        out['open'] *= 1 - .5 * m
        out['drumlins'] *= 1 - .5 * m
    return out


def mood(g):
    """Raw multipliers for the mood (atmosphere.choose) - only reweights the
    moods the region already has."""
    m, p, d, v = _relief(g)
    high = max(_near(g['mountain_high_dist'], .03), g['share']['mountain_high'])
    cold = max(high, g['share'].get('snow', 0.0), _near(g.get('snow_dist', 1.0), .05))
    sea = min(1.0, max(_near(g['ocean_dist'], .05), g['share']['ocean'] * 1.5))
    damp = max(g['share'].get('marsh', 0.0) * 2, g['share'].get('forest', 0.0))
    return {'snow': (1 + 4 * cold) * (1 - .95 * d) * (1 - .9 * v),
            'rain': (1 + 1.5 * sea + damp) * (1 - .9 * d) * (1 - .5 * v),
            'haze': 1 + sea + 1.5 * damp,
            'clear': (1 + .3 * p + d) * (1 - .7 * v),
            'dusk': 1 + .5 * d,
            'sun:ash': 1 + 2 * v, 'sun:ember': 1 + 2 * v}


def underground(g):
    """Raw odds multiplier for the delvings: high mountains around the spot."""
    m = max(_near(g['mountain_high_dist'], .04), g['share']['mountain_high'])
    return {'yes': 1 + 2 * m, 'no': 1.0}


FAMILIES = {'land_kind': land_kind, 'underground': underground, 'water_form': water_form,
            'massif': massif, 'massif_some': massif, 'landform': landform, 'mood': mood}


def forest_factor(point, dial):
    """A multiplier on the region's forest cover (a number, not a draw):
    up to ~2x inside the great forests, down to ~1/4 in the desert; softened
    by the dial like the odds. 1.0 at dial 0."""
    if not dial or point is None:
        return 1.0
    from companion.biomes import geography
    s = max(0.0, min(1.0, dial / 100.0))
    g = geography.at(point, radius(s))
    forest = max(g['share'].get('forest', 0.0), .5 * _near(g.get('forest_dist', 1.0), .03))
    raw = (1 + 1.2 * forest) * (1 - .75 * g['share'].get('desert', 0.0)) * (1 - .5 * g['share'].get('volcanic', 0.0))
    return math.exp(s * math.log(max(RAW_MIN, min(RAW_MAX, raw))))


ORIENT_STREAM = 7410
SEA_AT_SIDES = ('coast', 'island_realm', 'islands', 'island_chain')   # sea behind each side
SEA_IN_GAPS = ('bay', 'isthmus')                                     # sea between the sides


def orientation(point, dial, land_kind, sides, seed):
    """The layout's turn (radians) so the sea lies where the real coast does
    - a side's back (coast, islands) or a gap between sides (bay, isthmus)
    facing the nearest sea - or None to keep the seed's own turn. By chance:
    likelier the higher the dial and the nearer the sea (its own dice, seed +
    ORIENT_STREAM, so nothing else on the map moves but the turn). Fair maps
    stay fair: the whole layout turns."""
    import random
    if not dial or point is None or (land_kind not in SEA_AT_SIDES and land_kind not in SEA_IN_GAPS):
        return None
    from companion.biomes import geography
    s = max(0.0, min(1.0, dial / 100.0))
    g = geography.at(point, radius(s))
    bearing = g.get('coast_bearing')
    if bearing is None:
        return None
    near = _near(g['ocean_dist'], .12)
    rng = random.Random(seed + ORIENT_STREAM)
    if rng.random() >= s ** 1.5 * near:
        return None
    turn = bearing + rng.gauss(0, .2)
    if land_kind in SEA_IN_GAPS:
        turn -= math.pi / max(1, sides)          # the gap after side 0 faces the sea
    return (turn + math.pi) % (2 * math.pi) - math.pi


def provider(point, dial):
    """An odds provider (odds.Session) for a spot and a dial value, or None
    when the dial is 0 or the spot is unknown."""
    if not dial or point is None:
        return None
    from companion.biomes import geography
    s = max(0.0, min(1.0, dial / 100.0))
    g = geography.at(point, radius(s))
    cache = {}

    def tilt(name, outcomes):
        fam = FAMILIES.get(name)
        if fam is None:
            return None
        if name not in cache:
            cache[name] = {k: max(RAW_MIN, min(RAW_MAX, math.exp(s * math.log(max(RAW_MIN, min(RAW_MAX, v))))))
                           for k, v in fam(g).items()}
        return {k: v for k, v in cache[name].items() if k in outcomes}
    return tilt
