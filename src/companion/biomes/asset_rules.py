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
    # A model's texture is looked for as .dds, then as named (.tga) - never .jpg or .png (the engine's model texture
    # loader; OpenBFME textureloader.h), and a texture not found draws opaque magenta. The 2026-12-07 audit took a
    # .jpg as found; these hot pink Gondor houses stood in a Rohan village (owner 2026-12-10). Found by
    # local/scratch/tex_scan.py, every catalogued template's textures resolved the game's way.
    'CINE_MUBanner_HighRes': 'its texture cinmrdbnr02.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral10': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral14': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral15': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral15NoFireD1': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral22': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral25': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral26': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral33': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral34': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral35': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral36': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral37': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral41': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral42': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral49': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral50': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral54': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral57': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral58': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral60': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral63': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral64': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral65': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral66': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral68': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral69': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral72': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'GondorBuildingGeneral73': 'its texture gbgen01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MU_Banner01_W': 'its texture cinmrdbnr02.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolBridgeB': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolGateDoor': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolTowerC': 'its texture cu02.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolTowerC_Prop': 'its texture cu02.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolWallA': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolWallD': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolWallE': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolWallJ': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
    'MordorCirithUngolWallN': 'its texture cu01.tga is in the game files only as .jpg/.png (a model takes .dds or .tga): magenta',
}
NOT_IN_SCENES.update(BROKEN)

# Of those, props a scene stands without (a banner on a pole): left out of the scene, the scene kept - a Mordor
# banner stood in 21 orc camps and battlefields.
STRIP_FROM_SCENES = {'MU_Banner01_W', 'CINE_MUBanner_HighRes'}


def scene_fits(items):
    """A scene may be set down on open ground: none of its pieces needs a setting the open ground can't give."""
    return not any(it[0] in NOT_IN_SCENES and it[0] not in STRIP_FROM_SCENES for it in items)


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


# The other way: broken stone standing in the snow has it lying on top. The game has a snow-capped twin of every ruin of
# Osgiliath and of the broken town houses, and none of 300 maps ever showed one (2026-12-25).
SNOW_CAPS = {twin[0]: snowy for snowy, twin in SNOW_TWINS.items() if len(twin) == 1 and twin[0].startswith(('OsgiliathRu', 'GondorBuildingGenericNew'))}


def frost(t, labels, textures, objs):
    """Give each such piece whose own ground is mostly snow its snow-capped twin. Returns how many were."""
    import numpy as np
    from companion.biomes.ecology import _installed
    snowy = [i for i, n in enumerate(textures) if 'snow' in (n or '').lower()]
    if not snowy:
        return 0
    snow, capped = np.isin(labels, snowy), 0
    for o in objs:
        twin = SNOW_CAPS.get(o.get('template'))
        if twin and _installed([twin]):
            r, c = t.cell(o['x'], o['y'])
            under = snow[max(r - 4, 0):r + 5, max(c - 4, 0):c + 5]
            if under.size and under.mean() > .5:
                o['template'] = twin
                capped += 1
    return capped


# The game's grey rocks 01-19 come in two stones, the same shapes: pale tan and dark grey-brown (their textures' average
# colours). Tan boulders lay under Fangorn's black cliffs (visual survey g734, g2464, 2026-12-26).
PALE_ROCK, DARK_ROCK = (119, 109, 87), (88, 86, 75)
CLIFF_NEAR = 200.0
SANDY = 100.0      # cliffs brighter than this (Harad's, Rhun's) are the pale lands': there every loose rock is pale


def match_cliff(t, labels, textures, cliff, objs, loose):
    """The loose rocks (`loose` tells by layer name) within CLIFF_NEAR of a cliff are of the cliff's own stone, pale or
    dark, whichever is nearer in colour. Rocks out in the fields and on the shores stay mixed, but not on sand, where dark
    ones jar anywhere (g3487). Returns how many changed."""
    import re
    import numpy as np
    from companion.biomes.ecology import _installed
    from mapworkshop.assets.library import GameAssets
    shared = GameAssets.shared()
    file = shared.terrain_textures.get((cliff or '').lower())
    faces = [i for i, n in enumerate(textures) if n and (n == cliff or 'cliff' in n.lower())]
    if file is None or not faces:
        return 0
    stone = np.asarray(shared.image(file), float)[..., :3].reshape(-1, 3).mean(axis=0)
    dark = np.abs(stone - DARK_ROCK).sum() < np.abs(stone - PALE_ROCK).sum()
    want, other = ('DarkRockGrey', 'RockGrey') if dark else ('RockGrey', 'DarkRockGrey')
    face, k, changed = np.isin(labels, faces), int(CLIFF_NEAR // 10), 0
    sandy = stone[0] - stone[2] > 25 and stone.mean() > SANDY
    for o in objs:
        kind = re.fullmatch(other + r'(0[1-9]|1\d)', o.get('template') or '')
        if not kind or not loose(next((str(p[2]) for p in o.get('properties') or [] if p[0] == 'objectLayer'), '')):
            continue
        r, c = t.cell(o['x'], o['y'])
        if (sandy or face[max(r - k, 0):r + k + 1, max(c - k, 0):c + k + 1].any()) and _installed([want + kind[1]]):
            o['template'] = want + kind[1]
            changed += 1
    return changed


def thaw(m, t, labels, textures, seed, weather=None, objs=None):
    """Swap every snow-capped object with no snow ground within SNOW_REACH (SNOWFALL_REACH while snow falls) for its
    plain twin (SNOW_TWINS). Returns how many were swapped. Given `objs` (the map's objects, already read), works on
    them and leaves writing them back to the caller."""
    import random
    import numpy as np
    from companion.biomes.ecology import _installed
    snowy = [i for i, n in enumerate(textures) if 'snow' in (n or '').lower()]
    snow = np.isin(labels, snowy) if snowy else np.zeros(labels.shape, bool)
    H, W = snow.shape
    acc = np.pad(snow.astype(np.int32), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    k = int((SNOWFALL_REACH if weather == 'snow' else SNOW_REACH) // 10)
    rng = random.Random(seed + 7310)
    given = objs is not None
    objs = objs if given else m.objects()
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
    if swapped and not given:
        m.set_objects(objs)
    return swapped


# Footing (2026-12-08). A footprint probe of 48 Auto maps against EA's 64 (local/scratch/footprint_probe.py) found
# our pieces sit as well as EA's - except long ruins and rubble: 11.5% had a corner hanging 8+ in the air (EA 3.7%),
# from slabs and broken walls 130-180 long set down by their centre on a ridge or a cliff's lip. EA sinks such pieces
# into the ground (a negative z). seat() does the same, and turns the spot down when sinking would bury the piece.
# FOOTPRINT: the model box (x0, y0, x1, y1, height) of every flat-bottomed piece the generator places (its own and the
# toolkit's sites and lairs) that is 20 or more across - scenes scale pieces up 2-3x - markers and decals left out
# (local/scratch/footprint_table.py, from the catalogue).
FOOTPRINT = {
    'BaradDur': (-112, 121, 107, 206, 237), 'BaradDur1': (-112, 121, 107, 206, 237),
    'BaradDur2': (-43, 122, 38, 204, 109), 'BaradDur3': (-51, 120, 46, 206, 147),
    'BaradDur4': (-50, 119, 46, 206, 101), 'BaradDur5': (-95, 72, 82, 252, 266),
    'BaradDur6': (-150, 17, 145, 260, 181), 'BaradDur8': (-51, 120, 46, 205, 96),
    'BaradDur9': (-95, 72, 82, 252, 183), 'Barricade01': (-19, -16, 1, 16, 26), 'Barricade01d': (-19, -16, 8, 16, 26),
    'Barricade02d': (-27, -23, 26, 24, 16), 'Barricade03d': (-24, -24, 18, 18, 25),
    'BarricadeMain': (-12, -29, 13, 29, 19), 'BarricadeMainD': (-15, -29, 13, 29, 18),
    'BarricadeSharp': (-6, -29, 9, 29, 27), 'BarrowWightLair': (-42, -40, 43, 54, 54), 'Beams': (-7, -13, 7, 13, 13),
    'Bench02': (-3, -10, 3, 11, 6), 'BlueMountainWall': (-8, -19, 8, 19, 53),
    'BlueMountainsGateDoors': (-124, -9, 123, 10, 138), 'BlueMtnArch01': (-201, -23, 200, 20, 148),
    'BlueMtnBanner': (-19, -2, 18, 1, 60), 'BlueMtnCol': (-26, -26, 26, 26, 228),
    'BlueMtnColD': (-26, -48, 135, 63, 111), 'BlueMtnCorner2': (-50, -50, 75, 75, 104),
    'BlueMtnMountainOpen': (-231, -98, 253, 153, 410), 'BlueMtnNiche': (9, 7, 52, 50, 104),
    'BlueMtnRubble': (-19, -31, 16, 20, 11), 'BlueMtnRubble2': (-25, -22, 30, 23, 21),
    'BlueMtnStep': (-100, 0, 100, 20, 10), 'BlueMtnWall01': (-50, 15, 50, 75, 104),
    'BlueMtnWallDamage': (-50, 15, 50, 75, 104), 'BlueMtnWallDamage2': (0, 15, 59, 75, 104),
    'BlueMtnWallDamage3': (-50, 15, 4, 75, 105), 'Bones01': (-16, -7, 15, 7, 4), 'Bones02': (-17, -6, 16, 7, 5),
    'Bones03': (-13, -8, 13, 9, 4), 'Bones06': (-18, -8, 18, 8, 3), 'Bones07': (-10, -10, 10, 12, 3),
    'BrokenFurniture': (-15, -16, 22, 22, 18), 'CBHobbitBldg01': (-27, -59, 36, 61, 58),
    'CBHobbitBldg02': (-42, -52, 42, 53, 49), 'CampOnly08': (-34, -23, 29, 37, 61), 'Cart01': (-27, -11, 27, 14, 20),
    'Cart02': (-16, -30, 16, 27, 22), 'CartBigBomb': (-6, -12, 6, 12, 6), 'CartBomb': (-10, -22, 10, 22, 15),
    'CartPiece': (-12, -8, 11, 9, 11), 'CartWreck': (-19, -24, 11, 20, 14), 'CatapultWreck01': (-36, -26, 39, 26, 31),
    'Cauldron': (-9, -10, 10, 12, 20), 'CaveTrollLair': (-51, -62, 52, 50, 70),
    'CaveTrollLairSnow': (-51, -62, 52, 50, 70), 'Celduin_Boat01': (-25, -8, 29, 8, 10),
    'Celduin_Boat02': (-29, -8, 29, 8, 10), 'Celduin_Boat03': (-28, -8, 42, 8, 62),
    'Celduin_Boat04': (-35, -11, 53, 11, 90), 'Celduin_FishNet01': (-10, -12, 10, 12, 27),
    'Celduin_FishNet02': (-10, -14, 10, 10, 27), 'Celduin_FishNet03': (-12, -11, 10, 10, 14),
    'ChainFence': (-24, -1, 24, 1, 11), 'Cocooned01': (-3, -11, 3, 11, 5), 'Cocooned02': (-10, -9, 14, 6, 4),
    'Cocooned03': (-5, -10, 5, 11, 4), 'CropPile': (-13, -14, 15, 14, 14), 'DaleBuilding01': (-55, -81, 62, 84, 105),
    'DaleBuilding02': (-97, -82, 40, 75, 113), 'DaleBuilding03': (-35, -52, 48, 43, 103),
    'DaleBuilding04': (-56, -50, 45, 55, 92), 'DaleBuilding05': (-32, -32, 32, 32, 159),
    'DaleBuilding07': (-38, -44, 67, 52, 128), 'DaleBuilding08': (-37, -45, 50, 45, 107),
    'DaleFountain': (-49, -48, 48, 48, 77), 'Daleprops1': (-22, -13, 22, 13, 17),
    'Daleprops2': (-22, -20, 22, 20, 12), 'Daleprops3': (-21, -12, 21, 12, 18), 'Daleprops4': (-13, -12, 13, 12, 28),
    'DeadOrcA': (-19, -16, 8, 15, 7), 'DeadOrcB': (-13, -16, 17, 10, 6), 'DeadOrcC': (-9, -17, 14, 16, 7),
    'DeadOrcD': (-18, -14, 12, 11, 6), 'DeadOrcF': (-12, -6, 12, 11, 9), 'DeathCage': (-14, -14, 14, 11, 84),
    'DeathCage02': (-11, -9, 13, 11, 84), 'Discarded01': (-13, -4, 8, 6, 1), 'Discarded04': (-9, -8, 11, 7, 2),
    'DoGoldurWallHubSmall': (-28, -28, 28, 28, 61), 'DoGoldurWallHubSmall_Damagable': (-28, -28, 28, 28, 61),
    'DolGoldurCatwalk': (-29, -54, 30, 47, 105), 'DolGoldurCatwalk2': (-29, -54, 30, 47, 103),
    'DolGoldurPrison': (-127, -83, 77, 119, 181), 'DolGoldurStatue': (-26, -32, 32, 26, 126),
    'DolGoldurWallSegmentSmall': (-19, -9, 19, 8, 55), 'DolGoldurWallSegmentSmall_Damagable': (-19, -9, 19, 8, 55),
    'DolGulTower': (-30, -29, 30, 29, 198), 'DolGulTower2': (-32, -32, 32, 32, 172),
    'DolGulTower2b': (-29, -29, 29, 29, 131), 'DolGulTower3': (-27, -27, 27, 27, 106),
    'DolGulWall01': (-43, -15, 43, 15, 118), 'DolGulWall02': (-44, -16, 45, 15, 118),
    'DragonBones': (-94, -95, 46, 96, 18), 'DragonsTreasure': (-34, -44, 47, 29, 18),
    'DurinsTower01': (-31, -30, 30, 30, 104), 'DwarvenBuilding01P': (-84, -123, 67, 109, 92),
    'DwarvenBuilding02': (-69, -64, 60, 50, 69),
    'DwarvenBuilding02P': (-67, -37, 49, 47, 66), 'DwarvenBuilding03P': (-47, -57, 49, 25, 61),
    'DwarvenHearth': (-27, -27, 27, 27, 34), 'DwarvenStatue': (-15, -10, 35, 25, 73),
    'DwarvishRuinSnow01': (-34, -31, 9, 31, 60), 'DwarvishRuinSnow02': (-30, -10, 30, 10, 18),
    'DwarvishRuinSnow03': (-45, -23, 45, 23, 27), 'DwarvishRuinSnow04': (-29, -42, 29, 42, 38),
    'DwarvishRuinSnow07': (-5, -24, 8, 24, 32), 'EBGarrisonableTower': (-20, -22, 20, 21, 105),
    'EBMineCartB': (-71, -37, 142, 176, 176), 'Easterling_Banner3': (-6, -5, 6, 106, 91),
    'Easterling_House_01': (-53, -30, 53, 35, 62), 'Easterling_House_02': (-43, -52, 40, 54, 60),
    'Easterling_Rack2': (-11, -3, 12, 7, 30), 'Easterling_Temple': (-130, -105, 147, 107, 119),
    'Easterling_Tower': (-27, -33, 48, 31, 136), 'Easterling_WindMill': (-60, -63, 61, 41, 169),
    'ElvenCastleWallHub': (-24, -23, 24, 23, 68), 'ElvenCastleWallSegment': (-5, -19, 5, 19, 51),
    'ElvenCivilianFarm01': (-40, -53, 41, 53, 50), 'ElvenCivilianFarm02': (-28, -24, 29, 24, 50),
    'ElvenCivilianFarm03': (-46, -66, 46, 66, 50), 'ElvenCivilianFarm04': (-65, -53, 67, 53, 50),
    'ElvenCivilianFarm05': (-46, -59, 56, 54, 74), 'ElvenCorpse01': (-23, -13, 4, 13, 5),
    'ElvenRuinSnowy03': (-45, -47, 47, 45, 47), 'EreborBBQ01': (-30, -13, 30, 17, 23),
    'EreborBanner': (-19, -2, 18, 1, 55), 'EreborCart02': (-11, -16, 11, 16, 16),
    'EreborCart03': (-10, -12, 20, 10, 12), 'EreborCeiling02': (-150, -50, 50, 150, 0),
    'EreborColumn01': (-21, -21, 20, 20, 227), 'EreborCorner01': (-50, -50, 75, 75, 104),
    'EreborCorner02': (-50, -50, 75, 75, 104), 'EreborCutter01': (-36, -15, 36, 33, 37),
    'EreborDestructableDoor': (-201, -23, 200, 20, 148), 'EreborGold01': (-35, -44, 32, 38, 11),
    'EreborNiche01': (15, 15, 52, 52, 104), 'EreborPropTrack': (-8, -50, 22, 53, 4),
    'EreborRack01': (-14, -18, 6, 22, 33), 'EreborRack02': (-4, -11, 6, 11, 32), 'EreborStep': (-100, 0, 100, 20, 10),
    'EreborTable01': (-27, -21, 27, 16, 21), 'EreborTrack': (-20, -50, 20, 50, 162),
    'EreborTrackDown': (-36, -184, 37, 50, 180), 'EreborTrackEnd': (-36, -75, 37, 50, 226),
    'EreborTrackMiddle': (-10, -50, 10, 50, 12), 'EreborTrackTurn': (-10, -50, 50, 10, 162),
    'EreborWall01': (-50, 15, 50, 75, 104), 'EreborWall02': (-50, -69, 50, 90, 107),
    'EreborWell': (-32, -32, 32, 32, 57), 'EreborWheel': (-29, -70, 73, 70, 145),
    'EreborWheel2': (-46, -63, 46, 63, 138), 'EttenmoorsGoblinKingFortressTower': (-38, -43, 37, 43, 236),
    'EttenmoorsGoblinKingWall1': (-6, -19, 9, 19, 58), 'EttenmoorsGoblinKingWall2': (-6, -22, 11, 19, 63),
    'EttenmoorsGoblinKingWall3': (-6, -20, 10, 19, 58), 'EttenmoorsGoblinKingWall4': (-6, -19, 12, 19, 58),
    'FangornTrollCave': (-86, -102, 71, 128, 110), 'FeedingTroughs': (-2, -14, 2, 14, 2),
    'Fern01': (-14, -13, 12, 14, 10), 'FireBonfire': (-14, -12, 15, 12, 25),
    'FireBonfireBigSmoke': (-14, -12, 15, 12, 25), 'FireCampfire': (-14, -12, 15, 12, 25),
    'FireDrakeLair': (-41, -47, 60, 60, 71), 'Flag01': (0, 0, 0, 20, 15), 'ForBRamp1': (-48, -65, 45, 126, 60),
    'ForBRamp2': (-63, -52, 111, 58, 113), 'ForBWall1': (-77, -65, 76, 39, 60), 'ForBWall2': (-48, -65, 39, 39, 60),
    'ForBWall3': (-62, -58, 83, 89, 60), 'ForBWall4': (-77, -65, 93, 79, 60), 'ForBWall5': (-19, -74, 18, 72, 60),
    'ForStronghold': (-105, -156, 86, 141, 155), 'FornostBrokenStatue1': (-37, -35, 36, 34, 49),
    'FornostBrokenStatue2': (-28, -22, 36, 20, 19), 'FornostBrokenStatue3': (-37, -63, 87, 44, 50),
    'FornostSuperWeapon': (-144, -157, 114, 143, 221), 'GBCastleWallF': (-47, -37, 47, 37, 78),
    'GBCastleWallsA': (-72, -70, 72, 70, 79), 'GBFireObject': (-10, -9, 11, 9, 32),
    'GBGHArcade': (-53, -53, 90, 169, 95), 'GBGHBudHall': (-57, -94, 57, 94, 106),
    'GBGHGenBudA': (-19, -19, 19, 19, 90), 'GBGHGenBudB': (-14, -20, 14, 20, 74),
    'GBGHGenBudC': (-17, -19, 17, 19, 90), 'GBGHGenBudD': (-53, -24, 44, 24, 86),
    'GBGHGenBudE': (-27, -58, 27, 58, 226), 'GBGHGenBudF': (-48, -57, 48, 57, 194),
    'GBGHGenBudG': (-38, -64, 38, 44, 178), 'GBGHGenDecA': (-11, -11, 11, 11, 39),
    'GBGHGenDecB': (-12, -12, 12, 12, 34), 'GBGHGenGazA': (-15, -15, 15, 15, 59),
    'GBGHGenGazB': (-30, -30, 30, 30, 65), 'GBGHGenTowA': (-34, -34, 34, 34, 129),
    'GBGHGenTowB': (-13, -13, 13, 13, 101), 'GBGHGenTowC': (-21, -21, 21, 21, 157),
    'GBGHGenTowD': (-22, -22, 22, 22, 183), 'GBGHGenTowE': (-22, -22, 22, 22, 180),
    'GBGHGenTowG': (-22, -22, 22, 22, 183), 'GBGHGenTowH': (-74, -34, 74, 34, 210),
    'GBGHGenTowI': (-34, -34, 34, 34, 242), 'GBWTOPColumn1': (-9, -11, 8, 11, 74),
    'GBWTOPColumn2': (-8, -18, 8, 18, 66), 'GBWTopRBud1': (-24, -35, 24, 35, 71),
    'GBWTopRBud2': (-13, -40, 13, 40, 73), 'GBWTopRBud3': (-6, -32, 9, 34, 117),
    'GBWTopStair': (-49, -135, 37, 138, 9), 'GBWTopStatue3': (-20, -18, 19, 17, 13),
    'GBWTopWall1': (-25, -26, 25, 26, 58), 'GBWTopWall2': (-6, -22, 6, 22, 47), 'GBWTopWall3': (-14, -62, 14, 62, 64),
    'GoblinTent2': (-36, -29, 29, 29, 26), 'GoblinTent3': (-40, -26, 32, 28, 57),
    'GoblinTent4': (-42, -41, 51, 47, 35), 'GoblinTent5': (-54, -48, 41, 41, 33),
    'GondorAmonHenB1': (-73, -100, 73, 100, 169), 'GondorAmonHenB2': (-61, -34, 61, 34, 106),
    'GondorAmonHenB3': (-103, -79, 103, 79, 169), 'GondorAmonHenB4': (-111, -78, 111, 78, 148),
    'GondorAmonHenB5': (-69, -65, 69, 65, 107), 'GondorAmonHenC1': (-21, -10, 21, 10, 44),
    'GondorAmonHenC2': (-8, -11, 8, 11, 51), 'GondorAmonHenC3': (-20, -22, 20, 22, 62),
    'GondorAmonHenC4': (-12, -11, 12, 11, 56), 'GondorAmonHenC5': (-25, -12, 17, 20, 37),
    'GondorAmonHenR1': (-16, -16, 18, 14, 16), 'GondorAmonHenR2': (-22, -17, 16, 34, 12),
    'GondorAmonHenR3': (-29, -12, 14, 16, 14), 'GondorAmonHenS1': (-24, -11, 17, 11, 34),
    'GondorAmonHenS2': (-14, -21, 14, 21, 24), 'GondorAmonHenSP': (-50, -11, 53, 11, 20),
    'GondorAmonHenW1': (-14, -86, 14, 86, 44), 'GondorAmonHenW2': (-5, -29, 5, 29, 43),
    'GondorAmonHenW3': (-5, -56, 5, 56, 44), 'GondorAmonHenW4': (-5, -97, 5, 97, 44),
    'GondorAmonHenW5': (-23, -46, 23, 46, 43), 'GondorBuildingGeneral01': (-17, -39, 15, 38, 74),
    'GondorBuildingGeneral07': (-15, -28, 15, 28, 65), 'GondorBuildingGeneral09': (-14, -26, 14, 26, 65),
    'GondorBuildingGeneral10': (-8, -26, 16, 26, 58), 'GondorBuildingGeneral11': (-19, -15, 20, 15, 95),
    'GondorBuildingGeneral13': (-20, -56, 16, 56, 101), 'GondorBuildingGeneral14': (-15, -42, 15, 24, 64),
    'GondorBuildingGeneral15NoFireD1': (-13, -33, 13, 36, 83), 'GondorBuildingGeneral16': (-20, -32, 23, 34, 64),
    'GondorBuildingGeneral18': (-13, -14, 13, 14, 97), 'GondorBuildingGeneral19': (-15, -25, 16, 21, 68),
    'GondorBuildingGeneral20': (-15, -28, 16, 28, 57), 'GondorBuildingGeneral22': (-11, -30, 11, 30, 50),
    'GondorBuildingGeneral23': (-12, -17, 12, 16, 67), 'GondorBuildingGeneral24': (-13, -37, 12, 37, 103),
    'GondorBuildingGeneral25': (-18, -42, 16, 42, 74), 'GondorBuildingGeneral26': (-13, -39, 13, 39, 74),
    'GondorBuildingGeneral28': (-18, -22, 18, 22, 80), 'GondorBuildingGeneral29': (-17, -23, 17, 23, 105),
    'GondorBuildingGeneral30': (-12, -58, 12, 32, 64), 'GondorBuildingGeneral33': (-14, -25, 14, 25, 72),
    'GondorBuildingGeneral34': (-12, -19, 12, 19, 75), 'GondorBuildingGeneral35': (-12, -13, 12, 13, 55),
    'GondorBuildingGeneral36': (-13, -27, 13, 27, 47), 'GondorBuildingGeneral37': (-12, -25, 12, 25, 47),
    'GondorBuildingGeneral38': (-18, -41, 16, 39, 52), 'GondorBuildingGeneral41': (-10, -12, 9, 12, 75),
    'GondorBuildingGeneral42': (-14, -37, 18, 37, 63), 'GondorBuildingGeneral47': (-18, -44, 21, 44, 88),
    'GondorBuildingGeneral48': (-12, -30, 11, 32, 68), 'GondorBuildingGeneral49': (-15, -23, 15, 23, 78),
    'GondorBuildingGeneral50': (-15, -37, 14, 34, 96), 'GondorBuildingGeneral54': (-16, -33, 17, 33, 55),
    'GondorBuildingGeneral57': (-11, -39, 18, 39, 90), 'GondorBuildingGeneral58': (-16, -46, 16, 46, 81),
    'GondorBuildingGeneral60': (-13, -36, 12, 36, 64), 'GondorBuildingGeneral63': (-13, -30, 13, 30, 82),
    'GondorBuildingGeneral64': (-13, -35, 15, 35, 84), 'GondorBuildingGeneral65': (-20, -48, 21, 48, 84),
    'GondorBuildingGeneral66': (-16, -31, 16, 31, 70), 'GondorBuildingGeneral68': (-17, -49, 14, 49, 73),
    'GondorBuildingGeneral69': (-15, -17, 14, 16, 87), 'GondorBuildingGeneral70': (-15, -17, 15, 17, 77),
    'GondorBuildingGeneral71': (-10, -19, 14, 19, 70), 'GondorBuildingGeneral72': (-14, -42, 15, 42, 92),
    'GondorBuildingGeneral73': (-9, -12, 9, 12, 69), 'GondorBuildingGenericNew01': (-43, -41, 47, 41, 72),
    'GondorBuildingGenericNew01Rubble': (-46, -40, 52, 43, 73),
    'GondorBuildingGenericNew01Snow': (-46, -40, 52, 43, 73), 'GondorBuildingGenericNew02': (-40, -44, 40, 37, 73),
    'GondorBuildingGenericNew02Rubble': (-57, -35, 66, 70, 86),
    'GondorBuildingGenericNew02Snow': (-57, -35, 66, 70, 86), 'GondorBuildingGenericNew03': (-22, -21, 22, 28, 98),
    'GondorBuildingGenericNew03Rubble': (-44, -30, 47, 34, 105),
    'GondorBuildingGenericNew03Snow': (-44, -30, 47, 34, 105), 'GondorBuildingGenericNew04': (-21, -39, 26, 39, 96),
    'GondorBuildingGenericNew05': (-36, -36, 36, 36, 84), 'GondorBuildingGenericNew06': (-34, -28, 34, 28, 70),
    'GondorBuildingGenericNew06Rubble': (-41, -42, 41, 43, 102),
    'GondorBuildingGenericNew06Snow': (-41, -42, 41, 43, 102), 'GondorBuildingGenericNew07': (-33, -21, 43, 37, 84),
    'GondorBuildingGenericNew07Rubble': (-42, -49, 38, 48, 97),
    'GondorBuildingGenericNew07Snow': (-42, -49, 38, 48, 97), 'GondorBuildingGenericNew08': (-34, -20, 34, 20, 102),
    'GondorBuildingGenericNew08Rubble': (-41, -46, 54, 58, 86),
    'GondorBuildingGenericNew08Snow': (-41, -46, 54, 58, 86), 'GondorBuildingIthilien01': (-8, -27, 8, 27, 43),
    'GondorBuildingIthilien02': (-10, -11, 10, 11, 35), 'GondorBuildingIthilien03': (-13, -15, 13, 15, 48),
    'GondorBuildingIthilien04': (-7, -28, 7, 25, 73), 'GondorBuildingIthilien05': (-3, -18, 3, 18, 41),
    'GondorBuildingIthilien06': (-3, -36, 3, 36, 41), 'GondorBuildingIthilien07': (-14, -14, 14, 14, 39),
    'GondorBuildingIthilien08': (-9, -5, 12, 5, 33), 'GondorBuildingIthilien09': (-4, -14, 4, 14, 60),
    'GondorBuildingIthilien10': (-4, -14, 4, 14, 57), 'GondorBuildingIthilien11': (-4, -15, 4, 15, 55),
    'GondorBuildingIthilien12': (-4, -14, 4, 14, 50), 'GondorBuildingIthilien13': (-4, -22, 4, 22, 42),
    'GondorBuildingIthilien14': (-3, -19, 3, 19, 66), 'GondorBuildingIthilien15': (-3, -31, 3, 31, 35),
    'GondorBuildingIthilien16': (-5, -31, 5, 31, 78), 'GondorBuildingIthilien18': (-24, -24, 24, 24, 6),
    'GondorBuildingIthilien19': (-6, -39, 6, 39, 14), 'GondorBuildingIthilien21': (-6, -40, 6, 39, 15),
    'GondorBuildingIthilien22': (-36, -38, 36, 38, 6), 'GondorBuildingIthilien23': (-9, -14, 5, 13, 25),
    'GondorBuildingIthilien24': (-3, -20, 3, 20, 8), 'GondorBuildingIthilien28': (-11, -8, 11, 9, 26),
    'GondorBuildingIthilien29': (-8, -25, 7, 37, 84), 'GondorBuildingIthilien30': (-10, -8, 10, 8, 92),
    'GondorBuildingIthilien31': (-10, -8, 10, 8, 33), 'GondorBuildingIthilien32': (-14, -16, 14, 16, 35),
    'GondorBuildingIthilien45': (-20, -20, 20, 20, 107), 'GondorBuildingIthilien46': (-11, -12, 19, 12, 36),
    'GondorBuildingIthilien47': (-16, -20, 17, 6, 25), 'GondorBuildingIthilien48': (-30, -37, 30, 37, 32),
    'GondorTent': (-17, -37, 18, 30, 28), 'GondorianCorpse01': (-13, -6, 11, 10, 5),
    'HaradBuildingArmyK': (-74, -72, 82, 72, 52), 'HaradBuildingBarrack': (-83, -81, 71, 78, 66),
    'HaradBuildingBarrack2': (-72, -79, 72, 79, 66), 'HaradBuildingChurch': (-43, -46, 63, 47, 107),
    'HaradBuildingFarm': (-60, -58, 63, 61, 50), 'HaradBuildingWatch': (-21, -19, 22, 17, 83),
    'HarlindonRuin01': (-62, -55, 62, 84, 126), 'HarlindonRuin02': (-25, -63, 29, 63, 71),
    'HarlindonRuin03': (-49, -41, 49, 41, 63), 'HarlindonRuin04': (-74, -129, 74, 129, 136),
    'HarlindonRuin05': (-24, -32, 42, 24, 150), 'HarlindonRuin06': (-77, -116, 77, 124, 146),
    'HarlindonRuin07': (-41, -27, 41, 27, 24), 'HarlindonRuin08': (-36, -37, 36, 37, 26),
    'HarlindonRuin09': (-5, -66, 5, 66, 48), 'HarlindonRuin10': (-5, -89, 5, 89, 48),
    'HarlindonRuin11': (-5, -87, 5, 87, 48), 'HarlindonRuin12': (-5, -85, 5, 85, 48),
    'HarlindonRuin13': (-25, -24, 25, 24, 38), 'HarlindonRuin14': (-25, -34, 25, 34, 123),
    'HarlindonRuin15': (-51, -48, 51, 48, 66), 'HarlindonRuin16': (-44, -56, 44, 56, 82),
    'HarlindonRuin18': (-69, -43, 69, 43, 98), 'HelmsDeepGatehouseLeft': (-52, -66, 125, 101, 140),
    'HelmsDeepGatehouseRight': (-125, -66, 52, 101, 140), 'HelmsDeepRampart03': (-42, -57, 57, 56, 170),
    'HelmsDeepRampart04': (-152, -52, 83, 52, 98), 'HelmsDeepSectionAi': (-112, -35, 117, 67, 65),
    'HelmsDeepdiStair1': (-101, -465, 225, 173, 115), 'HelmsDeepdiWall1': (-65, -67, 14, 67, 48),
    'HelmsDeepdwStairsA2': (-79, -50, 87, 49, 55), 'HelmsDeepkiSectionA5': (-6, -56, 139, 50, 149),
    'HelmsDeepkiSectionB': (-56, -70, 99, 38, 149), 'Inn': (-76, -73, 73, 69, 104),
    'IronHillsCulvert01': (-54, -16, 54, 50, 164), 'IsengardCastleGate1': (-50, -212, 88, 32, 77),
    'IsengardCastleGate2': (-50, -17, 88, 212, 77), 'IsengardEconomyKeep': (-76, -78, 84, 80, 64),
    'IsengardOrthancDoor': (-47, -59, 0, 59, 83), 'IsengardScaffolding01': (-38, -22, 39, 30, 68),
    'IsengardScaffolding03': (-19, -14, 21, 14, 82), 'IsengardScaffolding05': (-19, -14, 19, 14, 86),
    'IsengardScaffolding06': (-16, -47, 16, 47, 57), 'IsengardScaffolding08': (-35, -13, 36, 13, 76),
    'IsengardScaffolding09': (-23, -30, 23, 31, 97), 'IsengardScaffolding10': (-43, -28, 42, 28, 90),
    'IsengardScaffolding12': (-78, -17, 78, 17, 113), 'IsengardScaffolding13': (-35, -19, 37, 20, 104),
    'IsengardScaffolding16': (-56, -19, 56, 19, 96), 'IsengardScaffolding17': (-43, -14, 43, 14, 64),
    'IsengardTent': (-39, -39, 44, 39, 44), 'IsengardTent2': (-76, -78, 84, 80, 64),
    'IthilienSupplies01': (-18, -18, 16, 16, 17), 'IthilienSupplies04': (-11, -16, 11, 12, 11),
    'IthilienSupplies05': (-26, -30, 20, 20, 13), 'IthilienWeapRackSprs': (-8, -12, 10, 12, 36),
    'LakeCoast02': (-42, -65, 94, 72, 0), 'LakeCoast03': (-42, -65, 94, 72, 0), 'LogBlock01': (-3, -20, 3, 20, 14),
    'LogBlock02': (-6, -13, 6, 13, 36), 'LothlorienElrondsHouse1': (-46, -29, 45, 58, 114),
    'LothlorienElrondsHouse2': (-56, -59, 40, 43, 109), 'LothlorienHouse1': (-40, -53, 41, 53, 50),
    'LothlorienHouse2': (-28, -24, 29, 24, 50), 'LothlorienHouse3': (-46, -66, 46, 66, 50),
    'LothlorienHouse4': (-65, -53, 67, 53, 50), 'MMBMMRuin1': (-20, -30, 20, 30, 57),
    'MMBMMRuin3': (-23, -18, 23, 18, 64), 'MMBMMRuin4': (-24, -20, 24, 20, 104), 'MMBMMRuin5': (-26, -29, 26, 29, 46),
    'MMBMMRuin6': (-49, -23, 49, 23, 83), 'MMBMMRuin7': (-26, -21, 26, 21, 97), 'MMBMMRuin8': (-34, -34, 34, 34, 66),
    'MMDBalinDrB': (-50, -6, 49, 8, 78), 'MenWallPosternGateSmall': (-8, -19, 8, 19, 50),
    'MinasMorgulRubble01': (-27, -39, 28, 35, 20), 'MinasMorgulRubble02': (-23, -27, 23, 27, 18),
    'MinisGate2': (-42, -48, 40, 37, 104), 'MinisGate4R': (-15, -14, 10, 8, 76), 'MinisGate5': (-72, -70, 72, 70, 63),
    'MinisGate7': (-105, -28, 105, 28, 63), 'MinisStoneGuard2': (-19, -8, 18, 9, 61),
    'MinisWallBR': (-23, -68, 27, 68, 16), 'MinisWallBuilding01': (-16, -14, 16, 14, 178),
    'MinisWallBuilding02': (-16, -20, 16, 20, 223), 'MinisWallBuilding03': (-19, -27, 19, 27, 202),
    'MinisWallBuilding04': (-16, -18, 16, 18, 167), 'MordorCirithUngolGateDoor': (-3, -30, 1, 30, 76),
    'MordorCirithUngolTowerC': (-35, -65, 35, 65, 93), 'MordorCirithUngolTowerC_Prop': (-35, -65, 35, 65, 93),
    'MordorCirithUngolWallA': (-37, -73, 37, 73, 76), 'MordorCirithUngolWallD': (-63, -132, 63, 132, 116),
    'MordorCirithUngolWallE': (-61, -132, 61, 132, 77), 'MordorCirithUngolWallJ': (-52, -82, 52, 82, 75),
    'MordorCirithUngolWallN': (-36, -82, 36, 82, 66), 'MoriaDebrisPileB': (-38, -31, 36, 34, 3),
    'MoriaModuleCorridorStraightA1': (-50, -68, 50, 68, 13), 'MoriaModuleCorridorStraightA2': (-50, -12, 50, 12, 97),
    'MoriaModuleCorridorStraightA3': (-50, -12, 50, 12, 97), 'MoriaModuleDwarvenCorridorArch': (-6, -54, 6, 54, 48),
    'MoriaModuleDwarvenCorridorStairsA': (-101, -71, 1, 71, 142),
    'MoriaModuleDwarvenCorridorStraightA': (-50, -72, 50, 72, 101),
    'MoriaModuleDwarvenThroneColumn': (-27, -27, 27, 27, 200),
    'MoriaModuleDwarvenTrollPitA3': (-43, -157, 50, 162, 92),
    'MoriaModuleDwarvenTrollPitA5': (-49, -157, 41, 162, 92), 'MoriaRubble01': (-37, -25, 29, 41, 8),
    'MoriaRubble02': (-17, -30, 34, 19, 7), 'MoriaSkullPileA': (-20, -11, 9, 13, 5),
    'OceanFoamCircle01': (-94, -93, 94, 93, 0), 'OrcBombCart': (-14, -28, 14, 28, 19),
    'OrcMeatRack01': (-16, -3, 18, 5, 21), 'OrcMeatRack02': (-17, -3, 18, 5, 21), 'OrcTent': (-31, -31, 35, 31, 35),
    'OrcTent2': (-61, -50, 60, 45, 64), 'OrcTentB': (-31, -31, 35, 31, 35), 'OsgiliathPillar01': (-9, 0, 9, 40, 8),
    'OsgiliathPillar02': (-10, -4, 8, 28, 31), 'OsgiliathPlot01': (-44, -50, 43, 49, 1),
    'OsgiliathRubble01': (-38, -94, 103, 22, 10), 'OsgiliathRubble01Snow': (-38, -94, 103, 22, 10),
    'OsgiliathRubble02': (-51, -63, 81, 23, 10), 'OsgiliathRubble02Snow': (-51, -63, 81, 23, 10),
    'OsgiliathRubble03': (-68, -52, 71, 51, 8), 'OsgiliathRubble03Snow': (-68, -52, 71, 51, 8),
    'OsgiliathRubble04': (-68, -71, 63, 37, 8), 'OsgiliathRubble04Snow': (-68, -71, 63, 37, 10),
    'OsgiliathRuin01': (-39, -42, 39, 46, 73), 'OsgiliathRuin01Snow': (-39, -42, 39, 46, 73),
    'OsgiliathRuin02': (-26, -30, 55, 30, 53), 'OsgiliathRuin02Snow': (-26, -30, 55, 30, 51),
    'OsgiliathRuin03': (-54, -86, 60, 33, 56), 'OsgiliathRuin03Snow': (-54, -86, 60, 33, 56),
    'OsgiliathRuin04': (-46, -41, 21, 16, 53), 'OsgiliathRuin04Snow': (-46, -41, 21, 16, 53),
    'OsgiliathRuin05': (-34, -8, 34, 9, 33), 'OsgiliathRuin05Snow': (-34, -8, 34, 9, 33),
    'OsgiliathRuin06': (-7, -9, 15, 5, 25), 'OsgiliathRuin06Snow': (-7, -9, 15, 5, 25),
    'OsgiliathRuin07': (-20, -6, 18, 6, 92), 'OsgiliathRuin07Snow': (-20, -6, 18, 6, 92),
    'OsgiliathRuin08': (-26, -7, 25, 11, 66), 'OsgiliathRuin08Snow': (-26, -7, 25, 11, 66),
    'OsgiliathRuin09': (-28, -28, 28, 28, 82), 'OsgiliathRuin09Snow': (-28, -28, 28, 28, 82),
    'OsgiliathRuin10': (-29, -35, 31, 22, 42), 'OsgiliathRuin10Snow': (-29, -35, 31, 22, 42),
    'OsgiliathRuin11': (-25, -21, 25, 21, 100), 'OsgiliathRuin11Snow': (-25, -21, 25, 21, 100),
    'OsgiliathRuin12': (-12, -9, 12, 9, 50), 'OsgiliathRuin12Snow': (-12, -9, 12, 9, 50),
    'OsgiliathRuin13': (-31, -33, 31, 29, 66), 'OsgiliathRuin13Snow': (-31, -33, 31, 29, 66),
    'OsgiliathRuin15': (-34, -32, 34, 32, 100), 'OsgiliathRuin15Snow': (-34, -32, 34, 32, 100),
    'OsgiliathRuin16': (-34, -8, 34, 7, 45), 'OsgiliathRuin16Snow': (-34, -8, 34, 7, 45),
    'OsgiliathRuin17': (-34, -8, 34, 7, 45), 'OsgiliathRuin18': (-34, -8, 34, 7, 45),
    'OsgiliathRuin19': (-34, -8, 34, 7, 45), 'OsgiliathRuin20': (-31, -9, 31, 9, 47),
    'OsgiliathRuin20Snow': (-31, -9, 31, 9, 47), 'OsgiliathRuin21': (-18, -14, 17, 15, 60),
    'OsgiliathRuin21Snow': (-30, -28, 30, 28, 121), 'OsgiliathRuin21b': (-34, -28, 34, 28, 121),
    'OsgiliathRuin23': (-18, -9, 18, 9, 40), 'OsgiliathRuin23Snow': (-18, -9, 18, 9, 40),
    'OsgiliathRuin24': (-32, -9, 31, 9, 42), 'OsgiliathRuin24Snow': (-32, -9, 31, 9, 42),
    'OsgiliathStairs01': (-23, -30, 36, 27, 43), 'OsgiliathStairs02': (-7, -58, 86, 12, 60),
    'OsgiliathStairs03': (-28, -39, 21, 33, 35), 'OsgiliathStatue01': (-12, -19, 15, 24, 76),
    'OsgiliathStatue02': (-11, -13, 5, 14, 54), 'Outpost': (-69, -88, 53, 71, 112),
    'PBFangornRoot01': (-6, -8, 70, 11, 96), 'PBFangornRoot02': (-37, -60, 61, 25, 117),
    'PMClotheLine01': (-9, -14, 21, 17, 14), 'PTBush07': (-14, -13, 13, 14, 18), 'PTGrass14': (-11, -12, 11, 12, 13),
    'PelBush03': (-10, -11, 10, 11, 10), 'PelennorFieldsBattleDebris01': (-23, -18, 23, 18, 39),
    'PelennorFieldsBattleDebris02': (-5, -22, 23, 20, 43), 'PelennorFieldsBattleDebris03': (-25, -20, 25, 15, 10),
    'PelennorFieldsBattleDebris05': (-16, -12, 20, 8, 28), 'PelennorFieldsBattleDebris06': (-6, -12, 12, 11, 28),
    'PelennorFieldsBattleDebris07': (-59, -56, 48, 50, 14), 'PelennorFieldsBattleDebris08': (-22, -18, 21, 16, 11),
    'PelennorFieldsBattleDebris09': (-21, -24, 19, 13, 11), 'PelennorFieldsBattleDebris10': (-15, -17, 22, 13, 9),
    'PileDebris01': (-19, -22, 21, 21, 42), 'PileDebris02': (-19, -20, 20, 19, 27),
    'PileDebris03': (-25, -20, 21, 21, 34), 'RailTie': (-11, -12, 11, 8, 20), 'RivGTower': (-24, -24, 24, 24, 168),
    'RivGazebo': (-41, -27, 41, 27, 90), 'RivGazebo_S': (-41, -27, 41, 27, 90), 'RivOPWall1': (-5, -85, 5, 85, 48),
    'RivOPWall4': (-5, -66, 5, 66, 48), 'RivRHall': (-65, -116, 65, 116, 159), 'RivRTower': (-36, -46, 36, 46, 118),
    'RivWalkCurv': (-49, -55, 49, 55, 52), 'RivWalkCurvT': (-42, -55, 45, 49, 66),
    'RivWalkCurvT1': (-42, -55, 45, 49, 66), 'RivWalkRamp': (-52, -37, 52, 37, 54),
    'RivWalkway': (-37, -36, 37, 36, 52), 'RivWalkway3': (-37, -109, 37, 108, 52),
    'RivWalkway3T': (-32, -108, 33, 109, 66), 'RivWalkwayT1': (-32, -29, 33, 36, 66),
    'RohanFenceRuin01': (-103, -28, 29, 41, 66), 'RohanFenceRuin02': (-88, -30, 10, 44, 65),
    'RohanFlag': (-21, 8, 0, 9, 39), 'RohanHeroStatueNoLeadership': (-12, -23, 12, 23, 70),
    'RohanHouse01': (-32, -48, 33, 48, 58), 'RohanHouse02': (-52, -58, 52, 58, 58),
    'RohanHouse03': (-55, -46, 56, 46, 58), 'RohanHouse04': (-37, -49, 56, 63, 62),
    'RohanHouse05': (-63, -53, 20, 38, 56), 'RohanRefugeeCamp': (-45, -84, 61, 43, 31),
    'RohanRefugeeCampA': (-27, -33, 33, 30, 31), 'RohanRefugeeCampB': (-29, -23, 32, 27, 28),
    'RohanRefugeeCampC': (-30, -37, 29, 16, 28), 'RohanRuin02': (-55, -48, 52, 36, 62),
    'RohanTent01': (-18, -37, 18, 28, 27), 'RohanTent02': (-17, -39, 17, 30, 28), 'RohanWell': (-36, -36, 36, 36, 28),
    'RuinedTower': (-39, -23, 22, 21, 109), 'SBDock': (-16, -37, 16, 37, 35), 'SBFerry': (-13, -27, 13, 27, 25),
    'ShelobWall01': (-58, -36, 35, 34, 30), 'ShelobWall02': (-31, -28, 31, 28, 27),
    'ShelobWall03': (-69, -63, 55, 57, 44), 'ShelobWall04': (-54, -59, 50, 55, 73),
    'ShelobWall05': (-62, -36, 62, 52, 73), 'ShelobWall06': (-63, -32, 60, 46, 70),
    'ShelobWall08': (-32, -22, 32, 34, 70), 'ShireFence01': (-15, -1, 17, 1, 14),
    'ShireFence02': (-17, -14, 22, 3, 14), 'ShireFence03': (-15, -2, 17, 2, 10), 'ShireFence04': (-13, -5, 13, 5, 11),
    'ShireFence05': (-21, -1, 21, 1, 9), 'ShireFence06': (-20, -1, 21, 1, 9), 'ShireFood02': (-12, -16, 13, 11, 11),
    'ShireGeneric01': (-36, -36, 76, 75, 50), 'ShireGeneric02': (-27, -30, 33, 40, 44),
    'ShireGeneric03': (-30, -24, 27, 32, 43), 'ShireGeneric04': (-23, -26, 40, 33, 44),
    'ShireGeneric06': (-24, -48, 50, 48, 46), 'ShireGreenDragon': (-24, -106, 96, 109, 49),
    'ShireHalflingsLeaf02': (-12, -12, 12, 18, 13), 'ShireHedge04': (-22, -70, 27, 74, 66),
    'ShireLongbottomFarm': (-40, -102, 97, 47, 39), 'ShireMaggotsFarm': (-41, -53, 54, 30, 49),
    'ShireParty01': (-1, -26, 1, 26, 42), 'ShireParty02': (-2, -38, 2, 38, 42), 'ShireTent': (-50, -50, 59, 53, 45),
    'ShireWorkPit': (-46, -48, 48, 30, 54), 'SignalFire': (-45, -50, 42, 40, 129), 'Skeleton': (-12, -6, 14, 5, 3),
    'SpiderWebs01': (-11, -14, 11, 14, 29), 'SpiderWebs02': (-20, -15, 20, 15, 29),
    'SpiderWebs03': (-25, -24, 25, 24, 38), 'SpiderWebs04': (-16, -17, 16, 17, 25),
    'SpiderWebs05': (-20, -25, 20, 25, 39), 'SpiderWebs06': (-39, -14, 39, 14, 34),
    'SpiderWebs07': (-26, -13, 26, 13, 56), 'SpiderWebs08': (-26, -28, 24, 34, 24),
    'SpiderWebs09': (-20, -15, 25, 24, 18), 'SpiderWebs10': (-22, -17, 13, 17, 15),
    'SpiderWebs11': (-33, -16, 33, 16, 16), 'SpikeBarricade': (-10, -10, 10, 10, 26),
    'SpikeTripod': (-16, -14, 16, 18, 40), 'Statue01': (-13, -12, 13, 12, 88), 'Statue02': (-14, -12, 12, 12, 89),
    'Statue03': (-12, -11, 10, 10, 85), 'TEMP_Sphere': (-30, -30, 30, 30, 60), 'Table01': (-10, -7, 10, 7, 10),
    'Tent01': (-18, -21, 16, 28, 31), 'ThickWebs01': (-66, -9, 66, 9, 96), 'ThickWebs03': (-24, -22, 24, 22, 79),
    'ThickWebs04': (-41, -12, 41, 12, 16), 'ThickWebs05': (-41, -33, 41, 33, 60),
    'ThickWebs06': (-22, -53, 22, 56, 41), 'ThickWebs07': (-41, -21, 41, 21, 16),
    'TimberPile01': (-18, -39, 18, 39, 11), 'TimberPile02': (-26, -32, 14, 27, 8),
    'TimberPile03': (-30, -29, 46, 33, 9), 'TomBombadilHouse': (-44, -106, 47, 59, 77),
    'TombColumn02': (-11, -16, 19, 23, 34), 'TombColumn03': (-7, -7, 23, 14, 32),
    'TowerHills_TowerA': (-40, -40, 40, 40, 195), 'TowerHills_TowerC': (-35, -31, 35, 31, 202),
    'Tower_FromZeroHourThatCanTopple': (-26, -26, 26, 26, 156), 'TrollDrum': (-19, -38, 10, 43, 59),
    'UmbarHouse01': (-32, -34, 37, 40, 137), 'UmbarHouse02': (-36, -44, 59, 45, 114),
    'VictimWeb01': (-9, -11, 8, 9, 8), 'VineBarricade01': (-12, -23, 6, 19, 33),
    'VineBarricade02': (-15, -23, 19, 19, 32), 'WargLair': (-42, -45, 64, 62, 50),
    'WeaponRack01': (-8, -15, 8, 15, 30), 'WeaponRack02': (-5, -12, 6, 12, 30), 'WeaponRack03': (-5, -11, 5, 11, 30),
    'WeaponRack05': (-8, -15, 8, 15, 30), 'WeathertopColumn01': (-9, -11, 8, 11, 74),
    'WeathertopColumn02': (-8, -18, 8, 18, 66), 'WeathertopRuin02': (-13, -40, 13, 40, 73),
    'WeathertopRuin03': (-6, -32, 9, 34, 117), 'WeathertopRuin04': (-16, -61, 53, 63, 116),
    'WeathertopStair': (-49, -135, 37, 138, 9), 'WeathertopStatue03': (-20, -18, 19, 17, 13),
    'WeathertopWall02': (-6, -22, 6, 22, 47), 'WeathertopWall03': (-14, -62, 14, 62, 64),
    'WeathertopWall04': (-19, -17, 19, 17, 44), 'WildmenBuildingHouse': (-30, -36, 36, 37, 58),
    'WineVat': (-13, -9, 15, 9, 16), 'WoodBeams02': (-8, -17, 8, 17, 13),
    # signature places and dwarf masonry (signatures.py, dwarf_halls.py), measured the same way
    'RivCBTower': (-26, -79, 26, 116, 145),
    'FornostGate': (-69, -140, 152, 143, 221),
    'FornostGate2': (-69, -140, 119, 143, 140),
    'MoriaAquaduct01': (-21, -142, 21, 134, 198),
    'PMTomb01': (-27, -16, 27, 16, 32),
    'TombColumn01': (-7, -7, 7, 7, 31),
    'TombColumn04': (-7, -7, 7, 7, 31),
    'MBMMStatue1': (-24, -18, 24, 18, 62),
    'OsgiliathStatue04': (-30, -36, 29, 18, 35),
    'OsgiliathRuin22': (-5, -9, 5, 9, 24),
    'Erebortower': (-32, -30, 32, 35, 64),
    'WeathertopStatue01': (-8, -7, 8, 7, 79),
    'WeathertopStatue02': (-8, -7, 8, 7, 38),
    'EreborEdge': (-50, -32, 50, 0, 0),
    'EreborThrone': (-164, -93, 166, 97, 159),
    'BlueMtnCorner': (-50, -50, 75, 75, 104),
}
HANG_OK = 3.0           # a lip this high under a corner doesn't show
BURY_SHARE = .4         # sunk to meet the ground, a piece may lose this share of its height at the high end ...
BURY_MIN = 6.0          # ... or this much, whichever is more
LANDMARK_LEVEL = 10.0   # a landmark's ground rises no more than this under its footprint, end to end


def _ground(t, template, x, y, angle, scale=1.0):
    """(centre, lowest, highest) ground height under `template`'s FOOTPRINT box at (x, y) turned by `angle`, or None
    for a piece not in FOOTPRINT."""
    import math
    import numpy as np
    box = FOOTPRINT.get(template)
    if box is None:
        return None
    x0, y0, x1, y1 = (v * scale for v in box[:4])
    u, v = np.meshgrid(np.linspace(x0, x1, 5), np.linspace(y0, y1, 5))
    ca, sa = math.cos(angle), math.sin(angle)
    wx = np.append(x + ca * u - sa * v, x)
    wy = np.append(y + sa * u + ca * v, y)
    h, w = t.z.shape
    fr = np.clip(wy / 10.0 + t.border, 0, h - 1.001)
    fc = np.clip(wx / 10.0 + t.border, 0, w - 1.001)
    r0, c0 = fr.astype(int), fc.astype(int)
    dr, dc = fr - r0, fc - c0
    g = (t.z[r0, c0] * (1 - dr) * (1 - dc) + t.z[r0, c0 + 1] * (1 - dr) * dc + t.z[r0 + 1, c0] * dr * (1 - dc)
         + t.z[r0 + 1, c0 + 1] * dr * dc)
    return float(g[-1]), float(g[:-1].min()), float(g[:-1].max())


def unevenness(t, template, x, y, angle, scale=1.0):
    """How far the ground under the piece's box rises from its lowest to its highest point (0 if not in FOOTPRINT)."""
    g = _ground(t, template, x, y, angle, scale)
    return 0.0 if g is None else g[2] - g[1]


def seat(t, template, x, y, angle, scale=1.0):
    """The height offset (0 or below) that sits `template` on the ground at (x, y), turned by `angle`: sunk until its
    low side meets the ground when a corner would hang more than HANG_OK. None when the ground under it is too
    uneven for that (the high side would be buried past BURY_SHARE of its height), or when a building's foot would
    stand in the water. Pieces not in FOOTPRINT: 0."""
    g = _ground(t, template, x, y, angle, scale)
    if g is None:
        return 0.0
    centre, low, high = g
    height = FOOTPRINT[template][4] * scale
    if height > 30 and not template.startswith('LB') and wet_share(t, template, x, y, angle, scale) > WET_FOOT:
        return None
    if centre - low <= HANG_OK:
        return 0.0
    if high - low > max(BURY_MIN, BURY_SHARE * height):
        return None
    return -round(float(centre - low), 1)


WET_FOOT = .15      # more of a building's foot than this in the water: it doesn't stand there (Lake-town's stilt houses may)


def wet_share(t, template, x, y, angle, scale=1.0):
    """How much of the ground under the piece's box is water, 0-1, for a piece whose centre is dry (one set in the water
    is there on purpose). Iron keeps stood with a tower in the sea: only their centres were looked at (g149, g1306,
    visual survey, 2026-12-24)."""
    import math
    box = FOOTPRINT.get(template)
    if box is None or t.water is None or t.water[t.cell(x, y)]:
        return 0.0
    x0, y0, x1, y1 = (v * scale for v in box[:4])
    ca, sa = math.cos(angle), math.sin(angle)
    wet = [bool(t.water[t.cell(x + ca * u - sa * v, y + sa * u + ca * v)])
           for u in (x0 + (x1 - x0) * k / 4 for k in range(5)) for v in (y0 + (y1 - y0) * k / 4 for k in range(5))]
    return sum(wet) / len(wet)


def along(template, direction):
    """The angle that lays the piece's long side along `direction`: the wall pieces are modelled along their own y
    (a hold's walls stood out from the outpost like spokes, seen 2026-12-24)."""
    import math
    x0, y0, x1, y1, _ = FOOTPRINT.get(template, (-1, -1, 1, 1, 0))
    return direction if x1 - x0 >= y1 - y0 else direction - math.pi / 2


class Occupied:
    """The ground under the flat-bottomed pieces placed so far (their FOOTPRINT boxes, turned and scaled, `margin`
    wider), so clutter, a village's green and its beasts aren't set inside a house or a wall (2026-12-08: 48 maps,
    ~10 a map - grass, flowers, fruit trees and sheep standing in the houses; a gap to the house's centre is not
    enough for a house 150 across). `(x, y) in occupied`."""
    GRID = 200.0

    def __init__(self, objs=(), margin=6.0):
        self.margin = margin
        self.cells = {}
        for o in objs:
            self.add_object(o)

    def add_object(self, o):
        scale = next((float(v) for k, _, v in o.get('properties') or () if k == 'objectPrototypeScale'), 1.0)
        self.add(o['template'], o['x'], o['y'], float(o.get('angle') or 0.0), scale)

    def add(self, template, x, y, angle, scale=1.0):
        import math
        box = FOOTPRINT.get(template)
        if box is None:
            return
        m = self.margin
        x0, y0, x1, y1 = (v * scale for v in box[:4])
        entry = (x, y, math.cos(angle), math.sin(angle), x0 - m, y0 - m, x1 + m, y1 + m)
        reach = math.hypot(max(abs(x0), abs(x1)) + m, max(abs(y0), abs(y1)) + m)
        g = self.GRID
        for i in range(int((x - reach) // g), int((x + reach) // g) + 1):
            for j in range(int((y - reach) // g), int((y + reach) // g) + 1):
                self.cells.setdefault((i, j), []).append(entry)

    def __contains__(self, point):
        x, y = point
        for ox, oy, ca, sa, x0, y0, x1, y1 in self.cells.get((int(x // self.GRID), int(y // self.GRID)), ()):
            dx, dy = x - ox, y - oy
            u, v = ca * dx + sa * dy, -sa * dx + ca * dy
            if x0 < u < x1 and y0 < v < y1:
                return True
        return False


# Rocks (2026-12-08): nearly every rock model is a slice with a flat underside at its origin (biomes/rock_shapes.py,
# measured from the models), made for level ground: on a slope its downhill edge stood in the air. A probe of 64 maps:
# 64% of our rocks hung more than 8 at an edge, on EA's own maps 13%; rocks dressing cliffs and steep scree 89-96%.
ROCK_VISIBLE = .5         # sunk to meet the ground, at least this share of a rock still shows above it ...
ROCK_SHOW = 1.5           # ... (by this much): a rock is sunk no deeper than that ...
ROCK_HANG_MAX = 8.0       # ... and if an edge still hangs more than this (EA's own rocks: 86% hang less), it has
                          # no seat there


def seat_rock(t, template, x, y, angle, scale=1.0):
    """The height offset (0 or below) that sits a rock on the ground at (x, y), turned by `angle`: sunk until no part
    of its underside (rock_shapes) stands more than HANG_OK above the ground - but no deeper than leaves ROCK_VISIBLE
    of it showing. None when an edge would still hang more than ROCK_HANG_MAX. Rocks not in rock_shapes: 0."""
    import math
    import numpy as np
    shape = _rock_grids(template)
    if shape is None:
        return 0.0
    (x0, y0, x1, y1), under, top, u, v = shape
    u, v, under, top = u * scale, v * scale, under * scale, top * scale
    ca, sa = math.cos(angle), math.sin(angle)
    wx, wy = x + ca * u - sa * v, y + sa * u + ca * v
    h, w = t.z.shape
    fr = np.clip(wy / 10.0 + t.border, 0, h - 1.001)
    fc = np.clip(wx / 10.0 + t.border, 0, w - 1.001)
    r0, c0 = fr.astype(int), fc.astype(int)
    dr, dc = fr - r0, fc - c0
    g = (t.z[r0, c0] * (1 - dr) * (1 - dc) + t.z[r0, c0 + 1] * (1 - dr) * dc + t.z[r0 + 1, c0] * dr * (1 - dc)
         + t.z[r0 + 1, c0 + 1] * dr * dc)
    base = float(_ground_at(t, x, y))
    # A pillar, an arch or an outcrop open underneath stands on its feet: what is high above them on level ground isn't
    # an edge that hangs. Judged by its whole underside, no ground suited it, and 12 kinds of 88 - every stone pillar -
    # were always taken away (a "forest of stone pillars" with none in it, seen 2026-12-24).
    feet = under <= under.min() + ROCK_HANG_MAX * min(scale, 1.0)
    gap = float((base + under - g)[feet].max()) if _rock_open(template) else float((base + under - g).max())
    if gap <= HANG_OK:
        return 0.0
    deepest = float(np.quantile(base + top - g - ROCK_SHOW, 1 - ROCK_VISIBLE))     # (half of it still shows)
    sink = max(0.0, min(gap - 1.0, deepest))          # (its lowest edge a unit into the ground, where it can be)
    if gap - sink > ROCK_HANG_MAX:
        return None
    return -round(sink, 1)


def _rock_open(template):
    """Whether a rock is open underneath: no seat (seat_rock) by its whole underside even on level ground."""
    import numpy as np
    _, under, top, _, _ = _rock_grids(template)
    sink = max(0.0, min(float(under.max()) - 1.0, float(np.quantile(top - ROCK_SHOW, 1 - ROCK_VISIBLE))))
    return float(under.max()) - sink > ROCK_HANG_MAX


_ROCK_GRIDS = {}


def _rock_grids(template):
    """rock_shapes' grids for `template` as flat arrays over the squares the rock covers: (extent, under, top, u, v)
    with (u, v) each square's centre in the object's frame; None for a rock not measured."""
    if template not in _ROCK_GRIDS:
        import numpy as np
        from companion.biomes.rock_shapes import ROCK_SHAPES, GRID
        found = ROCK_SHAPES.get(template)
        if found is None:
            _ROCK_GRIDS[template] = None
        else:
            (x0, y0, x1, y1), under, top = found
            jj, ii = np.mgrid[0:GRID, 0:GRID]
            have = np.array([[c is not None for c in row] for row in under])
            u = x0 + (ii[have] + .5) * (x1 - x0) / GRID
            v = y0 + (jj[have] + .5) * (y1 - y0) / GRID
            und = np.array([c for row in under for c in row if c is not None], float)
            tp = np.array([c for row, hv in zip(top, have) for c, k in zip(row, hv) if k], float)
            _ROCK_GRIDS[template] = ((x0, y0, x1, y1), und, tp, u, v)
    return _ROCK_GRIDS[template]


def _ground_at(t, x, y):
    """The ground's height at (x, y), bilinear (as the game reads it under an object's origin)."""
    h, w = t.z.shape
    fr = min(max(y / 10.0 + t.border, 0), h - 1.001)
    fc = min(max(x / 10.0 + t.border, 0), w - 1.001)
    r0, c0 = int(fr), int(fc)
    dr, dc = fr - r0, fc - c0
    return (t.z[r0, c0] * (1 - dr) * (1 - dc) + t.z[r0, c0 + 1] * (1 - dr) * dc + t.z[r0 + 1, c0] * dr * (1 - dc)
            + t.z[r0 + 1, c0 + 1] * dr * dc)
