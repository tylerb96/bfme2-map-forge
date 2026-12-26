"""The front: how two sides' armies meet (roadmap P3, map flow for 1.0).

Measured 2026-12-11 (local/scratch/huge_1211, 90 two-sided team maps): the front a map ends up with had
nothing to do with the rock or landform it drew - a divide, a crown or no rock at all each came out about a
third one way, a third two ways, the rest three or open - because the roads are routed first and a pass is cut
wherever one crosses the rock. The landforms changed the look; the front was left to the noise. Owner
2026-12-10/11: team maps "play the same way even if they look different".

So the front is a goal here. Once the roads are routed (terrain.build step 5), a map with two sides may raise
a wall of rock along the frontier between the two sides' ground - where every way from one side to the other
must cross - leaving the gaps its kind asks for, and sends every road that crossed elsewhere through a gap:

  two      two ways through, well apart
  three    three ways
  passes   two narrow passes through a thick ridge
  flanks   a mountain block across the middle; the ways go round both ends

Never one way (flow gate: no single chokes). Its own dice (seed + STREAM); nothing else's draws move. Fair maps
(mirrored shares) get a wall and gaps that are their own half-turn, so both sides see the same front.
"""
import math
import os
import random

import numpy as np

from mapworkshop.mapkit.earth import fbm
from mapworkshop.mapkit.relief import distance_to

STREAM = 8150
KINDS = ('two', 'three', 'passes', 'flanks', 'river')
BASE_CLEAR = 850.0         # no wall within this of a base
MIN_SPAN = 1800.0          # a frontier shorter than this (over dry land) gets no wall
DRY_FRONT = .6             # under this share of the frontier on dry land, the water is the front already
TAPER = 320.0              # a wall's end narrows to a point over this
# A 1v1's narrowest land front under 1,000 is a fault the pipeline makes the map again for (pipeline.NARROW_1V1,
# owner 2026-11-28: 1v1s almost never meat grinders) - so a 1v1's ways are wide enough to sum past it, and it is
# never two narrow passes (they sum to ~600: every such attempt was thrown out, 2026-12-11).
DUEL_GAP = {'two': 620.0, 'three': 440.0}
BOLD_AT = 6000.0           # the map width (the shorter side) at which a ridge has its middling boldness
# When a front can't be built as drawn (it would leave one way, or its gaps fall too close), it is tried again
# wider or with a gap fewer before the map is left open (owner 2026-12-11, from examples: "yeah take it").
RETRIES = {'three': (('three', 1.4), ('two', 1.0), ('two', 1.5)), 'two': (('two', 1.5), ('two', .75)),
           'river': (('river', 1.3), ('two', 1.0)),
           'passes': (('passes', 1.5), ('two', 1.2)), 'flanks': (('two', 1.2), ('two', 1.6))}


def _why(*a):
    if os.environ.get('BFME2_FRONT_DEBUG'):
        print('front: none -', *a)


def _smooth(a, b, v):
    s = np.clip((v - a) / np.maximum(b - a, 1e-9), 0, 1)
    return s * s * (3 - 2 * s)


def _shape(t, kind, seed, center, gap_mult=1.0):
    """Raise the front for `kind` (one of KINDS) on terrain `t` after its roads are routed. Returns an info
    dict (what was built) or None when the map has no two sides, or no frontier long enough over land."""
    from companion.generation import terrain as T
    if kind not in KINDS:
        return None
    tid = list(getattr(t, 'team_ids', []))
    sides = sorted(set(tid))
    if len(sides) != 2 or (getattr(t, 'form', None) or {}).get('pocket'):
        return None                   # FFA-like lineups, three-plus teams; an uneven pocket has its own walls
    rng = random.Random(seed + STREAM)
    fair = getattr(t, 'fold', 1) > 1
    nx, ny = (t.sx, t.sy) if fair else (t.x, t.y)
    A = [s for s, k in zip(t.starts, tid) if k == sides[0]]
    B = [s for s, k in zip(t.starts, tid) if k == sides[1]]
    dA = np.min([np.hypot(t.x - x, t.y - y) for x, y in A], axis=0)
    dB = np.min([np.hypot(t.x - x, t.y - y) for x, y in B], axis=0)
    D = dA - dB                                   # 0 on the frontier; about twice the distance off it
    ca, cb = np.mean(A, axis=0), np.mean(B, axis=0)
    ax, ay = cb - ca
    L = math.hypot(ax, ay) or 1.0
    n = (-ay / L, ax / L)                         # along the frontier
    cx, cy = (center if fair else ((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2))
    p = (t.x - cx) * n[0] + (t.y - cy) * n[1]

    ex, ey = t.extent
    inside = (t.x > 200) & (t.y > 200) & (t.x < ex - 200) & (t.y < ey - 200)
    dry = ~t.water & inside
    if getattr(t, 'frame', None) is not None:
        dry &= t.frame < .02
    line_all = (np.abs(D) < 2 * T.CELL * 3) & inside & (t.start_dist > BASE_CLEAR)
    sea = getattr(t, 'sea', None)
    if sea is not None and sea.shape == D.shape:
        line_all &= ~sea              # (the open sea past the coast isn't part of the front)
    line = line_all & dry
    if os.environ.get('BFME2_FRONT_DEBUG'):
        print('front: frontier cells', int(line_all.sum()), 'dry', int(line.sum()))
    if line.sum() < 20 or line.sum() < DRY_FRONT * line_all.sum():
        return None                   # the front is water already (a river or strait between the sides): left to it
    pl = p[line]
    lo, hi = float(np.percentile(pl, 1)), float(np.percentile(pl, 99))
    if fair:
        half_span = min(-lo, hi)
        lo, hi = -half_span, half_span
    if hi - lo < MIN_SPAN:
        _why('short frontier', hi - lo)
        return None
    mid, span = (lo + hi) / 2, hi - lo

    # the kind's shape (all its own dice)
    duel = len(A) == 1 and len(B) == 1
    if duel and kind == 'passes':
        kind = 'two'                  # (a 1v1 is never narrow passes: see DUEL_GAP)
    if kind == 'two':
        a = rng.uniform(.17, .28)
        fracs, gap, half = [.5 - a, .5 + a], rng.uniform(420, 620), rng.uniform(90, 150)
    elif kind == 'three':
        a = rng.uniform(.27, .35)
        fracs, gap, half = [.5 - a, .5, .5 + a], rng.uniform(360, 520), rng.uniform(90, 150)
    elif kind == 'river':
        # a river along the front, deep bank to bank, crossed only at two or three wide fords
        nf = 2 if duel or rng.random() < .6 else 3
        a = rng.uniform(.18, .28) if nf == 2 else rng.uniform(.27, .35)
        fracs = [.5 - a, .5 + a] if nf == 2 else [.5 - a, .5, .5 + a]
        gap, half = rng.uniform(380, 520), rng.uniform(70, 110)
    elif kind == 'passes':
        a = rng.uniform(.15, .27)
        fracs, gap, half = [.5 - a, .5 + a], rng.uniform(270, 340), rng.uniform(170, 240)
    else:                                         # flanks: a block across the middle, the ends open
        b = rng.uniform(.2, .3)
        fracs, gap, half = None, None, rng.uniform(260, 420)
    height = rng.uniform(170, 250)
    if duel and gap is not None:
        gap = max(gap, DUEL_GAP['two' if kind == 'river' else kind])
    # Bold, and bolder on a bigger map (owner 2026-12-11, choosing from examples: "I like bolder and maybe scale
    # it larger on bigger maps"): ~1.5x thicker and ~1.3x taller at a 6,000-wide map, up to ~2x / 1.6x on the
    # largest, a little less on small ones (where a thick ridge would leave no room for its ways).
    size = min(ex, ey) / BOLD_AT
    half *= (1.0 if kind == 'river' else 1.5) * float(np.clip(size, .8, 1.35))
    height *= 1.3 * float(np.clip(size, .9, 1.25))
    if gap is not None:
        gap *= gap_mult
    wander = rng.uniform(110, 230) if not fair else rng.uniform(80, 150)
    if kind == 'river':
        wander *= 1.8                 # a river meanders more than a ridge wanders (a fair map's ran nearly straight)
    wob = fbm(nx, ny, scale=rng.uniform(380, 560), seed=seed + STREAM + 1, octaves=3)
    crag = fbm(nx, ny, scale=rng.uniform(140, 220), seed=seed + STREAM + 2, octaves=2)
    gwob = fbm(nx, ny, scale=260.0, seed=seed + STREAM + 3, octaves=2)

    # The frontier itself and the true distance from it (D grows at up to twice the distance, less off the line
    # between the sides: a band of D was a wedge, wide at the map's edges - eye test 2026-12-11).
    neg = D < 0
    edge_ = np.zeros(D.shape, bool)
    edge_[:-1] |= neg[:-1] != neg[1:]
    edge_[:, :-1] |= neg[:, :-1] != neg[:, 1:]
    s = np.where(neg, -1.0, 1.0) * distance_to(edge_) * T.CELL     # signed distance from the frontier
    gy, gx = np.gradient(D)

    # the gaps: points on the frontier near their share of it, on dry ground well clear of water (a lake beside a
    # gap closes it), moved onto a road that already crosses there when one is close (not on a fair map: its gaps
    # are each other's half-turn)
    frontier = edge_ & dry & (t.start_dist > BASE_CLEAR)
    fr, fc = np.nonzero(frontier)
    fp_ = p[fr, fc]
    centres = []
    if fracs is not None and not fr.size:
        _why('no dry frontier clear of the bases')
        return None
    if fracs is not None:
        crossings = []
        if not fair:
            for ln in t.corridors:
                for (x0, y0), (x1, y1) in zip(ln, ln[1:]):
                    r0, c0 = t.cell(x0, y0)
                    r1, c1 = t.cell(x1, y1)
                    if (D[r0, c0] < 0) != (D[r1, c1] < 0):
                        crossings.append(((x0 + x1) / 2 - cx) * n[0] + ((y0 + y1) / 2 - cy) * n[1])
        clear = t.water_dist[fr, fc]
        targets = [lo + f * span for f in fracs]
        if fair:
            targets = [pk for pk in targets if pk >= -1e-6]          # the rest are their images
        for pk in targets:
            if crossings:
                near = min(crossings, key=lambda c: abs(c - pk))
                if abs(near - pk) < .1 * span:
                    pk = near
            # nearest along the frontier, a dry stretch preferred: 1 unit of p per 3 of missing clearance
            want = gap / 2 + 150
            score = np.abs(fp_ - pk) + 3 * np.clip(want - clear, 0, None)
            i = int(np.argmin(score))
            g = (float(t.x[fr[i], fc[i]]), float(t.y[fr[i], fc[i]]))
            centres.append(g)
            if fair and abs(fp_[i]) > gap / 2:
                centres.append((2 * cx - g[0], 2 * cy - g[1]))
        far_enough = all(math.dist(a_, b_) >= gap + 300 for i_, a_ in enumerate(centres) for b_ in centres[i_ + 1:])
        if len(centres) < 2 or not far_enough:
            _why('gaps too close', len(centres))
            return None               # the land gives no room for that many ways well apart: left as it is

    # Its girth swells into shoulders and thins to necks along the way: at one even width the walls read as ribbons
    # laid across the land (g886, g912, g2560: 1,000-map run, 2026-12-26).
    girth = fbm(nx, ny, scale=430.0, seed=seed + STREAM + 6, octaves=2)
    width_here = half * np.clip(1 + .3 * wob + 1.5 * girth, .5, 2.0)
    # ... and its line swings: up to about 200 either way over a thousand or so. Less where the gaps are, so they stay
    # where they were put.
    swing = fbm(nx, ny, scale=1050.0, seed=seed + STREAM + 7, octaves=2)
    if fair:
        # The ridge wanders on a fair map too (without, it ran ruler-straight along the frontier - eye test
        # 2026-12-11): its offset from the frontier is the noise here less the noise at the point's half-turn
        # twin, so the twin's offset is the mirror of this one and both sides see the same wall.
        twin = fbm(2 * cx - t.x, 2 * cy - t.y, scale=760.0, seed=seed + STREAM + 4, octaves=3)
        here = fbm(t.x, t.y, scale=760.0, seed=seed + STREAM + 4, octaves=3)
        swing = fbm(t.x, t.y, scale=1050.0, seed=seed + STREAM + 7, octaves=2) - fbm(
            2 * cx - t.x, 2 * cy - t.y, scale=1050.0, seed=seed + STREAM + 7, octaves=2)
        off = wander * (here - twin)
    else:
        # a long bend as well as the wobble (a ridge of 1,500 with only the 400-600 wobble read as ruled)
        off = wander * (.5 * wob + fbm(nx, ny, scale=900.0, seed=seed + STREAM + 4, octaves=2))
    calm = np.ones(D.shape)
    for g in centres:
        calm = np.minimum(calm, _smooth(gap / 2, gap / 2 + 500, np.hypot(t.x - g[0], t.y - g[1])))
    off = off + 420 * swing * calm * (.7 if fair else 1.0)
    fine = fbm(nx, ny, scale=150.0, seed=seed + STREAM + 5, octaves=2)
    dist = np.abs(s - off) + 60 * fine
    ends = np.ones(D.shape)                      # 1 along the wall, falling to 0 at its ends (tapered, not cut)
    if fracs is not None:
        for g in centres:
            r, c = t.cell(*g)
            tx, ty = -gy[r, c], gx[r, c]                 # along the frontier there
            tl = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tl, ty / tl
            along = np.abs((t.x - g[0]) * tx + (t.y - g[1]) * ty)
            across = np.abs((t.x - g[0]) * ty - (t.y - g[1]) * tx)
            g_half = gap / 2 * (1 + .2 * gwob)
            near_ = across < 2 * half + 400
            ends = np.where(near_, np.minimum(ends, _smooth(g_half, g_half + TAPER, along)), ends)
    else:
        ends = _smooth(0, 2 * TAPER, b * span * (1 + .15 * gwob) - np.abs(p - mid))
    if kind == 'river':
        return _river(t, kind, rng, seed, A, B, tid, centres, dist, width_here, ends, half, gap, span)
    width_here = width_here * np.sqrt(ends)
    # (on over the map's edge: stopped 200 inside it, the ridge ended in a ruled line with a slot behind it, 2026-12-25)
    keep = (ends > 0) & (t.start_dist > BASE_CLEAR) & (t.water_dist > 40)
    fade = _smooth(BASE_CLEAR, BASE_CLEAR + 300, t.start_dist) * _smooth(40, 140, t.water_dist)
    if getattr(t, 'frame', None) is not None:
        fade = fade * (1 - _smooth(.3, .7, t.frame))          # sinking into the frame's own heights
    prof = np.clip(1 - (dist - width_here) / 70, 0, 1)
    lift = height * (1 + .35 * crag) * prof * fade * keep
    if fracs is None:
        # The block as two or three crags (owner 2026-12-11: "the crags are good as long as the gameplay isn't
        # affected"): peaks along it with saddles between at under half their height - still rock (over 40 high),
        # so the ways round its ends are the only ways, as before.
        k_ = 2 + rng.randrange(2)
        u_ = (p - mid) / max(b * span, 1.0)
        peaks = np.cos(math.pi * k_ * u_ / 2 + .4 * gwob) ** 2
        lift = lift * (.42 + .58 * peaks) * (1 + .25 * crag)
    wall = (lift > 40) & keep
    if not wall.any():
        _why('no wall')
        return None
    before = (t.z.copy(), t.rock.copy(), None if getattr(t, 'hard', None) is None else t.hard.copy(),
              None if getattr(t, 'rock_lift', None) is None else t.rock_lift.copy(), list(t.corridors),
              t.corridor_dist.copy())
    t.z = t.z + lift
    t.rock = t.rock | wall
    if getattr(t, 'hard', None) is not None:
        t.hard = t.hard | wall
    if getattr(t, 'rock_lift', None) is not None:
        t.rock_lift = t.rock_lift + lift
    t.refresh()
    _reroute(t, wall, A, B, centres, seed)
    # The goal checked with the flow measure itself: no pair of enemies left with a single way (flow gate), or
    # the wall is taken back and the land left as it was.
    from companion.generation import flowmeasure
    pairs = flowmeasure.measure(t, t.starts, tid)
    # (lanes 0: the only ways are under LANE_MIN wide - trickles, which single_way leaves to the island rule)
    if not _all_reach(t) or any(flowmeasure.single_way(q) or q.get('lanes') == 0 for q in pairs):
        t.z, t.rock, hard, lift_, t.corridors, t.corridor_dist = before
        if hard is not None:
            t.hard = hard
        if lift_ is not None:
            t.rock_lift = lift_
        t.refresh()
        return dict(kind=kind, undone='a base cut off or a single way')
    return dict(kind=kind, lanes=sorted((q.get('lanes') if q.get('lanes') is not None else -1) for q in pairs), gaps=len(centres) if fracs is not None else 2, gap=gap, half=half, height=height,
                span=span)


def _river(t, kind, rng, seed, A, B, tid, centres, dist, width_here, ends, half, gap, span):
    """The river front: a channel along the front (dist: from its wandering line; width_here: its half-width),
    too deep to wade, running on to the map's edge or into the water it meets; at each gap (ends < 1) a wide ford -
    even wading depth across its whole width, counted by the flow measure at that width (t.bars, as an island
    chain's sandbar: SHALLOW would count a ford a third as wide as it is). The roads are taken through the fords. Taken
    back, like a wall, if any pair is left one way or a base is cut off."""
    from companion.generation import terrain as T
    from companion.generation import flowmeasure
    ex, ey = t.extent
    keep = (t.start_dist > BASE_CLEAR) & (t.x > 0) & (t.y > 0) & (t.x < ex) & (t.y < ey)
    if getattr(t, 'frame', None) is not None:
        keep &= t.frame < .5
    fade = _smooth(BASE_CLEAR, BASE_CLEAR + 300, t.start_dist) * keep
    before = (t.z.copy(), t.water_level, list(t.fords), None if getattr(t, 'bars', None) is None else t.bars.copy(),
              list(t.corridors), t.corridor_dist.copy())
    if t.water_level is None:
        border = t.border
        t.water_level = max(float(math.floor(np.percentile(t.z[border:-border, border:-border], 1) - 6)), 8.0)
    L = t.water_level
    depth = T.DEEP_WATER + rng.uniform(5, 10)
    inner = np.maximum(width_here - dist, 0)
    deep_bed = T._bed(L, inner, depth, shelf=14.0, drop=max(half * .35, 18.0))
    ford_bed = L - T.FORD_DEPTH + .3
    bed = deep_bed * ends + np.maximum(deep_bed, ford_bed) * (1 - ends)
    bank_slope = .2 + .1 * (fbm(t.x, t.y, scale=420, seed=seed + STREAM + 6, octaves=2) + 1) / 2
    bank = L + 1.0 + np.maximum(dist - width_here, 0) * bank_slope
    carved = np.minimum(t.z, np.where(dist < width_here, bed, bank))
    reach = (1 - _smooth(width_here + 500, width_here + 900, dist)) * fade
    t.z = t.z + (carved - t.z) * reach
    t.refresh()
    channel = (dist < width_here) & (fade > .5)
    fords = channel & (ends < .6) & t.water & ~t.deep
    bars = getattr(t, 'bars', None)
    t.bars = (bars if bars is not None and bars.shape == fords.shape else np.zeros(fords.shape, bool)) | fords
    t.fords = list(t.fords) + [tuple(g) for g in centres]
    wall = t.deep & channel
    _reroute(t, wall, A, B, centres, seed, zone=channel & ~fords)
    pairs = flowmeasure.measure(t, t.starts, tid)
    if not wall.any() or not _all_reach(t) or any(flowmeasure.single_way(q) or q.get('lanes') == 0 for q in pairs):
        t.z, t.water_level, t.fords, bars_, t.corridors, t.corridor_dist = before
        t.bars = bars_
        t.refresh()
        return dict(kind=kind, undone='a base cut off or a single way')
    return dict(kind=kind, lanes=sorted((q.get('lanes') if q.get('lanes') is not None else -1) for q in pairs),
                gaps=len(centres), gap=gap, half=half, span=span)


def _all_reach(t):
    """Every base still reaches every other on foot (the pipeline's own check, pipeline._checks)."""
    from companion.generation import texturing
    from companion.generation.fastflood import flood
    walk = (t.slope < texturing.IMPASSABLE_SLOPE) & ~t.deep & ~t.rock
    if getattr(t, 'deck', None) is not None:
        walk |= t.deck
    reached = flood(walk, [t.cell(*t.starts[0])])
    return all(reached[t.cell(x, y)] for x, y in t.starts)


def _reroute(t, wall, A, B, centres, seed, zone=None):
    """Every road that crosses the new wall is routed again round it (through a gap); a road that ended inside
    it is dropped; and each gap gets a road through it, from the nearest base of one side to the nearest of the
    other, so the ways read on the ground. `zone` (a river's whole channel but its fords) is walled as well, a
    road may not end on its bank, and none may touch the wall at all (a ridge's fuzzy edge allows 3 cells): a road
    to the map's middle, which fell on the river's edge, crossed the deep water to it (review 2026-12-12)."""
    from companion.generation import terrain as T
    slack, near = 3, None
    if zone is not None:
        wall = wall | zone | t.deep
        slack = 0
        near = distance_to(zone) * T.CELL < 250        # (nor end on its bank: a road to nowhere)
    # (wandering like every other road, terrain._corridors: on slope alone they ran dead straight along the compass with
    # corners at 45 degrees, seen 2026-12-24 on g261)
    fair = getattr(t, 'fair', False) and len(t.starts) > 1
    nx, ny = (t.sx, t.sy) if fair else (t.x, t.y)
    wander = T._coarse(t, fbm(nx, ny, scale=900, seed=seed + 81, octaves=3))
    bends = T._coarse(t, fbm(nx, ny, scale=380, seed=seed + 84, octaves=2))
    cost = (1 + 12 * T._coarse(t, t.slope) + 6.0 * (wander + 1) ** 2 + 2.5 * (bends + 1) ** 2
            + 70 * T._coarse(t, t.deep) + 1e5 * T._coarse(t, wall))
    keep, redo = [], []
    for ln in t.corridors:
        if near is not None and (near[t.cell(*ln[0])] or near[t.cell(*ln[-1])]):
            continue
        cells = T._rasterize(t, [ln], 2)
        if not (cells & wall).any():
            keep.append(ln)
            continue
        a, b = ln[0], ln[-1]
        if wall[t.cell(*a)] or wall[t.cell(*b)]:
            continue
        redo.append((a, b))

    def route(a, b):
        path = T.astar(cost, T._to_coarse(t, *a), {T._to_coarse(t, *b)})
        if len(path) < 2:
            return None
        line = [T._from_coarse(t, r, c) for r, c in path]
        line = T.chaikin(line[::3] + [line[-1]], 3)
        def clear(ln):
            return (T._rasterize(t, [ln], 1) & wall).sum() <= slack
        if not clear(line):
            return None
        bent = T._wind(t, line, seed + 87)
        return bent if clear(bent) else line
    made = []
    for a, b in redo:
        ln = route(a, b)
        if ln:
            made.append(ln)
    # a road through each gap (the stretch of frontier at each centre)
    for g in centres:
        a = min(A, key=lambda s: math.dist(s, g))
        b = min(B, key=lambda s: math.dist(s, g))
        l1, l2 = route(a, g), route(g, b)
        if l1 and l2:
            made.append(l1 + l2[1:])
    t.corridors = keep + made
    t.corridor_dist = distance_to(T._rasterize(t, t.corridors)) * T.CELL


def shape(t, kind, seed, center):
    """Raise the front for `kind` (one of KINDS) on terrain `t` after its roads are routed: as drawn, else (when
    that would leave one way, cut a base off, or has no room for its gaps) once or twice again with wider gaps
    or a gap fewer (RETRIES; their own dice). Returns an info dict - `undone` set if every try was taken back,
    `adapted` naming the try that stood - or None when the map has no front to shape."""
    first = _shape(t, kind, seed, center)
    if first is not None and not first.get('undone'):
        return first
    for k, (kind2, wider) in enumerate(RETRIES.get(kind, ())):
        again = _shape(t, kind2, seed + 7 * (k + 1), center, gap_mult=wider)
        if again is not None and not again.get('undone'):
            again['adapted'] = f'{kind} -> {kind2}, gaps x{wider}'
            return again
    return first
