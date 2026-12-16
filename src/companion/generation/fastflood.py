"""Reachability fast: the same answer as mapkit.walkable.flood (cells reachable from the seeds over passable
cells, 8-connected), from runs along the rows joined across rows - a few thousand runs instead of hundreds
of frontier steps over the whole grid. The toolkit's flood was about 3 s of every forge (2026-11-30
profile); this one is exact, cell for cell (tools/test_fastflood.py checks it against the toolkit's)."""
import numpy as np


def _runs(passable):
    """(row, start, end) of every run of True cells, end exclusive, in row order; and each row's first run."""
    h, w = passable.shape
    p = np.zeros((h, w + 2), np.int8)
    p[:, 1:-1] = passable
    d = np.diff(p, axis=1)
    sr, sc = np.nonzero(d == 1)
    er, ec = np.nonzero(d == -1)
    first = np.searchsorted(sr, np.arange(h + 1))
    return sr, sc, ec, first


def flood(passable, seeds):
    passable = np.asarray(passable, bool)
    h, w = passable.shape
    reached = np.zeros((h, w), bool)
    seeds = [(int(y), int(x)) for y, x in seeds if 0 <= y < h and 0 <= x < w and passable[y, x]]
    if not seeds:
        return reached
    rows, starts, ends, first = _runs(passable)
    n = len(rows)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    starts_l, ends_l = starts.tolist(), ends.tolist()
    first_l = first.tolist()
    for r in range(1, h):
        a, a_end = first_l[r - 1], first_l[r]
        b, b_end = first_l[r], first_l[r + 1]
        i, j = a, b
        while i < a_end and j < b_end:
            # 8-connected: runs touch if they overlap or meet at a corner
            if starts_l[j] <= ends_l[i] and starts_l[i] <= ends_l[j]:
                ri, rj = root(i), root(j)
                if ri != rj:
                    parent[ri] = rj
            if ends_l[i] < ends_l[j]:
                i += 1
            else:
                j += 1
    wanted = set()
    for y, x in seeds:
        k = first_l[y] + int(np.searchsorted(starts[first_l[y]:first_l[y + 1]], x, side='right')) - 1
        wanted.add(root(k))
    keep = np.fromiter((root(k) in wanted for k in range(n)), bool, n)
    for k in np.nonzero(keep)[0]:
        reached[rows[k], starts_l[k]:ends_l[k]] = True
    return reached


def label(passable):
    """Every 8-connected part of the passable cells in one pass: (labels, sizes) - labels an int grid, 0 where not
    passable, 1..n for the parts; sizes[k] the cell count of part k (sizes[0] = 0)."""
    passable = np.asarray(passable, bool)
    h, w = passable.shape
    out = np.zeros((h, w), np.int32)
    rows, starts, ends, first = _runs(passable)
    n = len(rows)
    if not n:
        return out, np.zeros(1, np.int64)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    starts_l, ends_l, first_l = starts.tolist(), ends.tolist(), first.tolist()
    for r in range(1, h):
        i, a_end = first_l[r - 1], first_l[r]
        j, b_end = first_l[r], first_l[r + 1]
        while i < a_end and j < b_end:
            if starts_l[j] <= ends_l[i] and starts_l[i] <= ends_l[j]:
                ri, rj = root(i), root(j)
                if ri != rj:
                    parent[ri] = rj
            if ends_l[i] < ends_l[j]:
                i += 1
            else:
                j += 1
    roots = np.fromiter((root(k) for k in range(n)), np.int64, n)
    ids = np.unique(roots, return_inverse=True)[1] + 1
    sizes = np.zeros(int(ids.max()) + 1, np.int64)
    np.add.at(sizes, ids, ends - starts)
    for k in range(n):
        out[rows[k], starts_l[k]:ends_l[k]] = ids[k]
    return out, sizes
