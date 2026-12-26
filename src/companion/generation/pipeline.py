"""The Create flow: drawn polygon -> region blend -> landscape -> AI economy
-> objectives -> settlements and ruins -> textures -> vegetation -> water,
roads, camera -> playability checks -> a written, installable map.

Order matters and is deliberate: terrain is shaped (and every pad levelled)
before heights are written; farm markers claim their ground before lairs
and sites are placed; objectives and features claim theirs before the
vegetation pass, which then keeps clear of all of them.

The user's landscape settings (Options) override what the region would
choose; each defaults to "auto" (from the region under the sampled point).
"""
import math
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from mapworkshop.mapkit import blank

from companion.biomes import blend, ecology, pools, schematic
from companion.generation import (fair_placement, landmass, pocket, ambience, atmosphere, landforms, capturable_sites, underground, economy, features, lairs, minimap as minimap_module, naming, odds, flow, geo_odds,
                                  preview as preview_module, symmetry, terrain, texturing, vegetation)

WATER_OPAQUE_DEPTH = 12.0        # stock maps use 3 to 25 (mapkit.properties)
DEEP_WATER_ALPHA = (.8, .95)
DEFAULT_CAMERA_HEIGHT = 650.0  # what this install's community maps store (Eastemnet, Trollshaws, Eastfarthing...); stock stores 300


@dataclass
class Options:
    """User-driven landscape settings; None / 'auto' means "from the region"."""
    map_size: str = 'auto'          # auto | small | medium | large | huge
    relief: str = 'auto'            # auto | flat | rolling | hilly | mountainous
    water: str = 'auto'             # auto | none | streams | rivers | braided | lakes | pools | marsh
    forest: int | None = None       # 0-100 % canopy cover, None = region
    settlements: int = 100          # % of the region's usual number of hamlets/camps
    ruins: int = 100                # % of the region's usual ruins/monuments/battlefields
    roads: str = 'auto'             # auto | roads | trails | none
    realm: str = 'auto'             # auto | surface | underground
    cave: str = 'auto'              # underground variant: auto | abyss | lake | halls
    atmosphere: str = 'auto'        # auto | clear | haze | rain | snow | dusk | shadow
    landform: str = 'auto'          # auto | open | hill | basin | ridges | terraces | plateau | highground | canyon
    rock: str = 'auto'              # auto | none | some | lots: impassable rock composing the map (landforms.massifs)
    farm_min: object = 6            # 1-10 or 'random': the fewest AI farm sites a base gets (economy.plan)
    landmass: str = 'auto'          # auto | continent | island_realm | inland_sea | islands | island_chain | coast | isthmus | bay (landmass.py)
    max_lairs: int = 16             # Auto lair counts never exceed this (typed counts aren't capped)
    nests: object = 'auto'          # 'auto' (rare, by chance) or a number the player requires
    max_nests: int = 4              # Auto never makes more nests than this
    towers: object = 'auto'         # ruined towers to garrison (towers.py): 'auto' (by chance) or a number; 0 = none
    cave_rules: bool = True         # underground: siege needs a clear shot, sight shrinks in tunnels (cave_rules.py)
    flow: str = 'auto'              # internal for now (roadmap F1-F8): auto | classic
    geography: int = 50             # 0-100: how much Auto leans on what is around the spot (geo_odds.py);
                                    # 0 = the spot doesn't matter (owner: default 85, like the other dials)
    ai_expansion: bool = True       # markers showing the computer players where a new fortress fits (ai_hints.py)
    look: str = 'auto'              # auto | mirrored | varied: on a fair map, every share an exact copy or dressed
                                    # its own way (auto: varied unless Terrain symmetry is 100)
    camera_height: float | None = None  # None: by map size (auto_camera)
    shape: str = 'auto'             # internal for now (roadmap 0.9-d): auto (a rectangle by chance) | square
    underdog: str = 'auto'          # uneven teams - help for the smaller side: auto (as before) | none | some | lots
    signature: str = 'auto'         # signature places and mountain holds: auto (by chance) | more | none
    base_layout: str = 'auto'       # where the bases stand (BASE_LAYOUTS): auto (by chance) | a free-for-all or team pattern


@dataclass
class GenerationResult:
    title: str
    map: object
    profile: object
    starts: list
    lair_counts: dict
    placed_lairs: list
    lair_fairness: list
    site_counts: dict
    placed_sites: list
    site_fairness: list
    placed_rivers: list
    farms: list
    features: dict
    roads: dict
    vegetation: dict
    schematic_image: object
    preview_image: object
    minimap_image: object
    seed: int
    ini: str = ''
    checks: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    lakes: list = field(default_factory=list)
    places: list = field(default_factory=list)     # (kind, x, y): hamlets, camps, ruins, monuments, battlefields
    fords: list = field(default_factory=list)      # (x, y) where roads cross deep rivers
    extent: tuple = (0.0, 0.0)                     # playable width, height in world units
    odds: list = field(default_factory=list)       # every weighted Auto draw, its tilts and outcome (odds.py)
    facts: dict = field(default_factory=dict)      # the map as made, measured (describe.facts): its name and words
    description: str = ''                          # the description written into the map (describe.text)


TERRITORY_IMBALANCE_TOLERANCE = 0.30
BALANCED_TOLERANCE = 0.12        # Balanced and up: a share more than 12% off equal is a fault (retried)
NARROW_1V1 = 1000.0              # a 1v1's narrowest land front under this is a fault (retried)
CORE_FARMS = 1500.0              # a base's core farm sites stand within this of its fortress
CORE_FARM_GAP = 2                # more apart than this between bases, on the fair settings, counts against the map
# Auto maps sized by the land you can play on, as EA's are (owner 2026-12-15: "Making map playable areas similar to EA
# could be done. Our maps have a lot more water I think so we need to go by playable regions and not just raw map
# size"). EA's multiplayer maps (local/scratch/official.py, the game's own pathing grid, border left out) give each
# player this much dry walkable ground, in cells of 10 x 10: 2 players a median 48,600 (35-74k), 3-6 players
# 30-34k, 8 players 23,400. Ours gave 1.5-2.6x that (combtest/autoland.py, 72 Auto maps, 12 common lineups), so the
# AI's waves trickled across them one by one (owner 2026-11-30). LAND_SLACK: a little roomier than EA's median.
LAND_PER_PLAYER = {2: 48600, 3: 36000, 4: 34000, 5: 32500, 6: 31500, 7: 27500, 8: 24000}
LAND_SLACK = 1.4        # owner 2026-12-15: "Aim for about 1.3-1.5 times EA size" (with LAND_BAND)
SIZE_TO_LAND = .8      # the first guess: the old Auto size times this (measured), then put right by the land made
LAND_BAND = (.85, 1.15)  # (owner 2026-12-23: wider, +/-7% spent a third of the forging on resizes) land per player within this of the target: kept; else the map is made again at the right size
FEATURE_POWER = 1.0     # the land's features shrink as the map's side to this power (1: in step with it)
COAST_BACK_RING = 1450.0   # ...with three or more sides: a ring of coasts needs more to wander (knobs shore-coast-3p, 4p)
COAST_BACK = 1300.0     # room behind a coast's bases: 780 of land kept, ~520 of sea (1,150 left the 3-player coast an arc: knobs)
FARM_GROW = 1.12        # a base short of its farm floor on a map shrunk to its land: this much bigger, made again
BUILD_NEAR = .85         # the share of the ground round a base that must take a building (the game's own rule)
GOOD_ENOUGH = 0.15               # a map within 15% of equal shares is kept (roadmap fair bar)
EASE = 0.05                      # ...and 5% more for each try that failed (owner 2026-12-25: "change it to be more relaxed on
                                 # each failure. Map creation time should be kept as efficient as possible"): see _bar
LAIR_CLEAR = 1050.0          # lairs at least this far from every start (stock median 1,090)
LAIR_CLEAR_CROWDED = 900.0   # 5-6 players: bases are closer together
LAIR_CLEAR_PACKED = 780.0    # 7-8 players: stock 8-player maps put lairs 620-940 from a start
LAIR_CLEAR_FLOOR = 700.0     # never nearer: a base's safe zone (lairs.START_SAFE 400) and the widest guards' reach (drakes 300)
LAIR_CLEAR_SHARE = .46       # lairs no further out than this share of the gap between the two nearest bases
SITE_CLEAR = 650.0           # capturable sites can sit nearer - they're prizes, not threats
SIZE_CELLS = dict(small=400, medium=500, large=600, huge=720)
RELIEF = dict(flat=(.08, 0.0, .2), rolling=(.3, .05, .55), hilly=(.55, .25, .35), mountainous=(.85, .7, .1))
RELIEF_SCALE = dict(flat=.35)   # Flat also damps the relief itself: low, broad swells and a low rim


SYMMETRY_KEYS = ('terrain', 'bases', 'lairs', 'sites')
# The symmetry presets (owner, 2026-11-27): Mirror match 90, Balanced 60, Natural 30, Wild 10.
# From MIRROR up: exact copies, a perfect ring of bases, the same lairs and sites in the same places.
# From BALANCED up: balance retries and checks, the same KINDS of lairs and sites for every share.
MIRROR = 90
BALANCED = 55
# Rectangles (roadmap 0.9-d): this share of the maps that can take one is longer one way, by 1.1-1.4 like
# the official multiplayer maps (Grey Mountains 1.13, Fords of Isen 1.2, Withered Heath 1.38; the War of
# the Ring boards go to 1.6, but there water across the middle leaves too narrow a way round the short
# side), with the same area as the square it replaces - no map gets smaller.
SHAPE_SHARE = .35
# Base layout (the player's pick): free-for-all patterns (layouts.py) and team patterns (team_layouts.py), by the
# names the page shows.
FFA_LAYOUTS = {'ring': 'ring', 'free': 'free', 'grid': 'grid', 'dice': 'dice', 'rows': 'stagger'}
TEAM_LAYOUTS = {'arcs': 'facing', 'front': 'front', 'staggered': 'staggered', 'corners': 'corners', 'camps': 'camps',
                'mixed': 'mixed', 'crossed': 'crossed'}
LAYOUT_WORDS = {'ring': 'ring', 'free': 'free', 'grid': 'grid', 'dice': 'dice', 'stagger': 'rows', 'facing': 'arcs',
                'front': 'front lines', 'staggered': 'staggered', 'corners': 'corner camps', 'camps': 'team camps',
                'mixed': 'mixed', 'crossed': 'crossed'}
PATTERN_EXACT = 75
BIG_PLAYERS, BIG_ROOM = 7, 1.15   # Auto maps for 7-8 players below Mirror: this much wider, room to stand off the ring     # a base pattern (grid, dice, rows, team camps) keeps its exact places from here up
# Island land kinds where a base short of farm sites is given outposts instead (capturable_sites.island_outposts).
ISLAND_OUTPOST_KINDS = ('islands', 'island_chain', 'island_realm')
ASPECT = (1.1, 1.4)


def resolve_symmetry(fairness=60, symmetry=None):
    """The four symmetry dials (0-100 each), from an explicit dict where
    given and the single Fairness value for the rest:
      terrain  how mirrored the ground, water and roads are between bases
      bases    how exactly the fortresses sit on a regular ring
      lairs    creep lairs: 100 the same lairs in the same places for every
               base, ~50-90 balanced by distance, 0 scattered at random
      sites    capturable sites, likewise"""
    out = {k: float(fairness) for k in SYMMETRY_KEYS}
    for k, v in (symmetry or {}).items():
        if k in out and v is not None:
            out[k] = float(max(0, min(100, v)))
    return out



CHANNEL_REACH = 280.0      # open water this far on both sides: a lake or the sea, not a river's channel


def _channel_runs(line, height_at, level, step=60.0, rise=2.0):
    """The stretches of a river's line that run in a channel, for its flowing strip. A river laid out before the
    land was shaped may cross a lake, run along a strait or wrap round an island's coast (48 Auto maps,
    2026-12-08: 1,012 of 1,717 strip sections over open water, on 24 maps) - a current drawn across still
    water. A point is in a channel when the bank (ground `rise` above `level`) is within CHANNEL_REACH on both
    sides; each run reaches one step past its channel into the open water it pours into, and runs under four
    steps are dropped."""
    from companion.generation.terrain import resample
    pts = resample([tuple(map(float, p)) for p in line], step)
    if len(pts) < 2:
        return []

    def bank(x, y, nx, ny):
        d = 0.0
        while d < CHANNEL_REACH and height_at(x + nx * d, y + ny * d) < level + rise:
            d += 10.0
        return d
    inside = []
    for i, (x, y) in enumerate(pts):
        ax, ay = pts[max(i - 1, 0)]
        bx, by = pts[min(i + 1, len(pts) - 1)]
        hd = math.atan2(by - ay, bx - ax)
        nx, ny = -math.sin(hd), math.cos(hd)
        left, right = bank(x, y, nx, ny), bank(x, y, -nx, -ny)
        inside.append(left < CHANNEL_REACH and right < CHANNEL_REACH)
    runs, i = [], 0
    while i < len(pts):
        if not inside[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(pts) and inside[j + 1]:
            j += 1
        a, b = max(i - 1, 0), min(j + 1, len(pts) - 1)
        if b - a + 1 >= 4:
            runs.append(pts[a:b + 1])
        i = j + 1
    return runs

REFILL_SLACK = 200.0    # a fair-share lair put back within this of where the one lifted off the line stood, if it can
REFILL_FIT = 400.0      # ...and within this of every copy of its kind the other bases keep (knobs allows 450)

CUT_OFF_TRIES = 6       # more tries for a map whose bases can't reach each other: never handed over as it is while one
                        # works (Constitution III; stress test 2026-12-24: s250, 1v4 halls, kept after two cut-off tries)


def _joined(result):
    """Can the bases reach each other, on land or by ship from their ports?"""
    return bool(result.checks.get('by_sea')) or result.checks.get('starts_connected') is not False


def _bar(result, failed):
    """The score at which a map is kept after `failed` tries that weren't. Only fairness (land shares, core farms) eases,
    .15, .20, .25...: a single way between two enemies, a narrow 1v1 front, a base cut off or without room to build
    is as much a fault on the last try as on the first. Replayed over the stress test's 4,520 maps (by land share, as they were judged): 16% less time
    on further tries, 83 -> 59 maps over five minutes, 90 maps kept less even, by .11 on average, none past .29."""
    flow = result.checks.get('flow') or {}
    return GOOD_ENOUGH + (0.0 if flow.get('single_ways') or flow.get('narrow_front') else EASE * failed)


def generate(drawn_polygon, player_count=4, teams=None, width=None, height=None, lair_requests=None,
             site_requests=None, fairness=60, seed=None, options=None, balance_retry=True, symmetry=None):
    """drawn_polygon: shapely Polygon in the schematic's [0,1] space. teams:
    None for FFA, else per-team player counts. fairness 0-100 sets all four
    symmetry dials (resolve_symmetry); `symmetry` overrides any of them.
    Retries with a perturbed seed if territory or reachability is lopsided,
    keeping the better attempt."""
    options = options or Options()
    sym = resolve_symmetry(fairness, symmetry)
    if seed is None:
        seed = _fresh_seed(drawn_polygon, options)
    _TRY[0] = 0
    result, score = _generate_once(drawn_polygon, player_count, teams, width, height, lair_requests, site_requests,
                                   sym, seed, options)
    # Lopsided or unreachable: try again with derived seeds, more times when
    # the user asked for a balanced map, and keep the best attempt.
    tries = (4 if min(sym['terrain'], sym['bases']) >= BALANCED else 1) if balance_retry else 0
    alt_seed, sized = seed, result.sized
    for k in range(tries + (CUT_OFF_TRIES if balance_retry else 0)):
        if k >= tries and _joined(result):     # the further tries are only for bases still cut off from each other
            break
        # Clean, or fair within GOOD_ENOUGH (a balance fault only: badness = the spread): keep it, the first try too
        # (owner 2026-12-23). Chasing the last few percent on big sea maps cost up to four full forges (~2 minutes).
        # The bar eases with each try that failed (_bar), so the best so far may do after all.
        if score <= _bar(result, k):
            break
        alt_seed = (alt_seed * 2654435761 + 1) % (2 ** 31)
        _TRY[0] = k + 1
        alt, alt_score = _generate_once(drawn_polygon, player_count, teams, width, height, lair_requests,
                                        site_requests, sym, alt_seed, options, start=sized)
        sized = alt.sized
        if alt_score < score:
            result, score = alt, alt_score
    _TRY[0] = 0
    name_and_describe(result)
    # The seed it was asked for, not the try that won: forged from that try's seed, a map that still had a fault
    # tried again from there and could keep a different map - Forge again from Your maps and Keep this seed gave
    # another map (the owner's Dol Hirnor Highlands, 2026-12-14). The tries follow from the first seed alone.
    result.seed = seed
    _progress(1.0, 'Done')
    return result


def name_and_describe(result, avoid=()):
    """The map's title and description, written last from the map as made (describe.facts), into the map
    itself (WorldInfo mapName, mapDescription). Its own dice: the ground and objects don't change."""
    from companion.generation import describe
    if not result.facts:
        return
    result.title = naming.title_for(result.facts, result.profile.weights, result.seed, avoid=avoid)
    result.description = describe.text(result.facts, result.seed)
    blank.set_world(result.map, mapName=result.title, mapDescription=result.description)


_RECENT_FORMS = []


def _fresh_seed(drawn_polygon, options):
    """A random seed whose landform differs from the last two maps made in
    this session, so pressing New seed doesn't give the same shape twice.
    Reproducibility is untouched: the chosen seed alone still decides
    everything (the history only influences which seed gets drawn)."""
    seed = random.randrange(2 ** 31)
    if options.landform not in ('auto', None):
        return seed
    for _ in range(12):
        profile = blend.blend(drawn_polygon, seed=seed)
        form = landforms.choose(profile.weights, profile.height.roughness, 'auto', seed, dial=options.geography)
        if form not in _RECENT_FORMS[-2:]:
            break
        seed = random.randrange(2 ** 31)
    _RECENT_FORMS.append(form)
    del _RECENT_FORMS[:-6]
    return seed


def _apply_options(profile, eco, options, rng):
    h = profile.height.model_copy()
    if options.relief in RELIEF:
        h.roughness, h.ridge, h.billow = RELIEF[options.relief]
    if options.water == 'none':
        h.water_frequency = 0.0
    elif options.water == 'streams':
        h.water_frequency = max(h.water_frequency, .55)
        eco.numbers['stream_bias'] = 1.0
    elif options.water == 'rivers':
        h.water_frequency = max(h.water_frequency, .75)
        eco.numbers['stream_bias'] = 0.0
    elif options.water == 'lakes':
        h.water_frequency = 1.0
    elif options.water == 'braided':
        h.water_frequency = max(h.water_frequency, .75)
        eco.numbers['stream_bias'] = 0.0
    elif options.water in ('pools', 'marsh', 'lake'):
        h.water_frequency = max(h.water_frequency, .5)
    profile = profile.model_copy(update=dict(height=h))
    if options.forest is not None:
        eco.numbers['forest_cover'] = float(np.clip(options.forest, 0, 100)) / 100 * .75
        eco.numbers['forest_user'] = float(np.clip(options.forest, 0, 100)) / 100
    elif options.geography:
        # Forest left to Auto: denser inside the great forests, sparse in the desert (Geography dial).
        f = geo_odds.forest_factor(profile.origin, options.geography)
        if f != 1.0:
            eco.numbers['forest_cover'] = float(min(.75, eco.numbers.get('forest_cover', .2) * f))
    return profile


def auto_camera(width, height):
    """The default zoom-out limit: 650, what the community maps here use
    (560 felt cramped on an 8-player map). Stock maps store 300."""
    return DEFAULT_CAMERA_HEIGHT


class _Resize(Exception):
    """An Auto map's land came out too far from its target: make it again at this size scale. `grown`: because it was
    too small for its farms or its water, not to fit its land."""
    def __init__(self, scale, grown=False):
        super().__init__(scale)
        self.scale, self.grown = scale, grown


def _generate_once(drawn_polygon, player_count, teams, width, height, lair_requests, site_requests, sym, seed,
                   options, start=(SIZE_TO_LAND, False)):
    """One attempt at a map inside its own odds session: every weighted Auto
    draw goes through generation/odds.py, which applies the session's tilts
    (none yet) and logs the draws into result.odds. An Auto map whose
    playable land is far off its target is made once more at the size that
    land says (_Resize), from the same seed. `start`: the size to begin at and whether it was grown to - a further
    try begins where the last one ended, not at the first guess again."""
    scale, grown = start
    settle = not grown
    while True:
        try:
            with odds.session(_tilt_providers(options)) as session:
                result, score = _attempt(drawn_polygon, player_count, teams, width, height, lair_requests,
                                         site_requests, sym, seed, options, size_scale=scale, settle=settle, grown=grown)
            break
        except _Resize as again:
            scale, settle, grown = again.scale, False, grown or again.grown
    result.odds = session.log
    result.sized = (scale, grown)
    return result, score


def _water_short(t, asked, land_kind='continent'):
    """Whether the map's water came out short of what makes it that map: a sea landmass with almost no sea (under
    4% of the map), a great lake the player asked for under 8% of the map's width in radius, or fewer than three
    pools (the forms' own sizes: landmass.py, terrain._flood_lake, _wedge_ponds)."""
    sea = getattr(t, 'sea', None)
    if land_kind not in ('continent', None) and sea is not None and float(sea.mean()) < .04:
        return True
    if asked not in ('lake', 'pools'):
        return False
    side = min(t.width, t.height) * terrain.CELL
    real = [lk for lk in t.lakes if not lk.get('tarn')]
    if asked == 'lake':
        return not any(lk['radius'] / side >= .08 or lk.get('moat') for lk in real)
    return len(real) < 3


def land_target(player_count):
    """Dry walkable cells a player gets on an Auto map (LAND_PER_PLAYER, LAND_SLACK)."""
    n = max(2, min(8, int(player_count)))
    return LAND_PER_PLAYER[n] * LAND_SLACK


def playable_land(t):
    """Dry walkable cells inside the border, by the generator's own walkable rule (terrain.build: not past the
    impassable slope, not deep water, not rock)."""
    from companion.generation import texturing
    b = t.border
    z = t.z
    dy, dx = np.gradient(z, terrain.CELL)
    w = np.hypot(dx, dy) < texturing.IMPASSABLE_SLOPE
    if t.water_level is not None:
        w &= z >= t.water_level - terrain.DEEP_WATER
    if getattr(t, 'rock', None) is not None:
        w &= ~t.rock
    return int(w[b:w.shape[0] - b, b:w.shape[1] - b].sum())


def _tilt_providers(options):
    """The odds tilts for this forge: (source, fn(name, outcomes) -> {outcome: multiplier}).
    Geography (0.8), Wild and map flow plug in here."""
    return []


# Progress (the page's bars when several maps are forged side by side - batch.py): PROGRESS, when set, is
# called as (fraction 0..1, what is being done); an attempt made again for balance says so.
PROGRESS = None
_TRY = [0]


def _progress(fraction, label):
    if PROGRESS is not None:
        try:
            PROGRESS(fraction, label if not _TRY[0] else f'{label} (try {_TRY[0] + 1}, for balance)')
        except Exception:
            pass


def _terrain_tick(fraction):
    _progress(.03 + .35 * fraction, 'Raising the land')


terrain.PROGRESS = _terrain_tick


def _attempt(drawn_polygon, player_count, teams, width, height, lair_requests, site_requests, sym, seed, options,
             size_scale=1.0, settle=False, grown=False):
    """One attempt at a map, start to finish: region blend, size, bases,
    terrain (surface or underground), economy, lairs and sites, features,
    textures, life, weather and the output files' images. Returns the
    result and a score (lower is better) that generate() uses to decide
    whether a retry with a nudged seed did better."""
    warnings = []
    from companion.generation import feature_scale
    feature_scale.set_scale(1.0)        # full-size features unless this map is shrunk to its land (below)
    # How many identical shares the map is mirrored into: one per player in
    # free-for-all, one per team when the teams are the same size (2v2, 3v3,
    # 2v2v2...), none for uneven teams (3v1).
    if not teams:
        fold = player_count
    elif len(set(teams)) == 1 and len(teams) > 1:
        fold = len(teams)
    else:
        fold = 1
    mirror = terrain.mirror_strength(sym['terrain']) if fold > 1 else 0.0
    rng = random.Random(seed)
    profile = blend.blend(drawn_polygon, seed=seed)
    # The Geography dial: Auto's draws lean on the land around the spot (no dice drawn here).
    odds.add_provider('geography', geo_odds.provider(profile.origin, options.geography))
    eco = pools.vary(ecology.resolve(profile.weights), profile.weights, seed)      # (this map's own woods, plants and rocks)
    # The landform is chosen from the region's own ruggedness, so setting
    # Relief changes how rough the ground is, not which shape the map takes.
    region_rough = profile.height.roughness
    profile = _apply_options(profile, eco, options, rng)
    # Farm sites: the fewest a base gets. Random draws 1-10 from the seed.
    farm_min = options.farm_min
    if farm_min in (None, 'random'):
        # Usually a normal economy (4-8); a lean one or a rich one now and then.
        farm_min = random.Random(seed + 6100).choices(range(1, 11),
                                                      weights=(2, 4, 7, 12, 16, 18, 15, 12, 8, 6))[0]
    farm_min = max(1, min(10, int(farm_min)))
    size = SIZE_CELLS.get(options.map_size) or terrain.default_extent(player_count)
    island_need = 0
    count_scale = 1.0
    # The land against the sea (landmass.py): drawn now, as it sets the room
    # the map needs and where the bases stand. Underground there's no sea.
    land_kind = landmass.choose(options.landmass, seed, options.water, players=player_count, teams=teams,
                                regions=profile.weights, dial=options.geography)
    if options.map_size == 'auto':
        # Fewer farm sites need less room round each base: a map made for few
        # is a little tighter (cramped maps, islands), one for ten a little roomier.
        size = int(round(size * (.92 + .016 * farm_min) / 10) * 10)
        # ...and every Auto map its own size, by chance (owner 2026-12-01: maps all one size looked alike) - upward only:
        # the size is the least the map needs, and a smaller one crowded seas, shores and lakes (knobs, three maps)
        size = int(round(size * random.Random(seed + 3401).uniform(.97, 1.18) / 10) * 10)
        owners = len(teams) if teams else player_count
        size = int(round(size * landmass.size_factor(land_kind, owners, player_count) / 10) * 10)
        if pocket.small_team(teams)[0] is not None and pocket.strength(sym['terrain']) > 0:
            size = int(round(size * 1.08 / 10) * 10)      # room for the smaller side's pocket (pocket.py)
        if player_count >= BIG_PLAYERS and max(sym.values()) < MIRROR:
            # Room to stand off the ring (owner 2026-12-12, "yes" to bigger maps for 7-8): seven or eight bases kept
            # far enough apart for their farms fit a 6,300-wide map only round its edge - a ring again
            # (local/scratch/freelay/ringness2.py: 15% wider, bases ~2,000 apart, not ~1,700, ground within a quarter).
            size = int(round(size * BIG_ROOM / 10) * 10)
    if options.map_size == 'auto' and fold in (3, 5, 6, 7, 8) and mirror >= terrain.FOLD:
        size = int(round(size * 1.1 / 10) * 10)    # the mountain frame takes the corners (terrain.build 3c)
    if land_kind in ('islands', 'island_chain') and width is None:
        # Islands need room for their farm rings and a strait between them.
        share = landmass.start_radius(land_kind, .35)
        need = landmass.island_cells(land_kind, player_count, teams, farm_min, share)
        island_need = need
        if need > size and options.map_size == 'auto':
            size = min(need, landmass.MAX_CELLS)
        if need > size:
            warnings.append(f'{player_count} bases on islands want a map of about {need} cells; on {size} the '
                            f'islands are small and fewer farm sites fit (fewer farm sites, teams or a larger '
                            f'map size give them room).')
    # A size picked by hand still has to seat everyone: each base needs its
    # level ground and farm rings (7 players on a Small map fit 3 farms each).
    least = 260 + 40 * player_count
    if size < least and width is None:
        warnings.append(f'Map size raised from {size} to {least} cells - {player_count} bases and their farms '
                        f'need at least that much room.')
        size = least
    width_given = width is not None
    below = _is_underground(profile, options, seed)
    if options.map_size == 'auto' and not width_given and not below:
        # Sized by its playable land (LAND_PER_PLAYER): never under what its bases, farms and islands need.
        unscaled = size
        # A coast keeps land 780 round each base (landmass._coast) and its bases stand ~.28 of the width out: on a
        # map much under ~5,200 the sea behind them had only the corners left - a coast that hardly reached the
        # play (knobs shore-coast-2p, 2026-12-15).
        sides_ = len(teams) if teams else player_count
        back_ = COAST_BACK if sides_ <= 2 else COAST_BACK_RING   # (3+ sides: the sea behind each, gaps between)
        coast_need = int(math.ceil(back_ / (.5 - .28) / 100) * 10) if land_kind == 'coast' else 0
        size = max(least, island_need, coast_need, int(round(size * size_scale / 10) * 10))
        # Lairs and sites are counted as for the map's old size, so players get as many as before, a little
        # closer together, as on EA's maps (counted from the smaller area, a 3-player map got 1 site; EA ~4).
        count_scale = unscaled / size
        # ...and the land's features drawn to the map: a smaller map as busy as before (feature_scale).
        feature_scale.set_scale(min(1.0, size / unscaled) ** FEATURE_POWER)
    # A rectangle, by its own dice: the same area, the long side across the two sides' line.
    aspect, wide = map_shape(options, seed, fold, below, width_given, mirror, ring=0 if teams else player_count)
    if aspect > 1:
        width = int(round(size * math.sqrt(aspect) / 10) * 10)
        height = int(round(size * size / width / 10) * 10)
        if not wide:
            width, height = height, width
    width = width or size
    height = height or size

    def resized(scale, grow=False):
        """(scale, whether that scale makes a different map) for a resize. A size held at its floor (the least for
        its bases, the islands' or a coast's need) built the same land again from the same seed: ~30-60 s for
        nothing, 22% of resizes (local/scratch/retries, 2026-12-22). Growing steps on as those rebuilds did, until
        the size moves or reaches the old size; when nothing moves, the caller carries on with the scale it ends
        at - the map its rebuild would have made."""
        while True:
            if (options.map_size == 'auto' and not width_given and not below
                    and max(least, island_need, coast_need, int(round(unscaled * scale / 10) * 10)) != size):
                return scale, True
            if not grow or scale >= 1.0:
                return scale, False
            scale = min(1.0, scale * FARM_GROW)
    title = naming.generate_title(profile.weights, seed=seed)

    m = blank.create(width=width, height=height, title=title, player_count=player_count,
                     description=f'Procedurally generated from {_origin_text(profile)}.')
    _stock_sides(m)
    border = m.heightmap()['border']
    ex, ey = width * 10.0, height * 10.0
    center = (ex / 2, ey / 2)
    if below and options.map_size == 'auto' and not width_given:
        width, height = width + underground.SIZE_BONUS, height + underground.SIZE_BONUS
        m = blank.create(width=width, height=height, title=title, player_count=player_count,
                         description=f'Delved beneath {_origin_text(profile)}.')
        _stock_sides(m)
        ex, ey = width * 10.0, height * 10.0
        center = (ex / 2, ey / 2)
    lay = random.Random(seed + 3)
    if below:
        land_kind = 'continent'
    # On a rectangle the layout is drawn on the square of the same area, then stretched to fit.
    radius = (math.sqrt(ex * ey) if aspect > 1 else min(ex, ey)) * (underground.start_radius(seed) if below else
                            landmass.start_radius(land_kind, lay.uniform(.32, .36) if player_count <= 4
                                                  else lay.uniform(.345, .37)))
    # The layout turns with the seed, so bases aren't always at the same
    # compass points (a 1v1 may run corner to corner, a 3-way may point any way).
    start_angle = lay.uniform(-math.pi, math.pi)
    if (not teams and player_count == 4 and sym['bases'] >= MIRROR and aspect == 1 and not below
            and random.Random(seed + 3404).random() < .5):
        # Half the 4-player Mirror maps turned so each base has a corner: the fold's mirror lines then lie along the
        # map's own axes and diagonals - a square map of four corners, not a ring turned anyhow (roadmap Fewer rings,
        # change 1: reflected symmetry)
        start_angle = math.pi / 4 + math.pi / 2 * random.Random(seed + 3405).randrange(4)
    if aspect > 1 and len(teams or [1] * player_count) == 2:
        # Two sides face each other down the long side; a ring of 3+ keeps its turn (an oval of bases).
        start_angle = _long_axis_angle(start_angle, wide, ex, ey, sym['bases'] >= MIRROR)
    if teams:
        if sum(teams) != player_count:
            raise ValueError(f'teams {teams} must sum to player_count {player_count}')
        starts = symmetry.mirrored_positions(center, radius, teams, start_angle)
        if below and underground.choose_form(seed, teams) == 'descent':
            starts = underground.descent_starts(center, radius, teams, start_angle, seed)
    else:
        starts = symmetry.rotational_positions(center, radius, player_count, start_angle)
    if aspect > 1:
        starts = symmetry.stretch(starts, teams, center, (ex / math.sqrt(ex * ey), ey / math.sqrt(ex * ey)))
    team_layout = None
    want = options.base_layout if options.base_layout not in (None, 'auto') else None
    want_team, want_ffa = TEAM_LAYOUTS.get(want), FFA_LAYOUTS.get(want)
    if teams and not below and land_kind not in ('islands', 'island_chain'):
        # where a team game's bases stand, by chance (team_layouts: arcs, front lines, staggered, corner camps; below
        # Balanced also mixed and crossed) - owner 2026-12-10: team maps "almost always very circular"
        from companion.generation import team_layouts
        team_layout, starts = team_layouts.choose(starts, center, min(radius, min(ex, ey) * .4), teams, start_angle,
                                                  (ex, ey), seed, fair=sym['bases'] >= BALANCED, land=land_kind,
                                                  dial=sym['bases'], want=want_team)
        if team_layout in ('camps', 'mixed') and fold > 1:
            fold, mirror = 1, 0.0           # (not turned copies of each other: the land isn't copied between them)
    ug_layout, ug_hub, ug_plan = None, None, None
    if below:
        # where the delving's bases stand, by chance (underground.base_layout: rows, depths, arcs, keeps)
        from companion.generation import delve_designs
        ug_plan = delve_designs.choose(underground.choose_kind(getattr(profile, 'weights', None), seed), player_count, teams,
                                       (ex, ey), seed, exact=sym['bases'] >= MIRROR, dial=sym['bases']) if options.cave == 'auto' else None
        ug_layout, starts, ug_hub = underground.base_layout(starts, center, min(ex, ey) * underground.start_radius(seed),
                                                            teams, start_angle, (ex, ey), seed, sym['bases'] >= MIRROR)
    # Free-for-all layouts beyond the ring (layouts.py; owner 2026-12-01: "I don't love the idea of using a ring for
    # ffa every single time"): grids, dice, staggered rows - by chance, below Mirror (the land isn't copied between
    # shares then), on open land or islands. Their neighbour links are evened by barriers in the terrain (blocked).
    layout_kind, layout_open, layout_blocked = 'ring', None, []
    # (every dial below Mirror: a player who sets lairs or sites to Mirror asks for equal distances, which the ring
    # gives - on a pattern the land can't always offer them; knobs sl-100)
    # (every landmass since 0.9.9.2, owner 2026-12-12: the coasts, bays, necks and seas are laid by each base's heading
    # from the middle, so they follow a pattern as they follow the ring; an inland sea's middle is its sea - no base
    # there)
    # (a pattern the player picks is laid at any dial: a grid's equal cells are as fair at Mirror as a ring)
    if not teams and not below and player_count >= 3 and (max(sym.values()) < MIRROR or want_ffa):
        from companion.generation import layouts
        layout_kind, laid, layout_open, layout_blocked = layouts.choose(player_count, (ex, ey), random.Random(seed + 3301),
                                                                        dial=sym['bases'],
                                                                        middle_free=land_kind == 'inland_sea',
                                                                        want=want_ffa,
                                                                        # (rows hug two edges - where a coast, bay, neck
                                                                        # or realm's sea lies: farms crowded, knobs farm-10-8)
                                                                        rows=land_kind in ('continent', 'islands', 'island_chain'))
        if laid is not None:
            starts = laid
            fold, mirror = 1, 0.0
    got = team_layout if teams else layout_kind
    if (want_team and teams and not below and got != want_team and land_kind not in ('islands', 'island_chain')
            and want_team in team_layouts.fits(teams, land_kind)):
        # A pattern this line-up can take, on a map too small for it: an Auto map grows, before any land is made.
        again, moves = resized(min(1.0, size_scale * FARM_GROW), grow=True)
        if moves:
            raise _Resize(again, grown=True)
    if want and not below and got != (want_team if teams else want_ffa):
        # said plainly, never refused (the player's choices are honoured as far as they fit)
        why = ('it is a free-for-all layout and this is a team game' if teams and want_ffa else
               'it is a team layout and this is a free-for-all' if not teams and want_team else
               'islands keep a team on each island' if teams and land_kind in ('islands', 'island_chain') else
               f'it doesn\'t fit {player_count} players' if not teams and want_ffa in ('grid', 'dice', 'stagger', 'free')
               and player_count < (3 if want_ffa == 'free' else 4) else
               "it doesn't fit these teams on this land" if teams else "it doesn't fit this map")
        used = LAYOUT_WORDS.get(got or 'ring', got)
        warnings.append(f"The {LAYOUT_WORDS.get(want_team or want_ffa, want)} base layout was not used - {why}; "
                        f"the bases stand in {'an' if used[:1] in 'aeiou' else 'a'} {used} layout instead.")
    elif want and below:
        warnings.append('Base layout applies on the surface; an underground map lays its halls out its own way.')
    symmetric = not teams
    # Fortress symmetry: at 100 the bases stand on a perfect ring (or team
    # arcs); lower, they scatter - each turned and pushed in or out at random,
    # keeping room for every base and its farms.
    # a pattern keeps its places down to Balanced; below, it loosens as a ring does (owner: Wild "all over the place")
    # (from PATTERN_EXACT, not Balanced, since 0.9.9.2: a grid or dice in exact squares at Balanced read as copied as the
    # ring did - owner 2026-12-12 "balanced is still far too symmetrical")
    # (a free layout is drawn loose already - scattering it again, and evening it, would pull it back to a ring - and a
    # pattern on copied land keeps its places, or the bases wouldn't match their copies)
    exact_bases = sym['bases'] >= MIRROR or layout_kind == 'free' or (
        (layout_kind != 'ring' or team_layout not in (None, 'facing'))
        and (sym['bases'] >= PATTERN_EXACT or (fold > 1 and mirror >= terrain.FOLD)))
    # Gentle near the top of the dial (Balanced, 85, barely moves them),
    # strong towards 0.
    # How far the bases leave the regular ring: gentle at Balanced (~.48), more at Natural (~.66),
    # nearly all the way at Wild (~.92) - the coasts, islands and bays are built round the bases,
    # so their layout loosens with them (owner: less symmetry below Mirror).
    loose = (1 - sym['bases'] / 100.0) ** .8
    if not exact_bases and teams:
        starts = symmetry.scatter_teams(starts, teams, center, (ex, ey), loose, random.Random(seed + 4))
    elif not exact_bases:
        starts = symmetry.scatter(starts, center, (ex, ey), loose,
                                  random.Random(seed + 4), min_gap=2300.0 if not below else 2600.0,
                                  strength=.8 if below else 1.0)
        # A balanced map's bases each get about the same ground (the land itself is no longer copied
        # between them): strong from Fortress ~80, half at Balanced (60), none at Natural (40) and below.
        starts = symmetry.even_out(starts, (ex, ey), float(np.clip((sym['bases'] - 40) / 40.0, 0, 1)),
                                   min_gap=2300.0 if not below else 2600.0)

    # Map flow: decided once the bases stand, before the land is built (its own dice; F1: classic).
    flow_kind = flow.choose(options.flow, seed, player_count, teams)
    if options.rock == 'none' and options.flow in (None, '', 'auto') and flow_kind in ('two', 'three', 'passes', 'flanks'):
        flow_kind = 'natural'       # those fronts are walls of rock: none where the player asked for none (stress 2026-12-23)

    _progress(0.03, 'Raising the land')
    # Landscape ---------------------------------------------------------------------------
    if below:
        # How free the delving is from one plan turned to every base: by the Terrain dial
        # (0 when mirrored; ~.15 Balanced, ~.5 Natural, 1 Wild).
        mirror_t = terrain.mirror_strength(sym['terrain'])
        delve_free = float(np.clip((terrain.FOLD - mirror_t) / terrain.FOLD, 0, 1)) ** 2
        if ug_plan is not None:          # the delving drawn whole: its bases stand where the drawing has them
            starts, ug_layout, ug_hub = [tuple(p) for p in ug_plan.starts], ug_plan.name, None
        t = underground.build(profile, eco, starts, width, height, border, seed,
                              symmetric=symmetric and mirror >= terrain.FOLD and exact_bases,
                              start_angle=start_angle, variant=options.cave, warnings=warnings, free=delve_free,
                              funnels=flow_kind != 'classic', teams=teams, hub=ug_hub, layout=ug_layout, plan=ug_plan)
        eco = underground.palette(eco, getattr(t, 'delving', None), seed, getattr(t, 'cave_look', None),
                                  ore=getattr(t, 'raw', None) is not None)
    else:
        # a team pattern other than the arcs (team_layouts) leans away from the shapes built round the middle; below
        # Balanced the arcs a little too (owner 2026-12-10: team maps all "a central feature")
        form = landforms.choose(profile.weights, region_rough, options.landform, seed, dial=options.geography,
                                radial=(.25 if team_layout not in (None, 'facing') else
                                        .7 if team_layout and sym['bases'] < BALANCED else 1.0))
        waterform = options.water if options.water in ('braided', 'pools', 'marsh', 'lake', 'lakes') else (
            landforms.choose_water(profile.weights, seed, options.geography)
            if options.water == 'auto' else 'auto')
        if waterform == 'lake' and land_kind in landmass.GREAT_LAKE_CLASH:
            # A great lake sits in the middle: just where the neck (or the
            # way round the bays' heads) runs, or the strait between islands
            # (where it only widens the sea). Smaller lakes on the land instead.
            waterform = 'lakes'
            if options.water == 'lake':       # Auto's own pick isn't worth a word
                where = {'isthmus': 'an isthmus map, where the land route runs',
                         'bay': "a bay map, where the land route runs round the bays' heads",
                         'islands': 'an islands map - the sea between the islands',
                         'island_chain': 'an island chain - the sea between the islands'}[land_kind]
                warnings.append(f'A great lake would fill the middle of {where} - it has smaller lakes instead.')
        if waterform == 'lakes' and options.water == 'auto' and land_kind == 'island_chain' and mirror >= terrain.FOLD \
                and len(teams or [1] * player_count) >= 3:
            # The isle in the middle (landmass._hearts) is what a fair chain's players fight over: with no room for a lake
            # in every share, the one in the middle drowned it. Picked by the player, the lake is made, smaller.
            waterform = 'auto'
        if waterform == 'marsh' and options.water == 'auto' and land_kind in ('islands', 'island_chain'):
            # Auto's own pick: a marsh between islands wades everywhere, and the ships the island map is
            # made for are no use (owner 2026-11-30, Echad Tinuen). The usual rivers and ponds instead.
            waterform = 'auto'

        def fits(t):
            """Give this land up for one of the right size (_Resize), if its size is Auto's to choose."""
            nonlocal size_scale, settle
            if options.map_size != 'auto' or width_given:
                return
            if size_scale < 1.0 and _water_short(t, options.water, land_kind):
                # The water the player asked for didn't fit on the map sized by its land (a great lake or pools need
                # room clear of the bases): a step bigger and made again, up to the old size - the ask wins.
                again, moves = resized(1.0 if grown else min(1.0, size_scale * FARM_GROW), grow=True)
                if moves:
                    raise _Resize(again, grown=True)
                size_scale, settle = again, False
            if settle:
                # Sized by its land: the first guess put right once by the land this map actually has (its water,
                # frame, rock and cliffs), so a sea map is larger and a dry one smaller for the same players.
                ratio = playable_land(t) / (land_target(player_count) * player_count)
                if not LAND_BAND[0] <= ratio <= LAND_BAND[1]:
                    again, moves = resized(size_scale * min(1.5, max(.6, ratio ** -.5)))
                    if moves:
                        raise _Resize(again)
                    size_scale = again
                settle = False
        # Asked as soon as the land and water lie, 40% of the way through: over half of all first lands are given up
        # here, and what is left to do hardly changes the ground there is (80 maps, 2026-12-25: 8 in 10 within 2.3%).
        t = terrain.build(profile, eco, starts, width, height, border, seed, check=fits,
                          symmetry=fold, start_angle=start_angle, warnings=warnings, exact_bases=exact_bases,
                          landform=form, mirror=mirror, waterform=waterform,
                          relief_scale=RELIEF_SCALE.get(options.relief, 1.0), river_choice=options.water,
                          varied=options.look == 'varied' or (options.look == 'auto' and sym['terrain'] < MIRROR),
                          rock=options.rock, farm_min=farm_min, landmass=land_kind, teams=teams,
                          pocket_strength=pocket.strength(sym['terrain']) if fold == 1 else 0.0,
                          funnels=flow_kind != 'classic', loose=sym['terrain'] < 50, dial=sym['terrain'],
                          links=layout_open, blocked=layout_blocked,
                          front=flow_kind if flow_kind not in ('classic', 'natural') else None)
        fits(t)            # (the water once more, on the finished land)

    surface_falls, fall_areas, fall_streams = [], [], []
    if not below:
        # Waterfalls where the land makes a cliff (falls.py; owner 2026-12-11: the special water features were lost)
        from companion.generation import falls as falls_mod
        surface_falls = falls_mod.plan(t, seed, center, fold, mirror >= terrain.FOLD and fold > 1)
        if surface_falls:
            fall_areas, fall_streams = falls_mod.carve(t, surface_falls)
            t.refresh()

    from companion.generation import mountain_hold
    if not below:
        # A dwarf hall in a mountain of its own, open to the land (mountain_hold.py): underground on a surface map
        t.no_rock = options.rock == 'none'
        mountain_hold.plan(t, starts, teams, profile.weights, seed, fair=min(sym['terrain'], sym['sites']) >= BALANCED,
                           mirrored=fold > 1 and mirror >= terrain.FOLD, want=options.signature)

    _progress(0.38, 'Marking farm sites for the AI')
    # AI economy: farm markers claim level ground first ---------------------------------
    farms = economy.plan(t, starts, center, symmetric and mirror >= .95 and exact_bases, seed,
                         rings=underground.FARM_RINGS if below else economy.FARM_RINGS,
                         gap=underground.FARM_GAP if below else economy.FARM_GAP, minimum=farm_min)
    per_base = [sum(1 for *_, s in farms if s == i) for i in range(len(starts))]
    if not below and min(per_base) < farm_min:
        # The land came first; a base short of its farm minimum gets the rock pulled back round it, and its farms
        # are found again (terrain.ease_rock). On a fair map every base alike, so the shares stay the same.
        fair_farms = symmetric and mirror >= .95 and exact_bases
        short = [s for i, s in enumerate(starts) if fair_farms or per_base[i] < farm_min]
        if terrain.ease_rock(t, short):
            farms = economy.plan(t, starts, center, fair_farms, seed, rings=economy.FARM_RINGS,
                                 gap=economy.FARM_GAP, minimum=farm_min)
            per_base = [sum(1 for *_, s in farms if s == i) for i in range(len(starts))]
    # Island maps short of farm sites get outposts instead (placed with the sites below), every base alike.
    island_outposts = 0
    if not below and land_kind in ISLAND_OUTPOST_KINDS:
        short = max(farm_min, min(6, economy.wanted(farm_min))) - min(per_base)
        island_outposts = 0 if short <= 0 else 1 if short <= 2 else 2
    if (min(per_base) < farm_min and not island_outposts and not below and options.map_size == 'auto'
            and not width_given and size_scale < 1.0):
        # Sized by its land and a base came out short of its farms (a 4v4 coast: 4 of 6): the map grows a step and
        # is made again, up to its old size - a smaller map never costs a base its farm floor.
        # One step, then straight to the old size: a map that was still short went up by 1.12 at a time, all its land made
        # again at each (g3462: 591, 742, 831, 930, 1000 - 19 of its 36 minutes, 2026-12-25).
        again, moves = resized(1.0 if grown else min(1.0, size_scale * FARM_GROW), grow=True)
        if moves:
            raise _Resize(again, grown=True)
        size_scale = again
    if min(per_base) < farm_min and not island_outposts:
        warnings.append(f'Only {min(per_base)} farm sites fit at a base (you asked for at least {farm_min}) - a larger '
                        f'map size, or less impassable rock, fits more.')
    elif min(per_base) < farm_min and options.farm_min not in (None, 'random', 6):
        # Outposts make up for it quietly at the default; a minimum the player chose is
        # answered plainly (constitution IV - the stress test found typed 9s and 10s unmet
        # on island maps without a word).
        warnings.append(f'Only {min(per_base)} farm sites fit at a base on these islands (you asked for at least '
                        f'{farm_min}) - every base gets {"an Outpost" if island_outposts == 1 else "two Outposts"} '
                        f'on its own island instead, which bring in resources quickly.')
    economy.level_pads(t, farms)      # (only the rough core sites taken to reach the minimum: their footprint)
    t.regrade()
    n_core = len(farms)               # (economy.settle: these may be levelled again at the end, the rest only dropped)
    per_start = [sum(1 for *_, s in farms if s == i) for i in range(len(starts))]
    # Short of a normal economy without having been asked for less (a low
    # farm setting already says so; 'another seed' wouldn't help it).
    if farm_min <= min(per_start) < min(6, economy.wanted(farm_min)) and not island_outposts:
        warnings.append(f'Only {min(per_start)} farm sites fit around one of the bases (stock maps have ~9) - the AI '
                        f'economy may be slower there. Another seed may fit more.')

    _progress(0.46, 'Settling lairs and outposts')
    # Objectives: lairs and capturable sites, on usable ground only --------------------------
    farm_points = [(x, y) for x, y, _ in farms]

    walked = capturable_sites.walked(t, starts, ships=land_kind in ISLAND_OUTPOST_KINDS)

    def accept(x, y):
        if not (0 <= x <= t.extent[0] and 0 <= y <= t.extent[1]):
            return False                       # a turned copy off the map (stress 2000: 5 crashes on an empty window)
        r, c = t.cell(x, y)
        if t.water[r, c] or t.water_dist[r, c] < 90 or t.corridor_dist[r, c] < 100:
            return False
        if walked is not None and not walked[r, c]:
            return False                       # land no army can walk to (a signal fire past an uncrossable river)
        rock = getattr(t, 'rock', None)
        # (a dwarf hall's wall pieces stand up to 100 out from the rock: at 150 an outpost was pressed into a pier's
        # corner - g428, 2026-12-26)
        near = 20 if getattr(t, 'masonry', None) else 9
        if rock is not None and rock[max(0, r - near):r + near + 1, max(0, c - near):c + near + 1].any():
            return False
        if any(math.hypot(x - fx, y - fy) < economy.PAD_CLEAR + 60 for fx, fy in farm_points):
            return False
        if mountain_hold.in_gateway(t, x, y):
            return False
        (rs, cs), d = t.window(x, y, 110)
        under = t.z[rs, cs][d < 110]
        return under.size > 0 and float(np.ptp(under)) < (120 if ROUGH[0] else 60)

    # A base whose own ground has no level spot for its share (rough land, crowded with lairs and roads) takes a
    # rougher one as a last resort - the pad is levelled after (knobs kinds-4p: two bases of a grid had no site).
    ROUGH = [False]

    lair_counts = lairs.resolve_counts(lair_requests or {}, profile, player_count=player_count,
                                       width=int(round(width * count_scale)), height=int(round(height * count_scale)),
                                       seed=seed, max_total=options.max_lairs)
    # Keep creeps out of the bases: the stock maps put lairs 900-1,500 from a
    # start (median 1,090; closest 618, on crowded 8-player Evendim).
    lair_clear = LAIR_CLEAR if player_count <= 4 else (LAIR_CLEAR_CROWDED if player_count <= 6 else LAIR_CLEAR_PACKED)
    # ...and never so far that the ground between two near bases has no room for either's lairs: just under half the
    # nearest gap between bases, down to the floor below. On maps sized by their land a 6-player grid stood
    # 1,720 apart and lairs had to be 900 from every base - the middle bases' lairs went to a neighbour (knobs kinds-6p);
    # never under the floor, where a lair's guards would reach into a base (knobs nest-15).
    if len(starts) > 1:
        gap = min(math.dist(a, b) for i, a in enumerate(starts) for b in starts[i + 1:])
        lair_clear = min(lair_clear, max(LAIR_CLEAR_FLOOR, LAIR_CLEAR_SHARE * gap))
    # Perfect symmetry for lairs or sites needs shares that are true copies:
    # mirrored ground, bases on the regular ring, and more than one share.
    # Each share's frame: its (first) base and that base's heading to the middle.
    share = list(range(teams[0])) if teams and fold > 1 else [0]
    heads = [i * (teams[0] if teams else 1) for i in range(fold)] if fold > 1 else []
    frames = [(starts[i], math.atan2(center[1] - starts[i][1], center[0] - starts[i][0])) for i in heads]
    copies_ok = fold > 1
    # Low symmetry also loosens where things may go: at 0 anywhere on the
    # map, at 100 in the band round the bases where the stock maps keep them.
    lair_band = 1500 + 1600 * (1 - sym['lairs'] / 100.0)
    site_band = 1100 + 1600 * (1 - sym['sites'] / 100.0)
    typed = {k: int(v) for k, v in (lair_requests or {}).items() if not lairs.is_random(v)}
    mirrored_lairs = sym['lairs'] >= MIRROR and copies_ok
    # Even teams: kinds are shared out team by team (fair_placement.place_fair groups).
    team_of = [k for k, size in enumerate(teams) for _ in range(size)] if teams and len(set(teams)) == 1 else None
    evened = False
    if not mirrored_lairs:
        # Fair dial: the same kinds of lair for every base (fair_placement.even_kinds).
        before_even = dict(lair_counts)
        lair_counts = fair_placement.even_kinds(lair_counts, typed, player_count, sym['lairs'], seed + 6950, teams,
                                                most=options.max_lairs)
        evened = lair_counts != before_even
    # Now and then a nest of lairs, by chance (lairs.clusters): its extra
    # lairs come out of the map's count. Not when the player typed counts.
    # (Not when the kinds were evened out: a nest takes from one kind and gathers
    # round one base - nests stay on Natural/Wild and Mirror maps.)
    # Nests the player requires are made whatever the counts or the dial.
    nests_required = options.nests not in (None, 'auto')
    nests, nest_extra = (0, []) if (typed or evened) and not nests_required else lairs.plan_clusters(
        lair_counts, seed, fold if mirrored_lairs else 1, nests=options.nests, max_nests=options.max_nests)
    nest_taken = list(lairs.plan_clusters.taken) if nests else []
    wanted_lairs = sum(lair_counts.values())
    left_out = []
    before_lairs = list(m.objects())
    # Counts the player typed in are honoured: what the fair placement can't
    # fit is squeezed in afterwards (lairs.squeeze). Auto counts are sized to
    # the map already, so they take only what fits.
    if mirrored_lairs:
        # Random counts round to whole sets by chance; typed ones round down,
        # the rest squeezed in off the mirror.
        placed_lairs, lair_fairness, left_out = lairs.place_lairs_mirrored(
            m, starts, center, frames, share, lair_counts, width, height, border, seed=seed, accept=accept,
            clear_from_starts=lair_clear, local_band=1500, exact=bool(typed), most=None if typed else options.max_lairs)
    elif layout_kind != 'ring' and sym['lairs'] >= BALANCED and player_count > 1:
        # A free-for-all pattern (layouts.py): each base its own share of the lairs, on its own ground (the fair
        # placer's wedges round the middle don't fit a grid or a dice: a warg lair 1,050 from one base, 1,595 from
        # another - knobs sl-100); a total that doesn't divide places its spares with the usual placer after.
        per = {k: c // player_count for k, c in lair_counts.items()}
        placed_lairs, lair_fairness = [], []
        for i in range(player_count):
            for band in (lair_band, max(lair_band, 2300.0), 3000.0):
                mine = {k: n - sum(1 for k2, *_, j in placed_lairs if j == i and k2 == k) for k, n in per.items()}
                mine = {k: n for k, n in mine.items() if n > 0}
                if not mine:
                    break
                more, _ = lairs.place_lairs_fair_retrying(
                    m, [starts[i]], mine, width, height, border, seed=seed + 59 * i, fairness=100,
                    clear_from_starts=lair_clear, local_band=band, others=[(q[1], q[2]) for q in placed_lairs],
                    accept=lambda x, y, _i=i, _have=[(q[1], q[2]) for q in placed_lairs]: accept(x, y) and min(
                        range(player_count), key=lambda j: math.dist((x, y), starts[j])) == _i
                    and all(math.dist((x, y), h) > 400 for h in _have))           # never on a lair already placed
                placed_lairs = placed_lairs + [(k, x, y, i) for k, x, y, *_ in more]
        # ...at about the same distance from each base: a lair far off the others' distance (more than 350 from their
        # median) is placed again in a band round it, the old one taken away only once the new one stands
        # (knobs sl-100: warg lairs 1,266-1,953 from their bases).
        for kind, rank in [(k, q) for k, n in per.items() for q in range(n)]:
            first = {}                              # each base's rank-th nearest lair of the kind (nearest first)
            for i in range(player_count):
                mine = sorted((math.dist((x, y), starts[i]), x, y) for k2, x, y, j in placed_lairs if k2 == kind and j == i)
                if len(mine) > rank:
                    first[i] = mine[rank]
            if len(first) < 2:
                continue
            med = sorted(d for d, _, _ in first.values())[len(first) // 2]
            for i, (d, x, y) in first.items():
                if abs(d - med) <= 350:
                    continue
                more, _ = lairs.place_lairs_fair_retrying(
                    m, [starts[i]], {kind: 1}, width, height, border, seed=seed + 71 * i, fairness=100,
                    clear_from_starts=max(lair_clear, med - 250), local_band=med + 250,
                    accept=lambda px, py, _i=i, _have=[(q[1], q[2]) for q in placed_lairs]: accept(px, py) and min(
                        range(player_count), key=lambda j: math.dist((px, py), starts[j])) == _i
                    and all(math.dist((px, py), h) > 400 for h in _have))
                if more:
                    m.set_objects([o for o in m.objects()
                                   if not (o['template'] == kind and math.dist((o['x'], o['y']), (x, y)) < 2)])
                    placed_lairs = [lr for lr in placed_lairs if not (lr[0] == kind and math.dist(lr[1:3], (x, y)) < 2)]
                    placed_lairs = placed_lairs + [(k3, px, py, i) for k3, px, py, *_ in more]
        spare = {k: c - sum(1 for k2, *_ in placed_lairs if k2 == k) for k, c in lair_counts.items()}
        spare = {k: n for k, n in spare.items() if n > 0}
        if spare:
            have = [(q[1], q[2]) for q in placed_lairs]
            more, _ = lairs.place_lairs_fair_retrying(
                m, starts, spare, width, height, border, seed=seed + 61, fairness=sym['lairs'],
                accept=lambda x, y: accept(x, y) and all(math.dist((x, y), h) > 400 for h in have),
                clear_from_starts=lair_clear, local_band=max(lair_band, 2300), groups=team_of, others=have)
            placed_lairs = placed_lairs + list(more)
    else:
        placed_lairs, lair_fairness = lairs.place_lairs_fair_retrying(
            m, starts, lair_counts, width, height, border, seed=seed, fairness=sym['lairs'], accept=accept,
            clear_from_starts=lair_clear, local_band=lair_band, groups=team_of)
        if len(placed_lairs) < wanted_lairs:
            # Water or crowding took the usual band round the bases: look further
            # out once, and keep whichever placed more.
            first = (placed_lairs, lair_fairness, list(m.objects()))
            m.set_objects(before_lairs)
            wide = lairs.place_lairs_fair_retrying(
                m, starts, lair_counts, width, height, border, seed=seed + 17, fairness=sym['lairs'], accept=accept,
                clear_from_starts=lair_clear, local_band=max(lair_band, 2300), groups=team_of)
            if len(wide[0]) > len(first[0]):
                placed_lairs, lair_fairness = wide
            else:
                m.set_objects(first[2])
    if typed:
        have = {}
        for kind, *_ in placed_lairs:
            have[kind] = have.get(kind, 0) + 1
        short = [k for k, c in typed.items() for _ in range(max(0, c - have.get(k, 0)))]
        if short:
            more = lairs.squeeze(m, starts, short, width, height, border, placed_lairs, accept=accept)
            if more:
                placed_lairs = placed_lairs + more
                lair_fairness = lairs.fairness_report(starts, placed_lairs)
                warnings.append(f"{len(more)} of the creep lairs you asked for were squeezed in where they fit "
                                f"(clear of the bases and of the other lairs' guards), so they are not shared out evenly.")
    if not typed and len(placed_lairs) < wanted_lairs and (not mirrored_lairs or not placed_lairs):
        # Auto counts: where the usual band round the bases is gone (an island
        # chain's small isles, crowded shores) the rest go wherever a lair fits
        # safely - its guards out of reach of every base at the start, clear of
        # the other lairs. A mirrored map rounds to whole sets on purpose: it
        # is only topped up when no set fitted at all (about one per share).
        have = {}
        for kind, *_ in placed_lairs:
            have[kind] = have.get(kind, 0) + 1
        short = [k for k, c in lair_counts.items() for _ in range(max(0, c - have.get(k, 0)))]
        if mirrored_lairs:
            short = short[:max(1, fold)]
        more = lairs.squeeze(m, starts, short, width, height, border, placed_lairs, accept=accept)
        if more:
            placed_lairs = placed_lairs + more
            lair_fairness = lairs.fairness_report(starts, placed_lairs)
    if nests and placed_lairs:
        nest = lairs.clusters(m, starts, placed_lairs, nests, nest_extra, seed, accept=accept, required=nests_required,
                              affinity=profile.lair_affinity, frames=frames if mirrored_lairs else None,
                              extent=(ex, ey), sides=None if mirrored_lairs or sym['lairs'] < BALANCED else (
                                  [k for k, size in enumerate(teams) for _ in range(size)] if teams
                                  else list(range(player_count))))
        if nest:
            placed_lairs = placed_lairs + nest
            lair_fairness = lairs.fairness_report(starts, placed_lairs)
            wanted_lairs += len(nest)
        short = len(nest_taken) - len(nest)
        if short > 0 and not mirrored_lairs:
            # An Auto nest that didn't grow gives its lairs back: they go where plain lairs fit.
            back = lairs.squeeze(m, starts, nest_taken[:short], width, height, border, placed_lairs, accept=accept)
            if back:
                placed_lairs = placed_lairs + back
                lair_fairness = lairs.fairness_report(starts, placed_lairs)
        if nests_required and len(nest) < sum(nest_extra):
            warnings.append(f'Only part of the {nests} lair nest(s) you asked for fitted round the lairs on this map '
                            f'- a larger map size, or more lairs, gives them room.')
    elif nests_required and nests:
        warnings.append('No lair nests could be made: this map has no lairs for them to grow from.')
    # Auto counts may come out anywhere from none to the most: fewer than the
    # budget is the map, not a fault. Only counts the player typed warn.
    if typed and len(placed_lairs) < wanted_lairs:
        warnings.append(f'Placed {len(placed_lairs)} of {wanted_lairs} creep lairs - there was no more open ground '
                        f'far enough from the bases and from each other. A larger map size fits more.')
    # Ports only on a generated lake: rivers are too narrow for ships to matter. Rolled ports go only on water
    # big enough to sail somewhere (terrain.useful_ports); ports the player asked for may use any lake.
    asked_ports = isinstance((site_requests or {}).get('ShipWright'), int) and site_requests['ShipWright'] > 0
    lake_spots = terrain.lake_shore(t) if not below else []
    # The sea's shore too (W2, owner 2026-12-03: ports "in useless areas and they are pointless a lot of the time"; a
    # probe of 40 maps: 78 of 115 sea ports launched onto a pocket of deep water under 3 km2, walled off by shelves
    # and bars).
    sea_spots = [] if below else landmass.shore_spots(t)
    shore = [] if below else (lake_spots + sea_spots if asked_ports else terrain.useful_ports(t, lake_spots + sea_spots, starts))
    shore = terrain.open_landings(t, shore)
    # Ports are rolled at random only where there's a real lake (tarns at the
    # end of a stream are too small); an explicit request may use any shore.
    big_water = any(lk['radius'] >= 250 or lk.get('moat') for lk in getattr(t, 'lakes', []) or []) \
        or bool(getattr(t, 'sea', None) is not None and t.sea.any())
    site_counts = capturable_sites.resolve_counts(site_requests or {}, player_count=player_count,
                                                  width=int(round(width * count_scale)),
                                                  height=int(round(height * count_scale)), seed=seed,
                                                  water_available=bool(shore) and big_water)
    inn_typed = not lairs.is_random((site_requests or {}).get('Inn', 'random'))
    if below and site_counts.get('Inn') and not inn_typed:
        # Underground no Inns on Auto: the game's only inn is a timber house from the villages of men, out of place in a
        # delving (owner 2026-12-03 saw them standing in a dwarf hall) - outposts and signal fires take their places.
        # An inn the player asks for is still placed.
        for k_ in range(site_counts.pop('Inn')):
            kind_ = 'Outpost' if k_ % 2 == 0 else 'SignalFire'
            site_counts[kind_] = site_counts.get(kind_, 0) + 1
    if capturable_sites.resolve_counts.trimmed:
        warnings.append(f'A map holds at most {capturable_sites.MAX_TOTAL_SITES} capturable sites in all, so '
                        f'{capturable_sites.resolve_counts.trimmed} of the ones you asked for were left out '
                        f'(from the kinds you asked for most).')
    if not (sym['sites'] >= MIRROR and copies_ok):
        typed_sites = {k for k, v in (site_requests or {}).items() if not lairs.is_random(v)}
        site_counts = fair_placement.even_kinds(site_counts, typed_sites, player_count, sym['sites'], seed + 6951, teams)
    if sym['lairs'] >= MIRROR and player_count > 1 and placed_lairs:
        # Fair lairs: every base its own share by where the lairs stand (as the sites, below) - mirrored copies the
        # land shifted could leave one base one lair and its neighbour three (knobs sl-p3, inspect4.png).
        from collections import Counter

        def nearest_base(x, y):
            return min(range(player_count), key=lambda j: math.dist((x, y), starts[j]))

        def clearly(x, y):
            """The base a spot clearly belongs to - nearer it than any other by 200 - else -1: a lair on the line
            between two bases is nobody's share (knobs sl-p3: one counted for a base, by 4 units, was its neighbour's)."""
            d = sorted((math.dist((x, y), starts[j]), j) for j in range(player_count))
            return d[0][1] if len(d) < 2 or d[1][0] - d[0][0] >= 200 else -1
        totals = Counter(k for k, *_ in placed_lairs)
        want_l = {k: c // player_count for k, c in totals.items() if c >= player_count}
        held = Counter((k, clearly(x, y)) for k, x, y, *_ in placed_lairs)
        # Only as many move as some base is short of its share: a total that doesn't divide keeps its spares where
        # they stand (6 wargs typed for 4 bases are 6 lairs - knobs count-typed-mirror).
        short_l = {k: sum(max(0, n - held[(k, j)]) for j in range(player_count)) for k, n in want_l.items()}
        moved = []
        for lair in list(placed_lairs):
            k, x, y = lair[0], lair[1], lair[2]
            c = clearly(x, y)
            if k in want_l and short_l[k] > 0 and (c == -1 or held[(k, c)] > want_l[k]):   # (one on the line first)
                held[(k, c)] -= 1
                short_l[k] -= 1
                moved.append(lair)
        if moved:
            gone = [(lr[0], lr[1], lr[2]) for lr in moved]
            m.set_objects([o for o in m.objects()
                           if not any(o['template'] == k and math.dist((o['x'], o['y']), (x, y)) < 2 for k, x, y in gone)])
            placed_lairs = [lr for lr in placed_lairs if lr not in moved]
        placed_lairs = [(k, x, y, clearly(x, y)) for k, x, y, *_ in placed_lairs]
        for i in range(player_count):
            mine = Counter(k for k, *_, j in placed_lairs if j == i)
            for kind, n in want_l.items():
                lack = n - mine.get(kind, 0)
                # First within REFILL_FIT of every copy of the kind the other bases keep (the same play for every
                # share), near where the lair lifted off the line stood if that fits: refilled anywhere in the band,
                # a troll lair came back 1,078 from one base against 1,562 from another (knobs sl-100, sl-teams,
                # 2026-12-10).
                kept = [math.dist((x, y), starts[j]) for k, x, y, j in placed_lairs if k == kind and j >= 0]
                rings = []
                if kept:
                    lo, hi = max(lair_clear, max(kept) - REFILL_FIT), min(kept) + REFILL_FIT
                    lifted = [math.dist(lr[1:3], starts[i]) for lr in moved if lr[0] == kind]
                    if lifted:
                        a = min(lifted)
                        lo2, hi2 = max(lo, a - REFILL_SLACK), min(hi, a + REFILL_SLACK)
                        if hi2 > lo2:
                            rings.append((lo2, hi2 - lo2))
                    if hi > lo:
                        rings.append((lo, hi - lo))
                # (last, nearer the base down to the floor: on a map sized by its land a 3-player share had no room
                # 920 out and the lifted lair was lost - knobs sl-p3, 2026-12-16)
                for clear_i, band in rings + [(lair_clear, b) for b in (lair_band, max(lair_band, 2300.0), 3000.0)] + \
                        ([(LAIR_CLEAR_FLOOR, max(lair_band, 2300.0))] if lair_clear > LAIR_CLEAR_FLOOR else []):
                    if lack <= 0:
                        break
                    more, _ = lairs.place_lairs_fair_retrying(
                        m, [starts[i]], {kind: lack}, width, height, border, seed=seed + 41 * i, fairness=100,
                        accept=lambda x, y, _i=i, _have=[(q[1], q[2]) for q in placed_lairs]: accept(x, y)
                        and clearly(x, y) == _i and all(math.dist((x, y), h) > 400 for h in _have),   # its own ground
                        clear_from_starts=clear_i, local_band=band)
                    placed_lairs = placed_lairs + [(k, x, y, i) for k, x, y, *_ in more]
                    lack -= len(more)
    lair_points = [(x, y) for _, x, y, _ in placed_lairs]
    if sym['sites'] >= MIRROR and copies_ok:
        placed_sites, site_fairness, left_sites = capturable_sites.place_sites_mirrored(
            m, starts, center, frames, share, site_counts, width, height, border, lair_positions=lair_points,
            seed=seed, accept=accept, clear_from_starts=SITE_CLEAR, local_band=1100)
        ships = {'ShipWright': site_counts.get('ShipWright', 0)}
        if ships['ShipWright']:
            more, _ = capturable_sites.place_sites_fair_retrying(
                m, starts, ships, width, height, border, rivers=(), shore=shore, lair_positions=lair_points,
                seed=seed, fairness=100, accept=accept, clear_from_starts=SITE_CLEAR, local_band=1100)
            placed_sites = placed_sites + more
        if left_sites and any(v not in (None, 'random') for v in (site_requests or {}).values()):
            warnings.append(f'Every base has the same capturable sites in the same places; {len(left_sites)} more '
                            f'would have broken the symmetry and were left out.')
        site_counts_land = sum(v for k, v in site_counts.items() if k != 'ShipWright') - len(left_sites)
    elif layout_kind != 'ring' and sym['sites'] >= BALANCED and player_count > 1:
        # A free-for-all pattern (layouts.py): the fair placer shares the map out in wedges round the middle, which a
        # grid or a dice doesn't have (8 players on a dice: one base three sites, two none - knobs kinds-8p). Each
        # base takes its own share instead, on its own ground, further out for a cramped one.
        per = {k: c // player_count for k, c in site_counts.items() if k != 'ShipWright' and c >= player_count}
        placed_sites, site_fairness = [], []
        for i in range(player_count):
            for band, rough in ((site_band, False), (max(site_band, 1700.0), False), (2400.0, False), (2400.0, True)):
                ROUGH[0] = rough
                mine = {k: n - sum(1 for k2, *_, j in placed_sites if j == i and k2 == k) for k, n in per.items()}
                mine = {k: n for k, n in mine.items() if n > 0}
                if not mine:
                    break
                more, _ = capturable_sites.place_sites_fair_retrying(
                    m, [starts[i]], mine, width, height, border, rivers=(), shore=shore,
                    lair_positions=lair_points + [(x, y) for _, x, y, *_ in placed_sites], seed=seed + 53 * i,
                    fairness=100, clear_from_starts=SITE_CLEAR, local_band=band,
                    accept=lambda x, y, _i=i: accept(x, y) and min(
                        range(player_count), key=lambda j: math.dist((x, y), starts[j])) == _i)
                placed_sites = placed_sites + [(k, x, y, i) for k, x, y, *_ in more]
            ROUGH[0] = False
        # a total that doesn't divide (2 inns typed for 4 bases) places its spares with the usual placer - typed counts
        # are honoured (knobs: typed sites {}, asked Inn=2)
        spare = {k: c - sum(1 for k2, *_ in placed_sites if k2 == k) for k, c in site_counts.items() if k != 'ShipWright'}
        spare = {k: n for k, n in spare.items() if n > 0}
        if spare:
            more, _ = capturable_sites.place_sites_fair_retrying(
                m, starts, spare, width, height, border, rivers=(), shore=shore,
                lair_positions=lair_points + [(x, y) for _, x, y, *_ in placed_sites], seed=seed + 67,
                fairness=sym['sites'], accept=accept, clear_from_starts=SITE_CLEAR, local_band=site_band, groups=team_of)
            placed_sites = placed_sites + list(more)
        site_counts_land = None
    else:
        placed_sites, site_fairness = capturable_sites.place_sites_fair_retrying(
            m, starts, site_counts, width, height, border, rivers=(), shore=shore,
            lair_positions=lair_points, seed=seed, fairness=sym['sites'], accept=accept,
            clear_from_starts=SITE_CLEAR, local_band=site_band, groups=team_of)
        site_counts_land = None
    if sym['sites'] >= MIRROR and player_count > 1:
        # Fair sites on land that isn't mirrored: every base its own share, near it. The shared placer could
        # hand a base's outpost to its neighbour where its own ground had no room (inspect1.png: base 0 had
        # none, base 3 two); a base short of its share looks further out on its own, never takes another's.
        from collections import Counter

        def nearest(x, y):
            return min(range(player_count), key=lambda j: math.dist((x, y), starts[j]))
        # (each base's share of what was placed: a 2-fold layout places per half of the map, two bases each)
        totals = Counter(k for k, *_ in placed_sites)
        want = {k: c // player_count for k, c in totals.items() if k != 'ShipWright' and c >= player_count}
        # A site is the base's it stands nearest to, whatever it was placed for: one that ended nearer another
        # base already holding its share is taken up (with its flag) and placed again for its own base.
        held = Counter((k, nearest(x, y)) for k, x, y, *_ in placed_sites)
        short_s = {k: sum(max(0, n - held[(k, j)]) for j in range(player_count)) for k, n in want.items()}
        moved = []
        for site in list(placed_sites):
            k, x, y = site[0], site[1], site[2]
            j = nearest(x, y)
            if k in want and short_s[k] > 0 and held[(k, j)] > want[k]:      # only as many as some base lacks
                held[(k, j)] -= 1
                short_s[k] -= 1
                moved.append(site)
        if moved:
            m.set_objects(capturable_sites.without_sites(m.objects(), [site[:3] for site in moved]))
            placed_sites = [s_ for s_ in placed_sites if s_ not in moved]
        placed_sites = [(k, x, y, nearest(x, y)) for k, x, y, *_ in placed_sites]
        for i in range(player_count):
            mine = Counter(k for k, *_, j in placed_sites if j == i)
            for kind, n in want.items():
                lack = n - mine.get(kind, 0)
                for band in (1100.0, 1600.0, 2200.0):
                    if lack <= 0:
                        break
                    more, _ = capturable_sites.place_sites_fair_retrying(
                        m, [starts[i]], {kind: lack}, width, height, border, rivers=(), shore=shore,
                        lair_positions=lair_points + [(x, y) for _, x, y, *_ in placed_sites], seed=seed + 37 * i,
                        fairness=100, accept=lambda x, y, _i=i: accept(x, y) and nearest(x, y) == _i,   # its own ground
                        clear_from_starts=SITE_CLEAR, local_band=band)
                    placed_sites = placed_sites + [(k, x, y, i) for k, x, y, *_ in more]
                    lack -= len(more)
        # ...and as far out for every base: a base whose one site of a kind stands much nearer or farther than the
        # others' has it moved to about their distance, on its own ground, if such a spot is free (knobs sl-100:
        # outposts 665-1411 from their bases). Where none is, it stays.
        for kind, n in want.items():
            if n != 1:
                continue
            own = {}
            for k, x, y, j in placed_sites:
                if k == kind and j not in own:
                    own[j] = (x, y)
            if len(own) < player_count:
                continue
            dist = {j: math.dist(p_, starts[j]) for j, p_ in own.items()}
            med = sorted(dist.values())[player_count // 2]
            for i in range(player_count):
                if abs(dist[i] - med) <= 300:
                    continue
                others = lair_points + [(x, y) for k, x, y, j in placed_sites if (k, j) != (kind, i)]
                more, _ = capturable_sites.place_sites_fair_retrying(
                    m, [starts[i]], {kind: 1}, width, height, border, rivers=(), shore=shore,
                    lair_positions=others, seed=seed + 53 * i, fairness=100,
                    accept=lambda x, y, _i=i: accept(x, y) and nearest(x, y) == _i
                    and abs(math.dist((x, y), starts[_i]) - med) < 250,
                    clear_from_starts=SITE_CLEAR, local_band=med + 300)
                if not more:
                    continue
                gx, gy = own[i]
                m.set_objects(capturable_sites.without_sites(m.objects(), [(kind, gx, gy)]))
                placed_sites = [s_ for s_ in placed_sites if not (s_[0] == kind and s_[1] == gx and s_[2] == gy)]
                placed_sites = placed_sites + [(k, x, y, i) for k, x, y, *_ in more]
    if island_outposts:
        placed_sites = placed_sites + capturable_sites.island_outposts(
            m, t, starts, island_outposts, width, height, border, accept,
            avoid=lair_points + [(x, y) for _, x, y, *_ in placed_sites], seed=seed + 6960)
    # Islets (landmass._islets), each reached by ship (or a sandbar), holding what it drew: a capturable site, a
    # lair, a nest of lairs, or level ground to build another fortress on - the same on every islet of a fair map.
    islets = [] if below else (((getattr(t, 'form', None) or {}).get('landmass') or {}).get('islets') or [])
    # An island chain's hearts (landmass._hearts) hold one too, unless a site or a lair already took the ground.
    taken = [(x, y) for _, x, y, *_ in placed_sites + placed_lairs]
    hearts = [] if below else [
        q for q in ((getattr(t, 'form', None) or {}).get('landmass') or {}).get('heart_prizes') or []
        if all(math.dist(q[:2], p) > q[2] + 150 for p in taken)]
    if islets or hearts:
        from mapworkshop.mapkit.sites import neutral_site
        prng = random.Random(seed + 6990)
        fair_islets = ((t.form or {}).get('landmass') or {}).get('islets_fair')
        kinds, weights = ['Outpost', 'SignalFire', 'Inn'], [.5, .3, .2]
        site_one = odds.draw('islet_prize', kinds, weights, prng)
        lair_kinds = [k for k, *_ in placed_lairs] or ['WargLair']
        lair_one = prng.choice(lair_kinds)
        for ix, iy, ir, what in list(islets) + hearts:
            ix, iy = capturable_sites.dry_spot(t, ix, iy, ir)
            if ix is None:
                continue                        # the islet never rose above the sea: no signal fire out on open water
            near = min(range(len(starts)), key=lambda j: math.dist((ix, iy), starts[j]))
            if what == 'expansion':
                t.flatten_pad(ix, iy, ir * .55, ir * .8)               # room for a fortress and its first buildings
            elif what in ('lair', 'nest'):
                kind = lair_one if fair_islets else prng.choice(lair_kinds)
                spots = [(ix, iy)] if what == 'lair' else                     [(ix + ir * .42 * math.cos(a), iy + ir * .42 * math.sin(a))
                     for a in [prng.uniform(0, 2 * math.pi) + k * 2 * math.pi / 3 for k in range(3)]]
                for lx, ly in spots:
                    lairs.creep_lair(m, kind, lx, ly, angle=0.0)
                    placed_lairs = placed_lairs + [(kind, lx, ly, near)]
            else:
                kind = site_one if fair_islets else prng.choices(kinds, weights=weights)[0]
                if any(math.dist((ix, iy), (x, y)) < 1.5 * ir for _, x, y, *_ in placed_sites):
                    continue                    # a site already took this islet: two would stand wall to wall
                neutral_site(m, kind, ix, iy, angle=math.atan2(starts[near][1] - iy, starts[near][0] - ix))
                placed_sites = placed_sites + [(kind, ix, iy, near)]
    # Special areas (generation/special_areas.py, roadmap 0.9.8-1): a signal fire to the high ground near it (below
    # Balanced, where sites aren't evened per base), an outpost on a rise ringed by an old hold's broken walls.
    special_report = {}
    if not below and placed_sites:
        from companion.generation import special_areas
        placed_sites, special_report = special_areas.place(m, t, placed_sites, starts, accept, seed,
                                                           move=sym['sites'] < BALANCED, lairs=placed_lairs)
    # Help for the smaller side (owner 2026-11-29: "It's okay for an unbalanced team to get less land,
    # even a lot less land, if we give them benefits like outposts"): on uneven teams, Some gives
    # every base of the smaller side(s) an Outpost on its own ground, Lots two, and a ruined tower to
    # garrison beside each of the pocket's passes. Auto and None: as before (no extra).
    help_level = options.underdog if options.underdog in ('some', 'lots') else None
    if help_level and teams and len(set(teams)) > 1:
        small, k = [], 0
        for size in teams:
            if size == min(teams):
                small += list(range(k, k + size))
            k += size
        # The towers first: each has only its own pass to stand by, an Outpost the whole of its base's ground.
        pocket_here = None if below else (t.form or {}).get('pocket')
        if help_level == 'lots' and pocket_here:
            towers = capturable_sites.pass_towers(
                m, t, pocket_here, accept, avoid=lair_points + [(x, y) for _, x, y, *_ in placed_sites])
            placed_sites = placed_sites + towers
            doors = len(pocket_here.get('passes_at') or ())
            if len(towers) < doors:
                warnings.append(f"Only {len(towers)} of the {doors} passes to the smaller side's ground had room for a "
                                'ruined tower beside it.')
            capturable_sites.pass_barricades(m, t, pocket_here, seed)    # (round 2: cover beside each pass)
        each = 1 if help_level == 'some' else 2
        given = capturable_sites.side_outposts(
            m, t, starts, small, each, width, height, border, accept,
            avoid=lair_points + [(x, y) for _, x, y, *_ in placed_sites], seed=seed + 6980, rough=ROUGH)
        placed_sites = placed_sites + given
        if len(given) < each * len(small):
            warnings.append(f"Placed {len(given)} of the smaller side's {each * len(small)} extra Outposts - there was no more "
                            f'open ground on its side. A larger map size makes room.')
    if below and getattr(t, 'expansion', None):
        # An expansion cavern with nothing in it gets an Outpost to take (owner 2026-12-10: "more areas that players
        # and teams can 'conquest' and build in to make taking areas of the map valuable")
        placed_sites = placed_sites + capturable_sites.cavern_outposts(
            m, t, t.expansion, width, height, border, accept,
            held=lair_points + [(x, y) for _, x, y, *_ in placed_sites], seed=seed + 6990,
            sides=None if sym['sites'] < MIRROR or (teams and len(set(teams)) > 1)
            else [k for k, size in enumerate(teams or [1] * player_count) for _ in range(size)])
    if not below and getattr(t, 'sea', None) is not None and t.sea.any():
        placed_sites = placed_sites + landmass.ensure_ports(m, t, starts, teams, placed_sites, farms, lair_points,
                                                            symmetric=copies_ok and sym['sites'] >= MIRROR, center=center,
                                                            start_angle=start_angle, even=sym['sites'] >= BALANCED)
    for kind, x, y, *_ in placed_lairs + placed_sites:
        if kind != 'ShipWright':          # a port stands at the waterline; levelling would fill the lake edge
            t.flatten_pad(x, y, 110, 210)
    t.regrade()
    # More markers, as the official maps give - outer expansion farms and packed home farms - on the ground
    # the lairs and sites left: the engine AI farms only on markers, so they are its economy's ceiling
    # (economy.plan_more). Planned after the sites so they never crowd one out.
    more = economy.plan_more(t, starts, center, symmetric and mirror >= .95 and exact_bases, seed, farms,
                             minimum=farm_min, avoid=[(x, y) for _, x, y, *_ in placed_lairs + placed_sites])
    if more:
        if below:
            economy.level_pads(t, more)   # (underground's hall floors: levelled as before; above, none is - they go
            t.regrade()                   # only where a farm already fits)
        farms = farms + more
    # Field farms all over the map where the ground already suits one - no pad levelled (economy.plan_field).
    field = economy.plan_field(t, starts, center, symmetric and mirror >= .95 and exact_bases, seed, farms,
                               avoid=[(x, y) for _, x, y, *_ in placed_lairs + placed_sites])
    farms = farms + field
    land_sites = sum(v for k, v in site_counts.items() if k != 'ShipWright') if site_counts_land is None \
        else site_counts_land
    land_placed = sum(1 for k, *_ in placed_sites if k != 'ShipWright')
    typed_land = any(not lairs.is_random(v) for k, v in (site_requests or {}).items() if k != 'ShipWright')
    if typed_land and land_placed < land_sites:
        warnings.append(f'Placed {land_placed} of {land_sites} capturable sites on land - there was no more open '
                        f'ground clear of the bases and lairs. A larger map size fits more.')
    # Only an explicit request warns: a random roll that finds too little
    # shore just places fewer ports.
    asked = (site_requests or {}).get('ShipWright')
    requested_ships = asked if isinstance(asked, int) else 0
    actual_ships = sum(1 for k, *_ in placed_sites if k == 'ShipWright')
    if requested_ships > actual_ships:
        warnings.append(f'Placed {actual_ships}/{requested_ships} ShipWright(s) - ports go only on lake shores, and '
                        f'this map has {"no lake" if not shore else "too little usable shore"}. Set Water to '
                        f'"Rivers and lakes" or Landform to "Basin" for a lake.')

    _progress(0.58, 'Building hamlets and ruins')
    # Settlements, camps, ruins, monuments, battlefields ------------------------------------
    objectives = [(x, y, lairs.GUARD_RANGE.get(k, 250.0)) for k, x, y, _ in placed_lairs]
    objectives += [(x, y, 190.0) for k, x, y, *_ in placed_sites]
    worn = [(x, y, 270.0) for x, y in starts] + [(x, y, 85.0) for _, x, y, *_ in placed_lairs + placed_sites]
    if not below:
        objectives += mountain_hold.circles(t)          # (no hamlet or ruin on its slopes; the woods come later)

    # The places the map is remembered by (signatures.py). By chance they take the room the villages and scenes leave;
    # asked for (More), they choose first: a full Moria map, 1.2% of it free by then, had none (settings check, 2026-12-25).
    def sign_places(shares, fields):
        from companion.generation import signatures
        return signatures.place(m, t, shares, objectives + [(x, y, 700.0) for x, y in starts], farms, seed,
                                amount=1.0 if options.settlements + options.ruins > 0 else 0.0,
                                want=options.signature, fields=fields)
    signs_first = options.signature == 'more' and not below
    signs = sign_places(features.plan_counts(profile.weights, 1.0)[1], None) if signs_first else []
    objectives += [(x, y, r + 20) for _, _, x, y, r in signs]
    if signs_first and not signs:
        warnings.append('No signature place found room on this map, though you asked for more of them. A larger map size '
                        'or fewer lairs and sites leaves more open ground.')
    hard, soft = vegetation.masks(t, farms, objectives, builds=True)
    field_mask = np.zeros(t.z.shape, bool)
    area_factor = (width * height) / (500.0 * 500.0)
    if below:
        shares = {r: w for r, w in profile.weights.items()}
        feature_report, anchors = {'realm': f'underground ({t.variant})'}, []
        places = []
    else:
        counts, shares = features.plan_counts(profile.weights, area_factor, options.settlements / 100.0,
                                              options.ruins / 100.0, random.Random(seed + 7))
        feature_report, anchors = features.build(m, t, shares, counts, hard.copy(), seed, field_mask, worn,
                                                 objectives, crowded=player_count >= 6)
        places = feature_report.pop('places', [])
        feature_report['planned'] = dict(counts)
        if any(special_report.values()):
            feature_report['special'] = special_report
        feature_report['islets'] = len(islets)
        feature_report['layout'] = layout_kind
        if team_layout:
            feature_report['team_layout'] = team_layout
        feature_report['frame'] = getattr(t, 'frame_kind', None)
        feature_report['barriers'] = len(layout_blocked) if options.rock != 'none' else 0
        # The central landmark is a monument: the Ruins slider at 0 means none.
        mark = features.landmark(m, t, shares, hard | field_mask, seed, objectives) if options.ruins > 0 else None
        feature_report['landmark'] = 1 if mark else 0
        if features.pass_ruins(m, t, shares, hard.copy(), seed):
            feature_report['pass_ruins'] = 1
        if mark:
            places.append(('monument', mark[1], mark[2]))
        # Scenes from the official and community maps (generation/scenes.py), set down whole where such a thing
        # would be; the Settlements and Ruins sliders scale them. Vegetation keeps clear of them.
        amount = (options.settlements + options.ruins) / 200.0
        if amount > 0:
            from companion.generation import scenes
            civil = sum(w * features._kit(r)['rates'].get('settlement', 0) for r, w in shares.items())
            placed_scenes, scene_report = scenes.place(m, t, shares, civil, hard | field_mask, seed, objectives,
                                                       places, starts, amount)
            objectives += [(x, y, r + 40) for _, x, y, r in placed_scenes]
            feature_report['scenes'] = scene_report

        if t.hold:
            feature_report['hold'] = sum(mountain_hold.furnish(m, t, seed).values())

        # (before the scenes' leftovers and the woods)
        if not signs_first:
            signs = sign_places(shares, field_mask)
            objectives += [(x, y, r + 20) for _, _, x, y, r in signs]
        t.signature_places = [(x, y, r) for _, _, x, y, r in signs]
        t.signature_places += [(x, y, 110.0) for k, x, y in places if k == 'monument']   # (a track ran through a ring of urns, g1348)
        if signs:
            feature_report['signature'] = [(name, words, round(x), round(y)) for name, words, x, y, _ in signs]

        # Landmarks (generation/landmarks.py): now and then a recognisable piece where the map has the spot for it -
        # the famous ones very rarely. Vegetation keeps clear of them.
        from companion.generation import landmarks
        marks = landmarks.place(m, t, shares, places, seed)
        objectives += [(x, y, 160) for _, _, x, y in marks]
        if marks:
            feature_report['landmarks'] = [(tpl, tier) for tpl, tier, _, _ in marks]

    if not below:
        # Stone bridges where a main route fords a river, in settled land, seated while the heights can
        # still change: level ends, deep water under the deck (underground.seat_bridges - ground under a
        # deck at its height made units stack and stall, owner's game 2026-11-29). Where the ford is wider
        # than the deck it still wades beside the bridge. A crossing that can't be seated - and its
        # mirrored copies - keeps its plain ford. Planned on the current water (refresh first, as before).
        t.refresh()
        _seat_surface_bridges(t, features.surface_bridges(t, shares, seed, center, len(starts)), center)
        # Ruined towers to garrison (towers.py, roadmap 0.9.9.4): by a crossing, a pass or on a rise over a route,
        # placed now the bridges stand (a bridgehead is one of their places) and before the woods grow round them.
        from companion.generation import towers
        placed_towers, tower_note = towers.place(
            m, t, starts, options.towers, sym['sites'] >= BALANCED, objectives, [(x, y) for x, y, _ in farms], seed,
            snowy=eco.snowline is not None, center=center)
        if placed_towers:
            placed_sites = placed_sites + [(k, x, y, near) for k, x, y, near, _ in placed_towers]
            objectives += [(x, y, 190.0) for _, x, y, _, _ in placed_towers]
            feature_report['towers'] = [(round(x), round(y), '+'.join(why)) for _, x, y, _, why in placed_towers]
        if tower_note:
            warnings.append(tower_note)

    _progress(0.68, 'Painting the ground and growing the woods')
    # Heights are final: refresh derived fields and write them ----------------------------------
    if options.rock == 'none' and not below:
        terrain.ease_impassable(t)       # (the steps since the build - pools, shores, pads - steepened some)
    if not below:
        # A farm site whose ground the later steps tilted (a hamlet's or scene's pad easing out beside it) - a core
        # site gets its footprint levelled again, any other is left out (economy.settle).
        farms, settled = economy.settle(t, farms, n_core)
        if any(settled.values()):
            feature_report['farms_settled'] = settled
    t.refresh()
    if eco.snowline is not None and not below:
        # The snow line stands above the map's own ground, not at one height for every map: the bases' level varies
        # by ~150, so snow had sheeted 39% of an Erebor map (EA's Erebor has none) and 7% of an Ettenmoors one
        # (EA's is mostly snow) - north review 2026-12-11.
        base = float(np.median([t.z[min(t.z.shape[0] - 1, max(0, int(round((sy - float(t.y[0, 0])) / terrain.CELL)))),
                                    min(t.z.shape[1] - 1, max(0, int(round((sx - float(t.x[0, 0])) / terrain.CELL))))]
                                for sx, sy in starts]))
        eco.snowline, eco.snow_base = base + eco.snowline, base
    blank.set_heights(m, np.clip(t.z, 0, 2559))
    blank.starts(m, starts)
    economy.place(m, farms)
    economy.place_gollum(m, economy.gollum_points(t, starts, center))
    lair_points = [(x, y) for _, x, y, _ in placed_lairs]
    if below:
        road_report = dict(road_segments=0, trail_segments=0, road=None)
        labels = texturing.paint(m, t, eco, None, worn, seed, labels=underground.paint_labels(t, eco, seed))
        veg = underground.decorate(m, t, objectives + [(x, y, 230.0) for x, y, _ in farms], seed)
        falls_made = underground.place_falls(m, t, seed)
        bridges_made = underground.place_bridges(m, t)
        feature_report.update(camp=veg.pop('camps', 0), ruin=veg.pop('ruins', 0), waterfalls=falls_made,
                              bridges=bridges_made,
                              monument=1 if veg.get('GreatHallColumns') else 0,
                              realm=f"underground ({t.variant}, {getattr(t, 'layout', 'great')}"
                                    + ''.join(f', {w}' for w in [underground.BASE_LAYOUT_WORDS.get(getattr(t, 'base_layout', None)),
                                                                 underground.LEVEL_WORDS.get(getattr(t, 'levels', None))] if w) + ')')
        veg.update(tree_buffer=0, shrub_buffer=0)
    else:
        road_report = features.roads_and_trails(m, t, shares, anchors, options.roads, seed)
        if getattr(t, 'bridge_objects', None):                 # seated above (_seat_surface_bridges)
            feature_report['bridges'] = underground.place_bridges(m, t)
        # Textures and vegetation
        hard, soft = vegetation.masks(t, farms, objectives)
        if t.hold:
            hard, soft = hard | t.hold['inside'], soft | t.hold['inside']      # nothing grows on its stone floors
        hard |= field_mask | (t.track > .5)
        soft |= field_mask
        forest = vegetation.forest_field(t, eco, hard, seed)
        labels = texturing.paint(m, t, eco, forest, worn, seed, field_mask=field_mask)
        from companion.generation import scenes as _scenes
        veg = vegetation.populate(m, t, eco, forest, hard, soft, lair_points, seed, dark=_scenes.darkness(shares))

    # Where the computer players may build new fortresses: markers only, after every other object.
    if options.ai_expansion and not below:
        from companion.generation import ai_hints
        passes = ((t.form or {}).get('pocket') or {}).get('passes_at') or ()
        feature_report['ai_expansion'] = len(ai_hints.place(m, t, starts, seed, passes=passes))

    _progress(0.88, 'Filling the air with birdsong')
    # Water, camera, map.ini ---------------------------------------------------------------------
    ini = ''
    if t.water_level is not None:
        from mapworkshop.mapkit.rivers import add_river, bank_width
        L = int(t.water_level)
        # Still water looks still (owner 2026-12-08: "lakes seem to have intense rivers or currents randomly in
        # them"): the plane drifted with wtr_Riv03, a river's water (wind .02); EA's lakes are Wtr_Moat (.01, 43
        # of their 64 maps' areas) or the near-still pond (.001). The sea keeps the moat's slow drift.
        sea = getattr(t, 'sea', None)
        has_sea = sea is not None and bool(np.asarray(sea).any())
        # Underground the game's own cave water: the pond's, mirroring a cave's dark roof, read as slabs of grey stone
        # (engine pictures, 2026-12-24); this one is a murky green
        # (but an ice cave's is clear: on blue stone the green lay like puddles of mud, g98 2026-12-25).
        from companion.generation import cave_looks
        still = cave_looks.WATER.get(getattr(t, 'cave_look', None), 'Wtr_MoatCave.W3D') if below else 'Wtr_Moat.W3D' if has_sea else 'wtr_Riv_pond.W3D'
        blank.water_plane(m, 'Water', L, uv_speed=.035, shader=still)
        if fall_areas:
            # the falls' streams and tarns: water areas of their own, at the lips' heights (falls.py)
            from mapworkshop.formats.water import standing_water
            main = blank.playable_extent(m.heightmap())
            rows = [dict(id=1, name='Water', layer='Water', uv_speed=.035, additive=0, bump_texture='WaterRippleBump.tga',
                         sky_texture='SkyEnv.tga', points=[(-300, -300), (main[0] + 300, -300), (main[0] + 300, main[1] + 300),
                                                           (-300, main[1] + 300)], water_height=L,
                         shader=still, depth_colors='LUTDepthTint.tga')]
            for k, (name, points, area_h) in enumerate(fall_areas):
                rows.append(dict(id=k + 2, name=name, layer='Water', uv_speed=.03, additive=0, bump_texture='WaterRippleBump.tga',
                                 sky_texture='SkyEnv.tga', points=[tuple(map(float, p)) for p in points], water_height=int(area_h),
                                 shader='wtr_Riv03.W3D', depth_colors='LUTDepthTint.tga'))
            m.chunk('StandingWaterAreas').data = standing_water(rows)
        # Let depth show: shallow fords and beaches stay see-through, water
        # turns opaque by ~12 deep (the blank map's 3 made a wadeable ford and
        # an impassable river look alike).
        from mapworkshop.formats import sections
        env = sections.read(m, 'EnvironmentData')
        env['water_max_alpha_depth'] = WATER_OPAQUE_DEPTH
        # ...and even deep water lets a little of its bed through, some waters clearer than others (EA: median .87, p10 .67)
        env['deep_water_alpha'] = round(random.Random(seed + 7741).uniform(*DEEP_WATER_ALPHA), 2)
        sections.write(m, 'EnvironmentData', env)

        def height_at(px, py):
            return float(t.z[t.cell(px, py)])
        for river in t.rivers:
            if river['kind'] == 'braided':
                continue          # its strands are carved channels under the water plane, no single strip
            for k, run in enumerate(_channel_runs(river['line'], height_at, L + 1)):
                try:
                    add_river(m, river['name'] + ('' if k == 0 else f'_{k + 1}'), run, bank_width(run, height_at, L + 1), L + 1)
                except ValueError:
                    pass
        for k, (line, width_, height_) in enumerate(fall_streams):
            try:
                add_river(m, f'Fall stream {k + 1}', [tuple(map(float, p)) for p in line], width_, height_)
            except ValueError:
                pass
        if surface_falls:
            feature_report['falls'] = falls_mod.place(m, t, surface_falls, seed)
        # The water mirrors the sky and the shores: at High graphics the game blends it up to 80% towards its reflection,
        # and with none it blends towards black - off from the first version until 2026-12-24 (owner: "the water look just
        # really plain"), with a sky set over every map for it to mirror. On in 30 of EA's 32 multiplayer maps with water.
        ini += f'WaterTransparency\n  ReflectionPlaneZ = {L}\n  ReflectionOn = Yes\nEnd\n'
    camera = float(options.camera_height or auto_camera(width, height))
    blank.set_world(m, cameraMaxHeight=camera)
    if below:
        low, high = underground.camera_ground(getattr(t, 'top_lift', 0.0))
        blank.set_world(m, cameraGroundMinHeight=low, cameraGroundMaxHeight=high)
        ini += underground.lighting(m, getattr(t, 'delving', None), getattr(t, 'cave_look', None))
        if options.cave_rules:
            from companion.generation import cave_rules
            ini += cave_rules.text()       # the map's own map.ini: nothing outside this map changes
        underground.add_cave_sky(m, t)
        ambience.cave_bed(m, t, 'AmbStream_MoriaWaterChamber' if t.variant == 'lake' else 'AmbStream_MinesOfMoria')
        mood = 'underground'
    else:
        white = [i for i, name in enumerate(eco.textures) if 'snow' in (name or '').lower()]
        mood = atmosphere.choose(profile.weights, options.atmosphere, seed,
                                 snowy=bool(white) and float(np.isin(labels, white).mean()) >= atmosphere.SNOWY)
        ini += atmosphere.apply(m, t, mood)
        veg['ambience'] = ambience.populate(m, t, profile.weights, forest, places, mood, seed)
    atmosphere.full_light(m)
    # Nothing snow-capped stands where the ground has no snow (asset_rules.SNOW_TWINS): after every placer, scenes included.
    from companion.biomes import asset_rules
    from companion.generation import finish
    objs = m.objects()                    # read once for both (roadmap P1.C2)
    feature_report['thawed'] = asset_rules.thaw(m, t, labels, eco.textures, seed, weather=mood, objs=objs)
    feature_report['frosted'] = asset_rules.frost(t, labels, eco.textures, objs)
    feature_report['stone_matched'] = 0 if below else asset_rules.match_cliff(
        t, labels, eco.textures, eco.textures[eco.role_index['cliff']], objs, finish.WILD_ROCKS.match)
    if feature_report['thawed'] or feature_report['frosted'] or feature_report['stone_matched']:
        m.set_objects(objs)
        objs = m.objects()                # as written (a swapped twin's scale as the map stores it)
    # Every rock settled on the final ground (finish.seat_rocks): sunk, turned or moved where an edge would hang.
    objs, feature_report['paths_cleared'] = finish.clear_paths(t, objs)
    feature_report['flags_turned'] = finish.open_flags(t, objs, starts)
    feature_report['rocks_seated'] = finish.seat_rocks(
        m, t, objs, dirty=bool(feature_report['paths_cleared'] or feature_report['flags_turned']))
    feature_report['atmosphere'] = mood
    feature_report['landform'] = 'underground' if below else t.form['form']
    if not below and t.form.get('spot'):
        feature_report['landform_spot'] = t.form['spot']      # a pair on the flanks or forward
    if not below and t.form.get('extras'):
        feature_report['extras'] = [e['form'] for e in t.form['extras']]     # extra main features (landforms.extras)
    feature_report['waterform'] = 'cave' if below else waterform
    feature_report['farm_min'] = farm_min
    feature_report['island_outposts'] = island_outposts
    pocket_info = None if below else (t.form or {}).get('pocket')
    feature_report['pocket'] = pocket_info['passes'] if pocket_info else 0
    feature_report['landmass'] = 'continent' if below else t.form.get('landmass', {}).get('kind', 'continent')
    feature_report['rock'] = 'cavern walls' if below else t.form.get('massif', {}).get('kind', 'none')
    feature_report['set_pieces'] = 0 if below else len(t.form.get('pieces', [])) + (1 if t.form.get('hero') else 0)

    _progress(0.93, 'Checking every base can reach the others')
    # Playability checks ----------------------------------------------------------------------------
    checks, score = _checks(m, t, starts, farms, teams, player_count, warnings,
                            balanced=min(sym['terrain'], sym['bases']) >= BALANCED,
                            ports=[(x, y) for k, x, y, *_ in placed_sites if k == 'ShipWright'])
    # Each base's core farm sites (its own, within CORE_FARMS of the fortress): the land comes first and the
    # farms fit round it (owner 2026-12-11: "keep measuring the core farms for each fortress base for fairness"),
    # so on the fair settings an uneven count counts against the map and the better attempt is kept.
    core = [sum(1 for x, y, s in farms if s == i and math.dist((x, y), starts[i]) < CORE_FARMS)
            for i in range(len(starts))]
    checks['core_farms'] = core
    if len(core) > 1 and min(sym['terrain'], sym['bases']) >= BALANCED and max(core) - min(core) > CORE_FARM_GAP:
        score += .1 * (max(core) - min(core) - CORE_FARM_GAP)
    checks['flow'] = dict(kind=flow_kind, front=(getattr(t, 'form', None) or {}).get('front'))
    try:
        checks['flow'].update(flow.route_plan(t, starts, teams, flow_kind,
                                              keep_cut=bool(os.environ.get('BFME2_FLOW_OVERLAY')),
                                              ports=[(x, y) for k, x, y, *_ in placed_sites if k == 'ShipWright']))
    except Exception as e:          # a measurement must never cost the player a map
        checks['flow']['error'] = f'{type(e).__name__}: {e}'
    # A 1v1 with a very narrow front between the two is a meat grinder (owner: 1v1s 'almost never'; R4): the
    # designed 1v1s' narrowest front runs ~1,700-2,200, ours ~2,350 but with a tail under 1,000 (bays, braided
    # rivers, basin pools - local/scratch/front_cmp.py). Such a map counts a fault, so it is made again and the
    # more open attempt kept.
    one_v_one = player_count == 2 and (not teams or list(teams) == [1, 1])
    land_pairs = [pr for pr in checks['flow'].get('pairs') or () if not pr.get('sea') and pr.get('frontage')]
    if one_v_one and not below and land_pairs:
        narrow = min(pr['frontage'] for pr in land_pairs)
        if narrow < NARROW_1V1:
            score += .3 + .7 * (1 - narrow / NARROW_1V1)
            checks['flow']['narrow_front'] = round(narrow)
    # Two enemies who meet through one way only (flowmeasure.single_way, "Flow is critical"): a fault on any map, above
    # ground or below, so it is tried again and the try with the fewest kept. About 3 maps in 100, half of them
    # underground (stress test, 2026-12-24); until then it was measured here and never acted on.
    # (A lone player's pocket keeps its one wide door, by design - terrain._second_ways has the same rule: counted, a
    # 5 v 1 failed all five tries on what each was built to have, 2026-12-25.)
    from companion.generation import flowmeasure
    team = () if below else ((t.form or {}).get('pocket') or {}).get('team') or ()
    lone = set(team) if len(team) == 1 else set()
    if below:
        from companion.generation import delve_plan
        lone = delve_plan.lone_bases(teams)
    single = sum(flowmeasure.single_way(pr) and not (set(pr.get('pair') or ()) & lone) for pr in checks['flow'].get('pairs') or ())
    if single:
        score += .2 * min(single, 4)
        checks['flow']['single_ways'] = single

    image = schematic.render_with_selection(drawn_polygon, profile)
    kind_of_route = 'road' if road_report.get('road_segments') else ('trail' if road_report.get('trail_segments') else None)
    drawn_roads = t.corridors if getattr(t, 'road_lines', None) is None else t.road_lines   # features.roads_and_trails
    preview_image = preview_module.render(t, eco.textures, labels, m.objects(), routes=drawn_roads,
                                          route_kind=None if below else kind_of_route,
                                          bridges=getattr(t, 'bridges', ()))
    if os.environ.get('BFME2_FLOW_OVERLAY'):           # development: the route plan's cuts on the preview
        flow.draw_overlay(preview_image, checks['flow'].get('pairs') or (), width * 10.0)
        for p in checks['flow'].get('pairs') or ():
            p.pop('cut', None)
    minimap_image = minimap_module.render(t, forest=None if below else forest)
    result = GenerationResult(
        title=title, map=m, profile=profile, starts=starts, lair_counts=lair_counts, placed_lairs=placed_lairs,
        lair_fairness=lair_fairness, site_counts=site_counts, placed_sites=placed_sites, site_fairness=site_fairness,
        placed_rivers=t.rivers, farms=farms, features=feature_report, roads=road_report, vegetation=veg,
        schematic_image=image, preview_image=preview_image, minimap_image=minimap_image, seed=seed, ini=ini, checks=checks, warnings=warnings,
        lakes=list(getattr(t, 'lakes', []) or []), places=list(places), fords=list(getattr(t, 'fords', []) or []),
        extent=(width * 10.0, height * 10.0))
    try:
        from companion.generation import describe
        result.facts = describe.facts(t, result, teams=teams, forest=None if below else forest, below=below)
    except Exception:               # words must never cost the player a map: the plain title and line stay
        if os.environ.get('BFME2_DEBUG'):
            raise
    return result, score


def _stock_sides(m):
    """Make the map's player sides match the stock maps'. The toolkit's blank
    document gives SkirmishMen the faction FactionTutorial (every stock and
    community map uses FactionMen) - the tutorial faction is the one built
    to show the map, so a Men player could see every enemy base's
    foundations through the fog. PlyrNeutral is flagged human, as on the
    stock maps."""
    from mapworkshop.formats import sections
    value = sections.read(m, 'SidesList')
    for player in value['players']:
        props = player['properties']
        name = next((v for k, _, v in props if k == 'playerName'), '')
        fixed = []
        for k, kind, v in props:
            if name == 'SkirmishMen' and k == 'playerFaction':
                v = 'FactionMen'
            if name == 'PlyrNeutral' and k == 'playerIsHuman':
                v = 1
            fixed.append((k, kind, v))
        player['properties'] = fixed
    sections.write(m, 'SidesList', value)


def map_shape(options, seed, fold, below, width_given, mirror, ring=0):
    """(aspect, wide): how much longer than broad the map is (1 = square) and
    whether its long side runs east-west. Drawn from its own dice (seed +
    2300), so the square maps are exactly as before. Taken only where a
    rectangle stays fair and open (measured on the golden set and the hard
    cases, 2026-11-28): two-sided games (a 1v1, or two equal teams) - the
    half-turn that matches the two sides fits any rectangle - and free-for-
    alls of 3-5 below the fold (`ring` = the free-for-all's player count),
    their ring of bases an oval. A mirrored ring stays square (a turned copy
    of a share wouldn't fit), and so do 6-8 player rings (the short side
    squeezed neighbours into one narrow way: mixed maps became meat
    grinders) and uneven teams (the lone side's share grew lopsided).
    Underground stays square too."""
    two_sided = fold == 2
    small_ring = 3 <= ring <= 5 and mirror < terrain.FOLD
    # 6-8 below Mirror too since 0.9.9.2 (fewer rings): their bases needn't stand on a ring now - a free layout, grid,
    # dice or rows fits a rectangle, and a rectangle never draws the ring for 6 or more (layouts.choose)
    big_free = ring >= 6 and mirror < terrain.FOLD
    if options.shape != 'auto' or width_given or below or not (two_sided or small_ring or big_free):
        return 1.0, True
    r = random.Random(seed + 2300)
    take, aspect, wide = r.random(), r.uniform(*ASPECT), r.random() < .5
    return (aspect, wide) if take < SHAPE_SHARE else (1.0, True)


def _long_axis_angle(drawn, wide, ex, ey, exact):
    """The line between the two sides on a rectangle: along its long side,
    pointing either way (from the drawn angle). Exactly along it on a
    mirrored map - so the halves are true mirror images - else leaning by up
    to most of the way to the corners."""
    axis = 0.0 if wide else math.pi / 2
    if math.cos(drawn - axis) < 0:
        axis += math.pi
    if exact:
        return axis
    corner = math.atan2(min(ex, ey), max(ex, ey))
    lean = math.remainder(drawn - axis, math.pi / 2) / (math.pi / 4)      # -1..1
    return axis + lean * corner * .8


def _is_underground(profile, options, seed):
    if options.realm in ('surface', 'underground'):
        return options.realm == 'underground'
    # Auto stays on the surface when the player asked for something only the surface has: a delving has no
    # landmass, landform or surface water, so going below would quietly drop the choice.
    if any(v not in ('auto', None) for v in (getattr(options, 'landmass', 'auto'), getattr(options, 'landform', 'auto'),
                                             getattr(options, 'water', 'auto'))):
        return False
    # Auto: the delvings lie under the mountains - likeliest under Moria and Erebor.
    chance = geo_odds.underground_chance(profile.origin, profile.weights)
    return odds.chance('underground', chance, random.Random(seed + 1200))


def _origin_text(profile):
    top = sorted(profile.weights.items(), key=lambda kv: -kv[1])[:2]
    from companion.biomes.library import load_regions
    regions = load_regions()
    names = [regions[r].display if r in regions else 'the wilds' for r, _ in top]
    return ' and '.join(names)


def _seat_surface_bridges(t, planned, center):
    """Seat the planned surface bridges that can stand (underground.check_bridges, seat_bridges) in t.z;
    sets t.bridge_objects, t.bridges (ramp end to ramp end) and t.deck. When one can't be, its mirrored
    copies (same distance from the middle, same span) go too, and those crossings keep their fords."""
    t.bridge_objects, t.bridges = [], []
    if not planned or t.water_level is None:
        return

    def key(ab):
        (a, b) = ab
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        return round(math.dist(mid, center) / 60), round(math.dist(a, b) / 30)
    kept, dropped = underground.check_bridges(t.z, planned, t.water, t.border)
    level = ~t.water if getattr(t, 'rock', None) is None else ~t.water & ~t.rock
    for _ in range(3):
        gone = {key(ab) for ab in dropped}
        kept = [ab for ab in kept if key(ab) not in gone]
        if not kept:
            return
        z, deck, placed, _ = underground.seat_bridges(t.z, t.x, t.y, kept, t.water, level, t.water_level - 8.0,
                                                      t.border, below=False)
        seated = {o[7] for o in placed}
        missing = [ab for ab in kept if ab not in seated]
        if not missing:
            t.z, t.deck, t.bridge_objects = z, deck, placed
            t.bridges = [o[6] for o in placed]
            return
        dropped += missing


def _checks(m, t, starts, farms, teams, player_count, warnings, balanced=True, ports=()):
    """Reachability (every start to every other, and to its farm sites) and
    territory balance. Returns (report, badness) - badness 0 is a clean map."""
    badness = 0.0
    report = {}
    walk = texturing.army_ground(t)
    from companion.generation.fastflood import flood
    reached = flood(walk, [t.cell(*starts[0])])
    connected = all(reached[t.cell(x, y)] for x, y in starts)
    report['starts_connected'] = connected
    land_kind = (getattr(t, 'form', None) or {}).get('landmass', {}).get('kind')
    by_sea = land_kind == 'islands'
    if not connected and land_kind in ('island_chain', 'island_realm'):
        # Any island map may leave sides apart by land, so long as every base
        # can walk to a port of its own to build transport ships (owner's rule).
        def has_port(x, y):
            land = reached if reached[t.cell(x, y)] else flood(walk, [t.cell(x, y)])
            land = texturing._around(land, 3) > 0                    # (a port's middle may lie beside a steep bank)
            return any(land[t.cell(px, py)] and math.dist((px, py), (x, y)) < 2600 for px, py in ports)
        by_sea = all(has_port(x, y) for x, y in starts)
    report['by_sea'] = by_sea
    if by_sea:
        # Islands are meant to be apart: armies cross by ship from the ports.
        if not connected:
            warnings.append('Some sides are apart by sea: armies cross only by ship, from the port each side has. '
                            'The computer players rarely do - this suits games between people.')
    elif not connected:
        badness += 10
        warnings.append('Some bases cannot reach each other over land - regenerate with another seed.')
    own = {}
    for i, (x, y) in enumerate(starts):
        own[i] = reached if reached[t.cell(x, y)] else flood(walk, [t.cell(x, y)])
    unreachable = sum(1 for x, y, s in farms if not own[s][t.cell(x, y)])
    report['farm_sites'] = len(farms)
    report['farm_sites_unreachable'] = unreachable
    if unreachable:
        badness += unreachable
    from companion import buildable as build_rule
    bad = (t.slope >= texturing.IMPASSABLE_SLOPE) | t.water
    if getattr(t, 'rock', None) is not None:
        bad = bad | t.rock
    buildable = build_rule.share_near(t.z, bad, starts, border=t.border)
    report['start_buildable'] = round(min(buildable), 3)
    if min(buildable) < BUILD_NEAR:
        badness += 2
        warnings.append(f'Only {round(min(buildable) * 100)}% of the ground near one base is buildable.')
    even_teams = bool(teams) and len(teams) > 1 and len(set(teams)) == 1
    # Three or more sides of uneven size (2v2v3, 2v3v3 - roadmap 0.9.8-3): each side's land by its head count; a
    # pair team got .51-.88 of its share and nothing retried it (local/scratch/threeside.py, territory_view.py)
    per_head = bool(teams) and len(teams) >= 3 and len(set(teams)) > 1
    if (not teams or even_teams or per_head) and player_count > 1:
        try:
            # Judged by what the land earns, not how much of it there is (fairness.py; owner 2026-12-25: "our balance
            # metrics do more than just measure farm count and landmass"): the opening's farms, and the whole game's.
            from companion.generation import fairness
            worth = fairness.bases(m, starts, [k for k, size in enumerate(teams) for _ in range(size)] if teams else None)
            shares = [w['land'] for w in worth]
            if even_teams:
                # Teams are consecutive blocks of starts: each team's share against an equal one.
                k = teams[0]
                shares = [sum(shares[t * k:(t + 1) * k]) for t in range(len(teams))]
            ideal = 1.0 / len(shares)
            report['territory_spread'] = round(max(abs(s - ideal) for s in shares) / ideal, 3)   # shown, not judged
            report['rush_distance'] = [w['nearest'] for w in worth]
            report['income'] = worth
            sides_worth = [fairness.by_side(worth, teams, key) for key in ('opening', 'whole')]
            if per_head:
                # Only a side well short of its land counts (owner 2026-12-02: 'it's not all about territory ...
                # having choke points is worth a lot'): a smaller but defensible share can play as well; under
                # ~70% of the per-head share is a fault, scaled so it is retried like any other.
                short = max(1 - min(v) / max(1e-6, sum(v) / len(v)) for v in sides_worth)
                spread = max(0.0, short - .30) / .30 * (BALANCED_TOLERANCE + .01) + (BALANCED_TOLERANCE if short > .30 else 0.0)
            else:
                spread = max(fairness.spread(v) for v in sides_worth)
            report['income_spread'] = round(spread, 3)
            # An uneven share is only a fault when a balanced map was asked for:
            # low terrain or fortress symmetry is meant to be uneven. Balanced maps
            # no longer copy the land between shares, so the bar is tighter: a
            # lopsided one is made again (generate keeps the best of its tries).
            if balanced and spread > BALANCED_TOLERANCE:
                badness += spread
            if spread > TERRITORY_IMBALANCE_TOLERANCE and balanced:
                warnings.append(f'The land around some bases earns up to {round(spread * 100)}% more or less than '
                                f'the average.')
        except Exception:
            pass
    return report, badness


def save(result: GenerationResult, store_dir: Path) -> Path:
    """Write the .map, map.ini, minimap, origin and preview images into a
    scratch project folder (bridge.build.install() copies it to Maps)."""
    save_pictures(result, store_dir)
    return save_map(result, store_dir)


def save_pictures(result: GenerationResult, store_dir: Path):
    """The pictures the result page shows (quick)."""
    out_dir = Path(store_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result.minimap_image.save(out_dir / 'minimap.png')
    result.schematic_image.convert('RGB').save(out_dir / 'origin.jpg', quality=85)
    result.preview_image.convert('RGB').save(out_dir / 'preview.png')


def save_map(result: GenerationResult, store_dir: Path, pack=None) -> Path:
    """The game's files: the .map (RefPack-compressed - ~10 s of pure
    Python for a big map), map.ini and the minimap TGAs."""
    from companion.bridge import build
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    out_dir = Path(store_dir)
    map_file = build.write_map(result.map, out_dir, native_name, result.title, ini=result.ini, pack=pack)
    build.write_minimap(out_dir, native_name, result.minimap_image, picture=result.preview_image)
    return map_file
