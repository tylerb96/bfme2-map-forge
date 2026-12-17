r"""The whole test suite in one go, run side by side where it can be:
the GUI test (mostly waiting on the browser) runs while smoke and then the
setting checks forge their maps. Prints each tool's summary and exits
non-zero if any failed. Logs go to local/wip/suite/.

    local\winvenv\Scripts\python tools\suite.py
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
    quick = [start('test_updates'), start('test_fastnoise'), start('test_playability'), start('test_odds'), start('test_geography'), start('test_maps'), start('test_roads'), start('test_sites'), start('test_fastflood'), start('test_assets'), start('test_studio_editor'), start('test_option_sync')]
    codes = [finish(start('smoke'))]
    codes.append(finish(start('knobs', *sys.argv[1:])))
    codes += [finish(j) for j in quick] + [finish(gui)]
    print(f'\nsuite: {sum(c == 0 for c in codes)}/{len(codes)} tools passed ({time.time() - t0:.0f}s)')
    return 1 if any(codes) else 0


if __name__ == '__main__':
    sys.exit(main())
