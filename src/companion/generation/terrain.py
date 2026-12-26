"""The landscape: relief, water and the travel network, as one height array.

How it is built, and why each step is there:

1. Landforms. Domain-warped fractal noise (mapkit.earth.fbm, vectorized)
   at three scales - broad swells, hills, and a ridged or billowed
   component the region's profile weights - instead of one fractal sum,
   which reads as the same bumpiness everywhere. Warping bends the
   features so ridges and valleys curve like eroded country rather than
   following noise-lattice directions. A light talus pass rounds what is
   left. In free-for-all layouts the noise is sampled through a mirror
   fold around the map centre (symmetry.mirror_fold) so every player's
   wedge is the same ground, seamlessly.
2. A rim. Real skirmish maps are bowls: hills and ridges rise towards the
   edge, framing the play area instead of stopping at a flat cut-off.
3. Start plateaus. Every start sits on level ground at one shared height
   (fair), fully flat out to START_FLAT and easing back into the land; the
   relief is also calmed out to START_CALM so the farm rings around the
   base have buildable ground.
4. Water. One standing-water plane covers the map (the Greywater Marches
   method in the vendored toolkit); every dry cell stays above it and only
   carved channels hold water. Rivers are routed edge to edge with A* over
   a cost that prefers low ground and stays well clear of bases, entering
   and leaving through the gaps between starts. They are smoothed, given a
   meander, and carved with a bed and gentle banks whose slope stays
   walkable. Streams are shallow enough to wade (FORD_DEPTH) along their
   whole length; rivers are deep, with fords where travel routes cross.
5. Travel corridors. A* routes between neighbouring starts and from each
   start to the centre, graded smooth and later kept clear of trees and
   rocks and painted as worn tracks. These are what guarantee every base
   can reach every other - for the AI as much as for players.

Coordinates: arrays are [row, col] over the whole stored grid (border
included); world x = (col - border) * 10, world y = (row - border) * 10.
"""
import heapq
import math
import os
import random
import zlib
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from mapworkshop.mapkit.earth import thermal_erosion
from companion.generation.feature_scale import fbm, gradient_noise, m
from mapworkshop.mapkit.relief import distance_to

from companion.generation import landforms
from companion.generation.symmetry import mirror_fold

CELL = 10.0
MAX_BUILD_SLOPE = 0.55          # mapkit/author.py's own max slope for valid building placement
FORD_DEPTH = 3.0                # wadeable: BFME2 AIData's water limits are 5 (shallow) and 6 (deep)
DEEP_WATER = 6.0                # the game's pathfinder: water more than 6 deep is impassable (mapkit.pathing)
BEACH_DEPTH = 2.5               # the walkable shelf along a lake's or deep river's shore
START_FLAT = 450.0              # fully level radius around each start: the fortress and its first buildings (official yards ~450; owner 2026-12-01 "maybe the base yards are too large")
START_BLEND = 750.0             # level ground eases back into the land by here
# Water keeps this far from a base (lakes on rivers, ponds, lake sites, a moat): the old yard reach - the smaller
# yards above left lakes room to reach into a base (knobs play-3v1: a base stood in a lake's deep water).
WATER_CLEAR = 1100.0
# On a crowded map (6+ bases) each base's ground stays level out to here under the tiers and grown features, for
# its farm rings.
CROWD_YARD = 1000.0       # (was 1500: 8 such discs flattened most of the map back; farms per base unchanged at 830-1500 - local/scratch/crowd_farms.py)
YARD_SHIFT = 0.0                # the level yard's edge this far past START_FLAT on average (was 120)
YARD_WANDER = 70.0              # ...wandering this far in and out (was 150)
YARD_BLEND = 600.0              # the yard's edge eased back into the land by here, past the wander (was START_BLEND)
YARD_CALM = .85                 # the land's relief kept round a base, out to START_CALM (was .55)
START_CALM = 1200.0             # relief is softened out to here, for the farm rings
RIVER_CLEAR_OF_STARTS = 1450.0  # river centrelines stay at least this far from every start
RIVER_OFF_MAP = 120.0           # a river's route cost per coarse cell off the playable map (near a base: 80)
# On a mirrored map the rivers run down the gaps between the bases, which on
# a crowded map are narrower than that: these are the closest a centreline
# may come there (the outer farm ring is ~860 out; a stream's water ends ~50
# either side of its line, a river's ~110).
RADIAL_CLEAR = dict(stream=1000.0, river=1180.0, braided=1220.0)
MIN_GROUND = 30.0               # the lowest playable ground is lifted to at least this height
CORRIDOR_HALF = 130.0           # half-width of the graded, obstacle-free travel corridors


def default_extent(player_count):
    """Cell grid size (width = height; world units = cells * 10). Measured off
    the install's stock and community maps: 320-650 cells, scaling with player
    count, every 8-player map 560 or larger."""
    return int(min(620, max(480, 460 + 20 * player_count)))


def smoothstep(a, b, v):
    t = np.clip((v - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def gaussian(a, sigma):
    """Separable Gaussian blur with edge padding (float-preserving)."""
    radius = max(1, math.ceil(sigma * 3))
    offsets = np.arange(-radius, radius + 1)
    weights = np.exp(-.5 * (offsets / sigma) ** 2)
    weights /= weights.sum()
    from companion.generation.fastnoise import blur
    return blur(a, weights, radius)


def chaikin(points, rounds):
    for _ in range(rounds):
        if len(points) < 3:
            return points
        out = [points[0]]
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            out += [(.75 * ax + .25 * bx, .75 * ay + .25 * by), (.25 * ax + .75 * bx, .25 * ay + .75 * by)]
        out.append(points[-1])
        points = out
    return points


def resample(points, step):
    """Points every `step` world units along a polyline (ends included)."""
    if len(points) < 2:
        return list(points)
    out = [points[0]]
    carry = 0.0
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        seg = math.hypot(bx - ax, by - ay)
        s = step - carry
        while s <= seg:
            f = s / seg
            out.append((ax + (bx - ax) * f, ay + (by - ay) * f))
            s += step
        carry = seg - (s - step)
    if math.dist(out[-1], points[-1]) > step * .3:
        out.append(points[-1])
    return out


def astar(cost, start, goals):
    """Cheapest 8-connected path over `cost` (>= 1 per cell) from `start` to
    any cell in `goals` (a set of (row, col)). Returns [(row, col), ...]."""
    h, w = cost.shape
    goals = set(goals)
    single = next(iter(goals)) if len(goals) == 1 else None
    best = np.full(cost.shape, np.inf)
    prev = np.full(cost.shape, -1, dtype=np.int64)
    best[start] = 0.0
    queue = [(0.0, 0.0, start)]
    steps = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
             (-1, -1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (1, 1, 1.4142)]
    while queue:
        _, g, (r, c) = heapq.heappop(queue)
        if g > best[r, c]:
            continue
        if (r, c) in goals:
            path = [(r, c)]
            while prev[r, c] >= 0:
                r, c = divmod(int(prev[r, c]), w)
                path.append((r, c))
            return path[::-1]
        for dr, dc, length in steps:
            rr, cc = r + dr, c + dc
            if not (0 <= rr < h and 0 <= cc < w):
                continue
            ng = g + .5 * (cost[r, c] + cost[rr, cc]) * length
            if ng < best[rr, cc]:
                best[rr, cc] = ng
                prev[rr, cc] = r * w + c
                if single is not None:
                    dy, dx = abs(rr - single[0]), abs(cc - single[1])
                    heuristic = max(dy, dx) + .4142 * min(dy, dx)
                else:
                    heuristic = 0.0
                heapq.heappush(queue, (ng + heuristic, ng, (rr, cc)))
    return []


@dataclass
class Terrain:
    """Everything the later steps need to know about the ground: heights,
    the noise coordinates (folded, so a fair map's shares match), water,
    roads, rock, and the masks (wet, hard, sea ...) that keep woods,
    hamlets and lairs off the wrong ground."""
    z: np.ndarray
    x: np.ndarray
    y: np.ndarray
    sx: np.ndarray                  # noise sampling coordinates (mirror-folded in FFA)
    sy: np.ndarray
    border: int
    width: int                      # playable cells
    height: int
    starts: list
    start_level: float
    water_level: float | None = None
    rivers: list = field(default_factory=list)
    lakes: list = field(default_factory=list)
    corridors: list = field(default_factory=list)   # world polylines
    fords: list = field(default_factory=list)       # world points
    slope: np.ndarray = None
    water: np.ndarray = None        # bool: under the water plane
    deep: np.ndarray = None         # bool: too deep to wade
    deck: np.ndarray = None         # bool: walked on a bridge's deck (the ground under it is not walkable)
    water_dist: np.ndarray = None   # world units to the nearest water cell (large if none)
    corridor_dist: np.ndarray = None
    start_dist: np.ndarray = None
    track: np.ndarray = None        # 0..1 worn-track intensity along corridors

    @property
    def extent(self):
        return self.width * CELL, self.height * CELL

    def cell(self, x, y):
        """(row, col) of a world point, clamped to the array."""
        h, w = self.z.shape
        # Plain min/max: np.clip on one number costs ~50x more, and this runs
        # tens of thousands of times a map.
        return (min(max(round(y / CELL) + self.border, 0), h - 1),
                min(max(round(x / CELL) + self.border, 0), w - 1))

    def window(self, x, y, radius):
        """Array slices covering a disc of `radius` world units, plus its local distance field."""
        h, w = self.z.shape
        r, c = self.cell(x, y)
        k = int(math.ceil(radius / CELL)) + 1
        rs, cs = slice(max(0, r - k), min(h, r + k + 1)), slice(max(0, c - k), min(w, c + k + 1))
        d = np.hypot(self.x[rs, cs] - x, self.y[rs, cs] - y)
        return (rs, cs), d

    def refresh(self):
        dy, dx = np.gradient(self.z, CELL)
        self.slope = np.hypot(dx, dy)
        if self.water_level is not None:
            self.water = self.z < self.water_level
            self.deep = self.z < self.water_level - DEEP_WATER
            upper = getattr(self, 'upper_water', None)
            if upper is not None:
                # a waterfall's stream and tarn (falls.py): water at their own height, as deep as a river
                self.water = self.water | upper
                self.deep = self.deep | upper
            self.water_dist = distance_to(self.water) * CELL if self.water.any() else np.full(self.z.shape, 1e6)
        else:
            self.water = np.zeros(self.z.shape, bool)
            self.deep = self.water
            self.water_dist = np.full(self.z.shape, 1e6)
        return self

    def regrade(self):
        """Recompute slope only (cheap) after local edits such as pads."""
        dy, dx = np.gradient(self.z, CELL)
        self.slope = np.hypot(dx, dy)

    def flatten_pad(self, x, y, flat, blend, target=None):
        """Level a pad (fully within ~70% of `flat`, easing back by `blend`),
        never filling water: used for farm sites, lairs and capturable sites.
        Not a perfect disc: its outline wanders by direction and its outer
        ring keeps a little of the ground's own rise and fall - a ring of
        perfect circles round every farm read as stamped on."""
        (rs, cs), d = self.window(x, y, blend)
        patch = self.z[rs, cs]
        if target is None:
            target = float(np.median(patch[d < max(flat * .6, 40)]))
        shape = _wobble(self.x[rs, cs] - x, self.y[rs, cs] - y, random.Random(int(x * 7.3 + y * 13.1)))
        # The edge wanders by up to ~half the easing band (a pad cut into a
        # rise otherwise leaves a perfectly round wall); the core stays level.
        reach = d - ((blend - flat) * .5 + flat * .15) * np.clip(shape, -1, 1) * smoothstep(flat * .7, flat, d)
        wgt = 1 - smoothstep(flat, blend, reach)
        wgt = wgt * (1 - .3 * smoothstep(flat * .75, flat * 1.1, d) * (shape * .5 + .5))
        brim = None
        if self.water_level is not None:
            target = max(target, self.water_level + 2.0)
            # Never fill water the blend reaches: a pad near a stream would
            # otherwise dam it. The bank within ~60 of the water eases back
            # to its own height instead of being lifted.
            wet = patch < self.water_level + .5
            if wet.any():
                near_water = distance_to(wet) * CELL
                wgt = wgt * smoothstep(0, 60, near_water) * ~wet
                # ...and ground it raises comes down to the water as a bank: a hamlet's pad 70 above a marsh pool left
                # the pool at the bottom of a round well (g1412, 2026-12-25). The pad's own middle stays level.
                brim = self.water_level + 4.0 + PAD_BANK * near_water + 400.0 * (1 - smoothstep(flat * .6, flat, d))
        # ...nor cut a waterfall's banks away (falls.py): a lair's pad beside a high tarn left its water hanging
        falls = getattr(self, 'fall_clear', None)
        if falls is not None and falls[rs, cs].any():
            wgt = wgt * smoothstep(0, 60, distance_to(falls[rs, cs]) * CELL) * ~falls[rs, cs]
        # ...nor eat into the rock behind a dwarf hall's walls: a farm's pad by a great pier left a pit in its top, the
        # wall standing round it (g2232, 2026-12-26). The masonry meets rock at its full height.
        hold = getattr(self, 'hold', None)
        solid = self.rock if getattr(self, 'masonry', None) else hold['mount'] if hold else None
        if solid is not None:
            wgt = wgt * ~solid[rs, cs]
        new = patch * (1 - wgt) + target * wgt
        self.z[rs, cs] = new if brim is None else np.where(new > patch, np.maximum(patch, np.minimum(new, brim)), new)


PAD_BANK = .45         # the steepest bank a raised pad makes above water within its reach (walkable, under IMPASSABLE_SLOPE)


CALM_STYLES = (('rolling', .1), ('calm', .35), ('still', .55))   # owner 2026-12-01: bold lines carry the map, not a blanket of bumps
# Levels (owner 2026-12-01: "a lot of the maps feel overly flat ... some unique variations in height or natural
# 'ramps' to create elevations would be neat. I think a lot of the community maps are good at this").
# Measured (local/scratch/relief.py): official multiplayer maps have 1-2 flat levels, community maps 1-4
# (about half 2+), 20-100 apart; ours always 1, lumpy (28% rolling ground against 7-12%).
LEVEL_COUNTS = ((1, .3), (2, .45), (3, .2), (4, .05))      # official median 1.5 levels, community 2 (relief.py)
LEVEL_STEPS = ((20, .2), (30, .3), (45, .25), (65, .17), (95, .08))   # official steps median 37, community 55; tall ones the exception
# a rise you walk up anywhere, a steep (still walkable) bank, or a cliff line walked only where a ramp is cut
LEVEL_BANKS = (('soft', .55), ('steep', .05), ('cliff', .4))   # owner 2026-12-02: buildable ground and smooth movement as on the designed maps (local/scratch/playcompare.py)   # broad steep banks paint as land; cliffs the exception
LOW_CLIFF = 26.0       # a step lower than this is never a cliff: knee-high rock stops an army, and from above looks like a scrap of path (g776)
LEAST_CLIFF = 40.0     # ...and one that is a cliff stands at least this high (official steps median 37): 30 still looked like a scrap (g2641)
LEVEL_CLIFF = 1.3      # a cliff bank's slope (impassable: over texturing.IMPASSABLE_SLOPE)
LEVEL_RAMP = .16       # the slope of a ramp where a road climbs a bank
LEVEL_CLEAR = 220.0    # levels keep this far from water
LEVEL_EDGE = 300.0     # ...from the map's edge
LEVEL_ROCK = 160.0     # ...and from impassable rock


CALM_BANK = .2           # the steepest the raised fields rise from a pool or stream
CALM_REACH = 1500.0      # how far from a base the calmed fields take to leave its yard's height


def _calm(t, seed):
    """Calm the open fields: the small and medium bumps of gentle open ground smoothed away toward a broad
    version of the land, so each level lies flat as on the real maps while the big shapes, rock, ridges,
    river valleys, base plateaus and routes stay. Returns the style drawn."""
    rng = random.Random(seed + 4520)
    style = rng.choices([s for s, _ in CALM_STYLES], weights=[w for _, w in CALM_STYLES])[0]
    if style == 'rolling':
        return dict(style=style)
    strength = .7 if style == 'calm' else .95
    sigma = rng.uniform(60, 95) if style == 'still' else rng.uniform(35, 55)   # wide: open ground lies as plains
    # Open low ground only, judged broadly (cell by cell it left a patchwork of smoothed and kept cells: wrinkles on
    # every hill - eye test 2026-12-01): gentle on the whole and not standing above its surroundings.
    gentle = 1 - smoothstep(.35, .55, gaussian(t.slope, 6))     # rolling ground runs .06-.3; walls and cliffs kept
    gentle = gentle * (1 - smoothstep(30, 60, gaussian(t.z, 6) - gaussian(t.z, 60)))  # hills, ridges, massifs kept (small bumps go)
    keep = smoothstep(START_FLAT, START_FLAT + 250, t.start_dist)      # a base's plateau is level already; roads follow
    if t.water_level is not None:
        wet_now = t.z < t.water_level                       # the water as it is now: the last pools too (a pool half-filled)
        to_water = distance_to(wet_now) * CELL if wet_now.any() else np.full(t.z.shape, 1e6)
        keep = keep * smoothstep(80, 160, to_water)
    w = strength * gentle * keep
    # Faded out with a wobble toward rock and the mountain frame: a plain cut-off ran parallel to the map's
    # edge and left a straight crease 700 long (knobs' natural shapes, 2026-12-01).
    nx, ny = (t.sx, t.sy) if t.fold > 1 else (t.x, t.y)
    wob = 140.0 * fbm(nx - 600, ny + 1300, scale=380, seed=seed + 4529, octaves=2)
    if getattr(t, 'rock', None) is not None and t.rock.any():
        w = w * smoothstep(60, 320, distance_to(t.rock) * CELL + wob)
    if getattr(t, 'frame', None) is not None and (t.frame > .02).any():
        w = w * smoothstep(80, 480, distance_to(t.frame > .02) * CELL + wob)
    w = gaussian(w, 4)
    # The broad shape of the open ground alone: a plain blur took in the rim's mountains and rock, lifted the
    # ground beside them and left a trench where the calming faded out (eye test 2026-12-01, eye_calmring.png).
    m = np.clip(w, .02, 1.0)
    broad = gaussian(t.z * m, sigma) / np.maximum(gaussian(m, sigma), 1e-6)
    # ...meeting each base's yard at the yard's own height, back to the broad shape by CALM_REACH: pulled straight to it,
    # the fields stood up to 50 above or below the yard, and a round bank ran all round every base (g198, g778; visual
    # survey 2026-12-25)
    near, lift = np.zeros(t.z.shape), np.zeros(t.z.shape)
    for px, py in t.starts:
        d = np.hypot(t.x - px, t.y - py)
        fade = 1 - smoothstep(START_FLAT, CALM_REACH, d)
        rim = (d > START_FLAT) & (d < START_FLAT + 250)
        if rim.any():
            lift += fade * float(np.median(t.z[d < START_FLAT * .8]) - broad[rim].mean())
            near += fade
    broad = broad + lift / np.maximum(near, 1.0)
    new = t.z * (1 - w) + broad * w
    if t.water_level is not None:
        new = np.where(t.z > t.water_level + 1, np.maximum(new, t.water_level + 1.5), new)   # no new ponds
        # ...and ground raised near water rises from it gently: the fields filled up round a marsh's pools and left
        # each at the bottom of a round well (three in a row in a village, g1307, 2026-12-25)
        new = np.where(new > t.z, np.maximum(t.z, np.minimum(new, t.water_level + 3.0 + CALM_BANK * to_water)), new)
    t.z = new
    t.refresh()
    return dict(style=style)


def _levels(t, seed, no_cliffs=False):
    """The land stands on tiers, as the designed maps do (local/scratch/struct_community.png: Hollin, Dunharrow,
    Eryn Laer): 1-3 broad tiers raised over the floor - each a big natural shape (noise in the folded
    coordinates, so a fair map's shares match) - joined to the ground below by a soft rise, a steep bank or a
    cliff line that is walked only where a road climbs it on a ramp. The tiers run right through the map, bases
    and all: a base stands wholly on one tier (its yard is never split by a bank), so bases and the land round
    them stand at different heights. The edge, water and the frame are kept clear. A cliff that would cut any
    ground off from the bases is eased to a steep bank. Returns what was drawn."""
    rng = random.Random(seed + 4530)
    count = rng.choices([c for c, _ in LEVEL_COUNTS], weights=[w for _, w in LEVEL_COUNTS])[0]
    if count == 1:
        return dict(count=1)
    bank = rng.choices([b for b, _ in LEVEL_BANKS], weights=[w for _, w in LEVEL_BANKS])[0]
    if no_cliffs and bank == 'cliff':
        bank = 'soft'                                   # Rock: None - no impassable walls anywhere
    ex, ey = t.extent
    # The folded coordinates only on a fair map: elsewhere they made Wild maps half-mirrored (knobs).
    nx, ny = (t.sx, t.sy) if t.fold > 1 else (t.x, t.y)
    wob = 160.0 * fbm(nx + 900, ny - 700, scale=420, seed=seed + 4539, octaves=2)
    if t.fold > 1:
        edge = min(ex, ey) / 2 - np.hypot(t.x - ex / 2, t.y - ey / 2) + wob
    else:
        edge = np.minimum(np.minimum(t.x, ex - t.x), np.minimum(t.y, ey - t.y)) + wob
    away = smoothstep(LEVEL_EDGE * .5, LEVEL_EDGE * 2.5, edge)
    allowed = np.ones(t.z.shape)
    land = np.ones(t.z.shape, bool)
    if t.water_level is not None:
        # The water as it is now (t.water_dist can predate the last pools: a lift filled one - knobs pools 55% deep)
        wet_now = t.z < t.water_level
        wd = distance_to(wet_now) * CELL if wet_now.any() else np.full(t.z.shape, 1e6)
        away = away * smoothstep(60, LEVEL_CLEAR + 200, wd + .5 * wob)
        allowed = allowed * smoothstep(40, 120, wd)
        land = ~wet_now
    if getattr(t, 'frame', None) is not None:
        allowed = allowed * (1 - smoothstep(0, .08, t.frame))
    open_ = land & (away > .5)
    if open_.mean() < .08:
        return dict(count=1, why='no room')
    ramp_w = 1 - smoothstep(CORRIDOR_HALF * .8, CORRIDOR_HALF * 2.2, t.corridor_dist)   # 1 on a road
    z0, slope0 = t.z.copy(), t.slope.copy()
    starts = [t.cell(px, py) for px, py in t.starts]

    yard_wob = np.clip(150 + 220 * fbm(nx, ny, scale=420, seed=seed + 4561, octaves=2), 0, 320)

    cliff_tiers = []          # the tiers draw() drew as cliffs

    def draw(kind):
        t.z = z0.copy()
        drawn, steps, sd_prev = [], [], None
        cliff_tiers.clear()
        trng = random.Random(seed + 4533)
        for tier in range(count - 1):
            step = float(trng.choices([s for s, _ in LEVEL_STEPS], weights=[w for _, w in LEVEL_STEPS])[0])
            step *= trng.uniform(.9, 1.1)
            scale = trng.uniform(1600, 2800)                                   # a few broad shapes, not many small
            n = fbm(nx + 5100 * (tier + 1), ny - 2300 * (tier + 1), scale=scale, seed=seed + 4531 + tier, octaves=2)
            n = n - 2.5 * (1 - away)                                            # steered clear of edge and water
            where = open_ if tier == 0 else open_ & (sd_prev > 250)
            if where.sum() < 3000:
                break
            share = trng.uniform(.35, .6) if tier == 0 else trng.uniform(.25, .5)
            cut = np.quantile(n[where], 1 - share)
            mask = gaussian(((n > cut) & land & (where if tier else True)).astype(float), 14) > .5
            # A tall step is never a steep bank: a band hundreds wide that units crawl up and nothing is built on
            # (local/scratch/steep_stage.py: steps of 70-100 took steep ground from .09 to .26). A cliff with ramps
            # takes it, as on the designed maps - or a soft rise where no cliff may stand.
            tk = kind if not (kind == 'steep' and step >= 55) else ('soft' if no_cliffs else 'cliff')
            if tk == 'cliff':
                tk, step = ('soft', step) if step < LOW_CLIFF else ('cliff', max(step, LEAST_CLIFF))
            if tk == 'cliff':
                cliff_tiers.append(tier)
            slope = {'soft': .13, 'steep': .36, 'cliff': LEVEL_CLIFF}[tk] * trng.uniform(.9, 1.05)
            width = 1.5 * step / slope                                          # smoothstep's steepest is 1.5/width
            # A base stands wholly on one tier: its yard, and the bank's whole width beyond it, take the tier of
            # the base itself.
            yard = START_FLAT + 1.5 * step / min(slope, LEVEL_RAMP * 2) / 2 + 80
            if len(t.starts) >= 6:
                yard = max(yard, CROWD_YARD)                # a crowded map keeps each base's farm rings on one level
            for (r, c) in starts:
                near = np.hypot(t.x - t.x[r, c], t.y - t.y[r, c]) - yard_wob < yard     # (outline wanders: no ring)
                # the base takes the tier most of its ground is on - not the one under its own spot: that cut a pit,
                # or raised a plateau, with a bank all round the base (local/scratch/slopeview.png: unbuildable rings)
                mask = np.where(near, bool(mask[near].mean() >= .5), mask)
            if mask.sum() < 3000:
                break
            sd = np.where(mask, distance_to(~mask), -distance_to(mask)) * CELL
            ramps = ramp_w
            if tk == 'cliff':
                # A cliff line is broken by natural ramps along its length (about a third of it), as the designed
                # maps cut them - not only where a road climbs it - so no tier is walled in.
                g = fbm(nx - 3100 * (tier + 1), ny + 1700 * (tier + 1), scale=trng.uniform(380, 620),
                        seed=seed + 4541 + tier, octaves=2)
                ramps = np.maximum(ramp_w, smoothstep(.22, .3, g))     # a short change: no wide smear of half-steep ground
            width = width + (1.5 * step / LEVEL_RAMP - width) * ramps
            t.z = t.z + step * smoothstep(-width / 2, width / 2, sd) * allowed
            drawn.append(float((mask & (allowed > .9)).mean()))
            steps.append(round(step))
            sd_prev = sd
        if not drawn:
            return None
        if t.fold > 1:
            # A fair map: every share takes the first share's lift (through the folded coordinates, as its noise does).
            H, W = t.z.shape
            rows = np.clip(np.round(t.sy / CELL).astype(int) + t.border, 0, H - 1)
            cols = np.clip(np.round(t.sx / CELL).astype(int) + t.border, 0, W - 1)
            t.z = z0 + (t.z - z0)[rows, cols]
            # ...but each share's own water and frame stay as they are: a lift copied from a share with no pool there
            # filled one (knobs: a pools lake only 55% deep, traced to here).
            t.z = z0 + (t.z - z0) * allowed
        return drawn, steps

    from companion.generation import texturing
    from companion.generation.fastflood import flood
    limit = .72 if no_cliffs else texturing.IMPASSABLE_SLOPE * .9     # Rock: None - well clear of the game's limit

    def walkable(z):
        dy, dx = np.gradient(z, CELL)
        w = np.hypot(dx, dy) < texturing.IMPASSABLE_SLOPE
        if t.water_level is not None:
            w &= z >= t.water_level - DEEP_WATER
        if getattr(t, 'rock', None) is not None:
            w &= ~t.rock
        return w

    before = flood(walkable(z0), starts[:1])

    def connected():
        """Every base still reaches every other, and the ground they reached before is still reached (less
        what the banks themselves now cover)."""
        w = walkable(t.z)
        after = flood(w, starts[:1])
        return all(after[s] for s in starts) and (before & w & ~after).sum() < 200

    def soften():
        """Where a bank rises over ground already steep, spread the rise more gently."""
        for sigma in (6, 10, 16, 24):
            dy, dx = np.gradient(t.z, CELL)
            bad = (np.hypot(dx, dy) > limit) & (slope0 <= limit)
            if not bad.any():
                return
            near = gaussian(bad.astype(float), sigma * .7) > .02
            lift = t.z - z0
            t.z = z0 + np.where(near, gaussian(lift, sigma), lift)

    # A cliff, then a steep bank, then a soft rise: the first that leaves the map whole (a bank may be
    # unwalkable where it crosses ground already steep, or as a cliff line, but never cuts ground off).
    order = {'cliff': ['cliff', 'soft'], 'steep': ['steep', 'soft'], 'soft': ['soft']}[bank]   # (a cliff that would cut ground off: a soft rise, not a steep band)
    for kind in order:
        out = draw(kind)
        if out is None:
            break
        if kind != 'cliff' and not cliff_tiers:      # (softening a cliff smears it into a wide half-steep band)
            soften()
        t.z = z0 + (t.z - z0) * allowed       # softening blurs the rise outward: the water and frame stay as they were
        if connected():
            t.refresh()
            return dict(count=len(out[0]) + 1, bank=kind, steps=out[1], share=[round(d, 2) for d in out[0]])
    t.z = z0
    t.refresh()
    return dict(count=1, why='no room' if out is None else 'would cut ground off')


def _wobble(dx, dy, rng, turn=0.0):
    """-1..1 by direction round a point: a few low lobes with random phases,
    for outlines that aren't perfect circles."""
    a = np.arctan2(dy, dx) - turn
    w = np.zeros(np.shape(dx))
    for k, amp in ((2, .45), (3, .35), (5, .2)):
        w = w + amp * np.sin(k * a + rng.uniform(0, math.tau))
    return w


def _sampling_coords(x, y, center, symmetry, start_angle):
    if symmetry > 1:
        return mirror_fold(x, y, center, symmetry, start_angle)
    return x, y


# Symmetry presets (owner, 2026-11-27): Mirror match 90, Balanced 60, Natural
# 40, Wild 10. Exact copies - every share's rock, water, coast and features
# the same shapes turned - only from FOLD up (Terrain ~85: "I would only
# expect to see that level of symmetry at levels above like 85"); below it
# each share has its own shapes, the relief keeps only a faint echo of the
# fold, and the lower the dial the freer the whole layout (rock masses,
# centrepiece and bases wander off the ring).
FOLD = .92


def mirror_strength(fairness):
    """How strongly free-for-all ground is mirrored between players, from the
    Terrain dial: fully mirrored from 90 up (Mirror match), not at all at 50
    or below, a blend between. Copies of shapes from FOLD (~87) up.
    (Owner 2026-12-12: "balanced is still far too symmetrical and ring like ... The constant rings and symmetry is
    not the point of the procedural generation." From 20 up, Balanced 60 was 86% the turned copy - landmass FREE
    ((FOLD - mirror) / FOLD) ** 2 = .14; now about half, .53, and the dials near 50 copy no land at all: their
    fairness is the even ground shares, the balance retries, the flow gates and the fair lair and site shares.)"""
    return float(np.clip((fairness - 50.0) / 40.0, 0.0, 1.0))


def relief_echo(mirror):
    """The folded relief's weight in the blend: full at the fold and above,
    fading faster below it, so a Balanced map's hills only echo each other."""
    return mirror if mirror >= FOLD else mirror * (mirror / FOLD) ** 3


def _relief(sx, sy, x, y, ex, ey, seed, style):
    """Relief (steps 1-2) sampled at coordinates (sx, sy). Returns (z, ridged)."""
    rough, ridge_w, billow_w, base_w, bias, v = style
    warp = v['warp']
    wx = sx + warp * fbm(sx, sy, scale=1700, seed=seed + 11, octaves=3)
    wy = sy + warp * fbm(sx + 7919, sy - 3343, scale=1700, seed=seed + 12, octaves=3)
    broad = fbm(wx, wy, scale=v['broad'], seed=seed + 21, octaves=3)
    hills = fbm(wx, wy, scale=v['hills'], seed=seed + 22, octaves=3 if v.get('ground') == 'smooth' else 4)
    ridged = (1 - np.abs(fbm(wx, wy, scale=v['ridges'], seed=seed + 23, octaves=4))) ** 2 * 2 - 1
    billow = np.abs(fbm(wx, wy, scale=v['billow'] * 1.6, seed=seed + 24, octaves=2)) * 2 - 1   # broad swells, not cells
    detail = (base_w * hills + ridge_w * ridged + billow_w * billow) / (base_w + ridge_w + billow_w)
    combined = max(v['broad_w'], .55) * broad + v.get('detail', 1.0) * detail
    combined = np.sign(combined) * np.abs(combined) ** v['sharpen']   # flat valleys, defined hills
    amplitude = (45 + 160 * rough + 110 * ridge_w) * v['amp']
    # smooth ground lies nearly flat between its tiers (the designed maps' plains); rolling swells; rugged all of it
    # (rolling .7, rugged 1.0 until 2026-12-09: the walkable ground's heights spread a median 167, EA's maps 68 and
    # the community's 62, and less of it lay flat: 63% under slope .08 against 79-85% - P1.T1, peak_ref.py,
    # playcompare.py)
    amplitude *= {'smooth': .35, 'rolling': .55, 'rugged': .75}.get(v.get('ground'), 1.0)
    z = bias + combined * amplitude
    # A rim: real skirmish maps are bowls, framed by rising ground.
    edge = np.minimum(np.minimum(x, ex - x), np.minimum(y, ey - y))
    rim_width = v['rim'] + 250 * fbm(sx, sy, scale=1200, seed=seed + 31, octaves=2)
    crest = .55 + .45 * (fbm(sx, sy, scale=600, seed=seed + 32, octaves=3) + 1) / 2 + .25 * np.clip(ridged, 0, 1)
    rim_hgt = (70 + 170 * rough + 90 * ridge_w) * v['rim_h']
    # A short rise the plains run up to - but never so short it turns into an unwalkable strip along the edge
    # (knobs: Rock None had 3.4% cliff): as steep as it may be and stay walkable.
    frame = v.get('frame', 'mountains')
    if frame == 'hills':                       # a low, wide rise: the plains roll on to the edge
        rim_hgt, rim_width = rim_hgt * .35, rim_width * 1.4
    elif frame == 'forest':                    # a low rim; the woods close the edge (vegetation.forest_field)
        rim_hgt = rim_hgt * .3
    if frame == 'cliffs':
        # a sheer wall at the very edge (impassable, like the mountains it stands for), the plains up to its foot
        # (its foot wanders in and out: at one distance from the border all round it boxed the map in with four
        # ruler-straight walls - 6 of 240 surveyed maps, 2026-12-25)
        wander = 700 * fbm(sx, sy, scale=900, seed=seed + 33, octaves=2) + 280 * fbm(sx, sy, scale=260, seed=seed + 34, octaves=2)
        foot = np.clip(np.maximum(rim_width * .28, 260.0) + wander, 110.0, 520.0)
        rim = smoothstep(0, 1, 1 - edge / foot) ** .5
        rim_hgt = rim_hgt * 1.15
    else:
        rim = smoothstep(0, 1, 1 - edge / np.maximum(rim_width * .55, 2.6 * rim_hgt)) ** 1.2
    z = z + rim_hgt * rim * crest
    return z, ridged


PROGRESS = None        # pipeline sets it: called with how far the build is (0..1), for the page's progress bars


def _tick(fraction):
    if PROGRESS is not None:
        try:
            PROGRESS(fraction)
        except Exception:
            pass


def build(profile, eco, starts, width, height, border, seed, symmetry=1, start_angle=-math.pi / 2, warnings=None,
          landform='open', mirror=1.0, waterform='auto', relief_scale=1.0, exact_bases=True, river_choice=None,
          varied=False, rock='auto', farm_min=6, landmass='continent', teams=None, pocket_strength=0.0,
          funnels=False, loose=False, links=None, blocked=(), front=None, dial=None, check=None):
    """The whole landscape for one map. `profile` is the blended biome profile
    (biomes.model.BlendedProfile), `eco` the resolved ecology; `starts` world
    points; `mirror` 0-1 how strictly free-for-all ground is mirrored
    (mirror_strength(fairness)). `check(t)` is called once the land and its
    water lie, before the slow finishing: it may raise to give this land up
    (pipeline: a map of the wrong size). Returns a refreshed Terrain."""
    warnings = warnings if warnings is not None else []
    rng = random.Random(seed)
    H, W = height + 2 * border, width + 2 * border
    yy, xx = np.indices((H, W))
    x = (xx - border) * CELL
    y = (yy - border) * CELL
    ex, ey = width * CELL, height * CELL
    center = (ex / 2, ey / 2)
    if symmetry <= 1:
        mirror = 0.0
    fx, fy = _sampling_coords(x, y, center, symmetry, start_angle)

    hs = profile.height
    rough = float(np.clip(hs.roughness, .05, .95))
    ridge_w = float(np.clip(hs.ridge, 0, 1))
    billow_w = float(np.clip(hs.billow, 0, 1))
    base_w = max(.2, 1 - ridge_w - billow_w)
    # Per-seed character: the size of the hills, how much the land is
    # warped, how sharp the valleys are, how high the rim - so two maps of
    # the same region differ in kind, not only in where the bumps fall.
    vr = random.Random(seed + 7)
    v = dict(warp=vr.uniform(220, 620), broad=vr.uniform(1900, 3600), hills=vr.uniform(650, 1350),
             ridges=vr.uniform(900, 1800), billow=vr.uniform(500, 1000), broad_w=vr.uniform(.3, .8),
             sharpen=vr.uniform(1.2, 1.75), amp=vr.uniform(.8, 1.3), rim=vr.uniform(650, 1100),
             rim_h=vr.uniform(.6, 1.35))
    # The ground's own character, by chance (owner 2026-12-01: 20 maps "look the same at a glance"; the relief
    # view showed a blanket of small bumps on every map - local/scratch/struct_ours_*.png): most maps smooth, so
    # their tiers, cliffs, rivers and ridges carry them as on the designed maps; some rolling, a few rugged.
    v['ground'] = vr.choices(['smooth', 'rolling', 'rugged'], weights=[.55, .3, .15])[0]
    v['detail'] = {'smooth': vr.uniform(.2, .35), 'rolling': vr.uniform(.45, .65), 'rugged': vr.uniform(.8, 1.0)}[v['ground']]
    v['amp'] *= relief_scale
    v['rim_h'] *= .5 + .5 * relief_scale
    # The map's frame, by chance (owner 2026-12-01: twenty maps "look the same at a glance" - every one framed by
    # the same rising mountains): mountains, low hills, a cliff wall, or the woods closing in.
    from companion.generation import odds as _odds
    v['frame'] = _odds.draw('frame', ['mountains', 'hills', 'cliffs', 'forest'], [.4, .2, .15, .25], random.Random(seed + 3402))
    style = (rough, ridge_w, billow_w, base_w, hs.elevation_bias, v)

    # 1-2. Landforms and rim: mirrored relief and free relief, blended by `mirror`.
    echo = relief_echo(mirror)
    if echo >= .999:
        z, ridged = _relief(fx, fy, x, y, ex, ey, seed, style)
    elif echo <= .001:
        z, ridged = _relief(x, y, x, y, ex, ey, seed, style)
    else:
        z1, r1 = _relief(fx, fy, x, y, ex, ey, seed, style)
        z0, r0 = _relief(x, y, x, y, ex, ey, seed + 101, style)
        norm = math.sqrt(echo ** 2 + (1 - echo) ** 2)              # keep the relief's contrast
        mean = (z1.mean() + z0.mean()) / 2
        z = mean + (echo * (z1 - mean) + (1 - echo) * (z0 - mean)) / norm
        ridged = echo * r1 + (1 - echo) * r0
    # Downstream noise (landforms, woods, stands) follows the mirror too.
    sx, sy = (fx, fy) if mirror >= FOLD else (x, y)

    z = thermal_erosion(np.clip(z, 0, 2400), iterations=14, spacing=CELL, talus=.55)

    _tick(0.15)
    # 3. Start plateaus ---------------------------------------------------------------
    start_dist = np.full((H, W), np.inf)
    for px, py in starts:
        start_dist = np.minimum(start_dist, np.hypot(x - px, y - py))
    levels = []
    for px, py in starts:
        near = np.hypot(x - px, y - py) < 450
        levels.append(float(np.median(z[near])))
    level = float(np.mean(levels))
    # Each base stands at its own ground's height (owner 2026-12-01: "not every base needs to be at the same
    # height"): one shared level pulled the land round every base into a bowl - most of the maps' sloping ground
    # (local/scratch/gentle_where.py). On a mirrored map the shares are copies, so their bases match anyway.
    nearest = np.argmin(np.stack([np.hypot(x - px, y - py) for px, py in starts]), axis=0)
    own = np.asarray(levels, float)[nearest]
    calm = smoothstep(START_BLEND * .8, START_CALM, start_dist)
    z = own + (z - own) * (YARD_CALM + (1 - YARD_CALM) * calm)
    # The level ground's edge wanders (between ~380 and ~520 from the base)
    # rather than ending in a perfect circle; at least ~380 stays level for
    # the fortress and its core buildings, and the land comes back by ~600 as on EA's maps (level to ~450,
    # 70% of the open land's slope by 600-750; ours were level to 570-770 and calm to 1,000 - a flat disc that took
    # much of a smaller map: owner 2026-12-15 "the enforced flat area around the fortress is making it look weird";
    # "just needs to be buildable for the AI to build the core buildings right around it"). On a fair map every base gets the same
    # outline, turned to face the middle.
    plateau = np.full((H, W), np.inf)
    fair_edge = mirror >= FOLD and symmetry > 1
    for i, (px, py) in enumerate(starts):
        heading = math.atan2(center[1] - py, center[0] - px)
        rng_ = random.Random(seed + 2200 + (0 if fair_edge else 17 * i))
        # (owner 2026-12-01: the round yards were the one shape every map shared - wander further, outward)
        shift = YARD_SHIFT + YARD_WANDER * np.clip(_wobble(x - px, y - py, rng_, turn=heading), -1, 1)
        plateau = np.minimum(plateau, np.hypot(x - px, y - py) - shift * smoothstep(START_FLAT * .8, START_FLAT, np.hypot(x - px, y - py) + 150))
    flat = 1 - smoothstep(START_FLAT, YARD_BLEND, plateau)
    z = z * (1 - flat) + own * flat

    # 3b. The landform archetype (landforms.py): the map's one big idea.
    # With little terrain symmetry the map's centrepiece needn't sit in the
    # middle: up to ~16% of the map off it at 0, in a direction set by the seed.
    lf_center = center
    if mirror < FOLD:
        push = (FOLD - mirror) / FOLD * min(ex, ey) * .30
        turn = random.Random(seed + 1610).uniform(-math.pi, math.pi)
        lf_center = (center[0] + push * math.cos(turn), center[1] + push * math.sin(turn))
    pair = None
    if teams and len(teams) == 2 and landform in landforms.PAIRED:
        prng = random.Random(seed + 1620)
        from companion.generation import odds as _odds
        spot = _odds.draw('landform_spot', [k for k, _ in landforms.SPOTS], [w for _, w in landforms.SPOTS], prng)
        if spot != 'middle':
            # across the line between the sides (flanks) or along it (forward), a fifth to a quarter of the map out
            along = start_angle + (math.pi / 2 if spot == 'flanks' else 0.0)
            reach = min(math.dist(s_, lf_center) for s_ in starts)
            d = min(min(ex, ey) * prng.uniform(.2, .26), reach * .55) if spot == 'forward' else min(ex, ey) * prng.uniform(.2, .26)
            pair = (d * math.cos(along), d * math.sin(along))
    z, form = landforms.apply(landform, z, x, y, sx, sy, starts, lf_center, (ex, ey), start_dist, level, rough, seed,
                              START_BLEND, moat=waterform == 'lake' and mirror >= FOLD and symmetry > 1, pair=pair)
    form['center'] = lf_center
    if pair is not None and form.get('pair'):
        form['spot'] = spot
    if landmass not in ('islands', 'island_chain'):
        # Extra main features beside the landform (landforms.extras): more on bigger maps, each shape repeated in
        # every share of a fair map.
        if form.get('spots'):
            taken = [(p, form['spot_radius']) for p in form['spots']]
        elif form.get('radius'):
            taken = [(lf_center, form['radius'])]
        elif form.get('central_lake'):
            taken = [(lf_center, form['lake_radius'] * 2.0)]
        else:
            taken = []
        fair_x = mirror >= FOLD and symmetry > 1
        for k, (kind, spots_, scale) in enumerate(landforms.extras(starts, center, (ex, ey), seed, symmetry, start_angle,
                                                                   fair_x, START_BLEND, taken,
                                                                   farm_reach=_farm_reach(farm_min))):
            z, info_k = landforms.apply(kind, z, x, y, sx, sy, starts, center, (ex, ey), start_dist, level, rough,
                                        seed + 37 * (k + 1), START_BLEND, spots=spots_, scale=scale)
            form.setdefault('extras', []).append(info_k)
    # Natural and Wild (`loose`, the terrain dial under 50): the map's main feature - a great lake,
    # the inland sea, the crown of heights, the landmark - goes off the middle with the landform
    # (owner 2026-11-29: "for balanced maps the centering is great, but for less fair maps like
    # natural and wild I expect more variation"). Mirror and Balanced keep it centred.
    t_loose = bool(loose)
    varied = varied and mirror >= FOLD and symmetry > 1
    z_pre_pieces = z
    z, pieces = landforms.set_pieces(z, x, y, sx, sy, starts, center, (ex, ey), start_dist, rough, seed, mirror,
                                     START_BLEND, extra=form.get('extra_pieces'), varied=varied)
    pieces_dug = z < z_pre_pieces - 3        # the gullies, dells and hollows (kept dry below, once the water's known)
    del z_pre_pieces
    form['pieces'] = pieces
    z, hero = landforms.hero(z, x, y, sx, sy, starts, center, (ex, ey), start_dist, rough, seed, mirror, START_BLEND)
    form['hero'] = hero

    # 3b'. Varied look: each share's small-scale ground differs - rises too
    # gentle to block anything, so play is unchanged while the land stops
    # looking stamped out (the big shapes stay matched).
    if varied:
        grain = fbm(x, y, scale=360, seed=seed + 4495, octaves=3)
        z = z + (10 + 16 * rough) * grain * smoothstep(START_BLEND, START_BLEND + 500, start_dist)

    # 3c. A mountain frame. A square map can be shared evenly only between 2 or
    # 4 (it has 4-fold symmetry): for 3, 5, 6, 7 or 8 players the corners give
    # some wedges more ground (up to ~19% more, measured). On a fair map the corners rise into impassable peaks, so
    # the playing field is round and every base's share is the same.
    frame = None
    if mirror >= FOLD and symmetry > 1 and symmetry not in (2, 4):
        rc = min(ex, ey) / 2 * .97
        rr = np.hypot(x - center[0], y - center[1])
        edge_r = rc * (1 + .03 * fbm(sx, sy, scale=420, seed=seed + 4490, octaves=3))
        frame = smoothstep(edge_r, edge_r + 170, rr) * smoothstep(START_BLEND, START_BLEND + 300, start_dist)
        crags = .8 + .4 * (fbm(sx, sy, scale=260, seed=seed + 4491, octaves=3) + 1) / 2
        # ...and keep climbing towards the corners, so no flat shelf up there
        # tempts a farm, a hamlet or a lair onto ground nobody can reach.
        climb = np.maximum(rr - edge_r - 170, 0) * 1.1 * smoothstep(START_BLEND, START_BLEND + 300, start_dist)
        z = z + (300 * crags * frame + climb) * min(1.0, .2 + (mirror - .5) * 4)
        form['frame'] = True

    _tick(0.35)
    # 3d. Impassable rock that composes the map (landforms.massifs): spurs
    # from the edge, crags, broken ridges - or none. Roads cut passes later.
    z, rock_mask, rock_lift, massif = landforms.massifs(z, x, y, sx, sy, starts, center, (ex, ey), start_dist, rough,
                                                        seed, mirror if symmetry > 1 else 0.0, fold=symmetry,
                                                        start_angle=start_angle, choice=rock, farm_min=farm_min,
                                                        vary=funnels, crown_at=lf_center if t_loose else None,
                                                        team_ids=([k for k, n in enumerate(teams) for _ in range(n)]
                                                                  if teams and len(teams) > 1 else None))
    form['massif'] = massif
    # 3d''. Barriers between neighbours a free-for-all layout blocks (layouts.py: grids, dice, staggered rows - so
    # every base faces about as many bases directly): a ridge of rock on the two bases' shared border, and a mass at
    # the middle of their line where they face each other across open ground. Clear of every base's yard and inner
    # farms; the long way round, past the other bases, stays open. Not at Rock: None.
    if blocked and rock != 'none':
        brng = random.Random(seed + 3310)
        dists = [np.hypot(x - px, y - py) for px, py in starts]
        wob = fbm(x, y, scale=520, seed=seed + 3311, octaves=3)
        barrier = np.zeros(z.shape, bool)
        # The line between two bases is a near-straight curve: it wanders off it (the width alone varied, and the
        # barrier's sides ran ruled for 700+ - natural.py, knobs nat-9)
        drift = 160 * fbm(sx, sy, scale=480, seed=seed + 3313, octaves=3)
        for a, b in blocked:
            da, db = dists[a], dists[b]
            others = [dists[k] for k in range(len(starts)) if k not in (a, b)]
            third = np.min(others, axis=0) if others else np.full(z.shape, np.inf)
            near = np.minimum(da, db)
            half = brng.uniform(130, 220) * (1 + .45 * wob)
            shared = (np.abs(da - db + drift) < half) & (near < third - 200)
            span = math.dist(starts[a], starts[b])
            mx, my = (starts[a][0] + starts[b][0]) / 2, (starts[a][1] + starts[b][1]) / 2
            core = np.hypot(x - mx, y - my) < np.clip(span * .17, 280, 620) * (1 + .3 * wob)
            barrier |= (shared | core) & (near > START_FLAT + 750)
        barrier = gaussian(barrier.astype(float), 3) > .5
        if barrier.any():
            lift = brng.uniform(90, 160) * (.75 + .35 * (fbm(x, y, scale=260, seed=seed + 3312, octaves=3) + 1) / 2)
            body = gaussian(barrier.astype(float), 4)
            z = z + lift * body
            rock_lift = rock_lift + lift * body
            rock_mask = rock_mask | barrier
        form['barriers'] = len(blocked)
    # 3d'. Uneven teams (pocket.py): the smaller side's pocket, walled by hard
    # rock with a few passes. Its passes clear any rock drawn above.
    hard = np.zeros(z.shape, bool)
    # The sea's outline depends only on where the bases stand, so it is drawn
    # now: the pocket must open onto land, not into an inland sea.
    from companion.generation import landmass as landmass_module
    landmass_module.FREE = float(np.clip((FOLD - mirror) / FOLD, 0, 1)) ** 2 if symmetry > 1 else 1.0
    landmass_module.LOOSE = t_loose
    landmass_module.DIAL = 60.0 if dial is None else float(dial)
    landmass_module.PATTERN = links is not None          # the bases off the ring (layouts.py: free, grid, dice, rows)
    sea_mask, bars, sea_info = landmass_module.sea(landmass, x, y, sx, sy, starts, center, (ex, ey), seed,
                                                   mirror >= FOLD and symmetry > 1, teams, farm_min,
                                                   second_bars=funnels)
    if landmass in ('isthmus', 'bay'):
        form.pop('central_lake', None)    # the middle is the one land route round the seas
    if pocket_strength > 0 and landmass not in ('islands', 'island_chain'):
        from companion.generation import pocket as pocket_module
        z, hard, wall_lift, gaps, pocket_info = pocket_module.build(
            z, x, y, sx, sy, starts, teams, center, (ex, ey), start_dist, seed, pocket_strength,
            landmass_module.farm_reach(farm_min), rough, sea=sea_mask, natural=funnels)
        if pocket_info:
            wall_z = z.copy()                     # the wall as built, restored after the water (below)
            # The passes, and the ground just before and behind them, stay clear of
            # the map's rock masses: a door must open onto open ground (on a free
            # layout the rock wanders, and could stand right in front of one).
            clear = gaps
            if gaps.any():
                clear = gaps | ((distance_to(gaps) * CELL < 650.0) & ~hard)
            z = z - rock_lift * clear
            rock_lift = rock_lift * ~clear + wall_lift
            rock_mask = (rock_mask & ~clear) | hard
            form['pocket'] = pocket_info

    # Keep the lowest ground well above zero: a landform that digs deep (the
    # valleys of 'highground', a canyon floor) would otherwise be clipped
    # flat at 0 and sit under the water plane, flooding the map.
    low = float(np.percentile(z[border:-border, border:-border], .5))
    if low < MIN_GROUND:
        z = z + (MIN_GROUND - low)
        level += MIN_GROUND - low

    _tick(0.5)
    # 3e. The sea (landmass.py): an island realm, an inland sea, islands, a
    # coast, an isthmus, bays. Its plane is the map's one water level, fixed
    # here from the land as it stands.
    sea_level = None
    if sea_mask.any():
        sea_level = max(8.0, float(math.floor(np.percentile(z[border:-border, border:-border], 1) - 6)))
        if bars.any():
            # A sandbar must land on open ground at both ends: no rock (a spur
            # between two bases is right where the bar comes ashore).
            # (its edge bent by noise: a fixed distance from a straight bar
            # would slice the rock beside it ruler-straight)
            clear = 1 - smoothstep(220, 380, distance_to(bars) * CELL + 110 * fbm(sx, sy, scale=380, seed=seed + 4496,
                                                                                  octaves=2))
            z = z - rock_lift * clear
            rock_lift = rock_lift * (1 - clear)
            rock_mask &= clear < .01
        z = landmass_module.carve(z, sea_mask, bars, sea_level, info=sea_info)
    form['landmass'] = {k: v for k, v in sea_info.items() if not k.startswith('_')}   # (masks for carve only)

    t = Terrain(z=z, x=x, y=y, sx=sx, sy=sy, border=border, width=width, height=height, starts=list(starts),
                start_level=level)
    t.yard_dist = plateau + 450.0 - START_FLAT       # distance to a base, by its yard's wandering outline (vegetation)
    t.start_dist = start_dist
    t.form = form
    t.loose = t_loose
    t.frame = frame                 # where the mountain frame rises (0..1), or None
    t.start_angle = start_angle     # the regular layout's angle: first base, or the first team's middle
    t.varied = varied               # fair, but each share dressed its own way (see build's `varied`)
    t.team_ids = [k for k, n in enumerate(teams) for _ in range(n)] if teams else list(range(len(starts)))
    t.funnels = funnels             # map flow F3 (roadmap step 23): open the meat grinders the land made
    t.fold = symmetry if mirror >= FOLD and symmetry > 1 else 1     # the shares are turned copies (fair)
    t.rock = rock_mask              # impassable rock (landforms.massifs); passes cut by _corridors
    t.sea = sea_mask                # the sea (landmass.py), or all False on a continent
    t.bars = bars                   # an island chain's wadeable sandbars
    t.hard = hard                   # rock no road cuts through (an uneven-teams pocket's wall)
    t.rock_lift = rock_lift         # how much the rock raised the ground, for cutting passes
    t.links, t.blocked = links, list(blocked or [])   # the layout's open and blocked neighbours (layouts.py)
    t.frame_kind = v.get('frame', 'mountains')      # the map's frame (vegetation thickens the woods at a forest edge)

    _tick(0.62)
    # 4. Water ----------------------------------------------------------------------
    # The water's dice depend on the landform too, so the same seed under
    # another landform doesn't repeat the same ponds and rivers.
    rng = random.Random(seed * 31 + zlib.crc32(str(form.get('form')).encode()) % 100003)
    wseed = rng.randrange(1 << 30)
    fair = mirror >= FOLD and symmetry > 1        # water must be the same for every share
    n = symmetry if fair else len(starts)
    river_count = _river_count(hs.water_frequency, rng)
    if waterform == 'braided':
        river_count = max(river_count, 1)
    elif waterform in ('pools', 'marsh', 'lake', 'lakes'):
        river_count = min(river_count, 1)
    central = form.get('central_lake') and hs.water_frequency > .15
    lake_at = form.get('center', center)
    if central and not form.get('spots') and any(math.dist(lake_at, h[:2]) < h[2] + form.get('lake_radius', 0)
                                                 for h in (form.get('landmass') or {}).get('hearts') or ()):
        central = False         # a basin's lake drowned the island chain's heart: a flower-shaped rim with nothing on it
    extra_lakes = [e for e in form.get('extras', []) if e.get('central_lake')] if hs.water_frequency > .15 else []
    if central:
        river_count = min(river_count, 1)
    great = waterform == 'lake' and not central
    # On a fair map the great lake goes in the middle: round a central hill or
    # plateau as a moat (the hill an island), or in a crater's sunken floor.
    rise = form.get('form') in ('hill', 'plateau') and bool(form.get('radius'))
    crater = form.get('form') == 'crater' and bool(form.get('radius'))
    if (central or great or extra_lakes or river_count or waterform in ('pools', 'marsh', 'lakes') or sea_level is not None
            or (hs.water_frequency > .45 and rng.random() < hs.water_frequency)):
        t.water_level = float(math.floor(np.percentile(t.z[border:-border, border:-border], 1) - 6))
        t.water_level = max(t.water_level, 8.0) if sea_level is None else sea_level
        _dry_hollows(t, pieces_dug)
        moat = None
        if great and not (fair and (rise or crater)):
            # A great lake (the Sea of Rhun, the Long Lake), made before the
            # rivers so they run into it rather than it flooding up them. It
            # fills a hollow like a real lake (_flood_lake): on a fair map
            # from the middle, so every share meets it alike; with little
            # symmetry wherever the land is lowest, middle or not. As big as
            # the bases leave room for - its shore keeps ~1,300 from each.
            reach_r = min(math.dist(s_, center) for s_ in starts)
            room = max(min(ex, ey) * .09, reach_r - 1400.0)
            span = min(room / .8, min(ex, ey) * .2)
            area = math.pi * span ** 2 * rng.uniform(.8, 1.05)
            if fair:
                if _flood_lake(t, wseed, rng, area, at=center, central=True, name='great lake') is None:
                    _sym_lake(t, wseed, rng, center, span, n, central=True, great=True)
            elif ((not t_loose or _flood_lake(t, wseed, rng, area * rng.uniform(.8, 1.1), at=lf_center,
                                              name='great lake') is None)
                  and _flood_lake(t, wseed, rng, area * rng.uniform(.8, 1.1), name='great lake') is None):
                # (Natural/Wild try the landform's off-centre middle first, then wherever the land is lowest.)
                _lake(t, wseed, rng, avoid=center, radius=min(room * rng.uniform(1.0, 1.25), min(ex, ey) * .17))
        if great and fair and rise:
            moat = _moat(t, wseed, rng, center, form['radius'] * (1.12 if form['form'] == 'plateau' else 1.0))
            if moat is None:
                warnings.append('The great lake did not fit round the central hill on this map - try another '
                                'landform, or a larger map size.')
        if fair:
            # Rivers keep off a central hill or plateau (ending at its foot, or
            # in its moat), and flow into a lake in the middle when there is one.
            if moat is not None:
                inner_min, mid_water = moat - 40.0, True
            elif rise:
                inner_min, mid_water = form['radius'] * (1.32 if form['form'] == 'plateau' else 1.1), False
            else:
                inner_min, mid_water = 0.0, bool(central or great)
            if landmass in ('isthmus', 'bay') and not mid_water:
                inner_min = max(inner_min, 400.0)     # the seas lie down the gaps: rivers feed them, never cut the middle
            isle_r = (form.get('landmass') or {}).get('isle')
            if landmass == 'inland_sea' and isle_r:
                # the streams end in the sea, short of its island: run to the very middle they cut the island into
                # wedges along the share lines (verification set 2026-12-11, chetwood_ffa6: six spokes)
                inner_min = max(inner_min, isle_r * 2.0)
            for _, _, heart_r, _ in (form.get('landmass') or {}).get('hearts') or ():
                inner_min = max(inner_min, heart_r * 1.5)       # nor an island chain's heart (landmass._hearts)
            # Where pools, marsh or lakes are the point, any river is a stream
            # feeding them, so it doesn't steal the show.
            done = _radial_rivers(t, eco, river_count, center, wseed, rng, braided=waterform == 'braided',
                                  inner_min=inner_min, mid_water=mid_water,
                                  streams=waterform in ('pools', 'marsh', 'lakes'), n=n, start_angle=start_angle,
                                  deep=river_choice == 'rivers')
            if not done and river_count and n > 2 and river_choice in (None, 'auto'):
                # No room for a river down every gap: a stream down each, or a pond in every share. One river across the
                # map ran past some players and not others (7% of Mirror free-for-alls in the stress test, 2026-12-25).
                done = (_radial_rivers(t, eco, river_count, center, wseed, rng, inner_min=inner_min, mid_water=mid_water,
                                       streams=True, n=n, start_angle=start_angle)
                        or _wedge_ponds(t, wseed + 17, rng, center, start_angle, n, small=n > 4))
            if not done and river_count:
                _rivers(t, eco, river_count, center, wseed, rng, braided=waterform == 'braided')
        else:
            _rivers(t, eco, river_count, center, wseed, rng, braided=waterform == 'braided')
        if waterform == 'marsh':
            _marsh(t, wseed, rng)
        if waterform == 'pools':
            if fair:
                # Scattered pools: about six or more in all, however the map is shared.
                per = max(rng.randint(1, 2), math.ceil(6 / n))
                made = _wedge_ponds(t, wseed, rng, center, start_angle, n, per_wedge=per, small=True)
                if made < per:
                    _wedge_ponds(t, wseed + 11, rng, center, start_angle, n, per_wedge=per - made, small='tiny')
            else:
                for k in range(rng.randint(3, 6)):
                    _lake(t, wseed + k, rng, avoid=center, radius=m(rng.uniform(110, 210)))
        for e in ([form] if central and form.get('spots') else []) + extra_lakes:
            # a lake in each bowl of a paired basin or an extra one, each copy the first turned with its share (a
            # fair map's alike)
            for k, at in enumerate(e['spots']):
                keep_a = t.start_angle
                t.start_angle = start_angle + 2 * math.pi * k / len(e['spots'])
                _sym_lake(t, wseed, rng, at, e['lake_radius'], 1, central=False)
                t.start_angle = keep_a
        if central:
            if not form.get('spots'):
                _lake(t, wseed, rng, at=form.get('center', center), radius=form['lake_radius'], sym=n if fair else 0)
        elif great and fair and crater:
            _lake(t, wseed, rng, at=center, radius=form['radius'] * rng.uniform(.5, .62), central=True, sym=n)
        # Rivers & lakes promises lakes even when the landform already set one in the middle (it was an else-if:
        # a basin's central lake left the option with that one lake - knobs 2026-12-01).
        # Extra ponds by chance - on a map of the usual rivers and ponds only (owner 2026-12-11: "we get mostly the
        # generic ponds, lakes, and hills"): a braided river, a marsh, scattered pools or a great lake is that map's
        # water, not one more map of ponds. (The roll is still made, so the other dice keep their order.)
        if waterform == 'lakes' or (not central and not (great and fair and crater)
                                    and hs.water_frequency > .3 and rng.random() < .25 + hs.water_frequency * .7
                                    and waterform == 'auto'):
            if fair:
                made = _wedge_ponds(t, wseed, rng, center, start_angle, n, small=n > 4 and waterform != 'lakes')
                if waterform == 'lakes' and not made:
                    # Rivers & lakes promises lakes: smaller ones, else one in the middle.
                    made = _wedge_ponds(t, wseed + 7, rng, center, start_angle, n, small=True)
                    if not made and not rise and not any(lk.get('central') for lk in t.lakes):
                        isle = min([h[2] * .4 for h in (form.get('landmass') or {}).get('hearts') or ()] or [1e9])
                        _sym_lake(t, wseed + 9, rng, center, min(min(ex, ey) * .075, isle), n, central=True)
            else:
                for k in range(rng.randint(2, 3) if waterform == 'lakes' else 1):
                    # By chance a lake sits on a river's course (the river
                    # widens into it and flows on), or a stream joins it to the
                    # river; the rest are tarns of their own.
                    lrng = random.Random(wseed + 777 + k)
                    roll = lrng.random()
                    r_ = m(lrng.uniform(260, 420))
                    spot = _on_river(t, lrng, r_) if t.rivers and roll < .4 else None
                    if spot is not None:
                        _lake(t, wseed + 13 * k, rng, at=spot, radius=r_, central=False)
                        t.lakes[-1]['on_river'] = True
                        continue
                    before = len(t.lakes)
                    _lake(t, wseed + 13 * k, rng, avoid=center)
                    if t.rivers and roll < .72 and len(t.lakes) > before:
                        _feeder(t, t.lakes[-1], lrng, wseed + 790 + k)
        if not t.rivers and not t.lakes and not getattr(t, 'marsh', False) and sea_level is None:
            t.water_level = None
    if hard.any() and t.water_level is not None:
        # Water through the pocket's wall mustn't open a way in: a river or a
        # marsh runs on through it in a deep gorge, and the wall stands right
        # to the water's edge.
        wet = t.z < t.water_level
        t.z = np.where(hard & wet, np.minimum(t.z, t.water_level - DEEP_WATER - 3), t.z)
        t.z = np.where(hard & ~wet, np.maximum(t.z, wall_z), t.z)
    if sea_level is not None and bars.any():
        # Lakes and rivers carved since mustn't cut an island chain's sandbars:
        # any water on a bar's line comes up to wading depth (a causeway over
        # a lake, a ford over a river); dry ground on the line is left alone.
        t.z = np.where(bars & (t.z < sea_level - 2.0), sea_level - 2.0, t.z)
    t.z = np.clip(t.z, 0, 2500)
    t.refresh()
    if t.water_level is not None:
        t.rock &= t.z > t.water_level + 1.0
    if form.get('pocket') and t.water_level is not None:
        # The lone side's door stays open: water made after the pocket (a lake
        # in its mouth, a river across the land beyond) can close the way the
        # passes were cut for. If it did, ford it where the crossing is least.
        fords = _open_pocket(t, form['pocket'], starts, hard)
        if fords:
            form['pocket']['causeways'] = fords
            t.refresh()
            t.rock &= t.z > t.water_level + 1.0
    form['opened'] = open_worn_rock(t)

    _tick(0.82)
    if check is not None:
        check(t)
    # 5. Corridors --------------------------------------------------------------------
    # Roads are turned from one base to the next only when every player has
    # their own share and the bases stand on the regular ring.
    t.fair = mirror >= FOLD and symmetry > 1 and symmetry == len(starts) and exact_bases
    hub = center
    if not t.fair and len(starts) > 2:
        # Below the fold the roads needn't meet in the map's very middle: at
        # the bases' own middle, moved off by up to a fifth of the map at Wild
        # (own dice), so a free layout's road web isn't a "+".
        free = float(np.clip((FOLD - mirror) / FOLD, 0, 1)) ** 2
        hrng = random.Random(seed + 8590)
        mx, my = float(np.mean([p[0] for p in starts])), float(np.mean([p[1] for p in starts]))
        off, turn = hrng.uniform(0, .2) * free * min(ex, ey), hrng.uniform(-math.pi, math.pi)
        hub = (mx + off * math.cos(turn), my + off * math.sin(turn))
    _corridors(t, hub, seed)
    t.refresh()
    # (Not on Islands: every side on its own island across deep water is the point - ports, not fords.)
    islands = (form.get('landmass') or {}).get('kind') == 'islands'
    if funnels and not islands and not os.environ.get('BFME2_NO_WAYS'):     # (the switch: before/after studies)
        # (An island chain or realm reaches across the map by ship: its far shores lie further than a short ford, so
        # a way across reached only some bases - two shoals from one row of islands to a holm in mid-sea, a ford to
        # nowhere: roadmap P1.W3, local/scratch/if_draw.py.)
        far_by_ship = (form.get('landmass') or {}).get('kind') in ('island_chain', 'island_realm')
        made = _second_ways(t, center, seed) + ([] if far_by_ship else _ways_across(t, center, seed))
        if made:
            t.second_ways = made
            t.corridors = list(t.corridors) + made
            t.corridor_dist = distance_to(_rasterize(t, t.corridors)) * CELL
            _wear(t, seed)
    # 5b. The front between two sides (front.py, map flow P3): a wall of rock along the frontier with the gaps the
    # flow kind asks for, the roads sent through them. After the roads, so no road cuts it a pass of its own.
    if front and not os.environ.get('BFME2_NO_FRONT'):
        from companion.generation import front as front_mod
        made_front = front_mod.shape(t, front, seed, center)
        if made_front:
            form['front'] = made_front
    # 6. Calm fields and levels: the real maps' open ground is flat (official and community maps: 72% flat,
    # 12% gentle; ours 23-63% flat, 22-42% gentle lumps), and designed maps stand it on 2-3 levels joined by
    # banks and ramps (local/scratch/relief.py). Terraces were tried first and failed the eye test (contour
    # stripes, then scratch-like ledges). Last, so nothing re-roughens it; never a base's plateau, water or
    # its banks, the frame; by chance per map, rolling single-level land too.
    form['calm'] = _calm(t, seed)
    z_before_lifts = t.z.copy()
    form['levels'] = _levels(t, seed, no_cliffs=rock == 'none')
    # 7. Grown features (growth.py): bold shapes found in the finished land and grown out of it - an existing rise
    # made a bluff, a rift along the low ground, a ridge along the high, mesas from its highs, hollows in its lows -
    # 0-3 a map, leaning on the region (owner 2026-12-01: twenty maps "look the same at a glance"; procedural, not a
    # catalogue). Last, as the tiers are, so nothing carves them away: they keep off water and the frame, and ease
    # into ramps where the roads cross them. Fair maps grow them in one share and copy it; every base still reaches
    # every other.
    from companion.generation import growth
    avoid = np.ones(t.z.shape)
    if t.water_level is not None:
        wet_now = t.z < t.water_level                       # the water as it is now, the last pools included
        avoid = avoid * smoothstep(80, 320, distance_to(wet_now) * CELL if wet_now.any() else np.full(t.z.shape, 1e6))
    if getattr(t, 'frame', None) is not None:
        avoid = avoid * (1 - smoothstep(0, .08, t.frame))
    road = 1 - smoothstep(CORRIDOR_HALF, CORRIDOR_HALF * 2.6, t.corridor_dist)
    t.z, form['growth'] = growth.grow(t.z, t.x, t.y, t.sx, t.sy, t.starts, center, t.extent, seed,
                                      fair=t.fold > 1, start_flat=START_FLAT,
                                      weights=getattr(profile, 'weights', None), avoid=avoid, road=road,
                                      water_level=t.water_level, no_cliffs=rock == 'none',
                                      yard=YARD_BLEND if len(starts) <= 5 else YARD_BLEND + 200)
    if rock == 'none':
        # Rock: None means no impassable ground the map didn't already have: wherever the tiers and grown features
        # pushed a slope past the game's limit (texturing flags > IMPASSABLE_SLOPE), their rise is spread wider,
        # and as a last resort taken back there (knobs: Rock None still had 3.4% cliff).
        from companion.generation import texturing
        gy, gx = np.gradient(z_before_lifts, CELL)
        was = np.hypot(gx, gy) > texturing.IMPASSABLE_SLOPE * .8
        lift = t.z - z_before_lifts
        for sigma in (6, 10, 16, 24, 36, 50, 70):
            gy, gx = np.gradient(z_before_lifts + lift, CELL)
            bad = (np.hypot(gx, gy) > texturing.IMPASSABLE_SLOPE * .8) & ~was
            if not bad.any():
                break
            near = gaussian(bad.astype(float), sigma * .7) > .02
            lift = np.where(near, gaussian(lift, sigma), lift)
        else:
            gy, gx = np.gradient(z_before_lifts + lift, CELL)
            bad = (np.hypot(gx, gy) > texturing.IMPASSABLE_SLOPE * .8) & ~was
            lift = lift * (1 - np.clip(gaussian(bad.astype(float), 8) * 20, 0, 1))
        t.z = z_before_lifts + lift
        ease_impassable(t)
    form['height_cap'] = cap_heights(t)
    form['sheer'] = lean_walls(t)
    _ease(t)
    t.refresh()
    form['filled'] = _fill_road_ponds(t)
    form['opened'] += open_worn_rock(t)
    return t


# The height cap (roadmap P1.T1; owner: "Keep mountains and high points below the height of the player view because
# too tall mountains are weird"). Measured above the highest walkable ground near it (local/scratch/peak_ref.py,
# 2026-12-08): EA's inner high points stand a median 57 above it (p90 175), the community maps' 46 (113); their frames
# 131 (260) and 109 (234). Ours: inner 136 (235), frame 138 (266) but up to 684.
HEIGHT_KNEE = 175.0       # inner ground more than this above the highest walkable ground within HEIGHT_REACH ...
FRAME_KNEE = 260.0        # ... (deep in a mountain mass - FRAME_DEEP - this) rolls off:
HEIGHT_SOFT = 90.0        # it rises at most this much more, ever more gently (a rounded top, never a table)
HEIGHT_REACH = 900.0
CAP_SMOOTH = 220.0        # the lowering is smoothed over this (world units): broad, so the relief of the tops stays
FRAME_DEEP = 450.0        # this far from the ground armies reach, a mountain may stand to FRAME_KNEE


ROAD_POND = 1500         # cells: a pond larger than this is a lake, and a road goes round it (features._round_pools)


def _fill_road_ponds(t):
    """Fill the chance ponds the routes run through: a low spot under the water line, with no river or lake to it, that
    a road then waded through on open ground (g688, 2026-12-25). Its floor comes up to just above the water; planned
    lakes, pools, tarns and marshes are left. Returns how many were filled."""
    from companion.generation.fastflood import flood
    if t.water_level is None or getattr(t, 'marsh', False) or not t.corridors:
        return 0
    wet = np.asarray(t.z < t.water_level)
    seen, fill = np.zeros(wet.shape, bool), np.zeros(wet.shape, bool)
    river = distance_to(_rasterize(t, [v['line'] for v in t.rivers])) * CELL if t.rivers else None
    n = 0
    for r, c in np.argwhere(wet & (t.corridor_dist < CELL * 1.5)):
        if seen[r, c]:
            continue
        pond = np.asarray(flood(wet, [(int(r), int(c))]), bool)
        seen |= pond
        rows, cols = np.nonzero(pond)
        edge = rows.min() == 0 or cols.min() == 0 or rows.max() == wet.shape[0] - 1 or cols.max() == wet.shape[1] - 1
        if len(rows) > ROAD_POND or edge or (river is not None and float(river[pond].min()) < 60) or any(
                float(np.hypot(t.x[pond] - lk['center'][0], t.y[pond] - lk['center'][1]).min()) < lk['radius'] + 100
                for lk in t.lakes):
            continue
        fill |= pond
        n += 1
    if n:
        near = smoothstep(0, 1, np.clip(gaussian(fill.astype(float), 4) * 2, 0, 1))
        raised = np.where(fill, t.water_level + 2.5, t.z)
        t.z = np.where(near > 0, np.maximum(t.z, raised + (np.maximum(gaussian(raised, 4), t.water_level + 2.5) - raised) * near), t.z)
        t.refresh()
    return n


WORN = .6          # rock gentler than this, open to the ground the armies walk on, is no rock any more


def open_worn_rock(t):
    """Take the impassable mark off rock that no longer has a face. A river's or a lake's valley, or a road's pass, wears
    a rock mass down to a gentle slope, but the ground stayed marked as rock: open hillside to the eye that no army
    could cross (visual survey, 2026-12-24: over 400 of such edge on 47% of 360 maps, up to a fifth of the dry land).
    Whatever can be walked onto from open ground without meeting a face is opened; rock behind a face stays shut, and
    so do an uneven-teams pocket's wall and a lowered mountain's flanks (cap_heights). Returns the cells opened."""
    rock = getattr(t, 'rock', None)
    if rock is None or not rock.any():
        return 0
    from companion.generation import texturing
    from companion.generation.fastflood import flood
    kept = np.zeros(rock.shape, bool)
    for name in ('hard', 'sealed'):
        if getattr(t, name, None) is not None:
            kept |= getattr(t, name)
    way = np.where(rock, (t.slope < WORN) & ~kept, t.slope < texturing.IMPASSABLE_SLOPE)     # (over water too: islands)
    seeds = [t.cell(x, y) for x, y in t.starts]
    seeds = [rc for rc in seeds if way[rc]]
    if not seeds:
        return 0
    left = rock & ~flood(way, seeds)
    # (scraps left standing in the opened ground - a cell here and there a little steeper - go with it)
    left &= kept | (gaussian(left.astype(float), 2) > .35)
    opened = int((rock & ~left).sum())
    t.rock = left
    return opened


def cap_heights(t):
    """Lower ground that stands too far above the ground armies walk on near it (HEIGHT_KNEE, FRAME_KNEE): by about
    what would bring its excess e down to HEIGHT_SOFT * tanh(e / HEIGHT_SOFT), smoothed broadly so the tops keep
    their shape - shoulders and silhouettes kept, never a table. Ground the armies reach from the bases (and the water) is never touched: the reference is the
    highest such ground nearby, which counts its own height. Returns what it did (for the report)."""
    z = t.z
    dy, dx = np.gradient(z, CELL)
    walk = np.hypot(dx, dy) < .6
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    if t.water_level is not None:
        walk &= z >= t.water_level
    from companion.generation.fastflood import flood
    seeds = [t.cell(x, y) for x, y in t.starts]
    walk = flood(walk, [rc for rc in seeds if walk[rc]]) if any(walk[rc] for rc in seeds) else walk
    if not walk.any():                      # (the ground the armies can reach: a frame's broad tops don't count)
        return dict(cells=0, cut=0.0)
    s = STRIDE
    h, w = z.shape
    hc, wc = -(-h // s), -(-w // s)
    pad = np.full((hc * s, wc * s), -np.inf)
    pad[:h, :w] = np.where(walk, z, -np.inf)
    ref = pad.reshape(hc, s, wc, s).max(axis=(1, 3))
    for _ in range(int(HEIGHT_REACH / (CELL * s))):
        grown = ref.copy()
        grown[1:] = np.maximum(grown[1:], ref[:-1]); grown[:-1] = np.maximum(grown[:-1], ref[1:])
        ref = grown
        grown = ref.copy()
        grown[:, 1:] = np.maximum(grown[:, 1:], ref[:, :-1]); grown[:, :-1] = np.maximum(grown[:, :-1], ref[:, 1:])
        ref = grown
    ref = np.where(np.isfinite(ref), ref, float(np.percentile(z[walk], 95)))
    ref = np.kron(ref, np.ones((s, s)))[:h, :w]
    ref = gaussian(ref, 12)
    # Deep in a mountain mass (the frame, mostly) the knee is higher: by the distance from the ground the armies reach,
    # which follows the land - a band at a share of the way to the map's edge ran parallel to it, and the ground it
    # eased drew rock with ruler-straight edges (natural.py: rock straight edges 8 -> 51 in 60 maps, 2026-12-09)
    deep = distance_to(walk) * CELL + 60 * fbm(t.x, t.y, scale=300, seed=7311, octaves=2)
    knee = ref + HEIGHT_KNEE + (FRAME_KNEE - HEIGHT_KNEE) * smoothstep(FRAME_DEEP * .4, FRAME_DEEP, deep)
    excess = z - knee
    over = excess > 0
    if not over.any():
        return dict(cells=0, cut=0.0)
    capped = knee + HEIGHT_SOFT * np.tanh(np.maximum(excess, 0) / HEIGHT_SOFT)
    # Cutting each cell to `capped` flattened a tall frame into one level table (eye test, 2026-12-09); the mass is
    # lowered instead by a broad, smooth amount, so its peaks and saddles keep their own ups and downs, fading out
    # down its flanks (the ground below the knee's lower part, and every walkable cell, stays as it was).
    share = gaussian(over.astype(float), CAP_SMOOTH / CELL)
    drop = gaussian(np.where(over, z - capped, 0.0), CAP_SMOOTH / CELL) / np.maximum(share, 1e-3)
    drop *= smoothstep(0, .3, share)                    # (the local mean cut over the ground that is too tall)
    rise = knee - ref
    drop *= smoothstep(.35 * rise, .85 * rise, z - ref)
    t.z = z - drop
    # The walk mask stays as it was: a lowered mountain is still a mountain. Ground too steep to cross before that
    # the drop eased is kept impassable as rock (knobs rock-fair-6: lowered corner frames opened as walkable land in
    # some shares of a six-fold map and not others - walkable land per share 0.04 apart without the cap, 0.19 with it).
    from companion.generation import texturing
    gy, gx = np.gradient(t.z, CELL)
    eased = (np.hypot(dx, dy) > texturing.IMPASSABLE_SLOPE) & (np.hypot(gx, gy) <= texturing.IMPASSABLE_SLOPE)
    # It is kept impassable as rock but drawn as the mountainside it is (t.sealed: not painted as rock - painted, it
    # drew strips with straight edges through the mountains; natural.py rock edges 8 -> 17 in 60 maps).
    if getattr(t, 'rock', None) is not None:
        eased &= ~t.rock                    # (rock already is rock: only the new cells are sealed)
    t.sealed = eased
    if eased.any():
        t.rock = eased if getattr(t, 'rock', None) is None else (t.rock | eased)
    return dict(cells=int((drop > 1).sum()), cut=round(float(drop.max()), 1), kept_steep=int(eased.sum()))



SHEER = 5.0        # rock rises at most this steeply (79 degrees); EA's median map has 6 in 10,000 cells over it
LEDGE = 1.25       # ...and at least this steeply on a ledge: over what an army can walk, so no cliff becomes a way up


def lean_walls(t):
    """Shape walls too steep to be rock. Where a river, a lake or the map's edge cut into a mountain, the wall was left
    as high as the mountain, up to 500 in one cell: the ground's texture smeared into stripes down it, and what stood
    between two cuts was a thin blade of rock (seen at a player's camera, 2026-12-24). Rock near a drop is only ever
    lowered, never raised, so the ground below it stays as it was. How steep it may stand differs along the wall
    (buttresses and gullies) and up it (ledges, wandering, never level all round): one slope for all of it had cut every
    rock into flat faces, like a gem (12 of 132 surveyed maps, later the same day). Land stays above the water.
    Returns the cells lowered."""
    z0, z = t.z, t.z.copy()

    def spread(n):
        lo, hi = np.percentile(n, (8, 92))
        return np.clip((n - lo) / max(hi - lo, 1e-6), 0, 1)
    fine = spread(fbm(t.x, t.y, 55.0, 7712, 2))
    along = 1.5 + 2.2 * (.55 * spread(fbm(t.x, t.y, 170.0, 7711, 3)) + .45 * fine)
    drift = 6.6 * fbm(t.x, t.y, 240.0, 7713, 2) + 1.5 * fine
    for _ in range(120):                                # (each pass reaches one cell further; tall walls need ~30)
        was = z.copy()
        ledge = .5 + .5 * np.sin(was / 9.5 + drift)     # a ledge about every 60 up
        step = np.clip(along * (.45 + 1.5 * ledge ** 1.5), LEDGE, SHEER) * CELL
        for a, b in ((np.s_[1:], np.s_[:-1]), (np.s_[:-1], np.s_[1:])):
            z[a] = np.minimum(z[a], was[b] + step[b])
            z[:, a] = np.minimum(z[:, a], was[:, b] + step[:, b])
            for c, d in ((np.s_[1:], np.s_[:-1]), (np.s_[:-1], np.s_[1:])):
                z[a, c] = np.minimum(z[a, c], was[b, d] + step[b, d] * math.sqrt(2))
        if np.array_equal(z, was):
            break
    z = _dull_teeth(z)
    if t.water_level is not None:
        z = np.where(z0 >= t.water_level, np.maximum(z, np.minimum(z0, t.water_level + 1.0)), z)
    t.z = z
    return int((z0 - z > 1).sum())


def _dull_teeth(z, spare=1.5, rounds=6):
    """Where two leaning walls meet in a thin ridge, its crest came out like a saw: single points up to 60 over the crest
    either side (g3016, 2026-12-24; three times as many as on the game's maps). A point beside a sheer drop is brought
    down to the crest it stands on, the two highest points next to it and the two highest two cells off. Only lowers."""
    h, w = z.shape
    for _ in range(rounds):
        p = np.pad(z, 2, mode='edge')

        def ring(k):
            near = [p[2 + a:2 + a + h, 2 + b:2 + b + w] for a in range(-k, k + 1) for b in range(-k, k + 1)
                    if max(abs(a), abs(b)) == k]
            return np.partition(np.stack(near), -2, axis=0)[-2:].mean(axis=0)
        sheer = np.maximum.reduce([np.abs(z - p[2 + a:2 + a + h, 2 + b:2 + b + w])
                                   for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1))]) > .95 * CELL
        z = np.where(sheer, np.minimum(z, np.minimum(ring(1) + spare, ring(2) + 2 * spare)), z)
    return z


def ease_impassable(t):
    """Rock: None - no impassable ground inside the map: its steep spots (a hill's rim, a ridge's flank, a steep
    shore) are eased until under the game's impassable slope. The frame and the map's outer edge keep theirs; the
    shores are eased down to a little under the water line, and what was water stays water. Run at the end of the
    build and again just before the heights are written (later steps - pools, shores, pads - can steepen ground:
    stress 2000 had 41 of 175 Rock None maps over 3%)."""
    from companion.generation import texturing
    edge = np.minimum(np.minimum(t.x, t.extent[0] - t.x), np.minimum(t.y, t.extent[1] - t.y))
    inner = edge > 600
    if getattr(t, 'frame', None) is not None:
        inner &= t.frame < .02
    wet0 = None
    if t.water_level is not None:
        # (the whole drop of a steep shore, down to the bed: the water is kept under the water line below)
        wet0 = t.z < t.water_level
    for sigma in (3, 5, 8, 12, 16, 20, 28):
        gy, gx = np.gradient(t.z, CELL)
        bad = (np.hypot(gx, gy) > texturing.IMPASSABLE_SLOPE * .8) & inner
        if not bad.any():
            break
        # blended in by a soft weight round each steep spot: a hard-edged mask left a new step where it ended
        # (case 39: steep ground .082 -> .086 after easing)
        wgt = np.clip(gaussian(bad.astype(float), sigma * .7) * 6, 0, 1) * gaussian(inner.astype(float), 3)
        t.z = t.z + wgt * (gaussian(t.z, sigma) - t.z)
        if wet0 is not None:
            t.z = np.where(wet0, np.minimum(t.z, t.water_level - 1.0), t.z)

def _ease(t):
    """A last light smoothing of the walkable slopes (owner 2026-12-02: "smooth things just a bit ... units and
    movement janky?"): the creases where banks, tiers and grown shapes meet the ground taken out, so units move
    smoothly - local/scratch/playcompare.py had the ground twice as bumpy as the designed maps. Flat ground, cliffs
    and water stay as they are."""
    gy, gx = np.gradient(t.z, CELL)
    s = np.hypot(gx, gy)
    m = smoothstep(.06, .14, s) * (1 - smoothstep(.25, .38, s))     # gentle creases only: blurring a cliff's shoulder widens it into half-steep ground
    if t.water_level is not None:
        m = m * smoothstep(t.water_level + 2, t.water_level + 10, t.z)
    for _ in range(2):
        t.z = t.z + m * (gaussian(t.z, 1.6) - t.z)


SECOND_CROSSING_APART = (900.0, 2400.0)    # the second ford this far from the first, drawn per map (own dice)
SECOND_CROSSING_DETOUR = 1.8      # ...on a road at most this much longer than the first


def _second_crossings(t, cost, lake_water, center, seed, same_land=None):
    """Map flow F3 (roadmap step 23b; owner: "2 player maps should almost
    never ever be meat grinders, and ffa in general should almost never be
    meat grinders"): where a river parts two neighbouring enemies and the
    road between them crosses it at one place - the commonest meat grinder
    the F0 diagnosis found - a second road between them, crossing the river
    well away from the first (SECOND_CROSSING_APART, drawn per map), so the ford
    code gives it a ford of its own. The road is found, not drawn: the
    cheapest way that keeps clear of the first crossing, so it follows the
    land (round rises, along valleys) and may be refused if the land offers
    no second crossing within a fair detour. On a mirrored ring the first
    share's road is turned to every other share, as the main roads are.
    Returns the new polylines."""
    from companion.generation import flowmeasure
    river = t.deep & ~lake_water
    if not river.any():
        return []
    river_c = _coarse(t, river) > .3
    hc, wc = river_c.shape
    yy, xx = np.mgrid[0:hc, 0:wc]
    pairs = flowmeasure.pairs_of(t.starts, t.team_ids, getattr(t, 'blocked', ()))
    fair = getattr(t, 'fair', False) and len(t.starts) > 1
    n = len(t.starts)
    order = sorted(range(n), key=lambda i: math.atan2(t.starts[i][1] - center[1], t.starts[i][0] - center[0]))
    if fair:
        first = order[0]
        pairs = [pq for pq in pairs if first in pq][:1]
    out = []
    for i, j in pairs:
        a, b = t.starts[i], t.starts[j]
        if same_land is not None and not same_land(a, b):
            continue                                   # across the sea: ports, not fords
        ca, cb = _to_coarse(t, *a), _to_coarse(t, *b)
        path = astar(cost, ca, {cb})
        if len(path) < 2:
            continue
        wet = [(r, c) for r, c in path if river_c[r, c]]
        if not wet:
            continue                                   # no river between them
        # How far along it goes is the map's own (seed + 8601): sometimes just down the river,
        # sometimes far round - so the second way isn't the same move on every map (owner: "more
        # dynamism and uniqueness in the pathing"); never side by side with the first.
        apart = random.Random(seed + 8601 + i * 31 + j).uniform(*SECOND_CROSSING_APART) / (CELL * STRIDE)
        # Only the river near the first crossing is closed to it: the second road may go anywhere
        # on land (a disc of land round the crossing could take in a base, and leave no way out).
        block = np.zeros((hc, wc), bool)
        for r, c in wet:
            block |= (yy - r) ** 2 + (xx - c) ** 2 < apart ** 2
        block &= river_c
        block[ca] = block[cb] = False
        path2 = astar(np.where(block, cost + 1e5, cost), ca, {cb})
        if len(path2) < 2 or any(block[r, c] for r, c in path2):
            continue
        wet2 = [(r, c) for r, c in path2 if river_c[r, c]]
        length = lambda pth: sum(math.dist(p, q) for p, q in zip(pth, pth[1:]))  # noqa: E731
        if not wet2 or length(path2) > SECOND_CROSSING_DETOUR * max(length(path), 1.0):
            continue                                   # round the river's end, or too far round: leave it
        line = [_from_coarse(t, r, c) for r, c in path2]
        line = _wind(t, chaikin([a] + line[1::3] + [b], 3), seed + 8600 + len(out))
        if fair:
            k0 = order.index(i)
            ring_pair = True
            copies = 1 if n == 2 else n
            for k in range(copies):
                ang = 2 * math.pi * k / n
                ca_, sa_ = math.cos(ang), math.sin(ang)
                turned = [(center[0] + (px - center[0]) * ca_ - (py - center[1]) * sa_,
                           center[1] + (px - center[0]) * sa_ + (py - center[1]) * ca_) for px, py in line]
                turned[0] = t.starts[order[(k0 + k) % n]]
                if ring_pair:
                    turned[-1] = t.starts[order[(order.index(j) + k) % n]]
                out.append(turned)
        else:
            out.append(line)
    return out


FLANK_RIVER_1V1 = .5                   # a 1v1's river runs on a flank, not between the bases
SECOND_WAY_APART = (1000.0, 1600.0)   # a second way keeps this far from the first's choke (own dice per map)
SECOND_WAY_DETOUR = 2.6               # ...on a route at most this much longer than the straight line
SECOND_WAY_WET = 2600.0               # ...wading at most this far (a long sandbar or shoal)
ISLAND_WADE = 900.0                   # ...on an island chain or realm: islands are crossed on short shallows or by ship
                                      # (owner, roadmap P1.W3: no long fords on island maps - bridges or boats)


def _wade_limit(t, limit):
    kind = ((getattr(t, 'form', None) or {}).get('landmass') or {}).get('kind')
    return min(limit, ISLAND_WADE) if kind in ('island_chain', 'island_realm') else limit
SECOND_WAY_HALF = (170.0, 240.0)      # its half-width (varying along it)


def _second_ways(t, center, seed, rounds=4):
    """Several ways (owner, 2026-11-29: "a lot of single choke point maps" -
    fix it now, in 0.9): where two neighbouring enemies meet through ONE way
    narrower than flowmeasure.CHOKE_BELOW - an isthmus neck, the one sandbar
    between two islands, the land round the heads of the bays, a gap in a
    ridge - a second way between them, well clear of the first. Found, not
    drawn: the cheapest route that keeps SECOND_WAY_APART from the choke,
    over land where it can (round rises, along valleys), through rock as a
    cut pass, across water as a wadeable shoal or sandbar - and refused if
    it would be a long way round. It's a road like the others. On a
    mirrored map the first share's way is turned to every share. An
    uneven-teams pocket keeps the passes it was made with (pocket.py).
    Changes nothing on a map without a single way. Own dice (seed + 8700)."""
    from companion.generation import flowmeasure
    pocket = set((t.form.get('pocket') or {}).get('team') or ())
    # A lone player's pocket keeps the door it was made with (steep odds: one pass, by design);
    # a pocket of two or three - the humans of a 2v3, 3v4 or 3v5 against the computer (owner,
    # 2026-11-28) - gets a second pass cut through its wall where it's one way in.
    lone = pocket if len(pocket) == 1 else set()
    rng = random.Random(seed + 8700)
    made, tries, walls_cut = [], {}, 0
    # An island chain's sandbar is its own crossing, and the chain lays its second bar itself (landmass._second_bars).
    # Wading counts for little in the measure, so a bar reads as no land way at all - until the dry islets along it
    # read as a lane, and a narrow one: then long shoals were laid round it, round after round (2026-12-08: five
    # bands between two islands, the spaghetti the owner saw). A choke on a sandbar is left to the chain.
    bars = getattr(t, 'bars', None)
    near_bar = distance_to(bars) * CELL < 150 if bars is not None and bars.any() else None
    for _ in range(rounds):
        pairs = flowmeasure.measure(t, t.starts, t.team_ids, keep_cut=True)
        todo = [p for p in pairs if (flowmeasure.single_way(p) or flowmeasure.narrow_front(p)) and not (set(p['pair']) & lone)
                and tries.get(tuple(p['pair']), 0) < 2 and p.get('cut')
                and not (near_bar is not None and any(near_bar[t.cell(*q)] for q in p['cut']))]
        new, this_round, chokes_seen = [], set(), []
        for p in todo:
            i, j = p['pair']
            if (i, j) in this_round:
                continue                   # a turned copy this round already went its way
            mid = (float(np.mean([q[0] for q in p['cut']])), float(np.mean([q[1] for q in p['cut']])))
            if any(math.dist(mid, m) < 900 for m in chokes_seen):
                continue                   # the same choke as a pair already given a way: one way, then look again
            chokes_seen.append(mid)
            this_round.add((i, j))
            tries[(i, j)] = tries.get((i, j), 0) + 1
            wall = bool(set(p['pair']) & pocket)
            if wall and walls_cut:
                continue                   # one new pass per pocket: it stays a home worth holding
            line = _way_round(t, i, j, p['cut'], rng, seed + 8701 + len(made) + len(new), wall)
            if os.environ.get('BFME2_DEBUG_WAYS'):
                print('second way', (i, j), p['frontage'], p['lanes'], p.get('apart'), 'made' if line else 'refused',
                      getattr(t, '_why', ''), flush=True)
            if line is None:
                continue
            if wall:
                inwall = [q for q in resample(line, 20.0) if t.hard[t.cell(*q)]]
                _open_ways(t, [line], rng, seed, through_wall=True)
                made.append(line)
                walls_cut += 1
                if inwall:
                    info = t.form['pocket']
                    info['passes'] = info.get('passes', 0) + 1           # (the result counts it)
                    mid = inwall[len(inwall) // 2]
                    info.setdefault('passes_at', []).append((round(mid[0]), round(mid[1])))
                continue
            new.append(line)
            for k in range(1, t.fold):
                ang = 2 * math.pi * k / t.fold
                ca, sa = math.cos(ang), math.sin(ang)
                turned = [(center[0] + (px - center[0]) * ca - (py - center[1]) * sa,
                           center[1] + (px - center[0]) * sa + (py - center[1]) * ca) for px, py in line]
                ends = [min(range(len(t.starts)), key=lambda q: math.dist(t.starts[q], e)) for e in (turned[0], turned[-1])]
                turned[0], turned[-1] = t.starts[ends[0]], t.starts[ends[1]]
                new.append(turned)
                this_round.add(tuple(sorted(ends)))
                tries[tuple(sorted(ends))] = tries.get(tuple(sorted(ends)), 0) + 1
        if not new:
            break
        _open_ways(t, new, rng, seed)
        made += new
    return made


def _carve_cost(t, wseed, through_wall=False):
    """The cost of a way that may be opened (second ways, ways across): open
    ground cheap and wandering, steep ground dearer, water and rock dearer
    still (they'll be waded and cut), a pocket's wall never, the map's edge
    avoided. Coarse grid; returns (cost, x, y)."""
    from companion.generation import texturing
    xc, yc = _coarse(t, t.x), _coarse(t, t.y)
    slope = _coarse(t, t.slope)
    nx, ny = (t.sx, t.sy) if t.fold > 1 else (t.x, t.y)
    wander = _coarse(t, fbm(nx, ny, scale=700, seed=wseed, octaves=2))
    cost = 1 + 10 * slope + 3.0 * (wander + 1) ** 2 + 30 * (slope > texturing.IMPASSABLE_SLOPE)
    if t.water_level is not None:
        cost = cost + 6 * _coarse(t, t.water) + 10 * _coarse(t, t.deep)
    if getattr(t, 'rock', None) is not None:
        cost = cost + 25 * _coarse(t, t.rock.astype(float))
    if getattr(t, 'hard', None) is not None:
        # A pocket's wall: never - unless a pass is being cut through it (dear: at its thinnest).
        cost = cost + (60.0 if through_wall else 1e6) * _coarse(t, t.hard.astype(float))
    edge = np.minimum(np.minimum(xc, t.width * CELL - xc), np.minimum(yc, t.height * CELL - yc))
    cost = cost + 30 * (1 - smoothstep(150, 600, edge))
    return cost, xc, yc


ACROSS_WET = 3200.0       # a way across wades at most this far (a long shoal to an isle)
ACROSS_GOAL = .5          # ...until every base reaches a far opponent and this share of far pairs is joined


def _bend(t, line, seed, keep_from=()):
    """A way's meander (a new way over water or open ground bends like an old
    road), kept only if it stays clear of the bases' yards it must keep out of."""
    if len(line) < 4:
        return line
    amp = m(random.Random(seed).uniform(160, 260))
    # its own shorter bends, right up to its ends: with a river's, the last ~1,000 of a way over the water ran dead
    # straight, a ruled chain of islets (FAULTS T-24)
    bent = _meander(line, amp, seed, wave=640.0, ripple=210.0, ease=150.0)
    bent = [line[0]] + bent[1:-1] + [line[-1]]
    for px, py in resample(bent, 40.0):
        if any(math.dist((px, py), q) < 1000 for q in keep_from):
            return line
    return bent


def _ways_across(t, center, seed):
    """Ways across a free-for-all (owner, 2026-11-29: "I don't really like how
    often I see the teams forced to attack their immediate neighbors with no
    way to attack opponents across the map directly in some fashion. They
    all seem a little boring"): where a base can reach none of the players
    beyond its two neighbours without marching through a third player's
    ground (flowmeasure.across), it gets a way into the middle of the map -
    over the land where it can, through rock as a pass, over the water as a
    shoal or a chain of fords - to the middle's own ground: the isle in an
    inland sea, a holm raised in a lake, a hill in a crater. The middle is
    where the far players meet: a ground worth holding. Only the bases that
    need one get a way (a mirrored map: every share alike), until every base
    reaches a far opponent and ACROSS_GOAL of the far pairs are joined. Own
    dice (seed + 8800)."""
    from companion.generation import flowmeasure as fm
    n = len(t.starts)
    if n < 4 or len(set(t.team_ids)) != n:
        return []
    rng = random.Random(seed + 8800)
    debug = os.environ.get('BFME2_DEBUG_WAYS')
    share, fails = fm.across(t, t.starts, None)
    if debug:
        print('across', share, len(fails), 'far pairs not joined', flush=True)
    if share is None or not fails:
        return []
    hub = _middle_ground(t, center, rng, seed)
    made, tried = [], set()
    order = fm.ring_order(t.starts, center)
    for _ in range(n):
        bad = set(range(n))
        for i, j in fm.far_pairs(t.starts, center):
            if (i, j) not in fails:
                bad -= {i, j}
        if not bad and share >= ACROSS_GOAL:
            break
        pick = [q for q in order if q in bad and q not in tried] or \
            [q for q in order if q not in tried and any(q in f for f in fails)]
        if not pick:
            break
        i = order[0] if t.fold == n else pick[rng.randrange(len(pick))]
        tried.add(i)
        line = _way_in(t, i, hub, seed + 8801 + i)
        if debug:
            print('across: base', i, 'made' if line else 'refused', getattr(t, '_why', ''), flush=True)
        if line is None:
            if t.fold == n:
                break
            continue
        new = [line]
        if t.fold == n:
            for k in range(1, n):
                ang = 2 * math.pi * k / n
                ca, sa = math.cos(ang), math.sin(ang)
                turned = [(center[0] + (px - center[0]) * ca - (py - center[1]) * sa,
                           center[1] + (px - center[0]) * sa + (py - center[1]) * ca) for px, py in line]
                turned[0] = t.starts[min(range(n), key=lambda q: math.dist(t.starts[q], turned[0]))]
                new.append(turned)
        _open_ways(t, new, rng, seed + 8802)
        made += new
        share, fails = fm.across(t, t.starts, None)
        if debug:
            print('across now', share, len(fails), flush=True)
        if t.fold == n:
            break
    return made


def _middle_ground(t, center, rng, seed):
    """Where the ways across meet: the dry ground nearest the bases' middle
    (an inland sea's isle, a rise in a crater) - or, if the middle is all
    water, a holm raised there (an islet, its shore bent by noise)."""
    n = len(t.starts)
    if t.fold == n:
        mid = center
    else:
        mid = (float(np.mean([p[0] for p in t.starts])), float(np.mean([p[1] for p in t.starts])))
    ring = float(np.mean([math.dist(p, mid) for p in t.starts]))
    if t.water_level is None or not t.water[t.cell(*mid)]:
        return mid
    (rs, cs), d = t.window(mid[0], mid[1], ring * .35)
    dry = (~t.water[rs, cs]) & (d < ring * .35)
    if t.fold != n and dry.any():
        k = int(np.argmin(np.where(dry, d, np.inf)))
        r, c = np.unravel_index(k, d.shape)
        return float(t.x[rs, cs][r, c]), float(t.y[rs, cs][r, c])
    if t.fold == n and dry[d < ring * .2].any():
        return mid                                   # a mirrored isle in the very middle
    # A holm: an islet in the middle of the water, its shore bent by noise.
    nx, ny = (t.sx, t.sy) if t.fold > 1 else (t.x, t.y)
    rad = rng.uniform(260, 420) * (1 + .3 * fbm(nx, ny, scale=260, seed=seed + 8803, octaves=2))
    (rs, cs), d = t.window(mid[0], mid[1], 700)
    lift = t.water_level + 3.0 + 6.0 * np.clip(1 - d / np.maximum(rad[rs, cs], 1.0), 0, 1)
    edge = 1 - smoothstep(.75, 1.15, d / np.maximum(rad[rs, cs], 1.0))
    t.z[rs, cs] = np.where(edge > 0, np.maximum(t.z[rs, cs], t.z[rs, cs] * (1 - edge) + lift * edge), t.z[rs, cs])
    t.refresh()
    t.holm = (mid, float(np.median(rad[rs, cs][d < 400])))
    return mid


def _way_in(t, i, hub, wseed):
    """The way from base i into the middle ground, keeping out of every other
    player's core, or None (too far round, or too much water to wade)."""
    from companion.generation import flowmeasure as fm
    a = t.starts[i]
    cost, xc, yc = _carve_cost(t, wseed)
    d = [np.hypot(xc - s_[0], yc - s_[1]) for s_ in t.starts]
    core = fm.core_radii(t.starts)
    block = np.zeros(cost.shape, bool)
    for q in range(len(t.starts)):
        if q != i:
            block |= (d[q] < core[q]) & (d[q] < d[i])
    cost = np.where(block, cost + 1e6, cost)
    path = astar(cost, _to_coarse(t, *a), {_to_coarse(t, *hub)})
    t._why = ''
    if len(path) < 2 or any(block[r, c] for r, c in path[1:-1]):
        t._why = 'blocked'
        return None
    pts = [_from_coarse(t, r, c) for r, c in path]
    length = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
    if length > fm.ACROSS_DETOUR * math.dist(a, hub):
        t._why = f'detour {length / math.dist(a, hub):.2f}'
        return None
    if t.water_level is not None:
        deep = _coarse(t, t.deep)
        wet = sum(bool(deep[r, c]) for r, c in path) * CELL * STRIDE
        if wet > _wade_limit(t, ACROSS_WET):
            t._why = f'wet {wet:.0f}'
            return None
    return _bend(t, chaikin([a] + pts[1:-1:3] + [hub], 3), wseed,
                 [p for q, p in enumerate(t.starts) if q != i])


def _way_round(t, i, j, cut, rng, wseed, through_wall=False):
    """The second way between bases i and j: the cheapest route that keeps
    clear of the choke (the cut's passable cells, world points), or None."""
    from companion.generation import texturing
    a, b = t.starts[i], t.starts[j]
    cx, cy = float(np.mean([q[0] for q in cut])), float(np.mean([q[1] for q in cut]))
    spread = max(math.dist((cx, cy), q) for q in cut)
    reach = max(rng.uniform(*SECOND_WAY_APART), spread + 450.0)
    # ...but short of either base: a choke at a base's door would else wall the base in.
    reach = max(850.0, min(reach, .85 * min(math.dist((cx, cy), a), math.dist((cx, cy), b))))
    cost, xc, yc = _carve_cost(t, wseed, through_wall)
    for k, s in enumerate(t.starts):
        if k not in (i, j):
            cost = cost + 1e4 * (np.hypot(xc - s[0], yc - s[1]) < 900)       # never through a third base's yard
    block = np.hypot(xc - cx, yc - cy) < reach
    block &= (np.hypot(xc - a[0], yc - a[1]) > 700) & (np.hypot(xc - b[0], yc - b[1]) > 700)
    cost = np.where(block, cost + 1e6, cost)
    ca, cb = _to_coarse(t, *a), _to_coarse(t, *b)
    path = astar(cost, ca, {cb})
    t._why = ''
    if len(path) < 2 or any(block[r, c] or cost[r, c] >= 1e4 for r, c in path[1:-1]):
        t._why = 'blocked'
        return None
    pts = [_from_coarse(t, r, c) for r, c in path]
    length = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
    if length > SECOND_WAY_DETOUR * math.dist(a, b):
        t._why = f'detour {length / math.dist(a, b):.2f}'
        return None
    deep = _coarse(t, t.deep) if t.water_level is not None else None
    if deep is not None and sum(bool(deep[r, c]) for r, c in path) * CELL * STRIDE > _wade_limit(t, SECOND_WAY_WET):
        t._why = f'wet {sum(bool(deep[r, c]) for r, c in path) * CELL * STRIDE:.0f}'
        return None
    return _bend(t, chaikin([a] + pts[1:-1:3] + [b], 3), wseed,
                 [p for q, p in enumerate(t.starts) if q not in (i, j)])


def _open_ways(t, lines, rng, seed, through_wall=False):
    """Make second ways passable at their width: water along them comes up to
    wading depth, shelving off either side (a sandbar, a shoal); rock is cut
    down to the ground it stood on (a pass, as the roads' passes); the banks
    beside a crossing ease down to the water; the band is graded like a road."""
    fair = t.fold > 1
    nx, ny = (t.sx, t.sy) if fair else (t.x, t.y)
    d = distance_to(_rasterize(t, lines)) * CELL
    half = rng.uniform(*SECOND_WAY_HALF) * np.clip(1 + .35 * fbm(nx, ny, scale=500, seed=seed + 8703, octaves=2), .7, 1.35)
    hard = getattr(t, 'hard', None)
    if hard is None:
        hard = np.zeros(t.z.shape, bool)
    if through_wall and hard.any():
        # A new pass through a pocket's wall: the wall is cut like rock (its lift is in rock_lift),
        # and no longer hard along the pass.
        t.hard = hard & (d > half * 1.5)
        hard = t.hard
    if getattr(t, 'rock', None) is not None and t.rock.any():
        cut = (1 - smoothstep(half * .9, half * 1.8, d)) * ~hard
        t.z = t.z - t.rock_lift * cut
        t.rock_lift = t.rock_lift * (1 - cut)
        t.rock &= (d > half * 1.5) | hard
    if t.water_level is not None:
        L = t.water_level
        wading = L - 2.5
        # Over open water the way is narrower than on land, and no even band: sandbanks along it
        # rise now and then above the water (a chain of islets and fords, as a real crossing of a
        # lake's narrows reads), the rest wading depth, shelving off to the deep either side.
        wet_half = half * .75
        banks = np.clip(fbm(nx, ny, scale=rng.uniform(150, 230), seed=seed + 8704, octaves=2) * 16.0 - .5, 0, 4.5)
        crest = wading + banks * (1 - smoothstep(wet_half * .3, wet_half, d))
        shoal = crest - 45.0 * smoothstep(wet_half, wet_half + 150, d)
        near = (d < wet_half + 150) & ~hard
        wet_before = t.water_dist < 320
        t.z = np.where(near & (t.z < shoal), shoal, t.z)
        # The banks by a crossing come down to it (a bay's cliffs, a gorge's sides).
        cap = wading + 14.0 + 70.0 * np.clip((d - .45 * half) / (.55 * half), 0, 1)
        bank = (d < half) & wet_before & ~hard & (t.z > cap)
        if getattr(t, 'rock', None) is not None:
            bank &= ~t.rock
        t.z = np.where(bank, cap, t.z)
    soft = gaussian(t.z, 5)
    ramp = gaussian(t.z, 13)
    steep = gaussian((t.slope > .45).astype(float), 4)
    soft = soft * (1 - np.clip(steep * 3, 0, 1)) + ramp * np.clip(steep * 3, 0, 1)
    band = (1 - smoothstep(half * .5, half * 1.4, d)) * ~hard
    dry = np.ones(t.z.shape, bool) if t.water_level is None else (t.z > t.water_level + .8) & (soft > t.water_level + .8)
    t.z = np.where(dry, t.z * (1 - band) + soft * band, t.z)
    t.refresh()


def _open_pocket(t, info, starts, hard, k=4):
    """Make sure an uneven-teams pocket opens onto the others' ground.

    On a coarse grid (k cells a side) the walkable ground is thinned by half
    the width a way must have (200; a lone pass 350); if the pocket's bases
    then reach no other base, the cheapest way out is found - open ground
    cheap, deep water dear, rock, cliffs and the wall itself barred - and the
    deep water along it comes up to wading depth (a ford over a river, a
    causeway over a lake) as wide as the way must be. Changes nothing when the
    way is already open. Returns the fords made: [(x, y, x, y)] each crossing's ends."""
    L = t.water_level
    width = 500.0 if info.get('passes') == 1 else 200.0
    walk = (t.slope < texturing_impassable()) & ~t.deep & ~hard
    if getattr(t, 'rock', None) is not None:
        walk &= ~t.rock
    h, w = (walk.shape[0] // k) * k, (walk.shape[1] // k) * k

    def coarse(m):
        return m[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))
    open_c = coarse(walk) >= .5
    deep_c = (coarse(t.deep & ~hard) >= .5) & ~open_c
    thin = max(1, int(round(width / 2 / (k * CELL))))
    narrow = open_c.copy()
    for _ in range(thin):
        e = narrow.copy()
        e[1:] &= narrow[:-1]
        e[:-1] &= narrow[1:]
        e[:, 1:] &= narrow[:, :-1]
        e[:, :-1] &= narrow[:, 1:]
        narrow = e
    H, W = open_c.shape

    def cc(px, py):
        r, c = t.cell(px, py)
        return min(H - 1, r // k), min(W - 1, c // k)
    mine = [cc(*starts[i]) for i in info['team']]
    foes = {cc(*s_) for i, s_ in enumerate(starts) if i not in info['team']}
    yard = 1100.0 / (k * CELL)        # a base's own yard counts as open whatever stands in it
    rr, cols = np.mgrid[0:H, 0:W]
    near = np.zeros((H, W), bool)
    for r0, c0 in list(mine) + list(foes):
        near |= np.hypot(rr - r0, cols - c0) < yard
    narrow |= near & open_c
    # Already open at the width a way needs?
    seen = np.zeros((H, W), bool)
    todo = [m for m in mine if narrow[m]]
    for m in todo:
        seen[m] = True
    while todo:
        r, c = todo.pop()
        if (r, c) in foes:
            return []
        for a, b in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if 0 <= a < H and 0 <= b < W and narrow[a, b] and not seen[a, b]:
                seen[a, b] = True
                todo.append((a, b))
    # The cheapest way out: wide open ground 1, narrow ground 3, deep water 12.
    cost = np.where(narrow, 1.0, np.where(open_c, 3.0, np.where(deep_c, 12.0, np.inf)))
    dist = np.full((H, W), np.inf)
    prev = {}
    heap = []
    for m in mine:
        dist[m] = 0.0
        heapq.heappush(heap, (0.0, m))
    end = None
    while heap:
        d, (r, c) = heapq.heappop(heap)
        if d > dist[r, c]:
            continue
        if (r, c) in foes:
            end = (r, c)
            break
        for a, b in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1), (r + 1, c + 1), (r - 1, c - 1),
                     (r + 1, c - 1), (r - 1, c + 1)):
            if 0 <= a < H and 0 <= b < W and cost[a, b] < np.inf:
                nd = d + cost[a, b] * (1.4142 if a != r and b != c else 1.0)
                if nd < dist[a, b]:
                    dist[a, b] = nd
                    prev[(a, b)] = (r, c)
                    heapq.heappush(heap, (nd, (a, b)))
    if end is None:
        return []
    path = [end]
    while path[-1] in prev:
        path.append(prev[path[-1]])
    # Only the stretches that cross water or squeeze between it are raised.
    wet = [p_ for p_ in path if not narrow[p_]]
    if not wet:
        return []
    # Wide: only water comes up, and the dry ground beside a crossing (a bank, a
    # wall's slope) eats into it, so the shoal reaches well past the way's own width.
    half = width + 100.0
    # The dry banks beside the crossing (a bay's cliffs, a gorge's sides) ease
    # down too: low beside the way, back to their own height towards the
    # crossing's reach - a shelving shore, so the way is as wide on dry ground
    # as in the water (raising the water alone left a 100-wide gap between
    # cliffs at a bay head).
    path_mask = np.zeros(t.z.shape, bool)
    for r, c in wet:
        px, py = t.x[0, 0] + (c * k + k / 2) * CELL, t.y[0, 0] + (r * k + k / 2) * CELL
        path_mask[t.cell(px, py)] = True
    d = distance_to(path_mask) * CELL
    # The shoal wanders at its edges, shelves off to the deep and has a sandbank or two along it. (One flat depth to a
    # clean edge cut a lake in two along a ruled line: visual survey, 2026-12-24.)
    seed = int(abs(starts[0][0] * 7 + starts[0][1] * 13)) % 99991
    reach = half * .92 + 130 * fbm(t.x, t.y, scale=330, seed=seed, octaves=2) + 40 * fbm(t.x, t.y, scale=110, seed=seed + 1, octaves=2)
    reach = np.maximum(reach, half * .72)
    ford = (d < reach) & ~hard
    wading = L - 2.5
    banks = np.clip(fbm(t.x, t.y, scale=210, seed=seed + 2, octaves=2) * 16.0 - 2.5, 0, 4.0) * (1 - smoothstep(half * .3, half * .8, d))
    shoal = wading + banks - 45.0 * smoothstep(0, 170, d - reach)
    t.z = np.where((d < reach + 170) & ~hard & (t.z < shoal), shoal, t.z)
    cap = wading + 14.0 + 70.0 * np.clip((d - .45 * half) / (.55 * half), 0, 1)
    bank = ford & ~hard & (t.z > cap)
    if getattr(t, 'rock', None) is not None:
        bank &= ~t.rock
    t.z = np.where(bank, cap, t.z)
    # Report each crossing (a run of consecutive wet cells along the way) by its two ends.
    runs, cur = [], []
    for p_ in path:
        if not narrow[p_]:
            cur.append(p_)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)

    def world(p_):
        return (round(float(t.x[0, 0] + (p_[1] * k + k / 2) * CELL)), round(float(t.y[0, 0] + (p_[0] * k + k / 2) * CELL)))
    return [world(r_[0]) + world(r_[-1]) for r_ in runs]


def texturing_impassable():
    from companion.generation import texturing
    return texturing.IMPASSABLE_SLOPE


def _river_count(water_frequency, rng):
    # Most official maps carry water: aim for a river or stream on most maps
    # outside the dry lands (Mordor and Harad stay dry most of the time).
    expected = water_frequency * 2.4
    return int(max(0, min(2, math.floor(expected + rng.random() * .9 + .05))))


def _edge_point(angle, center, t):
    """Where a ray from the centre at `angle` leaves the stored grid (world units)."""
    h, w = t.z.shape
    lo_x, hi_x = -t.border * CELL + CELL, (w - t.border - 2) * CELL
    lo_y, hi_y = -t.border * CELL + CELL, (h - t.border - 2) * CELL
    dx, dy = math.cos(angle), math.sin(angle)
    hits = []
    for bound, d, c in ((lo_x, dx, center[0]), (hi_x, dx, center[0])):
        if abs(d) > 1e-9 and (bound - c) / d > 0:
            hits.append((bound - c) / d)
    for bound, d, c in ((lo_y, dy, center[1]), (hi_y, dy, center[1])):
        if abs(d) > 1e-9 and (bound - c) / d > 0:
            hits.append((bound - c) / d)
    s = min(hits)
    return center[0] + dx * s, center[1] + dy * s


def _gap_angles(starts, center):
    angles = sorted(math.atan2(py - center[1], px - center[0]) for px, py in starts)
    if len(angles) == 1:
        return [angles[0] + math.pi]
    gaps = []
    for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi]):
        gaps.append((a + b) / 2)
    return gaps


STRIDE = 4  # coarse routing grid: 40 world units


def _coarse(t, a):
    return a[::STRIDE, ::STRIDE]


def _to_coarse(t, px, py):
    r, c = t.cell(px, py)
    h, w = _coarse(t, t.z).shape
    return min(r // STRIDE, h - 1), min(c // STRIDE, w - 1)


def _from_coarse(t, r, c):
    return (c * STRIDE - t.border) * CELL, (r * STRIDE - t.border) * CELL


def _rasterize(t, lines, width_cells=1):
    h, w = t.z.shape
    img = Image.new('L', (w, h), 0)
    draw = ImageDraw.Draw(img)
    for line in lines:
        pts = [(px / CELL + t.border, py / CELL + t.border) for px, py in line]
        if len(pts) >= 2:
            draw.line(pts, fill=255, width=width_cells)
    return np.asarray(img) > 0


RIVER_COURSES = {'across': .3, 'diagonal': .35, 'bend': .35}


def river_course(seed):
    """Map flow F3 (step 23c; owner: "add more variation to the crossings"):
    which way the map's river runs, by its own dice (seed + 8620) -
    (kind, turn of both ends, turn of the far end). 'across': between the
    sides from gap to gap, a front line down the middle (as before);
    'diagonal': both ends turned 25-55 degrees, a front nearer each side at
    one end; 'bend': the far end swung 70-110 degrees round, so the river
    curls away along one side's flank instead of parting the sides - the
    sides meet on dry ground, the river a flank to use or guard."""
    r = random.Random(seed + 8620)
    kind = r.choices(list(RIVER_COURSES), weights=list(RIVER_COURSES.values()))[0]
    side = r.choice((-1, 1))
    if kind == 'diagonal':
        return kind, side * math.radians(r.uniform(25, 55)), 0.0
    if kind == 'bend':
        return kind, 0.0, side * math.radians(r.uniform(70, 110))
    return kind, 0.0, 0.0


def _rivers(t, eco, count, center, seed, rng, braided=False):
    """Rivers routed as least-cost paths over the coarse grid: low ground is
    cheap, ground near a base dear (no river through a fortress), and noise
    makes them wander. They run through the gaps between bases, so each
    side has water to cross the same way."""
    if count <= 0:
        return
    zc = _coarse(t, t.z)
    low = (zc - zc.min()) / (np.ptp(zc) + 1e-6)
    sdc = _coarse(t, t.start_dist)
    wander = _coarse(t, fbm(t.x, t.y, scale=700, seed=seed + 41, octaves=3))
    cost = 1 + 7 * low + 2.2 * (wander + 1)
    cost += 80 * (1 - smoothstep(RIVER_CLEAR_OF_STARTS, RIVER_CLEAR_OF_STARTS + 700, sdc))
    # Off the playable map dearer than near a base: below Mirror most rivers took the low, empty ground of the border
    # round the outside - 0-17% of them on the map, a braided river asked for and never seen (river probe 2026-12-14;
    # owner 2026-12-12: "for river based maps the river should be a larger part of the map"). It still rises and ends
    # at the map's edge; a river along the edge inside it is fine (owner).
    ex_, ey_ = t.extent
    inside = np.minimum(np.minimum(t.x, ex_ - t.x), np.minimum(t.y, ey_ - t.y))
    cost += RIVER_OFF_MAP * (1 - smoothstep(-200, 600, _coarse(t, inside)))
    cost[sdc < RIVER_CLEAR_OF_STARTS] = 5000
    gaps = _gap_angles(t.starts, center)
    rng.shuffle(gaps)
    stream = rng.random() < eco.numbers.get('stream_bias', 0.0)
    first_path = None
    course = river_course(seed) if getattr(t, 'funnels', False) else None
    for i in range(count):
        if not gaps:
            break
        a = gaps.pop()
        if first_path is None and course:
            a = a + course[1]                       # a diagonal course: both ends turned the same way
        source = _to_coarse(t, *_edge_point(a, center, t))
        if first_path is None:
            # Leave through the gap most nearly opposite.
            remaining = gaps or [a + math.pi]
            b = min(remaining, key=lambda g: abs(math.remainder(g - (a + math.pi), 2 * math.pi)))
            if b in gaps:
                gaps.remove(b)
            flank = len(t.starts) == 2 and random.Random(seed + 8631).random() < FLANK_RIVER_1V1
            if flank:
                # A 1v1's river on a flank (owner 2026-12-01: 1v1s "typically 1-3 lanes"; the community's
                # 2-player maps are half one broad open front, ours a third): in at one gap, out by an edge
                # beside it, so it shapes the map without walling the two bases apart. Own dice.
                frng = random.Random(seed + 8632)
                b = a + frng.choice((-1, 1)) * math.radians(frng.uniform(50, 75))
            elif course:
                b = a + math.pi + course[2]         # turned with it - or bending away to one side's flank
                if (getattr(t, 'form', None) or {}).get('landmass', {}).get('kind') in ('isthmus', 'bay'):
                    # The seas lie in the gaps and the land route runs between them: a river from gap
                    # to gap cuts the one way across (step 23e). It rises in the hills behind a base
                    # instead and runs down to the sea beside it, as rivers do (own dice).
                    drng = random.Random(seed + 8621)
                    heads = [math.atan2(py - center[1], px - center[0]) for px, py in t.starts]
                    a = drng.choice(heads) + drng.choice((-1, 1)) * math.radians(drng.uniform(20, 40))
                    source = _to_coarse(t, *_edge_point(a, center, t))
                    sea_gaps = _gap_angles(t.starts, center)
                    b = min(sea_gaps, key=lambda g: abs(math.remainder(g - a, 2 * math.pi)))
            goal = {_to_coarse(t, *_edge_point(b, center, t))}
        else:
            goal = set(first_path[len(first_path) // 5: -len(first_path) // 5 or None])   # a tributary joins mid-river
        path = astar(cost, source, goal)
        if len(path) < 8:
            continue
        if first_path is None:
            first_path = path
        kind = 'stream' if (stream or i > 0) else 'river'
        line = [_from_coarse(t, r, c) for r, c in path]
        line = chaikin(line[::2] + [line[-1]], 3)
        width_ = rng.uniform(70, 110) if kind == 'stream' else rng.uniform(150, 240)
        line = _meander(line, amplitude=1.1 * width_ + 150, seed=seed + 50 + i)
        if braided and kind == 'river':
            # A braided river: several shallow channels weaving across a wide
            # gravel bed, with islands between - wadeable almost anywhere.
            width_ = rng.uniform(260, 360)
            for k in range(rng.randint(3, 4)):
                strand = _meander(line, amplitude=width_ * rng.uniform(.35, .6), seed=seed + 300 + 7 * i + k)
                _carve_channel(t, strand, width_ * rng.uniform(.25, .4), FORD_DEPTH, seed + 310 + k)
            kind = 'braided'
        else:
            _carve_channel(t, line, width_, FORD_DEPTH if kind == 'stream' else rng.uniform(18, 26), seed + 60 + i)
        t.rivers.append(dict(name=f'{"Stream" if kind == "stream" else "River"}{i + 1}', kind=kind, line=line,
                             width=width_))
        # Later routes avoid crossing water twice.
        river_cells = _coarse(t, _rasterize(t, [line], 3))
        cost = np.where(river_cells, cost + 40, cost)


def _on_river(t, rng, radius):
    """A spot on a river's middle reaches for a lake to sit on, as far from
    every base as a lake must be; None if there's none."""
    spots = []
    sea = getattr(t, 'sea', None)
    sea_dist = distance_to(sea) * CELL if sea is not None and sea.any() else None
    for river in t.rivers:
        if river.get('feeds_lake'):
            continue
        pts = resample(river['line'], 60.0)
        for x_, y_ in pts[len(pts) // 4: 3 * len(pts) // 4]:
            r, c = t.cell(x_, y_)
            if t.start_dist[r, c] < radius + WATER_CLEAR * .95:
                continue
            if sea_dist is not None and sea_dist[r, c] < radius + 400:      # not where the river meets the sea
                continue
            if any(math.hypot(x_ - lk['center'][0], y_ - lk['center'][1]) < radius + lk['radius'] + 300
                   for lk in t.lakes):
                continue
            if getattr(t, 'funnels', False) and not (radius < x_ < t.width * CELL - radius
                                                      and radius < y_ < t.height * CELL - radius):
                continue        # a river bending out past the edge: the lake would be half off the map
            spots.append((x_, y_))
    return rng.choice(spots) if spots else None


def _feeder(t, lake, rng, seed):
    """A stream joining a lake to the nearest river, when one is near enough
    (150-1,500 from its shore) and the way keeps clear of the bases."""
    cx, cy = lake['center']
    best = None
    for river in t.rivers:
        for x_, y_ in resample(river['line'], 40.0):
            d = math.hypot(x_ - cx, y_ - cy)
            if best is None or d < best[0]:
                best = (d, x_, y_)
    if best is None or not 150 < best[0] - lake['radius'] < 1500:
        return False
    d, x_, y_ = best
    a = math.atan2(y_ - cy, x_ - cx)
    start = (cx + math.cos(a) * lake['radius'] * .7, cy + math.sin(a) * lake['radius'] * .7)
    line = [start, ((start[0] + x_) / 2, (start[1] + y_) / 2), (x_, y_)]
    width_ = rng.uniform(60, 95)
    line = _meander(line, amplitude=width_ + 80, seed=seed)
    for px, py in resample(line, 40.0):
        r, c = t.cell(px, py)
        if t.start_dist[r, c] < 900:
            return False
    _carve_channel(t, line, width_, FORD_DEPTH, seed + 1)
    t.rivers.append(dict(name=f'Stream{len(t.rivers) + 1}', kind='stream', line=line, width=width_, feeds_lake=True))
    return True


def _meander(line, amplitude, seed, wave=900.0, ripple=230.0, ease=300.0):
    # wave/ripple: the bends' lengths; ease: how far from each end they fade in. The defaults suit long rivers;
    # a short stream needs its own, or it comes out ruler-straight (a 600-long stream was all ease and no bend).
    pts = resample(line, 40.0)
    if len(pts) < 4:
        return line
    s = np.arange(len(pts)) * 40.0
    off = amplitude * gradient_noise(s, np.full_like(s, .37), wave, seed)
    off += .35 * amplitude * gradient_noise(s, np.full_like(s, 2.71), ripple, seed + 1)
    taper = np.minimum(1, np.minimum(s, s[-1] - s) / ease)
    out = []
    for i, (px, py) in enumerate(pts):
        ax, ay = pts[max(0, i - 1)]
        bx, by = pts[min(len(pts) - 1, i + 1)]
        length = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / length, (bx - ax) / length
        out.append((px + nx * off[i] * taper[i], py + ny * off[i] * taper[i]))
    return chaikin(out[::2] + [out[-1]], 2)


def _bed(L, inward, depth, shelf, drop):
    """The bed of deep water, from how far a point lies inside the shore
    (world units): a narrow beach shelf that can be waded, then a quick
    drop to full depth. Without it a lake shelves so gently that most of it
    is shallow enough to walk through (the game blocks only water more than
    6 deep), and looks it."""
    beach = BEACH_DEPTH * smoothstep(0, shelf, inward)
    return L - .6 - beach - max(depth - BEACH_DEPTH, 0) * smoothstep(shelf, shelf + drop, inward)


def _carve_channel(t, line, width_, depth, seed, folded=False):
    """A bed below the water plane and banks rising at a walkable slope.
    `line` is one polyline, or (folded=True) a list of polylines that are
    rotated copies of each other on a mirrored map: their width then varies
    with the mirror-folded noise, so every copy is carved the same."""
    L = t.water_level
    dist = distance_to(_rasterize(t, line if folded else [line])) * CELL
    nx, ny = (t.sx, t.sy) if folded else (t.x, t.y)
    half = width_ / 2 * (1 + .22 * fbm(nx, ny, scale=500, seed=seed, octaves=2))
    bank_slope = .2 + .1 * (fbm(nx, ny, scale=420, seed=seed + 1, octaves=2) + 1) / 2
    if depth > DEEP_WATER:
        # A river too deep to wade is deep bank to bank: a short shelf, then
        # the channel. (Fords are raised where the roads cross.)
        bed = _bed(L, np.maximum(half - dist, 0), depth, shelf=14.0, drop=np.maximum(half * .35, 18.0))
    else:
        u = np.clip(dist / half, 0, 1)
        bed = L - .5 - depth * (1 - u ** 2) ** 1.2
    bank = L + 1.0 + np.maximum(dist - half, 0) * bank_slope
    carved = np.minimum(t.z, np.where(dist < half, bed, bank))
    # The walkable bank slope shapes the river's own valley, not the whole
    # map: far from the water (hills, the mountain frame) the land is left
    # standing, fading back in from ~500 out.
    reach = 1 - smoothstep(half + 500, half + 900, dist)
    t.z = t.z + (carved - t.z) * reach


MARSH_BANK = .22
MARSH_OPEN = .45         # how much a marsh's share of open water swings from stretch to stretch


def _marsh(t, seed, rng):
    """Wetland: in the low ground away from the bases, the land sinks to the
    water plane and breaks into a mesh of shallow, wadeable pools and reedy
    hummocks (never deeper than FORD_DEPTH, so armies can still cross)."""
    L = t.water_level
    inner = (slice(t.border, -t.border), slice(t.border, -t.border))
    low_cut = np.percentile(t.z[inner], rng.uniform(25, 40))
    # The marsh's edge wanders across the contour: one height alone drew it along the rim's foot, parallel to the
    # map's edges - a near-rectangular marsh (eye review 2026-12-09, FAULTS T-8)
    low = 1 - smoothstep(low_cut - 5, low_cut + 25, t.z + 45 * fbm(t.x, t.y, scale=380, seed=seed + 93, octaves=3))
    where = smoothstep(-.2, .25, fbm(t.sx, t.sy, scale=1100, seed=seed + 91, octaves=2))
    # Kept off the bases by a wandering line, never nearer than before: a plain distance from each start drew the
    # marsh's edge as arcs of circles round them (open-lands review 2026-12-10, rohan_3v3_geo90)
    off_base = t.start_dist - 220 * np.clip(fbm(t.sx, t.sy, scale=420, seed=seed + 95, octaves=2) + .45, 0, 1.2)
    share = low * where * smoothstep(START_BLEND, START_BLEND + 500, off_base)
    if t.sea.any():
        # Where a marsh runs out into the sea it is a belt of fingers and islets along the shore, wide here and narrow
        # there, and open water beyond: smooth, it cut the deep water off in straight sides and square corners (g24,
        # g198, g1322), and let run it filled whole bays no ship could cross (g329; visual survey 2026-12-25)
        ragged = fbm(t.sx, t.sy, scale=210, seed=seed + 96, octaves=3)
        belt = 170 + 900 * fbm(t.sx, t.sy, scale=520, seed=seed + 97, octaves=2)
        out = distance_to(~t.sea) * CELL
        share = np.where(t.sea, (share + smoothstep(.03, .25, share) * (1 - smoothstep(.7, 1, share)) * 1.3 * ragged)
                         * (1 - smoothstep(.4, 1, (out + 160 * ragged) / np.clip(belt, 60, 420))), share)
    mask = smoothstep(.12, .4, share)
    pools = fbm(t.x, t.y, scale=rng.uniform(110, 170), seed=seed + 92, octaves=3)
    # Open meres in one stretch, reed beds with a few small pools in the next: one threshold drew the same fine lace
    # of islets over every marsh (MARSH_OPEN: how far the water's share swings)
    cut = .05 - MARSH_OPEN * fbm(t.sx, t.sy, scale=520, seed=seed + 94, octaves=2)
    target = np.where(pools > cut, L - 1.0 - 1.6 * smoothstep(cut, cut + .4, pools),
                      L + .8 + 2.5 * smoothstep(-.4, .05, cut - .05 - pools))
    sunk = t.z * (1 - mask) + np.maximum(target, L - FORD_DEPTH + .4) * mask
    if (mask > .05).any():
        # ...and its bank eases down: the ground sinks at most MARSH_BANK per unit in from the marsh's edge (it fell
        # 40 in 80 - a sheer bank round the marsh, T-8)
        sunk = np.maximum(sunk, t.z - MARSH_BANK * distance_to(mask <= .05) * CELL)
    t.z = sunk
    t.marsh = bool((mask > .5).any())


def _wedge_ponds(t, seed, rng, center, start_angle, n, per_wedge=1, small=False):
    """One small pond in every player's wedge, the same distance out and at
    the same angle from each base: water for every side, fairly."""
    return sum(_wedge_pond(t, seed + 31 * k, random.Random(seed + 500 + k), center, start_angle, n, small)
               for k in range(per_wedge))


def _wedge_pond(t, seed, rng, center, start_angle, n, small):
    """One pond in each wedge: a spot tried in wedge 0 and turned to the
    others, kept only if clear of every base in all of them."""
    ex, ey = t.extent
    radius = m(rng.uniform(70, 110) if small == 'tiny' else (rng.uniform(110, 190) if small else rng.uniform(170, 260)))
    for _ in range(60):              # find a spot clear of every base (same in every wedge)
        frac = rng.uniform(.12, .42)
        # Towards a side of the wedge: its middle is where the rivers run.
        off = rng.uniform(*rng.choice(((.12, .38), (.62, .88)))) * 2 * math.pi / n
        ok = True
        for i in range(n):
            a = start_angle + 2 * math.pi * i / n + off
            at = (center[0] + frac * min(ex, ey) * math.cos(a), center[1] + frac * min(ex, ey) * math.sin(a))
            if t.start_dist[t.cell(*at)] < (START_FLAT + 380 if small else START_BLEND) + radius or any(
                    math.dist(at, lk['center']) < lk['radius'] + radius + 150 for lk in t.lakes):
                ok = False
                break
            # ...and clear of the rivers: a pond on a stream's course would
            # put deep water across a stream that's meant to be waded.
            (rs, cs), dd = t.window(*at, radius * 1.25 + 90)
            if t.water_level is not None and (t.z[rs, cs][dd < radius * 1.25 + 90] < t.water_level).any():
                ok = False
                break
        if ok:
            break
    else:
        return 0
    varied = getattr(t, 'varied', False)
    # Varied: every share's pond the same kind of shape (so the same share of
    # it is wadeable shelf), drawn its own way.
    kind = _lake_kind(radius, random.Random(seed + 79)) if varied else None
    for i in range(n):
        a = start_angle + 2 * math.pi * i / n + off
        at = (center[0] + frac * min(ex, ey) * math.cos(a), center[1] + frac * min(ex, ey) * math.sin(a))
        # Varied: each share's pond its own shape, sized to the same area of water.
        _lake(t, seed, random.Random(seed + 77), at=at, radius=radius, central=False,
              turn=2 * math.pi * i / n, shape_rng=random.Random(seed + 78 + (13 * i if varied else 0)),
              area=math.pi * radius ** 2 * .8 if varied else None, kind=kind)
    frng = random.Random(seed + 4040)
    if t.rivers and small != 'tiny' and frng.random() < .5:
        # By chance a stream joins each pond to the river, the same way in
        # every wedge (turned copies, carved with folded noise).
        a0 = start_angle + off
        at0 = (center[0] + frac * min(ex, ey) * math.cos(a0), center[1] + frac * min(ex, ey) * math.sin(a0))
        near = min(((math.dist(at0, p), p) for rv in t.rivers if not rv.get('feeds_lake')
                    for p in resample(rv['line'], 40.0)), default=None)
        if near is not None and 150 < near[0] - radius < 1100:
            p = near[1]
            a = math.atan2(p[1] - at0[1], p[0] - at0[0])
            start = (at0[0] + math.cos(a) * radius * .7, at0[1] + math.sin(a) * radius * .7)
            # bends sized to the stream's own length (with the river's, a short link to a pond came out straight -
            # canals between the ponds, water eye review 2026-12-11)
            run = math.dist(start, p)
            line = _meander([start, ((start[0] + p[0]) / 2, (start[1] + p[1]) / 2), p],
                            amplitude=frng.uniform(80, 150), seed=seed + 4041,
                            wave=max(260.0, run * .7), ripple=max(90.0, run * .22), ease=min(300.0, run * .15))
            copies = []
            for i in range(n):
                turn = 2 * math.pi * i / n
                cos_, sin_ = math.cos(turn), math.sin(turn)
                copies.append([(center[0] + (x_ - center[0]) * cos_ - (y_ - center[1]) * sin_,
                                center[1] + (x_ - center[0]) * sin_ + (y_ - center[1]) * cos_) for x_, y_ in line])
            if all(t.start_dist[t.cell(*q)] >= 900 for ln in copies for q in resample(ln, 40.0)
                   if 0 <= q[0] < ex and 0 <= q[1] < ey):
                width_ = frng.uniform(60, 90)
                _carve_channel(t, copies, width_, FORD_DEPTH, seed + 4042, folded=True)
                for ln in copies:
                    t.rivers.append(dict(name=f'Stream{len(t.rivers) + 1}', kind='stream', line=ln, width=width_,
                                         feeds_lake=True))
    return 1


LAKE_SHAPES = ('round', 'long', 'lobed', 'twin', 'crescent', 'branched')
COMPACT_SHAPES = ('lobed', 'long', 'lobed', 'round')   # round rarest: a round pond reads as a crater
MIDDLING_SHAPES = ('twin', 'crescent')


def _lake_kind(radius, rng):
    """One lake shape for a lake of this size (see _lake_field)."""
    return rng.choice(LAKE_SHAPES if radius >= 300 else COMPACT_SHAPES + MIDDLING_SHAPES if radius >= 200
                      else COMPACT_SHAPES)


def _lake_field(t, px, py, radius, shape_rng, turn, shape_seed, kind=None):
    """Normalised distance from a lake's outline (<1 inside), in one of
    several shapes - a long mere, a lobed tarn, twin pools joined by a neck,
    a crescent, a branching flooded valley - with an irregular shoreline.
    Built in the lake's own rotated frame, so a lake mirrored into another
    wedge (turn) is the same lake turned."""
    drawn = shape_rng.choice(LAKE_SHAPES)
    if kind is None:
        # A pond is too small for narrow arms or a neck: they would be all
        # wadeable shelf. It takes one of the compact shapes.
        # A middling lake (200-300) may still be twin pools or a crescent: limited to lobed, long and round ovals,
        # lakes read as "the generic ponds" (owner 2026-12-11); only the branched arms want a big lake.
        kind = drawn if radius >= 300 or drawn in COMPACT_SHAPES or (radius >= 200 and drawn in MIDDLING_SHAPES) \
            else COMPACT_SHAPES[shape_rng.randrange(len(COMPACT_SHAPES))]
    theta = shape_rng.uniform(0, math.pi) + turn
    dx, dy = t.x - px, t.y - py
    u = dx * math.cos(theta) + dy * math.sin(theta)
    v = -dx * math.sin(theta) + dy * math.cos(theta)
    if kind == 'long':
        e = shape_rng.uniform(1.8, 2.6)
        # bowed a little and fuller at one end, as a mere lies along its valley: a bare ellipse read as stamped (eight
        # plain ovals round Harad's middle, dark-lands review 2026-12-11). Own dice: the lake's other draws keep.
        lr = random.Random(shape_seed + 17)
        half_len = radius * e ** .5
        un = np.clip(u / half_len, -1.5, 1.5)
        v2 = v - lr.uniform(-.3, .3) * half_len * (un * un - .35)
        fuller = 1 + lr.choice((-1, 1)) * lr.uniform(.12, .25) * un
        # ...and it wanders along its length and widens and narrows as it goes: bowed alone it was still a smooth
        # leaf, a dozen of them a stamped pattern (forest review 2026-12-11, chetwood_ffa6). The shore's own noise
        # below is too fine to show on so thin a lake.
        half_w = radius / e ** .5
        v2 = v2 - lr.uniform(.35, .6) * half_w * fbm(u, np.full_like(u, 3.1), scale=half_len * .55, seed=shape_seed + 19,
                                                     octaves=2)
        fuller = fuller * (1 + lr.uniform(.2, .32) * fbm(u, np.full_like(u, 7.3), scale=half_len * .4,
                                                         seed=shape_seed + 23, octaves=2))
        d = np.hypot(u / half_len, v2 * e ** .5 / (radius * fuller))
    elif kind == 'lobed':
        k = shape_rng.choice((2, 3, 4))
        amp, phase = shape_rng.uniform(.15, .28), shape_rng.uniform(0, math.tau)
        # Lobes of one size round the lake are a stamped flower (tools/natural.py: "equal scallops"):
        # they swell on one side and shrink on the other, with a ripple between (own dice, so the
        # lake's other draws stay as they were).
        lr = random.Random(shape_seed + 7)
        a_ = np.arctan2(v, u)
        unequal = 1 + lr.uniform(.35, .6) * np.cos(a_ + lr.uniform(0, math.tau))
        ripple = lr.uniform(.04, .08) * np.cos((k + 1) * a_ + lr.uniform(0, math.tau))
        # ...and the whole drawn out a little and fuller on one side: small even lobes on a circle still read as a
        # round pond (fresh open-lands set 2026-12-10, shire_1v1: a lobed tarn of 360 beside a hamlet).
        e_ = lr.uniform(1.15, 1.45)
        fuller = 1 + lr.uniform(.1, .2) * np.cos(a_ - lr.uniform(0, math.tau))
        d = np.hypot(u / e_ ** .5, v * e_ ** .5) / radius / ((1 + amp * np.cos(k * a_ + phase) * unequal + ripple) * fuller)
    elif kind == 'twin':
        off = radius * shape_rng.uniform(.55, .75)
        r2 = radius * shape_rng.uniform(.5, .66)
        # Each pool an uneven oval of its own, as 'round' (two plain circles on a neck read as a stamped figure
        # eight - open-lands review 2026-12-10, eriador_1v1); own dice, so the lake's other draws stay as they were.
        lr = random.Random(shape_seed + 11)

        def pool(cu, rad):
            e, lean = lr.uniform(1.15, 1.5), lr.uniform(0, math.pi)
            pu, pv = (u - cu) * math.cos(lean) + v * math.sin(lean), -(u - cu) * math.sin(lean) + v * math.cos(lean)
            a_ = np.arctan2(pv, pu)
            swell = 1 + .1 * np.sin(2 * a_ + lr.uniform(0, math.tau)) + .07 * np.sin(3 * a_ + lr.uniform(0, math.tau))
            return np.hypot(pu / e ** .5, pv * e ** .5) / (rad * swell)
        d1 = pool(-off, radius * .72)
        d2 = pool(off, r2)
        neck = np.hypot(u / (off * 1.1), v / (radius * .22))
        d = np.minimum(np.minimum(d1, d2), neck)
    elif kind == 'crescent':
        off = radius * shape_rng.uniform(.45, .65)
        r2 = radius * shape_rng.uniform(.7, .85)
        # The lake and the bite out of it uneven ovals, not circles (a C of two plain arcs read as stamped - fresh
        # open-lands set 2026-12-10, gondor_2v2v2_geo90); own dice, so the lake's other draws stay as they were.
        lr = random.Random(shape_seed + 13)

        def oval(cu, rad):
            e, lean = lr.uniform(1.1, 1.35), lr.uniform(0, math.pi)
            pu, pv = (u - cu) * math.cos(lean) + v * math.sin(lean), -(u - cu) * math.sin(lean) + v * math.cos(lean)
            a_ = np.arctan2(pv, pu)
            swell = 1 + .09 * np.sin(2 * a_ + lr.uniform(0, math.tau)) + .07 * np.sin(3 * a_ + lr.uniform(0, math.tau))
            return np.hypot(pu / e ** .5, pv * e ** .5) / (rad * swell)
        d = np.maximum(oval(0.0, radius), 2 - oval(off, r2))
    elif kind == 'branched':
        d = np.hypot(u, v) / (radius * .7)
        for _ in range(shape_rng.randint(2, 3)):
            a = shape_rng.uniform(0, math.tau)
            length = radius * shape_rng.uniform(1.0, 1.6)
            along = u * math.cos(a) + v * math.sin(a)
            across = -u * math.sin(a) + v * math.cos(a)
            arm = np.hypot(np.maximum(0, along - length) + np.maximum(0, -along), across / .35) / (radius * .3)
            arm = np.where((along > 0) & (along < length), np.abs(across) / (radius * .22 * (1 - .6 * along / length)), arm)
            d = np.minimum(d, arm)
    else:
        # 'round': no real lake is a circle - a little oval, its outline
        # swelling and narrowing in a slow, uneven wave (tools/natural.py
        # flagged plain circles as stamped).
        e = shape_rng.uniform(1.12, 1.4)
        a_ = np.arctan2(v, u)
        swell = 1 + .09 * np.sin(2 * a_ + shape_rng.uniform(0, math.tau)) + .06 * np.sin(3 * a_ + shape_rng.uniform(0, math.tau))
        # ...and lopsided: fuller on one side, a shallow bay or flattened bank on another (a pond in a hamlet's
        # field still read as a drawn circle - fresh open-lands set 2026-12-10, shire_1v1); own dice, so the lake's
        # other draws stay as they were.
        lr = random.Random(shape_seed + 17)
        e *= lr.uniform(1.0, 1.25)
        swell = swell * (1 + lr.uniform(.12, .22) * np.cos(a_ + lr.uniform(0, math.tau))) - lr.uniform(.06, .12) * np.exp(
            -((np.angle(np.exp(1j * (a_ - lr.uniform(0, math.tau))))) / .5) ** 2)
        d = np.hypot(u / e ** .5, v * e ** .5) / (radius * swell)
    # A small pond gets a more broken shore than a big lake (relative to its size).
    # (A round one most of all: three of them close by were drawn circles still - g3008, visual survey 2026-12-25.)
    detail = 1 + ((.45 if kind == 'round' else .18) if radius < 300 else .1) * fbm(u, v, scale=max(120.0, radius * .55), seed=shape_seed, octaves=3)
    return d / detail, kind


def _lake(t, seed, rng, at=None, radius=None, avoid=None, central=None, turn=0.0, shape_rng=None, sym=0, area=None,
          kind=None):
    """One lake: in a basin's centre (`at`), else in low ground well away
    from the bases. Its shape is drawn from _lake_field; a shallow shelf,
    a deep middle, and on bigger lakes sometimes an island or two.
    sym=n: a lake in the middle of an n-player mirrored map, shaped with
    n-fold symmetry (_sym_lake) so it sits the same way towards every base."""
    if sym > 1 and at is not None:
        return _sym_lake(t, seed, rng, at, radius or m(rng.uniform(260, 420)), sym,
                         central=True if central is None else central)
    h, w = t.z.shape
    best = None
    if at is not None:
        r, c = t.cell(*at)
        best = (0, r, c)
    radius = radius or m(rng.uniform(260, 420))
    # On a sea map the lowest ground is the sea: a lake there is lost in it.
    sea = getattr(t, 'sea', None)
    sea_dist = distance_to(sea) * CELL if at is None and sea is not None and sea.any() else None
    # Low ground with room for the whole lake clear of every base's level
    # ground. A big lake that finds no such room shrinks and looks again,
    # rather than silently not being made.
    for attempt in range(0 if at is not None else 5):
        need = max(m(1900.0), radius + START_BLEND * .95) if attempt == 0 else radius + START_BLEND * .95
        for _ in range(500):
            r, c = rng.randrange(t.border + 40, h - t.border - 40), rng.randrange(t.border + 40, w - t.border - 40)
            if t.start_dist[r, c] < need:
                continue
            if sea_dist is not None and sea_dist[r, c] < radius + 350:
                continue
            # Not on top of a lake already made (the lowest ground draws them all).
            if any(math.hypot(t.x[r, c] - lk['center'][0], t.y[r, c] - lk['center'][1]) < radius + lk['radius'] + 250
                   for lk in t.lakes):
                continue
            if avoid is not None and attempt < 2 and \
                    math.hypot(t.x[r, c] - avoid[0], t.y[r, c] - avoid[1]) < .16 * min(t.extent):
                continue
            score = -t.z[r, c] + rng.uniform(0, 25)
            if best is None or score > best[0]:
                best = (score, r, c)
        if best is not None:
            break
        radius *= .82
    if best is None:
        return
    _, r, c = best
    px, py = float(t.x[r, c]), float(t.y[r, c])
    shape_rng = shape_rng or random.Random(rng.randrange(1 << 30))
    shape_seed = shape_rng.randrange(1 << 20)
    L = t.water_level
    shape_state = shape_rng.getstate()
    d, kind = _lake_field(t, px, py, radius, shape_rng, turn, shape_seed, kind)
    if area:
        # The same area of water whatever the shape (fair across shares).
        got = float((d < 1).sum()) * CELL * CELL
        if got > 0:
            radius = radius * math.sqrt(area / got)
            shape_rng.setstate(shape_state)
            d, kind = _lake_field(t, px, py, radius, shape_rng, turn, shape_seed, kind)
    depth = (13 if radius < 450 else 18) * shape_rng.uniform(.85, 1.3)
    # The walkable shelf is narrow on any lake: in proportion on a pond, so
    # even a small one is deep water except at its very edge.
    bed = _bed(L, np.clip(1 - d, 0, 1) * radius, depth, shelf=min(30.0, radius * .12), drop=min(70.0, radius * .18))
    # The bank's slope changes round the shore: one steady cone cut into a
    # slope leaves a perfectly circular crest - a crater rim.
    steep = shape_rng.uniform(.15, .3) * (1 + .55 * fbm(t.x, t.y, scale=max(90.0, radius * .45), seed=shape_seed + 7,
                                                       octaves=2))
    bank = L + 1.0 + np.maximum(d - 1, 0) * radius * np.clip(steep, .05, .5)
    carved = np.minimum(t.z, np.where(d < 1, bed, bank))
    carved = np.where(t.start_dist < START_FLAT + 300, t.z, carved)   # never into a base's yard, whatever the lake's shape
    reach = 1 - smoothstep(500, 900, np.maximum(d - 1, 0) * radius)     # the shore's slope stays local
    t.z = t.z + (carved - t.z) * reach
    if radius >= 300 and kind in ('round', 'lobed', 'long') and shape_rng.random() < .45:
        for _ in range(shape_rng.randint(1, 2)):
            a, f = shape_rng.uniform(0, math.tau) + turn, shape_rng.uniform(.15, .45)
            ix, iy = px + math.cos(a) * radius * f, py + math.sin(a) * radius * f
            ir = shape_rng.uniform(45, 90)
            isle = 1 - smoothstep(ir * .6, ir, np.hypot(t.x - ix, t.y - iy))
            t.z = np.where(isle > 0, np.maximum(t.z, (L + 3.0) * isle + t.z * (1 - isle)), t.z)
    t.lakes.append(dict(center=(px, py), radius=radius, shape=kind,
                        central=(at is not None) if central is None else central))


def _flood_lake(t, seed, rng, area, at=None, keep_from_bases=1300.0, central=False, name='lake'):
    """A lake the way real ones form: water filling a hollow up to where it
    would spill. From a low point (or `at`), the next-lowest neighbouring
    ground is flooded, cell by cell, until the lake covers `area` - so the
    shore follows the land's own contours, with drowned side-valleys, coves,
    headlands and islands of high ground, never a drawn circle. The filled
    ground is then deepened (a narrow wadeable shelf, deep beyond) and the
    banks eased down to the water. Bases' ground, the mountain frame and
    the map edge are never flooded. Returns the lake's dict, or None."""
    stride = 2
    L = t.water_level
    zc = gaussian(t.z, 2)[::stride, ::stride]
    h, w = zc.shape
    # The bases' keep-out, bent by noise (folded on a fair map): a plain
    # distance traces circular arcs into the lake's shore round every base.
    sd = (t.start_dist + 220 * fbm(t.sx, t.sy, scale=520, seed=seed + 4492, octaves=3))[::stride, ::stride]
    edge = np.minimum(np.minimum(t.x, t.width * CELL - t.x), np.minimum(t.y, t.height * CELL - t.y))
    # ...and the map's edge's: a lake that found the valley along the rim got a bank as straight as a canal's (g2711,
    # visual survey 2026-12-25)
    edge = (edge - 900 * np.clip(fbm(t.sx, t.sy, scale=480, seed=seed + 4493, octaves=3) + .2, 0, .45))[::stride, ::stride]
    # Hard limits a little inside the bases' keep-out, and a soft one beyond:
    # water grows ever more reluctant towards a base, so the shore doesn't
    # trace the keep-out circles (a lake pinched into a four-pointed star).
    banned = (sd < keep_from_bases - 200) | (edge < 350)
    shy = 70 * (1 - smoothstep(keep_from_bases - 200, keep_from_bases + 700, sd)) +         55 * (1 - smoothstep(350, 1100, edge))
    frame = getattr(t, 'frame', None)
    if frame is not None:
        banned |= frame[::stride, ::stride] > .02
    if at is not None:
        r0, c0 = t.cell(*at)
        r0, c0 = min(r0 // stride, h - 1), min(c0 // stride, w - 1)
    else:
        # The lowest open hollow, with a little chance in it.
        # The lowest open hollow, away from the rim valleys along the map's
        # edges, with a little chance in it.
        noise = np.random.default_rng(seed).uniform(0, 8, zc.shape)
        rim = 45 * (1 - smoothstep(700, 1600, edge))
        score = np.where(banned, np.inf, zc + noise + rim)
        r0, c0 = np.unravel_index(int(np.argmin(score)), score.shape)
    if banned[r0, c0]:
        return None
    cells = int(area / (CELL * stride) ** 2)
    lake = np.zeros(zc.shape, bool)
    seen = np.zeros(zc.shape, bool)
    # Water takes the lowest ground next to it first; a slight pull towards
    # where it started keeps a great lake a lake, not a long flooded valley.
    yy, xx = np.indices(zc.shape)
    # Small rises the relief map doesn't show still shape a real shoreline:
    # without them, flat ground gives a lake the geometry of whatever limits
    # it (a diamond between 4 bases, a hexagon between 6). Mirror-folded, so a
    # fair map's lake stays fair.
    rises = 38 * fbm(t.sx, t.sy, scale=420, seed=seed + 4490, octaves=3)[::stride, ::stride]
    pull = np.hypot(yy - r0, xx - c0) * (CELL * stride) * .03 + shy + rises
    heap = [(float(zc[r0, c0]), r0, c0)]
    seen[r0, c0] = True
    count = 0
    while heap and count < cells:
        _, r, c = heapq.heappop(heap)
        lake[r, c] = True
        count += 1
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and not seen[rr, cc] and not banned[rr, cc]:
                seen[rr, cc] = True
                heapq.heappush(heap, (float(zc[rr, cc] + pull[rr, cc]), rr, cc))
    if count < cells * .35:
        return None
    # Back to full resolution, the shoreline softened a little.
    full = np.repeat(np.repeat(lake, stride, axis=0), stride, axis=1)[:t.z.shape[0], :t.z.shape[1]]
    pad = (t.z.shape[0] - full.shape[0], t.z.shape[1] - full.shape[1])
    if pad[0] > 0 or pad[1] > 0:
        full = np.pad(full, ((0, max(pad[0], 0)), (0, max(pad[1], 0))))
    full = gaussian(full.astype(float), 2.5) > .5
    # Coves and spits along it: on even ground the shore still ran in ruler-straight sides from corner to corner
    # (g1554, a cut gem of a lake - visual survey 2026-12-26). Folded like the rises, so a fair map's lake stays fair.
    if full.any():
        fray = 200 * fbm(t.sx, t.sy, scale=330, seed=seed + 4494, octaves=2) + 90 * fbm(t.sx, t.sy, scale=140, seed=seed + 4495, octaves=2)
        frayed = gaussian(((distance_to(full) - distance_to(~full)) * CELL < fray).astype(float), 2.5) > .5
        full = frayed & (t.start_dist > keep_from_bases - 300) & ((frame < .02) if frame is not None else True)
    from companion.generation.fastflood import flood
    full = flood(full, [(r0 * stride, c0 * stride)]) if full[r0 * stride, c0 * stride] else full
    if not full.any():
        return None
    inward = distance_to(~full) * CELL
    outward = distance_to(full) * CELL
    depth = rng.uniform(14, 22)
    bed = _bed(L, inward, depth, shelf=24.0, drop=60.0)
    bank = L + 1.0 + outward * rng.uniform(.16, .26)
    carved = np.minimum(t.z, np.where(full, bed, bank))
    reach = 1 - smoothstep(450, 800, outward)
    t.z = np.where(full, carved, t.z + (carved - t.z) * reach)
    ys, xs = np.nonzero(full)
    deepest = int(np.argmax(inward[ys, xs]))
    cx, cy = float(t.x[ys[deepest], xs[deepest]]), float(t.y[ys[deepest], xs[deepest]])
    spread = float(np.max(np.hypot(t.x[ys, xs] - cx, t.y[ys, xs] - cy)))
    lake_dict = dict(center=(cx, cy), radius=spread, scan_from=0.0, shape='flooded ' + name, central=central,
                     mask=full, area=float(full.sum()) * CELL * CELL)
    t.lakes.append(lake_dict)
    return lake_dict


def _sym_lake(t, seed, rng, at, radius, n, central=True, great=False):
    """A central lake with n-fold symmetry: a round or lobed outline (one
    lobe per base, or one between each pair) with a shoreline roughened by
    the mirror-folded noise, and sometimes a ring of n islets."""
    px, py = at
    L = t.water_level
    shape_rng = random.Random(seed + 4410)
    dx, dy = t.x - px, t.y - py
    ang = np.arctan2(dy, dx)
    # The layout's own angle (first base, or the first team's middle).
    start_a = getattr(t, 'start_angle', None)
    if start_a is None:
        start_a = math.atan2(t.starts[0][1] - py, t.starts[0][0] - px)
    kind = shape_rng.choice(['round', 'lobed', 'lobed', 'star'])
    if great:
        kind = 'great'
        # Bays out between the bases, the shore pulled back facing each one.
        outline = 1 + .28 * np.cos(n * (ang - start_a) + math.pi)
    elif kind == 'round':
        outline = 1.0
    else:
        amp = shape_rng.uniform(.12, .22) if kind == 'lobed' else shape_rng.uniform(.25, .38)
        # Lobes towards the bases (bays they can reach) or between them.
        phase = 0.0 if shape_rng.random() < .5 else math.pi
        outline = 1 + amp * np.cos(n * (ang - start_a) + phase)
    # Bays and points in its shore, the same in every share. (At a tenth of this a centre lake was a smooth capsule or
    # disc, as if drawn: survey, 2026-12-24.)
    detail = np.clip(1 + .42 * fbm(t.sx, t.sy, scale=max(150.0, radius * .6), seed=seed + 4411, octaves=3)
                     + .14 * fbm(t.sx, t.sy, scale=max(70.0, radius * .2), seed=seed + 4415, octaves=2), .68, 1.3)
    d = np.hypot(dx, dy) / (radius * outline * detail)
    if not central and not great:
        # A lake in an extra hollow (landforms.extras) takes the varied shapes of the land's own lakes - a long mere,
        # lobed, twin pools, a crescent - turned with its copy on a fair map: a round pond in a round hollow read as
        # stamped (dale_2v2, north review 2026-12-11). Own dice, the same for every copy.
        d, kind = _lake_field(t, px, py, radius, random.Random(seed + 4412), start_a, seed + 4413)
        kind = f'extra {kind}'
    depth = (13 if radius < 450 else 18) * shape_rng.uniform(.85, 1.3)
    # The walkable shelf is narrow on any lake: in proportion on a pond, so
    # even a small one is deep water except at its very edge.
    bed = _bed(L, np.clip(1 - d, 0, 1) * radius, depth, shelf=min(30.0, radius * .12), drop=min(70.0, radius * .18))
    bank = L + 1.0 + np.maximum(d - 1, 0) * radius * shape_rng.uniform(.15, .3)
    carved = np.minimum(t.z, np.where(d < 1, bed, bank))
    carved = np.where(t.start_dist < START_FLAT + 300, t.z, carved)   # never into a base's yard, whatever the lake's shape
    reach = 1 - smoothstep(500, 900, np.maximum(d - 1, 0) * radius)     # the shore's slope stays local
    t.z = t.z + (carved - t.z) * reach
    if radius >= 300 and shape_rng.random() < .4:
        f, ir = shape_rng.uniform(.4, .6), shape_rng.uniform(40, 70)
        off = shape_rng.uniform(0, 2 * math.pi / n)
        for i in range(n):
            a = start_a + off + 2 * math.pi * i / n
            ix, iy = px + math.cos(a) * radius * f, py + math.sin(a) * radius * f
            isle = 1 - smoothstep(ir * .6, ir, np.hypot(t.x - ix, t.y - iy))
            t.z = np.where(isle > 0, np.maximum(t.z, (L + 3.0) * isle + t.z * (1 - isle)), t.z)
    t.lakes.append(dict(center=(px, py), radius=radius, shape=f'{kind} ({n}-fold)', central=central))


def _moat(t, seed, rng, center, foot):
    """A ring of water round the central hill or plateau, making it an
    island in a great lake, with a causeway facing every base. The ring
    keeps clear of the bases' level ground. Returns its outer radius, or
    None if it doesn't fit."""
    cx, cy = center
    L = t.water_level
    reach = min(math.dist(s, center) for s in t.starts)
    outer = min(foot * 1.02, reach - START_BLEND * .9)
    width_ = float(np.clip(foot * rng.uniform(.28, .38), 170, 340))
    inner = outer - width_
    if inner < foot * .45 or width_ < 150:
        return None
    r = np.hypot(t.x - cx, t.y - cy)
    mid, half = (inner + outer) / 2, width_ / 2
    # (its line wanders and its width swells and narrows: at a seventh of this it was drawn with compasses, g29, 2026-12-26)
    wob = np.clip(1 + .5 * fbm(t.sx, t.sy, scale=max(300.0, mid * .7), seed=seed + 4420, octaves=2), .88, 1.1)
    swell = np.clip(1 + 1.1 * fbm(t.sx, t.sy, scale=max(260.0, mid * .5), seed=seed + 4422, octaves=2), .72, 1.45)
    d = np.abs(r - mid * wob) / (half * swell)
    depth = rng.uniform(11, 16)
    bed = _bed(L, np.clip(1 - d, 0, 1) * half, depth, shelf=24.0, drop=min(55.0, half * .45))
    bank = L + 1.0 + np.maximum(d - 1, 0) * half * .35
    carved = np.minimum(t.z, np.where(d < 1, bed, bank))
    carved = np.where(t.start_dist < START_FLAT + 300, t.z, carved)   # never into a base's yard, whatever the lake's shape
    reach = 1 - smoothstep(500, 900, np.maximum(d - 1, 0) * half)
    carved = t.z + (carved - t.z) * reach
    # A causeway towards each base, so every army can reach the island.
    ang = np.arctan2(t.y - cy, t.x - cx)
    arc = np.full(t.z.shape, 1e9)
    for px, py in t.starts:
        a = math.atan2(py - cy, px - cx)
        arc = np.minimum(arc, np.abs(np.angle(np.exp(1j * (ang - a)))) * r)
    # ...its sides wander, and it widens to each shore: cut straight across, every reach of the ring ended square, a
    # row of tiled basins (g1625, visual survey 2026-12-26). Never narrower than it was.
    ragged = fbm(t.sx, t.sy, scale=130, seed=seed + 4425, octaves=2)
    arc = arc - 70 * np.clip(d, 0, 1.2) ** 2 - 45 * np.clip(ragged, 0, 1)
    road = 1 - smoothstep(70, 150, arc)
    causeway = np.maximum(carved, L + 2.5)
    t.z = np.where(d < 1.6, carved * (1 - road) + causeway * road, carved)
    t.lakes.append(dict(center=(cx, cy), radius=outer, scan_from=mid, shape='moat', central=False, moat=True))
    return mid + half * .55          # (the rivers run in to here: the shore lies further in at some places than others)


def _radial_rivers(t, eco, count, center, seed, rng, braided=False, inner_min=0.0, mid_water=False, streams=False,
                   n=None, start_angle=None, deep=False):
    """Rivers on a mirrored (fair) map. A river routed edge to edge can't be
    the same for every player, so instead the same channel, rotated, runs
    down every gap between the bases:
      through  from the map edge into the middle, meeting in a confluence
               pool (or the lake or moat there; a 1v1 gets one river
               straight across)
      spring   from the edge to a spring-fed tarn partway in
      star     when the bases are too crowded for a channel to pass between
               them: arms out from a central pool, ending in tarns
      outer    likewise: arms in from the edge, ending in tarns short of
               the bases
    inner_min keeps the arms off a central hill. Every base gets the same
    water on the same sides."""
    if count <= 0:
        return False
    # n shares (one per player, or per team), laid out from start_angle: the
    # arms follow the regular layout even when the bases are scattered, and
    # only go ahead if every base keeps its distance from them (else False,
    # and the caller routes ordinary rivers).
    n = n or len(t.starts)
    ex, ey = t.extent
    R = float(np.mean([math.dist(s, center) for s in t.starts]))
    if start_angle is None:
        gaps = sorted(_gap_angles(t.starts, center))
    else:
        gaps = [start_angle + math.pi / n + 2 * math.pi * k / n for k in range(n)]
    # Crowded maps default to streams (a deep river needs room between the
    # bases) - unless deep rivers were asked for: then they go where there
    # is room (star or outer arms).
    stream = streams or (n >= 6 and not deep) or (not deep and rng.random() < eco.numbers.get('stream_bias', 0.0))
    kind = 'braided' if braided else ('stream' if stream else 'river')
    width_ = dict(stream=rng.uniform(70, 110), river=rng.uniform(150, 220), braided=rng.uniform(240, 320))[kind]
    clear = RADIAL_CLEAR[kind]
    # Along a gap's bisector the nearest base is closest at R*cos(pi/n),
    # R*sin(pi/n) away; where that is short of `clear`, a stretch is closed.
    s_, c_ = math.sin(math.pi / n), math.cos(math.pi / n)
    edge = min(math.dist(center, _edge_point(g, center, t)) for g in gaps)
    if getattr(t, 'frame', None) is not None:
        # Inside a mountain frame the rivers come down out of the mountains:
        # a channel carved on through them would open a pass into one corner.
        edge = min(edge, min(ex, ey) / 2 * .97 - 160)
    if clear <= R * s_:
        blocked = None
    else:
        k_ = math.sqrt(clear ** 2 - (R * s_) ** 2)
        blocked = (R * c_ - k_, R * c_ + k_)
    joined = n == 2 and not mid_water and not inner_min       # one river straight across a 1v1
    pool = 0.0 if mid_water else max(width_ * 1.1 + 90, 200)
    lo = max(inner_min, pool * .7)
    pinch = R * c_                       # where an arm passes closest to the bases
    styles = {}
    if blocked is None:
        if not (inner_min and not mid_water):     # never into the side of a central hill
            styles['through'] = .4
        styles['spring'] = .25
        styles['outer'] = .15
        if not inner_min:
            styles['star'] = .2
    else:
        if blocked[0] - lo > 450 and not inner_min:
            styles['star'] = .45
        if edge - blocked[1] > 650:
            styles['outer'] = .55
    if not styles:
        return False
    style = rng.choices(list(styles), weights=list(styles.values()))[0]
    # With 6 or 8 players a channel down every gap makes the same many-armed
    # star every time: half the time use every other gap instead - each pair
    # of neighbours shares one channel.
    every = 2 if n >= 6 and n % 2 == 0 and style != 'through' and rng.random() < .5 else 1
    joined = joined and style == 'through'
    beyond = 0.0 if getattr(t, 'frame', None) is not None else 200.0
    if style == 'through':
        r_in, r_out = lo, edge + beyond
    elif style == 'spring':
        r_in, r_out = max(lo + (250 if inner_min else 0), min(ex, ey) * rng.uniform(.15, .24)), edge + beyond
    elif style == 'star':
        r_in = lo
        r_out = blocked[0] - 60 if blocked else pinch * rng.uniform(.6, .85)
    else:
        r_in = (blocked[1] + 80) if blocked else pinch + rng.uniform(150, 450)
        r_out = edge + beyond
    if r_out - r_in < 400:
        return False

    # One arm along each gap's bisector, offset sideways by the same meander
    # (and, sometimes, a pinwheel swirl) in every copy. The sideways offset is
    # held within the room there is at each distance from the middle, so
    # arms wind freely out in the open and straighten only where they pass
    # between two bases.
    rho = np.arange(r_in, r_out, 40.0)
    if joined:
        rho = np.arange(0.0, r_out, 40.0)
    ease = min(400.0, .3 * (r_out - r_in))      # (a short arm eased in over 400 at both ends never got to bend)
    ends = np.minimum(1, (r_out - rho) / ease)
    if not joined:
        ends = ends * np.minimum(1, (rho - r_in) / ease)
    else:
        ends = ends * np.minimum(1, rho / 400.0)          # both halves meet in the middle
    wiggle = gradient_noise(rho, np.full_like(rho, .37), 900.0, seed + 4430)
    wiggle = wiggle + .35 * gradient_noise(rho, np.full_like(rho, 2.71), 260.0, seed + 4431)
    amp = (1.1 * width_ + 150) * rng.uniform(.8, 1.4)
    # (a channel shared by two neighbours bent only .4 as much, to be the same for both, and
    # ran nearly straight. Mirror is equal play, not identical copies, and `room` keeps every arm off the bases.)
    curl = 0.0 if rng.random() < .5 or every == 2 else rng.choice((-1, 1)) * rng.uniform(.3, .6)
    swirl = rho * np.tan(curl * (1 - smoothstep(0, pinch * .9, rho)))
    # Always a little room to bend: an arm just fitting between two bases had none along its whole length and ran ruler
    # straight (g1287's three streams, 2026-12-26). Still 870 or more from a base; building ground ends at about 500.
    slack = 130.0 if kind == 'stream' else 80.0
    room = np.maximum(np.sqrt(rho ** 2 + R ** 2 - 2 * rho * R * c_) - clear - 50, slack)
    starts = np.asarray(t.starts, float)

    varied = getattr(t, 'varied', False)
    own = [gradient_noise(rho, np.full_like(rho, .37), 900.0, seed + 4430 + 7 * i)
           + .35 * gradient_noise(rho, np.full_like(rho, 2.71), 260.0, seed + 4431 + 7 * i)
           for i in range(len(gaps[::every]))]

    def arms(scale):
        lim = np.maximum(room, 1.0)
        out = []
        for i, g in enumerate(gaps[::every]):
            # Varied: each arm winds its own way, within the same room.
            want = (amp * (own[i] if varied else wiggle) + swirl) * ends * scale
            off = lim * np.tanh(want / lim)
            px = center[0] + rho * math.cos(g) - off * math.sin(g)
            py = center[1] + rho * math.sin(g) + off * math.cos(g)
            out.append(np.stack([px, py], axis=1))
        return out

    scale = 1.0
    for _ in range(8):
        lines = arms(scale)
        near = min(float(np.min(np.hypot(ln[:, None, 0] - starts[None, :, 0], ln[:, None, 1] - starts[None, :, 1])))
                   for ln in lines)
        if near >= clear - 40 - slack:
            break
        scale *= .6
    else:
        return False
    lines = [[(float(px), float(py)) for px, py in ln] for ln in lines]
    if joined:
        lines = [lines[0][::-1] + lines[1]]
    if kind == 'braided':
        for k in range(rng.randint(3, 4)):
            strands = [_meander(ln, amplitude=width_ * rng.uniform(.3, .5), seed=seed + 4440 + k) for ln in lines]
            _carve_channel(t, strands, width_ * rng.uniform(.25, .4), FORD_DEPTH, seed + 4450 + k, folded=True)
    else:
        depth = FORD_DEPTH if kind == 'stream' else rng.uniform(18, 26)
        _carve_channel(t, lines, width_, depth, seed + 4460, folded=True)
    for i, ln in enumerate(lines):
        t.rivers.append(dict(name=f'{"Stream" if kind == "stream" else "River"}{i + 1}', kind=kind, line=ln,
                             width=width_, layout=style))

    # Where the arms end: a confluence pool in the middle, else a tarn each.
    if joined:
        return True
    if style in ('through', 'star') and pool > 0:
        _sym_lake(t, seed + 4470, rng, center, pool, n, central=True)
    if style in ('spring', 'outer'):
        tarns = [ln[0] for ln in lines]
    elif style == 'star':
        tarns = [ln[-1] for ln in lines]
    else:
        tarns = []
    tarn = max(width_ * .9 + 40, 130)
    shape_seed = random.Random(seed + 4480).randrange(1 << 20)
    varied = getattr(t, 'varied', False)
    tarn_kind = _lake_kind(tarn, random.Random(seed + 4483)) if varied else None
    for i, end in enumerate(tarns):
        _lake(t, seed + 4481, random.Random(seed + 4482), at=end, radius=tarn, central=False,
              turn=2 * math.pi * i * every / n, shape_rng=random.Random(shape_seed + (17 * i if varied else 0)),
              area=math.pi * tarn ** 2 * .8 if varied else None, kind=tarn_kind)
        t.lakes[-1]['tarn'] = True          # a stream's spring or end pool, not a lake in its own right
    return True


def _wind(t, line, seed):
    """A road bent by a gentle meander (as old roads wander round every rise),
    kept only if the bend crosses no more deep water or steep ground than
    the route as found (which may itself cross a river - fords come later).
    Ends stay put: they meet bases and other roads."""
    if len(line) < 4:
        return line
    bent = _meander(line, amplitude=m(random.Random(seed).uniform(110, 190)), seed=seed)
    bent = [line[0]] + bent[1:-1] + [line[-1]]

    def trouble(pts):
        bad = 0
        for px, py in resample(pts, 20.0):
            r, c = t.cell(px, py)
            bad += t.slope[r, c] > .7 or (t.water_level is not None and t.z[r, c] < t.water_level - DEEP_WATER)
        return bad
    return bent if trouble(bent) <= trouble(line) + 1 else line


def _corridors(t, center, seed):
    """Graded travel routes between neighbouring starts and to the centre."""
    zc = _coarse(t, t.z)
    dy, dx = np.gradient(zc, CELL * STRIDE)
    slope = np.hypot(dx, dy)
    # Old roads wander: they bend round rises and soft ground rather than run
    # ruler-straight, so the cost carries a broad meander field as well as slope.
    fair = getattr(t, 'fair', False) and len(t.starts) > 1
    nx, ny = (t.sx, t.sy) if fair else (t.x, t.y)
    wander = _coarse(t, fbm(nx, ny, scale=900, seed=seed + 81, octaves=3))
    # ...and a finer one, so a road also bends round the smaller rises rather
    # than running ruler-straight across open country (measured: spokes were
    # only 3-8% longer than a straight line).
    bends = _coarse(t, fbm(nx, ny, scale=380, seed=seed + 84, octaves=2))
    cost = 1 + 12 * slope + 6.0 * (wander + 1) ** 2 + 2.5 * (bends + 1) ** 2 + 60 * (slope > .7)
    # Lake water (not rivers, not a moat with its causeways): roads go round
    # it, and never get a ford raised across it - a ford there is a shallow
    # causeway through the middle of the lake, and the lake stops reading as one.
    lake_water = np.zeros(t.z.shape, bool)
    lake_inner = np.zeros(t.z.shape, bool)          # a lake's interior: never forded, even by the last-resort ford
    if t.water_level is not None:
        for lake in t.lakes:
            if lake.get('moat'):
                continue
            if lake.get('mask') is not None:
                lake_water |= lake['mask']
                lake_inner |= distance_to(~lake['mask']) * CELL > 70
                continue
            lx, ly = lake['center']
            dl = np.hypot(t.x - lx, t.y - ly)
            lake_water |= dl < lake['radius'] * 1.6
            lake_inner |= dl < max(lake['radius'] * .75, lake['radius'] - 70)
        # ...an interior is open water well out from every shore: the circle above also took in a stream's narrow mouth
        # where it left a pond, and the one road that way crossed it unforded (knobs wm-streams-8p, 2026-12-16)
        lake_inner &= distance_to(~t.water) * CELL > 70
        if getattr(t, 'sea', None) is not None:
            lake_water |= t.sea
        lake_water &= t.water
        # (lake water far dearer than a deep river: a road crossed a lake on a river, where no ford is laid - knobs wm-rivers-8p)
        cost += 4 * _coarse(t, t.water) + 70 * _coarse(t, t.deep) + 4000 * _coarse(t, lake_water)
    rock = getattr(t, 'rock_lift', None)
    if rock is not None:
        # Round the rock where there's a way round; through it (a cut pass) where not.
        cost += 250 * _coarse(t, getattr(t, 'rock').astype(float))
        if getattr(t, 'hard', None) is not None:
            # A pocket's wall: only through its passes - a road through the wall
            # isn't cut (it's hard), so it would leave a river on the real way
            # out without its ford.
            cost += 1e6 * _coarse(t, t.hard.astype(float))
    # Keep routes off the very edge of the map.
    edge = _coarse(t, np.minimum(np.minimum(t.x, t.width * CELL - t.x), np.minimum(t.y, t.height * CELL - t.y)))
    if fair:            # the same for every wedge: measured from a circle, not the square's sides
        edge = _coarse(t, min(t.extent) / 2 - np.hypot(t.x - center[0], t.y - center[1]))
    cost += 30 * (1 - smoothstep(150, 600, edge))

    order = sorted(range(len(t.starts)), key=lambda i: math.atan2(t.starts[i][1] - center[1], t.starts[i][0] - center[0]))
    pairs = []
    style = random.Random(seed + 85).choices(['hub', 'ring', 'star'], weights=[.45, .3, .25])[0]
    if len(order) <= 2:
        style = 'hub'
    if len(order) > 2 and style != 'star':
        pairs += [(t.starts[a], t.starts[b]) for a, b in zip(order, order[1:] + order[:1])]
    elif len(order) == 2:
        pairs.append((t.starts[order[0]], t.starts[order[1]]))
    def landfall(s):
        """Where a road from base `s` to the middle should end: the middle,
        or - if water lies there (a central lake, a moat, a pool) - the first
        dry ground 120 short of the shore, walking back towards the base."""
        if t.water_level is None or t.z[t.cell(*center)] >= t.water_level + .5:
            return center
        d = math.dist(s, center) or 1.0
        ux, uy = (s[0] - center[0]) / d, (s[1] - center[1]) / d
        step = 0.0
        while step < d - 400:
            step += 20.0
            px, py = center[0] + ux * step, center[1] + uy * step
            if t.z[t.cell(px, py)] >= t.water_level + .5:
                dry = step + 120
                return center[0] + ux * dry, center[1] + uy * dry
        return center
    if getattr(t, 'links', None):
        # A free-for-all layout (layouts.py): roads join the neighbours it leaves open - never across a barrier it
        # put between two others - and no spokes to a middle a barrier may hold.
        pairs = [(t.starts[a], t.starts[b]) for a, b in t.links]
        style = 'ring'
    spokes = [(s, landfall(s)) for s in (t.starts if style != 'ring' else [])]
    if any(b != center for _, b in spokes):
        # The middle is water (a confluence pool, a lake): a spoke would stop
        # at its shore - a road to nowhere - so there are none. Neighbour
        # roads join the bases instead, round the water and across the rivers
        # that meet there, with fords (a 1v1's road runs base to base already).
        spokes = []
        if len(order) > 2 and style == 'star':
            pairs += [(t.starts[a], t.starts[b]) for a, b in zip(order, order[1:] + order[:1])]
    pairs += spokes
    lines = []
    if fair:
        # On a mirrored map one base's roads are routed and then turned to
        # every other base, so every side gets the same roads - and the same
        # fords where they cross the rivers.
        n = len(order)
        first = t.starts[order[0]]
        rep_pairs = [(a, b) for a, b in pairs if a == first]
        for a, b in rep_pairs:
            path = astar(cost, _to_coarse(t, *a), {_to_coarse(t, *b)})
            if len(path) < 2:
                continue
            line = [_from_coarse(t, r, c) for r, c in path]
            line = _wind(t, chaikin([a] + line[1::3] + [b], 3), seed + 86)
            ring_pair = b in t.starts
            copies = 1 if (n == 2 and ring_pair) else n
            for k in range(copies):
                ang = 2 * math.pi * k / n
                ca, sa = math.cos(ang), math.sin(ang)
                turned = [(center[0] + (px - center[0]) * ca - (py - center[1]) * sa,
                           center[1] + (px - center[0]) * sa + (py - center[1]) * ca) for px, py in line]
                # The bases may sit slightly off the ideal ring (Fairness
                # under 95): end each copy on its own actual base.
                turned[0] = t.starts[order[k % n]]
                if ring_pair:
                    turned[-1] = t.starts[order[(k + 1) % n]]
                lines.append(turned)
        pairs = []
    if getattr(t, 'sea', None) is not None and t.sea.any():
        # Islands: a road only between places on the same land (none across the sea).
        from companion.generation.fastflood import flood
        # Only the body of the sea parts lands: a river's mouth inside the sea's
        # outline is river-wide, and rivers get fords (dropping its thin strips
        # here kept every road off a map whose rivers ran into an inland sea).
        open_sea = t.deep & t.sea
        core = distance_to(~open_sea) * CELL > 170
        walk = ~(open_sea & (distance_to(core) * CELL < 180)) if core.any() else ~open_sea
        reach = {}
        def same_land(a, b):
            if a not in reach:
                reach[a] = flood(walk, [t.cell(*a)])
            return bool(reach[a][t.cell(*b)])
        kept = [(a, b) for a, b in pairs if same_land(a, b)]
        if len(kept) < len(pairs) and len(order) > 2:
            # Spokes to a middle across the water (an island in an inland
            # sea) are dropped: join the neighbours round the shore instead,
            # or a 'star' map would be left with no roads, and no fords.
            ring = [(t.starts[a], t.starts[b]) for a, b in zip(order, order[1:] + order[:1])]
            kept += [p_ for p_ in ring if p_ not in kept and same_land(*p_)]
        pairs = kept
        lines = [ln for ln in lines if same_land(ln[0], ln[-1])]
    else:
        same_land = None
    for a, b in pairs:
        path = astar(cost, _to_coarse(t, *a), {_to_coarse(t, *b)})
        if len(path) < 2:
            continue
        line = [_from_coarse(t, r, c) for r, c in path]
        line = _wind(t, chaikin(line[::3] + [line[-1]], 3), seed + 86 + len(lines))
        lines.append(line)
        # Encourage later routes to share an existing road instead of running parallel.
        on_route = _coarse(t, _rasterize(t, [line], 2))
        cost = np.where(on_route, np.maximum(cost * .6, 1.0), cost)
    second = []
    if getattr(t, 'funnels', False) and t.water_level is not None:
        second = _second_crossings(t, cost, lake_water, center, seed, same_land)
        lines += second
    t.corridors = lines

    mask = _rasterize(t, lines)
    t.corridor_dist = distance_to(mask) * CELL
    if rock is not None and t.rock.any():
        # A pass: where a road must cross the rock, the rock is cut down to the
        # ground it stood on, with steep walls either side.
        cut = 1 - smoothstep(CORRIDOR_HALF * 1.2, CORRIDOR_HALF * 2.4, t.corridor_dist)
        hard = getattr(t, 'hard', None)
        if hard is not None:
            cut = cut * ~hard                 # a pocket's wall keeps only the passes it was made with
        t.z = t.z - t.rock_lift * cut
        t.rock_lift = t.rock_lift * (1 - cut)     # (what's left, for a later cut: _second_ways)
        t.rock &=(t.corridor_dist > CORRIDOR_HALF * 1.9) | (hard if hard is not None else False)
        t.refresh()

    # Fords: where a route crosses water too deep to wade, raise the bed.
    if t.water_level is not None:
        L = t.water_level
        crossing = mask & (t.z < L - FORD_DEPTH) & ~lake_water
        if crossing.any():
            ys, xs = np.nonzero(crossing)
            pts = []
            for r, c in zip(ys, xs):
                p = (float(t.x[r, c]), float(t.y[r, c]))
                if all(math.dist(p, q) > 120 for q in pts):
                    pts.append(p)
            wide = _rasterize(t, second, 3) if second else None
            for px, py in pts:
                r0, c0 = t.cell(px, py)
                big = wide is not None and bool(wide[r0, c0])
                (rs, cs), d = t.window(px, py, 380 if big else 260)
                lift = 1 - (smoothstep(210, 380, d) if big else smoothstep(110, 260, d))
                patch = t.z[rs, cs]
                ford = np.maximum(patch, L - FORD_DEPTH + .3)
                if big:
                    lift = lift * ~lake_water[rs, cs]     # a wide ford by a river's mouth leaves the lake deep
                t.z[rs, cs] = np.where(patch < L, patch * (1 - lift) + ford * lift, patch)
            t.fords = pts
        # Whatever the lake rule left: a road still crossing deep water gets a ford there too - a short causeway at a
        # lake's mouth rather than a road no army can follow (knobs wm-rivers-8p: roads crowding one river).
        sea = getattr(t, 'sea', None)
        still = mask & (t.z < L - FORD_DEPTH)
        if sea is not None:
            still &= ~sea                     # never across the sea: islands are crossed by ship (a ford joined two)
        # nor in a lake's or pool's interior (a ford there left pools as crescents - knobs pools 71%); at its edge - where
        # a lake meets its river, the one way a road had - it may
        still &= ~lake_inner
        if still.any():
            ys, xs = np.nonzero(still)
            extra = []
            for r, c in zip(ys, xs):
                p = (float(t.x[r, c]), float(t.y[r, c]))
                if all(math.dist(p, q) > 120 for q in list(t.fords) + extra):
                    extra.append(p)
            for px, py in extra:
                (rs, cs), d = t.window(px, py, 200)
                lift = (1 - smoothstep(90, 200, d)) * ~lake_inner[rs, cs]   # never lifting a lake's interior (pools 71%)
                patch = t.z[rs, cs]
                t.z[rs, cs] = np.where(patch < L, patch * (1 - lift) + np.maximum(patch, L - FORD_DEPTH + .3) * lift, patch)
            t.fords = list(t.fords) + extra

    # Grade: blend the corridor band towards a smoothed surface (dry land only).
    soft = gaussian(t.z, 5)
    # Ramps: where a route climbs a riser or cliff, grade a long slope through it.
    ramp = gaussian(t.z, 13)
    steep = gaussian((t.slope > .45).astype(float), 4)
    soft = soft * (1 - np.clip(steep * 3, 0, 1)) + ramp * np.clip(steep * 3, 0, 1)
    band = 1 - smoothstep(CORRIDOR_HALF * .5, CORRIDOR_HALF * 1.6, t.corridor_dist)
    dry = np.ones(t.z.shape, bool) if t.water_level is None else (t.z > t.water_level + .8) & (soft > t.water_level + .8)
    t.z = np.where(dry, t.z * (1 - band) + soft * band, t.z)
    _wear(t, seed)


def _wear(t, seed):
    """The worn track along the corridors (t.track), from t.corridor_dist. It also keeps trees and
    objects off every route (vegetation.masks, pipeline) - what is PAINTED as a path can be less
    (t.paint_track, features.roads_and_trails)."""
    t.track = worn_from(t, t.corridor_dist, seed)


def worn_from(t, dist, seed, yard=(.55, .8)):
    """A worn path's strength (0-1) from the distance to its line; it fades out in a base's yard, between these shares
    of START_FLAT."""
    grain = fbm(t.x, t.y, scale=70, seed=seed + 82, octaves=2)
    gaps = fbm(t.x, t.y, scale=420, seed=seed + 83, octaves=2)
    worn = 1 - smoothstep(10, 34 + 14 * grain, dist)
    # (it narrows where it is less used, never stops: painted by strength, a band broke off square and began again
    # further on - g1676, 2026-12-26)
    worn *= np.clip(1.05 + gaps, .6, 1.0)
    worn *= smoothstep(START_FLAT * yard[0], START_FLAT * yard[1], t.start_dist) * .7 + .3
    return worn


ROAD_JOIN = 200.0      # roads closer than this run "side by side" and share one (owner 2026-11-29)
ROAD_DOUBLE = 12       # more points (40 apart) than this beside another road: a double track, not a turned copy of it
ROAD_SLANT = 5         # a road joins another this many points (40 apart) along the way it goes, not square across


def merge_parallel(lines, join=ROAD_JOIN, step=40.0, stub=160.0):
    """Routes that run side by side share one road (owner 2026-11-29: "I don't like when multiple
    paths run next to each other instead of joining up"). Lines are laid longest first; where a
    later one comes within `join` of a road already laid it joins it - its own course resumes where
    the two part, with a short link to the road at each end (a Y, not a double track). Lines of
    equal length are laid together and never merge with each other: on a mirrored map they are the
    turned copies of one route, so every share comes out the same. Runs under `stub` are dropped.
    Returns [(group, line)]; a group is the lines laid together (a mirrored route's copies)."""
    pts = [np.asarray(resample(ln, step), float) for ln in lines]
    lens = [float(np.hypot(*np.diff(p, axis=0).T).sum()) if len(p) > 1 else 0.0 for p in pts]
    order = sorted(range(len(lines)), key=lambda i: -lens[i])
    groups, cur = [], []
    for i in order:
        if cur and abs(lens[cur[0]] - lens[i]) > 1.0:
            groups.append(cur)
            cur = []
        cur.append(i)
    if cur:
        groups.append(cur)

    def beside(i, j):
        return len(pts[j]) and int((((pts[i][:, None] - pts[j][None]) ** 2).sum(-1).min(1) < join * join).sum()) > ROAD_DOUBLE
    apart = []                  # ...but two that run side by side are one road, however alike in length: a pair .6 apart
    for g in groups:            # in length wound round each other six times between two bases (g3347, 2026-12-25)
        own = []
        for i in g:
            (own.append(i) if not any(beside(i, j) for j in own) else apart.append((g[0], i)))
        g[:] = own
    groups = [q for g in groups for q in [g] + [[i] for first, i in apart if first == g[0]]]
    laid = np.zeros((0, 2))
    out = []
    for g, members in enumerate(groups):
        new = []
        for i in members:
            p = pts[i]
            if len(p) < 2:
                continue
            if len(laid):
                d2 = ((p[:, None, :] - laid[None, :, :]) ** 2).sum(-1)
                near_at = d2.argmin(1)
                near = np.sqrt(d2[np.arange(len(p)), near_at]) < join
            else:
                near_at, near = np.zeros(len(p), int), np.zeros(len(p), bool)
            # where the stretches beside a laid road begin and end: a road slants in along its own way, and one that
            # only crosses meets it where they cross (straight across at the nearest point made side steps and square
            # corners: g161, g2572, g109; visual survey 2026-12-25)
            first, last = np.arange(len(p)), np.arange(len(p))
            for j in range(1, len(p)):
                if near[j] and near[j - 1]:
                    first[j] = first[j - 1]
            for j in range(len(p) - 2, -1, -1):
                if near[j] and near[j + 1]:
                    last[j] = last[j + 1]

            def slant(j, way):
                if last[j] - first[j] <= 3 * ROAD_SLANT and first[j] > 0 and last[j] < len(p) - 1:
                    return tuple(laid[near_at[(first[j] + last[j]) // 2]])          # crossing: both halves to one point
                return tuple(laid[near_at[j + way * int(min(ROAD_SLANT, last[j] - first[j]))]])
            k = 0
            while k < len(p):
                if near[k]:
                    k += 1
                    continue
                a = k
                while k < len(p) and not near[k]:
                    k += 1
                run = [tuple(q) for q in p[a:k]]
                if (k - a) * step < stub and (a > 0 or k < len(p)):
                    continue
                if a > 0:
                    run.insert(0, slant(a - 1, -1))
                if k < len(p):
                    run.append(slant(k, 1))
                new.append(run)
        out += [(g, ln) for ln in new]
        if new:
            laid = np.concatenate([laid] + [np.asarray(resample(ln, step), float) for ln in new])
    return out




LANDING_RISE = 25.0      # ground this far above the water inside a shipyard stands through its walls or roof
LANDING_REACH = 1200.0   # a cramped landing is kept only where no open one lies this near


def landing_rise(t, spots):
    """How far the highest ground inside a shipyard standing at each spot (x, y, angle facing the water) rises above the
    water. A spot was judged by the one cell under the yard's middle: 78 of 817 yards had rock over 30 high inside their
    walls, 15 were sunk in a cliff (visual survey, 2026-12-25)."""
    x, y, a = (np.array([s[k] for s in spots], float)[:, None] for k in range(3))
    u, v = (g.ravel()[None, :] for g in np.meshgrid(np.arange(-95.0, 61.0, 15.0), np.arange(-50.0, 51.0, 12.5)))
    r0, c0 = t.cell(0.0, 0.0)
    rows = np.clip(np.round((y + u * np.sin(a) + v * np.cos(a)) / CELL).astype(int) + r0, 0, t.z.shape[0] - 1)
    cols = np.clip(np.round((x + u * np.cos(a) - v * np.sin(a)) / CELL).astype(int) + c0, 0, t.z.shape[1] - 1)
    return t.z[rows, cols].max(axis=1) - t.water_level


def open_landings(t, spots):
    """The spots with room for the whole yard, and a cramped one only where no open one lies within LANDING_REACH."""
    if not spots or t.water_level is None:
        return list(spots)
    clear = landing_rise(t, spots) <= LANDING_RISE
    if clear.all() or not clear.any():
        return list(spots)
    at = np.array([s[:2] for s in spots], float)
    return [s for s, ok, p in zip(spots, clear, at)
            if ok or np.hypot(*(at[clear] - p).T).min() > LANDING_REACH]


def useful_ports(t, spots, starts):
    """The port spots worth a ShipWright: where a fleet can take an army somewhere a march can't match (harbours.py -
    not by the size of the water). Owner 2026-11-30: "useless ports that go to tiny bodies of water that have no room
    or use for the map"."""
    from companion.generation import harbours
    if not spots or t.water is None:
        return []
    h = harbours.of(t, starts)
    return [(px, py, ang) for px, py, ang in spots if h.useful(px, py, ang)]


def lake_shore(t, offset=14.0, step_deg=5):
    """ShipWright candidates round every lake: (x, y, angle facing the water),
    just above the waterline where the shore is gentle enough to stand on."""
    if t.water_level is None:
        return []
    out = []
    for lake in t.lakes:
        lx, ly = lake['center']
        for k in range(0, 360, step_deg):
            a = math.radians(k)
            ca, sa = math.cos(a), math.sin(a)
            rr = lake.get('scan_from', lake['radius'] * .5)
            while rr < lake['radius'] * 2.2:
                px, py = lx + ca * rr, ly + sa * rr
                if not t.water[t.cell(px, py)]:
                    break
                rr += 5.0
            else:
                continue
            px, py = lx + ca * (rr + offset), ly + sa * (rr + offset)
            r, c = t.cell(px, py)
            # Facing open (deep) water, on ground a port can stand on.
            wx, wy = lx + ca * (rr - 60), ly + sa * (rr - 60)
            if t.slope[r, c] > .35 or t.z[r, c] > t.water_level + 6 or not t.water[t.cell(wx, wy)]:
                continue
            if t.corridor_dist[r, c] < 60:
                continue
            out.append((px, py, math.atan2(-sa, -ca)))
    return out


def ease_rock(t, points, reach=1550.0):
    """Take the impassable rock back round `points` (bases short of farm sites): within `reach` it sinks to the
    ground it stood on, easing out over the last 350. The fallback for the land coming first (owner 2026-12-11):
    the rock is laid without regard for farm rings, and pulled back only where a base then can't fit its
    minimum. An uneven-teams pocket's wall stays. Returns True if any rock moved."""
    lift = getattr(t, 'rock_lift', None)
    if lift is None or getattr(t, 'rock', None) is None or not t.rock.any() or not points:
        return False
    cut = np.zeros(t.z.shape)
    for x, y in points:
        cut = np.maximum(cut, 1 - smoothstep(reach - 350, reach, np.hypot(t.x - x, t.y - y)))
    hard = getattr(t, 'hard', None)
    if hard is not None:
        cut = cut * ~hard
    if not (t.rock & (cut > 0)).any():
        return False
    t.z = t.z - lift * cut
    t.rock_lift = lift * (1 - cut)
    t.rock = t.rock & ~((cut >= .5) | ((cut > 0) & (t.rock_lift <= 20)))
    t.refresh()
    return True


def _farm_reach(farm_min):
    """How far out a base's farm rings go (landmass.farm_reach; imported late, as landmass imports this module)."""
    from companion.generation import landmass as landmass_module
    return landmass_module.farm_reach(farm_min)


def _dry_hollows(t, dug):
    """A set piece's gully, dell or hollow dug below the water line fills as a smooth pond of its own, with none of a
    lake's shoreline: thin stamped ovals, the same in every share of a fair map (forest review 2026-12-11, six beside
    chetwood's outposts; on main too). The water line is the map's lowest 1% less 6, so a gully - well under 1% of
    the map - can fall below it. Its floor is kept just above the water instead, a dry hollow as it was meant;
    one that water from elsewhere reaches (a sea, a river's lake) is left to it."""
    if dug is None or not dug.any() or t.water_level is None:
        return
    low = t.z < t.water_level + 1.5
    alone = low & dug
    if not alone.any():
        return
    from companion.generation.fastflood import flood
    other = low & ~dug
    if other.any():
        alone &= ~flood(low, np.argwhere(other))
    # The whole hollow is made shallower, rim to floor. (Holding only its floor up cut a dead-flat pit with a wall
    # round it: four perfect rings on a Shire map, 2026-12-24.)
    floor, z = t.water_level + 1.5, t.z.copy()
    left = alone.copy()
    while left.any():
        hollow = flood(dug, np.argwhere(left)[:1])
        edge = hollow & ~(np.roll(hollow, 1, 0) & np.roll(hollow, -1, 0) & np.roll(hollow, 1, 1) & np.roll(hollow, -1, 1))
        rim, deep = float(np.percentile(t.z[edge], 25)), float(t.z[hollow & alone].min())
        if rim > floor + 1:
            down = np.clip((rim - t.z) / max(rim - deep, 1e-6), 0, 1)
            z = np.where(hollow & (alone | ~low), t.z + (floor - deep) * down, z)
        left &= ~hollow
    t.z = np.where(alone, np.maximum(z, floor), z)
