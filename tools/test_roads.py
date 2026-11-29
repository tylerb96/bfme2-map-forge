"""Road merging (terrain.merge_parallel) on drawn lines whose answer is known: routes that run side
by side share one road (owner 2026-11-29: "I don't like when multiple paths run next to each other
instead of joining up"), and a mirrored route's turned copies never merge with each other; and stone
bridges (features.surface_bridges): likelier in settled land, on dry banks across a ford, never at sea."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))
from companion.generation import terrain  # noqa: E402


def lengths(lines):
    return sum(sum(math.dist(a, b) for a, b in zip(ln, ln[1:])) for _, ln in lines)


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
    long_ = [(x, 0.0) for x in range(0, 3001, 100)]
    beside = [(x, 120.0) for x in range(500, 2001, 100)]            # 120 off the long one, shorter
    out = terrain.merge_parallel([long_, beside])
    check('a shorter road running beside a longer one joins it (nothing drawn beside it)',
          lengths(out) < lengths([(0, long_)]) + 200)
    part = [(x, 0.0) for x in range(0, 1001, 100)] + [(1000.0 + k * 100, k * 100.0) for k in range(1, 11)]
    out = terrain.merge_parallel([long_, part])
    own = [ln for g, ln in out if g == 1]
    check('a road that runs beside and then parts keeps only its own course, joined to the road (a Y)',
          own and all(min(math.dist(p, q) for q in long_) > 150 for p in own[0][1:]) and
          min(math.dist(own[0][0], q) for q in long_) < 1.0)
    far = [(x, 900.0) for x in range(0, 2001, 100)]
    out = terrain.merge_parallel([long_, far])
    check('roads far apart both stay whole', abs(lengths(out) - lengths([(0, long_), (1, far)])) < 50)
    twin = [(x, 150.0) for x in range(0, 3001, 100)]                 # the same length: a mirrored copy
    out = terrain.merge_parallel([long_, twin])
    check('equal-length lines (turned copies of one route) never merge', len(out) == 2 and
          abs(lengths(out) - 2 * lengths([(0, long_)])) < 50)
    # Bridges (features.surface_bridges) on a drawn map: one river, one road fording it.
    import numpy as np
    from companion.generation import features

    class Ford:
        def __init__(self, sea=False):
            n = 600                                           # 6,000 x 6,000 at 10 a cell
            self.water = np.zeros((n, n), bool)
            self.water[:, 288:312] = True                     # a river 240 wide down x = 3,000
            self.sea = self.water.copy() if sea else None
            self.start_dist = np.full((n, n), 1e6)
            self.rivers = [dict(line=[(3000.0, 0.0), (3000.0, 6000.0)], width=240)]
            self.corridors = [[(x, 3000.0) for x in range(500, 5501, 50)]]

        def cell(self, x, y):
            return min(max(round(y / 10), 0), 599), min(max(round(x / 10), 0), 599)

    def bridged(region, sea=False, n=300):
        return [features.surface_bridges(Ford(sea), {region: 1.0}, s, (3000.0, 3000.0), 2) for s in range(n)]
    gondor, wilds = bridged('gondor'), bridged('fangorn')
    rate_g, rate_w = sum(map(bool, gondor)) / len(gondor), sum(map(bool, wilds)) / len(wilds)
    check(f'bridges are likelier in settled land than the wilds (Gondor {rate_g:.0%}, Fangorn {rate_w:.0%})',
          rate_g > 3 * rate_w and .2 < rate_g < .8)
    t = Ford()
    ends = [e for b in gondor for e in b]
    check('a bridge stands on dry banks either side of the ford, square across it',
          ends and all(not t.water[t.cell(*a)] and not t.water[t.cell(*b)] and a[0] < 2880 < 3120 < b[0]
                       for a, b in ends))
    check('never over the sea', not any(bridged('gondor', sea=True, n=60)))
    print(f'{7 - failed}/7 road and bridge tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
