r"""The whole test suite in one go, run side by side where it can be:
the GUI test (mostly waiting on the browser) runs while smoke and then the
setting checks forge their maps. Prints each tool's summary and exits
non-zero if any failed. Logs go to local/wip/suite/.

    local\winvenv\Scripts\python tools\suite.py            # everything (~25 min on 16 cores)
    local\winvenv\Scripts\python tools\suite.py --quick    # all but knobs (~10 min)

--quick leaves out knobs, the settings check (280 maps): for a change that doesn't touch how maps are made
(the app, the page, the game view, docs). A change to the generator, and every release, runs it all. Run one
suite at a time: knobs forges half the cores' worth of maps side by side.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
LOGS = ROOT / 'local' / 'wip' / 'suite'


def start(name, *args, env=None):
    LOGS.mkdir(parents=True, exist_ok=True)
    log = open(LOGS / f'{name}.log', 'w', encoding='utf-8')
    return name, subprocess.Popen([PY, str(ROOT / 'tools' / f'{name}.py'), *args], cwd=ROOT, stdout=log,
                                  stderr=subprocess.STDOUT, env={**os.environ, 'PYTHONIOENCODING': 'utf-8', **(env or {})}), log


def finish(job):
    name, proc, log = job
    code = proc.wait()
    log.close()
    lines = [ln for ln in (LOGS / f'{name}.log').read_text(encoding='utf-8', errors='replace').splitlines()
             if ln.strip() and 'Warning' not in ln]
    fails = [ln for ln in lines if ln.startswith('FAIL') or ln.lstrip().startswith('- ')]
    print(f"{'ok  ' if code == 0 else 'FAIL'} {name}: {lines[-1] if lines else '(no output)'}")
    for ln in fails[:12]:
        print(f'       {ln.strip()}')
    return code


def main():
    t0 = time.time()
    # The GUI test's own server gets a few noise threads: it shares the cores.
    gui = start('gui_test', env={'BFME2_FBM_WORKERS': '3'})
    quick = [start('test_updates'), start('test_fastnoise'), start('test_playability'), start('test_odds'), start('test_geography'), start('test_maps'), start('test_roads'), start('test_sites'), start('test_fastflood'), start('test_assets'), start('test_studio_editor'), start('test_option_sync'), start('test_engine_install'), start('test_battle_data')]
    quick_only = '--quick' in sys.argv
    codes = [finish(start('smoke'))]
    if quick_only:
        print('--    knobs: left out (--quick)')
    else:
        codes.append(finish(start('knobs', *[a for a in sys.argv[1:] if a != '--quick'])))
    codes += [finish(j) for j in quick] + [finish(gui)]
    print(f'\nsuite{" (quick)" if quick_only else ""}: {sum(c == 0 for c in codes)}/{len(codes)} tools passed '
          f'({time.time() - t0:.0f}s)')
    return 1 if any(codes) else 0


if __name__ == '__main__':
    sys.exit(main())
