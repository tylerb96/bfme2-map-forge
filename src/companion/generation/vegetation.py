"""Vegetation, rocks and life, placed the way a landscape grows rather than
scattered uniformly.

The old pass dropped every tree and rock at an independent uniform-random
point, with one spacing for the whole map: no stands, no glades, no edges,
nothing following water or slope. Forests in nature (and in the stock and
community maps, and in city builders like Foundation that paint
resource "forests" as density fields) have structure, and this module
builds it in layers:

- A canopy density field: warped low-frequency noise, raised by moisture
  near water and in sheltered hollows, lowered on steep ground, cut away
  from bases, farm sites, travel corridors and objectives (with a soft
  edge). It is thresholded to the region's forest cover, then trimmed until
  the trees it implies fit the game's 1,200-tree draw buffer, so a forest
  stays dense where it exists instead of thinning everywhere.
- Species stands: a second, very low-frequency field picks which of the
  region's canopy stands grows where, so trees of a kind cluster together
  and change gradually across the map, as real woods do. Pioneer/margin
  species take the forest edges and the open-ground copses.
- Spacing that follows density: trees pack closely at a forest's core and
  open out at its margin (core/edge spacing per region), core trees are
  larger. A few full-model giant trees mark the deepest groves.
- Ecotones: a dense shrub thicket where forest meets open ground, sparse
  shrubs and fern/flower clumps under the canopy, deadwood inside it, lone
  trees and small copses in the meadows (more of them near the forest, as
  seed would carry), grass and flower drifts in the open.
- Water: rushes in clumps along gentle waterlines, a few stones at steep
  banks; streams naturally gather gallery woodland via the moisture term.
- Rocks: boulder groups anchored on hillsides with smaller fragments
  scattered downhill of them (as rockfall settles), scree on steep slopes.
- Life: a few animals in the region's kit, kept away from bases.

Gameplay rules are hard constraints, not afterthoughts: nothing solid on
start plateaus, farm-marker pads, the travel corridors or objectives; soft
ground cover (which never blocks movement) may sit beside a corridor but
not on the worn track.
"""
import math
import os
import random
from collections import Counter

import numpy as np

from mapworkshop.mapkit.blank import add_object
from mapworkshop.mapkit.earth import fbm
from mapworkshop.mapkit.relief import distance_to
from mapworkshop.mapkit.variety import spot_random

from companion.biomes.ecology import kind
from companion.generation.terrain import CORRIDOR_HALF, START_FLAT, gaussian, smoothstep
from companion.generation import ambience as _ambience    # (herd variants: ambience.member)

MARSH_SHRUBS = [('EttenmoorsShrub02', 4.0), ('GladdenFieldsShrub02', 3.0), ('MinasMorgulShrub02', 1.0),
                ('ForlindonShrub03', 1.0)]
MARSH_DEAD_TREES = [('TreeDead01', 1.0), ('TreeDead02', 1.0), ('TreeDead05', 1.0), ('TreeDead07', 1.0),
                    ('GenericDeadTree', 1.0)]
MARSH_SNAGS = [('TreeDead03', 1.0), ('TreeDead04', 1.0)]        # NO_COLLIDE props: outside the tree budget
MARSH_ROCKS = [('DarkRockGrey02', 1.0), ('DarkRockGrey07', 1.0)]
WATER_BIRDS = ('Duck', 'Swan', 'Egret', 'Heron')   # a critter herd of these only near water ...
WATER_BIRD_REACH = 150.0                         # ... this near
REMAINS = ('Bones', 'Skeleton', 'GiantSkull')    # remains in a habitat kit: dark lands only (populate's `dark`)
KIT_SHARE = .5       # habitat kits at half their density on the maps they come from (the rest is dressed already)
KIT_MOST = 40        # any one kit object at most this often a map
ANIMAL_CAP = 30      # wandering animals from the kits, all told (each is a moving unit)
KIT_GAP = dict(rock=35, tree=60, solid=80, small=25, animal=20)
EDGE_REACH = 140.0   # meadow cover thins out this far from an edge (wood, steep ground, rock, water)
MEADOW_SHARE = .6    # meadow drifts: ours carried about twice the official maps' cover
OPEN_HABITATS = ('meadow', 'upland')   # no scattered rocks there; the rest of their kit at half (eye test 2026-11-30)
YARD_COVER = 200.0   # grass, flowers and shrubs from here out round a base
YARD_SOLID = 450.0   # trees, rocks and solid objects from here out (the AI's base layouts reach ~300)
# Farm sites leave the woods alone (owner 2026-12-11: "do not alter or leave any gaps or thinning out for
# farms. Farms override trees"): every tree is SHRUBBERY in the game's data, and a building going up destroys the
# shrubbery in its footprint (OpenBFME ConstructionSite.h, isRemovableForConstruction). The old clearing - no tree
# within ~400 of a site, the woods easing back beyond - made a treeless disc round every base and round holes in
# the woods. Only what a farm can't clear stays off its own ground: rocks and other solid props (FARM_FOOTPRINT).
FARM_FOOTPRINT = 60.0   # no rock or solid prop within this of a farm site (the farm: a 56 x 75 box, ini FarmInterface)
TREE_CAP = 1150      # BFME2 draws at most 1,200 TREE-kind objects; anything past it silently vanishes
SHRUB_CAP = 1900     # and 2,000 SHRUB-kind
# A tree's size (objectPrototypeScale). EA's own maps leave every tree at 1.0 (skirmish p5-p95 .98-1.03); ours ran .86-1.54
# within one wood - big core trees beside small edge ones read as a mish-mash of every size (owner 2026-12-12: forests
# "seem rather motley"; combtest/treesize.py). Now a wood's trees are about one size, a little smaller at its edge, and
# woods differ from each other by their age (WOOD_AGE).
SCALE = dict(core=(1.12, 1.32, 1.22), edge=(1.0, 1.18, 1.09), shrub=(.8, 1.2, 1.0))
WOOD_AGE = .1          # one wood's trees all this much bigger or smaller than another's, at most (broad noise)
MARGIN_SHARE = .55     # of a wood's edge, this much is pioneer (margin) trees, in stretches
MIX_RAGGED = .12       # fine noise on the stand field: stands meet along a ragged line
MIX_STRAY = .04        # a tree now and then of the next kind over, so no patch is perfectly pure


def masks(t, farms, objectives, builds=False):
    """(hard, soft) exclusion masks. objectives: [(x, y, clearance)]. builds: the masks for hamlets, ruins, scenes
    and landmarks, which keep off the farm sites as before (a building on a site would take it from the AI); the
    trees don't - a farm built in a wood clears its own ground (owner 2026-12-11: "Farms override trees")."""
    # Trees may stand at the verge of a road (as on the stock maps), so the
    # solid-object exclusion is narrower than the graded corridor itself.
    # Base yards dressed like the official ones (owner 2026-11-30: "the areas around the fortresses ...
    # feels bare"; "doesn't need to be anywhere near 'perfect' as long as ai can build their farms and
    # buildings immediately around it"). Official maps: grass and shrubs from the fortress out, 10-26 trees
    # per km2 at 350-700; ours had nothing inside 500 and almost no trees inside 700. The AI's base layouts
    # reach ~300 (Bases.big) and the engine keeps 350 clear for the fortress: grass and shrubs (small
    # geometry) from YARD_COVER, trees, rocks and anything solid from YARD_SOLID.
    yard = getattr(t, 'yard_dist', None)
    yard = t.start_dist if yard is None else yard           # the yard's own wandering outline, not a circle
    hard = (yard < YARD_SOLID) | (t.corridor_dist < CORRIDOR_HALF * .7) | (t.slope > .75)
    if getattr(t, 'rock', None) is not None:
        hard = hard | t.rock          # impassable rock: no trees, hamlets or ruins on it
    soft = (yard < YARD_COVER) | (t.track > .35)
    if t.water_level is not None:
        hard |= t.z < t.water_level + .8
        # Grass and shrubs stop at the shallows: a probe of 48 maps (2026-12-08) found ~250 meadow tufts a map
        # drowned in open water - ghosts under the surface, spent from the land's budget. Reeds, marsh and
        # shore pieces ask for the water themselves (`allow`) and stay.
        soft |= t.z < t.water_level - 1.5
    fall_clear = getattr(t, 'fall_clear', None)
    if fall_clear is not None:
        # a waterfall's pool, notch, stream and tarn (falls.py): nothing in them or on their brink
        hard |= fall_clear
        soft |= fall_clear
    ex, ey = t.extent
    outside = (t.x < 60) | (t.y < 60) | (t.x > ex - 60) | (t.y > ey - 60)
    hard |= outside
    soft |= outside
    for x, y, clear in objectives:
        (rs, cs), d = t.window(x, y, clear)
        hard[rs, cs] |= d < clear
        soft[rs, cs] |= d < clear * .6
    if builds:
        from companion.generation.economy import PAD_CLEAR
        for x, y, _ in farms:
            (rs, cs), d = t.window(x, y, PAD_CLEAR)
            hard[rs, cs] |= d < PAD_CLEAR * .85
            soft[rs, cs] |= d < PAD_CLEAR * .7
    footprint = np.zeros(hard.shape, bool)     # (no gap in the woods: only rocks and props keep off a farm's ground)
    for x, y, _ in farms:
        (rs, cs), d = t.window(x, y, FARM_FOOTPRINT)
        footprint[rs, cs] |= d < FARM_FOOTPRINT
    t.farm_footprint = footprint
    return hard, soft


HOME_WOODS = {0: .1, 1: .3, 2: .35, 3: .25}     # woods near a base: how many, by chance
HOME_REACH = (800.0, 1700.0)                     # how far out from the fortress they stand
HOME_SIZE = (320.0, 620.0)                       # and how big


def home_woods(t, eco, seed):
    """Woods of a base's own (map flow P3, owner 2026-12-11: farms fit the map, not always an empty ring round
    each fortress): zero to three woods near each base, among its farm sites (which leave the woods alone: a farm
    clears the trees it is built on), over a road now and then. The map-wide woods follow noise that knows nothing of bases, so
    the land round every base came out the same open plain. A rise added to the forest field, shaped by noise so
    a wood isn't a disc; on a fair map every base gets the same woods, turned with it; weaker where the region
    has few trees, so its few woods don't all gather at the bases. Own dice (seed + 260)."""
    out = np.zeros(t.z.shape)
    starts = list(getattr(t, 'starts', []) or [])
    cover = float(eco.numbers.get('forest_cover', 0))
    if not starts or cover <= .005:
        return out
    rng = random.Random(seed + 260)
    fair = getattr(t, 'fold', 1) > 1 and not getattr(t, 'varied', False)
    ex, ey = t.extent
    centre = (ex / 2, ey / 2) if fair else (float(np.mean([s[0] for s in starts])), float(np.mean([s[1] for s in starts])))
    strength = 1.2 * float(np.clip(cover / .25, .35, 1.0))
    shape = fbm(t.x, t.y, scale=260.0, seed=seed + 261, octaves=2)
    plans = None
    for i, (bx, by) in enumerate(starts):
        if plans is None or not fair:
            n = rng.choices(list(HOME_WOODS), weights=list(HOME_WOODS.values()))[0]
            plans = [(rng.uniform(-math.pi, math.pi), rng.uniform(*HOME_REACH), rng.uniform(*HOME_SIZE),
                      rng.uniform(.6, 1.4)) for _ in range(n)]
        face = math.atan2(centre[1] - by, centre[0] - bx)       # each wood's bearing is from the base's own frame
        for turn, reach, size, stretch in plans:
            a = face + turn
            wx_, wy_ = bx + reach * math.cos(a), by + reach * math.sin(a)
            # a little long, along its bearing or across it
            u = (t.x - wx_) * math.cos(a) + (t.y - wy_) * math.sin(a)
            v = -(t.x - wx_) * math.sin(a) + (t.y - wy_) * math.cos(a)
            d = np.hypot(u / stretch, v * stretch) / size
            out = np.maximum(out, strength * np.clip(1.0 - d + .45 * shape, 0, 1))
    return out


# Groves by the routes (map flow P3, owner 2026-12-11: "more localized forests since some units can hide in the
# trees"): a few small woods flanking the roads out in the contested ground - ambush ground on the way between the
# bases, by a ford now and then - not round the bases (home_woods) nor in the map-wide woods.
GROVES = {0: .2, 1: .3, 2: .28, 3: .15, 4: .07}   # how many a map (one more, by chance, on 6+ players)
GROVE_SIZE = (150.0, 250.0)                        # a grove's half-length along the road (a few dozen trees)
GROVE_OFF = 160.0                                  # its near edge this far off the road's middle (trees stop ~90 out:
                                                   # vegetation.masks; the woods thin within ~260 of it, forest_field)
GROVE_FROM = 1150.0                                # only on roads this far from every base
GROVE_APART = 900.0


def route_groves(t, eco, seed, base=None, hard=None):
    """Canopy density (0..1) for each grove (GROVES): beside a road beyond GROVE_FROM of every base, long along it,
    on one side or (now and then) both - a gauntlet. A spot is passed over when its grove would stand mostly where
    trees can't (hard: over 30%) or inside a wood already there (base, the woods' density: over 40%) - it would add
    nothing. On a fair map drawn in the share's own frame, so every share has the same. Thinner in open country;
    none where the region has almost no trees. Own dice (seed + 270). Sets t.groves (how many) and t.grove_spots."""
    out = np.zeros(t.z.shape)
    t.groves, t.grove_spots = 0, []
    cover = float(eco.numbers.get('forest_cover', 0))
    lines = [ln for ln in (getattr(t, 'corridors', None) or []) if len(ln) >= 2]
    if cover <= .02 or not lines or getattr(t, 'start_dist', None) is None:
        return out
    rng = random.Random(seed + 270)
    fair = getattr(t, 'fold', 1) > 1 and not getattr(t, 'varied', False)
    n = rng.choices(list(GROVES), weights=list(GROVES.values()))[0]
    if len(getattr(t, 'starts', []) or []) >= 6 and rng.random() < .5:
        n += 1
    if fair:
        n = min(n, 2)                                  # (each is copied into every share)
    if n == 0:
        return out
    fords = list(getattr(t, 'fords', None) or [])
    cands = []
    for ln in lines:
        for (ax, ay), (bx, by) in zip(ln, ln[1:]):
            steps = max(1, int(math.hypot(bx - ax, by - ay) // 90))
            for k in range(steps):
                f = (k + .5) / steps
                x, y = ax + (bx - ax) * f, ay + (by - ay) * f
                r, c = t.cell(x, y)
                if t.start_dist[r, c] < GROVE_FROM or t.water[r, c] or t.slope[r, c] > .35:
                    continue
                w = 1.0 + min(t.start_dist[r, c], 3000.0) / 1500.0          # out in the middle more than near home
                if fords and min(math.dist((x, y), q) for q in fords) < 650:
                    w += 2.0                                                  # a ford's approach
                cands.append((w, x, y, math.atan2(by - ay, bx - ax)))
    if not cands:
        return out
    strength = float(np.clip(cover / .15, .8, 1.0))       # full in wooded land, a little thinner in open country
    shape = fbm(t.x, t.y, scale=150.0, seed=seed + 271, octaves=2)
    gx, gy = (t.sx, t.sy) if fair else (t.x, t.y)
    weights = [c[0] for c in cands]

    def grove(x, y, a, half, depth, sides):
        """The grove's density in a window round it (world frame), or None if it would add nothing there."""
        reach = GROVE_OFF + 2 * depth + half + 60
        if fair:
            # every share's copy: the field is drawn in the share frame over the whole map
            field = np.zeros(t.z.shape)
            for side in sides:
                off = GROVE_OFF + depth
                mx, my = x - side * off * math.sin(a), y + side * off * math.cos(a)
                u = (gx - mx) * math.cos(a) + (gy - my) * math.sin(a)
                v = -(gx - mx) * math.sin(a) + (gy - my) * math.cos(a)
                field = np.maximum(field, np.clip(1.6 * (1.0 - np.hypot(u / half, v / depth)) + .6 * shape, 0, 1))
            sel = (slice(None), slice(None))
        else:
            (rs, cs), _ = t.window(x, y, reach)
            sel = (rs, cs)
            field = np.zeros(t.z[rs, cs].shape)
            for side in sides:
                off = GROVE_OFF + depth
                mx, my = x - side * off * math.sin(a), y + side * off * math.cos(a)
                u = (t.x[rs, cs] - mx) * math.cos(a) + (t.y[rs, cs] - my) * math.sin(a)
                v = -(t.x[rs, cs] - mx) * math.sin(a) + (t.y[rs, cs] - my) * math.cos(a)
                field = np.maximum(field, np.clip(1.6 * (1.0 - np.hypot(u / half, v / depth)) + .6 * shape[rs, cs], 0, 1))
        inside = field > .3
        if not inside.any():
            return None
        if hard is not None and hard[sel][inside].mean() > .3:
            return None
        if base is not None and (base[sel][inside] > .3).mean() > .4:
            return None
        return sel, field

    picked = []
    for _ in range(n):
        for _try in range(60):
            w, x, y, a = rng.choices(cands, weights=weights)[0]
            if fair:
                # the same spot, and the road's bearing, in the share's own frame
                r, c = t.cell(x, y)
                r2, c2 = t.cell(x + 60 * math.cos(a), y + 60 * math.sin(a))
                x, y = float(t.sx[r, c]), float(t.sy[r, c])
                a = math.atan2(float(t.sy[r2, c2]) - y, float(t.sx[r2, c2]) - x)
            if any(math.dist((x, y), q) < GROVE_APART for q in picked):
                continue
            half = rng.uniform(*GROVE_SIZE)
            depth = half * rng.uniform(.5, .75)
            sides = (1, -1) if rng.random() < .3 else (rng.choice((1, -1)),)
            got = grove(x, y, a, half, depth, sides)
            if got is None:
                continue
            sel, field = got
            out[sel] = np.maximum(out[sel], strength * field)
            picked.append((x, y))
            t.grove_spots.append((x, y))
            t.groves += 1
            break
    return out


def _forest_field(t, eco, hard, seed):
    """Canopy density 0..1 per cell before the groves (forest_field)."""
    # Varied fair map: the woods' pattern is the land's own, not mirrored.
    sx, sy = (t.x, t.y) if getattr(t, 'varied', False) else (t.sx, t.sy)
    wx = sx + 300 * fbm(sx, sy, scale=1400, seed=seed + 201, octaves=2)
    wy = sy + 300 * fbm(sx - 5000, sy + 2000, scale=1400, seed=seed + 202, octaves=2)
    s = fbm(wx, wy, scale=1150, seed=seed + 203, octaves=4)
    s = s + .45 * np.exp(-t.water_dist / 500.0)
    s = s + home_woods(t, eco, seed)
    if getattr(t, 'frame_kind', None) == 'forest':
        # The woods close the map's edge (terrain: the 'forest' frame) - thick toward the rim, thinning inward
        ex_, ey_ = t.extent
        edge_ = np.minimum(np.minimum(t.x, ex_ - t.x), np.minimum(t.y, ey_ - t.y))
        s = s + 1.1 * (1 - smoothstep(350, 1100, edge_))
    s = s + .006 * np.clip(gaussian(t.z, 10) - t.z, -25, 25)
    s = s - .8 * np.clip((t.slope - .35) / .4, 0, 1)
    clear = distance_to(hard) * 10.0
    soften = smoothstep(0, 170, clear)
    available = ~hard
    if not available.any():
        return np.zeros(t.z.shape)
    core_gap, edge_gap = eco.tree_gap
    budget = TREE_CAP * .86

    values = s[available]

    def field(cover):
        # Normalised against the forest's own spread: roughly the inner 45% of
        # each wood reaches full (core) density and the rest grades to its edge.
        threshold = np.quantile(values, 1 - cover)
        core = np.quantile(values, 1 - cover * .62)
        return np.clip((s - threshold) / max(core - threshold, 1e-3), 0, 1) * soften * available

    def expected_trees(f):
        gap = edge_gap + (core_gap - edge_gap) * f
        return float((100.0 / (1.5 * gap * gap) * f ** .6)[f > .02].sum())

    cover = float(np.clip(eco.numbers['forest_cover'], .0, .8))
    if cover <= .005:
        return np.zeros(t.z.shape)
    lo, hi = .0, cover
    f = field(hi)
    if eco.numbers.get('forest_user') is not None:
        # The Forest slider was set: keep exactly the woodland area asked for.
        # Past the game's tree limit the woods can't get denser, so instead
        # their trees stand further apart (and a little larger) - more forest
        # still looks like more forest, it just grows more open.
        eco.numbers['gap_scale'] = max(1.0, math.sqrt(expected_trees(f) / budget))
        return f
    if cover >= .25 and expected_trees(f) < budget * .8:
        # A forest region whose nominal cover leaves the tree budget unused (the
        # bases, farm pads and roads take a lot of the map): let the woods grow
        # onto more of the free land instead of leaving the forest thin.
        lo, hi = cover, min(.8, cover * 2.0)
        for _ in range(10):
            mid = (lo + hi) / 2
            if expected_trees(field(mid)) < budget * .9:
                lo = mid
            else:
                hi = mid
        return field(lo)
    if expected_trees(f) > budget:
        for _ in range(14):
            mid = (lo + hi) / 2
            if expected_trees(field(mid)) > budget:
                hi = mid
            else:
                lo = mid
        f = field(lo if lo > 0 else hi * .5)
    return f


def forest_field(t, eco, hard, seed):
    """Canopy density 0..1 per cell (see the module docstring), with the groves by the routes (route_groves) laid on
    the result: they are a few dozen trees each, so they stand whatever share of the land the region's woods take -
    added to the woods' own pattern instead, half of them fell under its cut and never grew (2026-12-11)."""
    f = _forest_field(t, eco, hard, seed)
    if os.environ.get('BFME2_NO_GROVES'):
        return f
    g = route_groves(t, eco, seed, base=f, hard=hard)
    if not g.any():
        return f
    clear = distance_to(hard) * 10.0
    return np.maximum(f, g * smoothstep(0, 170, clear) * ~hard)


class _Placer:
    """Spacing, exclusion and the game's draw-buffer caps, in one place."""

    def __init__(self, m, t, hard, soft, seed):
        self.m, self.t, self.hard, self.soft, self.seed = m, t, hard, soft, seed
        self.grids = {'solid': {}, 'small': {}}
        self.largest = {'solid': 0.0, 'small': 0.0}
        self.counts = Counter()
        self.kinds = Counter()
        self._age = None

    def age(self, r, c):
        """How old the woods here are (a factor round 1): broad noise, so neighbouring trees share it."""
        if self._age is None:
            a = fbm(self.t.sx, self.t.sy, scale=1400, seed=self.seed + 391, octaves=2)
            self._age = 1 + WOOD_AGE * np.clip(a / .45, -1, 1)
        return float(self._age[r, c])

    def _near(self, grid, x, y, gap):
        cells = self.grids[grid]
        reach = math.ceil(max(gap, self.largest[grid]) / 100.0)
        cx, cy = int(x // 100), int(y // 100)
        for i in range(cx - reach, cx + reach + 1):
            for j in range(cy - reach, cy + reach + 1):
                for px, py, g in cells.get((i, j), ()):
                    if (x - px) ** 2 + (y - py) ** 2 < ((gap + g) / 2) ** 2:
                        return True
        return False

    def put(self, template, x, y, layer, gap, solid=True, scale=None, allow=None, max_slope=.75):
        """Place one object if the ground allows it: inside the map, off
        hard/soft-forbidden ground (or on `allow`), not too steep, under the
        game's draw caps, and `gap` clear of its own layer. False if not."""
        t = self.t
        ex, ey = t.extent
        if not (40 < x < ex - 40 and 40 < y < ey - 40):
            return False
        r, c = t.cell(x, y)
        if allow is None:
            if (self.hard if solid else self.soft)[r, c]:
                return False
        elif not allow[r, c]:
            return False
        if solid and kind(template) not in ('tree', 'shrub'):
            foot = getattr(t, 'farm_footprint', None)
            if foot is not None and foot[r, c]:
                return False              # a rock or prop on a farm's own ground (trees and shrubs: the farm clears them)
        if t.slope[r, c] > max_slope:
            return False
        k = kind(template)
        if k == 'tree' and self.kinds['tree'] >= TREE_CAP:
            return False
        if k == 'shrub' and self.kinds['shrub'] >= SHRUB_CAP:
            return False
        grid = 'solid' if solid else 'small'
        if self._near(grid, x, y, gap):
            return False
        local = spot_random(self.seed, template, x, y)
        extra = []
        if k:
            lo, hi, mode = scale or (SCALE['shrub'] if k == 'shrub' else SCALE['core'])
            size = local.triangular(lo, hi, mode) * (self.age(r, c) if k == 'tree' else 1.0)
            extra = [('objectPrototypeScale', 2, round(size, 3))]
        add_object(self.m, template, x, y, angle=local.random() * math.tau, layer=layer, extra=extra)
        self.grids[grid].setdefault((int(x // 100), int(y // 100)), []).append((x, y, gap))
        self.largest[grid] = max(self.largest[grid], gap)
        self.counts[layer] += 1
        if k:
            self.kinds[k] += 1
        return True


MOSSY = ('OldForestRock02', 'OldForestRock05', 'OldForestRock15')     # green all over: rocks for deep shade only


def _weighted(rng, items):
    names = [n for n, _ in items]
    return rng.choices(names, weights=[w for _, w in items], k=1)[0] if names else None


def _sample_cells(rng_np, weight, n):
    """n random world points, cells drawn in proportion to `weight`, jittered within the cell."""
    flat = weight.ravel()
    total = flat.sum()
    if total <= 0 or n <= 0:
        return []
    idx = rng_np.choice(flat.size, size=n, p=flat / total)
    rows, cols = np.divmod(idx, weight.shape[1])
    return [(float(r), float(c), float(a), float(b)) for r, c, a, b in
            zip(rows, cols, rng_np.uniform(-5, 5, n), rng_np.uniform(-5, 5, n))]


def populate(m, t, eco, forest, hard, soft, lairs, seed, dark=1.0):
    """Place everything; returns {layer: count} plus buffer usage."""
    rng = random.Random(seed + 300)
    rng_np = np.random.default_rng(seed + 300)
    p = _Placer(m, t, hard, soft, seed)
    lists = eco.lists
    core_gap, edge_gap = eco.tree_gap
    area_factor = (t.width * t.height) / (500.0 * 500.0)

    def world(r, c, jx=0.0, jy=0.0):
        return float(t.x[int(r), int(c)]) + jx, float(t.y[int(r), int(c)]) + jy

    # Species stands ----------------------------------------------------------------
    stands = eco.canopy
    # Kinds go in patches, not tree by tree: a stand's border is ragged (fine noise on the stand field) rather
    # than speckled, and a wood's margin is pioneer trees along one stretch and the stand's own trees along the
    # next, one pioneer kind at a time - picking each edge tree at random mixed light and dark kinds all along
    # every edge (owner 2026-12-15: the Shire wood's edge still "motley").
    species = fbm(t.sx, t.sy, scale=1900, seed=seed + 210, octaves=3) + \
        MIX_RAGGED * fbm(t.sx, t.sy, scale=320, seed=seed + 211, octaves=2)
    in_forest = forest > .02
    cuts = []
    if in_forest.any() and len(stands) > 1:
        weights = np.array([w for w, _ in stands], float)
        cumulative = np.cumsum(weights / weights.sum())[:-1]
        cuts = list(np.quantile(species[in_forest], cumulative))
    margin = lists['margin_trees']
    if margin:
        pioneer = fbm(t.sx, t.sy, scale=520, seed=seed + 212, octaves=2)
        pioneer_cut = float(np.quantile(pioneer, MARGIN_SHARE))
        which = fbm(t.sx, t.sy, scale=700, seed=seed + 213, octaves=2)
        mw = np.array([w for _, w in margin], float)
        margin_cuts = list(np.quantile(which, np.cumsum(mw / mw.sum())[:-1]))

    def tree_for(r, c, f):
        if f < .3 and margin and (pioneer[r, c] < pioneer_cut) != (rng.random() < MIX_STRAY):
            i = int(np.searchsorted(margin_cuts, which[r, c]))
            if rng.random() < MIX_STRAY:
                return _weighted(rng, margin)
            return margin[i][0]
        i = int(np.searchsorted(cuts, species[r, c])) if cuts else 0
        if cuts and rng.random() < MIX_STRAY:
            i = max(0, min(len(stands) - 1, i + rng.choice((-1, 1))))
        return rng.choice(stands[i][1])

    # Giant feature trees at the deepest groves ----------------------------------------
    if lists['feature_trees'] and (forest > .85).any():
        picks = []
        for r, c, jx, jy in _sample_cells(rng_np, (forest > .85).astype(float), 400):
            x, y = world(r, c, jx, jy)
            if all(math.hypot(x - a, y - b) > 520 for a, b in picks) and \
                    p.put(_weighted(rng, lists['feature_trees']), x, y, 'FeatureTrees', gap=95):
                picks.append((x, y))
            if len(picks) >= max(4, int(10 * area_factor)):
                break

    # Forest canopy ----------------------------------------------------------------------
    forest_budget = int(TREE_CAP * (.5 if eco.numbers['forest_cover'] < .12 else .88))
    spread = eco.numbers.get('gap_scale', 1.0)
    grow = min(1.3, spread ** .5)
    core_scale = tuple(v * grow for v in SCALE['core'])
    edge_scale = tuple(v * grow for v in SCALE['edge'])

    for r, c, jx, jy in _sample_cells(rng_np, forest ** 1.3, forest_budget * 12):
        if p.kinds['tree'] >= forest_budget:
            break
        f = float(forest[int(r), int(c)])
        if f <= .02:
            continue
        x, y = world(r, c, jx, jy)
        gap = (edge_gap + (core_gap - edge_gap) * f) * rng.uniform(.85, 1.15) * spread
        template = tree_for(int(r), int(c), f)
        p.put(template, x, y, 'ForestCore' if f > .55 else 'ForestEdge', gap=gap,
              scale=core_scale if f > .55 else edge_scale)

    # Copses and lone trees in open ground, more of them near the forest --------------------
    forest_dist = distance_to(forest > .2) * 10.0 if (forest > .2).any() else np.full(t.z.shape, 5000.0)
    open_ground = (~hard) & (forest < .02) & (t.slope < .32)
    copse_weight = open_ground * (.2 + np.exp(-forest_dist / 450.0))
    copses = []
    # With the Forest slider set, copses and lone trees follow it too: at 0
    # only a few lone trees stand in the open.
    user = eco.numbers.get('forest_user')
    # (1400 per slider step, was 900: trees ran 12.6/km2 against the designed maps' 20-31 - decor_compare.py)
    copse_cap = TREE_CAP - 20 if user is None else min(TREE_CAP - 20, p.kinds['tree'] + 20 + int(1400 * user))
    for r, c, jx, jy in _sample_cells(rng_np, copse_weight, 3000):
        if p.kinds['tree'] >= copse_cap:
            break
        x, y = world(r, c, jx, jy)
        if any(math.hypot(x - a, y - b) < 260 for a, b in copses):
            continue
        n = rng.choice((1, 2, 2, 3, 3, 4, 5, 6))      # (trees ran 14/km2 vs the designed maps' 20-31: decor_compare.py)
        added = 0
        for k in range(n * 3):
            if added >= n:
                break
            a, d = rng.random() * math.tau, (0 if added == 0 else abs(rng.gauss(0, 42)))
            if p.put(tree_for(int(r), int(c), .2), x + d * math.cos(a), y + d * math.sin(a), 'Copses',
                     gap=edge_gap * .75, scale=SCALE['edge']):
                added += 1
        if added:
            copses.append((x, y))

    # Shrubs: forest edge thicket, under-canopy, riparian, meadow drifts ---------------------
    def clumps(weight, layer, pool, budget, spacing, size, spread, gap, centre_pool=None, allow=None):
        seeds = []
        placed = 0
        for r, c, jx, jy in _sample_cells(rng_np, weight, max(200, budget * 3)):
            if placed >= budget or p.kinds['shrub'] >= SHRUB_CAP:
                break
            x, y = world(r, c, jx, jy)
            if any(math.hypot(x - a, y - b) < spacing for a, b in seeds[-150:]):
                continue
            seeds.append((x, y))
            if centre_pool and rng.random() < .3 and p.put(_weighted(rng, centre_pool), x, y, layer, gap=gap * 2.2,
                                                          solid=False, allow=allow):
                placed += 1
            for _ in range(rng.randint(*size)):
                a, d = rng.random() * math.tau, abs(rng.gauss(0, spread))
                if p.put(_weighted(rng, pool), x + d * math.cos(a), y + d * math.sin(a), layer, gap=gap,
                         solid=False, allow=allow):
                    placed += 1
        return placed

    edge_band = ((forest > .02) & (forest < .4)) | ((forest <= .02) & (forest_dist < 70))
    edge_band &= ~soft
    # (.25 of the cap, was .36: the rest goes to the villages' green - ambience._village_green; owner 2026-12-02)
    clumps(edge_band.astype(float), 'ForestEdgeShrubs', lists['edge_shrubs'], int(SHRUB_CAP * .25), 105, (3, 7), 30, 22)
    clumps(((forest > .45) & ~soft).astype(float), 'Understory', lists['under_shrubs'], int(SHRUB_CAP * .12), 150, (1, 3), 40, 45)
    if t.water_level is not None:
        shore = (t.water_dist < 40) & (t.z > t.water_level - 1.8) & (t.slope < .45) & ~(soft & ~t.water)
        shore &= t.start_dist > YARD_COVER
        clumps(shore.astype(float), 'Rushes', lists['riparian'], int(SHRUB_CAP * .2), 150, (4, 9), 24, 14, allow=shore)
    from companion.generation import habitat
    # Marsh, whatever the region (EA's Dead Marshes: ~2,000 marsh shrubs and ferns, ~500 dead trees, dark
    # rocks, frogs): habitat.marsh finds it; drawn before the meadow so the marsh gets its share.
    wet = habitat.marsh(t) & ~soft & ~hard
    if eco.snowline is not None:
        wet &= t.z < eco.snowline - 40                  # not up by the snow
    if wet.sum() > 400:
        cells = int(wet.sum())
        clumps(wet.astype(float), 'MarshShrubs', MARSH_SHRUBS, min(int(SHRUB_CAP * .18), cells // 25), 110,
               (3, 8), 30, 18)
        clumps(wet.astype(float), 'MarshFerns', [('Fern01', 1.0)], min(400, cells // 40), 140, (3, 7), 35, 16)
        for layer, pool, n, gap, solid in (('MarshDeadTrees', MARSH_DEAD_TREES, min(60, cells // 300), 120, True),
                                           ('MarshSnags', MARSH_SNAGS, min(140, cells // 120), 70, False),
                                           ('MarshRocks', MARSH_ROCKS, min(50, cells // 400), 140, False)):
            for r, c, jx, jy in _sample_cells(rng_np, wet.astype(float), n * 4):
                if p.counts[layer] >= n:
                    break
                x, y = world(r, c, jx, jy)
                p.put(_weighted(rng, pool), x, y, layer, gap=gap, solid=solid, allow=wet)
        rs, cs = np.nonzero(wet)
        heard = []
        for k in range(40):                                              # frogs and things in the reeds
            if len(heard) >= min(4, cells // 2500):
                break
            i = int(rng_np.integers(len(rs)))
            x, y = world(rs[i], cs[i])
            if all(math.hypot(x - a, y - b) > 900 for a, b in heard):     # sounds: their own spacing
                add_object(m, 'Amb_SwampRonks1' if len(heard) % 2 == 0 else 'Amb_CreatureLow1', x, y, layer='MarshSounds')
                heard.append((x, y))
                p.counts['MarshSounds'] += 1
    drift = fbm(t.x - 1700, t.y + 900, scale=300, seed=seed + 220, octaves=3)
    meadow = (forest <= .02) & ~soft & (t.slope < .3) & (drift > .08 - .25 * (eco.numbers['meadow_density'] - .5))
    meadow_budget = int(MEADOW_SHARE * SHRUB_CAP * (.25 + .75 * np.clip(eco.numbers["meadow_density"], 0, 1)))
    # Gathered at edges, as on the real maps: the official multiplayer maps put cover beside woods, steep
    # ground, rock and water 1.1-2.2 times (median ~1.5) as often as open ground would give; ours spread it
    # evenly (1.0-1.5) - an eye test 2026-11-30 found the open fields "sprinkled". Open fields keep a little.
    edge = (forest > .2) | (t.slope > .4)
    if t.water is not None:
        edge |= t.water
    if getattr(t, 'rock', None) is not None:
        edge |= t.rock
    edge_dist = distance_to(edge) * 10.0 if edge.any() else np.full(t.z.shape, 5000.0)
    near_edge = .03 + .97 * np.exp(-edge_dist / EDGE_REACH)
    clumps(meadow * near_edge, 'MeadowDrifts', lists['meadow'], meadow_budget, 170, (4, 10), 45, 20,
           centre_pool=lists['edge_shrubs'])

    # Ground cover and deadwood inside the forest (full models: no draw buffer) -----------------
    forest_area_cells = int((forest > .3).sum())
    if lists['ground_cover'] and forest_area_cells:
        n = min(520, forest_area_cells // 55)
        seeds = []
        for r, c, jx, jy in _sample_cells(rng_np, ((forest > .3) & ~soft).astype(float), n):
            x, y = world(r, c, jx, jy)
            if any(math.hypot(x - a, y - b) < 120 for a, b in seeds[-120:]):
                continue
            seeds.append((x, y))
            for _ in range(rng.randint(2, 5)):
                a, d = rng.random() * math.tau, abs(rng.gauss(0, 28))
                p.put(_weighted(rng, lists['ground_cover']), x + d * math.cos(a), y + d * math.sin(a), 'GroundCover',
                      gap=18, solid=False)
    if lists['deadwood'] and forest_area_cells:
        n = int(np.clip(forest_area_cells / 220, 10, 120))
        for r, c, jx, jy in _sample_cells(rng_np, (forest > .25).astype(float), n * 4):
            if p.counts['Deadwood'] >= n:
                break
            x, y = world(r, c, jx, jy)
            p.put(_weighted(rng, lists['deadwood']), x, y, 'Deadwood', gap=110)

    # Rocks: boulder groups with downhill fragments, scree, bank stones ------------------------------
    def rock(kind, r, c):
        # (the Old Forest's boulders are vivid green with moss: under trees they belong, on open Rohan grass or a bare
        # cliff they looked painted - visual survey, 2026-12-24)
        shade = forest[int(r), int(c)] > .3
        return _weighted(rng, [q for q in lists[kind] if shade or q[0] not in MOSSY] or lists[kind])
    rockiness = eco.numbers['rockiness']
    dzy, dzx = np.gradient(t.z, 10.0)
    hillside = (~hard) & (t.slope > .14) & (t.slope < .6)
    flats = (~hard) & (t.slope <= .14)
    groups_wanted = int((6 + 45 * rockiness) * area_factor)     # (was 10 + 75: rocks 2-3x the designed maps')
    groups = 0
    rock_weight = hillside * 1.0 + flats * .12 + (forest > .4) * .15
    for r, c, jx, jy in _sample_cells(rng_np, rock_weight.astype(float), groups_wanted * 6):
        if groups >= groups_wanted or not lists['rocks_large']:
            break
        x, y = world(r, c, jx, jy)
        if not p.put(rock('rocks_large', r, c), x, y, 'BoulderGroups', gap=150, max_slope=.8):
            continue
        groups += 1
        downhill = math.atan2(-dzy[int(r), int(c)], -dzx[int(r), int(c)])
        for _ in range(rng.randint(1, 3)):
            a, d = downhill + rng.uniform(-1.1, 1.1), rng.uniform(45, 170)
            p.put(rock('rocks_small', r, c), x + d * math.cos(a), y + d * math.sin(a), 'Scree', gap=30,
                  max_slope=.85)
    steep = (t.slope > .5) & (t.slope < .9) & (t.start_dist > YARD_SOLID) & (t.corridor_dist > CORRIDOR_HALF)
    if getattr(t, 'fall_clear', None) is not None:
        steep &= ~t.fall_clear
    if t.water_level is not None:
        steep &= t.z > t.water_level + .8
    if lists['rocks_small'] and steep.any():
        n = int((10 + 35 * rockiness) * area_factor)
        for r, c, jx, jy in _sample_cells(rng_np, steep.astype(float), n * 3):
            if p.counts['SteepScree'] >= n:
                break
            x, y = world(r, c, jx, jy)
            p.put(rock('rocks_small', r, c), x, y, 'SteepScree', gap=70, allow=steep, max_slope=.95)
    if t.water_level is not None and lists['rocks_small']:
        banks = (t.water_dist < 30) & (t.water_dist > 0) & (t.slope > .12) & ~hard
        for r, c, jx, jy in _sample_cells(rng_np, banks.astype(float), 90):
            if p.counts['BankStones'] >= 30:
                break
            x, y = world(r, c, jx, jy)
            p.put(rock('rocks_small', r, c), x, y, 'BankStones', gap=130, allow=banks, max_slope=.9)

    # Habitat kits: what each habitat holds on the official and community maps (biomes.habitat_kits - ducks
    # and bank rocks on a shore, rock clusters at a cliff's foot, deer and wolves in the woods, livestock and
    # carts at a wood's edge, spruces and snowy rocks in the north, rock clumps and molten rock in Mordor),
    # at KIT_SHARE of their density there, on top of the rest. Owner 2026-11-30: "I want this to apply to
    # every habitat"; learnt from the maps, reviewed by hand (local/scratch/pool/habitat_kit_review.json).
    from companion.biomes.habitat_kits import KITS
    clim = habitat.climate(eco)
    arid = any(tp == 'TreeAcacia' for tp, _ in lists['margin_trees']) if 'margin_trees' in lists else False
    animals = 0
    open_cliff = (t.corridor_dist > CORRIDOR_HALF) & (t.start_dist > YARD_SOLID)
    for name, where in habitat.masks(t, forest).items():
        kit = KITS.get(f'{clim}/{name}')
        km2 = float(where.sum()) * 100.0 / 1e6
        if not kit or km2 < .05:
            continue
        weight = where.astype(float)
        for template, per_km2, role in kit:
            if role == 'tree' and arid and 'Dead' not in template and template != 'TreeLog':
                continue              # no spruces in the desert (the temperate kits' trees: visual survey, 2026-12-24)
            if name in OPEN_HABITATS and role in ('rock', 'solid'):
                continue              # open fields stay clean, as on the real maps; rocks gather at cliffs and shores
            share = KIT_SHARE * (.5 if name in OPEN_HABITATS else 1.0)
            if role == 'rock' and name in ('cliff', 'cliff_foot'):
                share *= .5        # the grown land has more cliffs: rocks 2-3x the designed maps' (decor_compare.py)
            if template.startswith(REMAINS):
                # Bones only where a story calls for them - battlefields, lairs, dark lands - never as filler (owner
                # 2026-12-02); the kits, mined from the maps, scattered them over Gondor's and Lorien's meadows too
                # (story check 2026-12-09: 9-34 a map). Out on the plains by how dark the land is (scenes.darkness).
                share *= dark
            n = min(KIT_MOST, int(per_km2 * km2 * share + rng.random()))
            if role == 'animal':
                # Animals bring a place to life even where its habitat is small (forests are 2-4% of most maps,
                # too little for one deer at the official density): a few by chance wherever the habitat is.
                if km2 >= .15:
                    n = max(n, rng.choice((0, 1, 1, 2)))
                n = min(n, 3, ANIMAL_CAP - animals)
            placed = 0
            for r, c, jx, jy in _sample_cells(rng_np, weight, n * 6 + 6):
                if placed >= n:
                    break
                x, y = world(r, c, jx, jy)
                group = rng.randint(2, 4) if role == 'rock' else rng.randint(1, 3) if role == 'animal' else 1
                for g in range(group):
                    gx, gy = (x, y) if g == 0 else (x + rng.gauss(0, 40), y + rng.gauss(0, 40))
                    if role == 'rock' and g > 0:
                        # a group of rocks of mixed models (72% of rocks stood beside their twin - twins.py)
                        others = [tp for tp, _, rl in kit if rl == 'rock' and tp != template] or                                  [tp for tp, _ in lists['rocks_large'] if tp != template]
                        if others:
                            template_g = rng.choice(others)
                        else:
                            template_g = template
                    else:
                        template_g = template
                    solid = role in ('rock', 'tree', 'solid')
                    ok = p.put(_ambience.member(rng, template) if role == 'animal' else template_g, gx, gy, f'Habitat_{name}', gap=KIT_GAP[role], solid=solid,
                               allow=(where & open_cliff) if name == 'cliff' else None,
                               max_slope=.95 if name == 'cliff' else .75)
                    if ok and g == 0:
                        placed += 1
                    if ok and role == 'animal':
                        animals += 1

    # Remains at creep lairs, animals in the open ------------------------------------------------
    for lx, ly in lairs:
        for _ in range(rng.randint(2, 4)):     # (remains: a few, not a boneyard - owner: life with a story)
            a, d = rng.random() * math.tau, rng.uniform(90, 190)
            if lists['remains']:
                p.put(_weighted(rng, lists['remains']), lx + d * math.cos(a), ly + d * math.sin(a), 'LairRemains',
                      gap=40, solid=False, allow=~(t.water if t.water is not None else np.zeros(t.z.shape, bool)))
    if lists['critters']:
        # Small herds and pairs in the open and at woodland edges, well away from bases.
        wild = (~hard) & (t.start_dist > 1300) & (forest < .6) & (t.slope < .35)
        herds = int(np.clip(5 * area_factor, 4, 14))
        spots = []
        for r, c, jx, jy in _sample_cells(rng_np, wild.astype(float), herds * 20):
            if len(spots) >= herds:
                break
            x, y = world(r, c, jx, jy)
            if any(math.hypot(x - a, y - b) < 700 for a, b in spots):
                continue
            animal = _weighted(rng, lists['critters'])
            if animal.startswith(WATER_BIRDS) and (t.water_dist is None or t.water_dist[int(r), int(c)] > WATER_BIRD_REACH):
                continue            # ducks by the water, not up on a dry moor (story check 2026-12-09: 2.5 km from any)
            added = 0
            for _ in range(rng.randint(1, 4)):
                a, d = rng.random() * math.tau, abs(rng.gauss(0, 35))
                added += p.put(_ambience.member(rng, animal), x + d * math.cos(a), y + d * math.sin(a), 'Wildlife', gap=14, solid=False)
            if added:
                spots.append((x, y))

    result = dict(p.counts)
    result['tree_buffer'] = p.kinds['tree']
    result['shrub_buffer'] = p.kinds['shrub']
    return result
