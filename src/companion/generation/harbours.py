"""Harbours: whether a port is worth its place (roadmap P1.W1/W2).

Not by the size of its water. Measured by size, ports kept turning up where they were no use (owner 2026-11-30:
"useless ports that go to tiny bodies of water"; 2026-12-03: "in useless areas and they are pointless a lot of the
time"; 2026-12-08: "Maybe you need a different approach ... this issue has been recurring for a long time") - a pond
joined to a lake by a ford counted as the lake, a bay's narrow arm as the sea.

A port matters when a fleet built there does something an army on foot can't. Its water is water a ship can sail -
deeper than terrain.DEEP_WATER and SHIP_CLEAR from either bank (not a ford, a river's channel or a narrow arm), at
least MIN_KM2 of it - and from its base's harbour (the beach on that water the base reaches soonest) the fleet can:
- carry an army to a landing within LANDING_REACH of an enemy's base by a voyage (the walk to the harbour, then the
  sail) that beats the march there by SHORTCUT; or
- reach land no march reaches (an island, an islet and what stands on it); or
- lay siege: sail within SIEGE_REACH of an enemy's base (the warships' engines reach ashore).
Distances are travelled, not straight: over the routing grid (terrain.STRIDE), round headlands and up valleys.
"""
import heapq
import math

import numpy as np

from mapworkshop.mapkit.relief import distance_to

from companion.generation.fastflood import flood
from companion.generation.terrain import CELL, STRIDE

SHIP_CLEAR = 40.0       # deep water a ship needs either side of it (a ford, a river's channel, a narrow arm: none)
MIN_KM2 = 2.5           # and at least this much of it (the reference maps' ports, local/scratch/port_ref.py:
                        # EA's 90% on 3.5 km2 or more, 6% under 3; ours had 53% under 3)
LANDING_REACH = 1600.0  # a landing this near an enemy's base puts an army at its door
SIEGE_REACH = 900.0     # a fleet this near an enemy's base can bombard it
LANDING_BANK = 400.0    # a landing is gentle shore this near the ship's water (the army wades in over the shelf)
SHORTCUT = 1.3          # the voyage beats the march by this much
ISLAND_CELLS = 12        # coarse cells (40 x 40) of land no march reaches: an island worth the voyage
PORT_APART = 700.0      # ports at least this far apart (a port for each of three bases on one beach was a row)
EDGE = 400.0            # and this far inside the map's edge (one stood in the corner)
HOME_SLACK = 1200.0     # a port this much farther to walk to than its base's nearest beach is still its harbour
LAUNCH_OUT = (90.0, 140.0, 190.0, 240.0, 300.0)   # where, out from a port, its ship's water is looked for
_STEPS = ((-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
          (-1, -1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (1, 1, 1.4142))


def _travel(passable, src):
    """Distance travelled (world units) from coarse cell `src` over `passable` (coarse); inf where it can't go."""
    h, w = passable.shape
    out = np.full((h, w), np.inf)
    out[src] = 0.0
    queue = [(0.0, src)]
    step = STRIDE * CELL
    while queue:
        g, (r, c) = heapq.heappop(queue)
        if g > out[r, c]:
            continue
        for dr, dc, length in _STEPS:
            u, v = r + dr, c + dc
            if 0 <= u < h and 0 <= v < w and passable[u, v]:
                ng = g + length * step
                if ng < out[u, v]:
                    out[u, v] = ng
                    heapq.heappush(queue, (ng, (u, v)))
    return out


class Harbours:
    """`useful(x, y, angle)`: whether a port at (x, y) launching towards `angle` is worth its place. Fields are
    computed once a body of water or a base is first asked about."""

    def __init__(self, t, starts, team_ids=None):
        self.t, self.starts = t, [tuple(s) for s in starts]
        self.team = list(team_ids) if team_ids is not None else list(range(len(starts)))
        water = t.water if t.water is not None else np.zeros(t.z.shape, bool)
        deep = water & t.deep if t.water is not None else np.zeros(t.z.shape, bool)
        self.sail = deep & (distance_to(~deep) * CELL >= SHIP_CLEAR) if deep.any() else deep
        S = STRIDE
        rock = getattr(t, 'rock', None)
        walk = ~t.deep & (t.slope < .95)
        if rock is not None:
            walk &= ~rock
        self.walk = walk[::S, ::S]                                 # wading counts: armies cross fords
        self.land = (walk & ~water & (t.slope < .35))[::S, ::S]   # where an army can come ashore
        self.water = water[::S, ::S]
        self.cx, self.cy = t.x[::S, ::S], t.y[::S, ::S]
        self.bodies = []          # [mask, coarse mask, km2, landings (coarse), {base: (walk, pays)}, the way ashore]
        self.march = {}

    def _cell(self, x, y):
        r, c = self.t.cell(x, y)
        h, w = self.walk.shape
        return min(r // STRIDE, h - 1), min(c // STRIDE, w - 1)

    def _body(self, x, y, angle):
        for d in LAUNCH_OUT:
            r, c = self.t.cell(x + d * math.cos(angle), y + d * math.sin(angle))
            if self.sail[r, c]:
                for b in self.bodies:
                    if b[0][r, c]:
                        return b
                mask = flood(self.sail, [(r, c)])
                coarse = mask[::STRIDE, ::STRIDE]
                near = distance_to(coarse) * STRIDE * CELL <= LANDING_BANK if coarse.any() else coarse
                ashore = coarse | (near & self.water) | (self.land & near)   # the ship's water, the shelf, the beach
                ashore = flood(ashore, [tuple(int(v) for v in np.argwhere(coarse)[0])]) if coarse.any() else ashore
                landing = self.land & ashore            # (a beach of this water, not another's within reach)
                b = [mask, coarse, float(mask.sum()) * CELL * CELL / 1e6, landing, {}, ashore]
                self.bodies.append(b)
                return b
        return None

    def _march(self, i):
        if i not in self.march:
            self.march[i] = _travel(self.walk, self._cell(*self.starts[i]))
        return self.march[i]

    def _harbour(self, b, i):
        """(walk from base i to its beach on body b, whether a fleet from there pays) - cached. The beach is the
        landing base i reaches soonest; the voyage the walk there and the sail on; it pays when, to some enemy's door,
        the march is SHORTCUT longer than the voyage, or can't be made."""
        if i not in b[4]:
            march = self._march(i)
            home = b[3] & np.isfinite(march)
            if not home.any():
                b[4][i] = (np.inf, False)
                return b[4][i]
            rs, cs = np.nonzero(home)
            k = int(np.argmin(march[rs, cs]))
            walk = float(march[rs[k], cs[k]])
            sea = _travel(b[5], (int(rs[k]), int(cs[k])))
            landing = b[3] & np.isfinite(sea)
            pays = bool((landing & ~np.isfinite(march)).sum() >= ISLAND_CELLS)     # land no march reaches
            sailed = b[1] & np.isfinite(sea)
            for j, (jx, jy) in enumerate(self.starts):
                if pays:
                    break
                if self.team[j] == self.team[i]:
                    continue
                if (sailed & (np.hypot(self.cx - jx, self.cy - jy) <= SIEGE_REACH)).any():
                    pays = True                                                             # siege
                    break
                door = landing & (np.hypot(self.cx - jx, self.cy - jy) <= LANDING_REACH)
                if door.any() and np.any(march[door] >= SHORTCUT * (walk + sea[door])):     # (inf: no march at all)
                    pays = True
                    break
            b[4][i] = (walk, pays)
        return b[4][i]

    def useful(self, x, y, angle):
        ex, ey = self.t.extent
        if not (EDGE < x < ex - EDGE and EDGE < y < ey - EDGE):
            return False
        b = self._body(x, y, angle)
        if b is None or b[2] < MIN_KM2 or not b[3].any():
            return False
        i = min(range(len(self.starts)), key=lambda k: math.dist((x, y), self.starts[k]))
        walk, pays = self._harbour(b, i)
        if not pays:
            return False
        # on the base's own side of the water, not round the far shore
        to_port = self._march(i)[self._cell(x, y)]
        return not np.isfinite(to_port) or to_port <= walk + HOME_SLACK


def of(t, starts):
    """The map's Harbours (made once a forge: useful_ports and ensure_ports ask the same questions)."""
    key = tuple(tuple(s) for s in starts)
    cached = getattr(t, '_harbours', None)
    if cached is None or cached[0] != key:
        cached = (key, Harbours(t, starts, getattr(t, 'team_ids', None)))
        t._harbours = cached
    return cached[1]
