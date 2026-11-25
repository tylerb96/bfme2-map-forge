"""Smoke test: generate a handful of maps across regions, player counts and
options, and check each one is playable. Run before pushing changes to the
generator:

    local\\winvenv\\Scripts\\python tools\\smoke.py          # 6 maps
    local\\winvenv\\Scripts\\python tools\\smoke.py --quick  # 2 maps

Needs the game data read once (start the app, or `python run.py --check`).
See also tools/knobs.py, which checks every setting has its effect.
Exits non-zero if any map crashes or fails a check: bases cut off from each
other, farm sites unreachable or too few, lopsided territory at high
fairness, lairs too close to a base, or a .map that doesn't read back.
"""
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src', ROOT / 'vendor' / 'bfme2-map-studio'):
    sys.path.insert(0, str(p))

import companion  # noqa: E402,F401  (sets the toolkit's cache mode)
from shapely.geometry import Polygon  # noqa: E402

from companion.generation import pipeline  # noqa: E402

# (region spot x, y, players, teams, fairness, options)
CASES = [
    (0.52, 0.415, 2, None, 85, {}),                                  # Rohan duel
    (0.255, 0.725, 4, None, 100, {'water': 'lakes'}),                 # Shire, mirrored, lake
    (0.755, 0.275, 3, None, 60, {'landform': 'crater'}),              # Mordor
    (0.607, 0.70, 4, [2, 2], 85, {}),                                 # Mirkwood teams
    (0.468, 0.615, 4, None, 85, {'realm': 'underground'}),           # Moria delving
    (0.86, 0.585, 8, None, 85, {}),                                   # Rhun, 8 players
    (0.52, 0.415, 3, None, 100, {'water': 'lake'}),                   # 3-way, mountain frame, great lake
]


def check(r, players, fairness):
    problems = []
    if not r.checks.get('starts_connected'):
        problems.append('bases cut off from each other')
    if r.checks.get('farm_sites_unreachable'):
        problems.append(f"{r.checks['farm_sites_unreachable']} farm sites unreachable")
    per = [sum(1 for *_, s in r.farms if s == i) for i in range(players)]
    if min(per) < 6:
        problems.append(f'too few farm sites at a base: {per}')
    spread = r.checks.get('territory_spread')
    if spread is not None and fairness >= 85 and spread > .25:
        problems.append(f'territory {round(spread * 100)}% off an equal share')
    for _, x, y, _ in r.placed_lairs:
        if min(math.dist((x, y), s) for s in r.starts) < 700:
            problems.append('a lair within 700 of a base')
            break
    from mapworkshop.formats.map import Map
    from companion.bridge.refpack import pack_map
    Map(pack_map(r.map.encode()))           # writes and reads back like an install would
    # The files an install carries: the in-game minimap drawing (_art.tga, as
    # every stock map has - without it the game draws its own radar picture,
    # only the water readable), the lobby .tga and the loading picture.
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        pipeline.save(r, Path(tmp))
        name = next(Path(tmp).glob('*.map')).stem
        sizes = {sfx: (Path(tmp) / f'{name}{sfx}').stat().st_size if (Path(tmp) / f'{name}{sfx}').exists() else None
                 for sfx in ('.tga', '_art.tga', '_pic.tga')}
        if sizes != {'.tga': 65580, '_art.tga': 65580, '_pic.tga': 145244}:
            problems.append(f'minimap files {sizes}')
    return problems, per


def main():
    cases = CASES[:2] if '--quick' in sys.argv else CASES
    failed = 0
    for cx, cy, players, teams, fairness, opts in cases:
        poly = Polygon([(cx - .004, cy - .006), (cx + .004, cy - .006), (cx + .004, cy + .006), (cx - .004, cy + .006)])
        label = f'{cx:.2f},{cy:.2f} {players}p{" teams" if teams else ""} fair {fairness} {opts or ""}'
        t0 = time.time()
        try:
            r = pipeline.generate(poly, player_count=players, teams=teams, fairness=fairness, seed=1234,
                                  options=pipeline.Options(**opts))
            problems, per = check(r, players, fairness)
        except Exception as error:  # a crash is a failure, report and carry on
            problems, per, r = [f'crashed: {error!r}'], [], None
        secs = time.time() - t0
        status = 'FAIL' if problems else 'ok  '
        failed += bool(problems)
        detail = f'"{r.title}" {r.features.get("landform")} farms {per}' if r else ''
        print(f'{status} {label}  ({secs:.0f}s) {detail}')
        for p in problems:
            print(f'       - {p}')
    print(f'\n{len(cases) - failed}/{len(cases)} passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
