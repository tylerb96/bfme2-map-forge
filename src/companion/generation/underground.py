"""Underground realms: Moria-style delvings carved out of solid rock.

The surface generator shapes open country; this one starts from the
opposite end - everything is rock - and carves the playable space out of
it, the way Khazad-dum was delved:

- a hall for every base, big enough for a fortress and its farm ring;
- a great central hall (the Twenty-first Hall), its floor set with rows of
  dwarven columns;
- side chambers (guard-rooms, mine workings, tombs, troll pits) that hold
  lairs, capturable sites and treasure-strewn ruins;
- tunnels linking neighbouring halls, each hall to the centre, and each
  side chamber to the network, wandering as old mine roads do;
- either abyss fissures - chasms too deep to see the bottom of, crossed
  only on natural rock causeways where the tunnels pass (the Bridge of
  Khazad-dum, many times over) - or a still, black underground lake.

Free-for-all layouts are carved for one player's wedge and rotated to every
other, so each player's halls, tunnels and chambers are the same.

The camera: underground walls want to push the game camera up as it passes
near them (it follows a smoothed maximum of the terrain). Walls here are
kept modest (WALL_HEIGHT) and the map's cameraGroundMaxHeight is clamped to
the hall floor (camera_ground()), so the camera stays at floor level and
zooms the same everywhere - the "tricky zoom" of cave maps.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

from mapworkshop.mapkit.earth import fbm, gradient_noise
from mapworkshop.mapkit.relief import distance_to

from companion.generation import cave_looks, cave_scenes, odds
from companion.generation import delve_designs
from companion.generation.terrain import CELL, Terrain, _bed, chaikin, resample, smoothstep

# The floor stands well above the lowest height a map holds (0) so the abyss can go deep: at 100 every abyss was cut off
# 100 down with a flat bottom - "like an empty stream bed" (owner 2026-12-07). The reference cave maps' shafts drop
# 200-350 and are black at the bottom.
FLOOR = 500.0
WALL_HEIGHT = 70.0
WALL_FOOT = 40.0      # rock this little above the floor beside it is a wall's foot, not solid rock
SLIVER = 32.0        # rock nowhere this deep is no wall: dug away
ABYSS_DEPTH = 300.0
THIN_WATER = 60.0          # a bridge whose water doesn't reach this far past its sides, along most of it, spans a slot
RIFT_DEPTH = 450.0         # a Dwarrowdelf's rift
RIFT_END_MARGIN = 320.0   # a rift's hall or caves end this far inside the map's edge
CITY_DENSE = .5           # a dwarf city's chance of its full grid (5 x 5) / all its spokes (2 a share)
CITY_INNER_RING = .4      # ... of a ring street round its great hall
FALL_INTO_DARK = 160.0     # falls off the abyss's lip end in mid-air, over the black depths
DARK_BELOW = 90.0          # the abyss's walls are black from this far under the floor down (owner: "black like it descends forever")


def abyss_ramp(depth):
    """How far in from the lip the abyss's side wall reaches its bottom: steep, a little wider the deeper it goes."""
    return 40.0 + .15 * depth
START_HALL = 980.0
START_RADIUS = .32   # starts sit closer in than on the surface, so every hall is walled in by rock
SIZE_BONUS = 60      # extra cells per side: delvings need rock around them
# Farm rings that fit inside a start hall (the surface rings reach 1,460).
FARM_RINGS = ((430.0, 570.0, 4), (610.0, 760.0, 5), (780.0, 860.0, 4))
FARM_GAP = 370.0     # tighter than the surface's 480 (its packed home farms: 360): cave halls are smaller
# The bridges over the lakes, chasms and rivers: walk-on-top bridge objects
# from the official maps, placed as those maps place them (seat_bridges).
# Up to 0.9.6.2 they were spanned bridges (paired 0x10/0x20 endpoints of a
# map.ini Bridge type), which no official map uses: in the owner's games
# (2026-11-29, 2026-11-30) units on them stood inside one another and stuck,
# and Gimli's leap fell through, with and without ground under the deck.
# Each kit: the walking mesh's length (ramp end to ramp end) and width at
# scale 1, and where the bridge's origin stands against the bank (its ramps'
# ends 1 into the bank). Official use (Maps.big): IronHillsBridge01 over the
# Iron Hills gorge (origin 1 under the banks, ~150 deep, the gap ~80% of its
# length), ShireBridge over the Shire's stream (origin 9 over the banks).
BRIDGE_KITS = {
    'IronHillsBridge01': dict(length=474.0, width=167.0, base=-1.0),
    'ShireBridge': dict(length=258.0, width=124.0, base=9.0),
}
BRIDGE_SCALES = (.85, 1.15)   # near the official size (official maps place these at 1.0)
BRIDGE_GAP = (.55, .8)        # the gap spanned, as a share of the bridge's length (ramps rest on the banks)
BRIDGE_PAD = 90.0      # bridges whose ends lie within two of these share one bank height
BRIDGE_CLEAR = 15.0    # under the span the ground lies at least this far below the banks
BRIDGE_APART = 120.0   # bridges' footprints keep at least this far apart
BRIDGE_STEP = 6.0      # banks further apart in height than this: no bridge
BRIDGE_HALF = BRIDGE_KITS['IronHillsBridge01']['width'] / 2   # a causeway's half-width where a bridge is not built
BATTLE_CAVERN_CHANCE = .85   # a delving with battle caverns between neighbouring bases
LAYOUTS = ('ring', 'crossroads', 'veins', 'caverns', 'city')
# What kind of delving it is (owner 2026-12-01: "dwarf halls shold feel very different from goblin caves"; 2026-12-02:
# dwarf halls "need to feel mostly planned out", with "raw caverns for dwarves where they are mining"): dwarf halls
# (planned: many-sided halls on axes, straight galleries, worked stone, the dwarven kit), goblin warrens (rough,
# dark, bones, webs, crude timber) or natural caverns (no masonry, cold light). By region and chance.
DELVINGS = ('dwarf', 'goblin', 'natural')
DELVING_REGION = {'erebor': (3, .3, .5), 'moria': (1.2, 1.4, .4), 'dale': (1.5, .3, .6), 'fornost': (.5, .6, .8),
                  'mordor': (.1, 2.5, .5), 'isengard': (.2, 2.2, .5), 'ettenmoors': (.3, 2, .7), 'mirkwood': (.1, 1.4, .9),
                  'rhun': (.3, .8, .8), 'harad': (.2, .6, 1), 'gondor': (.6, .3, .9), 'rohan': (.5, .4, 1)}
RAW_KINDS = ('mine', 'pit', 'grotto', 'cave')       # chambers left rough even in a dwarf delving (where they mine)
PLANNED = [False]                                   # set while a dwarf delving is carved (_blob, _wander read it)
DRAWN = [False]      # ...and True for one drawn whole (delve_designs)
PLANNED_CENTER = [(0.0, 0.0)]


def choose_kind(weights, seed):
    w = [.4, .4, .6]
    for region, share in (weights or {}).items():
        for i, v in enumerate(DELVING_REGION.get(region, (.6, .6, 1))):
            w[i] += share * v
    return odds.draw('delving', list(DELVINGS), w, random.Random(seed + 917))   # the delving's whole plan (see build)
FORCE_LAYOUT = None  # tests: draw this layout instead of one at random


def _inlet(z, open_mask, tunnel_core, origin, a, start_r, max_r, water_level, x, y, border, templates,
           half=50.0):
    """A fall into still water off a cavern wall: walking out from `origin`
    in direction `a`, find the wall (150 of solid rock - not a pillar; never
    across a tunnel), carry the water to its foot in a narrow arm, and put
    the fall's foot where the water meets the wall. Returns (z, fall) or None."""
    H, W = z.shape
    ca, sa = math.cos(a), math.sin(a)
    wall, run = None, 0
    for rr in np.arange(start_r, max_r, 10.0):
        c_, r_ = int((origin[0] + ca * rr) / CELL) + border, int((origin[1] + sa * rr) / CELL) + border
        if not (0 <= r_ < H and 0 <= c_ < W) or not open_mask[r_, c_]:
            run += 1
            if run >= 15:                     # 150 of rock: a wall, not a pillar (see the lake hall's inlets)
                wall = rr - 140.0
                break
        else:
            if tunnel_core[r_, c_] < 120:
                return None
            run = 0
    if wall is None:
        return None
    along = (x - origin[0]) * ca + (y - origin[1]) * sa
    across = np.abs(-(x - origin[0]) * sa + (y - origin[1]) * ca)
    arm = (along > start_r) & (along < wall + 6) & (across < half) & (tunnel_core > 130)
    z = np.where(arm & open_mask, np.minimum(z, water_level - 9.0), z)
    for back in np.arange(wall + 6.0, start_r, -5.0):
        c_ = int(round((origin[0] + ca * back) / CELL)) + border
        r_ = int(round((origin[1] + sa * back) / CELL)) + border
        if (z[r_ - 1:r_ + 2, c_ - 1:c_ + 2] < water_level - 4.0).all():
            return z, dict(template=templates, x=origin[0] + ca * back, y=origin[1] + sa * back, towards=a,
                           drop=WALL_HEIGHT + 1.0, water=water_level)
    return None


def _segment_dist(x, y, a, b):
    """Distance from every point to the segment a-b."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy or 1.0
    tt = np.clip(((x - a[0]) * vx + (y - a[1]) * vy) / L2, 0, 1)
    return np.hypot(x - (a[0] + tt * vx), y - (a[1] + tt * vy))


def _causeway(x, y, a, b, seed, cut=False):
    """The ground of a rock causeway from a to b. In a natural cave it winds a little, and its edges with it (a band of
    even width along a straight line sliced a cave lake into wedges like a pie: visual survey, 2026-12-24); in halls the
    dwarves cut (`cut`) it runs straight, as they would have built it (owner 2026-12-24)."""
    if cut:
        return _segment_dist(x, y, a, b) < BRIDGE_HALF
    wx = x + 70 * fbm(x, y, scale=260, seed=seed + 9871, octaves=2)
    wy = y + 70 * fbm(x, y, scale=260, seed=seed + 9872, octaves=2)
    return _segment_dist(wx, wy, a, b) < BRIDGE_HALF + 6 + 50 * fbm(x, y, scale=95, seed=seed + 9873, octaves=2)


REJOIN_WAY = 5          # cells: the narrowest way that counts as joined (a battalion's)
REJOIN_LEAST = 150      # cells: a scrap of floor smaller than this is left alone


def _over_gap(part, reached, floor, most=220, piece=9):
    """The shortest way over `floor` from `part` to `reached`, as cells about `piece` apart ([]: none within `most`)."""
    step = np.zeros(floor.shape, int)
    front = part & floor
    step[front] = 1
    for n in range(2, most):
        p = np.pad(front, 1)
        front = (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]) & floor & (step == 0)
        if not front.any():
            return []
        step[front] = n
        met = front & reached
        if met.any():
            r, c = (int(v) for v in np.argwhere(met)[0])
            path = [(r, c)]
            while step[r, c] > 1:
                near = [(step[rr, cc], rr, cc) for rr in range(max(r - 1, 0), min(r + 2, step.shape[0]))
                        for cc in range(max(c - 1, 0), min(c + 2, step.shape[1])) if 0 < step[rr, cc] < step[r, c]]
                _, r, c = min(near)
                path.append((r, c))
            straight = np.linspace(path[0], path[-1], len(path) + 1).round().astype(int)
            if floor[straight[:, 0], straight[:, 1]].all():
                return [path[0], path[-1]]
            return path[:-1:piece] + [path[-1]]
    return []


def _rejoin(x, y, floor, gap, deck, starts, border, seed, cut=False):
    """The causeways that join every cavern a chasm or lake cut off from the bases: `floor` is the ground dug before it,
    `gap` what it took. The crossings are planned where a tunnel meets it, and a cavern whose whole mouth it ate got
    none (two caverns with six lairs and outposts behind a chasm, g2687; visual survey 2026-12-25)."""
    from companion.generation.fastflood import flood
    from companion.generation.texturing import _around
    half = REJOIN_WAY // 2
    spine = np.zeros(floor.shape, bool)
    skip = np.zeros(floor.shape, bool)
    seeds = [(int(round(py / CELL)) + border, int(round(px / CELL)) + border) for px, py in starts]
    for _ in range(16):
        wide = _around(~((floor & ~gap) | deck | spine), half) == 0
        reached = flood(wide, seeds)
        rest = wide & ~reached & ~skip
        if not reached.any() or not rest.any():
            break
        r0, c0 = np.argwhere(rest)[0]
        part = flood(wide, [(int(r0), int(c0))])
        path = []
        if part.sum() >= REJOIN_LEAST:                  # well off the walls where there is room (the game shuts the
            path = (_over_gap(part, reached, floor & (_around(~floor, REJOIN_WAY) == 0) | part | reached)
                    or _over_gap(part, reached, floor))         # cells beside a cliff)
        way = np.zeros(floor.shape, bool)
        for (r, c), (r1, c1) in zip(path, path[1:]):
            a, b = (float(x[r, c]), float(y[r, c])), (float(x[r1, c1]), float(y[r1, c1]))
            way |= _segment_dist(x, y, a, b) < BRIDGE_HALF * .8
        way &= floor
        if len(path) == 2:
            way |= _causeway(x, y, a, b, seed, cut=cut) & floor
        if not (way & gap & ~spine).any():
            skip |= part
            continue
        spine |= way
    return spine


def _at(z, p, border):
    return float(z[int(round(p[1] / CELL)) + border, int(round(p[0] / CELL)) + border])


SEAT_LOG = []      # why a planned crossing got no bridge (studies read it)


def check_bridges(z, bridges, gap, border):
    """(kept, dropped): a bridge is kept when both ends stand on dry ground
    (not over `gap`, what it spans) within BRIDGE_STEP of each other."""
    kept, dropped = [], []
    for a, b in bridges:
        ra, ca = int(round(a[1] / CELL)) + border, int(round(a[0] / CELL)) + border
        rb, cb = int(round(b[1] / CELL)) + border, int(round(b[0] / CELL)) + border
        ok = (0 <= ra < z.shape[0] and 0 <= ca < z.shape[1] and 0 <= rb < z.shape[0] and 0 <= cb < z.shape[1]
              and not gap[ra, ca] and not gap[rb, cb] and abs(z[ra, ca] - z[rb, cb]) <= BRIDGE_STEP)
        (kept if ok else dropped).append((a, b))
    return kept, dropped


def _kit_for(gap_len, below):
    """Underground the dwarves' stone bridge; on the surface the Shire's over a stream, else the stone one."""
    if not below and gap_len <= BRIDGE_GAP[1] * BRIDGE_KITS['ShireBridge']['length'] * BRIDGE_SCALES[1]:
        return 'ShireBridge'
    return 'IronHillsBridge01'


def seat_bridges(z, x, y, bridges, gap, level, low, border, below=True):
    """Seat a walk-on-top bridge on each planned crossing (a, b), as the
    official maps seat theirs: centred on the gap along a-b, at a scale near
    1 that makes the gap BRIDGE_GAP of its length; where the gap is longer, a
    rock jetty runs out from each bank to meet it. Both banks under its ramps
    are levelled at one height (crossings meeting at one island share it;
    only cells in `level` or the jetty, never a wall) and under the span the
    ground drops to `low` and at least BRIDGE_CLEAR below the banks.
    Returns (z, deck, placed, filled): deck marks the cells walked on a
    bridge; placed the bridges [(template, x, y, angle, scale, base height,
    (ramp end, ramp end))]; filled the jetty cells (no longer gap)."""
    z = z.copy()
    H, W = z.shape
    deck = np.zeros(z.shape, bool)
    filled = np.zeros(z.shape, bool)
    placed = []
    plans = []
    for a, b in bridges:
        L = math.dist(a, b)
        if L < 20:
            continue
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        wet = []
        for s in np.arange(0, L, 10.0):
            r, c = int(round((a[1] + uy * s) / CELL)) + border, int(round((a[0] + ux * s) / CELL)) + border
            wet.append(bool(0 <= r < H and 0 <= c < W and gap[r, c]))
        idx = [k for k, w in enumerate(wet) if w]
        if not idx:
            continue
        g0, g1 = idx[0] * 10.0, idx[-1] * 10.0 + 10.0
        tpl = _kit_for(g1 - g0, below)
        kit = BRIDGE_KITS[tpl]
        sc = min(max((g1 - g0) / (sum(BRIDGE_GAP) / 2 * kit['length']), BRIDGE_SCALES[0]), BRIDGE_SCALES[1])
        most = BRIDGE_GAP[1] * kit['length'] * sc
        mid = (g0 + g1) / 2
        j0, j1 = (mid - most / 2, mid + most / 2) if g1 - g0 > most else (g0, g1)
        plans.append(dict(src=(a, b), a=a, L=L, u=(ux, uy), g=(g0, g1), j=(j0, j1), mid=mid, half=kit['length'] * sc / 2,
                          tpl=tpl, sc=sc, w=kit['width'] * sc / 2, base=kit['base'] * sc))

    def ramp_ends(p):
        (ax, ay), (ux, uy) = p['a'], p['u']
        return [(ax + ux * (p['mid'] + k * p['half']), ay + uy * (p['mid'] + k * p['half'])) for k in (-1, 1)]

    def cell(e):
        return int(round(e[1] / CELL)) + border, int(round(e[0] / CELL)) + border

    # Both ramps must come down on open ground beyond the gap (or on a jetty).
    keep = []
    for p in plans:
        ok = True
        for k, e in enumerate(ramp_ends(p)):
            r, c = cell(e)
            if not (0 <= r < H and 0 <= c < W):
                ok = False
            elif gap[r, c]:
                ok &= p['j'] != p['g']                        # lands on the jetty
            else:
                ok &= bool(level[r, c])
        if ok:
            keep.append(p)
        else:
            SEAT_LOG.append(('ramp end not on open ground', p['src']))
    plans = keep
    # Never two bridges over one another (owner 2026-12-01, Ghulburz: two crossings planned to one bank put
    # two stone bridges side by side, overlapping): a bridge whose footprint comes within BRIDGE_APART of
    # one already kept is not built - the kept one serves both ways (the checks still test every route).
    keep, prints = [], []
    for p in plans:
        (ax, ay), (ux, uy) = p['a'], p['u']
        along = (x - ax) * ux + (y - ay) * uy
        across = np.abs(-(x - ax) * uy + (y - ay) * ux)
        foot = ((across < p['w'] + BRIDGE_APART / 2) & (along > p['mid'] - p['half'] - BRIDGE_APART / 2)
                & (along < p['mid'] + p['half'] + BRIDGE_APART / 2))
        if any((foot & f).any() for f in prints):
            SEAT_LOG.append(('beside another bridge', p['src']))
            continue
        keep.append(p)
        prints.append(foot)
    plans = keep
    # One bank height per bridge, shared by bridges whose ramps meet.
    group = list(range(len(plans)))

    def root(i):
        while group[i] != i:
            i = group[i]
        return i
    ends = [e for p in plans for e in ramp_ends(p)]
    for i in range(len(ends)):
        for j in range(i + 1, len(ends)):
            if math.dist(ends[i], ends[j]) < 2 * BRIDGE_PAD:
                group[root(i // 2)] = root(j // 2)
    height = {}
    for k, p in enumerate(plans):
        (ax, ay), (ux, uy) = p['a'], p['u']
        banks = [_at(z, (ax + ux * max(p['g'][0] - 20, 0), ay + uy * max(p['g'][0] - 20, 0)), border),
                 _at(z, (ax + ux * min(p['g'][1] + 20, p['L']), ay + uy * min(p['g'][1] + 20, p['L'])), border)]
        height[root(k)] = max(height.get(root(k), -1e9), *banks)
    # Banks and jetties first, then every span carved (a span always wins: where bridges converge on one
    # island, one bridge's banks never fill another's span); a bridge whose ramps end up over a span is not
    # built.
    spans, done = np.zeros(z.shape, bool), []
    for k, p in enumerate(plans):
        (ax, ay), (ux, uy) = p['a'], p['u']
        h = height[root(k)]
        along = (x - ax) * ux + (y - ay) * uy
        across = np.abs(-(x - ax) * uy + (y - ay) * ux)
        lo, hi = p['mid'] - p['half'], p['mid'] + p['half']
        j0, j1 = p['j']
        # Only over one clear gap: land under the span (the line crossing the gap twice, an islet) would be
        # ground under the bridge - the fault this replaces - so such a crossing gets no bridge.
        # Low ground under the span - a sandbar, a stream's banks where it is narrower than the bridge is
        # wide - is deepened with the rest (a pool under the bridge), so long as it lies under the banks
        # the ramps stand on and the gap is at least half of it.
        under = (across < p['w']) & (along > j0 + 20) & (along < j1 - 20)
        land = under & ~gap
        speck = land.sum() <= .03 * max(under.sum(), 1)              # a cell or two: deepened whatever its height
        if not speck and (land.sum() > .5 * max(under.sum(), 1) or z[land].max() > h - 1):
            SEAT_LOG.append(('land under the span', round(land.sum() / max(under.sum(), 1), 2),
                             round(float(z[land].max() - h), 1) if land.any() else None, p['src']))
            continue
        bar = (across < p['w'] + 20) & (along > j0) & (along < j1) & ~gap & ((z < h - 1) | speck)
        sides = ((along > lo - 60) & (along < j0)) | ((along > j1) & (along < hi + 60))
        # (all the way to the shore: they stopped 60 past the ramps, and over a wide lake a bridge stood in the
        # water, joined to nothing at either end, g2813, 2026-12-24)
        reach = ((along > min(lo - 60, p['g'][0] - 20)) & (along < j0)) | ((along > j1) & (along < max(hi + 60, p['g'][1] + 20)))
        jetty = (across < p['w'] + 30) & gap & reach
        bank = (across < p['w'] + 30) & sides & level & ~gap | jetty
        near = (across < p['w'] + 70) & (((along > lo - 100) & (along < j0)) | ((along > j1) & (along < hi + 100)))
        near &= level & ~gap & ~bank
        out = np.maximum(across - p['w'] - 30, 0) + np.maximum(np.maximum(lo - 60 - along, along - hi - 60), 0)
        wsoft = (1 - smoothstep(0, 40, out)) * near
        z = np.where(bank, h, z * (1 - wsoft) + h * wsoft)
        filled |= jetty
        span = (across < p['w'] + 20) & (along > j0 - 10) & (along < j1 + 10) & (gap | bar)   # the water's edge too
        spans |= span
        cx, cy = ax + ux * p['mid'], ay + uy * p['mid']
        done.append((p, h, span, (across < p['w'] - 10) & (along > lo) & (along < hi),
                     (p['tpl'], cx, cy, math.atan2(-ux, uy), round(p['sc'], 3), h + p['base'], tuple(ramp_ends(p)),
                      p['src'])))
    filled &= ~spans
    for p, h, span, walked, item in done:
        z = np.where(span, np.minimum(z, min(low, h - BRIDGE_CLEAR)), z)
    for p, h, span, walked, item in done:
        if any(spans[cell(e)] for e in item[6] if 0 <= cell(e)[0] < H and 0 <= cell(e)[1] < W):
            SEAT_LOG.append(('a ramp over another span', p['src']))
            continue
        deck |= walked
        placed.append(item)
    return z, deck, placed, filled


def place_bridges(m, t):
    """Put the bridges seat_bridges placed into the map (as the official maps
    do: PlyrCivilian's, at the official height over the banks). Object Z is
    given over the ground under the bridge's middle (it is terrain-relative).
    Returns how many."""
    from mapworkshop.mapkit.blank import add_object
    made = 0
    for k, (tpl, cx, cy, angle, sc, base, *_) in enumerate(getattr(t, 'bridge_objects', None) or []):
        extra = [('objectIndestructible', 0, 1), ('uniqueID', 3, f'ForgeBridge_{k + 1}')]
        if abs(sc - 1) > 1e-3:
            extra.append(('objectPrototypeScale', 2, float(sc)))
        ground = min(max(float(t.z[t.cell(cx, cy)]), 0.0), 2559.0)       # as written (pipeline clips the heights)
        add_object(m, tpl, cx, cy, angle=angle, layer='Bridges', extra=extra, z=float(base - ground))
        made += 1
    return made


DESCENT_SPINE = 110.0      # descent: half the width of the rock wall between the two sides
DESCENT_SPINE_GAP = 150.0  # ... which stops at the front cavern below the top bases, or this far short of the great hall
DESCENT_KEEP_OUTER = False   # descent: keep the outer enemies' link (a way behind the bases)


def choose_form(seed, teams):
    """Where the two sides stand (owner 2026-12-03: "imagine a map where the teams are almost next to each other at the
    top and then the tunnels or hallways go down to a battle area towards the bottom"): facing each other across the
    middle, or - two sides, by chance - side by side along the top (descent), with the middle (the great hall, the
    lake, the battle) down in the open lower part of the map. Its own dice."""
    if not teams or len(teams) != 2:
        return 'facing'
    return odds.draw('ug_form', ['facing', 'descent'], [.62, .38], random.Random(seed + 9600))


def descent_starts(center, radius, teams, up, seed):
    """Two teams side by side along the top of the ring (round from `up`), each base on the ring: as close together as a
    wall of rock between the nearest two enemies' halls allows, or a little further, by chance."""
    rng = random.Random(seed + 9601)
    out = []
    spread = min(max(radius * .5, 900.0), 1200.0) * (1.1 if max(teams) >= 3 else 1.0)
    step = spread / radius
    hall = START_HALL * (1 if sum(teams) <= 4 else .88)
    half_gap = math.asin(min(.95, (hall + 120) / radius))         # the nearest enemies' halls a wall apart
    for t, size in enumerate(teams):
        span = (size - 1) / 2 * step
        delta = max(rng.uniform(.75, 1.05) * (half_gap + span), half_gap + span)
        delta = min(delta, math.pi * .62)
        sign = -1 if t == 0 else 1
        mid = up + sign * delta
        for i in range(size):
            a = mid + (i - (size - 1) / 2) * step
            out.append((center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)))
    return out


# --- Where the bases stand (UG2; owner 2026-12-10: "a lot more variation on how the bases are laid out so that we
# don't see the same patterns over and over"). Every delving had its bases on one ring round the hub (teams: two
# facing arcs). Now a pattern by chance; each base's own hall, rooms and ways are planned from its own place and
# heading to the hub, so any of them is dug as a delving.
BASE_LAYOUTS_TEAMS = (('facing', .45), ('front', .3), ('staggered', .25))       # two sides (the descent: choose_form)
BASE_LAYOUTS_MANY = (('facing', .6), ('staggered', .4))                         # three or more sides
BASE_LAYOUTS_FFA = (('ring', .4), ('arc', .25), ('wheel', .2), ('keeps', .15))
BASE_ENEMY_GAP = 2600.0      # enemies' bases at least this far apart (as the scatter keeps underground)
BASE_MATE_GAP = 1050.0       # teammates' (they share one cavern)
BASE_MARGIN = 1100.0         # a base's farm rings inside the map
FORCE_BASES = None           # tests: this pattern when it applies
BASE_LAYOUT_WORDS = dict(front='front lines', staggered='staggered bases', arc='bases in an arc',
                         wheel='two-depth ring', keeps='corner keeps', descent='descent',   # the realm line
                         **delve_designs.WORDS)


def _front_starts(center, radius, teams, up, rng):
    """Two sides in two rows along opposite sides of the map, a long battle ground between them: each row straight
    across, bases 1,300-1,600 apart, the rows `radius` x .8-.95 from the middle (point mirrors of each other)."""
    d = radius * rng.uniform(.8, .95)
    gap = rng.uniform(1300, 1600)
    out = []
    for t, size in enumerate(teams):
        side = up + (0 if t == 0 else math.pi)
        nx, ny = math.cos(side), math.sin(side)
        tx, ty = -ny, nx
        for i in range(size):
            k = (i - (size - 1) / 2) * gap
            out.append((center[0] + nx * d + tx * k, center[1] + ny * d + ty * k))
    return out


def _staggered_starts(starts, center, teams, rng):
    """A side's bases at two depths: by turns one forward, one held back, the same for every side."""
    fwd, back = rng.uniform(.78, .86), rng.uniform(1.08, 1.16)
    out, k = [], 0
    for size in teams:
        for i in range(size):
            p = starts[k]
            f = (fwd if i % 2 == 0 else back) if size > 1 else fwd
            out.append((center[0] + (p[0] - center[0]) * f, center[1] + (p[1] - center[1]) * f))
            k += 1
    return out


def _arc_starts(center, radius, n, up, rng, extent):
    """Free-for-all round a hub pushed off the middle: the bases on an arc of 200-260 degrees round it, open on the
    far side (where the hub's halls and the battle spread). The arc as wide as the map's margin lets it (down to
    .8 of the ring's radius). Returns (starts, hub)."""
    span = math.radians(rng.uniform(200, 260))
    shift = radius * rng.uniform(.2, .32)
    hub = (center[0] - math.cos(up) * shift, center[1] - math.sin(up) * shift)
    out = []
    for f in (1.1, 1.04, .98, .92, .86, .8):
        r = radius * f
        out = [(hub[0] + r * math.cos(up - span / 2 + span * i / max(1, n - 1)),
                hub[1] + r * math.sin(up - span / 2 + span * i / max(1, n - 1))) for i in range(n)]
        if all(BASE_MARGIN <= x <= extent[0] - BASE_MARGIN and BASE_MARGIN <= y <= extent[1] - BASE_MARGIN for x, y in out):
            break
    return out, hub


def _wheel_starts(center, radius, n, up, rng):
    """Free-for-all on a ring, every other base further out: two depths of halls."""
    lo, hi = rng.uniform(.8, .88), rng.uniform(1.08, 1.16)
    return [(center[0] + radius * (lo if i % 2 == 0 else hi) * math.cos(up + 2 * math.pi * i / n),
             center[1] + radius * (lo if i % 2 == 0 else hi) * math.sin(up + 2 * math.pi * i / n)) for i in range(n)]


def _keeps_starts(extent, n, rng):
    """Deep keeps: each base far back in the rock near a corner (four or fewer) - long ways in to the middle."""
    ex, ey = extent
    m = rng.uniform(.17, .22)
    corners = [(ex * m, ey * m), (ex * (1 - m), ey * m), (ex * (1 - m), ey * (1 - m)), (ex * m, ey * (1 - m))]
    if n == 2:
        k = rng.randrange(2)
        return [corners[k], corners[k + 2]]
    if n == 3:
        drop = rng.randrange(4)
        return [c for i, c in enumerate(corners) if i != drop]
    return corners[:n]


def _layout_ok(starts, teams, extent, closest=BASE_ENEMY_GAP):
    """Inside the map's margin, enemies BASE_ENEMY_GAP apart (or 92% of what the regular layout has: a ring of six
    stands closer), teammates BASE_MATE_GAP."""
    side = [t for t, size in enumerate(teams or [1] * len(starts)) for _ in range(size)]
    gap = min(BASE_ENEMY_GAP, .92 * closest)
    ex, ey = extent
    if not all(BASE_MARGIN <= x <= ex - BASE_MARGIN and BASE_MARGIN <= y <= ey - BASE_MARGIN for x, y in starts):
        return False
    return all(math.dist(a, b) >= (BASE_MATE_GAP if side[i] == side[j] else gap)
               for i, a in enumerate(starts) for j, b in enumerate(starts) if i < j)


def base_layout(starts, center, radius, teams, up, extent, seed, exact):
    """Where an underground map's bases stand: (pattern, starts, hub) - hub None for the map's middle. `starts` the
    regular layout (teams' facing arcs or the ring; the descent's already drawn, kept). Two sides: facing, front rows,
    staggered depths; three or more: facing or staggered; a free-for-all: the ring, an arc round an off-centre hub, a
    staggered wheel or keeps in the corners (the arc for three to five: six spread round it hung the far ones off single
    narrow ways). Every side of a team game gets the same (point or turn mirrors); a
    mirrored free-for-all only the patterns a turn copies (the ring; keeps for two, or four on a square map). A pattern
    that doesn't fit the map is redrawn (4 tries) or the regular layout kept. Its own dice (seed + 9620)."""
    n = len(starts)
    rng = random.Random(seed + 9620)
    if teams:
        if choose_form(seed, teams) == 'descent':
            return 'descent', list(starts), None
        menu = BASE_LAYOUTS_TEAMS if len(teams) == 2 else BASE_LAYOUTS_MANY
        if len(set(teams)) > 1 or max(teams) < 2:
            menu = [(k, w) for k, w in menu if k != 'staggered']
        if len(teams) == 2 and len(set(teams)) > 1:
            menu = [(k, w) for k, w in menu if k != 'front']
        plain = 'facing'
    else:
        square = abs(extent[0] - extent[1]) < 1
        menu = [(k, w) for k, w in BASE_LAYOUTS_FFA if
                (k != 'arc' or 3 <= n <= 5) and (k != 'wheel' or (n >= 4 and n % 2 == 0)) and (k != 'keeps' or n <= 4)]
        if exact:
            menu = [(k, w) for k, w in menu if k == 'ring' or (k == 'keeps' and (n == 2 or (n == 4 and square)))]
        plain = 'ring'
    kinds = [k for k, _ in menu]
    side = [t for t, size in enumerate(teams or [1] * n) for _ in range(size)]
    closest = min((math.dist(a, b) for i, a in enumerate(starts) for j, b in enumerate(starts) if i < j and side[i] != side[j]),
                  default=BASE_ENEMY_GAP)
    pick = FORCE_BASES if FORCE_BASES in kinds else odds.draw('ug_bases', kinds, [w for _, w in menu], rng)
    for _ in range(4):
        hub = None
        if pick == 'front':
            out = _front_starts(center, radius, teams, up, rng)
        elif pick == 'staggered':
            out = _staggered_starts(starts, center, teams, rng)
        elif pick == 'arc':
            out, hub = _arc_starts(center, radius, n, up, rng, extent)
        elif pick == 'wheel':
            out = _wheel_starts(center, radius, n, up, rng)
        elif pick == 'keeps':
            out = _keeps_starts(extent, n, rng)
        else:
            return pick, list(starts), None
        if _layout_ok(out, teams, extent, closest):
            return pick, out, hub
    return plain, list(starts), None


EXPANSION_COUNTS = ((0, .05), (1, .25), (2, .5), (3, .2))   # expansion caverns a base's share
EXPANSION_R = (560.0, 820.0)        # their radius wanted (a base's hall: START_HALL)
EXPANSION_MIN = 420.0               # smaller than this where they'd stand: not dug


def expansion_caverns(chambers, tunnels, starts, center, hall_r, extent, seed, symmetric, tunnel_w, wander, free=0.0):
    """Expansion caverns (owner 2026-12-10: "players need room for farms and buildings and being stuck to the starting
    number for the whole game seems to me to be losing out on some dynamic gameplay"; tunnels aren't building ground):
    big open caves in every base's share, worth taking - one tucked beside the base, safe to settle, one out on the
    way to the middle, contested. Dug after the plan is fitted to the rock, where there is room: each wanted spot is
    tried in many places in the base's own share (its frame facing the middle) and dug where it stands widest, kept
    a wall from every hall and room but free to run into other caves, guard rooms and mine workings. A fair map tries the same spots for every base and
    takes the one widest for all of them; a Balanced one gives every base the same number, each in its own places;
    Natural and Wild draw each base its own. Returns [(centre, radius, base)]. Own dice (seed + 9800)."""
    from shapely.geometry import Point as _P, Polygon as _Poly
    from shapely.ops import unary_union as _union
    from companion.generation import delve_plan as _dp
    ex, ey = extent
    n = len(starts)
    halls, rooms = [], []
    for outline, kind in chambers:
        try:
            poly = _Poly(outline).buffer(0)
        except Exception:
            continue
        # (guard rooms and mine workings on the way may be swallowed: one bigger cave)
        (halls if kind in ('start', 'great') else rooms if kind not in ('cave', 'guard', 'mine') else []).append(poly)
    hall_shape = _union(halls) if halls else None
    room_shape = _union(rooms) if rooms else None
    dug = []                                   # (centre, radius) of the expansion caverns so far
    made = []                                  # (centre, radius, base)

    def room_at(c, r):
        r = min(r, min(c[0], c[1], ex - c[0], ey - c[1]) - _dp.WALL)      # a wall of rock at the map's edge too
        q = _P(c)
        if hall_shape is not None:
            r = min(r, (-1.0 if hall_shape.contains(q) else hall_shape.distance(q)) - _dp.WALL * .5)
        if room_shape is not None:
            r = min(r, (-1.0 if room_shape.contains(q) else room_shape.distance(q)) - _dp.WALL * .4)
        for p_, rp in dug:
            r = min(r, math.dist(c, p_) - rp - _dp.WALL * .4)
        return r

    frames = [(starts[i], math.atan2(center[1] - starts[i][1], center[0] - starts[i][0]), math.dist(starts[i], center))
              for i in range(n)]

    def spot(i, where, side, t, u, r):
        si, inward, reach = frames[i]
        if where == 'beside':
            a = inward + side * math.radians(45 + 105 * t)
            d = hall_r + r * .7 + 100 + 900 * u
        else:
            a = inward + math.radians(-45 + 90 * t)
            d = max(reach * (.3 + .45 * u), hall_r + r * .7 + 120)
        return (si[0] + d * math.cos(a), si[1] + d * math.sin(a))

    def share(i, c):
        """How much nearer base i the spot is than any other base (negative: in another's share)."""
        mine = math.dist(c, starts[i])
        return min((math.dist(c, starts[j]) for j in range(n) if j != i), default=mine + 1) - mine

    def score(i, where, tr, r):
        c = spot(i, where, *tr, r)
        return room_at(c, r) if share(i, c) > -200 else -1.0

    plans = []
    for i in range(1 if symmetric else n):
        g = random.Random(seed + 9800 + (0 if symmetric else 37 * i))
        count = g.choices([c for c, _ in EXPANSION_COUNTS], weights=[w for _, w in EXPANSION_COUNTS])[0]
        if free < .3:
            count = random.Random(seed + 9800).choices([c for c, _ in EXPANSION_COUNTS],
                                                       weights=[w for _, w in EXPANSION_COUNTS])[0]
        first = g.choice(('beside', 'forward'))
        wants = []
        for k in range(count):
            where = first if k == 0 else (('forward' if first == 'beside' else 'beside') if k == 1
                                          else g.choice(('beside', 'forward')))
            tries = [(g.choice((-1, 1)), g.random(), g.random()) for _ in range(30 if not symmetric else 60)]
            wants.append((where, g.uniform(*EXPANSION_R), tries, g.random() < .5, random.Random(g.random())))
        plans.append(wants)
    for k in range(max(len(p_) for p_ in plans) if plans else 0):
        bases = range(n) if symmetric else [i for i in range(n) if k < len(plans[i])]
        other = {'beside': 'forward', 'forward': 'beside'}

        def choose(where, r, tries, rate):
            """The widest of the tries for the wanted kind - or, where none has room, for the other kind."""
            for w in (where, other[where]):
                best = max(tries, key=lambda tr: rate(w, tr))
                if rate(w, best) >= EXPANSION_MIN:
                    return w, best
            return where, best
        if symmetric:
            where, r, tries, to_mid, g2 = plans[0][k]
            where, best = choose(where, r, tries, lambda w, tr: min(score(i, w, tr, r) for i in bases))
            picks = {i: (where, r, best, to_mid, g2) for i in bases}
        else:
            picks = {}
            for i in bases:
                where, r, tries, to_mid, g2 = plans[i][k]
                where, best = choose(where, r, tries, lambda w, tr: score(i, w, tr, r))
                picks[i] = (where, r, best, to_mid, g2)
        fits = {i: (room_at(spot(i, p_[0], *p_[2], p_[1]), p_[1]) if share(i, spot(i, p_[0], *p_[2], p_[1])) > -200
                    else -1.0) for i, p_ in picks.items()}
        if symmetric:
            equal = min(fits.values()) if fits else -1.0      # a fair map: every base the same cavern, or none does
            fits = {i: equal for i in fits}
        for i, (where, r, tr, to_mid, g2) in picks.items():
            c = spot(i, where, *tr, r)
            fit = fits[i]
            if fit < EXPANSION_MIN:
                continue
            g3 = random.Random(g2.random())
            chambers.append((_blob(c, fit, g3, .22, 30, raw=True), 'cave'))
            dug.append((c, fit))
            made.append((c, fit, i))
            tunnels.append((_wander(starts[i], c, g3, wander * .7), tunnel_w * g3.uniform(.85, 1.0)))
            if where == 'forward' and to_mid:
                tunnels.append((_wander(c, center, g3, wander * .8), tunnel_w * g3.uniform(.75, .95)))
    return made


def choose_layout(seed):
    """The delving's whole plan for a seed (build draws the same)."""
    return FORCE_LAYOUT or odds.draw('cave_plan', LAYOUTS, [.24, .2, .2, .2, .16], random.Random(seed + 940))


def start_radius(seed):
    """Where the bases' halls stand (a share of the map's width), by plan:
    the deep roads want room round the great hall, the city its district;
    veins and caverns sprawl near or far - so not every delving is the same
    ring of halls."""
    r = random.Random(seed + 948)
    return dict(ring=START_RADIUS, crossroads=.35, city=.30, veins=r.uniform(.28, .36),
                caverns=r.uniform(.27, .37)).get(choose_layout(seed), START_RADIUS)


def _oval(center, radius, aspect, turn, rng, wobble=.15, points=40):
    """A stretched, turned, lumpy outline: a lake's hall needn't be round."""
    phase = rng.uniform(0, 100)
    out = []
    for k in range(points):
        a = 2 * math.pi * k / points
        n_ = gradient_noise(np.array([math.cos(a) * 1.7 + phase]), np.array([math.sin(a) * 1.7 + phase]), 1.0,
                            int(phase * 1000) % 99991)[0]
        u, v = math.cos(a) * aspect ** .5, math.sin(a) / aspect ** .5
        r = radius * (1 + wobble * n_)
        out.append((center[0] + r * (u * math.cos(turn) - v * math.sin(turn)),
                    center[1] + r * (u * math.sin(turn) + v * math.cos(turn))))
    return out


def _cave_chain(line, rng, small=140, big=380, step=260):
    """Caves strung along a line - wide and narrow by turns, each its own
    rough outline - the way natural caverns join, not a carved tunnel."""
    out = []
    for p in resample(line, step)[1:-1]:
        out.append(_blob(p, rng.uniform(small, big), rng, .35, 18, raw=True))     # (natural caverns: never planned)
    return out


def _rotate(p, center, angle):
    dx, dy = p[0] - center[0], p[1] - center[1]
    c, s = math.cos(angle), math.sin(angle)
    return center[0] + dx * c - dy * s, center[1] + dx * s + dy * c


def _blob(center, radius, rng, wobble=.22, points=28, raw=False):
    """An irregular closed outline (a chamber's wall line) - in a dwarf delving a planned room instead: an octagon
    for a hall, a square for a smaller room, turned square to the map's middle (raw: a mine or pit, left rough)."""
    phase = rng.uniform(0, 100)
    if DRAWN[0]:                # (a delving drawn whole throws these rooms away: no time spent on their walls)
        return [(center[0] + radius * math.cos(math.tau * k / 8), center[1] + radius * math.sin(math.tau * k / 8)) for k in range(8)]
    if PLANNED[0] and not raw:
        sides = 8 if radius > 520 else 4
        turn = math.atan2(PLANNED_CENTER[0][1] - center[1], PLANNED_CENTER[0][0] - center[0]) + math.pi / sides
        rr = radius / math.cos(math.pi / sides) * (.92 if sides == 4 else .97)    # about the same floor area
        corners = [(center[0] + rr * math.cos(turn + 2 * math.pi * k / sides),
                    center[1] + rr * math.sin(turn + 2 * math.pi * k / sides)) for k in range(sides)]
        return resample(corners + corners[:1], 40.0)[:-1]
    out = []
    for k in range(points):
        a = 2 * math.pi * k / points
        n = gradient_noise(np.array([math.cos(a) * 1.7 + phase]), np.array([math.sin(a) * 1.7 + phase]), 1.0,
                           int(phase * 1000) % 99991)[0]
        r = radius * (1 + wobble * n)
        out.append((center[0] + r * math.cos(a), center[1] + r * math.sin(a)))
    return out


def _wander(a, b, rng, amount):
    """A tunnel from a to b that wanders sideways like an old mine road (a dwarf gallery runs nearly straight)."""
    if DRAWN[0]:
        return [a, b]
    if PLANNED[0]:
        amount *= .1
    pts = resample([a, b], 60.0)
    if len(pts) < 3:
        return [a, b]
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    nx, ny = -uy, ux
    s = np.linspace(0, length, len(pts))
    seed = rng.randrange(1 << 30)
    off = amount * gradient_noise(s, np.full_like(s, .5), max(500.0, length / 2.2), seed)
    taper = np.minimum(1, np.minimum(s, length - s) / 250.0)
    return chaikin([(p[0] + nx * o * tp, p[1] + ny * o * tp) for p, o, tp in zip(pts, off, taper)][::2] + [b], 2)


def build(profile, eco, starts, width, height, border, seed, symmetric=True, start_angle=-math.pi / 2,
          variant='auto', warnings=None, free=0.0, funnels=False, teams=None, hub=None, layout=None,
          plan=None):
    """A delving (_delve), and where two enemies would meet through one way only, the same delving again with a second
    way dug (delve_plan.second_doors) - up to three rounds, for past one narrow
    place there may be the next. The build with the fewest such pairs is kept, and its own warnings."""
    from companion.generation import delve_plan
    kw = dict(symmetric=symmetric, start_angle=start_angle, variant=variant, free=free, funnels=funnels, teams=teams,
              hub=hub, layout=layout, plan=plan)
    said = []
    t = _delve(profile, eco, starts, width, height, border, seed, warnings=said, **kw)
    pairs = delve_plan.ways(t, starts, teams)
    count = delve_plan.single_ways(pairs, teams)
    doors, last = [], t
    for _ in range(3):
        more = delve_plan.second_doors(last, pairs, starts, teams, last.great_hall[0], 90.0, seed, doors) if count else []
        if not more:
            break
        doors = doors + more
        said2 = []
        last = _delve(profile, eco, starts, width, height, border, seed, warnings=said2, doors=doors, **kw)
        pairs = delve_plan.ways(last, starts, teams)
        left = delve_plan.single_ways(pairs, teams)
        if left < count:
            t, count, said = last, left, said2
    if warnings is not None:
        warnings.extend(said)
    return t


def _delve(profile, eco, starts, width, height, border, seed, symmetric=True, start_angle=-math.pi / 2,
           variant='auto', warnings=None, free=0.0, funnels=False, teams=None, hub=None, layout=None, doors=(),
           plan=None):
    """A delving: solid rock with halls and tunnels carved out of it.

    In order: a layout by chance (ring, crossroads, veins, caverns, city -
    choose_layout); one share planned round start 0 and rotated to every
    base, with replayed random states so a fair map's shares are true
    copies; the variant's set piece in the middle (a chasm in every share,
    a deep lake with an island, or halls only); grottos, inlets and falls;
    then the bridges, chosen few and ranked (place_bridges draws them later,
    once the map exists). Everything the floor isn't is rock (t.rock), so
    the game's pathing follows the carving exactly.

    Not mirrored (free > 0, from the Terrain dial): every base draws its own
    hall, side chambers and tunnels, the layout's gates and junctions stray
    off the ring, and side caves branch off the network - one plan replayed
    for every base made the delvings look stamped at every setting."""
    rng = random.Random(seed + 900)
    delving = choose_kind(getattr(profile, 'weights', None), seed)
    PLANNED[0], DRAWN[0] = delving == 'dwarf', plan is not None
    try:
        t = _build(profile, eco, starts, width, height, border, seed, symmetric, start_angle, variant, warnings,
                   free, funnels, rng, delving, teams, hub, doors, plan)
        t.base_layout = layout
        return t
    finally:
        PLANNED[0] = DRAWN[0] = False


def _build(profile, eco, starts, width, height, border, seed, symmetric, start_angle, variant, warnings, free,
           funnels, rng, delving, teams=None, hub=None, doors=(), plan=None):
    H, W = height + 2 * border, width + 2 * border
    yy, xx = np.indices((H, W))
    x = (xx - border) * CELL
    y = (yy - border) * CELL
    ex, ey = width * CELL, height * CELL
    center = (ex / 2, ey / 2) if hub is None else tuple(hub)
    n = len(starts)
    form = choose_form(seed, teams) if plan is None else None
    if form == 'descent':
        # the sides stand along the top: the middle of the delving (its hub - great hall, lake, battle ground) lies
        # below them, and every way runs down to it
        mx_ = sum(p[0] for p in starts) / n - center[0]
        my_ = sum(p[1] for p in starts) / n - center[1]
        L_ = math.hypot(mx_, my_) or 1.0
        r_s = sum(math.dist(p, center) for p in starts) / n
        center = (center[0] - mx_ / L_ * r_s * .42, center[1] - my_ / L_ * r_s * .42)
    PLANNED_CENTER[0] = center
    if plan is not None:
        variant = 'abyss' if plan.deep is not None else 'halls'
    if variant == 'auto':
        # The lake less often (owner 2026-12-01: "reducing just how many of them have a central lake/pond"):
        # 25% -> 15%, the plain halls more.
        variant = odds.draw('cave_variant', ['abyss', 'lake', 'halls'], [.5, .15, .35], rng)
        # Two sides: now and then a great rift between them instead of walls of rock, crossed by a few bridges and
        # narrow causeways of living rock (owner 2026-12-03: "a big abyss between teams instead of walls"; own dice)
        if teams and len(teams) == 2 and random.Random(seed + 9500).random() < .3:
            variant = 'rift'
    if variant == 'rift' and not (teams and len(teams) == 2):
        variant = 'abyss'                                   # a rift runs between two sides; without them, a chasm

    # --- Plan one wedge (start 0), then rotate it to every start --------------------------------
    s0 = starts[0]
    to_center = math.atan2(center[1] - s0[1], center[0] - s0[0])
    hall_r = START_HALL * (1 if n <= 4 else .88)
    chambers = []      # (outline, kind)
    tunnels = []       # (polyline, width)
    side_specs = []
    # Chambers in the rock between this base and the next: an outer working
    # (mine, tomb or troll pit) out towards the map edge, and an inner guard
    # room between the bases and the great hall.
    reach = math.dist(s0, center)
    from_center = math.atan2(s0[1] - center[1], s0[0] - center[0])
    gap = from_center + math.pi / n * rng.choice((-1, 1))
    outer = (center[0] + reach * rng.uniform(1.05, 1.2) * math.cos(gap), center[1] + reach * rng.uniform(1.05, 1.2) * math.sin(gap))
    inner = (center[0] + reach * rng.uniform(.5, .62) * math.cos(gap), center[1] + reach * rng.uniform(.5, .62) * math.sin(gap))
    # The outer working may be a grotto: a black pool fed by a fall off its
    # wall (not in an abyss delving - its water would flood the chasms).
    outer_kinds = ['mine', 'tomb', 'pit'] + {'lake': ['grotto'] * 3, 'halls': ['grotto', 'grotto']}.get(variant, [])
    side_specs.append((outer, rng.uniform(420, 600), rng.choice(outer_kinds)))
    side_specs.append((inner, rng.uniform(320, 460), 'guard'))
    hall_wobble = rng.uniform(.12, .2)
    tunnel_w = rng.uniform(300, 380) * .8      # (narrower galleries, 2026-12-03: delvings read as too open)
    wander = rng.uniform(140, 260)
    plan_rng_state = rng.getstate()
    own = not symmetric             # every base its own plan (own dice: seed + 9100 + 37 i)
    arch0 = choose_layout(seed)
    if variant == 'lake' and arch0 == 'city':
        arch0 = 'crossroads'
    # Where the bases also join their neighbours, a base's own road to the
    # middle may be missing on a free map (never the first base's: the
    # middle always has a way in) - no spokes-of-a-wheel delving.
    spokes_optional = own and arch0 in ('ring', 'caverns', 'veins')

    def own_specs(i, local):
        """A base's own side chambers: one to three, anywhere in the rock on
        its side of the map, each its own kind and size."""
        si = starts[i]
        from_c = math.atan2(si[1] - center[1], si[0] - center[0])
        r_si = math.dist(si, center)
        count = local.choices((1, 2, 3), weights=(1, 2, 1 + 2 * free))[0]
        specs = []
        for _ in range(count):
            a = from_c + local.uniform(-1, 1) * math.pi / n * (.6 + .5 * free)
            d = r_si * local.uniform(.45, 1.25)
            c = (center[0] + d * math.cos(a), center[1] + d * math.sin(a))
            if math.dist(c, si) < hall_r * .9:
                continue
            kind = local.choice(outer_kinds + ['guard', 'guard'])
            specs.append((c, local.uniform(300, 620), kind))
        return specs or list(side_specs)

    solid = []          # rock left standing in a base's hall (x, y, radius): its pillars
    hall_styles = []

    def hall_of(si, r, local, wob):
        """A base's own cavern, its shape by chance (delve_plan.base_hall)."""
        from companion.generation import delve_plan
        outs, pil, style = delve_plan.base_hall(si, r, local, wob, center, _blob)
        solid.extend(pil)
        hall_styles.append(style)
        return [(o, 'start') for o in outs]

    def for_start(i):
        angle = (2 * math.pi * i / n) if symmetric else 0.0
        local = random.Random()
        if own:
            local.seed(seed + 9100 + 37 * i)
        else:
            local.setstate(plan_rng_state)
        si = starts[i]
        out_ch, out_tn = [], []
        if own:
            hr = hall_r * local.uniform(1 - .12 * free, 1 + .08 * free)
            out_ch += hall_of(si, hr, local, hall_wobble * local.uniform(.8, 1.6))
            for (cc, r, kind) in own_specs(i, local):
                out_ch.append((_blob(cc, r, local, .25 + .1 * free, raw=kind in RAW_KINDS), kind))
                out_tn.append((_wander(si, cc, local, wander * (.6 + .6 * free)), tunnel_w * local.uniform(.65, .9)))
            if spokes_optional and i > 0 and local.random() < .45 * free:
                return out_ch, out_tn, None
            out_tn.append((_wander(si, center, local, wander * (1 + .8 * free)), tunnel_w))
            return out_ch, out_tn, out_tn[-1][0]
        if symmetric:
            out_ch += hall_of(si, hall_r, local, hall_wobble)
            for (c, r, kind) in side_specs:
                cc = _rotate(c, center, angle)
                out_ch.append((_blob(cc, r, local, .25, raw=kind in RAW_KINDS), kind))
                out_tn.append((_wander(si, cc, local, wander * .6), tunnel_w * .8))
        else:
            out_ch += hall_of(si, hall_r, local, hall_wobble)
            to_c = math.atan2(center[1] - si[1], center[0] - si[0])
            for (c, r, kind) in side_specs:
                rel = math.atan2(c[1] - s0[1], c[0] - s0[0]) - to_center
                d = math.dist(c, s0)
                cc = (si[0] + d * math.cos(to_c + rel), si[1] + d * math.sin(to_c + rel))
                out_ch.append((_blob(cc, r, local, .25, raw=kind in RAW_KINDS), kind))
                out_tn.append((_wander(si, cc, local, wander * .6), tunnel_w * .8))
        out_tn.append((_wander(si, center, local, wander), tunnel_w))
        return out_ch, out_tn, out_tn[-1][0]

    spokes = []        # each base's tunnel into the middle
    for i in range(n):
        ch, tn, spoke = for_start(i)
        chambers += ch
        tunnels += tn
        if spoke is not None:
            spokes.append(spoke)
    order = sorted(range(n), key=lambda i: math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]))
    great = min(ex, ey) * rng.uniform(.09, .115)
    # Dwarrowdelf (owner 2026-12-03: "the style of that area in the movies"): a dwarf delving over an abyss, and now and
    # then any other, has a vast great hall filled with a forest of great columns (decorate); a dwarf rift is crossed
    # only by thin spans of living rock, with lava pouring off its lips into the black depths
    dwarrowdelf = delving == 'dwarf' and (variant in ('rift', 'abyss') or random.Random(seed + 9700).random() < .3)
    if dwarrowdelf:
        great *= 1.45
    # The whole delving's plan, drawn per map (every one of them used to be a
    # ring of halls round a centre). Each is laid out the same way for every
    # base - one random state replayed per base - so a fair map stays fair.
    arch = choose_layout(seed)
    if variant == 'lake' and arch == 'city':
        arch = 'crossroads'               # the lake fills the middle: no streets there
    angle_of = [math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]) for i in range(n)]
    pairs = list(zip(order, order[1:] + order[:1])) if n > 2 else [(order[0], order[1]), (order[1], order[0])]
    # Teams: the layout's links, junctions, gates and battle caverns stand between enemy neighbours only - teammates
    # share one cavern (delve_plan.team_caverns), so a gallery between them would only run into their own hall
    from companion.generation import delve_plan as _dp
    team_at = {i: g for g, members in enumerate(_dp.team_groups(teams, n)) for i in members}
    rivals = lambda a_, b_: team_at[a_] != team_at[b_]                     # noqa: E731
    descent_top = None
    if teams and any(len(m) > 1 for m in _dp.team_groups(teams, n)):
        pairs = [(a_, b_) for a_, b_ in pairs if rivals(a_, b_)]
    if form == 'descent' and n > 2 and len(pairs) > 1:
        # The two sides stand side by side along the top: a link between the nearest enemies ran along the top past
        # the great hall, lake or battle below, so the fighting never went down there (owner 2026-12-10: "much shorter
        # paths between teams and thus a lot of the map will not be used"). They meet down in the middle instead -
        # every base has its own way down, and teammates' ways through their cavern.
        ux_ = sum(p[0] for p in starts) / n - center[0]
        uy_ = sum(p[1] for p in starts) / n - center[1]
        up_ = math.atan2(uy_, ux_)

        def _mid(pr):
            ai = math.atan2(starts[pr[0]][1] - center[1], starts[pr[0]][0] - center[0])
            aj = math.atan2(starts[pr[1]][1] - center[1], starts[pr[1]][0] - center[0])
            return ai + math.remainder(aj - ai, 2 * math.pi) / 2
        # (the outer pair's link is a line across the top too, behind the bases: neither is kept unless
        # DESCENT_KEEP_OUTER - each base's own way down and the hub carry the war)
        top = min(pairs, key=lambda pr: abs(math.remainder(_mid(pr) - up_, 2 * math.pi)))
        pairs = [pr for pr in pairs if pr != top] if DESCENT_KEEP_OUTER else []
        descent_top = set(top)

    def between(i, j):
        ai = math.atan2(starts[i][1] - center[1], starts[i][0] - center[0])
        aj = math.atan2(starts[j][1] - center[1], starts[j][0] - center[0])
        return ai + math.remainder(aj - ai, 2 * math.pi) / 2

    def replay(seed_):
        """A fresh copy of one random state: the same draws for every base -
        or, when the delving isn't mirrored, a new state for each (so each
        base's roads, veins and caves are its own)."""
        r0 = random.Random(seed_)
        state = r0.getstate()
        count = [0]

        def fresh():
            r_ = random.Random()
            if own:
                count[0] += 1
                r_.seed(seed_ * 7 + 1013 * count[0])
            else:
                r_.setstate(state)
            return r_
        return fresh

    def stray(r_):
        """How far a gate or junction strays off the exact gap (radians)."""
        return r_.uniform(-.45, .45) * free * math.pi / n if own else 0.0

    layout = arch
    layout_from = len(tunnels)          # the layout's own tunnels follow the bases'
    ring_links = []
    if arch == 'ring':
        # Halls round a centre: a tunnel to each neighbour; the heart a
        # pillared great hall, a ring gallery round a shrine, or a warren.
        ring_rng = replay(seed + 911)
        for a_, b_ in (pairs if n > 2 else pairs[:1]):
            tunnels.append((_wander(starts[a_], starts[b_], ring_rng(), wander), tunnel_w))
        ring_links = list(range(layout_from, len(tunnels)))     # (dug through the rock: delve_plan)
        layout = odds.draw('cave_heart', ['great', 'gallery', 'warren'], [.45, .3, .25], rng)
        if layout == 'great':
            chambers.append((_blob(center, great, rng, .15, 36), 'great'))
        elif layout == 'gallery':
            ring_r = reach * rng.uniform(.42, .5)
            ring = [(center[0] + ring_r * math.cos(k / 48 * math.tau), center[1] + ring_r * math.sin(k / 48 * math.tau))
                    for k in range(49)]
            tunnels.append((ring, tunnel_w * .9))
            great = great * .55
            chambers.append((_blob(center, great, rng, .15, 28), 'great'))
        else:
            great = great * .5
            chambers.append((_blob(center, great, rng, .2, 24), 'great'))
            wrng = replay(seed + 931)
            for i in range(n):
                r_ = wrng()
                a0 = angle_of[i] + math.pi / n + stray(r_)
                p0 = (center[0] + reach * .3 * math.cos(a0), center[1] + reach * .3 * math.sin(a0))
                p1 = (center[0] + reach * .75 * math.cos(a0 + .5), center[1] + reach * .75 * math.sin(a0 + .5))
                tunnels.append((_wander(p0, p1, r_, wander * .5), tunnel_w * .7))
                chambers.append((_blob(p1, r_.uniform(240, 320), r_, .25), 'guard'))
    elif arch == 'crossroads':
        # The deep roads: from a pillared great hall, broad processional
        # galleries run out between the bases to gate halls near the edge;
        # each base reaches the hall by its own road. No ring.
        chambers.append((_blob(center, great * 1.05, rng, .15, 36), 'great'))
        road = replay(seed + 941)
        team_game = teams and any(len(m) > 1 for m in _dp.team_groups(teams, n))
        for i in range(n):
            r_ = road()
            if team_game:
                k_ = order.index(i)
                j_ = order[(k_ + 1) % n]
                if not rivals(i, j_):
                    continue                       # (no gate between teammates)
                g = between(i, j_) + stray(r_)
            else:
                g = angle_of[i] + math.pi / n + stray(r_)
            far = reach * r_.uniform(1.05, 1.18) * (r_.uniform(.85, 1.1) if own else 1.0)
            gate = (center[0] + far * math.cos(g), center[1] + far * math.sin(g))
            tunnels.append((_wander(center, gate, r_, wander * .25), tunnel_w * 1.3))
            chambers.append((_blob(gate, r_.uniform(330, 430), r_, .2), 'guard'))
    elif arch == 'veins':
        # Mine workings: veins branch from each base to a junction between it
        # and its neighbour, with dead-end workings off every junction. The
        # middle is a small hall at the end of the bases' own roads.
        chambers.append((_blob(center, great * .5, rng, .2, 24), 'great'))
        here, there, dig = replay(seed + 942), replay(seed + 943), replay(seed + 944)
        for a_, b_ in pairs:
            rj = here()
            mid = angle_of[a_] + math.pi / n + stray(rj)
            jr = reach * rj.uniform(.68, .84) * (rj.uniform(.8, 1.15) if own else 1.0)
            junction = (center[0] + jr * math.cos(mid), center[1] + jr * math.sin(mid))
            chambers.append((_blob(junction, rj.uniform(260, 340), rj, .3, raw=True), 'mine'))
            tunnels.append((_wander(starts[a_], junction, rj, wander * .9), tunnel_w * .72))
            tunnels.append((_wander(starts[b_], junction, there(), wander * .9), tunnel_w * .72))
            rd = dig()
            out = reach * rd.uniform(1.0, 1.12)
            end = (center[0] + out * math.cos(mid + rd.uniform(-.2, .2)), center[1] + out * math.sin(mid + rd.uniform(-.2, .2)))
            tunnels.append((_wander(junction, end, rd, wander * .6), tunnel_w * .5))
            chambers.append((_blob(end, rd.uniform(170, 240), rd, .3, raw=True), 'mine'))
    elif arch == 'caverns':
        # Natural caverns: no carved tunnels - every way is a chain of caves,
        # wide and narrow by turns, round a big rough cavern in the middle.
        chambers.append((_blob(center, great * 1.2, rng, .35, 30, raw=True), 'great'))
        chain = replay(seed + 945)
        for a_, b_ in (pairs if n > 2 else pairs[:1]):
            r_ = chain()
            line = _wander(starts[a_], starts[b_], r_, wander * 1.4)
            tunnels.append((line, 150.0))
            chambers += [(blob, 'cave') for blob in _cave_chain(line, r_)]
        spoke_chain = replay(seed + 946)
        for line, w in [tn for tn in tunnels if tn[1] == tunnel_w]:
            chambers += [(blob, 'cave') for blob in _cave_chain(line, spoke_chain(), small=120, big=300)]
        tunnels[:] = [(line, 150.0 if w == tunnel_w else w) for line, w in tunnels]
    else:
        # A dwarf city round the middle: streets and plazas. With 2 or 4 bases
        # a square grid turned with the layout; otherwise a radial plan (ring
        # streets and spokes), so every share gets the same streets.
        chambers.append((_blob(center, great * .8, rng, .12, 32), 'great'))
        span = reach * .62
        # How built-up the city is, by chance (roadmap P1.U4, "streets less busy"; ug renders 2026-12-09: twelve spokes
        # and a ring hugging the great hall cut the middle into slivers and little blocks; a 5 x 5 grid filled half a
        # map with empty streets). Its own dice, the same for every share.
        crng = random.Random(seed + 9197)
        dense_grid = crng.random() < CITY_DENSE
        inner_ring = crng.random() < CITY_INNER_RING
        all_spokes = crng.random() < CITY_DENSE
        if n in (2, 4):
            turn = (angle_of[0] if symmetric else rng.uniform(0, math.pi)) + math.pi / 4
            ca, sa = math.cos(turn), math.sin(turn)
            to_map = lambda u, v: (center[0] + u * ca - v * sa, center[1] + u * sa + v * ca)    # noqa: E731
            steps = [-span, -span / 2, 0.0, span / 2, span] if dense_grid else [-span, 0.0, span]
            grng = random.Random(seed + 9195)          # a free map's streets: some fallen in, some askew
            for v in steps:
                for line in (([to_map(-span, v), to_map(span, v)]), ([to_map(v, -span), to_map(v, span)])):
                    if own and v and grng.random() < .3 * free:
                        continue
                    if own:
                        dx_, dy_ = (grng.uniform(-.12, .12) * span * free for _ in range(2))
                        line = [(px + dx_, py + dy_) for px, py in line]
                    tunnels.append((line, tunnel_w * .7))
            for i_, u in enumerate(steps):
                for j_, v in enumerate(steps):
                    if (i_ + j_) % 2 == 0 and (u or v):
                        chambers.append((_blob(to_map(u, v), 190, rng, .12, 20), 'guard'))
        else:
            for rr in ((great * 1.35, span) if inner_ring else (span,)):
                tunnels.append(([(center[0] + rr * math.cos(k / 64 * math.tau), center[1] + rr * math.sin(k / 64 * math.tau))
                                 for k in range(65)], tunnel_w * .7))
            srng = random.Random(seed + 9190)
            for k in range(2 * n):
                if own and srng.random() < .4 * free:
                    continue                                  # a street fallen in
                if k % 2 and not all_spokes:
                    continue                                  # (only the streets out towards the bases)
                a0 = angle_of[0] + math.pi * k / n
                p0 = (center[0] + great * .7 * math.cos(a0), center[1] + great * .7 * math.sin(a0))
                p1 = (center[0] + span * math.cos(a0), center[1] + span * math.sin(a0))
                tunnels.append(([p0, p1], tunnel_w * .7))
                chambers.append((_blob(p1, 200, random.Random(seed + 947), .12, 20), 'guard'))
    layout_end = len(tunnels)           # the layout's designed ways (streets, processional roads, chains) end here
    if funnels and arch in ('crossroads', 'city'):
        # Several ways (owner, 2026-11-29: "a lot of single choke point maps"): here a base's only
        # way out was its own road to the middle - one door for every hall. A flank tunnel from
        # each base to the galleries or streets off to one side (now and then both), so every hall
        # has two ways out and neighbours can meet without going through the middle.
        net = [p for line, _ in tunnels[layout_from:] for p in resample(line, 60.0)]
        flank = replay(seed + 948)
        for i in range(n):
            r_ = flank()
            si = starts[i]
            inward = math.atan2(center[1] - si[1], center[0] - si[0])
            sides = [r_.choice((-1, 1))]
            if r_.random() < .45:
                sides.append(-sides[0])
            for side in sides:
                # It leaves by the hall's side wall, not beside the road in: two doors, not one.
                door_a = inward + side * math.radians(r_.uniform(95, 125))
                door = (si[0] + hall_r * .85 * math.cos(door_a), si[1] + hall_r * .85 * math.sin(door_a))
                best = None
                for p in net:
                    d = math.dist(si, p)
                    off = math.remainder(math.atan2(p[1] - si[1], p[0] - si[0]) - inward, math.tau) * side
                    if 600 < d < reach * 1.3 and math.radians(50) < off < math.radians(130):
                        if best is None or d < best[0]:
                            best = (d, p)
                if best is not None:
                    tunnels.append(([si] + _wander(door, best[1], r_, wander * .7), tunnel_w * .75))
    side_from = len(tunnels)
    if own and free > 0:
        # Side caves off the network: a few caverns out in the rock, each tied
        # back to the nearest hall by its own winding passage - a delving that
        # sprawls instead of a wheel (own dice).
        xrng = random.Random(seed + 9150)
        for _ in range(int(round(free * xrng.uniform(1, 3.4)))):
            a = xrng.uniform(-math.pi, math.pi)
            d = reach * xrng.uniform(.35, 1.2)
            c = (center[0] + d * math.cos(a), center[1] + d * math.sin(a))
            if min(math.dist(c, s_) for s_ in starts) < hall_r * 1.1:
                continue
            near = min([*starts, center], key=lambda p_: math.dist(p_, c))
            kind_r = xrng.choice(['cave', 'mine', 'tomb', 'cave'])
            chambers.append((_blob(c, xrng.uniform(220, 480), xrng, .3, raw=kind_r != 'tomb'), kind_r))
            tunnels.append((_wander(near, c, xrng, wander * 1.2), tunnel_w * xrng.uniform(.5, .75)))
    # Battle caverns (owner 2026-12-01: "ensure that we have nice open areas for battles as well as the corridors
    # and bridges and lakes, and side rooms"): between two neighbouring bases, partway to the middle, a broad open
    # cave with a wide passage from each - on most maps, by chance (lake and mine-working delvings measured a
    # widest clear floor of only 330-480 away from the bases; local/scratch/under_probe.py). A fair map gives every
    # gap the same one; elsewhere each gap draws its own. Own dice (seed + 9300).
    brng = random.Random(seed + 9300)
    battle_caves = []                     # (centre, radius): kept clear of pillars (below)
    descent_cut = None                    # descent: how far from the middle the rock wall between the sides starts
    battle_from = len(tunnels)
    # (descent: the battle below is certain - each side's outer way down to it is its second way to the fight)
    if n > 1 and (brng.random() < BATTLE_CAVERN_CHANCE or descent_top):
        for k in range(n):
            i, j = order[k], order[(k + 1) % n]
            if not rivals(i, j):
                continue                           # teammates share a cavern: the battles are between the sides
            g = random.Random(seed + 9301) if symmetric else random.Random(seed + 9301 + 17 * k)
            if not symmetric and g.random() > .85 and not descent_top:
                continue
            ai = math.atan2(starts[i][1] - center[1], starts[i][0] - center[0])
            aj = math.atan2(starts[j][1] - center[1], starts[j][0] - center[0])
            # between the two (two bases: on either side of the line between them, one each)
            mid = ai + math.remainder(aj - ai, 2 * math.pi) / 2 if n > 2 else ai + math.pi / 2 * (1 if k == 0 else -1)
            d = (math.dist(starts[i], center) + math.dist(starts[j], center)) / 2 * g.uniform(.55, .75)
            top_pair = bool(descent_top) and {i, j} == descent_top
            if top_pair:
                # descent: the two sides' nearest bases meet not across the wall between them but down below it, in
                # a cavern each reaches by its own way down - the front, with the great hall and the battle at the
                # bottom as the other ways (owner 2026-12-10: the wagon wheel's sides met along the top)
                d = (math.dist(starts[i], center) + math.dist(starts[j], center)) / 2 * g.uniform(.32, .45)
            c = (center[0] + d * math.cos(mid), center[1] + d * math.sin(mid))
            r = min(g.uniform(620, 900) * (1 if n <= 4 else .85), min(math.dist(c, s_) for s_ in starts) - hall_r - 140)
            if r < 380 and not (descent_top and r > 260):
                continue
            chambers.append((_blob(c, r, g, .22, 30, raw=True), 'cave'))
            battle_caves.append((c, r))
            if top_pair:
                descent_cut = d + r * .45
            for s_ in (starts[i], starts[j]):
                tunnels.append((_wander(s_, c, g, wander * .8), tunnel_w * g.uniform(.85, 1.0)))
    battle_to = len(tunnels)
    if variant == 'lake':
        # The underground lake needs a big cavern to fill, whatever the layout.
        lrng = random.Random(seed + 960)
        lake_hall = max(great, reach * lrng.uniform(.34, .44))
        # Usually a little long, now and then a long mere; turned any way.
        lake_aspect = lrng.choices([lrng.uniform(1.0, 1.3), lrng.uniform(1.3, 1.8), lrng.uniform(1.8, 2.4)],
                                   weights=[.45, .4, .15])[0]
        lake_turn = lrng.uniform(0, math.pi)
        chambers.append((_oval(center, lake_hall, lake_aspect, lake_turn, random.Random(seed + 961), .18), 'great'))
        great = lake_hall

    # --- Fit the plan to the rock (delve_plan): halls apart, rooms where there's room, tunnels dug round them ------
    from companion.generation import delve_plan
    prng = random.Random(seed + 9400)
    groups = delve_plan.team_groups(teams, n)
    team_of = {i: g for g, members in enumerate(groups) for i in members}
    if plan is None:
        # a team's bases share one great cavern on its side (owner 2026-12-03); bases alone get their own halls
        tunnels[:] = delve_plan.team_caverns(chambers, tunnels, starts, groups, center, hall_r, delving == 'dwarf', prng,
                                             (ex, ey), solid, great)
        widths = delve_plan.squeeze_halls(chambers, starts, center, hall_r, (ex, ey), team_of)
        delve_plan.alcoves(chambers, starts, center, widths, hall_r, (ex, ey), _blob, prng, team_of)
        chambers[:], dropped, moves = delve_plan.fit_rooms(chambers, starts, widths, (ex, ey), prng, mirrored=symmetric)
        tunnels[:] = delve_plan.drop_dead_ends(tunnels, chambers, dropped)          # a room not dug: no tunnel to it
        tunnels[:] = delve_plan.follow_moves(tunnels, moves)                        # a room moved: its tunnel follows
        expansion_from = len(tunnels)
        expansion = expansion_caverns(chambers, tunnels, starts, center, hall_r, (ex, ey), seed, symmetric, tunnel_w, wander,
                                      free)
        expansion_to = len(tunnels)
        if not symmetric and delving != 'dwarf':
            routable = [k for k in list(range(layout_from)) + ring_links + list(range(layout_end, len(tunnels)))
                        if tunnels[k] is not None and tunnels[k][1] != 150.0
                        and math.dist(tunnels[k][0][0], tunnels[k][0][-1]) > 1]
            # the ways between neighbours (ring links, the battle caverns' passages) stay their own ways: two lanes, not one
            distinct = set(ring_links) | set(range(battle_from, battle_to)) | set(range(expansion_from, expansion_to))
            branches = {k for k in routable if (k < layout_from and math.dist(tunnels[k][0][-1], center) > 60)
                        or side_from <= k < battle_from}
            tunnels[:] = delve_plan.route_tunnels(tunnels, routable, chambers, (ex, ey), delving == 'dwarf', prng, distinct,
                                                  branches)
        delve_plan.back_doors(tunnels, chambers, starts, groups)    # a team cavern's ways out not all from one corner
    tunnels[:] = [tn for tn in tunnels if tn is not None]
    if plan is not None:
        # Drawn whole (delve_designs): the rooms and tunnels planned above give way to the drawing. What reads them later
        # (halls' dressing, tracks, expansion caverns) gets the bases' own ground, the ways between and the widest floor.
        chambers[:], tunnels[:], battle_caves, solid[:] = [], [], [], []
        descent_top, descent_cut = None, None
        great = max(plan.great, 1.0)
        hall_r = min(hall_r, 860.0)
        chambers += [([(sx + 700 * math.cos(k * math.pi / 4 + math.pi / 8), sy + 700 * math.sin(k * math.pi / 4 + math.pi / 8))
                       for k in range(8)], 'start') for sx, sy in starts]
        tunnels += [(line, 300.0) for line in plan.routes(teams)]
        expansion = plan.open_ground(6 if n > 4 else 4)
        chambers += [([(u - w / 2, v - h / 2), (u + w / 2, v - h / 2), (u + w / 2, v + h / 2), (u - w / 2, v + h / 2)], kind)
                     for u, v, w, h, kind in plan.rooms]
    tunnels += [(line, max(270.0, tunnel_w)) for line in doors]          # (second doors: build)
    masonry = None
    if delving == 'dwarf':
        # A dwarf delving is laid out on the grid of the game's own masonry (dwarf_halls)
        from companion.generation import dwarf_halls
        if plan is not None:
            theta = 0.0
            grid_, tiles_, shrines_, halls_ = dwarf_halls.drawn(plan, doors, (ex, ey), seed)
        else:
            theta = dwarf_halls.orientation(starts, teams, center, seed)
            grid_, tiles_, tunnels[:], shrines_, halls_ = dwarf_halls.plan(chambers, tunnels, starts, center, (ex, ey),
                                                                           theta, seed, tunnel_w)
        masonry = dict(grid=grid_, tiles=tiles_, shrines=shrines_, halls=halls_, theta=theta, seed=seed,
                       set=random.Random(seed + 9953).choices(('erebor', 'blue'), weights=(.65, .35))[0])

    # --- Carve --------------------------------------------------------------------------------
    img = Image.new('L', (W, H), 0)
    if plan is not None:
        img = Image.fromarray((plan.floor_at(x, y) * 255).astype(np.uint8))
    if masonry:
        rows_, cols_ = masonry['grid'].tiles_of(x, y)
        img = masonry['tiles'][rows_, cols_]
        if plan is not None:
            img = img | plan.raw_at(x, y)
        img = Image.fromarray((img * 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    for outline, kind in chambers if plan is None else ():
        if masonry and kind not in dwarf_halls.RAW:
            continue
        draw.polygon([(px / CELL + border, py / CELL + border) for px, py in outline], fill=255)
    centre_img = Image.new('L', (W, H), 0)
    cdraw = ImageDraw.Draw(centre_img)
    for line, w in tunnels:
        pts = [(px / CELL + border, py / CELL + border) for px, py in line]
        if plan is None or line in doors:
            draw.line(pts, fill=255, width=max(3, int(w / CELL)), joint='curve')
        cdraw.line(pts, fill=255, width=1)
    chasm_img = Image.new('L', (W, H), 0)
    colonnades = []     # rows of great columns (decorate): Dwarrowdelf's, along a rift's lips
    if plan is not None:
        colonnades += plan.rows
    if variant == 'rift':
        # One rift across the whole delving, along the line between the two sides: a string of rough caverns along
        # its lips and the chasm down their middle, longer than they are so it can't be walked round.
        cdraw2 = ImageDraw.Draw(chasm_img)
        rrng = random.Random(seed + 9501)
        side_a = [starts[i] for i in range(teams[0])]
        side_b = [starts[i] for i in range(teams[0], n)]
        ca_ = (sum(p[0] for p in side_a) / len(side_a), sum(p[1] for p in side_a) / len(side_a))
        cb_ = (sum(p[0] for p in side_b) / len(side_b), sum(p[1] for p in side_b) / len(side_b))
        mid = ((ca_[0] + cb_[0]) / 2, (ca_[1] + cb_[1]) / 2)
        heading = math.atan2(cb_[1] - ca_[1], cb_[0] - ca_[0]) + math.pi / 2 + rrng.uniform(-.15, .15) * (0 if masonry else 1)
        length = math.hypot(ex, ey) * 1.05
        breadth = rrng.uniform(380, 520)
        # Its hall (or chain of caves) ends in rock short of the map's edge (RIFT_END_MARGIN): run out to the edge it
        # looked cut off - open floor and a row of columns running off the map (ug_sheet8 2026-12-09). The chasm still
        # crosses all the floor, so the rock at the hall's ends seals the way round as the edge did.
        half = breadth * .5 + 480 if delving == 'dwarf' else breadth * 1.05     # the hall's half-width / a cave's reach
        cap = 0.0 if delving == 'dwarf' else breadth * 1.05                      # beyond its end (flat / a cave)
        reach = []
        for sgn in (-1, 1):
            dx_, dy_ = sgn * math.cos(heading), sgn * math.sin(heading)
            far = length * .42
            for size, d_, p_, side in ((ex, dx_, mid[0], abs(math.sin(heading))), (ey, dy_, mid[1], abs(math.cos(heading)))):
                lo, hi = RIFT_END_MARGIN + half * side, size - RIFT_END_MARGIN - half * side
                if d_ > 1e-6:
                    far = min(far, (hi - p_) / d_ - cap)
                elif d_ < -1e-6:
                    far = min(far, (lo - p_) / d_ - cap)
            reach.append(max(far, breadth))
        lip = [(mid[0] + f * reach[f > 0] * math.cos(heading), mid[1] + f * reach[f > 0] * math.sin(heading))
               for f in (-1, -.5, 0, .5, 1)]
        if delving == 'dwarf':
            # Dwarrowdelf: a straight-walled hall along both lips, its roof held up by rows of great columns
            from shapely.geometry import LineString as _LS
            hall_ = _LS([lip[0], lip[-1]]).buffer(breadth * .5 + rrng.uniform(380, 480), cap_style=2, join_style=2)
            draw.polygon([(px / CELL + border, py / CELL + border) for px, py in hall_.exterior.coords], fill=255)
            dx_, dy_ = math.cos(heading), math.sin(heading)
            for side in (-1, 1):
                for off in (breadth * .5 + 120, breadth * .5 + 340):
                    ox, oy = -dy_ * off * side, dx_ * off * side
                    colonnades.append(((lip[0][0] + ox, lip[0][1] + oy), (lip[-1][0] + ox, lip[-1][1] + oy)))
        else:
            # (the chain as long as it once ran is still drawn on the rift's dice, unused, so the chasm after it keeps
            # its shape: a shorter chain spent fewer and moved the chasm across a hall - seed 5080, 2v3: 4 single ways)
            whole = [(mid[0] + f * length * .42 * math.cos(heading), mid[1] + f * length * .42 * math.sin(heading))
                     for f in (-1, -.5, 0, .5, 1)]
            _cave_chain(whole, rrng, small=breadth * .75, big=breadth * 1.05, step=breadth * .8)
            for cavern in _cave_chain(lip, random.Random(seed + 9503), small=breadth * .75, big=breadth * 1.05,
                                      step=breadth * .8):
                draw.polygon([(px / CELL + border, py / CELL + border) for px, py in cavern], fill=255)
        for crack in _crack(mid, heading, length, breadth, rrng)[:1]:
            cdraw2.polygon([(px / CELL + border, py / CELL + border) for px, py in crack], fill=255)
    if plan is not None and plan.deep is not None:
        chasm_img = Image.fromarray((plan.deep_at(x, y) * 255).astype(np.uint8))
    if variant == 'abyss' and plan is None:
        cdraw2 = ImageDraw.Draw(chasm_img)
        shape_seed = seed + 955
        srng = random.Random(shape_seed)
        length = srng.uniform(750, 1250) * (srng.uniform(1.4, 1.8) if srng.random() < .2 else 1.0)
        breadth = srng.uniform(200, 360)
        dist_frac = srng.uniform(.72, .85)
        for i in range(n):
            # A chasm in every share: on a fair map the same crack in every
            # wedge (one seed, laid out in the wedge's own frame); otherwise
            # each its own.
            crng = random.Random(shape_seed if symmetric else shape_seed + 13 * i)
            a = math.atan2(starts[i][1] - center[1], starts[i][0] - center[0]) + math.pi / n
            mid = (center[0] + math.dist(starts[i], center) * dist_frac * math.cos(a),
                   center[1] + math.dist(starts[i], center) * dist_frac * math.sin(a))
            # The cavern follows the rift (a string of rough caves along it),
            # not a round hall round it.
            heading = a + crng.uniform(-.3, .3)
            ends_ = [(mid[0] + sgn * length * .5 * math.cos(heading), mid[1] + sgn * length * .5 * math.sin(heading))
                     for sgn in (-1, 1)]
            for cavern in [] if masonry else [_blob(mid, length * .3, crng, .25, raw=True)] + _cave_chain([ends_[0], mid, ends_[1]], crng,
                                                                               small=length * .17, big=length * .28,
                                                                               step=length * .18):
                draw.polygon([(px / CELL + border, py / CELL + border) for px, py in cavern], fill=255)
            for crack in _crack(mid, a, length, breadth, crng):
                if masonry:                     # a cut chasm: a long square-ended shaft along the grid
                    turn_ = theta + round((a - theta) / (math.pi / 2)) * math.pi / 2
                    ca_, sa_, hl_, hb_ = math.cos(turn_), math.sin(turn_), length * .5, max(breadth * .5, 150.0)
                    crack = [(mid[0] + u_ * ca_ - v_ * sa_, mid[1] + u_ * sa_ + v_ * ca_)
                             for u_, v_ in ((-hl_, -hb_), (hl_, -hb_), (hl_, hb_), (-hl_, hb_))]
                    hall_ = [(mid[0] + u_ * ca_ - v_ * sa_, mid[1] + u_ * sa_ + v_ * ca_) for u_, v_ in
                             ((-hl_ - 300, -hb_ - 300), (hl_ + 300, -hb_ - 300), (hl_ + 300, hb_ + 300), (-hl_ - 300, hb_ + 300))]
                    draw.polygon([(px / CELL + border, py / CELL + border) for px, py in hall_], fill=255)
                cdraw2.polygon([(px / CELL + border, py / CELL + border) for px, py in crack], fill=255)
    open_mask = np.asarray(img) > 0
    # Rough the walls: noise eats into and out of the edge by up to ~60 units.
    rough = fbm(x, y, scale=160, seed=seed + 920, octaves=3)
    to_rock = distance_to(~open_mask) * CELL
    to_open = distance_to(open_mask) * CELL
    amp = 55.0
    if delving == 'dwarf':
        # planned walls stay straight; only the raw caverns where they mine keep their rough rock
        raw_img = Image.new('L', (W, H), 0)
        rdraw = ImageDraw.Draw(raw_img)
        for outline, kind in chambers:
            if kind in RAW_KINDS:
                rdraw.polygon([(px / CELL + border, py / CELL + border) for px, py in outline], fill=255)
        if plan is not None:
            raw_img = Image.fromarray(((plan.raw_at(x, y) & ~masonry['tiles'][rows_, cols_]) * 255).astype(np.uint8))
        raw_near = distance_to(np.asarray(raw_img) > 0) * CELL < 120
        amp = np.where(raw_near, 55.0, 8.0)
    signed = np.where(open_mask, to_rock, -to_open) + amp * rough
    open_mask = signed > 0

    # Rock pillars inside big open spaces (never on tunnels, starts or the hall centre).
    tunnel_core = distance_to(np.asarray(centre_img) > 0) * CELL
    start_dist = np.full((H, W), np.inf)
    for px, py in starts:
        start_dist = np.minimum(start_dist, np.hypot(x - px, y - py))
    # Sparse, distinct rock pillars: only the peaks of a broad noise field.
    pillar_noise = fbm(x, y, scale=340, seed=seed + 930, octaves=1)
    pillars = (pillar_noise > (.42 if variant == 'halls' else .52)) & (tunnel_core > 200)
    pillars &= (start_dist > hall_r + 60) & (np.hypot(x - center[0], y - center[1]) > great * .55)
    if delving == 'dwarf':
        pillars &= raw_near          # carved halls have columns, not living rock (decorate)
    for (bx, by), br in battle_caves:
        pillars &= np.hypot(x - bx, y - by) > br * .7      # a battle cavern's floor stays open (a pillar or two at its edge)
    open_mask &= ~pillars
    for px_, py_, pr_ in solid:                     # the pillars left standing in a base's hall
        open_mask &= np.hypot(x - px_, y - py_) > pr_ * (1 + .25 * rough)
    if descent_top:
        # Descent: a wall of living rock between the two sides, from the top of the delving down to just above its
        # middle, so the sides - side by side up there, a hall's wall apart - meet only below, in the great hall, the
        # lake or the battle (owner 2026-12-10: the wagon wheel's sides met along the top and "a lot of the map will
        # not be used"). Whatever the plan dug across it is left as rock; floor it cuts off is filled below.
        i_, j_ = sorted(descent_top)
        ai_ = math.atan2(starts[i_][1] - center[1], starts[i_][0] - center[0])
        aj_ = math.atan2(starts[j_][1] - center[1], starts[j_][0] - center[0])
        spine_a = ai_ + math.remainder(aj_ - ai_, 2 * math.pi) / 2
        sx_, sy_ = math.cos(spine_a), math.sin(spine_a)
        along_ = (x - center[0]) * sx_ + (y - center[1]) * sy_
        bend_ = 160 * fbm(x, y, scale=520, seed=seed + 977, octaves=2)       # living rock, not a ruled line
        # Midway between the two sides' bases, however far out each stands: ruled from the middle it ran through the yard
        # of one that stood nearer or farther than the other (2026-12-25).
        side_ = [np.min([np.hypot(x - starts[k_][0], y - starts[k_][1]) for k_ in range(n) if team_at[k_] == team_at[b_]],
                        axis=0) for b_ in (i_, j_)]
        across_ = np.abs((side_[0] - side_[1]) / 2 - .5 * bend_)
        cut_ = descent_cut if descent_cut is not None else great * 1.25 + DESCENT_SPINE_GAP
        spine_wall = (along_ > cut_) & (across_ < DESCENT_SPINE * (1 + .2 * rough))
        open_mask &= ~spine_wall
    # Nothing dug that no one can reach (owner 2026-12-03: "unreachable rooms"): floor cut off from every base is
    # left as rock.
    from companion.generation.fastflood import flood
    seeds_ = [(int(round(py_ / CELL)) + border, int(round(px_ / CELL)) + border) for px_, py_ in starts]
    if masonry:
        # whole tiles again after what was cut since; the raw diggings keep their rough rock
        raw_ = open_mask & (np.asarray(raw_img) > 0)
        if plan is not None:                 # (the noise roughens the digging's edge past its outline)
            raw_ = open_mask & ~masonry['tiles'][rows_, cols_] & (distance_to(np.asarray(raw_img) > 0) * CELL < 90)
        margin_ = (x > 300) & (y > 300) & (x < ex - 300) & (y < ey - 300)
        squared, masonry['tiles'] = dwarf_halls.square(masonry['grid'], x, y,
                                                             open_mask & margin_ & (True if plan is None else ~raw_))
        open_mask = squared | dwarf_halls.meet(masonry['grid'], x, y, masonry['tiles'], raw_)
    reached = flood(open_mask, seeds_)
    if reached.any():
        open_mask &= reached

    # Rock too thin to stand as a wall is dug away: a sliver left between two ways rises only a step or two (the walls
    # climb over 45, below) yet was painted as solid rock, so it lay on the floor like a black hole (g873, visual
    # survey 2026-12-24). Walls the dwarves cut are thin on purpose and stay.
    depth_into_rock = distance_to(open_mask) * CELL
    heart = depth_into_rock >= SLIVER
    if heart.any():
        thin = ~open_mask & (distance_to(heart) * CELL > SLIVER + 5)
        if delving == 'dwarf':
            thin &= raw_near & (~squared if masonry else True)
        open_mask |= thin

    # Heights: floor with a little texture, walls rising steeply to the rock mass.
    depth_into_rock = distance_to(open_mask) * CELL
    crown = fbm(x, y, scale=700, seed=seed + 940, octaves=3)
    z = FLOOR + 2.5 + 1.5 * fbm(x, y, scale=220, seed=seed + 941, octaves=2)   # always above a lake's water plane
    z = np.where(open_mask, z, FLOOR + smoothstep(0, 45, depth_into_rock) * (WALL_HEIGHT + 30 * crown))
    if masonry:                             # the rock behind the masonry: sheer, and as high as its pieces stand
        z = np.where(open_mask, z, FLOOR + smoothstep(0, 16, depth_into_rock) * dwarf_halls.WALL_TOP)
    rock = ~open_mask

    abyss = np.zeros((H, W), bool)
    water_level = None
    fords = []
    falls = []          # waterfalls for decorate(): into the lake off the walls, into the abyss off its lips
    bridges = []        # (bank, bank): stone bridges over a chasm or the lake (seat_bridges)
    bridge_objects = []
    deck = np.zeros(z.shape, bool)
    if variant in ('abyss', 'rift'):
        crack = (np.asarray(chasm_img) > 0)
        signed_crack = np.where(crack, distance_to(~crack), -distance_to(crack)) * CELL
        crack = (signed_crack + (0 if masonry else 40) * fbm(x, y, scale=120, seed=seed + 956, octaves=2)) > 0
        if masonry:
            crack = dwarf_halls.square(masonry['grid'], x, y, crack)[0]
        crack &= open_mask & (start_dist > hall_r + 100)
        # Bridges: few, and well placed. Every patch where a chasm cuts a
        # tunnel is a candidate; each is judged as a bridge would stand there -
        # straight across the chasm (square to its length, not along an
        # edge), floor to floor just outside its lips, over the deep for most
        # of its length, 120-600 long - and ranked: a good span, on a main
        # route. Only the best few are built, as many as the delving's style
        # allows (a polished dwarf city more, rough natural caverns hardly
        # any); at every other crossing the chasm stops short of the tunnel,
        # a natural rock passage. On a fair map a crossing is chosen for every
        # share or none. The deck is the only way across (seat_bridges); one
        # that can't be seated is a plain rock causeway instead.
        spine = np.zeros(crack.shape, bool)
        crossing = crack & (tunnel_core < 110)
        side_w = tunnel_w * .8
        lines = [(resample(line, 20.0), abs(w - side_w) > 1) for line, w in tunnels]
        per_share = dict(city=1.0, crossroads=1.0, ring=1.0, veins=.6, caverns=.25).get(arch, .6)
        if variant == 'rift' and delving == 'dwarf':
            per_share = 0.0          # over a dwarf rift only thin spans of living rock, as at Khazad-dum: no built bridges
        if plan is not None:
            per_share = 2.0          # a drawn chasm's crossings are few already: each a bridge where one seats
        from collections import deque
        seen = np.zeros(crossing.shape, bool)
        candidates = []
        for r0_, c0_ in zip(*np.nonzero(crossing)):
            if seen[r0_, c0_]:
                continue
            q, cells = deque([(r0_, c0_)]), []
            seen[r0_, c0_] = True
            while q:
                r_, c_ = q.popleft()
                cells.append((r_, c_))
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    rr_, cc_ = r_ + dr, c_ + dc
                    if 0 <= rr_ < H and 0 <= cc_ < W and crossing[rr_, cc_] and not seen[rr_, cc_]:
                        seen[rr_, cc_] = True
                        q.append((rr_, cc_))
            mx = float(np.mean([x[rc] for rc in cells]))
            my = float(np.mean([y[rc] for rc in cells]))
            entry = dict(at=(mx, my), cells=cells, ends=None)
            candidates.append(entry)
            reach_ = max(math.hypot(x[rc] - mx, y[rc] - my) for rc in cells)
            if len(cells) < 6 or reach_ > 330:
                continue                  # a speck, or a tunnel running along the chasm: no bridge there
            # The chasm's lie here (principal axis of the chasm round the
            # crossing): the bridge goes square across it.
            near = crack & (np.hypot(x - mx, y - my) < 380)
            cy_, cx_ = np.nonzero(near)
            if len(cy_) < 10:
                continue
            pts_ = np.stack([cx_ - cx_.mean(), cy_ - cy_.mean()])
            evals, evecs = np.linalg.eigh(pts_ @ pts_.T)
            along_ax = evecs[:, 1]
            ang = math.atan2(along_ax[0], -along_ax[1])       # square to the chasm's length
            ends, over = [], 0
            for sign in (1, -1):
                for d in np.arange(10.0, 700.0, 10.0):
                    qx, qy = mx + sign * d * math.cos(ang), my + sign * d * math.sin(ang)
                    r_, c_ = int(round(qy / CELL)) + border, int(round(qx / CELL)) + border
                    if not (0 <= r_ < H and 0 <= c_ < W):
                        break
                    if crack[r_, c_]:
                        over += 1
                    elif open_mask[r_, c_]:
                        ends.append((mx + sign * (d + 50) * math.cos(ang), my + sign * (d + 50) * math.sin(ang)))
                        break
                    else:
                        break                                 # into the cavern wall: no bank here
            if len(ends) < 2:
                continue
            span = math.dist(ends[0], ends[1])
            if not 120 <= span <= 600 or over * 10.0 < .7 * (span - 100):
                continue
            main = any(is_main and min(math.dist((mx, my), p) for p in pts) < 140 for pts, is_main in lines)
            entry.update(ends=ends, score=-abs(span - 350) / 350 + (1.0 if main else 0) + .3 * over * 10.0 / span,
                         ring=round(math.dist((mx, my), center) / 60))
        # Choose: on a fair map by crossings that recur in every share (same
        # distance from the middle), so every base gets the same bridges.
        good = [c for c in candidates if c['ends']]
        allowed = max(0, int(round(per_share * n))) if symmetric else max(0, int(round(per_share * n * .8)))
        chosen = []
        if symmetric:
            groups = {}
            for c in good:
                groups.setdefault(c['ring'], []).append(c)
            for ring_, group in sorted(groups.items(), key=lambda kv: -max(c['score'] for c in kv[1])):
                if len(group) == n and len(chosen) + n <= max(allowed, n if per_share >= .5 else 0):
                    chosen += group
        else:
            for c in sorted(good, key=lambda c: -c['score']):
                if len(chosen) >= allowed:
                    break
                if all(math.dist(c['at'], o['at']) > 900 for o in chosen):
                    chosen.append(c)
        for c in chosen:
            bridges.append(tuple(c['ends']))
        bridges, dropped = check_bridges(z, bridges, crack, border)
        # Everywhere else the chasm stops short of the tunnel (all along the
        # patch it shared with the tunnel, however long).
        left = np.zeros(crack.shape, bool)
        for c in candidates:
            if any(c is o for o in chosen):
                continue
            rows_, cols_ = zip(*c['cells'])
            left[list(rows_), list(cols_)] = True
        if left.any():
            # (across a rift the way over is a narrow causeway of living rock, Khazad-dum's kind: single file)
            crack &= ~((tunnel_core < (75 if variant == 'rift' else 160)) & (distance_to(left) * CELL < 260))
        if masonry:
            crack &= dwarf_halls.square(masonry['grid'], x, y, crack, share=.8)[0]
        abyss = crack & ~spine
        fords = []
        depth_ = RIFT_DEPTH if variant == 'rift' and dwarrowdelf else ABYSS_DEPTH   # Dwarrowdelf's rift: deeper still
        z = np.where(abyss, FLOOR - depth_ * smoothstep(0, abyss_ramp(depth_), distance_to(~abyss) * CELL), z)
        carved = z
        z, deck, bridge_objects, filled = seat_bridges(z, x, y, bridges, abyss, open_mask & ~abyss, FLOOR - 60.0,
                                                       border)
        seated = {o[7] for o in bridge_objects}
        dropped += [ab for ab in bridges if ab not in seated]
        if dropped and symmetric:                           # fair: every share the same crossing
            z, deck, filled, bridge_objects, dropped = carved, deck & False, filled & False, [], bridges + dropped
        for a_, b_ in dropped:                              # a rock causeway instead
            spine |= _causeway(x, y, a_, b_, seed, cut=bool(masonry))
        if deck.any():
            spine &= distance_to(deck) * CELL > 40          # never into a bridge's span
        z = np.where(spine & abyss, FLOOR + 2.5, z)
        abyss &= ~spine & ~filled
        more_ = _rejoin(x, y, open_mask, abyss, deck, starts, border, seed, cut=bool(masonry)) & ~deck
        spine |= more_
        z = np.where(more_ & abyss, FLOOR + 2.5, z)
        abyss &= ~more_
        # A scrap of chasm too thin to look down into is floor: it lay there as a black dash (g2687, 2026-12-25)
        scrap = abyss & (distance_to(distance_to(~abyss) > 4) > 4.5)
        if deck.any():
            scrap &= distance_to(deck) * CELL > 60
        z = np.where(scrap, FLOOR + 2.5, z)
        abyss &= ~scrap
        # Falls into the dark: a few thin streams pour off the chasms' lips,
        # away from the bridges and the halls, at least 550 apart. Each hangs
        # on the side wall from the lip and ends FALL_INTO_DARK down, where the
        # wall has turned black: the water simply goes on falling, out of sight.
        frng = random.Random(seed + 975)
        inside = distance_to(~abyss) * CELL
        lip = (abyss & (np.abs(z - (FLOOR - FALL_INTO_DARK)) < 18) & (tunnel_core > 200)
               & (start_dist > hall_r + 150))
        rows, cols = np.nonzero(lip)
        order = list(range(len(rows)))
        frng.shuffle(order)
        gy, gx = np.gradient(inside)
        want = frng.randint(2, 4)
        for k in order:
            if len(falls) >= want:
                break
            r_, c_ = rows[k], cols[k]
            px, py = float(x[r_, c_]), float(y[r_, c_])
            if any(math.dist((px, py), (f['x'], f['y'])) < 550 for f in falls):
                continue
            towards = math.atan2(-gy[r_, c_], -gx[r_, c_])          # back towards the lip it pours off
            falls.append(dict(template=('WaterfallC02', 'WaterfallC04'), x=px, y=py, towards=towards,
                              drop=FALL_INTO_DARK, water=None))
    elif variant == 'lake':
        water_level = FLOOR - 1.0
        d = np.hypot(x - center[0], y - center[1])
        lake_r = great * .82
        warp = 1 + .25 * fbm(x, y, scale=300, seed=seed + 950, octaves=2)
        du, dv = x - center[0], y - center[1]
        lu = du * math.cos(lake_turn) + dv * math.sin(lake_turn)
        lv = -du * math.sin(lake_turn) + dv * math.cos(lake_turn)
        u = np.hypot(lu / lake_aspect ** .5, lv * lake_aspect ** .5) / (lake_r * warp)
        u = np.where(start_dist < hall_r * .9, 9.0, u)          # never into a base's hall
        if masonry:                                             # a cut basin, not a shore
            basin = dwarf_halls.square(masonry['grid'], x, y, u < 1, floor=3)[0]
            u = np.where(basin, np.clip(1 - distance_to(~basin) * CELL / lake_r, 0, .999),
                         1 + distance_to(basin) * CELL / lake_r)
        bed = _bed(water_level, np.clip(1 - u, 0, 1) * lake_r, 14.0, shelf=28.0, drop=60.0)
        # No causeways: the lake is deep all across, with a small island in
        # the middle (a shrine where the bridges meet). Each tunnel reaches
        # the shore and crosses on a stone bridge over the deep (seat_bridges).
        isle_r = max(170.0, lake_r * .16)
        isle = np.hypot(x - center[0], y - center[1]) < isle_r * (1 + .12 * fbm(x, y, scale=120, seed=seed + 951, octaves=2))
        spine = np.zeros(z.shape, bool)
        # How many bridges cross to the island, by chance: usually one from
        # each base's tunnel, sometimes a second from the shore between, now
        # and then none (where the delving has other ways round - then no island).
        brng = random.Random(seed + 952)
        per = brng.choices([1, 2, 0], weights=[.72, .18, .10 if arch != 'crossroads' else 0])[0]
        shore_rng = replay(seed + 953) if symmetric else (lambda: brng)

        def shore_at(ang):
            """The lake's shore along a direction from the middle (dry floor just outside it)."""
            for rr in np.arange(isle_r, lake_r * 3, 10.0):
                c_ = int(round((center[0] + rr * math.cos(ang)) / CELL)) + border
                r_ = int(round((center[1] + rr * math.sin(ang)) / CELL)) + border
                if not (0 <= r_ < H and 0 <= c_ < W):
                    return None
                if u[r_, c_] >= 1:
                    q_ = (center[0] + (rr + 50) * math.cos(ang), center[1] + (rr + 50) * math.sin(ang))
                    rq, cq = int(round(q_[1] / CELL)) + border, int(round(q_[0] / CELL)) + border
                    return q_ if 0 <= rq < H and 0 <= cq < W and open_mask[rq, cq] else None
            return None
        met = []            # the ways already crossing: a tunnel close by one uses it, round the shore
        for line in spokes if per else []:
            pts = resample(line, 10.0)
            ends = [p for p in pts if math.hypot(p[0] - center[0], p[1] - center[1]) > lake_r * .5]
            if not ends:
                continue
            q_ = min(ends, key=lambda p: math.hypot(p[0] - center[0], p[1] - center[1]))
            ang = math.atan2(q_[1] - center[1], q_[0] - center[0])
            angles = [ang] + ([ang + math.pi / max(n, 2) * shore_rng().uniform(.45, .75)] if per == 2 else [])
            for a2 in angles:
                # (fifteen tunnels each had a crossing of their own: more causeway than lake, 2026-12-24)
                if not symmetric and any(abs(math.remainder(a2 - o, math.tau)) < .75 for o in met):
                    continue
                a_ = shore_at(a2)
                if a_ is None:
                    continue
                met.append(a2)
                b_ = (center[0] + (isle_r - 40) * math.cos(a2), center[1] + (isle_r - 40) * math.sin(a2))
                bridges.append((a_, b_))
        if not bridges:
            isle = np.zeros(z.shape, bool)
        lake = (u < 1) & open_mask & ~isle
        z = np.where(lake, bed, z)
        z = np.where(isle & (u < 1.1), np.maximum(z, FLOOR + 2.5), z)
        bridges, dropped = check_bridges(z, bridges, lake, border)
        before = z
        z, deck, bridge_objects, filled = seat_bridges(z, x, y, bridges, lake, open_mask & ~lake, water_level - 9.0,
                                                       border)
        seated = {o[7] for o in bridge_objects}
        dropped += [ab for ab in bridges if ab not in seated]
        if dropped and symmetric:                           # fair: every share the same crossing
            z, deck, filled, bridge_objects, dropped = before, deck & False, filled & False, [], bridges + dropped
        for a_, b_ in dropped:                              # a plain rock causeway instead
            spine |= _causeway(x, y, a_, b_, seed, cut=bool(masonry))
        if deck.any():
            spine &= distance_to(deck) * CELL > 40          # never into a bridge's span
        lake &= ~spine & ~filled
        z = np.where(spine & (u < 1.1), np.maximum(z, FLOOR + 2.5), z)
        # Water squeezed thinner than ~80 between causeways (they fan out to the island like spokes) is floor, not
        # slivers of lake cracking the hub (eye review 2026-12-07); never under a bridge, which keeps its water.
        core_ = distance_to(~lake) > 4
        sliver = lake & (distance_to(core_) > 4.5) & (distance_to(deck) * CELL > 60 if deck.any() else True)
        lake &= ~sliver
        z = np.where(sliver, np.maximum(z, FLOOR + 2.5), z)
        if bridge_objects and not symmetric:
            # A bridge over a thread of water - the slot the slivers leave round its span, opening onto the lake
            # (eye review ug2 mordor_3v3_ug, U-9) - is a rock causeway instead: a bridge spans a real gap.
            thin_ = np.zeros(z.shape, bool)

            def wet_at(px_, py_):
                r_, c_ = int(round(py_ / CELL)) + border, int(round(px_ / CELL)) + border
                return 0 <= r_ < H and 0 <= c_ < W and bool(lake[r_, c_])
            for o in list(bridge_objects):
                e0, e1 = o[6][0], o[6][-1]
                L_ = math.dist(e0, e1) or 1.0
                ux_, uy_ = (e1[0] - e0[0]) / L_, (e1[1] - e0[1]) / L_
                off = BRIDGE_HALF + THIN_WATER
                over, both = 0, 0
                for f in np.arange(0, L_, 10.0):
                    px_, py_ = e0[0] + ux_ * f, e0[1] + uy_ * f
                    if not wet_at(px_, py_):
                        continue
                    over += 1
                    both += wet_at(px_ - uy_ * off, py_ + ux_ * off) and wet_at(px_ + uy_ * off, py_ - ux_ * off)
                if over and both < .3 * over:                 # water under it, but not either side: a slot
                    bridge_objects.remove(o)
                    # its edge wavers (a ruled band left the pool beside it a straight side)
                    thin_ |= _segment_dist(x, y, e0, e1) < BRIDGE_HALF + 30 + 35 * fbm(x, y, scale=70, seed=seed + 973,
                                                                                      octaves=2)
            if thin_.any():
                deck &= ~thin_
                spine |= thin_ & (u < 1.1)
                lake &= ~thin_
                core_ = distance_to(~lake) > 4
                sliver = lake & (distance_to(core_) > 4.5) & (distance_to(deck) * CELL > 60 if deck.any() else True)
                # ...and the specks of water it leaves beside it
                from companion.generation.fastflood import flood as _flood
                near_ = lake & (distance_to(thin_) * CELL < 120)
                left_ = near_.copy()
                while left_.any():
                    r0_, c0_ = np.argwhere(left_)[0]
                    bit = _flood(lake, [(int(r0_), int(c0_))])
                    left_ &= ~bit
                    if bit.sum() < 80:
                        sliver |= bit
                lake &= ~sliver
                z = np.where((thin_ & (u < 1.1)) | sliver, np.maximum(z, FLOOR + 2.5), z)
                stray = ~lake & (z < water_level + .5) & (distance_to(thin_) * CELL < 200)   # low cells it left
                if deck.any():
                    stray &= distance_to(deck) * CELL > 60
                z = np.where(stray, np.maximum(z, FLOOR + 2.5), z)
        more_ = _rejoin(x, y, open_mask, lake, deck, starts, border, seed, cut=bool(masonry)) & ~deck
        spine |= more_
        z = np.where(more_ & lake, np.maximum(z, FLOOR + 2.5), z)
        lake &= ~more_
        bridge_keep = deck | spine                          # no inlet through a bridge, its banks or a causeway
        for o in bridge_objects:
            for e in o[6]:
                bridge_keep |= np.hypot(x - e[0], y - e[1]) < BRIDGE_PAD + 30
        # Inlets: here and there the lake reaches the cavern wall in a narrow
        # arm, and a fall pours into it off the wall's top (the walls stand
        # WALL_HEIGHT over the floor - the stock falls' own 72 drop). Each
        # inlet lies midway between two tunnels into the hall, so every
        # stretch of the lake's shore keeps its way out.
        def entry(line):            # where a tunnel comes into the great hall
            q = min(line, key=lambda p_: abs(math.dist(p_, center) - great))
            return math.atan2(q[1] - center[1], q[0] - center[0])
        heads = sorted(entry(line) for line in spokes) or [0.0]
        mids = [(a + (b if b > a else b + 2 * math.pi)) / 2 for a, b in zip(heads, heads[1:] + heads[:1])]
        frng = random.Random(seed + 970)
        frng.shuffle(mids)
        want, tries = frng.randint(2, 3), []
        for m_ in mids:
            tries.append([m_ + d for d in (0, .15, -.15, .3, -.3, .45, -.45)])
        # ...and if those gaps don't give enough, any heading round the hall (each still checked against the tunnels,
        # so no inlet cuts a way out): a hall ringed by tunnels found one fall (knobs ugw-lake-0)
        tries += [[a0] for a0 in np.arange(0, 2 * math.pi, .2) + frng.uniform(0, .2)]
        inlet_half = None
        for options_ in tries:
            if len(falls) >= want:
                break
            for a in options_:
                if any(abs((a - f['towards'] + math.pi) % (2 * math.pi) - math.pi) < .6 for f in falls if 'towards' in f):
                    continue                          # not beside a fall already poured
                ca, sa = math.cos(a), math.sin(a)
                wall, run = None, 0
                for rr in np.arange(lake_r * .7, great * 2.0, 10.0):
                    c_, r_ = int((center[0] + ca * rr) / CELL) + border, int((center[1] + sa * rr) / CELL) + border
                    if not (0 <= r_ < H and 0 <= c_ < W) or not open_mask[r_, c_]:
                        run += 1
                        if run >= 15:                 # 150 of solid rock: the hall's wall, not a pillar standing in
                            wall = rr - 140.0         # the lake (60 let a fall pour off a rock islet: eye review 2026-12-07)
                            break
                    else:
                        if tunnel_core[r_, c_] < 120:
                            break                     # a tunnel lies that way: no inlet across it
                        run = 0
                if wall is not None:
                    along = (x - center[0]) * ca + (y - center[1]) * sa
                    across = -(x - center[0]) * sa + (y - center[1]) * ca
                    if inlet_half is None:
                        inlet_half = 60 + (12 if masonry else 22) * fbm(x, y, scale=90, seed=seed + 971, octaves=2)
                        inlet_bend = 0.0 if masonry else 95 * fbm(x, y, scale=420, seed=seed + 972, octaves=2)
                    if masonry:                   # cut by dwarves: a straight channel
                        inside = inlet_half - np.abs(across)
                    else:                         # worn by water: it wanders, and opens out into the lake (a strip 120
                        # wide with ruler-straight banks lay across a natural cave's floor: g434, 2026-12-25)
                        s_ = np.clip((wall - along) / max(wall - lake_r * .95, 120.0), 0, 1)
                        inside = inlet_half + 95 * s_ ** 1.4 - np.abs(across - inlet_bend * np.minimum(s_ * 2.2, 1))
                    reach_ = (along > lake_r * .6) & (along < wall + 6) & (start_dist > hall_r + 150)
                    arm = reach_ & (inside > 0) & (bool(masonry) | (tunnel_core > 95))
                    if not (arm & open_mask & bridge_keep).any():
                        break
                    wall = None                   # it would cut a bridge or its banks: the next direction
            if wall is None:
                continue
            z = np.where(arm & open_mask, np.minimum(z, water_level - (9.0 if masonry else 9.0 * np.clip(inside / 20, .35, 1))), z)
            if not masonry:                       # its banks come down to the water
                bank = reach_ & open_mask & (inside <= 0) & (inside > -50) & (tunnel_core > 95) & ~bridge_keep
                z = np.where(bank, np.minimum(z, water_level + 1.5 - inside * .4), z)
            # The fall's foot: the inlet's end, where its water meets the wall
            # (stepping back from the wall until the ground is under water).
            foot = None
            for back in np.arange(wall + 6.0, wall - 160.0, -5.0):
                c_ = int(round((center[0] + ca * back) / CELL)) + border
                r_ = int(round((center[1] + sa * back) / CELL)) + border
                if (z[r_ - 1:r_ + 2, c_ - 1:c_ + 2] < water_level - 4.0).all():     # well in the water
                    foot = back
                    break
            if foot is None:
                continue
            falls.append(dict(template=('WaterfallC01', 'WideWaterfall01', 'WaterfallC02'), x=center[0] + ca * foot,
                              y=center[1] + sa * foot, towards=a, drop=WALL_HEIGHT + 1.0, water=water_level))

    # Grottos: in each, a deep pool fills the far part of the chamber (the
    # tunnel's way through it stays dry), and a fall pours in off the far wall.
    grottos = [outline for outline, kind in chambers if kind == 'grotto']
    if grottos:
        if water_level is None:
            water_level = FLOOR - 1.0         # the floor stands above it everywhere (see z above)
        pools_ = np.zeros(z.shape, bool)
        for outline in grottos:
            gx_ = sum(p[0] for p in outline) / len(outline)
            gy_ = sum(p[1] for p in outline) / len(outline)
            rad = sum(math.dist(p, (gx_, gy_)) for p in outline) / len(outline)
            away = math.atan2(gy_ - center[1], gx_ - center[0])          # towards the map's edge
            px_, py_ = gx_ + .22 * rad * math.cos(away), gy_ + .22 * rad * math.sin(away)
            dpool = np.hypot(x - px_, y - py_) / (rad * .62 * (1 + .18 * fbm(x, y, scale=160, seed=seed + 986, octaves=2)))
            # The way through stays dry, its edge wandering in and out (a line at 130 cut the pool off ruler-straight).
            # In halls the dwarves cut, that line is what they'd have made.
            wander = 0 if masonry else 110
            way = 1 + (tunnel_core - (130 if masonry else 165) - wander * fbm(x, y, scale=120, seed=seed + 987, octaves=2)) / (rad * .62)
            dpool = np.maximum(dpool, 2 - way)
            pool = (dpool < 1) & open_mask & (tunnel_core > 95) & (start_dist > hall_r + 80)
            pbed = _bed(water_level, np.clip(1 - dpool, 0, 1) * rad * .62, 13.0, shelf=16.0, drop=30.0)
            z = np.where(pool, np.minimum(z, pbed), z)
            pools_ |= pool
            fall = _inlet(z, open_mask, tunnel_core, (px_, py_), away, 20.0, rad * 1.6, water_level, x, y, border,
                          ('WaterfallC02', 'WaterfallC01', 'WaterfallC04'))
            if fall:
                z, f = fall
                falls.append(f)
        # (a pool across the chamber's only doorway shut it: a cave troll nobody could reach, g2966, 2026-12-25)
        shut_ = pools_ | (z < water_level) | abyss
        more_ = _rejoin(x, y, open_mask, shut_, deck, starts, border, seed + 1, cut=bool(masonry)) & ~deck & pools_
        z = np.where(more_, np.maximum(z, FLOOR + 2.5), z)

    # Floor levels and ramps (floor_levels): the floor and its walls lifted together
    keep_ = deck | ((z < water_level + 1) if water_level is not None else np.zeros(z.shape, bool))
    lift_, level_plan = (plan.lift_at(x, y), 'flat') if plan is not None else floor_levels(x, y, starts, hall_r, expansion, battle_caves, center, great, keep_, falls, seed,
                                     fair=not own or free < .3, form=form)
    z = z + lift_
    if masonry and variant == 'halls' and great > 520 and random.Random(seed + 9954).random() < .75:
        # a throne's dais in the great hall, two flights of steps up (nothing stands or runs there yet)
        near_ = np.maximum(np.abs(x - center[0]), np.abs(y - center[1])) < 460
        if open_mask[near_].all() and float(np.ptp(z[near_])) < 12:
            z = dwarf_halls.dais(z, x, y, masonry['grid'], center)
            masonry['dais'] = center
    t = Terrain(z=z, x=x, y=y, sx=x, sy=y, border=border, width=width, height=height, starts=list(starts),
                start_level=FLOOR, water_level=water_level)
    t.levels = level_plan
    t.top_lift = float(lift_.max())
    t.start_dist = start_dist
    t.corridors = [line for line, _ in tunnels]
    t.fords = fords
    t.corridor_dist = tunnel_core
    t.rock = rock | abyss
    t.masonry = masonry
    t.below = True
    t.abyss = abyss
    t.chambers = chambers
    t.expansion = expansion           # (centre, radius, base): the expansion caverns (pipeline gives each something)
    t.variant = variant
    t.delving = delving
    t.cave_look = cave_looks.choose(delving, getattr(profile, 'weights', None), seed)      # (a wild cave's stone and light)
    t.falls = falls
    t.bridge_objects = bridge_objects
    t.bridges = [o[6] for o in bridge_objects]           # ramp end to ramp end (the preview draws these)
    t.deck = deck
    t.great_hall = (center, great)
    t.plan = plan
    t.raw = ~rock & ~masonry['tiles'][rows_, cols_] if masonry and plan is not None and plan.raw.any() else None
    t.spine = spine_wall if descent_top else None       # the wall between a descent's two sides (second_doors)
    t.hall_styles = hall_styles
    t.colonnades = colonnades
    t.dwarrowdelf = dwarrowdelf
    yr = random.Random(seed + 9420)                 # each base's paved yard its own size (a mirrored map: all alike)
    t.yards = [yr.uniform(330, 480)] * n if symmetric else [yr.uniform(330, 480) for _ in range(n)]
    t.layout = layout
    t.refresh()
    # worn floors (a dwarf gallery's rugs) only where the way runs between walls - not scored across an open hall
    # A gallery: rock close by, and little open floor round it (under ~55% of a 500-unit square open) - so a way
    # crossing a great hall, a Dwarrowdelf's open floor or a rift's lip isn't striped with rugs that read as long
    # shadows from the camera (eye review 2026-12-07).
    walled = (1 - smoothstep(120, 220, distance_to(t.rock) * CELL)) * (1 - smoothstep(.45, .6, _open_share(~t.rock, 25)))
    worn = (1 - smoothstep(30, 90, tunnel_core)) * walled
    t.track = worn * (smoothstep(400, 600, start_dist) * .7 + .3)
    return t


# --- Floor levels (UG4; owner 2026-12-10: "using ramps to change heights between different sections"). Every delving
# was one flat floor; the reference cave maps all have two to four levels. A plan by chance: flat; shelves (the bases'
# halls raised); terraces (three steps: the hub, the galleries and expansion caverns, the bases' halls); a sunken middle (the
# hub and battle caverns below everything else). Ramps run where a level's ground leaves it - the ways out of a hall,
# into the hub - over 380-550, so armies walk them; the bases' halls level. Near water, bridges and falls the floor
# keeps FLOOR (their heights are fitted to it); chasms go down from wherever the floor stands. Fair maps: every base the same; free ones (Natural, Wild) each its own rise.
LEVEL_PLANS = (('flat', .3), ('shelves', .35), ('terraces', .2), ('sunken', .15))
LEVEL_RISE = (40.0, 70.0)       # one level's rise
LEVEL_RAMP = (380.0, 550.0)     # a ramp's length (its steepest ~1.5x rise / length)
YARD_LEVEL = 520.0              # a base's yard: one height, no ramp in it (room to build: pipeline.BUILD_NEAR, 450 and a building)
LEVEL_KEEP = 150.0              # the floor keeps FLOOR this close to water, chasms, bridges and falls (then ramps)
FORCE_LEVELS = None             # tests: this plan
LEVEL_WORDS = dict(shelves='raised bases', terraces='terraces', sunken='sunken middle')   # the realm line


def floor_levels(x, y, starts, hall_r, expansion, battle_caves, center, great, keep, falls, seed, fair, form=None):
    """The rise of the floor over FLOOR everywhere (0 = FLOOR): (lift, plan). `keep` = cells whose height must stay
    (water, the abyss, bridge decks); `fair` = every base the same rise."""
    rng = random.Random(seed + 9900)
    kinds = [k for k, _ in LEVEL_PLANS]
    weights = [w for _, w in LEVEL_PLANS]
    if form == 'descent':
        weights = [.15, .2, .25, .4]          # the descent: every way running down to the middle, more often
    plan = FORCE_LEVELS if FORCE_LEVELS in kinds else odds.draw('ug_levels', kinds, weights, rng)
    if plan == 'flat':
        return np.zeros(x.shape), plan
    rise = rng.uniform(*LEVEL_RISE)
    ramp = rng.uniform(*LEVEL_RAMP)
    n = len(starts)
    base_rise = [rise] * n if fair else [rise * rng.uniform(.6, 1.25) for _ in range(n)]
    if plan == 'shelves':
        default, exp_rise = 0.0, 0.0
    elif plan == 'terraces':                     # three steps: the middle, the galleries and caverns, the bases
        rise *= .8
        default, exp_rise = rise, rise
        base_rise = [b * .8 + rise for b in base_rise]
    else:                                        # sunken: everything but the middle a level up
        default, exp_rise = rise, rise
        base_rise = [max(b, rise) for b in base_rise]

    down = ramp * max(1.0, max(default, exp_rise) / rise)     # the way down to the middle drops the whole height

    def inside(cx, cy, r, length=ramp):
        """1 within r of (cx, cy), falling to 0 over `length` beyond (a wobbly edge, not a drawn circle)."""
        d = np.hypot(x - cx, y - cy) + 40 * gradient_noise(x, y, scale=300, seed=seed + 9901)
        return 1 - smoothstep(r, r + length, d)

    lift = np.full(x.shape, default)
    for c, rr, _ in expansion or ():
        if exp_rise != default:
            w = inside(c[0], c[1], rr * .9)
            lift = lift * (1 - w) + exp_rise * w
    hub = inside(center[0], center[1], great, down)
    for (bx, by), br in battle_caves:
        hub = np.maximum(hub, inside(bx, by, br * .9, down))
    lift *= 1 - hub
    # bridges, water and falls keep their height (the chasms simply go down from wherever the floor stands)
    near = distance_to(keep) * CELL if keep.any() else np.full(x.shape, np.inf)
    for f in falls or ():
        near = np.minimum(near, np.hypot(x - f['x'], y - f['y']) - 120)
    held = smoothstep(LEVEL_KEEP, LEVEL_KEEP + ramp * max(1.0, max(base_rise) / rise), near)
    # last, the bases' halls: level out past their farm rings (their pads are levelled to the ground round them - on
    # a slope they cut steps into it), the ramps in the ways out
    flat_r = max(hall_r, FARM_RINGS[-1][1] + 120.0)
    # Each yard on one level: halls side by side meet halfway (the last one laid ran its ramp into its neighbour's yard),
    # and a yard near water is lowered as a whole, its ramp outside it (2026-12-25)
    off = [np.hypot(x - sx, y - sy) for sx, sy in starts]
    nearest = np.min(off, axis=0)
    share = [1 - smoothstep(0, 300, d - nearest) for d in off]
    rises = sum(k * b for k, b in zip(share, base_rise)) / np.maximum(sum(share), 1e-6)
    w = np.max([inside(sx, sy, flat_r) for sx, sy in starts], axis=0)
    lift = lift * (1 - w) + rises * w
    for d in off:
        yard = d < YARD_LEVEL
        k = 1 - smoothstep(YARD_LEVEL, YARD_LEVEL + ramp, d)
        held = np.minimum(held, held * (1 - k) + float(held[yard].min()) * k)
    return lift * held, plan


def _open_share(open_, half):
    """The share of open cells in the (2*half+1)-cell square round each cell (a box mean by summed tables)."""
    a = np.pad(open_.astype(np.float64), half, mode='edge')
    s = a.cumsum(0).cumsum(1)
    s = np.pad(s, ((1, 0), (1, 0)))
    k = 2 * half + 1
    h, w = open_.shape
    tot = s[k:k + h, k:k + w] - s[:h, k:k + w] - s[k:k + h, :w] + s[:h, :w]
    return tot / (k * k)


def _crack(mid, angle, length, breadth, rng):
    """A chasm outline: a jagged rift that is widest in the middle and
    pinches out to points at both ends, with a branch or two splitting off -
    the shape of a real fissure, not a drawn bar. Returns polygons (world)."""
    def rift(origin, heading, span, width, steps=18, jag=.35):
        ca, sa = math.cos(heading), math.sin(heading)
        nx, ny = -sa, ca
        left, right, spine = [], [], []
        drift = 0.0
        snake = rng.uniform(0, .09) * span                          # a slow meander, more or less
        waves, phase = rng.uniform(.8, 2.2), rng.uniform(0, math.tau)
        for k in range(steps + 1):
            f = k / steps * 2 - 1                                    # -1 .. 1 along the rift
            drift += rng.uniform(-1, 1) * span * .03
            drift *= .85
            drift_s = drift + snake * math.sin(f * math.pi * waves + phase)
            along = f * span / 2
            cx = origin[0] + along * ca + drift_s * nx
            cy = origin[1] + along * sa + drift_s * ny
            w = width / 2 * max(0.0, 1 - f * f) ** .6 * (1 + rng.uniform(-jag, jag))
            sk = rng.uniform(-.25, .25) * w                         # the two lips don't mirror each other
            left.append((cx + nx * (w + sk), cy + ny * (w + sk)))
            right.append((cx - nx * (w - sk), cy - ny * (w - sk)))
            spine.append((cx, cy))
        return left + right[::-1], spine

    bend = rng.uniform(-.35, .35)
    main, spine = rift(mid, angle + bend * .3, length, breadth)
    polys = [main]
    for _ in range(rng.choices((0, 1, 2, 3), weights=(.2, .45, .25, .1))[0]):     # tributaries, by chance
        k = rng.randrange(len(spine) // 4, 3 * len(spine) // 4)
        side = rng.choice((-1, 1))
        heading = angle + side * rng.uniform(.6, 1.1)
        span = length * rng.uniform(.3, .45)
        base = spine[k]
        origin = (base[0] + math.cos(heading) * span * .45, base[1] + math.sin(heading) * span * .45)
        branch, _ = rift(origin, heading, span, breadth * rng.uniform(.4, .6), steps=10)
        polys.append(branch)
    return polys


def camera_ground(top_lift=0.0):
    """(cameraGroundMinHeight, cameraGroundMaxHeight) keeping the camera's
    ground level on the hall floor, so walls never lift it - up to the
    highest floor level (floor_levels), so a raised shelf has its own."""
    return FLOOR - 10.0, FLOOR + 25.0 + top_lift


# Solid rock (the tops between halls) and the abyss's depths are pure black, as on every reference cave map (EA's Blue
# Mountains and the 1.09 Moria/Deepforge/Grubdeep/Deep Vein maps all paint them ParkingLotType1a): the halls read as
# carved out of the dark. Painted rock looked like an open meadow from the camera (U-13).
UNDERGROUND_PALETTE = dict(bed='RocksMud05', shore='RocksMud05', grass='RockMordor07', grass_alt='DirtMordor03',
                           grass_lush='RocksMud05', litter='StoneErebor08', field='StoneErebor05', dirt='StoneDG01',
                           track='StoneErebor05', rock='ParkingLotType1a', snow='ParkingLotType1a', cliff='CliffErebor03')


KIND_PALETTE = {
    # worked stone: Erebor floors, rugs on the paved ways, Erebor walls
    'dwarf': dict(bed='RocksMud05', shore='StoneErebor02', grass='StoneErebor05', grass_alt='StoneErebor08',
                  grass_lush='StoneErebor10', litter='StoneErebor12', field='StoneErebor12', dirt='DirtIronHills01',
                  track='RugErebor01', rock='ParkingLotType1a', snow='ParkingLotType1a', cliff='CliffErebor03'),
    # filth and black rock: Mordor dirt and mud, Morgul rock
    'goblin': dict(bed='RocksMordorMud02', shore='RocksMordorMud01', grass='DirtMordor03', grass_alt='RocksMordorMud01',
                   grass_lush='RocksMordorMud03', litter='DirtMordor08', field='DirtMordor01', dirt='DirtMordor01',
                   track='DirtMordor01', rock='ParkingLotType1a', snow='ParkingLotType1a', cliff='CliffMordor05'),
    # bare living rock: mud, Iron Hills dirt, a dark stone hall (RockIronHills01 has tufts of grass drawn on it, and
    # DirtIronHills02 is so pale that the base's floor shone like chalk: seen 2026-12-24)
    'natural': dict(bed='RocksMud05', shore='SandType3Wet', grass='DirtIronHills01', grass_alt='RocksMud05',
                    grass_lush='DirtIronHills03', litter='StoneDG01', field='StoneDG01', dirt='RocksMud05',
                    track='DirtIronHills03', rock='ParkingLotType1a', snow='ParkingLotType1a', cliff='CliffIronHills02'),
}


# Mordor's burnt orange dirt was the second ground of every goblin cave, a quarter of the floor in hard-edged blotches
# that read as lava (seen on every one, 2026-12-24): now and then it still is, a scorched cave.
SCORCHED_ODDS = .15


def palette(eco, kind=None, seed=0, look=None, ore=False):
    """Swap the resolved ecology's terrain palette for the delving's own stone (KIND_PALETTE, and a wild cave's `look`:
    cave_looks.LOOKS). `ore`: a mine is being worked there (dwarf_halls._ore)."""
    from companion.biomes import ecology as ecology_module
    names, index = [], {}
    pal = dict(UNDERGROUND_PALETTE)
    pal.update(KIND_PALETTE.get(kind, {}))
    if ore:
        pal['shore'] = 'DirtErebor01'            # (halls drawn whole hold no water: the role is free)
    if kind == 'goblin' and random.Random(seed + 9417).random() < SCORCHED_ODDS:
        pal['grass_alt'] = 'DirtMordor06'
    if look in cave_looks.LOOKS and cave_looks.LOOKS[look]['palette']:
        pal.update(cave_looks.LOOKS[look]['palette'])
    for role in ecology_module.TEXTURE_ROLES:
        name = pal.get(role)
        if name and not ecology_module._installed_texture(name):
            name = UNDERGROUND_PALETTE.get(role)
        if name and ecology_module._installed_texture(name):
            if name in names and role != 'cliff':
                index[role] = names.index(name)
                continue
            index[role] = len(names)
            names.append(name)
    for role in ecology_module.TEXTURE_ROLES:
        index.setdefault(role, index.get('rock', 0))
    eco.textures, eco.role_index, eco.snowline = names, index, None
    return eco


def paint_labels(t, eco, seed):
    """Floor, paving, worn tunnel floors, rough rock, walls and the abyss."""
    ri = eco.role_index
    px, py = t.x, t.y
    if getattr(t, 'delving', None) != 'dwarf':
        # A wild cave's floor changes in crooked patches: plain noise keeps to its grid, and left squares of dark ground
        # with straight sides and corners, right only in a dwarf hall (visual survey, 2026-12-24).
        px = t.x + 130 * fbm(t.x, t.y, scale=210, seed=seed + 984, octaves=3)
        py = t.y + 130 * fbm(t.x, t.y, scale=210, seed=seed + 985, octaves=3)
    mid = fbm(px, py, scale=300, seed=seed + 980, octaves=3)
    fine = fbm(t.x, t.y, scale=80, seed=seed + 981, octaves=2)
    labels = np.full(t.z.shape, ri['grass'], np.int32)
    if eco.textures[ri['grass_alt']] == 'DirtMordor06':
        # A scorched cave: glowing cracks that wander and fork over part of its floor, thicker near its middle. Sheets of
        # it were lakes of lava an army stood on, the texture's tiles plain to see (g123, visual survey 2026-12-25)
        crack = np.abs(fbm(px, py, scale=330, seed=seed + 987, octaves=4))
        heat = fbm(t.x, t.y, scale=900, seed=seed + 988, octaves=2)
        labels[crack < .022 * np.clip(1 + 5 * heat, 0, 1.8)] = ri['grass_alt']
    else:
        labels[mid > .15] = ri['grass_alt']
    bare = getattr(t, 'delving', None) in ('goblin', 'natural')
    worn = fbm(t.x, t.y, scale=130, seed=seed + 983, octaves=4) if bare else None
    if bare:            # moss, ice and cracked ground creep out from the walls and thin into flecks: plain patches of it were blots
        damp = .5 - smoothstep(20, 240, distance_to(t.rock | t.water) * CELL)
        fleck = fbm(t.x + 4000, t.y, scale=48, seed=seed + 986, octaves=2)
        labels[.5 * damp - .7 * mid + .8 * worn + .9 * fleck > .4] = ri['grass_lush']
    else:
        labels[(mid < -.25) & (fine > 0)] = ri['grass_lush']
    labels[(t.track > .35 + .1 * fine)] = ri['track']
    for k_, (sx_, sy_) in enumerate(t.starts):                  # paved yards round each fortress, each its own
        yard = (getattr(t, 'yards', None) or [430.0] * len(t.starts))[k_]
        (rs, cs), d = t.window(sx_, sy_, yard + 160)
        reach = yard + 110 * mid[rs, cs] + 50 * fine[rs, cs]
        if worn is not None:             # a bare cave has no paving: trodden ground, fraying out into the floor
            reach = yard * .5 + 210 * mid[rs, cs] + 170 * worn[rs, cs]
        labels[rs, cs][d < reach] = ri['field']
    center, great = t.great_hall
    if getattr(t, 'masonry', None):
        from companion.generation import dwarf_halls
        labels = dwarf_halls.floor_paint(t, labels, ri, t.great_hall)
        hall = np.zeros(t.z.shape, bool)
    elif getattr(t, 'delving', None) == 'dwarf':
        # a planned hall's floor: a clean octagon of laid stone, not a ragged patch (eye review 2026-12-07: a noisy
        # brown blob on the paved floor read as spilt mud)
        a_ = random.Random(seed + 982).random() * math.pi / 4
        u_ = (t.x - center[0]) * math.cos(a_) + (t.y - center[1]) * math.sin(a_)
        v_ = -(t.x - center[0]) * math.sin(a_) + (t.y - center[1]) * math.cos(a_)
        hall = np.maximum(np.maximum(np.abs(u_), np.abs(v_)), (np.abs(u_) + np.abs(v_)) / math.sqrt(2)) < great * .72
    else:
        hall = np.hypot(t.x - center[0], t.y - center[1]) < great * (
            .75 + .1 * fine if worn is None else .45 + .4 * mid + .35 * worn)
    labels[hall & ~t.rock] = ri['litter']                       # the paved great hall
    labels[t.rock] = ri['rock']
    capped = np.zeros(t.rock.shape, bool)
    if getattr(t, 'plan', None) is not None and getattr(t, 'masonry', None):
        # The tops of piers and of walls standing free in the floor are stone, cut or rough as they are: black, they were
        # open boxes (2026-12-25). Whatever hangs together with the mass of the rock is lost in the dark with it.
        from companion.generation.fastflood import flood
        thick = np.argwhere(distance_to(~t.rock) * CELL > 260)
        thin = t.rock & ~flood(t.rock, [tuple(int(v) for v in p) for p in thick])
        cut = distance_to(t.masonry['tiles'][t.masonry['grid'].tiles_of(t.x, t.y)]) <= distance_to(
            t.raw) if getattr(t, 'raw', None) is not None else np.ones(t.rock.shape, bool)
        capped = thin & cut
        labels[capped] = ri['grass_alt']
        labels[thin & ~cut] = ri['bed']
    if not getattr(t, 'masonry', None):
        # The foot of a rough wall rises gently for a step or two before it's steep enough to be cliff: bare rock, not
        # the black of solid rock (a ragged black rim ran along every cave wall: visual survey, 2026-12-24)
        floor = _spread(np.where(t.rock, np.inf, t.z), np.minimum)
        labels[t.rock & (np.abs(t.z - np.where(np.isfinite(floor), floor, 1e9)) < WALL_FOOT)] = ri['cliff']
    # (a step in the top of the rock, away from any floor, is no wall: bits of one hung in the black, g635, 2026-12-24)
    labels[(t.slope > .8) & ~capped & ~(t.rock & (distance_to(~t.rock) * CELL > 90))] = ri['cliff']
    labels[t.abyss & ((t.slope <= .8) | (t.z < FLOOR - DARK_BELOW))] = ri['snow']   # the abyss: black from part way down
    if t.water_level is not None:
        labels[t.z < t.water_level - .3] = ri['bed']
    return labels


# Free-standing columns must have a capped top: the Moria great-hall and throne columns are open shafts built to meet
# a ceiling, and from the camera above each showed a black hole at its top (eye review 2026-12-07).
DECOR = dict(
    columns=['EreborColumn01', 'BlueMtnCol'],
    throne_columns=['EreborColumn01'],
    arches=['MoriaModuleDwarvenCorridorArch'],
    torches=['GenericTorch2', 'EreborTorch'],
    remains=['MoriaSkeletonA', 'MoriaSkeletonB', 'MoriaSkeletonC', 'Skeleton', 'Bones04', 'Bones07'],
    furniture=['MoriaTableA', 'MoriaTableB', 'MoriaChairA', 'MoriaBoxA', 'MoriaBoxB', 'MoriaBoxC'],
    # (no DwarvishRuinSnow*: snow is part of those models - U-12; no MoriaRubble*: self-lit BFME1 Moria pieces that
    # glow blue like ice under the cave light - U-14)
    rubble=['BlueMtnRubble', 'BlueMtnRubble2', 'MoriaDebrisPileB'],
    ruins=['TombColumn01', 'TombColumn02', 'TombColumn03', 'TombColumn04'],
    mine=['EreborCart01', 'EreborCart03', 'EreborWheel', 'TimberPile01', 'Beams', 'LogBlock01'],
    rocks=['DarkRockGrey05', 'DarkRockGrey16', 'DarkRockGrey18', 'DarkRockGrey02', 'DarkRockGrey07', 'DarkRockGrey17'],
    sounds=['Amb_FireMoria1', 'Amb_BatSqueakSkitter1', 'Amb_DirtFall1', 'Amb_RockTumbleMedium', 'Amb_WaterTroughMoria'],
    fungus=[],   # the game has no cave fungus; the bushes that stood in for it read as grass underground (U-12)
)


KIND_DECOR = {
    'dwarf': dict(
        columns=['EreborColumn01', 'BlueMtnCol'],
        arches=['MoriaModuleDwarvenCorridorArch'], torches=['EreborTorch', 'GenericTorch2'],
        remains=['MoriaSkeletonA', 'Bones04'],
        furniture=['MoriaTableA', 'MoriaTableB', 'MoriaChairA', 'MoriaBoxA', 'MoriaBoxB', 'EreborTable01', 'EreborRack01',
                   'EreborRack02', 'EreborBBQ01'],
        rubble=['MoriaDebrisPileB', 'BlueMtnRubble', 'BlueMtnRubble2'],   # (MoriaDebrisPileA: no texture; EBMineCart*: a 400x800 scripted prop)
        mine=['EreborCart01', 'EreborCart02', 'EreborCart03', 'EreborWheel',
              'EreborWheel2', 'TimberPile01', 'Beams', 'LogBlock01', 'MoriaBucketA', 'MoriaHammerA',
              'MoriaHammerB', 'EreborCutter01'],
        banners=['EreborBanner', 'BlueMtnBanner'], treasure=['EreborGold01'], light=['BlueMtnGodRay'],
        sounds=['Amb_FireMoria1', 'Amb_WaterTroughMoria', 'Amb_DirtFall1']),
    'goblin': dict(
        columns=['TombColumn02', 'TombColumn03', 'TombColumn01', 'BlueMtnRubble'],   # the halls' columns broken
        arches=[], torches=['GenericTorch2'],
        remains=['MoriaSkeletonA', 'MoriaSkeletonB', 'MoriaSkeletonC', 'Skeleton', 'Bones04', 'Bones07', 'Cocooned02'],
        furniture=['TimberPile01', 'Beams', 'LogBlock01', 'BarricadeSharp'],
        webs=['ThickWebs01', 'ThickWebs02'], tower=['EttenmoorsGoblinKingFortressTower'],
        sounds=['Amb_BatSqueakSkitter1', 'Amb_FireMoria1', 'Amb_DirtFall1']),
    'natural': dict(
        columns=[], arches=[], torches=[], furniture=[],
        remains=['Bones04', 'Bones07'],
        # stalagmites and dark boulders; not the Iron Hills outcroppings, which are surface rock (a grassy top, snow-blue
        # spikes) and broke the feel of a cave (eye review 2026-12-07)
        rocks=['DarkRockGrey05', 'DarkRockGrey16', 'DarkRockGrey18', 'DarkRockGrey02', 'RockColumn01', 'RockColumn03',
               'RockColumn05', 'RockColumn07', 'RockColumn09', 'MordorRockClump01', 'MordorRockClump05', 'MordorRockClump09'],
        fungus=[],
        sounds=['Amb_WaterTroughMoria', 'Amb_BatSqueakSkitter1', 'Amb_DirtFall1']),
}


FALL_DROP = 72.0      # the stock small falls' drop at scale 1 (vendor docs/game/water.md)
FALL_UPSTREAM = math.pi / 2   # their upstream side (the lip) is the model's +y

# The tall props' heights at scale 1 (mapworkshop.render.footprint.bounds), so each is sized to the delving: its rock
# walls stand WALL_HEIGHT (70) over the floor, and a column three times the walls' height holds nothing up (the
# eye review, 2026-12-07: 2.2x columns 450 high over 70-high walls, casting shadows across the whole delving).
# Community Moria maps scale their columns 0.4-0.6 for the same reason.
TALL = {'EreborColumn01': 227.0, 'BlueMtnCol': 228.0, 'EreborBanner': 97.0, 'BlueMtnBanner': 97.0, 'Statue01': 88.0,
        'Statue02': 89.0, 'Statue03': 85.0, 'EreborWheel': 145.0, 'EreborWheel2': 138.0,
        'EttenmoorsGoblinKingFortressTower': 236.0, 'Lavafall01': 122.0}
STAND = {'columns': 1.6, 'banners': .95, 'statues': 1.15, 'mine': 1.15, 'tower': 2.1}   # height over WALL_HEIGHT


def fit_scale(template, times):
    """The scale that makes a tall prop `times` the walls' height (never larger than its own size), or None."""
    h = TALL.get(template)
    if not h:
        return None
    return min(1.0, times * WALL_HEIGHT / h)


WALL_RISE = 25.0        # rock that stands this much above the lowest ground within WALL_LOOK of it is a wall
WALL_LOOK = 5           # (cells)


def _spread(a, pick, steps=None):
    """Each cell's `pick` (np.minimum, np.maximum) of the values within `steps` cells (WALL_LOOK)."""
    for _ in range(steps or WALL_LOOK):
        nxt = a.copy()
        nxt[1:] = pick(nxt[1:], a[:-1]); nxt[:-1] = pick(nxt[:-1], a[1:])
        nxt[:, 1:] = pick(nxt[:, 1:], a[:, :-1]); nxt[:, :-1] = pick(nxt[:, :-1], a[:, 1:])
        a = nxt
    return a


def _raised_rock(t):
    """t.rock where the rock within WALL_LOOK cells rises at least WALL_RISE above the open floor within WALL_LOOK
    cells (a wall, a pillar) - not where it falls away below the floor (a chasm, the abyss). Kept on t."""
    raised = t.__dict__.get('_raised_rock')
    if raised is None:
        rock_top = _spread(np.where(t.rock, t.z, -np.inf), np.maximum)
        floor = _spread(np.where(t.rock, np.inf, t.z), np.minimum)
        raised = t.rock & (rock_top > floor + WALL_RISE)
        t._raised_rock = raised
    return raised


def wall_spot(t, x, y, reach=140.0, gap=(6.0, 22.0), rock=None):
    """The floor just off the nearest rock face within `reach` of (x, y): (px, py, facing), facing the way from the
    wall out into the room (radians), or None. For what hangs on a wall or stands against it: webs, banners, a lava
    fall down a chasm's side (rock = the chasm's walls). By default only rock that rises from the floor beside it
    (_raised_rock): a chasm is rock too, and webs and banners hung at its lip on nothing (2026-12-09: 36 of 126
    goblin webs more than 60 from any wall, 20 with none within 120 - local/scratch/web_audit.py)."""
    if rock is None:
        rock = _raised_rock(t)
    # Each rock mask's distance field is kept on t, with the mask itself: keyed by id() alone, a field outlived its
    # mask (a temporary ~t.abyss), the address was reused by the next mask, and that one got the wrong field - the
    # same map forged twice came out with or without its dwarf banners (FAULTS T-25).
    cache = t.__dict__.setdefault('_wall_fields', {})
    key = id(rock)
    if key not in cache or cache[key][0] is not rock:
        d = distance_to(rock) * CELL
        gy, gx = np.gradient(d)
        cache[key] = (rock, d, gx, gy)
    _, d, gx, gy = cache[key]
    (rs, cs), dist = t.window(x, y, reach)
    sub = d[rs, cs]
    ok = (sub >= gap[0]) & (sub <= gap[1]) & (dist <= reach)
    if not ok.any():
        return None
    k = np.argmin(np.where(ok, dist, np.inf))
    r, c = np.unravel_index(k, sub.shape)
    r, c = r + rs.start, c + cs.start
    nx, ny = gx[r, c], gy[r, c]
    if nx == 0 and ny == 0:
        return None
    # rows run with y and columns with x (t.x[r, c], t.y[r, c]); the gradient of the distance points away from the rock
    sy = 1.0 if t.y[min(r + 1, t.y.shape[0] - 1), c] >= t.y[r, c] else -1.0
    sx = 1.0 if t.x[r, min(c + 1, t.x.shape[1] - 1)] >= t.x[r, c] else -1.0
    return float(t.x[r, c]), float(t.y[r, c]), math.atan2(ny * sy, nx * sx)


def place_falls(m, t, seed):
    """Put the waterfalls build() planned: each a stock fall whose foot
    stands in the lower water (or the abyss's dark floor), lip turned back
    over the edge it pours from, scaled to the drop; with the waterfall's
    sound. Returns how many."""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    rng = random.Random(seed + 980)
    sound = _installed(['Amb_WaterfallMoria'])
    made = 0
    for f in getattr(t, 'falls', []):
        names = _installed(list(f['template']))
        if not names:
            continue
        ground = float(t.z[t.cell(f['x'], f['y'])])
        foot = f['water'] if f['water'] is not None else ground
        add_object(m, rng.choice(names), f['x'], f['y'], angle=f['towards'] - FALL_UPSTREAM, layer='Falls',
                   extra=[('objectPrototypeScale', 2, round(f['drop'] / FALL_DROP, 3))], z=foot - ground)
        if sound:
            add_object(m, sound[0], f['x'], f['y'], layer='Sounds')
        made += 1
    return made


def decorate(m, t, objectives, seed):
    """Columns in the great hall, arches at tunnel mouths, torches along the
    roads, chamber dressing by kind, rubble and rocks along walls."""
    from companion.biomes.ecology import _installed
    from companion.generation.features import _Builder
    rng = random.Random(seed + 990)
    delving = getattr(t, 'delving', None)
    kit = {k: _installed(v) for k, v in {**DECOR, **KIND_DECOR.get(delving, {})}.items()}
    look = getattr(t, 'cave_look', None)
    cave_looks.dress(kit, look)
    blocked = t.rock.copy() | (t.start_dist < 680)
    for x0, y0, r in objectives:
        (rs, cs), d = t.window(x0, y0, r)
        blocked[rs, cs] |= d < r
    b = _Builder(m, t, blocked, rng, seed)
    counts = {}

    def put(kind, x0, y0, layer, radius=12, angle=None, max_slope=.6, scale=None):
        names = kit.get(kind) or []
        if not names:
            return False
        name = rng.choice(names)
        if scale is None and kind in STAND:           # tall props sized to the delving's walls (TALL)
            scale = fit_scale(name, STAND[kind])
        ok = b.put(name, x0, y0, layer, radius=radius, angle=angle, max_slope=max_slope, scale=scale)
        if ok:
            counts[layer] = counts.get(layer, 0) + 1
        return ok

    halls = getattr(t, 'masonry', None)
    if halls:
        from companion.generation import dwarf_halls
        counts.update(dwarf_halls.furnish(m, t, objectives, seed))
        if halls.get('dais'):
            (rs, cs), d = t.window(*halls['dais'], 420)
            blocked[rs, cs] |= d < 420
        for p_, _ in halls['shrines']:
            (rs, cs), d = t.window(*p_, 190)
            blocked[rs, cs] |= d < 190
    # The great hall: two or three rows of columns along a random axis.
    (cx, cy), great = t.great_hall
    axis = rng.random() * math.pi
    if halls:
        axis = halls['theta']
        kit['columns'] = _installed(['EreborColumn01' if halls['set'] == 'erebor' else 'BlueMtnCol']) or kit.get('columns')
    stout = 1.55 if halls else 1.0        # the masoned halls' walls stand higher, and their columns hold a roof up
    ux, uy, vx, vy = math.cos(axis), math.sin(axis), -math.sin(axis), math.cos(axis)
    rows = rng.choice((2, 2, 3))
    spacing = rng.uniform(220, 300)
    col_scale = None
    row_gap = None
    if delving == 'dwarf':
        # a planned hall: one column design throughout, rows closer and more of them
        rows, spacing = rng.choice((2, 4, 4)), rng.uniform(190, 240)
        one = rng.choice(kit.get('columns') or [None])
        if one:
            kit['columns'] = [one]
        if getattr(t, 'dwarrowdelf', False):
            # Dwarrowdelf: the whole hall a forest of great columns, half as tall again as a hall's (2.2-2.6 times the
            # walls), in long straight rows
            rows, spacing, row_gap = 9, rng.uniform(250, 290), rng.uniform(250, 290)
            col_scale = rng.uniform(2.2, 2.6)          # times the walls' height (fit_scale), not the model's scale
    for rr in range(rows):
        off = (rr - (rows - 1) / 2) * (row_gap or rng.uniform(380, 520))
        for k in range(-9, 10):
            px, py = cx + ux * k * spacing + vx * off, cy + uy * k * spacing + vy * off
            if getattr(t, 'raw', None) is not None and t.raw[t.cell(px, py)]:
                continue                      # (no finished column where they still dig)
            if math.hypot(px - cx, py - cy) < great * .8 and t.corridor_dist[t.cell(px, py)] > (55 if col_scale else 70):
                put('columns', px, py, 'GreatHallColumns', radius=45 if col_scale else 30, angle=axis,
                    scale=col_scale and fit_scale(kit['columns'][0], col_scale * stout))
    if col_scale:
        # Dwarrowdelf: every great open floor (not the bases' halls, not the ways) stands in one forest of columns, all
        # in the same straight rows - the great hall's grid carried on through the halls beyond
        wall_d = distance_to(t.rock) * CELL
        ex_, ey_ = t.extent
        span_ = math.hypot(ex_, ey_)
        n_ = int(span_ / spacing) + 2
        for i_ in range(-n_, n_ + 1):
            for j_ in range(-n_, n_ + 1):
                px, py = cx + ux * i_ * spacing + vx * j_ * row_gap, cy + uy * i_ * spacing + vy * j_ * row_gap
                if not (100 < px < ex_ - 100 and 100 < py < ey_ - 100):
                    continue
                r_, c_ = t.cell(px, py)
                if getattr(t, 'raw', None) is not None and t.raw[r_, c_]:
                    continue
                if wall_d[r_, c_] < 150 or t.start_dist[r_, c_] < 950 or t.corridor_dist[r_, c_] < 55 or t.abyss[r_, c_]:
                    continue
                put('columns', px, py, 'GreatHallColumns', radius=45, angle=axis,
                    scale=fit_scale(kit['columns'][0], col_scale * stout))
    # ...and along a dwarf rift's lips, colonnades the length of the hall
    for a_, b_ in getattr(t, 'colonnades', []):
        for px, py in resample([a_, b_], rng.uniform(250, 280)):
            r_, c_ = t.cell(px, py)
            if t.abyss[r_, c_] or t.rock[r_, c_] or t.corridor_dist[r_, c_] < (150 if t.plan is None else 90):
                continue
            if t.plan is not None and (t.start_dist[r_, c_] < 920 or (t.raw is not None and t.raw[r_, c_]) or any(t.rock[t.cell(px + dx, py + dy)] for dx, dy in ((90, 0), (-90, 0), (0, 90), (0, -90)))):
                continue                      # (clear of the towns, and of the walls and piers)
            put('columns', px, py, 'Colonnade', radius=45, angle=math.atan2(b_[1] - a_[1], b_[0] - a_[0]),
                scale=fit_scale(kit['columns'][0], (col_scale or 2.2) * stout) if kit.get('columns') else None)
    # Fire far below (dwarf and goblin delvings): lava pouring off the abyss's lip down its side wall, and its roar.
    # Each fall hangs on the wall face and ends FALL_INTO_DARK down, where the wall has turned black - the bottom
    # is never seen (owner 2026-12-07: "black like it descends forever"). (Eye review 2026-12-07: falls set upright in
    # the chasm's middle stood out of it like posts.)
    # (Not in the built halls: from under a finished parapet one hung in the pit as a stray yellow ribbon, its foot cut
    # off against the black - g1040, 2026-12-26.)
    if t.abyss.any() and delving in ('dwarf', 'goblin') and not getattr(t, 'masonry', None) and _installed(['Lavafall01']):
        from mapworkshop.mapkit.blank import add_object
        drop = FALL_INTO_DARK
        foot_z = FLOOR - drop
        ramp = abyss_ramp(float(FLOOR - np.percentile(t.z[t.abyss], 5)))   # the side wall's width (build)
        band = t.abyss & (np.abs(t.z - foot_z) < 20)
        rows_, cols_ = np.nonzero(band)
        picks = list(range(len(rows_)))
        rng.shuffle(picks)
        lit = []
        open_lip = ~t.abyss              # (one mask for every call: wall_spot keeps its field)
        for k_ in picks:
            if len(lit) >= 14:
                break
            px, py = float(t.x[rows_[k_], cols_[k_]]), float(t.y[rows_[k_], cols_[k_]])
            if any(math.dist((px, py), q) < 320 for q in lit):
                continue
            w_ = wall_spot(t, px, py, reach=ramp, gap=(ramp * .25, ramp * .7), rock=open_lip)
            if not w_:
                continue
            here = float(t.z[t.cell(w_[0], w_[1])])
            lit.append((w_[0], w_[1]))
            # the sheet (thin along x) turned flat to the wall, its top at the lip, its foot in the dark
            add_object(m, 'Lavafall01', w_[0], w_[1], angle=w_[2], layer='AbyssFire', z=foot_z - here,
                       extra=[('objectPrototypeScale', 2, round(drop * .97 / TALL['Lavafall01'], 3))])
        for px, py in lit[::3]:
            if _installed(['Amb_FireMoria1']):
                add_object(m, 'Amb_FireMoria1', px, py, layer='AbyssFire')
        counts['AbyssFire'] = len(lit)
    # The carpets stay clear from here on: rubble, carts and barricades lay on them (21 of 61 maps, 2026-12-25)
    for a_, b_ in getattr(t, 'rugs', None) or ():
        for p_ in resample([a_, b_], 30.0):
            (rs, cs), d = t.window(*p_, 70)
            blocked[rs, cs] |= d < 70
    if halls:
        from companion.generation import hall_dress
        counts['hall_dress'] = hall_dress.halls(m, t, b, objectives, seed)
        if t.raw is not None:
            counts['mine_dress'] = hall_dress.mine(m, t, b, objectives, seed)
    # Arches where tunnels meet halls; torches along tunnels.
    for line in () if halls else t.corridors:            # (masoned halls have theirs on the walls: furnish)
        pts = resample(line, 90.0)
        for k, (px, py) in enumerate(pts):
            r, c = t.cell(px, py)
            if t.rock[r, c]:
                continue
            if k % 4 == 0:
                ax, ay = pts[max(0, k - 1)]
                bx, by = pts[min(len(pts) - 1, k + 1)]
                heading = math.atan2(by - ay, bx - ax)
                for side in (-1, 1):
                    # Walk out to the wall and hang a torch just inside it.
                    for d in range(60, 260, 20):
                        tx, ty = px - math.sin(heading) * side * d, py + math.cos(heading) * side * d
                        if t.rock[t.cell(tx, ty)]:
                            back = d - 30
                            put('torches', px - math.sin(heading) * side * back, py + math.cos(heading) * side * back,
                                'Torches', radius=40)
                            break
    if halls and t.raw is not None:
        counts['mine'] = dwarf_halls.workings(m, t, b, seed)
    # Remarkable rooms (owner 2026-12-03: "wonder when you stumble across something remarkable"): now and then one side
    # room, the most out-of-the-way, holds something - a hoard, a tomb, an old forge, a spider's den - and on a big
    # map, rarely, a second. Chosen from the remote rooms by chance; no lines are drawn to them.
    wonders = remarkable_rooms(m, t, b, rng, seed)
    t.wonders = {i: k for i, k in wonders.items()}
    counts.update({f'wonder_{k}': 1 for k in wonders.values()})
    # Chamber dressing.
    for idx_, (outline, kind) in enumerate(t.chambers):
        if kind in ('start', 'great', 'cave') or idx_ in wonders:
            continue
        cx2 = sum(p[0] for p in outline) / len(outline)
        cy2 = sum(p[1] for p in outline) / len(outline)
        rad = sum(math.dist(p, (cx2, cy2)) for p in outline) / len(outline)
        mix = dict(forge=['mine', 'mine', 'furniture', 'torches'], store=['furniture', 'furniture', 'rubble', 'torches'],
                   guard=['furniture', 'remains', 'rubble', 'torches'], mine=['mine', 'mine', 'rubble', 'torches'],
                   tomb=['ruins', 'remains', 'ruins', 'rubble'], pit=['remains', 'remains', 'rocks', 'rubble'],
                   grotto=['rocks', 'rocks', 'rubble', 'remains'])[kind]
        for _ in range(rng.randint(8, 16)):
            a, d = rng.random() * math.tau, rng.uniform(.25, .8) * rad
            put(rng.choice(mix), cx2 + d * math.cos(a), cy2 + d * math.sin(a), 'Chamber' + kind.title(), radius=18)
        if kind in ('guard', 'pit') and rng.random() < .6:
            # A goblin or orc camp round its chief's tent, open toward the nearest way in.
            from companion.generation import camps
            from companion.generation.features import _ring_walk
            ways = [k * math.tau / 16 + rng.uniform(-.1, .1) for k in range(16)]
            front = min(ways, key=lambda a: t.corridor_dist[t.cell(cx2 + 160 * math.cos(a), cy2 + 160 * math.sin(a))])
            if camps.pitch(b, rng, camps.GOBLINS if delving == 'goblin' or rng.random() < .5 else camps.ORCS,
                           cx2, cy2, front, _ring_walk, layer='GoblinCamp'):
                counts['camps'] = counts.get('camps', 0) + 1
        if kind == 'tomb':
            counts['ruins'] = counts.get('ruins', 0) + 1
        if kit['sounds']:
            from mapworkshop.mapkit.blank import add_object
            add_object(m, rng.choice(kit['sounds']), cx2, cy2, 0.0, layer='Ambience')
    # The delving's own touches: a dwarf hall's banners and light shafts, gold in its tombs; a goblin warren's webs
    # and its king's tower.
    if delving == 'dwarf':
        for outline, kind in t.chambers:
            if kind not in ('start', 'great', 'tomb', 'guard'):
                continue
            cx2 = sum(p[0] for p in outline) / len(outline)
            cy2 = sum(p[1] for p in outline) / len(outline)
            if kind in ('great', 'guard') and not halls:
                for p_ in outline[::max(1, len(outline) // 6)]:        # banners hung on the walls, facing the room
                    w_ = wall_spot(t, p_[0], p_[1], reach=160, gap=(4.0, 12.0))
                    if w_:
                        put('banners', w_[0], w_[1], 'DwarfBanners', radius=30, angle=w_[2] - math.pi / 2,
                            max_slope=1.2)
            if kind == 'great':
                for _ in range(rng.randint(1, 3)):
                    a, d = rng.random() * math.tau, rng.uniform(80, 260)
                    put('light', cx2 + d * math.cos(a), cy2 + d * math.sin(a), 'LightShafts', radius=60)
            if kind == 'tomb':
                for _ in range(rng.randint(2, 4)):
                    a, d = rng.random() * math.tau, rng.uniform(30, 140)
                    put('treasure', cx2 + d * math.cos(a), cy2 + d * math.sin(a), 'DwarfGold', radius=24)
    elif delving == 'goblin':
        for outline, kind in t.chambers:
            if kind in ('start',):
                continue
            cx2 = sum(p[0] for p in outline) / len(outline)
            cy2 = sum(p[1] for p in outline) / len(outline)
        if kit.get('tower') and rng.random() < .5:
            (gx, gy), great_r = t.great_hall
            a = rng.random() * math.tau
            put('tower', gx + great_r * .55 * math.cos(a), gy + great_r * .55 * math.sin(a), 'GoblinTower', radius=80)

    if delving in ('goblin', 'natural'):
        counts.update(cave_places(t, b, objectives, seed, delving))
        counts['cave_scenes'] = cave_scenes.place(m, t, b, objectives, seed, delving)
        counts['cave_floor'] = cave_looks.floor(t, b, objectives, seed)
    counts['webs'] = spider_webs(m, t, rng)
    # Fallen rock and rubble along the walls (fungus only if a kit ever has a real cave fungus).
    wall_band = (~t.rock) & (distance_to(t.rock) * CELL < 90) & (t.start_dist > 700) & (t.corridor_dist > 120)
    ys, xs = np.nonzero(wall_band)
    if len(ys):
        idx = np.random.default_rng(seed + 991).permutation(len(ys))[:900 if not halls else 60]
        for k in idx:
            px, py = float(t.x[ys[k], xs[k]]), float(t.y[ys[k], xs[k]])
            choice = rng.random()
            if choice < .45:
                put('rocks', px, py, 'WallRocks', radius=35, max_slope=.9)
            elif choice < .7:
                put('rubble', px, py, 'WallRubble', radius=25, max_slope=.9)
            elif choice < .78:
                put('fungus', px, py, 'CaveFungus', radius=20, max_slope=.9)
    return counts


# kind -> odds by delving (goblin, natural)
CAVE_PLACES = {'pillars': (.6, 1.3), 'beast': (.6, .9), 'diggings': (1.0, .7), 'lost camp': (.4, .8), 'graves': (.4, .5),
               'warren': (1.4, .4)}
PLACE_APART = 1000.0      # from one to the next
PLACE_ROOM = 130.0        # the floor each needs, clear of the ways, rock, water, farms and sites


def cave_places(t, b, objectives, seed, delving):
    """Things to come across on the open floors between the rooms of a wild cave: a grove of stalagmites, a great beast's
    bones, old diggings, a camp nobody came back to, forgotten graves, a goblin warren. Only the rooms' middles and the
    walls' feet were dressed, and the caves were by far the barest maps of the visual survey (2.4 of 5 against 3.9 on
    the surface, 2026-12-24). To the side of the ways and clear of bases, farms and sites; scenery only."""
    from companion.biomes.ecology import _installed
    from companion.generation import camps
    from companion.generation.features import _ring_walk
    rng = random.Random(seed + 9850)
    shut = b.blocked | t.water | t.abyss | (t.corridor_dist < 70) | (t.slope > .35)
    for x0, y0, r in objectives:
        (rs, cs), d = t.window(x0, y0, max(r, 260.0))
        shut[rs, cs] |= d < max(r, 260.0)
    room = distance_to(shut) * CELL
    rows, cols = np.nonzero((room > PLACE_ROOM) & (t.start_dist > 950))
    if not len(rows):
        return {}
    deck, spots, counts = [], [], {}
    odds = {k: w[0 if delving == 'goblin' else 1] for k, w in CAVE_PLACES.items()}
    most = rng.randint(4, 6) + len(t.starts) // 2

    def some(names):
        names = _installed(names)
        return rng.choice(names) if names else None

    def strew(names, n, lo, hi, x, y, radius, scale=(1.0, 1.0)):
        return sum(bool(b.put(some(names), x + d * math.cos(a), y + d * math.sin(a), 'CavePlace', radius=radius,
                              scale=rng.uniform(*scale) if scale != (1.0, 1.0) else None))
                   for a, d in ((rng.random() * math.tau, rng.uniform(lo, hi)) for _ in range(n)))

    for k in rng.sample(range(len(rows)), min(len(rows), 500)):
        if len(spots) >= most:
            break
        x, y = float(t.x[rows[k], cols[k]]), float(t.y[rows[k], cols[k]])
        if any(math.dist((x, y), q) < PLACE_APART for q in spots):
            continue
        if not deck:                    # every kind comes up once, likelier ones sooner, before any comes twice
            deck = sorted(odds, key=lambda n: rng.random() ** (1 / odds[n]))
        kind = deck.pop()
        size = min(1.35, float(room[rows[k], cols[k]]) / 150.0)
        if kind == 'pillars':
            stones = cave_looks.LOOKS.get(getattr(t, 'cave_look', None) or 'grey')['tall']
            ok = b.put(some(stones), x, y, 'CavePlace', radius=36,
                       scale=rng.uniform(1.0, 1.35))
            strew(stones, rng.randint(9, 16), 70, 175 * size, x, y,
                  31, (.35, .95))
            strew(['DarkRockGrey05', 'DarkRockGrey16', 'DarkRockGrey18'], 5, 50, 190 * size, x, y, 14)
        elif kind == 'beast':
            ok = b.put(some(['DragonBones']), x, y, 'CavePlace', radius=60, scale=rng.uniform(1.3, 1.9))
            strew(['GiantSkull01', 'GiantSkull02'], rng.randint(1, 3), 90, 170, x, y, 24, (1.6, 2.6))
            strew(['Bones01', 'Bones02', 'Bones04', 'Bones07', 'Skeleton'], rng.randint(6, 10), 60, 190, x, y, 14)
        elif kind == 'diggings':
            works = ['IsengardScaffolding01', 'IsengardScaffolding03', 'IsengardScaffolding05', 'IsengardScaffolding08']
            a = rng.random() * math.tau
            ok = b.put(some(works), x, y, 'CavePlace', radius=34, angle=a)
            for side in rng.sample((-1, 1), rng.randint(1, 2)):       # the works in one line, as along a seam
                b.put(some(works), x + side * 85 * math.cos(a), y + side * 85 * math.sin(a), 'CavePlace', radius=34, angle=a)
            strew(['DarkRockGrey05', 'DarkRockGrey16', 'BlueMtnRubble', 'BlueMtnRubble2'], 5, 50, 130, x, y, 16)
            strew(['EreborCart01', 'EreborCart03'], rng.randint(1, 3), 70, 150, x, y, 22)
            strew(['TimberPile01', 'Beams', 'LogBlock01'], rng.randint(3, 5), 50, 150, x, y, 14)
            strew(['GenericTorch2'], rng.randint(1, 3), 60, 130, x, y, 12)
        elif kind == 'lost camp':
            front = min((k_ * math.tau / 12 for k_ in range(12)),
                        key=lambda a: t.corridor_dist[t.cell(x + 160 * math.cos(a), y + 160 * math.sin(a))])
            ok = camps.pitch(b, rng, rng.choice((camps.HUNTERS, camps.TRAVELLERS, camps.DWARVES)), x, y, front, _ring_walk,
                             layer='CavePlace')
            strew(['Skeleton', 'Bones04'], rng.randint(3, 6), 40, 150, x, y, 12)       # none of them left
        elif kind == 'graves':
            a = rng.random() * math.tau
            ok = b.put(some(['HarlindonRuin08']), x, y, 'CavePlace', radius=36, angle=a)
            for i in range(-1, 2):
                for side in (-1, 1):
                    if rng.random() < .85:
                        along, out = i * 82, side * 95
                        b.put(some(['TombColumn01', 'TombColumn03', 'TombColumn04']), x + along * math.cos(a) - out * math.sin(a),
                              y + along * math.sin(a) + out * math.cos(a), 'CavePlace', radius=16, angle=a, scale=1.7)
            strew(['Skeleton', 'Bones07', 'BlueMtnRubble'], 4, 60, 170, x, y, 14)
        else:
            front = rng.random() * math.tau
            ok = camps.pitch(b, rng, camps.GOBLINS, x, y, front, _ring_walk, layer='CavePlace')
            strew(['Bones01', 'Bones04', 'Skeleton'], rng.randint(3, 5), 60, 170, x, y, 12)
            strew(['GenericTorch2'], 3, 90, 160, x, y, 12)
        if ok:
            spots.append((x, y))
            counts[f'cave_{kind}'] = counts.get(f'cave_{kind}', 0) + 1
    t.cave_places = spots
    return counts


WEB_REACH = 170.0     # webs stand this near a spiders' lair (the 1.09 community maps: nearly all within 170)
LOW_WEBS = ['SpiderWebs08', 'SpiderWebs09', 'SpiderWebs10', 'SpiderWebs11', 'ThickWebs04', 'ThickWebs07']   # over the floor
WALL_WEBS = ['SpiderWebs02', 'SpiderWebs03', 'SpiderWebs05', 'SpiderWebs07']                               # against rock


def spider_webs(m, t, rng):
    """Webs only where spiders live: a few low ones spun over the floor round each spider lair and, where rock is
    close by, one or two against it. (Every room of a goblin delving had four of the largest, 132 wide and 96 high,
    spider or none - owner 2026-12-23: "way too many large spiderwebs underground and they aren't used right".)"""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    low, tall = _installed(LOW_WEBS), _installed(WALL_WEBS)
    prey = _installed([f'Cocooned0{k}' for k in range(1, 8)])
    made = 0
    for o in [o for o in m.objects() if o['template'] == 'SpiderLair']:
        a0 = rng.random() * math.tau
        # (close in, over one side of it, with what it has caught: spread round the whole lair as far as 145 off they lay
        # about the bare floor like dropped nets - visual survey, 2026-12-25)
        n = rng.randint(3, 5)
        for k in range(n if low else 0):
            a, d = a0 + (k + rng.uniform(-.3, .3)) * math.tau * .6 / n, rng.uniform(66, WEB_REACH * .68)
            px, py = o['x'] + d * math.cos(a), o['y'] + d * math.sin(a)
            r_, c_ = t.cell(px, py)
            if t.rock[r_, c_] or t.water[r_, c_] or t.slope[r_, c_] > .3 or t.corridor_dist[r_, c_] < 60:
                continue
            add_object(m, rng.choice(low), px, py, angle=rng.random() * math.tau, layer='Webs')
            made += 1
            if prey and k < 3 and rng.random() < .5:
                add_object(m, rng.choice(prey), px + rng.uniform(-16, 16), py + rng.uniform(-16, 16), angle=rng.random() * math.tau, layer='Webs')
        for k in range(rng.randint(1, 2) if tall else 0):
            a = rng.random() * math.tau
            w_ = wall_spot(t, o['x'] + 90 * math.cos(a), o['y'] + 90 * math.sin(a), reach=110, gap=(8.0, 24.0))
            if w_:
                add_object(m, rng.choice(tall), w_[0], w_[1], angle=w_[2] - math.pi / 2, layer='Webs')
                made += 1
    return made


WONDERS = {   # kind -> odds by delving (dwarf, goblin, natural)
    'hoard': (.30, .30, .30), 'tomb': (.30, .10, .15), 'forge': (.30, .0, .0), 'den': (.0, .45, .45),
    'dragon': (.10, .15, .10),
}


def remarkable_rooms(m, t, b, rng, seed):
    """One rare set piece in an out-of-the-way side room (WONDERS): {chamber index: kind}. ~55% of maps hold one, a
    big one (6+ bases) now and then a second. The room's normal dressing is skipped."""
    from companion.biomes.ecology import _installed
    pick = random.Random(seed + 9800)
    n = 1 if pick.random() < .55 else 0
    if n and sum(1 for _, k in t.chambers if k == 'start') >= 6 and pick.random() < .3:
        n = 2
    if getattr(t, 'plan', None) is not None and t.plan.rooms:
        n = pick.choice((1, 2, 2, 3))          # (halls drawn whole have many chambers: more than one is worth finding)
    if not n:
        return {}
    rooms = []
    for i, (outline, kind) in enumerate(t.chambers):
        if kind in ('start', 'great', 'cave'):
            continue
        cx, cy = sum(p[0] for p in outline) / len(outline), sum(p[1] for p in outline) / len(outline)
        rad = sum(math.dist(p, (cx, cy)) for p in outline) / len(outline)
        r_, c_ = t.cell(cx, cy)
        if t.rock[r_, c_] or rad < 150:
            continue
        rooms.append((float(t.start_dist[r_, c_]) + pick.uniform(0, 600), i, cx, cy, rad))
    rooms.sort(reverse=True)
    col = {'dwarf': 0, 'goblin': 1}.get(getattr(t, 'delving', None), 2)
    kinds = [k for k, w in WONDERS.items() if w[col] > 0]
    out = {}
    for _, i, cx, cy, rad in rooms[:n]:
        kind = pick.choices(kinds, weights=[WONDERS[k][col] for k in kinds])[0]
        if kind in out.values():
            kind = pick.choice(kinds)
        _dress_wonder(m, b, kind, cx, cy, rad, pick, _installed)
        out[i] = kind
    return out


def _dress_wonder(m, b, kind, cx, cy, rad, rng, installed):
    def one(names):
        names = installed(names)
        return rng.choice(names) if names else None

    def ring(names, n, d0, d1, radius=14, layer='Wonder', face_in=False, scale=None):
        for _ in range(n):
            a, d = rng.random() * math.tau, rng.uniform(d0, d1) * rad
            nm = one(names)
            if nm:
                b.put(nm, cx + d * math.cos(a), cy + d * math.sin(a), layer, radius=radius,
                      angle=a + math.pi if face_in else None, scale=scale)
    gold = ['EreborGold01']
    # (no chests or sarcophagus: their textures aren't in the game - they draw as magenta boxes)
    carts = ['EreborCart01', 'EreborCart02', 'EreborCart03']
    bones = [f'Bones0{k}' for k in range(1, 8)]
    if kind in ('hoard', 'dragon'):
        if kind == 'dragon':              # the hoard's keeper, long dead on it (placed first: the gold fills round it)
            a = rng.random() * math.tau
            for names, d, sc, off in ((['DragonBones'], .4, 2.0, 0.0), (['GiantSkull01', 'GiantSkull02'], .62, 2.0, .6)):
                nm = one(names)
                for k in range(6):       # walk round the room until the bones find floor
                    aa = a + off + k * 1.05
                    if nm and b.put(nm, cx + d * rad * math.cos(aa), cy + d * rad * math.sin(aa), 'Wonder', radius=30,
                                    angle=aa, scale=sc, max_slope=.8):
                        break
        nm = one(['DragonsTreasure'])
        if nm:
            b.put(nm, cx, cy, 'Wonder', radius=40)
        ring(gold, rng.randint(7, 11), .15, .55, radius=10)
        ring(carts, rng.randint(2, 4), .4, .7, radius=20)
        if kind == 'dragon':
            ring(bones, rng.randint(3, 6), .3, .8, radius=12)
    elif kind == 'tomb':
        a = rng.random() * math.tau
        ux, uy = math.cos(a), math.sin(a)
        nm = one(['DragonsTreasure'])           # the king's grave-gold on the bier's place
        if nm:
            b.put(nm, cx, cy, 'Wonder', radius=40, angle=a, scale=.8)
        cols = ['TombColumn01', 'TombColumn02', 'TombColumn03', 'TombColumn04']
        for k in range(-2, 3):                      # two rows of columns along the bier
            for side in (-1, 1):
                d = k * .26 * rad
                px, py = cx + ux * d - uy * side * .38 * rad, cy + uy * d + ux * side * .38 * rad
                nm = one(cols)
                if nm:
                    b.put(nm, px, py, 'Wonder', radius=12, angle=a, scale=1.5)
        for side in (-1, 1):                        # guardians at the head
            nm = one(['Statue01', 'Statue02', 'Statue03'])
            if nm:
                b.put(nm, cx + ux * .55 * rad - uy * side * .2 * rad, cy + uy * .55 * rad + ux * side * .2 * rad,
                      'Wonder', radius=20, angle=a + math.pi, scale=fit_scale(nm, STAND['statues']))
        ring(gold, rng.randint(2, 4), .1, .3, radius=8)
    elif kind == 'forge':
        ring(['EreborCutter01'], rng.randint(3, 5), .2, .6, radius=16)
        ring(carts, rng.randint(3, 5), .3, .7, radius=20)
        ring(gold, rng.randint(3, 6), .1, .5, radius=10)
        ring(['EreborTorch', 'GenericTorch2'], rng.randint(3, 5), .5, .75, radius=20)
        from mapworkshop.mapkit.blank import add_object
        snd = installed(['Amb_HissSteamLava1'])
        if snd:
            add_object(m, snd[0], cx, cy, 0.0, layer='Ambience')
    elif kind == 'den':
        # webs hang on the den's walls and close its corners (never standing in the open floor)
        for names, n in ((WALL_WEBS + ['ThickWebs03'], rng.randint(3, 5)), (LOW_WEBS, rng.randint(2, 4))):
            for _ in range(n):
                a = rng.random() * math.tau
                w_ = wall_spot(b.t, cx + rad * math.cos(a), cy + rad * math.sin(a), reach=rad * .6, gap=(4.0, 14.0))
                nm = one(names)
                if w_ and nm:
                    b.put(nm, w_[0], w_[1], 'Wonder', radius=26, angle=w_[2] - math.pi / 2, max_slope=1.2)
        for _ in range(rng.randint(5, 9)):         # the webs' catch, by the walls where the webs hang
            a = rng.random() * math.tau
            w_ = wall_spot(b.t, cx + rad * math.cos(a), cy + rad * math.sin(a), reach=rad * .6, gap=(10.0, 40.0))
            nm = one([f'Cocooned0{k}' for k in range(1, 8)] + ['VictimWeb01', 'VictimWeb02'])
            if w_ and nm:
                b.put(nm, w_[0], w_[1], 'Wonder', radius=14, angle=w_[2], max_slope=1.0)
        ring(bones, rng.randint(4, 8), .1, .7, radius=10)


# Goblin and natural caves were half as bright as the darkest the game itself lights (Erebor, Dol Guldur: sun and
# ambient together near .7, ours .33): floors near black, and the pools, which no light touches, glowed chalk white in
# them (visual survey, 2026-12-24).
LIGHT = {   # (light rgb+intensity, fill, fog colour): warm lamp-light, smoky dim red, cold blue-grey
    'dwarf': ((1.1, 1.05, .98, 1.2), (.38, .33, .28), (16, 11, 8)),
    'goblin': ((.86, .64, .52, .62), (.22, .1, .08), (14, 8, 7)),
    'natural': ((.7, .78, .88, .62), (.1, .14, .2), (9, 11, 14)),
}


def lighting(m, kind=None, look=None):
    """The delving's light: dwarf lamp-light, goblin smoke, natural cold (LIGHT); deep shadow."""
    from mapworkshop.formats.lighting import decode, encode
    from mapworkshop.mapkit import weather
    chunk = m.chunk('GlobalLighting')
    data = decode(chunk.data, chunk.version)
    light, fill, fog = (cave_looks.LOOKS.get(look) or {}).get('light') or LIGHT.get(kind, ((.62, .5, .38, .42), (.18, .09, .03), (14, 10, 8)))
    weather._apply_light(data, dict(light=light, fill=fill))
    chunk.data = encode(data, chunk.version)
    return 'Weather\n' + '\n'.join(weather._fog_lines((fog, 2600, 9000))) + '\nEnd\n'


def add_cave_sky(m, t):
    """The retail cave sky dome (WaterReflectionSkydome_Cave): black beyond the rock."""
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    if _installed(['WaterReflectionSkydome_Cave']):
        ex, ey = t.extent
        reach = math.hypot(ex / 2 + t.border * CELL, ey / 2 + t.border * CELL) * 1.1
        scale = max(1.0, math.ceil(reach / 3835.0 * 20) / 20)
        add_object(m, 'WaterReflectionSkydome_Cave', ex / 2, ey / 2, 0.0, layer='Sky',
                   extra=[('objectPrototypeScale', 2, scale)], z=-(68.0 * scale + 160.0))
