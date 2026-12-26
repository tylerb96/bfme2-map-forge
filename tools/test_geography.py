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
    # The dial's tilts (generation/geo_odds): none at 0; the right way at 100, within the clip.
    from companion.generation import geo_odds
    tilts = [
        ('no tilt at dial 0', geo_odds.provider((.50, .205), 0) is None),
        ('coast spot: coast maps likelier', (geo_odds.provider((.50, .205), 100)('land_kind', ['coast', 'continent'])
                                             or {}).get('coast', 1) > 3),
        ('desert spot: islands rarer', (geo_odds.provider((.85, .06), 100)('land_kind', ['island_realm']) or {})
         .get('island_realm', 1) < .2),
        ('Rhun shore: inland sea likelier', (geo_odds.provider((.885, .53), 85)('land_kind', ['inland_sea']) or {})
         .get('inland_sea', 1) > 2),
        ('every tilt within [1/20, 10]', all(geo_odds.RAW_MIN <= v <= geo_odds.RAW_MAX for pt in
                                             ((.50, .205), (.85, .06), (.885, .53), (.515, .55), (.3, .9))
                                             for v in (geo_odds.provider(pt, 100)('land_kind', list(geo_odds.SEA_KINDS)
                                                                                  + ['continent', 'inland_sea'])).values())),
    ]
    # Each region's own odds (generation/region_odds), as far as the dial brings them in - and only for what's left to Auto.
    import random
    from companion.generation import landforms, landmass, region_odds
    seas = lambda region, dial: 1 - region_odds.land(landmass.AUTO_WEIGHTS, {region: 1.0}, dial)['continent']      # noqa: E731
    regions = list(region_odds.LAND)
    rng = random.Random(4)
    tilts += [
        ('every region has land and water odds of its own', set(region_odds.LAND) == set(region_odds.WATER) and
         len(set(region_odds.LAND.values())) == len(regions) and len(set(region_odds.WATER.values())) == len(regions)),
        ('dial 0: Rohan as likely a sea as Gondor', abs(seas('rohan', 0) - seas('gondor', 0)) < 1e-9),
        ('dial 50: Rohan seldom has a sea, Gondor often', seas('rohan', 50) < .2 and seas('gondor', 50) > .5),
        ('the dial turns it up all the way', seas('rohan', 0) > seas('rohan', 25) > seas('rohan', 50) > seas('rohan', 100) > 0),
        ('and brings out what a region has that others lack', region_odds.land(landmass.AUTO_WEIGHTS, {'rhun': 1.0}, 100)['inland_sea']
         > 1.4 * region_odds.land(landmass.AUTO_WEIGHTS, {'rhun': 1.0}, 50)['inland_sea']),
        ('a land the player picked is made anywhere, whatever the dial', all(
            landmass.choose(kind, rng.randrange(1 << 30), players=4, teams=[2, 2], regions={r: 1.0}, dial=d) == kind
            for kind in landmass.KINDS for r in regions for d in (0, 50, 100))),
        ('and a landform', all(landforms.choose({r: 1.0}, .5, form, 7, dial=d) == form
                               for form in landforms.FORMS for r in regions for d in (0, 50, 100))),
    ]
    for name, good in tilts:
        bad += not good
        if not good:
            print(f'FAIL {name}')
    print(f'geography: {len(PROBES) + len(tilts) - bad}/{len(PROBES) + len(tilts)} places and tilts right')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
