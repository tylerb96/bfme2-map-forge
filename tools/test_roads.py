"""Road merging (terrain.merge_parallel) on drawn lines whose answer is known: routes that run side
by side share one road (owner 2026-11-29: "I don't like when multiple paths run next to each other
instead of joining up"), and a mirrored route's turned copies never merge with each other."""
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
    print(f'{4 - failed}/4 road tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
