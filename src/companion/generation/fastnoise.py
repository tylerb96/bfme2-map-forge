"""The toolkit's gradient fBm (mapworkshop.mapkit.earth.fbm), computed in row
blocks on several cores at once - the same arithmetic on every element, so
the result is bit-for-bit the same array (tools/test_fastnoise.py checks).

Why: fbm is ~60% of a map's generation time (the relief, landforms, woods and
water all sample it, ~50 calls on grids of ~half a million cells). Its work
is elementwise, so splitting the grid into row blocks changes nothing but
speed: NumPy releases the GIL in these loops, so threads run the blocks in
parallel, and a block small enough to stay in cache is faster on its own.
"""
import functools
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

# Leave a core for the app's window and the server; at most 8 (the gain
# flattens out past memory bandwidth).
# BFME2_FBM_WORKERS overrides it: the test tools run many maps in processes
# side by side and give each just a couple of threads.
WORKERS = int(os.environ.get('BFME2_FBM_WORKERS') or max(1, min(8, (os.cpu_count() or 2) - 1)))
SMALL = 20000          # cells: below this, one block on this thread
_pool = None


@functools.lru_cache(maxsize=256)
def _table(seed):
    """The lattice's gradient directions for a seed (as gradient_noise draws them)."""
    rng = np.random.default_rng(seed)
    angles = rng.uniform(0, 2 * np.pi, (256, 256))
    return np.cos(angles).ravel(), np.sin(angles).ravel()


def _gradient_noise(x, y, scale, seed):
    # Exactly mapworkshop.mapkit.earth.gradient_noise, its tables cached.
    gx, gy = _table(seed)
    px, py = x / scale, y / scale
    ix, iy = np.floor(px).astype(int), np.floor(py).astype(int)
    u, v = px - ix, py - iy
    r0, r1 = (iy & 255) << 8, ((iy + 1) & 255) << 8
    c0, c1 = ix & 255, (ix + 1) & 255

    def dot(row, col, dx, dy):
        k = row + col
        return gx[k] * (u - dx) + gy[k] * (v - dy)
    a, b, c, d = dot(r0, c0, 0, 0), dot(r0, c1, 1, 0), dot(r1, c0, 0, 1), dot(r1, c1, 1, 1)
    fu = u * u * u * (u * (u * 6 - 15) + 10)
    fv = v * v * v * (v * (v * 6 - 15) + 10)
    return ((a * (1 - fu) + b * fu) * (1 - fv) + (c * (1 - fu) + d * fu) * fv) * 1.45


def _fbm_block(x, y, scale, seed, octaves):
    # Exactly mapworkshop.mapkit.earth.fbm.
    value = np.zeros_like(x, dtype=float)
    weight = 1.
    total = 0.
    for i in range(octaves):
        value += weight * _gradient_noise(x, y, scale, seed + i * 37)
        total += weight
        x, y = .8 * x - .6 * y + .173 * scale, .6 * x + .8 * y - .317 * scale
        scale *= .5
        weight *= .52
    return value / total


def fbm(x, y, scale=900, seed=100, octaves=4):
    """Drop-in for mapworkshop.mapkit.earth.fbm (same arguments, same result)."""
    global _pool
    x, y = np.broadcast_arrays(np.asarray(x), np.asarray(y))
    if x.ndim < 2 or x.size < SMALL or WORKERS == 1:
        return _fbm_block(x, y, scale, seed, octaves)
    if _pool is None:
        _pool = ThreadPoolExecutor(WORKERS, thread_name_prefix='fbm')
    rows = x.shape[0]
    # Blocks of ~32k cells: they stay in cache, and there are enough of them
    # to keep every worker busy.
    step = max(1, 32768 // max(1, int(np.prod(x.shape[1:]))))
    bounds = [(r, min(rows, r + step)) for r in range(0, rows, step)]
    out = np.empty(x.shape, dtype=float)

    def run(span):
        a, b = span
        out[a:b] = _fbm_block(x[a:b], y[a:b], scale, seed, octaves)
    list(_pool.map(run, bounds))
    return out


def map_processes():
    """How many maps the test tools forge side by side: half the cores, each
    with BFME2_FBM_WORKERS (2) noise threads, at most 8."""
    return max(1, min(8, (os.cpu_count() or 2) // 2))


def blocks(fn, count, size):
    """Run fn((start, stop)) over 0..count in spans of `size`, in parallel -
    for other elementwise work split the same way (terrain.gaussian)."""
    global _pool
    spans = [(a, min(count, a + size)) for a in range(0, count, size)]
    if WORKERS == 1 or len(spans) < 2:
        for sp in spans:
            fn(sp)
        return
    if _pool is None:
        _pool = ThreadPoolExecutor(WORKERS, thread_name_prefix='fbm')
    list(_pool.map(fn, spans))


def install():
    """Use this fbm wherever the generator imports the toolkit's. Called from
    companion/__init__.py, before any generation module is imported."""
    from mapworkshop.mapkit import earth
    earth.fbm = fbm
