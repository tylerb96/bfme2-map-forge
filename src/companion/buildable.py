"""Where the game lets a building stand.

The game has no slope limit for buildings. It samples the ground under the footprint and refuses it when any of it is
cliff, impassable or under water, when the highest and lowest points are more than AllowedHeightVariationForBuilding
apart (gamedata.ini, base game and 1.09: 10), when it comes within MinDistFromEdgeOfMapForBuild (30) of the map's edge,
or when something solid stands there. The old test here - slope up to .55 - let 55 of rise through under a building
100 wide, so ground shown as buildable was not (owner's games, 2026-12-23)."""
import numpy as np

HEIGHT_RANGE = 10.0     # AllowedHeightVariationForBuilding
EDGE = 30.0             # MinDistFromEdgeOfMapForBuild
FARM_REACH = 50.0       # a farm's footprint (56 x 75), whichever way it is turned, and most other base buildings
CELL = 10.0


def _slid(a, dy, dx, fill):
    """`a` read (dy, dx) cells away, `fill` off the grid."""
    H, W = a.shape
    out = np.full_like(a, fill)
    out[max(0, -dy):H - max(0, dy), max(0, -dx):W - max(0, dx)] = \
        a[max(0, dy):H - max(0, -dy), max(0, dx):W - max(0, -dx)]
    return out


def _rows(reach):
    """A disc as rows: {half-width: [row offsets]} in cells."""
    n = int(reach // CELL)
    rows = {}
    for dy in range(-n, n + 1):
        rows.setdefault(int(((reach / CELL) ** 2 - dy * dy) ** .5), []).append(dy)
    return rows


def _over_disc(a, reach, op, fill):
    """op (np.maximum / np.minimum) of `a` over a disc of `reach` round every cell."""
    rows = _rows(reach)
    out, run, done = None, a.copy(), 0
    for half in sorted(rows):
        for k in range(done + 1, half + 1):
            run = op(run, op(_slid(a, 0, k, fill), _slid(a, 0, -k, fill)))
        done = half
        for dy in rows[half]:
            part = _slid(run, dy, 0, fill) if dy else run
            out = part.copy() if out is None else op(out, part)
    return out


def relief(z, reach=FARM_REACH):
    """How far the ground rises and falls under a building centred on each cell."""
    z = np.asarray(z, np.float32)
    return _over_disc(z, reach, np.maximum, -np.inf) - _over_disc(z, reach, np.minimum, np.inf)


def legal(z, bad, reach=FARM_REACH, border=0):
    """Cells where a building of this reach can be centred. `bad`: cells no part of it may cover (cliff, water,
    impassable ground, solid objects); `border`: the map's border in cells."""
    ok = (relief(z, reach) <= HEIGHT_RANGE) & ~_over_disc(np.asarray(bad, bool), reach, np.logical_or, True)
    keep = border + int(round((EDGE + reach) / CELL))
    if keep:
        ok[:keep], ok[-keep:], ok[:, :keep], ok[:, -keep:] = False, False, False, False
    return ok


def covered(ok, reach=FARM_REACH):
    """The ground such buildings can cover: every cell within reach of a legal centre."""
    return _over_disc(np.asarray(ok, bool), reach, np.logical_or, False)


def solids(objs, shape, border=0):
    """The cells under what a building can't share its ground with: houses, walls, columns, lairs, sites. Trees, rocks
    and small props are left out - the game clears those away or gives them next to no size."""
    import math
    from PIL import Image, ImageDraw
    from companion.biomes.asset_rules import FOOTPRINT
    img = Image.new('L', (shape[1], shape[0]), 0)
    draw = ImageDraw.Draw(img)
    for o in objs:
        box = FOOTPRINT.get(o['template'])
        if box is None:
            continue
        k = next((float(v) for n, _, v in o.get('properties') or () if n == 'objectPrototypeScale'), 1.0)
        x0, y0, x1, y1, high = (v * k for v in box[:5])
        if max(x1 - x0, y1 - y0) < 40 or high < 20:
            continue
        a = float(o.get('angle') or 0.0)
        ca, sa = math.cos(a), math.sin(a)
        draw.polygon([((o['x'] + u * ca - v * sa) / CELL + border, (o['y'] + u * sa + v * ca) / CELL + border)
                      for u, v in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], fill=1)
    return np.asarray(img) > 0


def share_near(z, bad, spots, reach=450.0, border=0):
    """For each (x, y): the share of the ground within `reach` that a farm-size building can stand on."""
    can = covered(legal(z, bad, border=border))
    rows, cols = np.ogrid[:z.shape[0], :z.shape[1]]
    out = []
    for x, y in spots:
        near = np.hypot(rows - y / CELL - border, cols - x / CELL - border) < reach / CELL
        out.append(float(can[near].mean()) if near.any() else 0.0)
    return out
