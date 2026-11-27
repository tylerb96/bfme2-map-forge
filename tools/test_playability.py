"""The playability tool's measures on drawn grids whose answers are known, so
a change to tools/playability.py can't silently start counting wrong (the
roadmap's gates rest on these numbers)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import playability as P  # noqa: E402


def grid(walls, h=40, w=60):
    g = np.ones((h, w), bool)
    for (r0, r1, c0, c1) in walls:
        g[r0:r1, c0:c1] = False
    return g


def lanes(g, a=(20, 5), b=(20, 54)):
    near = lambda s: [(r, c) for r in range(s[0] - 2, s[0] + 3) for c in range(s[1] - 2, s[1] + 3) if g[r, c]]
    flow, cut, open_ = P._min_cut(g, near(a), near(b), cap=45)
    gaps = P._components(cut, gap=3)
    return flow, sum(1 for grp in gaps if len(grp) * P.FLOW >= P.LANE_MIN), open_


def main():
    failed = 0
    # A wall across the middle with one 4-cell gap: one lane, 4 cells of frontage.
    one = grid([(0, 18, 29, 31), (22, 40, 29, 31)])
    # Two gaps of 4 cells, far apart (a 16-cell wall between them): two lanes, 8 cells.
    two = grid([(0, 4, 29, 31), (8, 24, 29, 31), (28, 40, 29, 31)])
    # The same two gaps split only by a 2-cell boulder: one lane (armies flow round it).
    boulder = grid([(0, 16, 29, 31), (20, 22, 29, 31), (26, 40, 29, 31)])
    # No wall: open ground (the cut stops at its cap).
    open_ = grid([])
    # A sealed wall: no way through.
    sealed = grid([(0, 40, 29, 31)])
    cases = [('one gap', one, (4, 1, False)), ('two gaps', two, (8, 2, False)),
             ('boulder in one gap', boulder, (8, 1, False)), ('sealed', sealed, (0, 0, False))]
    for name, g, want in cases:
        got = lanes(g)
        ok = got == want
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: flow, lanes, open = {got} (want {want})")
    got = lanes(open_)
    ok = got[2] is True and got[1] == 0
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} open ground: open (the narrowest cut hugs a base or reaches its cap) ({got})")
    # Team ids: consecutive blocks.
    ok = P.team_ids(5, [3, 2]) == [0, 0, 0, 1, 1] and P.team_ids(3, None) == [0, 1, 2]
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} team ids")
    print(f'{6 - failed}/6 playability measure tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
