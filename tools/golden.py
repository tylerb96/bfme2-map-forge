"""The golden set: 48 fixed maps (tools/data/golden.json - six of every land
kind, every player count, preset and team layout) forged the same way every
time, to see what a change did.

    local\\winvenv\\Scripts\\python tools\\golden.py render local\\wip\\golden\\main
    local\\winvenv\\Scripts\\python tools\\golden.py render local\\wip\\golden\\mybranch
    local\\winvenv\\Scripts\\python tools\\golden.py compare local\\wip\\golden\\main local\\wip\\golden\\mybranch
    local\\winvenv\\Scripts\\python tools\\golden.py check local\\wip\\golden\\main      # fingerprints only

render   forges the 48 maps; writes golden.jsonl (each map's fingerprint, its
         variety and playability numbers) and sheet.png (all 48 previews).
compare  a before|after sheet of the maps whose fingerprint changed (the
         unchanged ones listed), and the numbers that moved.
check    forges again and compares only the fingerprints: exit 1 if any map
         differs. A change that says it doesn't change maps (a refactor, a
         switched-off feature, the classic lock) must pass this.

A fingerprint is the SHA-256 of the encoded map (heights, textures, objects,
everything the .map file holds) and its map.ini - so any difference a player
could see or feel changes it.
"""
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault('BFME2_FBM_WORKERS', '2')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import variety  # noqa: E402  (sets up the import paths)

SETS = {'golden': HERE / 'data' / 'golden.json',
        # Known hard cases from the 3,360-map test (skew_11): short farm sites, slivers, no lairs, fair-spread
        # outliers, the slowest, Auto contradictions. Regressions live at the edges - a random sample misses them.
        'sentinels': HERE / 'data' / 'sentinels.json'}
JOBS = SETS['golden']
THUMB = 300


def fingerprint(result):
    h = hashlib.sha256(result.map.encode())
    h.update((result.ini or '').encode())
    return h.hexdigest()


def _forge(args):
    job, out_dir, measure = args
    if measure:
        os.environ['VARIETY_PROBE'] = '1'
    else:
        os.environ.pop('VARIETY_PROBE', None)
    from companion.generation import pipeline
    cap = {}
    orig = pipeline.generate

    def keep(*a, **k):
        cap['r'] = orig(*a, **k)
        return cap['r']
    pipeline.generate = keep
    try:
        row = variety.one((job['name'], job['spot'], job['players'], job['teams'], job['fairness'], job['seed'], True))
    finally:
        pipeline.generate = orig
    r = cap['r']
    row['name'] = job['name']
    row['fingerprint'] = fingerprint(r)
    row.pop('thumb', None)
    if out_dir:
        img = r.preview_image.convert('RGB')
        img.thumbnail((THUMB, THUMB))
        img.save(Path(out_dir) / f"{job['name']}.png")
    return row


def _run(out_dir, measure=True):
    jobs = json.loads(JOBS.read_text())
    workers = variety._processes()
    with ProcessPoolExecutor(workers) as ex:
        rows = list(ex.map(_forge, [(j, out_dir, measure) for j in jobs], chunksize=1))
    return rows


def _sheet(cells, path, cols=8, w=THUMB):
    """cells: [(label, [image paths])]; each cell shows its images side by side."""
    from PIL import Image, ImageDraw
    per = max(len(imgs) for _, imgs in cells)
    cw = w * per + 8
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * cw, rows * (w + 22)), (24, 26, 25))
    d = ImageDraw.Draw(sheet)
    for k, (label, imgs) in enumerate(cells):
        x, y = (k % cols) * cw, (k // cols) * (w + 22)
        d.text((x + 4, y + 4), label, fill=(235, 235, 225))
        for n, p in enumerate(imgs):
            if Path(p).exists():
                sheet.paste(Image.open(p).convert('RGB'), (x + n * w + 4, y + 20))
    sheet.save(path)


def render(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = _run(str(out))
    with open(out / 'golden.jsonl', 'w') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')
    _sheet([(f"{r['name']} {r['players']}p {r['fairness']}", [out / f"{r['name']}.png"]) for r in rows],
           out / 'sheet.png')
    print(f'{len(rows)} maps -> {out}')
    return 0


def _load(d):
    return {r['name']: r for r in map(json.loads, open(Path(d) / 'golden.jsonl'))}


def compare(a_dir, b_dir):
    a, b = _load(a_dir), _load(b_dir)
    changed = [n for n in a if n in b and a[n]['fingerprint'] != b[n]['fingerprint']]
    same = [n for n in a if n in b and n not in changed]
    print(f'{len(changed)} of {len(a)} maps changed; unchanged: {", ".join(same) or "none"}')
    keys = ['farms_min', 'lairs', 'sites', 'water', 'rock', 'detour', 'landform', 'landmass', 'massif']
    for n in changed:
        moved = {k: (a[n].get(k), b[n].get(k)) for k in keys if a[n].get(k) != b[n].get(k)}
        pa, pb = a[n].get('play') or {}, b[n].get('play') or {}
        for k in ('choke_min', 'pspread', 'tspread', 'same_site_kinds', 'same_lair_kinds', 'cliff_share'):
            if pa.get(k) != pb.get(k):
                moved[k] = (pa.get(k), pb.get(k))
        fa, fb = pa.get('flow') or {}, pb.get('flow') or {}
        if fa.get('grade') != fb.get('grade'):
            moved['flow grade'] = (fa.get('grade'), fb.get('grade'))
        front = lambda f: min((p.get('frontage') or 0 for p in f.get('pairs') or []), default=None)  # noqa: E731
        if front(fa) != front(fb):
            moved['frontage'] = (front(fa), front(fb))
        print(f'  {n}: ' + ', '.join(f'{k} {x} -> {y}' for k, (x, y) in moved.items()) if moved else f'  {n}: (looks the same by the numbers)')
    if changed:
        path = Path(b_dir) / 'compare.png'
        _sheet([(f'{n}  before | after', [Path(a_dir) / f'{n}.png', Path(b_dir) / f'{n}.png']) for n in changed],
               path, cols=4)
        print(f'before|after sheet: {path}')
    return 0


def check(a_dir):
    a = _load(a_dir)
    rows = _run(None, measure=False)
    bad = [r['name'] for r in rows if a.get(r['name'], {}).get('fingerprint') != r['fingerprint']]
    if bad:
        print(f'FINGERPRINT CHANGED on {len(bad)} of {len(rows)} maps: {", ".join(bad)}')
        return 1
    print(f'all {len(rows)} fingerprints identical to {a_dir}')
    return 0


def main():
    global JOBS
    args = sys.argv[1:]
    if '--set' in args:
        k = args.index('--set')
        JOBS = SETS[args[k + 1]]
        args = args[:k] + args[k + 2:]
    if len(args) >= 2 and args[0] == 'render':
        return render(args[1])
    if len(args) >= 3 and args[0] == 'compare':
        return compare(args[1], args[2])
    if len(args) >= 2 and args[0] == 'check':
        return check(args[1])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
