"""More of the game's own trees, plants and rocks for each region, and each map its own choice of them.

Every region had one to three kinds of wood and the same dozen plants and stones on every map; of 2,077 scenery pieces on
EA's and the 1.09 community maps, 300 of our maps held 951 (owner 2026-12-25: "a ton of them slipped through"). These are
the ones left out, sorted by the lands mappers set them in and by eye (photographed, local/scratch/unused). vary() draws a
few stands and lists for a map from the region's own and these, so two maps of one land grow different woods, and a wood
is still a few kinds in patches, never all of them at once."""
import random
from dataclasses import replace

OAKS = ['TreeDalbergia', 'TreeDalbergia2', 'TreeDalbergia4', 'TreeDalbergia5']           # dark, upright broadleaf
SPREADING = ['TreeDipter', 'TreeFall12', 'TreeNew01', 'TreeIndica']                        # round heads
OPEN_OAKS = ['TreeFall09', 'TreeFall10', 'TreeEvergreen02c', 'TreeEvergreen02d']           # sprawling, light through them
GREY_GREEN = ['TreeFall05', 'TreeFall06', 'TreeFall07', 'TreeFall08', 'TreeFall11']
PARASOL = ['TreeFall01', 'TreeFall02', 'TreeFall03']                                       # low, flat-headed, dry
MAQUIS = ['TreeEvergreen01', 'TreeEvergreen01d', 'TreeEvergreen02d']
DARK_PINES = ['TreeF03', 'TreeF04', 'TreeLowLODIronHills', 'PTreePine01']
BRIGHT_SPRUCE = ['Spruce01_L', 'Spruce02_L', 'Spruce01', 'PTreePine02']
MEADOW_OAKS = ['Tree01', 'Tree01_L', 'Tree03_L', 'Tree04', 'Tree05']
LIME = ['Tree03a_L', 'Tree03aL_L', 'Tree03aD_L']
AUTUMN = ['TreeLowLODTowerHills', 'PTreeDogwood01', 'Tree03a_S']
SNOWY = ['TreeSnowySpruce03', 'TreeSnowySpruce04', 'TreeSnowySpruce01']
ICE_DEAD = ['TreeSnowyDead06', 'TreeSnowyDead07', 'TreeSnowyDead08']
FROST_DEAD = ['TreeSnowyDead01', 'TreeSnowyDead02', 'TreeSnowyDead03', 'TreeSnowyDead04']
SOUTHERN = ['TreeBanyan', 'TreeFall04', 'TreeBanyan2']
CYPRESS = ['PTreeCypress01', 'PTreeCypress02']
MOSSY_GIANTS = ['TreeF01', 'TreeF02']
GREEN_GIANTS = ['PTree23', 'PTree24', 'PTree25']
EDORAS_LARGE = ['EdorasRock04', 'EdorasRock06', 'EdorasRock08', 'EdorasRock09', 'EdorasRock10', 'EdorasRock13']
EDORAS_SMALL = ['EdorasRock14', 'EdorasRock16', 'EdorasRock12', 'EdorasRock03']
DARK_LARGE = ['DarkRockGrey15', 'DarkRockGrey03', 'DarkRockGrey10', 'DarkRockGrey12', 'DarkRockGrey11']
TAN_LARGE = ['RockGrey13', 'RockGrey09', 'RockGrey10', 'RockGrey12', 'RockGrey11']
TAN_SMALL = ['RockGrey20', 'RockGrey21', 'RockGrey22', 'RockGrey23', 'RockGrey24']
SNOW_LARGE = ['SnowyRock03', 'SnowyRock05', 'SnowyRock06', 'SnowyRock09', 'SnowyRock11', 'SnowyRock13', 'SnowyRock15']
SNOW_SMALL = ['SnowyRock18', 'SnowyRock19']
TRUNKS = ['PTrunk_S', 'PTrunk_M', 'PTrunk_L']                                              # snags: broken-off trunks

# stands: [(chance against a region's own stands at 1 each, the trees)]; the rest: pieces added to the region's own list
POOLS = {
    'lothlorien': dict(stands=[(.35, CYPRESS), (.3, ['ElvenWoodTreeOpt', 'TreeLothlorien09'])], margin_trees=['Tree07'], deadwood=['TreeLichen', 'TreeOldForest04']),
    'mirkwood': dict(stands=[(.7, ['TreeF03', 'TreeF04', 'TreeMirkwood02a']), (.6, ['TreeDalbergia4', 'TreeFall11', 'TreeFall06'])],
                     feature_trees=MOSSY_GIANTS, margin_trees=['TreeLichen', 'TreeF03'], edge_shrubs=['OldForestShrub05'],
                     deadwood=['TreeMirkwood04', 'TreeMirkwood05', 'TreeMirkwood06', 'TreeOldForest04', 'PTree15_Some_Life'], rocks_large=DARK_LARGE[:2] + DARK_LARGE[3:]),
    'fangorn': dict(stands=[(.8, OAKS), (.6, ['TreeFall12', 'TreeDipter', 'TreeOldForest02']), (.5, GREY_GREEN)],
                    feature_trees=MOSSY_GIANTS + ['PTree24'], margin_trees=['TreeLichen', 'TreeCollapsed'], edge_shrubs=['OldForestShrub03', 'OldForestShrub05'],
                    deadwood=['TreeOldForest04', 'PTStump01b', 'TreeFallDead01'], rocks_large=DARK_LARGE[:2]),
    'shire': dict(stands=[(.9, LIME), (.9, MEADOW_OAKS), (.7, SPREADING), (.4, OPEN_OAKS), (.25, ['Tree07', 'Tree05', 'Tree01']), (.3, AUTUMN)],
                  feature_trees=GREEN_GIANTS, margin_trees=['Tree01', 'Tree05_L', 'Tree03'], edge_shrubs=['OptBushLG02', 'OptBushLG01', 'ShrubShireHedge03'],
                  meadow=['PTFlower03', 'PTFlower14', 'PTFlower02', 'OptBushLG01'], deadwood=['PTStump01b', 'TreeOldForest04']),
    'rohan': dict(stands=[(.9, ['TreeDalbergia5', 'TreeDalbergia2', 'PTree12_Tiny']), (.7, PARASOL), (.7, MAQUIS), (.6, SPREADING)],
                  margin_trees=['TreeFall03', 'PTree12_Tiny'], edge_shrubs=['OptBushLG01', 'OptBush01'], meadow=['OptGrass06', 'OptGrass07', 'OptFieldBush06'],
                  rocks_large=EDORAS_LARGE, rocks_small=EDORAS_SMALL, deadwood=['TreeFallDead01', 'PTStump01b']),
    'gondor': dict(stands=[(.8, SPREADING), (.7, OAKS), (.7, MAQUIS), (.6, CYPRESS + ['TreeMango']), (.5, OPEN_OAKS), (.4, SOUTHERN), (.4, ['TreeSnowbell3', 'TreeSnowbell4', 'TreeSnowbell'])],
                   feature_trees=['TreeFall04', 'TreeBanyan'], margin_trees=['PTreeCypress02', 'TreeSnowbell3', 'TreeMango'], edge_shrubs=['OptBushLG01', 'OptBushLG02'],
                   meadow=['PTFlower03', 'PTFlower14', 'OptBush01'], rocks_large=TAN_LARGE[:2] + EDORAS_LARGE[:3], deadwood=['TreeFallDead01', 'PTStump01b']),
    'isengard': dict(stands=[(.7, ['TreeDalbergia4', 'TreeFall07', 'TreeEvergreen03d']), (.6, MAQUIS), (.4, ['PTree13_Dead', 'ElvenWoodDeadTreeOpt', 'TreeDead01'])],
                     margin_trees=['ElvenWoodDeadTreeOpt'], rocks_large=DARK_LARGE + EDORAS_LARGE[:2], rocks_small=EDORAS_SMALL[:2], deadwood=['PTStump01b', 'TreeFallDead01'] + TRUNKS),
    'mordor': dict(stands=[(.6, ['PTree13_Dead', 'GenericNONInteractableOptimizedDeadTree', 'TreeDead05']), (.5, ['ElvenWoodDeadTreeOpt', 'TreeDead02'])],
                   rocks_large=['MordorRockClump15', 'MordorRockClump19'], deadwood=TRUNKS),
    'moria': dict(stands=[(1.0, SNOWY), (.6, FROST_DEAD[:2] + SNOWY[:1]), (.4, ICE_DEAD + SNOWY[:1])], margin_trees=['TreeSnowyDead03', 'TreeSnowySpruce04'],
                  edge_shrubs=['SnowyShrub02', 'SnowyShrub03'], rocks_large=SNOW_LARGE, rocks_small=SNOW_SMALL + ['RockHighPass01'], deadwood=['TreeSnowyDead03', 'TreeSnowyDead07']),
    'harad': dict(stands=[(.7, PARASOL + ['TreeAcacia']), (.5, ['TreeLean', 'TreeHarad02']), (.35, CYPRESS)], margin_trees=['TreeLean', 'TreeFall02'], edge_shrubs=['PTBush06', 'PTBush05'],
                  meadow=['PTBush06', 'OptFieldBush05'], rocks_large=TAN_LARGE + ['IronHillsRockyOutcropping01'], rocks_small=TAN_SMALL + ['IronHillsRockyOutcropping02']),
    'rhun': dict(stands=[(1.0, PARASOL), (.8, GREY_GREEN), (.6, ['TreeFall04', 'TreeFall03', 'TreeAcacia']), (.5, OPEN_OAKS[:2])], margin_trees=['TreeFall03', 'TreeFall01'], edge_shrubs=['OptBush01', 'PTBush06'],
                 meadow=['PTGrass11', 'OptGrass07', 'OptFieldBush05'], rocks_large=TAN_LARGE + ['EnedwaithCliff02', 'EnedwaithCliff04', 'IronHillsRockyOutcropping01'], rocks_small=TAN_SMALL),
    'fornost': dict(stands=[(.8, OAKS), (.6, GREY_GREEN), (.5, OPEN_OAKS), (.35, AUTUMN)], feature_trees=['TreeF02', 'PTree24'], margin_trees=['TreeEttenmoors04', 'TreeForlindonDead01'],
                    edge_shrubs=['OptBushLG01', 'OldForestShrub05'], meadow=['OptGrass06', 'OptGrass07'], rocks_large=DARK_LARGE + EDORAS_LARGE[2:5], deadwood=['TreeFallDead01', 'PTStump01b']),
    'erebor': dict(stands=[(.8, DARK_PINES), (.6, ['TreeIronHillsDead02', 'TreeIronHills01']), (.5, SNOWY)], margin_trees=['TreeIronHillsDead02', 'PTree13_Dead'],
                   rocks_large=['IronHillsRockyOutcropping05', 'IronHillsRockyOutcropping06'] + EDORAS_LARGE[:4], rocks_small=['RockHighPass01'] + EDORAS_SMALL[:2], deadwood=['TreeFallDead01']),
    'dale': dict(stands=[(.8, DARK_PINES), (.7, GREY_GREEN), (.6, OPEN_OAKS), (.35, AUTUMN)], feature_trees=['TreeFall04'], margin_trees=['TreeFall09', 'Tree05_L'],
                 edge_shrubs=['OptBushLG01', 'OptBushLG02'], meadow=['PTFlower03', 'OptGrass07'], rocks_large=EDORAS_LARGE[:4] + DARK_LARGE[:2], deadwood=['TreeFallDead01', 'PTStump01b']),
    'ettenmoors': dict(stands=[(.5, SNOWY), (.6, ['TreeEttenmoors04', 'TreeEttenmoors01', 'TreeEttenmoors03']), (.5, ICE_DEAD + ['TreeSnowySpruce02'])], margin_trees=['TreeSnowyDead04', 'TreeEttenmoors04'],
                       edge_shrubs=['SnowyShrub02', 'SnowyShrub03'], meadow=['OptGrass06'], rocks_large=SNOW_LARGE, rocks_small=SNOW_SMALL + ['RockHighPass01'], deadwood=['TreeSnowyDead01', 'TreeSnowyDead07']),
    'neutral': dict(stands=[(.8, OAKS), (.8, SPREADING), (.7, GREY_GREEN), (.6, MAQUIS), (.5, OPEN_OAKS), (.3, AUTUMN)], feature_trees=['TreeFall04', 'TreeF01'], margin_trees=['TreeFall09', 'TreeSnowbell3'],
                    edge_shrubs=['OptBushLG01', 'OptBushLG02'], meadow=['OptGrass07', 'OptBush01', 'PTFlower14'], rocks_large=EDORAS_LARGE + DARK_LARGE[:2], rocks_small=EDORAS_SMALL[:2], deadwood=['TreeFallDead01', 'PTStump01b']),
}
# Bright kinds that stood out like lamps beside another land's: at home only (ecology.HOME_ONLY, visual survey 2026-12-24)
AT_HOME = {*LIME, *BRIGHT_SPRUCE, *GREEN_GIANTS, *AUTUMN, 'Tree07', 'IronHillsRockyOutcropping01', 'IronHillsRockyOutcropping02'}
LOUD = {*LIME, *AUTUMN, *BRIGHT_SPRUCE, 'Tree07'}
KEEP = {'edge_shrubs': 4, 'meadow': 6, 'rocks_large': 6, 'rocks_small': 6, 'deadwood': 5, 'margin_trees': 3, 'feature_trees': 2}


def vary(eco, weights, seed):
    """`eco` (ecology.resolve of `weights`) with this map's own choice of woods, plants and rocks."""
    from companion.biomes.ecology import DEAD_LANDS, ECOLOGIES, HOME_ONLY, _installed
    rng = random.Random(seed + 7717)
    shares = {}
    for r, w in weights.items():
        if w > 0:
            shares[r if r in ECOLOGIES else 'neutral'] = shares.get(r if r in ECOLOGIES else 'neutral', 0.0) + w
    total = sum(shares.values()) or 1.0
    shares = {r: w / total for r, w in shares.items() if w / total >= .15 or r == eco.dominant} or {eco.dominant: 1.0}
    if eco.dominant in DEAD_LANDS:                      # (nothing living comes in from next door)
        shares = {eco.dominant: 1.0}

    def fit(names, region):
        return [n for n in _installed(names) if region == eco.dominant or (n not in AT_HOME and n not in HOME_ONLY)]

    canopy, lists = [], {f: list(v) for f, v in eco.lists.items()}
    for region, share in shares.items():
        own = [(1.0, fit(s, region)) for s in ECOLOGIES[region].canopy]
        more = [(w, fit(s, region)) for w, s in POOLS.get(region, {}).get('stands', ())]
        pool = [(w, s) for w, s in own + more if s]
        n = min(len(pool), rng.choice((2, 2, 3, 3, 4)))
        picked = []                                     # no two that share a kind, and one bright one at most: red, lime
        for q in sorted(pool, key=lambda q: -rng.random() ** (1 / q[0])):          # and pale side by side was motley
            loud = any(set(s) & LOUD for _, s in picked)
            if len(picked) < n and not any(set(q[1]) & set(s) for _, s in picked) and not (loud and set(q[1]) & LOUD):
                picked.append(q)
        for _, stand in picked:                         # (up to three kinds of a stand's four or five, for each map its own)
            canopy.append((share * rng.uniform(.6, 1.4) / len(picked), rng.sample(stand, min(len(stand), 3))))
    for field, keep in KEEP.items():
        out = []
        for region, share in shares.items():
            names = list(dict.fromkeys(fit(getattr(ECOLOGIES[region], field), region) + fit(POOLS.get(region, {}).get(field, ()), region)))
            names = rng.sample(names, min(len(names), keep))
            out += [(n, share / len(names)) for n in names]
        if out:
            lists[field] = out
    return replace(eco, canopy=canopy or eco.canopy, lists=lists)
