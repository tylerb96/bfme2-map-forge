"""Map titles in the voice of the land they come from.

Each region speaks one of Middle-earth's tongues, and a title is built from
that tongue's real word-elements (Tolkien's Sindarin, Rohirric/Old English,
Khuzdul, Black Speech, Hobbit place-names) combined the way his own place
names are - "Amon Lanc", "Dol Guldur", "Harrowdale", "Kibil-nala" - so the
names sound like they belong on his maps without copying them. The blend
weights pick the tongue (a Gondor/Mordor border map may draw from either),
and a few patterns ("The Watch of Ost Galdir", "Dunharrow Fields") give the
titles variety. ASCII only (no circumflexes), since the game's map list and
file names are happiest that way.
"""
import random

# Region -> tongue (several regions share one).
TONGUE = {
    'gondor': 'sindarin', 'lothlorien': 'sindarin', 'fornost': 'sindarin', 'mirkwood': 'sindarin',
    'fangorn': 'sindarin', 'ettenmoors': 'sindarin', 'neutral': 'sindarin',
    'rohan': 'rohirric', 'dale': 'rohirric',
    'moria': 'khuzdul', 'erebor': 'khuzdul',
    'mordor': 'black', 'isengard': 'black',
    'shire': 'hobbit',
    'harad': 'southron', 'rhun': 'southron',
}

SINDARIN = dict(
    # Place-words that open a name: hill, tower, fortress, isle, vale, wood...
    heads=['Amon', 'Dol', 'Emyn', 'Ered', 'Nan', 'Tol', 'Cair', 'Minas', 'Barad', 'Caras', 'Annon', 'Talath',
           'Dor', 'Lond', 'Ost', 'Eryn', 'Taur', 'Aglar', 'Rath', 'Fen', 'Echad', 'Haudh', 'Methed', 'Tirith'],
    # Roots that make the second word: star, silver, shadow, moon, river...
    roots=['gil', 'celeb', 'mith', 'gwath', 'ithil', 'anor', 'galad', 'lin', 'duin', 'nen', 'mor', 'calen',
           'sarn', 'lond', 'loth', 'thand', 'ruin', 'gond', 'hith', 'faroth', 'nim', 'bel', 'dagor', 'aran',
           'carag', 'lhach', 'tinu', 'orod', 'rim', 'lim', 'thar', 'galdir', 'eluin'],
    ends=['ion', 'ath', 'dor', 'iant', 'ost', 'las', 'ros', 'nor', 'wen', 'ren', 'dil', 'or', 'en', 'ir', 'and',
          'uin', 'ith', 'aer'],
    nouns=['Watch', 'Crossing', 'Vale', 'Heights', 'Reach', 'March', 'Fords', 'Hollow', 'Gate', 'Hills',
           'Downs', 'Fields', 'Tower', 'Glade', 'Mere'],
    adjectives=['Silver', 'Fallen', 'Grey', 'Starlit', 'Forsaken', 'Hidden', 'Twilight', 'Elder', 'Lost',
                'Moonlit', 'Old', 'Shadowed'],
)
ROHIRRIC = dict(
    heads=['Harrow', 'Dun', 'Eo', 'Wold', 'Folde', 'Snow', 'Gram', 'Hel', 'Aldburg', 'Edor', 'Thengel', 'Fen',
           'Deor', 'Wid', 'Brego', 'Hama', 'Ald', 'Ent', 'Stan', 'Mund', 'Fram', 'Hild', 'Cyne', 'Wulf'],
    ends=['dale', 'mark', 'wold', 'burg', 'fell', 'stead', 'ford', 'helm', 'ham', 'mere', 'wick', 'hithe',
          'bourne', 'mund', 'garth', 'wash', 'combe', 'ridge'],
    nouns=['Fields', 'Hold', 'Fords', 'Downs', 'March', 'Steppe', 'Mead', 'Barrows', 'Gap', 'Watch', 'Pastures'],
    adjectives=['Windswept', 'Golden', 'High', 'Old', 'Green', 'Stony'],
)
KHUZDUL = dict(
    heads=['Khazad', 'Kibil', 'Zirak', 'Baraz', 'Gabil', 'Bundu', 'Azan', 'Felak', 'Tumun', 'Uzbad', 'Sharbhund',
           'Gundu', 'Mazar', 'Narag', 'Zigil', 'Kheled', 'Buzun', 'Abar'],
    ends=['dum', 'nala', 'zigil', 'zahar', 'bizar', 'gathol', 'nul', 'ul', 'abad', 'ur', 'gundul', 'kalab'],
    nouns=['Deeps', 'Halls', 'Delving', 'Mines', 'Gate', 'Hold', 'Stair', 'Forge', 'Chasm', 'Vaults', 'Bridge'],
    adjectives=['Deep', 'Iron', 'Forgotten', 'Echoing', 'Lightless', 'Hammered', 'Sunken', 'Ancient', 'Stone'],
)
BLACK = dict(
    heads=['Gor', 'Lug', 'Ghash', 'Durb', 'Nazg', 'Uruk', 'Krimp', 'Thrak', 'Gimb', 'Agh', 'Burz', 'Skai', 'Lugb',
           'Snaga', 'Ghul', 'Udun', 'Mor', 'Ugl'],
    ends=['burz', 'ghul', 'dush', 'gul', 'ash', 'ath', 'uk', 'ugh', 'bul', 'grat', 'oth', 'ar', 'hai', 'nak'],
    nouns=['Pits', 'Wastes', 'Gate', 'Forges', 'Fissure', 'Spires', 'Ashlands', 'Hold', 'Crater', 'Slagheaps',
           'Watch', 'Fangs'],
    adjectives=['Ashen', 'Black', 'Burning', 'Shadowed', 'Smoking', 'Bleak', 'Iron', 'Cursed', 'Blood-red', 'Dread'],
)
HOBBIT = dict(
    heads=['Bywater', 'Tuck', 'Brandy', 'Hobb', 'Bag', 'Over', 'Under', 'Frog', 'Long', 'Bree', 'Stock', 'Budge',
           'Wood', 'Green', 'Whit', 'Bramble', 'Mug', 'Pipe', 'Hay', 'Sack', 'Little', 'Nob'],
    ends=['bottom', 'bury', 'combe', 'hill', 'borough', 'well', 'field', 'ton', 'more', 'wich', 'hay', 'brook',
          'end', 'hole', 'stock', 'wood', 'by'],
    nouns=['Fields', 'Meadows', 'Farthing', 'Downs', 'Hollow', 'Lanes', 'Greens', 'Brook', 'Orchards', 'Market'],
    adjectives=['Green', 'Sleepy', 'Golden', 'Mossy', 'Merry', 'Quiet', 'Long', 'Sunny', 'Old', 'Little'],
)
SOUTHRON = dict(
    heads=['Umbar', 'Harn', 'Khand', 'Nurn', 'Sut', 'Rhun', 'Mumak', 'Haru', 'Kharab', 'Ruk', 'Zar', 'Amra',
           'Bel', 'Shar', 'Tarak', 'Ulfang', 'Orod', 'Var'],
    ends=['ad', 'en', 'ur', 'ash', 'akar', 'unduin', 'ar', 'zim', 'ith', 'oth', 'abar', 'esh', 'ul'],
    nouns=['Sands', 'Oasis', 'Steppe', 'Expanse', 'Dunes', 'Road', 'Frontier', 'Mesa', 'Waste', 'Gate', 'Bazaar'],
    adjectives=['Sun-scorched', 'Crimson', 'Far', 'Burning', 'Golden', 'Endless', 'Red', 'Wind-carved', 'Dusty'],
)
TONGUES = dict(sindarin=SINDARIN, rohirric=ROHIRRIC, khuzdul=KHUZDUL, black=BLACK, hobbit=HOBBIT, southron=SOUTHRON)

# More word-elements (owner 2026-12-01: names "really good ... and unique"): Tolkien's own elements where he gave
# them (Sindarin, Khuzdul, Black Speech), plain Old English and Shire place-words otherwise; never a character's
# name. The small tongues (Khuzdul, Black Speech, Southron) roughly doubled, so Moria, Mordor and Harad maps
# don't come round to the same names soon.
SINDARIN['heads'] += ['Pel', 'Sarn', 'Fennas', 'Bar', 'Calen', 'Lin', 'Glan', 'Mith', 'Nim', 'Orod', 'Harn', 'Iant']
SINDARIN['roots'] += ['naur', 'fuin', 'gwaew', 'rond', 'lith', 'hir', 'orn', 'alph', 'glin', 'mal', 'gaer', 'thoron',
                      'ech', 'lanc', 'thal', 'gwin', 'nost', 'ruth', 'lhaw', 'sereg', 'tir', 'ylf', 'band', 'iaur']
SINDARIN['ends'] += ['eth', 'ui', 'ad', 'ond', 'el', 'il', 'oth', 'ir']
SINDARIN['nouns'] += ['Shallows', 'Bluffs', 'Ward', 'Haven', 'Wold', 'Ring', 'Steps', 'Stair']
SINDARIN['adjectives'] += ['Pale', 'Silent', 'Wind-worn', 'Ancient', 'Bright', 'Fading', 'Sundered', 'Hallowed']
ROHIRRIC['heads'] += ['Ash', 'Elm', 'Oak', 'Thorn', 'Leof', 'Ead', 'Gar', 'Os', 'Sund', 'Hroth', 'Brun', 'Cald',
                      'Wester', 'Easter', 'Ceol', 'Beam', 'Hart', 'Eorl', 'Raed', 'Frea']
ROHIRRIC['ends'] += ['ley', 'worth', 'hurst', 'den', 'low', 'cote', 'field', 'thorpe', 'well', 'gate', 'stow', 'holt']
ROHIRRIC['nouns'] += ['Leas', 'Meads', 'Ridings', 'Folds', 'Heath', 'Crossing', 'Muster', 'Hills']
ROHIRRIC['adjectives'] += ['Wide', 'Wind-blown', 'Bright', 'Grey', 'Lonely', 'Broad', 'Free', 'Proud']
KHUZDUL['heads'] += ['Sigin', 'Tarag', 'Shathur', 'Zaram', 'Inbar', 'Gund', 'Mahal', 'Thark', 'Rukhs', 'Barak',
                     'Gamil', 'Dushin', 'Khaz', 'Ibun', 'Nar', 'Azgar', 'Kharum', 'Zabad']
KHUZDUL['ends'] += ['zaram', 'gund', 'tarag', 'inbar', 'shathur', 'dushin', 'rukhs', 'ziram', 'khaz', 'ibun',
                    'kalab', 'aya', 'mahal', 'bund']
KHUZDUL['nouns'] += ['Holdfast', 'Throne', 'Anvil', 'Pillars', 'Gallery', 'Shaft', 'Lode', 'Crossing']
KHUZDUL['adjectives'] += ['Golden', 'Hidden', 'Silent', 'Broken', 'Fallen', 'Iron-bound', 'Hollow', 'Mithril']
BLACK['heads'] += ['Olog', 'Bagronk', 'Sharku', 'Glob', 'Tark', 'Push', 'Golug', 'Grish', 'Shag', 'Muz', 'Gorb',
                   'Yag', 'Matum', 'Krak', 'Dug', 'Rad', 'Lat', 'Bur']
BLACK['ends'] += ['ronk', 'dug', 'ishi', 'olog', 'matum', 'krimp', 'nazg', 'ghash', 'skai', 'gimb', 'thrak', 'ob',
                  'ulk', 'ruk']
BLACK['nouns'] += ['Barrow-pits', 'Kennels', 'Gullet', 'Teeth', 'Scar', 'Furnace', 'Ditch', 'Cinders']
BLACK['adjectives'] += ['Scorched', 'Rotting', 'Grim', 'Howling', 'Broken', 'Foul', 'Red', 'Smouldering']
HOBBIT['heads'] += ['Haw', 'Hazel', 'Apple', 'Rush', 'Hedge', 'Chubb', 'Mill', 'Bree', 'Gam', 'Burr', 'Tun',
                    'Elder', 'Oat', 'Barley', 'Thistle']
HOBBIT['ends'] += ['dell', 'mead', 'acre', 'barrow', 'ditch', 'cross', 'gate', 'stone', 'green', 'ford', 'den']
HOBBIT['nouns'] += ['Lanes', 'Hedgerows', 'Commons', 'Mills', 'Dells', 'Copse', 'Fair']
HOBBIT['adjectives'] += ['Peaceful', 'Muddy', 'Windy', 'Cosy', 'Rolling', 'Busy', 'Lazy', 'Bright']
SOUTHRON['heads'] += ['Kar', 'Sar', 'Ama', 'Nar', 'Tir', 'Mer', 'Kesh', 'Ozar', 'Bara', 'Sefi', 'Ilu', 'Dar',
                      'Hasar', 'Qarn', 'Usur', 'Ferak', 'Dhal', 'Imra']
SOUTHRON['ends'] += ['im', 'ara', 'oz', 'ekh', 'uz', 'ira', 'at', 'andu', 'eth', 'ani', 'esh', 'umar', 'ad', 'ush']
SOUTHRON['nouns'] += ['Caravanserai', 'Wells', 'Palms', 'Salt Flats', 'Cliffs', 'Ridges', 'Plain', 'Crossing']
SOUTHRON['adjectives'] += ['Shimmering', 'Bleached', 'Scarlet', 'Parched', 'Gilded', 'Distant', 'Blazing', 'Amber']
for _t in TONGUES.values():
    for _k in ('heads', 'roots', 'ends', 'nouns', 'adjectives'):
        if _k in _t:
            _t[_k] = list(dict.fromkeys(_t[_k]))       # each once
MAX_LENGTH = 30


def _word(rng, t):
    """One invented proper name in tongue `t`."""
    if 'roots' in t:                                    # Sindarin: Head + root(+end) - "Dol Gwathren"
        second = rng.choice(t['roots'])
        if rng.random() < .65:
            end = rng.choice([e for e in t['ends'] if e[:2] != second[-2:] and e[0] != second[-1]] or t['ends'])
            second += end
        return f"{rng.choice(t['heads'])} {second.capitalize()}"
    head = rng.choice(t['heads'])
    end = rng.choice([e for e in t['ends'] if not (head[-1] in 'aeiouy' and e[0] in 'aeiouy') and head[-1] != e[0]]
                     or t['ends'])                # "Hedgeend", "Gorrburz": not joined so
    if t is KHUZDUL and rng.random() < .5:               # Khuzdul pairs are hyphenated: "Kibil-nala"
        return f'{head}-{end}'
    if t is BLACK and rng.random() < .35:                # Black Speech: "Lugburz", "Gor-ghash"
        return f'{head}-{end}'
    word = head + end
    return word[0].upper() + word[1:].lower()


def _title(rng, t):
    name = _word(rng, t)
    pattern = rng.choices(['name', 'name_noun', 'the_noun_of', 'adj_noun', 'adj_name'], weights=[3, 3, 2, 2, 1])[0]
    if pattern == 'name':
        return name
    if pattern == 'name_noun':
        return f"{name} {rng.choice(t['nouns'])}"
    if pattern == 'the_noun_of':
        return f"The {rng.choice(t['nouns'])} of {name}"
    if pattern == 'adj_noun':
        return f"The {rng.choice(t['adjectives'])} {rng.choice(t['nouns'])}"
    return f"{rng.choice(t['adjectives'])} {name}"


def generate_title(weights: dict[str, float], seed=None) -> str:
    """A title in the tongue of one of the blended regions (chosen by weight)."""
    rng = random.Random(seed)
    pool = {}
    for region, w in (weights or {}).items():
        tongue = TONGUE.get(region, 'sindarin')
        pool[tongue] = pool.get(tongue, 0.0) + max(w, 0.0)
    if not pool or sum(pool.values()) <= 0:
        pool = {'sindarin': 1.0}
    tongues = list(pool)
    t = TONGUES[rng.choices(tongues, weights=[pool[k] for k in tongues])[0]]
    for _ in range(20):
        title = _title(rng, t)
        if len(title) <= MAX_LENGTH:
            return title
    return _word(rng, t)


def clean(name: str) -> str:
    """A user-typed name made safe for the game: printable ASCII, trimmed."""
    text = ''.join(ch for ch in (name or '') if 32 <= ord(ch) < 127).strip()
    return ' '.join(text.split())[:48]


# --------------------------------------------------------------------------------------- titles that fit
# Owner 2026-12-01: names "really good and somewhat accurate to the map and unique". title_for picks what the
# map most is (its feature, from describe.facts: islands, a great river, raised ground, a gorge...) and names
# it in the region's tongue with words for that very thing - "Tol Galdir" for an isle, "Harrowford" on a
# river, "The Sunless Deeps" underground - with the weather in the adjectives.

def feature_of(fa):
    """[(feature, weight)] that fit the map, most telling first (the first usually leads; a later one may
    stand in now and then, so two river maps aren't always "...ford")."""
    out = []
    if fa.get('realm') == 'underground':
        out.append(({'abyss': 'chasm', 'lake': 'deepmere'}.get(fa.get('cave'), 'halls'), 5))
        out.append(('halls', 2))
        return out
    lm, lf = fa.get('landmass'), fa.get('landform')
    concept = {'escarpment': 'scarp', 'double_escarpment': 'scarp', 'split_levels': 'scarp', 'highland': 'height',
               'rift': 'gorge', 'canyon_network': 'gorge', 'meander_gorge': 'gorge', 'spine': 'ridge',
               'twin_spines': 'vale', 'mesas': 'mesa', 'buttes': 'mesa', 'terraced_slope': 'height',
               'terraced_valley': 'vale', 'crater_ring': 'bowl', 'broken_tableland': 'mesa', 'sinkholes': 'bowl',
               'swells': 'downs', 'plateau_heart': 'height'}.get(fa.get('concept'))
    if concept:
        out.append((concept, 6))                       # the map's big idea names it first, most often
    if lm in ('islands', 'island_realm', 'island_chain'):
        out.append(('isle', 6))
    if lm in ('coast', 'bay'):
        out.append(('shore', 5))
    if lm == 'isthmus':
        out.append(('neck', 5))
    if lm == 'inland_sea' or fa.get('great_lake'):
        out.append(('lake', 5))
    if fa.get('marsh'):
        out.append(('marsh', 4))
    if any(r['kind'] != 'stream' for r in fa.get('rivers') or []):
        out.append(('river', 4))
    elif fa.get('rivers'):
        out.append(('brook', 2))
    if fa.get('lakes', 0) >= 2 and not fa.get('great_lake'):
        out.append(('lake', 2))
    form = {'canyon': 'gorge', 'badlands': 'waste', 'crater': 'bowl', 'basin': 'bowl', 'ridges': 'ridge',
            'vales': 'vale', 'dunes': 'dunes', 'plateau': 'height', 'highground': 'height', 'hill': 'height',
            'terraces': 'height', 'drumlins': 'downs'}.get(lf)
    if form:
        out.append((form, 4))
    if fa.get('rock') in ('divide', 'rim', 'crown', 'crown+spurs') or fa.get('massif_at'):
        out.append(('ridge' if fa.get('rock') == 'divide' else 'peak', 3))
    if fa.get('levels', 1) >= 2:
        out.append(('height', 3))
    if fa.get('forest', 0) > .25:
        out.append(('wood', 4))
    elif fa.get('forest', 0) > .12:
        out.append(('wood', 1.5))
    out.append(('field', 1))
    return out


# English words for each feature (Name Noun / The Noun of Name / The Adjective Noun).
NOUNS = {
    'isle': ['Isles', 'Isle', 'Holms', 'Islands', 'Skerries', 'Eyots', 'Archipelago', 'Atolls'],
    'shore': ['Shore', 'Strand', 'Coast', 'Havens', 'Shoreland', 'Cliffs', 'Bay', 'Landing'],
    'neck': ['Neck', 'Narrows', 'Isthmus', 'Landbridge'],
    'lake': ['Mere', 'Waters', 'Lake', 'Lakeland', 'Meres', 'Tarn', 'Pools', 'Mirror'],
    'marsh': ['Fens', 'Marshes', 'Mires', 'Wetlands', 'Bog'],
    'river': ['Fords', 'Crossing', 'Riverlands', 'Bend', 'Banks', 'Water', 'Reach', 'Shallows', 'Meander', 'Rapids'],
    'brook': ['Brook', 'Rills', 'Springs', 'Becks'],
    'gorge': ['Gorge', 'Ravines', 'Cleft', 'Gulch', 'Chasms'],
    'waste': ['Badlands', 'Wastes', 'Breaks', 'Barrens'],
    'bowl': ['Bowl', 'Hollow', 'Basin', 'Crater'],
    'ridge': ['Ridges', 'Spine', 'Edges', 'Divide', 'Crests', 'Backs', 'Saddle', 'Hogbacks'],
    'vale': ['Vale', 'Dales', 'Valleys', 'Glens', 'Combes', 'Bottoms', 'Hollows'],
    'dunes': ['Dunes', 'Sands', 'Drifts'],
    'height': ['Heights', 'Uplands', 'Terraces', 'Rise', 'Steps', 'Tablelands', 'Bluffs', 'Shelf', 'Brow', 'Highlands'],
    'downs': ['Downs', 'Knolls', 'Barrows'],
    'peak': ['Peaks', 'Crags', 'Tor', 'Spires', 'Mount', 'Horn', 'Pinnacle', 'Fang'],
    'wood': ['Wood', 'Weald', 'Thicket', 'Forest', 'Greenwood', 'Holt', 'Groves', 'Eaves', 'Shaws'],
    'field': ['Fields', 'Plains', 'Reach', 'March', 'Marches', 'Lea', 'Meadows', 'Openlands', 'Wilds'],
    'chasm': ['Chasm', 'Abyss', 'Deeps', 'Rift', 'Pit', 'Gulf', 'Maw'],
    'scarp': ['Scarp', 'Bluffs', 'Edge', 'Cliffs', 'Brink', 'Escarpment', 'Steps'],
    'mesa': ['Mesas', 'Tables', 'Buttes', 'Tablelands', 'Towers', 'Stacks'],
    'deepmere': ['Dark Water', 'Black Mere', 'Deeps', 'Underlake', 'Still Waters'],
    'halls': ['Halls', 'Delving', 'Vaults', 'Deeps', 'Galleries', 'Mansions', 'Underways', 'Undercroft', 'Holds'],
}
# Sindarin opening words for each feature (Tolkien's own: tol isle, nen water, sirith flowing, athrad ford,
# taur/eryn forest, ered/emyn mountains/hills, amon hill, imlad deep vale, nan valley, cirith cleft, talath
# plain, falas coast, lond haven, aelin pools, lo fen, parth field, orod mountain).
SINDARIN_HEADS = {
    'isle': ['Tol'], 'shore': ['Falas', 'Lond'], 'neck': ['Lond', 'Falas'], 'lake': ['Nen', 'Aelin'],
    'marsh': ['Lo', 'Nindal'], 'river': ['Athrad', 'Sirith', 'Duin'], 'brook': ['Sirith', 'Celon'],
    'gorge': ['Cirith', 'Imlad'], 'waste': ['Dor', 'Talath'], 'bowl': ['Nan', 'Imlad'], 'ridge': ['Ered', 'Emyn'],
    'vale': ['Nan', 'Imlad'], 'dunes': ['Talath'], 'height': ['Amon', 'Emyn', 'Dol'], 'downs': ['Emyn', 'Amon'],
    'peak': ['Amon', 'Ered', 'Orod'], 'wood': ['Taur', 'Eryn'], 'field': ['Talath', 'Dor', 'Parth'],
    'chasm': ['Cirith'], 'deepmere': ['Nen'], 'halls': ['Ost', 'Caras'], 'scarp': ['Rath', 'Amon', 'Emyn'],
    'mesa': ['Amon', 'Dol', 'Emyn'],
}
# Rohirric / Hobbit name endings for each feature (Old English and Shire place-words).
ROHIRRIC_ENDS = {
    'isle': ['ey', 'holm'], 'shore': ['hithe', 'strand'], 'neck': ['gate', 'hithe'], 'lake': ['mere', 'lake'],
    'marsh': ['fen', 'moor', 'marsh'], 'river': ['ford', 'bourne', 'wash'], 'brook': ['brook', 'well', 'bourne'],
    'gorge': ['clough', 'cleft'], 'waste': ['moor', 'heath'], 'bowl': ['hollow', 'combe'],
    'ridge': ['edge', 'ridge'], 'vale': ['dale', 'combe'], 'dunes': ['heath', 'sand'],
    'height': ['wold', 'down', 'helm'], 'downs': ['down', 'barrow', 'low'], 'peak': ['fell', 'tor', 'helm'],
    'wood': ['holt', 'wood', 'hurst'], 'field': ['feld', 'stead', 'mark', 'ham'], 'scarp': ['edge', 'scar', 'clif'],
    'mesa': ['tor', 'low', 'barrow'],
}
HOBBIT_ENDS = {
    'isle': ['ey'], 'shore': ['hithe'], 'neck': ['bridge', 'gate'], 'lake': ['mere', 'pool', 'water'],
    'marsh': ['marish', 'moor'], 'river': ['ford', 'brook', 'bourne'], 'brook': ['brook', 'well'],
    'gorge': ['cleeve'], 'waste': ['heath'], 'bowl': ['bottom', 'hollow'], 'ridge': ['ridge', 'edge'],
    'vale': ['bottom', 'combe'], 'dunes': ['sand'], 'height': ['hill', 'bury', 'down'],
    'downs': ['down', 'barrow'], 'peak': ['hill', 'tor'], 'wood': ['wood', 'holt'], 'field': ['field', 'hay', 'ton'],
}
# Adjectives from the weather and light, beside the tongue's own.
MOOD_ADJ = {
    'snow': ['Frozen', 'Snowbound', 'Winter', 'White', 'Icebound'],
    'dusk': ['Twilight', 'Dusk-lit', 'Evening', 'Fading'],
    'haze': ['Misty', 'Grey', 'Veiled', 'Hazy'],
    'rain': ['Rain-swept', 'Weeping', 'Stormy', 'Sodden'],
    'clear': ['Green', 'Golden', 'Bright', 'Sunlit', 'Fair'],
    'sun': ['Ashen', 'Burning', 'Smoking', 'Smouldering', 'Scorched'],
    'underground': ['Lightless', 'Echoing', 'Deep', 'Hollow', 'Sunless'],
}


COMPOUND_HEADS = {'Aldburg', 'Bywater', 'Thengel', 'Bramble', 'Brandy'}   # whole names already: no ending after them
for _t in (ROHIRRIC, HOBBIT):           # ...nor in the plain head+end names ("Aldburgwold", "Bywaterbottom")
    _t['heads'] = [h for h in _t['heads'] if h not in COMPOUND_HEADS]


def _feature_word(rng, t, feat):
    """(name, says_feature): a proper name in tongue t that names the feature where the tongue can."""
    if t is SINDARIN and feat in SINDARIN_HEADS and rng.random() < .75:
        second = rng.choice(t['roots'])
        if rng.random() < .65:
            second += rng.choice([e for e in t['ends'] if e[:2] != second[-2:] and e[0] != second[-1]] or t['ends'])
        return f"{rng.choice(SINDARIN_HEADS[feat])} {second.capitalize()}", True
    ends = ROHIRRIC_ENDS if t is ROHIRRIC else HOBBIT_ENDS if t is HOBBIT else {}
    if feat in ends and rng.random() < .75:
        head = rng.choice([h for h in t['heads'] if len(h) <= 6 and h not in COMPOUND_HEADS])
        fits = [e for e in ends[feat] if not (head[-1] in 'aeiouy' and e[0] in 'aeiouy') and head[-1] != e[0]]
        if fits:                                        # never "Hedgeey"; else a plain name of the tongue
            word = head + rng.choice(fits)
            return word[0].upper() + word[1:].lower(), True
        return _word(rng, t), False
    return _word(rng, t), False


def mix(fa):
    """A number from what the map is (describe.facts), stable from run to run."""
    import zlib
    parts = [fa.get(k) for k in ('realm', 'landform', 'landmass', 'waterform', 'rock', 'mood', 'players', 'teams',
                                 'lake_at', 'high_at', 'massif_at', 'levels', 'cave', 'layout', 'bridges', 'fords')]
    parts += [(r.get('kind'), r.get('a'), r.get('b')) for r in fa.get('rivers') or []]
    parts += sorted((k, tuple(v)) for k, v in (fa.get('lairs') or {}).items())
    return zlib.crc32(repr(parts).encode()) % 1000003


def key(title):
    """How titles clash: the map's folder and file name (letters and digits, any case)."""
    return ''.join(c for c in title if c.isalnum()).lower()


def title_for(fa, weights, seed, avoid=()):
    """A title that fits the map (describe.facts) in its region's tongue, never one whose key() is in
    `avoid` (maps already in the Maps folder, or forged this session)."""
    rng = random.Random(seed * 13 + 52001 + mix(fa))       # the map's own facts too: same seed, other map, other name
    pool = {}
    for region, w in (weights or {}).items():
        tongue = TONGUE.get(region, 'sindarin')
        pool[tongue] = pool.get(tongue, 0.0) + max(w, 0.0)
    if not pool or sum(pool.values()) <= 0:
        pool = {'sindarin': 1.0}
    if fa.get('realm') == 'underground' and 'black' not in pool:
        pool['khuzdul'] = pool.get('khuzdul', 0.0) + .6 * sum(pool.values())     # dwarves dug it
    tongues = list(pool)
    feats = feature_of(fa)
    mood = str(fa.get('mood', 'clear'))
    mood_key = 'underground' if fa.get('realm') == 'underground' else 'sun' if mood.startswith('sun:') else mood
    for _ in range(60):
        t = TONGUES[rng.choices(tongues, weights=[pool[k] for k in tongues])[0]]
        lead = feats[0][0] if rng.random() < .6 else rng.choices([f for f, _ in feats], weights=[w for _, w in feats])[0]
        noun = rng.choice(NOUNS[lead])
        adj = rng.choice(MOOD_ADJ.get(mood_key, []) + t['adjectives'])
        name, says = _feature_word(rng, t, lead)
        pattern = rng.choices(['name', 'name_noun', 'the_noun_of', 'adj_noun', 'adj_name'],
                              weights=[4 if says else 1, 3, 2.5, 2, 1 if says else .5])[0]
        if pattern == 'adj_noun' and ' ' in noun:
            pattern = 'the_noun_of'                     # not "The Stone Black Mere"
        if pattern == 'name_noun' and says and t is not SINDARIN:
            pattern = 'name'                            # "Harrowford Fords": the name already says it
        title = {'name': name, 'name_noun': f'{name} {noun}', 'the_noun_of': f'The {noun} of {name}',
                 'adj_noun': f'The {adj} {noun}', 'adj_name': f'{adj} {name}'}[pattern]
        if len(title) <= MAX_LENGTH and key(title) not in avoid:
            return title
    return _word(rng, TONGUES[tongues[0]])
