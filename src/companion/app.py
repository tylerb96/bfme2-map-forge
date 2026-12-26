"""FastAPI app: local-only companion for generating BFME2 skirmish maps.

Settings for the install-path override (the AIO launcher may not sit where
the toolkit's own registry/ProgramFiles detection expects), the Create ->
Save/Run/Discard flow, and the canvas-drawing GUI.
"""
import atexit
import io
import random
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from shapely.geometry import Polygon

from companion import config
from companion.generation import lairs as lairs_module
from companion.generation import capturable_sites as sites_module
from companion.generation import naming, pipeline

app = FastAPI(title='BFME2 Map Forge')
# The app serves only this PC: answer only requests addressed to it, so a web
# page elsewhere can't reach the local server by pointing its own domain name
# at 127.0.0.1 (DNS rebinding) to change settings or install maps.
from starlette.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])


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
    from companion import __version__
    return templates.TemplateResponse(request, 'index.html', {'version': __version__})


class Settings(BaseModel):
    game_dir_override: str | None = None
    user_maps_override: str | None = None
    camera_height: float | None = None
    auto_install: bool = False
    studio_editor_enabled: bool = True
    ui_scale: str = 'auto'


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
    data = settings.model_dump()
    if 'auto_install' not in settings.model_fields_set:
        data.pop('auto_install')     # a save that doesn't mention it keeps the player's choice
    if 'studio_editor_enabled' not in settings.model_fields_set:
        data.pop('studio_editor_enabled')
    if 'ui_scale' not in settings.model_fields_set:
        data.pop('ui_scale')
    elif data.get('ui_scale') not in ('auto', '90', '100', '115', '130', '150', '175', '200'):
        data['ui_scale'] = 'auto'
    config.save(data)
    return Settings(**config.load())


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
        'version': __import__('companion').__version__,
        'game_dir_error': error_message,
        'user_maps_dir': str(config.user_maps_dir()),
        'camera_height': config.load().get('camera_height'),
        'studio_editor_enabled': bool(config.load().get('studio_editor_enabled', True)),
        'ui_scale': str(config.load().get('ui_scale') or 'auto'),
    }


_CHANGELOG_CACHE: dict[str, dict] = {}


def _fetch_release_notes(version: str | None = None) -> dict:
    """Fetch GitHub's latest release title & markdown body via updates.fetch_latest() (cached, fails quietly offline)."""
    from companion import updates
    key = str(version or 'latest').lstrip('v')
    if key in _CHANGELOG_CACHE:
        return dict(_CHANGELOG_CACHE[key])
    try:
        rel = updates.fetch_latest()
        if isinstance(rel, dict) and (rel.get('body') or rel.get('tag_name')):
            rel_ver = str(rel.get('tag_name') or key).lstrip('v')
            out = {
                'version': rel_ver,
                'title': str(rel.get('name') or rel.get('tag_name') or f'v{rel_ver}'),
                'body': str(rel.get('body') or '').strip(),
                'notes_url': str(rel.get('html_url') or updates.RELEASES_PAGE),
            }
            _CHANGELOG_CACHE[key] = out
            return dict(out)
    except Exception:
        pass
    return {'version': key, 'title': f'Map Forge v{key}', 'body': '', 'notes_url': updates.RELEASES_PAGE}


@app.get('/api/update')
def update_check():
    """Whether a newer release is out (asked of GitHub once per session;
    nothing found on any error), and whether this copy can install it."""
    from companion import __version__, updates
    info = updates.check()
    return {**info, 'current': __version__, 'can_install': bool(info.get('asset_url')) and updates.can_install(),
            'auto_install': bool(config.load().get('auto_install', False)), 'releases_url': updates.RELEASES_PAGE}


@app.post('/api/update/install', response_class=PlainTextResponse)
def update_install(request: Request):
    """Download the new installer, check it, persist the changelog for post-install popup,
    and start it silently; it closes this app and starts the new version."""
    from companion import updates
    if not request.headers.get('content-type', '').startswith('application/json'):
        raise HTTPException(415, 'Expected JSON')
    info = updates.check()
    if not info.get('available') or not info.get('asset_url'):
        raise HTTPException(409, 'No update to install')
    if not updates.can_install():
        raise HTTPException(409, 'Only the installed app updates itself - download the new version from the releases page')
    try:
        path = updates.download(info)
    except ValueError as error:
        raise HTTPException(502, f'Update refused: {error}')
    except Exception as error:
        raise HTTPException(502, f'Could not download the update ({error})')
    # Record changelog so the updated app shows an in-app What's New popup right after installing
    try:
        notes = _fetch_release_notes(info.get('version'))
        config.save({'pending_changelog': {
            'version': info['version'],
            'title': notes.get('title') or f"Map Forge v{info['version']}",
            'body': notes.get('body') or '',
            'notes_url': info.get('notes_url') or notes.get('notes_url') or updates.RELEASES_PAGE,
        }})
    except Exception:
        pass
    try:
        updates.launch_installer(path)
    except Exception as error:
        raise HTTPException(500, f'Could not start the installer ({error})')
    return f'Installing version {info["version"]} - Map Forge will close and show the changelog after restart.'


@app.get('/api/changelog')
def get_changelog(show_current: bool = False):
    """Return any pending post-update changelog to show in-app, or the current version's changelog on demand."""
    from companion import __version__, updates
    pending = config.load().get('pending_changelog')
    if isinstance(pending, dict) and pending.get('version'):
        ver = str(pending.get('version')).lstrip('v')
        body = str(pending.get('body') or '').strip()
        notes_url = str(pending.get('notes_url') or updates.RELEASES_PAGE)
        title = str(pending.get('title') or f'Map Forge v{ver}')
        if not body:
            fetched = _fetch_release_notes(ver)
            body = fetched.get('body') or ''
            title = fetched.get('title') or title
            notes_url = fetched.get('notes_url') or notes_url
        return {
            'pending': True,
            'version': ver,
            'current': __version__,
            'title': title,
            'body': body,
            'notes_url': notes_url,
        }
    if show_current:
        fetched = _fetch_release_notes(__version__)
        return {
            'pending': False,
            'version': __version__,
            'current': __version__,
            'title': fetched.get('title') or f'Map Forge v{__version__}',
            'body': fetched.get('body') or '',
            'notes_url': fetched.get('notes_url') or updates.RELEASES_PAGE,
        }
    return {'pending': False, 'version': __version__, 'current': __version__}


@app.post('/api/changelog/dismiss')
def dismiss_changelog():
    """Clear the post-install pending changelog flag once the user closes the popup."""
    config.save({'pending_changelog': None})
    return {'ok': True}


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


@app.get('/api/option-rules')
def option_rules_api():
    """Canonical War Table realm scopes & cross-option bindings from option_rules.py."""
    from companion import option_rules
    return option_rules.payload()


@app.get('/api/regions')
def regions():
    """The regions the generator knows, for the GUI's quick-pick chips."""
    from companion.biomes.library import load_regions
    return [dict(id=r.id, name=r.display, color=r.color, center=list(r.center), radius=r.radius, lore=r.lore)
            for r in load_regions().values()]


@app.get('/api/random-spot')
def random_spot():
    """The GUI's Random spot (blend.random_spot): mostly a region, each
    with the same chance; sometimes a borderland, now and then anywhere,
    and the wilds as often as any one region."""
    from companion.biomes import blend
    how, region, point = blend.random_spot()
    return dict(how=how, region=region, point=list(point))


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


@app.get('/api/whats-here')
def whats_here(x: float, y: float):
    """A short line on what lies around a spot on the board (biomes/geography.describe),
    shown under the spot so the player sees why Auto leans the way it does."""
    from companion.biomes import geography
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise HTTPException(400, 'x and y are board coordinates, 0-1')
    return {'text': geography.describe((x, y))}


@app.get('/api/schematic.png')
def schematic_png():
    """The War of the Ring board from the player's install (or the drawn
    fallback) with the region pins - the canvas the user picks a spot on."""
    from companion.biomes.schematic import render_schematic
    image = render_schematic()
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG', quality=85)  # painted board art - JPEG, not PNG, keeps this small
    buffer.seek(0)
    return StreamingResponse(buffer, media_type='image/jpeg')


class GenerateRequest(BaseModel):
    """What the page sends to forge a map; 'auto' leaves a choice to the
    region and the seed."""
    polygon: list[tuple[float, float]]
    player_count: int = 4
    teams: list[int] | None = None
    fairness: int = 60              # sets all four symmetry dials, for anything that doesn't send them (Balanced)
    terrain_symmetry: int | None = None
    base_symmetry: int | None = None
    lair_symmetry: int | None = None
    site_symmetry: int | None = None
    look: Literal['auto', 'mirrored', 'varied'] = 'auto'     # fair map: exact copies, or each share dressed its own way
    rock: Literal['auto', 'none', 'some', 'lots'] = 'auto'   # impassable rock composing the map
    farm_min: int | Literal['random'] = 6           # the fewest AI farm sites a base gets (1-10)
    landmass: Literal['auto', 'continent', 'island_realm', 'inland_sea', 'islands', 'island_chain',
                      'coast', 'isthmus', 'bay'] = 'auto'
    lair_requests: dict[str, int] = {}
    max_lairs: int = 16                             # Auto lair counts never exceed this
    nests: int | Literal['auto'] = 'auto'           # lair nests: by chance, or a number the player requires
    max_nests: int = 4                              # Auto never makes more nests than this
    towers: int | Literal['auto'] = 'auto'          # ruined towers to garrison: by chance, or a number
    cave_rules: bool = True                         # underground: siege needs a clear shot, sight shrinks in tunnels
    ai_expansion: bool = True                       # mark fortress sites for the computer players
    underdog: Literal['auto', 'none', 'some', 'lots'] = 'auto'   # uneven teams: help for the smaller side
    # where the bases stand: auto (by chance), a free-for-all pattern or a team pattern (pipeline.FFA_LAYOUTS / TEAM_LAYOUTS)
    base_layout: Literal['auto', 'ring', 'free', 'grid', 'dice', 'rows',
                         'arcs', 'front', 'staggered', 'corners', 'camps', 'mixed', 'crossed'] = 'auto'
    geography: int = 50                             # 0-100: how much Auto leans on what is around the spot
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
    signature: Literal['auto', 'more', 'none'] = 'auto'      # signature places and mountain holds
    camera_height: float | None = None
    realm: Literal['auto', 'surface', 'underground'] = 'auto'
    cave: Literal['auto', 'abyss', 'lake', 'halls'] = 'auto'
    atmosphere: Literal['auto', 'clear', 'haze', 'rain', 'snow', 'dusk', 'shadow'] = 'auto'
    landform: Literal['auto', 'open', 'hill', 'basin', 'ridges', 'terraces', 'plateau', 'highground', 'canyon',
                      'crater', 'vales', 'dunes', 'drumlins', 'badlands'] = 'auto'


_SINGLE_PROGRESS: dict[str, dict] = {}
_SINGLE_PROGRESS_LOCK = threading.Lock()


def _set_single_progress(progress_id: str, **fields):
    if not progress_id:
        return
    with _SINGLE_PROGRESS_LOCK:
        entry = _SINGLE_PROGRESS.setdefault(
            progress_id, {'state': 'forging', 'fraction': 0.03, 'stage': 'Raising the land'},
        )
        entry.update(fields)
        if len(_SINGLE_PROGRESS) > 24:
            for old_key in list(_SINGLE_PROGRESS.keys())[:-16]:
                _SINGLE_PROGRESS.pop(old_key, None)


@app.get('/api/generate/progress/{progress_id}')
async def generate_progress(progress_id: str):
    """Live stage + fraction for a single-map forge, matching the multi-map progress bars."""
    with _SINGLE_PROGRESS_LOCK:
        entry = _SINGLE_PROGRESS.get(progress_id)
        if entry is None:
            return {'state': 'forging', 'fraction': 0.03, 'stage': 'Raising the land'}
        return dict(entry)


@app.post('/api/generate')
def generate(req: GenerateRequest, request: Request):
    """Forge a map from the page's settings and keep it as a project the
    page can preview, rename, install or export."""
    from companion import forging
    progress_id = (request.headers.get('x-progress-id') or '').strip()
    prev_progress = pipeline.PROGRESS
    if progress_id:
        _set_single_progress(progress_id, state='forging', fraction=0.03, stage='Raising the land')

        def _report(fraction, label):
            base, sep, tried = str(label).partition(' (try ')
            stage = f'{base} - try {tried.rstrip(")")}' if sep else base
            _set_single_progress(
                progress_id,
                state='forging',
                fraction=round(max(0.03, min(0.96, float(fraction))), 3),
                stage=stage,
            )

        pipeline.PROGRESS = _report
    try:
        result = forging.forge(req.model_dump())
    except forging.BadRequest as error:
        if progress_id:
            _set_single_progress(progress_id, state='failed', fraction=1.0, stage='Failed')
        raise HTTPException(400, str(error))
    except Exception:
        if progress_id:
            _set_single_progress(progress_id, state='failed', fraction=1.0, stage='Failed')
        raise
    finally:
        if progress_id:
            pipeline.PROGRESS = prev_progress
    if progress_id:
        _set_single_progress(progress_id, state='forging', fraction=0.97, stage='Preparing preview & dossier')
    out = _register(result)
    if progress_id:
        _set_single_progress(progress_id, state='done', fraction=1.0, stage='Done')
    return out


def _taken_names():
    """naming.key of every map name in use: the Maps folder's maps and this session's forged maps."""
    taken = {naming.key(p['result'].title) for p in _PROJECTS.values() if p.get('result') is not None}
    try:
        taken |= {naming.key(d.name) for d in config.user_maps_dir().iterdir() if d.is_dir()}
    except OSError:
        pass
    return taken


def _project_payload(project_id, result):
    """JSON payload the Forged Maps Studio consumes for both forged and loaded custom maps."""
    has_origin = bool(getattr(result, 'has_origin', True))
    return {
        'project_id': project_id,
        'title': result.title,
        'description': getattr(result, 'description', ''),
        'preview_url': f'/api/projects/{project_id}/preview.png',
        'origin_url': f'/api/projects/{project_id}/origin.jpg' if has_origin else None,
        'minimap_url': f'/api/projects/{project_id}/minimap.png',
        'has_origin': has_origin,
        'custom': bool(getattr(result, 'custom', False)),
        'source': getattr(result, 'source', 'forged'),
        'library_folder': getattr(result, 'library_folder', None),
        'library_active': getattr(result, 'library_active', None),
        'recipe_settings': getattr(result, 'recipe_settings', None),
        'stats': _stats(result),
        'summary': _summary(result),
        'warnings': result.warnings,
        'seed': result.seed,
    }


def _register(result):
    """Keep a forged map as a project (pictures now, the game's files in the background) and give the page
    what it shows. The same for one map or several forged side by side."""
    project_id = uuid.uuid4().hex
    project_dir = config.PROJECTS / project_id
    taken = _taken_names()
    if naming.key(result.title) in taken:          # never the name of a map you already have, or forged today
        pipeline.name_and_describe(result, avoid=taken)
    _PROJECTS[project_id] = project = {'result': result, 'dir': project_dir}
    _save_project(project_id, project)
    return _project_payload(project_id, result)


def _register_custom(project_id, result, project_dir):
    """Register an inspected custom map (from Map Library or uploaded .zip/.map) in Forged Maps Studio."""
    done = threading.Event()
    done.set()
    _PROJECTS[project_id] = {'result': result, 'dir': project_dir, 'saved': done, 'custom': True}
    _LATEST['id'] = project_id
    _warm_scene3d(project_dir, result)
    _start_engine_view(project_dir)
    return _project_payload(project_id, result)


class BatchRequest(BaseModel):
    """Several maps at once: one request each (its own seed and, in random-spot mode, its own spot)."""
    requests: list[GenerateRequest]


@app.post('/api/generate/batch')
def generate_batch(req: BatchRequest):
    """Forge several maps side by side, as many at once as the cores and free memory allow (batch.py); poll
    /api/generate/batch/{id} for each as it is made."""
    from companion import batch, forging
    if not 1 <= len(req.requests) <= 10:
        raise HTTPException(400, 'Between 1 and 10 maps at a time')
    bodies = [r.model_dump() for r in req.requests]
    try:
        for body in bodies:
            forging.check(body)
    except forging.BadRequest as error:
        raise HTTPException(400, str(error))
    batch_id = batch.start(bodies, _register)
    return {'batch_id': batch_id, 'workers': batch.status(batch_id)['workers']}


@app.get('/api/generate/batch/{batch_id}')
def generate_batch_status(batch_id: str):
    from companion import batch
    st = batch.status(batch_id)
    if st is None:
        raise HTTPException(404, 'No such batch')
    return st


@app.post('/api/generate/batch/{batch_id}/stop')
def generate_batch_stop(batch_id: str):
    from companion import batch
    batch.stop(batch_id)
    return batch.status(batch_id) or {}


def _stats(result):
    """The result panel's summary of a forged map: what was placed, the
    fairness checks, and anything the generator had to warn about."""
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
                if v and k not in ('houses', 'atmosphere', 'realm', 'landform', 'waterform', 'set_pieces', 'planned',
                                   'rock', 'landmass', 'farm_min', 'width_cells', 'height_cells', 'camera_height', 'pocket')}
    water = ', '.join(f"{r['kind']} ({round(r['width'])} wide)" for r in result.placed_rivers) or 'none'
    checks = result.checks
    veg = result.vegetation
    weights = getattr(result.profile, 'weights', None) or {}
    w_cells = result.features.get('width_cells') or (round(result.extent[0] / 10) if result.extent and result.extent[0] else None)
    h_cells = result.features.get('height_cells') or (round(result.extent[1] / 10) if result.extent and result.extent[1] else None)
    first_line = (
        'Region mix: ' + ', '.join(f'{k} {round(v * 100)}%' for k, v in sorted(weights.items(), key=lambda kv: -kv[1]))
        if weights else f'Custom map: {w_cells} x {h_cells} playable cells, {len(result.starts)} player starts'
    )
    lines = [
        first_line,
        f'Lairs: {lairs_placed} ({", ".join(f"{k} x{v}" for k, v in lair_mix.items()) or "none"})',
        f'Capturable sites: {sites_placed} ({", ".join(f"{k} x{v}" for k, v in site_mix.items()) or "none"})',
        f'AI farm sites per base: {", ".join(map(str, per_base)) or "none"}',
        f'Water: {water}' + (f' ({len(getattr(result, "lakes", []) or [])} standing water areas)' if getattr(result, 'lakes', None) else ''),
        'Features: ' + (', '.join(f'{k} x{v}' for k, v in features.items()) or 'none')
        + (f" ({result.features.get('houses')} houses)" if result.features.get('houses') else ''),
        f"Realm: {result.features.get('realm', 'surface')}, landform: {result.features.get('landform', 'open')}, "
        f"land: {result.features.get('landmass', 'continent').replace('_', ' ')}, "
        f"atmosphere: {result.features.get('atmosphere', 'clear')}"
        + (f", camera height: {round(result.features['camera_height'])}" if result.features.get('camera_height') else ''),
        f"Roads: {result.roads.get('road') or 'footpaths'} - {result.roads.get('road_segments', 0)} road and "
        f"{result.roads.get('trail_segments', 0)} trail segments",
        f"Vegetation: {veg.get('tree_buffer', 0)} trees, {veg.get('shrub_buffer', 0)} shrubs "
        f"(game limits 1,200 / 2,000), {veg.get('BoulderGroups', 0)} boulder groups",
        f"Playability: bases connected {'yes' if checks.get('starts_connected') else 'NO'}, "
        f"buildable near bases {round(checks.get('start_buildable', 0) * 100)}%"
        + (f", income from the land within {round(checks['income_spread'] * 100)}%" if 'income_spread' in checks else
           f", territory balance within {round(checks['territory_spread'] * 100)}%" if 'territory_spread' in checks else ''),
        f'Seed: {result.seed}' if result.seed is not None else 'Source: Custom map file (no embedded forge seed)',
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
             if isinstance(v, int) and v and k not in ('houses', 'set_pieces', 'width_cells', 'height_cells', 'farm_min', 'pocket')}
    veg = result.vegetation
    amb = veg.get('ambience') or {}
    import math as _math
    weights = getattr(result.profile, 'weights', None) or {}
    w_cells = result.features.get('width_cells') or (round(result.extent[0] / 10) if result.extent and result.extent[0] else None)
    h_cells = result.features.get('height_cells') or (round(result.extent[1] / 10) if result.extent and result.extent[1] else None)
    farms_per = [sum(1 for *_, s in result.farms if s == i) for i in range(len(result.starts))]
    core_farms = checks.get('core_farms')
    if core_farms is None and result.starts:
        core_farms = [
            sum(1 for x, y, s in result.farms if s == i and _math.dist((x, y), result.starts[i]) < 1500.0)
            for i in range(len(result.starts))
        ]
    flow_info = checks.get('flow') if isinstance(checks.get('flow'), dict) else None
    front_info = flow_info.get('front') if flow_info and isinstance(flow_info.get('front'), dict) else None
    flow_summary = None
    if flow_info:
        flow_summary = dict(
            kind=flow_info.get('kind'),
            grade=flow_info.get('grade'),
            front_kind=front_info.get('kind') if front_info and not front_info.get('undone') else None,
            front_gaps=front_info.get('gaps') if front_info and not front_info.get('undone') else None,
        )
    return dict(
        regions=[dict(id=k, name=known[k].display if k in known else 'The wilds',
                      color=known[k].color if k in known else '#777', share=round(v, 3))
                 for k, v in sorted(weights.items(), key=lambda kv: -kv[1])],
        players=len(result.starts),
        width_cells=w_cells, height_cells=h_cells,
        camera_height=result.features.get('camera_height'),
        farms_per_base=farms_per,
        core_farms_per_base=core_farms or [],
        flow=flow_summary,
        falls=result.features.get('falls') or 0,
        extras=list(result.features.get('extras') or []),
        landform_spot=result.features.get('landform_spot'),
        lairs=lair_mix, sites=site_mix, features=feats, houses=result.features.get('houses', 0),
        planned=result.features.get('planned', {}),
        landform=result.features.get('landform', 'open'), realm=result.features.get('realm', 'surface'),
        waterform=result.features.get('waterform', 'auto'), set_pieces=result.features.get('set_pieces', 0),
        rock=result.features.get('rock', 'none'), farm_min=result.features.get('farm_min'),
        landmass=result.features.get('landmass', 'continent'), pocket=result.features.get('pocket', 0),
        origin=list(result.profile.origin) if getattr(result.profile, 'origin', None) else None,
        atmosphere=result.features.get('atmosphere', 'clear'),
        water=[dict(kind=r['kind'], width=round(r['width'])) for r in result.placed_rivers],
        lakes=len(getattr(result, 'lakes', []) or []),
        road=result.roads.get('road'), road_segments=result.roads.get('road_segments', 0),
        trail_segments=result.roads.get('trail_segments', 0),
        trees=veg.get('tree_buffer', 0), shrubs=veg.get('shrub_buffer', 0),
        sounds=amb.get('sounds', 0), sound_bed=amb.get('stream'), crows=amb.get('crows', 0),
        connected=bool(checks.get('starts_connected')), buildable=checks.get('start_buildable', 0),
        territory_spread=checks.get('territory_spread'), income_spread=checks.get('income_spread'),
        unreachable_farms=checks.get('farm_sites_unreachable', 0),
        seed=result.seed,
    )


_LATEST = {'id': None}


def _save_project(project_id, project):
    """Write the result page's pictures now and the game's files in the
    background: compressing the .map takes ~10 s that the page doesn't need
    to wait for. Everything that needs the .map waits for it (_map_ready);
    the 3D scene and the game view start once it is written."""
    result, folder = project['result'], project['dir']
    pipeline.save_pictures(result, folder)
    done = threading.Event()
    project['saved'] = done
    _LATEST['id'] = project_id

    def work():
        try:
            pipeline.save_map(result, folder, pack=_pack_in_worker)
        except Exception as error:          # reported by whatever needs the map
            project['save_error'] = error
        finally:
            done.set()
        if 'save_error' not in project and _LATEST['id'] == project_id and project_id in _PROJECTS:
            _warm_scene3d(folder, result)
            _start_engine_view(folder)
    threading.Thread(target=work, daemon=True).start()


_PACKER = {'pool': None, 'lock': threading.Lock()}


def _pack_in_worker(plain):
    """RefPack-compress a map in a worker process: the compressor is pure
    Python, and in a thread it would hold the interpreter and stall the
    server while the page loads the new map's pictures."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    from concurrent.futures.process import BrokenProcessPool
    from companion.bridge.refpack import exit_with_parent, pack_map
    with _PACKER['lock']:
        if _PACKER['pool'] is None:
            _PACKER['pool'] = ProcessPoolExecutor(1, mp_context=multiprocessing.get_context('spawn'),
                                                  initializer=exit_with_parent)
        pool = _PACKER['pool']
    try:
        return pool.submit(pack_map, plain).result()
    except (BrokenProcessPool, OSError):
        with _PACKER['lock']:
            _PACKER['pool'] = None
        return pack_map(plain)          # the worker died: do it here, slower but sure


def _stop_packer():
    pool = _PACKER['pool']
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)


atexit.register(_stop_packer)


def _stop_batches():
    from companion import batch
    batch.shutdown()


atexit.register(_stop_batches)


def _map_ready(project, timeout=180):
    """Wait for a project's .map to be written (see _save_project)."""
    done = project.get('saved')
    if done is not None and not done.wait(timeout):
        raise HTTPException(503, 'The map file is still being written - try again in a moment.')
    if project.get('save_error') is not None:
        raise HTTPException(500, f"Writing the map failed: {project['save_error']}")


def _get_project(project_id: str) -> dict:
    project = _PROJECTS.get(project_id)
    if project is None:
        raise HTTPException(404, 'No such project (it may have been discarded, or the server restarted)')
    return project


def _warm_scene3d(project_dir, result):
    """Build the 3D view's scene in the background right after Forge, so the
    3D tab opens at once (scene3d.cached builds it on demand otherwise)."""
    from companion import scene3d
    atmosphere = result.features.get('atmosphere')

    def build():
        try:
            scene3d.cached(project_dir, atmosphere)
        except Exception:
            pass                       # the tab builds it again and reports what went wrong
    threading.Thread(target=build, daemon=True).start()


def _start_engine_view(project_dir):
    """The game view's pictures (engine_view.py), started after the result is
    ready - in its own low-priority process, a newer map stopping it."""
    from companion import engine_view
    maps = sorted(Path(project_dir).glob('*.map'))
    if maps:
        try:
            engine_view.start(project_dir, maps[0])
        except Exception:
            pass                       # the tab reports the engine's state


def _stop_engine_view():
    from companion import engine_view
    engine_view.stop()
    engine_view.battle_data_stop()
    engine_view.stop_snapshot()


atexit.register(_stop_engine_view)      # the game view's job closes with the app


@app.post('/api/engine/get')
def engine_get():
    """Download and install the game engine view's engine (engine_install: the installer's engine, from this
    project's GitHub release, checked by its SHA-256); poll GET for progress."""
    import sys
    from companion import engine_install, engine_view
    if not getattr(sys, 'frozen', False):
        raise HTTPException(400, 'A development checkout uses the toolkit\'s own engine.')
    if engine_view.bundled_engine() is not None:
        return {'state': 'done', 'done': 0, 'total': 0, 'error': ''}
    engine_install.start(before_swap=engine_view.shutdown)
    return engine_install.progress()


@app.get('/api/engine/get')
def engine_get_progress():
    from companion import engine_install
    return engine_install.progress()


@app.post('/api/engine/get/cancel')
def engine_get_cancel():
    from companion import engine_install
    engine_install.cancel()
    return engine_install.progress()


@app.get('/api/engine/status')
def engine_status():
    """Whether the game view can be made on this computer, and what to do if not."""
    from companion import engine_view
    return engine_view.status()


@app.get('/api/projects/{project_id}/engine')
def project_engine(project_id: str):
    """The game view job's progress and its pictures; starts the job for a map
    forged before (or while the engine wasn't ready) when the tab asks."""
    from companion import engine_view
    project = _get_project(project_id)
    _map_ready(project)
    _flush_editor_if_dirty(project)
    data = engine_view.read(project['dir'])
    if data.get('state') in ('none', 'failed') and engine_view.status()['state'] == 'ready':
        _start_engine_view(project['dir'])
        data = engine_view.read(project['dir'])
    return data


@app.get('/api/projects/{project_id}/engine/{name}.png')
def project_engine_shot(project_id: str, name: str):
    from companion import engine_view
    if not re.fullmatch(r'[a-z0-9_]{1,24}', name):
        raise HTTPException(404, 'No such picture')
    project = _get_project(project_id)
    path = engine_view.folder(project['dir']) / f'{name}.png'
    if not path.is_file():
        raise HTTPException(404, 'No such picture')
    return FileResponse(path, media_type='image/png')


# The 3D view (web/static/view3d.js): the map's scene, read from the
# project's own .map, and the game's terrain textures from the player's
# install, cached in the app's data folder. Reads only; no network.
TEXTURE_CACHE = config.STORE / 'cache' / 'terrain-textures'


@app.get('/api/projects/{project_id}/scene3d')
def project_scene3d(project_id: str, response: Response):
    from companion import scene3d
    project = _get_project(project_id)
    _map_ready(project)
    edit_rev = int(project.get('_edit_rev', 0) or 0)
    map_obj = project['result'].map if edit_rev > 0 else None
    try:
        scene, _ = scene3d.cached(
            project['dir'], project['result'].features.get('atmosphere'),
            map_obj=map_obj, edit_rev=edit_rev,
        )
    except Exception as error:
        raise HTTPException(500, f'Could not make the 3D scene ({error})')
    response.headers['Cache-Control'] = 'no-store'
    return scene


@app.get('/api/projects/{project_id}/scene3d.bin')
def project_scene3d_data(project_id: str):
    from companion import scene3d
    project = _get_project(project_id)
    _map_ready(project)
    edit_rev = int(project.get('_edit_rev', 0) or 0)
    map_obj = project['result'].map if edit_rev > 0 else None
    try:
        _, path = scene3d.cached(
            project['dir'], project['result'].features.get('atmosphere'),
            map_obj=map_obj, edit_rev=edit_rev,
        )
    except Exception as error:
        raise HTTPException(500, f'Could not make the 3D scene ({error})')
    return FileResponse(path, media_type='application/octet-stream', headers={'Cache-Control': 'no-store'})


@app.get('/api/terrain-textures/{name}.jpg')
def terrain_texture(name: str):
    """One of the game's terrain textures (by the texture-class name a map's
    BlendTileData uses), from the player's install. The name is checked
    against a strict pattern and the install's own texture list."""
    from companion import scene3d
    try:
        path = scene3d.terrain_texture(name, TEXTURE_CACHE)
    except Exception as error:
        raise HTTPException(500, f'Could not read the texture ({error})')
    if path is None:
        raise HTTPException(404, 'No such terrain texture')
    return FileResponse(path, media_type='image/jpeg', headers={'Cache-Control': 'max-age=86400'})


@app.get('/api/projects/{project_id}/preview.png')
def project_preview(project_id: str):
    from companion import studio_editor
    project = _get_project(project_id)
    studio_editor.wait_preview(project)
    path = project['dir'] / 'preview.png'
    if not path.exists():
        raise HTTPException(404, 'No preview for this project')
    return FileResponse(path, media_type='image/png', headers={'Cache-Control': 'no-store'})


@app.get('/api/projects/{project_id}/overlay/{kind}.png')
def project_overlay(project_id: str, kind: str):
    """The plan with one overlay laid over it (overlays.py: buildable, walkable, elevation, water, pathing),
    read from the map itself; drawn once per project and kept beside the preview."""
    from PIL import Image
    from companion import overlays
    if kind not in overlays.KINDS:
        raise HTTPException(404, 'No such overlay')
    project = _get_project(project_id)
    path = project['dir'] / f'overlay_{kind}.png'
    if not path.exists():
        from companion import studio_editor
        studio_editor.wait_preview(project)
        preview = project['dir'] / 'preview.png'
        if not preview.exists():
            raise HTTPException(404, 'No preview for this project')
        try:
            with Image.open(preview) as image:
                overlays.render(image, project['result'].map, kind, result=project['result']).save(path)
        except Exception as error:
            raise HTTPException(500, f'Could not draw the overlay ({error})')
    return FileResponse(path, media_type='image/png', headers={'Cache-Control': 'no-store'})


@app.get('/api/projects/{project_id}/tactics')
def project_tactics(project_id: str):
    """Real walkable pathing & clash hotspot tactical analysis for a forged map."""
    from companion import overlays
    project = _get_project(project_id)
    try:
        return overlays.analyze_tactics(project['result'])
    except Exception as error:
        raise HTTPException(500, f'Could not analyze map tactics ({error})')


@app.get('/api/projects/{project_id}/minimap.png')
def project_minimap(project_id: str):
    project = _get_project(project_id)
    path = project['dir'] / 'minimap.png'
    if not path.exists():
        raise HTTPException(404, 'No minimap for this project')
    return FileResponse(path, media_type='image/png', headers={'Cache-Control': 'no-store'})


@app.get('/api/projects/{project_id}/origin.jpg')
def project_origin(project_id: str):
    project = _get_project(project_id)
    path = project['dir'] / 'origin.jpg'
    if not path.exists():
        raise HTTPException(404, 'No origin image for this project')
    return FileResponse(path, media_type='image/jpeg')


class InstallRequest(BaseModel):
    name: str | None = None
    groups: list[str] | None = None


def _apply_name(project, name):
    """Rename a generated map before installing: its in-game title (WorldInfo
    mapName) and its file/folder name, rewriting the project's files."""
    from mapworkshop.mapkit import blank
    from companion.generation import naming
    _map_ready(project)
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


LAIR_NAMES = {
    'WargLair': 'Warg lair', 'CaveTrollLair': 'Cave-troll lair', 'CaveTrollLairSnow': 'Snow-troll lair',
    'BarrowWightLair': 'Barrow-wight lair', 'SpiderLair': 'Spider lair', 'FireDrakeLair': 'Fire-drake lair',
    'MoriarGoblinLair': 'Goblin lair', 'MoriarGoblinLairSnow': 'Snow-goblin lair',
}
SITE_NAMES = {
    'Outpost': ('Outpost', 'A capturable outpost: send a unit to take it.'),
    'Inn': ('Inn', 'A capturable inn: send a unit to take it.'),
    'SignalFire': ('Signal fire', 'A capturable signal fire: send a unit to take it.'),
    'ShipWright': ('Port (ShipWright)', 'A capturable port on the lake shore: take it to build ships.'),
    'RuinedTower': ('Ruined Watchtower', 'A garrisonable neutral watchtower: garrison it with infantry and it fires at nearby enemies.'),
    'RuinedTowerSnow': ('Ruined Watchtower (Snow)', 'A garrisonable neutral watchtower: garrison it with infantry and it fires at nearby enemies.'),
}
PLACE_NAMES = {
    'settlement': ('Hamlet', 'Houses and fields - scenery.'),
    'camp': ('Camp', 'Tents and a campfire - scenery.'),
    'ruin': ('Ruins', 'Old stonework on a rise - scenery.'),
    'monument': ('Monument', 'A standing monument - scenery (the largest is the map\'s landmark).'),
    'battlefield': ('Old battlefield', 'Wreckage of an old fight along the road - scenery.'),
}
PLAYER_NAMES = ['Red', 'Blue', 'Green', 'Yellow', 'Purple', 'Teal', 'Orange', 'White']


def _markers(result):
    """Everything on the plan a player may want to know about, for the
    GUI's hover details: kind, name, a line of detail, and its position as
    a fraction of the plan (0-1, top-left origin, as the image is drawn)."""
    import math
    ex, ey = result.extent if result.extent and result.extent[0] else (1.0, 1.0)
    starts = result.starts

    def pos(x, y):
        return round(x / ex, 5), round(1 - y / ey, 5)

    def nearest_base(x, y):
        if not starts:
            return None, 0.0
        d, i = min((math.dist((x, y), s), i) for i, s in enumerate(starts))
        return i, d

    def who(i):
        return f'Player {i + 1} ({PLAYER_NAMES[i % len(PLAYER_NAMES)].lower()} on the plan)'

    out = []
    farms = [sum(1 for *_, s in result.farms if s == i) for i in range(len(starts))]
    for i, (x, y) in enumerate(starts):
        others = [math.dist((x, y), s) for k, s in enumerate(starts) if k != i]
        lairs_near = [math.dist((x, y), (lx, ly)) for _, lx, ly, _ in result.placed_lairs]
        bits = [f'{farms[i]} AI farm sites']
        if lairs_near:
            bits.append(f'nearest lair {round(min(lairs_near)):,} away')
        if others:
            bits.append(f'nearest enemy fortress {round(min(others)):,} away')
        out.append(dict(kind='base', name=f"{who(i)}'s fortress", detail=' · '.join(bits), at=pos(x, y), r=0))
    for kind, x, y, _ in result.placed_lairs:
        i, d = nearest_base(x, y)
        closest = f' Closest fortress: {who(i)}, {round(d):,} away.' if i is not None else ''
        out.append(dict(kind='lair', name=LAIR_NAMES.get(kind, kind),
                        detail=f'Neutral creeps guard it.{closest}',
                        at=pos(x, y), r=0))
    for kind, x, y, *_ in result.placed_sites:
        name, what = SITE_NAMES.get(kind, (kind, 'A capturable site.'))
        i, d = nearest_base(x, y)
        closest = f' Closest fortress: {who(i)}, {round(d):,} away.' if i is not None else ''
        out.append(dict(kind='site', name=name, detail=f'{what}{closest}',
                        at=pos(x, y), r=0))
    for x, y, s in result.farms:
        owner_txt = f'Where the computer player {who(s)} builds a farm.' if starts else 'AI farm site marker.'
        out.append(dict(kind='farm', name='AI farm site', detail=owner_txt,
                        at=pos(x, y), r=0))
    for kind, x, y in result.places:
        name, what = PLACE_NAMES.get(kind, (kind.title(), 'Scenery.'))
        out.append(dict(kind='place', name=name, detail=what, at=pos(x, y), r=0))
    for x, y in result.fords:
        out.append(dict(kind='ford', name='Ford', detail='Shallow water where the road crosses: armies can wade here.',
                        at=pos(x, y), r=0))

    # Editor-placed bridges, garrisonable towers, landmarks/assets, and curated scene groups
    if getattr(result, 'map', None) is not None:
        from companion import studio_editor as _se, studio_terrain as _st
        asset_meta = _se.SINGLE_ASSET_BY_TEMPLATE
        site_coords = [(float(sx), float(sy)) for _, sx, sy, *_ in result.placed_sites]
        scene_clusters: dict[str, list[tuple[float, float]]] = {}
        for o in result.map.objects():
            tpl = o.get('template', '')
            ox, oy = float(o.get('x', 0.0)), float(o.get('y', 0.0))
            if not (0.0 <= ox <= ex and 0.0 <= oy <= ey):
                continue
            props = {p[0]: p[2] for p in o.get('properties', ())}
            layer = str(props.get('objectLayer') or '')
            if layer.startswith('SceneGrp:'):
                scene_clusters.setdefault(layer[9:], []).append((ox, oy))
                continue
            if tpl in _st.BRIDGE_KITS:
                kit = _st.BRIDGE_KITS[tpl]
                sc = float(props.get('objectPrototypeScale', 1.0) or 1.0)
                blen = round(kit['length'] * sc)
                bwid = round(kit['width'] * sc)
                out.append(dict(
                    kind='place',
                    name=kit.get('label') or tpl,
                    detail=f'Walkable bridge ({blen}×{bwid} u) — armies cross freely here.',
                    at=pos(ox, oy), r=0,
                ))
            elif tpl in _se.GARRISON_TEMPLATES:
                if all(math.hypot(ox - sx, oy - sy) > 25.0 for sx, sy in site_coords):
                    name, what = SITE_NAMES.get(tpl, (tpl, 'A garrisonable neutral tower.'))
                    i, d = nearest_base(ox, oy)
                    closest = f' Closest fortress: {who(i)}, {round(d):,} away.' if i is not None else ''
                    out.append(dict(kind='site', name=name, detail=f'{what}{closest}', at=pos(ox, oy), r=0))
                    site_coords.append((ox, oy))
            elif layer in ('EditorAsset', 'Landmarks'):
                meta = asset_meta.get(tpl)
                if meta:
                    aname = meta['label']
                    adetail = f"{meta['category']} — placed on the map."
                else:
                    aname = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', tpl.replace('_', ' ')).strip()
                    adetail = 'Placed landmark / prop.'
                out.append(dict(kind='place', name=aname, detail=adetail, at=pos(ox, oy), r=0))

        ed_scenes = getattr(result, 'editor_scenes', None) or {}
        for gid, pts in scene_clusters.items():
            cx = sum(px for px, _ in pts) / len(pts)
            cy = sum(py for _, py in pts) / len(pts)
            meta_s = ed_scenes.get(gid) or {}
            sname = meta_s.get('label') or 'Curated Scene'
            skind = meta_s.get('kind') or 'scenery'
            n_pcs = len(pts)
            out.append(dict(
                kind='place',
                name=sname,
                detail=f'Stamped {skind} scene ({n_pcs} piece{"s" if n_pcs != 1 else ""}).',
                at=pos(cx, cy), r=0,
            ))
    for lake in result.lakes:
        x, y = lake['center']
        if lake.get('moat'):
            name, what = 'Moat', 'Deep water round the central hill; a causeway faces every fortress.'
        elif lake.get('tarn'):
            name, what = 'Tarn', 'A small deep pool where a stream rises or ends.'
        else:
            name, what = 'Lake', 'Deep water - only the narrow shore can be waded.'
        mask = lake.get('mask')
        if mask is not None:
            # A lake shaped by the land: hover points over its real water.
            import numpy as np
            b = (mask.shape[0] - round(ey / 10)) // 2
            rows, cols = np.nonzero(mask[::15, ::15])
            name = 'Great lake' if 'great' in lake.get('shape', '') else 'Lake'
            for rr, cc in zip(rows, cols):
                wx, wy = (cc * 15 - b) * 10.0, (rr * 15 - b) * 10.0
                out.append(dict(kind='water', name=name, detail=what, at=pos(wx, wy), r=round(110 / ex, 5)))
            continue
        out.append(dict(kind='water', name=name, detail=what, at=pos(x, y), r=round(lake['radius'] / ex, 5),
                        ring=round(lake['scan_from'] / ex, 5) if lake.get('moat') else None))
    for river in result.placed_rivers:
        name, what = {
            'stream': ('Stream', 'Shallow: armies can wade it anywhere.'),
            'braided': ('Braided river', 'Shallow channels over gravel: wadeable almost anywhere.'),
        }.get(river['kind'], ('River', 'Deep: armies cross only at the fords where the roads meet it.'))
        line = river['line']
        for k in range(0, len(line), max(1, len(line) // 40)):
            x, y = line[k]
            if 0 <= x <= ex and 0 <= y <= ey:
                out.append(dict(kind='water', name=name, detail=what, at=pos(x, y), r=round(river['width'] / 2 / ex, 5)))
    return out


@app.get('/api/projects/{project_id}/markers')
def project_markers(project_id: str):
    return _markers(_get_project(project_id)['result'])


@app.get('/api/projects/{project_id}/suggest-name')
def suggest_name(project_id: str):
    """A fresh title for this map: in the tongue of its regions, fitting its land and water, not in use."""
    import random as _random
    from companion.generation import naming
    project = _get_project(project_id)
    result = project['result']
    seed = _random.randrange(1 << 30)
    weights = getattr(result.profile, 'weights', None) or {'neutral': 1.0}
    if getattr(result, 'facts', None):              # a name that fits this map (describe.facts), not yet in use
        return {'name': naming.title_for(result.facts, weights, seed, avoid=_taken_names())}
    return {'name': naming.generate_title(weights, seed=seed)}


def _flush_editor_if_dirty(project):
    """RefPack-compress and re-bake minimap TGAs if this Studio map was edited."""
    if project.get('editor_dirty'):
        from companion import studio_editor
        studio_editor.flush_to_disk(project, pack=_pack_in_worker)


@app.post('/api/projects/{project_id}/save', response_class=PlainTextResponse)
def project_save(project_id: str, req: InstallRequest | None = None):
    project = _get_project(project_id)
    _flush_editor_if_dirty(project)
    result = project['result']
    if project.get('custom'):
        from companion import maps_library
        target_name = (req.name or '').strip() if req and req.name else result.title
        try:
            target = maps_library.install_studio_copy(config.user_maps_dir(), project['dir'], target_name)
            maps_library.remove_inactive_shadow(target.name)
        except maps_library.MapError as error:
            raise HTTPException(400, str(error))
        except Exception as error:
            raise HTTPException(500, f'Install failed: {error}')
        return (f'Installed "{target.name}" to {target}. It appears in the skirmish map list the next time BFME2 '
                f'scans its Maps folder.')
    _apply_name(project, req.name if req else None)
    from companion import maps_library
    from companion.bridge import build
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    try:
        target = build.install(project['dir'], native_name)
        maps_library.remove_inactive_shadow(target.name)
    except Exception as error:
        raise HTTPException(500, f'Install failed: {error}')
    return (f'Installed "{result.title}" to {target}. It appears in the skirmish map list the next time BFME2 '
            f'scans its Maps folder (usually when you open the skirmish lobby).')


@app.post('/api/projects/{project_id}/save-later', response_class=PlainTextResponse)
def project_save_later(project_id: str, req: InstallRequest | None = None):
    """Save a forged or uploaded map directly to Map Forge's local PC vault
    (Stored on PC) without installing it into BFME2's live Maps folder."""
    from companion import maps_library
    project = _get_project(project_id)
    _flush_editor_if_dirty(project)
    result = project['result']
    is_custom = bool(project.get('custom'))
    if not is_custom:
        _apply_name(project, req.name if req else None)
        target_name = result.title
    else:
        target_name = (req.name or '').strip() if req and req.name else result.title
    try:
        target = maps_library.store_for_later(config.user_maps_dir(), project['dir'], target_name, is_custom=is_custom)
        if req and req.groups:
            for gid in req.groups:
                maps_library.add_maps_to_group(config.user_maps_dir(), gid, [target.name])
    except maps_library.MapError as error:
        raise HTTPException(400, str(error))
    except Exception as error:
        raise HTTPException(500, f'Save for later failed: {error}')
    label = target.name if is_custom else result.title
    return (f'Saved "{label}" to Stored on PC (not installed in BFME2 yet). '
            f'Activate or group it anytime in Map Library.')


@app.post('/api/projects/{project_id}/run', response_class=PlainTextResponse)
def project_run(project_id: str, req: InstallRequest | None = None):
    """Best-effort: install the map, then launch the game. Full auto-launch-
    into-skirmish (mw play's native hooks) is untested from this sandbox -
    see the plan's Milestone 1 note that this needs verifying on the real
    Windows machine. Falls back to "installed, launch manually" on any
    native-launch failure rather than silently doing nothing."""
    project = _get_project(project_id)
    _flush_editor_if_dirty(project)
    result = project['result']
    if project.get('custom'):
        from companion import maps_library
        target_name = (req.name or '').strip() if req and req.name else result.title
        try:
            target = maps_library.install_studio_copy(config.user_maps_dir(), project['dir'], target_name)
            maps_library.remove_inactive_shadow(target.name)
        except maps_library.MapError as error:
            raise HTTPException(400, str(error))
        except Exception as error:
            raise HTTPException(500, f'Install failed: {error}')
        label = target.name
    else:
        _apply_name(project, req.name if req else None)
        from companion import maps_library
        from companion.bridge import build
        native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
        try:
            target = build.install(project['dir'], native_name)
            maps_library.remove_inactive_shadow(target.name)
        except Exception as error:
            raise HTTPException(500, f'Install failed: {error}')
        label = result.title
    try:
        from mapworkshop import game
        game.launch()
        return f'Installed to {target} and launched BFME2 - start a skirmish and select "{label}" from the map list.'
    except Exception as error:
        return f'Installed to {target}, but could not launch BFME2 automatically ({error}) - start it manually and select "{label}" from the skirmish map list.'


SHARE_README = r"""{title}
{line}

A map made with BFME2 Map Forge.

To install: open BFME2 Map Forge, Your maps -> Import a map, and pick this
file. Or unzip it into your BFME2 Maps folder, so that you get

    %APPDATA%\My Battle for Middle-earth II Files\Maps\{folder}\{folder}.map

(paste %APPDATA% into the Explorer address bar to get there). It appears in
the skirmish map list the next time the game scans its maps.

Playing online: when every player already has the map, the game doesn't need
to transfer it - BFME2's own map transfer often stalls for the player in the
slot directly under the host. If you do rely on the transfer, put a CPU (or
leave it closed) in the slot under the host and have the others join below it.
"""


def export_zip(project_id: str, name: str | None = None):
    """Export: the map's folder as a .zip to send to the other players, so
    nobody depends on the game's map transfer (see SHARE_README). Returns
    (file name, bytes). The app window saves it through a Save As dialog
    (run.py's export_map - its web view doesn't download); a browser
    downloads it from /api/projects/{id}/download."""
    import zipfile
    project = _get_project(project_id)
    _flush_editor_if_dirty(project)
    result = project['result']
    if project.get('custom'):
        folder_name = (name or '').strip() or result.library_folder or result.title or 'CustomMap'
        folder_name = re.sub(r'[\\/:*?"<>|]+', '', folder_name).strip().rstrip('.') or 'CustomMap'
        maps = sorted(project['dir'].glob('*.map'))
        stem = maps[0].stem if maps else folder_name
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(project['dir'].iterdir()):
                if path.suffix.lower() in ('.map', '.tga', '.str') or path.name == 'map.ini':
                    dest = path.name
                    if path.suffix.lower() in ('.map', '.tga') and (path.stem == stem or path.stem.startswith(stem + '_')):
                        dest = folder_name + path.name[len(stem):]
                    archive.write(path, f'{folder_name}/{dest}')
            readme = SHARE_README.format(title=folder_name, line='=' * len(folder_name), folder=folder_name)
            archive.writestr('README.txt', readme.replace(chr(10), chr(13) + chr(10)))
        return f'{folder_name}.zip', buffer.getvalue()
    _apply_name(project, name)
    native_name = ''.join(c for c in result.title if c.isalnum()) or 'GeneratedMap'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(project['dir'].iterdir()):
            if path.suffix.lower() in ('.map', '.tga', '.str') or path.name == 'map.ini':
                archive.write(path, f'{native_name}/{path.name}')
        readme = SHARE_README.format(title=result.title, line='=' * len(result.title), folder=native_name)
        if getattr(result, 'description', ''):
            readme = readme.replace('A map made with BFME2 Map Forge.', result.description + chr(10) * 2 + 'A map made with BFME2 Map Forge.', 1)
        archive.writestr('README.txt', readme.replace(chr(10), chr(13) + chr(10)))    # Windows line endings
    return f'{native_name}.zip', buffer.getvalue()


@app.get('/api/projects/{project_id}/download')
def project_download(project_id: str, name: str | None = None):
    filename, data = export_zip(project_id, name)
    return StreamingResponse(io.BytesIO(data), media_type='application/zip',
                             headers={'Content-Disposition': f'attachment; filename="{filename}"'})


# ==============================================================================
# Interactive Studio Map Editor API (gated by Settings.studio_editor_enabled)
# ==============================================================================

def _require_editor_enabled():
    if not config.load().get('studio_editor_enabled', True):
        raise HTTPException(403, 'Studio Map Editor is disabled in Settings.')


class EditorActionRequest(BaseModel):
    action: str
    params: dict = {}


class CloneVariantRequest(BaseModel):
    name: str | None = None


@app.get('/api/editor/catalog')
def editor_catalog():
    _require_editor_enabled()
    from companion import studio_editor
    return studio_editor.catalog_payload()


@app.get('/api/editor/scenes')
def editor_scenes_search(cultures: str = '', kinds: str = '', q: str = '', limit: int = 120):
    _require_editor_enabled()
    from companion import studio_editor
    c_list = [x.strip() for x in cultures.split(',') if x.strip()] if cultures else []
    k_list = [x.strip() for x in kinds.split(',') if x.strip()] if kinds else []
    return studio_editor.search_scenes(cultures=c_list, kinds=k_list, q=q, limit=limit)


@app.get('/api/editor/asset3d/{template}')
def editor_asset3d(template: str):
    _require_editor_enabled()
    from companion import asset3d
    return asset3d.model_payload(template)


@app.get('/api/editor/asset3d-tex/{name}')
def editor_asset3d_tex(name: str):
    _require_editor_enabled()
    from companion import asset3d
    data = asset3d.texture_png(name)
    if not data:
        raise HTTPException(404, 'Texture not found')
    return Response(content=data, media_type='image/png', headers={'Cache-Control': 'public, max-age=86400'})


@app.get('/api/editor/scene3d-preview')
def editor_scene3d_preview(scene_id: str = '', project_id: str = '', group_id: str = ''):
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id) if project_id else None
    return studio_editor.scene_preview_data(scene_id=scene_id, project_id=project_id, project=project, group_id=group_id)


@app.get('/api/projects/{project_id}/editor/state')
def project_editor_state(project_id: str):
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    return studio_editor.state_payload(project_id, project)


@app.post('/api/projects/{project_id}/editor/apply')
def project_editor_apply(project_id: str, req: EditorActionRequest):
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    try:
        st_payload = studio_editor.apply_action(project_id, project, req.action, req.params or {})
    except ValueError as error:
        raise HTTPException(400, str(error))
    except Exception as error:
        raise HTTPException(500, f'Editor action failed: {error}')
    project['_edit_rev'] = int(project.get('_edit_rev', 0) or 0) + 1
    result = project['result']
    st_payload['edit_rev'] = project['_edit_rev']
    st_payload['summary'] = _summary(result)
    st_payload['stats'] = _stats(result)
    st_payload['markers'] = _markers(result)
    return st_payload


@app.get('/api/projects/{project_id}/editor/compare')
def project_editor_compare(project_id: str):
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    return studio_editor.compare_original(project_id, project)


@app.post('/api/projects/{project_id}/editor/clone')
def project_editor_clone(project_id: str, req: CloneVariantRequest | None = None):
    _require_editor_enabled()
    from companion import maps_library, studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    cloned = studio_editor.clone_variant_result(project_id, project, req.name if req else None)
    new_id = uuid.uuid4().hex
    new_dir = config.PROJECTS / new_id
    maps_library.write_studio_working_files(new_dir, cloned, write_map=True, write_origin=True, clear_caches=False)
    done = threading.Event()
    done.set()
    new_proj = {
        'result': cloned,
        'dir': new_dir,
        'saved': done,
        'custom': bool(project.get('custom', False)),
        'editor_dirty': True,
    }
    _PROJECTS[new_id] = new_proj
    _LATEST['id'] = new_id
    return _project_payload(new_id, cloned)


@app.get('/api/projects/{project_id}/editor/heightmap.png')
def project_editor_export_heightmap(project_id: str):
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    png = studio_editor.export_heightmap(project_id, project)
    slug = re.sub(r'[^A-Za-z0-9_-]+', '_', project['result'].title).strip('_') or 'map'
    return StreamingResponse(
        io.BytesIO(png), media_type='image/png',
        headers={'Content-Disposition': f'attachment; filename="{slug}_heightmap.png"'},
    )


@app.post('/api/projects/{project_id}/editor/heightmap')
async def project_editor_import_heightmap(project_id: str, request: Request):
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    data = await request.body()
    if not data or len(data) > 25 * 1024 * 1024:
        raise HTTPException(400, 'Heightmap PNG is empty or too large.')
    try:
        st_payload = studio_editor.import_heightmap(project_id, project, data)
    except Exception as error:
        raise HTTPException(400, f'Could not read heightmap PNG: {error}')
    project['_edit_rev'] = int(project.get('_edit_rev', 0) or 0) + 1
    result = project['result']
    st_payload['edit_rev'] = project['_edit_rev']
    st_payload['summary'] = _summary(result)
    st_payload['stats'] = _stats(result)
    st_payload['markers'] = _markers(result)
    return st_payload


class EngineSnapshotRequest(BaseModel):
    target: list[float]
    eye: list[float] | None = None
    distance: float = 1500.0
    elevation: float = 45.0
    heading: float = 0.0
    fov: float = 58.0
    width: int = 1280
    height: int = 800
    caption: str | None = None


@app.post('/api/projects/{project_id}/editor/engine-snapshot')
def project_editor_engine_snapshot(project_id: str, req: EngineSnapshotRequest):
    """Flush latest 3D/2D edits to disk and render an OpenBFME game-engine snapshot from the exact 3D camera."""
    from companion import engine_view
    project = _get_project(project_id)
    _map_ready(project)
    st_eng = engine_view.status()
    if st_eng['state'] != 'ready':
        return {'snap_id': None, **st_eng}
    _flush_editor_if_dirty(project)
    maps = sorted(Path(project['dir']).glob('*.map'))
    if not maps:
        raise HTTPException(404, 'Map file is not ready yet.')
    snap_id = f'snap_{uuid.uuid4().hex[:10]}'
    res = engine_view.start_snapshot(project['dir'], maps[0], req.model_dump(), snap_id)
    res['image_url'] = f'/api/projects/{project_id}/editor/engine-snapshot/{snap_id}.png'
    return res


class EngineLiveOpen(BaseModel):
    width: int = 1280
    height: int = 800


def _live_terrain_only(project):
    """Whether nothing but the ground changed since the map the live engine picture last read (the editor's
    objects_signature, kept with each edit), so the engine builds only the terrain again. The editor writes the
    edited map to the project's .map after every edit (uncompressed), so the engine reads that file."""
    signature = project.get('objects_signature')
    if signature is None and project.get('result') is not None and getattr(project['result'], 'map', None) is not None:
        from companion import studio_editor
        signature = project['objects_signature'] = studio_editor.objects_signature(project['result'].map)
    terrain_only = signature is not None and project.get('_live_signature') == signature
    project['_live_signature'] = signature
    return terrain_only


@app.post('/api/projects/{project_id}/editor/live/open')
def project_editor_live_open(project_id: str, req: EngineLiveOpen):
    """The 3D Builder's live engine picture on this map, as edited: the engine started (the first time, under a
    minute) or the map read again when it changed (about ten seconds after an edit), then streaming."""
    from companion import engine_view
    project = _get_project(project_id)
    _map_ready(project)
    if not engine_view.live_running():                 # a running engine is ready; the check reads every file
        st_eng = engine_view.status()
        if st_eng['state'] != 'ready':
            return {'live': False, **st_eng}
    maps = sorted(Path(project['dir']).glob('*.map'))
    if not maps:
        raise HTTPException(404, 'Map file is not ready yet.')
    size = (max(320, min(2560, req.width)), max(200, min(1600, req.height)))
    started = time.monotonic()
    try:
        path, terrain_only = maps[0], _live_terrain_only(project)
        engine_view.live_show(path, size, terrain_only)
    except Exception as error:
        return {'live': False, 'state': 'failed', 'reason': str(error)[:320]}
    return {'live': True, 'seconds': round(time.monotonic() - started, 1), 'terrain_only': terrain_only}


class EngineLiveCamera(BaseModel):
    n: int
    eye: list[float]
    target: list[float]
    fov: float
    near: float = 10.0
    far: float = 50000.0
    width: int | None = None
    height: int | None = None


@app.get('/api/projects/{project_id}/editor/probe')
def editor_probe(project_id: str, x0: float, y0: float, x1: float | None = None, y1: float | None = None):
    """Height, slope and ground at a point; with a second point the line's length, rise, height profile, the walk
    round obstacles and march times."""
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    return studio_editor.probe_payload(project_id, project, x0, y0, x1, y1)


@app.get('/api/projects/{project_id}/editor/lighting')
def editor_lighting(project_id: str):
    """The map's sun (bearing, height, colours) and the lighting presets."""
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    return studio_editor.lighting_payload(project_id, project)


@app.get('/api/editor/sounds')
def editor_sounds():
    """The game's ambient sounds: sound beds and point sounds by group."""
    _require_editor_enabled()
    from companion import studio_editor
    return studio_editor.sound_list()


@app.get('/api/editor/walls')
def editor_walls():
    """The wall kits and the game's fences, barricades and hedges (the Wall / Fence tool)."""
    _require_editor_enabled()
    from companion import studio_editor
    return studio_editor.walls_payload()


@app.get('/api/projects/{project_id}/editor/textures')
def editor_textures(project_id: str, x: float | None = None, y: float | None = None):
    """The map's ground textures and the game's (texture painting); with x, y: the texture there (the eyedropper)."""
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    if x is not None and y is not None:
        return {'texture': studio_editor.texture_at(project_id, project, x, y)}
    return studio_editor.textures_payload(project_id, project)


@app.get('/api/projects/{project_id}/editor/objects')
def editor_objects(project_id: str, x: float | None = None, y: float | None = None, r: float | None = None,
                   box: str | None = None, q: str | None = None, ids: str | None = None, limit: int = 400):
    """The object inspector's finds: near (x, y) within r, inside box=x0,y0,x1,y1, by template words q, or ids."""
    _require_editor_enabled()
    from companion import studio_editor
    project = _get_project(project_id)
    _map_ready(project)
    try:
        return studio_editor.inspect_objects(
            project_id, project, x=x, y=y, r=r,
            box=tuple(float(b) for b in box.split(',')) if box else None, q=q,
            ids=[i for i in ids.split(',') if i] if ids is not None else None, limit=limit)
    except ValueError as error:
        raise HTTPException(400, str(error))


@app.post('/api/editor/live/camera')
def editor_live_camera(req: EngineLiveCamera):
    """The page's 3D camera for the live engine picture (fov across, degrees); live False: open it again."""
    from companion import engine_view
    size = (max(320, min(2560, req.width)), max(200, min(1600, req.height))) if req.width and req.height else None
    return {'live': engine_view.live_camera(req.n, req.eye[:3], req.target[:3], req.fov, req.near, req.far, size)}


@app.get('/api/editor/live/frames')
def editor_live_frames():
    """The live engine picture's frames, newest only (engine_view.live_frames)."""
    from companion import engine_view
    return StreamingResponse(engine_view.live_frames(), media_type='application/octet-stream',
                             headers={'Cache-Control': 'no-store'})


BattleFaction = Literal['auto', 'random', 'Men', 'Mordor', 'Elves', 'Isengard', 'Dwarves', 'Wild']


class EngineBattle(BaseModel):
    ai: Literal['easy', 'medium', 'hard', 'brutal'] = 'brutal'
    speed: float = 10.0
    cash: int = 1000
    picks: list[BattleFaction] | None = None
    sides: list[int] | None = None


class EngineLiveTest(BaseModel):
    on: bool = True
    battle: EngineBattle | None = None


class EngineTestSpeed(BaseModel):
    speed: float = 1.0
    paused: bool | None = None


def _teams_of(result):
    """The sides' sizes the map was forged for (its own settings, kept in its map.ini), or None."""
    from companion import maps_library
    settings = maps_library.settings_of(getattr(result, 'ini', None) or '')
    teams = settings.get('teams') if isinstance(settings, dict) else None
    return [int(k) for k in teams] if teams and sum(teams) == len(getattr(result, 'starts', None) or []) else None


def _battle_sides(result, req):
    """The side of each start for a battle: as the player set them, else the map's own teams (battle_data.sides_of)."""
    from companion import battle_data
    n = len(getattr(result, 'starts', None) or [])
    if not 2 <= n <= 8:
        raise HTTPException(400, 'A battle needs 2 to 8 fortresses.')
    if any(row is not None and len(row) != n for row in (req.picks, req.sides)):
        raise HTTPException(400, f'The map has {n} fortresses now: open the Battles tab again.')
    sides = req.sides if req.sides is not None else battle_data.sides_of(n, _teams_of(result))
    if any(not 0 <= s <= 4 for s in sides):
        raise HTTPException(400, 'Teams are 1 to 4.')
    if sides[0] and len(set(sides)) == 1:
        raise HTTPException(400, 'Everyone is on one team: there is no one to fight.')
    if not 500 <= req.cash <= 100000:
        raise HTTPException(400, 'Starting cash is 500 to 100,000.')
    return sides


class BattleDataStart(BaseModel):
    battles: int = 3
    ai: Literal['easy', 'medium', 'hard', 'brutal'] = 'brutal'
    cash: int = 1000
    picks: list[BattleFaction] | None = None
    sides: list[int] | None = None


@app.post('/api/projects/{project_id}/battle-data')
def project_battle_data_start(project_id: str, req: BattleDataStart):
    """Fight battles between computer players on the map, without a picture (engine_view.battle_data_start);
    poll GET for how far they are and what came of them."""
    from companion import engine_view
    if req.battles not in engine_view.BATTLE_COUNTS:
        raise HTTPException(400, 'Battles is one of ' + ', '.join(str(n) for n in engine_view.BATTLE_COUNTS))
    project = _get_project(project_id)
    result = project.get('result')
    starts = [(float(p[0]), float(p[1])) for p in (getattr(result, 'starts', None) or [])]
    sides = _battle_sides(result, req)
    engine = engine_view.status()
    if engine['state'] != 'ready':
        return dict(engine, state='engine', engine=engine['state'])
    _map_ready(project)
    _flush_editor_if_dirty(project)
    maps = sorted(Path(project['dir']).glob('*.map'))
    if not maps:
        raise HTTPException(404, 'Map file is not ready yet.')
    farms = [(float(x), float(y)) for x, y, *_ in (getattr(result, 'farms', None) or [])]
    engine_view.battle_data_start(project['dir'], maps[0], starts, sides, farms, result.extent, req.battles,
                                  req.picks, req.ai, req.cash)
    return project_battle_data(project_id)


@app.get('/api/projects/{project_id}/battle-data')
def project_battle_data(project_id: str):
    """How the map's battles stand, or what they found."""
    from companion import engine_view
    project = _get_project(project_id)
    maps = sorted(Path(project['dir']).glob('*.map'))
    from companion import battle_data
    result = project.get('result')
    return dict(engine_view.battle_data_read(project['dir'], maps[0] if maps else None),
                teams=battle_data.sides_of(len(getattr(result, 'starts', None) or []), _teams_of(result)))


@app.delete('/api/projects/{project_id}/battle-data')
def project_battle_data_stop(project_id: str):
    """Stop the map's battles."""
    from companion import engine_view
    project = _get_project(project_id)
    if engine_view.battle_data_read(project['dir'])['state'] == 'working':
        engine_view.battle_data_stop()
    return {'state': 'none'}


@app.post('/api/editor/live/test/speed')
def editor_live_test_speed(req: EngineTestSpeed):
    """The running test game's speed (0.5 to 20) and pause."""
    from companion import engine_view
    if req.speed not in engine_view.BATTLE_SPEEDS:
        raise HTTPException(400, 'Speed is one of ' + ', '.join(f'{s:g}' for s in engine_view.BATTLE_SPEEDS))
    return {'ok': engine_view.live_test_speed(req.speed, req.paused)}


@app.get('/api/editor/live/test/report')
def editor_live_test_report():
    """How the running test game stands: game time, kills, each player's units and buildings, the AI's tasks."""
    from companion import engine_view
    try:
        return engine_view.live_test_report()
    except Exception as error:
        return {'error': str(error)[:200]}


@app.post('/api/projects/{project_id}/editor/live/test')
def project_editor_live_test(project_id: str, req: EngineLiveTest):
    """Test mode in the live engine picture: the map run as a game (units selected and ordered from the page, the
    AI's paths drawn), or ended. Starting packs the map for the game and starts the engine again on it when it
    changed since the last test (about a minute)."""
    from companion import engine_view
    project = _get_project(project_id)
    if not req.on:
        engine_view.live_test(None, on=False)
        return {'test': False}
    _map_ready(project)
    if not engine_view.live_running():
        st_eng = engine_view.status()
        if st_eng['state'] != 'ready':
            return {'test': False, **st_eng}
    maps = sorted(Path(project['dir']).glob('*.map'))
    if not maps:
        raise HTTPException(404, 'Map file is not ready yet.')
    players = len(getattr(project.get('result'), 'starts', None) or []) or 2
    battle = dict(req.battle.model_dump(), sides=_battle_sides(project.get('result'), req.battle)) if req.battle else None
    if battle and battle['speed'] not in engine_view.BATTLE_SPEEDS:
        raise HTTPException(400, 'Speed is one of ' + ', '.join(f'{s:g}' for s in engine_view.BATTLE_SPEEDS))
    try:
        seconds = engine_view.live_test(maps[0], on=True, players=players, battle=battle)
    except Exception as error:
        return {'test': False, 'state': 'failed', 'reason': str(error)[:320]}
    project['_live_signature'] = None            # the engine started again: the next live open reads the map whole
    return {'test': True, 'seconds': round(seconds or 0, 1), 'players': players, 'battle': bool(battle)}


class EngineLiveInput(BaseModel):
    events: list[dict]


@app.post('/api/editor/live/input')
def editor_live_input(req: EngineLiveInput):
    """The page's mouse and keys for Test mode (in the live picture's pixels)."""
    from companion import engine_view
    return {'ok': engine_view.live_input(req.events[:64])}


class EngineLiveViews(BaseModel):
    views: dict[str, bool] = {}
    quality: str | None = None


@app.post('/api/editor/live/views')
def editor_live_views(req: EngineLiveViews):
    """What the live engine picture shows (shadows, grass, weather, clouds, objects ...) and its Quality; kept for
    the next map the engine opens."""
    from companion import engine_view
    return {'applied': engine_view.live_views(req.views, req.quality), 'views': engine_view._live['views'],
            'quality': engine_view._live['quality']}


@app.post('/api/editor/live/stop')
def editor_live_stop():
    from companion import engine_view
    engine_view.live_stop()
    return {'live': False}


@app.get('/api/projects/{project_id}/editor/engine-snapshots')
def project_editor_engine_snapshots(project_id: str):
    """List previously rendered OpenBFME game-engine snapshots for this project."""
    from companion import engine_view
    project = _get_project(project_id)
    items = engine_view.list_snapshots(project['dir'])
    for it in items:
        sid = it.get('snap_id', '')
        it['image_url'] = f'/api/projects/{project_id}/editor/engine-snapshot/{sid}.png'
    return {'status': engine_view.status(), 'items': items}


@app.get('/api/projects/{project_id}/editor/engine-snapshot/{snap_id}.png')
def project_editor_engine_snapshot_png(project_id: str, snap_id: str):
    from companion import engine_view
    if not re.fullmatch(r'snap_[a-f0-9]{6,16}', snap_id):
        raise HTTPException(404, 'No such snapshot')
    project = _get_project(project_id)
    path = engine_view.snapshots_folder(project['dir']) / f'{snap_id}.png'
    if not path.is_file():
        raise HTTPException(404, 'Snapshot image not ready')
    return FileResponse(path, media_type='image/png', headers={'Cache-Control': 'no-store'})


@app.get('/api/projects/{project_id}/editor/engine-snapshot/{snap_id}')
def project_editor_engine_snapshot_status(project_id: str, snap_id: str):
    from companion import engine_view
    if not re.fullmatch(r'snap_[a-f0-9]{6,16}', snap_id):
        raise HTTPException(404, 'No such snapshot')
    project = _get_project(project_id)
    data = engine_view.read_snapshot(project['dir'], snap_id)
    data['image_url'] = f'/api/projects/{project_id}/editor/engine-snapshot/{snap_id}.png'
    return data


# Your maps: the maps installed in the game's Maps folder ----------------------------------

class MapEdit(BaseModel):
    camera_height: float | None = None
    falling: Literal['none', 'rain', 'snow'] | None = None


def _maps_call(fn, *args, **kwargs):
    from companion import maps_library
    try:
        return fn(config.user_maps_dir(), *args, **kwargs)
    except maps_library.MapError as error:
        raise HTTPException(400, str(error))


@app.get('/api/maps')
def maps_list():
    from companion import maps_library
    return _maps_call(maps_library.list_maps)


@app.get('/api/maps/{folder}/picture.png')
def map_picture(folder: str):
    from companion import maps_library
    image = _maps_call(maps_library.picture, folder)
    if image is None:
        raise HTTPException(404, 'No picture for this map')
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    return StreamingResponse(io.BytesIO(buffer.getvalue()), media_type='image/png')


@app.get('/api/maps/{folder}')
def map_details(folder: str):
    from companion import maps_library
    return _maps_call(maps_library.details, folder)


@app.post('/api/maps/{folder}/inspect')
def map_inspect(folder: str):
    """Load any installed or stored custom map from Map Library into Forged Maps Studio."""
    from companion import maps_library
    project_id = uuid.uuid4().hex
    project_dir = config.PROJECTS / project_id
    try:
        result = _maps_call(maps_library.load_for_studio, folder, project_dir)
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
    return _register_custom(project_id, result, project_dir)


class BlankMapRequest(BaseModel):
    title: str = ''
    size: str = 'medium'                 # small / medium / large / huge, or custom (width x height below)
    width: int = 500
    height: int = 500
    players: int = 2
    region: str = 'rohan'
    relief: str = 'flat'


@app.get('/api/studio/blank/options')
def blank_options():
    """What a blank map can be: sizes (cells a side), regions, grounds."""
    from companion import blank_map
    return {'sizes': blank_map.SIZES, 'min': blank_map.MIN_CELLS, 'max': blank_map.MAX_CELLS,
            'regions': [{'id': k, 'name': v} for k, v in blank_map.REGIONS.items()],
            'reliefs': list(blank_map.RELIEF)}


@app.post('/api/studio/blank')
def studio_blank(req: BlankMapRequest):
    """A blank map (blank_map.create) opened in the studio as a custom map, its fortresses' AI farm sites laid
    out by the editor's refit (an Undo step, like any edit)."""
    from companion import blank_map, maps_library, studio_editor
    if req.size in blank_map.SIZES:
        width = height = blank_map.SIZES[req.size]
    elif req.size == 'custom':
        width, height = req.width, req.height
    else:
        raise HTTPException(400, f'Unknown size: {req.size}')
    project_id = uuid.uuid4().hex
    project_dir = config.PROJECTS / project_id
    try:
        name = blank_map.create(project_dir, title=req.title, width=width, height=height, players=req.players,
                                region=req.region, relief=req.relief, seed=random.randrange(1, 1 << 30))
        result = maps_library._analyze_folder_for_studio(project_dir, name, source='blank')
    except ValueError as error:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise HTTPException(400, str(error))
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
    result.profile.weights = {req.region: 1.0}
    _register_custom(project_id, result, project_dir)
    try:
        studio_editor.apply_action(project_id, _PROJECTS[project_id], 'refit_farms', {'count': 6})
    except Exception:                      # the map opens without them; Regenerate AI farms tries again
        pass
    return _project_payload(project_id, _PROJECTS[project_id]['result'])


@app.post('/api/studio/load-file')
async def studio_load_file(request: Request, filename: str = 'CustomMap.map'):
    """Load a local .zip or .map file straight into Forged Maps Studio without installing it."""
    from companion import maps_library
    kind = request.headers.get('content-type', '').split(';')[0].strip().lower()
    if kind not in ('application/octet-stream', 'application/zip', 'application/x-zip-compressed'):
        raise HTTPException(415, 'Send the map file as application/octet-stream')
    data = await request.body()
    project_id = uuid.uuid4().hex
    project_dir = config.PROJECTS / project_id
    try:
        result = maps_library.load_upload_for_studio(filename, data, project_dir)
    except maps_library.MapError as error:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise HTTPException(400, str(error))
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
    return _register_custom(project_id, result, project_dir)


@app.put('/api/maps/{folder}')
def map_edit(folder: str, req: MapEdit):
    from companion import maps_library
    return _maps_call(maps_library.edit, folder, camera_height=req.camera_height, falling=req.falling)


@app.post('/api/maps/import')
async def map_import(request: Request, overwrite: bool = False):
    """Install a map sent as a .zip (the request body is the file itself).
    Only as application/octet-stream (or zip), which the GUI sets: a web page
    elsewhere can send a plain-text or form body to localhost without asking,
    but not this type - the browser would ask first, and this app never says
    yes - so no site can drop a map into the game's Maps folder."""
    from companion import maps_library
    kind = request.headers.get('content-type', '').split(';')[0].strip().lower()
    if kind not in ('application/octet-stream', 'application/zip', 'application/x-zip-compressed'):
        raise HTTPException(415, 'Send the map as application/octet-stream')
    data = await request.body()
    folders = _maps_call(maps_library.import_zip, data, overwrite=overwrite)
    return {'folder': folders[0], 'folders': folders}


# The map manager (Your maps -> Manage maps): every custom map in the Maps folder, several at a time.

class MapRename(BaseModel):
    name: str


class MapBatch(BaseModel):
    folders: list[str]
    prefix: str | None = None


@app.post('/api/maps/{folder}/rename')
def map_rename(folder: str, req: MapRename):
    from companion import maps_library
    return {'folder': _maps_call(maps_library.rename, folder, req.name)}


@app.post('/api/maps/batch/prefix')
def maps_prefix(req: MapBatch, remove: bool = False):
    from companion import maps_library
    done, problems = _maps_call(maps_library.prefix, req.folders, req.prefix or '', remove=remove)
    return {'renamed': done, 'problems': problems}


@app.post('/api/maps/batch/deactivate')
def maps_deactivate(req: MapBatch):
    """Move installed maps out of BFME2's Maps folder into the PC's local inactive vault."""
    from companion import maps_library
    moved, problems = _maps_call(maps_library.deactivate, req.folders)
    return {'deactivated': moved, 'problems': problems}


@app.post('/api/maps/batch/activate')
def maps_activate(req: MapBatch):
    """Move deactivated maps back into BFME2's Maps folder so they show up in game."""
    from companion import maps_library
    moved, problems = _maps_call(maps_library.activate, req.folders)
    return {'activated': moved, 'problems': problems}


@app.post('/api/maps/batch/delete')
def maps_delete(req: MapBatch):
    """Into Map Forge's own trash (restorable for 30 days, or permanently deleted from Trash)."""
    from companion import maps_library
    return {'trash': _maps_call(maps_library.delete, req.folders)}


@app.post('/api/maps/batch/export')
def maps_export(req: MapBatch):
    from companion import maps_library
    filename, data = _maps_call(maps_library.export_many, req.folders)
    return StreamingResponse(io.BytesIO(data), media_type='application/zip',
                             headers={'Content-Disposition': f'attachment; filename="{filename}"'})


@app.get('/api/maps-trash')
def maps_trash():
    from companion import maps_library
    return maps_library.trash_list()


@app.post('/api/maps-trash/{trash_id}/restore')
def maps_restore(trash_id: str):
    from companion import maps_library
    return {'folder': _maps_call(maps_library.restore, trash_id)}


@app.delete('/api/maps-trash/{trash_id}')
def maps_trash_purge(trash_id: str):
    """Permanently delete a single map from Map Forge's trash."""
    from companion import maps_library
    try:
        return {'deleted': maps_library.purge_trash(trash_id)}
    except maps_library.MapError as error:
        raise HTTPException(400, str(error))


@app.delete('/api/maps-trash')
def maps_trash_empty():
    """Permanently empty Map Forge's trash."""
    from companion import maps_library
    return {'deleted': maps_library.empty_trash()}


# Map Library Groups (many-to-many collections, prefixes, bulk activate/deactivate/delete) ----

class GroupCreate(BaseModel):
    name: str
    prefix: str = ''
    color: str | None = None
    maps: list[str] | None = None


class GroupUpdate(BaseModel):
    name: str | None = None
    prefix: str | None = None
    color: str | None = None


class GroupMapsBody(BaseModel):
    folders: list[str]


class GroupMoveBody(BaseModel):
    folders: list[str]
    from_group_id: str | None = None
    to_group_id: str | None = None
    copy_map: bool = False


class MapGroupsBody(BaseModel):
    group_ids: list[str]


class GroupPrefixBody(BaseModel):
    prefix: str | None = None
    remove: bool = False
    replace_old: bool = True


@app.get('/api/map-groups')
def map_groups_list():
    from companion import maps_library
    return _maps_call(maps_library.list_groups)


@app.post('/api/map-groups')
def map_groups_create(req: GroupCreate):
    from companion import maps_library
    return _maps_call(maps_library.create_group, req.name, prefix=req.prefix, color=req.color, maps=req.maps)


@app.put('/api/map-groups/{group_id}')
def map_groups_update(group_id: str, req: GroupUpdate):
    from companion import maps_library
    return _maps_call(maps_library.update_group, group_id, name=req.name, prefix=req.prefix, color=req.color)


@app.delete('/api/map-groups/{group_id}')
def map_groups_delete(group_id: str, delete_maps: bool = False):
    from companion import maps_library
    return _maps_call(maps_library.delete_group, group_id, delete_maps=delete_maps)


@app.post('/api/map-groups/{group_id}/maps')
def map_groups_add_maps(group_id: str, req: GroupMapsBody):
    from companion import maps_library
    return _maps_call(maps_library.add_maps_to_group, group_id, req.folders)


@app.post('/api/map-groups/{group_id}/maps/remove')
def map_groups_remove_maps(group_id: str, req: GroupMapsBody):
    from companion import maps_library
    return _maps_call(maps_library.remove_maps_from_group, group_id, req.folders)


@app.post('/api/map-groups/move')
def map_groups_move(req: GroupMoveBody):
    from companion import maps_library
    return _maps_call(
        maps_library.move_maps_between_groups,
        req.folders,
        from_group_id=req.from_group_id,
        to_group_id=req.to_group_id,
        copy=req.copy_map,
    )


@app.put('/api/maps/{folder}/groups')
def map_set_groups(folder: str, req: MapGroupsBody):
    from companion import maps_library
    return {'groups': _maps_call(maps_library.set_map_groups, folder, req.group_ids)}


@app.post('/api/map-groups/{group_id}/activate')
def map_groups_activate(group_id: str, solo: bool = False):
    from companion import maps_library
    return _maps_call(maps_library.activate_group, group_id, solo=solo)


@app.post('/api/map-groups/{group_id}/deactivate')
def map_groups_deactivate(group_id: str):
    from companion import maps_library
    return _maps_call(maps_library.deactivate_group, group_id)


@app.post('/api/map-groups/{group_id}/prefix')
def map_groups_prefix(group_id: str, req: GroupPrefixBody):
    from companion import maps_library
    return _maps_call(
        maps_library.apply_group_prefix,
        group_id,
        new_prefix=req.prefix,
        remove=req.remove,
        replace_old=req.replace_old,
    )


@app.post('/api/map-groups/{group_id}/export')
def map_groups_export(group_id: str):
    from companion import maps_library
    filename, data = _maps_call(maps_library.export_group, group_id)
    return StreamingResponse(io.BytesIO(data), media_type='application/zip',
                             headers={'Content-Disposition': f'attachment; filename="{filename}"'})


class PresetBody(BaseModel):
    settings: dict


@app.get('/api/presets')
def presets_list():
    from companion import presets
    return presets.list_presets()


@app.put('/api/presets/{name}')
def preset_save(name: str, req: PresetBody):
    from companion import presets
    try:
        return presets.save(name, req.settings)
    except presets.PresetError as error:
        raise HTTPException(400, str(error))


@app.delete('/api/presets/{name}', response_class=PlainTextResponse)
def preset_delete(name: str):
    from companion import presets
    if not presets.delete(name):
        raise HTTPException(404, 'No such preset')
    return 'Deleted.'


@app.delete('/api/projects/{project_id}', response_class=PlainTextResponse)
def project_discard(project_id: str):
    project = _PROJECTS.pop(project_id, None)
    if project is None:
        raise HTTPException(404, 'No such project')
    if project.get('saved') is not None:
        project['saved'].wait(180)          # don't pull the folder from under the writer
    from companion import engine_view
    if engine_view.battle_data_read(project['dir'])['state'] == 'working':
        engine_view.battle_data_stop()
    shutil.rmtree(project['dir'], ignore_errors=True)
    return 'Discarded.'
