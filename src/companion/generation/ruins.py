"""Ruins as places somebody built (from the visual survey, 2026-12-24: most were one broken piece with rubble strewn
about it, the same three or four pieces to a land). Whole arrangements in several styles of stone, each drawn from the
game's own pieces - a street, a gate, a temple, an arcade, a bell tower's court, a tree-grown shrine, a dark keep - so
one says what stood there. features.build uses them for most of a map's ruins; the rest are strewn as before.

A design returns pieces (names, x, y, turn, scale) in its own frame, +x the way it faces; WALL marks a turn as the way
the piece's long side runs (asset_rules.along)."""
import math
import random

from companion.biomes import asset_rules

WALL = 1000.0           # added to a turn: the piece's long side lies this way


def _along(a):
    return WALL + a


def _strewn(rng, names, n, lo, hi):
    out = []
    for _ in range(n):
        a, r = rng.random() * math.tau, rng.uniform(lo, hi)
        out.append((names, r * math.cos(a), r * math.sin(a), rng.random() * math.tau, rng.uniform(.9, 1.2)))
    return out


# --- Osgiliath's stone: the old cities of the South --------------------------------------------------------------------
_HOUSES = ['OsgiliathRuin01', 'OsgiliathRuin09', 'OsgiliathRuin10', 'OsgiliathRuin11', 'OsgiliathRuin13', 'OsgiliathRuin15']
_ARCHES = ['OsgiliathRuin05', 'OsgiliathRuin16', 'OsgiliathRuin20', 'OsgiliathRuin24', 'OsgiliathRuin23']
_STUBS = ['OsgiliathRuin12', 'OsgiliathRuin21', 'OsgiliathRuin06', 'OsgiliathRuin22']
_CITY = ['OsgiliathRubble01', 'OsgiliathRubble02', 'OsgiliathRubble04', 'OsgiliathRuin22', 'OsgiliathPillar01']


def _others(rng, names, n):
    """`n` different ones of `names`, each on its own list (so the same broken house doesn't stand twice in a street)."""
    return [[q] for q in rng.sample(names, min(n, len(names)))]


def street(rng):
    """Two rows of broken houses with the paving between them choked."""
    houses, out = _others(rng, _HOUSES, 5), []
    gap = rng.randrange(5)
    for k, name in enumerate(houses):
        side = 1 if k % 2 else -1
        if k != gap:
            out.append((name, -125 + 62 * k, side * rng.uniform(92, 108), side * -math.pi / 2, 1.0))
        else:
            out.append((['OsgiliathRuin02', 'OsgiliathRuin14'], -125 + 62 * k, side * 95, rng.random() * 6, 1.1))
    out.append((['OsgiliathRuin08'], rng.choice((-1, 1)) * 175, 0, _along(math.pi / 2), 1.5))
    return out + _strewn(rng, _CITY, 6, 20, 150)


def gate(rng):
    """A city gate with a stretch of the wall it stood in."""
    towers = _others(rng, ['OsgiliathRuin11', 'OsgiliathRuin15', 'OsgiliathRuin13'], 2)
    out = [(['OsgiliathRuin08'], 0, 0, _along(math.pi / 2), 1.9)]
    for s, name in zip((-1, 1), towers):
        out.append((name, 0, s * 88, 0, 1.0))
        for k in range(rng.randint(1, 2)):
            out.append((_ARCHES, rng.uniform(-6, 6), s * (158 + 72 * k), _along(math.pi / 2 + rng.uniform(-.1, .1)), 1.1))
    return out + _strewn(rng, _CITY, 6, 50, 190)


def temple(rng):
    """A raised temple, the columns of its forecourt standing or down."""
    down = rng.sample(range(6), rng.randint(1, 3))
    out = [(['OsgiliathRuin01'], -80, 0, 0, 1.4)]
    for i in range(6):
        x, y = 30 + 65 * (i // 2), (1, -1)[i % 2] * 78
        out.append((['OsgiliathPillar01', 'OsgiliathPillar02'] if i in down else ['OsgiliathRuin12', 'OsgiliathRuin21'], x, y,
                    rng.random() * math.tau if i in down else 0, 1.1))
    return out + [(['OsgiliathRuin07'], -150, rng.choice((-1, 1)) * 100, 0, 1.0)] + _strewn(rng, _CITY, 4, 60, 190)


def arcade(rng):
    """What is left of a long arcade, bending over the field."""
    bend, out = rng.choice((-1, 1)) * rng.uniform(.12, .22), []
    x, y, a = -190.0, 0.0, -2.5 * bend
    for k in range(6):
        if rng.random() < .82 or k in (0, 5):
            out.append((_ARCHES if rng.random() < .8 else _STUBS, x, y, _along(a), 1.15))
        x, y, a = x + 78 * math.cos(a), y + 78 * math.sin(a), a + bend
    return [(n, px, py - 60 * (1 if bend > 0 else -1) * .5, t, s) for n, px, py, t, s in out] + _strewn(rng, _CITY, 5, 30, 170)


def fallen_hall(rng):
    """A hall whose gable came down whole beside its standing walls."""
    s = rng.choice((-1, 1))
    return [(['OsgiliathRuin03'], 40, s * 40, rng.random() * math.tau, 1.0), (['OsgiliathRuin15', 'OsgiliathRuin11'], -110, -s * 30, 0, 1.1),
            (_ARCHES, -60, s * 130, _along(0), 1.1), (_ARCHES, 30, -s * 110, _along(0), 1.1),
            (['OsgiliathRuin02'], 120, -s * 60, 0, 1.2)] + _strewn(rng, _CITY, 7, 60, 190)


# --- Ithilien's mossy arches, and what war left of homes ----------------------------------------------------------------
_IARCH = ['GondorBuildingIthilien05', 'GondorBuildingIthilien06']
_ICOLUMN = ['GondorBuildingIthilien08', 'GondorBuildingIthilien09', 'GondorBuildingIthilien10', 'GondorBuildingIthilien11', 'GondorBuildingIthilien12']
_IWALL = ['GondorBuildingIthilien13', 'GondorBuildingIthilien14', 'GondorBuildingIthilien16']
_IBITS = ['GondorBuildingIthilien48', 'GondorBuildingIthilien46', 'GondorBuildingIthilien07', 'OsgiliathRubble01']


def cloister(rng):
    """A walk of mossy arches round a green court, a column or a gap where some came down."""
    side, out = rng.uniform(105, 125), [(['GondorBuildingIthilien29', 'GondorBuildingIthilien04'], -125, 0, _along(math.pi / 2), 1.3)]
    for q in range(4):
        a = q * math.pi / 2
        for k in (-1, 0, 1):
            if q == 2 and k == 0:
                continue                                    # (the gate stands there)
            x, y = side * math.cos(a) - k * 78 * math.sin(a), side * math.sin(a) + k * 78 * math.cos(a)
            roll = rng.random()
            if roll < .62:
                out.append((_IARCH, x, y, _along(a + math.pi / 2), 1.15))
            elif roll < .85:
                out.append((_ICOLUMN, x, y, a, 1.15))
    middle = ['OsgiliathStatue01', 'OsgiliathStatue04', 'GondorBuildingIthilien07', 'HarlindonRuin13']
    return out + [(middle, 0, 0, 0, 1.1)] + _strewn(rng, _IBITS, 3, 35, 85)


def stair_tower(rng):
    """The winding stair of a tower that is gone, a corner of its walls and a flight of steps to nowhere."""
    s = rng.choice((-1, 1))
    return [(['OsgiliathStairs01'], 0, 0, rng.random() * math.tau, 1.5), (_IWALL, -75, s * 20, _along(math.pi / 2), 1.3),
            (_IWALL, -25, s * 85, _along(0), 1.3), (['GondorBuildingIthilien30', 'GondorBuildingIthilien16'], -75, s * 85, 0, 1.2),
            (['OsgiliathStairs03'], 95, -s * 70, s * math.pi / 2, 1.2)] + _strewn(rng, _IBITS + _CITY, 6, 60, 170)


def sacked_town(rng):
    """Whole houses broken open about a square, and the carts of those who fled."""
    names = _others(rng, [f'GondorBuildingGenericNew0{k}Rubble' for k in range(1, 9)], rng.randint(4, 5))
    out, start = [], rng.uniform(-.2, .2)
    for k, name in enumerate(names):
        a = start + k * math.tau / len(names)
        out.append((name, 150 * math.cos(a), 150 * math.sin(a), a + math.pi + rng.uniform(-.12, .12), 1.0))
    return out + _strewn(rng, ['CartWreck', 'BrokenFurniture', 'BrokenDoor', 'CartPiece'], 5, 15, 85) + _strewn(rng, ['OsgiliathRubble02', 'OsgiliathRubble04'], 3, 60, 100)


def burnt_steading(rng):
    """The black frames of a farmstead that was fired, its fence and its gear about it."""
    s, frames = rng.choice((-1, 1)), _others(rng, ['LBhouses_11', 'LBhouses_12', 'LBhouses_13', 'LBhouses_14'], 3)
    out = [(frames[0], -60, 0, rng.uniform(-.2, .2), 1.0), (frames[1], 65, s * 105, math.pi / 2 + rng.uniform(-.2, .2), 1.0),
           (frames[2], 70, -s * 100, rng.uniform(-.3, .3), 1.0)]
    return out + _strewn(rng, ['CartWreck', 'BrokenFurniture', 'BrokenDoor', 'CartPiece', 'Beams'], 6, 50, 170)


# --- the grey havens' and Arnor's elven stone (Harlindon) --------------------------------------------------------------
_EWALL = ['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11', 'HarlindonRuin12']


def bell_court(rng):
    """A bell tower over a walled court, a well house in it."""
    out = [(['HarlindonRuin05', 'HarlindonRuin14'], -120, 0, 0, 1.1), (['HarlindonRuin13'], 45, 0, 0, 1.3)]
    for x, y, a in ((-20, 125, 0), (-20, -125, 0), (125, rng.choice((-1, 1)) * 75, math.pi / 2)):
        out.append((_EWALL, x, y, _along(a), 1.0))
    return out


def tree_shrine(rng):
    """A shrine a great tree has grown out of, its wall in pieces round it."""
    n, start = 5, rng.random() * math.tau
    out = [(['HarlindonRuin17', 'HarlindonRuin01'], 0, 0, rng.uniform(-.4, .4), 1.0)]
    for k in rng.sample(range(n), 3):
        a = start + k * math.tau / n
        out.append((_EWALL, 185 * math.cos(a), 185 * math.sin(a), _along(a + math.pi / 2), 1.0))
    return out


def broken_turret(rng):
    """A round tower with its head on the ground beside it."""
    s = rng.choice((-1, 1))
    return [(['HarlindonRuin16', 'HarlindonRuin18'], 0, 0, rng.uniform(-.5, .5), 1.2), (_EWALL, -70, s * 135, _along(.15 * s), 1.0),
            (_EWALL, 95, -s * 130, _along(rng.uniform(-.2, .2)), 1.0), (['HarlindonRuin08', 'HarlindonRuin03'], -150, -s * 40, 0, 1.0)]


def terrace(rng):
    """A great terrace above the land, its walk still standing at one side."""
    s = rng.choice((-1, 1))
    return [(['HarlindonRuin06', 'HarlindonRuin04'], -30, 0, 0, 1.0), (_EWALL, 150, s * 70, _along(math.pi / 2), 1.0),
            (['HarlindonRuin07', 'HarlindonRuin13'], 150, -s * 80, 0, 1.1)]


def garden(rng):
    """An old garden: a round dais or a well house, a half circle of wall about it."""
    out = [(['HarlindonRuin07', 'HarlindonRuin13', 'HarlindonRuin19'], 0, 0, 0, 1.3)]
    for k in range(4):
        a = math.pi / 2 + (k + .5) * math.pi / 4
        out.append((_EWALL, 165 * math.cos(a), 165 * math.sin(a), _along(a + math.pi / 2), 1.0))
    return out + [(['HarlindonRuin02', 'HarlindonRuin14'], 130, rng.choice((-1, 1)) * 130, 0, 1.0)]


# --- Amon Hen's mossy stone: the watches of the old kingdoms -----------------------------------------------------------
_MOSS = ['GondorAmonHenR1', 'GondorAmonHenR2', 'GondorAmonHenR3', 'GondorAmonHenC5']
_MWALL = ['GondorAmonHenW1', 'GondorAmonHenW3', 'GondorAmonHenW4', 'GondorAmonHenW5']


def old_watch(rng):
    """The stump of a watch tower with an arch or two of its yard."""
    s = rng.choice((-1, 1))
    return [(['GondorAmonHenB5', 'GondorAmonHenB3', 'GondorAmonHenB1', 'GondorAmonHenB4'], -70, 0, 0, 1.0),
            (_MWALL, 60, s * 130, _along(0), 1.2), (_MWALL, 130, -s * 40, _along(math.pi / 2), 1.2),
            (['GondorAmonHenC1'], 100, s * 60, 0, 1.3)] + _strewn(rng, _MOSS, 5, 90, 200)


def ring_of_kings(rng):
    """Stone kings before a curved wall, one of them fallen."""
    fell, out = rng.randrange(4), []
    for k in range(3):
        a = math.pi + (k - 1) * .95
        out.append((_MWALL, 165 * math.cos(a), 165 * math.sin(a), _along(a + math.pi / 2), 1.2))
    for k in range(4):
        a = math.pi + (k - 1.5) * .6
        out.append((['GondorAmonHenS5'] if k == fell else ['GondorAmonHenS3', 'GondorAmonHenS4'], 105 * math.cos(a), 105 * math.sin(a),
                    a + math.pi, 1.4))
    return out + [(['GondorAmonHenS2', 'GondorAmonHenS1'], 25, 0, rng.uniform(-.5, .5), 1.4)] + _strewn(rng, _MOSS, 4, 60, 200)


# --- Mordor's side of the mountains: Minas Morgul's outworks ------------------------------------------------------------
_DARK = ['MinasMorgulRubble01', 'MinasMorgulRubble02']


def dark_keep(rng):
    """A watch post of the Enemy's, gutted: a tower and what stood round it."""
    s = rng.choice((-1, 1))
    return [(['MMBMMRuin4'], 0, 0, 0, 1.3), (['MMBMMRuin6', 'MMBMMRuin8'], -40, s * 115, math.pi / 2, 1.2),
            (['MMBMMRuin3', 'MMBMMRuin5'], 90, -s * 80, rng.random() * 6, 1.2), (['MMBMMRuin1'], 110, s * 60, rng.random() * 6, 1.2)] \
        + _strewn(rng, _DARK, 6, 50, 190)


def dark_wall(rng):
    """A length of black wall with its towers, going nowhere now."""
    out = []
    for k, names in enumerate((['MMBMMRuin1'], ['MMBMMRuin6'], ['MMBMMRuin8'], ['MMBMMRuin4', 'MMBMMRuin7'], ['MMBMMRuin3'])):
        out.append((names, rng.uniform(-14, 14), -170 + 85 * k, _along(math.pi / 2), 1.2))
    return out + _strewn(rng, _DARK, 7, 40, 190)


# --- Dwarf masonry: Moria's gate road, the Lonely Mountain's outer works ------------------------------------------------
_DSCRAP = ['BlueMtnRubble', 'BlueMtnRubble2']


def _looks(a):
    """The turn that points a dwarf wall's carved face along `a` (it is carved on one side, its -y)."""
    return a + math.pi / 2


BACKLESS = {'EreborWall01', 'BlueMtnWall01', 'BlueMtnWallDamage'}       # carved in front, open behind: one alone is a slab floating in the air


def _wall(names, x, y, a, half=49.0):
    """A length of dwarf wall carved on both sides, as one that stands free must be: two of them back to back,
    set into each other (backs only touching, 120 thick, they were not walls but crates: g3036, g3090, 2026-12-26), one a
    hair lower so their tops don't flicker."""
    return [(names, x + half * math.cos(a) * s, y + half * math.sin(a) * s, _looks(a if s > 0 else a + math.pi), 1.0 if s > 0 else .985)
            for s in (1, -1)]


def _dwarf(rng, erebor=.35):
    """(whole walls, broken walls, whole pillars, broken pillars) in the blue or the golden stone."""
    if rng.random() < erebor:
        return ['EreborWall01'], ['EreborWall01'], ['EreborColumn01'], ['BlueMtnColD']
    return ['BlueMtnWall01'], ['BlueMtnWallDamage'], ['BlueMtnCol'], ['BlueMtnColD']


def _pillar(rng, post, stump, down, x, y):
    """A pillar, or with chance `down` its stump with the shaft beside it."""
    fell = rng.random() < down
    return (stump if fell else post, x, y, rng.random() * math.tau if fell else 0, .7 if fell else .55)


def dwarf_hall(rng):
    """The end wall of a hall and the two rows of pillars that held its roof."""
    whole, broken, post, stump = _dwarf(rng)
    out = _wall(broken, -190, 0, 0) + _wall(whole, -190, 100, 0) + _wall(whole, -190, -100, 0)
    for k in range(3):
        for s in (-1, 1):
            if rng.random() < .85:
                out.append(_pillar(rng, post, stump, .45, -80 + 105 * k, s * 95))
    out += [(['BlueMtnRubble'], -190 + 40 * d, s * 165, rng.random() * 6, 1.8) for s in (-1, 1) for d in (-1, 1)]
    # The steps up to the end wall, where a lord's seat stood. (They marked the hall's front, 400 off: with a few pillars
    # missing between they lay in the grass alone, leading nowhere - g562, 2026-12-25.)
    return out + [(['BlueMtnStep'], -108, 0, _looks(0), 1.0)] + _strewn(rng, _DSCRAP, 7, 40, 210)


def dwarf_road(rng):
    """Pillars two by two along a road that was: the way up to a gate."""
    _, _, post, stump = _dwarf(rng)
    out = []
    for k in range(5):
        for s in (-1, 1):
            if (k, s) == (0, 1) or rng.random() < .8:
                out.append(_pillar(rng, post, stump, .35, -210 + 105 * k, s * 62))
    return out + _strewn(rng, _DSCRAP, 6, 40, 220)


def dwarf_chamber(rng):
    """Three sides of a guard chamber, its door wall gone."""
    whole, broken, post, stump = _dwarf(rng)
    out = _wall(whole, -150, 50, 0) + _wall(broken, -150, -50, 0)
    for s in (-1, 1):
        out += _wall(whole, -40, s * 160, math.pi / 2)
        out.append(_pillar(rng, post, stump, .4, 50, s * 160))
    return out + [(['TombColumn01', 'TombColumn04'], -20, 0, 0, 2.0)] + _strewn(rng, _DSCRAP, 7, 40, 190)


def dwarf_ring(rng):
    """A round of carved pillars where the seven houses met, one of them down."""
    _, _, post, stump = _dwarf(rng)
    fell, start = rng.randrange(7), rng.random()
    out = []
    for k in range(7):
        a = start + k * math.tau / 7
        out.append(_pillar(rng, post, stump, float(k == fell), 150 * math.cos(a), 150 * math.sin(a)))
    return out + [(['TombColumn01', 'TombColumn04'], 0, 0, 0, 2.6)] + _strewn(rng, _DSCRAP, 5, 60, 200)


_DWARF = [(dwarf_hall, 1.0), (dwarf_road, .9), (dwarf_chamber, 1.0), (dwarf_ring, .7)]
_SOUTH = [(street, 1.0), (gate, .8), (temple, .9), (arcade, 1.0), (fallen_hall, .8)]
_ELVEN = [(bell_court, 1.0), (tree_shrine, 1.0), (broken_turret, 1.0), (terrace, .7), (garden, .9)]
_WATCH = [(old_watch, 1.0), (ring_of_kings, .7)]
_BLACK = [(dark_keep, 1.0), (dark_wall, 1.0)]
_ITHILIEN = [(cloister, 1.0), (stair_tower, .8)]
_WAR = [(sacked_town, .8), (burnt_steading, .8)]


def _part(designs, k):
    return [(d, w * k) for d, w in designs]


STYLES = {
    'gondor': _SOUTH + _WATCH + _ITHILIEN + [(sacked_town, .8)], 'rohan': _part(_SOUTH, .6) + _WATCH + _part(_ITHILIEN, .4) + [(burnt_steading, .9)],
    'dale': _part(_SOUTH, .8) + _part(_WATCH, .5) + _part(_DWARF, .3) + [(burnt_steading, .9)],
    'neutral': _part(_SOUTH, .4) + _part(_ELVEN, .5) + _WATCH + _part(_ITHILIEN, .6) + _part(_WAR, .7), 'harad': [(temple, 1.0), (arcade, 1.0), (fallen_hall, .8)],
    'rhun': [(temple, 1.0), (arcade, 1.0), (fallen_hall, .8)], 'isengard': [(gate, .8), (arcade, 1.0), (fallen_hall, .8), (old_watch, .8)],
    'fornost': _part(_ELVEN, .7) + _WATCH + _part(_WAR, .9) + [(stair_tower, .5)], 'shire': [(broken_turret, .8), (garden, 1.0), (old_watch, .8)],
    'lothlorien': _ELVEN, 'rivendell': _ELVEN, 'mirkwood': [(tree_shrine, 1.2), (broken_turret, 1.0), (bell_court, .7), (garden, .8)],
    'fangorn': [(tree_shrine, 1.4), (broken_turret, .8), (garden, .6)], 'mordor': _BLACK,
    'moria': _DWARF + _part(_SOUTH, .2) + [(sacked_town, .4)], 'erebor': _DWARF,
    'ettenmoors': _WATCH + _part([(broken_turret, 1.0), (bell_court, .8)], .6) + _part(_SOUTH, .25) + [(sacked_town, .7)],
}
SHARE = .85             # of the ruins in a land with designs of its own (the strewn ones were the poor ones: a stub and some
                        # rubble on 3 of 8 sheets in a row, visual survey 2026-12-25)


def design(rng, region, used=()):
    """A design for the land, or None where it has none."""
    pool = [(d, w) for d, w in STYLES.get(region) or () if d not in used]        # never one twice on a map
    return rng.choices([d for d, _ in pool], weights=[w for _, w in pool])[0] if pool else None


def raise_(b, rng, plan, x0, y0, face, installed, layer='Ruins', main=True, radius=12, nudge=0):
    """Stand `plan`'s pieces about (x0, y0), its front turned to `face`; its main piece, or nothing. Returns how many
    stand. `b` is features._Builder, which keeps each off water, steep ground and whatever is there already. Without a
    `main` piece (a monument's setting: monuments.py) each stands or not by itself. `nudge`: one that finds no ground is
    tried again up to this far off, turned another way (a battle's litter: a third of it was dropped on lumpy ground)."""
    ca, sa, stood = math.cos(face), math.sin(face), 0
    pieces = list(plan(rng))
    # A free-standing dwarf wall is two back to back (_wall): both or neither. Where water or a bank kept one of them out
    # the other was a plate hanging over nothing (g1276, g718, visual survey 2026-12-25).
    k = 0
    while k < len(pieces) - 1:
        if BACKLESS & set(pieces[k][0]) and pieces[k][0] == pieces[k + 1][0]:
            if not all(b.fits(x0 + px * ca - py * sa, y0 + px * sa + py * ca, radius, .6) for _, px, py, *_ in pieces[k:k + 2]):
                if k == 0 and main:
                    return 0
                pieces[k:k + 2] = []
                continue
            k += 1
        k += 1
    for k, (names, px, py, turn, scale) in enumerate(pieces):
        names = installed(names)
        if not names:
            if k == 0 and main:
                return 0
            continue
        piece = rng.choice(names)
        turn = asset_rules.along(piece, face + turn - WALL) if turn > WALL / 2 else face + turn
        if k == 0 and main and asset_rules.wet_share(b.t, piece, x0 + px * ca - py * sa, y0 + px * sa + py * ca,
                                            math.remainder(turn, math.tau), scale) > .02:
            return 0                                # (a great hall stood with a corner in the lake, g1829, 2026-12-24)
        for again in range(8 if nudge else 1):
            if again:
                px, py, turn = px + rng.uniform(-nudge, nudge) / 2, py + rng.uniform(-nudge, nudge) / 2, turn + rng.uniform(-.8, .8)
            ok = b.put(piece, x0 + px * ca - py * sa, y0 + px * sa + py * ca, layer, radius=radius, max_slope=.6,
                       angle=math.remainder(turn, math.tau), scale=None if abs(scale - 1) < .02 else round(scale, 3))
            if ok:
                break
        if k == 0 and main and not ok:
            return 0
        stood += ok
    return stood
