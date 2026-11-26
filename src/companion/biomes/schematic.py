"""The base map the user draws a polygon over: the game's own War of the
Ring board, read from the player's install (biomes/board.py), or an original
drawn schematic when the game can't be read.

Region pins are deliberately subtle (small dot + label) so the board's own
art shows through; every region in regions.yaml is calibrated against the
board's geography.
"""
from PIL import Image, ImageDraw, ImageFont

from companion.biomes.board import board_image, label
from companion.biomes.library import load_regions


def _to_px(point, width, height):
    x, y = point
    return (x * width, (1 - y) * height)  # y=0 (south) at the bottom of the image


DEFAULT_MAX_DIMENSION = 1400  # the full board is 5120px and several MB - too large to ship to a browser canvas


def base_image(max_dim=None) -> Image.Image:
    return board_image(max_dim)


def render_schematic(size=None, labels=True) -> Image.Image:
    """The base map with every region's pin and label - for the GUI's
    draw-a-polygon canvas background. size=None downscales to
    DEFAULT_MAX_DIMENSION on the long edge (a browser-reasonable size, not
    the multi-MB full source); pass an explicit size/0 to keep full res."""
    if size:
        image = base_image().resize((size, size) if isinstance(size, int) else size)
    else:
        image = base_image(DEFAULT_MAX_DIMENSION if size is None else None)
    width, height = image.size
    regions = load_regions()
    draw = ImageDraw.Draw(image, 'RGBA')
    font = ImageFont.load_default()
    for region in regions.values():
        cx, cy = _to_px(region.center, width, height)
        r = 6
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(180, 30, 30, 200), outline=(40, 10, 10, 255), width=1)
        if labels:
            bbox = draw.textbbox((0, 0), label(region.display), font=font)
            w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text((cx - w / 2, cy + r + 2), label(region.display), fill=(245, 235, 210, 255), font=font,
                      stroke_width=2, stroke_fill=(25, 18, 8, 255))  # light on dark: readable over the board's art
    return image


def render_with_selection(drawn, profile, size=None) -> Image.Image:
    """The base map, region pins, the user's drawn polygon outline, and a
    marker at profile.origin - the random point blend() actually drew the
    map from."""
    image = render_schematic(size)
    width, height = image.size
    draw = ImageDraw.Draw(image, 'RGBA')
    if drawn is not None:
        outline = [_to_px(p, width, height) for p in drawn.exterior.coords]
        draw.polygon(outline, outline=(30, 30, 200, 255), width=3)
    if profile.origin is not None:
        ox, oy = _to_px(profile.origin, width, height)
        radius = 12
        draw.line([(ox - radius, oy), (ox + radius, oy)], fill=(200, 20, 20, 255), width=4)
        draw.line([(ox, oy - radius), (ox, oy + radius)], fill=(200, 20, 20, 255), width=4)
        draw.ellipse([ox - radius, oy - radius, ox + radius, oy + radius], outline=(200, 20, 20, 255), width=4)
    return image
