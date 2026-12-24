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
    """A hidden house: a tower, two pavilions and a statue court, golden trees about."""
    return [('RivCBTower', -60, 0, 0, 1.0), ('RivGazebo', 95, 130, -.5, 1.0), ('RivGazebo', 95, -130, .5, 1.0)] + \
        _ring(['LothlorienStatue01', 'LothlorienStatue02'], 6, 105, .52, math.pi) + \
        _ring(['TreeLothlorien01'], 9, 265, rng.random(), rng.random(), (rng.randrange(9),))


def _great_mallorn(rng):
    """One giant tree in a ring of statues, a glade kept open round it."""
    return [('TreeLothlorien01', 0, 0, rng.random() * TAU, 2.1)] + \
        _ring(['LothlorienStatue01'], 8, 165, 0, math.pi, (), 1.5) + \
        _ring(['RivGazebo'], 1, 215)


def _party_tree(rng):
    """The Shire's party field: a great tree, tables, lights and tents under it."""
    return [('TreeShire04', 0, 0, rng.random() * TAU, 1.3)] + \
        _ring(['ShireParty01', 'Table01'], 5, 125, .3, math.pi / 2) + _ring(['ShireFood01', 'Barrel', 'Bench02'], 7, 165, .1, .4) + \
        _ring(['Shiresign01'], 1, 235)


def _standing_stones(rng):
    """An old barrow ring: tall stones in two rings, some fallen, an altar at the heart."""
    lost = set(rng.sample(range(12), 3))
    # (its heart a stepped altar: PMTomb01 is a tomb's front, made to stand in a cliff - a tilted slab in a field)
    return [('HarlindonRuin08', 0, 0, 0, 1.0)] + _ring(['TombColumn01', 'TombColumn03', 'TombColumn04'], 12, 170, 0, 0, lost, 1.8) + \
        _ring(['Tombstones01'], 6, 95, .5, .3, (rng.randrange(6),))


def _avenue(statues, end, fill):
    def make(rng):
        out = [(end, -190, 0, 0, 1.35)]
        for k in range(4):
            for s in (-1, 1):
                if rng.random() < .85:
                    out.append((statues, -110 + k * 105, s * 75, -s * math.pi / 2, 1.5))
        return out + _scatter(rng, fill, 5, 120, 240)
    return make


def _fallen_gate(rng):
    """Arnor's gate, alone on the downs with its walls gone."""
    return [(['FornostGate2', 'FornostGate'], 0, 0, 0, 1.0)] + \
        [(['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11'], rng.uniform(-12, 12), s * d, 0, 1.0)
         for s in (-1, 1) for d in (200, 330)] + \
        [(['FornostBrokenStatue1', 'FornostBrokenStatue2', 'FornostBrokenStatue3'], 170, s * 90, 0, 1.0) for s in (-1, 1)]


def _aqueduct(rng):
    """A line of an old aqueduct striding over the land, a span or two lost."""
    lost = rng.randrange(1, 3)
    # (every span has a covered spout at its far end: the first is turned round, so spouts stand only at the line's ends)
    return [('MoriaAquaduct01', 0, 258 * (k - 1), math.pi if k == 0 else 0, .95) for k in range(3) if k != lost or rng.random() < .4] + \
        _scatter(rng, ['HarlindonRuin09', 'OsgiliathRubble01', 'OsgiliathRubble02'], 5, 60, 230)


def _stone_forest(rng):
    """Pillars of wind-cut rock, crowded like a wood."""
    out = []
    for _ in range(60):
        a, r = rng.random() * TAU, 235 * rng.random() ** .5
        if len(out) < 13 and all(math.dist((r * math.cos(a), r * math.sin(a)), q[1:3]) > 85 for q in out):
            out.append((['RockColumn01', 'RockColumn03', 'RockColumn05', 'RockColumn07', 'RockColumn09'],
                        r * math.cos(a), r * math.sin(a), rng.random() * TAU, rng.uniform(1.1, 2.4)))
    return out


def _bone_field(rng):
    """Where the great beasts went to die."""
    return [('DragonBones', 0, 0, rng.random() * TAU, 1.0), ('DragonBones', 150, 130, rng.random() * TAU, .8),
            ('DragonBones', -170, 90, rng.random() * TAU, .7)] + \
        _scatter(rng, ['GiantSkull01', 'GiantSkull02'], 4, 90, 230, (2.5, 4.0)) + \
        _scatter(rng, ['Skeleton', 'Bones04', 'Bones07'], 9, 60, 260)


def _goblin_town(rng):
    """The Goblin King's tottering towers, their fires and leavings."""
    return [('EttenmoorsGoblinKingFortressTower', -30, 0, 0, 1.0), ('EttenmoorsGoblinKingFortressTower', 60, 130, 1.1, .65),
            ('EttenmoorsGoblinKingFortressTower', 40, -135, 2.3, .55)] + _ring(['BarricadeSharp'], 11, 215, .3, 0, (0, 5)) + \
        _ring(['FireCampfire'], 3, 125, .5) + _scatter(rng, ['Skeleton', 'Bones04', 'TimberPile01'], 8, 80, 200)


def _dark_shrine(rng):
    """A tower of the enemy among broken idols."""
    return [(['DolGulTower3', 'DolGulTower2', 'DolGulTower'], 0, 0, 0, 1.0)] + _ring(['MBMMStatue1'], 4, 165, math.pi / 4, math.pi) + \
        _ring(['GenericTorch2'], 8, 110, 0) + _scatter(rng, ['MinasMorgulRubble01', 'MinasMorgulRubble02', 'Skeleton'], 7, 130, 250)


def _broken_square(rng):
    """A square of Osgiliath left standing: pillars, a king's statue, fallen stone."""
    return [(['OsgiliathStatue01', 'OsgiliathStatue04'], 0, 0, 0, 1.7)] + \
        [(['OsgiliathRuin22', 'OsgiliathRuin09'], sx * 170, sy * 170, math.atan2(sy, sx), 1.0) for sx in (-1, 1) for sy in (-1, 1)] + \
        _ring(['OsgiliathPillar01', 'OsgiliathPillar02'], 10, 125, .3, 0, tuple(rng.sample(range(10), 3)), 1.4) + \
        _scatter(rng, ['OsgiliathRubble01', 'OsgiliathRubble02'], 5, 80, 230)


def _dwarf_road(rng):
    """The dwarves' waymark: a tower and lamps, the lords carved in stone along the road's end."""
    return [(['Erebortower', 'DurinsTower01'], -120, 0, 0, 1.0)] + \
        [(['Statue01', 'Statue02', 'Statue03'], -20 + 95 * k, s * 80, -s * math.pi / 2, 1.5) for k in range(3) for s in (-1, 1)] + \
        [('GenericTorch2', 25 + 95 * k, s * 80, 0, 1.0) for k in range(2) for s in (-1, 1)] + \
        _scatter(rng, ['EreborCart01', 'EreborCart03', 'BlueMtnRubble'], 3, 170, 230)


def _caravan(rng):
    """An Easterling waypoint: a tower ringed with banners and stores."""
    return [('Easterling_Tower', 0, 0, 0, 1.2)] + _ring(['Easterling_Banner', 'Easterling_Banner2', 'Easterling_Banner4'], 8, 140, 0, 0) + \
        _ring(['Tent01'], 5, 205, .4, math.pi, (0,)) + _scatter(rng, ['Urn01', 'Urn02', 'Barrel02'], 8, 60, 120, (1.2, 2.0))


# name: (what it's called on the map's page, {region: weight}, ground, reach, plan)
KINDS = {
    'elven_retreat': ('an elven retreat', {'lothlorien': 1.0, 'mirkwood': .6, 'ettenmoors': .5, 'neutral': .4, 'dale': .15}, 'open', 280, _elven_retreat),
    'great_mallorn': ('a great mallorn', {'lothlorien': 1.2, 'fangorn': .3}, 'open', 290, _great_mallorn),
    'party_tree': ('the party tree', {'shire': 1.2}, 'open', 240, _party_tree),
    'standing_stones': ('a ring of standing stones', {'fornost': .7, 'shire': .4, 'rohan': .5, 'neutral': .3, 'fangorn': .5, 'dale': .2}, 'rise', 200, _standing_stones),
    'kings_avenue': ("an avenue of kings", {'gondor': 1.0, 'rohan': .5, 'dale': .4, 'neutral': .3}, 'open', 250,
                     _avenue(['OsgiliathStatue01', 'OsgiliathStatue02'], ['OsgiliathStatue04', 'OsgiliathStatue01'], ['OsgiliathRubble02', 'Urn01'])),
    'elder_avenue': ('an avenue of weathered statues', {'fornost': .8, 'ettenmoors': .8, 'neutral': .4}, 'open', 250,
                     _avenue(['WeathertopStatue01', 'WeathertopStatue02', 'WeathertopStatue03'], ['FornostBrokenStatue1'], ['OsgiliathRubble01', 'TombColumn03'])),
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


def place(m, t, weights, objectives, farms, seed, amount=1.0, want='auto'):
    """`want` is the player's Signature places: auto, more or none. Returns [(kind, words, x, y, reach)].
    The ground under each is levelled, so before the heights are written."""
    from companion.biomes.ecology import _installed
    rng = random.Random(seed + 9980)
    taken = [(x, y, r) for x, y, r in objectives] + [(x, y, 110.0) for x, y, *_ in farms]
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
        own = [(w, n) for w, n in pool if w > .15] or [(w, n) for w, n in pool if w > .02]
        pool = own if not FORCE[0] else [(1.0, FORCE[0])] if not made else []
        while pool:
            name = rng.choices([n for _, n in pool], weights=[w for w, _ in pool])[0]
            pool = [(w, n) for w, n in pool if n != name]
            words, _, ground, reach, plan = KINDS[name]
            pieces = [((_installed(p[0] if isinstance(p[0], list) else [p[0]])), *p[1:]) for p in plan(rng)]
            if not pieces or not pieces[0][0]:
                continue                                       # its main piece isn't in this install
            spot = _best_spot(t, ground, reach, taken, rng, want, pieces)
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
