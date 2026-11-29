"""How varied the maps are: forge many maps with the settings left to Auto
(what a player gets by default) at random spots and player counts, and
measure how different they look - so a change that makes maps more alike
shows up as a number, not a hunch.

    local\\winvenv\\Scripts\\python tools\\variety.py 120            # 120 maps
    local\\winvenv\\Scripts\\python tools\\variety.py 120 --seed 3 --save before.json
    local\\winvenv\\Scripts\\python tools\\variety.py --compare before.json after.json

Per map: the land/sea kind, the water share and how it splits (sea, lakes,
rivers, marsh), the number of separate bodies of water, rock share, the
landform, and a 16x16 land/water/rock thumbnail. Across maps:
- signatures: distinct combinations of the water and land features present;
- entropy of those signatures (higher = spread over more kinds of map);
- thumbnail distance: how differently laid out two maps are, on average
  (0 = identical layouts, ~0.5 = unrelated);
- the spread of water and rock shares.
"""
import os

# Many maps in processes side by side: a couple of noise threads each
# (generation/fastnoise.py), not a full set per process.
os.environ.setdefault('BFME2_FBM_WORKERS', '2')
import json
import math
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src', ROOT / 'vendor' / 'bfme2-map-studio'):
    sys.path.insert(0, str(p))

REGIONS = [(.83, .28), (.325, .615), (.655, .235), (.565, .37), (.655, .58), (.51, .545), (.565, .505),
           (.535, .44), (.485, .41), (.87, .06), (.89, .57), (.35, .72), (.715, .69), (.725, .65), (.445, .72)]


def _bodies(mask, least=6):
    """Separate bodies of water on a coarse grid (tiny specks not counted)."""
    from collections import deque
    seen = mask.copy() * False
    h, w = mask.shape
    count = 0
    for r0 in range(h):
        for c0 in range(w):
            if not mask[r0, c0] or seen[r0, c0]:
                continue
            q, size = deque([(r0, c0)]), 0
            seen[r0, c0] = True
            while q:
                r, c = q.popleft()
                size += 1
                for rr, cc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                    if 0 <= rr < h and 0 <= cc < w and mask[rr, cc] and not seen[rr, cc]:
                        seen[rr, cc] = True
                        q.append((rr, cc))
            count += size >= least
    return count


def _detour(t, starts, step=4, teams=None):
    """The worst land route from a base to its nearest ENEMY, as a multiple of
    the straight line (1.0 = straight; islands joined only by sea: inf). In
    team games the nearest base is usually a teammate, which said nothing
    about the way to the fight."""
    from collections import deque
    import numpy as np
    from companion.generation import texturing
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    g = walk[::step, ::step]
    h, w = g.shape
    worst = 1.0
    for i, a in enumerate(starts):
        tid = [k for k, n in enumerate(teams) for _ in range(n)] if teams else list(range(len(starts)))
        others = [j for j in range(len(starts)) if j != i and tid[j] != tid[i]]
        if not others:
            continue
        j = min(others, key=lambda k: math.dist(a, starts[k]))
        r0, c0 = (v // step for v in t.cell(*a))
        r1, c1 = (v // step for v in t.cell(*starts[j]))
        dist = np.full(g.shape, -1, np.int32)
        dist[r0, c0] = 0
        q = deque([(r0, c0)])
        while q and dist[r1, c1] < 0:
            r, c = q.popleft()
            for rr, cc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1), (r + 1, c + 1), (r - 1, c - 1),
                           (r + 1, c - 1), (r - 1, c + 1)):
                if 0 <= rr < h and 0 <= cc < w and g[rr, cc] and dist[rr, cc] < 0:
                    dist[rr, cc] = dist[r, c] + 1
                    q.append((rr, cc))
        if dist[r1, c1] < 0:
            return float('inf')
        straight = max(1.0, max(abs(r1 - r0), abs(c1 - c0)))      # in the same steps as the flood (diagonals 1)
        worst = max(worst, float(dist[r1, c1]) / straight)
    return round(worst, 2)


def one(job):
    i, spot, players, teams, fairness, seed = job[:6]
    retry = len(job) > 6 and job[6]          # the app's balance retry (tools/skew.py)
    import time
    t0 = time.time()
    import numpy as np
    import companion  # noqa: F401
    from shapely.geometry import Polygon
    from companion.generation import pipeline, terrain, underground
    # Every attempt's terrain by its seed: on a Balanced or Mirror map the balance retry may keep an
    # EARLIER attempt than the last one built, and the map must be measured on the terrain it was
    # made from (2026-11-29: the last-built one gave #1994 a .69 team spread - a discarded attempt).
    cap = {}
    for mod in (terrain, underground):
        orig = mod.build

        def wrap(*a, _o=orig, **k):
            built = _o(*a, **k)
            cap[a[6] if len(a) > 6 else k.get('seed')] = built
            cap['t'] = built
            return built
        mod.build = wrap
    cx, cy = spot
    r = pipeline.generate(Polygon([(cx - .004, cy - .006), (cx + .004, cy - .006), (cx + .004, cy + .006),
                                   (cx - .004, cy + .006)]), player_count=players, teams=teams, fairness=fairness,
                          seed=seed, balance_retry=retry)
    t = cap.get(r.seed, cap['t'])
    b = t.border
    z = t.z[b:-b, b:-b]
    L = t.water_level
    water = (z < L) if L is not None else np.zeros(z.shape, bool)
    sea = getattr(t, 'sea', None)
    sea = sea[b:-b, b:-b] & water if sea is not None else np.zeros(z.shape, bool)
    rock = t.rock[b:-b, b:-b] if getattr(t, 'rock', None) is not None else np.zeros(z.shape, bool)
    bodies = _bodies(water[::4, ::4])
    below = bool(getattr(t, 'below', False))
    rivers = [rv['kind'] for rv in getattr(t, 'rivers', [])]
    lakes = len([lk for lk in getattr(t, 'lakes', []) if not lk.get('tarn')])
    marsh = bool(getattr(t, 'marsh', False))
    landmass = (r.features.get('landmass') or {}).get('kind') if isinstance(r.features.get('landmass'), dict) \
        else r.features.get('landmass')
    feats = sorted({k for k, on in (('sea', sea.mean() > .02), ('lake', lakes > 0), ('river', 'river' in rivers or
                                    'braided' in rivers), ('stream', 'stream' in rivers), ('marsh', marsh),
                                    ('rock', rock.mean() > .03), ('underground', below)) if on})
    h, w = z.shape
    thumb = np.zeros((16, 16), np.int8)
    for yy in range(16):
        for xx in range(16):
            sl = (slice(yy * h // 16, (yy + 1) * h // 16), slice(xx * w // 16, (xx + 1) * w // 16))
            thumb[yy, xx] = 2 if rock[sl].mean() > .4 else 1 if water[sl].mean() > .4 else 0
    per = [sum(1 for *_, s_ in r.farms if s_ == k) for k in range(players)]
    play = dict(connected=bool(r.checks.get('starts_connected')) or bool(r.checks.get('by_sea')),
                farms_min=min(per), spread=r.checks.get('territory_spread'),
                detour=_detour(t, r.starts, teams=teams) if not r.checks.get('by_sea') else None)
    fr = r.features
    extra = dict(teams=teams, spot=list(spot), seed=seed, size=int(z.shape[1]),
                 waterform=fr.get('waterform'), atmosphere=str(fr.get('atmosphere')), farm_min=fr.get('farm_min'),
                 pocket=fr.get('pocket'), massif=fr.get('rock'), set_pieces=fr.get('set_pieces'),
                 landmark=fr.get('landmark', 0), pass_ruins=fr.get('pass_ruins', 0),
                 lairs=len(r.placed_lairs), sites=len(r.placed_sites), farms_mean=round(sum(per) / players, 2),
                 seconds=round(time.time() - t0, 1), warnings=list(r.warnings),
                 lair_kinds=len([k for k, v in (r.lair_counts or {}).items() if v]),
                 spread_value=r.checks.get('territory_spread'))
    if os.environ.get('VARIETY_PROBE'):
        # How the map plays (tools/playability.py), measured on the same forge.
        import playability
        extra['play'] = playability.measure(t, r, players, teams)
        # ...and how it looks (tools/natural.py): stamped circles, equal scallops, twins, straight
        # edges, straight creases in the ground - the faults only, to keep the rows small.
        import natural
        try:
            # (as knobs._natural: a fair map's shares may repeat a shape; underground has its own walls)
            found = [] if below else natural.analyse(t, fair=fairness >= 60 and players > 1 and (not teams or len(set(teams)) == 1),
                                                     seed=i if isinstance(i, int) else 0)
            extra['natural'] = [dict(kind=f['kind'], at=[round(v) for v in f['at']], faults=f['faults'])
                                for f in found if f['faults']]
        except Exception as e:      # a measurement never costs the run a map
            extra['natural'] = [dict(kind='error', at=[0, 0], faults=[f'{type(e).__name__}: {e}'])]
    if os.environ.get('VARIETY_IMG'):
        # A small preview of every map, for eye sheets (land kind x landform x preset).
        img = r.preview_image.convert('RGB')
        img.thumbnail((220, 220))
        img.save(Path(os.environ['VARIETY_IMG']) / f'{i}.jpg', quality=82)
    return dict(i=i, players=players, fairness=fairness, **play, **extra, landmass=landmass if not below else 'underground',
                landform=r.features.get('landform'), water=round(float(water.mean()), 4),
                sea=round(float(sea.mean()), 4), rock=round(float(rock.mean()), 4), bodies=bodies,
                rivers=rivers, lakes=lakes, marsh=marsh, feats=feats, thumb=thumb.tolist(),
                starts=[(round(x / max(r.extent[0], 1), 3), round(y / max(r.extent[1], 1), 3)) for x, y in r.starts])


def _processes():
    from companion.generation.fastnoise import map_processes
    return map_processes()


def summary(rows):
    import numpy as np
    sig = Counter('+'.join(r['feats']) or 'dry' for r in rows)
    n = len(rows)
    entropy = -sum(c / n * math.log2(c / n) for c in sig.values())
    thumbs = [np.array(r['thumb']) for r in rows]
    dist = [float((a != b).mean()) for i, a in enumerate(thumbs) for b in thumbs[i + 1:]]
    water = sorted(r['water'] for r in rows)
    rock = sorted(r['rock'] for r in rows)
    q = lambda v, f: v[min(len(v) - 1, int(f * len(v)))]   # noqa: E731
    return dict(maps=n, signatures=len(sig), entropy=round(entropy, 2),
                thumb_distance=round(sum(dist) / max(1, len(dist)), 3),
                water_p10_p50_p90=[q(water, .1), q(water, .5), q(water, .9)],
                rock_p10_p50_p90=[q(rock, .1), q(rock, .5), q(rock, .9)],
                bodies_mean=round(sum(r['bodies'] for r in rows) / n, 2),
                multi_feature=round(sum(1 for r in rows if len(set(r['feats']) & {'sea', 'lake', 'river', 'marsh'}) >= 2)
                                    / n, 3),
                landmass=dict(Counter(r['landmass'] for r in rows).most_common()),
                top_signatures=sig.most_common(12),
                # Playability: variety counts only if these hold.
                cut_off=sum(1 for r in rows if not r['connected']),
                farms_below_6=sum(1 for r in rows if r['farms_min'] < 6),
                fair_spread_over_15=sum(1 for r in rows if r['fairness'] >= 55 and (r['spread'] or 0) > .15),
                detour_p50_p90_max=[q(sorted(r['detour'] for r in rows if r['detour'] is not None), f)
                                    for f in (.5, .9, 1.0)])


def main():
    args = sys.argv[1:]
    if '--compare' in args:
        a, b = (json.load(open(p)) for p in args[args.index('--compare') + 1:][:2])
        sa, sb = summary(a), summary(b)
        for k in sa:
            print(f'{k:20} {sa[k]}\n{"":20} {sb[k]}')
        return 0
    n = int(next((x for x in args if x.isdigit()), 100))
    draw = int(args[args.index('--seed') + 1]) if '--seed' in args else 1
    rng = random.Random(draw)
    jobs = []
    for i in range(n):
        players = rng.choice([2, 2, 3, 4, 4, 5, 6, 8])
        teams = [players // 2] * 2 if players >= 4 and rng.random() < .3 and players % 2 == 0 else None
        jobs.append((i, rng.choice(REGIONS), players, teams, rng.choice([50, 85, 85, 100]), rng.randrange(1 << 30)))
    with ProcessPoolExecutor(int(args[args.index('--workers') + 1]) if '--workers' in args else _processes()) as ex:
        rows = list(ex.map(one, jobs))
    if '--save' in args:
        json.dump(rows, open(args[args.index('--save') + 1], 'w'))
    for k, v in summary(rows).items():
        print(f'{k:20} {v}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
