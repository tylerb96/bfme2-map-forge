"""The flow measures (generation/flowmeasure, used by the generator's route
plan and tools/playability.py) on drawn grids whose answers are known, so a
change can't silently start counting wrong (the roadmap's gates rest on
these numbers)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))
import numpy as np  # noqa: E402
import playability as P  # noqa: E402
from companion.generation import flowmeasure as fm  # noqa: E402


def grid(walls, h=40, w=60, shallow=()):
    """cost grid: 1 dry ground, 0 walls, SHALLOW for wading cells."""
    g = np.ones((h, w))
    for (r0, r1, c0, c1) in walls:
        g[r0:r1, c0:c1] = 0.0
    wet = np.zeros((h, w))
    for (r0, r1, c0, c1) in shallow:
        g[r0:r1, c0:c1] = fm.SHALLOW
        wet[r0:r1, c0:c1] = 1.0
    return g, wet


def flow(gw, a=(20, 5), b=(20, 54)):
    g, wet = gw
    starts = [(a[1] * fm.FLOW, a[0] * fm.FLOW), (b[1] * fm.FLOW, b[0] * fm.FLOW)]
    p = fm.measure_grid(g, wet, [a, b], starts, [0, 1])[0]
    return p['frontage'], p['lanes']


class _Sea:
    """A 600 x 420 world (10-unit cells, no border): land below y=3,600, sea above it - split
    down the middle at x=3,000 by a bar when `walled`."""
    border = 0

    def __init__(self, walled):
        self.water = np.zeros((420, 600), bool)
        self.water[360:, :] = True
        if walled:
            self.water[:, 295:305] = False

    def cell(self, x, y):
        return min(max(round(y / 10), 0), 419), min(max(round(x / 10), 0), 599)


def main():
    failed = 0
    wall = (29, 31)
    cases = [
        # A wall across the middle with one 4-cell gap: one lane, 400 of frontage.
        ('one gap', grid([(0, 18, *wall), (22, 40, *wall)]), (400, 1)),
        # Two 4-cell gaps far apart: two lanes, 800.
        ('two gaps', grid([(0, 4, *wall), (8, 24, *wall), (28, 40, *wall)]), (800, 2)),
        # The same two gaps split only by a 2-cell boulder: one lane (armies flow round it).
        ('boulder in one gap', grid([(0, 16, *wall), (20, 22, *wall), (26, 40, *wall)]), (800, 1)),
        # A sealed wall: no way through.
        ('sealed', grid([(0, 40, *wall)]), (0, 0)),
        # A river with one 10-cell ford: wading counts SHALLOW of its width, but it is a lane.
        ('ford', grid([(0, 15, *wall), (25, 40, *wall)], shallow=[(15, 25, *wall)]), (300, 1)),
    ]
    for name, g, want in cases:
        got = flow(g)
        ok = got == want
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: frontage, lanes = {got} (want {want})")
    got = flow(grid([], h=70, w=80), a=(35, 8), b=(35, 70))
    ok = got[0] >= fm.OPEN_AT
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} open ground: frontage {got[0]} (want >= OPEN_AT: nothing narrower than the ring round a yard)")
    ok = fm.classify([dict(frontage=200)]) == 'G' and fm.classify([dict(frontage=900)]) == 'M' and \
        fm.classify([dict(frontage=3000), dict(frontage=2500)]) == 'D'
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} grades")
    ok = P.team_ids(5, [3, 2]) == [0, 0, 0, 1, 1] == fm.team_ids(5, [3, 2]) and P.team_ids(3, None) == [0, 1, 2]
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} team ids")
    # Ports (owner: a port on each side counts as a way round): a sea pair is never G; two ports on
    # one connected water make a sea pair, on two separate waters (a sandbar walls them apart) they don't.
    ok = fm.classify([dict(frontage=100, sea=True)]) == 'M' and fm.classify([dict(frontage=100, sea=False)]) == 'G'
    ok = ok and fm.classify([dict(frontage=200, lanes=2, apart=1500)]) == 'M' and fm.classify([dict(frontage=200, lanes=1)]) == 'G'
    ok = ok and fm.classify([dict(frontage=200, lanes=2, apart=400)]) == 'G'          # side by side: still one fight
    ok = ok and fm.sea_pairs(_Sea(False), [(1000, 2000), (5000, 2000)], [0, 1], [(1000, 3800), (5000, 3800)]) == {(0, 1)}
    ok = ok and fm.sea_pairs(_Sea(True), [(1000, 2000), (5000, 2000)], [0, 1], [(1000, 3800), (5000, 3800)]) == set()
    ok = ok and fm.sea_pairs(_Sea(False), [(1000, 2000), (5000, 2000)], [0, 1], [(1000, 3800)]) == set()
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} sea lanes and two narrow lanes far apart aren't G (side by side are); ports on one water join two sides, on two waters or one side only they don't")
    # A choke point as a player sees it (owner 2026-11-29): one way on land under CHOKE_BELOW, ports or not;
    # two ways far apart, open ground, or no land way at all (islands) aren't.
    sw = fm.single_way
    ok = sw(dict(frontage=900, lanes=1, sea=True)) and sw(dict(frontage=1200, lanes=2, apart=400)) and \
        not sw(dict(frontage=1200, lanes=2, apart=1500)) and not sw(dict(frontage=2400, lanes=1)) and \
        not sw(dict(frontage=0, lanes=0)) and not sw(dict(frontage=3600, lanes=None))
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} choke points: one narrow way on land (ports don't excuse it); two far apart, wide, or none aren't")
    n = len(cases) + 5
    print(f'{n - failed}/{n} flow measure tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
