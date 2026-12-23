"""Plan overlays (owner 2026-12-01: "on the plan view ... buttons for 'show overlays' that will highlight things
like buildable ground, walkable ground, elevations, etc"): the plan picture with one layer of what the game
will see laid over it - read from the saved map itself (its heights, water and impassable flags), so it shows
the map as the game has it, not as the generator meant it.

Each overlay is drawn at the plan's own size and orientation (playable area, north up - preview.render), so
the plan's hover details still line up."""
import heapq
import math
from collections import deque
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

KINDS = ('buildable', 'walkable', 'elevation', 'water', 'pathing')
MAX_BUILD_SLOPE = .55      # terrain.MAX_BUILD_SLOPE: the game's own limit for placing buildings
IMPASSABLE_SLOPE = .95     # texturing.IMPASSABLE_SLOPE: steeper than this, nothing walks
DEEP = 6.0                 # deeper water than this can't be waded (terrain.DEEP_WATER)
INFANTRY_SPEED = 60.0      # BFME2 approximate infantry march speed (game units / sec)
CAVALRY_SPEED = 100.0      # BFME2 approximate cavalry march speed (game units / sec)
HEAVY_LAIRS = {'CaveTrollLair', 'CaveTrollLairSnow', 'FireDrakeLair', 'BarrowWightLair'}
SITE_SHORT = {
    'Outpost': 'Outpost', 'Inn': 'Inn', 'SignalFire': 'Signal fire',
    'ShipWright': 'Port', 'RuinedTower': 'Ruined tower',
}
LAIR_SHORT = {
    'WargLair': 'Warg lair', 'CaveTrollLair': 'Cave troll', 'CaveTrollLairSnow': 'Snow troll',
    'BarrowWightLair': 'Barrow-wight', 'SpiderLair': 'Spider lair', 'FireDrakeLair': 'Fire-drake',
    'MoriarGoblinLair': 'Goblin lair', 'MoriarGoblinLairSnow': 'Snow goblin',
}

LEGENDS = {
    'buildable': [('#3fbf5a', 'A farm or building fits here (big ones need a little more room)'),
                  ('#d9a43a', 'Walkable, but too uneven or too tight to build on'),
                  ('#c8423a', 'Impassable')],
    'walkable': [('#4aa3df', 'Open to armies'), ('#7fd6d0', 'Wadeable water'), ('#c8423a', 'Impassable: cliffs, rock, deep water')],
    'elevation': [('#1f5f73', 'Low'), ('#6aa84f', ''), ('#e8d26a', ''), ('#f4f1ea', 'High'),
                  ('#000000', 'Contour lines')],
    'water': [('#7fd6d0', 'Shallow: armies wade across'), ('#1d3f8f', 'Deep: ships only')],
    'pathing': [('#2f95d6', 'Flank & scout trails'),
                ('#e8ba3e', 'Primary march corridors'),
                ('#ef6622', 'Contested chokes & crossings'),
                ('#ff2e2e', 'High-probability clash hotspots')],
}


def _grids(m):
    """(z, water depth, impassable flags) over the playable area, row 0 = south."""
    from mapworkshop.formats import sections
    from mapworkshop.mapkit.graphics import records
    h = sections.read(m, 'HeightMapData')
    b = h['border']
    z = np.asarray(h['elevations'], float) * .0390625
    level = np.full(z.shape, -1e9)
    names = {m.names[c.name_id] for c in m.chunks}
    for chunk in ('StandingWaterAreas', 'RiverAreas'):
        if chunk not in names:
            continue
        for area in records(m, chunk):
            pts = area.get('points')
            if pts is None:
                cs = area['cross_sections']
                pts = [p[:2] for p in cs] + [p[2:] for p in reversed(cs)]
            if len(pts) < 3:
                continue
            im = Image.new('1', (z.shape[1], z.shape[0]))
            # water area points are world units over the playable area; the grid includes the border
            ImageDraw.Draw(im).polygon([(x / 10 + b, y / 10 + b) for x, y in pts], fill=1)
            level = np.where(np.asarray(im), np.maximum(level, area['water_height']), level)
    imp = np.zeros(z.shape, bool)
    try:
        arrays = sections.read(m, 'BlendTileData')['arrays']
        if 'impassable' in arrays and arrays['impassable'].shape == z.shape:
            imp = arrays['impassable'].astype(bool)
    except Exception:
        pass
    crop = (slice(b, z.shape[0] - b), slice(b, z.shape[1] - b)) if b else (slice(None), slice(None))
    return z[crop], (level - z)[crop], imp[crop]


def _bridge_deck_mask(m, shape):
    """Boolean mask (playable area, row 0 = south) of walk-on-top BFME2 bridge decks."""
    from companion.studio_terrain import BRIDGE_KITS
    h_play, w_play = shape
    im = None
    draw = None
    for o in m.objects():
        tpl = str(o.get('template', ''))
        kit = BRIDGE_KITS.get(tpl)
        if not kit:
            continue
        if im is None:
            im = Image.new('1', (w_play, h_play), 0)
            draw = ImageDraw.Draw(im)
        cx, cy = float(o.get('x', 0.0)), float(o.get('y', 0.0))
        eff_ang = float(o.get('angle', 0.0)) + float(kit.get('angle_offset', 0.0))
        props = {k: v for k, _, v in o.get('properties', ())}
        sc = max(0.5, min(2.0, float(props.get('objectPrototypeScale', 1.0) or 1.0)))
        ux, uy = -math.sin(eff_ang), math.cos(eff_ang)
        vx, vy = -uy, ux
        hl = 0.5 * kit['length'] * sc + 18.0
        hw = 0.5 * kit['width'] * sc * 0.95
        pts = [
            ((cx - ux * hl - vx * hw) / 10.0, (cy - uy * hl - vy * hw) / 10.0),
            ((cx + ux * hl - vx * hw) / 10.0, (cy + uy * hl - vy * hw) / 10.0),
            ((cx + ux * hl + vx * hw) / 10.0, (cy + uy * hl + vy * hw) / 10.0),
            ((cx - ux * hl + vx * hw) / 10.0, (cy - uy * hl + vy * hw) / 10.0),
        ]
        draw.polygon(pts, fill=1)
    if im is None:
        return np.zeros(shape, bool)
    return np.asarray(im, bool)


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _starts_from_map(m, h_cells, w_cells):
    """Fallback start points (world units) straight from a Map's Player_N_Start objects."""
    import re
    found = []
    for o in m.objects():
        props = {k: v for k, _, v in o['properties']}
        wp = str(props.get('waypointName', ''))
        match = re.fullmatch(r'Player_(\d+)_Start', wp)
        if match:
            if 'x' in o and 'y' in o:
                x, y = float(o['x']), float(o['y'])
            else:
                pos = o.get('position') or (0.0, 0.0, 0.0)
                x, y = float(pos[0]), float(pos[1])
            found.append((int(match.group(1)), x, y))
    found.sort()
    return [(x, y) for _, x, y in found]


def _clearance_field(blocked):
    """BFS distance (in coarse cells) from every walkable cell to the nearest impassable cell."""
    gh, gw = blocked.shape
    dist = np.full((gh, gw), 999, np.int16)
    q = deque()
    for r in range(gh):
        for c in range(gw):
            if blocked[r, c] or r == 0 or r == gh - 1 or c == 0 or c == gw - 1:
                dist[r, c] = 0
                q.append((r, c))
    while q:
        r, c = q.popleft()
        nd = dist[r, c] + 1
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < gh and 0 <= nc < gw and dist[nr, nc] > nd:
                dist[nr, nc] = nd
                q.append((nr, nc))
    return dist


def _snap_walkable(r, c, blocked):
    gh, gw = blocked.shape
    r = max(0, min(gh - 1, r))
    c = max(0, min(gw - 1, c))
    if not blocked[r, c]:
        return r, c
    for rad in range(1, max(gh, gw)):
        for dr in range(-rad, rad + 1):
            for dc in (-rad, rad) if abs(dr) < rad else range(-rad, rad + 1):
                nr, nc = r + dr, c + dc
                if 0 <= nr < gh and 0 <= nc < gw and not blocked[nr, nc]:
                    return nr, nc
    return r, c


def _dijkstra(sr, sc, blocked, cost, cell_u, penalty=None, target=None):
    """8-connected shortest walkable path grid from (sr, sc), distances in BFME2 game units."""
    gh, gw = blocked.shape
    dist = np.full((gh, gw), np.inf, np.float32)
    pr = np.full((gh, gw), -1, np.int16)
    pc = np.full((gh, gw), -1, np.int16)
    dist[sr, sc] = 0.0
    heap = [(0.0, sr, sc)]
    nbrs = ((-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
            (-1, -1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (1, 1, 1.4142))
    while heap:
        d, r, c = heapq.heappop(heap)
        if d > dist[r, c] + 1e-3:
            continue
        if target is not None and (r, c) == target:
            break
        for dr, dc, step_k in nbrs:
            nr, nc = r + dr, c + dc
            if 0 <= nr < gh and 0 <= nc < gw and not blocked[nr, nc]:
                w = float(cost[nr, nc])
                if penalty is not None:
                    w *= (1.0 + float(penalty[nr, nc]))
                nd = d + step_k * cell_u * w
                if nd < dist[nr, nc]:
                    dist[nr, nc] = nd
                    pr[nr, nc] = r
                    pc[nr, nc] = c
                    heapq.heappush(heap, (nd, nr, nc))
    return dist, pr, pc


def _trace_path(tr, tc, pr, pc):
    path = []
    r, c = tr, tc
    limit = pr.shape[0] * pr.shape[1]
    while r >= 0 and c >= 0 and len(path) < limit:
        path.append((r, c))
        nr, nc = int(pr[r, c]), int(pc[r, c])
        if nr == r and nc == c:
            break
        r, c = nr, nc
    return path


def _compass(u, v):
    ew = 'West' if u < 0.36 else ('East' if u > 0.64 else '')
    ns = 'North' if v < 0.36 else ('South' if v > 0.64 else '')
    if ns and ew:
        return f'{ns}-{ew.lower()}'
    return ns or ew or 'Central'


def _compute_pathing(m, result=None):
    """Compute real walkable pathing corridors, clash heatmap grids, and tactical intel."""
    z, depth, imp = _grids(m)
    h_full, w_full = z.shape
    dy, dx = np.gradient(z, 10.0)
    slope = np.hypot(dx, dy)
    wet_full = depth > 0
    deep_full = depth > DEEP
    bridges_full = _bridge_deck_mask(m, z.shape)
    blocked_full = (imp | deep_full | (slope > IMPASSABLE_SLOPE)) & ~bridges_full

    step = max(1, max(h_full, w_full) // 88)
    gh, gw = h_full // step, w_full // step
    cell_u = 10.0 * step
    h_trim, w_trim = gh * step, gw * step

    def blk_mean(arr):
        return arr[:h_trim, :w_trim].reshape(gh, step, gw, step).mean(axis=(1, 3))

    bridge_g = bridges_full[:h_trim, :w_trim].reshape(gh, step, gw, step).any(axis=(1, 3))
    blocked = (blk_mean(blocked_full.astype(np.float32)) >= 0.62) & ~bridge_g
    wet_g = (blk_mean((wet_full & ~bridges_full).astype(np.float32)) > 0.35) & ~bridge_g
    steep_g = blk_mean((slope > MAX_BUILD_SLOPE).astype(np.float32)) > 0.45
    z_g = blk_mean(z.astype(np.float32))
    cost = (1.0 + 0.35 * wet_g + 0.25 * steep_g).astype(np.float32)
    clearance = _clearance_field(blocked)

    ex = float(result.extent[0]) if result and getattr(result, 'extent', None) and result.extent[0] else w_full * 10.0
    ey = float(result.extent[1]) if result and getattr(result, 'extent', None) and result.extent[1] else h_full * 10.0
    starts = list(result.starts) if result and getattr(result, 'starts', None) else _starts_from_map(m, h_full, w_full)

    def world_to_rc(wx, wy):
        c = int(round((wx / ex) * (gw - 1)))
        r = int(round((wy / ey) * (gh - 1)))
        return max(0, min(gh - 1, r)), max(0, min(gw - 1, c))

    def rc_to_uv(r, c):
        # Plan image has north up (v=0 north, v=1 south); grid row 0 is south.
        return round(float(c + 0.5) / gw, 4), round(1.0 - float(r + 0.5) / gh, 4)

    base_rc = [_snap_walkable(*world_to_rc(x, y), blocked) for x, y in starts]
    n_bases = len(base_rc)

    # Team assignment (if team game was requested; otherwise FFA where all pairs are enemies)
    team_of = list(range(n_bases))
    req_teams = None
    if result is not None:
        ini_txt = getattr(result, 'ini', None) or ''
        if ini_txt:
            from companion import maps_library
            cfg = maps_library.settings_of(ini_txt)
            if isinstance(cfg, dict) and cfg.get('teams'):
                req_teams = cfg['teams']
    if req_teams and sum(req_teams) == n_bases:
        tlist = []
        for ti, cnt in enumerate(req_teams):
            tlist.extend([ti] * int(cnt))
        team_of = tlist

    dists, prs, pcs = [], [], []
    for sr, sc in base_rc:
        d, pr, pc = _dijkstra(sr, sc, blocked, cost, cell_u)
        dists.append(d)
        prs.append(pr)
        pcs.append(pc)

    lane_heat = np.zeros((gh, gw), np.float32)
    clash_heat = np.zeros((gh, gw), np.float32)
    enemy_walk_dists = []
    winding_ratios = []
    choke_cells = set()

    enemy_pairs = [(i, j) for i in range(n_bases) for j in range(i + 1, n_bases) if team_of[i] != team_of[j]]
    if not enemy_pairs:
        enemy_pairs = [(i, j) for i in range(n_bases) for j in range(i + 1, n_bases)]

    # Sort enemy pairs by proximity so flank passes prioritize the active frontlines
    pair_info = []
    for i, j in enemy_pairs:
        d_ij = float(dists[i][base_rc[j]])
        euclid = math.hypot(starts[i][0] - starts[j][0], starts[i][1] - starts[j][1])
        pair_info.append((d_ij, euclid, i, j))
    pair_info.sort(key=lambda t: t[0])

    # Helper: soft 3x3 brush stamp so 1-cell Dijkstra paths survive Gaussian smoothing cleanly
    def stamp(grid, r, c, val, rad=1):
        r0, r1 = max(0, r - rad), min(gh, r + rad + 1)
        c0, c1 = max(0, c - rad), min(gw, c + rad + 1)
        grid[r0:r1, c0:c1] += val

    flank_budget = 8
    for idx_pair, (d_ij, euclid, i, j) in enumerate(pair_info):
        if not math.isfinite(d_ij) or d_ij <= 0:
            continue
        enemy_walk_dists.append(d_ij)
        if euclid > 100.0:
            winding_ratios.append(d_ij / euclid)
        path = _trace_path(base_rc[j][0], base_rc[j][1], prs[i], pcs[i])
        if len(path) < 3:
            continue
        # Weight closer rivals slightly higher so 6-8p frontlines shine brightest
        pair_w = 1.0 if idx_pair < max(n_bases, 4) else 0.65
        for k, (r, c) in enumerate(path):
            stamp(lane_heat, r, c, pair_w * 0.7, rad=1)
            lane_heat[r, c] += pair_w * 0.8
            di = float(dists[i][r, c])
            dj = float(dists[j][r, c])
            if math.isfinite(di) and math.isfinite(dj):
                tot = max(di + dj, 1.0)
                meet = math.exp(-((abs(di - dj) / (0.16 * tot)) ** 2))
                clr = int(clearance[r, c])
                choke_boost = 1.0 + (1.5 if clr <= 2 else (0.8 if clr <= 4 else 0.0))
                if clr <= 3 and 0.15 < k / len(path) < 0.85:
                    choke_cells.add((r // 4, c // 4))
                wet_boost = 1.45 if wet_g[r, c] else 1.0
                if meet > 0.15:
                    stamp(clash_heat, r, c, pair_w * meet * choke_boost * wet_boost, rad=2)

        # Secondary flank corridor: softly penalize mid-section of primary route
        if idx_pair < flank_budget:
            pen = np.zeros((gh, gw), np.float32)
            lo_k, hi_k = max(1, len(path) // 6), max(2, len(path) - len(path) // 6)
            for r, c in path[lo_k:hi_k]:
                r0, r1 = max(0, r - 2), min(gh, r + 3)
                c0, c1 = max(0, c - 2), min(gw, c + 3)
                pen[r0:r1, c0:c1] = 0.85
            _, fpr, fpc = _dijkstra(base_rc[i][0], base_rc[i][1], blocked, cost, cell_u, penalty=pen, target=base_rc[j])
            fpath = _trace_path(base_rc[j][0], base_rc[j][1], fpr, fpc)
            for r, c in fpath:
                stamp(lane_heat, r, c, 0.35 * pair_w, rad=1)
                di, dj = float(dists[i][r, c]), float(dists[j][r, c])
                if math.isfinite(di) and math.isfinite(dj):
                    tot = max(di + dj, 1.0)
                    meet = math.exp(-((abs(di - dj) / (0.18 * tot)) ** 2))
                    if meet > 0.2:
                        stamp(clash_heat, r, c, 0.45 * pair_w * meet, rad=1)

    # Contested objectives: capturable sites & neutral creep lairs
    contested_objs = []
    placed_sites = list(result.placed_sites) if result and getattr(result, 'placed_sites', None) else []
    placed_lairs = list(result.placed_lairs) if result and getattr(result, 'placed_lairs', None) else []
    fords = list(result.fords) if result and getattr(result, 'fords', None) else []

    def eval_objective(obj_kind, label, wx, wy, weight, category):
        rr, cc = _snap_walkable(*world_to_rc(wx, wy), blocked)
        arr = sorted((float(dists[i][rr, cc]), i) for i in range(n_bases) if math.isfinite(float(dists[i][rr, cc])))
        if not arr:
            return
        d1, b1 = arr[0]
        # Find closest enemy to b1
        enemy_arr = [(d, bi) for d, bi in arr[1:] if team_of[bi] != team_of[b1]]
        d2, b2 = enemy_arr[0] if enemy_arr else (arr[1] if len(arr) > 1 else (float('inf'), -1))
        gap_s = round((d2 - d1) / CAVALRY_SPEED) if math.isfinite(d2) else 999
        gap_ratio = (d2 - d1) / max(d1, 450.0) if math.isfinite(d2) else 9.9
        is_contested = gap_ratio <= 0.25 or gap_s <= 4
        if is_contested and b2 >= 0:
            status = 'Contested'
            # Stamp approach lanes from both racing bases and heat at objective
            for bi in (b1, b2):
                for r, c in _trace_path(rr, cc, prs[bi], pcs[bi]):
                    stamp(lane_heat, r, c, 0.32, rad=1)
            stamp(clash_heat, rr, cc, weight, rad=3)
        elif gap_ratio <= 0.48:
            status = f'Lean P{b1 + 1}'
            for r, c in _trace_path(rr, cc, prs[b1], pcs[b1]):
                lane_heat[r, c] += 0.28
        else:
            status = f'Safe P{b1 + 1}'
        u, v = round(wx / ex, 4), round(1.0 - wy / ey, 4)
        contested_objs.append(dict(
            name=label, kind=category, code=obj_kind, at=[u, v], status=status,
            contested=is_contested, owner=b1 + 1, eta_cav_s=max(1, round(d1 / CAVALRY_SPEED)),
            eta_foot_s=max(1, round(d1 / INFANTRY_SPEED)), diff_s=gap_s if gap_s < 999 else None,
        ))

    for kind, wx, wy, *_ in placed_sites:
        eval_objective(kind, SITE_SHORT.get(kind, kind), wx, wy, 1.55, 'site')
    for kind, wx, wy, *_ in placed_lairs:
        heavy = kind in HEAVY_LAIRS
        eval_objective(kind, LAIR_SHORT.get(kind, kind), wx, wy, 1.05 if heavy else 0.65, 'heavy_lair' if heavy else 'lair')

    # Sort objectives: Contested first, sites before lairs, fastest ETA first
    contested_objs.sort(key=lambda o: (0 if o['contested'] else 1, 0 if o['kind'] == 'site' else (1 if o['kind'] == 'heavy_lair' else 2), o['eta_cav_s']))

    # Boost active fords on high-traffic corridors
    for fx, fy in fords:
        fr, fc = world_to_rc(fx, fy)
        r0, r1 = max(0, fr - 2), min(gh, fr + 3)
        c0, c1 = max(0, fc - 2), min(gw, fc + 3)
        if float(lane_heat[r0:r1, c0:c1].max()) > 0.5:
            stamp(clash_heat, fr, fc, 1.15, rad=2)

    # Smooth heat fields and normalize AFTER blur so peaks always reach full thermal intensity!
    def smooth_grid(arr, radius):
        mx = float(arr.max())
        if mx <= 1e-6:
            return np.zeros_like(arr)
        im = Image.fromarray(np.clip(arr / mx * 255.0, 0, 255).astype(np.uint8), 'L')
        im = im.filter(ImageFilter.GaussianBlur(radius=radius))
        blurred = np.asarray(im, np.float32)
        bmax = float(blurred.max())
        if bmax <= 1e-6:
            return np.zeros_like(arr)
        return np.clip(blurred / bmax, 0.0, 1.0)

    lane_s = smooth_grid(lane_heat, 2.4)
    clash_s = smooth_grid(clash_heat, 3.0)
    # Keep heat on walkable ground (gentle edge bleed for smooth coastlines)
    lane_s = np.where(blocked, lane_s * 0.14, lane_s)
    clash_s = np.where(blocked, clash_s * 0.14, clash_s)
    # Re-normalize on walkable cells so peak walkable hotspot = 1.0
    if float(clash_s.max()) > 1e-6:
        clash_s = clash_s / float(clash_s.max())
    if float(lane_s.max()) > 1e-6:
        lane_s = lane_s / float(lane_s.max())

    # Extract top 3-4 distinct predicted clash hotspots
    hotspots = []
    if float(clash_s.max()) > 0.18:
        work = clash_s.copy()
        min_sep = max(8, int(min(gh, gw) * 0.2))
        for _ in range(4):
            idx = int(np.argmax(work))
            pr_m, pc_m = divmod(idx, gw)
            val = float(work[pr_m, pc_m])
            if val < 0.34:
                break
            u, v = rc_to_uv(pr_m, pc_m)
            # Determine contextual hotspot label
            near_ford = any(math.hypot(fx / ex - u, (1.0 - fy / ey) - v) < 0.085 for fx, fy in fords)
            near_site = next((o for o in contested_objs if o['kind'] == 'site' and math.hypot(o['at'][0] - u, o['at'][1] - v) < 0.09), None)
            near_lair = next((o for o in contested_objs if o['kind'] == 'heavy_lair' and math.hypot(o['at'][0] - u, o['at'][1] - v) < 0.09), None)
            clr = int(clearance[pr_m, pc_m])
            region_dir = _compass(u, v)
            if near_site:
                name = f"Contested {near_site['name']}"
                hkind = 'objective'
            elif near_ford:
                name = f'{region_dir} Ford Clash'
                hkind = 'ford'
            elif clr <= 3:
                name = f'{region_dir} Pass Choke'
                hkind = 'choke'
            elif near_lair:
                name = f"Contested {near_lair['name']}"
                hkind = 'creep'
            else:
                name = f'{region_dir} Clash Zone'
                hkind = 'front'
            # Arrival ETA from two closest bases
            etas = sorted(float(dists[i][pr_m, pc_m]) for i in range(n_bases) if math.isfinite(float(dists[i][pr_m, pc_m])))
            eta_u = etas[1] if len(etas) > 1 else (etas[0] if etas else 0.0)
            eta_cav = max(1, round(eta_u / CAVALRY_SPEED))
            eta_foot = max(1, round(eta_u / INFANTRY_SPEED))
            hotspots.append(dict(
                name=name, kind=hkind, at=[u, v], intensity=round(val, 2),
                eta_cav_s=eta_cav, eta_foot_s=eta_foot,
                detail=f'~{eta_cav}s cav · ~{eta_foot}s foot to clash',
            ))
            # Suppress neighborhood
            rr_y, cc_x = np.ogrid[:gh, :gw]
            work[(rr_y - pr_m) ** 2 + (cc_x - pc_m) ** 2 <= min_sep ** 2] = 0.0

    # Openness / Chokepoint Index
    walk_cells = ~blocked
    walk_frac = float(walk_cells.mean()) if walk_cells.size else 1.0
    med_clr = float(np.median(clearance[walk_cells])) if walk_cells.any() else 0.0
    avg_winding = float(np.mean(winding_ratios)) if winding_ratios else 1.0
    # Combine clearance, walkable fraction, and route directness into a 0-100 openness score
    open_score = int(round(np.clip(
        (min(med_clr, 14.0) / 14.0) * 45.0 + walk_frac * 35.0 + max(0.0, 1.55 - avg_winding) / 0.55 * 20.0,
        5, 98,
    )))
    if open_score >= 76:
        open_label, flank_rating = '360° Flankable', 'High mobility'
    elif open_score >= 56:
        open_label, flank_rating = 'Open Maneuver', 'Multiple lanes'
    elif open_score >= 36:
        open_label, flank_rating = 'Choked Lanes', 'Key bottlenecks'
    else:
        open_label, flank_rating = 'Tight Funnel', 'Siege & defense'

    # Per-base tactical intelligence (walkable distances, high-ground, exposure)
    farms_per = [sum(1 for *_, s in result.farms if s == i) for i in range(n_bases)] if result and getattr(result, 'farms', None) else [0] * n_bases
    base_intel = []
    for i, (sr, sc) in enumerate(base_rc):
        # Nearest enemy walkable distance
        e_ds = [float(dists[i][base_rc[j]]) for j in range(n_bases) if j != i and (team_of[j] != team_of[i] or len(set(team_of)) == 1)]
        e_ds = [d for d in e_ds if math.isfinite(d)]
        we = round(min(e_ds)) if e_ds else None
        # Nearest lair walkable distance
        l_ds = [float(dists[i][_snap_walkable(*world_to_rc(lx, ly), blocked)]) for _, lx, ly, *_ in placed_lairs]
        l_ds = [d for d in l_ds if math.isfinite(d)]
        wl = round(min(l_ds)) if l_ds else None
        # High ground vs surrounding ring (6..14 coarse cells)
        yy, xx = np.ogrid[:gh, :gw]
        ring = ((yy - sr) ** 2 + (xx - sc) ** 2 >= 25) & ((yy - sr) ** 2 + (xx - sc) ** 2 <= 169) & (~blocked)
        elev_diff = float(z_g[sr, sc] - np.mean(z_g[ring])) if ring.any() else 0.0
        elev_tag = 'High ground' if elev_diff >= 4.5 else ('Lowland' if elev_diff <= -4.5 else 'Level')
        # Approach angles (8 compass rays out to 10 coarse cells)
        open_dirs = 0
        for ang in range(8):
            rad = ang * math.pi / 4.0
            clear = True
            for step_d in range(2, 11):
                nr, nc = int(round(sr + math.sin(rad) * step_d)), int(round(sc + math.cos(rad) * step_d))
                if not (0 <= nr < gh and 0 <= nc < gw) or blocked[nr, nc]:
                    clear = False
                    break
            if clear:
                open_dirs += 1
        exposure = 'Fortified' if open_dirs <= 3 else ('Guarded' if open_dirs <= 5 else 'Open 360°')
        base_intel.append(dict(
            base=i + 1, team=team_of[i] + 1, farms=farms_per[i],
            walk_enemy_u=we,
            walk_cav_s=max(1, round(we / CAVALRY_SPEED)) if we else None,
            walk_foot_s=max(1, round(we / INFANTRY_SPEED)) if we else None,
            walk_lair_u=round(wl) if wl else None,
            elevation=elev_tag, exposure=exposure, open_angles=open_dirs,
        ))

    # Walkable rush summary & Strategic Archetype + Briefing
    min_w = round(min(enemy_walk_dists)) if enemy_walk_dists else None
    max_w = round(max(enemy_walk_dists)) if enemy_walk_dists else None
    avg_w = round(sum(enemy_walk_dists) / len(enemy_walk_dists)) if enemy_walk_dists else None
    cav_s = max(1, round(min_w / CAVALRY_SPEED)) if min_w else None
    foot_s = max(1, round(min_w / INFANTRY_SPEED)) if min_w else None
    feats = getattr(result, 'features', {}) if result else {}
    landmass = feats.get('landmass', 'continent')
    realm = feats.get('realm', 'surface')
    ports = sum(1 for k, *_ in placed_sites if k == 'ShipWright')
    contested_count = sum(1 for o in contested_objs if o['contested'])

    if landmass == 'islands' or (min_w is None and ports):
        archetype = 'Naval Archipelago'
        brief = f'Separated by deep water ({ports} port{"s" if ports != 1 else ""}) — early ShipWright control decides map dominance.'
    elif n_bases < 2:
        archetype = 'Custom Scenario'
        brief = f'{open_label} terrain ({round(walk_frac * 100)}% walkable) — fewer than 2 standard skirmish start waypoints found.'
    elif min_w is None:
        archetype = 'Split Front'
        brief = f'Some bases are separated by impassable ground or deep water ({open_label.lower()}, {round(walk_frac * 100)}% walkable).'
    elif realm == 'underground':
        archetype = 'Subterranean Siege'
        brief = f'Carved halls with {open_label.lower()} ({f"~{cav_s}s cav / ~{foot_s}s foot" if cav_s else "tight corridors"}) — hold the cavern crossings.'
    elif min_w and min_w < 2600:
        archetype = 'Fast Skirmish Rush'
        hot = hotspots[0]['name'].lower() if hotspots else 'mid-field'
        brief = f'Aggressive tempo (~{cav_s}s cav / ~{foot_s}s foot walkable) — expect early raids around the {hot}.'
    elif open_score < 42:
        archetype = 'Chokepoint Brawl'
        hot = hotspots[0]['name'].lower() if hotspots else 'key passes'
        brief = f'Funneled battlefield ({len(choke_cells)} choke zone{"s" if len(choke_cells) != 1 else ""}) — archers, towers, and control of the {hot} shine.'
    elif min_w and min_w >= 4000:
        archetype = 'Macro Boom & Siege'
        brief = f'Long march (~{cav_s}s cav / ~{foot_s}s foot) favors fast farm expansion, creep leveling, and late-game siege armies.'
    else:
        archetype = 'Balanced Front'
        brief = f'{open_label} ({avg_winding:.2f}x route winding) with {contested_count} contested objective{"s" if contested_count != 1 else ""} and ~{cav_s}s cavalry timing.'

    tactics = dict(
        archetype=archetype,
        strategic_brief=brief,
        walkable_rush=dict(
            min_units=min_w, max_units=max_w, avg_units=avg_w,
            cavalry_sec=cav_s, infantry_sec=foot_s,
            winding_ratio=round(avg_winding, 2),
            route_style='Direct charge' if avg_winding < 1.12 else ('Gentle bend' if avg_winding < 1.28 else 'Winding passes'),
        ),
        openness=dict(
            score=open_score, label=open_label, flank_rating=flank_rating,
            chokes=len(choke_cells), walkable_pct=round(walk_frac * 100),
        ),
        hotspots=hotspots,
        contested_objectives=contested_objs[:10],
        contested_count=contested_count,
        base_intel=base_intel,
    )
    return lane_s, clash_s, hotspots, tactics


def _paint_pathing_rgba(lane_s, clash_s, hotspots):
    """Turn normalized lane & clash heat fields into a translucent thermal RGBA array (south row 0)."""
    gh, gw = lane_s.shape
    # Combine gentle corridor glow + intense clash hotspots
    combined = np.clip(lane_s * 0.45 + clash_s * 0.95, 0.0, 1.0)
    stops = np.array([
        _hex('#1e6aa8'),   # 0.00 cool flank blue
        _hex('#2ea6cf'),   # 0.25 teal scout lane
        _hex('#e8ba3e'),   # 0.52 amber main corridor
        _hex('#ef6622'),   # 0.76 ember contested choke
        _hex('#ff2b2b'),   # 1.00 red-hot clash zone
    ], float)
    pos = combined * (len(stops) - 1)
    k = np.minimum(pos.astype(int), len(stops) - 2)
    f = (pos - k)[..., None]
    rgb = stops[k] * (1.0 - f) + stops[k + 1] * f
    alpha = np.where(combined < 0.07, 0.0, np.clip(combined ** 0.72 * 210.0, 0.0, 215.0))
    out = np.zeros((gh, gw, 4), np.uint8)
    out[..., :3] = rgb.astype(np.uint8)
    out[..., 3] = alpha.astype(np.uint8)
    return out


def analyze_tactics(result):
    """Compute and cache real walkable pathing + clash hotspot tactical analytics for a forged result."""
    cached = getattr(result, '_tactics_cache', None)
    if cached is None:
        cached = _compute_pathing(result.map, result)
        result._tactics_cache = cached
    return cached[3]


def layer(m, kind, result=None):
    """The overlay as an RGBA array (playable area, row 0 = south)."""
    if kind == 'pathing':
        cached = getattr(result, '_tactics_cache', None) if result is not None else None
        if cached is None:
            cached = _compute_pathing(m, result)
            if result is not None:
                result._tactics_cache = cached
        return _paint_pathing_rgba(cached[0], cached[1], cached[2])
    z, depth, imp = _grids(m)
    dy, dx = np.gradient(z, 10.0)
    slope = np.hypot(dx, dy)
    wet = depth > 0
    deep = depth > DEEP
    bridges = _bridge_deck_mask(m, z.shape)
    blocked = imp | deep | (slope > IMPASSABLE_SLOPE)
    out = np.zeros(z.shape + (4,), np.uint8)

    def paint(mask, colour, alpha):
        out[mask] = (*_hex(colour), alpha)
    if kind == 'buildable':
        from companion import buildable                 # the game's own rule, not a slope
        fits = buildable.legal(z, blocked | wet | buildable.solids(m.objects(), z.shape))
        paint(~blocked & ~wet & ~fits, '#d9a43a', 120)
        paint(~blocked & ~wet & fits, '#3fbf5a', 95)
        paint(blocked, '#c8423a', 140)
    elif kind == 'walkable':
        walk_blocked = blocked & ~bridges
        walk_wet = wet & ~bridges
        paint(~walk_blocked & ~walk_wet, '#4aa3df', 80)
        paint(~walk_blocked & walk_wet, '#7fd6d0', 150)
        paint(bridges, '#e5d4a8', 190)
        paint(walk_blocked, '#c8423a', 150)
    elif kind == 'water':
        paint(wet & ~deep, '#7fd6d0', 190)
        paint(deep, '#1d3f8f', 170)
    elif kind == 'elevation':
        dry = ~wet
        lo, hi = (np.percentile(z[dry], 2), np.percentile(z[dry], 98)) if dry.any() else (z.min(), z.max())
        u = np.clip((z - lo) / max(hi - lo, 1.0), 0, 1)
        stops = np.array([_hex(c) for c in ('#1f5f73', '#6aa84f', '#e8d26a', '#f4f1ea')], float)
        pos = u * (len(stops) - 1)
        k = np.minimum(pos.astype(int), len(stops) - 2)
        f = (pos - k)[..., None]
        rgb = stops[k] * (1 - f) + stops[k + 1] * f
        out[..., :3] = rgb.astype(np.uint8)
        out[..., 3] = 120
        # contours: about a dozen over the map's range, at round heights
        span = max(hi - lo, 1.0)
        step = max(5.0, round(span / 12 / 5) * 5)
        band = np.floor(z / step)
        edge = np.zeros(z.shape, bool)
        edge[:-1, :] |= band[:-1, :] != band[1:, :]
        edge[:, :-1] |= band[:, :-1] != band[:, 1:]
        out[edge & dry] = (20, 20, 20, 190)
    else:
        raise ValueError(f'No such overlay: {kind}')
    return out


def render(preview, m, kind, result=None):
    """The plan picture (a PIL image) with the overlay laid over it, same size."""
    rgba = layer(m, kind, result=result)
    ov = Image.fromarray(rgba, 'RGBA').transpose(Image.Transpose.FLIP_TOP_BOTTOM)   # north up, as the plan
    resample = Image.Resampling.BILINEAR if kind in ('elevation', 'pathing') else Image.Resampling.NEAREST
    ov = ov.resize(preview.size, resample)
    if kind == 'pathing':
        # Draw subtle crisp hotspot crosshairs at the top predicted clash zones
        tactics = analyze_tactics(result) if result is not None else None
        if tactics and tactics.get('hotspots'):
            draw = ImageDraw.Draw(ov)
            pw, ph = preview.size
            for idx, hs in enumerate(tactics['hotspots'][:3]):
                cx, cy = int(hs['at'][0] * pw), int(hs['at'][1] * ph)
                rad = 22 if idx == 0 else 16
                draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=(255, 240, 190, 225), width=2)
                draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(255, 72, 48, 240), outline=(255, 245, 210, 240), width=1)
    base = preview.convert('RGBA')
    return Image.alpha_composite(base, ov).convert('RGB')
