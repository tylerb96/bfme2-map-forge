"""What each base's land is worth, by the rules BFME2 1.09 itself plays by.

Land share alone was a poor judge: the same bar that sent our maps back would have failed 57% of the official maps for
3-8 players and 43% of the 1.09 community ones (28 and 172 maps, 2026-12-25). What land gives a player is resources,
and the game's rules for those are the same for all six factions (its ini files, and the open engine's claim code):

- a resource building (farm, mallorn, mine shaft, furnace, slaughterhouse) costs 300 and pays 25 every 6 seconds,
  times the share it holds of the ground within 300 of it;
- cliffs, water and wades never count, nor ground another building already holds;
- the more of them a player has, the less each one pays (PAY): six pay as much as 5.4, ten as much as 7.3.

So the first farms decide the opening, and land past a dozen is worth little. For each base the farms a player would lay
are laid here - best ground, nearest first - and two things compared: the opening (the six nearest) and the whole game
(all of them, each counted by how much nearer it is than to an enemy). Not measured: the factions' own strengths (a map
is made before they are picked), walls, chokes and the armies' speeds."""
import math

import numpy as np

PAY = (1.0, 1.0, 1.0, .95, .90, .90, .90, .85, .79, .76, .73)   # ResourceModifierValues, 1.09: by buildings owned
CLAIM = 15              # a resource building's reach in cells of 20 (300; TerrainResourceCellSize)
OPENING = 6             # the farms of the opening
MOST = 14               # ...and as many as are worth laying
WORTH = .35             # a farm holding less of its ground than this isn't laid
FAR = 3500.0            # ...nor one a longer walk than this
KEEP_OFF = 230.0        # the fortress itself stands here

_yy, _xx = np.mgrid[-CLAIM:CLAIM + 1, -CLAIM:CLAIM + 1]
_DISC = _yy ** 2 + _xx ** 2 <= CLAIM ** 2


def walks(walk, starts, step=20.0):
    """The walk from each start to every cell of `walk`, as mapworkshop's strategy.distance_field measures it (eight
    ways, no cutting corners), many times faster: the whole front moves at once instead of cell by cell."""
    from mapworkshop.mapkit.checks import strategy
    h, w = walk.shape
    W = w + 2
    open_ = np.pad(walk, 1).ravel()
    ways = []
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
        off, cost = dy * W + dx, step * (1.41421 if dy and dx else 1.0)
        may = open_ & np.roll(open_, -off)
        if dy and dx:
            may &= np.roll(open_, -dy * W) & np.roll(open_, -dx)
        ways.append((off, cost, may))
    out = np.full((len(starts), h, w), np.inf)
    for i, p in enumerate(starts):
        at = strategy.cell_of(walk, p)
        if at is None:
            continue
        far = np.full(open_.shape, np.inf)
        front = np.array([(at[0] + 1) * W + at[1] + 1])
        far[front] = 0.0
        while len(front):
            to, cost = [], []
            for off, c, may in ways:
                f = front[may[front]]
                to.append(f + off)
                cost.append(far[f] + c)
            to, cost = np.concatenate(to), np.concatenate(cost)
            nearer = cost < far[to] - 1e-6
            to, cost = to[nearer], cost[nearer]
            order = np.argsort(-cost, kind='stable')         # the nearest is written last, and stays
            far[to[order]] = cost[order]
            front = np.unique(to)
        out[i] = far.reshape(h + 2, W)[1:-1, 1:-1]
    return out


def pay(n):
    """What each of `n` resource buildings pays, 1 = in full."""
    return PAY[n] if n < len(PAY) else max(0.0, PAY[-1] - .02 * (n - len(PAY)))


def income(shares):
    """What farms holding these shares pay together, in farms' worth."""
    best, held = 0.0, 0.0
    for n, s in enumerate(sorted(shares, reverse=True), 1):
        held += s
        best = max(best, pay(n) * held)
    return best


def farms(free, legal, dist):
    """The farms a player would lay: [(share of its ground, walk from the base, row, column)], in cells of 20."""
    pad = np.pad(free, CLAIM).astype(np.float32)
    rows, cols = np.nonzero(legal & (dist > KEEP_OFF) & (dist < FAR))
    even = (rows % 2 == 0) & (cols % 2 == 0)
    rows, cols = rows[even], cols[even]
    if not len(rows):
        return []
    size = 2 * CLAIM + 1
    windows = np.lib.stride_tricks.sliding_window_view(pad, (size, size))
    disc = _DISC.astype(np.float32)
    held = np.concatenate([np.tensordot(windows[rows[i:i + 4000], cols[i:i + 4000]], disc, 2)
                           for i in range(0, len(rows), 4000)]) / _DISC.sum()
    walk, out = dist[rows, cols], []
    while len(out) < MOST:
        good = np.where(held >= WORTH, held - walk / 6000.0, -9.0)
        k = int(np.argmax(good))
        if good[k] <= -9.0:
            break
        r, c = int(rows[k]), int(cols[k])
        out.append((float(held[k]), float(walk[k]), r, c))
        pad[r:r + size, c:c + size][_DISC] = 0
        near = np.nonzero((abs(rows - r) <= size) & (abs(cols - c) <= size))[0]
        held[near] = np.tensordot(windows[rows[near], cols[near]], disc, 2) / _DISC.sum()
        held[(abs(rows - r) < 4) & (abs(cols - c) < 4)] = 0          # another building can't stand on it
    return out


def bases(m, starts, sides=None):
    """[dict(opening, whole, farms, land, nearest)] for each start of the encoded map `m`; `sides`: each start's team
    (None: every base for itself). Opening and whole game in farms' worth; land: its share of the walkable ground;
    nearest: the walk to the nearest other base."""
    from companion import buildable
    from mapworkshop.mapkit import pathing
    from mapworkshop.mapkit.checks import strategy
    ground = pathing.terrain_grid(m)
    hm = m.heightmap()
    b = hm['border']
    z = hm['elevations'][b:b + ground.shape[0], b:b + ground.shape[1]] * .0390625
    walk, _ = strategy.walk_grid(m)
    h, w = min(ground.shape[0] // 2, walk.shape[0]), min(ground.shape[1] // 2, walk.shape[1])
    coarse = ground[1::2, 1::2][:h, :w]
    legal = buildable.legal(z, ground != 0)[1::2, 1::2][:h, :w]
    fields = walks(walk, starts)
    owner = np.argmin(fields, axis=0)[np.isfinite(fields.min(axis=0))]
    land = np.bincount(owner, minlength=len(starts)) / max(1, len(owner))
    cells = [strategy.cell_of(walk, p) for p in starts]
    nearest = [min((float(fields[j][cells[i]]) for j in range(len(starts)) if j != i and cells[i]), default=math.inf)
               for i in range(len(starts))]
    fields = fields[:, :h, :w]
    sides = list(sides) if sides is not None else list(range(len(starts)))
    own = np.argmin(fields, axis=0)
    free = (coarse == 0) & np.isfinite(fields.min(axis=0))
    out = []
    for i in range(len(starts)):
        foes = [j for j in range(len(starts)) if sides[j] != sides[i]]
        foe = fields[foes].min(axis=0) if foes else np.full((h, w), np.inf)
        laid = farms(free, legal & (own == i), fields[i])
        opening = income([f[0] for f in sorted(laid, key=lambda f: f[1])[:OPENING]])
        kept = []
        for share, d, r, c in laid:
            e = float(foe[r, c])
            # half counted midway to an enemy, wholly once the enemy's walk is twice as long
            kept.append(share * (1.0 if math.isinf(e) else min(1.0, max(0.0, .5 + 1.5 * (e - d) / max(1.0, e + d)))))
        out.append(dict(opening=round(opening, 3), whole=round(income(kept), 3), farms=len(laid), land=float(land[i]),
                        nearest=round(nearest[i]) if math.isfinite(nearest[i]) else None))
    return out


def by_side(worth, teams, key):
    """Each side's `key` per player: teams are consecutive blocks of starts."""
    v = [w[key] for w in worth]
    if not teams:
        return v
    out, k = [], 0
    for n in teams:
        out.append(sum(v[k:k + n]) / n)
        k += n
    return out


def spread(values):
    """How far the side farthest from the average is off it, as a share of the average."""
    mean = sum(values) / max(1, len(values))
    return max(abs(v - mean) for v in values) / mean if mean > 0 else 0.0
