"""fastnoise.fbm must return exactly the toolkit's fbm (bit for bit) - it is
a speed-up only. Also times both on a map-sized grid."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
from mapworkshop.mapkit import earth  # noqa: E402
from companion.generation import fastnoise  # noqa: E402

original = earth.fbm.__wrapped__ if hasattr(earth.fbm, '__wrapped__') else earth.fbm


def main():
    failed = 0
    rng = np.random.default_rng(5)
    yy, xx = np.indices((760, 740))
    cases = [((xx - 40) * 10.0, (yy - 40) * 10.0, 900, 100, 4),
             ((xx - 40) * 10.0, (yy - 40) * 10.0, 120, 6725, 2),
             (rng.uniform(-5e3, 9e3, (300, 500)), rng.uniform(-5e3, 9e3, (300, 500)), 650, 5106, 3),
             (np.abs((xx - 380) * 10.0), np.abs((yy - 380) * 10.0), 1400, 5103, 2),   # folded coordinates
             (rng.uniform(0, 5e3, 1000), rng.uniform(0, 5e3, 1000), 300, 1, 2),       # 1-D
             ((xx[:5, :5]) * 10.0, (yy[:5, :5]) * 10.0, 380, 9, 3)]                   # tiny
    for x, y, scale, seed, octaves in cases:
        a = original(x, y, scale=scale, seed=seed, octaves=octaves)
        b = fastnoise.fbm(x, y, scale=scale, seed=seed, octaves=octaves)
        same = a.shape == b.shape and np.array_equal(a, b)
        failed += not same
        print(f"{'ok  ' if same else 'FAIL'} fbm {x.shape} scale {scale} seed {seed} octaves {octaves}")
    x, y = (xx - 40) * 10.0, (yy - 40) * 10.0
    t0 = time.perf_counter()
    for s in range(6):
        original(x, y, scale=900, seed=s, octaves=4)
    t1 = time.perf_counter()
    for s in range(6):
        fastnoise.fbm(x, y, scale=900, seed=s, octaves=4)
    t2 = time.perf_counter()
    print(f'time: toolkit {(t1 - t0) / 6:.3f}s, fastnoise {(t2 - t1) / 6:.3f}s per call ({fastnoise.WORKERS} workers)')
    print(f'\n{len(cases) - failed}/{len(cases)} identical')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
