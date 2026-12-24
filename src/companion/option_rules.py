"""Canonical War Table option realm scopes, cross-option bindings, and
generator contract metadata.

GENERATOR-BINDING-SYNC:
This module is the single source of truth linking the generator's real option
constraints (pipeline.py, landforms.py, landmass.py, terrain.py, underground.py)
to the War Table GUI. Whenever generator options, realm support, or cross-option
clashes change, run:

    python tools/test_option_sync.py

That script inspects live generator constants, pipeline.Options fields,
underground.build parameters, app.GenerateRequest literals, and index.html to
flag any drift immediately so the GUI badges and forced bindings stay truthful.
"""
from companion.generation import capturable_sites, lairs, landforms, landmass, pipeline

# Fields on pipeline.Options that are intentionally internal (not exposed in the GUI yet).
# GENERATOR-BINDING-SYNC: If a field moves into the GUI, move it into OPTION_SCOPES below.
INTERNAL_OPTIONS = frozenset({'flow', 'shape'})

# Options wired ahead in the GUI for an incoming generator branch (empty when fully synced with main).
FORWARD_COMPAT_OPTIONS = frozenset()

# Map each user-facing War Table option to its real realm scope:
#   'surface'     -> only applies outdoors (selecting forces Realm -> Surface)
#   'underground' -> only applies in Moria-style delvings (selecting forces Realm -> Underground)
#   'both'        -> applies in both Surface and Underground realms
# GENERATOR-BINDING-SYNC: Verified against pipeline._attempt, pipeline._is_underground,
# terrain.build, and underground.build.
OPTION_SCOPES = {
    # Terrain tab
    'landform': {
        'scope': 'surface',
        'label': 'Landform',
        'reason': 'Underground halls are carved from solid rock and do not use surface landforms.',
    },
    'rock': {
        'scope': 'surface',
        'label': 'Impassable rock',
        'reason': 'Underground halls already use solid cavern rock walls.',
    },
    'relief': {
        'scope': 'surface',
        'label': 'Relief',
        'reason': 'Underground halls have flat cavern floors with carved wall drops.',
    },
    'forest': {
        'scope': 'surface',
        'label': 'Forest cover',
        'reason': 'Surface woods and trees only grow outdoors.',
    },
    # Water & Sea tab
    'landmass': {
        'scope': 'surface',
        'label': 'Land and sea',
        'reason': 'Underground realms have no coastlines, islands, or open seas.',
    },
    'water': {
        'scope': 'surface',
        'label': 'Water character',
        'reason': 'Rivers, streams, lakes, and marshes are surface features (use Caverns -> Underground lake below ground).',
    },
    'map_size': {
        'scope': 'both',
        'label': 'Map size',
        'reason': 'Applies to both Surface and Underground maps (Auto sizes by playable dry land per player and adds room for water or cavern walls).',
    },
    # World & Sky tab
    'realm': {
        'scope': 'both',
        'label': 'Realm',
        'reason': 'Chooses Surface, Underground halls, or Auto (region-based).',
    },
    'cave': {
        'scope': 'underground',
        'label': 'Caverns',
        'reason': 'Chasms, Underground lake, and Halls only apply to Underground halls.',
    },
    'cave_rules': {
        'scope': 'underground',
        'label': 'Cave rules',
        'reason': 'Underground only: siege needs a clear shot and unit sight shrinks in narrow tunnels (written into map.ini).',
    },
    'atmosphere': {
        'scope': 'surface',
        'label': 'Atmosphere',
        'reason': 'Underground realms use fixed cavern lighting and cave sky.',
    },
    'roads': {
        'scope': 'surface',
        'label': 'Roads',
        'reason': 'Surface roads and footpaths do not spawn in underground tunnels.',
    },
    'signature': {
        'scope': 'surface',
        'label': 'Signature places',
        'reason': 'Signature places and mountain holds are surface features (delvings have remarkable rooms of their own).',
    },
    'settlements': {
        'scope': 'surface',
        'label': 'Settlements',
        'reason': 'Surface hamlets and camps do not spawn underground.',
    },
    'ruins': {
        'scope': 'surface',
        'label': 'Ruins & lore',
        'reason': 'Surface ruins and landmarks do not spawn underground (delvings build their own dwarven ruins).',
    },
    # Symmetry & Feel tab
    'base_layout': {
        'scope': 'surface',
        'label': 'Base layout',
        'reason': 'Surface only: FFA patterns (Ring, Free, Grid, Dice, Rows) and Team patterns (Arcs, Front lines, Staggered, Corner camps, Team camps, Mixed, Crossed); underground delvings lay out halls their own way.',
    },
    'look': {
        'scope': 'surface',
        'label': 'Mirrored look',
        'reason': 'Mirrored vs Varied dressing applies to surface maps at Terrain symmetry 85+ with even shares.',
    },
    'geography': {
        'scope': 'both',
        'label': 'Geography fidelity',
        'reason': 'Guides regional leanings on Surface and Auto underground chance under mountains.',
    },
    # Objectives & Seed tab
    'farm_min': {
        'scope': 'both',
        'label': 'Farm sites / base',
        'reason': 'Applies to both Surface and Underground fortresses.',
    },
    'ai_expansion': {
        'scope': 'surface',
        'label': 'AI fortresses',
        'reason': 'AI expansion fortress markers are placed on surface maps only.',
    },
    'max_lairs': {
        'scope': 'both',
        'label': 'Max lairs',
        'reason': 'Caps Auto creep lair counts in both Surface and Underground maps.',
    },
    'nests': {
        'scope': 'both',
        'label': 'Lair nests',
        'reason': 'Applies in both Surface and Underground maps.',
    },
    'max_nests': {
        'scope': 'both',
        'label': 'Max nests',
        'reason': 'Applies in both Surface and Underground maps.',
    },
    'towers': {
        'scope': 'surface',
        'label': 'Garrison towers',
        'reason': 'Surface only: neutral ruined watchtowers placed by bridges, fords, passes, and rises.',
    },
    'camera_height': {
        'scope': 'both',
        'label': 'Camera height',
        'reason': 'Applies to both Surface and Underground maps.',
    },
    'underdog': {
        'scope': 'both',
        'label': 'Help for smaller side',
        'reason': 'Bonus outposts apply in both realms; fortified mountain pocket and pass towers are Surface only.',
    },
}

# Per-site realm nuances (pipeline.py:756-776)
SITE_SCOPES = {
    'Outpost': {'scope': 'both', 'note': 'Available on Surface and Underground maps.'},
    'Inn': {'scope': 'both', 'note': 'Both realms (Auto skips Inns underground unless you enter an explicit count).'},
    'SignalFire': {'scope': 'both', 'note': 'Available on Surface and Underground maps.'},
    'ShipWright': {'scope': 'surface', 'note': 'Surface only — requires a lake or sea shore.'},
}

# Cross-option clash & threshold constants read directly from the generator.
# GENERATOR-BINDING-SYNC: Checked by tools/test_option_sync.py.
GREAT_LAKE_CLASH = tuple(landmass.GREAT_LAKE_CLASH)         # ('isthmus', 'bay', 'islands', 'island_chain')
INLAND_SEA_WATER_CLASH = ('lake', 'lakes')                  # landmass.py:79-82
SEA_LANDMASSES = ('island_realm', 'inland_sea', 'islands', 'island_chain', 'coast', 'isthmus', 'bay')
WATER_FOR_PORTS = ('lakes', 'lake')                         # pipeline.py:754-766
MIRROR_LOOK_MIN_TERRAIN = 85                                # terrain.py:520 (FOLD threshold)
MIRROR_LOOK_FORCE_TERRAIN = int(pipeline.MIRROR)            # 90 (Mirror match preset)
SIZE_CELLS = dict(pipeline.SIZE_CELLS)                      # small:400, medium:500, large:600, huge:720
MIN_CELLS_BASE = 260                                        # pipeline.py:392 least = 260 + 40 * player_count
MIN_CELLS_PER_PLAYER = 40

# Base layout sets read directly from pipeline.FFA_LAYOUTS / TEAM_LAYOUTS (0.9.9.2+).
# GENERATOR-BINDING-SYNC: Checked against app.GenerateRequest.base_layout and index.html.
FFA_BASE_LAYOUTS = tuple(pipeline.FFA_LAYOUTS.keys())
TEAM_BASE_LAYOUTS = tuple(pipeline.TEAM_LAYOUTS.keys())
ISLAND_TEAM_CLASH = ('islands', 'island_chain')
ROWS_LANDMASS_CLASH = ('coast', 'bay', 'isthmus', 'island_realm', 'inland_sea')  # pipeline.py:505

# Expected underground.build non-surface parameters (used by tools/test_option_sync.py to detect
# if a future generator change adds underground landform/water/landmass/atmosphere support!).
SURFACE_ONLY_PARAM_WATCHLIST = frozenset({
    'landform', 'landmass', 'water', 'waterform', 'river_choice',
    'rock', 'relief', 'relief_scale', 'atmosphere', 'roads', 'signature', 'forest',
})


def payload() -> dict:
    """JSON-serializable option scope & binding metadata served by GET /api/option-rules."""
    return {
        'scopes': OPTION_SCOPES,
        'sites': SITE_SCOPES,
        'lairs': list(lairs.LAIRS),
        'capturable_sites': list(capturable_sites.CAPTURABLE_TYPES),
        'landforms': list(landforms.FORMS),
        'landmasses': list(landmass.KINDS),
        'great_lake_clash': list(GREAT_LAKE_CLASH),
        'inland_sea_water_clash': list(INLAND_SEA_WATER_CLASH),
        'sea_landmasses': list(SEA_LANDMASSES),
        'water_for_ports': list(WATER_FOR_PORTS),
        'mirror_look_min_terrain': MIRROR_LOOK_MIN_TERRAIN,
        'mirror_look_force_terrain': MIRROR_LOOK_FORCE_TERRAIN,
        'size_cells': SIZE_CELLS,
        'min_cells_base': MIN_CELLS_BASE,
        'min_cells_per_player': MIN_CELLS_PER_PLAYER,
        'ffa_base_layouts': list(FFA_BASE_LAYOUTS),
        'team_base_layouts': list(TEAM_BASE_LAYOUTS),
        'island_team_clash': list(ISLAND_TEAM_CLASH),
        'rows_landmass_clash': list(ROWS_LANDMASS_CLASH),
    }
