"""What each region's country is like: the odds of its land against the sea and of its waters, its own for every region
(owner 2026-12-25: "Geography type should be tied to probabilities unique to each region and then the geography slider
setting"). Before, every land kind was about as likely anywhere, and 74% of Rohan's maps had a sea.

The Geography dial says how far they count:
    0    not at all: every kind as likely as in any other place
    50   (the default) the region's own odds, as written here
    100  stronger still in whatever sets the region apart from the others
and geo_odds leans them, by the same dial, toward what lies round the very spot (the shore of a sea, a river's bank).
A spot between regions gets their mix, by how much of each it is.

Percent, each row about 100. Nothing is 0: an odd map now and then is part of the fun. Landforms (hills, canyons, dunes) have their
regions' odds in landforms.REGION_BIAS and REGION_ADD; `leaned` puts them on the same dial."""

LAND = {        # continent, coast, bay, isthmus, island_realm, inland_sea, island_chain
    'mordor': (74, 3, 2, 3, 3, 13, 2),             # the Sea of Nurnen, and no other
    'shire': (63, 9, 8, 4, 5, 8, 3),               # the gulf of Lune a day's ride west
    'gondor': (40, 22, 14, 9, 7, 3, 5),            # Belfalas, the mouths of Anduin
    'rohan': (84, 3, 2, 3, 2, 4, 2),               # the open plains
    'mirkwood': (79, 3, 3, 3, 2, 8, 2),
    'moria': (82, 3, 3, 2, 2, 7, 1),               # the Mirrormere
    'lothlorien': (77, 3, 3, 6, 3, 6, 2),          # the Naith, between two rivers
    'fangorn': (84, 3, 2, 3, 2, 5, 1),
    'isengard': (82, 3, 3, 3, 2, 6, 1),
    'harad': (54, 18, 10, 7, 4, 3, 4),             # the long coast south of Umbar
    'rhun': (47, 12, 7, 4, 4, 22, 4),              # the inland sea
    'fornost': (62, 8, 7, 4, 4, 12, 3),            # Lake Evendim, and Forlindon over the hills
    'erebor': (75, 4, 3, 3, 2, 12, 1),
    'dale': (62, 7, 5, 4, 3, 17, 2),               # the Long Lake
    'ettenmoors': (81, 3, 3, 3, 2, 7, 1),
    'neutral': (52, 12, 9, 7, 7, 7, 6),            # the wilds between, which are anything
}
LAND_KINDS = ('continent', 'coast', 'bay', 'isthmus', 'island_realm', 'inland_sea', 'island_chain')

WATER = {       # the usual rivers and ponds, a braided river, pools, marsh, a great lake
    'mordor': (64, 7, 14, 5, 10),
    'shire': (46, 9, 21, 10, 14),
    'gondor': (43, 26, 9, 10, 12),
    'rohan': (47, 31, 10, 7, 5),
    'mirkwood': (38, 11, 16, 23, 12),
    'moria': (52, 17, 8, 4, 19),
    'lothlorien': (37, 24, 20, 6, 13),
    'fangorn': (47, 20, 19, 10, 4),
    'isengard': (52, 22, 7, 6, 13),
    'harad': (58, 8, 25, 2, 7),
    'rhun': (40, 16, 9, 9, 26),
    'fornost': (37, 8, 16, 25, 14),
    'erebor': (52, 16, 8, 4, 20),
    'dale': (37, 18, 10, 11, 24),
    'ettenmoors': (46, 21, 14, 15, 4),
    'neutral': (44, 17, 13, 14, 12),
}
WATER_KINDS = ('auto', 'braided', 'pools', 'marsh', 'lake')
STRONGER = .7        # how hard the dial's upper half pushes what sets a region apart (an exponent)


def leaned(even, own, dial, usual=None):
    """Odds between `even` (what any place has, at dial 0) and a region's `own` (at 50), {kind: weight}, by the dial; past
    50 what the region has more of than is `usual` (over all regions; else `even`) grows. They sum to 1."""
    d = max(0.0, min(100.0, float(dial))) / 50.0
    share = lambda w: {k: max(w.get(k, 0.0) / (sum(w.values()) or 1.0), 1e-6) for k in even}                # noqa: E731
    a, b, c = share(even), share(own), share(usual or even)
    out = {k: a[k] ** (1 - d) * b[k] ** d if d <= 1 else b[k] * (b[k] / c[k]) ** (STRONGER * (d - 1)) for k in even}
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}


def own(table, kinds, weights):
    """The odds of a spot: its regions' rows, by how much of each it is."""
    rows = [(table.get(r, table['neutral']), w) for r, w in weights.items() if w > 0] or [(table['neutral'], 1.0)]
    total = sum(w for _, w in rows)
    return {k: sum(row[i] / sum(row) * w for row, w in rows) / total for i, k in enumerate(kinds)}


def land(even, weights, dial):
    return leaned(even, own(LAND, LAND_KINDS, weights), dial, own(LAND, LAND_KINDS, dict.fromkeys(LAND, 1.0)))


def water(weights, dial):
    return leaned({k: 1.0 for k in WATER_KINDS}, own(WATER, WATER_KINDS, weights), dial,
                  own(WATER, WATER_KINDS, dict.fromkeys(WATER, 1.0)))
