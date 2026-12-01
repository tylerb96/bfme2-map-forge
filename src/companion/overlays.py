"""Plan overlays (owner 2026-12-01: "on the plan view ... buttons for 'show overlays' that will highlight things
like buildable ground, walkable ground, elevations, etc"): the plan picture with one layer of what the game
will see laid over it - read from the saved map itself (its heights, water and impassable flags), so it shows
the map as the game has it, not as the generator meant it.

Each overlay is drawn at the plan's own size and orientation (playable area, north up - preview.render), so
the plan's hover details still line up."""
import numpy as np
from PIL import Image, ImageDraw

KINDS = ('buildable', 'walkable', 'elevation', 'water')
MAX_BUILD_SLOPE = .55      # terrain.MAX_BUILD_SLOPE: the game's own limit for placing buildings
IMPASSABLE_SLOPE = .95     # texturing.IMPASSABLE_SLOPE: steeper than this, nothing walks
DEEP = 6.0                 # deeper water than this can't be waded (terrain.DEEP_WATER)

LEGENDS = {
    'buildable': [('#3fbf5a', 'Buildable: level enough for buildings and farms'),
                  ('#d9a43a', 'Walkable, too steep to build on'),
                  ('#c8423a', 'Impassable')],
    'walkable': [('#4aa3df', 'Open to armies'), ('#7fd6d0', 'Wadeable water'), ('#c8423a', 'Impassable: cliffs, rock, deep water')],
    'elevation': [('#1f5f73', 'Low'), ('#6aa84f', ''), ('#e8d26a', ''), ('#f4f1ea', 'High'),
                  ('#000000', 'Contour lines')],
    'water': [('#7fd6d0', 'Shallow: armies wade across'), ('#1d3f8f', 'Deep: ships only')],
}


def _grids(m):
    """(z, water depth, impassable flags) over the playable area, row 0 = south."""
    from mapworkshop.formats import sections
    from mapworkshop.mapkit.graphics import records
    h = sections.read(m, 'HeightMapData')
    b = h['border']
    z = np.asarray(h['elevations'], float) * .0390625
    level = np.full(z.shape, -1e9)
    names = {m.names[c.name_id] for c in m.chunks}
    for chunk in ('StandingWaterAreas', 'RiverAreas'):
        if chunk not in names:
            continue
        for area in records(m, chunk):
            pts = area.get('points')
            if pts is None:
                cs = area['cross_sections']
                pts = [p[:2] for p in cs] + [p[2:] for p in reversed(cs)]
            if len(pts) < 3:
                continue
            im = Image.new('1', (z.shape[1], z.shape[0]))
            # water area points are world units over the playable area; the grid includes the border
            ImageDraw.Draw(im).polygon([(x / 10 + b, y / 10 + b) for x, y in pts], fill=1)
            level = np.where(np.asarray(im), np.maximum(level, area['water_height']), level)
    imp = np.zeros(z.shape, bool)
    try:
        arrays = sections.read(m, 'BlendTileData')['arrays']
        if 'impassable' in arrays and arrays['impassable'].shape == z.shape:
            imp = arrays['impassable'].astype(bool)
    except Exception:
        pass
    crop = (slice(b, z.shape[0] - b), slice(b, z.shape[1] - b)) if b else (slice(None), slice(None))
    return z[crop], (level - z)[crop], imp[crop]


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def layer(m, kind):
    """The overlay as an RGBA array (playable area, row 0 = south)."""
    z, depth, imp = _grids(m)
    dy, dx = np.gradient(z, 10.0)
    slope = np.hypot(dx, dy)
    wet = depth > 0
    deep = depth > DEEP
    blocked = imp | deep | (slope > IMPASSABLE_SLOPE)
    out = np.zeros(z.shape + (4,), np.uint8)

    def paint(mask, colour, alpha):
        out[mask] = (*_hex(colour), alpha)
    if kind == 'buildable':
        paint(~blocked & ~wet & (slope > MAX_BUILD_SLOPE), '#d9a43a', 120)
        paint(~blocked & ~wet & (slope <= MAX_BUILD_SLOPE), '#3fbf5a', 95)
        paint(blocked, '#c8423a', 140)
    elif kind == 'walkable':
        paint(~blocked & ~wet, '#4aa3df', 80)
        paint(~blocked & wet, '#7fd6d0', 150)
        paint(blocked, '#c8423a', 150)
    elif kind == 'water':
        paint(wet & ~deep, '#7fd6d0', 190)
        paint(deep, '#1d3f8f', 170)
    elif kind == 'elevation':
        dry = ~wet
        lo, hi = (np.percentile(z[dry], 2), np.percentile(z[dry], 98)) if dry.any() else (z.min(), z.max())
        u = np.clip((z - lo) / max(hi - lo, 1.0), 0, 1)
        stops = np.array([_hex(c) for c in ('#1f5f73', '#6aa84f', '#e8d26a', '#f4f1ea')], float)
        pos = u * (len(stops) - 1)
        k = np.minimum(pos.astype(int), len(stops) - 2)
        f = (pos - k)[..., None]
        rgb = stops[k] * (1 - f) + stops[k + 1] * f
        out[..., :3] = rgb.astype(np.uint8)
        out[..., 3] = 120
        # contours: about a dozen over the map's range, at round heights
        span = max(hi - lo, 1.0)
        step = max(5.0, round(span / 12 / 5) * 5)
        band = np.floor(z / step)
        edge = np.zeros(z.shape, bool)
        edge[:-1, :] |= band[:-1, :] != band[1:, :]
        edge[:, :-1] |= band[:, :-1] != band[:, 1:]
        out[edge & dry] = (20, 20, 20, 190)
    else:
        raise ValueError(f'No such overlay: {kind}')
    return out


def render(preview, m, kind):
    """The plan picture (a PIL image) with the overlay laid over it, same size."""
    rgba = layer(m, kind)
    ov = Image.fromarray(rgba, 'RGBA').transpose(Image.Transpose.FLIP_TOP_BOTTOM)   # north up, as the plan
    ov = ov.resize(preview.size, Image.Resampling.NEAREST if kind != 'elevation' else Image.Resampling.BILINEAR)
    base = preview.convert('RGBA')
    return Image.alpha_composite(base, ov).convert('RGB')
