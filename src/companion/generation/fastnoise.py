"""The toolkit's gradient fBm (mapworkshop.mapkit.earth.fbm), computed in
blocks on several cores at once - the same arithmetic on every element, so
the result is bit-for-bit the same array (tools/test_fastnoise.py checks).
So are the blur, the distances and the talus slopes here. Each is compiled
(kernels.py) where that is built, and NumPy where it isn't.

Why: fbm is ~60% of a map's generation time (the relief, landforms, woods and
water all sample it, ~50 calls on grids of ~half a million cells). Its work
is elementwise, so splitting the grid into row blocks changes nothing but
speed: NumPy releases the GIL in these loops, so threads run the blocks in
parallel, and a block small enough to stay in cache is faster on its own.
"""
import ctypes
import functools
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from companion.generation import kernels

# Leave a core for the app's window and the server; at most 8 (the gain
# flattens out past memory bandwidth).
# BFME2_FBM_WORKERS overrides it: the test tools run many maps in processes
# side by side and give each just a couple of threads.
WORKERS = int(os.environ.get('BFME2_FBM_WORKERS') or max(1, min(8, (os.cpu_count() or 2) - 1)))
SMALL = 20000          # cells: below this, one block on this thread
_pool = None
_toolkit = {}           # the toolkit's own functions, as install() found them


@functools.lru_cache(maxsize=256)
def _table(seed):
    """The lattice's gradient directions for a seed (as gradient_noise draws them)."""
    rng = np.random.default_rng(seed)
    angles = rng.uniform(0, 2 * np.pi, (256, 256))
    return np.cos(angles).ravel(), np.sin(angles).ravel()


_work = threading.local()       # each thread's work arrays, kept: fresh ones cost more than the sums done in them


def _fbm_block(x, y, scale, seed, octaves):
    """mapworkshop.mapkit.earth.fbm (its gradient_noise with it), each step written into an array already there."""
    n, shape = x.size, x.shape
    if getattr(_work, 'size', -1) < n:
        _work.size, _work.floats, _work.whole = n, [np.empty(n) for _ in range(15)], [np.empty(n, np.int64) for _ in range(5)]
    u, v, u1, v1, fu, fv, a, b, c, d, t, s, px, py, spare = (w[:n].reshape(shape) for w in _work.floats)
    c0, r0, c1, r1, k = (w[:n].reshape(shape) for w in _work.whole)
    mul, add, sub = np.multiply, np.add, np.subtract
    np.copyto(px, x)
    np.copyto(py, y)
    value = np.zeros(shape)
    weight = 1.
    total = 0.
    for i in range(octaves):
        gx, gy = _table(seed + i * 37)
        for p, low, high, part, less in ((px, c0, c1, u, u1), (py, r0, r1, v, v1)):
            np.divide(p, scale, out=part)
            np.floor(part, out=t)
            np.copyto(low, t, casting='unsafe')
            sub(part, t, out=part)
            sub(part, 1, out=less)
            add(low, 1, out=high)
            np.bitwise_and(low, 255, out=low)
            np.bitwise_and(high, 255, out=high)
        np.left_shift(r0, 8, out=r0)
        np.left_shift(r1, 8, out=r1)
        for row, col, dx, dy, corner in ((r0, c0, u, v, a), (r0, c1, u1, v, b), (r1, c0, u, v1, c), (r1, c1, u1, v1, d)):
            add(row, col, out=k)
            np.take(gx, k, out=corner, mode='wrap')
            mul(corner, dx, out=corner)
            np.take(gy, k, out=t, mode='wrap')
            mul(t, dy, out=t)
            add(corner, t, out=corner)
        for part, fade in ((u, fu), (v, fv)):       # u * u * u * (u * (u * 6 - 15) + 10)
            mul(part, 6, out=t)
            sub(t, 15, out=t)
            mul(part, t, out=t)
            add(t, 10, out=t)
            mul(part, part, out=fade)
            mul(fade, part, out=fade)
            mul(fade, t, out=fade)
        sub(1, fu, out=t)                           # ((a * (1-fu) + b * fu) * (1-fv) + (c * (1-fu) + d * fu) * fv) * 1.45
        add(mul(a, t, out=a), mul(b, fu, out=b), out=a)
        add(mul(c, t, out=c), mul(d, fu, out=d), out=c)
        sub(1, fv, out=t)
        add(mul(a, t, out=a), mul(c, fv, out=c), out=a)
        mul(a, 1.45, out=a)
        add(value, mul(a, weight, out=a), out=value)
        total += weight
        add(sub(mul(px, .8, out=spare), mul(py, .6, out=t), out=spare), .173 * scale, out=spare)
        sub(add(mul(px, .6, out=s), mul(py, .8, out=t), out=s), .317 * scale, out=py)
        px, spare = spare, px
        scale *= .5
        weight *= .52
    return np.divide(value, total, out=value)


def _doubles(a):
    """`a` as doubles lying row after row, or None where NumPy would work in another precision."""
    return np.ascontiguousarray(a, float) if a.dtype == float or a.dtype.kind in 'iub' else None


def _fbm_compiled(x, y, scale, seed, octaves):
    """fbm by kernels.c; None where it doesn't apply."""
    x, y = _doubles(x), _doubles(y)
    if kernels.lib is None or x is None or y is None or not np.isscalar(scale) or not x.size:
        return None
    out = np.empty(x.shape)
    tables = [_table(seed + i * 37) for i in range(octaves)]
    gx, gy = ((ctypes.c_void_p * octaves)(*(t[k].ctypes.data for t in tables)) for k in (0, 1))
    at = [a.ctypes.data for a in (x, y, out)]

    def run(span):
        kernels.lib.fbm(*(p + span[0] * 8 for p in at), span[1] - span[0], float(scale), octaves, gx, gy)
    blocks(run, x.size, 32768)
    return out


def fbm(x, y, scale=900, seed=100, octaves=4):
    """Drop-in for mapworkshop.mapkit.earth.fbm (same arguments, same result)."""
    x, y = np.broadcast_arrays(np.asarray(x), np.asarray(y))
    out = _fbm_compiled(x, y, scale, seed, octaves)
    if out is not None:
        return out
    if x.dtype != float and _doubles(x) is None or y.dtype != float and _doubles(y) is None:
        return _toolkit['fbm'](x, y, scale, seed, octaves)
    if x.ndim < 2 or x.size < SMALL or WORKERS == 1:
        return _fbm_block(x, y, scale, seed, octaves)
    # Blocks of ~32k cells: they stay in cache, and there are enough of them
    # to keep every worker busy.
    out = np.empty(x.shape, dtype=float)

    def run(span):
        a, b = span
        out[a:b] = _fbm_block(x[a:b], y[a:b], scale, seed, octaves)
    blocks(run, x.shape[0], max(1, 32768 // max(1, int(np.prod(x.shape[1:])))))
    return out


def blur(a, weights, radius):
    """A separable blur, down then across, the edges repeated and the terms summed in the weights' order (terrain.gaussian)."""
    a = np.ascontiguousarray(a, float)
    h, w = a.shape
    if kernels.lib is not None and a.size:
        weights = np.ascontiguousarray(weights, float)
        down, out = np.empty(a.shape), np.empty(a.shape)
        rows = max(1, 32768 // w)
        blocks(lambda span: kernels.lib.blur_down(a.ctypes.data, down.ctypes.data, h, w, weights.ctypes.data, radius, *span), h, rows)

        def across(span):
            line = np.empty(w + 2 * radius)
            kernels.lib.blur_across(down.ctypes.data, out.ctypes.data, line.ctypes.data, w, weights.ctypes.data, radius, *span)
        blocks(across, h, rows)
        return out
    result = a
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(result, pad, mode='edge')
        out = np.zeros(a.shape)

        def run(span, axis=axis, padded=padded, out=out):
            # A block of whole rows, the same sums in the same order on fewer cells.
            first, last = span
            part, term = out[first:last], np.empty((last - first, w))
            for i, weight in enumerate(weights):
                np.multiply(padded[first + i:last + i] if axis == 0 else padded[first:last, i:i + w], weight, out=term)
                np.add(part, term, out=part)
        blocks(run, h, max(1, 65536 // max(1, w)))
        result = out
    return result


def distance_to(mask):
    """Drop-in for mapworkshop.mapkit.relief.distance_to."""
    if kernels.lib is None or not np.size(mask):
        return _toolkit['distance_to'](mask)
    h, w = mask.shape
    d = np.ascontiguousarray(np.where(mask, 0., float(h + w)))
    kernels.lib.distance_to(d.ctypes.data, h, w, 2 ** .5)
    return d


def thermal_erosion(height, iterations=28, spacing=10, talus=.72):
    """Drop-in for mapworkshop.mapkit.earth.thermal_erosion."""
    if kernels.lib is None or not np.size(height):
        return _toolkit['thermal_erosion'](height, iterations, spacing, talus)
    z = np.array(height, dtype=float, order='C')
    h, w = z.shape
    limits = np.array([talus * spacing * np.hypot(dx, dy) for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1))])
    delta, row = np.empty(z.shape), np.empty(w + 1)
    kernels.lib.thermal_erosion(z.ctypes.data, delta.ctypes.data, row.ctypes.data, h, w, iterations, limits.ctypes.data)
    return z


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
    from mapworkshop.mapkit import earth, relief
    _toolkit.update(fbm=earth.fbm, thermal_erosion=earth.thermal_erosion, distance_to=relief.distance_to)
    earth.fbm, earth.thermal_erosion, relief.distance_to = fbm, thermal_erosion, distance_to
    from companion.generation import fastmap
    fastmap.install()
