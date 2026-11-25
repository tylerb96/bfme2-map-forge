"""The base map the user draws a polygon over: a real parchment-style map of
(north)western Middle-earth, user-provided (biomes/assets/middle_earth_map.jpg).

Licensing note: provenance/license of this specific image is unverified - it
looks like a downloaded fan/stock rendering, not confirmed original work or
the official Tolkien-published map. Fine for this app's personal, local use;
don't bundle it if this project is ever published/distributed publicly (swap
back to a drawn schematic, or get a confirmed-licensed image, first).

Region pins are deliberately subtle (small dot + label) rather than big
filled circles, now that there's real map art to show through - the colored-
circle rendering lived here before the image was provided and is gone, not
kept as a fallback, since every region in regions.yaml is now calibrated
against this specific image's geography.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from companion.biomes.library import load_regions

MAP_IMAGE = Path(__file__).parent / 'assets' / 'middle_earth_map.jpg'


def _to_px(point, width, height):
    x, y = point
    return (x * width, (1 - y) * height)  # y=0 (south) at the bottom of the image


DEFAULT_MAX_DIMENSION = 1400  # the full source image is ~3500px and several MB - too large to ship to a browser canvas


def base_image() -> Image.Image:
    return Image.open(MAP_IMAGE).convert('RGB')


def render_schematic(size=None, labels=True) -> Image.Image:
    """The base map with every region's pin and label - for the GUI's
    draw-a-polygon canvas background. size=None downscales to
    DEFAULT_MAX_DIMENSION on the long edge (a browser-reasonable size, not
    the multi-MB full source); pass an explicit size/0 to keep full res."""
    image = base_image()
    if size:
        image = image.resize((size, size) if isinstance(size, int) else size)
    elif size is None and max(image.size) > DEFAULT_MAX_DIMENSION:
        scale = DEFAULT_MAX_DIMENSION / max(image.size)
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    width, height = image.size
    regions = load_regions()
    draw = ImageDraw.Draw(image, 'RGBA')
    font = ImageFont.load_default()
    for region in regions.values():
        cx, cy = _to_px(region.center, width, height)
        r = 6
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(180, 30, 30, 200), outline=(40, 10, 10, 255), width=1)
        if labels:
            bbox = draw.textbbox((0, 0), region.display, font=font)
            w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text((cx - w / 2, cy + r + 2), region.display, fill=(30, 20, 10, 255), font=font)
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
