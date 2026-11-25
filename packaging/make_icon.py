"""Draws the BFME2 Map Forge icon: a parchment map disc - mountains and a
river - in a gold ring, with the forge's four-pointed gold star, on a dark
rounded tile. Writes packaging/icon.ico (every size Windows asks for) and
src/companion/web/static/icon.png (the page's icon).

    local\\winvenv\\Scripts\\python packaging\\make_icon.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
S = 1024                       # drawn large, scaled down for each size

DARK = (27, 24, 19, 255)
GOLD = (226, 191, 106, 255)
GOLD_DEEP = (176, 134, 52, 255)
PARCHMENT = (222, 196, 140, 255)
PARCHMENT_EDGE = (178, 140, 82, 255)
INK = (74, 56, 38, 255)
SNOW = (246, 238, 220, 255)
RIVER = (64, 116, 150, 255)


def star(draw, cx, cy, r_out, r_in, fill, rotation=0.0):
    pts = []
    for k in range(8):
        r = r_out if k % 2 == 0 else r_in
        a = rotation + k * math.pi / 4 - math.pi / 2
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    draw.polygon(pts, fill=fill)


def draw():
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Dark rounded tile with a fine gold edge.
    d.rounded_rectangle((24, 24, S - 24, S - 24), radius=200, fill=DARK, outline=GOLD_DEEP, width=10)
    # The map disc: parchment shading towards its rim.
    cx, cy, R = S / 2, S / 2 + 20, 360
    disc = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    dd = ImageDraw.Draw(disc)
    for k in range(40):
        t = k / 39
        col = tuple(int(PARCHMENT_EDGE[i] + (PARCHMENT[i] - PARCHMENT_EDGE[i]) * t) for i in range(3)) + (255,)
        r = R * (1 - .55 * t)
        dd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
    mask = Image.new('L', (S, S), 0)
    ImageDraw.Draw(mask).ellipse((cx - R, cy - R, cx + R, cy + R), fill=255)
    # Mountains across the disc on one foothill line, with snow on the peaks.
    md = ImageDraw.Draw(disc)
    base = cy + 110
    peaks = [(-.82, .30), (-.50, .52), (-.12, .70), (.26, .55), (.58, .40), (.88, .30)]
    for px, h in peaks:
        x0 = cx + px * R
        w = h * R * .85
        top = (x0, base - h * R * 1.15)
        md.polygon([(x0 - w, base), top, (x0 + w, base)], fill=INK)
        sw, sh = w * .3, h * R * 1.15 * .3
        md.polygon([(top[0] - sw, top[1] + sh), top, (top[0] + sw, top[1] + sh),
                    (top[0] + sw * .35, top[1] + sh * .7), (top[0] - sw * .2, top[1] + sh * .85)], fill=SNOW)
    # Lowland and a river winding out of the hills.
    river = []
    for k in range(60):
        t = k / 59
        y = base - 6 + t * (R + 40)
        x = cx - 40 + math.sin(t * 5.2) * 90 * (1 - .3 * t) + t * 70
        river.append((x, y))
    md.line(river, fill=RIVER, width=34, joint='curve')
    img.paste(disc, (0, 0), mask)
    # Gold ring round the map.
    d.ellipse((cx - R - 6, cy - R - 6, cx + R + 6, cy + R + 6), outline=GOLD, width=30)
    d.ellipse((cx - R + 22, cy - R + 22, cx + R - 22, cy + R - 22), outline=GOLD_DEEP, width=6)
    # The forge's star, breaking the ring at the top right, with a glow.
    glow = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    star(ImageDraw.Draw(glow), S * .76, S * .25, 190, 60, (255, 214, 120, 150))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(28)))
    star(d, S * .76, S * .25, 170, 46, GOLD)
    star(d, S * .76, S * .25, 92, 26, (255, 236, 180, 255))
    return img


def main():
    big = draw()
    sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    big.resize((256, 256), Image.Resampling.LANCZOS).save(ROOT / 'packaging' / 'icon.ico',
                                                           sizes=[(s, s) for s in sizes])
    big.resize((192, 192), Image.Resampling.LANCZOS).save(ROOT / 'src' / 'companion' / 'web' / 'static' / 'icon.png')
    big.resize((512, 512), Image.Resampling.LANCZOS).save(ROOT / 'packaging' / 'icon-512.png')
    print('wrote packaging/icon.ico, packaging/icon-512.png, src/companion/web/static/icon.png')


if __name__ == '__main__':
    main()
