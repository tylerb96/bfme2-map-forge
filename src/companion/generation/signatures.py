"""Signature places: the one spot a player remembers a map by, each made of the game's own scenery and laid out for a
reason (owner 2026-12-23: "One of our biggest weaknesses is a lack of unique and signature features and assets being
used so lets tend towards variety over fairness").

Most maps get one, some two, never two alike. Each kind belongs to its regions and to a kind of ground (a hilltop, a
wood, open country, waste), stands clear of the roads and bases, and has its ground levelled gently under it. Where the
map has no such ground it is left out. Only scenery: nothing here attacks, trains, or can be captured, so a signature
place never tips a game (KindOf checked in the game's INI, 2026-12-23).

A plan is a list of (template or templates, x, y, turn, scale) about (0, 0), +x facing the way in."""
import math
import random

import numpy as np

from mapworkshop.mapkit.blank import add_object

MORE = (1.0, .85, .5)       # the player asks for more: one for sure, often two or three
ODDS = (.8, .3)             # a first, and a second on top
FAR_FROM_BASE = 1000.0
FORCE = [None]              # tests: a kind's name

TAU = math.tau


def _ring(names, n, r, start=0.0, turn=0.0, gaps=(), scale=1.0):
    return [(names, r * math.cos(start + k * TAU / n), r * math.sin(start + k * TAU / n), start + k * TAU / n + turn, scale)
            for k in range(n) if k not in gaps]


def _scatter(rng, names, n, lo, hi, scale=(.9, 1.15)):
    out = []
    for _ in range(n):
        a, r = rng.random() * TAU, rng.uniform(lo, hi)
        out.append((names, r * math.cos(a), r * math.sin(a), rng.random() * TAU, rng.uniform(*scale)))
    return out


def _elven_retreat(rng):
    """A hidden house: a tower, two pavilions and a statue court; a hamlet about a well; the Lady's mirror in its
    lamplit garden; or flets in the trees. Golden trees about each (_home_trees elsewhere)."""
    statues = ['LothlorienStatue01', 'LothlorienStatue02']
    # (the wood stands open toward the way in: a full ring of nine hid the house from every side)
    trees = [(['TreeLothlorien01'], d * math.cos(a), d * math.sin(a), rng.random() * TAU, rng.uniform(.7, .95))
             for a, d in ((1.15 + k * (TAU - 2.3) / 6 + rng.uniform(-.12, .12), rng.uniform(245, 275)) for k in range(7))
             if rng.random() < .9]
    kind = rng.choices(('house', 'hamlet', 'mirror', 'flets'), weights=(.3, .25, .2, .25))[0]
    if kind == 'flets':
        # (the treehouse EA stands as scenery on Lorien Plateau and Eryn Laer; the bigger one is a castle's keep and
        # Elrond's house a command centre - neither may stand on a map as decoration)
        s = rng.choice((-1, 1))
        return [('LothlorienTreeHouse1', -45, 0, rng.random() * TAU, 1.0), ('LothlorienElrondsHouse2', 90, s * 150, 0, 1.0),
                ('LothlorienElrondsHouse1', 60, -s * 165, 0, 1.0), ('LothlorienLUWell', 125, 0, 0, 1.3)] + \
            [('LothlorienStatue02', 190, q * 55, -q * math.pi / 2, 1.0) for q in (-1, 1)] + trees
    if kind == 'hamlet':
        # (a gap toward the way in: the ring starts a step off it)
        homes = [(names, x, y, a + math.pi, 1.0) for (x, y, a), names in zip(
            [(150 * math.cos(a), 150 * math.sin(a), a) for a in (.95, 2.2, 3.5, 5.1)],
            rng.sample([['LothlorienHouse1'], ['LothlorienHouse3'], ['LothlorienHouse2'], ['LothlorienHouse1', 'LothlorienHouse3']], 4))]
        return [('LothlorienLUWell', 0, 0, 0, 1.4)] + homes + _ring(['LothlorienStatue02'], 3, 85, .52, math.pi) + \
            [('RivGazebo', 185, s * 70, math.pi / 2, 1.0) for s in rng.sample((-1, 1), 1)] + trees
    if kind == 'mirror':
        return [('LothlorienGalMirror', 0, 0, 0, 1.6)] + _ring(['LothlorienStatue01'], 7, 95, TAU / 14, math.pi, (), 1.25) + \
            [('LothlorienStatue02', 150 + k * 75, s * 45, -s * math.pi / 2, 1.0) for k in range(2) for s in (-1, 1)] + \
            [('RivCBTower', -165, 0, 0, 1.0)] + [('RivGazebo', -70, s * 165, s * .6, 1.0) for s in (-1, 1)] + trees
    return [('RivCBTower', -60, 0, 0, 1.0), ('RivGazebo', 95, 130, -.5, 1.0), ('RivGazebo', 95, -130, .5, 1.0)] + \
        _ring(statues, 6, 105, .52, math.pi) + trees


def _great_mallorn(rng):
    """One giant tree in a ring of statues, a lamplit way up to it, or three giants round a pavilion."""
    kind = rng.choices(('ring', 'way', 'three'), weights=(.4, .35, .25))[0]
    if kind == 'way':
        return [('TreeLothlorien01', -90, 0, rng.random() * TAU, 2.0)] + \
            [(names, 15 + k * 62, s * 58, -s * math.pi / 2, sc) for k in range(4) for s in (-1, 1)
             for names, sc in ((['LothlorienStatue01'], 1.5) if k % 2 else (['LothlorienStatue02'], 1.2),)] + \
            [('RivGazebo', -90, s * 185, 0, 1.0) for s in rng.sample((-1, 1), 1)]
    if kind == 'three':
        turn = rng.random() * TAU
        return [('RivGazebo', 0, 0, rng.random() * TAU, 1.3)] + \
            [('TreeLothlorien01', 150 * math.cos(turn + k * TAU / 3), 150 * math.sin(turn + k * TAU / 3), rng.random() * TAU,
              rng.uniform(1.25, 1.6)) for k in range(3)] + _ring(['LothlorienStatue02'], 3, 80, turn + TAU / 6, math.pi) + \
            _ring(['LothlorienStatue01'], 3, 175, turn + TAU / 6, math.pi, (), 1.5)
    # (the pavilion stands between two statues: it swallowed one of them)
    return [('TreeLothlorien01', 0, 0, rng.random() * TAU, 2.1)] + _ring(['LothlorienStatue01'], 8, 165, 0, math.pi, (), 1.5) + \
        _ring(['RivGazebo'], 1, 235, TAU / 16 + rng.randrange(8) * TAU / 8, math.pi / 2)


def _party_tree(rng):
    """The Shire's party field: a great tree, strings of lanterns, tents, laden tables, and on some nights a bonfire. Or
    the dance, a ring of lanterns about the fire with the tree to one side; or the long table laid up to the tree."""
    kind = rng.choices(('field', 'dance', 'long table'), weights=(.45, .3, .25))[0]
    s = rng.choice((-1, 1))
    if kind == 'dance':
        ring = [('ShireParty02', 45 + 115 * math.cos(a), 115 * math.sin(a), a + math.pi / 2, 1.15) for a in (.6 + k * TAU / 7 for k in range(6))]
        return [('TreeShire04', -150, -s * 40, rng.random() * TAU, 1.4), ('ShirePyre', 45, 0, 0, 1.5)] + ring + \
            [('ShireTent', x, y, math.atan2(-y, 45 - x), 1.0) for x, y in ((-60, s * 195), (45, s * 215), (150, s * 180))] + \
            [q for k in range(3) for q in (('Table01', -40 + k * 62, -s * 190, 0, 1.5),
                                           (['ShireFood01', 'Barrel', 'Bench02'], -16 + k * 62, -s * 178, rng.uniform(-.4, .4), 1.3))] + \
            _ring(['Shiresign01'], 1, 235)
    if kind == 'long table':
        return [('TreeShire04', -140, 0, rng.random() * TAU, 1.5)] + \
            [q for k in range(5) for q in (('Table01', -30 + k * 50, 0, 0, 1.5),
                                           (['Bench02'], -30 + k * 50, 24, 0, 1.3), (['Bench02', 'ShireFood01'], -30 + k * 50, -24, 0, 1.3))] + \
            [('ShireParty02', -10 + k * 105, q * 82, 0, 1.15) for k in range(3) for q in (-1, 1)] + \
            [('ShireTent', 60 + rng.uniform(-15, 15), s * 185, -s * math.pi / 2, 1.0), ('ShireTent', -60, -s * 190, s * math.pi / 2, 1.0)] + \
            [('ShirePyre', 165, -s * 165, 0, 1.4)] + _ring(['Barrel', 'ShireParty01'], 3, 215, rng.random() * TAU)
    out = [('TreeShire04', 0, 0, rng.random() * TAU, 1.3)]
    turn = rng.random() * TAU
    out += [('ShireParty02', 118 * math.cos(a), 118 * math.sin(a), a + math.pi / 2, 1.15)
            for a in (turn + k * TAU / 5 for k in range(5))]
    side = rng.choice((-1, 1))
    tents = [(150 + rng.uniform(-10, 10), side * 120), (30, side * 190), (-105, side * 165)][:rng.randrange(1, 4)]
    out += [('ShireTent', x, y, math.atan2(-y, -x) + rng.uniform(-.3, .3), 1.0) for x, y in tents]
    for k in range(4):                                      # two rows of laden tables on the other side
        x, y = -45 + (k % 2) * 62, -side * (150 + (k // 2) * 44)
        out += [('Table01', x, y, 0, 1.5), (['ShireFood01', 'Barrel', 'Bench02'], x + 24, y + 9, rng.uniform(-.4, .4), 1.3)]
    if rng.random() < .5:
        out.append(('ShirePyre', 185, -side * 95, 0, 1.4))
    return out + _ring(['ShireParty01', 'Barrel'], 3, 100, turn + .6, math.pi / 2) + _ring(['Shiresign01'], 1, 235)


MENHIRS = ['MordorRockClump11', 'MordorRockClump12', 'MordorRockClump13']      # rough upright stones, in twos and threes


def _standing_stones(rng):
    """Old stones, set up by someone long gone: a dressed ring round its altar, a rough ring, a horseshoe before one great
    stone, or a long row. (It was the dressed ring every time, on one map in eight: visual survey, 2026-12-24.)"""
    kind = rng.choices(('dressed', 'rough', 'horseshoe', 'row'), weights=(.3, .35, .2, .15))[0]
    if kind == 'dressed':
        lost = set(rng.sample(range(12), 3))
        # (its heart a stepped altar: PMTomb01 is a tomb's front, made to stand in a cliff - a tilted slab in a field)
        return [('HarlindonRuin08', 0, 0, 0, 1.0)] + _ring(['TombColumn01', 'TombColumn03', 'TombColumn04'], 12, 170, 0, 0,
                                                           lost, 1.8) + \
            _ring(['Tombstones01'], 6, 95, .5, .3, (rng.randrange(6),))
    lean = lambda: rng.uniform(.8, 1.2)       # noqa: E731
    fallen = ['MordorRockClump03', 'MordorRockClump17']
    if kind == 'rough':
        n, r = rng.randrange(8, 12), rng.uniform(150, 185)
        lost = set(rng.sample(range(n), rng.randrange(1, 3)))
        ring = [(names, x + rng.uniform(-12, 12), y + rng.uniform(-12, 12), a + rng.uniform(-.4, .4), lean())
                for names, x, y, a, _ in _ring(MENHIRS, n, r, 0, 0, lost)]
        heart = rng.choice(([('MordorRockClump10', 0, 0, rng.random() * TAU, 1.15)], [('FireCampfire', 0, 0, 0, 1.0)], []))
        return heart + ring + _scatter(rng, fallen, 3, 60, 230)
    if kind == 'horseshoe':
        arc = [(MENHIRS, 165 * math.cos(a), 150 * math.sin(a), a + rng.uniform(-.3, .3), lean())
               for a in (.75 + k * (TAU - 1.5) / 8 for k in range(9)) if rng.random() < .92]
        return [('MordorRockClump10', -40, 0, rng.uniform(-.3, .3), 1.5)] + arc + _scatter(rng, fallen, 3, 60, 230)
    bend = rng.choice((-1, 1)) * rng.uniform(.0004, .0014)
    row = [(MENHIRS, x, s * 48 + bend * x * x + rng.uniform(-8, 8), rng.uniform(-.4, .4), lean())
           for x in range(-150, 236, 64) for s in (-1, 1) if rng.random() < .9]
    return [('MordorRockClump10', -225, bend * 225 ** 2, rng.uniform(-.3, .3), 1.6)] + row + _scatter(rng, fallen, 3, 90, 230)


# Osgiliath's columns: 'OsgiliathPillar01' lies on the ground and 'OsgiliathPillar02' leans, toppled. Set as posts they
# all fell the same way (a ring of seven, g644, visual survey 2026-12-25)
_POSTS, _TOPPLED = ['OsgiliathRuin12', 'OsgiliathRuin21'], ['OsgiliathPillar01', 'OsgiliathPillar02']


def _column(rng, x, y, scale=1.3, down=.3):
    """One column standing, or by chance down, each fallen its own way."""
    if rng.random() < down:
        return (_TOPPLED, x, y, rng.random() * TAU, scale)
    return (_POSTS, x, y, rng.randrange(4) * math.pi / 2, scale)


def _avenue(statues, end, fill):
    """Two rows of kings up to one more; a court of them in a half circle; or four riders at the corners of a crossway."""
    def make(rng):
        kind = rng.choices(('rows', 'court', 'crossway'), weights=(.45, .3, .25))[0]
        rider, king = statues[0], statues[1]
        if kind == 'court':
            gone = rng.sample(range(7), rng.randint(0, 2))
            return [('OsgiliathStatue04', -30, 0, 0, 1.7)] + \
                [(king if i % 2 else rider, 185 * math.cos(a), 185 * math.sin(a), a + math.pi, 1.5)
                 for i, a in enumerate(math.pi / 2 + math.pi * (k + .5) / 7 for k in range(7)) if i not in gone] + \
                [_column(rng, 160, s * 85, down=.2) for s in (-1, 1)] + _scatter(rng, fill, 5, 200, 245)
        if kind == 'crossway':
            return [('OsgiliathStatue04', 0, 0, 0, 1.9)] + \
                [(rider, sx * 125, sy * 125, math.atan2(sy, sx), 1.5) for sx in (-1, 1) for sy in (-1, 1)] + \
                [_column(rng, 215 * math.cos(k * TAU / 4 + d), 215 * math.sin(k * TAU / 4 + d))
                 for k in range(4) for d in (-.24, .24) if rng.random() < .85] + _scatter(rng, fill, 5, 60, 240)
        out = [(end, -190, 0, 0, 1.35)]
        # (a statue stands across from its own like: one kind all the way, or turn about - drawn one by one they matched
        # nothing, visual survey 2026-12-24)
        first = rng.randrange(len(statues))
        step = rng.randrange(2)
        for k in range(4):
            for s in (-1, 1):
                if rng.random() < .85:
                    out.append((statues[(first + k * step) % len(statues)], -110 + k * 105, s * 75, -s * math.pi / 2, 1.5))
        return out + _scatter(rng, fill, 5, 120, 240)
    return make


def _elder_avenue(rng):
    """Two rows of tall weathered figures before a broken king. Of Weathertop's three statues only the first stands: the
    second is an empty plinth, the third the figure fallen from it. Picked at random they made a jumble, no avenue
    (visual survey, 2026-12-24), so a fallen figure lies by its own plinth, toward the way. Or a council: the same
    figures in a half circle about the king, as if they still sat in judgement."""
    if rng.random() < .4:
        fell, out = set(rng.sample(range(7), rng.randrange(1, 3))), [('FornostBrokenStatue3', -60, 0, 0, 1.0)]
        for i in range(7):
            a, r = math.pi / 2 + math.pi * (i + .5) / 7, 175
            x, y = r * math.cos(a), r * math.sin(a)
            if i in fell:
                out += [('WeathertopStatue02', x, y, a + math.pi, 1.4), ('WeathertopStatue03', x * .75, y * .75, a + math.pi, 1.4)]
            else:
                out.append(('WeathertopStatue01', x, y, a + math.pi, 1.4))
        return out + [('GondorAmonHenC1', 150, s * 70, 0, 1.2) for s in (-1, 1)] + _scatter(rng, ['OsgiliathRubble01', 'TombColumn03'], 3, 200, 240)
    out = [('FornostBrokenStatue3', -190, 0, 0, 1.0)]
    fell = set(rng.sample(range(8), rng.randrange(1, 4)))
    for i in range(8):
        x, s = -75 + (i // 2) * 95, 1 if i % 2 else -1
        face = -s * math.pi / 2
        if i in fell:
            out += [('WeathertopStatue02', x, s * 80, face, 1.4), ('WeathertopStatue03', x + 8, s * 34, face, 1.4)]
        else:
            out.append(('WeathertopStatue01', x, s * 80, face, 1.4))
    return out + _scatter(rng, ['OsgiliathRubble01', 'TombColumn03'], 3, 160, 240)


def _fallen_gate(rng):
    """Arnor's gate, alone on the downs: a stretch of its wall either side, or its walls gone and the old road up to it
    still lined with broken columns, or half swallowed by the mossy stumps of its towers."""
    kind = rng.choices(('wall', 'road', 'towers'), weights=(.4, .3, .3))[0]
    if kind == 'road':
        gone = rng.sample(range(8), rng.randint(1, 3))
        return [(['FornostGate2', 'FornostGate'], -110, 0, 0, 1.0)] + \
            [(['GondorAmonHenC1', 'GondorAmonHenC1', 'GondorAmonHenC5'], 20 + 72 * (i // 2), (1, -1)[i % 2] * 88, 0, 1.3)
             for i in range(8) if i not in gone] + \
            [(['FornostBrokenStatue1', 'FornostBrokenStatue2'], 285, rng.choice((-1, 1)) * 130, 0, 1.0)]
    if kind == 'towers':
        s = rng.choice((-1, 1))
        return [(['FornostGate2', 'FornostGate'], 0, 0, 0, 1.0), ('GondorAmonHenB5', -10, s * 235, 0, 1.1),
                (['GondorAmonHenW5', 'GondorAmonHenW1'], 0, -s * 230, 0, 1.2)] + \
            [(['FornostBrokenStatue1', 'FornostBrokenStatue3'], 170, -s * 95, 0, 1.0)] + \
            _scatter(rng, ['GondorAmonHenR1', 'GondorAmonHenR2', 'GondorAmonHenR3', 'GondorAmonHenC5'], 6, 150, 300)
    return [(['FornostGate2', 'FornostGate'], 0, 0, 0, 1.0)] + \
        [(['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11'], rng.uniform(-12, 12), s * d, 0, 1.0)
         for s in (-1, 1) for d in (200, 330)] + \
        [(['FornostBrokenStatue1', 'FornostBrokenStatue2', 'FornostBrokenStatue3'], 170, s * 90, 0, 1.0) for s in (-1, 1)]


def _aqueduct(rng):
    """A line of an old aqueduct striding over the land, a span or two lost; or its last span, with the walls of the
    baths it once fed at its foot."""
    # (Under each spout the stump of the tower it ran into: the ends hung in the air as blocks, g2838, g1918, 2026-12-26.)
    def tower(x, y):
        name, scale = rng.choice((('HarlindonRuin05', 1.1), ('OsgiliathRuin21b', 1.4)))
        return (name, x, y, 0 if y > 0 else math.pi, scale)
    if rng.random() < .4:
        s = rng.choice((-1, 1))
        return [('MoriaAquaduct01', -70, s * 105, math.pi if s < 0 else 0, .95), tower(-70, s * 217), ('HarlindonRuin08', 60, -s * 120, 0, 1.0)] + \
            [(['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11'], x, -s * y, turn, 1.0)
             for x, y, turn in ((-60, 130, 0), (60, 235, math.pi / 2), (180, 130, 0))] + \
            [('OsgiliathPillar01', 60 + sx * 62, -s * 120 + sy * 62, 0, 1.2) for sx in (-1, 1) for sy in (-1, 1) if rng.random() < .8] + \
            _scatter(rng, ['OsgiliathRubble01', 'OsgiliathRubble02'], 4, 120, 250)
    # (Every span has a covered spout at its far end: turned back to back, spouts stand only at the line's two ends - a third
    # span put one in the middle, g2922. So two spans joined, or two with one fallen out between them.)
    apart = rng.choice((129, 129, 200))
    return [('MoriaAquaduct01', 0, s * apart, math.pi if s < 0 else 0, .95) for s in (-1, 1)] + \
        [tower(0, s * (apart + 112)) for s in (-1, 1)] + \
        ([(['OsgiliathRubble01', 'OsgiliathRubble02', 'HarlindonRuin09'], rng.uniform(-25, 25), y, rng.random() * TAU, 1.2) for y in (-45, 0, 45)]
         if apart > 150 else []) + \
        _scatter(rng, ['HarlindonRuin09', 'OsgiliathRubble01', 'OsgiliathRubble02'], 5, 60, 230)


def _stone_forest(rng):
    """Pillars of wind-cut rock: crowded like a wood; a ring of them round one giant; a long spine dwindling away; or two
    giants like the posts of a gate, with their litter."""
    rock = ['RockColumn01', 'RockColumn03', 'RockColumn05', 'RockColumn07', 'RockColumn09']
    kind = rng.choices(('wood', 'court', 'spine', 'gate'), weights=(.4, .2, .22, .18))[0]
    if kind == 'court':
        return [(rock, 0, 0, rng.random() * TAU, 2.9)] + \
            [(rock, r * math.cos(a), r * math.sin(a), rng.random() * TAU, rng.uniform(.8, 1.5))
             for a, r in ((k * TAU / 11 + rng.uniform(-.16, .16), rng.uniform(165, 215)) for k in range(11)) if rng.random() < .85] + \
            _scatter(rng, rock, 4, 85, 125, (.3, .55))
    if kind == 'spine':
        bend = rng.choice((-1, 1)) * rng.uniform(.0008, .002)
        line = [(-235 + 52 * k + rng.uniform(-10, 10), 2.7 - .23 * k) for k in range(10)]
        return [(rock, x, bend * x * x - bend * 18000 + rng.uniform(-16, 16), rng.random() * TAU, s * rng.uniform(.85, 1.12)) for x, s in line] + \
            [(rock, x + rng.uniform(-20, 20), bend * x * x - bend * 18000 + rng.choice((-1, 1)) * rng.uniform(60, 95), rng.random() * TAU,
              rng.uniform(.35, .7)) for x, _ in line[::2]]
    if kind == 'gate':
        return [(rock, 0, s * 95, rng.random() * TAU, rng.uniform(2.5, 3.1)) for s in (-1, 1)] + \
            [(rock, rng.uniform(-50, 50), s * rng.uniform(165, 235), rng.random() * TAU, rng.uniform(.9, 1.6)) for s in (-1, 1) for _ in range(2)] + \
            _scatter(rng, rock, 7, 150, 240, (.35, .8))
    out = []
    for _ in range(60):
        a, r = rng.random() * TAU, 235 * rng.random() ** .5
        if len(out) < 13 and all(math.dist((r * math.cos(a), r * math.sin(a)), q[1:3]) > 85 for q in out):
            out.append((['RockColumn01', 'RockColumn03', 'RockColumn05', 'RockColumn07', 'RockColumn09'],
                        r * math.cos(a), r * math.sin(a), rng.random() * TAU, rng.uniform(1.1, 2.4)))
    return out


def _bone_field(rng):
    """Where the great beasts went to die: three together, one giant that someone set skulls about, or a long trail."""
    kind = rng.choices(('three', 'giant', 'trail'), weights=(.4, .3, .3))[0]
    small = _scatter(rng, ['Skeleton', 'Bones04', 'Bones07'], 9, 60, 260)
    if kind == 'giant':
        return [('DragonBones', 0, 0, rng.random() * TAU, 2.4)] + _ring(['PolesSkull01', 'PolesSkull02', 'PolesSkull03'], 9, 195, .3, 0,
                                                                       (rng.randrange(9),), 1.4) + \
            _scatter(rng, ['GiantSkull01', 'GiantSkull02'], 2, 130, 180, (2.5, 3.5)) + small
    if kind == 'trail':
        bend = rng.choice((-1, 1)) * rng.uniform(.0008, .0018)
        line = [(x, bend * x * x + rng.uniform(-20, 20)) for x in (-10, -210, 190)]
        return [('DragonBones', x, y, rng.random() * TAU, rng.uniform(1.0, 1.7)) for x, y in line] + \
            [(['GiantSkull01', 'GiantSkull02'], x, bend * x * x + rng.uniform(-45, 45), rng.random() * TAU, rng.uniform(2.0, 4.0))
             for x in (-115, 85, 245)] + small
    return [('DragonBones', 0, 0, rng.random() * TAU, 1.6), ('DragonBones', 150, 130, rng.random() * TAU, 1.2),
            ('DragonBones', -170, 90, rng.random() * TAU, 1.0)] + \
        _scatter(rng, ['GiantSkull01', 'GiantSkull02'], 4, 110, 230, (2.0, 3.6)) + small


def _goblin_town(rng):
    """The Goblin King's tottering towers, the hide tents under them, their fires and leavings."""
    tower, turn, side = 'EttenmoorsGoblinKingFortressTower', rng.random() * TAU, rng.choice((-1, 1))
    spot = lambda r, a: (r * math.cos(a), r * math.sin(a))      # noqa: E731
    out = [(tower, *spot(35, turn), rng.random() * TAU, 1.0)]
    angles = [turn + side * a + rng.uniform(-.2, .2) for a in (1.9, 3.4, 4.7)]
    towers = rng.choice((1, 2, 2, 3))
    out += [(tower, *spot(rng.uniform(135, 160), a), rng.random() * TAU, rng.uniform(.45, .7)) for a in angles[:towers]]
    out += [(['GoblinTent3', 'GoblinTent5', 'GoblinTent2'], *spot(150, a), a + math.pi, 1.0) for a in angles[towers:]]
    out.append((['GoblinTent3', 'GoblinTent5', 'GoblinTent2'], *spot(155, turn + side * .75), turn + math.pi, 1.0))
    out += _ring(['BarricadeSharp'], 11, 220, turn + .3, 0, tuple(rng.sample(range(11), 3)))
    out += _ring(['FireCampfire'], rng.randrange(1, 4), 95, turn + side * 1.3)
    return out + _ring(['PolesSkull01', 'PolesSkull02', 'PolesSkull03'], 3, 190, turn + 1.0, 0, (), 1.3) + \
        _scatter(rng, ['Skeleton', 'Bones04', 'TimberPile01'], 7, 90, 200)


def _dark_shrine(rng):
    """A tower of the enemy among broken idols: four about it, a torchlit way of them up to it, or a crown of black stones."""
    towers, waste = ['DolGulTower3', 'DolGulTower2', 'DolGulTower'], ['MinasMorgulRubble01', 'MinasMorgulRubble02', 'Skeleton']
    kind = rng.choices(('idols', 'way', 'crown'), weights=(.4, .3, .3))[0]
    if kind == 'way':
        return [(towers, -140, 0, 0, 1.0)] + \
            [('MBMMStatue1', -20 + k * 110, s * 85, -s * math.pi / 2, 1.0) for k in range(3) for s in (-1, 1)] + \
            [('GenericTorch2', 35 + k * 110, s * 85, 0, 1.0) for k in range(2) for s in (-1, 1)] + _scatter(rng, waste, 6, 130, 240)
    if kind == 'crown':
        gap = rng.randrange(9)
        return [(towers, 0, 0, 0, 1.0)] + \
            [(names, x, y, a + rng.uniform(-.4, .4), rng.uniform(1.0, 1.5))
             for names, x, y, a, _ in _ring(['MordorRockClump13', 'MordorRockClump12'], 9, 160, 0, 0, (gap,))] + \
            [('MBMMStatue1', 215 * math.cos(gap * TAU / 9 + s * .32), 215 * math.sin(gap * TAU / 9 + s * .32),
              gap * TAU / 9 + math.pi, 1.0) for s in (-1, 1)] + _ring(['GenericTorch2'], 5, 85, .3) + _scatter(rng, waste, 5, 60, 130)
    return [(towers, 0, 0, 0, 1.0)] + _ring(['MBMMStatue1'], 4, 165, math.pi / 4, math.pi) + \
        _ring(['GenericTorch2'], 8, 110, 0) + _scatter(rng, waste, 7, 130, 250)


def _broken_square(rng):
    """A square of Osgiliath left standing: pillars, a king's statue, fallen stone. Or a mossy hall of the old kings, two
    arcades with a broken tower at its head; or a cloister, arches on its four sides about a stone king."""
    kind = rng.choices(('square', 'hall', 'cloister'), weights=(.4, .3, .3))[0]
    low = _scatter(rng, ['GondorAmonHenR1', 'GondorAmonHenR2', 'GondorAmonHenR3', 'GondorAmonHenC5'], 6, 60, 230)
    arches = ['GondorAmonHenW4', 'GondorAmonHenW3', 'GondorAmonHenW1']
    if kind == 'hall':
        fell = rng.randrange(6)
        return [('GondorAmonHenB5', -165, 0, 0, 1.2)] + \
            [(arches, x, s * 125, math.pi / 2, 1.3) for x in (-30, 150) for s in (-1, 1)] + \
            [(['GondorAmonHenS3', 'GondorAmonHenS4'] if k != fell else ['GondorAmonHenS5'], -60 + 85 * (k // 2), (1, -1)[k % 2] * 72,
              -(1, -1)[k % 2] * math.pi / 2, 1.3) for k in range(6)] + [('GondorAmonHenS2', 175, 20, .6, 1.4)] + low
    if kind == 'cloister':
        return [(['OsgiliathStatue01', 'OsgiliathStatue04'], 0, 0, 0, 1.5)] + \
            [(arches if k != 0 else ['GondorAmonHenW5', 'GondorAmonHenW2'], 150 * math.cos(k * math.pi / 2),
              150 * math.sin(k * math.pi / 2), k * math.pi / 2, 1.3) for k in range(4)] + \
            [(['GondorAmonHenC1', 'GondorAmonHenC5'], sx * 155, sy * 155, 0, 1.4) for sx in (-1, 1) for sy in (-1, 1)] + low
    return [(['OsgiliathStatue01', 'OsgiliathStatue04'], 0, 0, 0, 1.7)] + \
        [(['OsgiliathRuin22', 'OsgiliathRuin09'], sx * 170, sy * 170, math.atan2(sy, sx), 1.0) for sx in (-1, 1) for sy in (-1, 1)] + \
        [_column(rng, 125 * math.cos(.3 + k * TAU / 10), 125 * math.sin(.3 + k * TAU / 10)) for k in rng.sample(range(10), 8)] + \
        _scatter(rng, ['OsgiliathRubble01', 'OsgiliathRubble02'], 5, 80, 230)


def _dwarf_road(rng):
    """The dwarves' waymark: a tower at the head of two rows of their carved columns, banners and torches between. (The
    rows were robed tall men, no dwarf among them; the one dwarf statue the game has strengthens troops near it.)
    Or the pillars of a hall long open to the sky, the tower at its head; or a ring of them about the tower, where the
    lords met; or a road camp: the tower, and the carts and dressed stone of a work never finished."""
    kind = rng.choices(('road', 'hall', 'moot', 'works'), weights=(.35, .25, .2, .2))[0]
    if kind == 'hall':
        down = rng.sample(range(12), rng.randint(2, 4))
        return [(['Erebortower', 'DurinsTower01'], -190, 0, 0, 1.2)] + \
            [('EreborColumn01', -85 + 95 * (i // 4), (-160, -65, 65, 160)[i % 4], 0, .55) if i not in down else
             (['BlueMtnRubble2', 'BlueMtnRubble'], -85 + 95 * (i // 4), (-160, -65, 65, 160)[i % 4], rng.random() * TAU, 1.2) for i in range(12)] + \
            [('GenericTorch2', 175, s * 65, 0, 1.0) for s in (-1, 1)] + [('EreborBanner', -130, s * 65, 0, 1.0) for s in (-1, 1)]
    if kind == 'moot':
        gone = rng.randrange(1, 8)
        return [(['Erebortower', 'DurinsTower01'], 0, 0, 0, 1.3)] + \
            [('EreborColumn01', 165 * math.cos(a), 165 * math.sin(a), a, .55) if k != gone else
             ('BlueMtnRubble2', 165 * math.cos(a), 165 * math.sin(a), a, 1.2) for k, a in enumerate(TAU / 16 + q * TAU / 8 for q in range(8))] + \
            _ring(['EreborBanner'], 4, 100, TAU / 8, math.pi) + _ring(['GenericTorch2'], 4, 215, 0)
    if kind == 'works':
        s = rng.choice((-1, 1))
        return [(['DurinsTower01', 'Erebortower'], -110, s * 60, 0, 1.2)] + \
            [('EreborColumn01', 20 + k * 95, s * 60, 0, .6) for k in range(2)] + \
            [(['EreborCart01', 'EreborCart03'], 40 + k * 70, -s * (60 + 14 * k), rng.uniform(-.4, .4), 1.0) for k in range(2)] + \
            [(['BlueMtnRubble2', 'BlueMtnRubble'], x, -s * y, rng.random() * TAU, 1.3) for x, y in ((-60, 90), (-10, 150), (150, 150))] + \
            [('Tent01', x, -s * 190, s * math.pi / 2, 1.0) for x in (30, 115)] + [('FireCampfire', 75, -s * 130, 0, 1.0)] + \
            [('EreborBanner', 185, s * 105, 0, 1.0), ('GenericTorch2', -30, -s * 20, 0, 1.0)]
    fallen = rng.sample(range(6), rng.randint(0, 2))
    return [(['Erebortower', 'DurinsTower01'], -130, 0, 0, 1.3)] + \
        [('EreborColumn01', -20 + 100 * (i // 2), (1, -1)[i % 2] * 80, 0, .6) if i not in fallen else
         ('BlueMtnRubble2', -20 + 100 * (i // 2), (1, -1)[i % 2] * 80, .7, 1.2) for i in range(6)] + \
        [('EreborBanner', 30, s * 82, 0, 1.0) for s in (-1, 1)] + [('GenericTorch2', 130, s * 82, 0, 1.0) for s in (-1, 1)] + \
        _scatter(rng, ['EreborCart01', 'EreborCart03', 'BlueMtnRubble'], 3, 170, 230)


def _caravan(rng):
    """An Easterling waypoint: a tower ringed with banners and stores, a street of tents before it, or a staked yard."""
    flags, stores = ['Easterling_Banner', 'Easterling_Banner2', 'Easterling_Banner4'], ['Urn01', 'Urn02', 'Barrel02']
    kind = rng.choices(('ring', 'street', 'yard'), weights=(.35, .35, .3))[0]
    if kind == 'street':
        return [('Easterling_Tower', -150, 0, 0, 1.2)] + \
            [('Tent01', -40 + k * 85, s * 105, -s * math.pi / 2 + rng.uniform(-.2, .2), 1.0) for k in range(3) for s in (-1, 1)
             if rng.random() < .9] + [(flags, 5 + k * 85, s * 62, 0, 1.0) for k in range(3) for s in (-1, 1)] + \
            [('FireCampfire', 45, 0, 0, 1.0)] + _scatter(rng, stores, 7, 150, 215, (1.2, 2.0))
    if kind == 'yard':
        return [('Easterling_Tower', -55, -40, 0, 1.2)] + _ring(['BarricadeSharp'], 12, 210, 0, 0, (0, 11)) + \
            [('Tent01', 140 * math.cos(a), 140 * math.sin(a), a + math.pi, 1.0) for a in (1.0, 1.65, 2.3)] + \
            [(flags, 215, s * 75, 0, 1.0) for s in (-1, 1)] + [('FireCampfire', 65, 25, 0, 1.0)] + \
            [(stores, 70 + rng.uniform(-45, 45), -100 + rng.uniform(-35, 35), rng.random() * TAU, rng.uniform(1.2, 2.0)) for _ in range(7)]
    return [('Easterling_Tower', 0, 0, 0, 1.2)] + _ring(['Easterling_Banner', 'Easterling_Banner2', 'Easterling_Banner4'], 8, 140, 0, 0) + \
        _ring(['Tent01'], 5, 205, .4, math.pi, (0,)) + _scatter(rng, ['Urn01', 'Urn02', 'Barrel02'], 8, 60, 120, (1.2, 2.0))


# name: (what it's called on the map's page, {region: weight}, ground, reach, plan)
KINDS = {
    'elven_retreat': ('an elven retreat', {'lothlorien': 1.0, 'mirkwood': .6, 'ettenmoors': .5, 'neutral': .4, 'dale': .15}, 'open', 280, _elven_retreat),
    'great_mallorn': ('a great mallorn', {'lothlorien': 1.2, 'fangorn': .3}, 'open', 290, _great_mallorn),
    'party_tree': ('the party tree', {'shire': 1.2}, 'open', 240, _party_tree),
    'standing_stones': ('old standing stones', {'fornost': .7, 'shire': .4, 'rohan': .5, 'neutral': .3, 'fangorn': .5, 'dale': .2}, 'rise', 200, _standing_stones),
    'kings_avenue': ("an avenue of kings", {'gondor': 1.0, 'rohan': .5, 'dale': .4, 'neutral': .3}, 'open', 250,
                     _avenue(['OsgiliathStatue01', 'OsgiliathStatue02'], ['OsgiliathStatue04', 'OsgiliathStatue01'], ['OsgiliathRubble02', 'Urn01'])),
    'elder_avenue': ('an avenue of weathered statues', {'fornost': .8, 'ettenmoors': .8, 'neutral': .4}, 'open', 250,
                     _elder_avenue),
    'fallen_gate': ("Arnor's fallen gate", {'fornost': 1.0, 'ettenmoors': .4, 'neutral': .2}, 'open', 350, _fallen_gate),
    'aqueduct': ('a broken aqueduct', {'gondor': .7, 'moria': .5, 'harad': .5, 'isengard': .4, 'neutral': .3}, 'open', 340, _aqueduct),
    'stone_forest': ('a forest of stone pillars', {'harad': 1.0, 'rhun': .9, 'mordor': .5, 'erebor': .4, 'moria': .4, 'rohan': .3}, 'open', 260, _stone_forest),
    'bone_field': ("a field of great beasts' bones", {'harad': .9, 'rhun': .7, 'mordor': .7, 'erebor': .5, 'ettenmoors': .5}, 'waste', 270, _bone_field),
    'goblin_town': ("the Goblin King's keep", {'moria': .8, 'ettenmoors': .9, 'mordor': .2}, 'open', 260, _goblin_town),
    'dark_shrine': ('a tower of the enemy', {'mirkwood': .8, 'mordor': .9, 'isengard': .7, 'fangorn': .1}, 'waste', 250, _dark_shrine),
    'broken_square': ('a broken square of the old city', {'gondor': 1.0, 'harad': .3, 'isengard': .3}, 'open', 260, _broken_square),
    'dwarf_road': ("the dwarf lords' waymark", {'erebor': 1.0, 'moria': .8, 'dale': .5}, 'open', 230, _dwarf_road),
    'caravan': ('an Easterling waypoint', {'rhun': 1.2, 'harad': .8}, 'open', 230, _caravan),
}


def _spots(t, ground, reach, taken, rng, tries=500, road=None):
    """Fitting middles for a place, the best ground first."""
    from companion.generation.terrain import gaussian
    ex, ey = t.extent
    ok = (t.start_dist > FAR_FROM_BASE) & (t.corridor_dist > (road or reach * .6)) & (t.water_dist > reach * .7) & (t.slope < .3)
    ok &= (t.x > reach + 120) & (t.y > reach + 120) & (t.x < ex - reach - 120) & (t.y < ey - reach - 120)
    if getattr(t, 'rock', None) is not None:
        ok &= ~t.rock
    rows, cols = np.nonzero(ok)
    if not len(rows):
        return
    lift = t.z - gaussian(t.z, 40)
    found = []
    for i in rng.sample(range(len(rows)), min(len(rows), tries)):
        x, y = float(t.x[rows[i], cols[i]]), float(t.y[rows[i], cols[i]])
        if any(math.dist((x, y), (a, b)) < r + reach * .9 for a, b, r in taken):
            continue
        (rs, cs), d = t.window(x, y, reach)
        under = t.z[rs, cs][d < reach]
        fall = float(np.percentile(under, 95) - np.percentile(under, 5))
        if fall > 45 or t.water[rs, cs][d < reach].any():
            continue
        score = -fall / 30 + rng.random()
        score += float(lift[rows[i], cols[i]]) / 15 if ground == 'rise' else 0
        score += min(1.0, float(t.start_dist[rows[i], cols[i]]) / 3000) if ground == 'waste' else 0
        found.append((score, x, y))
    for _, x, y in sorted(found, reverse=True)[:6]:
        yield x, y


def _stands(t, x, y, pieces):
    """The share of the place's pieces with fair ground at their distance, whichever way it is turned."""
    z0, good, n = float(t.z[t.cell(x, y)]), 0, 0
    for _, px, py, *_ in pieces:
        d = math.hypot(px, py)
        for k in range(8 if d > 20 else 1):
            q = t.cell(x + d * math.cos(k * TAU / 8), y + d * math.sin(k * TAU / 8))
            good += not t.water[q] and t.slope[q] <= .5 and abs(float(t.z[q]) - z0) < 45
            n += 1
    return good / max(1, n)


def _find(t, ground, reach, taken, rng, want, pieces=()):
    """(x, y, how much of its room it has) or None. A place looks hard for its ground and will stand tighter: with one
    quick look, 52% of all places were the smallest kind, the standing stones, which took the turn of every bigger
    kind that found no room (stress test 2026-12-24: 33 rings of stones in Lothlorien and 3 mallorns)."""
    hard = 4000 if want == 'more' else 1500
    # (clear of the roads altogether where the land has such a spot: one ran through a ring of stones, seen 2026-12-24)
    for room, tries, road in ((1.0, hard, 1.1), (1.0, hard, .6), (.8, hard, .6), (.62, hard, .6)):
        # (all of it on fair ground: a ring of twelve stones stood on a cliff's edge with five left, seen 2026-12-24)
        spot = next((s for s in _spots(t, ground, reach * room, taken, rng, tries, reach * road)
                     if _stands(t, *s, pieces) >= .85), None)
        if spot is not None:
            return (*spot, room)
    return None


def _facing(t, x, y, reach):
    """Which way a place looks: to the nearest road."""
    (rs, cs), d = t.window(x, y, reach * 3)
    near = np.where(d < reach * 3, t.corridor_dist[rs, cs], np.inf)
    r, c = np.unravel_index(int(np.argmin(near)), near.shape)
    return math.atan2(float(t.y[rs, cs][r, c]) - y, float(t.x[rs, cs][r, c]) - x)


def _fits(t, q, room, taken, steep=.5):
    """Whether a piece can stand at q: dry, level, off the road - and in a tight spot well clear of roads and farms."""
    rc = t.cell(*q)
    if t.water[rc] or t.slope[rc] > steep or t.corridor_dist[rc] < 60:
        return False
    return not (room < 1 and (t.corridor_dist[rc] < 130 or any(math.dist(q, (a, b)) < r for a, b, r in taken)))


def _best_spot(t, ground, reach, taken, rng, want, pieces, looks=4):
    """The spot where most of the place stands, turned as it will be: chosen before any piece was counted out, an avenue
    of statues kept one of its six (g1504, 2026-12-24). None if under two thirds of it stands anywhere."""
    best, tried = None, []
    for _ in range(looks):
        spot = _find(t, ground, reach, taken + tried, rng, want, pieces)
        if spot is None:
            break
        x, y, room = spot
        face = _facing(t, x, y, reach)
        ca, sa = math.cos(face), math.sin(face)
        stand = [_fits(t, (x + p[1] * ca - p[2] * sa, y + p[1] * sa + p[2] * ca), room, taken) for p in pieces]
        share = sum(stand) / len(stand) if stand[0] else 0.0          # (its main piece must be there)
        if best is None or share > best[0]:
            best = (share, x, y, room, face)
        if share >= .9:
            break
        tried.append((x, y, 220.0 - reach * .9))
    return best[1:] if best and best[0] >= .66 else None


def _home_trees(plan, weights):
    """An elven house outside Lothlorien stands among the land's own trees: a ring of lime-gold mallorns glared
    among the snowy pines of the Ettenmoors (visual survey, 2026-12-24)."""
    from companion.biomes.ecology import ECOLOGIES
    if weights.get('lothlorien', 0.0) >= .25 * sum(weights.values()):
        return plan
    wood = ECOLOGIES[max((k for k in weights if k in ECOLOGIES), key=weights.get, default='neutral')].canopy[-1]
    return [(wood, *p[1:4], 1.4) if p[0] == ['TreeLothlorien01'] else p for p in plan]


APART = 700.0      # open land kept between one signature place and the next
ALONE = 300.0      # and, where it can be, between one and any other building, ruin or tower
NEARER = .65          # ...and a place the player asked for may stand this share of the usual distance from lairs and sites
HOME_LAND = .3        # a signature place's own regions make up at least this much of the land, where any kind's do


def place(m, t, weights, objectives, farms, seed, amount=1.0, want='auto', fields=None):
    """`want` is the player's Signature places: auto, more or none. Returns [(kind, words, x, y, reach)].
    The ground under each is levelled, so before the heights are written."""
    from companion.biomes.ecology import _installed
    rng = random.Random(seed + 9980)
    taken = [(x, y, r) for x, y, r in objectives] + [(x, y, 110.0) for x, y, *_ in farms]
    if fields is not None:          # (the villages' crops: a ruined square stood in the furrows, g261)
        step = 8
        taken += [(float(t.x[r * step, c * step]), float(t.y[r * step, c * step]), 70.0)
                  for r, c in zip(*np.nonzero(fields[::step, ::step]))]
    from companion.generation.landmarks import _structure
    built = [(o['x'], o['y'], ALONE) for o in m.objects() if _structure(o['template'])]
    made = []
    if want == 'none':
        return []
    if want == 'more':              # asked for: they come even with settlements and ruins at 0
        amount = 1.0
    for chance in MORE if want == 'more' else ODDS:
        if not FORCE[0] and rng.random() >= chance * min(1.0, amount):
            break
        pool = [(sum(w * k[1].get(r, 0.0) for r, w in weights.items()), n) for n, k in KINDS.items()
                if n not in [q[0] for q in made]]
        # a kind the land only touches is left out while a better one fits it (a mallorn in Isengard, by way of Fangorn)
        # (nor one whose own country is only a corner of the map: the Goblin King's towers stood in the golden wood by
        # way of a fifth of Moria, g179)
        home = {n: sum(w for r, w in weights.items() if KINDS[n][1].get(r, 0.0) >= .3) for _, n in pool}
        own = [(w, n) for w, n in pool if w > .15 and home[n] >= HOME_LAND] or [(w, n) for w, n in pool if w > .15] \
            or [(w, n) for w, n in pool if w > .02]
        pool = own if not FORCE[0] else [(1.0, FORCE[0])] if not made else []
        while pool:
            name = rng.choices([n for _, n in pool], weights=[w for w, _ in pool])[0]
            pool = [(w, n) for w, n in pool if n != name]
            words, _, ground, reach, plan = KINDS[name]
            planned = _home_trees(plan(rng), weights)
            if name == 'stone_forest' and weights.get('mordor', 0.0) > .4:      # (the pillars are green with moss: in the ash, black stone)
                planned = [(['MordorRockClump12', 'MordorRockClump13'], *p[1:4], p[4] * 1.7) for p in planned]
            pieces = [((_installed(p[0] if isinstance(p[0], list) else [p[0]])), *p[1:]) for p in planned]
            if not pieces or not pieces[0][0]:
                continue                                       # its main piece isn't in this install
            # (and not in one another's laps: two avenues ran into each other, g2712 - each is a place of its own)
            clear = taken + [(q[2], q[3], q[4] + APART) for q in made]
            # Standing alone, if the land has such a spot: an avenue, an elven ruin and two iron towers shared one corner
            # (g516, 2026-12-24).
            spot = _best_spot(t, ground, reach, clear + built, rng, want, pieces) \
                or _best_spot(t, ground, reach, clear, rng, want, pieces)
            if spot is None and want == 'more':
                # Asked for, on a full map: nearer the lairs and sites (their circles, 190-300, are mostly elbow room),
                # never nearer a base (700) or another such place.
                near = [(a, b, r * NEARER if 110.0 < r < 400.0 else r) for a, b, r in taken]
                spot = _best_spot(t, ground, reach, near + [(q[2], q[3], q[4] + APART) for q in made], rng, want, pieces)
            if spot is None:
                continue
            x, y, room, face = spot
            t.flatten_pad(x, y, reach * room * .8, reach * room * 1.35)
            t.regrade()
            ca, sa = math.cos(face), math.sin(face)
            at = lambda px, py: float(t.z[t.cell(x + px * ca - py * sa, y + px * sa + py * ca)])
            # an aqueduct's spans carry one channel: all at the height of the lowest ground under them, the piers of the
            # rest sunk (each on its own ground they stepped up and down - visual survey, 2026-12-24)
            level = min((at(p[1], p[2]) for p in pieces if p[0] == ['MoriaAquaduct01']), default=None)
            for names, px, py, turn, scale in pieces:
                if not names:
                    continue
                q = (x + px * ca - py * sa, y + px * sa + py * ca)
                if not _fits(t, q, room, taken):
                    continue
                add_object(m, rng.choice(names), *q, angle=math.remainder(face + turn, TAU), layer='Signature',
                           extra=[('objectPrototypeScale', 2, round(float(scale), 3))] if abs(scale - 1) > .02 else [],
                           z=level - at(px, py) if names == ['MoriaAquaduct01'] else 0.0)
            made.append((name, words, x, y, reach))
            taken.append((x, y, float(reach)))
            break
    return made
