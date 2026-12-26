"""Man-made and storied features: hamlets with fields, camps, ruins,
monuments, old battlefields, and the roads and trails that tie them in.

These are what make an official map read as a *place*: a hobbit hamlet by
the stream, a Rohirrim encampment by the road, broken Osgiliath stonework on
a hill shoulder, orc camps ringed with spiked barricades, footpaths worn
from the main road to each of them. Every kit below is built only from
templates the stock maps actually place for that region (render catalog
`placed` counts), validated against the install at run time.

How likely each feature is, and how many appear, is seeded from:
- the regions under the sampled point (each region's own rates, blended by
  its share - a Shire/Old Forest border gets fewer hamlets than the heart
  of the Shire);
- the mix itself: where a free-people region meets Mordor or Isengard, old
  battlefields become likely and peaceful hamlets less so;
- map size and player count (more ground, more features);
- the user's settlement/ruin sliders and road mode;
- the seed, so the same inputs always give the same map.

Placement is driven by the land: hamlets on level ground near a road and,
if possible, near water, with ploughed plots outside the fences; ruins on
hill shoulders with a view; camps beside a road; monuments at junctions and
on rises. Nothing goes on start plateaus, farm-marker pads, objectives or
the travel corridors themselves, and every feature stays away from bases.
"""
import math
import re
import random

import numpy as np

from companion.biomes import asset_rules
from companion.biomes.ecology import _installed
from companion.generation import battles, camps, monuments, ruins
from companion.generation import terrain as terrain_module
from companion.generation.terrain import CELL, START_FLAT, astar, chaikin, resample, smoothstep

_COMMON_CLUTTER = ['Barrel', 'Barrel02', 'TimberPile01', 'LogBlock01', 'Table01', 'Bench02', 'Stool01', 'CropBundle',
                   'PMClotheLine01', 'WineVat', 'Cart01', 'Cart02']
# (Every piece in these lists was photographed beside its name, 2026-12-24: the game's names mislead. CampOnly01 and
# CampOnly02 are torches - camps made of them had no tents - and GondorAmonHenR1/R2, once Gondor houses, are boulders.)
KITS = {
    'shire': dict(
        settlement=dict(houses=['ShireGeneric05', 'ShireGeneric06', 'ShireGeneric02', 'ShireGeneric03', 'ShireGeneric01',
                                'ShireGeneric04', 'CBHobbitBldg01', 'CBHobbitBldg02'],
                        fences=['ShireFence01', 'ShireFence01', 'ShireFence03', 'ShireFence02'],
                        clutter=['ShireFood01', 'ShireFood02', 'ShireParty01', 'Shiresign01'] + _COMMON_CLUTTER,
                        animals=['Sheep', 'Pig', 'Chicken', 'Cow'], fire=['FirePit'], mill='ShireMill', fields=True),
        rates=dict(settlement=1.6, camp=.2, ruin=.3, monument=.1, battlefield=0.0),
        camp=camps.LOOKS['shire'],
        ruin=dict(main=['HarlindonRuin07', 'HarlindonRuin03', 'HarlindonRuin08', 'HarlindonRuin02'],
                  rubble=['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11', 'HarlindonRuin12']),
        monument=['Monument03', 'Monument01'], road='DirtRoadTracks3', trail='Footprints'),
    'rohan': dict(
        settlement=dict(houses=['RohanHouse03', 'RohanHouse02', 'RohanHouse01', 'RohanHouse04', 'RohanHouse05'],
                        fences=['ShireFence01', 'ShireFence02'], clutter=['Haystack', 'Cart01', 'Cart02', 'Barrel', 'TimberPile01',
                                                                         'CropBundle', 'FeedingTroughs', 'WineVat'],
                        animals=['HorseGrazing2', 'Sheep', 'Cow', 'Chicken'], fire=['FirePit'], fields=True),
        rates=dict(settlement=.9, camp=.8, ruin=.35, monument=.15, battlefield=.25),
        camp=camps.LOOKS['rohan'],
        ruin=dict(main=['OsgiliathRuin01', 'OsgiliathRuin09', 'OsgiliathRuin11'], rubble=['OsgiliathRubble02', 'OsgiliathRubble01']),
        monument=['OsgiliathStatue01', 'Monument02', 'Statue01'], road='DirtRoadTracks3', trail='FtPrintGrass02'),
    'gondor': dict(
        settlement=dict(houses=['GondorBuildingGenericNew01', 'GondorBuildingGenericNew03', 'GondorBuildingGenericNew06',
                                'GondorBuildingGenericNew07', 'GondorBuildingGenericNew02', 'GondorBuildingGenericNew04',
                                'GondorBuildingGenericNew05', 'GondorBuildingGenericNew08'],
                        fences=['ShireFence01', 'ShireFence03'], clutter=['IthilienSupplies01', 'IthilienSupplies02',
                                                                          'IthilienSupplies05'] + _COMMON_CLUTTER,
                        animals=['Cow', 'Chicken', 'Sheep'], fire=['FirePit'], fields=True),
        rates=dict(settlement=.9, camp=.4, ruin=1.0, monument=.5, battlefield=.35),
        camp=camps.LOOKS['gondor'],
        ruin=dict(main=['OsgiliathRuin01', 'OsgiliathRuin09', 'OsgiliathRuin11', 'OsgiliathRuin15',
                        'OsgiliathRuin19', 'OsgiliathRuin20', 'OsgiliathRuin24'],
                  rubble=['OsgiliathRubble02', 'OsgiliathRubble01', 'OsgiliathRubble04', 'OsgiliathRuin22', 'OsgiliathRuin03',
                          'OsgiliathPillar01']),
        monument=['OsgiliathStatue01', 'OsgiliathStatue02', 'OsgiliathStatue03', 'OsgiliathStatue04', 'Monument01', 'Statue02'],
        battle=['PelennorFieldsBattleDebris01', 'PelennorFieldsBattleDebris03', 'PelennorFieldsBattleDebris04',
                'PelennorFieldsBattleDebris10', 'GondorianCorpse01', 'CatapultWreck01', 'CartWreck', 'Skeleton'],
        road='HarlindonRoad01', trail='FtprintsDrk'),
    'lothlorien': dict(
        settlement=dict(houses=['ElvenCivilianFarm01', 'ElvenCivilianFarm03', 'ElvenCivilianFarm05', 'ElvenCivilianFarm02', 'ElvenCivilianFarm04'],
                        fences=[], clutter=['LothlorienStatue02'], animals=['DeerFemale', 'DeerMale'], fire=[], fields=False),
        rates=dict(settlement=.5, camp=0.0, ruin=.8, monument=1.4, battlefield=0.0),
        ruin=dict(main=['HarlindonRuin07', 'HarlindonRuin03', 'HarlindonRuin04', 'HarlindonRuin15'],
                  rubble=['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11', 'HarlindonRuin12']),
        monument=['LothlorienStatue01', 'LothlorienStatue02'], road='HarlindonRoad01', trail='FtPrintGrass02'),
    'mirkwood': dict(
        settlement=dict(houses=['WildmenBuildingHouse', 'WildmenBuildingHouse2'], fences=['VineBarricade01', 'VineBarricade02'],
                        clutter=['TimberPile01', 'TimberPile02', 'TimberPile03', 'LogBlock01', 'Barrel', 'Beams'],
                        animals=['Pig', 'Chicken'], fire=['FireCampfire'], fields=False),
        rates=dict(settlement=.6, camp=.15, ruin=.35, monument=.1, battlefield=0.0),
        camp=camps.LOOKS['mirkwood'],
        ruin=dict(main=['HarlindonRuin08', 'HarlindonRuin02', 'HarlindonRuin14'], rubble=['HarlindonRuin09', 'HarlindonRuin10']),
        monument=['DolGoldurStatue', 'Statue03', 'Cocooned02', 'Cocooned03'], trail='FtprintsDrk', road=None),
    'fangorn': dict(
        rates=dict(settlement=0.0, camp=.05, ruin=.3, monument=.15, battlefield=0.0),
        camp=camps.LOOKS['fangorn'],
        ruin=dict(main=['HarlindonRuin08', 'HarlindonRuin02', 'HarlindonRuin14'], rubble=['HarlindonRuin09', 'HarlindonRuin11']),
        monument=['FangornTrollCave'], trail='FtPrintDrkGr01', road=None),
    'isengard': dict(
        rates=dict(settlement=0.0, camp=1.3, ruin=.3, monument=0.0, battlefield=.5),
        camp=camps.LOOKS['isengard'],
        ruin=dict(main=['OsgiliathRuin09', 'OsgiliathRuin11'], rubble=['OsgiliathRubble02', 'CartWreck']),
        battle=['CartWreck', 'BrokenFurniture', 'CartPiece', 'Skeleton', 'CatapultWreck01', 'BrokenDoor'],
        road='GravelRoad4', trail='FtprintsDrk'),
    'mordor': dict(
        rates=dict(settlement=0.0, camp=1.1, ruin=.8, monument=.2, battlefield=.6),
        camp=camps.LOOKS['mordor'],
        ruin=dict(main=['MMBMMRuin1', 'MMBMMRuin4', 'MMBMMRuin3', 'MMBMMRuin8', 'MMBMMRuin5'],
                  rubble=['MinasMorgulRubble01', 'MinasMorgulRubble02']),
        monument=['MBMMStatue1', 'DolGoldurStatue'], battle=['Skeleton', 'CartWreck', 'CatapultWreck01', 'BrokenDoor', 'DragonBones'],
        road='GravelRoad4', trail='FtprintsDrk'),
    'moria': dict(
        settlement=dict(houses=['DwarvenBuilding03P', 'DwarvenBuilding01P', 'DwarvenBuilding02P'],   # (without the P: the same houses in ruins)
                        fences=[],
                        clutter=['EreborCart01', 'EreborCart03', 'Barrel', 'TimberPile01'], animals=[], fire=['FirePit'], fields=False),
        rates=dict(settlement=.25, camp=.2, ruin=1.4, monument=.5, battlefield=.2),
        camp=camps.LOOKS['moria'],
        ruin=dict(main=['DwarvishRuinSnow02', 'DwarvishRuinSnow03', 'DwarvishRuinSnow04', 'DwarvishRuinSnow01',
                        'DwarvenBuilding01', 'DwarvenBuilding03'],
                  rubble=['DwarvishRuinSnow05', 'DwarvishRuinSnow07', 'DwarvishRuinSnow06']),
        monument=['SnowyStatue01', 'SnowyStatue02', 'SnowyStatue03'],
        battle=['MoriaSkeletonA', 'MoriaSkeletonB', 'MoriaSkeletonC', 'Skeleton', 'CartWreck'],
        road='GravelRoad4', trail='EttenmoorsSnowyFootprints'),
    'harad': dict(
        settlement=dict(houses=['HaradBuildingFarm', 'HaradBuildingArmyK', 'HaradBuildingBarrack2', 'HaradBuildingChurch', 'HaradBuildingWatch',
                                'Easterling_House_01', 'Easterling_House_02'], fences=[],
                        clutter=['Barrel', 'Cart01', 'WineVat', 'Easterling_Rack1'], animals=['Chicken'], fire=['FirePit'],
                        fields=False),
        rates=dict(settlement=.5, camp=.7, ruin=.4, monument=.2, battlefield=.3),
        camp=camps.LOOKS['harad'],
        ruin=dict(main=['OsgiliathRuin09', 'OsgiliathRuin11'], rubble=['OsgiliathRubble02', 'OsgiliathRuin22']),
        monument=['Monument01', 'Monument02', 'Monument03', 'Urn01'], battle=['Skeleton', 'DragonBones', 'CartWreck'], road=None, trail='Footprints'),
    'rhun': dict(
        settlement=dict(houses=['Easterling_House_01', 'Easterling_House_02', 'Easterling_WindMill'], fences=[],
                        clutter=['Easterling_Rack1', 'Easterling_Rack2', 'Barrel', 'Cart01'], animals=['HorseGrazing2', 'Chicken'],
                        fire=['FirePit'], fields=True),
        rates=dict(settlement=.7, camp=.9, ruin=.3, monument=.3, battlefield=.3),
        camp=camps.LOOKS['rhun'],
        ruin=dict(main=['OsgiliathRuin09', 'OsgiliathRuin11'], rubble=['OsgiliathRubble02']),
        monument=['Monument02', 'Monument03', 'Statue03', 'Easterling_Banner2'], battle=['Skeleton', 'CartWreck', 'CatapultWreck01'], road=None, trail='Footprints'),
    'fornost': dict(
        settlement=dict(houses=['LBhouses_01', 'LBhouses_06', 'LBhouses_03'], fences=['ShireFence01', 'ShireFence03'],
                        clutter=_COMMON_CLUTTER, animals=['Sheep', 'Cow'], fire=['FirePit'], fields=True),
        rates=dict(settlement=.35, camp=.3, ruin=1.5, monument=.8, battlefield=.5),
        camp=camps.LOOKS['fornost'],
        ruin=dict(main=['HarlindonRuin07', 'HarlindonRuin03', 'HarlindonRuin04', 'HarlindonRuin15'],
                  rubble=['FornostBrokenStatue1', 'FornostBrokenStatue2', 'HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11']),
        monument=['FornostBrokenStatue3', 'FornostBrokenStatue1', 'Monument01', 'Statue02'],
        battle=['Skeleton', 'CartWreck', 'BrokenFurniture', 'CatapultWreck01'], road='HarlindonRoad01', trail='FtprintsDrk02'),
    'erebor': dict(
        settlement=dict(houses=['DwarvenBuilding01P', 'DwarvenBuilding02P', 'DwarvenBuilding03P'], fences=[],
                        clutter=['EreborCart01', 'EreborCart03', 'Barrel', 'TimberPile01'],
                        animals=['Pig'], fire=['EreborBBQ01', 'FirePit'], fields=False),
        rates=dict(settlement=.6, camp=.3, ruin=.8, monument=.5, battlefield=.4),
        camp=camps.LOOKS['erebor'],
        ruin=dict(main=['DwarvishRuinSnow02', 'DwarvishRuinSnow03', 'DwarvishRuinSnow04', 'DwarvenBuilding01',
                        'DwarvenBuilding03'],
                  rubble=['DwarvishRuinSnow05', 'DwarvishRuinSnow07', 'DwarvishRuinSnow06']),
        monument=['SnowyStatue01', 'SnowyStatue02'], battle=['Skeleton', 'DragonBones', 'CartWreck'],
        road='GravelRoad4', trail='Footprints'),   # (DirtRoad10 is chalk white on northern grass)
    'dale': dict(
        settlement=dict(houses=['DaleBuilding04', 'DaleBuilding02', 'DaleBuilding08', 'DaleBuilding05', 'DaleBuilding07', 'DaleBuilding01', 'DaleBuilding03'],
                        fences=['ShireFence01'], clutter=['Daleprops1', 'Daleprops2', 'Daleprops3', 'Daleprops4', 'Barrel',
                                                         'Celduin_Barrel01', 'Celduin_FishNet01', 'Celduin_LobTrap01', 'Cart01'],
                        animals=['Chicken', 'Duck', 'Pig'], fire=['FirePit'], fields=True),
        rates=dict(settlement=1.5, camp=.3, ruin=.4, monument=.4, battlefield=.2),
        camp=camps.LOOKS['dale'],
        ruin=dict(main=['OsgiliathRuin01', 'OsgiliathRuin15'], rubble=['OsgiliathRubble02']),
        monument=['DaleFountain', 'Monument02', 'Statue01'], road='DirtRoadTracks3', trail='Footprints'),
    'ettenmoors': dict(
        rates=dict(settlement=0.0, camp=.6, ruin=.6, monument=.5, battlefield=.2),
        camp=camps.LOOKS['ettenmoors'],
        ruin=dict(main=['ElvenRuinSnowy01', 'ElvenRuinSnowy02', 'ElvenRuinSnowy03'], rubble=['DwarvishRuinSnow05', 'DwarvishRuinSnow07']),
        monument=['GiantSkull01', 'GiantSkull02', 'SnowyStatue03'], battle=['Skeleton', 'GiantSkull02', 'CartWreck'],
        road=None, trail='EttenmoorsSnowyFootprints'),
    'neutral': dict(
        settlement=dict(houses=['LBhouses_01', 'LBhouses_09', 'LBhouses_06', 'LBhouses_03', 'LBhouses_02', 'LBhouses_10'],
                        fences=['ShireFence01', 'ShireFence03'], clutter=_COMMON_CLUTTER, animals=['Sheep', 'Cow', 'Chicken', 'Pig'],
                        fire=['FirePit'], fields=True),
        rates=dict(settlement=.7, camp=.35, ruin=.6, monument=.25, battlefield=.15),
        camp=camps.LOOKS['neutral'],
        ruin=dict(main=['OsgiliathRuin01', 'OsgiliathRuin11', 'HarlindonRuin07', 'HarlindonRuin03'],
                  rubble=['OsgiliathRubble02', 'HarlindonRuin09', 'HarlindonRuin10']),
        monument=['OsgiliathStatue02', 'Monument01', 'Monument02', 'Statue01', 'Urn01'],
        battle=['CartWreck', 'BrokenFurniture', 'CartPiece', 'Skeleton', 'CatapultWreck01'],
        road='DirtRoadTracks3', trail='Footprints'),
}
FREE = {'shire', 'rohan', 'gondor', 'lothlorien', 'mirkwood', 'fangorn', 'fornost', 'erebor', 'dale'}
DARK = {'mordor', 'isengard', 'harad', 'rhun', 'ettenmoors'}


def _ambience_member(rng, name):
    from companion.generation.ambience import member      # (a herd's own variants - owner: "all the horses look the same")
    return member(rng, name)


STILTS = re.compile(r'^LBhouses_')      # lake-town houses, on legs over the water
STILTS_REACH = 330.0                    # ...so only by it; further off the same people build on the ground
DRY_HOUSES = ['DaleBuilding04', 'DaleBuilding02', 'DaleBuilding08', 'DaleBuilding05', 'DaleBuilding07', 'DaleBuilding01', 'DaleBuilding03']
SMALL = re.compile(r'^(Urn|Cocooned|GiantSkull|Easterling_Banner)')      # knee-high: beside a monument, never the monument
SLIGHT = re.compile(r'^(LothlorienStatue0[12]|SnowyStatue0[123]|OsgiliathStatue03)$')     # a third to half as tall as the
#   other statues (every one photographed side by side, 2026-12-24): as a centrepiece it stands larger, or nobody sees it
OBELISK = re.compile(r'^Monument0[123]$')
TOMB_COLUMNS = ['TombColumn01', 'TombColumn02', 'TombColumn03', 'TombColumn04']
OLD_STATUES = ['Statue01', 'Statue02', 'Statue03']      # where a region has no statue of its own: the old kingdoms'

# Other kinds of village a land's people build: (chance, by the water only, houses). A Gondor village was always the
# same eight houses, elves' the same five (300 maps measured, 2026-12-25; every one here photographed: a dozen more of
# the city's houses draw black or magenta).
CITY_HOUSES = [f'GondorBuildingGeneral{k}' for k in ('01', '07', '09', '11', '13', '16', '18', '19', '20', '23', '24', '28', '38', '47', '48', '71')]
LAKE_HOUSES = ['LBhouses_01', 'LBhouses_02', 'LBhouses_03', 'LBhouses_04', 'LBhouses_05', 'LBhouses_06', 'LBhouses_09', 'LBhouses_10']
OTHER_VILLAGES = {
    'gondor': [(.4, False, CITY_HOUSES)], 'lothlorien': [(.4, False, ['LothlorienHouse2', 'LothlorienHouse3', 'LothlorienHouse4', 'ElvenCivilianFarm03'])],
    'dale': [(.5, True, LAKE_HOUSES)], 'neutral': [(.15, False, CITY_HOUSES)], 'fornost': [(.2, False, CITY_HOUSES)],
    'harad': [(.5, True, ['UmbarHouse01', 'UmbarHouse02', 'HaradBuildingFarm', 'Easterling_House_01'])],
}
TOWN_SCALE = {name: 1.2 for name in CITY_HOUSES}        # (narrow town houses: beside a cottage's door theirs is a child's)
STONE_TROLLS = {'fornost': .06, 'ettenmoors': .06, 'neutral': .02}      # three trolls the dawn caught, now and then for a monument

MILLS_MAX = 2          # water mills on one map, each by its hamlet's water
# Stone town houses and halls are built to a plan, not dropped round a green at odd angles (owner 2026-12-10: "No
# human would design that for buildings that large to not have some sort of pattern or design"): a hamlet of them is
# a street with a row each side, a square they face, or an even circus round its green - by chance. Cottages, halls,
# huts and smials keep their loose ring.
FORMAL_HOUSES = re.compile(r'^(GondorBuilding|DwarvenBuilding|DaleBuilding|LBhouses_)')
FORMAL_PLANS = (('street', .45), ('square', .35), ('circus', .2))


LOOSE_PLANS = (('green', .35), ('lane', .3), ('yard', .2), ('ends', .15))


def _loose_spots(rng, n, x0, y0):
    """[(x, y, the way its front turns)] for a village of cottages, halls or huts nobody drew a plan for: round a green,
    strung along a bending lane, about a farmyard with a house or two off by itself, or in two clusters. More spots than
    houses, so one lost to a bank or a tree is made up elsewhere (they were all one loose ring, and many came out as two
    or three houses: visual survey, 2026-12-24)."""
    kind = rng.choices([k for k, _ in LOOSE_PLANS], weights=[w for _, w in LOOSE_PLANS])[0]
    a0, out = rng.random() * math.tau, []
    if kind == 'lane':
        bend = rng.choice((-1, 1)) * rng.uniform(.0008, .0022)
        for k in range(2 * n + 4):
            s = (k // 2 - n / 2) * rng.uniform(104, 122) + (52 if k % 2 else 0)
            side = 1 if k % 2 else -1
            slope = 2 * bend * s
            u, v = s - side * slope * 88, bend * s * s + side * rng.uniform(78, 104)
            out.append((u, v, math.atan2(-side, side * slope)))
        out.sort(key=lambda q: math.hypot(q[0], q[1]) + rng.uniform(0, 60))
    elif kind == 'yard':
        for k in range(3):
            a = (k - 1) * math.pi / 2 + rng.uniform(-.1, .1)
            out.append((96 * math.cos(a), 96 * math.sin(a), a + math.pi))
        for k in range(2 * n):
            a, rr = math.pi + rng.uniform(-1.3, 1.3), rng.uniform(170, 260)
            out.append((rr * math.cos(a), rr * math.sin(a), a + math.pi + rng.uniform(-.5, .5)))
    elif kind == 'ends':
        for k in range(3 * n):
            side = 1 if k % 2 else -1
            a, rr = rng.random() * math.tau, rng.uniform(55, 95)
            px, py = side * 145 + rr * math.cos(a), rr * math.sin(a)
            out.append((px, py, math.atan2(-py, side * 145 - px) if rng.random() < .6 else math.atan2(-py, -px)))
    else:
        for k in range(5 * n):
            a, rr = k * math.tau / n + rng.uniform(-.3, .3), rng.uniform(110, 200 + 8 * k)
            out.append((rr * math.cos(a), rr * math.sin(a), a + math.pi + rng.uniform(-.4, .4)))
    ca, sa = math.cos(a0), math.sin(a0)
    return [(x0 + u * ca - v * sa, y0 + u * sa + v * ca, f + a0) for u, v, f in out]


def _formal_spots(rng, n, x0, y0):
    """Where a planned hamlet's n houses stand and which way each faces: [(x, y, angle)] (angle as the loose ring's:
    towards the street or square)."""
    plan = rng.choices([p for p, _ in FORMAL_PLANS], weights=[w for _, w in FORMAL_PLANS])[0]
    gap = rng.uniform(115, 135)
    spots = []
    if plan == 'street':
        axis = rng.random() * math.pi
        ux, uy, nx, ny = math.cos(axis), math.sin(axis), -math.sin(axis), math.cos(axis)
        half = rng.uniform(95, 115)                              # street's middle to a house's centre
        for side, count in ((1, (n + 1) // 2), (-1, n // 2)):
            # (the row's ends run on by a plot each: a house lost to a bank is built there)
            for k in sorted(range(-1, count + 1), key=lambda k: abs(k - (count - 1) / 2)):
                along = (k - (count - 1) / 2) * gap
                hx, hy = x0 + along * ux + side * half * nx, y0 + along * uy + side * half * ny
                spots.append((hx, hy, math.atan2(-side * ny, -side * nx), abs(k - (count - 1) / 2)))
        spots = [q[:3] for q in sorted(spots, key=lambda q: q[3])]
    elif plan == 'square':
        turn = rng.random() * math.pi / 2
        h = rng.uniform(140, 165)
        first = rng.randrange(4)
        per = [0] * 4
        for k in range(n):
            per[(first + k) % 4] += 1
        for side in range(4):
            a = turn + side * math.pi / 2
            ox, oy, tx, ty = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
            for k in range(per[side]):
                along = (k - (per[side] - 1) / 2) * gap
                spots.append((x0 + h * ox + along * tx, y0 + h * oy + along * ty, a + math.pi))
    else:
        r = rng.uniform(150, 185)
        a0 = rng.random() * math.tau
        for k in range(n):
            a = a0 + k * math.tau / n
            spots.append((x0 + r * math.cos(a), y0 + r * math.sin(a), a + math.pi))
    return spots
def _terraces(b, rng, houses, x0, y0, stood, may):
    """Town houses as a town builds them: wall to wall in two rows along a street, a gap here and there. (Set round a
    green like cottages, each a narrow tower in a field, they looked like chessmen: 2026-12-26.)"""
    def rows(turn):
        ca, sa = math.cos(turn), math.sin(turn)
        names = rng.sample(houses, len(houses))
        half, wide = rng.uniform(130, 175), rng.uniform(62, 74)
        for side in (-1, 1):
            along = -half + rng.uniform(0, 30)
            while names and along < half - 30:
                name = names.pop()
                x_, y_, _x, _y, _ = asset_rules.FOOTPRINT[name]
                long = (_y - y_) * TOWN_SCALE.get(name, 1.0)
                if rng.random() < .14:                  # an alley, a yard
                    along += rng.uniform(25, 45)
                px, py = along + long / 2, side * (wide + rng.uniform(-3, 3))
                yield name, x0 + px * ca - py * sa, y0 + px * sa + py * ca, turn - side * math.pi / 2
                along += long + rng.uniform(1, 5)
    plans = [list(rows(rng.random() * math.tau)) for _ in range(6)]
    room = lambda p: sum(b.fits(x, y, 20) and may(x, y) for _, x, y, _ in p)
    plan = max(plans, key=lambda p: room(p) / max(len(p), 1))
    if room(plan) < 5:
        return False
    for name, x, y, face in plan:
        if may(x, y) and b.put(name, x, y, 'Hamlet', radius=20, angle=face, scale=TOWN_SCALE.get(name)):
            stood.append((name, x, y))
    return True


ONE_PER_VILLAGE = re.compile(r'mill|barrack|armyk|tower|watch|temple|church|chapel|keep', re.I)

def _installed_roads(names):
    """Road/trail types the install defines (TerrainRoads INI, via the render catalog)."""
    from companion.biomes.library import _catalog_index
    known = {r['name'].lower() for r in _catalog_index().get('roads', [])}
    return [n for n in names if n and n.lower() in known]


def _kit(region):
    return KITS.get(region, KITS['neutral'])


ASH_LANDS = ('mordor',)        # lands where nobody keeps a village


def plan_counts(weights, area_factor, settlements=1.0, ruins=1.0, rng=None):
    """How many of each feature, from the region mix and the user's sliders."""
    rng = rng or random.Random()
    shares = {}
    for r, w in weights.items():
        key = r if r in KITS else 'neutral'
        shares[key] = shares.get(key, 0.0) + w
    total = sum(shares.values()) or 1.0
    shares = {r: w / total for r, w in shares.items()}
    rate = {k: sum(_kit(r)['rates'].get(k, 0) * w for r, w in shares.items())
            for k in ('settlement', 'camp', 'ruin', 'monument', 'battlefield')}
    free = sum(w for r, w in shares.items() if r in FREE)
    dark = sum(w for r, w in shares.items() if r in DARK)
    # Contested ground: where free lands meet the shadow, old battles and fewer hamlets.
    contest = 4 * free * dark
    rate['battlefield'] += 1.5 * contest
    rate['settlement'] *= 1 - .4 * contest
    rate['camp'] += .4 * contest

    # Each kind of feature draws from its own dice, and a count is read off
    # its Poisson distribution with one fixed draw (inverse CDF): so moving a
    # slider up never gives fewer of anything, and moving one slider never
    # reshuffles what the other gives.
    seed = rng.randrange(1 << 30)

    def roll(kind, mean):
        u = random.Random(f'{seed}:{kind}').random()
        n, p = 0, math.exp(-mean)
        cdf = p
        while cdf < u and n < 12:
            n += 1
            p *= mean / n
            cdf += p
        return n
    scale = 1.25 + .8 * area_factor
    some, old = min(1.0, settlements), min(1.0, ruins)
    counts = dict(settlement=roll('settlement', rate['settlement'] * scale * some),
                  camp=roll('camp', rate['camp'] * scale * some * .8),
                  ruin=roll('ruin', rate['ruin'] * scale * old),
                  monument=roll('monument', rate['monument'] * scale * old * .8),
                  battlefield=roll('battlefield', rate['battlefield'] * scale * old * .7))
    # Every official map has things to discover: top each group up to a few,
    # drawing extra ones in proportion to what the region favours - the
    # settlements group by the Settlements slider, the ruins group by Ruins.
    floor_size = min(3 + area_factor, 5) / 2
    for group, keys, amount in (('living', ('settlement', 'camp'), settlements),
                                ('ruins', ('ruin', 'monument', 'battlefield'), ruins)):
        floor = round(floor_size * min(1.0, amount))
        pool = [k for k in keys if rate[k] > .05]
        top = random.Random(f'{seed}:{group}:top')
        while pool and amount > 0 and sum(counts[k] for k in keys) < floor:
            counts[top.choices(pool, weights=[rate[k] for k in pool])[0]] += 1
        # Past 100% the slider multiplies what 100% gives: 200% is twice as many, 300% three times. (Its dice alone
        # often gave the same again: 3 of 6 maps no more at 200%.) One draw after another, so more never means fewer.
        more = random.Random(f'{seed}:{group}:more')
        for _ in range(int(sum(counts[k] for k in keys) * (amount - 1) + .5) if pool and amount > 1 else 0):
            counts[more.choices(pool, weights=[rate[k] for k in pool])[0]] += 1
    return counts, shares


FEW = 3                # of one kind of clutter about a place
# An old battle's heaps and its dead (photographed one by one, 2026-12-24; Shield01 has lost its texture in the game's files)
BATTLE_HEARTS = {'fresh': ['PileDebris01', 'PileDebris02', 'PelennorFieldsBattleDebris02', 'PelennorFieldsBattleDebris09',
                           'PelennorFieldsBattleDebris10', 'PelennorFieldsBattleDebris03'],
                 'old': ['PileDebris03', 'PelennorFieldsBattleDebris05', 'PelennorFieldsBattleDebris08', 'PelennorFieldsBattleDebris07']}
BATTLE_FALLEN = {'fresh': ['DeadOrcA', 'DeadOrcB', 'DeadOrcC', 'DeadOrcD', 'DeadOrcE', 'DeadOrcF', 'Shield02', 'SwordVerticle'],
                 'old': ['Bones01', 'Bones02', 'Bones03', 'Bones04', 'Bones05', 'Bones06', 'Bones07', 'Skeleton', 'Shield02', 'CartPiece']}


def _ring_walk(rng, x0, y0, r, start, length, step, wobble=.16):
    """Points `step` apart along a fence line round a place, and the way it runs at each: [(x, y, angle)]. It bows in
    and out as it goes, as fences follow the ground: on one radius they stood in an exact arc, like a compass had
    drawn them (seen on every third village, 2026-12-24)."""
    waves = [(rng.uniform(.5, 1.0) * wobble / k ** .7, k, rng.random() * math.tau) for k in (2, 3, 5)]
    at = lambda a: r * (1 + sum(h * math.sin(k * a + p) for h, k, p in waves))
    out, a, gone = [], start, 0.0
    while gone < length:
        q = at(a)
        x, y = x0 + q * math.cos(a), y0 + q * math.sin(a)
        b = a
        while math.dist((x, y), (x0 + at(b) * math.cos(b), y0 + at(b) * math.sin(b))) < step:
            b += .004
        nx, ny = x0 + at(b) * math.cos(b), y0 + at(b) * math.sin(b)
        out.append(((x + nx) / 2, (y + ny) / 2, math.atan2(ny - y, nx - x)))
        a, gone = b, gone + step
    return out


def _wall_length(template):
    """How long a stretch of straight wall is, or 0 for anything else."""
    x0, y0, x1, y1, _ = asset_rules.FOOTPRINT.get(template, (0, 0, 1, 1, 0))
    a, b = sorted((x1 - x0, y1 - y0))
    return b if b > 100 and b > 5 * a else 0.0


def _fallen_house(rng, b, x0, y0, walls, axis, room=0.0, layer='RuinRubble', core=0.0):
    """What is left of a building's outer walls: stretches along the sides of one oblong, a side or two gone. The
    kits list these 130-180 long walls with the rubble, and five to twelve of them were strewn at any angle and
    through each other (seen 2026-12-24)."""
    chosen = [_pick(rng, walls) for _ in range(4)]
    long = max(_wall_length(w) for w in chosen) / 2
    room = max(room, core + 26 - long)
    half = (long + room + rng.uniform(0, 34), long + room + rng.uniform(-4, 8))
    # One side gone, or two that met: what stands always shares a corner. (Two walls facing each other across a gap, or
    # stopping short of one another, read as loose slabs from above: "wall scraps" on 17 of 161 maps, 2026-12-24.)
    first = rng.randrange(4)
    lost = {first} if rng.random() < .62 else {first, (first + 1) % 4}
    for side in range(4):
        if side in lost:
            continue
        wall = chosen[side]
        x_, y_, x2, y2, _ = asset_rules.FOOTPRINT[wall]
        out = axis + side * math.pi / 2                                 # from the middle to this side
        run = out + math.pi / 2                                         # along it, toward side + 1
        toward = [s for s in (1, -1) if (side + s) % 4 not in lost]     # the corners still standing
        slip = (rng.choice(toward) if toward else 1) * (half[(side + 1) % 2] - _wall_length(wall) / 2)
        d = half[side % 2]
        b.put(wall, x0 + d * math.cos(out) + slip * math.cos(run), y0 + d * math.sin(out) + slip * math.sin(run),
              layer, radius=14, max_slope=.6, angle=run - (math.pi / 2 if y2 - y_ > x2 - x_ else 0.0))
        if room > 40 and rng.random() < .75:        # a wider court: a second length runs on from the corner
            far = slip + math.copysign(_wall_length(wall) + 2, -slip)
            b.put(wall, x0 + d * math.cos(out) + far * math.cos(run), y0 + d * math.sin(out) + far * math.sin(run),
                  layer, radius=14, max_slope=.6, angle=run - (math.pi / 2 if y2 - y_ > x2 - x_ else 0.0))


DENS = ('FangornTrollCave', 'WeathertopTrollStatues')      # kept in a region's `monument` list, but a beast's, not a statue


def _attend(b, rng, x0, y0, face, beside, reach=88.0, layer='Monument'):
    """What stands round a statue somebody raised: a broken ring of columns, or pairs of `beside` leading up to it from
    the way it faces. `reach`: how far out the ring stands (a tower needs more room than a statue)."""
    # (a spot a step off where one is taken: most of what belonged beside a statue found no room)
    def stand(piece, px, py, radius, angle, scale=None):
        return any(b.put(piece, px + dx, py + dy, layer, radius=radius, angle=angle, scale=scale)
                   for dx, dy in [(0, 0)] + [(rng.uniform(-16, 16), rng.uniform(-16, 16)) for _ in range(3)])
    columns = _installed(TOMB_COLUMNS)
    if beside in TOMB_COLUMNS and rng.random() < .5:
        # a broken ring of columns round it, one or two gone
        n = max(rng.randint(6, 8), int(reach / 14))
        gone = rng.sample(range(n), rng.randint(1, 2))
        for k in range(n):
            a, rr = face + (k + .5) * math.tau / n, reach + rng.uniform(-5, 5)
            if k not in gone:
                stand(rng.choice(columns), x0 + rr * math.cos(a), y0 + rr * math.sin(a), 14, a)
    else:
        big = rng.uniform(1.7, 2.3) if beside.startswith('Urn') else None     # an urn is knee-high as it comes
        for row in range(rng.choice((2, 2, 3, 3, 4))):
            for side in (-1, 1):
                along, out = reach - 43 + 62 * row, max(58, reach * .66)
                stand(rng.choice(columns) if beside in TOMB_COLUMNS else beside,
                      x0 + along * math.cos(face) - side * out * math.sin(face),
                      y0 + along * math.sin(face) + side * out * math.cos(face), 12, face, big)


class _Builder:
    """Places one feature's objects with local spacing and ground checks."""

    def __init__(self, m, t, blocked, rng, seed):
        self.m, self.t, self.blocked, self.rng, self.seed = m, t, blocked, rng, seed
        self.placed = []          # (x, y, radius)
        self.count = 0
        self.kinds = {}
        self.occupied = asset_rules.Occupied()      # the houses' and walls' own ground: no clutter inside them

    def few(self, template):
        """`template`, or None once FEW of it lie about this place (a kit with one kind of clutter set nine of the same
        lamp in one elven yard, seen 2026-12-24)."""
        self.kinds[template] = self.kinds.get(template, 0) + 1
        return template if self.kinds[template] <= FEW else None

    def fits(self, x, y, radius=20.0, max_slope=.45):
        """Whether something may stand here: dry, level enough, and clear of the rest."""
        t = self.t
        ex, ey = t.extent
        if not (80 < x < ex - 80 and 80 < y < ey - 80):
            return False
        r, c = t.cell(x, y)
        if self.blocked[r, c] or t.slope[r, c] > max_slope or t.water[r, c]:
            return False
        if any(math.hypot(x - a, y - b) < radius + rr for a, b, rr in self.placed[-60:]):
            return False
        return (x, y) not in self.occupied

    def put(self, template, x, y, layer, radius=20.0, angle=None, max_slope=.45, owner=None, scale=None):
        from mapworkshop.mapkit.blank import add_object
        from mapworkshop.mapkit.variety import spot_random
        if not template or not self.fits(x, y, radius, max_slope):
            return False
        t = self.t
        local = spot_random(self.seed, template, x, y)
        turn = local.random() * math.tau if angle is None else angle
        z = asset_rules.seat(t, template, x, y, turn, scale or 1.0)     # long ruins: sunk to the ground, never hanging
        if z is None:
            return False
        extra = [('originalOwner', 3, owner)] if owner else []
        if scale:
            extra.append(('objectPrototypeScale', 2, float(round(scale, 3))))
        add_object(self.m, template, x, y, angle=turn, layer=layer, extra=extra, z=z)
        self.occupied.add(template, x, y, turn, scale or 1.0)
        self.placed.append((x, y, radius))
        self.count += 1
        return True


def _site_search(t, rng, blocked, taken, score_fn, radius, min_start, tries=1500):
    """The best-scoring spot for a feature of `radius`, at least `min_start` from every base. If none fits,
    looser and looser (owner 2026-11-30: Echad Tinuen, an island chain with a marsh between, planned 2
    hamlets and 5 ruins and placed none - the islands held the bases, the middle was water): nearer the
    bases, then smaller with a little water or rough ground in it (a marsh hamlet, a ruin by a pool).
    The first pass is unchanged, so features that fitted before land where they did."""
    # (And nearer other places: the room kept round each was the same at every step, so on a map sized to its land
    # Settlements at 200% and 300% planned more and placed the same - settings check, 2026-12-26.)
    for k, (rad, start, wet, rough, pad) in enumerate(((radius, min_start, 0.0, .05, 1.0), (radius, min_start * .78, 0.0, .05, 1.0),
                                                       (radius * .75, min_start * .62, .12, .12, 1.0),
                                                       (radius * .75, min_start * .62, .12, .12, .62))):
        near = taken if pad == 1 else [(a, b, d * pad) for a, b, d in taken]
        found = _site_search_once(t, rng, blocked, near, score_fn, rad, start, wet, rough, tries if k == 0 else 900)
        if found:
            return found
    return None


def _site_search_once(t, rng, blocked, taken, score_fn, radius, min_start, wet, rough, tries):
    h, w = t.z.shape
    best = None
    for _ in range(tries):
        r, c = rng.randrange(t.border + 30, h - t.border - 30), rng.randrange(t.border + 30, w - t.border - 30)
        if blocked[r, c] or t.water[r, c] or t.start_dist[r, c] < min_start:
            continue
        x, y = float(t.x[r, c]), float(t.y[r, c])
        if any(math.hypot(x - a, y - b) < d for a, b, d in taken):
            continue
        (rs, cs), d = t.window(x, y, radius)
        inside = d < radius
        if blocked[rs, cs][inside].mean() > rough or t.water[rs, cs][inside].mean() > wet:
            continue
        relief = float(np.ptp(t.z[rs, cs][inside]))
        s = score_fn(r, c, relief) + rng.uniform(0, .6)
        if best is None or s > best[0]:
            best = (s, x, y)
    return best[1:] if best else None


def _pick(rng, names):
    return rng.choice(names) if names else None


def build(m, t, eco_shares, counts, blocked, seed, field_mask, worn_spots, objectives, crowded=False):
    """Plan and place every feature. Mutates t.z (levelled pads), field_mask
    (ploughed plots), worn_spots and objectives (so vegetation keeps clear).
    Returns (report, anchors) where anchors are points trails should reach."""
    rng = random.Random(seed + 700)
    taken = [(x, y, r + (250 if crowded else 450)) for x, y, r in objectives]
    # How far from any base a settlement may sit: past the outer farm ring
    # (~1,460; the farm pads themselves are in `blocked`). Stricter values left
    # almost no ground on a 4-player map - half the planned hamlets never fit.
    clear = 1200 if crowded else 1450
    report = {k: 0 for k in counts}
    anchors = []
    places = []   # (kind, x, y) for the ambience pass
    kits = [(r, w) for r, w in eco_shares.items()]

    def kit_for(kind):
        options = [(r, w * _kit(r)['rates'].get(kind, 0)) for r, w in kits if kind in _kit(r)]
        options = [(r, w) for r, w in options if w > 0]
        if not options:
            return None
        region = rng.choices([r for r, _ in options], weights=[w for _, w in options])[0]
        return region, _kit(region)

    corridor = t.corridor_dist
    near_water = t.water_dist
    mills = [0]

    if kits and max(kits, key=lambda q: q[1])[0] in ASH_LANDS and counts.get('settlement'):
        # On a borderland every village was the neighbour's: a spotless white town of Gondor, sheep and all, in Mordor's
        # ash (g1465, visual survey 2026-12-25). Orcs have pitched there instead.
        counts = dict(counts, settlement=0, camp=counts.get('camp', 0) + counts['settlement'])

    for _ in range(counts.get('settlement', 0)):
        chosen = kit_for('settlement')
        if not chosen:
            break
        region, kit = chosen
        spec = kit.get('settlement')
        houses = _installed(spec['houses'])
        if not houses:
            continue

        def score(r, c, relief):
            water_bonus = 1.0 if 250 < near_water[r, c] < 900 else 0.0
            road_bonus = 1.0 if 260 < corridor[r, c] < 800 else (-2.0 if corridor[r, c] < 220 else 0.0)
            return water_bonus + road_bonus - relief / 30.0
        site = _site_search(t, rng, blocked, taken, score, 240, clear)
        if not site:
            continue
        x0, y0 = site
        if near_water[t.cell(x0, y0)] > STILTS_REACH and any(STILTS.match(h) for h in houses):
            houses = _installed(DRY_HOUSES) or houses       # (a stilt village on a dry plain: visual survey 2026-12-24)
        for chance, wet, others in OTHER_VILLAGES.get(region, ()):
            if rng.random() < chance and (not wet or near_water[t.cell(x0, y0)] < STILTS_REACH):
                houses = [h for h in _installed(others) if others is not CITY_HOUSES or h in asset_rules.FOOTPRINT] or houses
                break
        t.flatten_pad(x0, y0, 280, 450)
        t.regrade()
        b = _Builder(m, t, blocked, rng, seed)
        n_houses = min(rng.randint(4, 7), 2 * len(set(houses)))      # (no third copy of a house)
        stood = []               # [(house, x, y)] (owner 2026-12-02 and 12-24: no identical buildings side by side)
        formal = any(FORMAL_HOUSES.match(h) for h in houses)

        def one_place(hx, hy):
            # no stream or gully between a house and the middle of its village (g781, g1651; visual survey 2026-12-25)
            steps = max(int(math.dist((x0, y0), (hx, hy)) / 10), 1)
            for k in range(steps + 1):
                q = t.cell(x0 + (hx - x0) * k / steps, y0 + (hy - y0) * k / steps)
                if t.water[q] or t.slope[q] > .8:
                    return False
            return True

        def free(sp):
            return sum(1 for hx, hy, _ in sp if 80 < hx < t.extent[0] - 80 and 80 < hy < t.extent[1] - 80
                       and not blocked[t.cell(hx, hy)] and t.slope[t.cell(hx, hy)] <= .45 and not t.water[t.cell(hx, hy)] and one_place(hx, hy))
        if set(houses) <= set(CITY_HOUSES) and _terraces(b, rng, houses, x0, y0, stood, one_place):
            n_houses = 0
        # a few plans tried (each its own layout, turn and size); the one with the most spots free is built
        planned = max(((_formal_spots if formal else _loose_spots)(rng, max(n_houses, 1), x0, y0) for _ in range(4)),
                      key=lambda sp: free(sp) / len(sp))
        if formal and free(planned) < 3:            # no room to build to a plan: as cottages stand, then
            planned = _loose_spots(rng, n_houses, x0, y0)
        # (Short of four, more are fitted in round those standing: a hamlet by a river's bend was two houses, g3405.)
        more = (sp for go in range(4) for sp in (planned if go == 0 else _loose_spots(rng, n_houses, x0, y0) if b.count < 4 else ()))
        for hx, hy, face in more:
            if b.count >= n_houses:
                break
            if not (80 < hx < t.extent[0] - 80 and 80 < hy < t.extent[1] - 80) or not one_place(hx, hy):
                continue
            # a kind not built here yet; once all are, one its two nearest neighbours aren't
            # (its nearest, where the land has but two or three kinds: fen villages stopped at one hut). A mill, a tower: one to a village.
            built = {h for h, *_ in stood}
            kinds = [h for h in houses if not (h in built and ONE_PER_VILLAGE.search(h))]
            by = {h for h, *_ in sorted(stood, key=lambda q: math.dist(q[1:], (hx, hy)))[:2 if len(set(houses)) > 3 else 1]}
            pick = _pick(rng, [h for h in kinds if h not in built] or [h for h in kinds if h not in by])
            if not pick:
                continue
            turn = face + (rng.uniform(-.06, .06) if formal else rng.uniform(-.16, .16))
            again = pick in built       # the second of a kind stands gable to the street and a little smaller
            x_, y_, _x, _y, _ = asset_rules.FOOTPRINT.get(pick, (-55, -55, 55, 55, 0))
            if b.put(pick, hx, hy, 'Hamlet', radius=max(55, .62 * math.hypot(_x - x_, _y - y_) / 2 + 20),
                     angle=turn + rng.choice((-1, 1)) * math.pi / 2 if again else turn,
                     scale=TOWN_SCALE.get(pick, 1.0) * rng.uniform(.88, .94) if again else TOWN_SCALE.get(pick)):
                stood.append((pick, hx, hy))
        if b.count < 2:
            continue
        houses_placed = b.count
        fences = _installed(spec.get('fences', []))
        if fences:
            fa = rng.random() * math.tau
            span = rng.uniform(1.6, 3.2)
            fr = max([rng.uniform(250, 290)] + [math.dist((x0, y0), q[1:]) + 72 for q in stood])
            line = _ring_walk(rng, x0, y0, fr, fa, span * fr, 32)
            fence = _pick(rng, fences)                       # one hand built it; an odd panel mended
            for k, (fx, fy, along) in enumerate(line):
                if k == len(line) // 2:
                    continue   # a gate
                b.put(fence if rng.random() < .85 else _pick(rng, fences), fx, fy, 'HamletFences', radius=12, angle=along)
        clutter = _installed(spec.get('clutter', []))
        for _ in range(rng.randint(6, 12)):
            a, rr = rng.random() * math.tau, rng.uniform(30, 170)
            b.put(b.few(_pick(rng, clutter)), x0 + rr * math.cos(a), y0 + rr * math.sin(a), 'HamletClutter', radius=10)
        fire = _installed(spec.get('fire', []))
        if fire:
            b.put(_pick(rng, fire), x0 + rng.uniform(-30, 30), y0 + rng.uniform(-30, 30), 'HamletClutter', radius=15)
        animals = _installed(spec.get('animals', []))
        for _ in range(rng.randint(3, 8) if animals else 0):
            a, rr = rng.random() * math.tau, rng.uniform(60, 240)
            b.put(_ambience_member(rng, _pick(rng, animals)), x0 + rr * math.cos(a), y0 + rr * math.sin(a), 'HamletAnimals', radius=8)
        mill = _installed([spec.get('mill')]) if spec.get('mill') else []
        # A water mill stands on the water (it was put 260-420 off in any direction from a hamlet within 700 of
        # water: four on one Shire map, one up a hillside - eye review 2026-12-10), and not at every hamlet.
        if mill and mills[0] < MILLS_MAX and near_water[t.cell(x0, y0)] < 450:
            for k in range(40):
                a, rr = rng.random() * math.tau, rng.uniform(200, 450)
                mx, my = x0 + rr * math.cos(a), y0 + rr * math.sin(a)
                if not (0 <= mx < t.extent[0] and 0 <= my < t.extent[1]) or not 25 < near_water[t.cell(mx, my)] < 110:
                    continue
                if b.put(mill[0], mx, my, 'Hamlet', radius=70):
                    mills[0] += 1
                    break
        if spec.get('fields'):
            _fields(t, rng, x0, y0, blocked, field_mask, b, kit)
        worn_spots.append((x0, y0, 210.0))
        objectives.append((x0, y0, 330.0))
        taken.append((x0, y0, 1000.0))
        anchors.append((x0, y0))
        report['settlement'] += 1
        places.append(('settlement', x0, y0))
        report.setdefault('houses', 0)
        report['houses'] += houses_placed

    pitched = []                    # the layouts used so far
    for _ in range(counts.get('camp', 0)):
        chosen = kit_for('camp')
        if not chosen:
            break
        region, kit = chosen
        looks = kit.get('camp')
        look = rng.choices(looks, weights=[q['weight'] for q in looks])[0]
        site = _site_search(t, rng, blocked, taken,
                            lambda r, c, relief: (1.5 if 220 < corridor[r, c] < 600 else -1.0) - relief / 25.0, 200, clear - 100)
        if not site:
            continue
        x0, y0 = site
        t.flatten_pad(x0, y0, 180, 320)
        t.regrade()
        b = _Builder(m, t, blocked, rng, seed)
        # its open side to the nearest road, or whichever way the ground lies
        ways = [k * math.tau / 16 + rng.uniform(-.1, .1) for k in range(16)]
        front = min(ways, key=lambda a: corridor[t.cell(x0 + 200 * math.cos(a), y0 + 200 * math.sin(a))])
        stands = camps.pitch(b, rng, look, x0, y0, front, _ring_walk, used=pitched)
        if stands:
            worn_spots.append((x0, y0, 150.0))
            objectives.append((x0, y0, 230.0))
            taken.append((x0, y0, 800.0))
            anchors.append((x0, y0))
            report['camp'] += 1
            places.append(('camp', x0, y0))

    built = []
    for _ in range(counts.get('ruin', 0)):
        chosen = kit_for('ruin')
        if not chosen:
            break
        region, kit = chosen
        spec = kit.get('ruin')
        main = _installed(spec['main'])
        if not main:
            continue
        crest = terrain_module.gaussian(t.z, 12)

        def score(r, c, relief):
            view = (t.z[r, c] - crest[r, c]) / 10.0
            return view + (1.0 if corridor[r, c] > 400 else -1.0) - relief / 40.0
        site = _site_search(t, rng, blocked, taken, score, 180, clear - 200)
        if not site:
            continue
        x0, y0 = site
        # Most are a place somebody built (ruins.py): a street, a gate, a bell tower's court. Never one design twice.
        plan = ruins.design(rng, region, built) if rng.random() < ruins.SHARE else None
        if plan is not None:
            t.flatten_pad(x0, y0, 200, 340)
            t.regrade()
            b = _Builder(m, t, blocked, rng, seed)
            ways = [k * math.tau / 16 + rng.uniform(-.1, .1) for k in range(16)]
            front = min(ways, key=lambda a: corridor[t.cell(x0 + 250 * math.cos(a), y0 + 250 * math.sin(a))])
            if ruins.raise_(b, rng, plan, x0, y0, front, _installed):
                built.append(plan)
                objectives.append((x0, y0, 240.0))
                worn_spots.append((x0, y0, 110.0))
                taken.append((x0, y0, 800.0))
                anchors.append((x0, y0))
                report['ruin'] += 1
                places.append(('ruin', x0, y0))
                continue
        t.flatten_pad(x0, y0, 130, 260)
        t.regrade()
        b = _Builder(m, t, blocked, rng, seed)
        rubble = _installed(spec.get('rubble', []))
        walls = [q for q in rubble if _wall_length(q)]
        rubble = [q for q in rubble if q not in walls]
        axis, stand_here = rng.random() * math.tau, []
        for k in range(rng.randint(1, 3)):
            a, rr = rng.random() * math.tau, (0 if k == 0 else rng.uniform(150, 210) if walls else rng.uniform(70, 140))
            # (never the same ruin twice in one place: two of a kind stood side by side facing alike, survey 2026-12-24)
            piece = _pick(rng, [q for q in main if q not in stand_here] or main)
            if piece in stand_here:
                continue
            stand_here.append(piece)
            if walls:                       # (a second ruin stands outside the first one's court)
                rr = rr and rng.uniform(260, 320)
            stood = b.put(piece, x0 + rr * math.cos(a), y0 + rr * math.sin(a), 'Ruins', radius=45, max_slope=.6,
                          angle=axis + rng.randrange(4) * math.pi / 2 if walls and k == 0 else None)
            if walls and k == 0:            # its court is as wide as it needs: a long hall blocked the third wall
                box = asset_rules.FOOTPRINT.get(piece, (-60, -60, 60, 60, 0)) if stood else (0, 0, 0, 0)
                _fallen_house(rng, b, x0, y0, walls, axis, core=max(abs(v) for v in box[:4]))
        for _ in range(rng.randint(5, 12) if rubble else 0):
            a, rr = rng.random() * math.tau, rng.uniform(50, 200)
            b.put(_pick(rng, rubble), x0 + rr * math.cos(a), y0 + rr * math.sin(a), 'RuinRubble', radius=14, max_slope=.6)
        if b.count:
            objectives.append((x0, y0, 160.0))
            worn_spots.append((x0, y0, 90.0))
            taken.append((x0, y0, 750.0))
            anchors.append((x0, y0))
            report['ruin'] += 1
            places.append(('ruin', x0, y0))

    settings = []
    for _ in range(counts.get('monument', 0)):
        chosen = kit_for('monument')
        if not chosen:
            break
        region, kit = chosen
        pieces = _installed(kit.get('monument', []))
        if not pieces:
            continue
        site = _site_search(t, rng, blocked, taken,
                            lambda r, c, relief: (1.0 if 230 < corridor[r, c] < 520 else 0.0) + (t.z[r, c] - t.start_level) / 60.0 - relief / 60.0,
                            195, clear - 300)
        if not site:
            site = _site_search(t, rng, blocked, taken,
                                lambda r, c, relief: (1.0 if 160 < corridor[r, c] < 450 else 0.0) + (t.z[r, c] - t.start_level) / 60.0,
                                90, clear - 300)
        if not site:
            continue
        x0, y0 = site
        monuments.ground(t, rng, x0, y0)
        b = _Builder(m, t, blocked, rng, seed)
        # A place somebody made: a statue with something kept beside it in pairs, and now and then the stones of what
        # stood round it. (It was one piece, often a knee-high urn, alone in a field: visual survey, 2026-12-24.)
        urns = [p for p in pieces if SMALL.match(p)]
        middle = _pick(rng, [p for p in pieces if p not in urns] or _installed(OLD_STATUES) or pieces)
        if rng.random() < STONE_TROLLS.get(region, 0.0) and _installed(['WeathertopTrollStatues']):
            middle = 'WeathertopTrollStatues'
        size = rng.uniform(1.6, 2.0) if SLIGHT.match(middle) else rng.uniform(1.15, 1.5) if OBELISK.match(middle) else None
        # (its whole setting, no two alike on a map; columns and urns where the land has none or there is no room)
        whole = monuments.plan(t, blocked, rng, x0, y0, region, middle, size, settings) if middle not in DENS and rng.random() < .96 else None
        face = whole[2] if whole else rng.random() * math.tau
        # The piece itself first: where it couldn't stand, its two urns were set out with nothing between them.
        if not any(b.put(middle, x0 + dx, y0 + dy, 'Monument', radius=30, angle=face, scale=size)
                   for dx, dy in [(0, 0)] + [(rng.uniform(-50, 50), rng.uniform(-50, 50)) for _ in range(6)]):
            continue
        x0, y0 = b.placed[0][:2]
        kept = [p for p in urns if p.startswith(('Urn', 'Easterling', 'Cocooned'))]
        beside = _pick(rng, _installed(['SpikeTripod', 'MordorBanner'])) if region in monuments.BARE and not kept else \
            _pick(rng, kept + _installed(['Urn01', 'Urn02'] if OBELISK.match(middle) or rng.random() < .3 else TOMB_COLUMNS) or pieces)
        if middle in DENS:              # nobody raised columns round a troll's den: what it has eaten lies about it
            for _ in range(rng.randint(4, 7)):
                a, rr = rng.random() * math.tau, rng.uniform(125, 190)
                b.put(_pick(rng, _installed(['Bones04', 'Bones07', 'Skeleton'])),
                      x0 + rr * math.cos(a), y0 + rr * math.sin(a), 'Monument', radius=16)
        else:
            if whole:
                monuments.raise_(b, rng, whole, x0, y0)
                settings.append(whole[0])
            else:
                _attend(b, rng, x0, y0, face, beside)
        rubble = [p for p in _installed(kit.get('ruin', {}).get('rubble', [])) if not _wall_length(p)]
        for _ in range(rng.randint(1, 3) if rubble and rng.random() < .45 else 0):
            a, rr = rng.random() * math.tau, rng.uniform(110, 190)
            b.put(_pick(rng, rubble), x0 + rr * math.cos(a), y0 + rr * math.sin(a), 'Monument', radius=25)
        if b.count:
            # (a glade as wide as the trees are tall: at 110 the woods stood over 13 of the first 91 surveyed statues)
            objectives.append((x0, y0, 230.0))
            taken.append((x0, y0, 600.0))
            report['monument'] += 1
            places.append(('monument', x0, y0))

    fought, told = [], []
    for _ in range(counts.get('battlefield', 0)):
        options = [(r, w) for r, w in kits if _kit(r).get('battle')]
        if not options:
            options = [('neutral', 1.0)]
        region = rng.choices([r for r, _ in options], weights=[w for _, w in options])[0]
        debris = _installed(_kit(region).get('battle', []))
        if not debris or not t.corridors:
            continue
        # The old fight was on the most contested stretch of a road: the part
        # furthest from every base (between two neighbours, or the middle).
        # Two old battles don't share a field: try the roads in turn.
        pts, others = None, []
        for line in rng.sample(t.corridors, len(t.corridors)):
            along = [(p, float(t.start_dist[t.cell(*p)])) for p in resample(line, 50.0)]
            far = max((d for _, d in along), default=0.0)
            cand = [p for p, d in along if d >= max(1000.0, min(1500.0, far * .85))]
            if cand and all(math.dist(cand[len(cand) // 2], q) > 900 for q in fought):
                others.append(cand)
        pts = others[0] if others else None
        for line in rng.sample(t.corridors, len(t.corridors)) if pts else ():       # (then anywhere on a road well away from the bases)
            others.append([p for p in resample(line, 50.0) if float(t.start_dist[t.cell(*p)]) >= 1000.0
                           and all(math.dist(p, q) > 900 for q in fought)])
        others = [o for o in others if o]
        if not pts:
            continue
        cx, cy = pts[len(pts) // 2]
        fought.append((cx, cy))
        b = _Builder(m, t, blocked, rng, seed)
        # Where the lines met: a few knots beside the road, each a heap of arms or a wreck with the fallen round it,
        # thinning outwards. One story to a field: fought days ago, or so long ago only bones and rust are left. (Three
        # carts and a skeleton over 800 by 500 of grass were nothing to see - 18 of 120 surveyed maps, 2026-12-24.)
        # Most tell what happened (battles.py), laid out where a whole field finds room beside the road.
        # (No room there: the other roads' far stretches in turn, before a scatter of bones nobody sees, or a field squeezed on
        # the map's rim - g2973, g3384.)
        best, tries = None, 220
        for k in range(tries * min(8, len(others))):
            if best and k % tries >= 80:
                break
            line = others[k // tries] if k < tries * 3 else others[-1 - (k // tries - 3) % len(others)]
            reach = 6 + k % tries * len(line) // 300                    # (the middle of the stretch first, then further along)
            p = line[min(len(line) - 1, max(0, len(line) // 2 + rng.randint(-reach, reach)))]
            a, rr = rng.random() * math.tau, rng.uniform(170, 420 if k < tries * 3 else 620)
            kx, ky = p[0] + rr * math.cos(a), p[1] + rr * math.sin(a)
            if not (330 < kx < float(t.x[0, -1]) - t.border * CELL - 330 and 330 < ky < float(t.y[-1, 0]) - t.border * CELL - 330):
                continue
            (rs, cs), d = t.window(kx, ky, 165)
            near = d < 165
            shut = float((blocked[rs, cs] | t.water[rs, cs] | (t.slope[rs, cs] > .4))[near].mean()) if near.any() else 1.0
            # (the smoothest of what is open: a cart or a heap doesn't stand on lumpy ground, and a third of them were dropped)
            lumps = shut + .8 * float(t.slope[rs, cs][near].mean()) if near.any() else 1.0
            if shut < (.18 if k < tries * 3 else .36) and (best is None or lumps < best[0]) and all(math.dist((kx, ky), q[1:3]) > 420 for q in places):
                best = (lumps, kx, ky, math.atan2(p[1] - ky, p[0] - kx))
        if best is None or best[0] > .3:
            # No good ground by any road's far stretch: the openest, smoothest ground anywhere away from the bases
            for n in range(1600):
                if best and n == 500:
                    break
                kx, ky = rng.uniform(330, t.extent[0] - 330), rng.uniform(330, t.extent[1] - 330)
                if t.start_dist[t.cell(kx, ky)] < (1000.0 if n < 500 else 850.0) or any(math.dist((kx, ky), q[1:3]) < (420 if n < 500 else 340) for q in places):
                    continue
                (rs, cs), d = t.window(kx, ky, 165)
                near = d < 165
                shut = float((blocked[rs, cs] | t.water[rs, cs] | (t.slope[rs, cs] > .4))[near].mean())
                lumps = shut + .8 * float(t.slope[rs, cs][near].mean())
                if shut < (.15 if n < 500 else .3) and (best is None or lumps < best[0]):
                    best = (lumps, kx, ky, rng.random() * math.tau)
        if best:
            _, kx, ky, face = best
            fought[-1] = (kx, ky)
            name, pieces, _ = battles.field(rng, region, told)
            if ruins.raise_(b, rng, lambda _: pieces, kx, ky, face + rng.choice((0.0, math.pi)), _installed, 'Battlefield', False, 5, nudge=45) >= 9:
                told.append(name)
                objectives.append((kx, ky, 180.0))          # nothing has grown over it: a wood stood on half of them
                worn_spots.append((kx, ky, 165.0))          # ...and the turf is trodden to mud where they fought
                report['battlefield'] += 1
                places.append(('battlefield', kx, ky))
                continue
        fresh = rng.random() < .5
        hearts = _installed(BATTLE_HEARTS['fresh' if fresh else 'old']) + [d for d in debris if re.search('Wreck|DragonBones|GiantSkull', d)]
        fallen = _installed(BATTLE_FALLEN['fresh' if fresh else 'old'])
        if fresh:
            fallen += _installed(['ElvenCorpse01'] if region in ('lothlorien', 'rivendell', 'mirkwood') else ['GondorianCorpse01']) * 3
        spots = []
        for _ in range(60):                 # the openest ground beside the road's middle stretch
            p = pts[min(len(pts) - 1, max(0, len(pts) // 2 + rng.randint(-5, 5)))]
            a, rr = rng.random() * math.tau, rng.uniform(130, 300)
            kx, ky = p[0] + rr * math.cos(a), p[1] + rr * math.sin(a)
            (rs, cs), d = t.window(kx, ky, 90)
            near = d < 90
            if near.any():
                beside = min((math.dist((kx, ky), q[1:3]) for q in places), default=9e9)
                crowd = 1.0 if beside < 220 else .3 if beside < 330 else 0.0     # (carts against a ruin's wall: g589; bones round a statue: g2729)
                spots.append((crowd + float((blocked[rs, cs] | t.water[rs, cs] | (t.slope[rs, cs] > .45))[near].mean()), kx, ky))
        knots = []
        for shut, kx, ky in sorted(spots):
            if len(knots) >= 4 or shut > .5:
                break
            # (one field, not two at either end of a stretch of road with nothing at its heart)
            if all(math.dist((kx, ky), k) > 125 for k in knots) and all(math.dist((kx, ky), k) < 330 for k in knots[:1]):
                knots.append((kx, ky))
        for kx, ky in knots[:rng.randint(3, 4)]:
            objectives.append((kx, ky, 95.0))
            for _ in range(6):
                if b.put(b.few(_pick(rng, hearts)), kx + rng.uniform(-25, 25), ky + rng.uniform(-25, 25), 'Battlefield', radius=26, max_slope=.5):
                    break
            want, laid = rng.randint(9, 16), 0
            for _ in range(40):
                if laid >= want:
                    break
                a, rr = rng.random() * math.tau, 32 + abs(rng.gauss(0, 42))
                laid += b.put(_pick(rng, fallen), kx + rr * math.cos(a), ky + rr * math.sin(a), 'Battlefield', radius=8, max_slope=.5)
        # (a field that only half fitted, and no room for the scatter either: what stands of it is the place - it crashed here)
        if b.count and (knots or best):
            report['battlefield'] += 1
            places.append(('battlefield', *(knots[0] if knots else best[1:3])))
    report['places'] = places
    return report, anchors


def _fields(t, rng, x0, y0, blocked, field_mask, b, kit):
    """Ploughed plots outside the hamlet: rectangles along one axis, kept to
    level open ground, with haystacks or crop bundles on some."""
    axis = rng.random() * math.pi
    ux, uy = math.cos(axis), math.sin(axis)
    vx, vy = -uy, ux
    plots = 0
    for _ in range(18):
        if plots >= rng.randint(2, 5):
            break
        a, rr = rng.random() * math.tau, rng.uniform(380, 650)
        cx, cy = x0 + rr * math.cos(a), y0 + rr * math.sin(a)
        half_u, half_v = rng.uniform(70, 150), rng.uniform(100, 200)
        reach = math.hypot(half_u, half_v) + 20
        (rs, cs), d = t.window(cx, cy, reach)
        du = (t.x[rs, cs] - cx) * ux + (t.y[rs, cs] - cy) * uy
        dv = (t.x[rs, cs] - cx) * vx + (t.y[rs, cs] - cy) * vy
        inside = (np.abs(du) < half_u) & (np.abs(dv) < half_v)
        if not inside.any():
            continue
        if blocked[rs, cs][inside].any() or t.water[rs, cs][inside].any() or (t.slope[rs, cs][inside] > .25).any():
            continue
        if field_mask[rs, cs][inside].any() or (t.start_dist[rs, cs][inside] < 1300).any():
            continue
        field_mask[rs, cs] |= inside
        blocked[rs, cs] |= inside
        plots += 1
        if rng.random() < .5:
            stack = _installed(['Haystack', 'CropBundle', 'CropBundle2', 'CropBundle3'])
            for k in range(rng.randint(2, 4)):
                s = (k - 1.5) * 45
                b.put(_pick(rng, stack), cx + ux * s, cy + uy * s, 'Fields', radius=8)
    return plots


# Roads and trails ------------------------------------------------------------------------------

ROAD_SEGMENT, TRAIL_SEGMENT = 115.0, 60.0
# A road's pieces stop this near a base, on its bare earth, where its painted bed does (terrain.worn_from): at .64 they
# broke off a few steps short of a yard whose edge comes in there (g374, g2849, g3499; visual survey 2026-12-26).
ROAD_YARD = START_FLAT * .455
SHARP_BEND = math.radians(65)
ELBOW = math.radians(17)
SHORT_PIECE = 40
ROAD_SCRAP = 180.0      # no stretch of paving shorter than this
TRACK_STEEP = 1.0       # a road or trail decal stops where the ground is steeper than this
ROAD_BY_YARD = 300.0    # a road that only clips a yard's edge, for no longer than this, runs on past it
ROAD_BRIDGES, ROAD_LUMP = 100.0, 1.6     # ...but a lump or trickle this wide, no steeper than this, is paved over


def _bend(p, n):
    """The sharpest turn along points `p`, between the `n` steps before a point and the `n` after it (every point: every
    eleventh alone stepped over a corner of 95, g3458)."""
    if len(p) < 2 * n + 1:
        return 0.0
    u = p[n:] - p[:-n]
    h = np.arctan2(u[:, 1], u[:, 0])
    d = np.abs((h[n:] - h[:-n] + math.pi) % math.tau - math.pi)
    return float(d.max(initial=0.0))


def _rounded(run, clear):
    """A road's course (points 10 apart) with its hairpins eased: a corner sharper than SHARP_BEND over ROAD_SEGMENT is
    cut into a spike of paving (Emyn Rimeth Divide turned back on itself by 135 degrees, 2026-12-24). A point stays where
    it was if its new place is off open ground (`clear`): left whole for one such point, a road kept a corner of 95 (g3458)."""
    if len(run) < 3 * ROAD_SEGMENT // 10:
        return run
    p = np.asarray(run, float)
    for _ in range(40):
        if max(_bend(p, int(s // 10)) for s in (ROAD_SEGMENT, TRAIL_SEGMENT)) < SHARP_BEND:
            break
        was = p.copy()
        for _ in range(10):
            p[1:-1] = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
        off = [k for k, v in enumerate(p) if not clear(v) and clear(was[k])]
        p[off] = was[off]
    return [tuple(v) for v in p]


def _eased(lines, clear):
    """Paved roads with their hairpins eased (_rounded), all together: a road that joins another keeps to it when that one
    moves (rounded one by one, side roads stopped short of their junctions, 2026-12-24), and roads that now run side by
    side share one (then eased again: where two were joined there may be a new corner). A road stays as it was where its
    new course would leave open ground (`clear`: point -> bool)."""
    new = _eased_once(lines, clear)
    merged = [ln for _, ln in terrain_module.merge_parallel(new, join=4 * ROAD_HALF, stub=60.0)]
    if not all(clear(q) for ln in merged for q in resample(ln, 10.0)):
        return new
    return _eased_once(merged, clear)


def _eased_once(lines, clear):
    def fits(new, old):
        return all(clear(q) for q in new) or not all(clear(q) for q in old)
    old = [np.asarray(resample(ln, 10.0), float) for ln in lines]
    joins = []
    for i, p in enumerate(old):
        for end in (0, -1):
            for j, q in enumerate(old):
                d = np.hypot(*(q - p[end]).T) if j != i else np.array([np.inf])
                if d.min() < ROAD_HALF:
                    joins.append((i, end, j, int(d.argmin())))
                    break
    new = []
    for p in old:
        e = np.asarray(_rounded(p, clear), float)
        new.append(e if fits(e, p) else p.copy())
    for i, end, j, k in joins:
        shift = new[j][k] - old[j][k]
        n = min(len(new[i]) - 1, 25)            # the last 250 of it bends over to the road's new course
        if n < 1 or np.hypot(*shift) < 1:
            continue
        ease = np.zeros(len(new[i]))
        ease[:n] = np.linspace(1, 0, n)
        new[i] = new[i] + (ease if end == 0 else ease[::-1])[:, None] * shift
    return [[tuple(q) for q in p] for p in new]


def _cut(run, step):
    """A course (points 10 apart) cut into straight pieces: `step` long on the straight, shorter round a bend, so no
    joint turns more than ELBOW where the course itself is smooth (pieces all 115 long made every curve of a white road
    a row of elbows, g1365, 2026-12-24). None is shorter than SHORT_PIECE."""
    p = np.asarray(run, float)
    if len(p) < 3:
        return run
    whole = resample(run, step)
    back = np.maximum(np.arange(len(p)) - 3, 0)
    on = np.minimum(np.arange(len(p)) + 3, len(p) - 1)
    heading = np.unwrap(np.arctan2(*(p[on] - p[back]).T[::-1]))
    n = int(step // 10)
    cuts = [0]
    while cuts[-1] < len(p) - 1:
        a = cuts[-1]
        b = min(a + n, len(p) - 1)
        turn = np.abs(heading[a:b + 1] - heading[a])
        if turn.max() > ELBOW:
            b = min(max(a + int(np.argmax(turn > ELBOW)), a + SHORT_PIECE // 10), len(p) - 1)
        cuts.append(b)
    if len(cuts) > 2 and cuts[-1] - cuts[-2] < SHORT_PIECE // 20:       # no crumb at the end
        cuts.pop(-2)
    return [tuple(p[k]) for k in cuts] if len(cuts) > len(whole) else whole


STONE_ROADS = ('HarlindonRoad01',)      # paving whose end is drawn as a hard square cap, faded or not
RUTS = 'DirtRoadTracks3'
RUTS_IN, RUTS_OUT = 60.0, 130.0


def _ruts(m, t, ends, lines, name):
    """Where stone paving stops short of a base, the wheel ruts of what goes on over the bare earth: the paving ended in
    a square edge in the open (every paved map of the visual survey, 2026-12-26). Not where the road only meets another."""
    others = [np.asarray(resample(line, 20.0)) for line in lines]
    k = 0
    for i, (p, q) in ends:                                # its end, and a point back along it
        d = math.dist(p, q)
        u, v = (p[0] - q[0]) / d, (p[1] - q[1]) / d
        ahead = [(p[0] + u * s, p[1] + v * s) for s in range(20, int(RUTS_OUT) + 1, 10)]
        if any(t.water[t.cell(*a)] or t.slope[t.cell(*a)] > TRACK_STEEP for a in ahead) or \
                t.start_dist[t.cell(*p)] > ROAD_YARD + 40 and \
                any(j != i and len(o) and np.hypot(o[:, 0] - p[0], o[:, 1] - p[1]).min() < 45 for j, o in enumerate(others)):
            continue
        k += _road_pairs(m, RUTS, [(p[0] - u * RUTS_IN, p[1] - v * RUTS_IN), ahead[-1]], t, f'{name}{k + 1}', 'Roads', 400.0,
                         yard=0.0)
    return k


def _road_pairs(m, template, line, t, name, layer, step, skip=None, yard=None, ends=None):
    """Chained road segments along `line`, ends shared like the retail maps,
    skipped through water, inside start plateaus (`yard` from a base) and where `skip` (a mask) is set. `ends` (a list)
    gathers (end, the point before it) of every stretch."""
    from mapworkshop.mapkit.roads import START, END, ANGLED, ALPHA_JOIN
    yard = ROAD_YARD if yard is None else yard
    def open_(p):
        r = t.cell(*p)              # (no footprints or ruts draped down a cliff face: placement audit 2026-12-09)
        return not (t.water[r] or t.start_dist[r] < yard or (skip is not None and skip[r]) or t.slope[r] > TRACK_STEEP)
    # The open stretches first, then each cut into segments: cut first, a segment with one foot in a base's yard or a
    # bog was dropped whole, so a road's paving ended up to 115 short of its painted bed - and short scraps of it lay
    # between two gaps (seen on every paved map, 2026-12-24).
    # A lump or a trickle no wider than ROAD_BRIDGES is paved over: one steep cell broke the paving, a bite out of the
    # road (25 of them on 18 of 200 surveyed maps, 2026-12-25). Never deep water, a bridge's place, a marsh or a yard -
    # but for a road that clips a yard's edge on its way past: it stopped and began again beside the base (g2248).
    def past(gap):
        d = [t.start_dist[t.cell(*q)] for q in gap]
        return len(gap) * 10.0 <= ROAD_BY_YARD and max(d) < ROAD_YARD and min(d) > ROAD_YARD - 60
    def over(p):
        r = t.cell(*p)
        return not (t.deep[r] or t.start_dist[r] < ROAD_YARD or (skip is not None and skip[r]) or t.slope[r] > ROAD_LUMP
                    or any(math.dist(p, a) + math.dist(p, b) < math.dist(a, b) + 40 for a, b in getattr(t, 'bridges', None) or ()))
    runs, gap = [[]], []
    for p in resample(line, 10.0):
        if open_(p):
            if gap and runs[-1]:
                if past(gap) or len(gap) * 10.0 <= ROAD_BRIDGES and all(over(q) for q in gap):
                    runs[-1] += gap
                else:
                    runs.append([])
            gap = []
            runs[-1].append(p)
        else:
            gap.append(p)
    encoded = []
    k = 0
    # Bends are cut at an angle and a road's ends fade out, as EA's maps mark them (610 of their 1,074 bends, 106 of 282
    # ends). Unmarked, a sharp bend is drawn from the road picture's own bend piece - wheel ruts, on the old stone
    # roads - and an end is cut square in the grass (every road type photographed, 2026-12-24).
    fade = ALPHA_JOIN if layer == 'Roads' else 0
    for a, b, first, last in ((a, b, i == 0, i == len(pts) - 2)
                              for run in runs if (len(run) - 1) * 10.0 >= min(ROAD_SCRAP, 2 * step)
                              for pts in [_cut(run, step)] for i, (a, b) in enumerate(zip(pts, pts[1:]))):
        if math.dist(a, b) < 5:
            continue
        k += 1
        if ends is not None:
            ends += [(a, b)] * first + [(b, a)] * last
        for (x, y), flag, suffix in ((a, START | (fade if first else ANGLED), 'start'), (b, END | (fade if last else ANGLED), 'end')):
            props = [('originalOwner', 3, '/team'), ('uniqueID', 3, f'{name}_{k}_{suffix}'), ('objectLayer', 3, layer)]
            encoded.append(m.encode_object(dict(template=template, x=float(x), y=float(y), z=float(t.z[t.cell(x, y)]),
                                                angle=0., flags=flag, properties=props)).encode())
    if encoded:
        m.chunk('ObjectsList').data += b''.join(encoded)
    return k


def surface_bridges(t, eco_shares, seed, center, players):
    """Stone bridges where a main route fords a river or stream, in settled land (owner 2026-11-29: "a
    distinct lack of bridges on surface maps ... Bridges should be used intelligently based on the map
    design and overall flavor and not overly done ... for more civilized areas and places where it
    makes logical sense that someone took the time to make a bridge").
    - Only over a crossing the route already fords (the ford stays under the deck): the bridge never
      changes where armies can go, so it can't make a choke or seal a way. Not over the sea or a lake.
    - Likelier the more settled the land (a Shire or Gondor crossing most often, the wilds hardly
      ever); each further one half as likely, one beside another seldom - chance, not fixed counts.
      The copies of a mirrored route decide together.
    - Its own dice (seed + 7710). Returns [(bank, bank)] for underground.place_bridges."""
    rivers = [r for r in getattr(t, 'rivers', None) or () if r.get('line')]
    if not rivers or not getattr(t, 'corridors', None):
        return []
    civil = sum(w * _kit(r)['rates'].get('settlement', 0) for r, w in eco_shares.items())
    chance = min(.85, max(.03, .55 * civil))
    river_pts = [(np.asarray(resample(r['line'], 40.0)), r.get('width', 60)) for r in rivers]
    sea = getattr(t, 'sea', None)
    found = []
    for line in t.corridors:
        pts = resample(line, 15.0)
        wet = [bool(t.water[t.cell(*p)]) for p in pts]
        k = 0
        while k < len(pts):
            if not wet[k]:
                k += 1
                continue
            a = k
            while k < len(pts) and wet[k]:
                k += 1
            if a == 0 or k >= len(pts):
                continue
            (x0, y0), (x1, y1) = pts[a - 1], pts[k]
            span = math.dist((x0, y0), (x1, y1))
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            if not 40 <= span <= 520 or min(t.start_dist[t.cell(x0, y0)], t.start_dist[t.cell(x1, y1)]) < START_FLAT:
                continue
            if sea is not None and sea[t.cell(mx, my)]:
                continue
            if not any(np.min(np.hypot(rp[:, 0] - mx, rp[:, 1] - my)) < w / 2 + 80 for rp, w in river_pts):
                continue                                   # a lake or a sea shoal, not a river
            ux, uy = (x1 - x0) / span, (y1 - y0) / span
            ends = ((x0 - ux * 25, y0 - uy * 25), (x1 + ux * 25, y1 + uy * 25))
            key = (round(math.dist((mx, my), center) / 60), round(span / 30))   # mirrored copies share it
            found.append((key, ends))
    if not found:
        return []
    # All by chance, no fixed counts (owner: "make these rules based on probabilities and not hard
    # rules"): each further crossing half as likely as the last bridged one - a few at most, never a
    # spray of them - and one beside another bridge (two routes fording at one place) seldom.
    rng = random.Random(seed + 7710)
    keys = sorted(set(k for k, _ in found))
    rng.shuffle(keys)
    kept, odds_now = [], chance
    for key in keys:
        group = [ends for k, ends in found if k == key]
        mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in group]
        near = any(math.dist(p, ((c[0] + d[0]) / 2, (c[1] + d[1]) / 2)) < 300 for p in mids for c, d in kept)
        if rng.random() < odds_now * (.08 if near else 1.0):
            kept += group
            odds_now *= .5
    return kept


def _roads_by_land(t, lines, civil, mode, seed):
    """Which routes get a drawn road (owner 2026-11-29: "we don't NEED paths between every base
    especially if the map is set in something like a marshland where it doesn't logically make
    sense for there to be many, if any"). Asked-for roads or trails draw every route; Auto draws by
    the land - settled land nearly all, the wilds fewer, a marsh few or none - and never a road whose
    course lies mostly in the water (a bog; a ford or sandbar crossing is fine). The routes stay
    walkable either way; only the drawing changes. Decided BEFORE merging (merge_parallel), so no
    road joins one that is then left out. A mirrored route's copies (equal length) go together."""
    if mode != 'auto':
        return list(lines)
    rng = random.Random(seed + 771)
    keep_p = min(1.0, max(.3, .45 + .8 * civil)) * (.35 if getattr(t, 'marsh', False) else 1.0)
    lens, wet = [], []
    for ln in lines:
        pts = resample(ln, 40.0)
        lens.append(round(sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))))
        wet.append(sum(1 for p in pts if t.water[t.cell(*p)]) / max(len(pts), 1))   # in the water, not beside it
    keep, chosen = {}, []
    for k in sorted(range(len(lines)), key=lambda k: -lens[k]):
        g = lens[k]                                   # a route and its turned copies share a length
        if g not in keep:
            keep[g] = rng.random() < keep_p
        if keep[g] and wet[k] < .45:
            chosen.append(lines[k])
    if not chosen and not getattr(t, 'marsh', False):
        dry = [k for k in sorted(range(len(lines)), key=lambda k: -lens[k]) if wet[k] < .45]
        chosen = [lines[k] for k in dry if lens[k] == lens[dry[0]]] if dry else []   # outside a marsh, at least one road
    return chosen


ROAD_DRY_RUN = 400.0    # of a road cut by water with no way round, only pieces at least this long are kept
ROAD_EASE = 25           # it turns off and comes back this many steps (of 10) from the shore: a bend, not a hook
ROAD_DETOUR = 900.0     # a road goes round to a ford this much further than straight across (and half as far again), no more


def _open_ground(t):
    """Where an army can walk: no cliff, no rock, no water too deep to wade - or on a bridge's deck."""
    from companion.generation import texturing
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    if getattr(t, 'deck', None) is not None:
        walk |= t.deck
    return walk


ROAD_HALF = 26.0        # half the width of the roads the kits use (43-52, the game's roads.ini). Its 95-100 wide stone roads
#                         stepped like stairs on every slope: a strip of road lies at the highest ground under it.
STANDS_BIG = 30.0       # a piece at least this wide both ways is one a road goes round...
STANDS_LONG = 50.0      # ...and so is a length of wall, however thin (a road ran into a tower's old wall: g3000)
LAIR_WIDE = 55.0        # lairs and capturable buildings with no measured footprint


def _standing(m, t, room):
    """The ground under everything big already standing - lairs, capturable buildings, the landmark, houses, ruins -
    and `room` round it. The land's routes are planned before these are placed and the drawn roads leave those routes
    here and there, so 7 of 45 surveyed maps had a road running under a lair, an outpost or a fallen tower
    (2026-12-24)."""
    out = np.zeros(t.z.shape, bool)
    for o in m.objects():
        box = asset_rules.FOOTPRINT.get(o['template'])
        if o.get('flags') or (box is None and 'Lair' not in o['template']):
            continue
        x0, y0, x1, y1 = box[:4] if box else (-LAIR_WIDE, -LAIR_WIDE, LAIR_WIDE, LAIR_WIDE)
        if min(x1 - x0, y1 - y0) < STANDS_BIG and max(x1 - x0, y1 - y0) < STANDS_LONG:
            continue
        ca, sa = math.cos(o.get('angle') or 0.0), math.sin(o.get('angle') or 0.0)
        reach = int((math.hypot(max(-x0, x1), max(-y0, y1)) + room) / CELL) + 1
        r, c = t.cell(o['x'], o['y'])
        part = np.s_[max(r - reach, 0):r + reach + 1, max(c - reach, 0):c + reach + 1]
        dx, dy = t.x[part] - o['x'], t.y[part] - o['y']
        u, v = ca * dx + sa * dy, ca * dy - sa * dx
        out[part] |= (u > x0 - room) & (u < x1 + room) & (v > y0 - room) & (v < y1 + room)
    return out if getattr(t, 'deck', None) is None else out & ~t.deck


def _walkable_roads(t, lines, walk, pieces=False):
    """The drawn roads, each on ground an army can walk from end to end (owner 2026-12-23: "a path through deep
    water that was not fordable ... Paths shouldn't exist where it's not walkable"). A route's course is planned
    before the seas, lakes and rivers have their last depths, so one could end up running into deep water beside
    the real ford. The blocked stretch steps aside to a crossing close by; with none (a long detour laid loops of
    road over the land) the road isn't drawn, or with `pieces` its long dry parts are."""
    S = terrain_module.STRIDE
    room = distance_to_blocked(walk)[::S, ::S]
    tight = room > S * .5               # open all round the coarse cell; wider ways are liked better (cost)
    cost = None

    def clear(p):
        return bool(walk[t.cell(*p)])
    out = []
    for n, line in enumerate(lines):
        pts = resample(line, 10.0)
        ok = [clear(p) for p in pts]
        if all(ok):
            out.append(line)
            continue
        if cost is None:
            zc = t.z[::S, ::S]
            dy, dx = np.gradient(zc, CELL * S)
            cost = 1 + 8 * np.hypot(dx, dy) + 1.5 * t.water[::S, ::S] + 3 * (room < S * 1.5) + np.where(tight, 0.0, 1e6)
        fixed, k = [], 0
        while k < len(pts) and fixed is not None:
            if ok[k]:
                fixed.append(pts[k])
                k += 1
                continue
            e = k
            while e < len(pts) and not ok[e]:
                e += 1
            if not fixed or e >= len(pts):          # it only starts or ends in the water: that end is left off
                k = e
                continue
            # leave and rejoin the course a little way back from the shore, on ground open all round
            i = next((i for i in range(max(len(fixed) - ROAD_EASE, 0), -1, -1)
                      if tight[terrain_module._to_coarse(t, *fixed[i])]), None)
            j = next((j for j in range(min(e + ROAD_EASE, len(pts) - 1), len(pts))
                      if ok[j] and tight[terrain_module._to_coarse(t, *pts[j])]), None)
            path = [] if i is None or j is None else astar(cost, terrain_module._to_coarse(t, *fixed[i]),
                                                          {terrain_module._to_coarse(t, *pts[j])})
            if (not path or not all(tight[c] for c in path)
                    or len(path) * S * CELL > 1.5 * math.dist(fixed[i], pts[j]) + ROAD_DETOUR):
                fixed = None
                break
            way = chaikin([fixed[i]] + [terrain_module._from_coarse(t, r, c) for r, c in path[1:-1]][::2] + [pts[j]], 3)
            fixed = fixed[:i] + list(way)
            k = j + 1
        if fixed and len(fixed) > 2 and all(clear(p) for p in resample(fixed, 10.0)):
            out.append(fixed)
        elif pieces:
            run = []
            for p, good in [*zip(pts, ok), (None, False)]:
                if good:
                    run.append(p)
                    continue
                if (len(run) - 1) * 10.0 >= ROAD_DRY_RUN:
                    out.append(run)
                run = []
    return out


POOL_SHORE = 45.0       # a road going round a pond keeps this far from its shore


def _round_pools(t, lines, walk):
    """A road that wades through a pond, or cuts the end of a lake, goes round it where the way round is short: it was
    walkable, but looked a mistake (g688, g726, 2026-12-25). A river's ford, a strait with no short way round, and a
    marsh's puddles stay as they are. Returns the roads and the still water they now keep out of (None: they don't)."""
    if not lines or t.water_level is None or getattr(t, 'marsh', False):
        return lines, None
    from mapworkshop.mapkit.relief import distance_to
    still = np.asarray(t.water, bool).copy()
    for river in t.rivers:
        half = int(river['width'] / 2 / CELL) + 6
        for p in resample(river['line'], 20.0):
            r, c = t.cell(*p)
            still[max(0, r - half):r + half + 1, max(0, c - half):c + half + 1] = False
    dry, out = None, []
    for line in lines:
        if any(still[t.cell(*p)] for p in resample(line, 10.0)):
            dry = walk & (distance_to(still) * CELL > POOL_SHORE) if dry is None else dry
            fixed = _walkable_roads(t, [line], dry)
            if fixed and math.dist(fixed[0][0], line[0]) < CELL and math.dist(fixed[0][-1], line[-1]) < CELL:
                line = fixed[0]
        out.append(line)
    return out, still if dry is not None and not any(still[t.cell(*p)] for ln in out for p in resample(ln, 10.0)) else None


BRIDGE_REACH = 220.0    # a road that crosses the water within this of a bridge goes over the bridge
BRIDGE_RUN_UP = 50.0    # and comes to it straight for this far


def _over_bridges(t, lines, walk):
    """Roads that cross where a bridge stands go over it, ramp to ramp. Tidying the roads could pull one aside to the
    ford next to the bridge: its paving ran on into the river there, a stub beside the deck (g2597, 2026-12-24)."""
    out = []
    for line in lines:
        for a, b in getattr(t, 'bridges', None) or ():
            span = math.dist(a, b)
            if span < 1:
                continue
            ux, uy = (b[0] - a[0]) / span, (b[1] - a[1]) / span
            pts = resample(line, 10.0)
            along = [(x - a[0]) * ux + (y - a[1]) * uy for x, y in pts]
            side = [abs((y - a[1]) * ux - (x - a[0]) * uy) for x, y in pts]
            near = [-BRIDGE_RUN_UP < u < span + BRIDGE_RUN_UP and v < BRIDGE_REACH for u, v in zip(along, side)]
            k = 0
            while k < len(pts):
                if not near[k]:
                    k += 1
                    continue
                e = k
                while e < len(pts) and near[e]:
                    e += 1
                first, last = along[k], along[e - 1]
                if k and e < len(pts) and min(first, last) < span * .15 and max(first, last) > span * .85:
                    on, off, d = (a, b, 1) if first < last else (b, a, -1)
                    before = (on[0] - d * ux * BRIDGE_RUN_UP, on[1] - d * uy * BRIDGE_RUN_UP)
                    after = (off[0] + d * ux * BRIDGE_RUN_UP, off[1] + d * uy * BRIDGE_RUN_UP)
                    i, j = max(k - 4, 0), min(e + 3, len(pts) - 1)
                    way = chaikin([pts[i], before, on], 2) + chaikin([off, after, pts[j]], 2)
                    if all(walk[t.cell(*q)] for q in resample(way, 10.0)):
                        line = pts[:i] + way + pts[j + 1:]
                    break
                k = e
        out.append(line)
    return out


ROAD_ON = 1300.0        # a road that stops in a field runs on to a base or a road this near by open ground


ROAD_MEET = 75.0       # two road ends this close, and no third road there, are one road


def _met_ends(lines):
    """Roads that meet end to end made one: the turned halves of a fair map's road each ran a little past the middle and
    stopped beside the other, a notch in the paving (g161; visual survey 2026-12-25)."""
    lines = [[tuple(p) for p in ln] for ln in lines]
    joined = True
    while joined:
        joined = False
        for i in range(len(lines)):
            for j in range(i + 1, len(lines)):
                for a, b in ((lines[i], lines[j]), (lines[i][::-1], lines[j]), (lines[i], lines[j][::-1]), (lines[i][::-1], lines[j][::-1])):
                    here = a[-1]
                    if math.dist(here, b[0]) > ROAD_MEET or any(math.dist(here, p) < 2 * ROAD_MEET for k, ln in enumerate(lines)
                                                                if k not in (i, j) for p in resample(ln, 20.0)):
                        continue
                    a, b = ([tuple(p) for p in resample(q, 10.0)] for q in (a, b))
                    if min(len(a), len(b)) < 30:
                        continue
                    # one road only if it goes straight on: two that come in side by side made a hairpin (g3141)
                    into, on = (a[-8][0] - a[-26][0], a[-8][1] - a[-26][1]), (b[25][0] - b[7][0], b[25][1] - b[7][1])
                    if into[0] * on[0] + into[1] * on[1] < .5 * math.hypot(*into) * math.hypot(*on):
                        continue
                    if any(math.dist(here, p) < 2 * ROAD_MEET for p in a[:-30] + b[30:]):
                        continue                            # (a road of theirs goes by here: a junction, not an end)
                    lines[i] = a[:-5] + b[5:]               # (their last 50 each: past one another, or turned aside)
                    del lines[j]
                    joined = True
                    break
                if joined:
                    break
            if joined:
                break
    return lines


def _no_loose_ends(t, lines, walk):
    """No road that just stops in a field (1 map in 20 had one: a route whose way was blocked further on, drawn as far
    as it was dry; visual survey 2026-12-25). It runs on to the nearest base or other road by open ground, or is cut
    back to where it left another road. A base, another road, a ford (a waterside with a road's end on its far side: a
    pool under a crag is no ford, g1992), a marsh or the map's edge ends a road."""
    from mapworkshop.mapkit.relief import distance_to
    S = terrain_module.STRIDE
    wet = distance_to(t.water) * CELL if t.water is not None and t.water.any() else np.full(t.z.shape, 1e6)
    ex, ey = t.extent
    pts = [np.asarray(resample(ln, 10.0), float) for ln in lines]

    def off(p, i):
        """How far `p` is from every other road."""
        return min((float(np.hypot(*(q - p).T).min()) for j, q in enumerate(pts) if j != i and len(q)), default=1e9)

    def fords(p, i):
        return wet[t.cell(*p)] <= 220 and any(math.dist(p, q[e]) < FORD_REACH and wet[t.cell(*q[e])] <= 220
                                              for j, q in enumerate(pts) if j != i and len(q) for e in (0, -1))

    def loose(p, i):
        r = t.cell(*p)
        return (t.start_dist[r] > ROAD_YARD + 60 and not fords(p, i) and off(p, i) > 2 * ROAD_HALF
                and min(p[0], p[1], ex - p[0], ey - p[1]) > 150)
    cost = None
    for i in range(len(pts)):
        for end in (-1, 0):
            if len(pts[i]) < 2 or not loose(pts[i][end], i):
                continue
            if cost is None:
                room = distance_to_blocked(walk)[::S, ::S]
                dy, dx = np.gradient(t.z[::S, ::S], CELL * S)
                cost = (1 + 8 * np.hypot(dx, dy) + 1.5 * t.water[::S, ::S] + 3 * (room < S * 1.5)
                        + np.where(room > S * .5, 0.0, 1e6))
            p = pts[i][end]
            own = pts[i][: -12] if end == -1 else pts[i][12:]
            goals = {terrain_module._to_coarse(t, *q) for j, ln in enumerate(pts) if j != i for q in ln[::S]
                     if math.dist(q, p) < ROAD_ON and (not len(own) or np.hypot(*(own - q).T).min() > 250)}
            goals |= {terrain_module._to_coarse(t, *s) for s in t.starts
                      if math.dist(s, p) < ROAD_ON and (not len(own) or np.hypot(*(own - np.asarray(s)).T).min() > 250)}
            path = astar(cost, terrain_module._to_coarse(t, *p), goals) if goals else []
            if len(path) > 2 and len(path) * S * CELL < 1.6 * ROAD_ON:
                way = chaikin([tuple(p)] + [terrain_module._from_coarse(t, r, c) for r, c in path[1:]][::2]
                              + [terrain_module._from_coarse(t, *path[-1])], 3)
                way = np.asarray(resample(way, 10.0), float)
                if all(walk[t.cell(*q)] or t.start_dist[t.cell(*q)] < ROAD_YARD for q in way):
                    pts[i] = np.concatenate([pts[i], way[1:]] if end == -1 else [way[:0:-1], pts[i]])
                    continue
            order = range(len(pts[i]) - 1, -1, -1) if end == -1 else range(len(pts[i]))
            k = next((k for k in order if not loose(pts[i][k], i)), None)
            pts[i] = pts[i][:0] if k is None else pts[i][:k + 1] if end == -1 else pts[i][k:]
    return [[tuple(q) for q in p] for p in pts if len(p) > 12]


def _touch(lines, others, walk, t):
    """`lines`, each end that stops just short of a road of `others` (or of another of `lines`, when that is `others`)
    carried on to its middle: a path came to a crossing and broke off a few steps before it (g713, 2026-12-26)."""
    out = []
    for i, line in enumerate(lines):
        line = [tuple(p) for p in line]
        for end in (0, -1):
            p, best = line[end], None
            for j, other in enumerate(others):
                if others is lines and j == i or len(other) < 2:
                    continue
                q = min(resample(list(other), 8.0), key=lambda q: math.dist(p, q))
                if best is None or math.dist(p, q) < math.dist(p, best):
                    best = tuple(q)
            if best is None or not 4 < math.dist(p, best) < ROAD_TOUCH:
                continue
            if not all(walk[t.cell(*q)] for q in resample([p, best], 8.0)):
                continue
            line = line + [best] if end == -1 else [best] + line
        out.append(line)
    return out


def distance_to_blocked(walk):
    """Cells to the nearest ground no army can walk."""
    from mapworkshop.mapkit.relief import distance_to
    return distance_to(~walk) if (~walk).any() else np.full(walk.shape, 1e6)


MARSH_WIDE, MARSH_SHARE = 300.0, .22     # marsh ground is a marsh where this share of the land that far round is
MARSH_ROAD_GAP = 250.0  # paved roads stop this far short of marsh ground (a marsh island is all marsh)


ROAD_TOUCH = 70.0       # a road or path ending this near another runs on into it
FORD_REACH = 1100.0     # two road ends at the water within this of each other are the two sides of a ford
SPUR_CLEAR = 400.0      # a spur trail starts outside the pieces of its place within this of the place's centre


def roads_and_trails(m, t, eco_shares, anchors, mode, seed):
    """mode: 'auto' | 'roads' | 'trails' | 'none'. The routes chosen to be drawn (_roads_by_land: by
    the land on Auto, all when asked) are merged where they run side by side (terrain.merge_parallel)
    and become a region-appropriate road (in settled lands, or when asked) or a worn footpath; each
    feature gets a trail to the nearest drawn road. Sets t.road_lines (what the preview and lobby
    minimap draw) and t.paint_track (the painted path; t.track still keeps trees off every route)."""
    rng = random.Random(seed + 760)
    if mode == 'none':
        return dict(road_segments=0, trail_segments=0)
    dominant = max(eco_shares, key=eco_shares.get)
    kit = _kit(dominant)
    road = _installed_roads([kit.get('road')]) or (_installed_roads(['DirtRoadTracks3', 'DirtRoad10']) if kit.get('road') else [])
    trail = _installed_roads([kit.get('trail')]) or _installed_roads(['Footprints', 'FtprintsDrk', 'FtprintsDrk02'])
    civil = sum(w * _kit(r)['rates'].get('settlement', 0) for r, w in eco_shares.items())
    use_road = bool(road) and (mode == 'roads' or (mode == 'auto' and rng.random() < min(.95, .5 + .6 * civil)))
    road_n = trail_n = 0
    walk = _open_ground(t)
    lines = _walkable_roads(t, _roads_by_land(t, t.corridors, civil, mode, seed), walk, pieces=mode != 'auto')
    lines, pools = _round_pools(t, lines, walk)
    # (checked again once merged: the short links that join two roads are new ground, and a road others joined stays)
    half = ROAD_HALF if use_road else 12
    lines = _walkable_roads(t, [ln for _, ln in terrain_module.merge_parallel(lines)], walk & ~_standing(m, t, half + 8),
                            pieces=True)
    # (trodden paths too: they turned in hard corners where paved roads no longer did, g935, g1126)
    open_ = walk if pools is None else walk & ~pools
    lines = _eased(lines, lambda q: bool(open_[t.cell(*q)]))
    lines = _over_bridges(t, lines, walk)
    lines = _no_loose_ends(t, _met_ends(lines), walk & ~_standing(m, t, half + 8))
    lines = _touch(lines, lines, walk, t)
    t.paint_track = None
    t.road_lines = lines             # what is drawn: the preview and the lobby minimap show these
    if lines or mode == 'auto':
        mask = terrain_module._rasterize(t, lines) if lines else np.zeros(t.z.shape, bool)
        from mapworkshop.mapkit.relief import distance_to
        # (the trodden path runs on from the paving's end into the base's worn ground: they stopped 100 apart, 2026-12-24)
        t.paint_track = (terrain_module.worn_from(t, distance_to(mask) * CELL, seed, yard=(.25, .45)) if lines
                         else np.zeros(t.z.shape))
        if use_road and lines and t.track is not None:      # no trees or rocks on the paving
            t.track = np.maximum(t.track, 1 - smoothstep(half, half + 16, distance_to(mask) * CELL))
    # No paving through a marsh (owner 2026-12-01, Echad Tinuen: "stone pathways in a marshland that look
    # out of place"; EA's Dead Marshes have none): there the road goes on as a trodden track.
    from companion.generation import habitat
    from mapworkshop.mapkit.relief import distance_to
    wet = habitat.marsh(t)
    # (a real marsh, not the low strip along any river's bank: paving stopped 250 short of every ordinary ford, a road
    # ending in a field - traced on two maps, 2026-12-24)
    if wet.any():
        wet = wet & (habitat._box_share(wet, int(MARSH_WIDE / CELL)) > MARSH_SHARE)
    boggy = (distance_to(wet) * CELL < MARSH_ROAD_GAP) if wet.any() else None
    paved_ends = []
    for i, line in enumerate(lines):
        if use_road:
            stops = []
            road_n += _road_pairs(m, road[0], line, t, f'Road{i + 1}', 'Roads', ROAD_SEGMENT, skip=boggy, ends=stops)
            paved_ends += [(i, s) for s in stops if boggy is None or not boggy[t.cell(*s[0])]]
            if boggy is not None and trail:
                trail_n += _road_pairs(m, trail[0], line, t, f'Track{i + 1}', 'Trails', TRAIL_SEGMENT, skip=~boggy)
        elif trail:
            trail_n += _road_pairs(m, trail[0], line, t, f'Trail{i + 1}', 'Trails', TRAIL_SEGMENT)
    if use_road and road[0] in STONE_ROADS and _installed_roads([RUTS]):
        _ruts(m, t, paved_ends, lines, 'Ruts')
    # Spur trails to every feature.
    if anchors and lines:
        zc = t.z[::terrain_module.STRIDE, ::terrain_module.STRIDE]
        dy, dx = np.gradient(zc, CELL * terrain_module.STRIDE)
        steep = np.hypot(dx, dy)
        # a path goes round a cliff, not up it (placement audit 2026-12-09: footprints on slopes up to 3.9)
        cost = 1 + 8 * steep + 300 * (steep > TRACK_STEEP) + 80 * t.deep[::terrain_module.STRIDE, ::terrain_module.STRIDE]
        # A path wanders like the roads do (terrain._corridors): on flat ground a
        # plain slope cost ran it ruler-straight to the village or site.
        from mapworkshop.mapkit.earth import fbm
        S = terrain_module.STRIDE
        fair = getattr(t, 'fair', False)          # a mirrored map: the same wander in every share
        nx, ny = (t.sx, t.sy) if fair else (t.x, t.y)
        wander = fbm(nx[::S, ::S], ny[::S, ::S], scale=650, seed=seed + 761, octaves=2)
        cost = cost + 4.0 * (wander + 1) ** 2
        # and round a signature place, not through it (a village's track ran through its ring of stones: g2147, 2026-12-24)
        for sx, sy, reach in getattr(t, 'signature_places', ()):
            cost = cost + 60.0 * (np.hypot(t.x[::S, ::S] - sx, t.y[::S, ::S] - sy) < reach * .95)
        # nor through anything else that stands (a path ran between a monument's stone tables: g900, 2026-12-25)
        cost = cost + 40.0 * _standing(m, t, 24)[::S, ::S]
        route = (t.paint_track > .5)[::terrain_module.STRIDE, ::terrain_module.STRIDE]   # the drawn roads, not every route
        goals = set(map(tuple, np.argwhere(route)))
        spurs = []
        # A path comes up to a place, not through it: it starts outside the houses, tents, ruin walls and lair pieces
        # round its anchor (a road probe of 24 maps, 2026-12-08: spurs ran to each place's centre through its
        # buildings - houses, tents and ruin walls standing on the trail).
        occupied = asset_rules.Occupied(m.objects(), margin=14.0)
        for j, (ax, ay) in enumerate(anchors):
            if not goals:
                break
            path = astar(cost, terrain_module._to_coarse(t, ax, ay), goals)
            if len(path) < 3:
                continue
            line = chaikin([terrain_module._from_coarse(t, r, c) for r, c in path][::2] + [terrain_module._from_coarse(t, *path[-1])], 3)
            # bent on a fair map too: a path is only paint (owner 2026-12-01: Mirror is equal play, not identical
            # copies), and unbent the A* ran dead straight in its eight directions there (review 2026-12-12)
            line = terrain_module._wind(t, line, seed + 762 + j)
            line = resample(line, 15.0)
            inside = [k for k, q in enumerate(line) if math.dist(q, (ax, ay)) < SPUR_CLEAR and q in occupied]
            if inside:
                line = line[inside[-1] + 1:]
            if len(line) < 3 or not all(walk[t.cell(*q)] for q in line):
                continue                      # no trail to a place across deep water or a cliff
            line = _touch([line], lines + spurs, walk, t)[0]
            spurs.append(line)
            # the next place's path may join this one: three hamlets' paths ran side by side to one road, weaving
            # over each other four times (g3318, 2026-12-25)
            goals.update(terrain_module._to_coarse(t, *q) for q in line)
            if trail:
                trail_n += _road_pairs(m, trail[0], line, t, f'Path{j + 1}', 'Trails', TRAIL_SEGMENT)
        if spurs:
            mask = terrain_module._rasterize(t, spurs)
            from mapworkshop.mapkit.relief import distance_to
            d = distance_to(mask) * CELL
            t.track = np.maximum(t.track, (1 - smoothstep(10, 34, d)) * .75)
            t.paint_track = np.maximum(t.paint_track, (1 - smoothstep(10, 34, d)) * .75)
    return dict(road_segments=road_n, trail_segments=trail_n, road=road[0] if use_road else None)


# A landmark at the heart of the map: what a player remembers it by.
LANDMARKS = {
    'gondor': (['OsgiliathStatue01', 'OsgiliathStatue04'], ['OsgiliathPillar01', 'OsgiliathRubble02', 'OsgiliathRuin22', 'OsgiliathPillar02']),
    'rohan': (['OsgiliathStatue01'], ['OsgiliathRuin09', 'OsgiliathRubble01', 'Urn01']),
    'lothlorien': (['LothlorienStatue01', 'LothlorienStatue02'], ['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11']),
    'mirkwood': (['DolGulTower2', 'DolGulTower'], ['HarlindonRuin09', 'HarlindonRuin10', 'Cocooned02']),
    'fangorn': (['HarlindonRuin14'], ['HarlindonRuin09', 'HarlindonRuin11']),
    'isengard': (['MBMMStatue1'], ['MinasMorgulRubble01', 'CartWreck', 'Skeleton']),
    'mordor': (['DolGulTower3', 'MBMMStatue1'], ['MinasMorgulRubble01', 'MinasMorgulRubble02', 'Skeleton', 'DragonBones']),
    'moria': (['DurinsTower01', 'SnowyStatue01'], ['DwarvishRuinSnow05', 'DwarvishRuinSnow07']),
    'erebor': (['Erebortower', 'SnowyStatue02'], ['DwarvishRuinSnow05', 'DwarvishRuinSnow06', 'EreborCart01']),
    'dale': (['DaleFountain'], ['Daleprops1', 'Daleprops2', 'Urn01']),
    'fornost': (['FornostBrokenStatue1', 'HarlindonRuin05', 'GondorAmonHenB5'], ['FornostBrokenStatue2', 'FornostBrokenStatue3', 'HarlindonRuin09']),
    'ettenmoors': (['ElvenRuinSnowy03', 'SnowyStatue03'], ['GiantSkull02', 'DwarvishRuinSnow05']),
    'harad': (['Easterling_Tower'], ['Easterling_Banner2', 'Urn01', 'OsgiliathRubble02', 'DragonBones']),
    'rhun': (['Easterling_Tower'], ['Easterling_Banner', 'Easterling_Banner4', 'Urn02']),
    'shire': (['TowerHills_TowerA', 'TowerHills_TowerC'], ['ShireParty01', 'ShireFood01', 'Shiresign01', 'Barrel']),   # the White Towers' hills, not a water mill on a summit
    'neutral': (['OsgiliathStatue02', 'HarlindonRuin03'], ['HarlindonRuin09', 'OsgiliathRubble02', 'Urn01']),
}


def landmark(m, t, eco_shares, blocked, seed, objectives):
    """Raise one landmark - a broken statue, a fallen tower, a fountain -
    on the map's summit (hill, plateau, crater) or, failing that, as near
    the centre as the roads and water allow. Central, so fair to all.
    Returns (kind, x, y) or None."""
    rng = random.Random(seed + 2100)
    if rng.random() < .15:
        return None
    region = max(eco_shares, key=eco_shares.get)
    main, accents = LANDMARKS.get(region, LANDMARKS['neutral'])
    main, accents = _installed(main), _installed(accents)
    if not main:
        return None
    form = getattr(t, 'form', {}) or {}
    ex, ey = t.extent
    # Natural and Wild: where the landform's own middle is, off the centre (terrain.build, `loose`).
    cx, cy = form.get('summit') or (form.get('center') if getattr(t, 'loose', False) else None) or (ex / 2, ey / 2)
    # It stands on level ground (FAULTS O-4: a Dol Guldur tower half sunk in a slope - the slope was read at its
    # centre only): the ground under its largest piece rises no more than asset_rules.LANDMARK_LEVEL across.
    big = max(main, key=lambda n: max(abs(v) for v in asset_rules.FOOTPRINT.get(n, (0, 0, 0, 0, 0))[:4]))
    best = None
    for k in range(700):
        if k == 400 and best and best[0] < .5:
            break                               # (else further out: a base in the middle left a statue quite alone, g2126)
        rr = 0 if k == 0 else (k / 400) ** .5 * 650 if k < 400 else rng.uniform(650, 1300)
        a = rng.random() * math.tau
        x, y = cx + rr * math.cos(a), cy + rr * math.sin(a)
        r, c = t.cell(x, y)
        if blocked[r, c] or t.water[r, c] or t.slope[r, c] > .4 or t.corridor_dist[r, c] < 120:
            continue
        (rs, cs), near = t.window(x, y, 110)
        if t.water[rs, cs][near < 110].any():       # dry all round it, not at its middle only
            continue
        if t.slope[rs, cs][near < 100].max(initial=0.0) > .8:     # (a tomb hung over a cliff's lip, g2169)
            continue
        if any(math.hypot(x - a2, y - b2) < d + 120 for a2, b2, d in objectives):
            continue
        if asset_rules.unevenness(t, big, x, y, math.atan2(ey / 2 - y, ex / 2 - x)) > asset_rules.LANDMARK_LEVEL:
            continue
        # ...with free ground round it for what belongs there: a tower stood bare beside farm sites that had taken it all
        (rs, cs), near = t.window(x, y, 170)
        taken = float(blocked[rs, cs][near < 170].mean())
        if best is None or taken < best[0]:
            best = (taken, x, y)
        if taken < .15:
            break
    if best is None:
        return None
    x, y = best[1:]
    b = _Builder(m, t, blocked, rng, seed)
    piece = rng.choice(main)
    size = 2.2 if SLIGHT.match(piece) else None
    whole = None
    if rng.random() < .9:
        t.flatten_pad(x, y, 170, 300)
        t.regrade()
        whole = monuments.plan(t, blocked, rng, x, y, region, piece, size)
    angle = whole[2] if whole else math.atan2(ey / 2 - y, ex / 2 - x)
    if not b.put(piece, x, y, 'Landmark', radius=60, angle=angle, max_slope=.45, scale=size):
        return None
    court = [q for q in accents or () if _wall_length(q)]
    if whole:
        monuments.raise_(b, rng, whole, x, y, layer='Landmark')
        accents = [q for q in accents or () if q not in court]
    elif court:                                # its court's walls, meeting at the corners, not a length standing alone
        _fallen_house(rng, b, x, y, court, angle, room=rng.uniform(70, 110), layer='Landmark')
        accents = [q for q in accents if q not in court]
    if b.count < 4:                          # (where no wall found room too: a statue stood alone in a field, g2807)
        urns = [q for q in accents or () if q.startswith('Urn')]
        box = asset_rules.FOOTPRINT.get(piece, (-30, -30, 30, 30, 0))
        t.flatten_pad(x, y, 150, 270)
        t.regrade()
        _attend(b, rng, x, y, angle, rng.choice(urns if urns and rng.random() < .4 else _installed(TOMB_COLUMNS)),
                reach=max(88.0, max(abs(v) for v in box[:4]) + 48), layer='Landmark')
    for _ in range(rng.randint(5, 9)):
        a, d = rng.random() * math.tau, rng.uniform(90, 220)
        strewn = [q for q in accents or () if not q.startswith('Urn')]       # (urns are set out, not strewn over a field)
        if strewn and not (whole and rng.random() < .6):
            piece = rng.choice(strewn)
            b.put(piece, x + d * math.cos(a), y + d * math.sin(a), 'Landmark', radius=24, max_slope=.5)
    objectives.append((x, y, 260.0))
    return (region, x, y)


def pass_ruins(m, t, eco_shares, blocked, seed):
    """An uneven-teams pocket's passes drawn as 'ruin' (pocket.build): the
    stubs of an old border wall either side of the way - the region's own
    ruins, a few broken lengths and rubble, always outside the open way so
    the pass stays as wide as it was made. Returns how many pieces."""
    pocket = (getattr(t, 'form', None) or {}).get('pocket') or {}
    ways = [w for w in pocket.get('ways', []) if w['style'] == 'ruin']
    if not ways:
        return 0
    rng = random.Random(seed + 6750)
    region = max(eco_shares, key=eco_shares.get)
    kit = _kit(region).get('ruin') or _kit('neutral').get('ruin') or {}
    main, rubble = _installed(kit.get('main', [])), _installed(kit.get('rubble', []))
    if not main:
        return 0
    b = _Builder(m, t, np.zeros(t.z.shape, bool), rng, seed + 6751)
    for w in ways:
        (px, py), a, half = w['at'], w['angle'], w['width'] / 2
        nx, ny = -math.sin(a), math.cos(a)           # across the way
        for side in (-1, 1):
            for k in range(rng.randint(2, 3)):
                d = half + rng.uniform(50, 130)
                f = rng.uniform(-w['length'] * .25, w['length'] * .25)
                x = px + side * d * nx + f * math.cos(a)
                y = py + side * d * ny + f * math.sin(a)
                # Wall lengths run across the way's line, like the wall it was.
                piece = rng.choice(main)
                b.put(piece, x, y, 'Ruins', radius=55, max_slope=.8,
                      angle=asset_rules.along(piece, a + math.pi / 2) + rng.uniform(-.25, .25))
            if rubble:
                for k in range(rng.randint(1, 3)):
                    d = half + rng.uniform(10, 60)
                    x = px + side * d * nx + rng.uniform(-80, 80) * math.cos(a)
                    y = py + side * d * ny + rng.uniform(-80, 80) * math.sin(a)
                    b.put(rng.choice(rubble), x, y, 'Ruins', radius=25, max_slope=.8)
    return b.count
