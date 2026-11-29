"""The BFME2 Map Forge icon. From packaging/icon-source.png (the owner's painted hammer, anvil and
map in a gold knotwork frame) when it is there; otherwise drawn here: a hammer striking an anvil, with a parchment map of mountains, a
river and a route laid behind them and sparks flying - forging maps (owner 2026-11-29: "Forge makes me
think of a hammer and anvil and map making"). Bold shapes, so it still reads at 16-32 px. Writes
packaging/icon.ico (every size Windows asks for), packaging/icon-512.png and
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
    d.rounded_rectangle((24, 24, S - 24, S - 24), radius=190, fill=DARK)
    # Forge glow behind everything.
    glow = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((170, 300, 860, 900), fill=(230, 120, 40, 120))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(90)))
    # The map: a parchment sheet, slightly turned, with mountains, a river and a dotted route.
    sheet = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheet)
    sd.rounded_rectangle((170, 120, 860, 640), radius=26, fill=PARCHMENT, outline=PARCHMENT_EDGE, width=14)
    ink = (96, 66, 34, 255)
    for mx, my, w_ in ((300, 330, 90), (400, 300, 110), (520, 340, 80)):
        sd.polygon([(mx - w_, my + 70), (mx, my - 60), (mx + w_, my + 70)], outline=ink, fill=(196, 164, 106, 255), width=12)
    river = [(640, 160), (610, 260), (680, 360), (640, 460), (700, 600)]
    sd.line(river, fill=(70, 110, 150, 255), width=26, joint='curve')
    for k in range(9):
        x = 230 + k * 60
        sd.ellipse((x - 9, 540 - 9 + (k % 2) * 8, x + 9, 540 + 9 + (k % 2) * 8), fill=(150, 40, 30, 255))
    img.alpha_composite(sheet.rotate(-6, resample=Image.Resampling.BICUBIC, center=(S / 2, S / 2)))
    # The anvil: a dark iron silhouette with a gold top edge.
    iron, edge = (46, 44, 48, 255), GOLD
    anvil = [(250, 640), (820, 640), (820, 690), (770, 720), (640, 720), (610, 800), (700, 860), (380, 860),
             (470, 800), (440, 720), (330, 720), (250, 680)]
    d.polygon(anvil, fill=iron)
    d.polygon([(190, 640), (250, 640), (250, 680)], fill=iron)                      # the horn
    d.line([(190, 640), (820, 640)], fill=edge, width=16)
    # The hammer: a head and a handle, raised over the anvil at an angle.
    hammer = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hammer)
    hd.rounded_rectangle((498, 200, 546, 560), radius=18, fill=(132, 88, 46, 255))   # handle, rising
    hd.rounded_rectangle((410, 510, 634, 636), radius=22, fill=(70, 68, 74, 255), outline=edge, width=12)  # head
    img.alpha_composite(hammer.rotate(-28, resample=Image.Resampling.BICUBIC, center=(522, 636)))
    # Sparks where hammer meets anvil.
    for cx, cy, r in ((660, 610, 26), (740, 570, 18), (380, 600, 16), (790, 620, 12), (700, 520, 10)):
        sp = Image.new('RGBA', (S, S), (0, 0, 0, 0))
        star(ImageDraw.Draw(sp), cx, cy, r * 3, r, (255, 214, 120, 255))
        img.alpha_composite(sp)
    return img


SOURCE = ROOT / 'packaging' / 'icon-source.png'      # the owner's painted icon (2026-11-29)


def from_source():
    """The painted icon: the whole picture for large sizes; for 16-32 px a close crop of the hammer, the
    sparks and the anvil (the frame and the map's detail turn to mush that small)."""
    art = Image.open(SOURCE).convert('RGBA')
    side = min(art.size)
    art = art.crop(((art.width - side) // 2, (art.height - side) // 2, (art.width + side) // 2,
                    (art.height + side) // 2)).resize((S, S), Image.Resampling.LANCZOS)
    close = art.crop((int(S * .14), int(S * .17), int(S * .96), int(S * .99))).resize((S, S), Image.Resampling.LANCZOS)
    return art, close


def main():
    if SOURCE.is_file():
        big, close = from_source()
        sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
        frames = [(close if n <= 32 else big).resize((n, n), Image.Resampling.LANCZOS) for n in sizes]
        frames[-1].save(ROOT / 'packaging' / 'icon.ico', sizes=[(n, n) for n in sizes], append_images=frames[:-1])
        big.resize((192, 192), Image.Resampling.LANCZOS).save(ROOT / 'src' / 'companion' / 'web' / 'static' / 'icon.png')
        big.resize((512, 512), Image.Resampling.LANCZOS).save(ROOT / 'packaging' / 'icon-512.png')
        print('wrote packaging/icon.ico, packaging/icon-512.png, src/companion/web/static/icon.png (from icon-source.png)')
        return
    _drawn()


def _drawn():
    big = draw()
    sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    big.resize((256, 256), Image.Resampling.LANCZOS).save(ROOT / 'packaging' / 'icon.ico',
                                                           sizes=[(s, s) for s in sizes])
    big.resize((192, 192), Image.Resampling.LANCZOS).save(ROOT / 'src' / 'companion' / 'web' / 'static' / 'icon.png')
    big.resize((512, 512), Image.Resampling.LANCZOS).save(ROOT / 'packaging' / 'icon-512.png')
    print('wrote packaging/icon.ico, packaging/icon-512.png, src/companion/web/static/icon.png')


if __name__ == '__main__':
    main()
