"""Weather, sky and light: the mood of the map, seeded from its regions.

Uses the vendored toolkit's presets (mapkit.weather: the map.ini Weather
block for fog and falling rain/snow, the WorldInfo weather code, the
GlobalLighting rig, and a retail WaterReflectionSkydome sky), chosen by
weighted chance per region - the Shire is mostly clear or golden at dusk,
Fangorn and Mirkwood often hazy or wet, the northern heights snowy, and
Mordor under one of its ash-and-ember suns - so two maps from the same
region can still feel different, and the seed makes it repeatable.
"""
import random

from companion.generation import odds

# region -> [(preset or 'sun:<name>', weight)]
MOODS = {
    'shire': [('clear', 5), ('dusk', 3), ('haze', 2), ('rain', 1)],
    'lothlorien': [('clear', 4), ('haze', 4), ('dusk', 2)],
    'mirkwood': [('haze', 4), ('rain', 3), ('dusk', 2)],
    'fangorn': [('haze', 4), ('rain', 4), ('clear', 1)],
    'rohan': [('clear', 4), ('dusk', 3), ('haze', 2), ('rain', 1)],
    'gondor': [('clear', 4), ('dusk', 3), ('haze', 3)],
    'isengard': [('haze', 3), ('rain', 3), ('sun:ash', 3)],
    'mordor': [('sun:ember', 3), ('sun:ash', 3), ('sun:sulphur', 2), ('sun:copper', 2), ('sun:blood', 1), ('sun:violet', 1)],
    'moria': [('snow', 5), ('haze', 3), ('clear', 1)],
    'erebor': [('snow', 3), ('clear', 3), ('haze', 2)],
    'ettenmoors': [('snow', 6), ('haze', 2)],
    'dale': [('clear', 5), ('haze', 2), ('dusk', 2)],
    'fornost': [('haze', 4), ('rain', 3), ('dusk', 2)],
    'harad': [('clear', 5), ('dusk', 4)],
    'rhun': [('dusk', 4), ('clear', 4), ('haze', 2)],
    'neutral': [('clear', 4), ('haze', 3), ('dusk', 2), ('rain', 1)],
}


SNOWY = .005        # this share of the map's ground under snow is enough for falling snow
ORDINARY = ('clear', 'haze', 'dusk', 'rain', 'snow')


def choose(weights, option, seed, snowy=True):
    """The mood: a preset name, or 'sun:<name>' for a Mordor sun. `snowy`: the map has snow on its ground; without
    it Auto never draws falling snow (it fell on summer grass: 6 of 36 survey maps, 2026-12-24)."""
    rng = random.Random(seed + 1300)
    if option == 'shadow':
        # The Shadow of Mordor: one of Mordor's own suns, not always the same.
        suns = MOODS['mordor']
        return rng.choices([m for m, _ in suns], weights=[w for _, w in suns])[0]
    if option and option != 'auto':
        return option
    pool = {}
    for region, share in weights.items():
        listed = MOODS.get(region, MOODS['neutral'])
        for mood, w in listed:
            pool[mood] = pool.get(mood, 0.0) + share * w
        # Moods breathe (roadmap 0.8-d): every region keeps a small chance (~3%
        # each) of the ordinary moods it doesn't list - a clear day on the
        # Ettenmoors, haze over Harad, rain on the Sea of Rhun. Not Mordor: its
        # suns are its own. (The Geography dial still keeps snow out of deserts.)
        if region != 'mordor':
            have = {m for m, _ in listed}
            floor = .03 * sum(w for _, w in listed)
            for mood in ORDINARY:
                if mood not in have:
                    pool[mood] = pool.get(mood, 0.0) + share * floor
    if not snowy and len(pool) > 1:
        pool.pop('snow', None)
    moods = list(pool)
    return odds.draw('mood', moods, [pool[k] for k in moods], rng)


def light_rain():
    """Rain a player can fight in. The toolkit's preset (snow-system drops
    every 14 units, 8-40 across, under light dimmed to 55-70%) buried an
    8-player map and darkened its in-game minimap - the game draws that from
    the lit terrain - until only the water showed. No stock map rains at all;
    their snow falls every 30-60 units at 3-15 across. So: a light shower,
    near-normal light, rare lightning."""
    from mapworkshop.mapkit import weather
    weather.PRESETS['rain'] = dict(
        weather.PRESETS['rain'], fog=((118, 125, 136), 3200, 11000), light=(.84, .88, .95, 1.0),
        particles=dict(texture='EXRainDrop.tga', box=1600, spacing=48, amplitude=0, quad=6, speed=700.0,
                       point=(3, 10)), lightning=0.04)
    # Snow likewise at the light end of the stock maps' (every 30-60 units,
    # 3-15 across): the toolkit's falls every 30 at 4-12; geography puts more
    # maps in the snowy ranges, so keep each one easy on the eye.
    weather.PRESETS['snow'] = dict(
        weather.PRESETS['snow'], particles=dict(weather.PRESETS['snow']['particles'], spacing=42, point=(3, 10)))


SUN_KEEPS = .8            # how much of its own colour a Mordor sun keeps
SHADE = (1.15, 1.05, 1.3)  # and the tint of the shade under it: a little cool


def softer_suns():
    """Mordor's red and yellow suns, less of a colour filter. The toolkit's light the shade in the sun's own colour
    too, so a whole map came out one red-brown and nothing stood out (survey, 2026-12-24). The sun keeps most of its
    colour and the shade goes cool. Violet is left alone: its shade is what makes it violet."""
    from mapworkshop.mapkit import weather
    for name in ('ember', 'copper', 'blood', 'sulphur'):
        sun = weather.SUNS[name]
        if sun.get('softened'):
            continue
        *rgb, strength = sun['light']
        pale, dim = max(rgb) * .86, sum(sun['fill']) / 3
        weather.SUNS[name] = dict(
            sun, softened=True, fill=tuple(round(dim * c, 3) for c in SHADE),
            light=tuple(round(c + (pale - c) * (1 - SUN_KEEPS), 3) for c in rgb) + (strength,))


def full_light(m):
    """Switch on the game's overbright light. Its shaders double the light only when this value is above 1; the blank
    map the toolkit starts from has 1.0, so until 2026-12-24 every map was lit at half strength: a clear day here (.60
    on flat ground) was as dark as Helm's Deep at night (.55). 45 of EA's 46 maps have 2.0 (their median 1.32)."""
    from mapworkshop.formats.lighting import decode, encode
    chunk = m.chunk('GlobalLighting')
    lighting = decode(chunk.data, chunk.version)
    lighting['overbright_value'] = 2.0
    chunk.data = encode(lighting, chunk.version)


def apply(m, t, mood):
    """Apply the mood to the map; returns the map.ini text it needs."""
    from mapworkshop.mapkit import weather
    light_rain()
    if mood.startswith('sun:'):
        sun = mood[4:]
        softer_suns()
        weather.apply_weather(m, 'clear')
        weather.apply_sun_to_map(m, sun)
        sky = weather.SUNS[sun].get('sky')
        _sky(m, t, sky)
        return weather.sun_ini(sun)
    weather.apply_weather(m, mood)
    _sky(m, t, weather.PRESETS[mood].get('sky'))
    return weather.ini_block(mood)


def _sky(m, t, sky):
    if not sky:
        return
    from companion.biomes.ecology import _installed
    from mapworkshop.mapkit.blank import add_object
    from mapworkshop.mapkit.weather import SKYDOME_BASE, SKYDOME_RADIUS, skydome_template
    import math
    template = skydome_template(sky)
    if not _installed([template]):
        return
    ex, ey = t.extent
    reach = math.hypot(ex / 2 + t.border * 10, ey / 2 + t.border * 10) * 1.1
    scale = max(1.0, math.ceil(reach / SKYDOME_RADIUS * 20) / 20)
    centre_z = float(t.z[t.cell(ex / 2, ey / 2)])
    drop = max(0.0, centre_z - float(t.z.min()))
    add_object(m, template, ex / 2, ey / 2, 0.0, layer='Sky', extra=[('objectPrototypeScale', 2, scale)],
               z=-(SKYDOME_BASE * scale + drop + 10.0))
