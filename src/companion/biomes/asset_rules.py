"""Rules for where each asset may go (roadmap 1.0, P1 polish; owner 2026-12-07: "be very thorough and careful about
the rules for where each individual asset goes and how each one works").

This first part covers the scenes copied from the official and community maps (scene_library). A scene is set
down whole on open, nearly level ground, so it may not hold a piece that only made sense in the terrain of
the map it came from. White Zabad-abad (owner, 2026-12-03: "random rock walls, waterfalls to nowhere", "the
mountain around the large gate ... awkward at best") showed mountain-face meshes, a mountain gate and dry
waterfalls standing on a flat field.

NOT_IN_SCENES lists those pieces with the reason; a scene holding any of them is left out (its other pieces were
composed round it). Made by local/scratch/scene_audit.py + scene_unfit.py from each model's bounds
(mapworkshop.render.footprint.bounds), then read through by hand:
- needs its own terrain or setting: falls and their haze (they need a cliff and water at both ends, and are
  placed only where a placer makes both), mountain and cliff-edge meshes, gates and walls built into a mountain
  or a city (Minas Tirith, Helm's Deep, Cirith Ungol, Isengard, the Grey Havens), Moria's interior modules,
  bridges, stairs and walkways that need two levels, dock segments hundreds of units long, unique set pieces
  (Barad-dur, Fornost's falling tower), test objects (TEMP_Sphere, a create-a-hero skull);
- floats: a base 50+ above the ground (built to stand on something that isn't there);
- sunk into a slope: a base 60+ below the ground (built into a hillside);
- towers over 240 or wider than 420: out of scale with an open field.
Kept although flagged: banners, cocoons and the Dol Guldur catwalk hang from their own scene's walls, webs and
towers; a catapult wreck lies on the ground; reef fish float in water.
"""

NOT_IN_SCENES = {
    'AtmosphereDome': 'needs its own terrain or setting; towers (639); huge (1279)',
    'BaradDur': 'needs its own terrain or setting; floats (base 688); towers (925)',
    'BaradDur1': 'needs its own terrain or setting; floats (base 688); towers (925)',
    'BaradDur2': 'needs its own terrain or setting; floats (base 590); towers (699)',
    'BaradDur3': 'needs its own terrain or setting; floats (base 467); towers (614)',
    'BaradDur4': 'needs its own terrain or setting; floats (base 397); towers (498)',
    'BaradDur5': 'needs its own terrain or setting; floats (base 157); towers (423)',
    'BaradDur6': 'needs its own terrain or setting; floats (base 57)',
    'BaradDur8': 'needs its own terrain or setting; floats (base 517); towers (614)',
    'BaradDur9': 'needs its own terrain or setting; floats (base 199); towers (382)',
    'BlueMountainsGateDoors': 'needs its own terrain or setting',
    'BlueMountainWall': 'needs its own terrain or setting',
    'BlueMoutainBridge': 'needs its own terrain or setting; sunk into a slope (base -170); huge (422)',
    'BlueMtnArch01': 'needs its own terrain or setting',
    'BlueMtnMainGate': 'needs its own terrain or setting; sunk into a slope (base -187); huge (516)',
    'BlueMtnMountainLarge': 'needs its own terrain or setting; sunk into a slope (base -74); towers (333)',
    'BlueMtnMountainOpen': 'needs its own terrain or setting; floats (base 58); towers (467); huge (483)',
    'CaHero_Skull': 'needs its own terrain or setting',
    'CelduinDockSegmentA': 'needs its own terrain or setting; huge (514)',
    'CelduinDockSegmentB': 'needs its own terrain or setting; huge (614)',
    'CelduinDockSegmentC': 'needs its own terrain or setting; huge (816)',
    'CelduinDockSegmentE': 'needs its own terrain or setting; huge (616)',
    'CelduinDockSegmentI': 'needs its own terrain or setting; huge (885)',
    'CelduinDockSegmentK': 'needs its own terrain or setting; huge (616)',
    'CelduinDockSegmentO': 'needs its own terrain or setting',
    'CelduinDockSegmentQ': 'needs its own terrain or setting; huge (476)',
    'CelduinDockSegmentR': 'needs its own terrain or setting; huge (476)',
    'CelduinDrawBridge01': 'needs its own terrain or setting',
    'DaleBridge': 'needs its own terrain or setting',
    'EBMineCartB': 'needs its own terrain or setting',
    'EreborBridge': 'needs its own terrain or setting',
    'Ereborcatapult': 'needs its own terrain or setting; sunk into a slope (base -61)',
    'EreborCeiling02': 'needs its own terrain or setting; floats (base 100)',
    'EreborDestructableDoor': 'needs its own terrain or setting',
    'EreborEdge': 'needs its own terrain or setting',
    'EreborEdgeBridge': 'needs its own terrain or setting',
    'EreborEdgeCorner': 'needs its own terrain or setting',
    'EreborEdgeEnd': 'needs its own terrain or setting',
    'EreborEdgeNiche': 'needs its own terrain or setting',
    'EreborEdgeSpout': 'needs its own terrain or setting',
    'EreborEdgeWall': 'needs its own terrain or setting',
    'EreborMountainOpen': 'needs its own terrain or setting; sunk into a slope (base -82); towers (333); huge (480)',
    'EreborTrack': 'needs its own terrain or setting',
    'EreborTrackDown': 'needs its own terrain or setting',
    'EreborTrackEnd': 'needs its own terrain or setting',
    'EreborTrackMiddle': 'needs its own terrain or setting; floats (base 150)',
    'EreborTrackTurn': 'needs its own terrain or setting',
    'EreborWell': 'floats (base 57)',
    'Fornost_FallingTower': 'needs its own terrain or setting; towers (258)',
    'FornostSuperWeapon': 'needs its own terrain or setting',
    'ForStronghold': 'needs its own terrain or setting',
    'GBGHBase': 'huge (1462)',
    'GBGHDecWallEA': 'sunk into a slope (base -150)',
    'GBGHDecWallEB': 'sunk into a slope (base -150)',
    'GBGHGenTowI': 'towers (242)',
    'GBGHSeaSideA': 'needs its own terrain or setting',
    'GBGHSeaSideB': 'needs its own terrain or setting',
    'GBGHShipYard': 'needs its own terrain or setting; huge (885)',
    'GBGHWallB': 'sunk into a slope (base -150)',
    'GBGHWallTowA': 'needs its own terrain or setting; sunk into a slope (base -150)',
    'GBGHWallTowC': 'needs its own terrain or setting; sunk into a slope (base -150)',
    'GBWTopStair': 'needs its own terrain or setting',
    'HelmsDeepdiStair1': 'needs its own terrain or setting; huge (638)',
    'HelmsDeepdiWall1': 'needs its own terrain or setting',
    'HelmsDeepdwStairsA2': 'needs its own terrain or setting',
    'HelmsDeepGatehouseLeft': 'needs its own terrain or setting',
    'HelmsDeepGatehouseRight': 'needs its own terrain or setting',
    'HelmsDeepkiSectionA5': 'needs its own terrain or setting',
    'HelmsDeepkiSectionB': 'needs its own terrain or setting',
    'HelmsDeepRampart03': 'needs its own terrain or setting',
    'HelmsDeepRampart04': 'needs its own terrain or setting; floats (base 94)',
    'HelmsDeepSectionAi': 'needs its own terrain or setting',
    'HighPass_FallingIceTower': 'needs its own terrain or setting; towers (321)',
    'InvisibleCollision01': 'needs its own terrain or setting',
    'IronHillsCulvert01': 'needs its own terrain or setting',
    'IsengardCastleGate1': 'needs its own terrain or setting',
    'IsengardCastleGate2': 'needs its own terrain or setting',
    'IsengardDam': 'needs its own terrain or setting',
    'LavaBridge': 'needs its own terrain or setting',
    'Lavafall01': 'needs its own terrain or setting',
    'MenWallPosternGateSmall': 'needs its own terrain or setting',
    'MinisGate2': 'needs its own terrain or setting',
    'MinisGate4R': 'needs its own terrain or setting',
    'MinisGate5': 'needs its own terrain or setting',
    'MinisGate7': 'needs its own terrain or setting',
    'MinisStoneGuard1': 'needs its own terrain or setting',
    'MinisStoneGuard2': 'needs its own terrain or setting',
    'MinisWallBR': 'needs its own terrain or setting',
    'MinisWallBuilding01': 'needs its own terrain or setting',
    'MinisWallBuilding02': 'needs its own terrain or setting',
    'MinisWallBuilding03': 'needs its own terrain or setting',
    'MinisWallBuilding04': 'needs its own terrain or setting',
    'MordorCirithUngolBridgeB': 'needs its own terrain or setting; floats (base 41)',
    'MordorCirithUngolGateDoor': 'needs its own terrain or setting',
    'MordorCirithUngolTowerC': 'needs its own terrain or setting; floats (base 105)',
    'MordorCirithUngolTowerC_Prop': 'needs its own terrain or setting; floats (base 105)',
    'MordorCirithUngolWallA': 'needs its own terrain or setting; floats (base 107)',
    'MordorCirithUngolWallD': 'needs its own terrain or setting; floats (base 107)',
    'MordorCirithUngolWallE': 'needs its own terrain or setting; floats (base 105)',
    'MordorCirithUngolWallJ': 'needs its own terrain or setting; floats (base 107)',
    'MordorCirithUngolWallN': 'needs its own terrain or setting; floats (base 108)',
    'MoriaModuleCorridorStraightA1': 'needs its own terrain or setting',
    'MoriaModuleCorridorStraightA2': 'needs its own terrain or setting',
    'MoriaModuleCorridorStraightA3': 'needs its own terrain or setting',
    'MoriaModuleDwarvenCorridorArch': 'needs its own terrain or setting; floats (base 48)',
    'MoriaModuleDwarvenCorridorStairsA': 'needs its own terrain or setting',
    'MoriaModuleDwarvenCorridorStraightA': 'needs its own terrain or setting',
    'MoriaModuleDwarvenGreatHallColumnC': 'needs its own terrain or setting',
    'MoriaModuleDwarvenThroneColumn': 'needs its own terrain or setting',
    'MoriaModuleDwarvenThroneRoom': 'needs its own terrain or setting; huge (635)',
    'MoriaModuleDwarvenTrollPitA1': 'needs its own terrain or setting; towers (241); huge (439)',
    'MoriaModuleDwarvenTrollPitA3': 'needs its own terrain or setting',
    'MoriaModuleDwarvenTrollPitA5': 'needs its own terrain or setting',
    'MoriaModuleMineStraightAMid': 'needs its own terrain or setting',
    'MoriaModuleMineStraightC2': 'needs its own terrain or setting',
    'MoriaModuleMineStraightC3': 'needs its own terrain or setting',
    'OsgiliathBridge2Center': 'needs its own terrain or setting; sunk into a slope (base -128)',
    'OsgiliathBridge2Left': 'needs its own terrain or setting; sunk into a slope (base -128)',
    'OsgiliathBridgeCenter': 'needs its own terrain or setting; sunk into a slope (base -128)',
    'OsgiliathStairs01': 'needs its own terrain or setting',
    'OsgiliathStairs02': 'needs its own terrain or setting',
    'OsgiliathStairs03': 'needs its own terrain or setting',
    'RivendellWaterfall01': 'needs its own terrain or setting; towers (305)',
    'RivendellWaterfall02': 'needs its own terrain or setting; towers (311)',
    'RivGTower': 'needs its own terrain or setting',
    'RivRHall': 'needs its own terrain or setting',
    'RivRTower': 'needs its own terrain or setting',
    'RivWalkCurv': 'needs its own terrain or setting',
    'RivWalkCurvT': 'needs its own terrain or setting; floats (base 52)',
    'RivWalkCurvT1': 'needs its own terrain or setting; floats (base 52)',
    'RivWalkRamp': 'needs its own terrain or setting',
    'RivWalkway': 'needs its own terrain or setting',
    'RivWalkway3': 'needs its own terrain or setting',
    'RivWalkway3T': 'needs its own terrain or setting; floats (base 52)',
    'RivWalkwayT1': 'needs its own terrain or setting; floats (base 52)',
    'TEMP_Sphere': 'needs its own terrain or setting',
    'Tower_FromZeroHourThatCanTopple': 'needs its own terrain or setting',
    'Waterfall1': 'needs its own terrain or setting',
    'Waterfall2': 'needs its own terrain or setting',
    'Waterfall3': 'needs its own terrain or setting',
    'WaterfallC01': 'needs its own terrain or setting',
    'WaterfallC02': 'needs its own terrain or setting',
    'WaterfallC03': 'needs its own terrain or setting',
    'WaterfallC04': 'needs its own terrain or setting',
    'WeathertopStair': 'needs its own terrain or setting',
    'WideWaterfall01': 'needs its own terrain or setting',
    'WtrflHaze': 'needs its own terrain or setting',
    'WtrflSteam': 'needs its own terrain or setting',
}

# Templates the game's own files can't draw (local/scratch/asset_audit.py, 2026-12-07: every template the
# generator names, its model loaded and its textures looked up): never placed by anything. Particle proxies
# (p_* models: WtrflHaze, BigDustCloud...) are drawn by their particle systems and aren't listed.
BROKEN = {
    'BlueMtnWheel': 'its model bb_wheel is not in the game files',
    'Flag01': 'its texture pg03.tga is not in the game files (a magenta flag)',
    'RuinStone01': 'its texture bib.tga is not in the game files',
    'MordorBaseDefenceFoundation': 'its model obbfoundationx is not in the game files',
}
NOT_IN_SCENES.update(BROKEN)


def scene_fits(items):
    """A scene may be set down on open ground: none of its pieces needs a setting the open ground can't give."""
    return not any(it[0] in NOT_IN_SCENES for it in items)


# Snow is part of some models (snow on a rock's top, a spruce's boughs, a ruin's ledges). Such a thing reads as wrong
# anywhere the ground has no snow (owner 2026-12-07: "Does snow underground make sense? Seems odd to me like grass
# underground"). On surface maps of the snowy regions most of them stood on bare grass: Moria, Erebor and Ettenmoors
# maps (local/scratch/snow_probe.py) had 160-500 snow-capped shrubs, trees, rocks and ruins with no snow within 40,
# some on maps with no snow at all. EA puts 60% of its snow-capped objects on snow and most of the rest beside it
# (the catalogue: local/wip/catalogue). Each gets its plain twin - where the game has it, the same mesh without the
# snow (identical bounds: the lairs, ruined tower, Osgiliath and Gondor pieces, statues, most rocks, two shrubs);
# otherwise a plain piece of about its size from the same region's kit. A snow lair is a child of the plain lair
# (same gameplay, only the look differs).
SNOW_TWINS = {
    'CaveTrollLairSnow': ['CaveTrollLair'], 'MoriarGoblinLairSnow': ['MoriarGoblinLair'],
    'RuinedTowerSnow': ['RuinedTower'], 'RivGazebo_S': ['RivGazebo'],
    **{f'GondorBuildingGenericNew0{i}Snow': [f'GondorBuildingGenericNew0{i}Rubble'] for i in range(1, 9)},
    **{f'OsgiliathRubble0{i}Snow': [f'OsgiliathRubble0{i}'] for i in range(1, 5)},
    **{f'OsgiliathRuin{i:02d}Snow': [f'OsgiliathRuin{i:02d}'] for i in range(1, 25)},
    'SnowyStatue01': ['OsgiliathStatue03'], 'SnowyStatue02': ['GondorAmonHenS3'], 'SnowyStatue03': ['GondorAmonHenS4'],
    'SnowyShrub01': ['EttenmoorsShrub02'], 'SnowyShrub02': ['EttenmoorsShrub03'], 'SnowyShrub03': ['EttenmoorsShrub03'],
    'SnowyShrub04': ['EttenmoorsShrub03'], 'SnowyShrub05': ['EttenmoorsShrub01'],
    'SnowyRock03': ['DarkRockGrey03'], 'SnowyRock05': ['RockGrey05'], 'SnowyRock06': ['DarkRockGrey06'],
    'SnowyRock09': ['DarkRockGrey09'], 'SnowyRock10': ['DarkRockGrey10'], 'SnowyRock13': ['DarkRockGrey13'],
    'SnowyRock16': ['DarkRockGrey16'], 'SnowyRock18': ['DarkRockGrey18'],
    **{f'SnowyRock{i:02d}': ['DarkRockGrey02', 'DarkRockGrey07', 'DarkRockGrey17'] for i in (2, 7, 17, 19)},
    **{f'SnowyRock{i:02d}': ['DarkRockGrey05', 'DarkRockGrey14', 'DarkRockGrey08'] for i in (4, 8, 11, 14, 15)},
    **{f'TreeSnowySpruce0{i}': ['TreeIronHills01', 'TreeIronHills03', 'TreeIronHills04'] for i in range(1, 5)},   # conifers
    'TreeSnowyDead01': ['TreeDead01'], 'TreeSnowyDead02': ['TreeDead02'], 'TreeSnowyDead03': ['TreeIronHillsDead02'],
    'TreeSnowyDead04': ['TreeDead07'], 'TreeSnowyDead05': ['TreeDead07', 'TreeDead01'],
    'TreeSnowyDead06': ['TreeIronHillsDead01'], 'TreeSnowyDead07': ['TreeIronHillsDead02'],
    'TreeSnowyDead08': ['TreeIronHillsDead02'], 'TreeSnowyDeadLog01': ['TreeIronHillsDeadLog01'],
    # (the big dwarf ruins: BlueMtnColD is a fallen column beside its stump - the Blue Mountains wall pieces have open
    # undersides and read as tables on open ground; local/scratch/review/dwruin)
    'DwarvishRuinSnow01': ['TombColumn01', 'TombColumn04'], 'DwarvishRuinSnow04': ['BlueMtnColD', 'BlueMtnRubble2'],
    'DwarvishRuinSnow02': ['BlueMtnRubble2'], 'DwarvishRuinSnow03': ['BlueMtnColD'],
    **{f'DwarvishRuinSnow0{i}': ['BlueMtnRubble', 'TombColumn02', 'TombColumn03'] for i in (5, 6, 7)},
    **{f'ElvenRuinSnowy0{i}': ['HarlindonRuin03'] for i in (1, 2, 3)},
}
# Each one's largest side at scale 1 (width or height; from the catalogue's model bounds), so a twin of another
# size is scaled to the same bulk (a dwarf gate ruin's twin stump at 1x stood like a pillar; a spruce keeps its height).
SNOW_SIZE = {
    'BlueMtnColD': 161.6, 'BlueMtnRubble': 50.9, 'BlueMtnRubble2': 55.0, 'CaveTrollLair': 112.1,
    'CaveTrollLairSnow': 112.1, 'DarkRockGrey02': 56.5, 'DarkRockGrey03': 87.3, 'DarkRockGrey05': 135.9,
    'DarkRockGrey06': 73.7, 'DarkRockGrey07': 92.0, 'DarkRockGrey08': 75.7, 'DarkRockGrey09': 60.1,
    'DarkRockGrey10': 57.4, 'DarkRockGrey13': 92.3, 'DarkRockGrey14': 112.9, 'DarkRockGrey16': 88.2,
    'DarkRockGrey17': 66.4, 'DarkRockGrey18': 74.8, 'DwarvishRuinSnow01': 62.4, 'DwarvishRuinSnow02': 59.4,
    'DwarvishRuinSnow03': 89.9, 'DwarvishRuinSnow04': 83.3, 'DwarvishRuinSnow05': 26.4, 'DwarvishRuinSnow06': 19.4,
    'DwarvishRuinSnow07': 48.3, 'ElvenRuinSnowy01': 110.3, 'ElvenRuinSnowy02': 115.1, 'ElvenRuinSnowy03': 92.7,
    'EttenmoorsShrub01': 19.6, 'EttenmoorsShrub02': 16.6, 'EttenmoorsShrub03': 24.1, 'GondorAmonHenS3': 46.9,
    'GondorAmonHenS4': 43.3, 'GondorBuildingGenericNew01Rubble': 96.9, 'GondorBuildingGenericNew01Snow': 96.9,
    'GondorBuildingGenericNew02Rubble': 123.6, 'GondorBuildingGenericNew02Snow': 123.6,
    'GondorBuildingGenericNew03Rubble': 105.1, 'GondorBuildingGenericNew03Snow': 105.1,
    'GondorBuildingGenericNew04Rubble': 134.5, 'GondorBuildingGenericNew04Snow': 134.5,
    'GondorBuildingGenericNew05Rubble': 123.2, 'GondorBuildingGenericNew05Snow': 123.2,
    'GondorBuildingGenericNew06Rubble': 101.9, 'GondorBuildingGenericNew06Snow': 101.9,
    'GondorBuildingGenericNew07Rubble': 97.2, 'GondorBuildingGenericNew07Snow': 97.2,
    'GondorBuildingGenericNew08Rubble': 104.1, 'GondorBuildingGenericNew08Snow': 104.1, 'HarlindonRuin03': 98.6,
    'MoriarGoblinLair': 77.1, 'MoriarGoblinLairSnow': 77.1, 'OsgiliathRubble01': 141.5,
    'OsgiliathRubble01Snow': 141.5, 'OsgiliathRubble02': 131.7, 'OsgiliathRubble02Snow': 131.7,
    'OsgiliathRubble03': 138.8, 'OsgiliathRubble03Snow': 138.9, 'OsgiliathRubble04': 131.0,
    'OsgiliathRubble04Snow': 130.4, 'OsgiliathRuin01': 88.6, 'OsgiliathRuin01Snow': 88.6, 'OsgiliathRuin02': 81.1,
    'OsgiliathRuin02Snow': 81.1, 'OsgiliathRuin03': 118.5, 'OsgiliathRuin03Snow': 118.5, 'OsgiliathRuin04': 66.7,
    'OsgiliathRuin04Snow': 66.7, 'OsgiliathRuin05': 67.4, 'OsgiliathRuin05Snow': 67.4, 'OsgiliathRuin06': 25.0,
    'OsgiliathRuin06Snow': 25.0, 'OsgiliathRuin07': 91.5, 'OsgiliathRuin07Snow': 91.5, 'OsgiliathRuin08': 66.4,
    'OsgiliathRuin08Snow': 66.4, 'OsgiliathRuin09': 81.8, 'OsgiliathRuin09Snow': 81.8, 'OsgiliathRuin10': 60.6,
    'OsgiliathRuin10Snow': 60.6, 'OsgiliathRuin11': 99.5, 'OsgiliathRuin11Snow': 99.5, 'OsgiliathRuin12': 50.1,
    'OsgiliathRuin12Snow': 50.1, 'OsgiliathRuin13': 65.9, 'OsgiliathRuin13Snow': 65.9, 'OsgiliathRuin14': 64.8,
    'OsgiliathRuin14Snow': 64.8, 'OsgiliathRuin15': 99.6, 'OsgiliathRuin15Snow': 99.6, 'OsgiliathRuin16': 68.5,
    'OsgiliathRuin16Snow': 68.5, 'OsgiliathRuin17': 68.5, 'OsgiliathRuin17Snow': 237.2, 'OsgiliathRuin18': 68.5,
    'OsgiliathRuin19': 68.5, 'OsgiliathRuin20': 62.1, 'OsgiliathRuin20Snow': 62.1, 'OsgiliathRuin21': 60.5,
    'OsgiliathRuin21Snow': 121.0, 'OsgiliathRuin22': 24.4, 'OsgiliathRuin22Snow': 24.4, 'OsgiliathRuin23': 40.2,
    'OsgiliathRuin23Snow': 40.2, 'OsgiliathRuin24': 62.6, 'OsgiliathRuin24Snow': 62.6, 'OsgiliathStatue03': 42.6,
    'RivGazebo': 90.4, 'RivGazebo_S': 90.4, 'RockGrey05': 136.6, 'RuinedTower': 109.2, 'RuinedTowerSnow': 109.2,
    'SnowyRock02': 56.2, 'SnowyRock03': 87.3, 'SnowyRock04': 100.8, 'SnowyRock05': 136.6, 'SnowyRock06': 73.7,
    'SnowyRock07': 94.0, 'SnowyRock08': 75.7, 'SnowyRock09': 60.1, 'SnowyRock10': 57.4, 'SnowyRock11': 52.9,
    'SnowyRock13': 92.3, 'SnowyRock14': 111.7, 'SnowyRock15': 168.9, 'SnowyRock16': 88.2, 'SnowyRock17': 66.0,
    'SnowyRock18': 74.8, 'SnowyRock19': 17.4, 'SnowyShrub01': 17.3, 'SnowyShrub02': 24.5, 'SnowyShrub03': 27.6,
    'SnowyShrub04': 24.1, 'SnowyShrub05': 19.6, 'SnowyStatue01': 42.6, 'SnowyStatue02': 46.9, 'SnowyStatue03': 43.3,
    'TombColumn01': 31.1, 'TombColumn02': 38.7, 'TombColumn03': 32.4, 'TombColumn04': 31.1, 'TreeDead01': 68.5,
    'TreeDead02': 62.3, 'TreeDead07': 73.7, 'TreeIronHills01': 93.3, 'TreeIronHills03': 93.3,
    'TreeIronHills04': 73.9, 'TreeIronHillsDead01': 93.3, 'TreeIronHillsDead02': 73.9,
    'TreeIronHillsDeadLog01': 107.1, 'TreeSnowyDead01': 68.5, 'TreeSnowyDead02': 62.3, 'TreeSnowyDead03': 52.0,
    'TreeSnowyDead04': 85.4, 'TreeSnowyDead05': 75.1, 'TreeSnowyDead06': 64.1, 'TreeSnowyDead07': 41.1,
    'TreeSnowyDead08': 52.5, 'TreeSnowyDeadLog01': 90.4, 'TreeSnowySpruce01': 61.6, 'TreeSnowySpruce02': 74.2,
    'TreeSnowySpruce03': 81.1, 'TreeSnowySpruce04': 59.9,
}
SNOW_REACH = 120.0      # a snow-capped thing may stand this far from snow ground (at a drift's edge)
SNOWFALL_REACH = 300.0  # ... further while snow is falling (the 'snow' atmosphere paints no snow on the ground)


def thaw(m, t, labels, textures, seed, weather=None):
    """Swap every snow-capped object with no snow ground within SNOW_REACH (SNOWFALL_REACH while snow falls) for its
    plain twin (SNOW_TWINS). Returns how many were swapped."""
    import random
    import numpy as np
    from companion.biomes.ecology import _installed
    snowy = [i for i, n in enumerate(textures) if 'snow' in (n or '').lower()]
    snow = np.isin(labels, snowy) if snowy else np.zeros(labels.shape, bool)
    H, W = snow.shape
    acc = np.pad(snow.astype(np.int32), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    k = int((SNOWFALL_REACH if weather == 'snow' else SNOW_REACH) // 10)
    rng = random.Random(seed + 7310)
    objs = m.objects()
    swapped = 0
    for o in objs:
        twins = SNOW_TWINS.get(o.get('template'))
        if not twins:
            continue
        r, c = t.cell(o['x'], o['y'])
        r, c = min(max(r, 0), H - 1), min(max(c, 0), W - 1)
        y0, y1, x0, x1 = max(r - k, 0), min(r + k + 1, H), max(c - k, 0), min(c + k + 1, W)
        if acc[y1, x1] - acc[y0, x1] - acc[y1, x0] + acc[y0, x0] > 0:
            continue
        plain = _installed(twins)
        if plain:
            twin = rng.choice(plain)
            ratio = SNOW_SIZE.get(o['template'], 1.0) / SNOW_SIZE.get(twin, SNOW_SIZE.get(o['template'], 1.0))
            o['template'] = twin
            if abs(ratio - 1) > .15:
                props = list(o.get('properties') or [])
                k_ = next((i for i, p in enumerate(props) if p[0] == 'objectPrototypeScale'), None)
                scale = (props[k_][2] if k_ is not None else 1.0) * min(max(ratio, .5), 2.0)
                entry = ('objectPrototypeScale', 2, round(scale, 3))
                if k_ is None:
                    props.append(entry)
                else:
                    props[k_] = entry
                o['properties'] = props
            swapped += 1
    if swapped:
        m.set_objects(objs)
    return swapped
