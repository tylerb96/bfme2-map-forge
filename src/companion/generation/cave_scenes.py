"""Small composed places on the floors of a wild cave (visual survey, 2026-12-26: with its own stone and light each cave
was still a wide bare floor with stones strewn over it, as the dwarf halls had been). A goblin warren is lived in: hovels
round a fire, drums, cages, plunder. A natural cave has formations: crowns, curtains and terraces of its own stone, and
now and then what is left of someone who came down.

Scenery only, off the ways and the farm sites; laid out by hall_dress._scenes (every kind once before any comes twice)."""
import math
import random

import numpy as np

from companion.biomes.ecology import _installed

CELL = 10.0
START = 700.0          # no nearer a base
FARM, FARM_ROOM = 230.0, 130.0      # (these stones are solid: a farm needs its ground)
APART = 430.0          # from one to the next


def _some(rng, *names):
    names = _installed(list(names))
    return rng.choice(names) if names else None


def _at(r, a):
    return r * math.cos(a), r * math.sin(a)


# --- Goblins. (name, u, v, turn, scale), as hall_dress

def _hovels(rng):
    """Hide tents about one fire, not evenly; their gear between them."""
    out = [('FireCampfire', 0, 0, 0, None)]
    a = rng.random() * math.tau
    for _ in range(rng.randint(2, 4)):
        out.append((_some(rng, 'GoblinTent2', 'GoblinTent3', 'GoblinTent5'), *_at(rng.uniform(88, 112), a),
                    a + math.pi + rng.uniform(-.3, .3), rng.uniform(.85, 1.05)))
        a += rng.uniform(1.05, 1.45)
    out.append((_some(rng, 'OrcMeatRack01', 'OrcMeatRack02'), *_at(60, a), a + math.pi / 2, None))
    out += [(_some(rng, 'PolesSkull01', 'PolesSkull02', 'PolesSkull03'), *_at(75, a + d), 0, 1.1) for d in (.45, .8)]
    out += [(_some(rng, 'Bones01', 'Bones04', 'MoriaBoxB', 'MoriaBoxC', 'Barrel'), *_at(rng.uniform(35, 70), rng.random() * 6.28),
             rng.random() * 6.28, None) for _ in range(rng.randint(3, 6))]
    return 120, 120, out


def _drums(rng):
    """The drums in the deep: a few side by side, facing one fire, skulls on poles behind."""
    n = rng.randint(2, 3)
    out = [('TrollDrum', -45, (i - (n - 1) / 2) * 95, rng.uniform(-.12, .12), None) for i in range(n)]
    out += [('FireCampfire', 45, 0, 0, None)]
    out += [(_some(rng, 'PolesSkull01', 'PolesSkull03'), -85, (i - n / 2) * 95 + rng.uniform(-8, 8), 0, 1.2) for i in range(n + 1)]
    out.append(('MoriaSkullPileA', 72, rng.uniform(-40, 40), rng.random() * 6, 1.2))
    return 95, 60 + 45 * n, out


def _cages(rng):
    """Cages in a crooked row, and what came of those in them."""
    n = rng.randint(2, 4)
    out = [(_some(rng, 'DeathCage', 'DeathCage02'), (i - (n - 1) / 2) * 62, rng.uniform(-12, 12), rng.uniform(-.5, .5), rng.uniform(.8, 1.0))
           for i in range(n)]
    out += [(_some(rng, 'Skeleton', 'MoriaSkeletonA', 'MoriaSkeletonC', 'Bones02'), rng.uniform(-90, 90), rng.uniform(25, 55),
             rng.random() * 6, None) for _ in range(rng.randint(3, 5))]
    out += [(_some(rng, 'SpikePatch01', 'SpikePatch02'), side * (n * 31 + 28), rng.uniform(-15, 15), rng.random() * 6, None) for side in (-1, 1)]
    return 40 + 32 * n, 65, out


def _plunder(rng):
    """A heap of what they carried off: chests and barrels close together, a broken cart, spikes round one side."""
    out = [('CartWreck', rng.uniform(40, 60), rng.uniform(-20, 20), rng.random() * 6, None)]
    for _ in range(rng.randint(8, 13)):
        out.append((_some(rng, 'MoriaBoxB', 'MoriaBoxC', 'Barrel', 'Barrel02', 'BarrelKeg', 'IthilienSupplies01', 'IthilienSupplies03'),
                    rng.gauss(-12, 24), rng.gauss(0, 24), rng.random() * 6, None))
    a = rng.random() * math.tau
    out += [('SpikeTripod', *_at(88, a + i * .42), a + i * .42, .85) for i in range(rng.randint(3, 5))]
    return 95, 95, out


GOBLIN = {_hovels: 1.6, _drums: .7, _cages: .8, _plunder: 1.0}


# --- Formations, of the look's own stones

def _formations(look):
    tall, low = _installed(look['tall']), _installed(look['low'])

    def crown(rng):
        """A broken ring of columns, high on one side and falling away round it."""
        n, r, first = rng.randint(8, 12), rng.uniform(70, 105), rng.random() * math.tau
        big, squash = rng.uniform(1.0, 1.4), rng.uniform(.6, .95)
        out = []
        for i in range(n):
            f = i / n
            if f > .82:                                     # the way in
                continue
            u, v = _at(r * rng.uniform(.88, 1.12), first + f * math.tau)
            out.append((rng.choice(tall), u, v * squash, rng.random() * 6, big * (1 - .75 * f) * rng.uniform(.85, 1.15)))
        out += [(rng.choice(low), *_at(rng.uniform(10, r * .6), rng.random() * 6), rng.random() * 6, rng.uniform(.5, .9)) for _ in range(4)]
        return 115, 115, out

    def curtain(rng):
        """Columns grown together in a bending line, tallest in the middle, their rubble along one side."""
        n, bend = rng.randint(7, 11), rng.uniform(-70, 70)
        out = []
        for i in range(n):
            f = 2 * i / (n - 1) - 1
            out.append((rng.choice(tall), f * 150 + rng.uniform(-7, 7), bend * (f * f - .4) + rng.uniform(-9, 9), rng.random() * 6,
                        (1.3 - .85 * abs(f)) * rng.uniform(.85, 1.1)))
        side = rng.choice((-1, 1))
        out += [(rng.choice(low), (f := rng.uniform(-1, 1)) * 140, bend * (f * f - .4) + side * rng.uniform(26, 48), rng.random() * 6,
                 rng.uniform(.5, 1.0)) for _ in range(rng.randint(5, 8))]
        return 165, 80, out

    def fall(rng):
        """A roof fall: great blocks where it came down, the rest run out from them."""
        out, way = [], rng.random() * math.tau
        for i in range(rng.randint(12, 18)):
            d = min(rng.expovariate(1 / 58), 150)            # run out one way, not a round heap
            a = way + rng.gauss(0, .38)
            u, v = _at(d - 45, a)
            out.append((rng.choice(low), u, v, rng.random() * 6, max(.4, 1.7 - d / 75) * rng.uniform(.8, 1.2)))
        for _ in range(rng.randint(1, 3) if tall else 0):   # and what it broke
            u, v = _at(rng.uniform(35, 65), way + math.pi + rng.uniform(-.8, .8))
            out.append((rng.choice(tall), u, v, rng.random() * 6, rng.uniform(.7, 1.2)))
        return 110, 110, out

    def giant(rng):
        """One great column grown for an age, its young about its foot."""
        out = [(rng.choice(tall), 0, 0, rng.random() * 6, rng.uniform(1.8, 2.4))]
        out += [(rng.choice(tall), *_at(rng.uniform(42, 85), rng.random() * 6.28), rng.random() * 6, rng.uniform(.3, .75))
                for _ in range(rng.randint(3, 6))]
        return 90, 90, out + [(rng.choice(low), *_at(rng.uniform(45, 90), rng.random() * 6.28), rng.random() * 6, rng.uniform(.5, .9)) for _ in range(3)]

    def thicket(rng):
        """A stand of thin young columns, close together, thinning out at one end."""
        out = []
        for _ in range(rng.randint(15, 24)):
            f = rng.random() ** 1.6
            out.append((rng.choice(tall), -120 + 240 * f + rng.uniform(-10, 10), rng.gauss(0, 34 * (1.15 - f)), rng.random() * 6,
                        rng.uniform(.3, .62) * (1.2 - .5 * f)))
        return 135, 70, out

    return ({crown: .9, curtain: 1.1, giant: .8, thicket: .9} if tall else {}) | ({fall: 1.0} if low else {})


def _lost(rng):
    """Someone who came down and did not go back: a broken cart, a cold camp, bones."""
    out = [('CartWreck', 0, 0, rng.random() * 6, None), ('Skeleton', 34, 12, rng.random() * 6, None),
           (_some(rng, 'Skeleton', 'MoriaSkeletonB'), -28, 34, rng.random() * 6, None)]
    out += [(_some(rng, 'Barrel', 'Barrel02', 'Crate01', 'MoriaBoxC', 'IthilienSupplies02', 'MoriaPickA'), *_at(rng.uniform(28, 65),
             rng.random() * 6), rng.random() * 6, None) for _ in range(rng.randint(4, 7))]
    return 75, 75, out


def _grown(rng):
    """Roots through the roof, fern and shrub in the damp under them."""
    out = [(_some(rng, 'PBFangornRoot01', 'PBFangornRoot02'), *_at(rng.uniform(0, 75), rng.random() * 6), rng.random() * 6,
            rng.uniform(.8, 1.25)) for _ in range(rng.randint(2, 4))]
    out += [(_some(rng, 'Fern01', 'GladdenFieldsShrub02'), *_at(rng.uniform(20, 110), rng.random() * 6), rng.random() * 6,
             rng.uniform(.8, 1.3)) for _ in range(rng.randint(9, 15))]
    return 115, 115, out


def place(m, t, outer, objectives, seed, delving):
    """Lay them out. Returns {kind: how many}. `outer`: the cave's builder, whose own places are kept clear of."""
    from companion.generation import cave_looks, hall_dress
    from companion.generation.features import _Builder
    from mapworkshop.mapkit.relief import distance_to
    name = getattr(t, 'cave_look', None)
    look = cave_looks.LOOKS.get(name)
    if look is None:
        return {}
    kinds = _formations(look)
    if delving == 'goblin':
        kinds = {k: w * .55 for k, w in kinds.items()} | GOBLIN
    else:
        kinds[_lost] = .35
    if name in ('roots', 'drowned'):
        kinds[_grown] = 2.2 if name == 'roots' else 1.0
    rng = random.Random(seed + 9871)
    shut = t.rock | t.water | t.abyss | (t.start_dist < START) | (t.corridor_dist < 85) | (distance_to(t.rock) * CELL < 25)
    keep = [(x, y, FARM_ROOM if r == FARM else r) for x, y, r in objectives] + [(x, y, r + 30) for x, y, r in outer.placed]
    for x, y, r in keep:
        (rs, cs), d = t.window(x, y, r)
        shut[rs, cs] |= d < r
    b = _Builder(m, t, shut, random.Random(seed + 9872), seed)
    free = ~shut & (t.slope < .3)
    floor = float((~(t.rock | t.abyss | t.water)).sum())
    most = int(min(34, 3 + floor / 9000 * rng.uniform(.8, 1.2)))
    counts = hall_dress._scenes(t, b, rng, free, kinds, most, None, 'CaveScene', APART, limit={_lost: rng.randint(1, 2), _drums: 2})
    outer.blocked |= b.blocked & ~shut
    outer.placed += b.placed
    return counts
