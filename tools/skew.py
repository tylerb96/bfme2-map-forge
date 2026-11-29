r"""Is full Auto skewed? The settings a player picks are the player count,
free-for-all or teams and how the teams are made up, and a symmetry preset;
everything else is left to Auto and the spot is the app's Random spot
(blend.random_spot: every region equally likely). This forges the full grid -
every player count 2-8, free-for-all and every team makeup the app offers
(app.js teamOptions), under each symmetry preset (Mirror match 100,
Balanced 85, Natural 50, Wild 10) - and looks for an outcome that leans one
way for one of those choices: island realms never at 8 players, say, or
every 1v7 a river map.

    local\winvenv\Scripts\python tools\skew.py 24 --seed 11          # 24 maps per cell (80 cells)
    local\winvenv\Scripts\python tools\skew.py --report local\wip\skew_11.jsonl
    local\winvenv\Scripts\python tools\skew.py 40 --take 10 --seed 11 --probe --save local\wip\base.jsonl
        (the first 10 maps of every cell of the 40-per-cell run - the same maps, map for map - with playability)

Per factor level, each outcome's share is set against its share over all
maps; a gap is flagged when it is both large (>= 12 points, or a share
halved / doubled for outcomes over 10%) and well beyond chance (> 3
standard errors). Some leaning is designed (islands need room; underground
has no sea) - the report lists what it finds, the reader judges.
"""
import os

os.environ.setdefault('BFME2_FBM_WORKERS', '2')
import json
import math
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import variety  # noqa: E402  (sets up the import paths)

PRESETS = {90: 'mirror', 60: 'balanced', 40: 'natural', 10: 'wild'}   # the owner's presets (2026-11-27)


def team_options(n):
    """app.js teamOptions: the team makeups the app offers for n players."""
    out = []
    if n % 2 == 0:
        out.append([n // 2] * 2)
    if n % 3 == 0 and n >= 6:
        out.append([n // 3] * 3)
    if n % 4 == 0 and n >= 8:
        out.append([2, 2, 2, 2])
    if n in (6, 7):
        out.append([n - 2, 2])          # 2 humans against the AI (owner 2026-11-29: 2v4, 2v5)
    if n == 8:
        out.append([5, 3])              # 3 humans against 5 AI (3v5)
    if n in (7, 8):
        out.append([3, n - 5, 2])       # three sides, not all equal: 2v2v3, 2v3v3 (owner 2026-11-29)
    if n >= 3:
        out.append([n - 1, 1])
    if n >= 5 and n % 2 == 1:
        out.append([(n + 1) // 2, n // 2])
    seen = []
    for t in out:
        if t not in seen:
            seen.append(t)
    return seen


# The lineups people play (owner 2026-11-29: 1v1, 2v2, 3v3, 4v4, FFA of all counts, 2v3, 3v4, 3v5 - and
# 2v2v2, 2v2v2v2, 2v2v3, 2v3v3, and 2-3 humans against 3-5 AI); a lone player against many is kept at two counts only (decision D10).
LONE_KEPT = (4, 6)


def setups():
    return [(p, t) for p in range(2, 9) for t in [None] + team_options(p)
            if not (t == [p - 1, 1] and p > 2 and p not in LONE_KEPT)]


def jobs(per_cell, draw):
    from companion.biomes import blend
    rng = random.Random(draw)
    out = []
    for p, t in setups():
        for fair in PRESETS:
            for _ in range(per_cell):
                how, region, spot = blend.random_spot(rng)
                out.append((len(out), spot, p, t, fair, rng.randrange(1 << 30), True, region or 'wilds', how))
    return out


def setup_name(r):
    t = r.get('teams')
    return f"{r['players']}p " + ('ffa' if not t else 'v'.join(map(str, t)))


def layout_of(r):
    t = r.get('teams')
    return 'ffa' if not t else 'even' if len(set(t)) == 1 else 'uneven'


def outcomes(r):
    """The categorical outcomes of one map, as (variable, value) pairs."""
    yield 'landmass', r['landmass']
    yield 'landform', r['landform']
    yield 'massif', r['massif']
    yield 'atmosphere', r.get('atmosphere')
    for f in ('sea', 'lake', 'river', 'stream', 'marsh', 'rock', 'underground'):
        yield 'has_' + f, f in r['feats']
    yield 'multi_water', len(set(r['feats']) & {'sea', 'lake', 'river', 'marsh'}) >= 2
    yield 'landmark', bool(r.get('landmark'))


FACTORS = {
    'players': lambda r: r['players'],
    'layout': layout_of,
    'setup': setup_name,
    'preset': lambda r: PRESETS.get(r['fairness'], r['fairness']),
    'region': lambda r: r.get('region'),
    'spot draw': lambda r: r.get('how'),
}
NUMBERS = ['water', 'rock', 'bodies', 'lairs', 'lair_kinds', 'sites', 'farms_mean', 'size', 'set_pieces', 'seconds']


def report(rows, out=print):
    crashes = [r for r in rows if 'crash' in r]
    rows = [r for r in rows if 'crash' not in r]
    n = len(rows)
    out(f'# Full-Auto skew test: {n} maps ({len(crashes)} crashed)\n')
    for r in crashes:
        out(f'- CRASH {r["players"]}p {r["teams"]} fair {r["fairness"]} seed {r["seed"]}: {r["crash"]}')
    out('## Playability (hard limits)\n')
    cut = [r for r in rows if not r['connected']]
    thin = [r for r in rows if r['farms_min'] < 3]
    low6 = [r for r in rows if r['farms_min'] < 6]
    det = sorted(r['detour'] for r in rows if r['detour'] is not None and r['detour'] != float('inf'))
    out(f'- cut off: {len(cut)}   bases under 3 farm sites: {len(thin)}   under 6: {len(low6)}')
    if det:
        out(f'- worst-neighbour land route / straight line: p50 {det[len(det) // 2]}, p90 '
            f'{det[int(.9 * len(det))]}, max {det[-1]}')
    for r in low6[:12]:
        out(f'  - under 6: {r["players"]}p {r["teams"]} fair {r["fairness"]} {r["landmass"]} '
            f'farms min {r["farms_min"]} seed {r["seed"]}')
    # Playability per setup and preset.
    out('\n### Playability by setup and preset\n')
    out('| setup | preset | maps | farms min | bases <6 farms | cut off | detour max | spread>.15 (fair) | '
        'warned | mean s |')
    out('|---|---|---|---|---|---|---|---|---|---|')
    cells = defaultdict(list)
    for r in rows:
        cells[(r['players'], str(r['teams']), r['fairness'])].append(r)
    for key in sorted(cells, key=lambda k: (k[0], k[1], -k[2])):
        g = cells[key]
        d = [r['detour'] for r in g if r['detour'] is not None]
        out(f"| {setup_name(g[0])} | {PRESETS.get(key[2])} | {len(g)} | {min(r['farms_min'] for r in g)} | "
            f"{sum(r['farms_min'] < 6 for r in g)} | {sum(not r['connected'] for r in g)} | "
            f"{max(d) if d else '-'} | {sum(r['fairness'] >= 55 and (r['spread'] or 0) > .15 for r in g)} | "
            f"{sum(bool(r.get('warnings')) for r in g)} | {sum(r['seconds'] for r in g) / len(g):.0f} |")
    # What the maps warned about.
    import re
    said = Counter(re.sub(r'\d+', '#', w)[:110] for r in rows for w in r.get('warnings', []))
    out('\n### Warnings shown to the player\n')
    for text, k in said.most_common(20):
        out(f'- {k} maps ({k / n:.0%}): {text}')
    slow = sorted(rows, key=lambda r: -r['seconds'])[:5]
    out('\nSlowest: ' + ', '.join(f"{setup_name(r)} {PRESETS.get(r['fairness'])} {r['landmass']} {r['seconds']}s"
                                    for r in slow))
    # Overall shares.
    overall = defaultdict(Counter)
    for r in rows:
        for var, val in outcomes(r):
            if val is not None:
                overall[var][val] += 1
    out('\n## Overall outcome shares\n')
    for var, c in overall.items():
        out(f'- **{var}**: ' + ', '.join(f'{k} {v / n:.0%}' for k, v in c.most_common()))
    # Per factor.
    flags = []
    tables = []
    for fname, key in FACTORS.items():
        groups = defaultdict(list)
        for r in rows:
            groups[key(r)].append(r)
        levels = sorted((g for g in groups if g is not None), key=lambda g: (str(type(g)), g if not isinstance(g, str) or fname != 'setup' else (int(g.split('p')[0]), g)))
        tables.append(f'\n### By {fname}\n')
        hdr = '| outcome | ' + ' | '.join(str(lv) for lv in levels) + ' | all |'
        tables.append(hdr)
        tables.append('|' + '---|' * (len(levels) + 2))
        tables.append('| maps | ' + ' | '.join(str(len(groups[lv])) for lv in levels) + f' | {n} |')
        for var, c in overall.items():
            for val, tot in c.most_common():
                p = tot / n
                if var.startswith('has_') or var == 'multi_water':
                    if val is not True:
                        continue
                cells = []
                for lv in levels:
                    g = groups[lv]
                    k = sum(1 for r in g if dict(outcomes(r)).get(var) == val)
                    q = k / len(g)
                    cells.append(f'{q:.0%}')
                    se = math.sqrt(max(p * (1 - p), 1e-6) / len(g))
                    big = abs(q - p) >= .12 or (p >= .10 and (q <= p / 2 or q >= 2 * p)) or (p >= .05 and k == 0)
                    if big and abs(q - p) > 3 * se:
                        flags.append((abs(q - p) / se, f'{var}={val}: {q:.0%} at {fname} {lv} '
                                                       f'(vs {p:.0%} overall, {len(g)} maps)'))
                tables.append(f'| {var}={val} | ' + ' | '.join(cells) + f' | {p:.0%} |')
        for num in NUMBERS:
            vals = [r.get(num) for r in rows if r.get(num) is not None]
            if not vals:
                continue
            cells = []
            for lv in levels:
                g = [r.get(num) for r in groups[lv] if r.get(num) is not None]
                cells.append(f'{sum(g) / len(g):.3g}' if g else '-')
            tables.append(f'| mean {num} | ' + ' | '.join(cells) + f' | {sum(vals) / len(vals):.3g} |')
    out('\n## Flagged leanings (largest first)\n')
    if not flags:
        out('None.')
    for z, text in sorted(flags, reverse=True):
        out(f'- {text}  [{z:.1f} se]')
    out('\n## Tables')
    for line in tables:
        out(line)
    # Sameness: is a setup making the same map again and again?
    import numpy as np
    recipe = lambda r: f"{r['landmass']} / {r['landform']} / {r['massif']} / {'+'.join(r['feats']) or 'dry'}"  # noqa
    rc = Counter(recipe(r) for r in rows)
    out('\n## Sameness\n')
    out(f'A recipe is land kind / landform / rock / water and rock features. {len(rc)} distinct recipes in {n} '
        f'maps; the most common: ' + ', '.join(f'{k} ({v})' for k, v in rc.most_common(8)))
    out('\nNear twin: another map of the same setup whose 16x16 land/water/rock layout differs in under 8% '
        'of its squares (a layout that looks the same at a glance).\n')
    out('| setup | maps | recipes | top recipe share | entropy | thumb distance | near twins | landmass kinds | landforms |')
    out('|---|---|---|---|---|---|---|---|---|')
    by = defaultdict(list)
    for r in rows:
        by[setup_name(r)].append(r)
    for name in sorted(by, key=lambda s_: (int(s_.split('p')[0]), s_)):
        g = by[name]
        c = Counter(recipe(r) for r in g)
        th = np.array([r['thumb'] for r in g]).reshape(len(g), -1)
        d = (th[:, None, :] != th[None, :, :]).mean(axis=2)
        np.fill_diagonal(d, 1)
        sm = variety.summary(g)
        out(f'| {name} | {len(g)} | {len(c)} | {c.most_common(1)[0][1] / len(g):.0%} | {sm["entropy"]} | '
            f'{sm["thumb_distance"]} | {int((d.min(axis=1) < .08).sum())} | {len(sm["landmass"])} | '
            f'{len({r["landform"] for r in g})} |')
    # Variety within each player count (the variety tool's own numbers).
    out('\n## Variety within each player count\n')
    out('| players | maps | signatures | entropy | thumb distance | landmass kinds | landforms |')
    out('|---|---|---|---|---|---|---|')
    for p in sorted({r['players'] for r in rows}):
        g = [r for r in rows if r['players'] == p]
        s = variety.summary(g)
        out(f'| {p} | {len(g)} | {s["signatures"]} | {s["entropy"]} | {s["thumb_distance"]} | '
            f'{len(s["landmass"])} | {len({r["landform"] for r in g})} |')
    if any(r.get('play') for r in rows):
        import playability
        out('')
        playability.report(rows, out=out)


def main():
    args = sys.argv[1:]
    if '--report' in args:
        path = args[args.index('--report') + 1]
        rows = [json.loads(line) for line in open(path)]
        lines = []
        report(rows, out=lines.append)
        text = '\n'.join(lines)
        md = Path(path).with_suffix('.md')
        md.write_text(text, encoding='utf-8')
        print(text)
        return 0
    if '--probe' in args:
        # Measure how each map plays too (tools/playability.py) - slower, same maps.
        os.environ['VARIETY_PROBE'] = '1'
    n = int(next((x for x in args if x.isdigit()), 24))
    draw = int(args[args.index('--seed') + 1]) if '--seed' in args else 11
    save = args[args.index('--save') + 1] if '--save' in args else f'local/wip/skew_{draw}.jsonl'
    todo = jobs(n, draw)
    if '--take' in args:
        # The first N maps of every cell of the full run: the same maps (same i, spot, seed) as the
        # matching rows of an earlier full run, so a subset compares map for map.
        take = int(args[args.index('--take') + 1])
        todo = [j for j in todo if j[0] % n < take]
    done = set()
    if os.path.exists(save):                                   # resume an interrupted run
        done = {json.loads(line)['i'] for line in open(save)}
    todo = [j for j in todo if j[0] not in done]
    random.Random(draw).shuffle(todo)                          # big and small maps mixed: steady progress
    workers = int(args[args.index('--workers') + 1]) if '--workers' in args else variety._processes()
    print(f'{len(todo)} maps to forge ({len(done)} already), {workers} workers -> {save}', flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(workers) as ex, open(save, 'a') as f:
        for k, row in enumerate(ex.map(_safe, todo, chunksize=1), 1):
            f.write(json.dumps(row) + '\n')
            f.flush()
            if k % 50 == 0:
                print(f'{k}/{len(todo)}  {time.time() - t0:.0f}s', flush=True)
    rows = [json.loads(line) for line in open(save)]
    lines = []
    report(rows, out=lines.append)
    Path(save).with_suffix('.md').write_text('\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines))
    return 0


def _safe(job):
    try:
        return dict(variety.one(job), region=job[7], how=job[8])
    except Exception as e:                                     # a crash is a finding too
        import traceback
        i, spot, players, teams, fairness, seed = job[:6]
        return dict(i=i, crash=f'{type(e).__name__}: {e}', trace=traceback.format_exc()[-800:], players=players,
                    teams=teams, fairness=fairness, seed=seed, spot=list(spot), region=job[7])


if __name__ == '__main__':
    sys.exit(main())
