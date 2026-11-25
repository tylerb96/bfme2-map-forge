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

import numpy as np

from mapworkshop.mapkit.blank import add_object

from companion.biomes.ecology import _installed

# Region -> (stream beds by weight, forest birds, open-ground birds, extras)
REGION_SOUND = {
    'shire': (['AmbStream_Shire'], ['Amb_BirdsAmonHen1', 'Amb_BirdsAmonHen2'], ['Amb_BirdsIthilien1Loop', 'Amb_BirdsIthilien2Loop'], ['Amb_CricketsBed1']),
    'rohan': (['AmbStream_PlainsOfRohan', 'AmbStream_EdorasGrasslands'], ['Amb_BirdsAmonHen2'], ['Amb_BirdsFalcon1', 'Amb_BirdsFalcon2', 'Amb_BirdsBuzzard'], ['Amb_WindMT']),
    'gondor': (['AmbStream_IthilienForest', 'AmbStream_Osgiliath'], ['Amb_BirdsIthilien1Loop', 'Amb_BirdsIthilien2Loop'], ['Amb_BirdsFalcon2'], []),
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
    'neutral': (['AmbStream_AmonHenForest1'], ['Amb_BirdsAmonHen1', 'Amb_BirdsAmonHen2'], ['Amb_BirdsFalcon2'], []),
}
DARK = {'mordor', 'isengard', 'ettenmoors', 'fornost', 'mirkwood'}
PLACE_SOUNDS = dict(
    settlement=['Amb_VillageWalla1Loop', 'Amb_VillageChickens', 'Amb_VillageStable', 'Amb_VillageBarrelMaker',
                'Amb_VillageStoneworker', 'Amb_Dog1Barks', 'Amb_Dog2Barks'],
    camp=['Amb_Campfire1', 'Amb_CampFoley1'],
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
            if lake_sounds:
                put(lake_sounds, [p])
                taken.append(p)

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

    # Places: villages sound like villages, camps crackle, ruins creak.
    for kind, x, y in places:
        names = _installed(PLACE_SOUNDS.get(kind, []))
        if not names:
            continue
        for k in range(2 if kind == 'settlement' else 1):
            a = rng.random() * math.tau
            add_object(m, rng.choice(names), x + 60 * k * math.cos(a), y + 60 * k * math.sin(a), 0.0, layer='Ambience')
            report['sounds'] += 1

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
