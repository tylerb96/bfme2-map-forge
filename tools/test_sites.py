"""Typed capturable-site counts (capturable_sites.resolve_counts): what the player types is honoured as
far as the map maximum allows, never refused (constitution IV; the 1,000-map stress run of 2026-11-29
found 3 of each of four kinds failing the whole map)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))
from companion.generation import capturable_sites as cs  # noqa: E402


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
    got = cs.resolve_counts({'Outpost': 3, 'Inn': 3, 'SignalFire': 3, 'ShipWright': 3}, 4, 500, 500, seed=1)
    check('12 typed sites: 10 placed, 2 trimmed', sum(got.values()) == cs.MAX_TOTAL_SITES
          and cs.resolve_counts.trimmed == 2)
    got = cs.resolve_counts({'Outpost': 8, 'Inn': 4}, 4, 500, 500, seed=1)
    check('the kind asked for most gives way first', got['Outpost'] == 6 and got['Inn'] == 4)
    got = cs.resolve_counts({'Outpost': 2}, 4, 500, 500, seed=1)
    check('within the maximum: as typed, nothing trimmed', got['Outpost'] == 2 and cs.resolve_counts.trimmed == 0)
    try:
        cs.resolve_counts({'Outpost': -1}, 4, 500, 500, seed=1)
        check('a negative count is refused', False)
    except ValueError:
        check('a negative count is refused', True)
    # An army's way, as the game counts it: a wall across the land, with a gap `gap` cells wide or none.
    import types
    import numpy as np
    from companion.generation import texturing
    from companion.generation.fastflood import flood

    def joined(gap, border=6):
        slope = np.zeros((60, 60))
        slope[29:31, border:60 - border] = 2.0          # right across the map, but not through the border round it
        slope[29:31, 30:30 + gap] = 0
        t = types.SimpleNamespace(slope=slope, deep=np.zeros((60, 60), bool), border=border)
        return bool(flood(texturing.army_ground(t), [(10, 30)])[50, 30])
    check('no way round the end of a wall through the border', not joined(0))
    check('no way through a gap one or two cells wide (the game shuts the cells beside a cliff)', not joined(1) and not joined(2))
    check('a way through a gap five cells wide', joined(5))
    print(f'{7 - failed}/7 site count and reach tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
