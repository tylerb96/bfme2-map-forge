"""A top-down picture of the generated map for the GUI: each cell coloured by
its actual terrain texture (the texture file's mean colour), hill-shaded,
water tinted by depth, with trees, shrubs and rocks, farm markers, lairs,
capturable sites and the starts drawn over it. Not an in-game screenshot,
but close enough to judge a map before installing it."""
from functools import lru_cache
import math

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
        if layer in ('Hamlet', 'Camp', 'Ruins', 'Monument', 'Landmark'):
            draw.rectangle((u - 4, v - 4, u + 4, v + 4), fill=(170, 120, 80, 240), outline=(50, 30, 10, 255))
        elif template == 'FarmTemplate':
            s = 5
            draw.rectangle((u - s, v - s, u + s, v + s), fill=(235, 200, 70, 230), outline=(60, 40, 0, 255))
        elif template.endswith('Lair') or template.endswith('LairSnow'):
            draw.polygon([(u, v - 8), (u - 7, v + 6), (u + 7, v + 6)], fill=(200, 40, 40, 240), outline=(40, 0, 0, 255))
        elif template in ('Outpost', 'Inn', 'SignalFire', 'ShipWright', 'RuinedTower', 'RuinedTowerSnow'):
            draw.ellipse((u - 6, v - 6, u + 6, v + 6), fill=(250, 250, 250, 240), outline=(30, 60, 160, 255), width=2)
        elif k == 'tree' or layer in ('FeatureTrees',):
            r = (32 if layer != 'FeatureTrees' else 55) * scale / 10   # crowns ~60-110 units across
            draw.ellipse((u - r, v - r, u + r, v + r), fill=(22, 70, 26, 235), outline=(10, 30, 10, 160))
        elif k == 'shrub' or layer in ('GroundCover',):
            draw.ellipse((u - 1.2, v - 1.2, u + 1.2, v + 1.2), fill=(70, 110, 45, 210))
        elif 'Rock' in layer or 'Scree' in layer or 'Boulder' in layer or 'Stones' in layer:
            r = 2.2 if layer == 'BoulderGroups' else 1.2
            draw.ellipse((u - r, v - r, u + r, v + r), fill=(150, 150, 145, 230))
        elif layer.startswith('SceneGrp:') or layer == 'EditorAsset':
            from companion.studio_terrain import BRIDGE_KITS as _BK
            if template not in ('CaptureFlag', *_BK.keys()) and 'sky' not in template.lower():
                s = 4.5 if layer == 'EditorAsset' else 4.0
                draw.rectangle((u - s, v - s, u + s, v + s), fill=(182, 130, 82, 245), outline=(52, 30, 12, 255))
    for n, u, v in sorted(starts):
        color = PLAYER_COLORS[(n - 1) % len(PLAYER_COLORS)]
        draw.ellipse((u - 11, v - 11, u + 11, v + 11), fill=color, outline='white', width=2)
        draw.text((u - 3, v - 6), str(n), fill='black')
    return image


def render_map(m, size=900):
    """Render a top-down Plan picture directly from any parsed BFME2 .map
    (community custom maps, official maps, or Map Forge maps) in the exact same
    playable-area north-up frame as render(), so overlays and hover markers align."""
    import re
    from companion import overlays as ov
    hm = m.heightmap()
    b = int(hm['border'])
    z = np.asarray(hm['elevations'], float) * 0.0390625
    dy, dx = np.gradient(z * 2.4, 10.0)
    norm = np.sqrt(dx * dx + dy * dy + 1.0)
    light = np.clip((-.5 * dx + .55 * dy + .75) / norm, .1, 1.2)
    inner = z[b:z.shape[0] - b, b:z.shape[1] - b] if b else z
    lo, hi = (np.percentile(inner, 3), np.percentile(inner, 97)) if inner.size else (0.0, 1.0)
    tint = .8 + .35 * np.clip((z - lo) / max(hi - lo, 1.0), 0.0, 1.0)

    # Decode BlendTileData terrain textures when present; otherwise use an earthy elevation ramp.
    base_rgb = None
    try:
        from mapworkshop.formats.terrain import decode_blend
        chunk = m.chunk('BlendTileData')
        blend = decode_blend(chunk.data, chunk.version, m)
        names = [t['name'] for t in blend['textures']]
        if names:
            tiles = blend['arrays']['tiles'].astype(np.int32) // 4
            starts_arr = np.array([t['cell_start'] for t in blend['textures']])
            labels = np.clip(np.searchsorted(starts_arr, tiles, side='right') - 1, 0, len(names) - 1)
            colors = np.array([_texture_color(n) for n in names])
            if labels.shape == z.shape:
                base_rgb = colors[labels]
    except Exception:
        base_rgb = None
    if base_rgb is None:
        u = np.clip((z - lo) / max(hi - lo, 1.0), 0.0, 1.0)
        base_rgb = np.stack([92 + 52 * u, 108 + 38 * u, 68 + 36 * u], axis=-1)

    rgb = base_rgb * ((.4 + .62 * light) * tint)[..., None]
    rgb = rgb[b:z.shape[0] - b, b:z.shape[1] - b] if b else rgb

    # Per-cell water depth and impassable flags from the map's actual water & blend chunks
    try:
        _, depth_play, imp_play = ov._grids(m)
        if depth_play.shape == rgb.shape[:2]:
            d_clip = np.clip(depth_play, 0.0, 30.0)
            wet = d_clip > 0
            if wet.any():
                shade = (np.array([46.0, 92.0, 112.0]) * (1.0 - d_clip[..., None] / 45.0)
                         + np.array([20.0, 45.0, 70.0]) * (d_clip[..., None] / 45.0))
                rgb[wet] = (.35 * rgb + .65 * shade)[wet]
        if imp_play.shape == rgb.shape[:2] and imp_play.any():
            rgb[imp_play] = rgb[imp_play] * 0.78 + np.array([26.0, 24.0, 22.0]) * 0.22
    except Exception:
        pass

    image = Image.fromarray(np.uint8(np.clip(rgb, 0, 255))).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    scale = size / max(1, max(image.size))
    image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(image, 'RGBA')
    h_px = image.height

    def px(x, y):
        return x / 10.0 * scale, h_px - y / 10.0 * scale

    from companion.studio_terrain import BRIDGE_KITS
    site_names = {'Outpost', 'Inn', 'SignalFire', 'ShipWright', 'RuinedTower', 'RuinedTowerSnow',
                  'NeutralOutpost', 'OutpostNeutral', 'InnNeutral', 'SignalFireNeutral', 'ShipWrightNeutral'}
    all_objs = list(m.objects())
    # Draw road segment pairs (flags 2=START -> 4=END) cleanly underneath bridges and objectives.
    road_w = max(2, round(size / 260))
    for i in range(len(all_objs) - 1):
        oa = all_objs[i]
        if not (int(oa.get('flags', 0)) & 2):
            continue
        ob = all_objs[i + 1]
        if not (int(ob.get('flags', 0)) & 4):
            continue
        pa = px(float(oa.get('x', 0.0)), float(oa.get('y', 0.0)))
        pb = px(float(ob.get('x', 0.0)), float(ob.get('y', 0.0)))
        tpl_r = str(oa.get('template', '')).lower()
        r_col = (145, 118, 92, 165) if 'mordor' in tpl_r else ((205, 185, 140, 140) if 'rohan' in tpl_r else (206, 178, 124, 175))
        draw.line([pa, pb], fill=(60, 46, 30, 140), width=road_w + 2)
        draw.line([pa, pb], fill=r_col, width=road_w)

    # Draw bridges next (authentic deck & parapets per retail kit) so they stand cleanly over rivers/lakes/chasms.
    bridge_fills = {
        'IronHillsBridge01': (210, 194, 166, 255),
        'ShireBridge': (196, 168, 126, 255),
        'RivBridge': (226, 224, 214, 255),
        'GondorIthilienBridge': (216, 212, 200, 255),
        'ElvenBridge': (222, 214, 186, 255),
        'GenericTreeBridge': (168, 126, 84, 255),
        'LavaBridge': (122, 114, 118, 255),
    }
    for o in all_objs:
        template = str(o.get('template', ''))
        kit = BRIDGE_KITS.get(template)
        if not kit:
            continue
        x, y = float(o.get('x', 0.0)), float(o.get('y', 0.0))
        eff_ang = float(o.get('angle', 0.0)) + float(kit.get('angle_offset', 0.0))
        props = {k: v for k, _, v in o.get('properties', ())}
        sc = max(0.5, min(2.0, float(props.get('objectPrototypeScale', 1.0) or 1.0)))
        ux, uy = -math.sin(eff_ang), math.cos(eff_ang)
        vx, vy = -uy, ux
        hl = 0.5 * kit['length'] * sc
        hw = max(0.5 * kit['width'] * sc, 50.0)
        p_out = [
            px(x - ux * hl - vx * (hw + 14), y - uy * hl - vy * (hw + 14)),
            px(x + ux * hl - vx * (hw + 14), y + uy * hl - vy * (hw + 14)),
            px(x + ux * hl + vx * (hw + 14), y + uy * hl + vy * (hw + 14)),
            px(x - ux * hl + vx * (hw + 14), y - uy * hl + vy * (hw + 14)),
        ]
        p_in = [
            px(x - ux * (hl - 8) - vx * (hw * 0.72), y - uy * (hl - 8) - vy * (hw * 0.72)),
            px(x + ux * (hl - 8) - vx * (hw * 0.72), y + uy * (hl - 8) - vy * (hw * 0.72)),
            px(x + ux * (hl - 8) + vx * (hw * 0.72), y + uy * (hl - 8) + vy * (hw * 0.72)),
            px(x - ux * (hl - 8) + vx * (hw * 0.72), y - uy * (hl - 8) + vy * (hw * 0.72)),
        ]
        deck_fill = bridge_fills.get(template, (210, 194, 166, 255))
        draw.polygon(p_out, fill=(44, 36, 28, 255))
        draw.polygon(p_in, fill=deck_fill)

    starts = []
    for o in m.objects():
        template = str(o.get('template', ''))
        x, y = float(o.get('x', 0.0)), float(o.get('y', 0.0))
        props = {k: v for k, _, v in o.get('properties', ())}
        layer = str(props.get('objectLayer', ''))
        u, v = px(x, y)
        if template == '*Waypoints/Waypoint':
            match = re.fullmatch(r'Player_(\d+)_Start', str(props.get('waypointName', '')))
            if match:
                starts.append((int(match.group(1)), u, v))
            continue
        if not (-20 <= u <= image.width + 20 and -20 <= v <= image.height + 20):
            continue
        k = kind(template)
        tl = template.lower()
        if tl == 'farmtemplate' or tl.startswith('farmtemplate'):
            s = 5
            draw.rectangle((u - s, v - s, u + s, v + s), fill=(235, 200, 70, 230), outline=(60, 40, 0, 255))
        elif template.endswith('Lair') or template.endswith('LairSnow'):
            draw.polygon([(u, v - 8), (u - 7, v + 6), (u + 7, v + 6)], fill=(200, 40, 40, 240), outline=(40, 0, 0, 255))
        elif template in site_names:
            draw.ellipse((u - 6, v - 6, u + 6, v + 6), fill=(250, 250, 250, 240), outline=(30, 60, 160, 255), width=2)
        elif layer in ('Hamlet', 'Camp', 'Ruins', 'Monument', 'Landmark'):
            draw.rectangle((u - 4, v - 4, u + 4, v + 4), fill=(170, 120, 80, 240), outline=(50, 30, 10, 255))
        elif k == 'tree' or layer in ('FeatureTrees',):
            r = (32 if layer != 'FeatureTrees' else 55) * scale / 10.0
            draw.ellipse((u - r, v - r, u + r, v + r), fill=(22, 70, 26, 235), outline=(10, 30, 10, 160))
        elif k == 'shrub' or layer in ('GroundCover',):
            draw.ellipse((u - 1.2, v - 1.2, u + 1.2, v + 1.2), fill=(70, 110, 45, 210))
        elif 'Rock' in layer or 'Scree' in layer or 'Boulder' in layer or 'Stones' in layer or 'rock' in tl or 'boulder' in tl:
            r = 2.2 if layer == 'BoulderGroups' else 1.2
            draw.ellipse((u - r, v - r, u + r, v + r), fill=(150, 150, 145, 230))
        elif layer.startswith('SceneGrp:') or layer == 'EditorAsset':
            if (int(o.get('flags', 0)) & 6) == 0 and template not in BRIDGE_KITS and template != 'CaptureFlag' and 'sky' not in tl:
                s = 4.5 if layer == 'EditorAsset' else 4.0
                draw.rectangle((u - s, v - s, u + s, v + s), fill=(182, 130, 82, 245), outline=(52, 30, 12, 255))
    for n, u, v in sorted(starts):
        color = PLAYER_COLORS[(n - 1) % len(PLAYER_COLORS)]
        draw.ellipse((u - 11, v - 11, u + 11, v + 11), fill=color, outline='white', width=2)
        draw.text((u - 3, v - 6), str(n), fill='black')
    return image
