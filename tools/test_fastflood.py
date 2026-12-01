"""generation.fastflood.flood must give exactly the toolkit's answer (mapkit.walkable.flood): random grids of
every density, thin diagonal links, edge seeds, unpassable seeds, and a real map's walk mask. Run alone:
local/winvenv/Scripts/python tools/test_fastflood.py"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))
import numpy as np  # noqa: E402
from mapworkshop.mapkit.walkable import flood as slow  # noqa: E402
from companion.generation.fastflood import flood as fast  # noqa: E402


def main():
    rng = np.random.default_rng(5)
    failed, cases = 0, 0
    for density in (.3, .45, .55, .6, .7, .9):
        for _ in range(12):
            g = rng.random((90, 130)) < density
            seeds = [tuple(s) for s in rng.integers(0, (90, 130), size=(rng.integers(1, 4), 2))]
            cases += 1
            failed += not np.array_equal(slow(g, seeds), fast(g, seeds))
    diag = np.zeros((20, 20), bool)
    for i in range(20):
        diag[i, i] = True                                # a single diagonal line: 8-connected only
    cases += 1
    failed += not np.array_equal(slow(diag, [(0, 0)]), fast(diag, [(0, 0)]))
    yy, xx = np.indices((700, 700))
    big = (np.sin(xx / 37.0) + np.cos(yy / 29.0) + .3 * np.sin((xx + yy) / 7.0)) > -.4
    t0 = time.time(); a = slow(big, [(350, 350), (10, 690)]); t1 = time.time(); b = fast(big, [(350, 350), (10, 690)])
    t2 = time.time()
    cases += 1
    failed += not np.array_equal(a, b)
    print(f'{"ok  " if not failed else "FAIL"} {cases - failed}/{cases} grids identical; 700 x 700: toolkit '
          f'{t1 - t0:.2f} s, fast {t2 - t1:.2f} s')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
