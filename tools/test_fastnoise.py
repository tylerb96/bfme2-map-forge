"""The fast versions of the generator's heavy arithmetic must return exactly what the toolkit's own do, bit for bit -
they are a speed-up only: the noise, the blur, the distances, the talus slopes (generation/fastnoise.py, compiled or
in NumPy) and the reading back of a map's objects (generation/fastmap.py). Also times them on a map-sized grid.

    local\\winvenv\\Scripts\\python tools\\test_fastnoise.py
"""
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
from companion.generation import fastmap, fastnoise, kernels, terrain  # noqa: E402

plain = {name: getattr(f, '__wrapped__', f) for name, f in fastnoise._toolkit.items()}       # as the toolkit has them
results = []


def same(name, a, b):
    ok = a.shape == b.shape and a.dtype == b.dtype and np.array_equal(a, b)
    results.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {name}", flush=True)


def blurred(a, sigma):
    """The blur as it was first written: whole slices added in the weights' order."""
    radius = max(1, math.ceil(sigma * 3))
    offsets = np.arange(-radius, radius + 1)
    weights = np.exp(-.5 * (offsets / sigma) ** 2)
    weights /= weights.sum()
    result = a.astype(float)
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded, out = np.pad(result, pad, mode='edge'), np.zeros_like(result)
        for i, weight in enumerate(weights):
            out += (padded[i:i + a.shape[0]] if axis == 0 else padded[:, i:i + a.shape[1]]) * weight
        result = out
    return result


def exact(how):
    rng = np.random.default_rng(5)
    yy, xx = np.indices((760, 740))
    gx, gy = (xx - 40) * 10.0, (yy - 40) * 10.0
    for x, y, scale, seed, octaves in [
            (gx, gy, 900, 100, 4), (gx, gy, 120, 6725, 2),
            (rng.uniform(-5e3, 9e3, (300, 500)), rng.uniform(-5e3, 9e3, (300, 500)), 650, 5106, 3),
            (np.abs((xx - 380) * 10.0), np.abs((yy - 380) * 10.0), 1400, 5103, 2),       # folded coordinates
            (rng.uniform(0, 5e3, 1000), rng.uniform(0, 5e3, 1000), 300, 1, 2),           # 1-D
            (xx * 10, yy * 10, 700, 8, 3),                                               # whole numbers
            (gx[::3, ::2], gy[::3, ::2], 510., 11, 3), (gx.T, gy.T, 77.5, 12, 5),        # not row after row
            (gx.astype(np.float32), gy.astype(np.float32), 640, 13, 3),                  # single precision
            (gx[0:1], gy[:, 0:1], 330, 14, 2),                                           # a row against a column
            (xx[:5, :5] * 10.0, yy[:5, :5] * 10.0, 380, 9, 3)]:                          # tiny
        same(f'{how}: noise {x.shape} {x.dtype} scale {scale} octaves {octaves}',
             plain['fbm'](*np.broadcast_arrays(x, y), scale=scale, seed=seed, octaves=octaves),
             fastnoise.fbm(x, y, scale=scale, seed=seed, octaves=octaves))
    land = plain['fbm'](gx, gy, 900, 3, 4) * 180 + 200
    for sigma in (.4, 2, 8, 25, 60):
        same(f'{how}: blur {sigma}', blurred(land, sigma), terrain.gaussian(land, sigma))
    same(f'{how}: blur of a mask, wider than the grid', blurred(land[:40, :30] > 200, 20), terrain.gaussian(land[:40, :30] > 200, 20))
    for name, mask in (('scattered', rng.random((512, 431)) < .002), ('one corner', (xx < 3) & (yy < 2)), ('empty', xx < 0),
                       ('full', xx >= 0), ('a row', rng.random((1, 90)) < .1), ('a column', rng.random((90, 1)) < .1)):
        same(f'{how}: distance to {name}', plain['distance_to'](mask), fastnoise.distance_to(mask))
    for name, z, more in (('land', land, {}), ('steps', np.where(land > 210, 300., 90.), dict(iterations=9, talus=.4)),
                          ('whole numbers', (land / 9).astype(int) * 40, dict(iterations=3)), ('flat', np.zeros((30, 50)), {})):
        same(f'{how}: talus on {name}', plain['thermal_erosion'](z, **more), fastnoise.thermal_erosion(z, **more))


def objects():
    """Objects read back as the toolkit reads them, before and after some are added, and free to be changed."""
    from mapworkshop.formats.map import Map
    from mapworkshop.mapkit import blank
    m = blank.create(64, 64)
    for i in range(40):
        m.add_object(dict(template='WoodenBarrel' if i % 3 else 'TreeA', x=10. * i, y=5., z=0., angle=.1 * (i % 4), flags=0,
                          properties=[('objectInitialHealth', 1, 100), ('uniqueID', 3, f'thing {i}'), ('objectEnabled', 0, 1)]))
        if i in (0, 20, 39):
            ok = m.objects() == fastmap._original(m) and [list(o) for o in m.objects()] == [list(o) for o in fastmap._original(m)]
            results.append(ok)
            print(f"{'ok  ' if ok else 'FAIL'} {len(m.objects())} objects read back")
    mine = m.objects()
    mine[0]['x'] = -1.
    mine[0]['properties'].clear()
    ok = Map.objects is fastmap.objects and m.objects() == fastmap._original(m)
    results.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} changing what was read changes nothing in the map")


def main():
    lib = kernels.lib
    if lib is not None:
        exact('compiled')
        kernels.lib = None
    else:
        print('(the kernels are not built here: tools/build_kernels.py)')
    exact('NumPy')
    objects()
    yy, xx = np.indices((760, 740))
    x, y = (xx - 40) * 10.0, (yy - 40) * 10.0

    def seconds(f, times=4):
        f()
        t0 = time.perf_counter()
        for _ in range(times):
            f()
        return (time.perf_counter() - t0) / times
    a = seconds(lambda: plain['fbm'](x, y, scale=900, seed=1, octaves=4), 2)
    b = seconds(lambda: fastnoise.fbm(x, y, scale=900, seed=1, octaves=4))
    kernels.lib = lib
    c = seconds(lambda: fastnoise.fbm(x, y, scale=900, seed=1, octaves=4))
    print(f'time of a noise call: toolkit {a:.3f}s, NumPy {b:.3f}s, {"compiled" if lib else "(not built)"} {c:.3f}s ({fastnoise.WORKERS} workers)')
    print(f'\n{sum(results)}/{len(results)} identical')
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
