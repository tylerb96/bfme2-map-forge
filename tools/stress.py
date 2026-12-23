"""Stress test: forge many maps from random mixes of every setting the app
offers and report every crash or failed check, each with the exact settings
to reproduce it. Smoke and knobs test chosen cases; this hunts the
combinations nobody thought of.

    local\\winvenv\\Scripts\\python tools\\stress.py 200            # 200 maps
    local\\winvenv\\Scripts\\python tools\\stress.py 200 --seed 5   # another draw
    local\\winvenv\\Scripts\\python tools\\stress.py --replay 17    # rerun case 17 of the last draw

Results go to local/wip/stress/<draw seed>.jsonl (one line per map), and a
summary groups failures by kind. Hard failures (crash, bases cut off, farm
sites unreachable or below the minimum, a lair at a base, a .map that won't
read back, broken minimap files) fail the run; soft ones (lopsided
territory on a fair map, very slow maps) are listed.
"""
import os

# Many maps in processes side by side: a couple of noise threads each
# (generation/fastnoise.py), not a full set per process.
os.environ.setdefault('BFME2_FBM_WORKERS', '2')
import json
import math
import random
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src', ROOT / 'vendor' / 'bfme2-map-studio'):
    sys.path.insert(0, str(p))
OUT = ROOT / 'local' / 'wip' / 'stress'

# What the app's controls offer (index.html); 'auto' weighted up as players leave it most.
CHOICES = dict(
    map_size='auto small medium large huge', relief='auto flat rolling hilly mountainous',
    water='auto none streams rivers braided lakes lake pools marsh', roads='auto roads trails none',
    realm='auto surface underground', cave='auto abyss lake halls',
    atmosphere='auto clear haze rain snow dusk shadow',
    landform='auto open hill plateau crater basin ridges vales highground canyon terraces badlands drumlins dunes',
    rock='auto none some lots', landmass='auto continent island_realm inland_sea islands island_chain coast isthmus bay',
    look='auto mirrored varied')
REGIONS = [(.83, .28), (.325, .615), (.655, .235), (.565, .37), (.655, .58), (.51, .545), (.565, .505),
           (.535, .44), (.485, .41), (.87, .06), (.89, .57), (.35, .72), (.715, .69), (.725, .65), (.445, .72)]
LAIRS = ['random']        # filled from the game's lair list in a worker
SLOW = 300                 # seconds


def _processes():
    from companion.generation.fastnoise import map_processes
    return map_processes()


def draw_case(rng, i):
    """One random set of settings, as the app would send them."""
    players = rng.choice([2, 2, 3, 4, 4, 5, 6, 6, 7, 8, 8])
    layout = rng.random()
    teams = None
    if players >= 4 and layout < .35:                    # equal teams
        ks = [d for d in (2, 3, 4) if players % d == 0 and d < players]
        if ks:
            k = rng.choice(ks)
            teams = [players // k] * k
    elif players >= 3 and layout < .5:                   # uneven teams (2v1, 3v5 ...)
        a = rng.randint(1, players - 1)
        teams = sorted([a, players - a])
        if teams[0] == teams[1]:
            teams = None
    opts = {k: (rng.choice(v.split()) if rng.random() < .6 else 'auto') for k, v in CHOICES.items()}
    if rng.random() < .25:
        opts['realm'] = 'underground'
    opts['forest'] = rng.choice([None, None, 0, 10, 25, 40, 60, 80, 100])
    opts['settlements'] = rng.choice([0, 50, 100, 100, 150, 200])
    opts['ruins'] = rng.choice([0, 50, 100, 100, 150, 200])
    opts['farm_min'] = rng.choice(['random', 6, 6, 1, 2, 3, 4, 5, 7, 8, 9, 10])
    opts['camera_height'] = rng.choice([None, None, 500, 650, 800])
    fairness = rng.choice([0, 10, 30, 60, 60, 75, 90, 100])     # the presets (90/60/30/10) and between
    symmetry = None
    if rng.random() < .4:
        symmetry = {k: rng.choice([0, 30, 60, 75, 90, 100]) for k in ('terrain', 'bases', 'lairs', 'sites')}
    opts['geography'] = rng.choice([0, 30, 50, 50, 60, 85, 100])
    cx, cy = rng.choice(REGIONS)
    cx, cy = cx + rng.uniform(-.03, .03), cy + rng.uniform(-.03, .03)
    w, h = rng.uniform(.003, .02), rng.uniform(.003, .02)
    lair_requests = None
    if rng.random() < .25:
        lair_requests = {'__total__': rng.choice([0, 2, 6, 12, 20, 35])}      # resolved in the worker (typed counts
        #                                                                        are honoured, squeezed in)
    site_requests = None
    if rng.random() < .25:
        site_requests = {k: rng.choice([0, 1, 3, 'random']) for k in ('Outpost', 'Inn', 'SignalFire', 'ShipWright')}
    return dict(case=i, spot=[round(cx, 4), round(cy, 4), round(w, 4), round(h, 4)], players=players, teams=teams,
                fairness=fairness, symmetry=symmetry, opts=opts, lair_requests=lair_requests,
                site_requests=site_requests, seed=rng.randrange(1 << 30))


def run_case(case):
    """Forge one map and check it. Never raises: a crash is a result."""
    import companion  # noqa: F401  (sets the toolkit's cache mode)
    from shapely.geometry import Polygon
    from companion.generation import pipeline, lairs
    cx, cy, w, h = case['spot']
    poly = Polygon([(cx - w, cy - h), (cx + w, cy - h), (cx + w, cy + h), (cx - w, cy + h)])
    lair_requests = case['lair_requests']
    if lair_requests and '__total__' in lair_requests:
        total, rng = lair_requests['__total__'], random.Random(case['seed'])
        lair_requests = {}
        for _ in range(total):
            t = rng.choice(list(lairs.LAIRS))
            lair_requests[t] = lair_requests.get(t, 0) + 1
    hard, soft, info = [], [], {}
    t0 = time.time()
    try:
        from companion.generation import terrain, underground
        cap = {}
        for mod in (terrain, underground):
            orig = mod.build

            def wrap(*a, _o=orig, **k):
                cap['t'] = _o(*a, **k)
                return cap['t']
            mod.build = wrap
        r = pipeline.generate(poly, player_count=case['players'], teams=case['teams'], fairness=case['fairness'],
                              seed=case['seed'], options=pipeline.Options(**case['opts']), symmetry=case['symmetry'],
                              lair_requests=lair_requests, site_requests=case['site_requests'])
        secs = time.time() - t0
        info = dict(title=r.title, realm=r.features.get('realm', 'surface'), landform=r.features.get('landform'),
                    landmass=(r.features.get('landmass') or {}).get('kind') if isinstance(r.features.get('landmass'), dict)
                    else r.features.get('landmass'), secs=round(secs))
        info.update(_profile(r, cap.get('t'), case))
        hard, soft = check(r, case, secs)
        hard, soft = hard + info.pop('_hard', []), soft + info.pop('_soft', [])
    except Exception as error:
        hard = [f'crash: {type(error).__name__}: {error}'[:300]]
        info = dict(trace=traceback.format_exc()[-2500:], secs=round(time.time() - t0))
    return dict(case, hard=hard, soft=soft, **info)


# The ground as players meet it, measured as local/scratch/playcompare.py measures the official and community maps
# (owner 2026-12-02: "too many slopes? buildable area too small? movement janky?"): each finding is a value outside
# the designed maps' range (set from playcompare's 10th-90th percentiles of the official multiplayer maps).
GROUND_LIMITS = (('build', .65, 1.0), ('steepw', 0.0, .22), ('bump', 0.0, 1.2), ('base_build', .55, 1.0))   # official p10-p90: build .68-.94, steepw .01-.17, bump .07-1.4, base_build .53-.95


def _ground(t, starts):
    """walkable, buildable, near-flat, steep-but-walkable shares of the land in the play area, the ground's small-scale
    jitter, and the least buildable share round a base (as playcompare.measure)."""
    import numpy as np
    from companion.generation.terrain import gaussian as gaussian_filter
    b = t.border
    z, s = t.z[b:-b, b:-b], t.slope[b:-b, b:-b]
    land = ~t.water[b:-b, b:-b]
    H, W = z.shape
    e = np.zeros(z.shape, bool)
    e[int(H * .08):int(H * .92), int(W * .08):int(W * .92)] = True
    L = land & e
    if L.sum() < 1000:
        return {}
    walk = L & (s < .95)
    jitter = np.abs(z - gaussian_filter(z, 2.0))
    yy, xx = np.indices(z.shape)
    vals = []
    for x, y in starts:
        near = (np.hypot(xx - x / 10.0, yy - y / 10.0) < 130) & land
        if near.sum() > 50:
            vals.append(float((near & (s < .2)).sum() / near.sum()))
    return dict(walk=round(float(walk.sum() / L.sum()), 3), build=round(float((L & (s < .2)).sum() / L.sum()), 3),
                flat=round(float((L & (s < .08)).sum() / L.sum()), 3),
                steepw=round(float((L & (s >= .3) & (s < .95)).sum() / L.sum()), 3),
                bump=round(float(jitter[walk].mean()), 2), base_build=round(min(vals), 3) if vals else None)


def _profile(r, t, case):
    """What the map is and how it plays (the grown-land stress test, owner 2026-12-01: "really understand how it
    will behave across all possibilities and thousands of maps to find weaknesses"): its composition, flow,
    impassable share, farms per base, fair sites at Mirror, base heights. Hard/soft findings under _hard/_soft."""
    import numpy as np
    from companion.generation import pipeline
    from mapworkshop.mapkit import pathing
    out, hard, soft = {}, [], []
    form = (getattr(t, 'form', None) or {}) if t is not None else {}
    out['grown'] = [f.get('kind') for f in (form.get('growth') or {}).get('features') or []]
    lv = form.get('levels') or {}
    out['levels'] = f"{lv.get('count', 1)}{(lv.get('bank') or '')[:1]}"
    out['water'] = r.features.get('waterform')
    out['rock'] = r.features.get('rock')
    out['mood'] = r.features.get('atmosphere')
    out['islets'] = r.features.get('islets', 0)
    try:
        grid = pathing.terrain_grid(r.map)
        out['impassable'] = round(float((grid == 2).mean()), 4)
        # Rock None means no impassable ground in the play area: the map's frame (the mountains or wall round a
        # round or framed map) and its outer edge are impassable by design (stress 2000: 59 maps flagged, the
        # frame of round maps - local/scratch/stress_rn.png)
        if t is not None:
            b = t.border
            grid = grid[:t.z.shape[0] - 2 * b, :t.z.shape[1] - 2 * b]     # (corners: one more each way than cells)
        play = np.ones(grid.shape, bool)
        if t is not None and getattr(t, 'frame', None) is not None:
            fr = t.frame[b:-b, b:-b] if b else t.frame
            if fr.shape == grid.shape:
                play &= fr < .02
        H, W = grid.shape
        e = np.zeros(grid.shape, bool)
        e[int(H * .08):int(H * .92), int(W * .08):int(W * .92)] = True
        play &= e
        out['impassable_play'] = round(float((grid[play] == 2).mean()), 4) if play.any() else None
        if case['opts'].get('rock') == 'none' and (out['impassable_play'] or 0) > .03                 and r.features.get('realm', 'surface') == 'surface':
            hard.append(f"Rock None with {out['impassable_play']:.1%} impassable in the play area")
    except Exception as e:
        out['impassable'] = None
    per = [sum(1 for *_, s in r.farms if s == i) for i in range(case['players'])]
    out['farms'] = [min(per), max(per)]
    if max(per) - min(per) > 3:
        soft.append(f'farms uneven between bases {min(per)}-{max(per)}')
    flow = r.checks.get('flow') or {}
    lanes = [p.get('lanes') for p in flow.get('pairs') or [] if not p.get('sea') and p.get('lanes') is not None]
    out['lanes_min'] = min(lanes) if lanes else None
    out['grade'] = flow.get('grade')
    # (underground: tunnels are narrow by design - owner 2026-11: the cave chokes stay as they are)
    if lanes and min(lanes) <= 1 and case['players'] >= 2 and r.features.get('realm', 'surface') == 'surface':
        soft.append('a single way between neighbours')
    if t is not None and getattr(t, 'z', None) is not None:
        hs = [float(t.z[t.cell(x, y)]) for x, y in r.starts]
        out['base_heights'] = round(max(hs) - min(hs), 1)
    if t is not None and getattr(t, 'slope', None) is not None and r.features.get('realm', 'surface') == 'surface':
        out.update(_ground(t, r.starts))
        for key, lo, hi in GROUND_LIMITS:
            v = out.get(key)
            if v is not None and not lo <= v <= hi:
                soft.append(f'{key} {v} outside the range of the designed maps ({lo}-{hi})')
    sym = pipeline.resolve_symmetry(case['fairness'], case['symmetry'])
    if sym['sites'] >= 90 and case['players'] > 1 and not case['site_requests']:
        from collections import Counter
        near = Counter((k, min(range(len(r.starts)), key=lambda j: math.dist((x, y), r.starts[j])))
                       for k, x, y, *_ in r.placed_sites if k != 'ShipWright')
        for kind in {k for k, _ in near}:
            counts = [near.get((kind, j), 0) for j in range(len(r.starts))]
            if max(counts) != min(counts):
                soft.append(f'{kind} not equal per base at Mirror: {counts}')
    out['_hard'], out['_soft'] = hard, soft
    return out


def check(r, case, secs):
    import tempfile
    from mapworkshop.formats.map import Map
    from companion.bridge.refpack import pack_map
    from companion.generation import pipeline
    hard, soft = [], []
    players = case['players']
    if not r.checks.get('starts_connected') and not r.checks.get('by_sea'):     # islands: by ship, by design
        hard.append('bases cut off from each other')
    if r.checks.get('farm_sites_unreachable'):
        hard.append('farm sites unreachable')
    per = [sum(1 for *_, s in r.farms if s == i) for i in range(players)]
    want = case['opts']['farm_min']
    floor = 1 if want == 'random' else int(want)
    if min(per) < floor:
        # Where they can't fit the generator says so (a known limit, soft);
        # falling short without a word is a bug.
        # Island maps make up a shortfall with outposts (pipeline: quiet at the default minimum).
        told = any('farm sites fit' in str(w) for w in r.warnings) or bool(r.features.get('island_outposts'))
        (soft if told else hard).append(f'farm sites below the minimum ({floor}{", warned" if told else ""})')
        if min(per) < 3:
            # (an island base short of farms gets Outposts instead: accepted, owner's island rule)
            made_up = bool(r.features.get('island_outposts'))
            (soft if made_up else hard).append(f'a base with only {min(per)} farm sites{", outposts instead" if made_up else ""}')
    for _, x, y, _ in r.placed_lairs:
        if min(math.dist((x, y), s) for s in r.starts) < 600:
            hard.append('a lair within 600 of a base')
            break
    # Enemies close together (teammates stand side by side on purpose; starts
    # come team by team, in the order of `teams`).
    side = [k for k, size in enumerate(case['teams'] or [1] * players) for _ in range(size)]
    for i, a in enumerate(r.starts):
        if any(math.dist(a, b) < 900 for j, b in enumerate(r.starts) if j > i and side[j] != side[i]):
            soft.append('two enemy bases within 900')
            break
    try:
        Map(pack_map(r.map.encode()))
    except Exception as error:
        hard.append(f'.map does not read back: {error!r}'[:200])
    with tempfile.TemporaryDirectory() as tmp:
        pipeline.save(r, Path(tmp))
        name = next(Path(tmp).glob('*.map')).stem
        sizes = {s: (Path(tmp) / f'{name}{s}').exists() for s in ('.tga', '_art.tga', '_pic.tga')}
        if not all(sizes.values()):
            hard.append(f'minimap files missing {sizes}')
    sym = pipeline.resolve_symmetry(case['fairness'], case['symmetry'])
    uneven = case['teams'] and len(set(case['teams'])) > 1
    spread = r.checks.get('territory_spread')
    if spread is not None and not uneven and sym['terrain'] >= 85 and sym['bases'] >= 85 and spread > .3:
        soft.append('lopsided territory on a fair map')
    if secs > SLOW:
        soft.append('slow (over 5 min)')
    for w in r.warnings:
        soft.append(f'warning: {str(w)[:80]}')
    return hard, soft


def summarise(rows):
    kinds = Counter()
    for row in rows:
        for p in row['hard']:
            kinds['HARD ' + p.split(':')[0].split('(')[0].strip()] += 1
        for p in row['soft']:
            kinds['soft ' + p.split(':')[0].split('(')[0].strip()] += 1
    return kinds


def main():
    args = sys.argv[1:]
    draw = int(args[args.index('--seed') + 1]) if '--seed' in args else int(time.time()) % 100000
    workers = int(args[args.index('--workers') + 1]) if '--workers' in args else _processes()
    OUT.mkdir(parents=True, exist_ok=True)
    if '--replay' in args:
        last = sorted(OUT.glob('*.jsonl'), key=lambda p: p.stat().st_mtime)[-1]
        want = int(args[args.index('--replay') + 1])
        case = next(json.loads(line) for line in last.open() if json.loads(line)['case'] == want)
        case = {k: case[k] for k in ('case', 'spot', 'players', 'teams', 'fairness', 'symmetry', 'opts',
                                     'lair_requests', 'site_requests', 'seed')}
        print(json.dumps(case))
        row = run_case(case)
        print(json.dumps({k: row.get(k) for k in ('hard', 'soft', 'title', 'secs')}, indent=1))
        print(row.get('trace', ''))
        return 1 if row['hard'] else 0
    n = int(next((a for a in args if a.isdigit()), 100))
    rng = random.Random(draw)
    cases = [draw_case(rng, i) for i in range(n)]
    path = OUT / f'{draw}.jsonl'
    print(f'draw {draw}: {n} maps, {workers} workers -> {path}')
    rows, t0 = [], time.time()
    with ProcessPoolExecutor(workers) as ex, path.open('w') as out:
        futures = [ex.submit(run_case, c) for c in cases]
        for k, f in enumerate(as_completed(futures), 1):
            row = f.result()
            rows.append(row)
            out.write(json.dumps(row) + '\n')
            out.flush()
            if row['hard']:
                print(f"FAIL case {row['case']}: {row['hard']}  {row['players']}p teams {row['teams']} "
                      f"{ {k: v for k, v in row['opts'].items() if v not in ('auto', None)} }", flush=True)
            if k % 25 == 0:
                print(f'  {k}/{n} done ({time.time() - t0:.0f}s)', flush=True)
    bad = [r for r in rows if r['hard']]
    print(f'\n{n - len(bad)}/{n} maps passed every hard check ({time.time() - t0:.0f}s)')
    for kind, count in summarise(rows).most_common():
        print(f'  {count:4d}  {kind}')
    secs = sorted(r.get('secs', 0) for r in rows)
    print(f'time per map: median {secs[len(secs) // 2]}s, slowest {secs[-1]}s')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
