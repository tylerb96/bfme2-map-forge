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
    adjectives=['Windswept', 'Golden', 'Horse-lords', 'High', 'Riders', 'Old', 'Green', 'Kings', 'Stony'],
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
MAX_LENGTH = 30


def _word(rng, t):
    """One invented proper name in tongue `t`."""
    if 'roots' in t:                                    # Sindarin: Head + root(+end) - "Dol Gwathren"
        second = rng.choice(t['roots'])
        if rng.random() < .65:
            end = rng.choice([e for e in t['ends'] if e[:2] != second[-2:] and e[0] != second[-1]] or t['ends'])
            second += end
        return f"{rng.choice(t['heads'])} {second.capitalize()}"
    head, end = rng.choice(t['heads']), rng.choice(t['ends'])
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
