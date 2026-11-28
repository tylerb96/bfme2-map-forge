"""Draw the geography layer (src/companion/biomes/geography.yaml) over the War
of the Ring board, to check the hand-drawn outlines by eye.

    local\\winvenv\\Scripts\\python tools\\geo_overlay.py [out.jpg]

The board is read from the app's own cache (built from the installed game the
first time the app shows it) or the drawn fallback; the picture is written to
local/ (default local/wip/geo_overlay.jpg) and never committed - it contains
the game's art. Also prints how well the ocean and desert outlines agree with
a rough reading of the board's colours (blue = sea, tan = sand) - a sanity
check on the outlines, not a measure of them.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from companion.biomes import geography as g  # noqa: E402

COLOURS = dict(desert=(255, 220, 0), marsh=(0, 255, 120), forest=(0, 160, 0), volcanic=(255, 60, 0),
               snow=(220, 220, 255))
HEIGHTS = dict(high=(255, 255, 255, 230), mid=(200, 120, 255, 230), low=(255, 200, 0, 230))


def board_image():
    from companion.biomes import board
    try:
        return board.board_image().convert('RGB')
    except Exception:                                   # noqa: BLE001 - any failure: the drawn fallback
        return board.drawn_schematic().convert('RGB')


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'local' / 'wip' / 'geo_overlay.jpg'
    data = g.data()
    base = board_image()
    W, H = 1500, 1200
    im = base.resize((W, H))
    d = ImageDraw.Draw(im, 'RGBA')

    def P(pts):
        return [(x * W, (1 - y) * H) for x, y in pts]
    for poly in data.get('ocean', ()):
        d.polygon(P(poly), outline=(0, 255, 255, 255), fill=(0, 200, 255, 50))
    for poly in (data.get('islands') or {}).values():
        d.polygon(P(poly), outline=(255, 255, 255, 255))
    for poly in list((data.get('inland_seas') or {}).values()) + list((data.get('lakes') or {}).values()):
        d.polygon(P(poly), outline=(0, 255, 255, 255), fill=(0, 200, 255, 90))
    for r in (data.get('rivers') or {}).values():
        d.line(P(r['line']), fill=(0, 120, 255, 255), width=max(2, int(r['width'] * W)))
    for name, r in (data.get('ranges') or {}).items():
        d.line(P(r['line']), fill=HEIGHTS[r['height']], width=3)
        d.text(P(r['line'])[0], name, fill=(255, 255, 255))
    for kind, polys in (data.get('areas') or {}).items():
        for poly in polys.values():
            c = COLOURS.get(kind, (255, 255, 255))
            d.polygon(P(poly), outline=c + (255,), fill=c + (50,))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=85)
    print(f'overlay: {out}')
    # A rough colour reading of the board on the layer's grid: does the drawn sea sit on blue, the
    # desert on sand? (Cells too dark to read are left out.)
    small = np.asarray(base.resize((g.GRID_W, g.GRID_H)), float)
    r_, g_, b_ = small[..., 0], small[..., 1], small[..., 2]
    blue = (b_ > r_ + 25) & (b_ > g_ + 5)
    sand = (r_ > 150) & (g_ > 120) & (b_ < 110) & (r_ > b_ + 60)
    L = g.layer()
    for name, mask, colour in (('ocean', L.ocean, blue), ('desert', L.area.get('desert'), sand)):
        if mask is None:
            continue
        readable = small.mean(axis=2) > 45                  # the far south-west sea is near black
        agree = float((mask == colour)[readable].mean())
        print(f'{name}: outline agrees with the board colours on {agree:.0%} of cells')


if __name__ == '__main__':
    sys.exit(main())
