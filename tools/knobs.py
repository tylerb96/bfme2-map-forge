"""Settings check: does every dial and knob do what the GUI says it does?

Generates small sets of maps that differ in one setting only (same spot, same
seed) and checks the setting had the effect it should - not just that the map
was made. Run it after changing the generator, alongside tools/smoke.py:

    local\\winvenv\\Scripts\\python tools\\knobs.py            # every check (280 maps, ~20 min on 16 cores)
    local\\winvenv\\Scripts\\python tools\\knobs.py water forest # only checks whose name contains these

Exits non-zero if any check fails. Needs the game data read once (start the
app, or `python run.py --check`).
"""
import math
import os

# Many maps in processes side by side: a couple of noise threads each
# (generation/fastnoise.py), not a full set per process.
os.environ.setdefault('BFME2_FBM_WORKERS', '2')
import sys
import time
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'src'), os.path.join(ROOT, 'vendor', 'bfme2-map-studio', 'src')):
    sys.path.insert(0, p)

_TREE_CAP = 1150     # vegetation.TREE_CAP (the game draws at most ~1,200 trees), kept here so the checks import nothing

SPOTS = dict(rohan=(.565, .37), mirkwood=(.655, .58), moria=(.51, .545),      # region centres on the War of the Ring board
             mordor=(.83, .28), shire=(.325, .615))


def _make(job):
    """One map in a worker process -> the numbers the checks look at."""
    import companion  # noqa: F401  (sets the toolkit's cache mode)
    import numpy as np
    from shapely.geometry import Polygon
    from companion.generation import pipeline, terrain, underground

    key, spot, players, teams, fairness, seed, opts = job
    symmetry = opts.pop('symmetry', None)
    lair_requests, site_requests = opts.pop('lair_requests', None), opts.pop('site_requests', None)
    underground.FORCE_LAYOUT = opts.pop('ug_layout', None)
    from companion.generation import layouts
    layouts.FORCE = opts.pop('layout', None)      # a check of the ring's own behaviour keeps the ring (layouts.py)
    retry = opts.pop('retry', False)          # the balance retry players get (off by default: speed)
    captured = {}
    for mod in (terrain, underground):
        original = mod.build

        def wrap(*a, _original=original, **k):
            captured['t'] = _original(*a, **k)
            return captured['t']
        mod.build = wrap
    cx, cy = SPOTS[spot]
    poly = Polygon([(cx - .004, cy - .006), (cx + .004, cy - .006), (cx + .004, cy + .006), (cx - .004, cy + .006)])
    r = pipeline.generate(poly, player_count=players, teams=teams, fairness=fairness, seed=seed,
                          options=pipeline.Options(**opts), balance_retry=retry, symmetry=symmetry,
                          lair_requests=lair_requests, site_requests=site_requests)
    t = captured['t']
    water_facts = _water_facts(r, t)
    b = t.border
    z = t.z[b:-b, b:-b]
    water = (z < t.water_level) if t.water_level is not None else np.zeros(z.shape, bool)
    return key, dict(
        landform=r.features.get('landform'), atmosphere=r.features.get('atmosphere'),
        realm=r.features.get('realm', 'surface'), lakes=sum(1 for lk in r.lakes if not lk.get('tarn')),
        rivers=[x['kind'] for x in r.placed_rivers],
        water=float(water.mean()), zstd=float(z.std()), trees=r.vegetation.get('tree_buffer', 0),
        planned=r.features.get('planned', {}), features=r.features, roads=r.roads,
        lairs=len(r.placed_lairs), lairs_wanted=sum(r.lair_counts.values()),
        farms=[sum(1 for *_, s in r.farms if s == i) for i in range(players)],
        spread=r.checks.get('territory_spread'), income=r.checks.get('income_spread'), connected=r.checks.get('starts_connected'),
        unreachable=r.checks.get('farm_sites_unreachable', 0), camera=_camera(r.map),
        mirror=_rotation_score(t, players if not teams else len(teams)),
        mirror_pairs=_rotation_score(t, players // 2) if not teams and players == 6 else None,
        starts=[tuple(s) for s in r.starts], center=(t.width * 5.0, t.height * 5.0), **water_facts,
        walk_spread=_walk_spread(r), varied=bool(getattr(t, 'varied', False)),
        cliff=_cliff_share(r), cliff_inside=_cliff_share(r, 40), rock=r.features.get('rock'), ini=r.ini,
        rock_mirror=_rock_mirror(t, players if not teams else len(teams)),
        sea_mirror=_mask_mirror(t, getattr(t, 'sea', None), players if not teams else len(teams)),
        landmass=r.features.get('landmass'), sea=float(getattr(t, 'sea', np.zeros(1, bool)).mean()),
        ports=_ports_by_owner(r, t, teams), by_sea=r.checks.get('by_sea'), port_sail=_port_sail(r, t),
        pocket=_pocket(t), exit_width=_exit_width(t, r.starts),
        pass_widths=[w_['width'] for w_ in ((getattr(t, 'form', None) or {}).get('pocket') or {}).get('ways', [])],
        extent=tuple(r.extent),
        lair_kinds=_tally(k for k, *_ in r.placed_lairs), site_kinds=_tally(k for k, *_ in r.placed_sites),
        templates=_tally(o['template'] for o in r.map.objects()),
        digest=_digest(t, r), seed=r.seed,
        natural=_natural(t, fairness, players, teams), arc=_arc(t),
        across=_across(t, teams) if opts.get('landmass') == 'island_chain' else None,
        lair_spots=[(k, x, y) for k, x, y, *_ in r.placed_lairs],
        site_spots=[(k, x, y) for k, x, y, *_ in r.placed_sites if k != 'ShipWright'],
        same_kinds=_same_kinds(r, teams), warnings=list(r.warnings),
        leaned=sum('geography' in str(d) for d in r.odds),
        bare=_digest(t, r, without='ExpansionLocatorTemplate'))


def _across(t, teams):
    from companion.generation import flowmeasure
    return flowmeasure.across(t, t.starts, teams)[0]


def _tally(items):
    out = {}
    for k in items:
        out[k] = out.get(k, 0) + 1
    return out


def _digest(t, r, without=None):
    """A fingerprint of the map: its heights and every object's type and place (but those of the template `without`)."""
    import hashlib
    h = hashlib.sha256(t.z.round(2).tobytes())
    for o in r.map.objects():
        if o['template'] == without:
            continue
        h.update(f"{o['template']}{o['x']:.1f}{o['y']:.1f}".encode())
    return h.hexdigest()


def _water_facts(r, t):
    """What the water turned out to be, measured the way the game sees it."""
    import numpy as np
    from mapworkshop.mapkit import pathing
    grid = pathing.terrain_grid(r.map)             # the game's own cells: 1 shallow water, 7 deep
    ex = min(t.width, t.height) * 10.0
    lakes = [dict(r=lk['radius'] / ex, tarn=bool(lk.get('tarn')), moat=bool(lk.get('moat'))) for lk in r.lakes]
    deep_shares = []
    for lk in r.lakes:
        if lk.get('moat'):
            continue
        cx, cy = lk['center']
        yy, xx = np.indices(grid.shape)
        away = np.hypot(xx * 10 + 5 - cx, yy * 10 + 5 - cy)
        water = (grid == 1) | (grid == 7)
        inside = away < lk['radius'] * .75
        wet = inside & water
        if lk.get('central') and 30 < wet.sum() < .1 * inside.sum():
            # Roads may cut a great lake into pools round a dry middle, and only their shallow tips reach inside: then
            # each pool as far as the lake's own radius (wm-lake-4p 2026-12-23: tips 66% deep, 4% of the disc; the
            # pools 88%). No further: past it a neighbouring pool joins in.
            from companion.generation.fastflood import flood
            near = water & (away < lk['radius'])
            wet = flood(near, [(int(r_), int(c_)) for r_, c_ in zip(*np.nonzero(wet))])
        if wet.sum() > 30:
            deep_shares.append(float((grid[wet] == 7).mean()))
    road_deep = 0
    if t.water_level is not None:
        from companion.generation.terrain import resample
        deck = getattr(t, 'deck', None)            # a bridge's deck carries the road: the water under it is deep by design
        for line in t.corridors:
            for px, py in resample(line, 20.0):
                cell = t.cell(px, py)
                road_deep += bool(t.deep[cell]) and not (deck is not None and deck[cell])
    wet = (grid == 1) | (grid == 7)
    return dict(lake_list=lakes, lake_deep=min(deep_shares) if deep_shares else None,
                wet_deep=float((grid[wet] == 7).mean()) if wet.any() else None,
                marsh=bool(getattr(t, 'marsh', False)), road_deep=road_deep)


def _walk_spread(r):
    """Spread of the walkable ground each base has (its nearest-base cells
    the game's walk grid lets an army cross), relative to the mean: 0 when
    every base has as much. Counted, not as a share of each base's cells -
    on a map with a mountain frame those include unequal square corners."""
    import numpy as np
    from mapworkshop.mapkit import pathing
    if len(r.starts) < 2:
        return None
    g = pathing.terrain_grid(r.map)
    walk = (g == 0) | (g == 1)
    yy, xx = np.indices(g.shape)
    owner = np.stack([np.hypot(xx * 10 + 5 - x, yy * 10 + 5 - y) for x, y in r.starts]).argmin(0)
    counts = [float((walk & (owner == i)).sum()) for i in range(len(r.starts))]
    return (max(counts) - min(counts)) / (sum(counts) / len(counts))


def _rock_mirror(t, n):
    """How much of the impassable rock lands on rock again when the map is
    turned by each multiple of 2pi/n about the centre (lowest of them):
    1 when every share has the same rock."""
    return _mask_mirror(t, getattr(t, 'rock', None), n)


def _mask_mirror(t, rock, n):
    """_rock_mirror for any mask (the rock, the sea)."""
    import numpy as np
    if rock is None or n < 2 or not rock.any() or getattr(t, 'below', False):
        return None
    h, w = rock.shape
    cx, cy = w / 2, h / 2
    ys, xs = np.nonzero(rock)
    # Only inside the playing circle: beyond it a square's corners are rock
    # however the map is shared, and a corner turned lands mid-edge.
    inner = np.hypot(xs - cx, ys - cy) < min(h, w) / 2 - t.border - 30
    ys, xs = ys[inner], xs[inner]
    scores = []
    for k in range(1, n):
        a = 2 * math.pi * k / n
        rx = np.rint(cx + (xs - cx) * math.cos(a) - (ys - cy) * math.sin(a)).astype(int)
        ry = np.rint(cy + (xs - cx) * math.sin(a) + (ys - cy) * math.cos(a)).astype(int)
        ok = (rx >= 0) & (ry >= 0) & (rx < w) & (ry < h)
        near = np.zeros(rock.shape, bool)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                near |= np.roll(np.roll(rock, dy, 0), dx, 1)
        if ok.any():
            scores.append(float(near[ry[ok], rx[ok]].mean()))
    return min(scores) if scores else None


def _cliff_share(r, inset=0):
    """Share of the map the game's walk grid marks as cliff (impassable terrain); `inset`: leaving out that many cells
    along the edge, where every map's rim rises."""
    from mapworkshop.mapkit import pathing
    g = pathing.terrain_grid(r.map)
    return float((g[inset:g.shape[0] - inset, inset:g.shape[1] - inset] == 2).mean())


def _camera(m):
    from mapworkshop.formats import sections
    value = sections.read(m, 'WorldInfo')
    props = value['properties'] if isinstance(value, dict) and 'properties' in value else value
    return next((v for k, _, v in props if k == 'cameraMaxHeight'), None)


def _rotation_score(t, n):
    """Lowest height correlation between the map and itself turned by each
    multiple of 2pi/n about the centre: ~1 when every base's ground is the same."""
    import numpy as np
    if n < 2:
        return None
    h, w = t.z.shape
    cx, cy = w * 5.0, h * 5.0
    pts = np.random.default_rng(1).uniform(.2, .8, (4000, 2)) * [w * 10, h * 10]

    def sample(x, y):
        return t.z[np.clip((y / 10).astype(int), 0, h - 1), np.clip((x / 10).astype(int), 0, w - 1)]
    scores = []
    for k in range(1, n):
        a = 2 * math.pi * k / n
        rx = cx + (pts[:, 0] - cx) * math.cos(a) - (pts[:, 1] - cy) * math.sin(a)
        ry = cy + (pts[:, 0] - cx) * math.sin(a) + (pts[:, 1] - cy) * math.cos(a)
        inside = (rx > t.border * 10) & (ry > t.border * 10) & (rx < (w - t.border) * 10) & (ry < (h - t.border) * 10)
        scores.append(float(np.corrcoef(sample(pts[inside, 0], pts[inside, 1]), sample(rx[inside], ry[inside]))[0, 1]))
    return min(scores)


def _ring_error(r):
    """How far the bases are from a regular ring: spread of their distances
    from the centre plus spread of the angles between neighbours (world units)."""
    import statistics
    cx, cy = r['center']
    d = [math.dist(s, (cx, cy)) for s in r['starts']]
    a = sorted(math.atan2(y - cy, x - cx) for x, y in r['starts'])
    steps = [(b - a_) for a_, b in zip(a, a[1:] + [a[0] + 2 * math.pi])]
    return statistics.pstdev(d) + statistics.pstdev(steps) * statistics.mean(d)


def _mirrored_share(spots, starts, center, heads):
    """Fraction of spots that have a copy, of the same kind, at the same
    distance and angle from every other share's base (`heads`: the index of
    each share's first base; angle measured from its heading to the middle)."""
    if not spots:
        return None
    cx, cy = center
    frames = [(starts[i], math.atan2(cy - starts[i][1], cx - starts[i][0])) for i in heads]

    def copies_from(kind, x, y, source):
        (ox, oy), h = frames[source]
        for (bx, by), hk in frames:
            a = hk - h
            qx = bx + (x - ox) * math.cos(a) - (y - oy) * math.sin(a)
            qy = by + (x - ox) * math.sin(a) + (y - oy) * math.cos(a)
            # Within fair_placement.NUDGE (200): a copy may shift to usable ground.
            if not any(k2 == kind and math.dist((qx, qy), (x2, y2)) < 215 for k2, x2, y2 in spots):
                return False
        return True
    # A spot needn't be nearest the base it was copied from: try each as its source.
    good = sum(any(copies_from(kind, x, y, k) for k in range(len(frames))) for kind, x, y in spots)
    return good / len(spots)


def _processes():
    from companion.generation.fastnoise import map_processes
    return map_processes()


def job(key, spot='rohan', players=4, teams=None, fairness=60, seed=777, **opts):
    return (key, spot, players, teams, fairness, seed, opts)


# Each check: (name, [jobs], test(maps) -> problem text or None)
CHECKS = [
    ('water: great lake adds a lake on every landform',
     [job(f'lake-{lf}', water='lake', landform=lf) for lf in ('hill', 'plateau', 'crater', 'open')]
     + [job('lake-none', water='none')],
     lambda m: next((f'{k}: no lake' for k in m if k.startswith('lake-') and k != 'lake-none' and m[k]['lakes'] == 0), None)),
    ('water: rivers & lakes has more lakes than rivers & fords',
     [job('w-rivers', water='rivers'), job('w-lakes', water='lakes')],
     lambda m: None if m['w-lakes']['lakes'] > m['w-rivers']['lakes'] else
     f"lakes {m['w-lakes']['lakes']} vs rivers {m['w-rivers']['lakes']}"),
    ('water: none means dry; streams are streams, rivers include a river',
     [job('w-none', water='none'), job('w-streams', water='streams'), job('w-rivs', water='rivers')],
     lambda m: 'water on a dry map' if m['w-none']['water'] > 0 else
     f"streams gave {m['w-streams']['rivers']}" if not m['w-streams']['rivers'] or set(m['w-streams']['rivers']) != {'stream'}
     else f"rivers gave {m['w-rivs']['rivers']}" if 'river' not in m['w-rivs']['rivers'] else None),
    ('water: every choice delivers its feature on every kind of map',
     [job(f'wm-{w}-{tag}', water=w, **cfg) for w in ('streams', 'rivers', 'braided', 'lakes', 'lake', 'pools', 'marsh')
      for tag, cfg in (('2p', dict(players=2)), ('3p', dict(players=3)), ('4p', dict(fairness=100, landform='open')),
                       ('3v3', dict(players=6, teams=[3, 3])), ('4v4', dict(players=8, teams=[4, 4], landform='ridges')),
                       ('8p', dict(players=8, landform='canyon')))],
     lambda m: _water_matrix(m)),
    ('fairness: mirrored ground for every player count at 100',
     # (no water: where a hill leaves no room for a river per share, one river crosses the map and the turned map differs)
     [job(f'mirror-{n}', players=n, fairness=100, rock='none', water='none') for n in (2, 3, 4, 5, 6, 7, 8)],
     lambda m: next((f'{k}: {m[k]["mirror"]:.2f}' for k in m if m[k]['mirror'] < .9), None)),
    ('fairness: lower fairness is less mirrored',
     # (square: a turn of a rectangle isn't the rectangle - mirroring is measured on squares)
     [job('f0', fairness=0, landform='open', water='none', shape='square', layout='ring'),
      job('f60', fairness=60, landform='open', water='none', shape='square', layout='ring'),
      job('f100', fairness=100, landform='open', water='none', shape='square')],
     # Below Mirror the land isn't folded (fold 1 at 0 and at 60 alike), so their order is chance - on a flat map one
     # small tier swung 60's score from .2 to .74 (dev/next) or to .07 (2026-12-02, local/scratch/mirror_stage.py).
     # What the dial promises: Mirror clearly mirrored, the lower settings clearly not.
     lambda m: None if m['f100']['mirror'] > max(m['f0']['mirror'], m['f60']['mirror']) + .4 else
     f"f0 {m['f0']['mirror']:.2f}, f60 {m['f60']['mirror']:.2f}, f100 {m['f100']['mirror']:.2f}"),
    # (by what the land earns, not by landmass: owner 2026-12-25; the bar the generator keeps a map at, pipeline.GOOD_ENOUGH)
    ('fairness: income within 15% for 3-7 players at 100',
     [job(f'terr-{n}', players=n, fairness=100, retry=True) for n in (3, 5, 6, 7)],
     lambda m: next((f'{k}: {m[k]["income"]}' for k in m if m[k]['income'] is None or m[k]['income'] > .15), None)),
    ('forest: more forest, more trees; none means nearly none',
     [job(f'forest-{v}', forest=v) for v in (0, 25, 50, 75, 100)],
     lambda m: 'not rising: ' + str([m[f'forest-{v}']['trees'] for v in (0, 25, 50, 75, 100)])
     # (rising, or both at the game's tree limit: past it the woods spread with their trees further apart - the
     # count can't rise; vegetation.TREE_CAP. Reached at 75% since farm sites stopped clearing woods, 2026-12-11.)
     if not all(m[f'forest-{a}']['trees'] < m[f'forest-{b}']['trees'] or m[f'forest-{a}']['trees'] >= _TREE_CAP - 10
                for a, b in ((0, 25), (25, 50), (50, 75), (75, 100)))
     else (f"{m['forest-0']['trees']} trees at 0%" if m['forest-0']['trees'] > 60 else None)),
    ('settlements & ruins: each slider only moves its own features, never down',
     [job(f's{v}', settlements=v) for v in (0, 100, 200, 300)] + [job(f'r{v}', ruins=v) for v in (0, 300)],
     lambda m: _sliders(m)),
    ('signature places: More gives one for sure or says why not, None gives neither them nor a mountain hold',
     [job(f'sig-{v}-{k}', spot=s, seed=4100 + k, signature=v, realm='surface') for v in ('auto', 'more')
      for k, s in enumerate(('rohan', 'moria', 'shire', 'mordor', 'mirkwood'))]
     + [job(f'sig-none-{k}', spot=s, seed=4100 + k, signature='none', realm='surface')
        for k, s in enumerate(('rohan', 'moria'))],
     lambda m: _signature(m)),
    ('relief: changes roughness, not the landform',
     [job(f'relief-{v}', relief=v) for v in ('flat', 'rolling', 'hilly', 'mountainous')],
     lambda m: ('landform changed: ' + str({k: v['landform'] for k, v in m.items()}))
     if len({v['landform'] for v in m.values()}) > 1 else
     (None if all(m[f'relief-{b}']['zstd'] > 1.05 * m[f'relief-{a}']['zstd']
                  for a, b in (('flat', 'rolling'), ('rolling', 'hilly'), ('hilly', 'mountainous')))
      else 'roughness not rising clearly: ' + str({k: round(v['zstd']) for k, v in m.items()}))),
    ('island chain: a free-for-all reaches across it, not only the next island',
     [job(f'chain-{n}-{f}', players=n, fairness=f, seed=5000, landmass='island_chain') for n, f in
      ((4, 60), (4, 90), (5, 40), (6, 60), (8, 60), (8, 10))],
     lambda m: (lambda a: None if min(a.values()) >= .7 and sum(a.values()) / len(a) >= .93 else f'pairs joined: {a}')(
         {k: v['across'] for k, v in m.items() if v['across'] is not None})),
    ('landform: every choice is honoured',
     [job(f'lf-{lf}', landform=lf) for lf in ('basin', 'ridges', 'terraces', 'canyon', 'vales', 'dunes', 'drumlins',
                                                'badlands', 'highground')],
     lambda m: next((f'{k} gave {v["landform"]}' for k, v in m.items() if v['landform'] != k[3:]), None)
     or next((f'{k}: {v["water"]:.0%} of the map flooded' for k, v in m.items() if v['water'] > .15), None)),
    # Owner 2026-11-29: the smaller side of an uneven game may have less land if it gets help.
    ('help for the smaller side: Some adds an Outpost per small base, Lots two and towers at the pocket passes',
     [job(f'ud-{v}', players=8, teams=[5, 3], underdog=v) for v in ('auto', 'some', 'lots')],
     lambda m: 'Some adds no outposts' if m['ud-some']['site_kinds'].get('Outpost', 0) - m['ud-auto']['site_kinds'].get('Outpost', 0) < 3
     else 'Lots adds fewer than Some' if m['ud-lots']['site_kinds'].get('Outpost', 0) - m['ud-auto']['site_kinds'].get('Outpost', 0) < 6
     else 'Lots has no tower at the passes' if not m['ud-lots']['site_kinds'].get('RuinedTower') else None),
    # Owner 2026-12-12: the bases' layout as a choice (Base layout); a pick is honoured where it fits, at any dial,
    # and one that can't work is replaced and said so.
    ('base layout: every pick is honoured where it fits, and a misfit is said plainly',
     [job(f'bl-{v}', players=6, base_layout=v) for v in ('free', 'grid', 'dice', 'rows')]
     + [job('bl-grid-90', players=6, fairness=90, base_layout='grid'),
        job('bl-camps', players=6, teams=[2, 2, 2], landmass='continent', base_layout='camps'),
        job('bl-misfit', players=5, base_layout='grid')],
     lambda m: next((f"{k} laid out as {v['features'].get('layout')}" for k, v in m.items()
                     if k.startswith('bl-') and k not in ('bl-camps', 'bl-misfit')
                     and v['features'].get('layout') != {'rows': 'stagger'}.get(k.split('-')[1], k.split('-')[1])), None)
     or (f"team camps laid out as {m['bl-camps']['features'].get('team_layout')}"
         if m['bl-camps']['features'].get('team_layout') != 'camps' else None)
     or ('a grid for 5 players was not explained' if not any('base layout was not used' in w for w in m['bl-misfit']['warnings'])
         else None)),
    ('roads, atmosphere, camera',
     [job('roads-none', roads='none'), job('roads-trails', roads='trails'), job('roads-roads', roads='roads'),
      job('atmo-snow', atmosphere='snow'), job('atmo-shadow', atmosphere='shadow'), job('cam', camera_height=1200.0)],
     lambda m: 'roads=none has roads' if m['roads-none']['roads'].get('road_segments') or m['roads-none']['roads'].get('trail_segments')
     else 'trails has roads' if m['roads-trails']['roads'].get('road_segments')
     else 'roads has none' if not m['roads-roads']['roads'].get('road_segments')
     else 'snow not applied' if m['atmo-snow']['atmosphere'] != 'snow'
     else 'shadow is not a Mordor sun' if not str(m['atmo-shadow']['atmosphere']).startswith('sun:')
     else f"camera {m['cam']['camera']}" if m['cam']['camera'] != 1200.0 else None),
    ('realm & caverns',
     [job('ug-surface', spot='moria', realm='surface')] + [job(f'ug-{v}', spot='moria', realm='underground', cave=v)
                                                           for v in ('abyss', 'lake', 'halls')],
     lambda m: 'surface went underground' if 'underground' in str(m['ug-surface']['realm'])
     else next((f'{k}: {v["realm"]}' for k, v in m.items() if k != 'ug-surface' and k[3:] not in str(v['realm'])), None)
     or (None if m['ug-lake']['water'] > .01 else f"underground lake covers {m['ug-lake']['water']:.1%}")),
    ('symmetry: terrain dial mirrors the ground only near the top (free-for-all and teams)',
     [job(f'st-{v}', symmetry=dict(terrain=v), landform='open', water='none', rock='none', landmass='continent')
      for v in (0, 50, 100)]
     + [job(f'st-teams-{v}', teams=[2, 2], symmetry=dict(terrain=v), rock='none', landmass='continent', water='none')
        for v in (0, 100)],
     # Owner (2026-11-27): copies only above ~85 - at 50 the land is as free as at 0.
     lambda m: None if (m['st-0']['mirror'] < .4 and m['st-50']['mirror'] < .4 and m['st-100']['mirror'] > .85
                        and m['st-teams-100']['mirror'] > .85 and m['st-teams-0']['mirror'] < .6)
     else 'mirror scores ' + str({k: round(v['mirror'], 2) for k, v in m.items()})),
    ('look: varied fair maps look different yet stay balanced',
     [job(f'look-{lk}-{n}', players=n, landform=lf, symmetry=dict(terrain=90, bases=100, lairs=100, sites=100), look=lk,
          landmass='continent')
      for n, lf in ((3, 'auto'), (4, 'ridges'), (6, 'auto')) for lk in ('mirrored', 'varied')],
     lambda m: _varied(m)),
    ('rock: none, some and lots compose the map, fair and connected',
     [job(f'rock-{v}-{k}', rock=v, landform='open', water='none', landmass='continent', seed=900 + k) for v in ('none', 'some', 'lots')
      for k in range(3)]
     + [job(f'rock-fair-{n}', players=n, rock='lots', fairness=100, seed=950 + n, water='none', landmass='continent') for n in (3, 4, 6)],
     lambda m: _rock(m)),
    ('farm sites: 1, 6 and 10 give that many at least, fewer let the land crowd in',
     # (one land for all three: drawn at random, 6 fell on a bay and 10 on an island, where fewer fit - 2026-12-25)
     [job(f'farm-{v}-{n}', players=n, farm_min=v, seed=1200 + n, landmass='continent') for v in (1, 6, 10) for n in (2, 4, 8)],
     lambda m: _farm_min(m)),
    ('land and sea: every kind is made, a port on every island and, elsewhere, ports only on sea worth sailing',
     [job(f'sea-{kind}-{tag}', landmass=kind, **cfg) for kind in ('island_realm', 'inland_sea', 'islands', 'island_chain')
      for tag, cfg in (('2p', dict(players=2)), ('4p', dict(players=4, fairness=100)), ('2v2', dict(players=4, teams=[2, 2])),
                       ('6p', dict(players=6)))]
     + [job('sea-continent', landmass='continent')],
     lambda m: _seas(m)),
    ('land and sea: coast, isthmus and bay keep every base joined by land and its farms, ports where worth it, mirrored when fair',
     [job(f'shore-{kind}-{tag}', landmass=kind, seed=1250 + k, **cfg) for kind in ('coast', 'isthmus', 'bay')
      for k, (tag, cfg) in enumerate((('2p', dict(players=2, fairness=100)), ('3p', dict(players=3, fairness=100)),
                                      ('4p', dict(players=4)), ('2v2', dict(players=4, teams=[2, 2], fairness=100)),
                                      ('1v2', dict(players=3, teams=[1, 2]))))],
     lambda m: _shores(m)),
    ('uneven teams: the smaller side gets a pocket with few passes, from the Terrain dial',
     [job(f'pocket-{a}v{b}', players=a + b, teams=[a, b], landmass='continent', seed=1300 + a * 10 + b)
      for a, b in ((3, 5), (2, 4), (1, 3))]
     + [job('pocket-wild', players=8, teams=[3, 5], landmass='continent', symmetry=dict(terrain=10), seed=1335)],
     lambda m: _pockets(m)),
    ('fairness: at Balanced every share gets the same kinds of sites and lairs',
     [job(f'kinds-{tag}', players=p, teams=tm, fairness=60, seed=1500 + 10 * k, landmass='continent', realm='surface')
      for k, (tag, p, tm) in enumerate((('3p', 3, None), ('4p', 4, None), ('6p', 6, None), ('8p', 8, None), ('2v2', 4, [2, 2]),
                                       ('3v3', 6, [3, 3])))],
     lambda m: _fair_kinds(m)),
    ("uneven teams: the lone side's way out stays open past lakes, seas and rivers",
     [job(f'exit-{a}v{b}-{tag}', players=a + b, teams=[a, b], seed=1400 + a * 10 + k, realm='surface', **cfg)
      for a, b in ((4, 1), (5, 1), (7, 1))
      for k, (tag, cfg) in enumerate((('inland', dict(landmass='inland_sea')), ('bay', dict(landmass='bay')),
                                      ('lake', dict(landmass='continent', water='lake'))))],
     lambda m: _exits(m)),
    ('underground water: deep lakes and pools, waterfalls into them and into the chasms',
     [job(f'ugw-{c}-{k}', spot='moria', realm='underground', cave=c, seed=1400 + k) for c in ('lake', 'abyss') for k in range(2)],
     lambda m: _underground_water(m)),
    ('symmetry: fortress dial scatters team bases too (2v2, 3v3, 4v4 at 0)',
     [job(f'tsb-{a}-{b}', players=2 * a, teams=[a, a], symmetry=dict(bases=b), seed=1500 + a) for a in (2, 3, 4)
      for b in (0, 100)],
     lambda m: next((f'{a}v{a}: bases moved only {moved:.0f} on average at 0' for a in (2, 3, 4)
                     for moved in [sum(math.dist(p, q) for p, q in zip(m[f'tsb-{a}-0']['starts'], m[f'tsb-{a}-100']['starts']))
                                   / (2 * a)] if moved < 400), None)
     or next((f'{k}: cut off' for k, v in m.items() if not v['connected']), None)),
    ('natural shapes: no stamped circles, equal scallops or twins (tools/natural.py)',
     [job(f'nat-{k}', players=pl, fairness=f, seed=1600 + k, **o) for k, (pl, f, o) in enumerate([
         (2, 85, dict(water='pools')), (4, 10, dict(water='lakes')), (3, 100, dict(water='lake')),
         (6, 50, dict(landmass='island_realm')), (4, 85, dict(landmass='inland_sea')),
         (4, 85, dict(landmass='island_chain')), (2, 10, dict(rock='lots')), (8, 85, dict(rock='lots')),
         (3, 50, dict(water='marsh')), (5, 85, dict(landmass='islands')), (3, 85, dict(landmass='coast')),
         (2, 85, dict(landmass='isthmus')), (4, 100, dict(landmass='bay'))])]
    # Uneven teams: the small side's pocket wall must not be a ring (natural.pocket_spread).
    + [job(f'nat-pk-{k}', players=pl, teams=tm, fairness=f, seed=1650 + k) for k, (pl, tm, f) in enumerate([
        (5, [4, 1], 85), (5, [3, 2], 60)])],
     lambda m: _natural_check(m)),
    ('underground layouts: every plan is playable (ring, crossroads, mine workings, caverns, dwarf city)',
     [job(f'ugl-{lay}-{n}', spot='moria', realm='underground', players=n, ug_layout=lay, seed=1700 + n)
      for lay in ('ring', 'crossroads', 'veins', 'caverns', 'city') for n in (2, 5)],
     lambda m: next((f'{k}: {v["realm"]}' for k, v in m.items() if k.split('-')[1] not in str(v['realm'])
                     and not (k.startswith('ugl-ring') and v['realm'])), None)
     or next((f'{k}: cut off or {v["unreachable"]} farm sites unreachable' for k, v in m.items()
              if not v['connected'] or v['unreachable']), None)
     or next((f'{k}: farms {v["farms"]}' for k, v in m.items() if min(v['farms']) < 6), None)
     or next((f'{k}: {v["lairs"]}/{v["lairs_wanted"]} lairs' for k, v in m.items() if v['lairs'] < .7 * v['lairs_wanted']), None)),
    ('weather: rain is a light shower; the camera defaults to 650',
     [job('rain', atmosphere='rain'), job('cam-default')],
     lambda m: _rain(m)),
    ('symmetry: fortress dial scatters the bases',
     [job(f'sb-{v}', symmetry=dict(bases=v), shape='square', layout='ring') for v in (0, 50, 100)],   # (a ring, not an oval)
     lambda m: None if (_ring_error(m['sb-100']) < 5 and _ring_error(m['sb-50']) > 100
                        and _ring_error(m['sb-0']) > _ring_error(m['sb-50']))
     else 'ring error ' + str({k: round(_ring_error(v)) for k, v in m.items()})),
    ('symmetry: lair and objective dials give every share the same play at 100',
     [job(f'sl-{v}', symmetry=dict(lairs=v, sites=v)) for v in (0, 100)]
     + [job('sl-p3', players=3, symmetry=dict(lairs=100, sites=100)),
        job('sl-teams', teams=[2, 2], symmetry=dict(terrain=100, bases=100, lairs=100, sites=100))],
     lambda m: _copies(m)),
    ('towers: typed counts placed or explained, never in a base; fair maps alike for every base; None is none',
     [job('tw-fair', fairness=90, towers=4), job('tw-wild', fairness=10, seed=4242, towers=4),
      job('tw-none', fairness=10, seed=4242, towers=0)],
     lambda m: _towers(m)),
    ('cave rules: underground maps carry them in map.ini (Off: none), never a surface map; the map itself the same',
     [job('cr-on', players=2, realm='underground'), job('cr-off', players=2, realm='underground', cave_rules=False),
      job('cr-surf', players=2, realm='surface')],
     lambda m: _cave_rules(m)),
    ('map size: small < medium < large < huge',
     [job(f'size-{v}', map_size=v) for v in ('small', 'medium', 'large', 'huge')],
     lambda m: None if [m[f'size-{v}']['extent'][0] for v in ('small', 'medium', 'large', 'huge')]
     == sorted({m[f'size-{v}']['extent'][0] for v in ('small', 'medium', 'large', 'huge')})
     else f"widths {[m[f'size-{v}']['extent'][0] for v in ('small', 'medium', 'large', 'huge')]}"),
    ('lair and site counts: typed counts are honoured, crowded ones squeezed in clear of the bases',
     [job('count-typed', lair_requests=dict(CaveTrollLair=3, WargLair=2, SpiderLair=0),
          site_requests=dict(Inn=2, Outpost=1, SignalFire=0)),
      job('count-typed-mirror', fairness=100, lair_requests=dict(WargLair=6)),
      job('count-crowded', players=2, map_size='small', lair_requests=dict(CaveTrollLair=8, WargLair=6, FireDrakeLair=4)),
      job('count-crowded-6', players=6, map_size='small', lair_requests=dict(SpiderLair=10, BarrowWightLair=10))],
     lambda m: _counts(m)),
    ('seed: the same seed and settings give the same map; another seed another',
     [job('seed-a', seed=4242), job('seed-b', seed=4242), job('seed-c', seed=4243),
      job('seed-ug-a', spot='moria', realm='underground', seed=99), job('seed-ug-b', spot='moria', realm='underground', seed=99),
      # a map the balance retry made (shire 4247: the first try is lopsided, the second wins) gives back the seed it
      # was asked for - from the winning try's own seed it could try again and keep another map (0.9.9.2)
      job('seed-retry', spot='shire', seed=4247, retry=True)],
     lambda m: 'same seed, different maps' if m['seed-a']['digest'] != m['seed-b']['digest']
     else 'same seed, different underground maps' if m['seed-ug-a']['digest'] != m['seed-ug-b']['digest']
     else f"a retried map gave back seed {m['seed-retry']['seed']}, not 4247" if m['seed-retry']['seed'] != 4247
     else 'another seed gave the same map' if m['seed-a']['digest'] == m['seed-c']['digest'] else None),
    ('region: each region dresses the map its own way',
     [job(f'region-{k}', spot=k, seed=31) for k in ('rohan', 'mirkwood', 'mordor', 'shire')],
     lambda m: _regions(m)),
    ('lair nests: rare by chance, made when required; never within a guard of a base',
     [job(f'nest-{i}', spot=('rohan', 'mirkwood', 'shire', 'mordor')[i % 4], players=(2, 3, 4, 6)[i % 4],
          fairness=(60, 85, 100)[i % 3], seed=500 + i) for i in range(16)]
     + [job(f'nestreq-{i}', players=(2, 4)[i], fairness=60, seed=520 + i, nests=2) for i in range(2)]
     + [job(f'neststep-{n}-{i}', players=4, fairness=60, seed=530 + i, nests=n) for n in (0, 2, 4) for i in range(2)],
     lambda m: _nests(m)),
    ('most lairs: Auto never makes more than that, typed counts are not capped',
     [job(f'cap-{n}-{f}', players=6, fairness=f, seed=610 + n, max_lairs=n) for n, f in ((0, 60), (3, 10), (3, 60), (8, 60), (3, 100))]
     + [job('cap-free', players=6, fairness=60, seed=618, max_lairs=40),
        job('cap-typed', players=4, fairness=60, seed=619, max_lairs=2, lair_requests=dict(WargLair=5))],
     lambda m: next((f"{k}: {v['lairs']} lairs" for k, v in m.items()
                     if k.split('-')[1].isdigit() and v['lairs'] > int(k.split('-')[1])), None)
     or (f"typed 5, got {m['cap-typed']['lair_kinds']}" if m['cap-typed']['lair_kinds'].get('WargLair', 0) < 5 else None)
     or (None if m['cap-free']['lairs'] > m['cap-3-60']['lairs'] else 'a cap of 40 gives no more lairs than a cap of 3')),
    ('most nests: Auto never makes more than that',
     [job('nestcap', players=2, seed=1)], lambda m: _nest_cap()),
    ('geography: at 0 the spot leans on no draw, higher leans harder',
     [job(f'geo-{v}', spot='mordor', geography=v, seed=640) for v in (0, 50, 100)], lambda m: _geography(m)),
    ('fortress sites for the computer players: none when off, the map itself the same',
     [job(f'ai-{v}-2', players=2, seed=652, ai_expansion=v == 'on') for v in ('on', 'off')]
     + [job(f'ai-on-{n}-{k}', players=n, seed=660 + k, landmass='continent') for k, n in enumerate((2, 4, 4, 6))],
     lambda m: _fortress_sites(m)),
    ('playability: connected, farms, lairs',
     [job('play-2', players=2), job('play-8', players=8), job('play-3v1', teams=[3, 1]), job('play-3v3', players=6, teams=[3, 3]),
      job('play-mirk', spot='mirkwood')],
     lambda m: next((f'{k}: cut off' for k, v in m.items() if not v['connected']), None)
     or next((f'{k}: {v["unreachable"]} farm sites unreachable' for k, v in m.items() if v['unreachable']), None)
     or next((f'{k}: farms {v["farms"]}' for k, v in m.items() if min(v['farms']) < 6), None)
     or next((f'{k}: {v["lairs"]}/{v["lairs_wanted"]} lairs' for k, v in m.items() if v['lairs'] < .8 * v['lairs_wanted']), None)),
]


def _counts(m):
    from companion.generation import lairs
    typed = m['count-typed']
    for k, v in dict(CaveTrollLair=3, WargLair=2, SpiderLair=0).items():
        if typed['lair_kinds'].get(k, 0) != v:
            return f'typed lairs {typed["lair_kinds"]}, asked {k}={v}'
    for k, v in dict(Inn=2, Outpost=1, SignalFire=0).items():
        if typed['site_kinds'].get(k, 0) != v:
            return f'typed sites {typed["site_kinds"]}, asked {k}={v}'
    if m['count-typed-mirror']['lair_kinds'].get('WargLair', 0) != 6:
        return f'mirrored map: {m["count-typed-mirror"]["lair_kinds"]} for 6 wargs typed'
    for key, asked in (('count-crowded', 18), ('count-crowded-6', 20)):
        r = m[key]
        if r['lairs'] < .85 * asked:
            return f'{key}: {r["lairs"]} of {asked} typed lairs placed'
        spots = r['lair_spots']
        for k, x, y in spots:
            gap = min(math.dist((x, y), s) for s in r['starts']) - lairs.START_SAFE - lairs.GUARD_RANGE[k]
            if gap < -1:
                return f'{key}: a {k} {gap + lairs.START_SAFE + lairs.GUARD_RANGE[k]:.0f} from a base, inside a guard reach'
        for i, (k, x, y) in enumerate(spots):
            for k2, x2, y2 in spots[i + 1:]:
                if math.dist((x, y), (x2, y2)) < 150 - 1:
                    return f'{key}: two lairs {math.dist((x, y), (x2, y2)):.0f} apart - their buildings crowd'
        if not r['connected']:
            return f'{key}: bases cut off'
    return None


def _nests(m):
    from companion.generation import lairs
    with_nest = 0
    step = [sum(m[f'neststep-{n}-{i}']['lairs'] for i in range(2)) for n in (0, 2, 4)]
    if not step[0] < step[1] < step[2]:
        return f'0, 2 and 4 nests asked for give {step} lairs'
    for key, r in m.items():
        spots = r['lair_spots']
        nested = any(math.dist((a[1], a[2]), (b[1], b[2])) < 400 for i, a in enumerate(spots) for b in spots[i + 1:])
        if key.startswith('neststep'):
            continue
        if key.startswith('nestreq'):
            if not nested:
                return f'{key}: nests were required but none was made'
            continue
        with_nest += nested
        for k, x, y in spots:
            if min(math.dist((x, y), s) for s in r['starts']) < lairs.START_SAFE + lairs.GUARD_RANGE[k] - 1:
                return f'{key}: a {k} within reach of a base'
        if not r['connected']:
            return f'{key}: bases cut off'
    # Rare by chance (about one map in five, fewer at fair dials): nests on most maps is wrong.
    return None if with_nest <= 8 else f'nests on {with_nest} of 16 maps'


def _nest_cap():
    """plan_clusters over 1,500 seeds (the draw itself; a nest is on one map in five, too rare to look for on maps)."""
    from companion.generation import lairs
    most = {}
    for cap in (0, 1, 2, 4):
        most[cap] = max(lairs.plan_clusters(dict(WargLair=14, SpiderLair=10), s, 1, max_nests=cap)[0] for s in range(1500))
    return None if most[0] == 0 and most[1] == 1 and most[2] == 2 and most[4] > 2 else f'most nests by cap: {most}'


def _geography(m):
    """Dial 0 tilts nothing; at every spot the leaning grows with the dial."""
    from companion.generation import geo_odds
    if m['geo-0']['leaned']:
        return f"the spot leaned on {m['geo-0']['leaned']} draws at 0"
    if not m['geo-100']['leaned']:
        return 'the spot leaned on no draw at 100'
    kinds = ('continent', 'island_realm', 'inland_sea', 'islands', 'island_chain', 'coast', 'isthmus', 'bay')

    def pull(point, dial):
        tilt = geo_odds.provider(point, dial)
        return max((abs(math.log(v)) for v in (tilt('land_kind', kinds) or {}).values()), default=0.0) if tilt else 0.0
    for name, point in SPOTS.items():
        by = [pull(point, d) for d in (0, 30, 60, 100)]
        if by[0] or not by[1] < by[3]:
            return f'{name}: the leaning at 0, 30, 60 and 100 is {[round(b, 2) for b in by]}'
    return None


def _fortress_sites(m):
    marks = {k: v['templates'].get('ExpansionLocatorTemplate', 0) for k, v in m.items()}
    if any(n for k, n in marks.items() if '-off-' in k):
        return f'marked when off: {marks}'
    if not any(n for k, n in marks.items() if '-on-' in k):
        return f'no map got a site: {marks}'
    return None if m['ai-on-2']['bare'] == m['ai-off-2']['bare'] else 'the setting changed the rest of the map'


def _regions(m):
    """Every pair of regions differs in what stands on the map (trees, rocks,
    creatures): at most 45% of the object types in common (measured 12-26%)."""
    keys = ('rohan', 'mirkwood', 'mordor', 'shire')
    kinds = {k: {t for t in m[f'region-{k}']['templates'] if t not in ('FarmTemplate',)} for k in keys}
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            share = len(kinds[a] & kinds[b]) / max(1, len(kinds[a] | kinds[b]))
            if share > .45:
                return f'{a} and {b} share {share:.0%} of their object types'
    return None


def _varied(m):
    # (Not 8: its fold is made of reflections, which the turn-by-one-share score can't see.)
    for n in (3, 4, 6):
        a, b = m[f'look-mirrored-{n}'], m[f'look-varied-{n}']
        if not b['varied'] or a['varied']:
            return f'{n}p: varied flag mirrored={a["varied"]} varied={b["varied"]}'
        if b['income'] is None or b['income'] > .15:
            return f'{n}p varied: income spread {b["income"]}'
        if min(b['farms']) < 6:
            return f'{n}p varied: farms {b["farms"]}'
        # (fairness goes by income, not land: owner 2026-12-25. This only catches a share that lost real ground.)
        if b['walk_spread'] > max(.08, a['walk_spread'] + .06):
            return f'{n}p varied: walkable land per base differs by {b["walk_spread"]:.3f} (mirrored {a["walk_spread"]:.3f})'
        # (Six: turned by two shares. Their streams may run at every other gap, and turned by one share even the mirrored
        # map then only matches as far as its water does: .968 against .990 by two. On 8 seeds the varied map was the less
        # alike on 7 by two shares, on 6 by one - 2026-12-26.)
        score = 'mirror_pairs' if n == 6 else 'mirror'
        if not b[score] < a[score]:
            return f'{n}p varied is no less alike than mirrored ({b[score]:.3f} vs {a[score]:.3f})'
    return None


def _rock(m):
    for k in range(3):
        none, some, lots = (m[f'rock-{v}-{k}'] for v in ('none', 'some', 'lots'))
        if none['cliff_inside'] > .03:         # (the rim at the map's edge isn't rock in play: 6.6% on a small map, 2026-12-25)
            return f'rock none still has {none["cliff_inside"]:.1%} cliff inside the rim'
        if some['cliff'] < none['cliff'] + .01 or lots['cliff'] < none['cliff'] + .01:
            return f'rock some/lots add no cliff: {none["cliff"]:.3f} {some["cliff"]:.3f} {lots["cliff"]:.3f} ({some["rock"]}, {lots["rock"]})'
        if lots['cliff'] < some['cliff'] + .01:       # (Lots gave no more than Some until 2026-12-26)
            return f'rock lots is hardly more than some: {some["cliff"]:.3f} {lots["cliff"]:.3f} ({some["rock"]}, {lots["rock"]})'
    for key, r in m.items():
        if not r['connected']:
            return f'{key}: bases cut off'
        if min(r['farms']) < 6:
            return f'{key}: farms {r["farms"]}'
        if key.startswith('rock-fair') and (r['income'] is None or r['income'] > .15 or r['walk_spread'] > .06):
            return f'{key}: income {r["income"]}, walkable share differs by {r["walk_spread"]:.3f}'
        if key.startswith('rock-fair') and r['rock_mirror'] is not None and r['rock_mirror'] < .95:
            return f'{key}: only {r["rock_mirror"]:.0%} of the rock is the same in every share'
    return None


def _farm_min(m):
    for n in (2, 4, 8):
        got = {v: min(m[f'farm-{v}-{n}']['farms']) for v in (1, 6, 10)}
        # rises: judged by the bases together (one base short of room at 10 hid three that had more, 2026-12-25); that
        # each base gets what was asked is checked below
        mean = {v: sum(m[f'farm-{v}-{n}']['farms']) / n for v in (1, 6, 10)}
        if not mean[1] < mean[6] < mean[10]:
            return f'{n}p: farm sites per base {got} do not rise with the setting'
        if got[1] < 1 or got[6] < 6 or got[10] < 9:
            return f'{n}p: farm sites per base {got} below what was asked'
    return None


def _port_sail(r, t):
    """For each port, the largest body of sailable water (km2) within 250 of it."""
    import numpy as np
    from companion.generation.fastflood import flood
    if t.water is None:
        return []
    sail = t.water & t.deep
    out = []
    for kind, x, y, *_ in r.placed_sites:
        if kind != 'ShipWright':
            continue
        r0, c0 = t.cell(x, y)
        win = sail[max(r0 - 25, 0):r0 + 26, max(c0 - 25, 0):c0 + 26]
        best, seen = 0.0, np.zeros(sail.shape, bool)
        for a, b in np.argwhere(win)[::7]:
            a, b = a + max(r0 - 25, 0), b + max(c0 - 25, 0)
            if not seen[a, b]:
                body = flood(sail, [(a, b)])
                seen |= body
                best = max(best, float(body.sum()) * 100 / 1e6)
        out.append(round(best, 2))
    return out


def _ports_ok(key, kind, r, fair=False):
    """Islands: a port on every island. Elsewhere the land joins the bases: a port only where a fleet goes somewhere
    (harbours.py) - never on less than harbours.MIN_KM2 of water a ship can sail - and on a fair map (fairness 100:
    only the guaranteed ports, every side one or none; below it a rolled port is a site like any other) never some
    sides and not others (owner 2026-12-03, W2)."""
    from companion.generation.harbours import MIN_KM2
    ports = r['ports'] or []
    if kind == 'islands':
        return None if ports and min(ports) >= 1 else f'{key}: ports per island {ports}'
    if fair and ports and min(ports) == 0 and max(ports) >= 1:
        return f'{key}: a port for some sides and not others {ports}'
    small = [a for a in r['port_sail'] if a < MIN_KM2 * .9]
    if small:
        return f'{key}: ports on water a fleet goes nowhere on ({small} km2)'
    return None


def _ports_by_owner(r, t, teams):
    """Ports on each island owner's land (teams, else players), within reach."""
    from mapworkshop.mapkit.walkable import flood
    if getattr(t, 'sea', None) is None or not t.sea.any():
        return None
    groups, k = [], 0
    for size in (teams or [1] * len(r.starts)):
        groups.append(list(range(k, k + size)))
        k += size
    walk = ~t.deep & (t.slope < .95) & ~t.rock
    ports = [(x, y) for kind, x, y, *_ in r.placed_sites if kind == 'ShipWright']
    out = []
    for g in groups:
        land = flood(walk, [t.cell(*r.starts[g[0]])])
        out.append(sum(1 for p in ports if land[t.cell(*p)]
                       # (3200: landmass.ensure_ports' own farthest reach, when the near shore is all farms or lairs)
                       and min(math.dist(p, r.starts[i]) for i in g) < 3200))
    return out


def _seas(m):
    if m['sea-continent']['sea'] > 0:
        return 'a continent has sea'
    for key, r in m.items():
        if key == 'sea-continent':
            continue
        kind = key.split('-')[1]
        if r['landmass'] != kind:
            return f'{key}: made {r["landmass"]}'
        if r['sea'] < .04:
            return f'{key}: only {r["sea"]:.1%} sea'
        if _ports_ok(key, kind, r, fair=key.endswith('-4p')):
            return _ports_ok(key, kind, r, fair=key.endswith('-4p'))
        if kind != 'islands' and not r['connected']:
            return f'{key}: bases cut off over land'
        if kind == 'islands' and r['connected']:
            return f'{key}: the islands are joined by land'
        if min(r['farms']) < 6:
            return f'{key}: farms {r["farms"]}'
        if kind in ('island_realm', 'inland_sea') and _round_coast(key, r):
            return _round_coast(key, r)
    return None


def _arc(t):
    """How much a sea's shore wanders about the map's middle (tools/natural.py)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import natural
    return natural.shore_spread(t)


def _round_coast(key, r):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import natural
    if r['arc'] is not None and r['arc'] < natural.ARC:
        return f'{key}: the coast is an arc round the middle (spread {r["arc"]})'
    return None


def _shores(m):
    for key, r in m.items():
        kind, tag = key.split('-')[1:]
        if r['landmass'] != kind:
            return f'{key}: made {r["landmass"]}'
        if not .04 <= r['sea'] <= .55:
            return f'{key}: {r["sea"]:.1%} sea'
        if not r['connected'] or r['unreachable']:
            return f'{key}: bases cut off over land ({r["unreachable"]} farm sites unreachable)'
        if min(r['farms']) < 6:
            return f'{key}: farms {r["farms"]}'
        if _ports_ok(key, kind, r, fair=tag in ('2p', '3p', '2v2')):
            return _ports_ok(key, kind, r, fair=tag in ('2p', '3p', '2v2'))
        if kind == 'coast' and _round_coast(key, r):
            return _round_coast(key, r)
        # Fair (fairness 100, even shares): every share the same coast.
        if tag in ('2p', '3p', '2v2') and (r['sea_mirror'] is None or r['sea_mirror'] < .9):
            return f'{key}: only {r["sea_mirror"]} of the sea is the same in every share'
    return None


def _pocket(t):
    """(passes planned, passes measured) for an uneven-teams pocket, or None."""
    info = (getattr(t, 'form', None) or {}).get('pocket')
    if not info:
        return None
    from companion.generation import pocket
    walk = (t.slope < .95) & ~t.deep & ~t.rock
    return info['passes'], pocket.count_passes(walk, info['band'])


def _same_kinds(r, teams):
    """(sites, lairs): whether every share (player; team for even teams) was
    given the same kinds, by the generator's owner index."""
    from collections import Counter
    n = len(r.starts)
    team = [k for k, size in enumerate(teams) for _ in range(size)] if teams else list(range(n))

    def same(placed):
        got = {}
        for kind, _x, _y, owner, *_ in placed:
            got.setdefault(team[owner], Counter())[kind] += 1
        shares = [got.get(g, Counter()) for g in sorted(set(team))]
        return all(c == shares[0] for c in shares)
    return same([p for p in r.placed_sites if p[0] != 'ShipWright']), same(r.placed_lairs)


def _signature(m):
    n = {k: len(r['features'].get('signature') or []) for k, r in m.items()}
    holds = {k: bool(r['features'].get('hold')) for k, r in m.items()}
    for k in (0, 1):
        if n[f'sig-none-{k}'] or holds[f'sig-none-{k}']:
            return f'None left {n[f"sig-none-{k}"]} places, hold {holds[f"sig-none-{k}"]}'
    for k in range(5):
        if not n[f'sig-more-{k}'] and not any('signature place' in w for w in m[f'sig-more-{k}']['warnings']):
            return f'More gave map {k} no place and said nothing'
    # (over five regions: how many on one map is a roll of the dice either way)
    more, auto = sum(n[f'sig-more-{k}'] for k in range(5)), sum(n[f'sig-auto-{k}'] for k in range(5))
    return None if more >= 5 and more > auto else f'More gave {more} places on five maps, Auto {auto}'


def _fair_kinds(m):
    odd_sites = [k for k, r in m.items() if not r['same_kinds'][0]]
    odd_lairs = [k for k, r in m.items() if not r['same_kinds'][1]]
    # Balanced leans even, no more (owner 2026-12-23: variety over fairness). Measured on 60 maps of these six
    # line-ups that day: lairs even on 31 (two teams 17 of 20, free-for-alls of 6 and 8 only 3 of 20), sites on 40.
    # So about three odd lair maps of six are normal; five or more means the evening has broken. Sites, odd on a third of
    # maps then: two of six are usual, four or more (one time in ten by chance) is not.
    if len(odd_sites) > 3 or len(odd_lairs) > 4:
        return f'different kinds per share - sites: {odd_sites}, lairs: {odd_lairs}'
    return None


def _exit_width(t, starts):
    """The widest way (100, 200 or 300; 0 if none) from the pocket team's
    bases to any other base, on walkable ground; None without a pocket."""
    info = (getattr(t, 'form', None) or {}).get('pocket')
    if not info:
        return None
    import numpy as np
    from collections import deque
    walk = (t.slope < .95) & ~t.deep & ~t.rock
    # A lone boulder or steep speck in the way is walked round, not a narrowing:
    # blocked patches smaller than ~60 cells (6,000 sq) count as open.
    blocked = ~walk
    seen_b = np.zeros(blocked.shape, bool)
    H, W = blocked.shape
    for r0, c0 in zip(*np.nonzero(blocked)):
        if seen_b[r0, c0]:
            continue
        q, part = deque([(r0, c0)]), [(r0, c0)]
        seen_b[r0, c0] = True
        while q:
            r, c = q.popleft()
            for a, b in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= a < H and 0 <= b < W and blocked[a, b] and not seen_b[a, b]:
                    seen_b[a, b] = True
                    q.append((a, b))
                    part.append((a, b))
        if len(part) < 60:
            for a, b in part:
                walk[a, b] = True
    mine = [t.cell(*starts[i]) for i in info['team']]
    foes = [t.cell(*s) for i, s in enumerate(starts) if i not in info['team']]
    best = 0
    for width in (100, 200, 300):
        m = walk.copy()
        for _ in range(width // 20):
            e = m.copy()
            e[1:] &= m[:-1]
            e[:-1] &= m[1:]
            e[:, 1:] &= m[:, :-1]
            e[:, :-1] &= m[:, 1:]
            m = e
        for r0, c0 in mine + foes:      # a base's own yard is open whatever stands in it
            sl = (slice(max(0, r0 - 110), r0 + 110), slice(max(0, c0 - 110), c0 + 110))
            m[sl] |= walk[sl]
        seen = np.zeros(m.shape, bool)
        q = deque(p for p in mine if m[p])
        for p in q:
            seen[p] = True
        while q:
            r, c = q.popleft()
            for a, b in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= a < m.shape[0] and 0 <= b < m.shape[1] and m[a, b] and not seen[a, b]:
                    seen[a, b] = True
                    q.append((a, b))
        if not any(seen[p] for p in foes):
            break
        best = width
    return best


def _exits(m):
    for key, r in m.items():
        if r['exit_width'] is None:
            continue
        if r['exit_width'] < 200:
            return f"{key}: the lone side's widest way out is {r['exit_width']} (water in the pocket's mouth?)"
        lone = r['pass_widths'] if len(r['pass_widths']) == 1 else []
        if lone and lone[0] < 680:      # the only door (cut 684-1075): ~520+ of open ground once the wall's slopes are off
            return f"{key}: the lone pass is cut only {lone[0]} wide"
    if all(r['exit_width'] is None for r in m.values()):
        return 'no pockets made'
    return None


def _pockets(m):
    for key in ('pocket-3v5', 'pocket-2v4', 'pocket-1v3'):
        r = m[key]
        a, b = (int(v) for v in key.split('-')[1].split('v'))
        if not r['pocket']:
            return f'{key}: no pocket'
        planned, got = r['pocket']
        if planned > math.ceil(b / a) + 1:
            return f'{key}: {planned} passes planned for {a} v {b}'
        if not 1 <= got <= planned + 1:
            return f'{key}: {got} ways through the wall ({planned} planned)'
        if not r['connected']:
            return f'{key}: the pocket is sealed - bases cut off'
    if m['pocket-wild']['pocket']:
        return 'a pocket at Terrain 10 (the dial should switch it off)'
    return None


def _underground_water(m):
    for key, r in m.items():
        falls = r['features'].get('waterfalls', 0)
        if falls < (2 if '-lake-' in key else 1):
            return f'{key}: {falls} waterfalls'
        if '-lake-' in key and (r['wet_deep'] is None or r['wet_deep'] < .9):
            return f'{key}: only {r["wet_deep"]} of the water is deep'
        # Bridges over the lake are drawn by chance (usually one per base,
        # sometimes two, now and then none); the base checks below hold either way.
        if not r['connected'] or r['unreachable']:
            return f'{key}: cut off ({r["unreachable"]} farm sites unreachable)'
    return None


def _natural(t, fairness, players, teams):
    """The stamped shapes tools/natural.py finds on this map."""
    if getattr(t, 'below', False):
        return []
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import natural
    fair = fairness >= 60 and players > 1 and (not teams or len(set(teams)) == 1)
    return [(it['kind'], f) for it in natural.analyse(t, fair) for f in it['faults']]


def _natural_check(m):
    faults = [(k, f) for k, r in m.items() for f in r['natural']]
    gross = [(k, f) for k, f in faults if 'straight' not in f[1]]
    if gross:
        return '; '.join(f'{k}: {kind} {what}' for k, (kind, what) in gross[:4])
    straight = [(k, f) for k, f in faults if 'straight' in f[1]]
    if len(straight) > 1:
        return f'{len(straight)} straight edges: ' + '; '.join(f'{k}: {kind} {what}' for k, (kind, what) in straight[:3])
    return None


def _rain(m):
    import re
    ini = m['rain']['ini']
    spacing = re.search(r'SnowSpacing = (\d+)', ini)
    if not spacing or int(spacing.group(1)) < 30:
        return f'rain spacing {spacing.group(1) if spacing else None} (stock snow uses 30-60)'
    if m['cam-default']['camera'] != 650.0:
        return f"default camera {m['cam-default']['camera']}"
    return None


def _same_play(spots, starts, heads, slack=450.0):
    """Equal gameplay per share (owner 2026-12-01: "It's okay if mirror isn't 100% mirrored, as long as the
    gameplay is the same and it's fair for both teams"): each share's base has the same lairs or objectives - the
    same kinds, as many - at about the same distances (within `slack`), whether or not they are exact copies.
    Returns None, or what differs."""
    import collections
    near = collections.defaultdict(list)
    for kind, x, y in spots:
        h = min(heads, key=lambda i: math.dist((x, y), starts[i]))
        near[h].append((kind, math.dist((x, y), starts[h])))
    kinds = [collections.Counter(k for k, _ in near[h]) for h in heads]
    if any(kc != kinds[0] for kc in kinds):
        return f'different kinds per share: {[dict(k) for k in kinds]}'
    for kind in kinds[0]:
        dists = [sorted(d for k, d in near[h] if k == kind) for h in heads]
        for i in range(len(dists[0])):
            col = [ds[i] for ds in dists]
            if max(col) - min(col) > slack:
                return f'{kind} at {[round(c) for c in col]} from their bases'
    return None


def _cave_rules(m):
    rules = lambda k: 'ATTACK_NEEDS_LINE_OF_SIGHT' in m[k]['ini'] and 'MinVisionBonusPercent' in m[k]['ini']
    if not rules('cr-on'):
        return 'cr-on: an underground map without the cave rules'
    if rules('cr-off') or 'Object ' in m['cr-off']['ini']:
        return 'cr-off: cave rules turned off but written'
    if 'Object ' in m['cr-surf']['ini']:
        return 'cr-surf: cave rules on a surface map'
    if m['cr-on']['digest'] != m['cr-off']['digest']:
        return 'cr-on/cr-off: the rules changed the map itself, not only its map.ini'
    return None


def _towers(m):
    for key in ('tw-fair', 'tw-wild'):
        r = m[key]
        tw = r['features'].get('towers') or []
        if not tw:
            return f'{key}: no towers for a typed 4'
        if len(tw) < 4 and not any('tower' in w for w in r['warnings']):
            return f'{key}: {len(tw)} of 4 towers, unexplained'
        near = [min(math.dist((x, y), s) for s in r['starts']) for x, y, _ in tw]
        if min(near) < 900:
            return f'{key}: a tower {min(near):.0f} from a base'
    fair = m['tw-fair']
    tw = fair['features'].get('towers') or []
    d = [min(math.dist((x, y), s) for x, y, _ in tw) for s in fair['starts']]
    if len(tw) == 4 and max(d) - min(d) > 450:
        return f'tw-fair: bases {[round(v) for v in d]} from their nearest tower'
    if m['tw-none']['features'].get('towers'):
        return 'tw-none: towers on a map asked for none'
    return None


def _copies(m):
    for key, heads in (('sl-100', [0, 1, 2, 3]), ('sl-p3', [0, 1, 2]), ('sl-teams', [0, 2])):
        for what in ('lair_spots', 'site_spots'):
            r = m[key]
            if not r[what]:
                return f'{key} {what}: none placed'
            differs = _same_play(r[what], r['starts'], heads)
            if differs:
                return f'{key} {what}: {differs}'
    low = _mirrored_share(m['sl-0']['lair_spots'], m['sl-0']['starts'], m['sl-0']['center'], [0, 1, 2, 3])
    if low is not None and low > .5:
        return f'lairs at 0 are still {low:.0%} mirrored'
    return None


def _water_matrix(m):
    problems = []
    for key, r in m.items():
        w = key.split('-')[1]
        real = [lk for lk in r['lake_list'] if not lk['tarn']]
        kinds = set(r['rivers'])
        ok = {'streams': kinds == {'stream'},
              'rivers': 'river' in kinds,
              'braided': 'braided' in kinds,
              'lakes': len(real) >= 1,
              'lake': any(lk['r'] >= .08 or lk['moat'] for lk in real),
              'pools': len(real) >= 3,
              'marsh': r['marsh']}[w]
        if not ok:
            problems.append(f"{key}: rivers {sorted(kinds)}, lakes {[round(lk['r'], 3) for lk in real]}, marsh {r['marsh']}")
        # (a great lake with long arms has more margin for its size: wm-lake-2p 75%, plainly a deep lake, 2026-12-25)
        if r['lake_deep'] is not None and r['lake_deep'] < (.7 if w == 'lake' else .8) and w != 'marsh':
            problems.append(f"{key}: a lake only {r['lake_deep']:.0%} deep")
        if r['road_deep'] > 3:
            problems.append(f"{key}: a road crosses {r['road_deep']} deep-water points without a ford")
    return '; '.join(problems[:6]) or None


def _sliders(m):
    living, ruins = ('settlement', 'camp'), ('ruin', 'monument', 'battlefield')
    group = lambda r, keys: sum(r['planned'].get(k, 0) for k in keys)   # noqa: E731
    order = [group(m[f's{v}'], living) for v in (0, 100, 200, 300)]
    if order != sorted(order) or order[0] != 0:
        return f'settlements planned {order}'
    if order[2] < 1.6 * order[1] or order[3] < 2.4 * order[1]:
        return f'settlements at 200% and 300% are not two and three times 100%: planned {order}'
    stood = [sum(m[f's{v}']['features'].get(k, 0) for k in living) for v in (100, 200, 300)]
    if stood[2] <= stood[0]:
        return f'settlements at 300% stood no more than at 100%: {stood}'
    if len({group(m[f's{v}'], ruins) for v in (0, 100, 200, 300)}) > 1:
        return 'the Settlements slider changed the ruins'
    if group(m['r0'], ruins) != 0 or m['r0']['features'].get('landmark'):
        return 'ruins at 0 still has ruins or a landmark'
    if group(m['r300'], ruins) < group(m['s100'], ruins):
        return 'ruins at 300 has fewer than at 100'
    if group(m['r0'], living) != group(m['s100'], living):
        return 'the Ruins slider changed the settlements'
    return None


def main():
    wanted = [a.lower() for a in sys.argv[1:]]
    checks = [c for c in CHECKS if not wanted or any(w in c[0].lower() for w in wanted)]
    jobs = {j[0]: j for _, js, _ in checks for j in js}
    t0 = time.time()
    results = {}
    # The biggest maps first (players), so the slowest don't start last and keep everyone waiting at the end.
    order = sorted(jobs.values(), key=lambda j: (-(j[2] or 0), j[0]))
    with ProcessPoolExecutor(max_workers=_processes()) as pool:
        for key, data in pool.map(_make, order):
            results[key] = data
    failed = 0
    for name, js, test in checks:
        try:
            problem = test({j[0]: results[j[0]] for j in js})
        except Exception as error:      # a check that crashes is a failure too
            problem = f'check crashed: {error!r}'
        failed += bool(problem)
        print(f"{'FAIL' if problem else 'ok  '} {name}" + (f'\n       - {problem}' if problem else ''))
    print(f'\n{len(checks) - failed}/{len(checks)} checks passed ({len(jobs)} maps, {time.time() - t0:.0f}s)')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
