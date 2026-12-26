"""What a forged map is, in words: the facts measured from the finished map (facts), and from them its title
(naming.title_for) and the description written into it (text).

Owner 2026-12-01: "I want the names and descriptions to be really good and somewhat accurate to the map and
unique". So both are written last, from the map as made - where its river runs, where the ground stands
high, which lairs sit where - never from the settings alone. Everything here only measures: it draws no
dice the map uses (its own random.Random), so a map's ground and objects are the same with or without it.
ASCII only: the game's map list and our file names are happiest that way."""
import math
import random

import numpy as np

DIRS = ('east', 'north-east', 'north', 'north-west', 'west', 'south-west', 'south', 'south-east')
MIDDLE = .16          # within this share of the map's size from the centre: "the middle"

LAIR_WORDS = {        # one, several
    'WargLair': ('a warg den', 'warg dens'),
    'CaveTrollLair': ('a troll cave', 'troll caves'),
    'CaveTrollLairSnow': ('a snow-troll cave', 'snow-troll caves'),
    'SpiderLair': ('a spider nest', 'spider nests'),
    'FireDrakeLair': ('a fire-drake lair', 'fire-drake lairs'),
    'BarrowWightLair': ('a barrow of wights', 'wight barrows'),
    'MoriarGoblinLair': ('a goblin hole', 'goblin holes'),
    'MoriarGoblinLairSnow': ('a goblin hole', 'goblin holes'),
}
SITE_WORDS = {
    'Outpost': ('an outpost', 'outposts'),
    'Inn': ('an inn', 'inns'),
    'SignalFire': ('a signal fire', 'signal fires'),
    'ShipWright': ('a shipyard', 'shipyards'),
    'RuinedTower': ('a ruined tower', 'ruined towers'),
}
PLACE_WORDS = {
    'battlefield': ('an old battlefield', 'old battlefields'),
    'ruin': ('old ruins', 'scattered ruins'),
    'monument': ('a lone monument', 'old monuments'),
    'settlement': ('a hamlet', 'hamlets'),
    'camp': ('a camp', 'camps'),
}
NUMBERS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']


def compass(x, y, extent):
    """'the middle' or 'the north-east' for a point on the map (y grows northward)."""
    ex, ey = extent
    dx, dy = (x - ex / 2) / ex, (y - ey / 2) / ey
    if math.hypot(dx, dy) < MIDDLE:
        return 'the middle'
    return 'the ' + DIRS[int(round(math.atan2(dy, dx) / (math.pi / 4))) % 8]


def _side(mask, t, extent):
    """Where a mask's cells mostly are: a compass phrase, or None if spread all round."""
    ex, ey = extent
    inside = (t.x >= 0) & (t.x <= ex) & (t.y >= 0) & (t.y <= ey)
    sel = mask & inside
    if sel.sum() < 30:
        return None
    mx, my = float(t.x[sel].mean()), float(t.y[sel].mean())
    dx, dy = (mx - ex / 2) / ex, (my - ey / 2) / ey
    if math.hypot(dx, dy) < .08:                         # balanced all round: the middle, or no one side
        cx, cy = t.x[sel] - ex / 2, t.y[sel] - ey / 2
        return 'the middle' if float(np.hypot(cx / ex, cy / ey).mean()) < .2 else None
    return compass(mx, my, extent) if math.hypot(dx, dy) >= MIDDLE else \
        'the ' + DIRS[int(round(math.atan2(dy, dx) / (math.pi / 4))) % 8]


def facts(t, result, teams=None, forest=None, below=False):
    """The map as made, measured: a plain dict (also kept on the result for the page)."""
    extent = result.extent
    ex, ey = extent
    f = result.features
    out = dict(players=len(result.starts), teams=_team_sizes(teams), realm='underground' if below else 'surface',
               landform=f.get('landform', 'open'), landmass=f.get('landmass', 'continent'),
               waterform=f.get('waterform', 'auto'), rock=f.get('rock', 'none'), mood=f.get('atmosphere', 'clear'),
               pocket=f.get('pocket', 0), size=max(ex, ey))
    w = sorted(result.profile.weights.items(), key=lambda kv: -kv[1])
    out['regions'] = [k for k, v in w[:2] if v >= .2] or [w[0][0]] if w else ['neutral']
    form = getattr(t, 'form', None) or {}
    # water: rivers (their course), lakes (the largest, where), the sea's side, marsh
    rivers = []
    for rv in getattr(t, 'rivers', []) or []:
        line = rv.get('line') or []
        if len(line) >= 2:
            a, b = compass(*line[0][:2], extent), compass(*line[-1][:2], extent)
            mid = compass(*line[len(line) // 2][:2], extent)
            rivers.append(dict(kind=rv['kind'], a=a, b=b, mid=mid, wide=rv.get('width', 0) > 150))
    out['rivers'] = rivers
    lakes = [lk for lk in result.lakes if not lk.get('tarn') and not lk.get('moat')]
    out['lakes'] = len(lakes)
    if lakes:
        big = max(lakes, key=lambda lk: lk['radius'])
        out['lake_at'] = 'the middle' if big.get('central') else compass(*big['center'], extent)
        out['great_lake'] = big['radius'] / min(ex, ey) >= .08
    out['moat'] = any(lk.get('moat') for lk in result.lakes)
    out['marsh'] = bool(getattr(t, 'marsh', False))
    if t.water_level is not None and out['landmass'] in ('coast', 'bay', 'isthmus', 'inland_sea'):
        out['sea_at'] = _side(t.deep, t, extent)
    # ground: levels and where the raised ground is, the landmark, forest
    out['grown'] = [f.get('kind') for f in (form.get('growth') or {}).get('features') or []]
    lv = form.get('levels') or {}
    out['levels'] = int(lv.get('count', 1) or 1)
    land = ~t.water if t.water is not None else np.ones(t.z.shape, bool)
    land &= (t.x >= 0) & (t.x <= ex) & (t.y >= 0) & (t.y <= ey) & (t.slope < .3)
    if land.sum() > 500:
        z = t.z[land]
        lo, hi = np.percentile(z, [10, 90])
        out['relief'] = float(hi - lo)
        out['high_at'] = _side(land & (t.z > hi - .25 * (hi - lo)), t, extent)
    hero = form.get('hero')
    if hero and hero.get('at'):
        out['massif_at'] = compass(*hero['at'], extent)
    if forest is not None:
        share = float((forest > .5)[land].mean()) if land.any() else 0.0
        out['forest'] = round(share, 2)
        if share > .08:
            out['forest_at'] = _side(forest > .5, t, extent)
    out['bridges'] = len(getattr(t, 'bridges', None) or [])
    out['fords'] = len(result.fords)
    out['road'] = result.roads.get('road')
    pairs = (result.checks.get('flow') or {}).get('pairs') or []
    lanes = [p.get('lanes') for p in pairs if p.get('lanes')]
    out['lanes'] = min(lanes) if lanes else None
    # how much of the map meets by one way only, and whether anyone has to sail (stress test 2026-12-24: 478 of 2,214
    # maps spoke of ships and harbours where every base could be walked to, 234 of them without a port)
    out['one_way'] = sum(p.get('lanes') == 1 and not p.get('open') for p in pairs) / len(pairs) if pairs else 0.0
    out['open'] = bool(pairs) and all(p.get('open') for p in pairs)
    out['by_sea'] = bool(result.checks.get('by_sea')) or result.checks.get('starts_connected') is False
    out['ports'] = sum(k == 'ShipWright' for k, *_ in result.placed_sites)
    # prizes: lairs, sites and places, by kind, with where the single ones stand
    out['lairs'] = _where(result.placed_lairs, extent)
    out['sites'] = _where(result.placed_sites, extent)
    out['places'] = _where([(k, x, y) for k, x, y in result.places], extent)
    if below:
        out['cave'] = getattr(t, 'variant', None)
        out['layout'] = getattr(t, 'layout', None)
        out['wonders'] = sorted(set((getattr(t, 'wonders', None) or {}).values()))
        out['dwarrowdelf'] = bool(getattr(t, 'dwarrowdelf', False))
    return out


def _team_sizes(teams):
    """Per-team player counts, largest first (None: a free-for-all)."""
    if not teams or len(teams) < 2:
        return None
    return sorted((int(k) for k in teams), reverse=True)


def _where(items, extent):
    """{kind: [compass, ...]} for placed things given as (kind, x, y, ...)."""
    out = {}
    for kind, x, y, *_ in items:
        out.setdefault(kind, []).append(compass(x, y, extent))
    return out


# ------------------------------------------------------------------------------------------------ prose
def _num(n):
    return NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)


def _and(parts):
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return ''.join(parts)
    return ', '.join(parts[:-1]) + ' and ' + parts[-1]


def _cap(s):
    return s[:1].upper() + s[1:] if s else s


def _things(found, words, rng, limit=3, counts=True):
    """('a warg den in the west and troll caves', plural?) from {kind: [where...]}."""
    merged = {}                  # kinds told in the same words are one thing to the reader (goblin holes, in snow or not)
    for kind in sorted(found):
        same = next((k for k in merged if words.get(k, (k,)) == words.get(kind, (kind,))), kind)
        merged[same] = merged.get(same, []) + list(found[kind])
    found = merged
    parts, plural, middle_said = [], False, False
    kinds = sorted(found, key=lambda k: (-len(found[k]), k))
    for kind in kinds[:limit]:
        where = found[kind]
        one, many = words.get(kind, (kind.lower(), kind.lower() + 's'))
        if len(where) == 1:
            w = where[0]
            parts.append(f'{one} in {w}' if rng.random() < .75 else one)
            plural = plural or one.endswith('s')
        else:
            plural = True
            n = len(where)
            word = f'{_num(n)} {many}' if counts and n <= 6 and rng.random() < .5 else many
            if counts and where.count('the middle') == 1 and not middle_said and rng.random() < .4:
                word += ' (one in the middle)'
                middle_said = True
            parts.append(word)
    return _and(parts), plural or len(parts) > 1


REGION_PROSE = {
    'shire': 'the Shire', 'rohan': 'Rohan', 'gondor': 'Gondor', 'mordor': 'Mordor', 'moria': 'Moria',
    'mirkwood': 'Mirkwood', 'lothlorien': 'Lothlorien', 'fangorn': 'Fangorn', 'isengard': 'Isengard',
    'erebor': 'Erebor', 'dale': 'Dale', 'ettenmoors': 'the Ettenmoors', 'fornost': 'the fields of Fornost',
    'harad': 'Harad', 'rhun': 'Rhun', 'neutral': 'the wild lands',
}


def _region_text(regions):
    names = [REGION_PROSE.get(r, 'the wild lands') for r in regions]
    return ' and '.join(dict.fromkeys(names))


LANDFORM = {
    'open': ['open country', 'wide, open land', 'broad open ground'],
    'hill': ['hill country', 'land gathered about a high hill'],
    'basin': ['a low basin ringed by higher ground', 'a sunken basin'],
    'ridges': ['ridged country', 'land folded into long ridges'],
    'terraces': ['terraced land', 'land that falls away in broad steps'],
    'plateau': ['a high plateau', 'tableland raised above the lowlands'],
    'highground': ['rising country', 'land that climbs toward high ground'],
    'canyon': ['canyon country', 'land split by deep ravines'],
    'crater': ['the floor of a great crater', 'a vast crater'],
    'vales': ['a land of vales', 'valleys threading between the hills'],
    'dunes': ['rolling dunes', 'drifted sand-hills'],
    'drumlins': ['a field of low, rounded hills', 'drumlin country'],
    'badlands': ['broken badlands', 'gullied, broken waste'],
}
# the landform said as a clause, when the first sentence is about the sea
LANDFORM_CLAUSE = {
    'hill': 'a great hill rises inland', 'basin': 'inland the ground sinks into a basin',
    'ridges': 'long ridges fold the land', 'terraces': 'the land falls away in terraces',
    'plateau': 'a high plateau stands above the shore', 'highground': 'the land climbs to high ground',
    'canyon': 'deep ravines split the land', 'crater': 'the walls of an old crater ring the land',
    'vales': 'valleys thread between the hills', 'dunes': 'dunes roll inland',
    'drumlins': 'low, rounded hills dot the land', 'badlands': 'gullies break up the ground',
}
LANDMASS = {
    'island_realm': ['an island realm', 'a realm of islands'], 'islands': ['scattered islands', 'a scatter of islands'],
    'island_chain': ['a chain of islands', 'islands strung across the water'],
    'coast': ['a stretch of coast', 'a rugged coastline'], 'isthmus': ['a narrow neck of land between two waters'],
    'bay': ['the shores of a deep bay', 'land wrapped round a deep bay'],
    'inland_sea': ['the shores of an inland sea', 'land round a wide inland sea'],
}
ROCK = {
    'spurs': ['spurs of rock reach into the land', 'rocky spurs break the open ground'],
    'outcrops': ['rocky outcrops break the ground', 'outcrops of bare rock stand about'],
    'crown': ['a crown of crags rises in the middle'],
    'divide': ['a mountain divide parts the sides', 'a wall of mountains runs between the sides'],
    'rim': ['a ragged ring of mountains walls it in'],
    'spurs+outcrops': ['rock spurs and outcrops break the ground'],
    'crown+spurs': ['a crown of crags rises in the middle, its spurs reaching out'],
}
MOOD = {
    'clear': ['under a clear sky', 'in plain daylight'],
    'dusk': ['in the failing light of dusk', 'as evening falls', 'under a low, golden sun'],
    'haze': ['in drifting haze', 'under a pale, misty sky', 'half-hidden in haze'],
    'rain': ['under steady rain', 'in grey, rain-soaked weather', 'beneath heavy rain clouds'],
    'snow': ['under snow', 'in deep winter snow'],
}
SUNS = {'ash': 'ashen', 'ember': 'ember-red', 'sulphur': 'sulphur-yellow', 'copper': 'copper',
        'blood': 'blood-red', 'violet': 'violet'}
CAVE = {
    'abyss': ['a bottomless abyss', 'a black chasm'],
    'lake': ['a dark underground lake', 'still black water'],
    'halls': ['pillared halls', 'great carved halls'],
}
LAYOUT = {
    'ring': 'halls joined in a ring', 'crossroads': 'tunnels meeting at a great crossroads',
    'veins': 'winding veins of tunnel', 'caverns': 'wide natural caverns',
    'city': 'the streets of a buried dwarf city',
}


def _water_clauses(fa, rng):
    out = []
    for rv in fa['rivers'][:2]:
        word = {'stream': 'a stream', 'braided': 'a braided river'}.get(rv['kind'], 'a broad river' if rv['wide'] else 'a river')
        if rv['a'] != rv['b'] and 'the middle' not in (rv['a'], rv['b']):
            out.append(rng.choice([f'{word} running from {rv["a"]} to {rv["b"]}',
                                   f'{word} winding from {rv["a"]} down to {rv["b"]}']))
        else:
            out.append(f'{word} through {rv["mid"]}')
    if fa['lakes'] and fa['landmass'] != 'inland_sea':
        if fa.get('great_lake'):
            out.append(f"a great lake in {fa['lake_at']}")
        elif fa['lakes'] >= 3:
            out.append(rng.choice(['lakes and pools scattered across it', 'a scatter of lakes']))
        elif fa['lakes'] == 2:
            out.append(f"two lakes, the larger in {fa['lake_at']}")
        else:
            out.append(f"a lake in {fa['lake_at']}")
    if fa['marsh']:
        out.append(rng.choice(['marshy ground along the water', 'reed-choked marshes']))
    return out


def _pick(rng, options):
    """One of several ways to say a thing (each option a str, or None to skip it)."""
    return rng.choice([o for o in options if o])


def _land_sentence(fa, rng):
    region = _region_text(fa['regions'])
    two = len(fa['regions']) > 1
    if fa['realm'] == 'underground':
        cave = rng.choice(CAVE.get(fa.get('cave'), ['deep halls']))
        layout = LAYOUT.get(fa.get('layout'), 'winding tunnels')
        return _pick(rng, [f'A delving deep beneath {region}: {layout} around {cave}.',
                           f'Far under {region} lie {layout}, gathered about {cave}.',
                           f'Below {region}, {layout} lead round {cave}.',
                           f'Dwarves once dug here, under {region}: {layout} and, at the heart of it, {cave}.'
                           if set(fa['regions']) & {'moria', 'erebor'} or fa.get('layout') == 'city' else None,
                           f'No sun reaches these {layout} beneath {region}, nor the depths of {cave}.'])
    sea = fa['landmass'] in LANDMASS
    land = rng.choice(LANDMASS[fa['landmass']] if sea else LANDFORM.get(fa['landform'], LANDFORM['open']))
    where = rng.choice(['in', 'on the borders of', 'between'] if two else ['in', 'in', 'deep in', 'out in'])
    if where == 'between':
        region = region.replace(' and ', ' and ', 1)
    text = f'{_cap(land)} {where} {region}'
    if fa.get('sea_at') and fa['landmass'] in ('coast', 'bay'):
        text += rng.choice([f", the sea to {fa['sea_at']}", f", open to the sea in {fa['sea_at']}"])
    water = _water_clauses(fa, rng)
    flowing = [w for w in water if w.startswith(('a river', 'a broad', 'a stream', 'a braided'))]
    still = [w for w in water if w not in flowing]
    # two clauses at most - but a lake is never the one dropped for a second stream (GUI test: a great lake unsaid)
    flowing, still = (flowing[:1], still[:1]) if still else (flowing[:2], [])
    lead = rng.choice(['cut by', 'crossed by', 'with', 'split by'] if flowing and flowing[0].startswith(('a river', 'a broad', 'a braided'))
                      else ['crossed by', 'with'])
    if flowing:
        text += f', {lead} {_and(flowing)}'
    if still:
        text += (f', and {_and(still)}' if lead == 'with' else f', and with {_and(still)}') if flowing \
            else f', with {_and(still)}'
    return text + '.'


GROWN_WORDS = {      # what grew on the map (growth.py), several ways each
    'step': ['a long line of bluffs splits high ground from low, with a few ways up',
             'the land breaks at a long escarpment', 'a steep bank runs across it, climbed only here and there'],
    'trench': ['a rift cuts across it along the low ground, with few ways down', 'a deep gorge runs from side to side',
               'a sunken valley splits the land'],
    'ridge': ['a mountain ridge runs through it, crossed only at its passes', 'a high ridge walls part of it off, broken by passes'],
    'raise': ['flat-topped heights rise from the plain, each with its way up', 'mesas stand over the open ground',
              'a great table of high ground rises from it'],
    'sink': ['hollows sink into the low ground', 'the ground falls away into deep hollows', 'pits open in the low land'],
    'ring': ['a broken crater wall encircles part of it', 'an old crater rim rises round a hollow, breached in places'],
    'cells': ['the land is broken into tables at different heights', 'a patchwork of plateaus, each its own height'],
    'swells': ['long swells roll across it', 'the ground lifts in long, low waves'],
}


WONDER_HINT = {   # a hint, never where: the find is the player's (underground.WONDERS)
    'hoard': ['Somewhere off the ways, a hoard lies forgotten.', 'Old gold waits in some side-hall, unguarded now.'],
    'dragon': ['Tales tell of a worm that died upon its gold, deep in some forgotten hall.',
               'Something vast once slept on a hoard down here. It sleeps still - forever.'],
    'tomb': ['A lord of the deep lies entombed in a hall of his own.', 'Somewhere a tomb keeps its silent watch.'],
    'forge': ['An old forge stands cold in some far chamber.', 'The smiths who dug here left their forge behind.'],
    'den': ['Webs thicken in one far hall. Something still hunts there.', 'Not every hall here is empty of hunger.'],
}


def _ground_sentence(fa, rng):
    if fa['realm'] == 'underground':
        bits = []
        if fa.get('dwarrowdelf'):
            bits.append(rng.choice(['Its great hall stands on a forest of mighty columns.',
                                    'Pillars beyond counting hold up its great hall.']))
        for w in fa.get('wonders') or []:
            if w in WONDER_HINT and rng.random() < .7:
                bits.append(rng.choice(WONDER_HINT[w]))
        return ' '.join(bits[:2])
    bits = []
    for kind in (fa.get('grown') or [])[:2]:
        if kind in GROWN_WORDS:
            bits.append(rng.choice(GROWN_WORDS[kind]))
    if fa['landmass'] in LANDMASS and fa['landform'] in LANDFORM_CLAUSE:
        bits.append(LANDFORM_CLAUSE[fa['landform']])
    hi = fa.get('high_at')
    if fa['levels'] >= 2 and hi:
        bits.append(_pick(rng, [f'the ground steps up to a raised field in {hi}',
                                f"the land stands on {_num(fa['levels'])} levels joined by ramps, highest in {hi}",
                                f'banks and ramps climb to higher ground in {hi}',
                                f'whoever holds the high ground in {hi} looks down on the rest',
                                f'a long bank lifts {hi} above the lowland, with ramps where the roads climb']))
    elif fa.get('relief', 0) > 60 and hi and hi != 'the middle':
        bits.append(_pick(rng, [f'the land rises toward {hi}', f'the ground climbs gently toward {hi}',
                                f'{hi} stands higher than the rest']))
    if fa.get('massif_at'):
        m = fa['massif_at']
        bits.append(_pick(rng, [f'a lone massif towers in {m}', f'a great mountain stands in {m}',
                                f'a mountain shoulders up out of {m}', f'{m} is held by a great mass of rock']))
    elif fa['rock'] in ROCK:
        bits.append(rng.choice(ROCK[fa['rock']]))
    fo, fat = fa.get('forest', 0), fa.get('forest_at')
    if fo > .25:
        bits.append(_pick(rng, [f'thick woods cover {fat}' if fat else 'thick woods cover much of it',
                                f'deep forest fills {fat}' if fat else 'forest crowds close on every side',
                                'woods hem in the open ground']))
    elif fo > .1 and fat:
        bits.append(_pick(rng, [f'woods grow in {fat}', f'a wood stands in {fat}', f'trees gather in {fat}']))
    if not bits:
        return ''
    first, rest = bits[0], bits[1:]
    rng.shuffle(rest)
    bits = [first] + rest
    return _cap(_and(bits[:2])) + '.'


def _players_sentence(fa, rng):
    n, teams = fa['players'], fa['teams']
    if teams and len(teams) == 2 and teams[0] != teams[1]:
        a, b = _num(teams[1]), _num(teams[0])
        s = _pick(rng, [f'{_cap(a)} stand against {b}', f'{_cap(a)} hold out against {b}',
                        f'The few against the many: {a} against {b}'])
        if fa['pocket']:
            k = fa['pocket']
            s += _pick(rng, [f", the smaller side walled in a pocket with {_num(k)} pass{'es' if k > 1 else ''}",
                             f", the smaller side behind mountain walls with {_num(k)} pass{'es' if k > 1 else ''} in"])
    elif teams and len(teams) == 2:
        k = _num(teams[0])
        s = _pick(rng, [f'{_cap(k)} against {k}', f'Two teams of {k} face each other', f'Two hosts of {k} meet here',
                        f'{_cap(k)} allies stand against {k}'])
    elif teams:
        s = _cap(' against '.join(_num(k) for k in teams)) + _pick(rng, [', each side for itself', ', three sides and no peace'
                                                                         if len(teams) == 3 else None])
    elif n == 2:
        s = _pick(rng, ['Two lords face each other', 'Two rivals meet here', 'Two armies face off',
                        'Two hosts contest this ground', 'A duel between two lords'])
    else:
        N = _cap(_num(n))
        s = _pick(rng, [f'{N} rivals fight for it', f'{N} lords share it, each for themselves',
                        f'{N} armies and no allies', f'{N} warlords carve it up between them',
                        f'Every lord for themselves, {_num(n)} of them'])
    return s + '.'


def _ways_sentence(fa, rng):
    if fa.get('by_sea') and fa['realm'] != 'underground':
        every = fa.get('ports', 0) >= fa['players']
        return _pick(rng, ['Ships rule the straits.', 'Whoever rules the water rules the map.',
                           'Some shores can be reached only by ship.',
                           'Each base keeps a port, and the sea is the road.' if every else None,
                           'Every base has its harbour; the fight is over the water.' if every else None])
    out = []
    if fa.get('open'):
        out.append(_pick(rng, ['The land lies open between the bases',
                               'Armies can come at each other from almost anywhere']))
    elif fa.get('lanes') == 1 and fa.get('one_way', 1.0) < .99:      # one way for some neighbours, more for others
        out.append(_pick(rng, ['Some neighbours meet by a single way, others by several',
                               'Not every road is guarded alike: some bases have one way in, others more']))
    elif fa.get('lanes'):
        k = fa['lanes']
        if k >= 4:
            out.append(_pick(rng, ['The ways between the bases are many and open',
                                   'The land lies open between the bases',
                                   'Armies can come at each other from almost anywhere']))
        elif k >= 2:
            out.append(_pick(rng, [f'{_cap(_num(k))} main ways lead between the bases',
                                   f'The bases are joined by {_num(k)} main ways',
                                   f'There are {_num(k)} main roads to war']))
        else:
            out.append(_pick(rng, ['One main way leads between the bases',
                                   'A single main way runs between the bases - hold it and you hold the map',
                                   'Everything funnels down one main way']))
    cross = []
    if fa['bridges']:
        cross.append('a bridge' if fa['bridges'] == 1 else f"{_num(fa['bridges'])} bridges")
    if fa['fords'] and fa['realm'] != 'underground':
        cross.append('a ford' if fa['fords'] == 1 else f"{_num(fa['fords'])} fords")
    if cross:
        water = 'the dark water' if fa['realm'] == 'underground' else 'the water'
        verb = 'crosses' if len(cross) == 1 and cross[0].startswith('a ') else 'cross'
        out.append(_pick(rng, [f'{_and(cross)} {verb} {water}',
                               f'the roads cross {water} by {_and(cross)}' if fa['realm'] != 'underground' else None]))
    return _cap('; '.join(out)) + '.' if out else ''


def _prize_sentence(fa, rng):
    lairs, lp = _things(fa['lairs'], LAIR_WORDS, rng)
    sites, sp = _things(fa['sites'], SITE_WORDS, rng)
    places, pp = _things({k: v for k, v in fa['places'].items() if k in ('battlefield', 'ruin', 'monument')},
                         PLACE_WORDS, rng, limit=1, counts=False)
    homes, hp = _things({k: v for k, v in fa['places'].items() if k in ('settlement', 'camp')}, PLACE_WORDS, rng,
                        limit=2, counts=False)
    out = []
    if lairs:
        out.append(_pick(rng, [f'{_cap(lairs)} {"wait" if lp else "waits"} for the bold', f'Beware {lairs}',
                               f'{_cap(lairs)} {"guard" if lp else "guards"} {"their" if lp else "its"} gold',
                               f'{_cap(lairs)} {"lurk" if lp else "lurks"} in the wilds',
                               f'There is gold in {lairs}, for those who dare']))
    if sites:
        them = 'them' if sp else 'it'
        out.append(_pick(rng, [f'Take {sites} to get ahead', f'Whoever holds {sites} has the upper hand',
                               f'{_cap(sites)} - take {them} before your enemy does',
                               f'Seize {sites} early', f'{_cap(sites)} {"are" if sp else "is"} there for the taking']))
    if places and rng.random() < .7:
        out.append(_pick(rng, [f'{_cap(places)} {"lie" if pp else "lies"} along the way',
                               f'You will pass {places}',
                               f'{_cap(places)} {"tell" if pp else "tells"} of older wars'
                               if 'battlefield' in places or 'ruins' in places else None]))
    elif homes and rng.random() < .6:
        out.append(_pick(rng, [f'{_cap(homes)} {"keep" if hp else "keeps"} out of the way of the war, for now',
                               f'Folk still live here: {homes}']))
    return '. '.join(out) + '.' if out else ''


MOOD_SENT = {
    'clear': ['All of it under a clear sky.', 'The day is clear and the sky wide.', 'It is a fine day for a war.'],
    'dusk': ['All of it in the failing light of dusk.', 'Evening is falling.', 'The sun sits low and golden.',
             'The light is going.'],
    'haze': ['Haze drifts over all of it.', 'A pale mist hangs over the land.', 'The far side is lost in haze.'],
    'rain': ['Rain falls on all of it.', 'Grey rain sweeps in.', 'The sky is heavy with rain.'],
    'snow': ['Snow lies over all of it.', 'Winter holds the land.', 'It is cold, and the snow lies deep.'],
}


def _mood_sentence(fa, rng):
    mood = str(fa['mood'])
    if mood.startswith('sun:'):
        sun = SUNS.get(mood[4:], 'dark')
        a = 'An' if sun[0] in 'aeiou' else 'A'
        return _pick(rng, [f'All of it lies under the {sun} sun of Mordor.', f'{a} {sun} sun burns through the smoke.',
                           f'The sky is {sun} with the fumes of Mordor.'])
    if fa['realm'] == 'underground' or mood not in MOOD_SENT or rng.random() < .4:
        return ''
    return rng.choice(MOOD_SENT[mood])


MAX_DESCRIPTION = 420


def text(fa, seed):
    """The map's description: a few sentences in varied words, every one true of the map, whole sentences
    only and no longer than MAX_DESCRIPTION (the least telling go first)."""
    from companion.generation.naming import mix
    rng = random.Random(seed * 7 + 46001 + mix(fa))
    parts = dict(land=_land_sentence(fa, rng), ground=_ground_sentence(fa, rng), players=_players_sentence(fa, rng),
                 ways=_ways_sentence(fa, rng), prizes=_prize_sentence(fa, rng), mood=_mood_sentence(fa, rng))
    order = ['land', 'ground', 'players', 'ways', 'prizes', 'mood']
    keep = [k for k in order if parts[k]]
    for drop in ('mood', 'ground', 'ways', 'prizes'):
        if len(' '.join(parts[k] for k in keep)) <= MAX_DESCRIPTION:
            break
        if drop in keep:
            keep.remove(drop)
    out = ' '.join(parts[k] for k in keep)
    out = ''.join(ch for ch in out if 32 <= ord(ch) < 127)
    while len(out) > MAX_DESCRIPTION and '. ' in out:
        out = out[:out.rstrip('.').rfind('. ') + 1]
    return out
