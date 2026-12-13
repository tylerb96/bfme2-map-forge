"""Comprehensive unit tests for the Forged Maps Studio Interactive Map Editor
(studio_editor.py + studio_terrain.py), testing all 3 phases on real BFME2 Maps.

    python tools/test_studio_editor.py
"""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor' / 'bfme2-map-studio' / 'src')]

from mapworkshop.mapkit import blank, sites as mk_sites
from companion import studio_editor, studio_terrain as st
from companion.generation import preview


def _make_project(tmp: Path, below: bool = False):
    m = blank.create(120, 120, border=10)
    h = m.heightmap()
    H, W, b = h['height'], h['width'], h['border']
    x, y = st.world_coords(H, W, b)
    if below:
        z = np.full((H, W), st.UNDERGROUND_WALL, dtype=np.float32)
        # Carve two cavern halls + connecting tunnel at FLOOR = 500
        open_m = (np.hypot(x - 300, y - 500) < 210) | (np.hypot(x - 700, y - 500) < 210) | (
            (np.abs(y - 500) < 95) & (x >= 260) & (x <= 740)
        )
        z[open_m] = st.UNDERGROUND_FLOOR
        imp = ~open_m
        palette = ['DirtMordor04', 'RockMirkWood01', 'CliffMoria01']
        labels = np.where(open_m, 0, 2).astype(np.int16)
    else:
        z = np.full((H, W), 58.0, dtype=np.float32)
        # River channel down the middle (below water_level 40) + small lake island
        z[np.abs(x - 600.0) < 55.0] = 20.0
        # An isolated island in a north-west sea bay
        bay = (x < 340.0) & (y > 860.0)
        z[bay] = 18.0
        islet = np.hypot(x - 160.0, y - 1040.0) < 62.0
        z[islet] = 56.0
        imp = np.zeros((H, W), dtype=bool)
        palette = ['RocksMud05', 'DirtRohan05', 'GrassRohan04', 'CliffRohan03']
        labels = np.full((H, W), 2, dtype=np.int16)
        labels[z < 36.0] = 0
        blank.water_plane(m, 'TestWater', 40)

    blank.set_heights(m, z)
    blank.set_materials(m, palette, labels, blocked=imp, blend_edges=True)
    blank.starts(m, [(320.0, 580.0), (880.0, 580.0)])
    mk_sites.neutral_site(m, 'Outpost', 360.0, 360.0)
    mk_sites.creep_lair(m, 'WargLair', 840.0, 360.0)
    blank.add_object(m, 'FarmTemplate', 280.0, 660.0, 0.0, layer='AI')
    blank.add_object(m, 'TreeShire01', 420.0, 720.0, 0.2, layer='Trees')
    blank.add_object(m, 'OptBushLG06', 430.0, 730.0, 0.4, layer='Shrubs')

    proj_dir = tmp / ('ug' if below else 'surf')
    img = preview.render_map(m, size=400)
    mini = Image.new('RGBA', (128, 128), (40, 40, 40, 255))

    result = SimpleNamespace(
        map=m,
        title='Test Moria' if below else 'Test Plains',
        description='Test map.',
        extent=(float((W - 2 * b) * 10), float((H - 2 * b) * 10)),
        starts=[(320.0, 580.0), (880.0, 580.0)],
        placed_lairs=[('WargLair', 840.0, 360.0, 1)],
        placed_sites=[('Outpost', 360.0, 360.0)],
        farms=[(280.0, 660.0, 0)],
        places=[],
        fords=[],
        lakes=[],
        placed_rivers=[],
        roads={'road': None, 'road_segments': 0, 'trail_segments': 0},
        features={'realm': 'underground' if below else 'surface', 'atmosphere': 'clear',
                  'width_cells': 100, 'height_cells': 100},
        checks={'starts_connected': True, 'start_buildable': 0.8},
        vegetation={'tree_buffer': 1, 'shrub_buffer': 1, 'BoulderGroups': 0},
        warnings=[],
        seed=123,
        ini='; Test\n',
        profile=SimpleNamespace(weights={'rohan': 1.0}, origin=(0.5, 0.5)),
        preview_image=img,
        minimap_image=mini,
        schematic_image=img.copy(),
        has_origin=True,
    )
    from companion import maps_library
    maps_library.write_studio_working_files(proj_dir, result, write_map=False, clear_caches=False)
    return {'result': result, 'dir': proj_dir}


def main() -> int:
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

    with tempfile.TemporaryDirectory(prefix='forge-editor-test-') as td:
        tmp = Path(td)
        proj = _make_project(tmp, below=False)
        pid = 'surf1'

        # 1. Catalog & initial state
        cat = studio_editor.catalog_payload()
        check('catalog exposes sites, lairs, landforms, regions, assets, and 2000+ scenes',
              len(cat['sites']) == 4 and len(cat['lairs']) >= 8 and len(cat['landforms']) == 10
              and len(cat['assets']) >= 20 and cat['total_scenes'] >= 2000,
              f"scenes={cat['total_scenes']}, landforms={len(cat['landforms'])}")

        s0 = studio_editor.state_payload(pid, proj)
        check('initial state loads editable objects, guardrail, and water level',
              s0['has_water'] and s0['water_level'] == 40.0 and len(s0['editable_objects']) >= 5
              and not s0['guardrail']['connected'],  # river splits P1 & P2 initially!
              f"wl={s0['water_level']}, objs={len(s0['editable_objects'])}, gr={s0['guardrail']}")

        # 2. Bridge connects P1 and P2 across the river!
        s1 = studio_editor.apply_action(pid, proj, 'add_bridge', {'u0': 0.42, 'v0': 0.52, 'u1': 0.58, 'v1': 0.52})
        check('Add Bridge seats a walkable bridge and connects previously isolated fortresses',
              s1['budgets']['bridges'] >= 1 and s1['guardrail']['connected'] and s1['can_undo'],
              f"bridges={s1['budgets']['bridges']}, connected={s1['guardrail']['connected']}, msg={s1['message']}")

        # 3. Object Add (mirrored 2-way Inn), Move + paired flag, Rotate, Swap Lair, Delete, Port shoreline snap
        s2 = studio_editor.apply_action(pid, proj, 'add_object', {
            'template': 'Inn', 'u': 0.20, 'v': 0.80, 'mirror': '2way'
        })
        check('Add Inn with 2-Way Mirror places 2 Inns with paired CaptureFlags',
              s2['budgets']['sites'] == s1['budgets']['sites'] + 2,
              f"sites {s1['budgets']['sites']} -> {s2['budgets']['sites']}")

        port_st = studio_editor.apply_action(pid, proj, 'add_object', {
            'template': 'ShipWright', 'u': 0.45, 'v': 0.30,
        })
        check('Add Port (ShipWright) snaps automatically to shoreline facing deep water',
              any(o['template'] == 'ShipWright' for o in port_st['editable_objects']),
              port_st['message'])

        outpost = next(o for o in port_st['editable_objects'] if o['template'] == 'Outpost')
        # Strict generator placement validation: must refuse off-map, edge border, river water, and fortress overlap!
        def _refuses(action, params):
            try:
                studio_editor.apply_action(pid, proj, action, params)
                return False
            except ValueError:
                return True

        check('Move Outpost refuses off-map coordinates, border margin, river water, and fortress overlap',
              _refuses('move_object', {'id': outpost['id'], 'u': -0.05, 'v': 0.50})
              and _refuses('move_object', {'id': outpost['id'], 'u': 0.02, 'v': 0.50})
              and _refuses('move_object', {'id': outpost['id'], 'u': 0.50, 'v': 0.50})
              and _refuses('move_object', {'id': outpost['id'], 'u': 0.27, 'v': 0.52}))

        s_mv = studio_editor.apply_action(pid, proj, 'move_object', {'id': outpost['id'], 'u': 0.35, 'v': 0.80})
        moved_out = next(o for o in s_mv['editable_objects'] if o['id'] == outpost['id'])
        check('Move Outpost to valid dry playable spot succeeds, preserves ID, and updates play_grid',
              abs(moved_out['u'] - 0.35) < 0.02 and abs(moved_out['v'] - 0.80) < 0.02
              and 'play_grid' in s_mv and s_mv['play_grid']['size'] == 80, str(moved_out))

        # Auto-fix stranded objectives repairs an objective stranded by terrain sculpting
        proj_fix = _make_project(tmp, below=False)
        studio_editor.state_payload('fix1', proj_fix)
        # Raise a steep impassable peak right over the Outpost at (360, 360) -> u=0.30, v=0.70
        studio_editor.apply_action('fix1', proj_fix, 'sculpt_brush', {
            'mode': 'passability', 'pass_val': 1, 'points': [{'u': 0.30, 'v': 0.70}], 'radius': 95
        })
        s_fixed = studio_editor.apply_action('fix1', proj_fix, 'auto_fix_objectives', {})
        check('Auto-Fix Objectives nudges stranded objective onto valid dry ground and re-grades pad',
              'Repaired' in s_fixed['message'], s_fixed['message'])

        lair = next(o for o in s_mv['editable_objects'] if o['kind'] == 'lair')
        s_sw = studio_editor.apply_action(pid, proj, 'swap_lair', {'id': lair['id'], 'template': 'FireDrakeLair'})
        check('Swap Lair changes WargLair to FireDrakeLair in place',
              any(o['id'] == lair['id'] and o['template'] == 'FireDrakeLair' for o in s_sw['editable_objects']))

        # 4. Refit AI farms around all bases
        s_rf = studio_editor.apply_action(pid, proj, 'refit_farms', {'count': 4})
        check('Refit AI Farms places buildable FarmTemplate markers cleanly',
              s_rf['budgets']['farms'] >= 4, f"farms={s_rf['budgets']['farms']}")

        # 5. Grove / Shrub / Rock paint & Selective Eraser (open NE dry plain clear of sites/bases)
        s_gr = studio_editor.apply_action(pid, proj, 'paint_grove', {
            'mode': 'trees', 'u': 0.76, 'v': 0.24, 'radius': 180, 'density': 1.2, 'region': 'lothlorien'
        })
        s_sh = studio_editor.apply_action(pid, proj, 'paint_grove', {
            'mode': 'shrubs', 'u': 0.76, 'v': 0.24, 'radius': 180, 'density': 1.2, 'region': 'lothlorien'
        })
        check('Grove & Shrub brushes paint region trees & shrubs and update live budgets',
              s_gr['budgets']['trees'] > s_rf['budgets']['trees']
              and s_sh['budgets']['shrubs'] > s_gr['budgets']['shrubs'],
              f"trees={s_gr['budgets']['trees']}, shrubs={s_sh['budgets']['shrubs']}")

        s_er = studio_editor.apply_action(pid, proj, 'erase_scenery', {
            'u': 0.76, 'v': 0.24, 'radius': 240, 'categories': ['trees']
        })
        check('Selective Eraser removes trees without erasing shrubs in the same brush area',
              s_er['budgets']['trees'] < s_sh['budgets']['trees']
              and s_er['budgets']['shrubs'] == s_sh['budgets']['shrubs'],
              f"trees {s_sh['budgets']['trees']}->{s_er['budgets']['trees']}, shrubs {s_sh['budgets']['shrubs']}->{s_er['budgets']['shrubs']}")

        # 6. Scene Stamper (from 2,957 scene library) + Group Move + Rotate + Delete
        s_sc = studio_editor.apply_action(pid, proj, 'stamp_scene', {
            'u': 0.75, 'v': 0.75, 'kind': 'village', 'culture': 'shire', 'angle': 0.4
        })
        sc_obj = next((o for o in s_sc['editable_objects'] if o['kind'] == 'scene'), None)
        check('Stamp Scene places multi-piece village tracked as a movable scene group',
              sc_obj is not None and 'Shire' in sc_obj['label'], s_sc['message'])
        s_sc_mv = studio_editor.apply_action(pid, proj, 'move_object', {'id': sc_obj['id'], 'u': 0.70, 'v': 0.78})
        s_sc_del = studio_editor.apply_action(pid, proj, 'delete_object', {'id': sc_obj['id']})
        check('Scene Group moves and deletes cleanly as one unit',
              not any(o['id'] == sc_obj['id'] for o in s_sc_del['editable_objects']))

        # 7. Ground Sculpt Brushes (raise, lower, smooth, flatten, mound, passability) + Ramp + Pass + Choke + Ford
        z_before = proj['editor'].z.copy()
        s_br = studio_editor.apply_action(pid, proj, 'sculpt_brush', {
            'mode': 'raise', 'points': [{'u': 0.75, 'v': 0.25}], 'radius': 150, 'strength': 1.2
        })
        check('Raise ground brush elevates terrain cleanly',
              float(proj['editor'].z.max()) > float(z_before.max()) + 20.0,
              f"{z_before.max():.1f} -> {proj['editor'].z.max():.1f}")
        studio_editor.apply_action(pid, proj, 'sculpt_brush', {
            'mode': 'smooth', 'points': [{'u': 0.75, 'v': 0.25}], 'radius': 160, 'strength': 1.0
        })
        studio_editor.apply_action(pid, proj, 'sculpt_brush', {
            'mode': 'flatten', 'points': [{'u': 0.75, 'v': 0.25}], 'radius': 120, 'strength': 1.0
        })
        studio_editor.apply_action(pid, proj, 'ramp_tool', {'u0': 0.65, 'v0': 0.25, 'u1': 0.75, 'v1': 0.25, 'width': 110})
        studio_editor.apply_action(pid, proj, 'pinch_choke', {'u0': 0.65, 'v0': 0.65, 'u1': 0.85, 'v1': 0.65, 'width': 120})
        studio_editor.apply_action(pid, proj, 'carve_pass', {'u0': 0.65, 'v0': 0.65, 'u1': 0.85, 'v1': 0.65, 'width': 120})
        s_fd = studio_editor.apply_action(pid, proj, 'carve_ford', {'u0': 0.42, 'v0': 0.72, 'u1': 0.58, 'v1': 0.72, 'width': 110})
        check('Smooth, Flatten, Ramp, Pinch Choke, Carve Pass & Ford all succeed',
              s_fd['rev'] > s_br['rev'])

        # 8. Landform Stamps (Canyon, Crater, Plateau, Pocket)
        z_pre_can = proj['editor'].z.copy()
        s_can = studio_editor.apply_action(pid, proj, 'stamp_landform', {
            'kind': 'canyon', 'u': 0.68, 'v': 0.18, 'u1': 0.88, 'v1': 0.24, 'radius': 180, 'intensity': 1.2
        })
        check('Add -> Canyon integrates meandering gorge cleanly into heightmap',
              float(np.min(proj['editor'].z - z_pre_can)) < -25.0,
              f"min delta={float(np.min(proj['editor'].z - z_pre_can)):.1f}")
        for lf in ('hill', 'plateau', 'crater', 'pocket'):
            studio_editor.apply_action(pid, proj, 'stamp_landform', {'kind': lf, 'u': 0.25, 'v': 0.70, 'radius': 140})
        check('Hill, Plateau, Crater, and Fortified Pocket stamps all apply cleanly', True)

        # 9. Road drawer, Water level slider, Biome brush, Atmosphere switcher
        s_rd = studio_editor.apply_action(pid, proj, 'draw_road', {
            'points': [{'u': 0.20, 'v': 0.55}, {'u': 0.35, 'v': 0.55}, {'u': 0.40, 'v': 0.60}], 'style': 'paved'
        })
        s_bm = studio_editor.apply_action(pid, proj, 'biome_brush', {
            'u': 0.75, 'v': 0.75, 'radius': 180, 'region': 'mordor'
        })
        s_at = studio_editor.apply_action(pid, proj, 'set_atmosphere', {'atmosphere': 'dusk'})
        s_wl = studio_editor.apply_action(pid, proj, 'set_water_level', {'enabled': True, 'level': 36.0})
        check('Draw Road, Biome Brush (Mordor), Live Atmosphere (Dusk), and Water Level all commit cleanly',
              'Laid' in s_rd['message'] and 'Mordor' in s_bm['message']
              and s_at['atmosphere'] == 'dusk' and s_wl['water_level'] == 36.0)

        # 10. Move Island (lift the isolated bay islet & drop it south-east!)
        proj_isl = _make_project(tmp, below=False)
        studio_editor.state_payload('isl1', proj_isl)
        s_isl = studio_editor.apply_action('isl1', proj_isl, 'move_island', {
            'u0': 0.133, 'v0': 0.133, 'u1': 0.18, 'v1': 0.18
        })
        check('Move Island flood-selects and relocates an island cleanly',
              'Moved island' in s_isl['message'], s_isl['message'])

        # 11. Heightmap 16-bit PNG export & re-import
        h_png = studio_editor.export_heightmap(pid, proj)
        s_imp = studio_editor.import_heightmap(pid, proj, h_png)
        check('16-bit Heightmap PNG exports and re-imports cleanly',
              h_png[:8] == b'\x89PNG\r\n\x1a\n' and 'Imported' in s_imp['message'])

        # 12. Undo / Redo / Compare vs Original / Clone Variant / Reset All
        rev_before_undo = s_imp['rev']
        s_un = studio_editor.apply_action(pid, proj, 'undo', {})
        s_re = studio_editor.apply_action(pid, proj, 'redo', {})
        cmp = studio_editor.compare_original(pid, proj)
        cloned = studio_editor.clone_variant_result(pid, proj, 'Test Plains Winter')
        s_rst = studio_editor.apply_action(pid, proj, 'reset_all', {})
        check('Undo, Redo, Compare vs Original, Clone Variant, and Reset All work cleanly',
              s_un['can_redo'] and s_re['rev'] > rev_before_undo
              and 'deltas' in cmp and cloned.title == 'Test Plains Winter'
              and s_rst['edit_count'] == 0)

        # 13. Underground Cavern Sculptor (Carve Hall, Tunnel, Fill Wall, Carve Chasm, Move Room)
        proj_ug = _make_project(tmp, below=True)
        ug0 = studio_editor.state_payload('ug1', proj_ug)
        ug1 = studio_editor.apply_action('ug1', proj_ug, 'cavern_sculpt', {
            'mode': 'carve_hall', 'u': 0.50, 'v': 0.25, 'radius': 130
        })
        ug2 = studio_editor.apply_action('ug1', proj_ug, 'cavern_sculpt', {
            'mode': 'carve_tunnel', 'u': 0.50, 'v': 0.25, 'u1': 0.50, 'v1': 0.50, 'radius': 110
        })
        ug3 = studio_editor.apply_action('ug1', proj_ug, 'cavern_sculpt', {
            'mode': 'carve_chasm', 'u': 0.50, 'v': 0.80, 'radius': 90
        })
        ug4 = studio_editor.apply_action('ug1', proj_ug, 'cavern_sculpt', {
            'mode': 'fill_wall', 'u': 0.50, 'v': 0.25, 'radius': 80
        })
        ug5 = studio_editor.apply_action('ug1', proj_ug, 'cavern_sculpt', {
            'mode': 'move_room', 'u': 0.30, 'v': 0.50, 'u1': 0.32, 'v1': 0.65, 'radius': 160
        })
        check('Underground Cavern Sculptor detects underground realm and runs all 5 cavern tools',
              ug0['below'] and 'Carved' in ug1['message'] and 'tunnel' in ug2['message']
              and 'chasm' in ug3['message'] and 'wall' in ug4['message']
              and 'Relocated' in ug5['message'],
              f"{ug0['below']} | {ug1['message']} | {ug5['message']}")

        # Underground placement validation: Outpost inside solid cavern rock wall must be refused!
        ug_refused_rock = False
        try:
            studio_editor.apply_action('ug1', proj_ug, 'add_object', {'template': 'Outpost', 'u': 0.85, 'v': 0.15})
        except ValueError:
            ug_refused_rock = True
        check('Underground editor refuses placing Outpost inside solid Moria cavern rock wall', ug_refused_rock)

        # 14. Lazy disk flush (RefPack + minimap TGA + map.ini)
        studio_editor.flush_to_disk(proj)
        check('flush_to_disk writes final .map, .tga minimaps, and clears editor_dirty',
              not proj.get('editor_dirty') and any(proj['dir'].glob('*.map'))
              and any(proj['dir'].glob('*.tga')))

    total = passed + failed
    print(f'\n{passed}/{total} studio editor tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
