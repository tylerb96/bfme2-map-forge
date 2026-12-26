"""Sound and small life: how the official maps make a landscape feel lived in.

Measured off the stock multiplayer maps (Fords of Isen II, Harlindon,
Evendim, Tournament Hills, Weather Hills, Udun, Grey Mountains, Withered
Heath): every one has exactly one AmbStream_* bed at the centre with its
range customised to cover the map (objectSoundAmbientMinRange 2700 / Max
2900 on Fords of Isen II), plus 20-60 point sounds placed where their
source would be - Amb_WaterRiver1Loop every few hundred units along the
river, birds over woods and open ground, creaking trees in forest,
falling dirt and tumbling rock under cliffs, crows over the waste, and
some visible Crow objects perched about. All owned by PlyrCivilian (the
toolkit's add_object default).

This module does the same from what the generator already knows: the
region blend picks the bed and the bird species, the forest field says
where the woods are, the water mask and river lines where the water is,
the slope where the cliffs are, and the feature pass where the hamlets,
camps, ruins and battlefields stand.
"""
import math
import random
import re

import numpy as np

from mapworkshop.mapkit.blank import add_object

from companion.biomes import asset_rules
from companion.biomes.ecology import _installed

# Region -> (stream beds by weight, forest birds, open-ground birds, extras)
REGION_SOUND = {
    'shire': (['AmbStream_Shire'], ['Amb_BirdsAmonHen1', 'Amb_BirdsAmonHen2'], ['Amb_BirdsIthilien1Loop', 'Amb_BirdsIthilien2Loop'], ['Amb_CricketsBed1']),
    'rohan': (['AmbStream_PlainsOfRohan', 'AmbStream_EdorasGrasslands'], ['Amb_BirdsAmonHen2'], ['Amb_BirdsFalcon1', 'Amb_BirdsFalcon2', 'Amb_BirdsBuzzard'], ['Amb_WindMT']),
    'gondor': (['AmbStream_IthilienForest', 'AmbStream_Osgiliath'], ['Amb_BirdsIthilien1Loop', 'Amb_BirdsIthilien2Loop', 'Amb_CreatureBird1'], ['Amb_BirdsFalcon2'], []),
    'lothlorien': (['AmbStream_LothlorienForest', 'AmbStream_LothlorienCarasGaladhon'], ['Amb_BirdsIthilien1Loop', 'Amb_BirdsIthilien2Loop'], ['Amb_BirdsAmonHen1'], ['Amb_ChimesMagic1']),
    'mirkwood': (['AmbStream_Mirkwood'], ['Amb_BirdsOwl', 'Amb_BirdsCrowWeird'], ['Amb_BirdsCrowMellow'], ['Amb_CreatureLow1', 'Amb_CreatureWhistle1']),
    'fangorn': (['AmbStream_Fangorn'], ['Amb_BirdsOwl', 'Amb_BirdsAmonHen1'], ['Amb_BirdsCrowMellow'], ['Amb_CreatureLow1']),
    'isengard': (['AmbStream_Isengard'], ['Amb_BirdsCrowSquak'], ['Amb_BirdsCrowSimple', 'Amb_BirdsCrowSquak'], ['Amb_CreaksMetal1']),
    'mordor': (['AmbStream_BlackGate', 'AmbStream_MountDoom'], ['Amb_BirdsCrowWeird'], ['Amb_BirdsCrowSimple', 'Amb_BirdsCrowWeird'], ['Amb_HissSteamLava1', 'Amb_CreaksMetal1']),
    'moria': (['AmbStream_WinterTundra'], ['Amb_BirdsMountain1'], ['Amb_BirdsMountain1', 'Amb_BirdsMountain2'], ['Amb_WindMountain1']),
    'erebor': (['AmbStream_WinterTundra'], ['Amb_BirdsMountain1'], ['Amb_BirdsMountain2', 'Amb_BirdsCrowSimple'], ['Amb_WindMountain1', 'Amb_WindCold1']),
    'ettenmoors': (['AmbStream_WinterTundra'], ['Amb_BirdsCrowSquak'], ['Amb_BirdsCrowSimple', 'Amb_BirdsCrowSquak'], ['Amb_WindCold1', 'Amb_CreatureHowl1']),
    'dale': (['AmbStream_EdorasGrasslands', 'AmbStream_Shire'], ['Amb_BirdsAmonHen1'], ['Amb_BirdsFalcon1', 'Amb_BirdsMountain1'], []),
    'fornost': (['AmbStream_DeadMarshes', 'AmbStream_LivingWorldCloudWind'], ['Amb_BirdsCrowMellow', 'Amb_BirdsOwl'], ['Amb_BirdsCrowSimple'], ['Amb_CreatureHowl1']),
    'harad': (['AmbStream_Desert1'], ['Amb_BirdsDesert1'], ['Amb_BirdsDesert1', 'Amb_BirdsBuzzard'], ['Amb_CritterDesert1', 'Amb_CritterDesert2', 'Amb_FlyBuzz1']),
    'rhun': (['AmbStream_Desert1', 'AmbStream_EdorasGrasslands'], ['Amb_BirdsDesert1'], ['Amb_BirdsFalcon2', 'Amb_BirdsBuzzard'], ['Amb_CritterDesert2']),
    'neutral': (['AmbStream_AmonHenForest1'], ['Amb_BirdsAmonHen1', 'Amb_BirdsAmonHen2', 'Amb_CreatureBird1'], ['Amb_BirdsFalcon2'], []),
}
DARK = {'mordor', 'isengard', 'ettenmoors', 'fornost', 'mirkwood'}
PLACE_SOUNDS = dict(
    settlement=['Amb_VillageWalla1Loop', 'Amb_VillageChickens', 'Amb_VillageStable', 'Amb_VillageBarrelMaker',
                'Amb_VillageStoneworker', 'Amb_Dog1Barks', 'Amb_Dog2Barks', 'Amb_Dog3Barks', 'Amb_HumanWalla1', 'Amb_HumanWalla2',
                'Amb_HumanWalla3', 'Amb_VillageCoals', 'Amb_VillageTavernLoop', 'Amb_VillageChurchBell'],
    camp=['Amb_Campfire1', 'Amb_CampFoley1', 'Amb_Torch1'],
    ruin=['Amb_ShutterWoodCreaksCracks1', 'Amb_DirtFall1'],
    battlefield=['Amb_CreaksMetal1', 'Amb_BirdsCrowWeird'],
    monument=['Amb_WindMT'],
)


def _region_pool(weights, index):
    pool = {}
    for region, share in weights.items():
        for name in REGION_SOUND.get(region, REGION_SOUND['neutral'])[index]:
            pool[name] = pool.get(name, 0.0) + share
    names = _installed(list(pool))
    return names, [pool[n] for n in names]


def _sample(mask, t, rng, count, spacing, taken):
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return []
    out = []
    for i in rng.sample(range(len(ys)), min(len(ys), count * 30)):
        p = (float(t.x[ys[i], xs[i]]), float(t.y[ys[i], xs[i]]))
        if all(math.dist(p, q) >= spacing for q in taken):
            out.append(p)
            taken.append(p)
            if len(out) >= count:
                break
    return out


def populate(m, t, weights, forest, places, mood, seed):
    """Place the map's sound bed, point sounds and perched crows. Returns a
    report dict."""
    rng = random.Random(seed + 1700)
    report = dict(stream=None, sounds=0, crows=0)
    ex, ey = t.extent
    inside = (t.x > 150) & (t.x < ex - 150) & (t.y > 150) & (t.y < ey - 150)
    area = ex * ey / (5000.0 * 5000.0)

    beds, bed_w = _region_pool(weights, 0)
    if beds:
        bed = rng.choices(beds, weights=bed_w)[0]
        reach = math.hypot(ex, ey) / 2
        add_object(m, bed, ex / 2, ey / 2, 0.0, layer='Ambience',
                   extra=[('objectSoundAmbientCustomized', 0, 1),
                          ('objectSoundAmbientMinRange', 2, float(round(reach * .95))),
                          ('objectSoundAmbientMaxRange', 2, float(round(reach * 1.05)))])
        report['stream'] = bed

    taken = []

    def put(names, points, layer='Ambience'):
        for x, y in points:
            add_object(m, rng.choice(names), x, y, 0.0, layer=layer)
            report['sounds'] += 1

    # Water: along each river and stream, round each lake.
    river_sounds = _installed(['Amb_WaterRiver1Loop'])
    creek_sounds = _installed(['Amb_WaterCreek1Loop', 'Amb_WaterCreek2Loop'])
    from companion.generation.terrain import resample
    for river in t.rivers:
        names = river_sounds if river['kind'] == 'river' else creek_sounds
        if not names:
            continue
        pts = [p for p in resample(river['line'], 480.0)
               if 0 < p[0] < ex and 0 < p[1] < ey and all(math.dist(p, q) > 300 for q in taken)]
        taken.extend(pts)
        put(names, pts)
    lake_sounds = _installed(['Amb_WaterLakeLight1', 'Amb_WaterSplashFish1'])
    for lake in t.lakes:
        lx, ly = lake['center']
        for k in range(max(2, int(lake['radius'] / 120))):
            a = k / max(2, int(lake['radius'] / 120)) * math.tau + rng.random()
            p = (lx + math.cos(a) * lake['radius'] * .8, ly + math.sin(a) * lake['radius'] * .8)
            if lake_sounds and 0 < p[0] < ex and 0 < p[1] < ey:      # (a great lake may run off the map)
                put(lake_sounds, [p])
                taken.append(p)

    # Water life (as Fords of Isen II has it: ripples in runs ~40 in from the bank, fish further out, ducks and
    # egrets on the bank itself) on rivers and lakes - the sea gets its breaking waves instead.
    report.update(_water_life(m, t, weights, rng, inside, taken))

    # Birds: over the woods, and a few over open ground.
    forest_birds, fw = _region_pool(weights, 1)
    open_birds, ow = _region_pool(weights, 2)
    if forest is not None and forest_birds:
        woods = inside & (forest > .55) & ~t.water
        for p in _sample(woods, t, rng, int(10 * area) + 4, 650, taken):
            add_object(m, rng.choices(forest_birds, weights=fw)[0], *p, 0.0, layer='Ambience')
            report['sounds'] += 1
        creak = _installed(['Amb_CreakTree1'])
        if creak:
            put(creak, _sample(inside & (forest > .75), t, rng, int(4 * area) + 1, 900, taken))
    if open_birds:
        meadow = inside & ~t.water & (t.slope < .3) & (t.start_dist > 700)
        if forest is not None:
            meadow &= forest < .3
        for p in _sample(meadow, t, rng, int(7 * area) + 3, 800, taken):
            add_object(m, rng.choices(open_birds, weights=ow)[0], *p, 0.0, layer='Ambience')
            report['sounds'] += 1

    # Cliffs and high ground: falling dirt, tumbling rock, wind.
    falls = _installed(['Amb_DirtFall1', 'Amb_RockTumbleMedium'])
    if falls:
        put(falls, _sample(inside & (t.slope > .8), t, rng, int(6 * area) + 1, 700, taken))
    extras, xw = _region_pool(weights, 3)
    if extras:
        high = inside & (t.z > np.percentile(t.z[inside], 85)) if inside.any() else inside
        for p in _sample(high, t, rng, int(5 * area) + 1, 900, taken):
            add_object(m, rng.choices(extras, weights=xw)[0], *p, 0.0, layer='Ambience')
            report['sounds'] += 1
    if mood == 'dusk':
        crickets = _installed(['Amb_CricketsBed1', 'Amb_CricketsBed2', 'Amb_CricketSingleChirps1'])
        if crickets:
            put(crickets, _sample(inside & ~t.water & (t.slope < .3), t, rng, int(5 * area) + 2, 900, taken))

    # Mordor smokes: from its heights, and one great plume off the highest (EA's Mount Doom has 62 of them; a few do).
    ash = weights.get('mordor', 0.0)
    if ash > .3 and inside.any():
        smokes, plume = _installed(['MordorSmoke']), _installed(['VolcanoSmoke'])
        heights = inside & ~t.water & (t.z > np.percentile(t.z[inside], 90)) & (t.start_dist > 1100)
        spots = _sample(heights, t, rng, int((3 + 5 * area) * ash) + 1, 850, []) if smokes else []
        top = max(spots, key=lambda p: t.z[t.cell(*p)]) if spots and plume and rng.random() < .5 else None
        for p in spots:
            add_object(m, plume[0] if p == top else rng.choice(smokes), *p, 0.0, layer='Ambience')
        report['smokes'] = len(spots)

    # Places: villages sound like villages, camps crackle, ruins creak.
    for kind, x, y in places:
        names = _installed(PLACE_SOUNDS.get(kind, []))
        if not names:
            continue
        for k in range(2 if kind == 'settlement' else 1):
            a = rng.random() * math.tau
            add_object(m, rng.choice(names), x + 60 * k * math.cos(a), y + 60 * k * math.sin(a), 0.0, layer='Ambience')
            report['sounds'] += 1

    # The village green: grass, flowers, hedges, fruit trees and a corn patch round each hamlet's houses (the
    # hamlets stood on bare ground - local/scratch/life/r33/hamlet.png)
    report['village_green'] = _village_green(m, t, weights, places, rng, inside)

    # Livestock: a pasture by each hamlet, the region's beasts grazing in a loose herd (a hamlet without animals
    # read as empty - owner 2026-12-02: life with a story).
    report['livestock'] = _livestock(m, t, weights, places, rng, inside)

    # No bones at a village's door: people clear those away (bones stood beside a hamlet - close33.png)
    homes = [(x, y) for kind, x, y in places if kind == 'settlement']
    if homes:
        grim = re.compile(r'bones|skeleton|skull|corpse|carcass|cocoon', re.I)
        objs = m.objects()
        keep = [o for o in objs if not (grim.search(o.get('template') or '')
                                         and min(math.dist((o['x'], o['y']), h) for h in homes) < 450)]
        if len(keep) < len(objs):
            m.set_objects(keep)
            report['bones_cleared'] = len(objs) - len(keep)

    # Perched crows: over battlefields and ruins, and through dark country.
    crow = _installed(['Crow'])   # what the stock maps place (Weather Hills: 17)
    if crow:
        dark = sum(w for r, w in weights.items() if r in DARK)
        spots = [(x, y) for kind, x, y in places if kind in ('battlefield', 'ruin')]
        n = int(len(spots) * 3 + dark * 10 * area)
        pts = []
        for x, y in spots:
            for _ in range(3):
                a, d = rng.random() * math.tau, rng.uniform(60, 220)
                pts.append((x + d * math.cos(a), y + d * math.sin(a)))
        pts += _sample(inside & ~t.water & (t.start_dist > 900), t, rng, max(0, n - len(pts)), 500, [])
        for x, y in pts[:n]:
            if 0 < x < ex and 0 < y < ey and not t.water[t.cell(x, y)]:
                add_object(m, crow[0], x, y, rng.random() * math.tau, layer='Wildlife')
                report['crows'] += 1
    return report




GREEN = {     # what grows round a village, by region: grass, flowers, hedges, trees, corn (None: no corn)
    'shire': (['PTGrass08', 'OptGrass01', 'Grass01'], ['PTFlower06', 'PTFlower10', 'PTFlower08', 'PTFlower13'],
              ['ShrubShireHedge01', 'ShrubShireHedge02', 'ShrubShireHedge03'], ['PTree11_Small', 'TreeDiospyros', 'PTree14_Life'], 'CornStalk'),
    'gondor': (['PTGrass08', 'OptGrass05', 'Grass01'], ['PTFlower11', 'PTFlower07', 'PTFlower10'], [],
               ['TreeDiospyros', 'PTree11_Small'], 'CornStalk'),
    'rohan': (['PTGrass12', 'PTGrass16', 'OptGrass01'], ['PTFlower06', 'PTFlower08'], [], ['PTree11_Small'], 'CornStalk'),
    'dale': (['PTGrass08', 'OptGrass01'], ['PTFlower06', 'PTFlower13'], [], ['PTree11_Small', 'PTree16_Tiny'], 'CornStalk'),
    'fornost': (['PTGrass12', 'OptGrass01'], ['PTFlower07'], [], ['PTree16_Tiny'], None),
    'lothlorien': (['PTGrass08', 'OptGrass05'], ['PTFlower10', 'PTFlower11', 'PTFlower13'], [], ['PTree14_Life'], None),
    'harad': (['OptFieldBush02', 'OptFieldBush03'], [], [], ['PTree16_Tiny'], None),
    'rhun': (['OptFieldBush02', 'PTGrass16'], [], [], ['PTree16_Tiny'], 'CornStalk'),
    'neutral': (['PTGrass08', 'OptGrass01'], ['PTFlower06', 'PTFlower08'], [], ['PTree11_Small'], 'CornStalk'),
}
SHRUB_CAP_ALL, TREE_CAP_ALL = 1950, 1150       # the engine draws at most 2,000 SHRUB- and 1,200 TREE-kind objects
_KIND = {}


def _kind_of(name):
    """'shrub', 'tree' or '' from the template's KindOf (its parent's if it has none)."""
    if name in _KIND:
        return _KIND[name]
    from companion.biomes.ecology import _assets
    T = _assets().templates
    out, key = '', name.lower()
    for _ in range(4):
        e = T.get(key)
        if not e:
            break
        k = re.search(r'^\s*KindOf\s*=\s*(.*)$', e.get('body') or '', re.M)
        if k:
            words = k.group(1).split(';')[0].split()
            out = 'shrub' if 'SHRUBBERY' in words else 'tree' if 'TREE' in words else ''
            break
        key = (e.get('parent') or '').lower()
    _KIND[name] = out
    return out


def _village_green(m, t, weights, places, rng, inside):
    homes = [(x, y) for kind, x, y in places if kind == 'settlement']
    if not homes:
        return 0
    from companion.generation.terrain import CORRIDOR_HALF
    region = max(weights, key=weights.get) if weights else 'neutral'
    grass, flowers, hedges, trees, corn = GREEN.get(region, GREEN['neutral'] if region not in DARK else
                                                    (['PTGrass16'], [], [], [], None))
    grass, flowers, hedges, trees = _installed(grass), _installed(flowers), _installed(hedges), _installed(trees)
    corn = (_installed([corn]) or [None])[0] if corn else None
    objs = m.objects()
    shrubs = sum(1 for o in objs if _kind_of(o['template']) == 'shrub')
    treecount = sum(1 for o in objs if _kind_of(o['template']) == 'tree')
    budget_s = max(0, SHRUB_CAP_ALL - shrubs)
    budget_t = max(0, TREE_CAP_ALL - treecount)
    ok = inside & ~t.water & (t.slope < .25) & (t.start_dist > 700) & (t.corridor_dist > CORRIDOR_HALF + 10)
    ok &= t.track < .35                              # off the paths into the village (as the woods keep off them)
    if getattr(t, 'paint_track', None) is not None:
        ok &= t.paint_track < .5                     # nor on the drawn road
    occupied = asset_rules.Occupied(objs)            # never inside a house, a wall or a scene's building
    placed = 0
    for hx, hy in homes:
        near = [(o['x'], o['y']) for o in objs if abs(o['x'] - hx) < 420 and abs(o['y'] - hy) < 420]

        def free(x, y, gap):
            r, c = t.cell(x, y)
            return (0 <= r < ok.shape[0] and 0 <= c < ok.shape[1] and ok[r, c]
                    and all(math.dist((x, y), q) > gap for q in near) and (x, y) not in occupied)

        def put(name, x, y):
            nonlocal placed
            add_object(m, name, x, y, rng.random() * math.tau, layer='VillageGreen')
            near.append((x, y))
            placed += 1
        share_s = 120                              # grass and flowers per village (most aren't SHRUB-kind: no cap)
        n_s = 0
        for _ in range(share_s * 3):               # clumps of grass, flowers here and there
            if n_s >= share_s:
                break
            a_, d_ = rng.random() * math.tau, rng.uniform(50, 380)
            x, y = hx + d_ * math.cos(a_), hy + d_ * math.sin(a_)
            if not free(x, y, 22):
                continue
            pool = flowers if (flowers and rng.random() < .35) else grass
            if not pool:
                break
            name = rng.choice(pool)
            capped = _kind_of(name) == 'shrub'
            for k in range(rng.randint(2, 4)):
                if n_s >= share_s or (capped and budget_s <= 0):
                    break
                px, py = x + rng.gauss(0, 14), y + rng.gauss(0, 14)
                r_, c_ = t.cell(px, py)
                if not (0 <= r_ < ok.shape[0] and 0 <= c_ < ok.shape[1] and ok[r_, c_]) or (px, py) in occupied:
                    continue                       # each tuft on good ground, not only the clump's middle
                put(name, px, py)
                n_s += 1
                if capped:
                    budget_s -= 1
        if hedges and budget_s > 20:               # a hedge row along one side of the village
            a_ = rng.random() * math.tau
            x0, y0 = hx + 260 * math.cos(a_), hy + 260 * math.sin(a_)
            run = a_ + math.pi / 2
            for k in range(-5, 6):
                px, py = x0 + k * 26 * math.cos(run), y0 + k * 26 * math.sin(run)
                if free(px, py, 18):
                    add_object(m, rng.choice(hedges), px, py, run, layer='VillageGreen')
                    near.append((px, py))
                    placed += 1
                    budget_s -= 1
        if trees and budget_t > 4:                 # fruit and shade trees
            for _ in range(rng.randint(2, 5)):
                a_, d_ = rng.random() * math.tau, rng.uniform(90, 330)
                x, y = hx + d_ * math.cos(a_), hy + d_ * math.sin(a_)
                if free(x, y, 40):
                    put(rng.choice(trees), x, y)
                    budget_t -= 1
        if corn and budget_s > 30 and rng.random() < .7:   # a corn patch in rows
            for _ in range(10):
                a_, d_ = rng.random() * math.tau, rng.uniform(180, 340)
                cx, cy = hx + d_ * math.cos(a_), hy + d_ * math.sin(a_)
                row = rng.random() * math.pi
                cells = [(cx + i * 20 * math.cos(row) - j * 20 * math.sin(row),
                          cy + i * 20 * math.sin(row) + j * 20 * math.cos(row)) for i in range(-3, 4) for j in range(-2, 3)]
                if all(free(x, y, 14) for x, y in cells):
                    for x, y in cells:
                        add_object(m, corn, x + rng.gauss(0, 2), y + rng.gauss(0, 2), row, layer='VillageGreen')
                        near.append((x, y))
                        placed += 1
                    budget_s -= len(cells)
                    break
    return placed

LIVESTOCK = {           # what a hamlet keeps, by region: [(template, weight, herd size range)]
    'shire': [('Sheep', 3, (3, 7)), ('Pig', 1.5, (2, 4)), ('Chicken', 2, (3, 6)), ('Cow', 1.5, (2, 4))],
    'rohan': [('HorseGrazing2', 3, (2, 5)), ('Sheep', 2, (3, 6)), ('Goat', 1, (2, 4))],
    'gondor': [('Cow', 2, (2, 5)), ('Sheep', 2, (3, 6)), ('Pig', 1, (2, 4)), ('Chicken', 1.5, (3, 5))],
    'dale': [('Goat', 2, (2, 5)), ('Pig', 1.5, (2, 4)), ('Chicken', 1.5, (3, 5))],
    'fornost': [('Sheep', 2, (3, 6)), ('Cow', 1, (2, 4))],
    'harad': [('Goat', 3, (3, 6)), ('HorseGrazing2', 1, (2, 3))], 'rhun': [('Goat', 2, (3, 6)), ('HorseGrazing2', 2, (2, 4))],
    'erebor': [('Goat', 3, (3, 6))], 'moria': [('Goat', 2, (2, 4))], 'lothlorien': [('HorseGrazing2', 1, (2, 3))],
    'fangorn': [('Sheep', 1, (2, 4))], 'ettenmoors': [('Goat', 1, (2, 4))],
    'mordor': [('Pig', 1, (2, 4))], 'isengard': [('Pig', 1, (2, 3))], 'mirkwood': [('Pig', .5, (2, 3))],
    'neutral': [('Sheep', 2, (3, 6)), ('Cow', 1, (2, 4)), ('Chicken', 1, (3, 5))],
}


# A herd is of one kind but not one model: each beast drawn from its kind's variants (owner 2026-12-02: "why do all the
# horses look the same?" - one template for the whole herd), each facing its own way, a little bigger or smaller.
FAMILY = {
    'HorseGrazing2': ['HorseGrazing', 'HorseGrazing1', 'HorseGrazing2', 'HorseGrazing3', 'HorseGrazing4'],
    'Goat': ['GoatMale', 'GoatFemale', 'Goat'], 'Sheep': ['Sheep', 'Sheep_Replacement'], 'Cow': ['Cow', 'Cow_Replacement'],
    'Chicken': ['Chicken', 'Chicken_Replacement'], 'DeerFemale': ['DeerFemale', 'DeerFemale', 'DeerMale'],
    'DeerMale': ['DeerMale', 'DeerFemale', 'DeerFemale'], 'ElkFemale': ['ElkFemale', 'ElkFemale', 'ElkMale'],
    'ElkMale': ['ElkMale', 'ElkFemale'], 'Egret': ['Egret', 'EgretB'], 'EgretB': ['Egret', 'EgretB'],
}


def member(rng, name):
    """One beast of `name`'s kind: a variant model, as installed."""
    pool = _installed(FAMILY.get(name, [name])) or [name]
    return rng.choice(pool)


def beast(m, rng, name, x, y, face, layer):
    """Place one animal: its own variant, its own heading (loosely the herd's), a size of its own."""
    scale = rng.uniform(.92, 1.08)
    add_object(m, member(rng, name), x, y, face + rng.uniform(-1.6, 1.6), layer=layer,
               extra=[('objectPrototypeScale', 2, float(round(scale, 3)))])


def _livestock(m, t, weights, places, rng, inside):
    """A loose herd on open, level ground 120-380 from each hamlet, kept off water, roads and bases."""
    pool = {}
    for region, share in weights.items():
        for name, w, herd in LIVESTOCK.get(region, LIVESTOCK['neutral']):
            k = (name, herd)
            pool[k] = pool.get(k, 0.0) + share * w
    keys = [k for k in pool if _installed([k[0]])]
    if not keys:
        return 0
    from companion.generation.terrain import CORRIDOR_HALF
    ok = inside & ~t.water & (t.slope < .2) & (t.start_dist > 900) & (t.corridor_dist > CORRIDOR_HALF + 40)
    ok &= t.track < .35                              # a pasture beside the path, not on it
    if getattr(t, 'paint_track', None) is not None:
        ok &= t.paint_track < .5                     # nor on the drawn road
    occupied = asset_rules.Occupied(m.objects(), margin=12.0)     # no beast standing in a house
    placed = 0
    for kind, x, y in places:
        if kind != 'settlement':
            continue
        for _ in range(rng.choice((1, 1, 2))):            # one pasture, now and then two
            name, herd = rng.choices(keys, weights=[pool[k] for k in keys])[0]
            for _try in range(12):
                a_, d_ = rng.random() * math.tau, rng.uniform(120, 380)
                cx, cy = x + d_ * math.cos(a_), y + d_ * math.sin(a_)
                r, c = t.cell(cx, cy)
                if 0 <= r < ok.shape[0] and 0 <= c < ok.shape[1] and ok[r, c]:
                    break
            else:
                continue
            face = rng.random() * math.tau
            for _k in range(rng.randint(*herd)):
                px, py = cx + rng.gauss(0, 45), cy + rng.gauss(0, 45)
                r, c = t.cell(px, py)
                if 0 <= r < ok.shape[0] and 0 <= c < ok.shape[1] and ok[r, c] and (px, py) not in occupied:
                    beast(m, rng, name, px, py, face, 'Livestock')
                    placed += 1
    return placed


SHORE_BIRDS = {        # who stands on the bank, by region (none in the snow or the black lands)
    'shire': ['Duck', 'Egret'], 'gondor': ['Egret', 'EgretB', 'Duck'], 'rohan': ['Duck', 'Egret'],
    'dale': ['Duck', 'Egret'], 'lothlorien': ['Egret', 'EgretB'], 'fangorn': ['Duck'], 'mirkwood': ['Duck'],
    'harad': ['Egret', 'EgretB'], 'rhun': ['Egret'], 'fornost': ['Duck'], 'neutral': ['Duck', 'Egret'],
}


def _water_life(m, t, weights, rng, inside, taken):
    """Ripples, fish, shore birds on rivers and lakes; breaking waves along the sea. Returns counts."""
    from companion.generation.terrain import distance_to, CELL
    from mapworkshop.mapkit.earth import fbm
    out = dict(ripples=0, fish=0, shore_birds=0, waves=0)
    if t.water is None or not t.water.any():
        return out
    sea = getattr(t, 'sea', None)
    fresh = t.water & ~sea if sea is not None else t.water
    into = distance_to(~t.water) * CELL            # how far into the water
    onto = distance_to(t.water) * CELL             # how far onto the land
    if fresh.any():
        # ripples: runs along about half the banks (noise picks the stretches), 25-60 in from the bank
        runs = fbm(t.x, t.y, scale=rng.uniform(220, 380), seed=rng.randrange(1 << 20), octaves=2) > -.05
        band = fresh & inside & (into > 25) & (into < 60) & runs
        names = _installed(['WaterRippleSpawn'])
        if names and band.any():
            n = int(min(160, band.sum() / 18))
            for p in _sample(band, t, rng, n, 30, []):
                add_object(m, names[0], *p, 0.0, layer='WaterLife')
                out['ripples'] += 1
        fish = _installed(['Fish'])
        deep = fresh & inside & (into > 65)
        if fish and deep.any():
            n = int(np.clip(deep.sum() / 900, 1, 18))
            for p in _sample(deep, t, rng, n, 260, []):
                add_object(m, fish[0], *p, rng.random() * math.tau, layer='WaterLife')
                out['fish'] += 1
        pool = {}
        for region, share in weights.items():
            for name in SHORE_BIRDS.get(region, []):
                pool[name] = pool.get(name, 0.0) + share
        birds = _installed(list(pool))
        bank = inside & ~t.water & (onto > 4) & (onto < 40) & (t.slope < .35) & (t.start_dist > 900)
        near_fresh = distance_to(fresh) * CELL < 40
        bank &= near_fresh
        if birds and bank.any():
            n = int(np.clip(bank.sum() / 500, 2, 16))
            for x, y in _sample(bank, t, rng, n, 350, []):
                kind = rng.choices(birds, weights=[pool[b] for b in birds])[0]
                for k in range(rng.randint(1, 3)):
                    a_, d_ = rng.random() * math.tau, rng.uniform(0, 30)
                    beast(m, rng, kind, x + d_ * math.cos(a_), y + d_ * math.sin(a_), rng.random() * math.tau,
                          'Wildlife')
                    out['shore_birds'] += 1
    if sea is not None and sea.any():
        waves = _installed(['Amb_OceanWaves1'])
        coast = inside & ~t.water & (onto < 40) & (distance_to(sea) * CELL < 40)
        if waves and coast.any():
            n = int(np.clip(coast.sum() / 700, 2, 14))
            for p in _sample(coast, t, rng, n, 650, taken):
                add_object(m, waves[0], *p, 0.0, layer='Ambience')
                out['waves'] += 1
        gulls = _installed(['Amb_BirdsBeach'])
        if gulls and coast.any():
            for p in _sample(coast, t, rng, max(1, n // 2), 900, []):
                add_object(m, gulls[0], *p, 0.0, layer='Ambience')
    return out


def cave_bed(m, t, name):
    """The one map-wide sound bed of an underground map."""
    if not _installed([name]):
        return
    ex, ey = t.extent
    reach = math.hypot(ex, ey) / 2
    add_object(m, name, ex / 2, ey / 2, 0.0, layer='Ambience',
               extra=[('objectSoundAmbientCustomized', 0, 1),
                      ('objectSoundAmbientMinRange', 2, float(round(reach * .95))),
                      ('objectSoundAmbientMaxRange', 2, float(round(reach * 1.05)))])
