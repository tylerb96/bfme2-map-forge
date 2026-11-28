"""biomes/geography.py: known places on the board read as what they are (the
Harad sands are desert, Dol Amroth is on the sea, Caradhras is in high
mountains...), so an edit to geography.yaml can't silently move the world."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))

from companion.biomes import geography as g  # noqa: E402

# (place, board point, what must hold)
PROBES = [
    ('Edoras plains', (.565, .37), lambda a: a['ocean_dist'] > .1 and a['mountain_high_dist'] < .06
     and a['share']['desert'] == 0 and a['range'] == 'white_mountains'),
    ('Dol Amroth coast', (.50, .20), lambda a: a['ocean_dist'] < .015 and a['share']['ocean'] > .2
     and a['coast_bearing'] is not None),
    ('Caradhras', (.515, .55), lambda a: a['mountain_high_dist'] == 0 and a['share']['mountain_high'] > .4),
    ('Harad sands', (.85, .06), lambda a: a['share']['desert'] > .9 and a['ocean_dist'] > .1),
    ('Sea of Rhun shore', (.88, .53), lambda a: a['inland_sea_dist'] < .015 and a['share']['inland_water'] > .1),
    ('the Shire', (.325, .615), lambda a: a['share']['desert'] == 0 and a['share']['ocean'] == 0
     and a['mountain_high_dist'] > .1),
    ('Gorgoroth', (.83, .30), lambda a: a['share']['volcanic'] > .8),
    ('Mirkwood', (.655, .62), lambda a: a['share']['forest'] > .9),
    ('Gulf of Lune', (.25, .83), lambda a: a['ocean_dist'] == 0),
    ('Anduin at the Undeeps', (.61, .49), lambda a: a['river_dist'] < .01 and a['river'] == 'anduin'),
]


def main():
    bad = 0
    for name, pt, ok in PROBES:
        a = g.at(pt)
        good = bool(ok(a))
        bad += not good
        if not good:
            print(f'FAIL {name} {pt}: ' + ', '.join(f'{k}={v}' for k, v in a.items()))
    print(f'geography: {len(PROBES) - bad}/{len(PROBES)} places read right')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
