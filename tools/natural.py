"""Find terrain that betrays a too-simple algorithm - the shapes nature
doesn't make: a pond that is a perfect circle, a shore of equal scallops, a
ruler-straight cliff, the same lake twice on a map that isn't mirrored, a
flat plain too even to be ground.

    local\\winvenv\\Scripts\\python tools\\natural.py [N]     # N random maps, a report

analyse(t, fair) measures one map's terrain (terrain.Terrain); knobs.py uses
it to fail gross cases. Every shape is a connected patch of water or of
impassable rock; its outline is read as distance from its centre by angle:
- roundness: the spread of that distance (coefficient of variation). A
  stamped circle is ~0; real ponds wander (0.1 and up).
- lobes: how much one regular wave (3-16 bumps round the outline) dominates
  it - equal scallops. A fair map's centrepiece may be regular on purpose
  (n-fold), so that alone isn't counted against a fair map.
- straight: the longest stretch of outline within 12 of a straight line.
- twins: two shapes with the same profile on a map that isn't mirrored.
- arc: a sea's shore that keeps one radius round the map's middle (an
  island realm drawn as a circle, a round inland sea): shore_spread.
"""
import math
import os

# Many maps in processes side by side: a couple of noise threads each
# (generation/fastnoise.py), not a full set per process.
os.environ.setdefault('BFME2_FBM_WORKERS', '2')
import random
import sys
from collections import deque

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'src'), os.path.join(ROOT, 'vendor', 'bfme2-map-studio', 'src')):
    if p not in sys.path:
        sys.path.insert(0, p)

CELL = 10.0
LEAST = 120          # cells: smaller patches are specks, not shapes
ROUND = .045         # a profile spread under this is a stamped circle
LOBES = .55          # one regular wave carrying more than this of the profile's variation is a stamp
STRAIGHT = 700.0     # a straight stretch of outline longer than this (world units)


def _patches(mask, least=LEAST):
    """Connected patches of a mask (4-neighbour): lists of (rows, cols)."""
    seen = np.zeros(mask.shape, bool)
    out = []
    for r0, c0 in zip(*np.nonzero(mask)):
        if seen[r0, c0]:
            continue
        q = deque([(r0, c0)])
        seen[r0, c0] = True
        cells = []
        while q:
            r, c = q.popleft()
            cells.append((r, c))
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                rr, cc = r + dr, c + dc
                if 0 <= rr < mask.shape[0] and 0 <= cc < mask.shape[1] and mask[rr, cc] and not seen[rr, cc]:
                    seen[rr, cc] = True
                    q.append((rr, cc))
        if len(cells) >= least:
            out.append(np.array(cells))
    return out


def _profile(cells, shape, bins=72):
    """The outline's distance from the centre by angle (max per angle bin)."""
    rows, cols = cells[:, 0], cells[:, 1]
    cy, cx = rows.mean(), cols.mean()
    inside = np.zeros(shape, bool)
    inside[rows, cols] = True
    edge = []
    for r, c in cells:
        if (r == 0 or c == 0 or r == shape[0] - 1 or c == shape[1] - 1 or not inside[r - 1, c] or not inside[r + 1, c]
                or not inside[r, c - 1] or not inside[r, c + 1]):
            edge.append((r, c))
    edge = np.array(edge, float)
    ang = np.arctan2(edge[:, 0] - cy, edge[:, 1] - cx)
    dist = np.hypot(edge[:, 0] - cy, edge[:, 1] - cx) * CELL
    k = ((ang + math.pi) / (2 * math.pi) * bins).astype(int) % bins
    prof = np.zeros(bins)
    for b in range(bins):
        sel = dist[k == b]
        prof[b] = sel.max() if sel.size else np.nan
    if np.isnan(prof).any():                       # a ragged or hollow outline: fill the gaps
        idx = np.arange(bins)
        good = ~np.isnan(prof)
        prof = np.interp(idx, idx[good], prof[good], period=bins)
    return prof, edge


def _straight(edge, rng, tries=1500):
    """The longest stretch of the outline lying along one straight line."""
    if len(edge) < 30:
        return 0.0, None
    pts = edge * CELL
    sample = pts[rng.choice(len(pts), min(len(pts), 2500), replace=False)]
    best, where = 0.0, None
    for _ in range(tries):
        a, b = pts[rng.integers(len(pts))], pts[rng.integers(len(pts))]
        L = math.dist(a, b)
        if L < STRAIGHT * .8:
            continue
        d = (b - a) / L
        rel = sample - a
        along = rel @ d
        across = np.abs(rel[:, 0] * d[1] - rel[:, 1] * d[0])
        on = (across < 12) & (along > 0) & (along < L)
        # the line must be covered all along, in pieces no more than 60 apart
        if on.sum() * (CELL * len(pts) / len(sample)) < .8 * L:
            continue
        cover = np.sort(along[on])
        if cover.size and np.max(np.diff(np.concatenate([[0], cover, [L]]))) < 60 and L > best:
            best, where = L, (tuple(a), tuple(b))
    return best, where


CREASE = 900.0       # a straight crease in the ground longer than this (world units) is drawn, not grown


def crease(t, rng):
    """The longest dead-straight crease in the ground: a line where the
    slope changes abruptly (the ground's curvature in its top ~0.7%, not
    on water, the map's rim or a base's level ground), lying along one
    straight line - a ruled seam where two pieces of land were joined, not a
    ridge that grew (owner, 2026-11-28: a Wild FFA's "perfectly straight
    ridges in the middle dividing the teams"). Returns (length, ends)."""
    b = t.border
    z = t.z[b:-b, b:-b].astype(float)
    lap = np.zeros_like(z)
    lap[1:-1, 1:-1] = np.abs(z[1:-1, 2:] + z[1:-1, :-2] + z[2:, 1:-1] + z[:-2, 1:-1] - 4 * z[1:-1, 1:-1])
    keep = np.zeros(z.shape, bool)
    m = 25                                              # the map's rim: steep by design
    keep[m:-m, m:-m] = True
    if t.water_level is not None:
        keep &= z > t.water_level + 1
    sd = getattr(t, 'start_dist', None)
    if sd is not None:
        keep &= sd[b:-b, b:-b] > 700                     # a base's plateau edge
    vals = lap[keep]
    if vals.size < 1000:
        return 0.0, None
    thr = max(float(np.percentile(vals, 99.3)), 2.0)
    pts = np.argwhere(keep & (lap > thr)).astype(float)
    return _straight(pts, rng)


def analyse(t, fair=False, seed=0):
    """Shapes on one map that look stamped rather than grown."""
    rng = np.random.default_rng(seed)
    b = t.border
    found = []
    masks = []
    if t.water_level is not None:
        masks.append(('water', (t.z < t.water_level)[b:-b, b:-b]))
    rock = getattr(t, 'rock', None)
    if rock is not None and not getattr(t, 'below', False):
        sealed = getattr(t, 'sealed', None)    # impassable but not drawn as rock (terrain.cap_heights): not a shape
        masks.append(('rock', (rock if sealed is None else rock & ~sealed)[b:-b, b:-b]))
    profiles = []
    for kind, mask in masks:
        for cells in _patches(mask):
            rows, cols = cells[:, 0], cells[:, 1]
            if rows.min() == 0 or cols.min() == 0 or rows.max() == mask.shape[0] - 1 or cols.max() == mask.shape[1] - 1:
                touches_edge = True               # a sea or border mass: its outline isn't its own
            else:
                touches_edge = False
            prof, edge = _profile(cells, mask.shape)
            # The map's own border cuts a sea or an edge mass straight: those
            # outline points aren't the shape's.
            h_, w_ = mask.shape
            own = edge[(edge[:, 0] > 2) & (edge[:, 1] > 2) & (edge[:, 0] < h_ - 3) & (edge[:, 1] < w_ - 3)]
            spread = float(prof.std() / max(prof.mean(), 1e-6))
            wave = np.abs(np.fft.rfft(prof - prof.mean()))
            lobes_k = int(np.argmax(wave[3:17]) + 3) if wave.size > 17 else 0
            lobe_share = float(wave[lobes_k] / max(wave[1:].sum(), 1e-6)) if lobes_k else 0.0
            item = dict(kind=kind, cells=len(cells), at=(float(cols.mean() * CELL), float(rows.mean() * CELL)),
                        spread=round(spread, 3), lobes=lobes_k, lobe_share=round(lobe_share, 2),
                        edge=touches_edge)
            # Each outline sampled on its own dice, from the outline itself: with one shared stream, a pond more or
            # less earlier on the map changed every later outline's samples and flipped results (2026-12-01).
            own_rng = np.random.default_rng([seed if isinstance(seed, int) else 0, len(cells), int(rows.sum()) % 2 ** 31])
            length_, seg = _straight(own, own_rng)
            item.update(straight=round(length_), straight_at=seg)
            faults = []
            if not touches_edge and spread < ROUND:
                faults.append('a stamped circle')
            if not touches_edge and lobe_share > LOBES and not fair:
                faults.append(f'{lobes_k} equal scallops')
            if item['straight'] > STRAIGHT:
                faults.append(f'a straight edge {item["straight"]} long')
            item['faults'] = faults
            found.append(item)
            if not touches_edge:
                profiles.append((item, prof / max(prof.mean(), 1e-6)))
    # (only for the seas drawn round the middle: islands' straits and an
    # isthmus's seas are judged by their own shapes)
    kind = ((getattr(t, 'form', None) or {}).get('landmass') or {}).get('kind')
    arc = shore_spread(t) if kind in ('island_realm', 'inland_sea', 'coast') else None
    if arc is not None:
        found.append(dict(kind='sea', cells=int(t.sea.sum()), at=(t.width * 5.0, t.height * 5.0), spread=arc,
                          lobes=0, lobe_share=0.0, edge=True, straight=0, straight_at=None,
                          faults=[f'a coast drawn as an arc round the middle (spread {arc})'] if arc < ARC else []))
    length_, seg = crease(t, rng)
    if length_ > CREASE:
        found.append(dict(kind='ground', cells=0, at=seg[0] if seg else (0.0, 0.0), spread=0.0, lobes=0, lobe_share=0.0,
                          edge=False, straight=round(length_), straight_at=seg,
                          faults=[f'a straight crease in the ground {round(length_)} long']))
    spread_p = pocket_spread(t)
    if spread_p is not None:
        info = t.form['pocket']
        found.append(dict(kind='pocket', cells=int(t.hard.sum()), at=tuple(info['center']), spread=spread_p, lobes=0,
                          lobe_share=0.0, edge=False, straight=0, straight_at=None,
                          faults=[f'a pocket wall drawn as a ring (spread {spread_p})'] if spread_p < POCKET_RING else []))
    if not fair:
        for i, (a, pa) in enumerate(profiles):
            for c, pc in profiles[i + 1:]:
                if abs(a['cells'] - c['cells']) < .05 * a['cells'] and math.dist(a['at'], c['at']) > 300:
                    best = max(float(np.corrcoef(pa, np.roll(pc, s))[0, 1]) for s in range(len(pc)))
                    if best > .985:
                        a['faults'].append('a twin of another shape')
    return found


# A sea's shore whose radius about the map's middle varies less than this is
# a drawn arc (measured 2026-11-26 on 6-16 maps a kind: the old ringed island
# realms .033-.071; the reshaped ones .08-.24, most over .12; coasts .1-.18;
# inland seas .13-.27 - the old round ones were .085-.116, a step the
# measure can't split from a ragged 4-share island, so landmass._unround
# guards those by construction).
ARC = .075


# An uneven-teams pocket's wall whose distance from the small team's bases varies
# less than this is a stamped ring (pocket.py before 0.9-a) - see pocket_spread.
POCKET_RING = .09        # measured 2026-11-28: old rings .033-.074 (team of 2-4: up to .13), 0.9-a walls .10-.15


def pocket_spread(t):
    """How far an uneven-teams pocket's wall strays from one radius round the
    small team's bases: the spread (std / mean) of the wall's distance from
    the nearest of them - a compass ring is ~.03-.07. None without a pocket."""
    info = (getattr(t, 'form', None) or {}).get('pocket')
    hard = getattr(t, 'hard', None)
    if not info or hard is None or not hard.any():
        return None
    b = t.border
    rows, cols = np.nonzero(hard[b:-b, b:-b])
    xs, ys = cols * CELL, rows * CELL
    d = np.full(xs.shape, np.inf)
    for i in info['team']:
        px, py = t.starts[i]
        d = np.minimum(d, np.hypot(xs - px, ys - py))
    return round(float(d.std() / max(d.mean(), 1e-6)), 3)


def shore_spread(t, bins=72):
    """How much a sea's shore wanders in and out about the map's middle: the
    shore's radius by angle (the sea's nearest cell when the sea lies
    outside, its farthest when it fills the middle), as a coefficient of
    variation over the angles (an angle where the land runs out past the
    playing circle counts as shore at the circle). An island realm drawn as
    a circle is ~.05; irregular coasts .11 and up. None without a sea."""
    sea = getattr(t, 'sea', None)
    if sea is None or not sea.any():
        return None
    b = t.border
    sea = sea[b:-b, b:-b]
    h, w = sea.shape
    rows, cols = np.nonzero(sea)
    # On a rectangle, measured on the square of the same area (the sea's shapes are drawn there and stretched
    # onto the map, landmass.sea) - else the coast beyond the short side's circle reads as one long arc.
    side = math.sqrt(h * w)
    dx, dy = (cols - w / 2) * side / w, (rows - h / 2) * side / h
    rho = np.hypot(dx, dy) * CELL
    inside = rho < side / 2 * CELL                     # the playing circle: beyond it the corners shape the sea
    rows, cols, dx, dy, rho = rows[inside], cols[inside], dx[inside], dy[inside], rho[inside]
    if rho.size < LEAST:
        return None
    k = ((np.arctan2(dy, dx) + math.pi) / (2 * math.pi) * bins).astype(int) % bins
    centred = float((sea[h // 2 - 5:h // 2 + 5, w // 2 - 5:w // 2 + 5]).mean()) > .5 or \
        float(np.median(rho)) < side / 4 * CELL
    prof = []
    for i in range(bins):
        sel = rho[k == i]
        if sel.size:
            prof.append(sel.max() if centred else sel.min())
        elif not centred:
            prof.append(side / 2 * CELL)          # land out past the circle that way: the shore is beyond it
    if sum(1 for i in range(bins) if (k == i).any()) < bins // 4:
        return None
    prof = np.array(prof)
    return round(float(prof.std() / max(prof.mean(), 1e-6)), 3)


def main():
    """N random maps: every stamped shape found, and how often each kind."""
    from concurrent.futures import ProcessPoolExecutor
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    rnd = random.Random(7)
    jobs = [(i, rnd.choice([(.565, .37), (.655, .58), (.83, .28), (.325, .615), (.89, .57), (.655, .235)]), rnd.choice((2, 3, 4, 6, 8)),
             rnd.choice((10, 50, 85, 100)), rnd.randrange(1 << 20)) for i in range(n)]
    from companion.generation.fastnoise import map_processes
    with ProcessPoolExecutor(map_processes()) as ex:
        rows = list(ex.map(_one, jobs))
    tally = {}
    for i, label, items in rows:
        bad = [it for it in items if it['faults']]
        for it in bad:
            for f in it['faults']:
                key = f"{it['kind']}: " + ('a straight edge' if 'straight' in f else 'equal scallops' if 'scallops' in f else f)
                tally[key] = tally.get(key, 0) + 1
        print(f'{i:3d} {label:40s} shapes {len(items):3d}  stamped {len(bad)}  ' +
              '; '.join(f"{it['kind']} {it['cells']} cells: {', '.join(it['faults'])}" for it in bad[:3]))
    print('\nTally:', tally or 'nothing stamped found')


def _one(job):
    import companion  # noqa: F401
    from shapely.geometry import Polygon
    from companion.generation import pipeline, terrain
    i, (cx, cy), n, fair, seed = job
    cap = {}
    orig = terrain.build

    def wrap(*a, **k):
        cap['t'] = orig(*a, **k)
        cap['fair'] = k.get('mirror', 0) >= .5 and k.get('symmetry', 1) > 1
        return cap['t']
    terrain.build = wrap
    poly = Polygon([(cx - .004, cy - .006), (cx + .004, cy - .006), (cx + .004, cy + .006), (cx - .004, cy + .006)])
    r = pipeline.generate(poly, player_count=n, fairness=fair, seed=seed, balance_retry=False)
    t = cap.get('t')
    label = f"{n}p fair {fair} {r.features.get('landform')} {r.features.get('landmass')}"
    return i, label, analyse(t, cap.get('fair', False), seed) if t is not None else []


if __name__ == '__main__':
    main()
