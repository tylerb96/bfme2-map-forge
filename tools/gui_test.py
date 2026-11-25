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
    env = dict(os.environ, BFME2_COMPANION_PORT=str(port))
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
            check('status shows the game is ready', 'Installs to' in page.inner_text('#status-pill'),
                  page.inner_text('#status-pill'))

            # Location -------------------------------------------------------------------
            check('forge is disabled before a spot is chosen', page.is_disabled('#create-btn'))
            page.click('#region-chips .chip >> text=Rohan')
            page.wait_for_timeout(800)
            check('picking a region enables Forge', page.is_enabled('#create-btn'))
            check('the spot shows its region mix', page.is_visible('#coverage') and 'Rohan' in page.inner_text('#coverage'),
                  page.inner_text('#coverage') if page.is_visible('#coverage') else 'coverage hidden')
            page.click('#random-spot')
            page.wait_for_timeout(800)
            check('random spot keeps Forge enabled', page.is_enabled('#create-btn'))

            # Symmetry presets and sliders ------------------------------------------------
            page.click('.tab[data-tab="players"]')
            page.click('#sym-presets .chip >> text=Wild')
            vals = [page.input_value(f'#sym-{k}') for k in ('terrain', 'bases', 'lairs', 'sites')]
            check('the Wild preset sets all four symmetry dials to 10', vals == ['10'] * 4, str(vals))
            page.fill('#sym-lairs', '100')
            page.dispatch_event('#sym-lairs', 'input')
            check('a symmetry dial moves on its own and shows its value',
                  page.inner_text('#sym-lairs-out') == '100' and page.input_value('#sym-terrain') == '10')
            page.click('#sym-presets .chip >> text=Balanced')

            # Realm greys out the surface settings -----------------------------------------
            page.click('.tab[data-tab="world"]')
            page.click('.seg[data-name="realm"] button >> text=Underground halls')
            check('Underground shows the caverns row', page.is_visible('#cave-row'))
            page.click('.tab[data-tab="land"]')
            inactive = page.eval_on_selector_all('.surface-only', 'els => els.filter(e => e.classList.contains("inactive")).length')
            disabled = page.is_disabled('.seg[data-name="water"] button >> nth=1')
            check('Underground greys out the surface settings', inactive >= 8 and disabled, f'{inactive} inactive')
            page.click('.tab[data-tab="world"]')
            page.click('.seg[data-name="realm"] button >> text=Surface')
            check('Surface hides the caverns row and frees the settings', not page.is_visible('#cave-row') and
                  page.eval_on_selector_all('.surface-only.inactive', 'els => els.length') == 0)
            if shots:
                page.screenshot(path=str(shots / 'settings.png'), full_page=True)

            # Presets reset the landscape ----------------------------------------------------
            page.click('#preset-chips .chip >> text=Lake & ports')
            lake_water = page.get_attribute('.seg[data-name="water"] button.on', 'data-value')
            page.click('#preset-chips .chip >> text=1v1 duel')
            duel_water = page.get_attribute('.seg[data-name="water"] button.on', 'data-value')
            check('a preset clears the previous preset\'s landscape', lake_water == 'lakes' and duel_water == 'auto',
                  f'{lake_water} then {duel_water}')

            # Forge a map --------------------------------------------------------------------
            page.click('.tab[data-tab="land"]')
            page.click('.seg[data-name="water"] button >> text=Great lake')
            page.click('#create-btn')
            page.wait_for_selector('#result-pane:not(.hidden)', timeout=180000)
            page.wait_for_timeout(1000)
            tags = page.inner_text('#result-tags')
            check('a forged map shows its title and tags', page.inner_text('#result-title').strip() and '2 players' in tags, tags)
            check('Great lake is named in the tags', 'Great lake' in tags, tags)
            check('the preview loads', page.eval_on_selector('#view-preview', 'i => i.complete && i.naturalWidth > 0'))
            check('the facts list lairs and farms', page.inner_text('#lair-list').strip() != '' and
                  len(page.query_selector_all('#farm-bars .bar')) == 2)
            if shots:
                page.screenshot(path=str(shots / 'result.png'), full_page=True)

            # Download for friends -----------------------------------------------------------
            with page.expect_download(timeout=60000) as dl:
                page.click('#download-btn')
            path = dl.value.path()
            import zipfile
            names = zipfile.ZipFile(path).namelist()
            check('Download for friends gives a zip with the map folder',
                  any(n.endswith('.map') for n in names) and 'README.txt' in names, str(names))

            # Name dice and New seed -----------------------------------------------------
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
            check('no script errors along the way', not errors, '; '.join(errors[:3]))
            browser.close()
    finally:
        server.terminate()
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f'\n{len(results) - failed}/{len(results)} GUI checks passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
