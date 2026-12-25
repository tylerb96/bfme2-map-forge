"""Old battlefields that say what happened there (from the visual survey, 2026-12-24: 'a few bones' was the commonest note
against them). A line of stakes that held, wagons drawn up in a ring, engines left where they stood, a train caught on
the road, a last stand, the graves of those who won it, the mark orcs leave where they won - fought days ago, or so long
ago only bones and rust are left. Laid out as ruins.py's designs are: pieces (names, x, y, turn, scale) about (0, 0),
+x the way the enemy came from."""
import math

from companion.generation.ruins import _along

TAU = math.tau
ORCS = ['DeadOrcA', 'DeadOrcB', 'DeadOrcC', 'DeadOrcD', 'DeadOrcE', 'DeadOrcF']
MEN = ['GondorianCorpse01']
ELVES = ['ElvenCorpse01']
BONES = ['Bones01', 'Bones02', 'Bones03', 'Bones05', 'Bones06', 'Bones07', 'Skeleton']
ARMS = ['Shield02', 'SwordVerticle', 'SwordHorizontal']
HEAPS = {True: ['PileDebris01', 'PileDebris02', 'PelennorFieldsBattleDebris02', 'PelennorFieldsBattleDebris03', 'PelennorFieldsBattleDebris10'],
         False: ['PileDebris03', 'PelennorFieldsBattleDebris05', 'PelennorFieldsBattleDebris08']}
STAKES = ['BarricadeSharp', 'SpikeBarricade', 'BarricadeSharp']


def _side(fresh, ours):
    return ours if fresh else BONES


def _lying(rng, names, n, x, y, sx, sy):
    """`n` of them lying about (x, y), thick in the middle and thinning outward."""
    return [(ARMS if rng.random() < .22 else names, x + rng.gauss(0, sx), y + rng.gauss(0, sy), rng.random() * TAU, rng.uniform(1.0, 1.15))
            for _ in range(n)]


def stake_line(rng, fresh, ours):
    """A bent line of sharpened stakes, broken in the middle; the attackers lie thick before it."""
    n, bend, out = rng.randint(6, 8), rng.uniform(.0011, .0018), []
    broken = rng.randrange(2, n - 2)
    for k in range(n):
        y = (k - (n - 1) / 2) * 58
        if k == broken:
            out.append((HEAPS[fresh], 10, y, rng.random() * TAU, 1.0))
        else:
            out.append((STAKES, -bend * y * y + rng.uniform(-5, 5), y, _along(math.pi / 2 - 2 * bend * y * -1 + rng.uniform(-.1, .1)), 1.1))
    hole = (broken - (n - 1) / 2) * 58
    return out + _lying(rng, _side(fresh, ORCS), 15, 80, hole * .5, 34, 80) + _lying(rng, _side(fresh, ours), 8, -48, hole, 26, 46) + \
        [(['WeaponRack01', 'WeaponRack03'], -120, rng.choice((-1, 1)) * 60, 0, 1.0)]


def wagon_ring(rng, fresh, ours):
    """Wagons drawn up in a ring by people with nowhere to go."""
    n, r = rng.randint(6, 7), 92
    gone = rng.randrange(n)
    out = [(['CartWreck'], r * math.cos(k * TAU / n), r * math.sin(k * TAU / n), _along(k * TAU / n + math.pi / 2 + rng.uniform(-.2, .2)), 1.2)
           for k in range(n) if k != gone]
    a = gone * TAU / n
    return out + [(HEAPS[fresh], 0, 0, rng.random() * TAU, 1.0)] + _lying(rng, _side(fresh, ours), 9, 0, 0, 36, 36) + \
        _lying(rng, _side(fresh, ORCS), 9, 145 * math.cos(a), 145 * math.sin(a), 34, 34) + \
        [(['CartPiece'], 130 * math.cos(q), 130 * math.sin(q), rng.random() * TAU, 1.2) for q in (rng.random() * TAU for _ in range(3))]


def engines(rng, fresh, ours):
    """Two or three siege engines left in their row behind a few stakes, their crews about them."""
    n, out = rng.randint(2, 3), []
    for k in range(n):
        y = (k - (n - 1) / 2) * 118
        out += [(['CatapultWreck01'], rng.uniform(-14, 14), y, rng.uniform(-.25, .25), 1.15),
                (['BarricadeSharp', 'Barricade02d', 'Barricade03d'], 92 + rng.uniform(-8, 8), y + rng.uniform(-20, 20), _along(math.pi / 2), 1.1)]
        out += _lying(rng, _side(fresh, ORCS), 5, -28, y, 34, 34)
    return out + [(HEAPS[fresh], -105, rng.uniform(-50, 50), rng.random() * TAU, 1.0)] + _lying(rng, _side(fresh, ours), 7, 135, 0, 26, 90)


def ambush(rng, fresh, ours):
    """A train of wagons caught in a line, whoever drove them beside them."""
    n, out = rng.randint(3, 4), []
    for k in range(n):
        y = (k - (n - 1) / 2) * 88
        out.append((['CartWreck'], rng.uniform(-16, 16), y, _along(math.pi / 2 + rng.uniform(-.5, .5)), 1.25))
        out += _lying(rng, _side(fresh, ours), 4, rng.choice((-1, 1)) * 45, y, 16, 22)
        if rng.random() < .7:
            out.append((['CartPiece', 'BrokenFurniture'], rng.choice((-1, 1)) * 60, y + 40, rng.random() * TAU, 1.0))
    return out + [(HEAPS[fresh], 85, rng.uniform(-60, 60), rng.random() * TAU, 1.0)] + _lying(rng, _side(fresh, ORCS), 6, 110, 0, 30, 80)


def last_stand(rng, fresh, ours):
    """The last of them, back to back about their stores, and what it cost."""
    out = [(HEAPS[fresh], 0, 0, rng.random() * TAU, 1.2)]
    out += [(ARMS[:2], 34 * math.cos(a), 34 * math.sin(a), a, 1.15) for a in (k * TAU / 7 for k in range(7)) if rng.random() < .8]
    out += [(_side(fresh, ours), 54 * math.cos(a), 54 * math.sin(a), a, 1.05) for a in (k * TAU / 7 + .3 for k in range(7))]
    n = rng.randint(17, 22)
    for k in range(n):
        a, r = k * TAU / n + rng.uniform(-.15, .15), rng.uniform(88, 175)
        out.append((_side(fresh, ORCS), r * math.cos(a), r * math.sin(a), rng.random() * TAU, 1.05))
    return out


def graves(rng, fresh, ours):
    """The graves of the fallen in their rows, each man's sword over him; the enemy's gear in a heap to one side."""
    rows, cols = rng.randint(3, 4), rng.randint(5, 7)
    out = [(['SwordVerticle'], (i - (rows - 1) / 2) * 46 + rng.uniform(-3, 3), (j - (cols - 1) / 2) * 34 + rng.uniform(-3, 3), rng.uniform(-.15, .15), 1.9)
           for i in range(rows) for j in range(cols) if rng.random() < .93]
    s = rng.choice((-1, 1))
    return out + [(['Shield02'], (i - (rows - 1) / 2) * 46 + 14, (j - (cols - 1) / 2) * 34, rng.uniform(-.3, .3), 1.2)
                  for i in range(rows) for j in range(cols) if rng.random() < .3] + \
        [(HEAPS[False], 30, s * (cols * 17 + 85), rng.random() * TAU, 1.3), (HEAPS[True], -30, s * (cols * 17 + 100), rng.random() * TAU, 1.0)] + \
        [(['TombColumn01', 'TombColumn04'], -(rows * 23 + 44), 0, 0, 1.2)]


def orc_mark(rng, fresh, ours):
    """What orcs leave where they won: a ring of heads on poles about the heap, a cage or two."""
    n = rng.randint(6, 8)
    out = [(HEAPS[fresh], 0, 0, rng.random() * TAU, 1.35), (HEAPS[False], 48, 30, rng.random() * TAU, 1.0)]
    out += [(['PolesSkull01', 'PolesSkull02', 'PolesSkull03'], 88 * math.cos(a), 88 * math.sin(a), a, 1.2) for a in (k * TAU / n for k in range(n))]
    out += [(['DeathCage', 'DeathCage02'], -110, s * 70, rng.random() * TAU, 1.0) for s in ((-1, 1) if rng.random() < .5 else (rng.choice((-1, 1)),))]
    return out + _lying(rng, _side(fresh, ours), 14, 30, 0, 75, 75)


def burnt_camp(rng, fresh, ours):
    """A camp overrun in the night: its palisade down, its stores broken open."""
    out = [(['RohanFenceRuin01', 'Barricade02d', 'BarricadeMainD', 'Barricade03d'], 125 * math.cos(a), 125 * math.sin(a),
            _along(a + math.pi / 2 + rng.uniform(-.25, .25)), 1.0) for a in (k * TAU / 9 for k in range(9)) if rng.random() < .75]
    out += [(['PileDebris01', 'PileDebris02', 'PileDebris03'], 55 * math.cos(a), 55 * math.sin(a), rng.random() * TAU, 1.0) for a in (.4, 2.5, 4.6)]
    out += [(['WeaponRack02', 'WeaponRack05', 'BrokenFurniture', 'CartPiece'], rng.uniform(-80, 80), rng.uniform(-80, 80), rng.random() * TAU, 1.0) for _ in range(5)]
    return out + _lying(rng, _side(fresh, ours), 9, 0, 0, 55, 55) + _lying(rng, _side(fresh, ORCS), 6, 150, 0, 30, 60)


FIELDS = [(stake_line, 1.2), (wagon_ring, .9), (engines, .9), (ambush, 1.0), (last_stand, 1.0), (graves, .7), (orc_mark, .6), (burnt_camp, .9)]
EVIL_LANDS = ('mordor', 'isengard', 'moria')


def field(rng, region, used=()):
    """(its name, its pieces, is it fresh): a battle for this land, none of `used` while there are others."""
    pool = [(f, w * (2.5 if f is orc_mark and region in EVIL_LANDS else 0 if f is graves and region in EVIL_LANDS else 1))
            for f, w in FIELDS if f.__name__ not in used] or FIELDS
    f = rng.choices([f for f, _ in pool], weights=[w for _, w in pool])[0]
    fresh = rng.random() < .55
    ours = ELVES if region in ('lothlorien', 'rivendell', 'mirkwood') else MEN
    return f.__name__, f(rng, fresh, ours), fresh
