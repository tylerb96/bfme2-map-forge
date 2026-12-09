"""Asset audit (roadmap P1.O2): every template the generator names - in its code and data - must be drawable from the
game's own files: its model loads and every texture it asks for is there. One that isn't (a magenta flag, a wheel
with no model) must be listed in asset_rules.BROKEN, which keeps it out of every pool. Particle proxies (p_* models,
drawn by their particle systems) and locators aren't drawn as models and pass. Without the game's files: skipped."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))


def named_templates(templates):
    """Every quoted word in the generator's code and data that is a template's name."""
    words = set()
    src = ROOT / 'src' / 'companion'
    for pattern in ('*.py', '*.yaml', '*.json'):
        for p in src.rglob(pattern):
            words |= set(re.findall(r"['\"]([A-Za-z][A-Za-z0-9_]{3,})['\"]", p.read_text(encoding='utf-8', errors='replace')))
    return sorted(w for w in words if w.lower() in templates)


def fault(A, mc, name):
    """Why `name` can't be drawn, or None."""
    info = A.template_model(name)
    if info is None or info.get('editor'):
        return None                                  # no model: sounds, markers, emitters (not drawn)
    model = info['model']
    if model.lower().startswith('p_') or 'locator' in model.lower():
        return None                                  # a particle system's proxy or a locator
    loaded = mc.load(model)
    if not loaded:
        return f'model {model} does not load ({mc.unreadable.get(model, "missing file")})'
    missing = sorted({q.get('texture') for q in loaded['parts'] if q.get('texture') and A.texture_key(q['texture']) is None})
    if info.get('texture') and A.texture_key(info['texture']) is None:
        missing.append(info['texture'])
    return 'missing textures: ' + ', '.join(missing) if missing else None


def main():
    try:
        from mapworkshop.assets.library import GameAssets
        from mapworkshop.assets.models import ModelCache
        A = GameAssets.shared()
        templates = A.templates
    except Exception as e:                           # no game install on this machine
        print(f'asset audit skipped (no game files: {e})')
        return 0
    from companion.biomes.asset_rules import BROKEN
    mc = ModelCache(A)
    names = named_templates(templates)
    faults = {n: why for n in names for why in [fault(A, mc, n)] if why}
    unlisted = {n: why for n, why in faults.items() if n not in BROKEN}
    for n, why in unlisted.items():
        print(f'  - {n}: {why} (add it to asset_rules.BROKEN, or drop it from its pool)')
    mended = sorted(n for n in BROKEN if n in names and n not in faults)
    if mended:
        print(f'note: listed as broken but drawable now: {", ".join(mended)}')
    print(f"{'ok  ' if not unlisted else 'FAIL'} every template named is drawable or listed as broken")
    print(f'{len(names)} templates named, {len(faults)} not drawable, {len(unlisted)} of them unlisted')
    return 1 if unlisted else 0


if __name__ == '__main__':
    sys.exit(main())
