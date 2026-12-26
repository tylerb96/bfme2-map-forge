"""What stands round a statue somebody raised (from the visual survey, 2026-12-24: a small statue with a few column stubs
or a row of urns beside it, alone in a field, was the commonest weak spot of all). Whole settings - a stepped ring, a
half circle of wall, a walled court, the old kings standing round, barrow stones, a planted grove, an arch and the way
in from it, a pillar at each corner - in the stone of the land.

A setting returns pieces as ruins.py's designs do, about the statue at (0, 0), which faces +x; `reach` is the room the
statue itself needs. The statue stands first, by its caller (features.build, features.landmark)."""
import math

import numpy as np

from companion.generation.ruins import _along

TAU = math.tau
STEP_R = 226.0          # the Weathertop steps are a sixth of a ring: from its middle to the piece's own (the model's shape)

STONES = {
    # land -> (standing columns, lengths of wall, an arch, small kings)
    # (not OsgiliathPillar02: a stub lying at a slant. Nor WeathertopRuin02 for an arch: a stone table on legs)
    'south': (['OsgiliathRuin12', 'OsgiliathRuin21'], ['OsgiliathRuin05', 'OsgiliathRuin16', 'OsgiliathRuin20', 'OsgiliathRuin24'],
              ['OsgiliathRuin08'], ['Statue01', 'Statue02', 'Statue03']),
    'elven': (['TombColumn01', 'TombColumn04', 'TombColumn03'], ['HarlindonRuin09', 'HarlindonRuin10', 'HarlindonRuin11', 'HarlindonRuin12'],
              ['WeathertopRuin03'], ['LothlorienStatue01', 'LothlorienStatue02']),
    'watch': (['WeathertopColumn01', 'WeathertopColumn02'], ['GondorAmonHenW1', 'GondorAmonHenW3', 'GondorAmonHenW4', 'GondorAmonHenW5'],
              ['WeathertopRuin03'], ['WeathertopStatue01', 'WeathertopStatue01', 'WeathertopStatue02']),
}
LAND_STONE = {'gondor': 'south', 'dale': 'south', 'harad': 'south', 'rhun': 'south', 'isengard': 'watch', 'mordor': 'watch',
              'lothlorien': 'elven', 'mirkwood': 'elven', 'fangorn': 'elven', 'shire': 'elven', 'rivendell': 'elven'}


def _spread(rng, names, n):
    """`n` picks of `names`, each a list of its own, as unlike as they go round."""
    pool = []
    while len(pool) < n:
        pool += rng.sample(names, len(names))
    return [[q] for q in pool[:n]]


def stepped_ring(rng, stone, reach):
    """Low steps in a ring about it, a break or two in them, columns outside."""
    s = max(.62, (reach + 34) / 190)
    gone = rng.sample((1, 2, 3, 4), rng.randint(0, 2))
    out = [(['WeathertopStair'], STEP_R * s * math.cos(k * TAU / 6), STEP_R * s * math.sin(k * TAU / 6), k * TAU / 6 + math.pi, s)
           for k in range(1, 6) if k not in gone]
    r = 275 * s + 26
    return out + [(names, r * math.cos((k + .5) * TAU / 6), r * math.sin((k + .5) * TAU / 6), k * TAU / 6, 1.0)
                  for k, names in enumerate(_spread(rng, stone[0], 6)) if rng.random() < .8]


def half_circle(rng, stone, reach):
    """A half circle of wall behind it, open to whoever comes, an urn at each side of its feet."""
    r = reach + 62
    n = max(3, round(math.pi * r / 92))
    out = [(names, r * math.cos(a), r * math.sin(a), _along(a + math.pi / 2), 1.0)
           for names, a in ((q, math.pi / 2 + (k + .5) * math.pi / n) for k, q in enumerate(_spread(rng, stone[1], n)))]
    return out + [(['Urn01', 'Urn02'], reach * .45 + 14, q * (reach * .5 + 12), 0, 1.7) for q in (-1, 1)]


def walled_court(rng, stone, reach):
    """A court of three walls with columns at its open side."""
    r, out = reach + 46, []
    walls = _spread(rng, stone[1], 6)
    for q in (-1, 1):
        out += [(walls.pop(), q * r * .45 - 18, side * r, _along(0), 1.0) for side in (-1, 1)]
        out.append((walls.pop(), -r - 20, q * r * .48, _along(math.pi / 2), 1.0))
    return out + [(names, r + 26, q * r * .8, 0, 1.0) for q, names in zip((-1, 1), _spread(rng, stone[0], 2))]


def old_kings(rng, stone, reach):
    """The kings before him, in an arc, turned to him; one is down."""
    n, r = rng.choice((4, 5)), reach + 66
    fell = rng.randrange(n)
    out = []
    for k in range(n):
        a = math.pi + (k - (n - 1) / 2) * 2.5 / (n - 1)
        if k == fell:
            out.append((['WeathertopStatue03'], r * math.cos(a), r * math.sin(a), rng.random() * TAU, 1.2))
        else:
            out.append((stone[3], r * math.cos(a), r * math.sin(a), a + math.pi, .85 if 'Statue01' in stone[3] else 1.25))
    return out


def barrow_stones(rng, stone, reach):
    """Those who fell with him lie before him in rows under stone tables."""
    rows, r = rng.choice((2, 3)), reach + 46
    return [(['PMTomb01'], r + 62 * i, q * 40, math.pi / 2 + rng.uniform(-.08, .08), rng.uniform(.62, .74))
            for i in range(rows) for q in (-1, 1) if (i, q) != (rows - 1, 1) or rng.random() < .6] + \
        [(names, -r * .5, q * (reach + 30), 0, 1.0) for q, names in zip((-1, 1), _spread(rng, stone[0], 2))]


def grove(rng, stone, reach, trees=()):
    """A ring of trees planted for him long ago, standing open at the front."""
    n, r = rng.randint(6, 8), reach + 92
    return [(list(trees) or stone[0], (r + rng.uniform(-9, 9)) * math.cos(a), (r + rng.uniform(-9, 9)) * math.sin(a), rng.random() * TAU,
             rng.uniform(.75, .95) if trees else 1.0) for a in ((k + .5) * TAU / n for k in range(n)) if abs(math.remainder(a, TAU)) > .5] + \
        [(['Urn01', 'Urn02'], reach * .45 + 14, q * (reach * .5 + 12), 0, 1.7) for q in (-1, 1)]


def arch_and_way(rng, stone, reach):
    """An arch, and columns from it up to him."""
    rows = rng.choice((2, 2, 3))
    far, out = reach + 40 + 66 * rows, []
    out.append((stone[2], far, 0, _along(math.pi / 2), 1.7 if stone[2] == ['OsgiliathRuin08'] else 1.2))
    for i in range(rows):
        out += [(names, reach + 6 + 66 * i, q * max(50, reach * .62), 0, 1.0) for q, names in zip((-1, 1), _spread(rng, stone[0], 2))]
    return out


def four_corners(rng, stone, reach):
    """A tall broken arch at each corner of a square behind him, a shrine with a bowl for fire at each before, one of
    the four gone."""
    r, gone = reach + 40, rng.randrange(5)
    return [(['WeathertopRuin01'] if sx > 0 else ['WeathertopRuin03'], r * sx, r * sy, math.atan2(sy, sx) + math.pi, 1.0)
            for k, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1))) if k != gone] + \
        [(['Urn01', 'Urn02'], reach * .45 + 14, q * (reach * .5 + 12), 0, 1.7) for q in (-1, 1)]


def fire_shrines(rng, stone, reach):
    """Three shrines with bowls for fire, all looking in at him, and a pair of columns where one comes in between."""
    r = reach + 74
    out = [(['WeathertopRuin01'], r * math.cos(a), r * math.sin(a), a + math.pi, 1.1) for a in (TAU / 4, TAU / 2, -TAU / 4)]
    return out + [(names, r * .92, q * 58, 0, 1.15) for q, names in zip((-1, 1), _spread(rng, stone[0], 2))]


SETTINGS = [(stepped_ring, 1.1), (half_circle, 1.0), (walled_court, .8), (old_kings, .8), (barrow_stones, .8), (grove, 1.0),
            (arch_and_way, .9), (four_corners, .6), (fire_shrines, .8)]


BARE = ('mordor',)      # lands where nobody raised such things: the enemy's servants set out their own (DARK)


def skull_ring(rng, stone, reach):
    """Heads on poles all round it, torches between, a way in."""
    n, r = rng.randint(8, 10), reach + rng.uniform(45, 65)
    return [((['PolesSkull01', 'PolesSkull02', 'PolesSkull03'] if k % 2 else ['GenericTorch2']), r * math.cos(k * TAU / n), r * math.sin(k * TAU / n),
             rng.uniform(-.4, .4), 1.25 if k % 2 else 1.0) for k in range(1, n)] + \
        [(['Skeleton', 'Bones04'], rng.uniform(35, 60) * s, rng.uniform(45, 70) * q, rng.random() * TAU, 1.0) for s, q in ((1, 1), (-1, -1))]


def black_crown(rng, stone, reach):
    """A crown of black stones about it, broken on one side."""
    n, r = rng.randint(8, 10), reach + rng.uniform(60, 85)
    return [(['MordorRockClump13', 'MordorRockClump12'], r * math.cos(a), r * math.sin(a), a + rng.uniform(-.4, .4), rng.uniform(.9, 1.4))
            for a in (k * TAU / n for k in range(1, n))] + [(['GenericTorch2'], r, q * 45, 0, 1.0) for q in (-1, 1)]


def gallows_way(rng, stone, reach):
    """Cages and stakes in two rows up to it, a standard at the end of each."""
    out = []
    for k in range(3):
        for s in (-1, 1):
            out.append(((['DeathCage', 'DeathCage02'] if (k + (s > 0)) % 2 else ['SpikeTripod']), reach + 20 + 62 * k, s * 62, rng.uniform(-.3, .3), 1.0))
    return out + [(['MordorBanner'], reach + 200, s * 62, math.pi, 1.0) for s in (-1, 1)] + [(['GenericTorch2'], -30, s * (reach + 25), 0, 1.0) for s in (-1, 1)]


DARK = [(skull_ring, 1.0), (black_crown, 1.0), (gallows_way, .9)]


def reach_of(piece, scale=None):
    """The room a statue or tower needs of its setting."""
    from companion.biomes.asset_rules import FOOTPRINT
    return max(50.0, max(abs(v) for v in FOOTPRINT.get(piece, (-30, -30, 30, 30, 0))[:4]) * (scale or 1.0) + 26)


def plan(t, blocked, rng, x, y, region, piece, scale=None, used=(), faces=8):
    """A setting for the statue `piece` at (x, y) that this ground has room for: (its name, its pieces, the way it all
    faces), or None. Each kind is tried, the likelier first, facing several ways (most sites had water, a wood or a bank
    on one side: set out without looking, half of a ring was left standing)."""
    from companion.biomes.ecology import ECOLOGIES
    eco = ECOLOGIES.get(region)
    wood = [rng.choice(rng.choice(eco.canopy))] if eco is not None and eco.canopy else []
    shut = lambda px, py: (lambda c: blocked[c] or t.water[c] or t.slope[c] > .45)(t.cell(px, py))    # noqa: E731
    ex, ey = t.extent
    tried = list(used) + (['barrow_stones'] if 'Fountain' in piece else [])      # (nobody is buried round a town's well)
    for _ in SETTINGS:
        name, pieces = setting(rng, region, reach_of(piece, scale), wood, tried)
        if name in tried:
            break
        tried.append(name)
        best = None
        for _ in range(faces):
            face = rng.random() * TAU
            ca, sa = math.cos(face), math.sin(face)
            at = [(x + px * ca - py * sa, y + px * sa + py * ca) for _, px, py, *_ in pieces]
            lost = sum(not (90 < px < ex - 90 and 90 < py < ey - 90) or shut(px, py) for px, py in at)
            if best is None or lost < best[0]:
                best = (lost, face)
            if not lost:
                break
        if best[0] <= len(pieces) * .13:
            return name, pieces, best[1]
    return None


def raise_(b, rng, planned, x, y, layer='Monument'):
    """Stand a planned setting round the statue already at (x, y)."""
    from companion.biomes.ecology import _installed
    from companion.generation import ruins
    _, pieces, face = planned
    return ruins.raise_(b, rng, lambda _: pieces, x, y, face, _installed, layer=layer, main=False)


def ground(t, rng, x, y):
    """Level the place, on a low knoll as often as not (seen from further off; only where nothing steep or wet is near)."""
    (rs, cs), d = t.window(x, y, 330)
    near = d < 330
    high = rng.uniform(9, 24)
    calm = not t.water[rs, cs][near].any() and t.slope[rs, cs][near].max(initial=0.0) < .45
    target = float(np.median(t.z[rs, cs][d < 100])) + high if calm and rng.random() < .6 else None
    t.flatten_pad(x, y, 180, 310, target=target)
    t.regrade()


def setting(rng, region, reach, trees=(), used=()):
    """(its name, its pieces) for a statue in this land; not one of `used` while there are others."""
    kinds = DARK if region in BARE else SETTINGS
    pool = [(f, w) for f, w in kinds if f.__name__ not in used] or kinds
    f = rng.choices([f for f, _ in pool], weights=[w for _, w in pool])[0]
    stone = STONES[LAND_STONE.get(region) or rng.choice(('south', 'watch', 'elven'))]
    return f.__name__, f(rng, stone, reach, trees) if f is grove else f(rng, stone, reach)
