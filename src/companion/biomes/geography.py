"""What is really around a spot on the board: the sea, inland seas and lakes,
rivers, mountain ranges and the big areas (desert, marsh, forest, volcanic,
snow) - from biomes/geography.yaml, our own hand-drawn outlines.

The outlines are rasterised once (on first use) onto a grid of GRID_W x
GRID_H cells covering the board (square cells: the board is 5:4), with a
distance field for each feature. at(point) reads them: how far the sea, a
lake, a river, a range are and in which direction, and what share of the
land within a radius is desert, forest, marsh... Distances are in board
widths (0.01 = 1/100 of the board's width), bearings in radians in the
board's frame (0 = east, pi/2 = north).

Read only by Auto's odds (Geography dial, roadmap 0.8): a coastal spot
leans to coastal maps, a desert spot away from islands - tilts, never
rules. Nothing here draws dice.
"""
import functools
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

GRID_W, GRID_H = 512, 410
FAR = 1.0                      # "nowhere near" (board widths)


@functools.lru_cache(maxsize=1)
def data():
    import yaml
    return yaml.safe_load((Path(__file__).with_name('geography.yaml')).read_text(encoding='utf-8'))


def _px(pts):
    # board [x, y] (y south->north) -> grid pixel (col, row from the top)
    return [(x * GRID_W, (1 - y) * GRID_H) for x, y in pts]


def _mask(polys=(), lines=(), holes=()):
    im = Image.new('L', (GRID_W, GRID_H), 0)
    d = ImageDraw.Draw(im)
    for p in polys:
        d.polygon(_px(p), fill=255)
    for p in holes:
        d.polygon(_px(p), fill=0)
    for line, width in lines:
        d.line(_px(line), fill=255, width=max(1, round(width * GRID_W)))
    return np.asarray(im) > 0


def _distance(mask):
    """Distance field in board widths (0 inside the mask)."""
    from mapworkshop.mapkit.relief import distance_to
    if not mask.any():
        return np.full(mask.shape, FAR)
    return np.minimum(distance_to(mask) / GRID_W, FAR)


class Layer:
    def __init__(self, g):
        self.ocean = _mask(g.get('ocean', ()), holes=(g.get('islands') or {}).values())
        self.inland_sea = _mask((g.get('inland_seas') or {}).values())
        self.lake = _mask((g.get('lakes') or {}).values())
        rivers = g.get('rivers') or {}
        self.river = _mask(lines=[(r['line'], r['width']) for r in rivers.values()])
        ranges = g.get('ranges') or {}
        self.mountain = {}
        for h in ('high', 'mid', 'low'):
            self.mountain[h] = _mask(lines=[(r['line'], 2 * r['width']) for r in ranges.values() if r['height'] == h])
        self.area = {k: _mask(v.values()) for k, v in (g.get('areas') or {}).items()}
        self.dist = dict(ocean=_distance(self.ocean), inland_sea=_distance(self.inland_sea),
                         lake=_distance(self.lake), river=_distance(self.river),
                         **{f'mountain_{h}': _distance(m) for h, m in self.mountain.items()},
                         **{k: _distance(m) for k, m in self.area.items()})
        self.lines = dict(river=[(n, r['line']) for n, r in rivers.items()],
                          range=[(n, r['line']) for n, r in ranges.items()])


@functools.lru_cache(maxsize=1)
def layer():
    return Layer(data())


def _cell(point):
    x, y = point
    return (min(GRID_H - 1, max(0, int((1 - y) * GRID_H))), min(GRID_W - 1, max(0, int(x * GRID_W))))


def _bearing_to(mask, point, reach=.15):
    """Which way the mask lies from point (radians, board frame): the
    direction of all its cells within `reach`, nearer ones counting more -
    "the sea is to the west", not the nearest puddle of it. None if there is
    none within reach (or it lies evenly all round)."""
    r0, c0 = _cell(point)
    k = int(reach * GRID_W)
    r1, r2, c1, c2 = max(0, r0 - k), min(GRID_H, r0 + k + 1), max(0, c0 - k), min(GRID_W, c0 + k + 1)
    rr, cc = np.nonzero(mask[r1:r2, c1:c2])
    if not len(rr):
        return None
    dr = (rr + r1 - r0).astype(float)
    dc = (cc + c1 - c0).astype(float)
    d = np.hypot(dr, dc)
    keep = (d <= k) & (d > 0)
    if not keep.any():
        return None
    w = 1.0 / (d[keep] + 4.0)
    vx, vy = float((dc[keep] / d[keep] * w).sum()), float((-dr[keep] / d[keep] * w).sum())   # rows grow southwards
    if math.hypot(vx, vy) < .05 * w.sum():
        return None
    return math.atan2(vy, vx)


def _line_direction(lines, point):
    """(name, direction in radians) of the nearest polyline segment to point."""
    best = None
    px, py = point
    for name, line in lines:
        for (ax, ay), (bx, by) in zip(line, line[1:]):
            dx, dy = bx - ax, by - ay
            t = max(0., min(1., ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1)))
            d = math.hypot(ax + t * dx - px, ay + t * dy - py)
            if best is None or d < best[0]:
                best = (d, name, math.atan2(dy, dx))
    return (best[1], best[2]) if best else (None, None)


def _share(mask, point, radius):
    r0, c0 = _cell(point)
    k = max(1, int(radius * GRID_W))
    r1, r2, c1, c2 = max(0, r0 - k), min(GRID_H, r0 + k + 1), max(0, c0 - k), min(GRID_W, c0 + k + 1)
    yy, xx = np.mgrid[r1:r2, c1:c2]
    disc = (yy - r0) ** 2 + (xx - c0) ** 2 <= k * k
    return float(mask[r1:r2, c1:c2][disc].mean()) if disc.any() else 0.0


def at(point, radius=.04):
    """What is around a board point: distances (board widths) to the ocean,
    inland seas, lakes, rivers and mountains of each height; the bearing to
    the nearest coast and mountain; the nearest river's and range's name and
    direction; and the share of each kind of land within `radius`."""
    L = layer()
    r, c = _cell(point)
    out = {f'{k}_dist': round(float(v[r, c]), 4) for k, v in L.dist.items()}
    mountain = L.mountain['high'] | L.mountain['mid']
    out['mountain_dist'] = round(min(out['mountain_high_dist'], out['mountain_mid_dist']), 4)
    out['coast_bearing'] = _bearing_to(L.ocean, point)
    out['mountain_bearing'] = _bearing_to(mountain, point)
    out['river'], out['river_direction'] = _line_direction(L.lines['river'], point)
    out['range'], out['range_direction'] = _line_direction(L.lines['range'], point)
    shares = dict(ocean=L.ocean, inland_water=L.inland_sea | L.lake, river=L.river,
                  mountain_high=L.mountain['high'], mountain=mountain | L.mountain['low'], **L.area)
    out['share'] = {k: round(_share(m, point, radius), 3) for k, m in shares.items()}
    return out


RANGE_NAMES = dict(misty_north='the Misty Mountains', misty_south='the Misty Mountains', grey_mountains='the Grey Mountains',
                   white_mountains='the White Mountains', ered_luin_north='the Blue Mountains',
                   ered_luin_south='the Blue Mountains', ash_mountains='the Ash Mountains',
                   mountains_of_shadow='the Mountains of Shadow', northern_waste='the northern heights',
                   iron_hills='the Iron Hills', emyn_muil='the Emyn Muil', ettenmoors='the Ettenmoors',
                   weather_hills='the Weather Hills', north_downs='the North Downs')
RIVER_NAMES = dict(anduin='the Anduin', entwash='the Entwash', isen='the Isen', greyflood='the Greyflood',
                   brandywine='the Brandywine', lhun='the Lhûn', celduin='the Celduin', poros='the Poros')
_COMPASS = ('east', 'north-east', 'north', 'north-west', 'west', 'south-west', 'south', 'south-east')


def _compass(angle):
    return _COMPASS[int(round(angle / (math.pi / 4))) % 8]


def describe(point):
    """A short line on what lies around a spot - shown under the spot so the
    player sees why Auto leans: "The sea to the west · the White Mountains
    to the south · plains"."""
    g = at(point, .03)
    sh = g['share']
    parts = []
    if g['ocean_dist'] == 0:
        parts.append('On the coast')
    elif g['ocean_dist'] < .07 and g['coast_bearing'] is not None:
        parts.append(f"The sea to the {_compass(g['coast_bearing'])}")
    if g['inland_sea_dist'] < .04:
        parts.append('an inland sea close by')
    elif g['lake_dist'] < .03:
        parts.append('a great lake close by')
    if g['river_dist'] < .015 and g.get('river') in RIVER_NAMES:
        parts.append(f"{RIVER_NAMES[g['river']]} close by")
    if g['mountain_dist'] < .05 and g.get('range') in RANGE_NAMES:
        name = RANGE_NAMES[g['range']]
        if g['mountain_dist'] == 0:
            parts.append(f'in {name}')
        elif g['mountain_bearing'] is not None:
            parts.append(f"{name} to the {_compass(g['mountain_bearing'])}")
    for key, word, least in (('volcanic', 'volcanic waste', .3), ('desert', 'desert', .3), ('marsh', 'marshland', .15),
                             ('forest', 'deep forest', .4), ('snow', 'snowfields', .3)):
        if sh.get(key, 0) >= least:
            parts.append(word)
    if not parts:
        parts.append('open country, far from sea and mountains')
    text = ' · '.join(parts[:4])
    return text[0].upper() + text[1:]
