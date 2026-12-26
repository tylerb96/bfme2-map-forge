"""Camps: a company, a warband or a few travellers halted for the night.

A camp used to be three to six of one tent in an even ring, each turned side-on to the fire, with a few loose barrels
(25 of the first 144 maps looked at in the 2026-12-24 survey were marked for it). Now it is laid out as people would:
the open side toward the road, tents facing the fire, the leader's tent at the back, supper and seats by the fire,
arms racked beside the tents, the stores heaped together, horses to one side.

Each region has its looks (LOOKS), one drawn by chance per camp. Every piece was photographed beside its name; all are
scenery with no behaviour of their own (none heals, spawns or guards)."""
import math

from companion.biomes import asset_rules
from companion.biomes.ecology import _installed

_STORES = ['IthilienSupplies01', 'IthilienSupplies02', 'IthilienSupplies03', 'IthilienSupplies04', 'IthilienSupplies05']
_ARMS = ['WeaponRack04', 'WeaponRack05', 'WeaponRack01']
_SEATS = ['LogBlock01', 'Stool01', 'Bench02']

# tents: one kind to a camp, so it reads as one company; `chief` stands at the back; `front` marks the way in
ROHAN = dict(weight=3, tents=['RohanTent01', 'RohanTent02'], arms=_ARMS, stores=_STORES, seats=_SEATS, cook=['OrcMeatRack01'],
             beasts=['HorseGrazing2'], many=(5, 9))
GONDOR = dict(weight=3, tents=['GondorTent'], arms=_ARMS + ['IthilienWeapRackSprs'], stores=_STORES, seats=_SEATS,
              cook=['OrcMeatRack01'], beasts=['HorseGrazing2'], many=(5, 9))
HUNTERS = dict(weight=2, tents=['Tent01'], arms=['IthilienWeapRackSprs'], stores=['TimberPile02', 'IthilienSupplies03', 'Barrel'],
               seats=['LogBlock01'], cook=['OrcMeatRack02', 'OrcMeatRack01'], many=(3, 5))
TRAVELLERS = dict(weight=2, tents=['RohanRefugeeCampA', 'RohanRefugeeCampB', 'RohanRefugeeCampC'], mixed=True, stores=_STORES,
                  seats=['Stool01', 'LogBlock01'], cook=['OrcMeatRack01'], carts=['Cart01', 'Cart02'], beasts=['HorseGrazing2'],
                  many=(3, 4))
FAIR = dict(weight=1, tents=['ShireTent'], stores=['Barrel', 'Barrel02', 'CropBundle', 'IthilienSupplies03'],
            seats=['Table01', 'Bench02', 'Stool01'], cook=['OrcMeatRack01'], carts=['Cart01'], many=(2, 4))
ORCS = dict(weight=3, tents=['OrcTent'], chief=['OrcTent2', 'MordorTent2'], stores=['CrateBombs', 'TimberPile01', 'Barrel02'],
            seats=['LogBlock01'], cook=['OrcMeatRack02'], front=['GenericTorch2', 'CampOnly01'],
            fences=['SpikeBarricade', 'BarricadeSharp', 'Barricade02d'], many=(4, 7))
GOBLINS = dict(weight=2, tents=['GoblinTent2', 'GoblinTent3'], mixed=True, chief=['GoblinTent5'], stores=['BrokenFurniture', 'Bones01', 'Barrel02'],
               seats=['LogBlock01'], cook=['OrcMeatRack02'], front=['CampOnly02'], fences=['SpikeBarricade'], many=(4, 7))
EASTERLINGS = dict(weight=3, tents=['Tent01'], arms=['Easterling_Rack1', 'Easterling_Rack2'], stores=_STORES, seats=_SEATS,
                   cook=['OrcMeatRack01'], front=['Easterling_Banner2', 'Easterling_Banner4'], fences=['BarricadeSharp'], many=(5, 9))
DWARVES = dict(weight=3, tents=['Tent01'], arms=['WeaponRack02', 'WeaponRack01'], stores=['EreborCart02', 'IthilienSupplies01', 'BarrelKeg'],
               seats=_SEATS, cook=['OrcMeatRack01'], many=(4, 6))

LOOKS = {
    'shire': [FAIR, HUNTERS], 'rohan': [ROHAN, TRAVELLERS], 'gondor': [GONDOR, TRAVELLERS], 'mirkwood': [HUNTERS],
    'fangorn': [HUNTERS], 'isengard': [ORCS], 'mordor': [ORCS], 'moria': [DWARVES, GOBLINS], 'harad': [EASTERLINGS],
    'rhun': [EASTERLINGS], 'fornost': [GONDOR, HUNTERS, TRAVELLERS], 'erebor': [DWARVES, HUNTERS],
    'dale': [TRAVELLERS, HUNTERS, GONDOR], 'ettenmoors': [GOBLINS, ORCS], 'neutral': [HUNTERS, TRAVELLERS, GONDOR],
}


# How the tents stand, and who pitches them so: `soldiers` have one kind of tent and at least that many.
LAYOUTS = (('horseshoe', 3, 0), ('rows', 3, 5), ('square', 2, 6), ('line', 2, 3), ('fires', 2, 4), ('wagons', 4, 0))


def layout(rng, look, n, used=()):
    """One way for `n` tents of this look to stand; one the map has `used` already, seldom (g2920 had the same row twice)."""
    open_to = [(name, w) for name, w, least in LAYOUTS if n >= least
               and not (look.get('mixed') and name in ('rows', 'square', 'line')) and (name != 'wagons' or look.get('carts'))]
    return rng.choices([k for k, _ in open_to], weights=[w * (.15 if k in used else 1.0) for k, w in open_to])[0]


def pieces(looks):
    """Every piece these camps are made of, by use (tents, fences, fire, clutter), for the editor's lists."""
    def every(*uses):
        return list(dict.fromkeys(name for look in looks or () for use in uses for name in look.get(use, ())))
    return dict(tents=every('tents', 'chief'), fences=every('fences'), fire=['FireCampfire', 'FireCampfireNight'] if looks else [],
                clutter=every('stores', 'arms', 'seats', 'cook', 'carts'))


def _size(template):
    x0, y0, x1, y1, _ = asset_rules.FOOTPRINT.get(template, (-14, -14, 14, 14, 0))
    return x1 - x0, y1 - y0


def pitch(b, rng, look, x0, y0, front, ring_walk, layer='Camp', plan=None, used=None):
    """Set one camp down round its fire at (x0, y0), open toward `front`, its tents in one of LAYOUTS. `b` is the features
    builder; `used` the layouts the map's camps have so far (added to). True if it stands."""
    f = {k: _installed(v) for k, v in look.items() if isinstance(v, list)}
    if not f.get('tents'):
        return False

    def spot(away, side):               # `away` toward the front, `side` to its left
        return (x0 + away * math.cos(front) - side * math.sin(front), y0 + away * math.sin(front) + side * math.cos(front))

    def put(name, away, side, facing=None, radius=10.0, opens=math.pi / 2):
        # a tent's mouth is on its -y side: turned a quarter past the way it faces
        x, y = spot(away, side)
        turn = None if facing is None else math.atan2(facing[1] - y, facing[0] - x) + opens + rng.uniform(-.12, .12)
        return b.put(name, x, y, layer, radius=radius, angle=turn)

    fire = (x0, y0)
    b.put(rng.choice(_installed(['FireCampfire', 'FireCampfireNight'])), x0, y0, layer, radius=14)

    # tents
    kinds = f['tents'] if look.get('mixed') else [rng.choice(f['tents'])]
    n = rng.randint(*look['many'])
    wide = max(max(_size(k)) for k in kinds)
    stood = 0
    chief = rng.choice(f['chief']) if f.get('chief') else None
    if chief:
        stood += put(chief, -125 - rng.uniform(0, 20), rng.uniform(-20, 20), spot(300, 0), radius=62)
    plan = plan or layout(rng, look, n, used or ())
    if used is not None:
        used.append(plan)
    if plan == 'square':                        # three sides of a yard, the fourth open to the road
        half = max(96.0, (wide + 10) * math.ceil(n / 3) / 2 + wide * .3) + rng.uniform(0, 10)
        for k in range(n):
            side, at = k % 3 - 1, k // 3
            per = (n - k % 3 + 2) // 3
            along = (at - (per - 1) / 2) * (wide + 10)
            away, across = (along - 14, side * half) if side else (-half - 6, along)
            stood += put(rng.choice(kinds), away, across, spot(away if side else 0, 0 if side else across), radius=wide * .48)
    elif plan == 'line':                        # one row behind the fire, looking out, bowed round it, none quite in line
        # (pitched wall to wall and dead straight they read as a fence of huts: six of 900 surveyed maps, 2026-12-25)
        for k in range(n):
            first = n if n <= 5 else (n + 1) // 2           # (six or more in two ranks, the second in the first's gaps)
            rank, at, of = (0, k, first) if k < first else (1, k - first, n - first)
            across = (at - (of - 1) / 2) * (wide + 22) + rng.uniform(-8, 8)
            away = -82 + across * across / 620 - rank * (wide + 26) + rng.uniform(-11, 11)
            stood += put(rng.choice(kinds), away, across, spot(away + 200, across * .6), radius=wide * .48)
    elif plan == 'fires':                       # each few men their own fire
        for k in range(n):
            group = k // 2
            a = math.pi + (group - (n // 2 - 1) / 2) * 1.35
            q = 0.0 if not group else 165.0
            mid = (q * math.cos(a), q * math.sin(a)) if group else (0.0, 0.0)
            if group and k % 2 == 0:
                x, y = spot(*mid)
                b.put(rng.choice(_installed(['FireCampfire', 'FireCampfireNight'])), x, y, layer, radius=12)
                if f.get('seats'):
                    put(rng.choice(f['seats']), mid[0] + 26, mid[1] + rng.uniform(-14, 14), spot(*mid), radius=6, opens=0.0)
            turn = a + (.95 if k % 2 else -.95) if group else (1.25 if k % 2 else -1.25)
            q = wide * .5 + 38
            stood += put(kinds[k % len(kinds)], mid[0] + q * math.cos(turn), mid[1] + q * math.sin(turn), spot(*mid), radius=wide * .46)
    elif plan == 'wagons':                      # the carts drawn up behind, tents in their lee
        for k in range(rng.randint(4, 6)):
            a = math.pi + (k - 2.2) * .5
            put(rng.choice(f['carts']), 165 * math.cos(a), 165 * math.sin(a), fire, radius=24, opens=rng.uniform(-.25, .25))
        for k in range(n):
            a = math.pi + (k - (n - 1) / 2) * 1.05 + rng.uniform(-.1, .1)
            stood += put(kinds[k % len(kinds)], 88 * math.cos(a), 88 * math.sin(a), fire, radius=wide * .46)
    elif plan == 'rows':                        # facing across a lane, as soldiers pitch them
        gap, back = wide + rng.uniform(6, 16), rng.uniform(72, 92)
        per = (n + 1) // 2
        for row in (-1, 1):
            for k in range(per if row > 0 else n - per):
                away = 45 - k * gap + rng.uniform(-5, 5)
                side = row * (back + rng.uniform(-6, 6))
                stood += put(rng.choice(kinds), away, side, spot(away, 0), radius=wide * .48)
    else:                                       # a horseshoe round the fire
        r = max(82.0, n * (wide + 14) / 4.2) + rng.uniform(0, 14)
        for k in range(n):
            a = math.pi + (k - (n - 1) / 2) * 4.2 / max(n - 1, 2) + rng.uniform(-.1, .1)
            q = r * rng.uniform(.94, 1.1)
            stood += put(kinds[k % len(kinds)], q * math.cos(a), q * math.sin(a), fire, radius=wide * .48)

    # supper and seats by the fire
    if f.get('cook'):
        put(rng.choice(f['cook']), rng.choice((-1, 1)) * 26, rng.uniform(-8, 8), fire, radius=9)
    for a in rng.sample([.6, 1.4, 2.2, 3.9, 4.7, 5.5], rng.randint(2, 4)):
        if f.get('seats'):
            put(b.few(rng.choice(f['seats'])), 38 * math.cos(a), 38 * math.sin(a), fire, radius=7, opens=0.0)

    # arms racked in a line on one side of the open ground, the stores heaped on the other - or, where the road's clear
    # strip or a tent takes that ground, beside or behind the tents
    hand = rng.choice((-1, 1))
    arms = [(rng.uniform(56, 72), 46), (-24, 148), (-150, 80)] if f.get('arms') else []
    for lead, out in arms:
        if sum(put(rng.choice(f['arms']), lead + k * 21, hand * (out + rng.uniform(-3, 3)), spot(lead + k * 21, 0), radius=9, opens=0.0)
               for k in range(rng.randint(2, 4))):
            break
    heaps = [(rng.uniform(64, 84), -52), (rng.uniform(-40, 0), -150), (-150, -80), (-24, 185)] if f.get('stores') else []
    for ahead, out in heaps:
        laid = 0
        for k in range(rng.randint(4, 7)):
            a, q = k * 2.4 + rng.uniform(-.3, .3), 20 * math.sqrt(k)
            laid += put(b.few(rng.choice(f['stores'])), ahead + q * math.cos(a), hand * out + q * math.sin(a), radius=8)
        if laid >= 2:
            break
    if f.get('carts') and rng.random() < .8:
        put(rng.choice(f['carts']), rng.uniform(100, 130), -hand * rng.uniform(75, 100), radius=26)
    if f.get('beasts') and rng.random() < .7:
        for k in range(rng.randint(2, 4)):
            put(rng.choice(f['beasts']), 20 - k * 34 + rng.uniform(-8, 8), hand * rng.uniform(140, 165), radius=14)
    if f.get('front'):
        name = rng.choice(f['front'])
        for side in (-46, 46):
            put(name, 122 + rng.uniform(-5, 5), side, radius=8)
    if f.get('fences'):
        # a line of one kind, each beside the last, either side of the way in (a Barricade02d is 53 across: at 28 apart
        # they stood in each other, a grid of spikes)
        kind = rng.choice(f['fences'])
        w, d = _size(kind)
        reach, turn = 178, 0.0 if w >= d else math.pi / 2
        run = rng.uniform(.6, 1.3)
        for start in (front + .42, front - .42 - run)[:rng.choice((1, 2, 2))]:
            for fx, fy, along in ring_walk(rng, x0, y0, reach, start, run * reach, max(w, d) * 1.05):
                b.put(kind, fx, fy, 'CampDefences' if layer == 'Camp' else layer, radius=max(w, d) * .4, angle=along + turn)
    return stood >= 2
