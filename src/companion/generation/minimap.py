"""The skirmish-lobby preview image, drawn the way the official ones are.

Official previews (the game's own MapPreviews/*.tga, measured) are not
pictures of the terrain. They are ink drawings in a single sepia colour,
RGB (76, 44, 1), at varying opacity over the lobby's parchment: open
ground fully transparent; water a translucent wash with an inked shore;
cliffs and impassable rock outlined and diagonally hatched; roads as a
pair of thin lines; at most a faint relief wash. The lobby draws the start
markers itself, so the image carries none (ours used to add white rings,
tree dots and full colour, which made it busy and hard to read).
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

INK = (76, 44, 1)
SIZE = 256


def _resize(values, size):
    a = np.asarray(values, dtype=np.float32)
    return np.asarray(Image.fromarray(a, mode='F').resize((size, size), Image.Resampling.BILINEAR), dtype=np.float32)


def _edges(mask):
    grown = np.zeros_like(mask)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            grown |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return grown & ~mask


def render(t, size=SIZE, forest=None):
    """An RGBA image of terrain `t` (generation.terrain.Terrain) in the
    official preview style, north up. `forest` (0..1 canopy field) adds a
    light stipple where the woods are, as hand-drawn maps show them."""
    b = t.border
    inner = (slice(b, t.z.shape[0] - b), slice(b, t.z.shape[1] - b))
    z = np.flipud(t.z[inner])                 # rows south->north become image rows top->bottom
    slope = np.flipud(t.slope[inner])
    near_start = np.flipud(t.start_dist[inner]) < 600
    cave = getattr(t, 'rock', None) is not None

    alpha = np.zeros((size, size), np.float32)
    yy, xx = np.indices((size, size))
    if not cave:
        # Faint contour lines, so the map's big shapes (a hill, crater rim,
        # plateau edge, valley) read even on a dry map.
        zs = _resize(z, size)
        lo, hi = np.percentile(zs, 4), np.percentile(zs, 96)
        step = max(14.0, (hi - lo) / 6.0)
        band = np.floor((zs - lo) / step)
        contour = _edges(band > np.roll(band, 1, 0)) | _edges(band > np.roll(band, 1, 1))
        contour &= (_resize(slope, size) < .8)
        alpha[contour & (((xx + yy) % 3) > 0)] = 55
        if forest is not None:
            f = _resize(np.flipud(forest[inner]), size)
            stipple = (f > .5) & (((xx * 7 + yy * 13) % 9) == 0)
            alpha[stipple] = np.maximum(alpha[stipple], 120)
    # A faint relief wash on the shaded sides of hills.
    dy, dx = np.gradient(z, 10.0)
    shade = np.clip(-.6 * dx - .55 * dy, 0, 1.5)
    alpha += np.clip(_resize(shade, size) * 28, 0, 38)

    if t.water_level is not None:
        wet = _resize(z < t.water_level, size) > .5
        alpha[wet] = np.maximum(alpha[wet], 105)
        alpha[_edges(wet)] = 255

    if cave:
        # Underground: the rock is the page; draw only the hall walls, once.
        rock = _resize(np.flipud(t.rock[inner]), size) > .5
        alpha[rock & (((xx + yy) % 6) < 1)] = 90
        alpha[_edges(rock)] = 220
    else:
        steep = _resize(slope > .8, size) > .35
        steep = np.asarray(Image.fromarray(steep.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
        alpha[steep & (((xx + yy) % 5) < 1)] = 230
        alpha[_edges(steep)] = 255

    # Roads: a pair of thin lines along each travel corridor, stopping at the bases.
    scale = size / (t.width * 10.0)
    keep_out = _resize(near_start, size) > .5
    for line in (getattr(t, 'road_lines', None) if getattr(t, 'road_lines', None) is not None else t.corridors):
        pts = [(x * scale, size - 1 - y * scale) for x, y in line]
        if len(pts) < 2:
            continue
        wide, narrow = Image.new('L', (size, size), 0), Image.new('L', (size, size), 0)
        ImageDraw.Draw(wide).line(pts, fill=255, width=4, joint='curve')
        ImageDraw.Draw(narrow).line(pts, fill=255, width=2, joint='curve')
        rails = (np.asarray(wide) > 0) & ~(np.asarray(narrow) > 0) & ~keep_out
        alpha[rails] = np.maximum(alpha[rails], 115)

    image = Image.new('RGBA', (size, size), INK + (0,))
    image.putalpha(Image.fromarray(np.clip(alpha, 0, 255).astype(np.uint8)))
    return image
