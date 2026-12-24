"""Generator <-> GUI option binding drift detector.

Run after any generator change (pipeline.py, landforms.py, landmass.py,
terrain.py, underground.py, or app.py GenerateRequest) to verify that the GUI's
Surface / Underground / Both badges and forced-binding rules still match the
generator's real behaviour:

    python tools/test_option_sync.py
"""
import ast
import dataclasses
import inspect
import re
import sys
import typing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from companion import app, option_rules
from companion.generation import capturable_sites, lairs, landforms, landmass, pipeline, underground

HTML_PATH = ROOT / 'src' / 'companion' / 'web' / 'templates' / 'index.html'
PIPELINE_PATH = ROOT / 'src' / 'companion' / 'generation' / 'pipeline.py'


def _html_seg_options(html: str, name: str) -> list[str]:
    pat = re.compile(rf'data-name="{re.escape(name)}"[^>]*data-options="([^"]+)"')
    m = pat.search(html)
    if not m:
        pat2 = re.compile(rf'data-options="([^"]+)"[^>]*data-name="{re.escape(name)}"')
        m = pat2.search(html)
    if not m:
        return []
    return [part.split(':', 1)[0].strip() for part in m.group(1).split(',') if part.strip()]


def _literal_values(field_name: str) -> set[str]:
    ann = app.GenerateRequest.model_fields[field_name].annotation
    out = set()

    def collect(tp):
        origin = typing.get_origin(tp)
        if origin is typing.Literal:
            for a in typing.get_args(tp):
                out.add(str(a))
        elif origin is not None:
            for a in typing.get_args(tp):
                collect(a)

    collect(ann)
    return out


def main() -> int:
    html = HTML_PATH.read_text(encoding='utf-8')
    pipe_src = PIPELINE_PATH.read_text(encoding='utf-8')
    passed = 0
    failed = 0

    def check(label: str, ok: bool, detail: str = ''):
        nonlocal passed, failed
        if ok:
            passed += 1
            print(f'ok   {label}')
        else:
            failed += 1
            print(f'FAIL {label}' + (f'  -- {detail}' if detail else ''))

    # 1. Every field on pipeline.Options must be known (either in OPTION_SCOPES or INTERNAL_OPTIONS).
    # FORWARD_COMPAT_OPTIONS are permitted before their generator branch merges onto main.
    opt_fields = {f.name for f in dataclasses.fields(pipeline.Options)}
    known_fields = set(option_rules.OPTION_SCOPES) | set(option_rules.INTERNAL_OPTIONS)
    unknown_opts = sorted(opt_fields - known_fields)
    stale_opts = sorted((known_fields - option_rules.FORWARD_COMPAT_OPTIONS) - opt_fields)
    check(
        'pipeline.Options fields are all accounted for in option_rules.py',
        not unknown_opts and not stale_opts,
        f'new generator options={unknown_opts}, stale rules={stale_opts}',
    )

    # 2. Landforms in landforms.FORMS match GenerateRequest and index.html.
    html_forms = _html_seg_options(html, 'landform')
    expected_forms = ['auto', *landforms.FORMS]
    check(
        'Landform choices in index.html match landforms.FORMS',
        set(html_forms) == set(expected_forms) and html_forms[0] == 'auto',
        f'missing={set(expected_forms) - set(html_forms)}, extra={set(html_forms) - set(expected_forms)}',
    )

    # 3. Landmasses in landmass.KINDS match GenerateRequest and index.html.
    html_masses = _html_seg_options(html, 'landmass')
    expected_masses = ['auto', *landmass.KINDS]
    check(
        'Land and sea choices in index.html match landmass.KINDS',
        set(html_masses) == set(expected_masses) and html_masses[0] == 'auto',
        f'missing={set(expected_masses) - set(html_masses)}, extra={set(html_masses) - set(expected_masses)}',
    )

    # 4. GREAT_LAKE_CLASH in option_rules matches landmass.GREAT_LAKE_CLASH.
    check(
        'option_rules.GREAT_LAKE_CLASH matches landmass.GREAT_LAKE_CLASH',
        tuple(option_rules.GREAT_LAKE_CLASH) == tuple(landmass.GREAT_LAKE_CLASH),
        f'{option_rules.GREAT_LAKE_CLASH} vs {landmass.GREAT_LAKE_CLASH}',
    )

    # 5. Every segmented control in index.html matches app.GenerateRequest Literal choices.
    for seg_name in ('landform', 'landmass', 'water', 'rock', 'relief', 'map_size', 'realm', 'cave', 'atmosphere', 'roads', 'signature', 'look'):
        html_vals = set(_html_seg_options(html, seg_name))
        req_vals = _literal_values(seg_name)
        check(
            f'GenerateRequest.{seg_name} matches index.html data-options',
            html_vals == req_vals,
            f'html_only={sorted(html_vals - req_vals)}, req_only={sorted(req_vals - html_vals)}',
        )

    # 5b. Base layout select in index.html matches GenerateRequest.base_layout, option_rules, and pipeline.
    bl_match = re.search(r'<select[^>]*id="base-layout"[^>]*>(.*?)</select>', html, re.S)
    bl_html = set(re.findall(r'<option\s+value="([^"]+)"', bl_match.group(1))) if bl_match else set()
    bl_rules = {'auto', *option_rules.FFA_BASE_LAYOUTS, *option_rules.TEAM_BASE_LAYOUTS}
    bl_pipe = {'auto', *pipeline.FFA_LAYOUTS.keys(), *pipeline.TEAM_LAYOUTS.keys()}
    bl_req = _literal_values('base_layout')
    check(
        'GenerateRequest.base_layout matches index.html #base-layout, option_rules, and pipeline',
        bl_html == bl_rules == bl_req == bl_pipe,
        f'html={sorted(bl_html)}, rules={sorted(bl_rules)}, pipe={sorted(bl_pipe)}, req={sorted(bl_req)}',
    )

    # 6. SIZE_CELLS and RELIEF keys match pipeline constants.
    check(
        'option_rules.SIZE_CELLS matches pipeline.SIZE_CELLS',
        option_rules.SIZE_CELLS == dict(pipeline.SIZE_CELLS),
        f'{option_rules.SIZE_CELLS} vs {pipeline.SIZE_CELLS}',
    )
    check(
        'Relief options in index.html match pipeline.RELIEF',
        set(_html_seg_options(html, 'relief')) == {'auto', *pipeline.RELIEF.keys()},
        f'{_html_seg_options(html, "relief")} vs {list(pipeline.RELIEF.keys())}',
    )

    # 7. Capturable sites & lairs match generator lists.
    check(
        'option_rules.SITE_SCOPES covers every capturable site in capturable_sites.CAPTURABLE_TYPES',
        set(option_rules.SITE_SCOPES) == set(capturable_sites.CAPTURABLE_TYPES),
        f'missing={set(capturable_sites.CAPTURABLE_TYPES) - set(option_rules.SITE_SCOPES)}',
    )
    check(
        'option_rules.payload() includes every lair in lairs.LAIRS',
        set(option_rules.payload()['lairs']) == set(lairs.LAIRS),
    )

    # 8. Detect if underground.build starts accepting formerly surface-only options!
    ug_params = set(inspect.signature(underground.build).parameters)
    unexpected_ug = sorted(ug_params & option_rules.SURFACE_ONLY_PARAM_WATCHLIST)
    check(
        'underground.build has not added formerly surface-only parameters (update badges & bindings if it does)',
        not unexpected_ug,
        f'underground.build now accepts {unexpected_ug} -> update option_rules.py, index.html, and app.js!',
    )

    # 9. Verify pipeline.py structural invariants for key bindings (surface-only branches, GREAT_LAKE_CLASH, rows).
    pipe_ast = ast.parse(pipe_src)
    check(
        'pipeline.py still guards GREAT_LAKE_CLASH, rows landmass rule, and underground-only cave variant',
        'GREAT_LAKE_CLASH' in pipe_src and 'variant=options.cave' in pipe_src
        and 'if options.ai_expansion and not below:' in pipe_src
        and 'least = 260 + 40 * player_count' in pipe_src
        and "rows=land_kind in ('continent', 'islands', 'island_chain')" in pipe_src
        and bool(pipe_ast.body),
        'Check pipeline.py: GREAT_LAKE_CLASH, cave variant, ai_expansion, rows rule, or min-size formula changed!',
    )

    # 10. Verify index.html includes explicit scope metadata hooks & 0.9.9.4 controls on the War Table.
    check(
        'index.html renders binding banner and scope badges',
        'id="binding-banner"' in html and 'class="scope-badge surface"' in html
        and 'class="scope-badge underground"' in html and 'class="scope-badge both"' in html,
    )
    check(
        'index.html includes Garrison towers (#towers) and Cave rules (#cave-rules) controls',
        'id="towers"' in html and 'id="cave-rules"' in html,
    )

    total = passed + failed
    print(f'\n{passed}/{total} option sync checks passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
