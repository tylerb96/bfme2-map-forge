"""Road merging (terrain.merge_parallel) on drawn lines whose answer is known: routes that run side
by side share one road (owner 2026-11-29: "I don't like when multiple paths run next to each other
instead of joining up"), and a mirrored route's turned copies never merge with each other; and stone
bridges (features.surface_bridges): likelier in settled land, on dry banks across a ford, never at sea;
seated as official walk-on-top bridges with level banks and deep water under the span (underground.seat_bridges)."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))
from companion.generation import terrain  # noqa: E402


def lengths(lines):
    return sum(sum(math.dist(a, b) for a, b in zip(ln, ln[1:])) for _, ln in lines)


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
    long_ = [(x, 0.0) for x in range(0, 3001, 100)]
    beside = [(x, 120.0) for x in range(500, 2001, 100)]            # 120 off the long one, shorter
    out = terrain.merge_parallel([long_, beside])
    check('a shorter road running beside a longer one joins it (nothing drawn beside it)',
          lengths(out) < lengths([(0, long_)]) + 200)
    part = [(x, 0.0) for x in range(0, 1001, 100)] + [(1000.0 + k * 100, k * 100.0) for k in range(1, 11)]
    out = terrain.merge_parallel([long_, part])
    own = [ln for g, ln in out if g == 1]
    check('a road that runs beside and then parts keeps only its own course, joined to the road (a Y)',
          own and all(min(math.dist(p, q) for q in long_) > 150 for p in own[0][1:]) and
          abs(own[0][0][1]) < 1.0 and 0 <= own[0][0][0] <= 3000)          # (on the long road, which runs along y = 0)
    over = [(x, x - 1500.0) for x in range(700, 2301, 100)]         # crosses the long one at 1500
    own = [ln for g, ln in terrain.merge_parallel([long_, over]) if g == 1]
    check('a road that crosses another meets it at one point, near where they cross (no side step)',
          len(own) == 2 and math.dist(own[0][-1], own[1][0]) < 1.0 and abs(own[0][-1][0] - 1500) < 60)
    far = [(x, 900.0) for x in range(0, 2001, 100)]
    out = terrain.merge_parallel([long_, far])
    check('roads far apart both stay whole', abs(lengths(out) - lengths([(0, long_), (1, far)])) < 50)
    turned = [(3000.0 - 40 - y, x) for x, y in long_]                 # the same length, another way: a mirrored copy
    out = terrain.merge_parallel([long_, turned])
    check('equal-length lines that go their own ways (turned copies of one route) never merge', len(out) == 2 and
          abs(lengths(out) - 6000) < 50)
    # (two roads .6 apart in length wound round each other all the way between two bases: g3347, 2026-12-25)
    twin = [(x, 60.0 + 50 * math.sin(x / 150)) for x in range(0, 3001, 100)]
    straight = [(x, 0.0) for x in range(0, int(lengths([(0, twin)])) + 1, 10)]
    check('...but two that run side by side share one road, however alike in length',
          lengths(terrain.merge_parallel([straight, twin])) < 3400)
    # Bridges (features.surface_bridges) on a drawn map: one river, one road fording it.
    import numpy as np
    from companion.generation import features

    class Ford:
        def __init__(self, sea=False):
            n = 600                                           # 6,000 x 6,000 at 10 a cell
            self.water = np.zeros((n, n), bool)
            self.water[:, 288:312] = True                     # a river 240 wide down x = 3,000
            self.sea = self.water.copy() if sea else None
            self.start_dist = np.full((n, n), 1e6)
            self.rivers = [dict(line=[(3000.0, 0.0), (3000.0, 6000.0)], width=240)]
            self.corridors = [[(x, 3000.0) for x in range(500, 5501, 50)]]

        def cell(self, x, y):
            return min(max(round(y / 10), 0), 599), min(max(round(x / 10), 0), 599)

    def bridged(region, sea=False, n=300):
        return [features.surface_bridges(Ford(sea), {region: 1.0}, s, (3000.0, 3000.0), 2) for s in range(n)]
    gondor, wilds = bridged('gondor'), bridged('fangorn')
    rate_g, rate_w = sum(map(bool, gondor)) / len(gondor), sum(map(bool, wilds)) / len(wilds)
    check(f'bridges are likelier in settled land than the wilds (Gondor {rate_g:.0%}, Fangorn {rate_w:.0%})',
          rate_g > 3 * rate_w and .2 < rate_g < .8)
    t = Ford()
    ends = [e for b in gondor for e in b]
    check('a bridge stands on dry banks either side of the ford, square across it',
          ends and all(not t.water[t.cell(*a)] and not t.water[t.cell(*b)] and a[0] < 2880 < 3120 < b[0]
                       for a, b in ends))
    check('never over the sea', not any(bridged('gondor', sea=True, n=60)))
    # Seating (underground.seat_bridges): an official walk-on-top bridge (owner 2026-11-30: units stacked and
    # stuck on the old spanned bridges) centred on the gap, its ramps on level banks at one height, deep water
    # under the span and nothing walkable there.
    from companion.generation import underground
    n = 600
    yy, xx = np.indices((n, n))
    x, y = xx * 10.0, yy * 10.0
    z = np.where(xx < 300, 100.0, 103.0)                      # banks at 100 and 103
    river = (xx >= 288) & (xx < 312)
    z = np.where(river, 97.0, z)                              # a ford 2 deep under water at 99
    a, b = (2850.0, 3000.0), (3150.0, 3000.0)
    seated, deck, placed, _ = underground.seat_bridges(z, x, y, [(a, b)], river, ~river, 99 - 8.0, 0, below=False)
    ok = len(placed) == 1
    if ok:
        tpl, cx, cy, angle, sc, base, (r0, r1), _ = placed[0]
        kit = underground.BRIDGE_KITS[tpl]
        ends = [seated[int(round(e[1] / 10)), int(round(e[0] / 10))] for e in (r0, r1)]
        span = river & (np.abs(y - 3000) < kit['width'] * sc / 2)
        ok = (ends[0] == ends[1] == 103.0 and abs(base - (103.0 + kit['base'] * sc)) < 1e-6
              and seated[span].max() <= 103.0 - underground.BRIDGE_CLEAR and deck[300, 290:310].all()
              and abs(cx - 3000) < 15 and abs(cy - 3000) < 1e-6)
    check('a bridge object from the official maps: centred on the gap, ramps on banks levelled at one height, '
          'deep water under the span', ok)
    check('the ford beside the bridge still wades (only the width of the bridge is deepened)',
          (seated[river & (np.abs(y - 3000) > 200)] == 97.0).all())
    steep = np.where(xx < 300, 90.0, 103.0)
    hump = z.copy()
    hump[295:305, 296:304] = 103.0                            # land at bank height in the middle of the gap
    check('no bridge over uneven banks, or with land at bank height under its span',
          underground.check_bridges(steep, [(a, b)], river, 0) == ([], [(a, b)])
          and underground.seat_bridges(hump, x, y, [(a, b)], river & (hump < 99), ~river, 91.0, 0,
                                       below=False)[2] == [])
    # Drawn roads keep to ground an army can walk (owner 2026-12-23: a path ran through water too deep to ford).
    from types import SimpleNamespace
    from companion.generation import features

    def land(ford):
        n = 401
        z = np.zeros((n, n))
        water = np.zeros((n, n), bool)
        water[:, 190:211] = True                               # a river 200 wide down the middle
        deep = water.copy()
        if ford is not None:
            deep[ford - 12:ford + 13] = False                  # waded only here
        return SimpleNamespace(z=z, slope=z, water=water, deep=deep, rock=None, deck=None, border=0,
                               cell=lambda px, py: (min(n - 1, max(0, int(round(py / 10)))), min(n - 1, max(0, int(round(px / 10))))))
    road = [(x, 2000.0) for x in range(300, 3701, 50)]

    def drawn(ford, **kw):
        t = land(ford)
        walk = features._open_ground(t)
        out = features._walkable_roads(t, [road], walk, **kw)
        dry = all(walk[t.cell(*p)] for ln in out for p in terrain.resample(ln, 10.0))
        return out, dry
    near, dry1 = drawn(230)
    check('a road planned over deep water steps aside to the ford close by',
          len(near) == 1 and dry1 and math.dist(near[0][0], road[0]) < 60 and math.dist(near[0][-1], road[-1]) < 60)
    far_, dry2 = drawn(390)
    none, _ = drawn(None)
    pieces, dry3 = drawn(None, pieces=True)
    check('with no ford near it is not drawn, or only its dry parts',
          far_ == [] and none == [] and dry2 and dry3 and len(pieces) == 2)
    from companion.generation.features import _met_ends
    halves = [[(0, 0), (1000, 10)], [(2000, 0), (980, -10)]]
    check('two halves that meet end to end are one road', len(_met_ends(halves)) == 1)
    check('two roads that come in side by side stay two (no hairpin)',
          len(_met_ends([[(0, 0), (1000, 200)], [(0, 400), (1000, 230)]])) == 2)
    check('two roads that end where a third goes by stay as they are',
          len(_met_ends(halves + [[(1000, -900), (1000, 900)]])) == 3)
    print(f'{17 - failed}/17 road and bridge tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
