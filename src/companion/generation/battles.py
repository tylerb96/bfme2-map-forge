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
# What is seen of a field from the height the game is played at: bones and bodies alone were specks on the grass (57 of 647
# surveyed maps, 2026-12-25), so each has an engine's wreck or a great heap in it, and a standard still up.
GREAT = [('CatapultWreck01', 1.7), ('PelennorFieldsBattleDebris07', 1.25), ('PelennorFieldsBattleDebris04', 1.5)]
STANDARD = {'orcs': ['MordorBanner'], 'GondorianCorpse01': ['Flag02']}


def _great(rng, x, y, kinds=GREAT):
    name, scale = rng.choice(kinds)
    return ([name], x, y, rng.random() * TAU, scale * rng.uniform(.92, 1.08))


def _standard(rng, whose, x, y):
    return (STANDARD.get(whose if isinstance(whose, str) else whose[0], ['SwordVerticle']), x, y, rng.random() * TAU, 1.35)


def _side(fresh, ours):
    return ours if fresh else BONES


def _lying(rng, names, n, x, y, sx, sy):
    """`n` of them lying about (x, y), thick in the middle and thinning outward."""
    return [(ARMS if rng.random() < .22 else names, x + rng.gauss(0, sx), y + rng.gauss(0, sy), rng.random() * TAU, rng.uniform(1.12, 1.3))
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
        [(['WeaponRack01', 'WeaponRack03'], -120, rng.choice((-1, 1)) * 60, 0, 1.2), _standard(rng, ours, -95, 0),
         _great(rng, 118, rng.choice((-1, 1)) * rng.uniform(50, 95))]


def wagon_ring(rng, fresh, ours):
    """Wagons drawn up in a ring by people with nowhere to go."""
    n, r = rng.randint(6, 7), 108
    gone = rng.randrange(n)
    out = [(['CartWreck'], r * math.cos(k * TAU / n), r * math.sin(k * TAU / n), _along(k * TAU / n + math.pi / 2 + rng.uniform(-.2, .2)), 1.45)
           for k in range(n) if k != gone]
    a = gone * TAU / n
    return out + [_great(rng, 0, 0, GREAT[1:]), _standard(rng, ours, -38, 30)] + _lying(rng, _side(fresh, ours), 9, 0, 0, 40, 40) + \
        _lying(rng, _side(fresh, ORCS), 9, 145 * math.cos(a), 145 * math.sin(a), 34, 34) + \
        [(['CartPiece'], 130 * math.cos(q), 130 * math.sin(q), rng.random() * TAU, 1.2) for q in (rng.random() * TAU for _ in range(3))]


def engines(rng, fresh, ours):
    """Two or three siege engines left in their row behind a few stakes, their crews about them."""
    n, out = rng.randint(2, 3), []
    for k in range(n):
        y = (k - (n - 1) / 2) * 145
        out += [(['CatapultWreck01'], rng.uniform(-14, 14), y, rng.uniform(-.25, .25), 1.7),
                (['BarricadeSharp', 'Barricade02d', 'Barricade03d'], 92 + rng.uniform(-8, 8), y + rng.uniform(-20, 20), _along(math.pi / 2), 1.1)]
        out += _lying(rng, _side(fresh, ORCS), 5, -28, y, 34, 34)
    return out + [(HEAPS[fresh], -105, rng.uniform(-50, 50), rng.random() * TAU, 1.3), _standard(rng, 'orcs', -80, 70)] + _lying(rng, _side(fresh, ours), 7, 135, 0, 26, 90)


def ambush(rng, fresh, ours):
    """A train of wagons caught in a line, whoever drove them beside them."""
    n, out = rng.randint(3, 4), []
    for k in range(n):
        y = (k - (n - 1) / 2) * 88
        out.append((['CartWreck'], rng.uniform(-16, 16), y, _along(math.pi / 2 + rng.uniform(-.5, .5)), 1.5))
        out += _lying(rng, _side(fresh, ours), 4, rng.choice((-1, 1)) * 45, y, 16, 22)
        if rng.random() < .7:
            out.append((['CartPiece', 'BrokenFurniture'], rng.choice((-1, 1)) * 60, y + 40, rng.random() * TAU, 1.0))
    return out + [_great(rng, 95, rng.uniform(-60, 60), GREAT[1:]), _standard(rng, 'orcs', 140, 40)] + _lying(rng, _side(fresh, ORCS), 8, 110, 0, 30, 80)


def last_stand(rng, fresh, ours):
    """The last of them, back to back about their stores, and what it cost."""
    out = [(HEAPS[fresh], 14, 0, rng.random() * TAU, 1.3), _standard(rng, ours, -6, 0), _great(rng, 135, rng.uniform(-70, 70))]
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
    # (a stone over some of them: swords alone can't be made out from the height the game is played at, g2607)
    out = [(*rng.choice(((['SwordVerticle'], 2.3), (['TombColumn01', 'TombColumn04'], .62))), (i - (rows - 1) / 2) * 46 + rng.uniform(-3, 3),
            (j - (cols - 1) / 2) * 34 + rng.uniform(-3, 3), rng.uniform(-.15, .15)) for i in range(rows) for j in range(cols) if rng.random() < .93]
    out = [(names, x, y, turn, scale) for names, scale, x, y, turn in out]
    s = rng.choice((-1, 1))
    return out + [(['Shield02'], (i - (rows - 1) / 2) * 46 + 14, (j - (cols - 1) / 2) * 34, rng.uniform(-.3, .3), 1.2)
                  for i in range(rows) for j in range(cols) if rng.random() < .3] + \
        [(HEAPS[False], 30, s * (cols * 17 + 85), rng.random() * TAU, 1.3), _great(rng, -30, s * (cols * 17 + 110), GREAT[1:]), (['TreeDead01'], -60, -s * (cols * 17 + 40), 0, 1.2)] + \
        [(['TombColumn01', 'TombColumn04'], -(rows * 23 + 44), 0, 0, 1.2)]


def orc_mark(rng, fresh, ours):
    """What orcs leave where they won: a ring of heads on poles about the heap, a cage or two."""
    n = rng.randint(6, 8)
    out = [_great(rng, 0, 0, GREAT[1:]), (HEAPS[False], 48, 30, rng.random() * TAU, 1.2), _standard(rng, 'orcs', -30, 0)]
    out += [(['PolesSkull01', 'PolesSkull02', 'PolesSkull03'], 88 * math.cos(a), 88 * math.sin(a), a, 1.35) for a in (k * TAU / n for k in range(n))]
    out += [(['DeathCage', 'DeathCage02'], -110, s * 70, rng.random() * TAU, 1.0) for s in ((-1, 1) if rng.random() < .5 else (rng.choice((-1, 1)),))]
    return out + _lying(rng, _side(fresh, ours), 14, 30, 0, 75, 75)


def burnt_camp(rng, fresh, ours):
    """A camp overrun in the night: its palisade down, its stores broken open."""
    out = [(['RohanFenceRuin01', 'Barricade02d', 'BarricadeMainD', 'Barricade03d'], 125 * math.cos(a), 125 * math.sin(a),
            _along(a + math.pi / 2 + rng.uniform(-.25, .25)), 1.0) for a in (k * TAU / 9 for k in range(9)) if rng.random() < .75]
    out += [(['PileDebris01', 'PileDebris02', 'PileDebris03'], 55 * math.cos(a), 55 * math.sin(a), rng.random() * TAU, 1.0) for a in (.4, 2.5, 4.6)]
    out += [(['WeaponRack02', 'WeaponRack05', 'BrokenFurniture', 'CartPiece'], rng.uniform(-80, 80), rng.uniform(-80, 80), rng.random() * TAU, 1.0) for _ in range(5)]
    out += [_great(rng, 150, rng.uniform(-40, 40)), _standard(rng, ours, -70, 0)] + [(['FireBonfire'], 30, 40, 0, 1.4)] * fresh
    return out + _lying(rng, _side(fresh, ours), 9, 0, 0, 55, 55) + _lying(rng, _side(fresh, ORCS), 6, 150, 0, 30, 60)


def barricade(rng, fresh, ours):
    """A road barred with hoardings and rough walls, and the engine that broke through them."""
    n, out = 7, [_great(rng, 12, 0, GREAT[:1])]
    for k in range(n):
        y = (k - 3) * 52
        if k != 3:
            out.append((rng.choice((['BarricadeMain', 'BarricadeMainD'], ['Barricade01', 'Barricade02d'])), -.0012 * y * y + rng.uniform(-6, 6),
                        y, _along(math.pi / 2 + rng.uniform(-.2, .2)), 1.3))
    return out + [_standard(rng, 'orcs', 95, rng.choice((-1, 1)) * 45), _standard(rng, ours, -110, 30)] + \
        _lying(rng, _side(fresh, ORCS), 11, 85, 0, 34, 55) + _lying(rng, _side(fresh, ours), 12, -65, 0, 30, 60)


def two_hosts(rng, fresh, ours):
    """Two hosts met here: a row of standards on either side, and between them what is left."""
    out = [_great(rng, rng.uniform(-30, 30), rng.uniform(-40, 40))]
    for whose, x in ((ours, -128), ('orcs', 128)):
        out += [_standard(rng, whose, x + rng.uniform(-14, 14), (k - 1.5) * 68) for k in range(4) if rng.random() < .85]
    return out + _lying(rng, _side(fresh, ORCS), 14, 48, 0, 30, 85) + _lying(rng, _side(fresh, ours), 14, -48, 0, 30, 85) + \
        [(HEAPS[fresh], rng.uniform(-60, 60), s * 105, rng.random() * TAU, 1.3) for s in (-1, 1)]


def spike_field(rng, fresh, ours):
    """Rows of spiked tripods set out before the line, and the charge that ran onto them."""
    out = [(['SpikeTripod', 'SpikeTripod', 'SpikePatch02'], (i - 1) * 62 + rng.uniform(-9, 9), (j - 2) * 62 + 31 * (i % 2) + rng.uniform(-9, 9),
            rng.random() * TAU, 1.6) for i in range(3) for j in range(5) if rng.random() < .85]
    return out + [_great(rng, 128, rng.uniform(-60, 60)), _standard(rng, ours, -130, 0), _standard(rng, 'orcs', 60, 95)] + \
        _lying(rng, _side(fresh, ORCS), 18, 40, 0, 50, 85) + _lying(rng, _side(fresh, ours), 5, -115, 0, 18, 60)


def burnt_wood(rng, fresh, ours):
    """A copse set alight round those who hid in it: bare trunks, a felled one or two, and the engine that threw the fire."""
    n, out = rng.randint(8, 10), []
    for k in range(n):
        a, r = k * TAU / n + rng.uniform(-.25, .25), rng.uniform(55, 125)
        out.append((['TreeDead01'] if k % 4 else ['TreeDead04'], r * math.cos(a), r * math.sin(a), rng.random() * TAU, rng.uniform(1.1, 1.4)))
    out += [(['FireBonfire'], 45 * math.cos(a), 45 * math.sin(a), 0, 1.3) for a in (.5, 3.4)] * fresh
    return out + [_great(rng, 172, rng.uniform(-30, 30), GREAT[:1]), (HEAPS[fresh], 0, 0, rng.random() * TAU, 1.3)] + \
        _lying(rng, _side(fresh, ours), 14, 0, 0, 45, 45) + _lying(rng, _side(fresh, ORCS), 6, 135, 0, 25, 55)


FIELDS = [(stake_line, 1.2), (wagon_ring, .9), (engines, .9), (ambush, 1.0), (last_stand, 1.0), (graves, .7), (orc_mark, .6), (burnt_camp, .9),
          (barricade, 1.0), (two_hosts, 1.0), (spike_field, .9), (burnt_wood, .8)]
EVIL_LANDS = ('mordor', 'isengard', 'moria')


def field(rng, region, used=()):
    """(its name, its pieces, is it fresh): a battle for this land, none of `used` while there are others."""
    pool = [(f, w * (2.5 if f is orc_mark and region in EVIL_LANDS else 0 if f is graves and region in EVIL_LANDS else 1))
            for f, w in FIELDS if f.__name__ not in used] or FIELDS
    f = rng.choices([f for f, _ in pool], weights=[w for _, w in pool])[0]
    fresh = rng.random() < .55
    ours = ELVES if region in ('lothlorien', 'rivendell', 'mirkwood') else MEN
    return f.__name__, f(rng, fresh, ours), fresh
