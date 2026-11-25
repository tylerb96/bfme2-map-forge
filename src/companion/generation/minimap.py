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


def render(t, size=SIZE):
    """An RGBA image of terrain `t` (generation.terrain.Terrain) in the
    official preview style, north up."""
    b = t.border
    inner = (slice(b, t.z.shape[0] - b), slice(b, t.z.shape[1] - b))
    z = np.flipud(t.z[inner])                 # rows south->north become image rows top->bottom
    slope = np.flipud(t.slope[inner])
    near_start = np.flipud(t.start_dist[inner]) < 600

    alpha = np.zeros((size, size), np.float32)
    # A faint relief wash on the shaded sides of hills.
    dy, dx = np.gradient(z, 10.0)
    shade = np.clip(-.6 * dx - .55 * dy, 0, 1.5)
    alpha += np.clip(_resize(shade, size) * 28, 0, 38)

    if t.water_level is not None:
        wet = _resize(z < t.water_level, size) > .5
        alpha[wet] = np.maximum(alpha[wet], 105)
        alpha[_edges(wet)] = 255

    steep = _resize(slope > .8, size) > .35
    steep = np.asarray(Image.fromarray(steep.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
    yy, xx = np.indices((size, size))
    alpha[steep & (((xx + yy) % 5) < 1)] = 230
    alpha[_edges(steep)] = 255

    # Roads: a pair of thin lines along each travel corridor, stopping at the bases.
    scale = size / (t.width * 10.0)
    keep_out = _resize(near_start, size) > .5
    for line in t.corridors:
        pts = [(x * scale, size - 1 - y * scale) for x, y in line]
        if len(pts) < 2:
            continue
        wide, narrow = Image.new('L', (size, size), 0), Image.new('L', (size, size), 0)
        ImageDraw.Draw(wide).line(pts, fill=255, width=5, joint='curve')
        ImageDraw.Draw(narrow).line(pts, fill=255, width=2, joint='curve')
        rails = (np.asarray(wide) > 0) & ~(np.asarray(narrow) > 0) & ~keep_out
        alpha[rails] = np.maximum(alpha[rails], 150)

    image = Image.new('RGBA', (size, size), INK + (0,))
    image.putalpha(Image.fromarray(np.clip(alpha, 0, 255).astype(np.uint8)))
    return image
