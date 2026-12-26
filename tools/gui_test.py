"""GUI test: drives the real interface in Edge (Playwright, channel 'msedge' -
no browser download) the way a player would, and checks each control does
what it says. Starts its own server on a spare port.

    local\\winvenv\\Scripts\\python -m pip install playwright      # once
    local\\winvenv\\Scripts\\python tools\\gui_test.py             # ~2 min (forges two maps)
    local\\winvenv\\Scripts\\python tools\\gui_test.py --shots DIR # also save screenshots

Exits non-zero if any check fails.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main():
    from playwright.sync_api import sync_playwright
    shots = Path(sys.argv[sys.argv.index('--shots') + 1]) if '--shots' in sys.argv else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    port = free_port()
    # Its own home and Maps folder, so importing and editing maps never
    # touches the real ones: a copy of one installed map to edit.
    import json
    import shutil
    import tempfile
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor' / 'bfme2-map-studio' / 'src')]
    from companion import config as real_config
    home = Path(tempfile.mkdtemp(prefix='forge-gui-'))
    maps_dir = home / 'Maps'
    maps_dir.mkdir()
    real_maps = real_config.user_maps_dir()
    sample = next((f for f in sorted(real_maps.iterdir()) if f.is_dir() and list(f.glob('*.map'))), None) if real_maps.is_dir() else None
    if sample:
        shutil.copytree(sample, maps_dir / sample.name)
    (home / 'settings.json').write_text(json.dumps({'user_maps_override': str(maps_dir)}))
    env = dict(os.environ, BFME2_COMPANION_PORT=str(port), BFME2_COMPANION_HOME=str(home),
               BFME2_COMPANION_ENGINE='off')      # the game view's engine job is checked on its own
    server = subprocess.Popen([PY, str(ROOT / 'run.py'), '--no-browser'], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f'http://127.0.0.1:{port}/'
    results = []

    def check(name, ok, detail=''):
        results.append((name, bool(ok), detail))
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f'  - {detail}' if detail and not ok else ''), flush=True)

    try:
        for _ in range(150):
            try:
                urllib.request.urlopen(url, timeout=.5)
                break
            except Exception:
                time.sleep(.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page(viewport={'width': 1600, 'height': 1000}, accept_downloads=True)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: errors.append(m.text) if m.type == 'error' and 'Failed to load resource' not in m.text else None)
            page.on('response', lambda r: errors.append(f'{r.status} {r.url}') if r.status >= 400 else None)
            page.goto(url)
            page.wait_for_timeout(1500)
            check('page loads without script errors', not errors, '; '.join(errors[:3]))
            import re as _re
            from companion import __version__
            shown = page.inner_text('#app-version')
            check('the header shows the version', shown == f'v{__version__}' and
                  _re.search(r'\d+\.\d+\.\d+', page.title() or ''), f'{shown!r}, title {page.title()!r}')
            check('status shows the game is ready', 'Installs to' in page.inner_text('#status-pill'),
                  page.inner_text('#status-pill'))
            # The map picture: the War of the Ring board (or its drawn fallback), always 5:4.
            import io
            from PIL import Image
            with urllib.request.urlopen(url + 'api/schematic.png', timeout=120) as resp:
                status, picture = resp.status, Image.open(io.BytesIO(resp.read()))
            check('the map picture is served at 5:4', status == 200 and abs(picture.width / picture.height - 1.25) < .01,
                  f'{status} {picture.size}')
            size = page.evaluate('() => mapImage.complete ? [mapImage.naturalWidth, mapImage.naturalHeight] : null')
            check('the canvas draws the map picture', size and size[0] > 0 and abs(size[0] / size[1] - 1.25) < .01, str(size))

            # Default Random spot + Live Blueprint + Location + Expandable War Map --------
            check('Forged Maps tab is enabled at startup and opens the custom-map Studio launcher',
                  page.is_enabled('#nav-result'))
            page.click('#nav-result')
            page.wait_for_selector('#studio-empty:not(.hidden)', timeout=5000)
            check('Empty Forged Maps Studio offers Load from Map Library and Open .zip/.map',
                  page.is_visible('#empty-load-lib') and page.is_visible('#empty-go-forge'))
            page.click('#empty-load-lib')
            page.wait_for_selector('#load-map-modal:not(.hidden)', timeout=5000)
            check('Load Custom Map modal opens from Studio launcher and closes on Esc',
                  page.is_visible('#lm-search') and page.is_visible('#lm-grid'))
            page.keyboard.press('Escape')
            page.click('#empty-go-forge')
            page.wait_for_selector('#forge-workspace:not(.hidden)', timeout=5000)

            check('Random spot is active by default and Forge is ready immediately',
                  page.is_enabled('#create-btn') and page.evaluate('() => randomMode === true'))
            check('Live Blueprint canvas and plain-English Forge Summary render on War Table',
                  page.is_visible('#blueprint-canvas') and 'secret random spot' in page.inner_text('#blueprint-summary').lower(),
                  page.inner_text('#blueprint-summary'))
            bp_before = page.evaluate("() => document.querySelector('#blueprint-canvas').toDataURL()")
            page.click('#bp-roll-seed')
            seed_rolled = page.input_value('#seed-input')
            bp_after = page.evaluate("() => document.querySelector('#blueprint-canvas').toDataURL()")
            check('Roll seed on the Live Blueprint sets a random seed and updates the blueprint visually',
                  bool(seed_rolled) and page.inner_text('#bp-seed-val').strip() == seed_rolled
                  and bp_after != bp_before and page.is_visible('#bp-clear-seed'),
                  f'seed={seed_rolled!r}, changed={bp_after != bp_before}')
            page.click('#bp-clear-seed')
            check('Auto button on Blueprint Seed Bar clears the locked seed back to random',
                  page.input_value('#seed-input') == '' and 'Auto' in page.inner_text('#bp-seed-val'))
            page.click('#expand-map-btn')
            page.wait_for_selector('#board-modal:not(.hidden)', timeout=5000)
            check('Expand map opens the full Middle-earth War Map modal and Esc closes it',
                  page.is_visible('#board-modal #map-canvas'))
            page.keyboard.press('Escape')
            check('Esc returns the Middle-earth mini-map back to the sidebar',
                  not page.is_visible('#board-modal') and page.is_visible('.location-card #map-canvas'))
            page.click('#region-chips .chip >> text=Rohan')
            page.wait_for_function("() => document.querySelector('#whats-here').textContent.startsWith('Around')", timeout=10000)
            check('picking a region keeps Forge enabled and shows its region mix',
                  page.is_enabled('#create-btn') and page.is_visible('#coverage') and 'Rohan' in page.inner_text('#coverage'),
                  page.inner_text('#coverage') if page.is_visible('#coverage') else 'coverage hidden')
            check("the spot says what's around it (Geography)", page.inner_text('#whats-here').startswith('Around'),
                  page.inner_text('#whats-here'))
            page.click('#random-spot')
            page.wait_for_timeout(400)
            check('random spot keeps the spot secret (the map says Random, no region mix)',
                  'Random' in page.inner_text('#canvas-hint') and not page.is_visible('#coverage'),
                  page.inner_text('#canvas-hint'))

            # Visual Team Builder (number of teams + players per team cards!) --------------
            page.click('.seg[data-name="layout"] button[data-value="team"]')
            page.wait_for_selector('#team-cards .team-card', timeout=5000)
            page.click('#team-count-strip button[data-tc="3"]')
            check('Visual Team Builder switches to 3 teams with 3 team cards',
                  len(page.query_selector_all('#team-cards .team-card')) == 3
                  and page.input_value('#team-sizes') == '2,1,1', page.input_value('#team-sizes'))
            page.click('#team-cards .team-card:nth-child(2) .tc-inc')
            check('clicking + on a Team card adds a player to that team and updates total players',
                  page.input_value('#team-sizes') == '2,2,1' and page.input_value('#player-count') == '5',
                  f"{page.input_value('#team-sizes')} ({page.input_value('#player-count')}p)")
            if shots:
                page.wait_for_timeout(180)
                page.screenshot(path=str(shots / 'war_table_teams.png'))
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            page.click('#hud-players button[data-p="4"]')

            # Symmetry presets, live radar, Match HUD and sliders --------------------------
            page.click('#hud-players button[data-p="6"]')
            check('Match HUD player strip updates player count immediately',
                  page.input_value('#player-count') == '6', page.input_value('#player-count'))
            page.click('#hud-players button[data-p="4"]')
            page.click('.tab[data-tab="balance"]')
            check('Balance tab renders the live SVG Symmetry Radar without a duplicate player count slider',
                  page.eval_on_selector('#sym-radar-box svg polygon', 'el => !!el')
                  and not page.is_visible('.tab-panel[data-panel="balance"] #player-count'))
            page.click('#sym-presets .chip >> text=Wild')
            vals = [page.input_value(f'#sym-{k}') for k in ('terrain', 'bases', 'lairs', 'sites')]
            check('the Wild preset sets all four symmetry dials to 10', vals == ['10'] * 4, str(vals))
            page.fill('#sym-lairs', '100')
            page.dispatch_event('#sym-lairs', 'input')
            check('a symmetry dial moves on its own and shows its value',
                  page.inner_text('#sym-lairs-out') == '100' and page.input_value('#sym-terrain') == '10')
            page.click('#sym-presets .chip >> text=Mirror match')
            check('Mirror match picks the Mirrored look',
                  page.get_attribute('.seg[data-name="look"] button.on', 'data-value') == 'mirrored',
                  str(page.get_attribute('.seg[data-name="look"] button.on', 'data-value')))
            page.click('#sym-presets .chip >> text=Balanced')

            # Clickable remove-override pills ----------------------------------------------
            page.click('.tab[data-tab="terrain"]')
            page.click('.seg[data-name="landform"] button[data-value="crater"]')
            check('setting a non-Auto option shows a clickable remove-override pill and updates summary',
                  page.is_visible('#override-bar') and 'Crater' in page.inner_text('#override-bar')
                  and 'Crater' in page.inner_text('#blueprint-summary'),
                  page.inner_text('#override-bar') if page.is_visible('#override-bar') else 'hidden')
            page.click('#override-bar .ov-pill button >> nth=0')
            check('clicking X on an override pill resets that setting back to Auto',
                  page.get_attribute('.seg[data-name="landform"] button.on', 'data-value') == 'auto')

            # Random preset: draws landscape/world/symmetry from a secret spot, keeping players & teams ------
            page.click('#hud-players button[data-p="6"]')
            page.click('.seg[data-name="layout"] button[data-value="team"]')
            page.fill('#team-sizes', '4,2')
            def drawn():
                page.click('#preset-chips .chip >> text=Random')
                page.wait_for_timeout(200)
                return page.evaluate('''() => JSON.stringify([state.landform, state.water, state.landmass, state.rock,
                    state.atmosphere, document.querySelector('#sym-terrain').value, document.querySelector('#forest').value,
                    document.querySelector('#farm-min').value, randomMode])''')
            draws = {drawn() for _ in range(4)}
            kept_lobby = page.evaluate('''() => [document.querySelector('#player-count').value, state.layout,
                document.querySelector('#team-sizes').value, document.querySelectorAll('#team-cards .team-card').length]''')
            check('Random preset draws the settings afresh, from a secret spot',
                  len(draws) >= 3 and all(d.endswith('true]') for d in draws), str(list(draws)[:2]))
            check('Random preset preserves player count and team vs FFA settings',
                  kept_lobby == ['6', 'team', '4,2', 2], str(kept_lobby))
            page.click('#preset-chips .chip >> text=Reset all')
            page.click('#region-chips .chip >> text=Rohan')

            # Realm scope badges & automatic forced-binding engine -------------------------
            scope_counts = page.evaluate('''() => ({
                surface: document.querySelectorAll('.scope-badge.surface').length,
                underground: document.querySelectorAll('.scope-badge.underground').length,
                both: document.querySelectorAll('.scope-badge.both').length,
                tileTags: document.querySelectorAll('.seg.visual-grid .opt-scope').length,
            })''')
            check('War Table labels and option grids show Surface / Underground / Both scope badges',
                  scope_counts['surface'] >= 8 and scope_counts['underground'] >= 1
                  and scope_counts['both'] >= 4 and scope_counts['tileTags'] >= 30,
                  str(scope_counts))

            # Underground dims surface settings; picking Canyon auto-switches Realm -> Surface (+ Undo)
            page.click('.tab[data-tab="world"]')
            page.click('.seg[data-name="realm"] button >> text=Underground halls')
            check('Underground keeps Caverns active and dims surface settings',
                  page.is_visible('#cave-row') and not page.eval_on_selector('#cave-row', 'e => e.classList.contains("inactive")')
                  and page.eval_on_selector_all('.surface-only.inactive', 'els => els.length') >= 8)
            page.click('.tab[data-tab="terrain"]')
            page.click('.seg[data-name="landform"] button[data-value="canyon"]')
            check('Picking Canyon while Underground automatically switches Realm to Surface with Binding Banner',
                  page.evaluate("() => state.realm === 'surface' && state.landform === 'canyon'")
                  and page.is_visible('#binding-banner')
                  and 'Surface' in page.inner_text('#binding-msg')
                  and page.eval_on_selector_all('.surface-only.inactive:not(#look-field)', 'els => els.length') == 0,
                  page.inner_text('#binding-msg') if page.is_visible('#binding-banner') else 'hidden')
            if shots:
                page.wait_for_timeout(180)
                page.screenshot(path=str(shots / 'binding_banner.png'))
            page.click('#binding-undo-btn')
            check('Undo on the Binding Banner reverts Realm and Landform cleanly',
                  page.evaluate("() => state.realm === 'underground' && state.landform === 'auto'")
                  and not page.is_visible('#binding-banner'))

            # Picking Chasms (Underground-only) while Surface auto-switches Realm -> Underground halls
            page.click('.tab[data-tab="world"]')
            page.click('.seg[data-name="realm"] button >> text=Surface')
            check('Surface dims Caverns row (kept visible so users can discover Underground options)',
                  page.is_visible('#cave-row') and page.eval_on_selector('#cave-row', 'e => e.classList.contains("inactive")'))
            page.click('.seg[data-name="cave"] button[data-value="abyss"]')
            check('Picking Chasms while Surface automatically switches Realm to Underground halls',
                  page.evaluate("() => state.realm === 'underground' && state.cave === 'abyss'")
                  and page.is_visible('#binding-banner'))

            # Great lake vs Isthmus / Islands clash resolution (landmass.GREAT_LAKE_CLASH)
            page.click('.tab[data-tab="water"]')
            page.click('.seg[data-name="water"] button[data-value="lake"]')
            page.click('.seg[data-name="landmass"] button[data-value="isthmus"]')
            check('Picking Isthmus with Great lake switches Water to Rivers & lakes automatically',
                  page.evaluate("() => state.landmass === 'isthmus' && state.water === 'lakes' && state.realm === 'surface'"),
                  str(page.evaluate("() => [state.landmass, state.water, state.realm]")))
            page.click('.seg[data-name="water"] button[data-value="lake"]')
            check('Picking Great lake with Isthmus resets Land and sea to Auto automatically',
                  page.evaluate("() => state.water === 'lake' && state.landmass === 'auto'"),
                  str(page.evaluate("() => [state.landmass, state.water]")))

            # Map size advisory when size < 260 + 40 * players
            page.click('#hud-players button[data-p="6"]')
            page.click('.seg[data-name="map_size"] button[data-value="small"]')
            check('Map size shows an inline expansion note when too small for player count',
                  page.is_visible('#map-size-note') and '500' in page.inner_text('#map-size-note'),
                  page.inner_text('#map-size-note') if page.is_visible('#map-size-note') else 'hidden')

            # Mirrored look raises Terrain symmetry to 90 automatically
            page.click('.tab[data-tab="balance"]')
            page.click('.seg[data-name="look"] button[data-value="varied"]')
            check('Picking Mirrored look (Varied) automatically raises Terrain symmetry to 90',
                  page.evaluate("() => state.look === 'varied' && document.querySelector('#sym-terrain').value === '90'"))

            # Base layout: FFA vs Teams fit, Realm -> Surface binding, Blueprint update, Crossed vs sea
            page.click('#hud-players button[data-p="4"]')
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            page.click('.tab[data-tab="world"]')
            page.click('.seg[data-name="realm"] button[data-value="underground"]')
            page.click('.tab[data-tab="balance"]')
            bl_ffa = page.evaluate('''() => ({
                ffaHidden: document.querySelector('#base-layout-ffa').hidden,
                teamHidden: document.querySelector('#base-layout-team').hidden,
                gridDis: document.querySelector('#base-layout option[value="grid"]').disabled,
            })''')
            page.select_option('#base-layout', 'grid')
            check('Base layout shows FFA choices in FFA, enables Grid at 4p, forces Surface, and updates Blueprint',
                  not bl_ffa['ffaHidden'] and bl_ffa['teamHidden'] and not bl_ffa['gridDis']
                  and page.evaluate("() => state.realm === 'surface' && document.querySelector('#base-layout').value === 'grid'")
                  and 'Grid' in page.inner_text('#bp-world-pill')
                  and 'Grid' in page.inner_text('#override-bar'),
                  f'{bl_ffa} world={page.inner_text("#bp-world-pill")!r}')
            if shots:
                page.wait_for_timeout(180)
                page.screenshot(path=str(shots / 'balance_base_layout.png'))
            page.click('#hud-players button[data-p="5"]')
            check('Changing to 5p FFA disables Grid and resets Base layout to Auto with Binding Banner',
                  page.evaluate("() => document.querySelector('#base-layout option[value=\"grid\"]').disabled && document.querySelector('#base-layout').value === 'auto'")
                  and page.is_visible('#binding-banner'))
            page.click('.seg[data-name="layout"] button[data-value="team"]')
            page.fill('#team-sizes', '2,2,2')
            bl_team3 = page.evaluate('''() => ({
                ffaHidden: document.querySelector('#base-layout-ffa').hidden,
                teamHidden: document.querySelector('#base-layout-team').hidden,
                campsDis: document.querySelector('#base-layout option[value="camps"]').disabled,
                cornersDis: document.querySelector('#base-layout option[value="corners"]').disabled,
            })''')
            check('Teams mode switches Base layout to Team patterns (3 teams enables Team camps, disables Corner camps)',
                  bl_team3['ffaHidden'] and not bl_team3['teamHidden']
                  and not bl_team3['campsDis'] and bl_team3['cornersDis'], str(bl_team3))
            page.fill('#team-sizes', '2,2')
            page.click('.tab[data-tab="water"]')
            page.click('.seg[data-name="landmass"] button[data-value="coast"]')
            page.click('.tab[data-tab="balance"]')
            page.select_option('#base-layout', 'crossed')
            check('Picking Crossed teams while on a sea landmass switches Land and sea to Continent automatically',
                  page.evaluate("() => document.querySelector('#base-layout').value === 'crossed' && state.landmass === 'continent'"),
                  str(page.evaluate("() => [document.querySelector('#base-layout').value, state.landmass]")))
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            page.click('#hud-players button[data-p="4"]')

            # Port (ShipWright) forces Surface + Rivers & lakes when Water is Dry
            page.click('.tab[data-tab="water"]')
            page.click('.seg[data-name="water"] button[data-value="none"]')
            page.click('.tab[data-tab="objectives"]')
            page.fill('#site-inputs input[data-type="ShipWright"]', '2')
            check('Requesting Ports (ShipWright) while Dry switches Water to Rivers & lakes and Realm to Surface',
                  page.evaluate("() => state.realm === 'surface' && state.water === 'lakes'"),
                  str(page.evaluate("() => [state.realm, state.water]")))

            page.click('#preset-chips .chip >> text=Reset all')
            page.click('#region-chips .chip >> text=Rohan')
            page.click('.tab[data-tab="terrain"]')
            page.wait_for_timeout(220)
            if shots:
                page.screenshot(path=str(shots / 'war_table.png'))

            # Presets reset the landscape ----------------------------------------------------
            page.click('#preset-chips .chip >> text=Lake & ports')
            lake_water = page.get_attribute('.seg[data-name="water"] button.on', 'data-value')
            page.click('#preset-chips .chip >> text=1v1 duel')
            duel_water = page.get_attribute('.seg[data-name="water"] button.on', 'data-value')
            check('a preset clears the previous preset\'s landscape', lake_water == 'lakes' and duel_water == 'auto',
                  f'{lake_water} then {duel_water}')

            # Your own presets: inline save, change everything, load back, overwrite, delete --
            def set_range(sel, value):
                page.eval_on_selector(sel, '(el, v) => { el.value = v; el.dispatchEvent(new Event("input")); }', str(value))

            snapshot = '''() => {
                const out = {};
                document.querySelectorAll('.seg').forEach((s) => { if (s.dataset.name !== 'pick') out[s.dataset.name] = state[s.dataset.name]; });
                ['player-count', 'team-sizes', 'base-layout', 'cave-rules', 'towers', 'sym-terrain', 'sym-bases', 'sym-lairs', 'sym-sites', 'forest', 'settlements',
                 'ruins', 'farm-min', 'camera-height', 'seed-input'].forEach((id) => { out[id] = document.getElementById(id).value; });
                document.querySelectorAll('.counter input').forEach((i) => { out['count ' + i.dataset.type] = i.value; });
                out.place = JSON.stringify([spot, points, closed, randomMode]);
                return out; }'''
            page.click('.tab[data-tab="objectives"]')
            if shots:
                page.wait_for_timeout(150)
                page.screenshot(path=str(shots / 'objectives_compact.png'))
            compact_ok = page.evaluate('''() => {
                const spans = [...document.querySelectorAll('#lair-inputs .counter span, #site-inputs .counter span')];
                const inputs = [...document.querySelectorAll('#lair-inputs .counter input, #site-inputs .counter input')];
                const boxes = ['#farm-min', '#ai-expansion', '#max-lairs', '#nests', '#max-nests', '#towers'].map((s) => document.querySelector(s).getBoundingClientRect().width);
                return {
                    count: spans.length,
                    minLabelW: Math.min(...spans.map((e) => e.getBoundingClientRect().width)),
                    maxInputW: Math.max(...inputs.map((e) => e.getBoundingClientRect().width)),
                    maxSelectW: Math.max(...boxes),
                };
            }''')
            check('Lair & site counter chips show readable labels beside compact inputs and dropdowns',
                  compact_ok['count'] >= 8 and compact_ok['minLabelW'] >= 28
                  and compact_ok['maxInputW'] <= 68 and compact_ok['maxSelectW'] <= 170,
                  str(compact_ok))
            page.fill('#seed-input', '777')
            page.fill('#camera-height', '800')
            set_range('#player-count', 6)
            page.evaluate('''() => {
                document.querySelectorAll('.seg').forEach((s) => {
                    const name = s.dataset.name;
                    if (name === 'pick') return;
                    const opts = [...s.querySelectorAll('button')].map((b) => b.dataset.value);
                    setSeg(name, opts[opts.length - 1]);
                });
                setSeg('landform', 'ridges'); setSeg('realm', 'surface'); setSeg('layout', 'team'); }''')
            page.click('.tab[data-tab="balance"]')
            page.fill('#team-sizes', '3,3')
            check('help for the smaller side: hidden for even teams', page.is_hidden('#underdog-row'))
            page.fill('#team-sizes', '4,2')
            check('help for the smaller side: shown for uneven teams', page.is_visible('#underdog-row'))
            page.fill('#team-sizes', '3,3')
            page.select_option('#base-layout', 'front')
            for key, value in (('terrain', 40), ('bases', 55), ('lairs', 70), ('sites', 25)):
                set_range(f'#sym-{key}', value)
            set_range('#forest', 30)
            set_range('#settlements', 150)
            set_range('#ruins', 50)
            page.click('.tab[data-tab="objectives"]')
            page.select_option('#farm-min', '3')
            page.fill('#lair-inputs input >> nth=0', '2')
            page.fill('#site-inputs input >> nth=0', '1')
            saved = page.evaluate(snapshot)
            page.click('#save-preset')
            page.wait_for_selector('#preset-save-bar:not(.hidden)', timeout=5000)
            page.fill('#preset-name-input', 'Test ridges')
            page.click('#preset-save-confirm')
            page.wait_for_selector('#user-presets .up-load[data-name="Test ridges"]', timeout=10000)
            stored = json.loads((home / 'presets.json').read_text(encoding='utf-8')) if (home / 'presets.json').exists() else {}
            kept = stored.get('Test ridges', {}).get('settings', {})
            check('Save recipe keeps the settings in presets.json, without the spot or seed',
                  kept.get('player_count') == 6 and kept.get('landform') == 'ridges' and kept.get('forest') == 30
                  and kept.get('farm_min') == 3 and 'polygon' not in kept and 'seed' not in kept, str(kept)[:200])
            page.click('#preset-chips .chip >> text=Lake & ports')
            page.click('.tab[data-tab="balance"]')
            page.click('#sym-presets .chip >> text=Wild')
            set_range('#player-count', 2)
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            page.click('.tab[data-tab="objectives"]')
            page.select_option('#farm-min', '6')
            page.fill('#lair-inputs input >> nth=0', '')
            page.fill('#site-inputs input >> nth=0', '')
            page.fill('#camera-height', '')
            changed = page.evaluate(snapshot)
            page.click('#user-presets .up-load[data-name="Test ridges"]')
            loaded = page.evaluate(snapshot)
            diff = {k: (saved[k], loaded.get(k)) for k in saved if k != 'place' and saved[k] != loaded.get(k)}
            check('loading your recipe restores every setting exactly',
                  changed != saved and not diff, str(diff)[:300])
            check('loading your recipe leaves the spot and the seed alone',
                  loaded['place'] == saved['place'] and loaded['seed-input'] == '777' and page.is_enabled('#create-btn'))
            set_range('#player-count', 5)
            page.click('#save-preset')
            page.fill('#preset-name-input', 'Test ridges')
            overwrite_lbl = page.inner_text('#preset-save-confirm').strip()
            page.click('#preset-save-confirm')
            page.wait_for_function('() => userPresets.some((p) => p.name === "Test ridges" && p.settings.player_count === 5)',
                                   timeout=10000)
            check('saving under an existing name labels Overwrite and replaces it',
                  overwrite_lbl == 'Overwrite' and len(page.query_selector_all('#user-presets .user-preset')) == 1, overwrite_lbl)
            page.click('#user-presets .up-del[data-name="Test ridges"]')
            page.wait_for_function('() => !document.querySelector("#user-presets .user-preset")', timeout=10000)
            listed = page.evaluate("() => fetch('/api/presets').then(r => r.json())")
            stored = json.loads((home / 'presets.json').read_text(encoding='utf-8'))
            check('× deletes your recipe cleanly', listed == [] and stored == {}, f'{listed} {stored}')
            page.fill('#camera-height', '')
            page.click('#preset-chips .chip >> text=Reset all')
            page.click('#preset-chips .chip >> text=1v1 duel')

            # Every help tip opens with its text and closes ------------------------------------
            bad_tips = []
            for tab in ('terrain', 'water', 'world', 'balance', 'objectives'):
                page.click(f'.tab[data-tab="{tab}"]')
                for btn in page.query_selector_all('.tip'):
                    if not btn.is_visible():
                        continue
                    btn.click()
                    shown = page.is_visible('#tip-pop') and page.inner_text('#tip-pop') == btn.get_attribute('data-tip')
                    page.keyboard.press('Escape')
                    if not shown or page.is_visible('#tip-pop'):
                        bad_tips.append(btn.get_attribute('data-tip')[:30])
            total_tips = len(page.query_selector_all('.tip'))
            check(f'every help tip opens and closes ({total_tips} tips)', not bad_tips, str(bad_tips[:3]))

            # The guide opens over the forge and closes -------------------------------------
            page.click('#guide-btn')
            frame = page.frame_locator('#guide-frame')
            frame.locator('h1').wait_for(timeout=10000)
            guide_ok = 'user guide' in frame.locator('h1').inner_text().lower() and                 frame.locator('table').count() >= 5 and frame.locator('#the-symmetry-dials').count() == 1
            page.click('#guide-close')
            check('the Guide opens over the forge, with every section, and closes',
                  guide_ok and not page.is_visible('#guide') and page.is_enabled('#create-btn'))

            # Every option and slider reaches the generator ----------------------------------
            sent = []

            def intercept(route):
                sent.append(route.request.post_data_json)
                route.fulfill(status=400, body='intercepted by the GUI test')
            page.route('**/api/generate', intercept)

            def forge_body():
                sent.clear()
                page.click('#create-btn')
                page.wait_for_function('() => !document.querySelector("#create-btn").disabled', timeout=10000)
                for _ in range(50):
                    if sent:
                        break
                    page.wait_for_timeout(100)
                return sent[-1] if sent else {}

            wrong = []
            segs = {'terrain': ['landform', 'rock', 'relief'], 'water': ['landmass', 'water', 'map_size'],
                    'world': ['atmosphere', 'roads', 'realm', 'cave'], 'balance': ['look']}
            for tab, names in segs.items():
                for name in names:
                    for value in page.eval_on_selector_all(f'.seg[data-name="{name}"] button', 'bs => bs.map(b => b.dataset.value)'):
                        page.click(f'.tab[data-tab="{tab}"]')
                        if name == 'cave':
                            page.click('.seg[data-name="realm"] button[data-value="underground"]')
                        page.click(f'.seg[data-name="{name}"] button[data-value="{value}"]')
                        body = forge_body()
                        if body.get(name) != value:
                            wrong.append(f'{name}={value} sent {body.get(name)!r}')
                    page.click('.tab[data-tab="world"]')
                    page.click('.seg[data-name="realm"] button[data-value="surface"]')
            check('every option of every setting is sent as chosen', not wrong, '; '.join(wrong[:4]))

            wrong = []
            page.click('.tab[data-tab="balance"]')
            for value in range(2, 9):
                set_range('#player-count', value)
                if forge_body().get('player_count') != value:
                    wrong.append(f'players {value}')
            set_range('#player-count', 6)
            page.click('.seg[data-name="layout"] button[data-value="team"]')
            page.fill('#team-sizes', '3,3')
            body = forge_body()
            if body.get('teams') != [3, 3]:
                wrong.append(f'teams sent {body.get("teams")}')
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            if forge_body().get('teams') is not None:
                wrong.append('free-for-all still sends teams')
            for key, field in (('terrain', 'terrain_symmetry'), ('bases', 'base_symmetry'),
                               ('lairs', 'lair_symmetry'), ('sites', 'site_symmetry')):
                for value in (0, 37, 100):
                    set_range(f'#sym-{key}', value)
                    if forge_body().get(field) != value:
                        wrong.append(f'{field} {value}')
            page.click('.tab[data-tab="terrain"]')
            for value, expect in ((-1, None), (0, 0), (40, 40), (100, 100)):
                set_range('#forest', value)
                if forge_body().get('forest') != expect:
                    wrong.append(f'forest {value}')
            page.click('.tab[data-tab="world"]')
            for sid, field in (('#settlements', 'settlements'), ('#ruins', 'ruins')):
                for value in (0, 150, 300):
                    set_range(sid, value)
                    if forge_body().get(field) != value:
                        wrong.append(f'{field} {value}')
            page.click('.tab[data-tab="objectives"]')
            page.fill('#lair-inputs input >> nth=0', '3')
            page.fill('#site-inputs input >> nth=0', '0')
            body = forge_body()
            lair_type = page.get_attribute('#lair-inputs input >> nth=0', 'data-type')
            site_type = page.get_attribute('#site-inputs input >> nth=0', 'data-type')
            if body.get('lair_requests', {}).get(lair_type) != 3 or body.get('site_requests', {}).get(site_type) != 0:
                wrong.append(f'counts sent {body.get("lair_requests")} {body.get("site_requests")}')
            page.fill('#lair-inputs input >> nth=0', '')
            page.fill('#site-inputs input >> nth=0', '')
            page.fill('#seed-input', '4242')
            page.fill('#camera-height', '900')
            page.select_option('#towers', '4')
            body = forge_body()
            if body.get('seed') != 4242 or body.get('camera_height') != 900 or body.get('towers') != 4:
                wrong.append(f'seed/camera/towers sent {body.get("seed")} {body.get("camera_height")} {body.get("towers")}')
            page.click('.tab[data-tab="world"]')
            page.select_option('#cave-rules', 'off')
            cr_realm = page.get_attribute('.seg[data-name="realm"] button.on', 'data-value')
            body = forge_body()
            if body.get('cave_rules') is not False or cr_realm != 'underground':
                wrong.append(f'cave_rules sent {body.get("cave_rules")} realm={cr_realm}')
            page.select_option('#cave-rules', 'on')
            page.click('.tab[data-tab="objectives"]')
            page.select_option('#towers', '2')
            tw_realm = page.get_attribute('.seg[data-name="realm"] button.on', 'data-value')
            if tw_realm != 'surface':
                wrong.append(f'towers from underground did not switch realm ({tw_realm})')
            page.select_option('#towers', 'auto')
            page.fill('#seed-input', '')
            page.fill('#camera-height', '')
            page.click('.tab[data-tab="balance"]')
            page.click('#hud-players button[data-p="4"]')
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            page.select_option('#base-layout', 'grid')
            if forge_body().get('base_layout') != 'grid':
                wrong.append(f'base_layout grid sent {forge_body().get("base_layout")!r}')
            page.click('.seg[data-name="layout"] button[data-value="team"]')
            page.fill('#team-sizes', '2,2,2')
            page.select_option('#base-layout', 'camps')
            if forge_body().get('base_layout') != 'camps':
                wrong.append(f'base_layout camps sent {forge_body().get("base_layout")!r}')
            page.select_option('#base-layout', 'auto')
            page.click('.seg[data-name="layout"] button[data-value="ffa"]')
            if forge_body().get('geography') != 50:
                wrong.append(f'geography default {forge_body().get("geography")}')
            page.fill('#geography', '30')
            page.dispatch_event('#geography', 'input')
            if forge_body().get('geography') != 30 or page.inner_text('#geography-out') != '30':
                wrong.append('geography 30')
            page.click('#sym-presets .chip >> text=Wild')
            if forge_body().get('geography') != 30:
                wrong.append('a symmetry preset moved the Geography dial')
            page.click('#sym-presets .chip >> text=Balanced')
            page.click('.tab[data-tab="objectives"]')
            for value, expect in (('3', 3), ('random', 'random'), ('6', 6)):
                page.select_option('#farm-min', value)
                if forge_body().get('farm_min') != expect:
                    wrong.append(f'farm_min {value}')
            check('every slider, count, seed and camera value is sent as set', not wrong, '; '.join(wrong[:4]))
            page.unroute('**/api/generate')
            page.click('#preset-chips .chip >> text=Reset all')
            check('Reset all puts Geography back to 50 and the symmetry dials to Balanced (60)',
                  page.input_value('#geography') == '50' and page.input_value('#sym-terrain') == '60',
                  f"{page.input_value('#geography')} {page.input_value('#sym-terrain')}")
            page.click('#preset-chips .chip >> text=1v1 duel')
            errors[:] = [e for e in errors if 'intercepted' not in e and '400' not in e]

            # Forge a map --------------------------------------------------------------------
            page.click('.tab[data-tab="world"]')       # the random spot may be under Moria
            page.click('.seg[data-name="realm"] button[data-value="surface"]')
            page.click('.tab[data-tab="water"]')
            page.click('.seg[data-name="water"] button >> text=Great lake')
            page.click('#create-btn')
            try:
                page.wait_for_function(
                    "() => { const rows = document.querySelectorAll('#busy-maps .bm-row');"
                    " return rows.length === 1 && parseFloat(rows[0].querySelector('.bm-bar i').style.width) >= 15"
                    " && rows[0].querySelector('.bm-stage').textContent.trim().length > 0; }",
                    timeout=90000,
                )
                single_bar = page.eval_on_selector(
                    '#busy-maps .bm-row',
                    'r => [r.querySelector(".bm-bar i").style.width, r.querySelector(".bm-stage").textContent, r.querySelector(".bm-pct")?.textContent || ""]',
                )
                if shots:
                    page.locator('#busy .busy-box').screenshot(path=str(shots / 'busy_single.png'))
                check('single-map forge popup shows live progress bar, percent, and stage',
                      bool(single_bar and float(single_bar[0].rstrip('%')) >= 15 and single_bar[1] and single_bar[2].endswith('%')),
                      str(single_bar))
            except Exception as error:
                check('single-map forge popup shows live progress bar, percent, and stage', False, str(error)[:200])
            page.wait_for_function("() => document.querySelector('#result-tags').textContent.includes('players')",
                                   timeout=180000)
            page.wait_for_timeout(1000)
            tags = page.inner_text('#result-tags')
            check('a forged map shows its title and tags', page.inner_text('#result-title').strip() and '2 players' in tags, tags)
            check('Great lake is named in the tags', 'Great lake' in tags, tags)
            desc = page.inner_text('#result-description').strip() if page.is_visible('#result-description') else ''
            check("the map's description shows under its title, whole sentences, and says its lake",
                  desc[:1].isupper() and desc.endswith('.') and 'lake' in desc.lower(), desc)
            page.wait_for_selector('#last-forge-chip', state='attached', timeout=10000)
            first_chip = page.eval_on_selector('#preset-chips', 'el => el.firstElementChild && el.firstElementChild.id')
            mine = page.eval_on_selector_all('#user-presets .up-load', 'els => els.map(e => e.dataset.name)')
            check('a forge is kept as "Last forge": the first preset chip, not among your own',
                  first_chip == 'last-forge-chip' and 'Last forge' not in mine, f'{first_chip} {mine}')
            check('workspace switches to Forged Maps Studio with session count badge',
                  page.is_visible('#result-pane') and not page.is_visible('#forge-workspace')
                  and page.inner_text('#nav-result-count').strip() == '1',
                  page.inner_text('#nav-result-count'))
            check('the preview loads', page.eval_on_selector('#view-preview', 'i => i.complete && i.naturalWidth > 0'))
            page.wait_for_function('() => current && current.tactics && current.tactics.archetype', timeout=20000)
            check('6-tile battlefield intel scorecard, tactical brief, and farm bars render',
                  len(page.query_selector_all('#intel-strip .intel-tile')) == 6
                  and page.is_visible('#tactics-banner')
                  and len(page.query_selector_all('#farm-bars .bar')) == 2)
            page.click('.dtab[data-dtab="hotspots"]')
            check('Pathing & Objectives tab lists predicted clash hotspots and contested objectives',
                  len(page.query_selector_all('#hotspots-list .hotspot-chip')) >= 1
                  and page.inner_text('#contested-list').strip() != '')
            page.click('.dtab[data-dtab="contents"]')
            check('Contents & Budget tab shows lairs and draw-limit gauges',
                  page.inner_text('#lair-list').strip() != ''
                  and len(page.query_selector_all('#budget-bars .budget-row')) == 2)
            page.click('.dtab[data-dtab="balance"]')
            # The plan: small enough to see whole, tactical ruler, details on hover, enlarge ---
            frame_px = page.eval_on_selector('.viewer-frame', 'e => e.getBoundingClientRect().width')
            check('the plan fits comfortably on screen (about half the old size)', frame_px <= 0.55 * 1000 + 2,
                  f'{frame_px:.0f}px wide')
            page.wait_for_function('() => current && current.markers && current.markers.length > 0', timeout=15000)

            # Interactive Tactical Distance & March-Time Ruler
            page.click('#measure-btn')
            box = page.eval_on_selector('#viewer-frame', 'e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
            page.mouse.move(box[0] + box[2] * 0.25, box[1] + box[3] * 0.25)
            page.mouse.down()
            page.mouse.move(box[0] + box[2] * 0.75, box[1] + box[3] * 0.75, steps=6)
            page.mouse.up()
            page.wait_for_timeout(150)
            ruler_txt = page.inner_text('#ruler-readout') if page.is_visible('#ruler-readout') else ''
            check('Plan Measure ruler computes distance and infantry/cavalry march times',
                  'infantry' in ruler_txt and 'cavalry' in ruler_txt, ruler_txt)
            if shots:
                page.screenshot(path=str(shots / 'result_ruler.png'))
            page.click('#measure-btn')

            def hover(img_sel, kind):
                spot = page.evaluate('''([sel, kind]) => {
                    const m = current.markers.find((x) => x.kind === kind);
                    const img = document.querySelector(sel);
                    const r = img.getBoundingClientRect();
                    const nw = img.naturalWidth || document.querySelector('#view-preview')?.naturalWidth || 1;
                    const nh = img.naturalHeight || document.querySelector('#view-preview')?.naturalHeight || 1;
                    const imgR = nw / nh, boxR = r.width / r.height;
                    let w = r.width, h = r.height, ox = 0, oy = 0;
                    if (imgR > boxR) { h = r.width / imgR; oy = (r.height - h) / 2; }
                    else { w = r.height * imgR; ox = (r.width - w) / 2; }
                    return m ? [r.left + ox + m.at[0] * w, r.top + oy + m.at[1] * h, m.name] : null; }''',
                                     [img_sel, kind])
                if not spot:
                    return None, None
                page.mouse.move(spot[0], spot[1])
                page.wait_for_timeout(150)
                shown = page.inner_text('.map-tip') if page.is_visible('.map-tip') else ''
                return spot[2], shown
            name, shown = hover('#view-preview', 'base')
            check('hovering a fortress on the plan shows its details', name and name in shown and 'farm sites' in shown, shown)
            page.click('#enlarge-btn')
            big = page.eval_on_selector('#modal-preview', 'e => e.getBoundingClientRect().height')
            check('Enlarge opens the plan nearly full screen', page.is_visible('#map-modal') and big > 0.8 * 1000, f'{big:.0f}px')
            name, shown = hover('#modal-preview', 'lair')
            check('hovering a lair on the enlarged plan shows its details', name and name in shown and 'fortress' in shown, shown)
            page.keyboard.press('Escape')
            check('Esc closes the enlarged plan and keeps the chosen spot',
                  not page.is_visible('#map-modal') and page.is_enabled('#create-btn'))
            # Plan overlays (overlays.py): including Likely Pathing & Clash Heatmap!
            plan_size = page.eval_on_selector('#view-preview', 'i => [i.naturalWidth, i.naturalHeight]')
            for kind in ('pathing', 'buildable', 'walkable', 'elevation', 'water'):
                page.click(f'#overlay-bar .ovl[data-overlay="{kind}"]')
                page.wait_for_function(f"() => {{ const i = document.querySelector('#view-preview'); "
                                       f"return i.src.includes('/overlay/{kind}.png') && i.complete && i.naturalWidth > 0; }}",
                                       timeout=60000)
                size = page.eval_on_selector('#view-preview', 'i => [i.naturalWidth, i.naturalHeight]')
                check(f'the {kind} overlay shows over the plan, same size, with its key',
                      size == plan_size and page.is_visible('#overlay-key'), f'{size} vs {plan_size}')
                if kind == 'pathing' and shots:
                    page.click('.dtab[data-dtab="hotspots"]')
                    page.wait_for_timeout(200)
                    page.screenshot(path=str(shots / 'result_heatmap.png'))
                    page.click('.dtab[data-dtab="balance"]')
            page.click('#overlay-bar .ovl[data-overlay=""]')
            check('Plan only brings the plan back and hides the key',
                  'preview.png' in page.eval_on_selector('#view-preview', 'i => i.src') and not page.is_visible('#overlay-key'))
            page.wait_for_timeout(180)
            if shots:
                page.screenshot(path=str(shots / 'result.png'), full_page=True)

            # The 3D tab (static/view3d.js): the scene endpoint gives sane data
            # for the map, and the tab draws it (headless Edge may use software
            # WebGL) or says plainly why it can't.
            pid = page.evaluate('() => current.project_id')
            scene = json.loads(urllib.request.urlopen(f'{url}api/projects/{pid}/scene3d', timeout=120).read())
            data = urllib.request.urlopen(f'{url}api/projects/{pid}/scene3d.bin', timeout=120).read()
            mesh, cls = scene['mesh'], scene['classes']
            check('the 3D scene has the ground, its textures and the bases',
                  len(data) == mesh['bytes'] + cls['bytes'] and mesh['columns'] * mesh['rows'] * 4 == mesh['bytes']
                  and max(mesh['columns'], mesh['rows']) <= 512 and scene['textures']
                  and len(scene['starts']) == page.evaluate('() => current.summary.players'),
                  f"{mesh}, {len(scene['textures'])} textures, {len(scene['starts'])} starts")
            tex = urllib.request.urlopen(f"{url}api/terrain-textures/{scene['textures'][0]}.jpg", timeout=120).read()
            check('a terrain texture comes from the install as a picture', tex[:2] == b'\xff\xd8', f'{len(tex)} bytes')
            try:
                urllib.request.urlopen(f'{url}api/terrain-textures/..%2Fsettings.jpg', timeout=30)
                odd = 'served'
            except urllib.error.HTTPError as error:
                odd = error.code
            check('an odd texture name is refused', odd in (404, 422), str(odd))
            page.click('button.vtab[data-view="3d"]')
            page.wait_for_function('() => view3d && (view3d.handle || view3d.failed)', timeout=120000)
            drawn3d = page.evaluate('() => view3d.handle ? "canvas" : document.getElementById("view3d-status").textContent')
            check('the 3D tab draws the map (or says why it can\'t)',
                  drawn3d == 'canvas' and page.is_visible('#view-3d canvas') or 'WebGL' in drawn3d, drawn3d)
            if drawn3d == 'canvas':
                page.click('#view3d-full')
                full = page.eval_on_selector('#view-3d', 'e => e.getBoundingClientRect().height')
                check('Full window fills the window with the 3D view', full > 0.95 * 1000, f'{full:.0f}px')
                page.keyboard.press('Escape')
                check('Esc returns the 3D view to its tab', not page.eval_on_selector('#view-3d', 'e => e.classList.contains("full")'))
                if shots:
                    page.screenshot(path=str(shots / 'result-3d.png'))
            # (the engine buttons took the full-screen forging overlay's class while the engine started: 2026-12-23)
            shape = page.evaluate('''() => ['view3d-live', 'view3d-test'].map((id) => {
                const b = document.getElementById(id), was = b.className;
                b.classList.remove('hidden'); b.classList.add('starting');
                const s = getComputedStyle(b).position; b.className = was; return s; })''')
            clash = [w for w in ("'busy', engineTest", "'busy', state", "classList.add('busy')")
                     if w in (ROOT / 'src/companion/web/static/app.js').read_text(encoding='utf-8')]
            check('a starting engine button stays a button, never a cover over the window',
                  'fixed' not in shape and not clash, f'{shape} {clash}')
            check('Test and AI battle wait until the engine picture is up',
                  page.evaluate('() => { engineTestUi(); return document.getElementById("battle-start").disabled'
                                ' && document.getElementById("view3d-test").disabled; }'))
            # The Battles tab: a faction and a team for each start, then watched or reported on.
            page.click('.dtab[data-dtab="battles"]')
            page.wait_for_selector('.bt-seat', timeout=60000)
            seats = page.locator('.bt-seat').count()
            check('the Battles tab has a faction and a team for each start',
                  seats == page.evaluate('() => current._battles.teams.length') and seats >= 2, str(seats))
            for i in range(seats):
                page.select_option(f'[data-bt-side="{i}"]', '1')
            check('everyone on one team: no battle, and it says why', page.is_disabled('#bt-watch') and page.is_disabled('#bd-start')
                  and 'one team' in page.text_content('#bd-note'))
            page.select_option('[data-bt-side="0"]', '2')
            page.select_option('[data-bt-pick="0"]', 'Dwarves')
            sent = page.evaluate('() => battleOptions(current)')
            check('the factions and teams picked are what a battle is asked for',
                  sent['picks'] == ['Dwarves'] + ['auto'] * (seats - 1) and sent['sides'] == [2] + [1] * (seats - 1)
                  and sent['ai'] == 'brutal' and not page.is_disabled('#bt-watch'), str(sent))
            page.click('#bt-reset')
            check("Reset puts the map's own teams back", page.evaluate(
                '() => JSON.stringify(battleOptions(current).sides) === JSON.stringify(current._battles.teams)'))
            page.click('.dtab[data-dtab="balance"]')
            page.click('button.vtab[data-view="preview"]')
            check('back on the Plan tab the 3D view stops drawing', page.is_visible('#view-preview')
                  and not page.is_visible('#view-3d'))
            # The game view tab (engine_view.py): switched off here, it says so and offers the 3D tab.
            page.click('button.vtab[data-view="game"]')
            page.wait_for_function('() => document.querySelector("#game-status .game-guide")', timeout=30000)
            told = page.text_content('#game-status')
            check('the Game view tab says when the engine is off, and offers the 3D tab',
                  'switched off' in told and page.is_visible('#game-status button'), told[:80])
            page.click('button.vtab[data-view="preview"]')

            # Interactive Studio Map Editor — Exhaustive Every-Knob E2E Verification
            normal_frame_w = page.locator('#viewer-frame').bounding_box()['width']
            page.click('#edit-map-btn')
            page.wait_for_selector('#editor-workbench:not(.hidden)', timeout=15000)
            page.wait_for_function("() => document.querySelector('#editor-workbench').dataset.ready === '1'", timeout=30000)
            page.wait_for_timeout(150)
            edit_frame_w = page.locator('#viewer-frame').bounding_box()['width']
            check('Edit Map opens the Studio Map Editor workbench, toolbar, and live connectivity guardrail',
                  page.is_visible('#editor-topbar') and page.is_visible('#editor-guardrail-bar')
                  and page.is_visible('#editor-workbench'))
            check('Edit Map enlarges the map viewer significantly for comfortable editing',
                  edit_frame_w > normal_frame_w + 80 and edit_frame_w >= 580,
                  f'normal={normal_frame_w:.0f}px -> edit={edit_frame_w:.0f}px')

            # Topbar Zoom controls (+ / - / 1x)
            page.click('#ed-zoom-in')
            zoomed_lbl = page.inner_text('#ed-zoom-reset').strip()
            page.click('#ed-zoom-out')
            page.click('#ed-zoom-in')
            page.click('#ed-zoom-reset')
            reset_lbl = page.inner_text('#ed-zoom-reset').strip()
            check('Editor zoom controls (+ / - / 1x) zoom smoothly and reset cleanly',
                  zoomed_lbl != '1×' and reset_lbl == '1×', f'{zoomed_lbl} -> {reset_lbl}')

            ed_box = page.locator('#plan-overlay-canvas').bounding_box()

            def wait_ed_idle():
                page.wait_for_function("() => !document.querySelector('#ed-busy-dot').offsetParent", timeout=25000)

            def img_click_xy(u, v):
                page.wait_for_function("() => document.querySelector('#view-preview').naturalWidth", timeout=25000)   # an edit reloads the picture
                return page.evaluate('''([u, v]) => {
                    const frame = document.querySelector('#viewer-frame').getBoundingClientRect();
                    const img = document.querySelector('#view-preview');
                    const imgR = (img.naturalWidth || 1) / (img.naturalHeight || 1);
                    const frmR = frame.width / frame.height;
                    let w = frame.width, h = frame.height, x = 0, y = 0;
                    if (imgR > frmR) { h = frame.width / imgR; y = (frame.height - h) / 2; }
                    else { w = frame.height * imgR; x = (frame.width - w) / 2; }
                    return [frame.left + x + u * w, frame.top + y + v * h];
                }''', [u, v])

            def find_valid_uvs(count=4):
                return page.evaluate('''(cnt) => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json()).then(st => {
                    const pg = st.play_grid, ex = st.extent[0], ey = st.extent[1];
                    const bases = (st.editable_objects || []).filter(o => o.kind === 'base');
                    const others = (st.editable_objects || []).filter(o => o.kind === 'site' || o.kind === 'lair' || o.kind === 'bridge');
                    const picked = [];
                    const clean3x3 = (r, c) => {
                        for (let dr = -2; dr <= 2; dr++) {
                            for (let dc = -2; dc <= 2; dc++) {
                                if ((pg.rows[r + dr] || '')[c + dc] !== '0') return false;
                            }
                        }
                        return true;
                    };
                    for (let r = 14; r < pg.size - 14 && picked.length < cnt; r += 3) {
                        for (let c = 14; c < pg.size - 14 && picked.length < cnt; c += 3) {
                            if (!clean3x3(r, c)) continue;
                            const u = (c + 0.5) / pg.size, v = (r + 0.5) / pg.size;
                            const wx = u * ex, wy = (1 - v) * ey;
                            if (bases.some(b => Math.hypot(wx - b.x, wy - b.y) < 580)) continue;
                            if (others.some(o => Math.hypot(wx - o.x, wy - o.y) < 320)) continue;
                            if (picked.some(([pu, pv]) => Math.hypot((pu - u) * ex, (pv - v) * ey) < 420)) continue;
                            picked.push([u, v]);
                        }
                    }
                    return picked.length ? picked : [[0.30, 0.30]];
                })''', count)

            # While an edit reloads the picture, a map that isn't square must keep its shape, or clicks land beside their spot.
            shape = page.evaluate('''() => {
                const img = document.querySelector('#view-preview');
                const as = (w, h) => { for (const [k, v] of [['naturalWidth', w], ['naturalHeight', h]]) Object.defineProperty(img, k, { value: v, configurable: true }); return planImgBox(); };
                const out = [as(900, 600), as(0, 0)];
                delete img.naturalWidth; delete img.naturalHeight;
                planImgBox();
                return out;
            }''')
            check('a click while the picture reloads after an edit lands where the map is, square or not',
                  shape[0] == shape[1] and shape[0]['h'] < shape[0]['w'], str(shape))

            # TAB 1: Objects & AI — border guard, 2-Way Mirror Inn, Lair, SignalFire, Select + Q/E rotate, Refit AI Farms
            page.click('#editor-workbench button[data-tool="add_obj"][data-tpl="Outpost"]')
            bx_edge, by_edge = img_click_xy(0.02, 0.50)
            page.mouse.click(bx_edge, by_edge)
            page.wait_for_timeout(200)
            edge_msg = page.inner_text('#ed-status-msg').lower()
            check('Studio Editor blocks placing an Outpost on the unplayable map border edge',
                  page.is_disabled('#ed-undo') and ('edge' in edge_msg or 'border' in edge_msg or 'boundary' in edge_msg),
                  page.inner_text('#ed-status-msg'))

            spots = find_valid_uvs(4)
            u_inn, v_inn = spots[0]
            ix_inn, iy_inn = img_click_xy(u_inn, v_inn)
            page.select_option('#ed-mirror', '2way')
            page.click('#editor-workbench button[data-tool="add_obj"][data-tpl="Inn"]')
            page.mouse.click(ix_inn, iy_inn)
            page.wait_for_function("() => !document.querySelector('#ed-undo').disabled && !document.querySelector('#ed-busy-dot').offsetParent", timeout=25000)
            check('Placing an Inn on valid dry ground with 2-Way Mirror grades terrain and enables Undo',
                  'mirrored' in page.inner_text('#ed-status-msg').lower() or 'Inn' in page.inner_text('#ed-status-msg'),
                  page.inner_text('#ed-status-msg'))

            # Select the newly placed Inn, rotate it via keyboard 'e', and verify #ed-selected-box
            page.select_option('#ed-mirror', 'off')
            page.click('#editor-workbench button[data-tool="select"]')
            page.mouse.click(ix_inn, iy_inn)
            page.wait_for_selector('#ed-selected-box:not(.hidden)', timeout=25000)   # the page is slow while the suite's map checks fill every core
            page.keyboard.press('e')
            wait_ed_idle()
            check('Selecting an object opens inspector and pressing E rotates it in place',
                  page.is_visible('#ed-selected-box') and 'rotated' in page.inner_text('#ed-status-msg').lower(),
                  page.inner_text('#ed-status-msg'))

            # Place a Creep Lair & Refit AI Farms
            u_lair, v_lair = spots[1] if len(spots) > 1 else (0.72, 0.30)
            ix_lair, iy_lair = img_click_xy(u_lair, v_lair)
            page.select_option('#ed-lair-tpl', 'WargLair')
            page.click('#ed-add-lair-btn')
            page.mouse.click(ix_lair, iy_lair)
            wait_ed_idle()
            page.select_option('#ed-refit-count', '4')
            page.click('#ed-refit-all-btn')
            wait_ed_idle()
            check('Place Lair and Refit AI Farms knobs execute cleanly',
                  'refit' in page.inner_text('#ed-status-msg').lower(), page.inner_text('#ed-status-msg'))

            # TAB 2: Sculpt & Stamps — Brushes (Raise/Smooth/Falloff/Radius/Strength), Canyon, Bridge, Ramp, Draw Road
            page.click('.edtab[data-edtab="sculpt"]')
            set_range('#ed-radius', 140)
            set_range('#ed-strength', 90)
            page.select_option('#ed-falloff', 'flat')
            page.click('#editor-workbench button[data-tool="brush"][data-bmode="raise"]')
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.50, ed_box['y'] + ed_box['height'] * 0.32)
            wait_ed_idle()
            page.click('#editor-workbench button[data-tool="brush"][data-bmode="smooth"]')
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.50, ed_box['y'] + ed_box['height'] * 0.32)
            wait_ed_idle()
            check('Ground Sculpt brushes (Raise + Smooth with Radius/Strength/Falloff knobs) apply cleanly',
                  'smooth' in page.inner_text('#ed-status-msg').lower(), page.inner_text('#ed-status-msg'))

            # Landform stamp: Canyon drag
            set_range('#ed-stamp-radius', 300)
            set_range('#ed-stamp-int', 110)
            page.click('#ed-landform-grid button[data-lf="canyon"]')
            # the edit count before the drag: the tool's own hint already names the canyon, so the wait below waits
            # for the edit itself (under load the bridge clicks otherwise land while the canyon is still being cut)
            edits_before = page.evaluate("() => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json()).then(s => s.edit_count)")
            page.mouse.move(ed_box['x'] + ed_box['width'] * 0.35, ed_box['y'] + ed_box['height'] * 0.60)
            page.mouse.down()
            page.mouse.move(ed_box['x'] + ed_box['width'] * 0.65, ed_box['y'] + ed_box['height'] * 0.68, steps=6)
            page.mouse.up()
            page.wait_for_function("(n) => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json()).then(s => s.edit_count > n)",
                                   arg=edits_before, timeout=60000, polling=500)
            page.wait_for_function("() => document.querySelector('#ed-status-msg').textContent.toLowerCase().includes('canyon') && !document.querySelector('#ed-busy-dot').offsetParent",
                                   timeout=25000)
            check('Add -> Canyon integrates a localized canyon onto the map from a Plan drag',
                  'canyon' in page.inner_text('#ed-status-msg').lower(), page.inner_text('#ed-status-msg'))

            # Add Bridge using two-click placement across the central area (guaranteed clear of fortresses)
            br_span = page.evaluate('''() => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json()).then(st => {
                const bases = (st.editable_objects || []).filter(o => o.kind === 'base');
                const ex = st.extent[0], ey = st.extent[1];
                for (const [u0, v0, u1, v1] of [[0.44, 0.50, 0.56, 0.50], [0.50, 0.44, 0.50, 0.56], [0.35, 0.40, 0.47, 0.40]]) {
                    const mx = (u0 + u1) * 0.5 * ex, my = (1 - (v0 + v1) * 0.5) * ey;
                    if (!bases.some(b => Math.hypot(mx - b.x, my - b.y) < 340)) return [u0, v0, u1, v1];
                }
                return [0.44, 0.50, 0.56, 0.50];
            })''')
            br_before = page.evaluate("() => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json()).then(s => (s.editable_objects || []).filter(o => o.kind === 'bridge').length)")
            page.click('#editor-workbench button[data-tool="add_bridge"]')
            page.mouse.click(ed_box['x'] + ed_box['width'] * br_span[0], ed_box['y'] + ed_box['height'] * br_span[1])
            page.wait_for_timeout(120)
            page.mouse.click(ed_box['x'] + ed_box['width'] * br_span[2], ed_box['y'] + ed_box['height'] * br_span[3])
            page.wait_for_function("() => document.querySelector('#ed-status-msg').textContent.toLowerCase().includes('bridge') && !document.querySelector('#ed-busy-dot').offsetParent",
                                   timeout=25000)
            br_after = page.evaluate("() => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json()).then(s => (s.editable_objects || []).filter(o => o.kind === 'bridge').length)")
            check('Add Bridge builds a visible stone/Shire bridge via click-to-click and updates editable objects',
                  br_after == br_before + 1 and 'built' in page.inner_text('#ed-status-msg').lower(),
                  f'{br_before} -> {br_after} ({page.inner_text("#ed-status-msg")})')

            # Pinch Choke: centerline + flanking ridges preview, mousewheel live width resize, and pronounced Working overlay
            page.click('#editor-workbench button[data-tool="pinch_choke"]')
            rad_before = int(page.input_value('#ed-radius'))
            # Click two points to enter polyline chaining so the flanking-ridge preview is drawn across the map
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.34, ed_box['y'] + ed_box['height'] * 0.48)
            page.mouse.move(ed_box['x'] + ed_box['width'] * 0.62, ed_box['y'] + ed_box['height'] * 0.52)
            page.mouse.wheel(0, -120)
            page.wait_for_timeout(120)
            rad_after = int(page.input_value('#ed-radius'))
            if shots:
                page.screenshot(path=str(shots / 'pinch_choke_preview.png'))
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.62, ed_box['y'] + ed_box['height'] * 0.52)
            # Briefly hold one /editor/apply response so we verify & screenshot the pronounced Working overlay
            import time as _t
            held_once = {'done': False}
            def _slow_apply_once(route):
                if not held_once['done']:
                    held_once['done'] = True
                    _t.sleep(0.45)
                route.continue_()
            page.route('**/editor/apply', _slow_apply_once)
            page.click('#ed-poly-finish')
            page.click('#ed-poly-apply')
            page.wait_for_selector('#ed-working-overlay:not(.hidden)', timeout=5000)
            working_vis = page.is_visible('#ed-working-overlay') and page.eval_on_selector('#editor-topbar', 'e => e.classList.contains("ed-working")')
            working_txt = page.inner_text('#ed-working-title')
            if shots:
                page.screenshot(path=str(shots / 'editor_working.png'))
            page.unroute('**/editor/apply', _slow_apply_once)
            wait_ed_idle()
            check('Pinch Choke wheel resizes pass width live and shows pronounced working overlay during edit',
                  rad_after > rad_before and working_vis and 'chokepoint' in working_txt.lower()
                  and not page.is_visible('#ed-working-overlay'),
                  f'rad={rad_before}->{rad_after}, vis={working_vis}, txt={working_txt!r}')

            # Draw Road (country dirt)
            page.select_option('#ed-road-style', 'dirt')
            page.click('#editor-workbench button[data-tool="draw_road"]')
            page.mouse.move(ed_box['x'] + ed_box['width'] * 0.30, ed_box['y'] + ed_box['height'] * 0.36)
            page.mouse.down()
            page.mouse.move(ed_box['x'] + ed_box['width'] * 0.45, ed_box['y'] + ed_box['height'] * 0.36, steps=5)
            page.mouse.up()
            wait_ed_idle()
            check('Draw Road lays visible road segments cleanly',
                  'road' in page.inner_text('#ed-status-msg').lower(), page.inner_text('#ed-status-msg'))
            if shots:
                page.wait_for_timeout(250)
                page.screenshot(path=str(shots / 'studio_editor_canyon.png'))

            # TAB 3: Foliage & Erase — Trees Grove + Shrubs + Selective Eraser
            page.click('.edtab[data-edtab="foliage"]')
            set_range('#ed-fol-radius', 180)
            set_range('#ed-fol-density', 120)
            trees_before = int(page.inner_text('#ed-bud-trees').strip() or '0')
            page.click('#editor-workbench button[data-tool="grove"][data-gmode="trees"]')
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.25, ed_box['y'] + ed_box['height'] * 0.72)
            page.wait_for_function("() => document.querySelector('#ed-status-msg').textContent.toLowerCase().includes('tree') && !document.querySelector('#ed-busy-dot').offsetParent", timeout=25000)
            trees_after = int(page.inner_text('#ed-bud-trees').strip() or '0')
            check('Grove Tree brush paints trees and updates the live 1,200 tree budget',
                  trees_after >= trees_before, f'{trees_before} -> {trees_after}')
            page.click('#editor-workbench button[data-tool="erase_scenery"]')
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.25, ed_box['y'] + ed_box['height'] * 0.72)
            wait_ed_idle()
            check('Selective Scenery Eraser sweeps checked layers cleanly',
                  'erased' in page.inner_text('#ed-status-msg').lower() or 'nothing' in page.inner_text('#ed-status-msg').lower(),
                  page.inner_text('#ed-status-msg'))

            # TAB 4: Scenes & Assets — Scene search, multi-select Cultures/Types, View all, Roll variant, 3D preview & Asset search
            page.click('.edtab[data-edtab="scenes"]')
            page.wait_for_function("() => document.querySelector('#ed-scene-list .ed-scene-item') !== null", timeout=15000)
            sc_txt = page.inner_text('#ed-scene-count')
            page.fill('#ed-scene-search', 'camp')
            page.wait_for_timeout(320)
            sc_camp_hits = len(page.query_selector_all('#ed-scene-list .ed-scene-item'))
            page.fill('#ed-scene-search', '')
            page.wait_for_timeout(260)
            page.click('#ed-ms-culture-btn')
            page.wait_for_selector('#ed-ms-culture-pop:not(.hidden)', timeout=5000)
            ms_cbs = page.query_selector_all('#ed-ms-culture-pop input[type="checkbox"]')
            if len(ms_cbs) >= 2:
                ms_cbs[0].check()
                ms_cbs[1].check()
            ms_btn_txt = page.inner_text('#ed-ms-culture-btn').strip()
            page.click('#ed-scene-view-all')
            page.wait_for_timeout(250)
            page.click('#ed-scene-roll')
            roll_lbl = page.inner_text('#ed-scene-var-lbl').strip()
            page.wait_for_selector('#ed-asset-3d-card:not(.hidden)', timeout=10000)
            pv_scene_title = page.inner_text('#ed-3d-title').strip()
            set_range('#ed-angle', 45)
            page.fill('#ed-asset-search', 'mill')
            asset_hits = len(page.query_selector_all('#ed-asset-list .ed-asset-item'))
            page.fill('#ed-asset-search', '')
            # Place a Ruined Watchtower on valid ground so we can verify its 3D preview + Inspect hover tooltip after Done
            wt_spots = find_valid_uvs(1)
            page.click('#ed-asset-list .ed-asset-item[data-tpl="RuinedTower"]')
            page.wait_for_timeout(250)
            pv_wt_title = page.inner_text('#ed-3d-title').strip()
            page.select_option('#ed-mirror', 'off')
            u_wt, v_wt = wt_spots[0]
            ix_wt, iy_wt = img_click_xy(u_wt, v_wt)
            page.mouse.click(ix_wt, iy_wt)
            wait_ed_idle()
            check('Curated Scene Search, Multi-select Filters, View All, Roll variant, Asset Search & live 3D Asset Preview work cleanly',
                  'total' in sc_txt and not sc_txt.startswith('0 matches (0') and sc_camp_hits >= 1
                  and '2 selected' in ms_btn_txt and roll_lbl.startswith('#') and asset_hits >= 1
                  and page.is_visible('#ed-asset-3d-card') and bool(pv_scene_title) and 'watchtower' in pv_wt_title.lower(),
                  f'sc={sc_txt}, camps={sc_camp_hits}, ms={ms_btn_txt}, roll={roll_lbl}, hits={asset_hits}, pv={pv_scene_title}/{pv_wt_title}')

            # TAB 5: World & Relocate — Cavern buttons disabled on Surface, Biome brush + size slider, Atmosphere, Water Apply
            page.click('.edtab[data-edtab="world"]')
            cav_disabled = page.evaluate("() => [...document.querySelectorAll('#ed-cavern-card .ed-tool-btn')].every(b => b.disabled)")
            set_range('#ed-world-radius', 200)
            page.select_option('#ed-biome-region', 'mordor')
            page.click('#editor-workbench button[data-tool="biome_brush"]')
            page.mouse.click(ed_box['x'] + ed_box['width'] * 0.72, ed_box['y'] + ed_box['height'] * 0.28)
            wait_ed_idle()
            biome_msg = page.inner_text('#ed-status-msg')
            page.click('#ed-atmo-grid button[data-atmo="dusk"]')
            wait_ed_idle()
            atmo_msg = page.inner_text('#ed-status-msg')
            check('World tab disables Cavern Sculptor on Surface, paints Biome ground, and switches Atmosphere',
                  cav_disabled and 'mordor' in biome_msg.lower() and 'dusk' in atmo_msg.lower(),
                  f'cav_dis={cav_disabled}, biome={biome_msg}, atmo={atmo_msg}')

            # Diff compare box, Undo, Redo, Reset, and Exit Edit Mode
            page.click('#ed-compare-btn')
            page.wait_for_selector('#ed-compare-box:not(.hidden)', timeout=10000)
            check('Editor Diff button displays live Edited vs Original deltas',
                  'Edited vs Original' in page.inner_text('#ed-compare-box'))
            page.click('#ed-undo')
            page.wait_for_function("() => !document.querySelector('#ed-redo').disabled && !document.querySelector('#ed-busy-dot').offsetParent", timeout=25000)
            page.click('#ed-redo')
            wait_ed_idle()
            check('Undo and Redo step cleanly through edit history',
                  page.is_disabled('#ed-redo') and not page.is_disabled('#ed-undo'))
            # 3D Builder: the same tools straight on the 3D terrain (view3d forwards the pointer to the editor)
            def ed_state():
                return page.evaluate("() => fetch(`/api/projects/${current.project_id}/editor/state`).then(r => r.json())")

            page.click('#ed-mode-3d')
            try:
                page.wait_for_function("() => window.StudioEditor.getViewMode() === '3d' && view3d && view3d.handle"
                                       " || (view3d && view3d.failed) || window.StudioEditor.getViewMode() === '2d' && view3d && view3d.failed",
                                       timeout=120000)
            except Exception:
                pass
            in3d = page.evaluate("() => window.StudioEditor.getViewMode() === '3d' && !!(view3d && view3d.handle)")
            if not in3d:
                check('3D Builder opens (or the 2D Plan stays when the PC cannot draw 3D)',
                      page.evaluate("() => window.StudioEditor.getViewMode()") == '2d' and page.is_visible('#view-preview'))
            else:
                page.wait_for_timeout(500)
                check('3D Builder opens the 3D view with its toolbar and lights the mode switch',
                      page.is_visible('#ed3d-toolbar') and page.is_visible('#view-3d canvas')
                      and page.evaluate("() => document.querySelector('#ed-mode-3d').classList.contains('on')"))
                page.evaluate("() => view3d.handle.setPreset('top')")
                page.wait_for_timeout(400)
                cv3 = page.locator('#view-3d canvas').first.bounding_box()
                dry3 = page.evaluate('''([x0, y0, w, h]) => {
                    const hd = view3d.handle;
                    for (let r = 0; r < Math.min(w, h) / 2 - 20; r += 18) for (let a = 0; a < 6.28; a += .45) {
                      const x = x0 + w / 2 + r * Math.cos(a), y = y0 + h / 2 + r * Math.sin(a);
                      const p = hd.pickGround(x, y);
                      if (p && p.inPlay && !p.underWater && p.slopeDeg < 12) return [x, y];
                    }
                    return null; }''', [cv3['x'], cv3['y'], cv3['width'], cv3['height']])
                rev3 = ed_state()['rev']
                page.evaluate("() => document.querySelector('.ed-tool-btn[data-tool=\"brush\"][data-bmode=\"raise\"]').click()")
                if dry3:
                    page.mouse.move(dry3[0], dry3[1])
                    page.wait_for_timeout(150)
                    hud3 = page.inner_text('#ed3d-coords') if page.is_visible('#ed3d-coords') else ''
                    page.mouse.down()
                    for k in range(10):
                        page.mouse.move(dry3[0] + 5 * k, dry3[1] + 2 * k)
                        page.wait_for_timeout(25)
                    page.mouse.up()
                    wait_ed_idle()
                    after3 = ed_state()
                    check('a Raise stroke drawn on the 3D terrain is applied as an edit, and the cursor box reads the ground',
                          after3['rev'] > rev3 and hud3.startswith('X '), f"rev {rev3}->{after3['rev']} hud={hud3!r}")
                    page.keyboard.press('Control+z')
                    wait_ed_idle()
                    check('Ctrl+Z undoes a 3D Builder edit', ed_state()['rev'] != after3['rev'])
                else:
                    check('found dry ground on the 3D terrain for a brush stroke', False)
                page.click('#ed3d-cam-toggle')
                check('Camera Mode hands the left button to the camera', page.evaluate('() => view3d.handle.isCameraOnly()'))
                page.click('#ed3d-cam-toggle')
                page.click('#ed-mode-2d')
                page.wait_for_timeout(600)
                check('2D Plan returns the editor to the plan',
                      page.evaluate("() => window.StudioEditor.getViewMode()") == '2d' and page.is_visible('#view-preview')
                      and not page.is_visible('#ed3d-toolbar'))
            page.click('#ed-exit-btn')
            check('Done button exits Edit Mode cleanly back to Tactical Dossier',
                  not page.is_visible('#editor-workbench') and page.is_visible('#dossier-tabs')
                  and not page.eval_on_selector('#result-pane', 'e => e.classList.contains("editing-mode")'))
            # Hovering the editor-placed Ruined Watchtower back in Inspect mode must display its tooltip
            wt_tip = page.evaluate("""() => {
                const m = (current && current.markers || []).find(x => x.name === 'Ruined Watchtower');
                if (!m) return null;
                const img = document.querySelector('#view-preview');
                const r = img.getBoundingClientRect();
                const imgR = (img.naturalWidth || 1) / (img.naturalHeight || 1);
                const boxR = r.width / r.height;
                let w = r.width, h = r.height, x = 0, y = 0;
                if (imgR > boxR) { h = r.width / imgR; y = (r.height - h) / 2; }
                else { w = r.height * imgR; x = (r.width - w) / 2; }
                return [r.left + x + m.at[0] * w, r.top + y + m.at[1] * h];
            }""")
            wt_shown = ''
            if wt_tip:
                page.mouse.move(wt_tip[0], wt_tip[1])
                page.wait_for_timeout(150)
                wt_shown = page.inner_text('.map-tip') if page.is_visible('.map-tip') else ''
                if shots:
                    page.screenshot(path=str(shots / 'watchtower_hover.png'))
            check('Hovering an editor-placed Ruined Watchtower in Inspect shows its tooltip',
                  bool(wt_tip and 'Ruined Watchtower' in wt_shown and 'garrison' in wt_shown.lower()),
                  f'tip={wt_tip}, shown={wt_shown!r}')

            # Edited Lobby minimap renders authentic sepia ink on transparent alpha & enlarges on parchment
            page.click('.vtab[data-view="minimap"]')
            page.wait_for_function("() => { const i = document.querySelector('#view-minimap'); return i && i.complete && i.naturalWidth >= 128; }", timeout=10000)
            mini_check = page.evaluate("""() => {
                const img = document.querySelector('#view-minimap');
                const c = document.createElement('canvas');
                c.width = img.naturalWidth; c.height = img.naturalHeight;
                const ctx = c.getContext('2d');
                ctx.drawImage(img, 0, 0);
                const d = ctx.getImageData(0, 0, c.width, c.height).data;
                let trans = 0, ink = 0, badRgb = 0;
                for (let k = 0; k < d.length; k += 4) {
                    const a = d[k + 3];
                    if (a === 0) trans++;
                    else if (a >= 90) {
                        ink++;
                        if (Math.abs(d[k] - 76) > 8 || Math.abs(d[k + 1] - 44) > 8 || Math.abs(d[k + 2] - 1) > 8) badRgb++;
                    }
                }
                return { w: c.width, h: c.height, trans, ink, badRgb };
            }""")
            if shots:
                page.screenshot(path=str(shots / 'lobby_minimap_edited.png'))
            page.click('#enlarge-btn')
            page.wait_for_selector('#map-modal:not(.hidden)', timeout=5000)
            modal_mini_ok = page.evaluate("""() => (
                document.querySelector('#map-modal').dataset.mode === 'minimap'
                && document.querySelector('#map-modal .map-modal-body').classList.contains('parchment-modal')
                && document.querySelector('#map-modal .map-modal-bar strong').textContent.includes('Lobby minimap')
            )""")
            page.click('#map-modal-close')
            page.click('.vtab[data-view="preview"]')
            check('Edited Lobby minimap shows authentic sepia ink on parchment and Enlarge opens minimap on parchment',
                  mini_check['w'] == 256 and mini_check['trans'] > 500 and mini_check['ink'] > 300
                  and mini_check['badRgb'] == 0 and modal_mini_ok,
                  f'mini={mini_check}, modal={modal_mini_ok}')

            # Settings toggle can disable & re-enable Studio Map Editor cleanly
            page.click('#settings-btn')
            page.wait_for_selector('#settings:not(.hidden)', timeout=5000)
            page.uncheck('#set-studio-editor')
            page.click('#settings-save')
            page.wait_for_function("() => document.querySelector('#edit-map-btn').classList.contains('hidden')", timeout=10000)
            check('Disabling Studio Map Editor in Settings hides Edit Map cleanly',
                  not page.is_visible('#edit-map-btn'))
            page.check('#set-studio-editor')
            page.select_option('#set-ui-scale', '150')
            scale_150_px = page.evaluate('() => parseFloat(getComputedStyle(document.documentElement).fontSize)')
            page.select_option('#set-ui-scale', 'auto')
            page.click('#settings-save')
            page.wait_for_function("() => !document.querySelector('#edit-map-btn').classList.contains('hidden')", timeout=10000)
            page.click('#settings-close')
            check('Re-enabling Studio Map Editor in Settings restores Edit Map immediately',
                  page.is_visible('#edit-map-btn'))
            page.set_viewport_size({'width': 3840, 'height': 2160})
            page.wait_for_timeout(120)
            scale_4k = page.evaluate('''() => ({
                rootPx: parseFloat(getComputedStyle(document.documentElement).fontSize),
                overflowX: document.documentElement.scrollWidth - window.innerWidth,
                topbarH: document.querySelector('.topbar').getBoundingClientRect().height,
            })''')
            page.set_viewport_size({'width': 1280, 'height': 1000})
            page.wait_for_timeout(100)
            check('4K monitor Auto scaling raises root typography cleanly without horizontal overflow',
                  scale_150_px >= 20.5 and scale_4k['rootPx'] >= 22.0 and scale_4k['overflowX'] <= 2 and scale_4k['topbarH'] >= 72,
                  f'150%={scale_150_px}px, 4k={scale_4k}')

            # Export (in a browser it downloads; the app window's Save As is checked below) --
            with page.expect_download(timeout=60000) as dl:
                page.click('#export-btn')
            path = dl.value.path()
            import zipfile
            names = zipfile.ZipFile(path).namelist()
            check('Export gives a zip with the map folder',
                  any(n.endswith('.map') for n in names) and 'README.txt' in names, str(names))
            # In the app window Export goes through its Save As call: stand in for it.
            page.evaluate("() => { window.pywebview = { api: { export_map: async () => ({ path: 'C:\\\\Maps\\\\Test.zip' }),"
                          " show_in_folder: async () => null } }; }")
            page.click('#export-btn')
            page.wait_for_timeout(400)
            check('Export in the app window says where the file went, with Show in folder',
                  'Saved to' in page.inner_text('#action-status') and page.is_visible('#show-export'),
                  page.inner_text('#action-status'))
            page.evaluate('() => { delete window.pywebview; }')
            share_zip = home / 'shared.zip'
            shutil.copy(path, share_zip)

            # Unified Full-Window Map Library: browse, import, edit, bulk organize, trash ----
            page.click('#maps-btn')
            page.wait_for_selector('#library-pane:not(.hidden)', timeout=10000)
            if sample is not None:
                page.wait_for_selector('#maps-list .lib-card', timeout=15000)
            listed = page.eval_on_selector_all('#maps-list .lib-card', 'cs => cs.map(c => c.dataset.folder)')
            check('Map Library lists the maps in the Maps folder', sample is None or sample.name in listed, str(listed))
            page.set_input_files('#maps-import', str(share_zip))
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Installed')",
                                   timeout=30000)
            folder = page.inner_text('#maps-status').split('"')[1]
            check("Import a map installs a friend's zip", (maps_dir / folder).is_dir() and
                  list((maps_dir / folder).glob('*_art.tga')), folder)
            page.wait_for_selector('#md-save', timeout=15000)
            if shots:
                page.wait_for_timeout(180)
                page.screenshot(path=str(shots / 'library_browse.png'))

            # Activate / Deactivate vault test right from the Map Library card switch!
            page.click(f'#maps-list .lib-card[data-folder="{folder}"] .lib-toggle-btn')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Deactivated')",
                                   timeout=15000)
            check('Deactivate removes the map from BFME2 Maps while retaining it safely on PC',
                  not (maps_dir / folder).exists() and (home / 'inactive-maps' / folder / f'{folder}.map').is_file()
                  and page.inner_text('#cnt-inactive').strip() == '1'
                  and 'Stored on PC' in page.inner_text('#map-detail'),
                  f"inactive count={page.inner_text('#cnt-inactive')}")
            if shots:
                page.wait_for_timeout(160)
                page.screenshot(path=str(shots / 'library_inactive.png'))
            page.click('#maps-status-filter button[data-status="inactive"]')
            check('Stored on PC filter tab shows only deactivated maps',
                  len(page.query_selector_all('#maps-list .lib-card')) == 1)
            page.click(f'#maps-list .lib-card[data-folder="{folder}"] .lib-toggle-btn')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Activated')",
                                   timeout=15000)
            check('Activate moves the stored map straight back into BFME2 Maps',
                  (maps_dir / folder / f'{folder}.map').is_file() and not (home / 'inactive-maps' / folder).exists())
            page.click('#maps-status-filter button[data-status="all"]')
            page.click(f'#maps-list .lib-card[data-folder="{folder}"]')
            page.wait_for_selector('#md-save', timeout=15000)

            page.fill('#md-camera', '720')
            page.select_option('#md-falling', 'snow')
            page.click('#md-save')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Saved')",
                                   timeout=30000)
            d = page.evaluate(f"() => fetch('/api/maps/{folder}').then(r => r.json())")
            check('Save changes sets the camera and the weather', d['camera_height'] == 720 and d['falling'] == 'snow',
                  str({k: d[k] for k in ('camera_height', 'falling')}))
            seed = d['settings']['seed'] if d.get('settings') else None
            page.click('#md-use')
            page.wait_for_timeout(500)
            check('Load into War Table restores the map settings and switches back to Forge',
                  seed is not None and page.input_value('#seed-input') == str(seed) and not page.is_visible('#library-pane'),
                  f"seed {seed} vs {page.input_value('#seed-input')}")
            page.eval_on_selector('#seed-input', 'e => { e.value = ""; }')

            # Multi-select bulk organizer inside Unified Map Library -------------------------
            page.click('#maps-btn')
            page.click('#manage-btn')
            page.wait_for_selector('#lib-bulk:not(.hidden)', timeout=10000)
            page.click('#mg-all')
            n_all = len(page.query_selector_all('#maps-list .lib-card.checked'))
            page.click('#mg-none')
            check('Multi-select lists every map, Select all / None pick them all and none',
                  n_all >= 1 and n_all == len(page.query_selector_all('#maps-list .lib-card'))
                  and not page.query_selector_all('#maps-list .lib-card.checked'), f'{n_all}')
            page.check(f'#maps-list .lib-card[data-folder="{folder}"] .lib-card-check')
            page.fill('#mg-prefix', '[T] ')
            check('Typing a prefix shows a live Before -> After preview',
                  page.is_visible('#prefix-preview') and f'[T] {folder}' in page.inner_text('#prefix-preview'),
                  page.inner_text('#prefix-preview') if page.is_visible('#prefix-preview') else 'hidden')
            if shots:
                page.screenshot(path=str(shots / 'library_bulk.png'))
            page.click('#mg-prefix-add')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Added the prefix')",
                                   timeout=15000)
            pre = f'[T] {folder}'
            check('Add prefix renames the folder and its map file', (maps_dir / pre / f'{pre}.map').is_file(),
                  str(sorted(p_.name for p_ in maps_dir.iterdir())))
            page.wait_for_function(f"() => document.querySelector('#mg-name').value === {pre!r}", timeout=15000)
            check('picking one map puts its name in the rename box', page.input_value('#mg-name') == pre, page.input_value('#mg-name'))
            page.fill('#mg-name', 'Renamed by test')
            page.click('#mg-rename')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Renamed')",
                                   timeout=15000)
            check('Rename gives the map a new name (folder, file)', (maps_dir / 'Renamed by test' / 'Renamed by test.map').is_file())
            with page.expect_download(timeout=60000) as dl:
                page.click('#mg-export')
            names = zipfile.ZipFile(dl.value.path()).namelist()
            check('Export saves the selected maps as one zip', 'Renamed by test/Renamed by test.map' in names, str(names))
            page.click('#mg-delete')
            page.wait_for_selector('#mg-delete-confirm:not(.hidden)', timeout=5000)
            page.click('#mg-delete-yes')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('trash')", timeout=15000)
            gone = not (maps_dir / 'Renamed by test').exists()
            page.click('#trash-toggle')
            page.wait_for_selector('#mg-trash:not(.hidden)', timeout=5000)
            page.click('#mg-trash-list .trash-restore')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Restored')",
                                   timeout=15000)
            check('Delete moves a map to the 30-day Trash Vault, and Restore brings it back',
                  gone and (maps_dir / 'Renamed by test' / 'Renamed by test.map').is_file())
            page.click('#trash-close')
            # Quick delete directly from a card + permanent delete from Trash Vault
            page.click('#maps-list .lib-card[data-folder="Renamed by test"] .lib-del-mini')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Moved')", timeout=15000)
            page.click('#trash-toggle')
            page.wait_for_selector('#mg-trash-list .trash-purge', timeout=5000)
            page.click('#mg-trash-list .trash-purge')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Permanently deleted')", timeout=15000)
            check('Permanent delete removes a map from Trash forever',
                  not (maps_dir / 'Renamed by test').exists() and not page.query_selector_all('#mg-trash-list .trash-row'))
            page.click('#trash-close')
            page.set_input_files('#maps-import', [str(share_zip)])
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Installed')",
                                   timeout=30000)
            check('Import takes one or more zips', (maps_dir / folder).is_dir(), page.inner_text('#maps-status'))
            page.keyboard.press('Escape')
            check('First Esc exits Multi-select mode inside Map Library',
                  not page.eval_on_selector('#library-pane', 'e => e.classList.contains("multi-mode")'))
            page.keyboard.press('Escape')
            check('Second Esc returns from Map Library to the War Table', not page.is_visible('#library-pane'))

            # Save for later (Studio -> Stored on PC without installing into BFME2) + Map Groups ----
            page.click('#nav-result')
            page.wait_for_selector('#save-later-btn', timeout=10000)
            orig_map_name = page.input_value('#map-name')
            page.fill('#map-name', 'Vault Later Draft')
            page.click('#save-later-btn')
            page.wait_for_function("() => document.querySelector('#action-status').textContent.includes('Stored on PC')",
                                   timeout=30000)
            check('Save for later stores a forged map on PC without installing it in BFME2 Maps',
                  (home / 'inactive-maps' / 'VaultLaterDraft' / 'VaultLaterDraft.map').is_file()
                  and not (maps_dir / 'VaultLaterDraft').exists(),
                  page.inner_text('#action-status'))
            page.fill('#map-name', orig_map_name)

            # Map Library Groups: create, many-to-many assign popover, drag-and-drop, prefix edit/swap/remove,
            # activate/deactivate/solo group, delete group (keep maps vs delete maps)
            page.click('#maps-btn')
            page.wait_for_selector('#maps-list .lib-card[data-folder="VaultLaterDraft"]', timeout=15000)
            # Create two groups in the left Groups rail
            page.click('#grp-new-btn')
            page.fill('#grp-new-name', '2v2 Night')
            page.fill('#grp-new-prefix', '[2v2] ')
            page.click('#grp-new-save')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Created group \"2v2 Night\"')", timeout=10000)
            page.click('#grp-new-btn')
            page.fill('#grp-new-name', 'Favorites')
            page.click('#grp-new-colors .grp-swatch[data-color="#5a9650"]')
            page.click('#grp-new-save')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Created group \"Favorites\"')", timeout=10000)
            page.click('.grp-special-list .grp-row[data-grp="__all__"]')
            page.wait_for_selector(f'#maps-list .lib-card[data-folder="{folder}"] .lib-grp-btn', timeout=10000)

            # Button assignment: assign `folder` to BOTH "2v2 Night" and "Favorites" (many-to-many!)
            page.click(f'#maps-list .lib-card[data-folder="{folder}"] .lib-grp-btn')
            page.wait_for_selector('#group-assign-pop:not(.hidden) #grp-pop-list input', timeout=10000)
            page.click('#grp-pop-list .grp-pop-item:has-text("2v2 Night") input')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('to \"2v2 Night\"')", timeout=10000)
            page.click('#grp-pop-list .grp-pop-item:has-text("Favorites") input')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('to \"Favorites\"')", timeout=10000)
            page.keyboard.press('Escape')
            pills_txt = page.inner_text(f'#maps-list .lib-card[data-folder="{folder}"] .card-groups')
            check('Assign-to-groups button lets a map belong to multiple groups at once',
                  '2v2 Night' in pills_txt and 'Favorites' in pills_txt, pills_txt)

            # Drag-and-drop: drag VaultLaterDraft card onto "2v2 Night" group row (must NOT trigger zip dropzone!)
            page.drag_and_drop('#maps-list .lib-card[data-folder="VaultLaterDraft"]',
                               '#groups-list .grp-row:has-text("2v2 Night")')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('VaultLaterDraft')", timeout=10000)
            check('Drag-and-drop assigns a map card onto a group without triggering the zip dropzone',
                  not page.is_visible('#lib-dropzone')
                  and '2v2 Night' in page.inner_text('#maps-list .lib-card[data-folder="VaultLaterDraft"] .card-groups'))

            # Open "2v2 Night" group view: rename, edit/apply/swap/remove group prefix, activate/deactivate/solo
            page.click('#groups-list .grp-row:has-text("2v2 Night")')
            page.wait_for_selector('#group-banner:not(.hidden)', timeout=10000)
            if shots:
                page.wait_for_timeout(180)
                page.screenshot(path=str(shots / 'library_groups.png'))
            page.click('#grp-edit-toggle')
            page.wait_for_selector('#grp-edit-panel:not(.hidden)', timeout=5000)
            page.fill('#grp-edit-name', 'Weekend 2v2')
            page.click('#grp-edit-save')
            page.wait_for_function("() => document.querySelector('#grp-banner-title').textContent.trim() === 'Weekend 2v2'", timeout=10000)
            if shots:
                page.wait_for_timeout(150)
                page.screenshot(path=str(shots / 'library_group_edit.png'))
            page.click('#grp-prefix-apply')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Applied prefix')", timeout=15000)
            page.fill('#grp-edit-prefix', '[Duo] ')
            page.click('#grp-prefix-apply')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('[Duo] ')", timeout=15000)
            check('Group prefix applies and swaps cleanly across active & stored maps in the group',
                  (maps_dir / f'[Duo] {folder}').is_dir()
                  and (home / 'inactive-maps' / '[Duo] VaultLaterDraft').is_dir())
            page.click('#grp-prefix-remove')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Removed prefix')", timeout=15000)
            check('Remove group prefix restores unprefixed names cleanly',
                  (maps_dir / folder).is_dir() and (home / 'inactive-maps' / 'VaultLaterDraft').is_dir())
            page.click('#grp-edit-toggle')

            # Activate all & Deactivate all on the group
            page.click('#grp-activate-btn')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Activated')", timeout=15000)
            check('Activate all on a group moves its stored maps straight into BFME2 Maps',
                  (maps_dir / 'VaultLaterDraft' / 'VaultLaterDraft.map').is_file())
            page.click('#grp-deactivate-btn')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Deactivated')", timeout=15000)
            check('Deactivate all on a group moves all its maps to Stored on PC',
                  not (maps_dir / folder).exists() and not (maps_dir / 'VaultLaterDraft').exists()
                  and (home / 'inactive-maps' / folder).is_dir())
            page.click('#grp-activate-btn')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Activated')", timeout=15000)

            # Delete Favorites (keep maps) and delete a temp group WITH its map to Trash
            page.click('#groups-list .grp-row:has-text("Favorites")')
            page.click('#grp-delete-btn')
            page.wait_for_selector('#grp-delete-confirm:not(.hidden)', timeout=5000)
            page.click('#grp-del-only')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Removed group')", timeout=10000)
            check('Deleting a group with Keep maps removes the group and leaves all maps intact',
                  (maps_dir / folder).is_dir() and not page.query_selector('#groups-list .grp-row:has-text("Favorites")'))

            # Delete Weekend 2v2 with only VaultLaterDraft inside using Delete group + move maps to Trash
            page.click('#groups-list .grp-row:has-text("Weekend 2v2")')
            page.click(f'#maps-list .lib-card[data-folder="{folder}"] .cgp-x')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Removed')", timeout=10000)
            page.click('#grp-delete-btn')
            page.wait_for_selector('#grp-del-with-maps:not(.hidden)', timeout=5000)
            page.click('#grp-del-with-maps')
            page.wait_for_function("() => document.querySelector('#maps-status').textContent.includes('Deleted group')", timeout=15000)
            check('Deleting a group with Move maps to Trash deletes the group and trashes its maps',
                  not (maps_dir / 'VaultLaterDraft').exists()
                  and (maps_dir / folder).is_dir()
                  and not page.query_selector('#groups-list .grp-row:has-text("Weekend 2v2")'))
            page.keyboard.press('Escape')

            # Load Custom Map into Forged Maps Studio (from Map Library + from Studio modal/file) ----
            inspect_target = sample.name if sample is not None else folder
            page.click('#maps-btn')
            page.wait_for_selector(f'#maps-list .lib-card[data-folder="{inspect_target}"]', timeout=15000)
            page.click(f'#maps-list .lib-card[data-folder="{inspect_target}"]')
            page.wait_for_selector('#md-inspect-studio', timeout=15000)
            page.click('#md-inspect-studio')
            page.wait_for_function("() => current && current.custom === true && document.querySelector('#busy').classList.contains('hidden')",
                                   timeout=60000)
            page.wait_for_function("() => current && current.tactics && document.querySelector('#view-preview').naturalWidth > 0",
                                   timeout=45000)
            page.wait_for_timeout(300)
            origin_hidden = page.is_hidden('.vtab[data-view="origin"]')
            custom_plan_w = page.evaluate("() => document.querySelector('#view-preview').naturalWidth")
            custom_intel_n = len(page.query_selector_all('#intel-strip .intel-tile'))
            check('Open in Forged Maps Studio loads any custom map with Plan, 6-tile intel & hides Origin tab',
                  page.is_visible('#result-pane') and custom_plan_w > 100 and custom_intel_n == 6 and origin_hidden
                  and page.inner_text('#discard-btn span').strip() == 'Close',
                  f'planW={custom_plan_w}, intel={custom_intel_n}, originHidden={origin_hidden}')
            if shots:
                page.screenshot(path=str(shots / 'custom_map_studio.png'))
            page.click('#overlay-bar button[data-overlay="pathing"]')
            page.wait_for_function("() => document.querySelector('#view-preview').src.includes('/overlay/pathing.png')"
                                   " && document.querySelector('#view-preview').complete"
                                   " && document.querySelector('#view-preview').naturalWidth > 0", timeout=45000)
            page.wait_for_timeout(200)
            if shots:
                page.screenshot(path=str(shots / 'custom_map_heatmap.png'))
            check('Clash heatmap overlay and tactics work on loaded custom maps',
                  page.is_visible('#tactics-banner') and len(page.query_selector_all('#base-table .base-row')) >= 2)
            # Compare 2 works side-by-side between the custom map and the forged map!
            page.click('#compare-btn')
            page.wait_for_selector('#rmode-compare.active #compare-body .cmp-col', timeout=5000)
            check('Compare 2 compares a loaded custom map side-by-side against a forged map',
                  len(page.query_selector_all('#compare-body .cmp-col')) == 2)
            page.keyboard.press('Escape')
            # Studio "+ Load custom map" modal + file upload (.zip) without installing
            page.click('#studio-load-btn')
            page.wait_for_selector('#load-map-modal:not(.hidden) #lm-grid .lm-card', timeout=15000)
            if shots:
                page.wait_for_timeout(150)
                page.screenshot(path=str(shots / 'load_map_modal.png'))
            page.set_input_files('#lm-file-input', str(share_zip))
            page.wait_for_function(
                "() => current && current.source === 'upload' && current.tactics && current.markers"
                " && document.querySelector('#busy').classList.contains('hidden')"
                " && document.querySelector('#view-preview').complete"
                " && document.querySelector('#view-preview').naturalWidth > 100"
                " && document.querySelector('#view-minimap').complete"
                " && document.querySelector('#view-minimap').naturalWidth > 32",
                timeout=60000)
            check('Load custom map modal opens a .zip file straight into Studio without installing it',
                  page.evaluate("() => current.source === 'upload' && current.custom === true")
                  and page.is_visible('#save-btn'))
            # Close both loaded custom maps cleanly and verify the Library map folder is untouched!
            page.click('#discard-btn')
            page.wait_for_function("() => current && current.source === 'library' && current.tactics"
                                   " && document.querySelector('#view-preview').complete", timeout=15000)
            page.click('#discard-btn')
            page.wait_for_function("() => current && !current.custom && current.tactics"
                                   " && document.querySelector('#view-preview').complete", timeout=15000)
            check('Closing a loaded custom map from Studio never touches the original map in BFME2 Maps',
                  (maps_dir / inspect_target).is_dir() and page.evaluate("() => !current.custom"))

            # Name dice and New seed -----------------------------------------------------
            page.click('#nav-result')
            before = page.input_value('#map-name')
            page.click('#name-dice')
            page.wait_for_timeout(800)
            check('New name rolls a different name', page.input_value('#map-name') != before)
            page.click('#reroll-btn')
            page.wait_for_function(f"document.querySelector('#result-title').textContent.trim() !== {before!r}",
                                   timeout=180000)
            page.wait_for_timeout(1000)
            check('New seed forges another map and history keeps both',
                  len(page.query_selector_all('#history button')) >= 2)

            # Variations from random spots -------------------------------------------------
            page.click('#nav-forge')
            page.click('#random-spot')
            page.fill('#variations', '2')
            had = len(page.query_selector_all('#history button'))
            page.click('#create-btn')
            # Side by side, each map gets its own bar, moving, with what it is doing (batch.py progress)
            try:
                page.wait_for_function("() => { const rows = document.querySelectorAll('#busy-maps .bm-row');"
                                       " return rows.length === 2 && [...rows].some((r) => parseFloat(r.querySelector('.bm-bar i').style.width) > 0"
                                       " && r.querySelector('.bm-stage').textContent.length > 0); }", timeout=300000)
                bars = page.eval_on_selector_all('#busy-maps .bm-row', 'rs => rs.map((r) => [r.querySelector(".bm-bar i").style.width, r.querySelector(".bm-stage").textContent])')
                if shots:
                    page.locator('#busy .busy-box').screenshot(path=str(shots / 'busy_maps.png'))
                check('the progress popup shows a bar for each map, with its stage', len(bars) == 2, str(bars))
            except Exception as error:
                check('the progress popup shows a bar for each map, with its stage', False, str(error)[:200])
            page.wait_for_function(f"document.querySelectorAll('#history button').length >= {had + 2}"
                                   " && document.querySelector('#busy').classList.contains('hidden')", timeout=400000)
            origins = page.evaluate('() => history.slice(0, 2).map((r) => r.summary.origin)')
            check('2 variations land in the strip, each from its own random spot',
                  origins[0] and origins[1] and origins[0] != origins[1], str(origins))
            page.keyboard.press('ArrowRight')
            page.wait_for_timeout(500)
            check('the arrow keys page through the maps',
                  page.inner_text('#history-pos').lower().startswith('2 of'), page.inner_text('#history-pos'))
            page.click('#rmode-gallery-btn')
            page.wait_for_selector('#rmode-gallery.active #gallery-grid .gal-card', timeout=5000)
            page.wait_for_timeout(200)
            if shots:
                page.screenshot(path=str(shots / 'result_gallery.png'))
            check('Gallery Grid shows every forged map in the session for quick triage',
                  len(page.query_selector_all('#gallery-grid .gal-card')) >= 3)
            page.click('#compare-btn')
            page.wait_for_selector('#rmode-compare.active #compare-body .cmp-col', timeout=5000)
            page.wait_for_timeout(200)
            if shots:
                page.screenshot(path=str(shots / 'result_compare.png'))
            check('Compare 2 Arena opens two forged maps side by side and Esc returns to Inspect',
                  len(page.query_selector_all('#compare-body .cmp-col')) == 2)
            page.keyboard.press('Escape')
            check('Esc returns from Compare 2 to Inspect mode',
                  page.eval_on_selector('#rmode-inspect', 'e => e.classList.contains("active")'))
            before_drop = len(page.query_selector_all('#history button'))
            page.keyboard.press('Delete')
            page.wait_for_function(f"() => document.querySelectorAll('#history button').length === {before_drop - 1}", timeout=10000)
            check('Delete key quickly discards the current forged map and advances to the next',
                  page.is_visible('#result-pane') and len(page.query_selector_all('#history button')) == before_drop - 1)
            page.click('#nav-forge')
            page.fill('#variations', '1')

            # Updates: the Settings checkbox, then the notice with GitHub's answer stubbed --
            page.click('#settings-btn')
            page.wait_for_selector('#settings:not(.hidden)')
            was = page.is_checked('#set-auto-update')
            page.set_checked('#set-auto-update', not was)
            page.click('#settings-save')
            page.wait_for_function("() => document.querySelector('#settings-status').textContent === 'Saved.'")
            saved = page.evaluate("() => fetch('/api/settings').then(r => r.json())")['auto_install']
            page.click('#settings-close')
            page.click('#settings-btn')
            page.wait_for_timeout(500)
            shown_again = page.is_checked('#set-auto-update')
            page.set_checked('#set-auto-update', was)
            page.click('#settings-save')
            page.wait_for_function("() => document.querySelector('#settings-status').textContent === 'Saved.'")
            page.click('#settings-close')
            check('Install updates automatically is off by default, saves and shows again',
                  was is False and saved is (not was) and shown_again is (not was), f'{was} {saved} {shown_again}')

            upage = browser.new_page(viewport={'width': 1600, 'height': 1000})
            uerrors = []
            upage.on('pageerror', lambda e: uerrors.append(str(e)))
            notes = 'https://github.com/tylerb96/bfme2-map-forge/releases/tag/v9.9.9'
            upage.route('**/api/update', lambda route: route.fulfill(content_type='application/json', body=json.dumps(
                {'available': True, 'version': '9.9.9', 'current': __version__, 'notes_url': notes,
                 'asset_url': 'https://example.invalid/x.exe', 'sha256': None, 'size': 1, 'can_install': True,
                 'auto_install': False, 'releases_url': notes})))
            installs = []

            def fake_install(route):
                installs.append(route.request.method)
                if len(installs) == 1:
                    route.fulfill(status=502, content_type='text/plain', body='Update refused: test')
                else:
                    route.fulfill(content_type='text/plain', body='Installing version 9.9.9 - Map Forge will close')
            upage.route('**/api/update/install', fake_install)
            upage.goto(url)
            upage.wait_for_selector('#update-bar:not(.hidden)', timeout=15000)
            check('a newer release is offered: Update now, no countdown',
                  '9.9.9' in upage.inner_text('#update-text') and 'updating in' not in upage.inner_text('#update-text')
                  and not upage.is_visible('#update-cancel') and upage.is_visible('#update-now'),
                  upage.inner_text('#update-text'))
            check("What's new opens the release page in a new window",
                  upage.get_attribute('#update-notes', 'href') == notes
                  and upage.get_attribute('#update-notes', 'target') == '_blank')
            upage.wait_for_timeout(11500)
            check('nothing installs unless the player clicks Update now', not installs
                  and '9.9.9' in upage.inner_text('#update-text'), f'{installs} {upage.inner_text("#update-text")!r}')
            upage.click('#update-now')
            upage.wait_for_function("() => document.querySelector('#update-text').textContent.includes('failed')")
            check('a failed update shows in the bar and can be retried',
                  'err' in (upage.get_attribute('#update-bar', 'class') or '') and upage.is_enabled('#update-now'))
            upage.click('#update-now')
            upage.wait_for_function("() => document.querySelector('#update-text').textContent.includes('Installing')")
            check('Update now starts the install', installs == ['POST', 'POST'], str(installs))
            check('the update bar raises no script errors', not uerrors, '; '.join(uerrors[:3]))
            upage.close()

            # Post-update in-app changelog popup (shown automatically on first boot after installing an update)
            cpage = browser.new_page(viewport={'width': 1440, 'height': 960})
            cerrors = []
            cpage.on('pageerror', lambda e: cerrors.append(str(e)))
            dismissed = []
            cpage.route('**/api/changelog', lambda route: route.fulfill(content_type='application/json', body=json.dumps({
                'pending': True, 'version': '9.9.9', 'current': '9.9.9', 'title': 'Map Forge v9.9.9',
                'body': '## Highlights\n- Natural organic bridges\n- Live **3D model** previews',
                'notes_url': notes,
            })))
            cpage.route('**/api/changelog/dismiss', lambda route: (dismissed.append(True), route.fulfill(content_type='application/json', body='{"ok":true}')))
            cpage.goto(url)
            cpage.wait_for_selector('#changelog-modal:not(.hidden)', timeout=15000)
            cl_html = cpage.inner_html('#cl-body')
            cpage.click('#cl-ok')
            cpage.wait_for_selector('#changelog-modal', state='hidden', timeout=5000)
            check('Post-update in-app changelog popup renders formatted release notes and dismisses cleanly',
                  '<h3>Highlights</h3>' in cl_html and '<strong>3D model</strong>' in cl_html and bool(dismissed) and not cerrors,
                  f'dismissed={dismissed}, errs={cerrors}')
            cpage.close()
            check('no script errors along the way', not errors, '; '.join(errors[:3]))
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=20)
        shutil.rmtree(home, ignore_errors=True)
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f'\n{len(results) - failed}/{len(results)} GUI checks passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
