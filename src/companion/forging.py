"""One map from the page's settings - the same steps whether the page forges one map (app.generate) or
several side by side (batch.py): the settings checked, turned into the generator's options, the map
forged, and the settings line it remembers (Your maps forges it again from that)."""
from shapely.geometry import Polygon

from companion import config
from companion.generation import pipeline


class BadRequest(ValueError):
    """A request the generator can't take (shown to the player as it is)."""


def check(body):
    if len(body.get('polygon') or ()) < 3:
        raise BadRequest('A polygon needs at least 3 points')
    if not 2 <= int(body.get('player_count') or 0) <= 8:
        raise BadRequest('player_count must be 2-8')


def options(body):
    camera = body.get('camera_height') or config.load().get('camera_height')
    farm_min = body['farm_min']
    nests = body['nests']
    towers = body.get('towers', 'auto')
    return pipeline.Options(
        map_size=body['map_size'], relief=body['relief'], water=body['water'], forest=body['forest'],
        settlements=max(0, min(300, body['settlements'])), ruins=max(0, min(300, body['ruins'])), roads=body['roads'],
        realm=body['realm'], cave=body['cave'], atmosphere=body['atmosphere'], landform=body['landform'],
        look=body['look'], rock=body['rock'], signature=body.get('signature') or 'auto',
        farm_min=farm_min if farm_min == 'random' else max(1, min(10, farm_min)),
        landmass=body['landmass'], max_lairs=max(0, min(40, body['max_lairs'])),
        nests=nests if nests == 'auto' else max(0, min(8, nests)), max_nests=max(0, min(8, body['max_nests'])),
        towers=towers if towers == 'auto' else max(0, min(16, towers)), cave_rules=bool(body.get('cave_rules', True)),
        ai_expansion=body['ai_expansion'], underdog=body['underdog'], base_layout=body.get('base_layout') or 'auto',
        geography=max(0, min(100, body['geography'])),
        camera_height=float(max(200.0, min(2000.0, camera))) if camera else None)


def forge(body):
    """The map for a request (GenerateRequest.model_dump()), its settings line added. Raises BadRequest."""
    from companion import maps_library
    from companion.generation import lairs as lairs_module
    check(body)
    try:
        drawn = Polygon(body['polygon'])
        if not drawn.is_valid or drawn.area <= 0:
            drawn = drawn.buffer(0)
        result = pipeline.generate(
            drawn, player_count=body['player_count'], teams=body['teams'], width=body.get('width'),
            height=body.get('height'), lair_requests=body['lair_requests'], site_requests=body['site_requests'],
            fairness=body['fairness'], seed=body['seed'], options=options(body),
            symmetry=dict(terrain=body['terrain_symmetry'], bases=body['base_symmetry'],
                          lairs=body['lair_symmetry'], sites=body['site_symmetry']))
    except (ValueError, lairs_module.guardrails.GuardrailViolation) as error:
        raise BadRequest(str(error))
    # The map remembers how it was made (map.ini comment), so Your maps can forge again from it later -
    # even from a copy a friend was sent.
    made = {k: v for k, v in body.items() if k not in ('width', 'height')}
    made.update(seed=result.seed, version=1)
    result.ini += maps_library.settings_line(made)
    return result
