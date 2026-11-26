"""The picture of Middle-earth the user picks a spot on.

It is the game's own War of the Ring board (art/w3d/li/livingmap.w3d: 20
textures lm_00000..lm_00019 on a 5 x 4 grid, row-major, north at the top),
read from the player's installed game - never shipped with the app. The
assembled board is cached as a JPEG in the app's data folder, keyed by the
game folder so pointing the app at another install rebuilds it.

Without a readable game the app falls back to an original drawn schematic:
parchment with each region of regions.yaml as a soft coloured patch and its
name, at the same 5:4 aspect so map coordinates mean the same thing.
"""
import json
import logging
import threading
import unicodedata

from PIL import Image, ImageDraw, ImageFilter, ImageFont

COLS, ROWS = 5, 4
TILE = 'art/compiledtextures/lm/lm_{:05d}.dds'
ASPECT = ROWS / COLS   # height / width - the board and the fallback both have it

log = logging.getLogger(__name__)
_LOCK = threading.Lock()
_MEMO = {}   # game folder -> full-size board (None if unreadable); 'drawn' -> the fallback; (id, size) -> scaled


def _cache_paths():
    from companion import config
    folder = config.STORE / 'board'
    return folder / 'middle_earth_board.jpg', folder / 'middle_earth_board.json'


def _game_key():
    from mapworkshop.config import game_dir
    game = game_dir()
    return str(game.resolve()) if game else None


def _assemble():
    """The 20 board tiles stitched into one RGB image (5120 x 4096)."""
    import numpy as np
    from mapworkshop.assets.library import GameAssets
    assets = GameAssets.shared()
    tiles = [assets.image(TILE.format(i)) for i in range(COLS * ROWS)]
    if any(t is None for t in tiles):
        raise FileNotFoundError('War of the Ring board textures missing from the game archives')
    rows = [np.concatenate(tiles[r * COLS:(r + 1) * COLS], axis=1) for r in range(ROWS)]
    return Image.fromarray(np.concatenate(rows, axis=0)[:, :, :3], 'RGB')


def _game_board(key):
    image_path, key_path = _cache_paths()
    try:
        if image_path.exists() and json.loads(key_path.read_text()).get('game') == key:
            with Image.open(image_path) as im:
                return im.convert('RGB')
    except (OSError, ValueError):
        pass   # unreadable cache: rebuild it
    image = _assemble()
    try:
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(image_path, quality=90)
        key_path.write_text(json.dumps({'game': key}))
    except OSError:
        log.warning('Could not cache the War of the Ring board in %s', image_path.parent, exc_info=True)
    return image


def label(text):
    """`text` without accents: PIL's default font has no glyph for e.g. the u in Rhun."""
    return unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()


def drawn_schematic(width=1280) -> Image.Image:
    """An original stand-in for the board: parchment with each region as a
    soft-edged coloured area, its name written on it."""
    from companion.biomes.library import load_regions
    height = round(width * ASPECT)
    image = Image.new('RGB', (width, height), (222, 203, 160))
    patches = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(patches)
    regions = load_regions()
    for region in regions.values():
        cx, cy = region.center[0] * width, (1 - region.center[1]) * height
        r = region.radius * width * .8   # radius is in image-width units, as in blend.py
        colour = tuple(int(region.color.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour + (150,))
    patches = patches.filter(ImageFilter.GaussianBlur(width / 60))   # soft edges, neighbours melt together
    image.paste(patches, (0, 0), patches)
    draw = ImageDraw.Draw(image)
    draw.rectangle([4, 4, width - 5, height - 5], outline=(120, 90, 50), width=3)
    try:
        font = ImageFont.load_default(size=max(12, width // 64))
    except TypeError:   # Pillow < 10.1 has one fixed-size default font
        font = ImageFont.load_default()
    for region in regions.values():
        cx, cy = region.center[0] * width, (1 - region.center[1]) * height
        draw.text((cx, cy), label(region.display), font=font, anchor='mm', fill=(45, 30, 15),
                  stroke_width=2, stroke_fill=(240, 228, 200))
    return image


def board_image(max_dim=None) -> Image.Image:
    """The board (or the drawn fallback), scaled down so its long edge is at
    most `max_dim` when given. Returns a fresh copy the caller may draw on."""
    with _LOCK:
        try:
            key = _game_key()
        except Exception:
            key = None
        if key is not None and key not in _MEMO:
            try:
                _MEMO[key] = _game_board(key)
            except Exception:   # remembered per install, so a broken one isn't retried on every request
                log.warning('Game board unavailable; showing the drawn schematic', exc_info=True)
                _MEMO[key] = None
        image = _MEMO.get(key)
        if image is None:
            if 'drawn' not in _MEMO:
                _MEMO['drawn'] = drawn_schematic()
            image = _MEMO['drawn']
        if max_dim and max(image.size) > max_dim:
            # every map's "where it's from" picture asks for the same size: scale once
            scaled_key = (id(image), max_dim)
            if scaled_key not in _MEMO:
                scale = max_dim / max(image.size)
                _MEMO[scaled_key] = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
            image = _MEMO[scaled_key]
    return image.copy()
