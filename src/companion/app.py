"""FastAPI app: local-only companion for generating BFME2 skirmish maps.

Settings for the install-path override (the AIO launcher may not sit where
the toolkit's own registry/ProgramFiles detection expects), the Create ->
Save/Run/Discard flow, and the canvas-drawing GUI.
"""
import io
import shutil
import threading
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from shapely.geometry import Polygon

from companion import config
from companion.generation import lairs as lairs_module
from companion.generation import capturable_sites as sites_module
from companion.generation import pipeline

app = FastAPI(title='BFME2 Map Companion')


@app.on_event('startup')
def _prewarm_caches():
    """vegetation.scatter()'s per-region template lookup (biomes.library's
    resolve_vegetation/resolve_scenery) and minimap.render() both depend on
    toolkit indexes (render.catalog's object index, mapkit.graphics'
    Templates) that are expensive to build the first time they're used in a
    process - the catalog index in particular rebuilds from scratch (its own
    on-disk cache's stamp didn't match in testing here) and took minutes, not
    seconds. Both are lru_cache'd at module level, so paying that cost once
    here means the first real Create click is never the one that eats it."""
    def warm():
        from companion.biomes.library import _catalog_index
        try:
            _catalog_index()
        except Exception:
            pass
    threading.Thread(target=warm, daemon=True).start()

WEB_DIR = Path(__file__).parent / 'web'
app.mount('/static', StaticFiles(directory=WEB_DIR / 'static'), name='static')
templates = Jinja2Templates(directory=WEB_DIR / 'templates')

# project_id -> {'result': pipeline.GenerationResult, 'dir': Path}
_PROJECTS: dict[str, dict] = {}


@app.get('/')
def index(request: Request):
    return templates.TemplateResponse(request, 'index.html', {})


class Settings(BaseModel):
    game_dir_override: str | None = None
    user_maps_override: str | None = None
    camera_height: float = 560.0


GUIDE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Map Forge guide</title><style>
body{margin:0;padding:2rem 2.5rem 4rem;background:#1b1813;color:#e9dfc7;font:15px/1.6 system-ui,sans-serif;max-width:60rem}
h1,h2,h3{font-family:Georgia,serif;font-weight:normal;color:#e2bf6a}h1{font-size:1.9rem}h2{margin-top:2.2rem;
border-bottom:1px solid #3a3326;padding-bottom:.3rem}a{color:#e2bf6a}code{background:#2a251c;padding:.05rem .3rem;
border-radius:4px}table{border-collapse:collapse;width:100%;margin:.6rem 0}th,td{border:1px solid #3a3326;
padding:.45rem .6rem;text-align:left;vertical-align:top}th{background:#2a251c}hr{border:0;border-top:1px solid #3a3326}
</style></head><body>%s</body></html>"""


def _guide_file():
    import sys as _sys
    for base in (Path(__file__).resolve().parents[2], Path(getattr(_sys, '_MEIPASS', '.'))):
        path = base / 'docs' / 'USER_GUIDE.md'
        if path.exists():
            return path
    return None


@app.get('/guide', response_class=HTMLResponse)
def guide():
    """The user guide (docs/USER_GUIDE.md), shown inside the app."""
    path = _guide_file()
    if path is None:
        raise HTTPException(404, 'The guide is missing from this install')
    import markdown
    body = markdown.markdown(path.read_text(encoding='utf-8'), extensions=['tables', 'toc'])
    return GUIDE_PAGE.replace("%s", body, 1)


@app.get('/api/settings')
def get_settings() -> Settings:
    return Settings(**config.load())


@app.put('/api/settings')
def put_settings(settings: Settings) -> Settings:
    config.save(settings.model_dump())
    return settings


@app.get('/api/status')
def status():
    """Whether the vendored toolkit can see the game install and has its
    data extracted (`ready`), and which Maps folder maps will install into."""
    found, error_message, ready = None, None, False
    try:
        from mapworkshop import game
        found = game.find()
        ready = bool(found) and game.extracted(found)
        if found and not ready:
            error_message = 'Found the game, but its data has not been read yet - click Set up.'
    except Exception as error:
        error_message = str(error)
    return {
        'game_dir': str(found) if found else None,
        'ready': ready,
        'game_dir_error': error_message,
        'user_maps_dir': str(config.user_maps_dir()),
        'camera_height': config.load().get('camera_height', 560.0),
    }


class SetupRequest(BaseModel):
    game_dir: str


@app.post('/api/setup', response_class=PlainTextResponse)
def setup_game(req: SetupRequest):
    """First-run setup for a freshly-downloaded copy of this app: point it at
    a real BFME2 install folder once, and it extracts that install's own
    data (object templates, INI rules, stock maps) the generator needs -
    the same thing `mw setup --game <path>` does on the command line, called
    directly here so the GUI doesn't need a separate CLI step. Reads only
    the local folder given - no network access (see the plan's "no internet
    needed" finding)."""
    from mapworkshop import game
    try:
        folder = game.setup(req.game_dir, progress=lambda *a: None)
    except Exception as error:
        raise HTTPException(400, str(error))
    return f'Found BFME2 at {folder} and extracted its data. Reloading...'


@app.get('/api/types')
def types():
    return {'lairs': list(lairs_module.LAIRS), 'sites': list(sites_module.CAPTURABLE_TYPES)}


@app.get('/api/regions')
def regions():
    """The regions the generator knows, for the GUI's quick-pick chips."""
    from companion.biomes.library import load_regions
    return [dict(id=r.id, name=r.display, color=r.color, center=list(r.center), radius=r.radius, lore=r.lore)
            for r in load_regions().values()]


class CoverageRequest(BaseModel):
    polygon: list[tuple[float, float]]


@app.post('/api/coverage')
def coverage(req: CoverageRequest):
    """How much of each region the drawn shape covers (the generator then
    samples one spot inside it, so a map leans on whichever covers most)."""
    if len(req.polygon) < 3:
        return []
    from companion.biomes import blend
    from companion.biomes.library import load_regions
    drawn = Polygon(req.polygon)
    if not drawn.is_valid or drawn.area <= 0:
        drawn = drawn.buffer(0)
    if drawn.area <= 0:
        return []
    known = load_regions()
    weights = blend.overlap_weights(drawn)
    total = sum(weights.values())
    out = [dict(id=k, name=known[k].display if k in known else 'The wilds', color=known[k].color if k in known else '#777',
                share=round(v / total, 3)) for k, v in sorted(weights.items(), key=lambda kv: -kv[1]) if v > 0]
    return out if total > 0 else []


@app.get('/api/schematic.png')
def schematic_png():
    from companion.biomes.schematic import render_schematic
    image = render_schematic()
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG', quality=85)  # photo-like parchment image - JPEG, not PNG, keeps this small
    buffer.seek(0)
    return StreamingResponse(buffer, media_type='image/jpeg')


class GenerateRequest(BaseModel):
    polygon: list[tuple[float, float]]
    player_count: int = 4
    teams: list[int] | None = None
    fairness: int = 85              # sets all four symmetry dials, for anything that doesn't send them
    terrain_symmetry: int | None = None
    base_symmetry: int | None = None
    lair_symmetry: int | None = None
    site_symmetry: int | None = None
    lair_requests: dict[str, int] = {}
    site_requests: dict[str, int] = {}
    width: int | None = None
    height: int | None = None
    seed: int | None = None
    # Landscape controls ("auto" = decided by the region under the sampled point).
    map_size: Literal['auto', 'small', 'medium', 'large', 'huge'] = 'auto'
    relief: Literal['auto', 'flat', 'rolling', 'hilly', 'mountainous'] = 'auto'
    water: Literal['auto', 'none', 'streams', 'rivers', 'braided', 'lakes', 'lake', 'pools', 'marsh'] = 'auto'
    forest: int | None = None
    settlements: int = 100
    ruins: int = 100
    roads: Literal['auto', 'roads', 'trails', 'none'] = 'auto'
    camera_height: float | None = None
    realm: Literal['auto', 'surface', 'underground'] = 'auto'
    cave: Literal['auto', 'abyss', 'lake', 'halls'] = 'auto'
    atmosphere: Literal['auto', 'clear', 'haze', 'rain', 'snow', 'dusk', 'shadow'] = 'auto'
    landform: Literal['auto', 'open', 'hill', 'basin', 'ridges', 'terraces', 'plateau', 'highground', 'canyon',
                      'crater', 'vales', 'dunes', 'drumlins', 'badlands'] = 'auto'


@app.post('/api/generate')
def generate(req: GenerateRequest):
    if len(req.polygon) < 3:
        raise HTTPException(400, 'A polygon needs at least 3 points')
    if not 2 <= req.player_count <= 8:
        raise HTTPException(400, 'player_count must be 2-8')
    try:
        drawn = Polygon(req.polygon)
        if not drawn.is_valid or drawn.area <= 0:
            drawn = drawn.buffer(0)
        camera = req.camera_height if req.camera_height else config.load().get('camera_height', 560.0)
        options = pipeline.Options(map_size=req.map_size, relief=req.relief, water=req.water,
                                   forest=req.forest, settlements=max(0, min(300, req.settlements)),
                                   ruins=max(0, min(300, req.ruins)), roads=req.roads,
                                   realm=req.realm, cave=req.cave, atmosphere=req.atmosphere,
                                   landform=req.landform,
                                   camera_height=float(max(200.0, min(2000.0, camera))))
        result = pipeline.generate(
            drawn, player_count=req.player_count, teams=req.teams, width=req.width, height=req.height,
            lair_requests=req.lair_requests, site_requests=req.site_requests,
            fairness=req.fairness, seed=req.seed, options=options,
            symmetry=dict(terrain=req.terrain_symmetry, bases=req.base_symmetry, lairs=req.lair_symmetry,
                          sites=req.site_symmetry))
    except (ValueError, lairs_module.guardrails.GuardrailViolation) as error:
        raise HTTPException(400, str(error))

    project_id = uuid.uuid4().hex
    project_dir = config.PROJECTS / project_id
    pipeline.save(result, project_dir)
    _PROJECTS[project_id] = {'result': result, 'dir': project_dir}

    stats = _stats(result)
    return {
        'project_id': project_id,
        'title': result.title,
        'preview_url': f'/api/projects/{project_id}/preview.png',
        'origin_url': f'/api/projects/{project_id}/origin.jpg',
        'minimap_url': f'/api/projects/{project_id}/minimap.png',
        'stats': stats,
        'summary': _summary(result),
        'warnings': result.warnings,
        'seed': result.seed,
    }


def _stats(result):
    lairs_placed = len(result.placed_lairs)
    sites_placed = len(result.placed_sites)
    lair_mix = {}
    for kind, *_ in result.placed_lairs:
        lair_mix[kind] = lair_mix.get(kind, 0) + 1
    site_mix = {}
    for kind, *_ in result.placed_sites:
        site_mix[kind] = site_mix.get(kind, 0) + 1
    per_base = [sum(1 for *_, s in result.farms if s == i) for i in range(len(result.starts))]
    features = {k: v for k, v in result.features.items()
                if v and k not in ('houses', 'atmosphere', 'realm', 'landform', 'waterform', 'set_pieces', 'planned')}
    water = ', '.join(f"{r['kind']} ({round(r['width'])} wide)" for r in result.placed_rivers) or 'none'
    checks = result.checks
    veg = result.vegetation
    lines = [
        'Region mix: ' + ', '.join(f'{k} {round(v * 100)}%' for k, v in sorted(result.profile.weights.items(), key=lambda kv: -kv[1])),
        f'Lairs: {lairs_placed} ({", ".join(f"{k} x{v}" for k, v in lair_mix.items()) or "none"})',
        f'Capturable sites: {sites_placed} ({", ".join(f"{k} x{v}" for k, v in site_mix.items()) or "none"})',
        f'AI farm sites per base: {", ".join(map(str, per_base))}',
        f'Water: {water}',
        'Features: ' + (', '.join(f'{k} x{v}' for k, v in features.items()) or 'none')
        + (f" ({result.features.get('houses')} houses)" if result.features.get('houses') else ''),
        f"Realm: {result.features.get('realm', 'surface')}, landform: {result.features.get('landform', 'open')}, "
        f"atmosphere: {result.features.get('atmosphere', 'clear')}",
        f"Roads: {result.roads.get('road') or 'footpaths'} - {result.roads.get('road_segments', 0)} road and "
        f"{result.roads.get('trail_segments', 0)} trail segments",
        f"Vegetation: {veg.get('tree_buffer', 0)} trees, {veg.get('shrub_buffer', 0)} shrubs "
        f"(game limits 1,200 / 2,000), {veg.get('BoulderGroups', 0)} boulder groups",
        f"Playability: bases connected {'yes' if checks.get('starts_connected') else 'NO'}, "
        f"buildable near bases {round(checks.get('start_buildable', 0) * 100)}%"
        + (f", territory balance within {round(checks['territory_spread'] * 100)}%" if 'territory_spread' in checks else ''),
        f'Seed: {result.seed}',
    ]
    return lines


def _summary(result):
    """The same facts as _stats, structured for the GUI's cards."""
    from companion.biomes.library import load_regions
    known = load_regions()
    checks = result.checks
    lair_mix, site_mix = {}, {}
    for kind, *_ in result.placed_lairs:
        lair_mix[kind] = lair_mix.get(kind, 0) + 1
    for kind, *_ in result.placed_sites:
        site_mix[kind] = site_mix.get(kind, 0) + 1
    feats = {k: v for k, v in result.features.items()
             if isinstance(v, int) and v and k not in ('houses', 'set_pieces')}
    veg = result.vegetation
    amb = veg.get('ambience') or {}
    return dict(
        regions=[dict(id=k, name=known[k].display if k in known else 'The wilds',
                      color=known[k].color if k in known else '#777', share=round(v, 3))
                 for k, v in sorted(result.profile.weights.items(), key=lambda kv: -kv[1])],
        players=len(result.starts),
        farms_per_base=[sum(1 for *_, s in result.farms if s == i) for i in range(len(result.starts))],
        lairs=lair_mix, sites=site_mix, features=feats, houses=result.features.get('houses', 0),
        planned=result.features.get('planned', {}),
        landform=result.features.get('landform', 'open'), realm=result.features.get('realm', 'surface'),
        waterform=result.features.get('waterform', 'auto'), set_pieces=result.features.get('set_pieces', 0),
        atmosphere=result.features.get('atmosphere', 'clear'),
        water=[dict(kind=r['kind'], width=round(r['width'])) for r in result.placed_rivers],
        lakes=len(getattr(result, 'lakes', []) or []),
        road=result.roads.get('road'), road_segments=result.roads.get('road_segments', 0),
        trail_segments=result.roads.get('trail_segments', 0),
        trees=veg.get('tree_buffer', 0), shrubs=veg.get('shrub_buffer', 0),
        sounds=amb.get('sounds', 0), sound_bed=amb.get('stream'), crows=amb.get('crows', 0),
        connected=bool(checks.get('starts_connected')), buildable=checks.get('start_buildable', 0),
        territory_spread=checks.get('territory_spread'), unreachable_farms=checks.get('farm_sites_unreachable', 0),
        seed=result.seed,
    )


def _get_project(project_id: str) -> dict:
    project = _PROJECTS.get(project_id)
    if project is None:
        raise HTTPException(404, 'No such project (it may have been discarded, or the server restarted)')
    return project


@app.get('/api/projects/{project_id}/preview.png')
def project_preview(project_id: str):
    project = _get_project(project_id)
    path = project['dir'] / 'preview.png'
    if not path.exists():
        raise HTTPException(404, 'No preview for this project')
    return FileResponse(path, media_type='image/png')


@app.get('/api/projects/{project_id}/minimap.png')
def project_minimap(project_id: str):
    project = _get_project(project_id)
    path = project['dir'] / 'minimap.png'
    if not path.exists():
        raise HTTPException(404, 'No minimap for this project')
    return FileResponse(path, media_type='image/png')


@app.get('/api/projects/{project_id}/origin.jpg')
def project_origin(project_id: str):
    project = _get_project(project_id)
    path = project['dir'] / 'origin.jpg'
    if not path.exists():
        raise HTTPException(404, 'No origin image for this project')
    return FileResponse(path, media_type='image/jpeg')


class InstallRequest(BaseModel):
    name: str | None = None


def _apply_name(project, name):
    """Rename a generated map before installing: its in-game title (WorldInfo
    mapName) and its file/folder name, rewriting the project's files."""
    from mapworkshop.mapkit import blank
    from companion.generation import naming
    result = project['result']
    name = naming.clean(name or '')
    if not name or name == result.title:
        return
    if not any(c.isalnum() for c in name):
        raise HTTPException(400, 'The name needs at least one letter or digit.')
    blank.set_world(result.map, mapName=name)
    result.title = name
    for old in project['dir'].glob('*'):
        if old.suffix.lower() in ('.map', '.tga') or old.name == 'map.ini':
            old.unlink()
    pipeline.save(result, project['dir'])


@app.get('/api/projects/{project_id}/suggest-name')
def suggest_name(project_id: str):
    """A fresh random title in the tongue of the map's own regions."""
    import random as _random
    from companion.generation import naming
    project = _get_project(project_id)
    return {'name': naming.generate_title(project['result'].profile.weights, seed=_random.randrange(1 << 30))}


@app.post('/api/projects/{project_id}/save', response_class=PlainTextResponse)
def project_save(project_id: str, req: InstallRequest | None = None):
    project = _get_project(project_id)
    _apply_name(project, req.name if req else None)
    result = project['result']
    from companion.bridge import build
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    try:
        target = build.install(project['dir'], native_name)
    except Exception as error:
        raise HTTPException(500, f'Install failed: {error}')
    return (f'Installed "{result.title}" to {target}. It appears in the skirmish map list the next time BFME2 '
            f'scans its Maps folder (usually when you open the skirmish lobby).')


@app.post('/api/projects/{project_id}/run', response_class=PlainTextResponse)
def project_run(project_id: str, req: InstallRequest | None = None):
    """Best-effort: install the map, then launch the game. Full auto-launch-
    into-skirmish (mw play's native hooks) is untested from this sandbox -
    see the plan's Milestone 1 note that this needs verifying on the real
    Windows machine. Falls back to "installed, launch manually" on any
    native-launch failure rather than silently doing nothing."""
    project = _get_project(project_id)
    _apply_name(project, req.name if req else None)
    result = project['result']
    from companion.bridge import build
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    try:
        target = build.install(project['dir'], native_name)
    except Exception as error:
        raise HTTPException(500, f'Install failed: {error}')
    try:
        from mapworkshop import game
        game.launch()
        return f'Installed to {target} and launched BFME2 - start a skirmish and select "{result.title}" from the map list.'
    except Exception as error:
        return f'Installed to {target}, but could not launch BFME2 automatically ({error}) - start it manually and select "{result.title}" from the skirmish map list.'


SHARE_README = r"""{title}
{line}

A map made with BFME2 Map Forge.

To install: unzip this file into your BFME2 Maps folder, so that you get

    %APPDATA%\My Battle for Middle-earth II Files\Maps\{folder}\{folder}.map

(paste %APPDATA% into the Explorer address bar to get there). It appears in
the skirmish map list the next time the game scans its maps.

Playing online: when every player already has the map, the game doesn't need
to transfer it - BFME2's own map transfer often stalls for the player in the
slot directly under the host. If you do rely on the transfer, put a CPU (or
leave it closed) in the slot under the host and have the others join below it.
"""


@app.get('/api/projects/{project_id}/download')
def project_download(project_id: str, name: str | None = None):
    """The map's folder as a .zip to send to the other players, so nobody
    depends on the game's map transfer (see SHARE_README)."""
    import zipfile
    project = _get_project(project_id)
    _apply_name(project, name)
    result = project['result']
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(project['dir'].iterdir()):
            if path.suffix.lower() in ('.map', '.tga', '.str') or path.name == 'map.ini':
                archive.write(path, f'{native_name}/{path.name}')
        readme = SHARE_README.format(title=result.title, line='=' * len(result.title), folder=native_name)
        archive.writestr('README.txt', readme.replace(chr(10), chr(13) + chr(10)))    # Windows line endings
    buffer.seek(0)
    return StreamingResponse(buffer, media_type='application/zip',
                             headers={'Content-Disposition': f'attachment; filename="{native_name}.zip"'})


@app.delete('/api/projects/{project_id}', response_class=PlainTextResponse)
def project_discard(project_id: str):
    project = _PROJECTS.pop(project_id, None)
    if project is None:
        raise HTTPException(404, 'No such project')
    shutil.rmtree(project['dir'], ignore_errors=True)
    return 'Discarded.'
