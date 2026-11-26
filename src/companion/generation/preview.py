"""A top-down picture of the generated map for the GUI: each cell coloured by
its actual terrain texture (the texture file's mean colour), hill-shaded,
water tinted by depth, with trees, shrubs and rocks, farm markers, lairs,
capturable sites and the starts drawn over it. Not an in-game screenshot,
but close enough to judge a map before installing it."""
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw

from companion.biomes.ecology import kind

PLAYER_COLORS = ['#e35548', '#438fe5', '#55bd56', '#e3cb51', '#b56bea', '#42c6c3', '#f08a3c', '#e8e8e8']


@lru_cache(maxsize=256)
def _texture_color(name):
    try:
        from mapworkshop.assets.library import GameAssets
        assets = GameAssets.shared()
        image = assets.image(assets.terrain_textures[name.lower()])
        rgb = np.asarray(image, float)[..., :3]
        return tuple(float(v) for v in rgb.reshape(-1, 3).mean(0))
    except Exception:
        return (110.0, 120.0, 80.0)


def render(t, palette, labels, objects, size=900, routes=(), route_kind=None, bridges=()):
    """routes: the main travel routes (world polylines) drawn as roads
    (route_kind 'road') or footpaths ('trail') - road pieces are only a
    faint texture in the ground colours, too subtle to see at this scale."""
    z = t.z
    # Exaggerated relief so the map's big shapes read at a glance: hill
    # shading with 2.4x vertical exaggeration, plus a gentle elevation tint
    # (high ground lighter, low ground darker).
    dy, dx = np.gradient(z * 2.4, 10.0)
    norm = np.sqrt(dx * dx + dy * dy + 1)
    light = np.clip((-.5 * dx + .55 * dy + .75) / norm, .1, 1.2)
    b0 = t.border
    inner = z[b0:-b0, b0:-b0] if b0 else z
    lo, hi = np.percentile(inner, 3), np.percentile(inner, 97)
    tint = .8 + .35 * np.clip((z - lo) / max(hi - lo, 1.0), 0, 1)
    colors = np.array([_texture_color(n) for n in palette])
    rgb = colors[labels] * ((.4 + .62 * light) * tint)[..., None]
    if t.water_level is not None:
        depth = np.clip(t.water_level - z, 0, 30)
        wet = depth > 0
        shade = np.array([46, 92, 112]) * (1 - depth[..., None] / 45) + np.array([20, 45, 70]) * (depth[..., None] / 45)
        rgb[wet] = (.35 * rgb + .65 * shade)[wet]
    b = t.border
    rgb = rgb[b:z.shape[0] - b, b:z.shape[1] - b]
    image = Image.fromarray(np.uint8(np.clip(rgb, 0, 255))).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    scale = size / max(image.size)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(image, 'RGBA')
    h_px = image.height

    def px(x, y):
        return x / 10 * scale, h_px - y / 10 * scale

    for line in routes if route_kind else ():
        pts = [px(x, y) for x, y in line]
        if len(pts) < 2:
            continue
        if route_kind == 'road':
            draw.line(pts, fill=(196, 170, 120, 150), width=max(2, round(size / 300)), joint='curve')
        else:
            for k in range(0, len(pts) - 1, 2):
                draw.line(pts[k:k + 2], fill=(205, 185, 140, 120), width=max(1, round(size / 450)))

    # Stone bridges (underground): a pale deck with dark parapets.
    for a, b in bridges:
        draw.line([px(*a), px(*b)], fill=(40, 34, 28, 255), width=max(5, round(size / 110)))
        draw.line([px(*a), px(*b)], fill=(196, 182, 156, 255), width=max(3, round(size / 160)))

    starts = []
    for o in objects:
        template, x, y = o['template'], o['x'], o['y']
        layer = next((v for k, _, v in o['properties'] if k == 'objectLayer'), '')
        u, v = px(x, y)
        k = kind(template)
        if template == '*Waypoints/Waypoint':
            name = next((v for k2, _, v in o['properties'] if k2 == 'waypointName'), '')
            if name.startswith('Player_') and name.endswith('_Start'):
                starts.append((int(name.split('_')[1]), u, v))
            continue
        if layer in ('Hamlet', 'Camp', 'Ruins', 'Monument'):
            draw.rectangle((u - 4, v - 4, u + 4, v + 4), fill=(170, 120, 80, 240), outline=(50, 30, 10, 255))
        elif template == 'FarmTemplate':
            s = 5
            draw.rectangle((u - s, v - s, u + s, v + s), fill=(235, 200, 70, 230), outline=(60, 40, 0, 255))
        elif template.endswith('Lair'):
            draw.polygon([(u, v - 8), (u - 7, v + 6), (u + 7, v + 6)], fill=(200, 40, 40, 240), outline=(40, 0, 0, 255))
        elif template in ('Outpost', 'Inn', 'SignalFire', 'ShipWright'):
            draw.ellipse((u - 6, v - 6, u + 6, v + 6), fill=(250, 250, 250, 240), outline=(30, 60, 160, 255), width=2)
        elif k == 'tree' or layer in ('FeatureTrees',):
            r = (32 if layer != 'FeatureTrees' else 55) * scale / 10   # crowns ~60-110 units across
            draw.ellipse((u - r, v - r, u + r, v + r), fill=(22, 70, 26, 235), outline=(10, 30, 10, 160))
        elif k == 'shrub' or layer in ('GroundCover',):
            draw.ellipse((u - 1.2, v - 1.2, u + 1.2, v + 1.2), fill=(70, 110, 45, 210))
        elif 'Rock' in layer or 'Scree' in layer or 'Boulder' in layer or 'Stones' in layer:
            r = 2.2 if layer == 'BoulderGroups' else 1.2
            draw.ellipse((u - r, v - r, u + r, v + r), fill=(150, 150, 145, 230))
    for n, u, v in sorted(starts):
        color = PLAYER_COLORS[(n - 1) % len(PLAYER_COLORS)]
        draw.ellipse((u - 11, v - 11, u + 11, v + 11), fill=color, outline='white', width=2)
        draw.text((u - 3, v - 6), str(n), fill='black')
    return image
