"""Playability and map flow, measured on a generated map.

variety.py says how different maps are; this says how they PLAY: the
route and the narrowest choke between neighbouring enemies, who owns how
much land, how sites and lairs are shared, and how armies flow between bases
(one meat-grinder lane, or several ways round). It reads the terrain the
game will see (walkable = not too steep, not deep water, not impassable rock)
and never changes a map.

    local\\winvenv\\Scripts\\python tools\\skew.py 10 --seed 11 --probe     # measured in the skew run
    local\\winvenv\\Scripts\\python tools\\playability.py --report local\\wip\\skew_11.jsonl

measure(t, r, players, teams) returns, per map:
- choke / ratio: per base, the widest-path width and the land-route ratio to
  its nearest enemy (0 width = under one probe cell: a sliver);
- pspread / tspread / small_per_head: land reached first from each base, by
  player and by team (uneven teams: the smaller side's land per head against
  a fair share);
- *_pp and same_site_kinds / same_lair_kinds: what each share was given, by
  kind, using the generator's own share owner;
- walk/cliff/deep/shallow shares, for comparison with the official maps
  (tools/data/official.json);
- flow (per neighbouring-enemy pair, on a 100-unit grid):
  frontage   the narrowest cross-section between the two (a minimum cut:
             the total width armies can pass side by side), world units;
  lanes      how many separate gaps of >= 200 that narrowest cut crosses;
  alt        the best route avoiding the first route's gap, / the best route
             (1.0-1.15 two equal ways; 1.15-1.5 a real choice; none = one way);
  fronts     separate stretches where the two bases' land meets;
  funnel     of 12 near-shortest routes (each under a different smooth random
             cost field), the share crossing the halfway line at the same place
             (1.0 = one funnel), and routes_used = how many separate crossings;
  and per map: funnel (mean over pairs) and objectives_off_route (share of
  sites and lairs >= 400 from the main routes).
These flow measures are calibrated against the official maps and the owner's
ratings before they are used as gates (roadmap F0).
"""
import heapq
import math
import os
import sys
from collections import Counter, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src', ROOT / 'vendor' / 'bfme2-map-studio'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

PROBE = 40.0          # world units per probe cell (routes, chokes, territory)
FLOW = 100.0          # world units per flow cell (cuts, lanes, fronts, funnels)
LANE_MIN = 200.0      # a gap narrower than this isn't a lane (official mp minimum choke ~140)
CUT_CAP = 45          # stop the cut at 45 cells (4,500 wide): beyond that the ground is simply open
N8 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def team_ids(players, teams):
    """Team of each start: teams are consecutive blocks of starts (pipeline's share order)."""
    if not teams:
        return list(range(players))
    out = []
    for k, n in enumerate(teams):
        out += [k] * n
    return out


def _walk(t):
    import numpy as np
    from companion.generation import texturing
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep
    if getattr(t, 'rock', None) is not None:
        walk = walk & ~t.rock
    return np.asarray(walk, bool)


def _pool(mask, k):
    """A coarse grid: a cell is open when most of its k x k block is."""
    import numpy as np
    h, w = (mask.shape[0] // k) * k, (mask.shape[1] // k) * k
    return mask[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3)) >= .5


def _bfs(mask, srcs):
    import numpy as np
    h, w = mask.shape
    dist = np.full(mask.shape, -1, np.int32)
    own = np.full(mask.shape, -1, np.int16)
    q = deque()
    for k, s in enumerate(srcs):
        if s is None:
            continue
        dist[s] = 0
        own[s] = k
        q.append(s)
    while q:
        r, c = q.popleft()
        d = dist[r, c] + 1
        o = own[r, c]
        for dr, dc in N8:
            a, b = r + dr, c + dc
            if 0 <= a < h and 0 <= b < w and mask[a, b] and dist[a, b] < 0:
                dist[a, b] = d
                own[a, b] = o
                q.append((a, b))
    return dist, own


def _nearest_open(rc, mask, rad=10):
    r0, c0 = rc
    h, w = mask.shape
    if 0 <= r0 < h and 0 <= c0 < w and mask[r0, c0]:
        return (r0, c0)
    best = None
    for dr in range(-rad, rad + 1):
        for dc in range(-rad, rad + 1):
            a, b = r0 + dr, c0 + dc
            if 0 <= a < h and 0 <= b < w and mask[a, b]:
                d = dr * dr + dc * dc
                if best is None or d < best[0]:
                    best = (d, (a, b))
    return best[1] if best else None


def _dijkstra(mask, src, cost=None, targets=None):
    """Shortest distances (diagonal steps sqrt 2) and parents on an open mask."""
    import numpy as np
    h, w = mask.shape
    dist = np.full(mask.shape, np.inf)
    par = {}
    dist[src] = 0.0
    pq = [(0.0, src)]
    left = set(targets or ())
    while pq:
        d, (r, c) = heapq.heappop(pq)
        if d > dist[r, c]:
            continue
        if (r, c) in left:
            left.discard((r, c))
            if not left:
                break
        for dr, dc in N8:
            a, b = r + dr, c + dc
            if 0 <= a < h and 0 <= b < w and mask[a, b]:
                step = 1.4142 if dr and dc else 1.0
                if cost is not None:
                    step *= cost[a, b]
                nd = d + step
                if nd < dist[a, b]:
                    dist[a, b] = nd
                    par[(a, b)] = (r, c)
                    heapq.heappush(pq, (nd, (a, b)))
    return dist, par


def _path(par, src, dst):
    out = [dst]
    while out[-1] != src:
        nxt = par.get(out[-1])
        if nxt is None:
            return []
        out.append(nxt)
    return out[::-1]


def _components(cells, gap=1):
    """Groups of grid cells touching within `gap` cells (8-neighbour)."""
    left = set(cells)
    groups = []
    while left:
        seed = left.pop()
        group = [seed]
        q = deque([seed])
        while q:
            r, c = q.popleft()
            for dr in range(-gap, gap + 1):
                for dc in range(-gap, gap + 1):
                    n = (r + dr, c + dc)
                    if n in left:
                        left.discard(n)
                        group.append(n)
                        q.append(n)
        groups.append(group)
    return groups


def _min_cut(mask, src_cells, dst_cells, cap=CUT_CAP):
    """Minimum vertex cut (each open cell carries one unit, 4-neighbour moves)
    between two groups of cells: returns (flow, cut cells, hit_cap)."""
    h, w = mask.shape
    src = set(src_cells)
    dst = set(dst_cells)
    node = {}                     # cell -> 1 if its in->out edge carries flow
    edge = Counter()              # (cell_from, cell_to) -> flow on out(a)->in(b)

    def search():
        # States: (cell, 0) = in-node, (cell, 1) = out-node. Source cells start "out".
        par = {}
        q = deque()
        for s in src:
            par[(s, 1)] = None
            q.append((s, 1))
        while q:
            cell, side = q.popleft()
            r, c = cell
            if side == 0:
                if cell in dst:
                    return par, (cell, 0)
                nxt = []
                if not node.get(cell):
                    nxt.append(((cell, 1), 'node'))
                for dr, dc in N4:          # reverse of a used out(b)->in(cell)
                    b = (r + dr, c + dc)
                    if edge[(b, cell)] > 0:
                        nxt.append(((b, 1), ('back', b, cell)))
            else:
                nxt = []
                if node.get(cell) and cell not in src:
                    nxt.append(((cell, 0), 'unnode'))
                for dr, dc in N4:
                    a, b = r + dr, c + dc
                    if 0 <= a < h and 0 <= b < w and mask[a, b]:
                        nxt.append((((a, b), 0), ('fwd', cell, (a, b))))
            for st, how in nxt:
                if st not in par:
                    par[st] = ((cell, side), how)
                    q.append(st)
        return par, None

    flow = 0
    while flow < cap:
        par, end = search()
        if end is None:
            break
        st = end
        while par[st] is not None:
            prev, how = par[st]
            if how == 'node':
                node[st[0]] = 1
            elif how == 'unnode':
                node[st[0]] = 0
            elif how[0] == 'fwd':
                _, a, b = how
                if edge[(b, a)] > 0:
                    edge[(b, a)] -= 1
                else:
                    edge[(a, b)] += 1
            else:
                _, b, a = how
                edge[(b, a)] -= 1
            st = prev
        flow += 1
    if flow >= cap:
        return flow, [], True
    par, _ = search()
    reach_in = {s[0] for s in par if s[1] == 0}
    reach_out = {s[0] for s in par if s[1] == 1}
    cut = [c for c in reach_in if c not in reach_out and c not in src]
    # On open ground the narrowest cut is the ring hugging a base itself: nothing between the bases is
    # narrower than the base's own surroundings - that is open, not one lane.
    hug = {(a + da, b + db) for a, b in src | dst for da in range(-2, 3) for db in range(-2, 3)}
    if cut and all(c in hug for c in cut):
        return flow, [], True
    return flow, cut, False


def _flow(t, r, players, teams, tid, objectives):
    """The flow measures on a 100-unit grid (module docstring)."""
    import numpy as np
    from companion.generation import terrain
    k = max(1, int(round(FLOW / terrain.CELL)))
    g = _pool(_walk(t), k)
    h, w = g.shape

    def cell(x, y):
        rr, cc = t.cell(x, y)
        return min(rr // k, h - 1), min(cc // k, w - 1)

    sc = [_nearest_open(cell(x, y), g) for x, y in r.starts]
    yard = int(math.ceil(600 / FLOW))
    _, own = _bfs(g, sc)
    pairs = set()
    for i in range(players):
        foes = [j for j in range(players) if tid[j] != tid[i]]
        if foes and sc[i] is not None:
            j = min(foes, key=lambda q: math.dist(r.starts[i], r.starts[q]))
            if sc[j] is not None:
                pairs.add(tuple(sorted((i, j))))
    per = []
    routes = []
    for i, j in sorted(pairs):
        def near(s):
            return [(a, b) for a in range(s[0] - 3, s[0] + 4) for b in range(s[1] - 3, s[1] + 4)
                    if 0 <= a < h and 0 <= b < w and g[a, b]]
        flow, cut, open_ = _min_cut(g, near(sc[i]), near(sc[j]))
        # Pieces of the cut split only by a small obstacle (under ~300: a boulder, a pool) are one lane -
        # armies flow round them; a real second lane lies beyond a bigger mass.
        gaps = _components(cut, gap=3) if cut else []
        lanes = sum(1 for grp in gaps if len(grp) * FLOW >= LANE_MIN) if not open_ else None
        d1, par = _dijkstra(g, sc[i], targets=[sc[j]])
        if not np.isfinite(d1[sc[j]]):
            per.append(dict(pair=[i, j], frontage=0, lanes=0, alt=None, fronts=0, open=False))
            continue
        path = _path(par, sc[i], sc[j])
        routes.append(path)
        alt = None
        if gaps and not open_:
            # A diagonal step can slip between two cut cells (the cut is for straight steps), so a
            # route uses a gap when it passes within one cell of it.
            on = {(a + da, b + db) for a, b in path for da in (-1, 0, 1) for db in (-1, 0, 1)}
            hit = next((grp for grp in gaps if on & set(grp)), None)
            if hit is not None:
                block = g.copy()
                for a, b in hit:
                    for da in (-1, 0, 1):
                        for db in (-1, 0, 1):
                            if 0 <= a + da < h and 0 <= b + db < w:
                                block[a + da, b + db] = False
                for s in (sc[i], sc[j]):
                    block[s] = True
                d2, _ = _dijkstra(block, sc[i], targets=[sc[j]])
                if np.isfinite(d2[sc[j]]):
                    alt = round(float(d2[sc[j]] / d1[sc[j]]), 2)
        # Fronts: where the two bases' land meets, in separate stretches.
        front = [(a, b) for a in range(h) for b in range(w) if own[a, b] == i
                 and any(0 <= a + da < h and 0 <= b + db < w and own[a + da, b + db] == j for da, db in N4)]
        fronts = sum(1 for grp in _components(front, gap=2) if len(grp) >= 2)
        per.append(dict(pair=[i, j], frontage=int(flow * FLOW), lanes=lanes, alt=alt, fronts=fronts,
                        open=bool(open_)))
    # Funnel: many near-shortest routes per pair (a smooth random cost field each time) - where do they
    # cross the halfway line between the two bases? All in one place = a funnel; spread over several
    # crossings = armies have real choices.
    import random
    rng = random.Random(int(sum(x + y for x, y in r.starts)) % 100003)
    yy, xx = np.mgrid[0:h, 0:w]
    fields = []
    for _ in range(12):
        coarse = np.array([[rng.random() for _ in range(7)] for _ in range(7)])
        fields.append(1.0 + .6 * coarse[(yy * 6 // max(h - 1, 1)).clip(0, 6), (xx * 6 // max(w - 1, 1)).clip(0, 6)])
    for p_ in per:
        i, j = p_['pair']
        if not p_['frontage']:
            p_.update(funnel=None, routes_used=0)
            continue
        di, _ = _dijkstra(g, sc[i])
        dj, _ = _dijkstra(g, sc[j])
        hits = []
        for cost in fields:
            _, par = _dijkstra(g, sc[i], cost=cost, targets=[sc[j]])
            # The crossing: the first step nearer the enemy than home (a diagonal step can jump a thin
            # "equally far" band, so the sign change is used, not the band).
            cross = next((c for c in _path(par, sc[i], sc[j]) if dj[c] <= di[c]), None)
            if cross is not None:
                hits.append(cross)
        groups = _components(hits, gap=3) if hits else []
        sizes = sorted((sum(1 for hh in hits if hh in set(grp)) for grp in groups), reverse=True)
        p_.update(funnel=round(sizes[0] / len(hits), 2) if hits else None, routes_used=len(groups))
    funnels = [p_['funnel'] for p_ in per if p_.get('funnel') is not None]
    funnel = round(float(np.mean(funnels)), 3) if funnels else None
    # Objectives off the main routes.
    on_route = set(c for p in routes for c in p)
    off = []
    reach = int(400 / FLOW)
    for x, y in objectives:
        a, b = cell(x, y)
        off.append(not any((a + da, b + db) in on_route for da in range(-reach, reach + 1)
                           for db in range(-reach, reach + 1)))
    return dict(pairs=per, funnel=funnel,
                objectives_off_route=round(sum(off) / len(off), 3) if off else None)


def measure(t, r, players, teams, flow=True):
    """Everything above for one generated map (t = its terrain, r = the GenerationResult)."""
    import numpy as np
    from companion.generation import terrain
    tid = team_ids(players, teams)
    walk = _walk(t)
    k = int(round(PROBE / terrain.CELL))
    g = walk[::k, ::k]
    h, w = g.shape

    def cellof(x, y):
        rr, cc = t.cell(x, y)
        return min(rr // k, h - 1), min(cc // k, w - 1)

    sc = [_nearest_open(cellof(x, y), g, 8) for x, y in r.starts]
    # Clearance by erosion (chessboard), for the widest path between two bases.
    depth = np.zeros(g.shape, np.int16)
    cur = g.copy()
    lev = 0
    while cur.any() and lev < 30:
        lev += 1
        depth[cur] = lev
        e = cur.copy()
        e[1:, :] &= cur[:-1, :]
        e[:-1, :] &= cur[1:, :]
        e[:, 1:] &= cur[:, :-1]
        e[:, :-1] &= cur[:, 1:]
        e[0, :] = e[-1, :] = e[:, 0] = e[:, -1] = False
        cur = e
    _, own = _bfs(g, sc)
    land = int((own >= 0).sum())
    terr = [int((own == q).sum()) for q in range(players)]
    pshare = [x / max(land, 1) for x in terr]
    pspread = max(abs(s - 1 / players) for s in pshare) * players
    tshare = {q: sum(pshare[i] for i in range(players) if tid[i] == q) for q in set(tid)}
    tideal = {q: tid.count(q) / players for q in set(tid)}
    tspread = max(abs(tshare[q] - tideal[q]) / tideal[q] for q in tshare)
    small_per_head = None
    if teams and len(set(teams)) > 1:
        small = min(range(len(teams)), key=lambda q: teams[q])
        small_per_head = round(tshare[small] / tideal[small], 3)
    per = []
    for i in range(players):
        foes = [j for j in range(players) if tid[j] != tid[i]]
        if not foes or sc[i] is None:
            continue
        j = min(foes, key=lambda q: math.dist(r.starts[i], r.starts[q]))
        if sc[j] is None:
            continue
        dist, _ = _bfs(g, [sc[i]])
        cheb = max(1, max(abs(a - b) for a, b in zip(sc[i], sc[j])))
        route = dist[sc[j]]
        width = 0
        if route >= 0:
            for lv in range(1, int(depth.max()) + 1):
                m = depth >= lv
                a, b = _nearest_open(sc[i], m, 10), _nearest_open(sc[j], m, 10)
                if a is None or b is None:
                    break
                dd, _ = _bfs(m, [a])
                if dd[b] < 0:
                    break
                width = (2 * lv - 1) * PROBE
        per.append(dict(choke=width, ratio=round(route / cheb, 2) if route >= 0 else None,
                        foe=round(math.dist(r.starts[i], r.starts[j]))))
    # What each share was given, by the generator's own owner index.
    def kinds_pp(placed):
        out = [Counter() for _ in range(players)]
        for kind, x, y, *rest in placed:
            o = rest[0] if rest and isinstance(rest[0], int) and 0 <= rest[0] < players else None
            if o is None:
                o = min(range(players), key=lambda q: math.dist((x, y), r.starts[q]))
            out[o][kind] += 1
        return out

    def same(pp):
        if teams:
            by_team = {}
            for i, c in enumerate(pp):
                by_team.setdefault(tid[i], Counter()).update(c)
            if len(set(teams)) > 1:
                return None            # uneven teams: per head, not equal sets
            groups = list(by_team.values())
        else:
            groups = pp
        return all(g_ == groups[0] for g_ in groups)

    sites = [s for s in r.placed_sites if s[0] != 'ShipWright']
    site_pp = kinds_pp(sites)
    lair_pp = kinds_pp(r.placed_lairs)
    b = t.border
    inner = (slice(b, -b), slice(b, -b))
    walk_s = float(walk[inner].mean())
    deep_s = float(t.deep[inner].mean())
    wl = getattr(t, 'water_level', None)
    shallow_s = float(((t.z < wl) & ~t.deep)[inner].mean()) if wl is not None else 0.0
    out = dict(
        choke_min=min((p['choke'] for p in per), default=None),
        ratio_max=max((p['ratio'] for p in per if p['ratio']), default=None),
        per=per, pspread=round(pspread, 3), tspread=round(tspread, 3), small_per_head=small_per_head,
        sites_pp=[sum(c.values()) for c in site_pp], lairs_pp=[sum(c.values()) for c in lair_pp],
        site_kinds_pp=[dict(c) for c in site_pp], lair_kinds_pp=[dict(c) for c in lair_pp],
        same_site_kinds=same(site_pp), same_lair_kinds=same(lair_pp),
        farms_pp=[sum(1 for *_, s in r.farms if s == q) for q in range(players)],
        lair_base_min=round(min((min(math.dist((x, y), s) for s in r.starts) for _, x, y, *_ in r.placed_lairs),
                                default=0)),
        walk_share=round(walk_s, 3), deep_share=round(deep_s, 3), shallow_share=round(shallow_s, 3),
        cliff_share=round(1 - walk_s - deep_s, 3),
        width=round((t.z.shape[1] - 2 * b) * terrain.CELL), height=round((t.z.shape[0] - 2 * b) * terrain.CELL))
    if flow:
        objs = [(x, y) for _, x, y, *_ in sites] + [(x, y) for _, x, y, *_ in r.placed_lairs]
        out['flow'] = _flow(t, r, players, teams, tid, objs)
    return out


# --- report ---------------------------------------------------------------------------------------

def _q(a, ps=(10, 50, 90)):
    import numpy as np
    a = [x for x in a if x is not None]
    return [round(float(np.percentile(a, p)), 2) for p in ps] if a else None


def _layout(r):
    t = r.get('teams')
    return 'ffa' if not t else ('even' if len(set(t)) == 1 else 'uneven')


def report(rows, out=print):
    """Playability and flow tables for rows that carry `play` (skew.py --probe)."""
    rows = [r for r in rows if r.get('play')]
    out(f'## Playability and flow ({len(rows)} maps measured)\n')
    if not rows:
        return
    pre = {100: 'mirror', 85: 'balanced', 50: 'natural', 10: 'wild'}
    out('| group | maps | narrowest choke p10/p50 | route ratio p90 | lanes p50 | single-lane pairs | fronts p50 '
        '| alt p50 | routes used p50 | funnel p50 | objectives off route | same site kinds | same lair kinds |')
    out('|---|---|---|---|---|---|---|---|---|---|---|---|---|')

    def line(name, g):
        pairs = [p for r in g for p in r['play'].get('flow', {}).get('pairs', [])]
        lanes = [p['lanes'] for p in pairs if p['lanes'] is not None]
        single = [p for p in pairs if p['lanes'] is not None]
        sk = [r['play']['same_site_kinds'] for r in g if r['play']['same_site_kinds'] is not None]
        lk = [r['play']['same_lair_kinds'] for r in g if r['play']['same_lair_kinds'] is not None]
        ch = _q([r['play']['choke_min'] for r in g], (10, 50))
        out(f"| {name} | {len(g)} | {ch} | {_q([r['play']['ratio_max'] for r in g], (90,))} | "
            f"{_q(lanes, (50,))} | {sum(1 for p in single if p['lanes'] <= 1) / max(1, len(single)):.0%} | "
            f"{_q([p['fronts'] for p in pairs], (50,))} | {_q([p['alt'] for p in pairs], (50,))} | "
            f"{_q([p.get('routes_used') for p in pairs], (50,))} | "
            f"{_q([r['play']['flow'].get('funnel') for r in g if r['play'].get('flow')], (50,))} | "
            f"{_q([r['play']['flow'].get('objectives_off_route') for r in g if r['play'].get('flow')], (50,))} | "
            f"{sum(sk) / max(1, len(sk)):.0%} | {sum(lk) / max(1, len(lk)):.0%} |")
    line('all', rows)
    for lay in ('ffa', 'even', 'uneven'):
        line(lay, [r for r in rows if _layout(r) == lay])
    for f in (100, 85, 50, 10):
        line(pre[f], [r for r in rows if r['fairness'] == f])
    for p in range(2, 9):
        g = [r for r in rows if r['players'] == p]
        if g:
            line(f'{p}p', g)
    for k in sorted({r['landmass'] for r in rows}):
        line(k, [r for r in rows if r['landmass'] == k])
    out('\n### Look vs the official maps (walk p50 .69, cliff p50 .23, official.json)\n')
    out('| group | walk p10/p50/p90 | cliff p10/p50/p90 | deep p50/p90 | team spread p50/max (fair, even) |')
    out('|---|---|---|---|---|')
    for k in ['all'] + sorted({r['landmass'] for r in rows}):
        g = rows if k == 'all' else [r for r in rows if r['landmass'] == k]
        ev = [r['play']['tspread'] for r in g if _layout(r) == 'even' and r['fairness'] >= 85]
        out(f"| {k} | {_q([r['play']['walk_share'] for r in g])} | {_q([r['play']['cliff_share'] for r in g])} | "
            f"{_q([r['play']['deep_share'] for r in g], (50, 90))} | {_q(ev, (50, 100))} |")


def main():
    import json
    args = sys.argv[1:]
    if '--report' in args:
        rows = [json.loads(line) for line in open(args[args.index('--report') + 1])]
        report(rows)
        return 0
    print(__doc__)
    return 0


if __name__ == '__main__':
    os.environ.setdefault('BFME2_FBM_WORKERS', '2')
    sys.exit(main())
