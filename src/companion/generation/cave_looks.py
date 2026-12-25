"""What a wild cave is made of.

Every goblin or natural cave had one grey floor and one cold light, with a few stones by the walls: the barest maps of the
visual survey (2026-12-24, 2.4 of 5 against 3.9 on the surface), and all alike. Each now has a character of its own -
pale limestone, drowned and mossy, ice, ember-lit, grown through with roots, rust-red, a spider's old lair - with its
own ground, walls, light and stones, likelier where the land above suits it. Dwarf halls keep their masonry.

Ground, walls and props are the game's own (Shelob's lair, Redhorn, Mount Doom, Fangorn); each was photographed first."""
import math
import random

from companion.biomes.ecology import _installed

_COLUMNS = ['RockColumn01', 'RockColumn02', 'RockColumn03', 'RockColumn04', 'RockColumn05', 'RockColumn06', 'RockColumn07',
            'RockColumn08', 'RockColumn09', 'RockColumn10']
_DARK = ['DarkRockGrey05', 'DarkRockGrey16', 'DarkRockGrey18', 'DarkRockGrey02']
_ASH = ['MordorRockClump01', 'MordorRockClump05', 'MordorRockClump09', 'MordorRockClump16']


def _look(floor, alt, lush, cliff, yard, light, tall, low, odds, near=None, far=None, bed=None, track=None, extra=()):
    """`odds` (goblin, natural); `near`/`far`: regions it is several times likelier / hardly found under; `extra`: small
    things of its own, [(names, chance a cluster holds them, how many)]. `bed`: under its water, else its second ground
    (one brown mud lay under the pools of every cave, blue ice and grey stone too: visual survey, 2026-12-25)."""
    return dict(palette=dict(grass=floor, grass_alt=alt, grass_lush=lush, cliff=cliff, field=yard, litter=yard, dirt=alt,
                             track=track or lush, shore=alt, bed=bed or alt), light=light, tall=tall, low=low, odds=odds,
                near=near or {}, far=far or (), extra=extra)


# The floor's two wide grounds are calm ones; the boldly veined and blotched (DirtShelob01/04, DirtMordor16) printed a
# herringbone over whole halls and are kept for the small third ground (visual survey, 2026-12-25)
# light: (sun rgb + strength, fill, fog), as underground.LIGHT
LOOKS = {
    'limestone': _look('DirtMediumType15', 'StoneShire01', 'DirtShelob01', 'CliffShelob02a', 'DirtMordor08',
                       ((.96, .9, .8, .68), (.16, .15, .13), (14, 13, 11)), _COLUMNS, _DARK, (.3, 1.2),
                       {'gondor': 2, 'rohan': 2, 'dale': 2, 'rivendell': 2, 'fornost': 2}, track='DirtShelob03'),
    'drowned': _look('DirtMordor08', 'FangornDirt13a', 'DirtShelob04b', 'CliffShelob02b', 'DirtMediumType15',
                     ((.8, .84, .76, .62), (.11, .14, .12), (8, 12, 10)), _COLUMNS, _DARK, (.3, 1.0),
                     {'gondor': 2, 'isengard': 2, 'fornost': 2, 'rohan': 1.5}, ('harad', 'rhun', 'mordor'), track='DirtShelob03b',
                     extra=((['Fern01', 'GladdenFieldsShrub02'], .5, (2, 5)),)),
    'ice': _look('StoneCaradhras01', 'StoneCaradhras02', 'SnowCaradhras10', 'CliffCaradhras01', 'StoneCaradhras01',
                 ((.8, .87, .96, .58), (.12, .15, .2), (13, 17, 22)),
                 ['RockHighPass04', 'RockHighPass05', 'SnowyRock10', 'RockHighPass06'],
                 ['RockHighPass02', 'RockHighPass03', 'SnowyRock16', 'SnowyRock01'], (.15, .5),
                 {'moria': 5, 'ettenmoors': 6, 'erebor': 3}, ('harad', 'rhun', 'shire', 'lothlorien', 'gondor', 'mordor'),
                 track='StoneCaradhras02'),
    'ember': _look('RocksMordorCracksMed', 'RockMordor03', 'RocksMordorCracksBig', 'CliffMordor05', 'RockMordor03',
                   ((.98, .78, .62, .62), (.2, .12, .08), (18, 9, 5)), ['MordorRockClump12', 'MordorLavaTube', 'RockColumn05', 'RockColumn08'],
                   _ASH, (.5, .35), {'mordor': 7, 'harad': 2, 'erebor': 2, 'rhun': 2}, ('shire', 'lothlorien', 'rivendell'),
                   extra=((['MordorMoltenRock01', 'MordorMoltenRock02'], .6, (1, 4)),)),
    'roots': _look('FangornDirt20', 'FangornDirt05a', 'FangornDirt13a', 'CliffFangorn01', 'FangornDirt20',
                   ((.94, .88, .72, .74), (.15, .15, .1), (10, 11, 7)), ['PBFangornRoot02', 'PBFangornRoot01', 'RockColumn04'],
                   _DARK, (.25, .5), {'mirkwood': 5, 'fangorn': 7, 'lothlorien': 5, 'shire': 4, 'rivendell': 2},
                   ('mordor', 'harad', 'rhun', 'moria'), track='FangornDirt05a',
                   extra=((['PBFangornRoot01', 'PBFangornRoot02'], .8, (2, 5)), (['Fern01'], .4, (1, 4)))),
    'rust': _look('DirtIronHills01', 'IthilienDirt04', 'DirtMordor16', 'CliffCaradhras07', 'IthilienDirt04',
                  ((.98, .84, .7, .68), (.17, .14, .11), (14, 10, 8)), _COLUMNS,
                  ['RockCaradhras01', 'RockCaradhras02', 'RockCaradhras04', 'DarkRockGrey05'], (.4, .8),
                  {'harad': 5, 'rhun': 4, 'rohan': 2, 'moria': 1.5}, ('shire', 'lothlorien')),
    'spider': _look('StoneHarlindon06', 'DirtShelob03', 'DirtShelob04', 'CliffShelob05', 'StoneShire01',
                    ((.74, .76, .84, .6), (.13, .13, .17), (9, 9, 12)), _COLUMNS, _DARK, (.9, .4),
                    {'mirkwood': 4, 'mordor': 2, 'fangorn': 1.5},
                    extra=((['Bones01', 'Bones04', 'Skeleton', 'Cocooned02', 'Cocooned04'], .35, (1, 3)),)),
    # the two there were: filth and black rock; bare grey stone
    'filth': dict(palette={}, light=None, tall=_COLUMNS, low=_ASH, odds=(1.5, .0), near={}, far=(),
                  extra=((['Bones01', 'Bones04', 'Skeleton'], .4, (1, 3)),)),
    'grey': dict(palette={}, light=None, tall=_COLUMNS, low=_DARK, odds=(.0, .7), near={}, far=(), extra=()),
}

# A look's own water; the rest have the game's murky cave water
WATER = {'ice': 'Wtr_Moat.W3D'}


def choose(delving, weights, seed):
    """The look of this cave, or None (a dwarf delving). `weights`: {region: share} of the land above."""
    if delving not in ('goblin', 'natural'):
        return None
    k = 0 if delving == 'goblin' else 1
    total = sum((weights or {}).values()) or 1.0

    def odds(look):
        here = sum(w * (look['near'].get(r, .12 if r in look['far'] else 1.0)) for r, w in (weights or {}).items()) / total
        return look['odds'][k] * (here if weights else 1.0)
    names = [n for n, look in LOOKS.items() if look['odds'][k] > 0]
    return random.Random(seed + 9418).choices(names, weights=[odds(LOOKS[n]) for n in names])[0]


def dress(kit, look):
    """The decorating kit with this look's own stones."""
    if look in LOOKS:
        own = LOOKS[look]
        kit['rocks'] = _installed(own['low'] * 2 + own['tall']) or kit.get('rocks')
    return kit


APART = (190.0, 330.0)      # from one cluster's middle to the next, closer in some parts of the cave than others


def floor(t, b, objectives, seed):
    """Stones on the open floor: a tall one with smaller ones gathered to it, a fall of boulders, a scatter, by chance; thick
    in some parts of the cave and thin in others. Off the ways, the yards, the farms and the water, each a few steps wide
    with room to walk between."""
    import numpy as np
    from companion.generation.terrain import CELL, distance_to, fbm
    look = LOOKS.get(getattr(t, 'cave_look', None))
    if look is None:
        return 0
    rng = random.Random(seed + 9860)
    shut = b.blocked | t.rock | t.water | t.abyss | (t.corridor_dist < 95) | (t.slope > .35)
    for x0, y0, r in objectives:
        (rs, cs), d = t.window(x0, y0, r)
        shut[rs, cs] |= d < r * .8
    room = distance_to(shut) * CELL
    rows, cols = np.nonzero((room > 26) & (t.start_dist > 760))
    if not len(rows):
        return 0
    thick = fbm(t.x, t.y, scale=700, seed=seed + 9861, octaves=2)
    tall, low = _installed(look['tall']), _installed(look['low'])
    if not tall or not low:
        return 0
    spots, made = {}, 0
    size = APART[1]

    def close(x, y, least):
        gx, gy = int(x // size), int(y // size)
        return any(math.dist((x, y), q) < least for i in (-1, 0, 1) for j in (-1, 0, 1) for q in spots.get((gx + i, gy + j), ()))

    def put(names, x, y, radius, scale):
        return bool(b.put(rng.choice(names), x, y, 'CaveFloor', radius=radius * scale, scale=round(scale, 2), max_slope=.5))

    for k in rng.sample(range(len(rows)), min(len(rows), 4000)):
        r_, c_ = rows[k], cols[k]
        x, y = float(t.x[r_, c_]), float(t.y[r_, c_])
        if close(x, y, APART[1] - (APART[1] - APART[0]) * min(1.0, max(0.0, .5 + 2.2 * float(thick[r_, c_])))):
            continue
        reach = min(120.0, 30.0 + float(room[r_, c_]))
        kind = rng.choices(('spires', 'fall', 'scatter'), weights=(.45, .3, .25))[0]
        n = 0
        if kind == 'spires':
            big = rng.uniform(.75, 1.3)
            n += put(tall, x, y, 26, big)
            for i in range(rng.randint(2, 6)):
                a, d = rng.random() * math.tau, rng.uniform(.35, 1.0) * reach
                n += put(tall, x + d * math.cos(a), y + d * math.sin(a), 24, big * rng.uniform(.3, .7) * (1.15 - .4 * d / reach))
            for i in range(rng.randint(1, 3)):
                a, d = rng.random() * math.tau, rng.uniform(.4, 1.1) * reach
                n += put(low, x + d * math.cos(a), y + d * math.sin(a), 14, rng.uniform(.6, 1.0))
        elif kind == 'fall':
            way = rng.random() * math.tau                  # a slide of it, one way, smaller as it goes
            for i in range(rng.randint(4, 8)):
                d = reach * i / 7.0
                a = way + rng.uniform(-.7, .7)
                n += put(low, x + d * math.cos(a), y + d * math.sin(a), 16, max(.5, 1.35 - .8 * d / reach) * rng.uniform(.85, 1.15))
        else:
            for i in range(rng.randint(2, 5)):
                a, d = rng.random() * math.tau, rng.uniform(0, 1.0) * reach
                n += put(low, x + d * math.cos(a), y + d * math.sin(a), 13, rng.uniform(.5, .95))
        for names, chance, many in look['extra']:
            names = _installed(names)
            if names and rng.random() < chance:
                for i in range(rng.randint(*many)):
                    a, d = rng.random() * math.tau, rng.uniform(.3, 1.2) * reach
                    n += put(names, x + d * math.cos(a), y + d * math.sin(a), 11, rng.uniform(.8, 1.15))
        if n:
            spots.setdefault((int(x // size), int(y // size)), []).append((x, y))
            made += n
    return made
