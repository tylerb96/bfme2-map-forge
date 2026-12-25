"""Scenes: groups that map-makers set down together - a farmstead's fence, hay, cart and pigs; a dock's boats,
nets and barrels; an orc camp's tents, meat racks and skull poles; a battlefield's barricades and fallen;
a ruin's broken walls and rubble - taken as they stand on EA's official maps and the community maps
(biomes.scene_library) and set down, turned and whole, where such a thing would be: farmsteads and villages
by the hamlets, docks where a hamlet meets the water, orc camps out in the wilds, battlefields beside the
roads between the sides, ruins under cliffs and on rises. Owner 2026-11-30: "add in the other assets ...
like animals and walls and buildings and piers and anything else that will make the maps feel less empty";
"feel ... like a human took time and care to make them". By chance, never fixed counts; solid pieces never on
a route, in a base's yard or on a farm pad."""
import math
import random
import re
from collections import defaultdict

import numpy as np

from mapworkshop.mapkit.blank import add_object

from companion.biomes import asset_rules
from companion.generation.terrain import CORRIDOR_HALF

# Which cultures' scenes a region draws on (weights); 'generic' fills in everywhere.
REGION_CULTURES = {
    'shire': {'shire': 3, 'generic': 1}, 'gondor': {'gondor': 3, 'generic': 1},
    'rohan': {'rohan': 3, 'gondor': .6, 'generic': 1}, 'dale': {'dale': 3, 'dwarven': .8, 'generic': 1},
    'erebor': {'dwarven': 3, 'dale': 1, 'generic': .6}, 'lothlorien': {'elven': 3, 'generic': 1},
    'mirkwood': {'elven': 1.2, 'evil': 1.2, 'generic': 1}, 'fangorn': {'generic': 2, 'rohan': .5, 'evil': .4},
    'isengard': {'evil': 3, 'rohan': .5, 'generic': .8}, 'mordor': {'evil': 3, 'generic': .6},
    'harad': {'harad': 3, 'evil': 1, 'generic': .6}, 'rhun': {'harad': 2, 'evil': 1.5, 'dale': .4, 'generic': .6},
    'fornost': {'gondor': 1.5, 'generic': 1.5, 'evil': .6}, 'ettenmoors': {'evil': 2, 'generic': 1.5, 'elven': .4},
    'moria': {'dwarven': 2, 'evil': 2, 'generic': .5},
}
EVIL = {'mordor': 1.0, 'isengard': 1.0, 'ettenmoors': .8, 'harad': .6, 'rhun': .6, 'mirkwood': .5, 'fornost': .4,
        'moria': .8}
SCENES_PER_KM2 = .32     # the pool's maps carry ~17 scenes on ~30 km2 (before duplicates); ours have hamlets too
YARD = 800.0             # no scene this near a base


# Pieces that belong in the water whatever the scene's record says (a scene with pylons and ripples stood in a
# dry hollow: local/scratch/life/close33.png)
WATERY = re.compile(r'ripple|pylon|pier|dock|boat|ship|fish|raft|lilypad|reed_water', re.I)

# Pieces built to stand against a mountainside - the Blue Mountains' and Erebor's intact wall slabs (100 long, 104
# tall, open underneath), their corners and niches, great columns (228 tall) and flights of steps (200 long, leading
# up to nothing on flat ground): a scene holding one goes only where rock or a steep rise stands within BACKED_REACH
# of it (scene review 2026-12-09: 5 of 7 dwarven samples set them alone on open ground, local/scratch/review/scenes;
# steps and niches in the second sample, review/scenes2; O-14's lone column). Elsewhere another scene is chosen.
# Rubble stays free: a ruin may stand anywhere. (Broken walls did too, but they are as hollow behind as the whole ones:
# seen from the back, a roof on two legs - g72, 2026-12-25.)
BACKED = {'BlueMtnWall01', 'BlueMtnWall03', 'EreborWall01', 'EreborWall02', 'BlueMtnCol', 'EreborColumn01',
          'BlueMtnCorner2', 'EreborCorner01', 'EreborCorner02', 'BlueMtnNiche', 'EreborNiche01',
          'BlueMtnStep', 'EreborStep', 'BlueMtnWallDamage', 'BlueMtnWallDamage2', 'BlueMtnWallDamage3'}
BACKED_REACH = 150.0
OPEN_BACK = {'BlueMtnWall01', 'BlueMtnWall03', 'EreborWall01', 'BlueMtnWallDamage', 'BlueMtnWallDamage2',
             'BlueMtnWallDamage3'}      # carved on their -y side, open on the other: the rock
#                                     must stand behind them (one by a gully showed its back, a slab in the air: g72)
DARK_STONE = re.compile(r'^(DolG|MinasMorgul|MMBMM|BaradDur|Morgul)', re.I)    # a dark lord's masonry
DARK_MASONRY = .3       # how dark the land must be (scenes.darkness) for an evil scene built of it
# A people's own buildings, and the regions they stand in: a scene holding one goes only where those regions make up
# HOME_SHARE of the land. A scene's culture is the map it came from, which isn't enough: Dol Guldur's red walls stood in
# an Ettenmoors marsh (51 of the 56 'other' evil scenes hold them), and Gondor's scenes held Harad watchtowers and
# hobbit inns (visual survey, 2026-12-24). Rubble, tents and small props travel as they like.
HOMES = ((re.compile(r'^(DolG|DoGol)', re.I), ('mirkwood', 'mordor')),
         (re.compile(r'^(HaradBuilding|UmbarHouse)', re.I), ('harad', 'rhun')),
         (re.compile(r'^(DaleBuilding|DaleFountain)', re.I), ('dale', 'erebor')),
         (re.compile(r'^(ShireGeneric|ShireHalflingsLeaf|ShireParty)', re.I), ('shire',)),
         (re.compile(r'^RohanHouse', re.I), ('rohan',)),
         (re.compile(r'^(LothlorienHouse|LothlorienElronds|ElvenCivilian)', re.I), ('lothlorien', 'mirkwood')))
HOME_SHARE = .25
BY_WATER = {'LB_LightHouse', 'LBBoatRepairShack', 'ShireMill'}     # pieces that only stand by water
FAMOUS_ELSEWHERE = {'ShireGreenDragon'}     # famous places no landmark places either: never from a scene
BACKED_RISE = 40.0


# Large formal buildings - Gondor's stone town houses, Dale's and Lake-town's halls, Minas Tirith's wall houses - are
# built to a plan: along one street grid, round a square, or as a terrace bending with its street. A scene that set
# them at loose angles read as dropped at random (owner 2026-12-10: "No human would design that for buildings that
# large to not have some sort of pattern or design"). Such a scene has its buildings turned onto its main grid when
# each turns FORMAL_TURN or less and none then runs into a neighbour, else it isn't used. Ruins, camps, battlefields,
# tents, smials and huts keep their loose angles (fallen or pitched, not planned).
FORMAL = re.compile(r'^(GondorBuildingGeneral|GondorBuildingGenericNew|DaleBuilding|LBhouses_|MinisWallBuilding)', re.I)
FORMAL_KINDS = ('village', 'other', 'farmstead', 'dock')
FORMAL_TRUE = math.radians(12)      # this near one grid (mod 90) is laid out already
FORMAL_TURN = math.radians(35)
_QUARTER = math.pi / 2


def _off_grid(a, axis):
    return (a - axis + _QUARTER / 2) % _QUARTER - _QUARTER / 2


def _grid(angles, weights):
    c = sum(w * math.cos(4 * a) for a, w in zip(angles, weights))
    s = sum(w * math.sin(4 * a) for a, w in zip(angles, weights))
    return math.atan2(s, c) / 4


def _footing(it, angle):
    from shapely import affinity
    from shapely.geometry import box
    from companion.biomes.asset_rules import FOOTPRINT
    x0, y0, x1, y1, _ = FOOTPRINT[it[0]]
    k = it[4]
    return affinity.translate(affinity.rotate(box(x0 * k, y0 * k, x1 * k, y1 * k), angle, origin=(0, 0), use_radians=True),
                              it[1], it[2])


def _terrace(pieces, touch=15.0):
    """Buildings joined in one chain, each touching a neighbour it lines up with (a row bending with its street)."""
    feet = [_footing(it, it[3]) for it in pieces]
    n = len(pieces)
    link = {i: [j for j in range(n) if j != i and feet[i].distance(feet[j]) <= touch
                and abs(_off_grid(pieces[i][3], pieces[j][3])) <= FORMAL_TRUE * 1.5] for i in range(n)}
    seen, todo = {0}, [0]
    while todo:
        for j in link[todo.pop()]:
            if j not in seen:
                seen.add(j)
                todo.append(j)
    return len(seen) == n


def _planned(kind, items):
    """The scene with its formal buildings laid out to a plan (as it was, or turned onto its grid), or None."""
    from companion.biomes.asset_rules import FOOTPRINT
    if kind not in FORMAL_KINDS:
        return items
    formal = [i for i, it in enumerate(items) if FORMAL.match(it[0]) and it[0] in FOOTPRINT]
    if len(formal) < 2:
        return items
    ang = [items[i][3] for i in formal]
    wts = [(FOOTPRINT[items[i][0]][2] - FOOTPRINT[items[i][0]][0]) * (FOOTPRINT[items[i][0]][3] - FOOTPRINT[items[i][0]][1])
           * items[i][4] ** 2 for i in formal]
    axis = _grid(ang, wts)
    off = [_off_grid(a, axis) for a in ang]
    if max(abs(d) for d in off) <= FORMAL_TRUE:
        return items                                            # one street grid
    if len(formal) >= 3:
        cx = sum(items[i][1] for i in formal) / len(formal)
        cy = sum(items[i][2] for i in formal) / len(formal)
        rel = [items[i][3] - math.atan2(items[i][2] - cy, items[i][1] - cx) for i in formal]
        if max(abs(_off_grid(r, _grid(rel, wts))) for r in rel) <= FORMAL_TRUE:
            return items                                        # round a square
    if _terrace([items[i] for i in formal]):
        return items
    if max(abs(d) for d in off) > FORMAL_TURN:
        return None
    out = list(items)
    for i, d in zip(formal, off):
        out[i] = (out[i][0], out[i][1], out[i][2], round(out[i][3] - d, 3)) + tuple(out[i][4:])
    for i in formal:
        for j in range(len(out)):
            if j != i and out[j][0] in FOOTPRINT:
                after = _footing(out[i], out[i][3]).intersection(_footing(out[j], out[j][3])).area
                before = _footing(items[i], items[i][3]).intersection(_footing(items[j], items[j][3])).area
                if after > before + 1.0:
                    return None                                 # turned, it would run into a neighbour
    return tuple(out)


def _library():
    from companion.biomes.asset_rules import STRIP_FROM_SCENES, scene_fits
    from companion.biomes.scene_library import SCENES
    from mapworkshop.mapkit.sites import FLAG, LAIRS, LINKED
    # A capturable building (an outpost, a signal fire...) is a site: placed and counted by the site planner, never
    # as a scene's prop (69 scenes held one; 80 maps of 2026-12-09 had 14 outposts and 9 signal fires no plan made)
    playable = set(LINKED) | set(LAIRS) | {FLAG}
    # ...and a famous named place (the Green Dragon, Farmer Maggot's farm) only as the landmarks place it, about 1 map
    # in 50 of its region and never two (owner): 10 Shire scenes carried one, a Shire map in ten or so (2026-12-10)
    from companion.generation.landmarks import LANDMARKS
    playable |= {tpl for tpl, tier, *_ in LANDMARKS if tier == 'famous'} | FAMOUS_ELSEWHERE
    by = defaultdict(list)
    for kind, culture, weight, radius, items in SCENES:
        items = tuple(it for it in items if it[0] not in STRIP_FROM_SCENES)    # (a prop the game can't draw)
        if not items:
            continue
        # A lighthouse, boat shed or water mill only in a scene tied to the water (a dock, or pieces standing in it):
        # a Shire ruin scene stood a lighthouse inland under a cliff (fresh open-lands set, 2026-12-10)
        if kind != 'dock' and any(it[0] in BY_WATER for it in items) and not any(it[6] for it in items):
            continue
        if scene_fits(items) and not any(it[0] in playable for it in items):
            # (no pieces that need the terrain of the map they came from: asset_rules)
            items = _planned(kind, items)
            if items is not None:
                by[(kind, culture)].append((weight, radius, items))
    return by


def darkness(shares):
    """How dark the land is, 0 (the Shire, Gondor) to 1 (Mordor, Isengard), by the regions' shares."""
    return sum(w * EVIL.get(r, 0) for r, w in shares.items())


def at_home(items, shares):
    """Whether every building in a scene belongs in this land (HOMES)."""
    return all(sum(shares.get(r, 0.0) for r in regions) >= HOME_SHARE
               for named, regions in HOMES if any(named.match(it[0]) for it in items))


def _kind_weights(shares, civil, has_shore):
    evil = darkness(shares)
    return {'village': .18 * (.3 + civil), 'farmstead': .16 * (.2 + civil), 'dock': .1 * civil if has_shore else 0.0,
            'orc camp': .16 * (.15 + evil), 'battlefield': .14, 'ruin': .2, 'other': .12}


def _culture(rng, shares):
    pool = defaultdict(float)
    for region, w in shares.items():
        for c, cw in REGION_CULTURES.get(region, {'generic': 1}).items():
            pool[c] += w * cw
    cs = list(pool)
    return rng.choices(cs, weights=[pool[c] for c in cs])[0]


def place(m, t, shares, civil, blocked, seed, objectives, places, starts, amount=1.0):
    """Set down the scenes. Returns ([(kind, x, y, radius)], {kind: count})."""
    rng = random.Random(seed + 8800)
    lib = _library()
    ex, ey = t.extent
    km2 = ex * ey / 1e6
    n = int(round(km2 * SCENES_PER_KM2 * amount * rng.uniform(.7, 1.3)))
    shore = (t.water_dist < 40) & ~t.water if t.water is not None else np.zeros(t.z.shape, bool)
    hamlets = [(x, y) for k, x, y in places if k in ('settlement', 'camp')]
    weights = _kind_weights(shares, civil, bool(shore.any()) and bool(hamlets))
    taken = [(x, y, r) for x, y, r in objectives] + [(x, y, YARD) for x, y in starts]
    placed, report = [], defaultdict(int)
    h, w = t.z.shape
    backdrop = []                   # rock or a steep rise near (BACKED), worked out the first time it's wanted

    def backed(px, py, back=None):
        if not backdrop:
            from companion.generation.terrain import CELL, distance_to
            steep = t.slope > .9
            if getattr(t, 'rock', None) is not None:
                steep = steep | t.rock
            backdrop.append(distance_to(steep) * CELL < BACKED_REACH if steep.any() else np.zeros(t.z.shape, bool))
        if not backdrop[0][t.cell(px, py)]:
            return False
        if back is not None:
            bx, by = px + 120 * math.cos(back), py + 120 * math.sin(back)
            return 0 < bx < ex and 0 < by < ey and float(t.z[t.cell(bx, by)] - t.z[t.cell(px, py)]) >= BACKED_RISE
        (rs, cs), d = t.window(px, py, BACKED_REACH)       # ...and it rises behind: a hillside, not a gully
        return float(t.z[rs, cs][d < BACKED_REACH].max()) - float(t.z[t.cell(px, py)]) >= BACKED_RISE

    def spot_ok(kind, x, y):
        r, c = t.cell(x, y)
        if t.start_dist[r, c] < YARD or t.water[r, c]:
            return False
        near_route = t.corridor_dist[r, c]
        if kind in ('village', 'farmstead'):
            return (not hamlets or min(math.dist((x, y), p) for p in hamlets) < 900) and near_route > 160
        if kind == 'dock':
            return shore[r, c] and (not hamlets or min(math.dist((x, y), p) for p in hamlets) < 1100)
        if kind == 'orc camp':
            return t.start_dist[r, c] > 1300 and near_route > 220
        if kind == 'battlefield':
            return 140 < near_route < 520 and t.start_dist[r, c] > 1100
        if kind == 'ruin':
            return near_route > 180
        return near_route > 180

    def fits(items, x, y, turn):
        c_, s_ = math.cos(turn), math.sin(turn)
        r0, c0 = t.cell(x, y)
        z0 = t.z[r0, c0]
        wet_needed = any(it[6] for it in items)
        wet_ok = False
        wet_needed = wet_needed or any(WATERY.search(it[0]) for it in items)
        seats = []
        for tpl, dx, dy, a, s, solid, on_water in items:
            on_water = on_water or bool(WATERY.search(tpl))
            px, py = x + dx * c_ - dy * s_, y + dx * s_ + dy * c_
            if not (60 < px < ex - 60 and 60 < py < ey - 60):
                return None
            r, c = t.cell(px, py)
            if on_water:
                if not t.water[r, c]:
                    return None
                wet_ok = True
                seats.append(0.0)
                continue
            if t.water[r, c] or t.slope[r, c] > .4 or abs(t.z[r, c] - z0) > 22:
                return None
            if tpl in BACKED and not backed(px, py, a + turn + math.pi / 2 if tpl in OPEN_BACK else None):
                return None
            if solid and (blocked[r, c] or t.corridor_dist[r, c] < CORRIDOR_HALF * .9):
                return None
            z = asset_rules.seat(t, tpl, px, py, a + turn, s)     # long pieces: sunk to the ground, never hanging
            if z is None:
                return None
            seats.append(z)
        return None if (wet_needed and not wet_ok) else (c_, s_, seats)

    kinds = [k for k in weights if weights[k] > 0]
    from companion.generation.landmarks import LANDMARKS
    dragons = next(regions for tpl, _, regions, *_ in LANDMARKS if tpl == 'DragonBones')
    dragon_land = sum(w * dragons.get(r, 0.0) for r, w in shares.items())
    dark = darkness(shares)
    used = set()
    for _ in range(n * 4):
        if len(placed) >= n:
            break
        kind = rng.choices(kinds, weights=[weights[k] for k in kinds])[0]
        culture = _culture(rng, shares)
        # Never the same composition twice on a map while its group has others (a Rohan 1v1 had one catapult-and-
        # ruin battlefield four times: the region holds 3 battlefields, 6 ruins), then the kind's generic ones.
        options = [o for o in lib.get((kind, culture)) or () if id(o) not in used and at_home(o[2], shares)] or \
            [o for o in lib.get((kind, 'generic')) or () if id(o) not in used and at_home(o[2], shares)]
        if not options:
            continue
        pick = rng.choices(options, weights=[o[0] for o in options])[0]
        weight, radius, items = pick
        if any(it[0] == 'DragonBones' for it in items) and rng.random() >= dragon_land:
            continue        # a dragon's bones only in dragon country (a generic hamlet scene put them in Rohan)
        if culture == 'evil' and dark < DARK_MASONRY and any(DARK_STONE.match(it[0]) for it in items):
            continue        # a Dol Guldur or Morgul fortress only in dark lands (one stood in the Shire: a little
                            # Fornost in the blend let in an evil scene)
        mask = shore if kind == 'dock' else ~blocked
        for _try in range(160):
            r = rng.randrange(t.border + 20, h - t.border - 20)
            c = rng.randrange(t.border + 20, w - t.border - 20)
            if not mask[r, c]:
                continue
            x, y = float(t.x[r, c]), float(t.y[r, c])
            if not spot_ok(kind, x, y):
                continue
            if any(math.dist((x, y), (a, b)) < rr + radius + 120 for a, b, rr in taken):
                continue
            turns = [rng.random() * math.tau for _ in range(6 if kind == 'dock' else 2)]
            fit = next(((tr, f) for tr in turns for f in [fits(items, x, y, tr)] if f), None)
            if fit is None:
                continue
            rot, (c_, s_, seats) = fit
            for (tpl, dx, dy, a, s, solid, on_water), z in zip(items, seats):
                extra = [('uniqueID', 3, f'Scene{len(placed) + 1}_{tpl}_{report["objects"] + 1}')]
                if abs(s - 1) > .01:
                    extra.append(('objectPrototypeScale', 2, float(s)))
                add_object(m, tpl, x + dx * c_ - dy * s_, y + dx * s_ + dy * c_, angle=a + rot,
                           layer=f'Scene_{kind.replace(" ", "")}', extra=extra, z=z)
                report['objects'] += 1
            placed.append((kind, x, y, radius))
            used.add(id(pick))
            taken.append((x, y, radius + 60))
            report[kind] += 1
            break
    return placed, dict(report)
