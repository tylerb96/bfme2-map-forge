"""Neutral capturable sites: outposts, inns, signal fires and shipwrights
(mapkit.sites.LINKED) - placed with the same per-type explicit-or-"random"
counts and fairness-by-construction placement as creep lairs
(generation/lairs.py), since the user wants them configured and placed the
same way: pick an exact count per type, or leave it "Random", with roughly
equidistant placement across player starts.

Density is grounded in a real stock map, not guessed: the 8-player official
"map mp tournament hills" places exactly 4 Outposts (0.5/player) and no
Inn/SignalFire/ShipWright - used as the random-roll density baseline.

ShipWright needs an actual waterline (mapkit.sites.shipwright's docstring:
stood "within about 5 of the water level", facing open water). Ports belong
on lakes only: a river is too narrow for ships to be any use, so candidates
come from generated lake shores (terrain.lake_shore), each facing the lake.
A map without a lake has no ShipWright candidates; an explicit request is
then reported as placed fewer than requested, not a hard error.
"""
import math
import random

import numpy as np

from mapworkshop.mapkit.sites import FLAG, LINKED, flag_position, neutral_site, shipwright

from companion.biomes import asset_rules
from companion.generation import fair_placement, guardrails, lairs
from companion.generation import odds

RANDOM = 'random'
CAPTURABLE_TYPES = tuple(LINKED)  # ('Outpost', 'Inn', 'SignalFire', 'ShipWright')

BASE_SITES_PER_PLAYER = 0.5  # grounded in the real stock map count above
REFERENCE_AREA = 400 * 400

MIN_TOTAL_SITES = 0
MAX_TOTAL_SITES = 10  # smaller than lairs' 15 - these are rarer on real maps

SITE_SEPARATION = 300  # flat, generous relative to the largest LINKED flag distance (~145) plus footprint
# Two of one kind side by side (two inns 300 apart) read as a copy, not a place: the official and community maps
# keep them 600+ apart bar a pair or two in ~150 maps; ours had a pair under 600 on 31 of 92 review maps
# (2026-12-10). Preferred, not required - a crowded map still gets all its sites.
SAME_KIND_APART = 600.0
ARMY_WAY = 9           # cells (90 units): the narrowest way a battalion still marches through. (5 before: in the engine's
                       # own pathfinder a battalion stopped at a neck 75 wide and went through at 100 - 786 marches on
                       # 52 maps, 2026-12-25)
LAIR_CLEARANCE = 300  # don't place a friendly site inside a hostile lair's guarded zone


def dry_spot(t, x, y, reach):
    """(x, y) where it is dry ground with room for a building, else the nearest such spot within `reach`, else (None,
    None). An islet drawn too low, or cut by a channel, had its signal fire and flag standing in the open sea, where
    nobody can take it (3 of 931 surveyed maps, 2026-12-25)."""
    from companion.generation.terrain import CELL, distance_to
    (rs, cs), d = t.window(x, y, reach + 80.0)
    wet = (t.water[rs, cs] | (t.z[rs, cs] <= t.water_level + 1)) if t.water_level is not None else t.water[rs, cs]
    if not wet.any():
        return x, y
    room = distance_to(wet) * CELL
    r, c = t.cell(x, y)
    if room[r - rs.start, c - cs.start] >= 60:
        return x, y
    ok = (room >= min(100.0, float(room.max()))) & (room >= 60) & (d <= reach)
    if not ok.any():
        return None, None
    k = np.unravel_index(np.argmin(np.where(ok, d, np.inf)), d.shape)
    return float(t.x[rs, cs][k]), float(t.y[rs, cs][k])


def walked(t, starts, ships=False):
    """The cells an army can walk to from the bases by a way at least ARMY_WAY cells wide, fords and the routes' own
    crossings (bridges come later) counted as walkable; None where no base stands on walkable ground.
    (A thread one cell wide up a mountain's flank counted, and so did a planned route through rock: an inn on a peak,
    outposts and lairs shut in behind a ridge - 20 things on 11 of 553 surveyed maps, 2026-12-25.) `ships`: over open
    water too (an island map: a corner with neither path nor beach still held a lair, g1850)."""
    from companion.generation import texturing
    from companion.generation.fastflood import flood
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    walk |= (t.corridor_dist < 40) & (t.deep | t.water)
    if ships:
        walk |= t.deep
    inside = np.zeros_like(walk)              # (not round the end of a wall through the border, where nobody can go: g1850)
    b = t.border
    inside[b:walk.shape[0] - b, b:walk.shape[1] - b] = True
    walk &= inside
    half = ARMY_WAY // 2
    deck = getattr(t, 'deck', None)
    if deck is not None:                      # crossed on the bridge (underground.seat_bridges), however narrow
        walk |= deck
    wide = texturing._around(~walk, half) == 0
    if deck is not None:
        wide |= walk & (texturing._around(deck, half) > 0)
    seeds = []
    for x, y in starts:                       # (from the open ground nearest each base's middle)
        (rs, cs), d = t.window(x, y, 200)
        d = np.where(wide[rs, cs], d, np.inf)
        if np.isfinite(d).any():
            r, c = np.unravel_index(np.argmin(d), d.shape)
            seeds.append((rs.start + int(r), cs.start + int(c)))
    if not seeds:
        return None
    reached = flood(wide, seeds)
    return walk & ~t.deep & (texturing._around(reached, half) > 0)


def without_sites(objs, gone):
    """The objects without the sites `gone` ((kind, x, y) each) and their own flags: the flag at the spot the site's
    flag is set down on (every flag within 260 went before, a neighbour's too - 2 of 310 sites on 41 survey maps had
    no flag left, so nobody could take them)."""
    flags = [i for i, o in enumerate(objs) if o['template'] == FLAG]
    drop = set()
    for kind, x, y in gone:
        for i, o in enumerate(objs):
            if o['template'] != kind or math.dist((o['x'], o['y']), (x, y)) >= 2:
                continue
            spot = flag_position(kind, o['x'], o['y'], float(o.get('angle') or 0.0))
            drop.add(i)
            drop.update(f for f in flags if math.dist((objs[f]['x'], objs[f]['y']), spot) < 6)
    return [o for i, o in enumerate(objs) if i not in drop]


def is_random(value) -> bool:
    return value is None or (isinstance(value, str) and value.lower() == RANDOM)


def resolve_counts(requested: dict, player_count: int, width: int, height: int, seed=None,
                    base_sites_per_player=BASE_SITES_PER_PLAYER, reference_area=REFERENCE_AREA,
                    water_available=True) -> dict:
    """Same shape as lairs.resolve_counts: explicit counts honored as-is
    (trimmed to MAX_TOTAL_SITES combined, see `trimmed`), the rest rolled from a map-size/
    player-count-scaled budget, split evenly across eligible types (no lore
    affinity for these - they're civilian/neutral, not creature-specific).
    water_available=False excludes ShipWright from the random roll (explicit
    requests still attempt it; see module docstring for what happens then)."""
    rng = random.Random(seed)
    explicit = {t: int(requested[t]) for t in CAPTURABLE_TYPES if t in requested and not is_random(requested[t])}
    guardrails.check_templates_exist(explicit.keys())
    if any(v < 0 for v in explicit.values()):
        raise ValueError('Site counts cannot be negative')
    explicit_total = sum(explicit.values())
    resolve_counts.trimmed = 0
    if explicit_total > MAX_TOTAL_SITES:
        # Typed counts past the map maximum: keep what fits and say so (constitution IV - the
        # player's choice is honoured as far as it can be, never refused; the stress test found
        # 3 of each of four kinds failing the whole map). The most-asked kinds give way first;
        # the pipeline warns with resolve_counts.trimmed.
        resolve_counts.trimmed = explicit_total - MAX_TOTAL_SITES
        for _ in range(resolve_counts.trimmed):
            most = max(explicit, key=lambda t: (explicit[t], -CAPTURABLE_TYPES.index(t)))
            explicit[most] -= 1
        explicit_total = MAX_TOTAL_SITES

    total_budget = round(base_sites_per_player * player_count * (width * height) / reference_area)
    total_budget = min(max(total_budget, MIN_TOTAL_SITES), MAX_TOTAL_SITES)
    remaining = max(0, total_budget - explicit_total)

    random_pool = [t for t in CAPTURABLE_TYPES if t not in explicit and (water_available or t != 'ShipWright')]

    resolved = {t: 0 for t in CAPTURABLE_TYPES}
    resolved.update(explicit)
    if remaining > 0 and random_pool:
        for template in odds.draw_many('site_kinds', random_pool, None, rng, remaining):  # uniform - no lore affinity for civilian sites
            resolved[template] += 1
    return resolved


def min_separation(kind_a, kind_b):
    if kind_a == kind_b == 'ShipWright':
        from companion.generation.harbours import PORT_APART
        return PORT_APART            # ports spread along the water, not in a row on one beach
    return SITE_SEPARATION


def _river_bank_candidates(rivers, spacing=80, offset=12):
    """Points just off a river's bank (offset to the side, not in the water),
    each carrying the angle back toward the river - shipwright()'s `water`
    parameter. Only source of ShipWright candidates."""
    candidates = []
    for river in rivers:
        line = river['line']
        for i in range(0, len(line) - 1, max(1, spacing // 10)):
            (x0, y0), (x1, y1) = line[i], line[min(i + 1, len(line) - 1)]
            dx, dy = x1 - x0, y1 - y0
            length = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / length, dx / length  # perpendicular to the flow
            bank_dist = river['width'] / 2 + offset
            for side in (1, -1):
                bx, by = x0 + nx * bank_dist * side, y0 + ny * bank_dist * side
                angle = math.atan2(-ny * side, -nx * side)  # facing back toward the water
                candidates.append((bx, by, angle))
    return candidates


# On a fair map a site given to a base stands nearest that base, or at most this much nearer another's (ground two bases
# contest). 29% of the sites on such maps stood at another base's door, now and then all six on one side of a 3v3
# (the 1,000-map run, 2026-12-25).
CONTESTED = 150.0

OUTPOST_FROM_BASE = (650.0, 500.0, 400.0)     # how far an outpost given to a base stands from every fortress: the first that fits


def island_outposts(m, t, starts, extra, width, height, border, accept, avoid=(), seed=None):
    """Island maps (owner, 2026-11-28: "It's okay for farm sites on island
    maps to drop low if you add outposts fairly since they generate
    resources quickly"): `extra` Outposts for EVERY base - the same for all,
    so it stays fair - each on ground its own base reaches on foot (its own
    island, not a neighbour's across the strait), clear of the base, its
    farms (via `accept`), lairs and other sites (`avoid`). Placed base by
    base, so a free (low-fairness) placement can't hand them all to one, and
    clear of every base and nearest its own: they stood at a neighbour's door,
    106 to 500 from its fortress (five maps of 290, 2026-12-25). Where bases
    stand close the distance eases (OUTPOST_FROM_BASE), so every base gets its own.
    Returns [(kind, x, y, start_index), ...]."""
    import numpy as np
    from companion.generation.fastflood import flood
    land = ~np.asarray(t.water, bool)
    placed = []
    for i, (sx, sy) in enumerate(starts):
        own = flood(land, [t.cell(sx, sy)])

        others = [p for j, p in enumerate(starts) if j != i]
        for clear, nearest in [(c, True) for c in OUTPOST_FROM_BASE] + [(OUTPOST_FROM_BASE[-1], False)]:
            def mine(x, y, _own=own, _s=(sx, sy), _others=others, _nearest=nearest, _clear=clear):
                r, c_ = t.cell(x, y)
                far = min((math.dist((x, y), p) for p in _others), default=9e9)
                return (bool(_own[r, c_]) and far >= _clear and accept(x, y)
                        and (not _nearest or math.dist((x, y), _s) < far))
            short = extra - sum(1 for *_, j in placed if j == i)
            if short <= 0:
                break
            here, _ = place_sites_fair_retrying(
                m, [(sx, sy)], {'Outpost': short}, width, height, border, rivers=(),
                lair_positions=list(avoid) + [(x, y) for _, x, y, _ in placed], seed=None if seed is None else seed + 37 * i,
                fairness=100, accept=mine, clear_from_starts=clear, local_band=1300)
            placed += [(kind, x, y, i) for kind, x, y, *_ in here]
    return placed


# An Outpost given as help, where it may stand, eased step by step until all of them do: how far from every fortress,
# how much nearer the base than any foe's, how far out it is looked for, on rougher ground. (One try only until
# 2026-12-26: Some gave 2 of 3 and Lots 2 of 6, and nothing said so.)
HELP_STEPS = ((650.0, .8, 1300.0, False), (500.0, .9, 1700.0, False), (500.0, .95, 2400.0, True))


def side_outposts(m, t, starts, mine, extra, width, height, border, accept, avoid=(), seed=None, rough=None):
    """Help for the smaller side of an uneven game (pipeline, Options.underdog): `extra` Outposts
    for each base in `mine`, each on ground that base reaches on foot and nearer it than any foe's
    base (inside its pocket, not out in the field). `rough`: a list whose first item lets `accept` take rougher
    ground (pipeline ROUGH). Returns [(kind, x, y, start_index), ...]."""
    import numpy as np
    from companion.generation.fastflood import flood
    land = ~np.asarray(t.water, bool)
    foes = [p for j, p in enumerate(starts) if j not in mine]
    placed = []
    for i in mine:
        sx, sy = starts[i]
        own = flood(land, [t.cell(sx, sy)])

        for step, (clear, nearer, band, rougher) in enumerate(HELP_STEPS):
            missing = extra - sum(k == i for *_, k in placed)
            if missing <= 0:
                break

            def ours(x, y, _own=own, _s=(sx, sy), _clear=clear, _nearer=nearer):
                r, c_ = t.cell(x, y)
                near_mine = (not foes or math.dist((x, y), _s) < _nearer * min(math.dist((x, y), f) for f in foes)) \
                    and min(math.dist((x, y), p) for p in starts) >= _clear
                return bool(_own[r, c_]) and near_mine and accept(x, y)
            if rough:
                rough[0] = rougher
            here, _ = place_sites_fair_retrying(
                m, [(sx, sy)], {'Outpost': missing}, width, height, border, rivers=(),
                lair_positions=list(avoid) + [(x, y) for _, x, y, _ in placed],
                seed=None if seed is None else seed + 41 * i + 1009 * step,
                fairness=100, accept=ours, clear_from_starts=clear, local_band=band)
            placed += [(kind, x, y, i) for kind, x, y, *_ in here]
        if rough:
            rough[0] = False
    return placed


def cavern_outposts(m, t, caverns, width, height, border, accept, held=(), seed=None, sides=None):
    """An Outpost in each underground expansion cavern (underground.expansion_caverns) that holds no lair or site
    yet - each one ground worth taking. `sides` (a Mirror map: each base's side): no side gets more than another - a
    lair in one side's cavern gave the other an Outpost more (17 mirrored team maps of the 0.9.9.9 stress test).
    Returns [(kind, x, y, base), ...]."""
    placed = []
    each = None
    if sides is not None:
        free = [sides[i] for (c, r, i) in caverns if not any(math.dist(q, c) < r for q in held)]
        each = min(free.count(s) for s in set(sides))
    for k, ((cx, cy), r, i) in enumerate(caverns):
        if any(math.dist((x, y), (cx, cy)) < r for x, y in list(held) + [(x, y) for _, x, y, _ in placed]):
            continue
        if each is not None and sum(sides[j] == sides[i] for *_, j in placed) >= each:
            continue

        def inside(x, y, _c=(cx, cy), _r=r):
            return math.dist((x, y), _c) < _r * (.6 if sides is None else .3) and accept(x, y)     # (Mirror: twins stay twins)
        here, _ = place_sites_fair_retrying(
            m, [(cx, cy)], {'Outpost': 1}, width, height, border, rivers=(),
            lair_positions=list(held) + [(x, y) for _, x, y, _ in placed], seed=None if seed is None else seed + 43 * k,
            fairness=100, accept=inside, clear_from_starts=0.0, local_band=r)
        placed += [(kind, x, y, i) for kind, x, y, *_ in here]
    return placed


TOWER = 'RuinedTower'          # a neutral tower to garrison (GARRISONABLE_UNTIL_DESTROYED, CAN_ATTACK); Tournament Hills


def pass_towers(m, t, pocket_info, accept, avoid=()):
    """Lots of help: a ruined tower beside each pass of the pocket's wall, on the pocket's side and
    off the way itself (never in the pass: it must not narrow it). Returns [(kind, x, y, nearest base), ...]."""
    from mapworkshop.mapkit.blank import add_object
    cx, cy = pocket_info['center']
    out = []
    for px, py in pocket_info.get('passes_at') or ():
        d = math.dist((px, py), (cx, cy)) or 1.0
        ux, uy = (cx - px) / d, (cy - py) / d
        spot, best = None, None
        for ahead in range(220, 821, 75):             # inside the pass, off its ramp, beside the way
            for lateral in range(120, 481, 60):
                for side in (1, -1):
                    x, y = px + ux * ahead - uy * lateral * side, py + uy * ahead + ux * lateral * side
                    r, c = t.cell(x, y)
                    if not (0 <= r < t.z.shape[0] and 0 <= c < t.z.shape[1]):
                        continue
                    if t.water[r, c] or t.slope[r, c] > .3 or t.corridor_dist[r, c] < 130 or not accept(x, y):
                        continue
                    if any(math.dist((x, y), q) < 260 for q in list(avoid) + [(a, b) for _, a, b, _ in out]):
                        continue
                    d_ = math.dist((x, y), (px, py))
                    if best is None or d_ < best:
                        spot, best = (x, y), d_
        if spot:
            add_object(m, TOWER, spot[0], spot[1], math.atan2(py - spot[1], px - spot[0]), layer='Objectives',
                       extra=[('originalOwner', 3, 'PlyrNeutral/teamPlyrNeutral')])
            near = min(range(len(t.starts)), key=lambda j: math.dist(spot, t.starts[j]))   # the base it guards
            out.append((TOWER, spot[0], spot[1], near))
    return out



def pass_barricades(m, t, pocket_info, seed):
    """Lots of help, round 2 (roadmap 0.9.8-2): a short line of barricades either side of each pocket pass, on the
    pocket's side and clear of the way through (never across it: the pass keeps its width) - cover for the smaller
    side holding its pass. Returns how many pieces were set down."""
    import random
    from mapworkshop.mapkit.blank import add_object
    from companion.biomes.ecology import _installed
    from companion.generation.terrain import CORRIDOR_HALF
    pieces = _installed(['BarricadeSharp', 'Barricade02d'])
    if not pieces:
        return 0
    rng = random.Random(seed + 7311)
    cx, cy = pocket_info['center']
    placed = 0
    for px, py in pocket_info.get('passes_at') or ():
        d = math.dist((px, py), (cx, cy)) or 1.0
        ux, uy = (cx - px) / d, (cy - py) / d               # into the pocket
        for side in (1, -1):
            lateral = None
            for lat in range(80, 401, 20):                  # out from the way until well clear of it
                x, y = px + ux * 190 - uy * lat * side, py + uy * 190 + ux * lat * side
                r, c = t.cell(x, y)
                if 0 <= r < t.z.shape[0] and 0 <= c < t.z.shape[1] and t.corridor_dist[r, c] > CORRIDOR_HALF + 60:
                    lateral = lat
                    break
            if lateral is None:
                continue
            for ahead in (150, 195, 240):
                x, y = px + ux * ahead - uy * lateral * side, py + uy * ahead + ux * lateral * side
                r, c = t.cell(x, y)
                if not (0 <= r < t.z.shape[0] and 0 <= c < t.z.shape[1]):
                    continue
                if t.water[r, c] or t.slope[r, c] > .35 or t.corridor_dist[r, c] < CORRIDOR_HALF + 50:
                    continue
                tpl = rng.choice(pieces)
                z = asset_rules.seat(t, tpl, x, y, math.atan2(uy, ux) + math.pi / 2)     # sunk to the ground, never hanging
                if z is None:
                    continue
                add_object(m, tpl, x, y, math.atan2(uy, ux) + math.pi / 2, layer='PassBarricades', z=z)
                placed += 1
    return placed


def _site_candidates_and_placer(m, width, height, border, clear_from_starts, local_band, spacing, rivers, accept=None,
                                shore=None):
    """The candidate spots for fair_placement (land points, plus shore points
    for ShipWrights, which must face the water) and the function that
    builds a site there."""
    land_candidates_fn = lairs._candidates_near(width, height, border, clear_from_starts, local_band, spacing, accept)
    water_candidates = list(shore) if shore is not None else (_river_bank_candidates(rivers) if rivers else [])
    angle_for = {}  # (x, y) -> angle, filled in for ShipWright candidates as they're offered

    def candidates_fn(sx, sy, kind=None):
        if kind == 'ShipWright':
            # Any stretch of lake shore will do (the lake is wherever it is);
            # the fair placer still picks the shore point best for this start.
            water = []
            for x, y, angle in water_candidates:
                if math.dist((x, y), (sx, sy)) >= clear_from_starts:
                    angle_for[(x, y)] = angle
                    water.append((x, y))
            water.sort(key=lambda p: math.dist(p, (sx, sy)))
            return water[:12]
        return list(land_candidates_fn(sx, sy))
    candidates_fn.by_kind = True

    def place_fn(kind, x, y):
        if kind == 'ShipWright':
            shipwright(m, x, y, water=angle_for.get((x, y), 0.0))
        else:
            neutral_site(m, kind, x, y, angle=0.0)

    return candidates_fn, place_fn


def place_sites_fair_retrying(m, starts, counts, width, height, border, rivers=(), lair_positions=(),
                               clear_from_starts=350, local_band=1100, spacing=100, seed=None,
                               fairness=85, tolerance=None, attempts=None, accept=None, shore=None, groups=None):
    guardrails.check_templates_exist([t for t, c in counts.items() if c > 0])
    items = [t for t, c in counts.items() for _ in range(c)]
    candidates_fn, place_fn = _site_candidates_and_placer(m, width, height, border, clear_from_starts,
                                                           local_band, spacing, rivers, accept, shore)
    return fair_placement.place_fair_retrying(
        items, starts, candidates_fn, place_fn, min_separation,
        get_objects=m.objects, set_objects=m.set_objects,
        clear_from_starts=clear_from_starts, seed=seed, fairness=fairness, tolerance=tolerance, attempts=attempts,
        avoid_points=lair_positions, avoid_clearance=LAIR_CLEARANCE, groups=groups, apart=SAME_KIND_APART,
        own=CONTESTED)


fairness_report = fair_placement.fairness_report
check_fairness = fair_placement.check_fairness


def place_sites_mirrored(m, starts, center, frames, share, counts, width, height, border, lair_positions=(),
                         seed=None, accept=None, clear_from_starts=350, local_band=1100):
    """Objective symmetry at 100: the same sites in the same places for every
    share of the map (fair_placement.place_mirrored). Ports are left to the
    caller - they go wherever the lake shore is."""
    land = {k: v for k, v in counts.items() if k != 'ShipWright'}
    guardrails.check_templates_exist([t for t, c in land.items() if c > 0])
    items = [t for t, c in land.items() for _ in range(c)]
    return fair_placement.place_mirrored(
        items, starts, center, frames,
        lairs.share_candidates(width, height, border, starts, share, clear_from_starts, local_band, accept),
        accept or (lambda x, y: True),
        place_fn=lambda kind, x, y: neutral_site(m, kind, x, y, angle=0.0),
        min_separation_fn=min_separation, clear_from_starts=clear_from_starts, seed=seed,
        avoid_points=lair_positions, avoid_clearance=LAIR_CLEARANCE, apart=SAME_KIND_APART)
