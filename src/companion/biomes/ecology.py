"""Per-region ecology: which textures and objects make up each landscape, and
how the landscape is put together (forest cover, tree spacing, rockiness).

Why curated, not keyword-matched: matching a region keyword against template
names gave Lothlorien nine mallorns and one boulder (LorienDarkRock) and
nothing else, so a "Luminous Wood" map came out as 800 identical trees and
200 identical rocks scattered evenly over one flat dirt texture. Real maps
are built from a small, deliberate kit per region: a canopy species or two,
edge and understory shrubs, ground cover, riparian plants, a rock family,
deadwood, and a terrain palette whose grass, leaf-litter, dirt, rock and
cliff textures belong together.

Every name below was picked from what the stock maps actually place (render
catalog `placed` counts) or paint (terrain `cells` counts), and looked at in
a swatch sheet for the textures. resolve() still checks each one against the
installed game and drops missing ones, so a modded install that renames a
template degrades to the generic kit rather than failing.

BFME2 draws at most 1,200 TREE-kind and 2,000 SHRUB-kind objects
(mapkit.vegetation); generation/vegetation.py budgets against those, using
the kinds resolve() reads from the game's own INI.
"""
from dataclasses import dataclass, field
import re
from functools import lru_cache

# Texture roles, in palette order. Later entries blend over earlier ones, and
# the cliff texture must be last (mapkit.blank.set_materials' cliff mapping).
TEXTURE_ROLES = ('bed', 'shore', 'grass', 'grass_alt', 'grass_lush', 'litter', 'field', 'dirt', 'track', 'rock', 'snow', 'cliff')
FIELD_TEXTURE = 'CropsType3'  # ploughed plots around hamlets (the Greywater Marches farmland uses it); per-region override via textures['field']


@dataclass
class Ecology:
    textures: dict                      # role -> texture name
    canopy: list                        # stands: each a list of tree templates that grow together
    margin_trees: list = field(default_factory=list)   # pioneer/edge trees at forest margins and copses
    feature_trees: list = field(default_factory=list)  # rare full-model giants at forest cores
    edge_shrubs: list = field(default_factory=list)    # dense thicket where forest meets open ground
    under_shrubs: list = field(default_factory=list)   # sparse shrubs under canopy
    ground_cover: list = field(default_factory=list)   # ferns/flowers under canopy and in glades
    meadow: list = field(default_factory=list)         # grass tufts and field bushes in open ground
    riparian: list = field(default_factory=list)       # rushes and reeds at the waterline
    rocks_large: list = field(default_factory=list)
    rocks_small: list = field(default_factory=list)
    deadwood: list = field(default_factory=list)
    critters: list = field(default_factory=list)
    remains: list = field(default_factory=list)        # bones/skulls around lairs
    forest_cover: float = 0.2           # target fraction of open land under canopy (before the tree budget trims it)
    tree_gap: tuple = (42.0, 85.0)      # spacing at forest core, at forest edge (world units)
    rockiness: float = 0.4              # 0..1 scales boulder groups and scree
    meadow_density: float = 0.5         # 0..1 scales meadow tufts
    snowline: float | None = None       # how far above the bases' ground snow is painted, if any (pipeline turns
                                        # it into a height for the map: the ground's own level varies by ~150)
    stream_bias: float = 0.0            # >0 favours narrow fordable streams over rivers


_GENERIC_TREES_DECIDUOUS = ['PTree10_Large', 'PTree09_Med', 'TreeDiospyros2', 'TreeDiospyros3', 'TreeGmelina', 'TreeHopea']
_GENERIC_TREES_CONIFER = ['TreeEvergreen03', 'TreeEvergreen03b', 'TreeEvergreen03c', 'TreeEvergreen03d']
_GENERIC_ROCKS_LARGE = ['DarkRockGrey05', 'DarkRockGrey16', 'DarkRockGrey18', 'DarkRockGrey14', 'DarkRockGrey08', 'DarkRockGrey06']
_GENERIC_ROCKS_SMALL = ['DarkRockGrey02', 'DarkRockGrey07', 'DarkRockGrey17', 'DarkRockGrey19', 'RockGrey02', 'RockGrey17']
_MEADOW = ['OptGrass09', 'OptGrass03', 'OptGrass10', 'OptGrass04', 'OptBushLG06', 'OptBushLG07', 'OptFieldBush01', 'OptFieldBush04']
_RIPARIAN = ['GladdenFieldsShrub01', 'GladdenFieldsShrub02', 'GladdenFieldsShrub03', 'OptGrass02']
_DEADWOOD = ['TreeLog', 'PTStump01', 'PTStump02', 'PTStump03', 'TreeSpruceStump']
_REMAINS = ['Bones04', 'Bones07', 'Bones02', 'Bones06', 'Bones03']

ECOLOGIES = {
    'lothlorien': Ecology(
        textures=dict(bed='RocksMud05', shore='LothlorienDirt06', grass='LothlorienGrass17', grass_alt='LothlorienGrass05',
                      grass_lush='LothlorienGrass16', litter='LothlorienGrass18', dirt='LothlorienDirt07',
                      track='LothlorienDirt01', rock='LothlorienDirt08', snow=None, cliff='CliffLothlorien02'),
        canopy=[['TreeLothlorien08', 'TreeLothlorien09', 'TreeLothlorien10'], ['TreeLothlorien09', 'TreeLothlorien11', 'TreeLothlorien08']],
        margin_trees=['TreeHarlindon02', 'TreeForlindon01', 'TreeForlindon02', 'TreeForlindon03'],
        feature_trees=['TreeLothlorien01', 'TreeLothlorien02', 'TreeLothlorien12'],
        edge_shrubs=['ForlindonShrub01', 'ForlindonShrub02', 'ForlindonShrub03', 'OptBushLG04', 'OptBushLG05'],
        under_shrubs=['ElvenWoodFlowerGrassOpt', 'ForlindonShrub02', 'OptBushLG07'],
        ground_cover=['Fern01', 'PTFlower05', 'PTFlower09', 'Fern01'],
        meadow=['ElvenWoodFlowerGrassOpt', 'ElvenWoodGrassOpt', 'OptGrass09', 'OptGrass03', 'OptBushLG06'],
        riparian=_RIPARIAN, rocks_large=['RockGrey16', 'RockGrey18', 'RockGrey05', 'LorienDarkRock'],
        rocks_small=['RockGrey02', 'RockGrey17', 'RockGrey07'], deadwood=['TreeLog', 'PTStump01', 'PTStump02'],
        critters=['DeerFemale', 'DeerMale', 'Rabbit', 'Dove_Perched'], remains=_REMAINS,
        forest_cover=0.42, tree_gap=(62.0, 115.0), rockiness=0.15, meadow_density=0.55, stream_bias=0.8),
    'mirkwood': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtMirkWood07', grass='GrassMirkWood04', grass_alt='GrassMirkWood02',
                      grass_lush='GrassMirkWood04', litter='GrassMirkWood01', dirt='DirtOldForest05',
                      track='DirtOldForest05', rock='RockMirkWood01', snow=None, cliff='CliffMirkWood01'),
        canopy=[['TreeMirkwood03', 'TreeMirkwood05a', 'TreeMirkwood01'], ['TreeMirkwood02', 'TreeMirkwood01a', 'TreeMirkwood04a'],
                ['TreeMirkwood02a', 'TreeMirkwood03a', 'TreeMirkwood03']],
        margin_trees=['TreeMirkwood04a', 'TreeMirkwood05a'],
        edge_shrubs=['MirkwoodShrub01', 'MirkwoodShrub02', 'MirkwoodShrub04'], under_shrubs=['MirkwoodShrub01', 'MirkwoodShrub03'],
        ground_cover=['Fern01', 'Fern01', 'PTBush07'], meadow=['MirkwoodShrub02', 'OptGrass09', 'OptBushLG06'],
        riparian=_RIPARIAN, rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=_GENERIC_ROCKS_SMALL,
        deadwood=['StumpMirkwood01', 'StumpMirkwood02', 'TreeLog'], critters=['Crow', 'Raccoon', 'Bat'], remains=_REMAINS + ['Cocooned02'],
        forest_cover=0.62, tree_gap=(52.0, 88.0), rockiness=0.25, meadow_density=0.3, stream_bias=0.6),
    'fangorn': Ecology(
        textures=dict(bed='RocksMud05', shore='FangornDirt12a', grass='FangornGrass17a', grass_alt='GrassOldForest02',
                      grass_lush='FangornDirt13ab', litter='FangornDirt13a', dirt='DirtOldForest01',
                      track='FangornDirt12a', rock='RockMirkWood01', snow=None, cliff='CliffFangorn01'),
        canopy=[['TreeOldForest01', 'TreeOldForest02', 'TreeOldForest03'], ['TreeDiospyros2', 'TreeOldForest01', 'TreeDalbergia3']],
        margin_trees=['TreeDiospyros3', 'TreeOldForest03'],
        edge_shrubs=['OldForestShrub08', 'OldForestShrub02', 'OldForestShrub06', 'OldForestShrub07'],
        under_shrubs=['OldForestShrub01', 'OldForestShrub04'], ground_cover=['Fern01', 'PBFangornRoot01', 'PBFangornRoot02', 'Fern01'],
        meadow=['OptGrass09', 'OptBushLG06', 'OldForestShrub09'], riparian=_RIPARIAN,
        rocks_large=['OldForestRock05', 'OldForestRock15'] + _GENERIC_ROCKS_LARGE[:4], rocks_small=_GENERIC_ROCKS_SMALL[:4] + ['OldForestROck07', 'OldForestRock02'],
        deadwood=['TreeLog', 'PTStump01', 'PTStump03'], critters=['Crow', 'Boar', 'Raccoon'], remains=_REMAINS,
        forest_cover=0.55, tree_gap=(50.0, 84.0), rockiness=0.3, meadow_density=0.35, stream_bias=0.5),
    'shire': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtShire04', grass='GrassShire01', grass_alt='GrassShire10',
                      grass_lush='GrassShire02', litter='GrassOldForest02', dirt='DirtShire04',
                      track='DirtOldForest01', rock='DirtShire04', snow=None, cliff='CliffShire02'),
        canopy=[['TreeOldForest01', 'TreeOldForest02', 'TreeOldForest03'], ['TreeShire03', 'TreeShire02', 'TreeShire01']],
        margin_trees=['TreeShire02', 'TreeShire03', 'TreeShire01'],
        edge_shrubs=['OldForestShrub08', 'OldForestShrub02', 'OldForestShrub01', 'OldForestShrub06'],
        under_shrubs=['OldForestShrub04', 'OldForestShrub07'], ground_cover=['Fern01', 'PTFlower05', 'PTFlower09'],
        meadow=['OptGrass09', 'OptGrass03', 'OptFieldBush01', 'OptFieldBush04', 'PTFlower05', 'OptGrass10'],
        riparian=_RIPARIAN, rocks_large=_GENERIC_ROCKS_LARGE + ['OldForestRock05'], rocks_small=_GENERIC_ROCKS_SMALL + ['OldForestROck07', 'OldForestRock02'],
        deadwood=['TreeLog', 'PTStump01', 'PTStump02'], critters=['Rabbit', 'Duck', 'Sheep', 'Dove_white_in_game'], remains=_REMAINS,
        forest_cover=0.22, tree_gap=(44.0, 88.0), rockiness=0.1, meadow_density=0.8, stream_bias=0.7),
    'rohan': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtRohan05', grass='GrassRohan04', grass_alt='GrassRohan14',
                      grass_lush='GrassRohan15', litter='GrassRohan09', dirt='RohanDirt01',
                      track='DirtRohan05', rock='DirtRohan05', snow=None, cliff='CliffRohan03'),
        canopy=[_GENERIC_TREES_CONIFER, ['PTree10_Large', 'PTree09_Med', 'TreeDiospyros2']],
        margin_trees=['PTree09_Med', 'TreeEvergreen03b'],
        edge_shrubs=['EttenmoorsShrub01', 'EttenmoorsShrub02', 'OptBushLG06'], under_shrubs=['EttenmoorsShrub03'],
        ground_cover=['PTGrass15', 'PTGrass14'], meadow=['OptGrass09', 'EttenmoorsShrub02', 'OptGrass04', 'OptBushLG07', 'OptGrass08'],
        riparian=_RIPARIAN, rocks_large=['EdorasRock15', 'EdorasRock05', 'EdorasRock01', 'EdorasRock18'],
        rocks_small=['EdorasRock02', 'EdorasRock07', 'EdorasRock17', 'EdorasRock19'],
        deadwood=['PTStump01', 'TreeLog'], critters=['HorseGrazing2', 'Rabbit', 'ElkFemale'], remains=_REMAINS,
        forest_cover=0.07, tree_gap=(48.0, 95.0), rockiness=0.5, meadow_density=0.9),
    'gondor': Ecology(
        textures=dict(bed='RocksMud05', shore='IthilienDirt11', grass='GrassMediumType46', grass_alt='GrassHarlindon06',
                      grass_lush='IthilienGrass01', litter='GrassHarlindon07', dirt='IthilienDirt12',
                      track='IthilienDirt11', rock='RockIthilien01', snow=None, cliff='IthilienCliff01'),
        canopy=[['PTree10_Large', 'PTree09_Med', 'TreeGmelina'], ['TreeDiospyros2', 'TreeDiospyros3', 'TreeHopea'],
                ['TreeBanyan2', 'TreeBanyan3', 'TreeBanyan4']],
        margin_trees=['TreeHeaven', 'PTree09_Med'],
        edge_shrubs=['PelBush01', 'PelBush03', 'OptBushLG06', 'OptBushLG05'], under_shrubs=['PelBush02', 'OptBushLG03'],
        ground_cover=['Fern01', 'PTFlower05', 'PTFlower09'], meadow=['OptGrass09', 'OptGrass03', 'OptBushLG07', 'OptFieldBush01', 'PTFlower05'],
        riparian=_RIPARIAN, rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=_GENERIC_ROCKS_SMALL,
        deadwood=_DEADWOOD, critters=['DeerFemale', 'Rabbit', 'Dove_white_in_game'], remains=_REMAINS,
        forest_cover=0.25, tree_gap=(44.0, 86.0), rockiness=0.35, meadow_density=0.6, stream_bias=0.2),
    'isengard': Ecology(
        textures=dict(bed='RocksMud05', shore='IsengardDirt02', grass='GrassIsengard06', grass_alt='GrassIsengard03',
                      grass_lush='GrassIsengard04', litter='GrassIsengard04', dirt='IsengardDirt01',
                      track='IsengardDirt02', rock='RockIsengard05', snow=None, cliff='CliffIsengard02'),
        canopy=[_GENERIC_TREES_CONIFER, ['TreeDead01', 'TreeDead02', 'GenericDeadTree']],
        margin_trees=['TreeDead05', 'TreeEvergreen03c'],
        edge_shrubs=['OptBushLG06', 'OptBushLG08', 'EttenmoorsShrub03'], under_shrubs=['OptBushLG03'],
        ground_cover=['PTGrass15'], meadow=['OptGrass09', 'OptBushLG07', 'OptGrass04'], riparian=_RIPARIAN,
        rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=_GENERIC_ROCKS_SMALL,
        deadwood=['PTStump01', 'PTStump02', 'PTStump03', 'PTStump02b', 'TreeLog'], critters=['Crow'], remains=_REMAINS,
        forest_cover=0.12, tree_gap=(48.0, 92.0), rockiness=0.55, meadow_density=0.4),
    'mordor': Ecology(
        textures=dict(bed='RocksMordorMud01', shore='RocksMordorMud01', grass='DirtMordor01', grass_alt='DirtMordor04',
                      grass_lush='DirtMordor03', litter='DirtMordor04', dirt='DirtMordor08',
                      track='DirtMordor03', rock='RockMordor01', snow=None, cliff='CliffMordor03'),
        canopy=[['TreeDead01', 'TreeDead02', 'TreeDead05', 'GenericDeadTree']],
        margin_trees=['TreeDead06', 'TreeDead07'],
        edge_shrubs=['MinasMorgulShrub01', 'MinasMorgulShrub02'], under_shrubs=['MinasMorgulShrub02'],
        ground_cover=[], meadow=['MinasMorgulShrub01', 'MinasMorgulShrub02'], riparian=['MinasMorgulShrub01'],
        rocks_large=['MordorRockClump01', 'MordorRockClump08', 'MordorRockClump10', 'MordorRockClump02', 'MordorRockClump14', 'MordorRockClump07'],
        rocks_small=['MordorRockClump06', 'MordorRockClump09', 'MordorRockClump11', 'MordorRockClump04', 'MordorRockClump13'],
        deadwood=['Bones04', 'Bones07'], critters=['Crow'], remains=_REMAINS,
        forest_cover=0.03, tree_gap=(60.0, 120.0), rockiness=0.95, meadow_density=0.15),
    'moria': Ecology(
        # (worn ground is bare earth: DirtCaradhras04's snow patches tiled into camouflage round camps and houses;
        # shores and forest floors too: DirtCaradhras03 lay as scraps of snow by the water, down in a green valley)
        textures=dict(bed='RocksMud05', shore='DirtCaradhras01', grass='GrassEregion07', grass_alt='GrassIsengard03',
                      grass_lush='GrassEregion07', litter='DirtCaradhras05', dirt='DirtCaradhras01',
                      track='DirtCaradhras01', rock='RockCaradhras04', snow='SnowCaradhras06', cliff='CliffCaradhras03'),
        canopy=[['TreeEvergreen01b', 'TreeEvergreen02b', 'TreeEvergreen01c']],
        margin_trees=['TreeEvergreen03b'],
        edge_shrubs=['SnowyShrub04', 'SnowyShrub05', 'OptBushLG06'], under_shrubs=['SnowyShrub01'],
        ground_cover=[], meadow=['OptGrass09', 'OptBushLG07', 'SnowyShrub05'], riparian=_RIPARIAN,
        rocks_large=['SnowyRock08', 'SnowyRock14', 'SnowyRock04', 'IronHillsRockyOutcropping04', 'IronHillsRockyOutcropping03'],
        rocks_small=['SnowyRock02', 'SnowyRock07', 'SnowyRock17', 'DarkRockGrey02'],
        deadwood=['TreeSnowyDeadLog01', 'TreeSpruceStump'], critters=['Crow', 'Wolf'], remains=_REMAINS,
        forest_cover=0.1, tree_gap=(40.0, 80.0), rockiness=0.9, meadow_density=0.25, snowline=110.0),
    'harad': Ecology(
        # (The sands of the game's own Harad. The ground was SandMediumType13, which is almost white: beside anything
        # else it read as snow lying on a desert, half of every map - seen in the visual survey, 2026-12-24.)
        textures=dict(bed='SandType3wet', shore='SandType3wet', grass='DirtRhun07', grass_alt='DirtHarad01',
                      grass_lush='LotRSandType01', litter='SandType3med', dirt='DirtRhun02', track='DirtMediumType12',
                      rock='SandMediumType2b', snow=None, cliff='LotRDesertCliffType02'),
        canopy=[['TreeHarad01', 'TreeHarad02', 'TreeHarad03']], margin_trees=['TreeHarad02', 'TreeAcacia'],
        edge_shrubs=['PelBush01', 'PelBush03'], under_shrubs=['PelBush02'], ground_cover=['PTGrass15'],
        meadow=['PTGrass14', 'PTGrass15', 'PelBush01', 'OptGrass08'], riparian=['GladdenFieldsShrub02', 'OptGrass02'],
        rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=['RockGrey02', 'RockGrey17', 'RockGrey07'],
        deadwood=['TreeDead05', 'Bones04'], critters=['Crow'], remains=_REMAINS + ['DragonBones'],
        forest_cover=.04, tree_gap=(55.0, 110.0), rockiness=.4, meadow_density=.3),
    'rhun': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtRhun01', grass='GrassRhun02', grass_alt='GrassRhun01',
                      grass_lush='GrassRhun03', litter='DirtRhun02a', dirt='DirtRhun02', track='DirtRhun07',
                      rock='DirtRhun03', snow=None, cliff='CliffRhun01'),
        canopy=[['TreeAcacia', 'TreeDiospyros3', 'PTree09_Med']], margin_trees=['TreeAcacia'],
        edge_shrubs=['EttenmoorsShrub02', 'OptBushLG06'], under_shrubs=['EttenmoorsShrub03'], ground_cover=['PTGrass14'],
        meadow=['OptGrass09', 'OptGrass08', 'EttenmoorsShrub02', 'OptGrass04'], riparian=_RIPARIAN,
        rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=_GENERIC_ROCKS_SMALL, deadwood=['PTStump01', 'Bones04'],
        critters=['HorseGrazing2', 'Crow'], remains=_REMAINS, forest_cover=.05, tree_gap=(55.0, 105.0), rockiness=.3,
        meadow_density=.85),
    'fornost': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtHarlindon02', grass='GrassBrownLands08', grass_alt='GrassBrownLands07',
                      grass_lush='GrassHarlindon06', litter='GrassOldForest02', dirt='DirtHarlindon02',
                      track='DirtHarlindon02', rock='RockEttenmoors01', snow=None, cliff='CliffEttenmoors01'),
        canopy=[['TreeOldForest02', 'TreeDiospyros2', 'TreeOldForest03'], _GENERIC_TREES_CONIFER],
        margin_trees=['TreeDead01', 'TreeEttenmoors02'], edge_shrubs=['OldForestShrub08', 'EttenmoorsShrub01', 'OptBushLG06'],
        under_shrubs=['OldForestShrub04'], ground_cover=['Fern01'], meadow=['OptGrass09', 'EttenmoorsShrub02', 'OptGrass04'],
        riparian=_RIPARIAN, rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=_GENERIC_ROCKS_SMALL, deadwood=_DEADWOOD,
        critters=['Crow', 'Wolf'], remains=_REMAINS, forest_cover=.18, tree_gap=(44.0, 88.0), rockiness=.45,
        meadow_density=.6),
    'erebor': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtErebor01', grass='GrassErebor03', grass_alt='GrassErebor06',
                      grass_lush='GrassIronHills02', litter='GrassIronHills06', dirt='DirtErebor01', track='DirtHarlindon02',
                      rock='RockErebor01', snow='SnowCaradhras06', cliff='CliffErebor03'),
        canopy=[['TreeIronHills01', 'TreeIronHills03', 'TreeIronHills04'], ['TreeEvergreen01b', 'TreeEvergreen02b']],
        margin_trees=['TreeIronHills02', 'TreeIronHillsDead01'], edge_shrubs=['SnowyShrub04', 'OptBushLG06', 'EttenmoorsShrub01'],
        under_shrubs=['SnowyShrub05'], ground_cover=[], meadow=['OptGrass09', 'OptBushLG07', 'EttenmoorsShrub02'],
        riparian=_RIPARIAN, rocks_large=['IronHillsRockyOutcropping04', 'IronHillsRockyOutcropping03'] + _GENERIC_ROCKS_LARGE[:3],
        rocks_small=_GENERIC_ROCKS_SMALL, deadwood=['TreeIronHillsDeadLog01', 'TreeSpruceStump'], critters=['Crow', 'ElkMale'],
        remains=_REMAINS, forest_cover=.12, tree_gap=(40.0, 80.0), rockiness=.85, meadow_density=.35, snowline=210.0),
    'dale': Ecology(
        textures=dict(bed='RocksMud05', shore='IthilienDirt12', grass='GrassIronHills02', grass_alt='GrassHarlindon01',
                      grass_lush='GrassHarlindon06', litter='GrassHarlindon07', dirt='DirtHarlindon10', track='DirtHarlindon02',
                      rock='RockErebor01', snow=None, cliff='CliffIronHills10'),
        canopy=[['TreeIronHills01', 'TreeIronHills03'], _GENERIC_TREES_DECIDUOUS[:3]], margin_trees=['TreeIronHills04', 'PTree09_Med'],
        edge_shrubs=['OptBushLG06', 'OptBushLG07', 'ForlindonShrub01'], under_shrubs=['OptBushLG03'], ground_cover=['Fern01'],
        meadow=_MEADOW, riparian=_RIPARIAN, rocks_large=_GENERIC_ROCKS_LARGE, rocks_small=_GENERIC_ROCKS_SMALL,
        deadwood=_DEADWOOD, critters=['Duck', 'Chicken', 'Rabbit'], remains=_REMAINS, forest_cover=.18,
        tree_gap=(44.0, 86.0), rockiness=.35, meadow_density=.6, stream_bias=.1),
    'ettenmoors': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtEttenmoors02', grass='GrassDeadMarshes01', grass_alt='GrassBrownLands08',
                      grass_lush='GrassEttenmoors03', litter='DirtEttenmoors01', dirt='DirtEttenmoors02', track='DirtEttenmoors03',
                      rock='RockEttenmoors01', snow='SnowEttenmoors01', cliff='CliffEttenmoors01'),
        canopy=[['TreeEttenmoors01', 'TreeEttenmoors02', 'TreeEttenmoors03'], ['TreeSnowySpruce01', 'TreeSnowySpruce02']],
        margin_trees=['TreeSnowyDead05', 'TreeEttenmoors02'], edge_shrubs=['EttenmoorsShrub02', 'EttenmoorsShrub01', 'SnowyShrub05'],
        under_shrubs=['EttenmoorsShrub03'], ground_cover=[], meadow=['EttenmoorsShrub02', 'EttenmoorsShrub01', 'OptGrass09'],
        riparian=_RIPARIAN, rocks_large=['SnowyRock08', 'SnowyRock14', 'SnowyRock04'] + _GENERIC_ROCKS_LARGE[:2],
        rocks_small=['SnowyRock02', 'SnowyRock07', 'SnowyRock17'], deadwood=['TreeSnowyDeadLog01', 'TreeSpruceStump'],
        critters=['Wolf', 'Crow'], remains=_REMAINS + ['GiantSkull01', 'GiantSkull02'], forest_cover=.12,
        tree_gap=(42.0, 84.0), rockiness=.8, meadow_density=.55, snowline=50.0),
    'neutral': Ecology(
        textures=dict(bed='RocksMud05', shore='DirtHarlindon02', grass='GrassMediumType40', grass_alt='GrassMediumType44b',
                      grass_lush='GrassHarlindon06', litter='GrassHarlindon07', dirt='DirtHarlindon02',
                      track='DirtHarlindon02', rock='RockIthilien01', snow=None, cliff='CliffEttenmoors01'),
        canopy=[_GENERIC_TREES_DECIDUOUS[:3], _GENERIC_TREES_CONIFER],
        margin_trees=['TreeHeaven', 'PTree09_Med'],
        edge_shrubs=['OptBushLG06', 'OptBushLG07', 'EttenmoorsShrub02'], under_shrubs=['OptBushLG03', 'OptBush03'],
        ground_cover=['Fern01'], meadow=_MEADOW, riparian=_RIPARIAN, rocks_large=_GENERIC_ROCKS_LARGE,
        rocks_small=_GENERIC_ROCKS_SMALL, deadwood=_DEADWOOD, critters=['Rabbit', 'DeerFemale', 'Boar'], remains=_REMAINS,
        forest_cover=0.2, tree_gap=(44.0, 86.0), rockiness=0.4, meadow_density=0.6, stream_bias=0.3),
}

_LIST_FIELDS = ('margin_trees', 'feature_trees', 'edge_shrubs', 'under_shrubs', 'ground_cover', 'meadow', 'riparian',
                'rocks_large', 'rocks_small', 'deadwood', 'critters', 'remains')
# The loudest colours stay in their own region: next door they stood out like lamps - lime trees on the grey Ettenmoors,
# moss-green boulders on Rohan's dry grass (11 of 132 surveyed maps, 2026-12-24)
# Nothing green grows in Mordor: a neighbour's share of the land put banyans and elms in full leaf on its ash (visual
# survey, 2026-12-24). Only dead trees come into it from outside.
DEAD_LANDS = {'mordor'}
_LIFELESS = re.compile(r'Dead|Burnt|Charred|Rock|Bone|Skel|Stump|Mordor|Morgul', re.I)
HOME_ONLY = {'TreeShire02', 'TreeLothlorien01', 'TreeLothlorien02', 'TreeLothlorien12', 'OldForestRock02', 'OldForestRock05', 'OldForestRock15'}
_NUMBER_FIELDS = ('forest_cover', 'rockiness', 'meadow_density', 'stream_bias')


@lru_cache(maxsize=1)
def _assets():
    from mapworkshop.assets.library import GameAssets
    return GameAssets.shared()


@lru_cache(maxsize=4096)
def kind(template):
    """'tree' / 'shrub' for templates the game draws from its 1,200-tree and
    2,000-shrub buffers, else None (full models: drawn without a cap)."""
    try:
        record = _assets().template_model(template)
    except Exception:
        return None
    if not record or not record.get('tree'):
        return None
    kinds = record.get('kinds') or ()
    return 'tree' if 'TREE' in kinds else 'shrub' if 'SHRUB' in kinds else None


def _installed(names):
    from companion.biomes.asset_rules import BROKEN       # in the game's lists, but not drawable from its files
    templates = _assets().templates
    return [n for n in names if n and n.lower() in templates and n not in BROKEN]


def _installed_texture(name):
    return bool(name) and name.lower() in _assets().terrain_textures


@dataclass
class Resolved:
    """An Ecology blended for one map and checked against the install."""
    textures: list                    # palette, in TEXTURE_ROLES order (roles without a texture dropped)
    role_index: dict                  # role -> palette index (missing roles mapped to a sensible stand-in)
    canopy: list                      # [(weight, [templates])]
    lists: dict                       # field -> [(template, weight)]
    numbers: dict
    tree_gap: tuple
    snowline: float | None
    dominant: str


def resolve(weights: dict) -> Resolved:
    """Blend the ecologies of the regions in `weights` (region id -> share):
    the dominant region supplies the terrain palette (mixing two grass sets
    reads as mud), every region with a real share contributes its canopy
    stands and object kits in proportion, and numeric character (forest
    cover, rockiness, ...) is the weighted average."""
    shares = {}
    for r, w in weights.items():
        if w > 0:
            key = r if r in ECOLOGIES else 'neutral'
            shares[key] = shares.get(key, 0.0) + w
    if not shares:
        shares = {'neutral': 1.0}
    total = sum(shares.values())
    shares = {r: w / total for r, w in shares.items()}
    dominant = max(shares, key=shares.get)
    # Minor shares under 15% would sprinkle a foreign tree or two at random
    # spots - exactly the "thrown around" look this module exists to avoid.
    contributors = {r: w for r, w in shares.items() if w >= 0.15 or r == dominant}
    norm = sum(contributors.values())
    contributors = {r: w / norm for r, w in contributors.items()}

    base = ECOLOGIES[dominant]
    fallback = ECOLOGIES['neutral']
    palette, role_index = [], {}
    for role in TEXTURE_ROLES:
        name = base.textures.get(role, FIELD_TEXTURE if role == 'field' else None)
        if not _installed_texture(name):
            name = fallback.textures.get(role) if role != 'snow' else None
        if role == 'snow' and base.snowline is None:
            name = None
        if name and _installed_texture(name):
            if name in palette and role != 'cliff':
                role_index[role] = palette.index(name)
                continue
            role_index[role] = len(palette)
            palette.append(name)
    # The cliff texture must be the palette's last entry; it is unique to that role.
    stand_in = dict(field='dirt', grass_alt='grass', grass_lush='grass', litter='grass_alt', dirt='track', track='dirt',
                    rock='dirt', snow='rock', shore='dirt', bed='shore', cliff='rock')
    if 'grass' not in role_index:
        raise RuntimeError('No grass texture installed for the terrain palette - is the game data set up?')
    for _ in range(len(TEXTURE_ROLES)):
        for role, other in stand_in.items():
            if role not in role_index and other in role_index:
                role_index[role] = role_index[other]
    for role in TEXTURE_ROLES:
        role_index.setdefault(role, role_index['grass'])

    canopy = []
    lists = {f: [] for f in _LIST_FIELDS}
    for region, share in contributors.items():
        eco = ECOLOGIES[region]
        stands = [[n for n in _installed(s) if region == dominant or n not in HOME_ONLY] for s in eco.canopy]
        if dominant in DEAD_LANDS and region != dominant:
            stands = [[n for n in s if _LIFELESS.search(n)] for s in stands]
        stands = [s for s in stands if s]
        for stand in stands:
            canopy.append((share / len(stands), stand))
        for f in _LIST_FIELDS:
            names = _installed(getattr(eco, f))
            if region != dominant:
                names = [n for n in names if n not in HOME_ONLY]
                if dominant in DEAD_LANDS:       # (green tufts and flowers as well as trees)
                    names = [n for n in names if _LIFELESS.search(n)]
            for n in names:
                lists[f].append((n, share / max(len(names), 1)))
    if not canopy:
        canopy = [(1.0, s) for s in (_installed(x) for x in fallback.canopy) if s]
    for f in _LIST_FIELDS:
        if not lists[f] and f not in ('feature_trees',):
            names = _installed(getattr(fallback, f))
            lists[f] = [(n, 1.0 / max(len(names), 1)) for n in names]

    numbers = {f: sum(getattr(ECOLOGIES[r], f) * w for r, w in contributors.items()) for f in _NUMBER_FIELDS}
    gap = tuple(sum(ECOLOGIES[r].tree_gap[i] * w for r, w in contributors.items()) for i in range(2))
    return Resolved(textures=palette, role_index=role_index, canopy=canopy, lists=lists, numbers=numbers,
                    tree_gap=gap, snowline=base.snowline, dominant=dominant)
