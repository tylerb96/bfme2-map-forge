"""Terrain textures from the landscape itself, not one flat texture.

Each cell gets a palette role (biomes.ecology.TEXTURE_ROLES) from what is
there, in the same layered way the vendored Greywater Marches build paints
its ground: base grass broken into variants by large- and mid-scale noise;
lusher grass in damp hollows and near water; leaf litter under the canopy
(with a broken, noisy edge, not the canopy outline); bare dirt worn around
bases and sites and in occasional patches; worn tracks along the travel
corridors; rock on steep ground; cliff faces (with cliff UV mapping, so
steep texture doesn't smear); shore and riverbed at the water.
"""
import math
import random
import re

import numpy as np

from mapworkshop.mapkit.blank import set_materials, terrain_cell_sizes
from mapworkshop.mapkit.earth import fbm

from companion.generation.terrain import CELL, gaussian, smoothstep

CLIFF_SLOPE = .8
IMPASSABLE_SLOPE = .95
SNOW_SCRAP = 90        # snow with less white than this many cells in the 17 x 17 round it is not laid
SNOW_DEEP = 120.0     # this far above the snowline a broad rise lies white too, flat or not (below it only rims, peaks, slopes)


SHEER_FACE = 1.7     # steeper than this (60 degrees) a flat-laid ground is stretched to stripes
SCRAP = 16            # and so is a steep patch with fewer steep cells than this near it (of 81): it read as one pasted tile
LOW_BANK = 22.0      # a steep bank lower than this is a bank, not a cliff: bare cliff rock on a stream's edge a man could
                     # step up drew a bright line along the water (owner 2026-12-24: "why does the base look almost white?")


SNOWY_ROCK = re.compile(r'^(Rock|Stone)Caradhras', re.I)     # stone with snow lying on it


BANK_STEEP = .66      # a bank gentler than this, with no cliff within NEAR_CLIFF cells, keeps its turf
NEAR_CLIFF = 9


def _faces(z):
    """How steep each cell of ground is, by its own four corners. (The slope at a point is taken across it: on a sharp
    crest the two sides cancel and a sheer cell reads as flat.)"""
    out = np.zeros(z.shape)
    a, b, c, d = z[:-1, :-1], z[:-1, 1:], z[1:, :-1], z[1:, 1:]
    out[:-1, :-1] = np.hypot(np.maximum(np.abs(b - a), np.abs(d - c)), np.maximum(np.abs(c - a), np.abs(d - b))) / CELL
    return out


def _around(mask, cells=4):
    """How many cells of `mask` lie within `cells` of each cell, both ways."""
    n = np.pad(mask.astype(np.int32), cells + 1).cumsum(0).cumsum(1)
    k = 2 * cells + 1
    return (n[k:, k:] - n[:-k, k:] - n[k:, :-k] + n[:-k, :-k])[:mask.shape[0], :mask.shape[1]]


def army_ground(t):
    """The cells an army can cross, as the game counts them: shut are deep water, rock, ground too steep and every cell
    beside those two, and the border round the map. (A pass one cell wide, or the way round a wall's end through the
    border, joined two bases that no army could march between: g77, a duel - visual survey 2026-12-25.)"""
    shut = t.slope >= IMPASSABLE_SLOPE
    if getattr(t, 'rock', None) is not None:
        shut = shut | t.rock
    ground = (_around(shut, 1) == 0) & ~t.deep
    if getattr(t, 'deck', None) is not None:
        ground |= t.deck                    # crossed on the bridge (underground.seat_bridges)
    b = t.border
    inside = np.zeros_like(ground)
    inside[b:ground.shape[0] - b, b:ground.shape[1] - b] = True
    return ground & inside


def _relief(z, cells=4):
    """How far the ground rises within `cells` of each point."""
    hi, lo = z, z
    for axis in (0, 1):
        a, b = hi, lo
        for k in range(1, cells + 1):
            for s in (k, -k):
                a, b = np.maximum(a, np.roll(hi, s, axis)), np.minimum(b, np.roll(lo, s, axis))
        hi, lo = a, b
    return hi - lo


def _wear(labels, t, ri, px, py, radius, fine, mid, slope, seed):
    """Bare, trampled ground round a base, a site or a lair. Not a disc (eye review 2026-12-09: every base and lair
    stood on a round dirt patch, a stamp): each patch leans and stretches its own way (from where it is - no dice), its
    outline is warped broadly and it thins out in patches towards its edge. A base's is the widest and in every player's
    eye: bent that far it was a star or an arrowhead (visual survey, 2026-12-25), so it keeps nearer its shape, and its
    rim breaks up into flecks of earth in thin turf."""
    base = radius > 200
    (rs, cs), d = t.window(px, py, radius * 1.9)
    xs, ys = t.x[rs, cs], t.y[rs, cs]
    h = (math.sin(px * 12.9898 + py * 78.233) * 43758.5453) % 1.0
    ang, stretch = h * math.pi, 1.0 + .55 * ((h * 7.31) % 1.0)
    c, s_ = math.cos(ang), math.sin(ang)
    u = ((xs - px) * c + (ys - py) * s_) / stretch
    v = (-(xs - px) * s_ + (ys - py) * c) * stretch ** .5
    scale = max(60.0, radius * 1.3)
    wx = fbm(xs, ys, scale=scale, seed=seed + 41, octaves=2)
    wy = fbm(xs + 700, ys - 300, scale=scale, seed=seed + 42, octaves=2)
    bend = (.38 if base else .7) * radius
    dd = np.hypot(u + bend * wx, v + bend * wy) / radius
    f = fine[rs, cs]
    flat = slope[rs, cs] < .5
    sub = labels[rs, cs]
    if base:
        fleck = fbm(xs - 5000, ys, scale=46, seed=seed + 47, octaves=2) * smoothstep(.45, .85, dd)    # (its heart is whole)
        score = 1.0 - dd + .4 * f * smoothstep(.2, .7, dd) + .12 * mid[rs, cs]
        earth = (score + .7 * fleck > .3) & flat
        earth |= flat & (dd < 1.0) & (_around(earth, 2) >= 15)       # no holes in it, and no crumbs off it
        earth &= _around(earth, 2) >= 9
        sub[(score + .8 * fleck > .06) & ~earth & flat] = ri['grass_alt']
        sub[earth] = ri['dirt']
        return
    score = 1.0 - dd + .55 * f + .3 * mid[rs, cs]
    sub[(score > .25) & flat] = ri['dirt']
    sub[(score > 0) & (score <= .25) & (f > 0) & flat] = ri['grass_alt']


def _bare(x, y, mid, seed):
    """(bare, thin): where the turf has worn off by itself on open ground, and the thin turf round it. A few wide, ragged
    patches drawn out one way. It was wherever two smooth noises both peaked, and a peak is round: small smooth pale
    spots all over the open ground, like puddles (13 of 170 surveyed maps, 2026-12-24)."""
    a = .7 + seed % 3
    w = 240 * fbm(x - 900, y, scale=160, seed=seed + 44, octaves=2)
    u, v = x * math.cos(a) + y * math.sin(a) + w, -x * math.sin(a) + y * math.cos(a) + w
    s = fbm(u / 2.6, v, scale=170, seed=seed + 45, octaves=3) + .55 * mid + .22 * fbm(x, y - 7000, scale=42, seed=seed + 46, octaves=2)
    bare = s > .47
    bare &= _around(bare, 2) >= 15
    bare &= _around(bare, 4) >= 20
    return bare, (s > .3) & (_around(bare, 4) >= 10) & ~bare


GROUND_BEND = 420.0     # how far the ground's patches are bent (the noise swings about .2 either way)


def paint(m, t, eco, forest, worn_spots, seed, field_mask=None, labels=None):
    """forest: canopy density (0..1) from vegetation.forest_field.
    worn_spots: [(x, y, radius)] of bare, trampled ground (starts, sites, lairs)."""
    ri = eco.role_index
    x, y, z, slope = t.x, t.y, t.z, t.slope
    if labels is not None:            # a caller-supplied layout (underground realms)
        return _commit(m, t, eco, labels)
    # Plain noise keeps to its grid: patches of ground had straight sides and square corners, a dark diamond of stone on
    # a hillside (g612), grasses meeting along a ruler (g3089). Read at a wandering place, they are crooked (survey
    # 2026-12-25; the caves' floors the day before).
    x, y = (x + GROUND_BEND * fbm(x, y, scale=230, seed=seed + 984, octaves=3),
            y + GROUND_BEND * fbm(x, y, scale=230, seed=seed + 985, octaves=3))
    broad = fbm(x, y, scale=1000, seed=seed + 1, octaves=3)
    mid = fbm(x + 3000, y, scale=280, seed=seed + 2, octaves=3)
    fine = fbm(x, y + 3000, scale=85, seed=seed + 3, octaves=2)

    labels = np.full(z.shape, ri['grass'], dtype=np.int32)
    labels[broad + .45 * mid > .16] = ri['grass_alt']
    moist = np.exp(-t.water_dist / 450.0)
    hollow = np.clip(gaussian(z, 10) - z, -20, 20)
    labels[(.9 * moist + .035 * hollow + .45 * mid + .25 * fine) > .5] = ri['grass_lush']
    labels[(forest + .22 * fine + .12 * mid) > .45] = ri['litter']
    bare, thin = _bare(x, y, mid, seed)
    open_ = (slope < .3) & (forest < .2)
    labels[thin & open_] = ri['grass_alt']
    labels[bare & open_] = ri['dirt']

    for px, py, radius in worn_spots:
        _wear(labels, t, ri, px, py, radius, fine, mid, slope, seed)

    if field_mask is not None:
        labels[field_mask & (slope < .4)] = ri['field']

    # The painted path follows the drawn roads (features.roads_and_trails); t.track, which keeps
    # trees off every route, is the fallback (underground, no roads asked for).
    track = getattr(t, 'paint_track', None)
    track = track if track is not None else t.track if t.track is not None else np.zeros(z.shape)
    way = (track > .4 + .1 * fine) & (slope < .5)
    # ...as far as a base's own bare yard, not on across it (Rohan's dark track ended as a stub in every pale yard)
    if not getattr(t, 'below', False) and ri['dirt'] != ri['track']:
        yard = way & (gaussian((labels == ri['dirt']).astype(float), 4) > .3) & (t.start_dist < YARD_REACH)
        labels[yard] = ri['dirt']
        way &= ~yard
    # Its trodden verge, one cell wide along some stretches: taken from the path's own strength it was narrower than a
    # cell and broke into pale dots, beads along every road (seen close up, 2026-12-24).
    beside = np.zeros(way.shape, bool)
    for a, b in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        beside |= np.roll(way, (a, b), (0, 1))
    labels[beside & ~way & (mid > .08) & (slope < .5)] = ri['dirt']
    labels[way] = ri['track']

    # Bare rock belongs to a cliff: its foot, its shoulders. A low bank with no cliff near it is turf, with earth and a
    # little stone showing through; painted wholly in the cliff's rock it lay in the grass as a dark sausage or horseshoe
    # (Fornost and the Ettenmoors, seen on three of eight sheets 2026-12-24).
    bank = slope > .42 + .1 * fine
    lone = bank & (slope < BANK_STEEP) & (_around(slope > CLIFF_SLOPE, NEAR_CLIFF) < 8)
    labels[bank & ~lone] = ri['rock']
    bare = .7 * mid + .6 * fine + .8 * (slope - .5)
    labels[lone & (bare > .16)] = ri['dirt']
    labels[lone & (bare > .4)] = ri['rock']
    if eco.snowline is not None:
        # Snow lies on peaks and ridges (high AND standing above their
        # surroundings or steep), in broken patches - not as white sheets
        # over the flat top of the map's rim.
        # A raised table about as wide as the broad blur stands above it everywhere, so its whole flat top went
        # white - houses and farm sites on a snowfield on a warm map (combination sweep S6). Its rim's edge and a
        # peak's own top stand above the ground just round them (crest); the broad rise counts only well above
        # the line, where the high ground is snowbound anyway.
        prominence = z - gaussian(z, 18)
        crest = z - gaussian(z, 5)
        line = eco.snowline + 30 * mid
        peak = (slope > .2) | (crest > 2.5) | ((prominence > 6) & (z > line + SNOW_DEEP))
        white = (z > line) & (slope < .75) & peak & (mid > -.35)
        # ...and no lone white scraps on green ground (g3103; visual survey 2026-12-25)
        labels[white & (_around(white, 8) >= SNOW_SCRAP)] = ri['snow']

    if t.water_level is not None:
        labels[(t.water_dist < 24 + 16 * fine) & (slope < .65)] = ri['shore']
        labels[z < t.water_level - .4] = ri['bed']

    if getattr(t, 'rock', None) is not None and not getattr(t, 'below', False):
        sealed = getattr(t, 'sealed', None)     # (steep ground the height cap eased, kept impassable: drawn as it is)
        labels[t.rock if sealed is None else t.rock & ~sealed] = ri['rock']   # impassable rock (landforms.massifs): bare
        if eco.textures[ri['rock']].lower().find('dirt') >= 0:
            # Where a land's "rock" is earth, a hill's flat top was one bare brown slab on green country (the Shire, g2615,
            # 2026-12-26): turf grows on it in patches, and its rim stays bare
            top = t.rock & (_around(~t.rock, 2) == 0) & (slope < .35) & (mid + .5 * fine > -.12)
            if sealed is not None:
                top &= ~sealed
            labels[top] = np.where(broad[top] + .45 * mid[top] > .16, ri['grass_alt'], ri['grass'])
    labels[slope > CLIFF_SLOPE] = ri['cliff']
    steep = slope > CLIFF_SLOPE
    low = steep & ((_relief(z) < LOW_BANK) | (_around(steep) < SCRAP))
    if getattr(t, 'rock', None) is not None:
        low &= ~t.rock
    labels[low] = ri['rock']
    if eco.snowline is not None and SNOWY_ROCK.match(eco.textures[ri['rock']]):
        # Moria's rock has snow on it: down in the green valleys every low bank wore a white scrap (g1182, 2026-12-24)
        bare = (labels == ri['rock']) & (low | (z < eco.snowline - 40 + 25 * mid))
        if getattr(t, 'rock', None) is not None:
            bare &= ~t.rock
        labels[bare] = ri['dirt']
    palette, varied = _variants(eco, labels, x, y, seed)
    if palette[-1] == eco.textures[ri['cliff']]:
        # Only the cliff's own stone is wrapped round a face (the game maps one texture alone); its companions lie flat,
        # and on a sheer wall they smeared into a barcode with a ruler-straight seam beside it (2026-12-24)
        varied[_faces(z) > SHEER_FACE] = len(palette) - 1
    palette, varied = _marsh(t, eco, labels, palette, varied, x, y, seed)
    palette, varied = _snow_edge(t, eco, labels, palette, varied, x, y, seed)
    _commit(m, t, eco, varied, palette)
    return labels                     # by role: what the preview and minimap colour


# Texture variants, as EA's designers paint (owner 2026-11-30: "a lack of ground cover"; official maps use
# 14-26 ground textures in each habitat, forged ones used 3-7 - local/wip/DEEP_DIVE_AI_AND_CHARACTER.md).
# Each role's texture gets up to three companions of its own kind - the textures painted beside it on the
# official maps (biomes.texture_companions) - laid in natural patches over the role's ground.
ROLE_KINDS = dict(grass=('grass',), grass_alt=('grass',), grass_lush=('grass',), litter=('grass', 'dirt'),
                  dirt=('dirt',), shore=('dirt', 'sand'), rock=('rock',), snow=('snow',),
                  # Cliff faces too: one cliff texture on every face showed the same strip everywhere (owner
                  # 2026-12-11: "so repeated and not natural"). EA's mountain maps lay 17-28 textures on steep
                  # ground, the commonest on 27-64% of it, and map almost none (Grey Mountains, Ettenmoors,
                  # Blue Mountain; combtest/cliffmix.py). Its companions are laid as ground, unmapped, like EA's.
                  cliff=('cliff', 'rock'))
MAX_TEXTURES = 36      # official maps: median 31, up to 94
MAX_CELLS = 900        # texture cells (official: median 700, up to 1,500)
VARIANT_SHARE = .45    # of a role's ground, laid in its companions
YARD_REACH = 420.0     # a base's worn ground lies within this of it
ROCK_HUE = .22         # a cliff's or rock's companions are at most this far from its own colour (_hue)
SEAM_ODDS = .22        # ...but now and then a map's cliffs carry a seam of another colour, like an ore vein (owner
SEAM_SHARE = .13       # 2026-12-24, of orange rock in Gondor: "kinda cool like it was an ore deposit"): this much of them
SEAM_FORCE = [None]    # tests: True / False


def texture_kind(name):
    import re
    n = name.lower()
    for kind, pat in (('cliff', 'cliff'), ('snow', 'snow|ice'), ('sand', 'sand|beach|desert'),
                      ('rock', 'rock|stone|gravel|scree|pebble|boulder'), ('grass', 'grass|meadow|lawn|moss|flower'),
                      ('dirt', 'dirt|mud|soil|earth|ash|ground')):
        if re.search(pat, n):
            return kind
    return 'other'


def _hue(name):
    """A texture's colour apart from its brightness: how far red stands over green, and green over blue."""
    from companion.generation.preview import _texture_color
    r, g, b = _texture_color(name)
    lum = max(.299 * r + .587 * g + .114 * b, 1.0)
    return (r - g) / lum, (g - b) / lum


# Ground with one bold mark on its tile (a crater, a light tuft): over a wide patch the mark comes round every few steps
# like wallpaper - every Shire base stood on rows of DirtShire03's crater (visual survey, 2026-12-24). They are left out
# of the patchwork on level ground; a region whose own ground is one of them keeps it. Measured: the strongest mark,
# blurred to what a player's camera sees, 18 levels or more off the tile's own shade and over 1.6 times the ground's.
BOLD_MARKS = frozenset("""
    DirtCaradhras01 DirtCaradhras03 DirtCaradhras04 DirtCaradhras05 DirtDeadMarshes10 DirtHarlindon02
    DirtHarlindon06 DirtMirkWood04 DirtMirkWood06 DirtMirkWood07 DirtMordor07 DirtRhun09 DirtShire03
    GrassAmon_Hen04 GrassErebor03 GrassEregion06 GrassEttenmoors01 GrassEttenmoors02 GrassForlindon01 GrassForlindon03 GrassHarlindon04
    GrassIronHills03 GrassIronHills04 GrassIsengard06 GrassIsengard17 GrassMediumType47 GrassOldForest01
    GrassOldForest04 GrassOldForest05 GrassRivendell02 IthilienDirt10 IthilienDirt14 LothlorienGrass07a
    LothlorienGrass18 LothlorienGrass20 LothlorienGrass21 PelanorGrass06 RohanDirt02
""".split())


def _variants(eco, labels, x, y, seed):
    """(palette, labels) with each role's companions added; the cliff stays last (the game builds the
    cliff texture from it)."""
    from mapworkshop.assets.library import GameAssets
    from companion.biomes.texture_companions import COMPANIONS, LUMINANCE
    palette = list(eco.textures)
    ri = eco.role_index
    installed = GameAssets.shared().terrain_textures
    cliff_tex = palette[ri['cliff']] if ri['cliff'] == len(palette) - 1 else None
    body = [tex for tex in palette if tex != cliff_tex]
    sizes = dict(zip(palette, terrain_cell_sizes(palette)))
    cells = sum(sizes[tex] ** 2 for tex in palette)
    used = set(palette)
    plan = {}                                   # role index -> [(texture, weight)]
    seam = random.Random(seed + 5871).random() < SEAM_ODDS if SEAM_FORCE[0] is None else SEAM_FORCE[0]
    for role, kinds in ROLE_KINDS.items():
        k = ri.get(role)
        if k is None or not (labels == k).any():
            continue
        base = palette[k]
        lb = LUMINANCE.get(base)

        def close(tex):               # similar in brightness: a subtle patch, not a blotch
            lt = LUMINANCE.get(tex)
            if not (lb is None or lt is None or abs(lt - lb) <= max(10.0, .18 * lb)):
                return False
            # ...and on bare rock in colour: brightness alone laid orange and green rock in patches on Gondor's grey
            # cliffs (seen at a player's camera, 2026-12-24)
            return True

        def odd(tex):
            return role in ('cliff', 'rock') and math.dist(_hue(tex), _hue(base)) > ROCK_HUE
        options = sorted(((share, tex) for tex, share in COMPANIONS.get(base, {}).items()
                          if texture_kind(tex) in kinds and tex.lower() in installed and close(tex)
                          and (role in ('cliff', 'rock') or tex not in BOLD_MARKS or base in BOLD_MARKS)), reverse=True)
        if role not in ('cliff', 'rock') and any(tex not in BOLD_MARKS for _, tex in options):
            # (a region whose own ground is bold took bold companions too: Erebor's grass laid Forlindon's squiggle
            # over whole meadows, 2026-12-24 - now only where there is nothing plainer)
            options = [(share, tex) for share, tex in options if tex not in BOLD_MARKS]
        vein = next((tex for _, tex in options if odd(tex)), None) if role == 'cliff' and seam else None
        options = ([(0.0, vein)] if vein else []) + [(share, tex) for share, tex in options if not odd(tex)]
        picks = []
        for share, tex in options:
            if len(picks) >= 3 or len(body) + 1 + (1 if cliff_tex else 0) > MAX_TEXTURES:
                break
            size = sizes.get(tex) or terrain_cell_sizes([tex])[0]
            if tex not in used and cells + size * size > MAX_CELLS:
                continue
            if tex not in used:
                body.append(tex)
                used.add(tex)
                sizes[tex] = size
                cells += size * size
            picks.append((tex, share))
        if picks:
            plan[k] = picks
    new = body + ([cliff_tex] if cliff_tex else [])
    index = {tex: i for i, tex in enumerate(new)}
    lut = np.array([index[tex] for tex in palette], dtype=np.int32)
    out = lut[labels]
    for k, picks in plan.items():
        cells_k = labels == k
        n = fbm(x, y, scale=380, seed=seed + 60 + k, octaves=3) + .4 * fbm(x + 900, y, scale=120, seed=seed + 80 + k,
                                                                         octaves=2)
        values = n[cells_k]
        pct = np.empty(values.size)
        pct[np.argsort(values, kind='stable')] = np.arange(values.size) / max(values.size, 1)
        assigned = out[cells_k]
        seams = [tex for tex, sh in picks if not sh]     # (a seam has no share of its own: SEAM_SHARE of the noise's peaks)
        picks = [(tex, sh) for tex, sh in picks if sh]
        total = sum(sh for _, sh in picks)
        lo = 1.0 - VARIANT_SHARE                 # the lowest-noise ground keeps the role's own texture
        for tex, sh in picks:
            hi = lo + VARIANT_SHARE * sh / total
            assigned[(pct >= lo) & (pct < hi + 1e-9)] = index[tex]
            lo = hi
        for tex in seams:
            assigned[pct >= 1 - SEAM_SHARE] = index[tex]
        out[cells_k] = assigned
    return new, out.astype(np.int32)


# Marsh ground, whatever the region (EA's Dead Marshes: 14 DirtDeadMarshes, GrassDeadMarshes, RocksMud;
# habitat.marsh finds it) - not under snow.
MARSH_TEXTURES = (('DirtDeadMarshes04', .35), ('DirtDeadMarshes05', .25), ('GrassDeadMarshes01', .25),
                  ('RocksMud05', .15))
MARSH_ROLES = ('grass', 'grass_alt', 'grass_lush', 'dirt', 'litter', 'shore')


def _marsh(t, eco, labels, palette, varied, x, y, seed):
    from companion.generation import habitat
    from mapworkshop.assets.library import GameAssets
    ground = habitat.marsh(t)
    if eco.snowline is not None:
        ground = ground & (t.z < eco.snowline - 40)     # not up by the snow
    ri = eco.role_index
    if not ground.any():
        return palette, varied
    roles = np.isin(labels, [ri[r] for r in MARSH_ROLES if r in ri])
    # ...and down to the water: a pool's own bank is a little too steep to count as marsh, and kept the region's
    # shore, a pale outline drawn round every puddle (g1388, 2026-12-24)
    if 'shore' in ri:
        bank = (labels == ri['shore']) & (gaussian(ground.astype(float), 2) > .12)
        ground = ground | (bank if eco.snowline is None else bank & (t.z < eco.snowline - 40))
    where = ground & roles
    if where.sum() < 400:
        return palette, varied
    installed = GameAssets.shared().terrain_textures
    kit = [(tex, w) for tex, w in MARSH_TEXTURES if tex.lower() in installed]
    cliff_last = palette[-1] == eco.textures[ri['cliff']]
    body = palette[:-1] if cliff_last else list(palette)
    new = [tex for tex, _ in kit if tex not in palette]
    if len(palette) + len(new) > MAX_TEXTURES:
        return palette, varied
    out_palette = body + new + ([palette[-1]] if cliff_last else [])
    remap = np.array([out_palette.index(tex) for tex in palette], dtype=np.int32)
    out = remap[varied]
    n = fbm(x, y, scale=150, seed=seed + 95, octaves=3)
    pct = np.empty(int(where.sum()))
    vals = n[where]
    pct[np.argsort(vals, kind='stable')] = np.arange(vals.size) / max(vals.size, 1)
    assigned = out[where]
    lo, total = 0.0, sum(w for _, w in kit)
    for tex, w in kit:
        hi = lo + w / total
        assigned[(pct >= lo) & (pct < hi + 1e-9)] = out_palette.index(tex)
        lo = hi
    out[where] = assigned
    return out_palette, out


# Where snow meets the ground: EA never puts white beside green. Ettenmoors rings every bare patch with snow thinning
# over earth and grass (SnowEttenmoors02/03, DirtSnowType1), Grey Mountains its rock with snow in the cracks
# (RocksMediumType1Snow). Ours went straight from one flat snow texture to grass or black rock - hard white blots
# like a cow's hide in every view (north review 2026-12-11, erebor_1v1 beside EA's Grey Mountains and Ettenmoors).
SNOW_THIN = (('SnowEttenmoors03', .55), ('DirtSnowType1', .45))
SNOW_ROCK = 'RocksMediumType1Snow'
SNOW_SCRAPS = ('SnowEttenmoors02', 'GrassLargeType1Snow')   # grass with the last scraps of snow on it: the outermost
# ring, whichever is nearer the map's own grass in colour (without it the thinning snow, white itself, still met the
# grass in a hard line: 11 of 663 maps in the visual review, 2026-12-25)
SNOW_EDGE_SKIP = ('cliff', 'bed', 'shore', 'track', 'field')


def _nearest_colour(like, names):
    """Of the textures `names`, the one whose average colour is nearest `like`'s (None if there are none)."""
    from mapworkshop.assets.library import GameAssets
    shared = GameAssets.shared()

    def mean(name):
        f = shared.terrain_textures.get(name.lower())
        return None if f is None else np.asarray(shared.image(f))[..., :3].reshape(-1, 3).mean(axis=0)
    own = mean(like)
    if own is None or not names:
        return names[0] if names else None
    return min(names, key=lambda n: float(np.abs(mean(n) - own).sum()))


def _snow_edge(t, eco, labels, palette, varied, x, y, seed):
    """A broken band of thinning snow straddling every snow edge (snow on rock beside the rock)."""
    from mapworkshop.assets.library import GameAssets
    ri = eco.role_index
    if eco.snowline is None or 'snow' not in ri:
        return palette, varied
    snow = labels == ri['snow']
    if not snow.any():
        return palette, varied
    installed = GameAssets.shared().terrain_textures
    thin = [(tex, w) for tex, w in SNOW_THIN if tex.lower() in installed]
    rocky_tex = SNOW_ROCK if SNOW_ROCK.lower() in installed else None
    if not thin:
        return palette, varied
    cliff_last = palette[-1] == eco.textures[ri['cliff']]
    body = palette[:-1] if cliff_last else list(palette)
    scraps = _nearest_colour(eco.textures[ri['grass']], [s for s in SNOW_SCRAPS if s.lower() in installed]) \
        if 'grass' in ri else None
    kit = [tex for tex, _ in thin] + ([rocky_tex] if rocky_tex else []) + ([scraps] if scraps else [])
    new = [tex for tex in kit if tex not in palette]
    if len(palette) + len(new) > MAX_TEXTURES:
        return palette, varied
    out_palette = body + new + ([palette[-1]] if cliff_last else [])
    remap = np.array([out_palette.index(tex) for tex in palette], dtype=np.int32)
    out = remap[varied]
    near = gaussian(snow.astype(float), 3.5)
    ragged = np.clip(fbm(x, y, scale=70, seed=seed + 97, octaves=2) + .5, 0, 1)
    band = (~snow & (near > .1 + .25 * ragged)) | (snow & (near < .72 - .3 * ragged))
    skip = np.isin(labels, [ri[r] for r in SNOW_EDGE_SKIP if r in ri]) | (t.slope > CLIFF_SLOPE)
    band &= ~skip
    if not band.any():
        return out_palette, out
    rock_role = ri.get('rock')
    rocky = gaussian((labels == rock_role).astype(float), 3.5) > .4 if rock_role is not None else np.zeros_like(band)
    patches = fbm(x + 500, y, scale=160, seed=seed + 98, octaves=2)
    pct = np.empty(int(band.sum()))
    vals = patches[band]
    pct[np.argsort(vals, kind='stable')] = np.arange(vals.size) / max(vals.size, 1)
    assigned = out[band]
    lo, total = 0.0, sum(w for _, w in thin)
    for tex, w in thin:
        hi = lo + w / total
        assigned[(pct >= lo) & (pct < hi + 1e-9)] = out_palette.index(tex)
        lo = hi
    if rocky_tex:
        assigned[rocky[band]] = out_palette.index(rocky_tex)
    out[band] = assigned
    if scraps:
        outer = ~snow & ~band & ~skip & ~rocky & (gaussian(snow.astype(float), 8) > .06 + .24 * ragged)
        if rock_role is not None:
            outer &= labels != rock_role
        out[outer] = out_palette.index(scraps)
    if rocky_tex and rock_role is not None:
        # bare rock up by the snow is snow-dusted rock, in broken patches (black rock flecked with white blots read
        # as a cow's hide; EA's mountains carry the snow in their cracks)
        # ...but only up by the snow and never below the bases' ground: where the snow line is low (the Ettenmoors, 50
        # over the bases) 90 under it reached the low hollows - white strips along a dry gully (forest review
        # 2026-12-11, chetwood_ffa6)
        floor_ = getattr(eco, 'snow_base', None)
        reach = 90 if floor_ is None else min(90.0, max(0.0, eco.snowline - floor_ - 30))
        high = ((labels == rock_role) & (t.z > eco.snowline - reach + 70 / 90 * reach * ragged)
                & (fbm(x, y + 700, scale=220, seed=seed + 99, octaves=2) > -.12))
        out[high] = out_palette.index(rocky_tex)
    return out_palette, out


def _commit(m, t, eco, labels, palette=None):
    ri = eco.role_index
    slope = t.slope
    palette = palette or eco.textures
    cliff = labels == (len(palette) - 1 if palette[-1] == eco.textures[ri['cliff']] else -1)
    blocked = slope > IMPASSABLE_SLOPE
    if getattr(t, 'rock', None) is not None:
        blocked = blocked | t.rock
    cliff_is_last = palette[-1] == eco.textures[ri['cliff']]
    kept = labels
    if getattr(t, 'hold', None):
        from companion.generation import mountain_hold
        palette, labels = mountain_hold.floors(t, palette, labels, cliff_is_last)
        cliff = labels == len(palette) - 1
    set_materials(m, palette, labels, blocked=blocked, cell_sizes=terrain_cell_sizes(palette),
                  corner_blends=True, cliffs=cliff if (cliff_is_last and cliff.any()) else None)
    return kept
