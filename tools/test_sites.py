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
    print(f'{4 - failed}/4 site count tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
