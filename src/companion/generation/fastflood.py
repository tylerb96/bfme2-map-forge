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


def _joined(passable):
    """The runs of `passable`, and root(i): the run that stands for run i's whole connected patch."""
    h, w = passable.shape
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
    return rows, starts, ends, first, root


def flood(passable, seeds):
    passable = np.asarray(passable, bool)
    h, w = passable.shape
    reached = np.zeros((h, w), bool)
    seeds = [(int(y), int(x)) for y, x in seeds if 0 <= y < h and 0 <= x < w and passable[y, x]]
    if not seeds:
        return reached
    rows, starts, ends, first, root = _joined(passable)
    n = len(rows)
    starts_l, ends_l, first_l = starts.tolist(), ends.tolist(), first.tolist()
    wanted = set()
    for y, x in seeds:
        k = first_l[y] + int(np.searchsorted(starts[first_l[y]:first_l[y + 1]], x, side='right')) - 1
        wanted.add(root(k))
    keep = np.fromiter((root(k) in wanted for k in range(n)), bool, n)
    for k in np.nonzero(keep)[0]:
        reached[rows[k], starts_l[k]:ends_l[k]] = True
    return reached


def scraps(mask, least):
    """The cells of `mask` in connected patches of fewer than `least` cells."""
    mask = np.asarray(mask, bool)
    out = np.zeros(mask.shape, bool)
    rows, starts, ends, _, root = _joined(mask)
    if not len(rows):
        return out
    roots = np.fromiter((root(i) for i in range(len(rows))), int, len(rows))
    size = np.bincount(roots, weights=ends - starts, minlength=len(rows))
    for k in np.nonzero(size[roots] < least)[0]:
        out[rows[k], starts[k]:ends[k]] = True
    return out
