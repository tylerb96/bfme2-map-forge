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
import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from mapworkshop.mapkit import blank

from companion.biomes import blend, ecology, schematic
from companion.generation import (ambience, atmosphere, landforms, capturable_sites, underground, economy, features, lairs, minimap as minimap_module, naming,
                                  preview as preview_module, symmetry, terrain, texturing, vegetation)

DEFAULT_CAMERA_HEIGHT = 560.0  # what this install's community maps store (Eastemnet, Trollshaws, Eastfarthing...); stock stores 300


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
    camera_height: float = DEFAULT_CAMERA_HEIGHT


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


TERRITORY_IMBALANCE_TOLERANCE = 0.30
LAIR_CLEAR = 1050.0          # lairs at least this far from every start (stock median 1,090)
LAIR_CLEAR_CROWDED = 900.0   # 5-6 players: bases are closer together
LAIR_CLEAR_PACKED = 780.0    # 7-8 players: stock 8-player maps put lairs 620-940 from a start
SITE_CLEAR = 650.0           # capturable sites can sit nearer - they're prizes, not threats
SIZE_CELLS = dict(small=400, medium=500, large=600, huge=720)
RELIEF = dict(flat=(.12, 0.0, .2), rolling=(.3, .05, .55), hilly=(.55, .25, .35), mountainous=(.85, .7, .1))


def generate(drawn_polygon, player_count=4, teams=None, width=None, height=None, lair_requests=None,
             site_requests=None, fairness=85, seed=None, options=None, balance_retry=True):
    """drawn_polygon: shapely Polygon in the schematic's [0,1] space. teams:
    None for FFA (mirror-symmetric terrain), else per-team player counts.
    fairness 0-100: how hard lair/site placement balances across starts.
    Retries once with a perturbed seed if territory or reachability is
    lopsided, keeping the better attempt."""
    options = options or Options()
    if seed is None:
        seed = _fresh_seed(drawn_polygon, options)
    result, score = _generate_once(drawn_polygon, player_count, teams, width, height, lair_requests, site_requests,
                                   fairness, seed, options)
    # Lopsided or unreachable: try again with derived seeds, more times when
    # the user asked for a fair map, and keep the best attempt.
    tries = (3 if fairness >= 85 else 1) if balance_retry else 0
    alt_seed = seed
    for _ in range(tries):
        if score <= 0:
            break
        alt_seed = (alt_seed * 2654435761 + 1) % (2 ** 31)
        alt, alt_score = _generate_once(drawn_polygon, player_count, teams, width, height, lair_requests,
                                        site_requests, fairness, alt_seed, options)
        if alt_score < score:
            result, score = alt, alt_score
    return result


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
        rough = RELIEF[options.relief][0] if options.relief in RELIEF else profile.height.roughness
        form = landforms.choose(profile.weights, rough, 'auto', seed)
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
    return profile


def _generate_once(drawn_polygon, player_count, teams, width, height, lair_requests, site_requests, fairness, seed,
                   options):
    warnings = []
    rng = random.Random(seed)
    profile = blend.blend(drawn_polygon, seed=seed)
    eco = ecology.resolve(profile.weights)
    profile = _apply_options(profile, eco, options, rng)
    size = SIZE_CELLS.get(options.map_size) or terrain.default_extent(player_count)
    width_given = width is not None
    width = width or size
    height = height or size
    title = naming.generate_title(profile.weights, seed=seed)

    m = blank.create(width=width, height=height, title=title, player_count=player_count,
                     description=f'Procedurally generated from {_origin_text(profile)}.')
    _stock_sides(m)
    border = m.heightmap()['border']
    ex, ey = width * 10.0, height * 10.0
    center = (ex / 2, ey / 2)
    below = _is_underground(profile, options, seed)
    if below and options.map_size == 'auto' and not width_given:
        width, height = width + underground.SIZE_BONUS, height + underground.SIZE_BONUS
        m = blank.create(width=width, height=height, title=title, player_count=player_count,
                         description=f'Delved beneath {_origin_text(profile)}.')
        _stock_sides(m)
        ex, ey = width * 10.0, height * 10.0
        center = (ex / 2, ey / 2)
    lay = random.Random(seed + 3)
    radius = min(ex, ey) * (underground.START_RADIUS if below else
                            (lay.uniform(.32, .36) if player_count <= 4 else lay.uniform(.345, .37)))
    # The layout turns with the seed, so bases aren't always at the same
    # compass points (a 1v1 may run corner to corner, a 3-way may point any way).
    start_angle = lay.uniform(-math.pi, math.pi)
    if teams:
        if sum(teams) != player_count:
            raise ValueError(f'teams {teams} must sum to player_count {player_count}')
        starts = symmetry.mirrored_positions(center, radius, teams, start_angle)
    else:
        starts = symmetry.rotational_positions(center, radius, player_count, start_angle)
    symmetric = not teams
    mirror = terrain.mirror_strength(fairness) if symmetric else 0.0
    if symmetric and mirror < .95 and not below:
        # Less than strict fairness: bases needn't sit on a perfect ring.
        loose = 1 - mirror
        wob = random.Random(seed + 4)
        moved = []
        for sx_, sy_ in starts:
            a = math.atan2(sy_ - center[1], sx_ - center[0]) + wob.uniform(-1, 1) * loose * .45 * math.pi / player_count
            rr = math.dist((sx_, sy_), center) * (1 + wob.uniform(-1, 1) * loose * .12)
            moved.append((center[0] + rr * math.cos(a), center[1] + rr * math.sin(a)))
        starts = moved

    # Landscape ---------------------------------------------------------------------------
    if below:
        t = underground.build(profile, eco, starts, width, height, border, seed, symmetric=symmetric and mirror >= .5,
                              start_angle=start_angle, variant=options.cave, warnings=warnings)
        eco = underground.palette(eco)
    else:
        form = landforms.choose(profile.weights, profile.height.roughness, options.landform, seed)
        waterform = options.water if options.water in ('braided', 'pools', 'marsh', 'lake') else (
            landforms.choose_water(profile.weights, profile.height.water_frequency, seed)
            if options.water == 'auto' else 'auto')
        t = terrain.build(profile, eco, starts, width, height, border, seed,
                          symmetry=(player_count if symmetric else 1), start_angle=start_angle, warnings=warnings,
                          landform=form, mirror=mirror, waterform=waterform)

    # AI economy: farm markers claim level ground first ---------------------------------
    farms = economy.plan(t, starts, center, symmetric and mirror >= .95, seed,
                         rings=underground.FARM_RINGS if below else economy.FARM_RINGS,
                         gap=underground.FARM_GAP if below else economy.FARM_GAP)
    economy.level_pads(t, farms)
    t.regrade()
    per_start = [sum(1 for *_, s in farms if s == i) for i in range(len(starts))]
    if min(per_start) < 6:
        warnings.append(f'Only {min(per_start)} farm sites fit around one of the bases (stock maps have ~9) - the AI '
                        f'economy may be slower there. Another seed may fit more.')

    # Objectives: lairs and capturable sites, on usable ground only --------------------------
    farm_points = [(x, y) for x, y, _ in farms]

    def accept(x, y):
        r, c = t.cell(x, y)
        if t.water[r, c] or t.water_dist[r, c] < 90 or t.corridor_dist[r, c] < 100:
            return False
        rock = getattr(t, 'rock', None)
        if rock is not None and rock[max(0, r - 9):r + 10, max(0, c - 9):c + 10].any():
            return False
        if any(math.hypot(x - fx, y - fy) < economy.PAD_CLEAR + 60 for fx, fy in farm_points):
            return False
        (rs, cs), d = t.window(x, y, 110)
        return float(np.ptp(t.z[rs, cs][d < 110])) < 60

    lair_counts = lairs.resolve_counts(lair_requests or {}, profile, player_count=player_count, width=width,
                                       height=height, seed=seed)
    # Keep creeps out of the bases: the stock maps put lairs 900-1,500 from a
    # start (median 1,090; closest 618, on crowded 8-player Evendim).
    lair_clear = LAIR_CLEAR if player_count <= 4 else (LAIR_CLEAR_CROWDED if player_count <= 6 else LAIR_CLEAR_PACKED)
    placed_lairs, lair_fairness = lairs.place_lairs_fair_retrying(
        m, starts, lair_counts, width, height, border, seed=seed, fairness=fairness, accept=accept,
        clear_from_starts=lair_clear, local_band=1500)
    # Ports only on a generated lake: rivers are too narrow for ships to matter.
    shore = [] if below else terrain.lake_shore(t)
    site_counts = capturable_sites.resolve_counts(site_requests or {}, player_count=player_count, width=width,
                                                  height=height, seed=seed, water_available=bool(shore))
    placed_sites, site_fairness = capturable_sites.place_sites_fair_retrying(
        m, starts, site_counts, width, height, border, rivers=(), shore=shore,
        lair_positions=[(x, y) for _, x, y, _ in placed_lairs], seed=seed, fairness=fairness, accept=accept,
        clear_from_starts=SITE_CLEAR, local_band=1100)
    for kind, x, y, *_ in placed_lairs + placed_sites:
        if kind != 'ShipWright':          # a port stands at the waterline; levelling would fill the lake edge
            t.flatten_pad(x, y, 110, 210)
    t.regrade()
    requested_ships = site_counts.get('ShipWright', 0)
    actual_ships = sum(1 for k, *_ in placed_sites if k == 'ShipWright')
    if requested_ships > actual_ships:
        warnings.append(f'Placed {actual_ships}/{requested_ships} ShipWright(s) - ports go only on lake shores, and '
                        f'this map has {"no lake" if not shore else "too little usable shore"}. Set Water to '
                        f'"Rivers and lakes" or Landform to "Basin" for a lake.')

    # Settlements, camps, ruins, monuments, battlefields ------------------------------------
    objectives = [(x, y, lairs.GUARD_RANGE.get(k, 250.0)) for k, x, y, _ in placed_lairs]
    objectives += [(x, y, 190.0) for k, x, y, *_ in placed_sites]
    worn = [(x, y, 270.0) for x, y in starts] + [(x, y, 85.0) for _, x, y, *_ in placed_lairs + placed_sites]
    hard, soft = vegetation.masks(t, farms, objectives)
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
        mark = features.landmark(m, t, shares, hard.copy(), seed, objectives)
        feature_report['landmark'] = 1 if mark else 0
        if mark:
            places.append(('monument', mark[1], mark[2]))

    # Heights are final: refresh derived fields and write them ----------------------------------
    t.refresh()
    blank.set_heights(m, np.clip(t.z, 0, 2559))
    blank.starts(m, starts)
    economy.place(m, farms)
    economy.place_gollum(m, economy.gollum_points(t, starts, center))
    lair_points = [(x, y) for _, x, y, _ in placed_lairs]
    if below:
        road_report = dict(road_segments=0, trail_segments=0, road=None)
        labels = texturing.paint(m, t, eco, None, worn, seed, labels=underground.paint_labels(t, eco, seed))
        veg = underground.decorate(m, t, objectives + [(x, y, 230.0) for x, y, _ in farms], seed)
        feature_report.update(camp=veg.pop('camps', 0), ruin=veg.pop('ruins', 0),
                              monument=1 if veg.get('GreatHallColumns') else 0,
                              realm=f"underground ({t.variant}, {getattr(t, 'layout', 'great')})")
        veg.update(tree_buffer=0, shrub_buffer=0)
    else:
        road_report = features.roads_and_trails(m, t, shares, anchors, options.roads, seed)
        # Textures and vegetation
        hard, soft = vegetation.masks(t, farms, objectives)
        hard |= field_mask | (t.track > .5)
        soft |= field_mask
        forest = vegetation.forest_field(t, eco, hard, seed)
        labels = texturing.paint(m, t, eco, forest, worn, seed, field_mask=field_mask)
        veg = vegetation.populate(m, t, eco, forest, hard, soft, lair_points, seed)

    # Water, camera, map.ini ---------------------------------------------------------------------
    ini = ''
    if t.water_level is not None:
        from mapworkshop.mapkit.rivers import add_river, bank_width
        L = int(t.water_level)
        blank.water_plane(m, 'Water', L, uv_speed=.035)

        def height_at(px, py):
            return float(t.z[t.cell(px, py)])
        for river in t.rivers:
            if river['kind'] == 'braided':
                continue          # its strands are carved channels under the water plane, no single strip
            try:
                add_river(m, river['name'], river['line'], bank_width(river['line'], height_at, L + 1), L + 1)
            except ValueError:
                pass
        ini += f'WaterTransparency\n  ReflectionPlaneZ = {L}\n  ReflectionOn = No\nEnd\n'
    blank.set_world(m, cameraMaxHeight=float(options.camera_height))
    if below:
        low, high = underground.camera_ground()
        blank.set_world(m, cameraGroundMinHeight=low, cameraGroundMaxHeight=high)
        ini += underground.lighting(m)
        underground.add_cave_sky(m, t)
        ambience.cave_bed(m, t, 'AmbStream_MoriaWaterChamber' if t.variant == 'lake' else 'AmbStream_MinesOfMoria')
        mood = 'underground'
    else:
        mood = atmosphere.choose(profile.weights, options.atmosphere, seed)
        ini += atmosphere.apply(m, t, mood)
        veg['ambience'] = ambience.populate(m, t, profile.weights, forest, places, mood, seed)
    feature_report['atmosphere'] = mood
    feature_report['landform'] = 'underground' if below else t.form['form']
    feature_report['waterform'] = 'cave' if below else waterform
    feature_report['set_pieces'] = 0 if below else len(t.form.get('pieces', [])) + (1 if t.form.get('hero') else 0)

    # Playability checks ----------------------------------------------------------------------------
    checks, score = _checks(m, t, starts, farms, teams, player_count, warnings)

    image = schematic.render_with_selection(drawn_polygon, profile)
    preview_image = preview_module.render(t, eco.textures, labels, m.objects())
    minimap_image = minimap_module.render(t, forest=None if below else forest)
    result = GenerationResult(
        title=title, map=m, profile=profile, starts=starts, lair_counts=lair_counts, placed_lairs=placed_lairs,
        lair_fairness=lair_fairness, site_counts=site_counts, placed_sites=placed_sites, site_fairness=site_fairness,
        placed_rivers=t.rivers, farms=farms, features=feature_report, roads=road_report, vegetation=veg,
        schematic_image=image, preview_image=preview_image, minimap_image=minimap_image, seed=seed, ini=ini, checks=checks, warnings=warnings,
        lakes=list(getattr(t, 'lakes', []) or []))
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


def _is_underground(profile, options, seed):
    if options.realm in ('surface', 'underground'):
        return options.realm == 'underground'
    # Auto: the delvings are likeliest under Moria, possible under Erebor.
    chance = profile.weights.get('moria', 0) * .75 + profile.weights.get('erebor', 0) * .3
    return random.Random(seed + 1200).random() < chance


def _origin_text(profile):
    top = sorted(profile.weights.items(), key=lambda kv: -kv[1])[:2]
    from companion.biomes.library import load_regions
    regions = load_regions()
    names = [regions[r].display if r in regions else 'the wilds' for r, _ in top]
    return ' and '.join(names)


def _checks(m, t, starts, farms, teams, player_count, warnings):
    """Reachability (every start to every other, and to its farm sites) and
    territory balance. Returns (report, badness) - badness 0 is a clean map."""
    badness = 0.0
    report = {}
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    from mapworkshop.mapkit.walkable import flood
    reached = flood(walk, [t.cell(*starts[0])])
    connected = all(reached[t.cell(x, y)] for x, y in starts)
    report['starts_connected'] = connected
    if not connected:
        badness += 10
        warnings.append('Some bases cannot reach each other over land - regenerate with another seed.')
    unreachable = sum(1 for x, y, _ in farms if not reached[t.cell(x, y)])
    report['farm_sites'] = len(farms)
    report['farm_sites_unreachable'] = unreachable
    if unreachable:
        badness += unreachable
    buildable = []
    for x, y in starts:
        (rs, cs), d = t.window(x, y, 450)
        buildable.append(float((t.slope[rs, cs][d < 450] <= terrain.MAX_BUILD_SLOPE).mean()))
    report['start_buildable'] = round(min(buildable), 3)
    if min(buildable) < .95:
        badness += 2
        warnings.append(f'Only {round(min(buildable) * 100)}% of the ground near one base is buildable.')
    if not teams and player_count > 1:
        try:
            from mapworkshop.mapkit.checks import strategy
            analysis, *_ = strategy.analyse(m)
            shares = [p['territory_share'] for p in analysis['players']]
            ideal = 1.0 / player_count
            spread = max(abs(s - ideal) for s in shares) / ideal
            report['territory_spread'] = round(spread, 3)
            rush = [p.get('nearest_opponent') for p in analysis['players']]
            report['rush_distance'] = rush
            if spread > TERRITORY_IMBALANCE_TOLERANCE:
                badness += spread
                warnings.append(f'Walkable territory is up to {round(spread * 100)}% off an equal share for some '
                                f'starts.')
        except Exception:
            pass
    return report, badness


def save(result: GenerationResult, store_dir: Path) -> Path:
    """Write the .map, map.ini, minimap, origin and preview images into a
    scratch project folder (bridge.build.install() copies it to Maps)."""
    from companion.bridge import build
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    out_dir = Path(store_dir)
    map_file = build.write_map(result.map, out_dir, native_name, result.title, ini=result.ini)
    build.write_minimap(out_dir, native_name, result.minimap_image)
    result.minimap_image.save(out_dir / 'minimap.png')
    result.schematic_image.convert('RGB').save(out_dir / 'origin.jpg', quality=85)
    result.preview_image.convert('RGB').save(out_dir / 'preview.png')
    return map_file
