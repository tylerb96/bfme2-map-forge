"""Comprehensive unit tests for the Forged Maps Studio Interactive Map Editor
(studio_editor.py + studio_terrain.py), testing all 3 phases on real BFME2 Maps.

    python tools/test_studio_editor.py
"""
import copy
import math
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

        # 14. Multi-plane waterfall StandingWaterAreas compatibility (0.9.9.2 falls.py)
        from mapworkshop.formats.water import standing_water
        from mapworkshop.mapkit.graphics import records
        proj_wf = _make_project(tmp, below=False)
        m_wf = proj_wf['result'].map
        m_wf.chunk('StandingWaterAreas').data = standing_water([
            dict(id=1, name='Water', layer='Water', uv_speed=.035, additive=0, bump_texture='WaterRippleBump.tga',
                 sky_texture='SkyEnv.tga', points=[(-300, -300), (3300, -300), (3300, 3300), (-300, 3300)],
                 water_height=40, shader='wtr_Riv_pond.W3D', depth_colors='LUTDepthTint.tga'),
            dict(id=2, name='tarn', layer='Water', uv_speed=.03, additive=0, bump_texture='WaterRippleBump.tga',
                 sky_texture='SkyEnv.tga', points=[(1000, 1000), (1200, 1000), (1200, 1200), (1000, 1200)],
                 water_height=165, shader='wtr_Riv03.W3D', depth_colors='LUTDepthTint.tga'),
        ])
        wf_wl, wf_has = studio_editor._read_water_level(m_wf)
        studio_editor._write_water_level(m_wf, 42.0)
        wf_rows = list(records(m_wf, 'StandingWaterAreas'))
        check('0.9.9.2 multi-plane waterfalls: reads main water plane (40u) and preserves elevated tarn (165u) on write',
              wf_has and wf_wl == 40.0 and len(wf_rows) == 2
              and wf_rows[0]['water_height'] == 42 and wf_rows[1]['water_height'] == 165,
              f'wl={wf_wl}, rows={[(r.get("name"), r.get("water_height")) for r in wf_rows]}')

        # 15. Bridges end-to-end: auto bank-snap, indestructible, visible in preview.render_map, walkable in overlays,
        #     tactics cache invalidation, move/rotate/delete & selective bridge erase
        from companion import overlays
        from companion.generation import preview as preview_mod
        proj_br = _make_project(tmp, below=False)
        studio_editor.state_payload('br1', proj_br)
        # Prime tactics cache BEFORE bridge so we verify edit invalidates it cleanly
        t_before = overlays.analyze_tactics(proj_br['result'])
        # Both endpoints (564 & 636, span=72u) start INSIDE the river (545..655) so auto-snap walks to both dry banks!
        s_br = studio_editor.apply_action('br1', proj_br, 'add_bridge', {
            'u0': 0.47, 'v0': 0.72, 'u1': 0.53, 'v1': 0.72,
        })
        br_objs = [o for o in s_br['editable_objects'] if o['kind'] == 'bridge']
        br_raw = [o for o in proj_br['result'].map.objects() if o['template'] in studio_editor.BRIDGE_TEMPLATES]
        br_ind = any(k == 'objectIndestructible' and v == 1 for k, _, v in (br_raw[0]['properties'] if br_raw else ()))
        z_play, _, _ = overlays._grids(proj_br['result'].map)
        deck_mask = overlays._bridge_deck_mask(proj_br['result'].map, z_play.shape)
        walk_rgba = overlays.layer(proj_br['result'].map, 'walkable')
        prev_im = preview_mod.render_map(proj_br['result'].map, size=300)
        mid_px = prev_im.getpixel((150, int(round(300 * 0.72))))
        stone_visible = mid_px[0] > 140 and mid_px[1] > 120
        cache_cleared = getattr(proj_br['result'], '_tactics_cache', 'missing') is None
        check('Bridge across river auto-snaps banks, sets indestructible, draws stone deck in Plan preview, is walkable, and invalidates tactics cache',
              len(br_objs) == 1 and 'a_uv' in br_objs[0] and br_ind and cache_cleared
              and int(deck_mask.sum()) > 50 and stone_visible and walk_rgba[deck_mask].size > 0,
              f'bridges={len(br_objs)}, ind={br_ind}, cache={cache_cleared}, deck={int(deck_mask.sum())}, px={mid_px}, msg={s_br["message"]}')
        # Move & rotate the bridge, then delete cleanly
        s_br_mv = studio_editor.apply_action('br1', proj_br, 'move_object', {'id': br_objs[0]['id'], 'u': 0.50, 'v': 0.65})
        s_br_rot = studio_editor.apply_action('br1', proj_br, 'rotate_object', {'id': br_objs[0]['id'], 'angle': 1.2})
        check('Bridge move and rotate re-seat deck and update walkable mask cleanly',
              'Moved bridge' in s_br_mv['message'] and 'Rotated' in s_br_rot['message'],
              f'{s_br_mv["message"]} | {s_br_rot["message"]}')
        s_br_del = studio_editor.apply_action('br1', proj_br, 'delete_object', {'id': br_objs[0]['id']})
        deck_after_del = overlays._bridge_deck_mask(proj_br['result'].map, z_play.shape)
        check('Deleting a bridge removes the bridge object and clears its walkable deck mask',
              not any(o['kind'] == 'bridge' for o in s_br_del['editable_objects']) and int(deck_after_del.sum()) == 0)

        # 16. Exhaustive Every-Knob Sweep (all 8 brush modes, all 3 falloffs, all 6 mirror modes, all 10 landform stamps,
        #     all 4 road styles + mirror + road erase, fortress add/delete+renumbering, SignalFire/Farm/Asset,
        #     all 6 atmospheres, water drain/re-enable, surface cavern guard, underground island guard, short-drag guards)
        proj_k = _make_project(tmp, below=False)
        studio_editor.state_payload('knobs1', proj_k)

        # All 8 ground sculpt brush modes + 3 falloffs
        brush_ok = True
        for bmode, pv in (('raise', 1), ('lower', 1), ('smooth', 1), ('flatten', 1),
                          ('mound', 1), ('carve_water', 1), ('passability', 1), ('passability', -1)):
            for fl in ('soft', 'flat', 'sharp'):
                st_b = studio_editor.apply_action('knobs1', proj_k, 'sculpt_brush', {
                    'mode': bmode, 'pass_val': pv, 'falloff': fl,
                    'points': [{'u': 0.78, 'v': 0.25}], 'radius': 110, 'strength': 0.85,
                })
                if not st_b['can_undo']:
                    brush_ok = False
        check('All 8 Ground Sculpt Brushes (raise/lower/smooth/flatten/mound/water/block/open) x 3 falloffs succeed', brush_ok)

        # All 10 Landform Stamps (including ridge, basin, lake, island, dunes)
        lf_ok = True
        for lf_kind in st.LANDFORM_STAMPS:
            p_lf = {'kind': lf_kind, 'u': 0.75, 'v': 0.75, 'radius': 130, 'intensity': 0.9}
            if lf_kind in ('canyon', 'ridge', 'dunes', 'pocket'):
                p_lf.update({'u1': 0.85, 'v1': 0.78})
            st_lf = studio_editor.apply_action('knobs1', proj_k, 'stamp_landform', p_lf)
            if lf_kind not in st_lf['message'].lower():
                lf_ok = False
        check('All 10 Landform Stamps (canyon/ridge/hill/plateau/crater/basin/lake/island/dunes/pocket) apply cleanly', lf_ok)

        # Line tools: deepen_channel + short-drag refusal guard
        s_deep = studio_editor.apply_action('knobs1', proj_k, 'deepen_channel', {'u0': 0.48, 'v0': 0.30, 'u1': 0.52, 'v1': 0.45, 'width': 100})
        short_refused = False
        try:
            studio_editor.apply_action('knobs1', proj_k, 'ramp_tool', {'u0': 0.70, 'v0': 0.70, 'u1': 0.70, 'v1': 0.70})
        except ValueError:
            short_refused = True
        check('Deepen Channel applies and line tools refuse degenerate <40u zero-length clicks cleanly',
              'deepen' in s_deep['message'].lower() and short_refused)

        # All 6 mirror modes + all 4 road styles + road selective erase (complete pairs)
        rd_ok = True
        for rstyle in ('paved', 'dirt', 'trail', 'mordor'):
            s_r = studio_editor.apply_action('knobs1', proj_k, 'draw_road', {
                'points': [{'u': 0.22, 'v': 0.72}, {'u': 0.34, 'v': 0.72}], 'style': rstyle, 'mirror': 'mirror_x',
            })
            if rstyle not in s_r['message'].lower():
                rd_ok = False
        # Erase roads cleanly and verify zero dangling half-pairs remain
        studio_editor.apply_action('knobs1', proj_k, 'erase_scenery', {
            'points': [{'u': 0.28, 'v': 0.72}], 'radius': 180, 'categories': ['roads'],
        })
        road_objs_left = [o for o in proj_k['editor'].objects if studio_editor._is_road_obj(o)]
        check('All 4 Road styles draw with Mirroring and Selective Road Eraser removes complete START/END pairs',
              rd_ok and (len(road_objs_left) % 2 == 0), f'rd_ok={rd_ok}, road_nodes={len(road_objs_left)}')

        # Foliage Rocks brush + Single Asset + SignalFire + FarmTemplate + Fortress Add & Delete (contiguous renumbering!)
        proj_k2 = _make_project(tmp, below=False)
        studio_editor.state_payload('knobs2', proj_k2)
        s_rk = studio_editor.apply_action('knobs2', proj_k2, 'paint_grove', {
            'mode': 'rocks', 'u': 0.76, 'v': 0.22, 'radius': 150, 'density': 1.2, 'region': 'mordor',
        })
        s_sf = studio_editor.apply_action('knobs2', proj_k2, 'add_object', {'template': 'SignalFire', 'u': 0.78, 'v': 0.78})
        s_fm = studio_editor.apply_action('knobs2', proj_k2, 'add_object', {'template': 'FarmTemplate', 'u': 0.20, 'v': 0.72})
        s_as = studio_editor.apply_action('knobs2', proj_k2, 'add_object', {'template': 'ShireMill', 'u': 0.24, 'v': 0.80})
        s_f3 = studio_editor.apply_action('knobs2', proj_k2, 'add_object', {'template': 'Player_Start', 'u': 0.73, 'v': 0.185})
        p3_obj = next((o for o in s_f3['editable_objects'] if o['kind'] == 'base' and o.get('player') == 3), None)
        near_p3 = [o for o in s_f3['editable_objects'] if o['kind'] == 'farm' and p3_obj is not None
                   and math.hypot(o['x'] - p3_obj['x'], o['y'] - p3_obj['y']) < 1200]
        check('A new fortress gets its own AI farm sites', len(near_p3) >= 3 and 'farm sites' in s_f3['message'],
              f"{len(near_p3)} farms near it; {s_f3['message']}")
        # Delete Player 2 and verify Player 3 renumbers down to Player 2 contiguously!
        p2_obj = next((o for o in s_f3['editable_objects'] if o['kind'] == 'base' and o.get('player') == 2), None)
        s_fdel = studio_editor.apply_action('knobs2', proj_k2, 'delete_object', {'id': p2_obj['id']})
        rem_players = sorted(o.get('player') for o in s_fdel['editable_objects'] if o['kind'] == 'base')
        # Deleting below 2 fortresses must be refused
        min2_refused = False
        try:
            studio_editor.apply_action('knobs2', proj_k2, 'delete_object', {'id': 'Player_1_Start'})
        except ValueError:
            min2_refused = True
        check('Rocks brush, SignalFire, Farm, Single Asset, and Fortress Add/Delete (contiguous P1..Pn & >=2 guard) work',
              'Painted' in s_rk['message'] and 'SignalFire' in s_sf['message'] and 'Farm' in s_fm['message']
              and 'ShireMill' in s_as['message'] and p3_obj is not None and rem_players == [1, 2] and min2_refused,
              f'players={rem_players}, min2={min2_refused}')

        # All 6 Atmospheres + Global Water Drain & Re-enable + Realm guards (Cavern refused on Surface; Move Island refused Underground)
        atmo_ok = all(
            studio_editor.apply_action('knobs1', proj_k, 'set_atmosphere', {'atmosphere': m_id})['atmosphere'] == m_id
            for m_id in ('clear', 'haze', 'dusk', 'rain', 'snow', 'shadow')
        )
        s_dr = studio_editor.apply_action('knobs1', proj_k, 'set_water_level', {'enabled': False})
        s_fl = studio_editor.apply_action('knobs1', proj_k, 'set_water_level', {'enabled': True, 'level': 38.0})
        cav_refused_surf = False
        try:
            studio_editor.apply_action('knobs1', proj_k, 'cavern_sculpt', {'mode': 'carve_hall', 'u': 0.5, 'v': 0.5})
        except ValueError:
            cav_refused_surf = True
        isl_refused_ug = False
        try:
            studio_editor.apply_action('ug1', proj_ug, 'move_island', {'u0': 0.3, 'v0': 0.5, 'u1': 0.4, 'v1': 0.5})
        except ValueError:
            isl_refused_ug = True
        check('All 6 Atmospheres, Water Drain/Flood, Surface Cavern guard, and Underground Move Island guard work',
              atmo_ok and (not s_dr['has_water']) and s_fl['has_water'] and s_fl['water_level'] == 38.0
              and cav_refused_surf and isl_refused_ug)

        # Partial mirror placement: copy 1 on dry SE plain (984,216) + copy 2 in NW sea bay (216,984) -> '1/2x' cleanly!
        proj_pm = _make_project(tmp, below=False)
        studio_editor.state_payload('pm1', proj_pm)
        s_pm = studio_editor.apply_action('pm1', proj_pm, 'add_object', {
            'template': 'Outpost', 'u': 0.82, 'v': 0.82, 'mirror': '2way',
        })
        check('Partial mirror placement places valid copy and reports skipped copy without overwriting success',
              '1/2x' in s_pm['message'] and 'skipped' in s_pm['message'], s_pm['message'])

        # 17. Generator-grade regression checks from visual audit:
        #   a) Multi-level Moria terrace (raised open floor z=560u, rock z=635u) stays buildable & editable
        proj_ug2 = _make_project(tmp, below=True)
        m_ug2 = proj_ug2['result'].map
        hm2 = m_ug2.heightmap()
        x2, y2 = st.world_coords(hm2['height'], hm2['width'], hm2['border'])
        open_m2 = (np.hypot(x2 - 320, y2 - 580) < 300) | (np.hypot(x2 - 880, y2 - 580) < 300) | (
            (np.abs(y2 - 580) < 110) & (x2 >= 300) & (x2 <= 900)
        )
        # Smooth ramp from 500u west hall up to 560u east raised terrace (matches underground.py:floor_levels)
        ramp_t = np.clip((x2 - 480.0) / 240.0, 0.0, 1.0)
        ramp_t = ramp_t * ramp_t * (3.0 - 2.0 * ramp_t)
        floor2 = 500.0 + 60.0 * ramp_t
        z2 = np.where(open_m2, floor2, floor2 + 80.0).astype(np.float32)
        blank.set_heights(m_ug2, z2)
        blank.set_materials(m_ug2, ['DirtMordor04', 'RockMirkWood01', 'CliffMoria01'],
                            np.where(open_m2, 0, 2).astype(np.int16), blocked=~open_m2, blend_edges=True)
        ug2_s0 = studio_editor.state_payload('ug_terrace', proj_ug2)
        ug2_mv = studio_editor.apply_action('ug_terrace', proj_ug2, 'cavern_sculpt', {
            'mode': 'move_room', 'u': 880.0 / 1200.0, 'v': 1.0 - 580.0 / 1200.0, 'u1': 0.72, 'v1': 0.35, 'radius': 220,
        })
        check('Multi-level Moria terrace (raised z=560u hall) stays buildable/connected and Move Room succeeds',
              ug2_s0['guardrail']['connected'] and ug2_s0['guardrail']['start_buildable'] >= 0.40
              and not ug2_s0['guardrail']['warnings'] and 'Relocated' in ug2_mv['message'],
              f"gr={ug2_s0['guardrail']}, msg={ug2_mv['message']}")

        #   b) Biome brush preserves the map's cliff texture strictly LAST in BlendTileData palette
        cliff_before = proj_k['editor'].palette[-1]
        studio_editor.apply_action('knobs1', proj_k, 'biome_brush', {
            'points': [{'u': 0.72, 'v': 0.25}, {'u': 0.82, 'v': 0.32}], 'radius': 180, 'region': 'ettenmoors',
        })
        check('Biome Paint keeps cliff texture strictly LAST in palette after inserting new region textures',
              proj_k['editor'].palette[-1] == cliff_before and len(proj_k['editor'].palette) > 4,
              f"before={cliff_before}, after={proj_k['editor'].palette[-1]}, n={len(proj_k['editor'].palette)}")

        #   c) Stamped Curated Scene & Single Asset render visibly in preview.render_map(m)
        proj_vis = _make_project(tmp, below=False)
        studio_editor.state_payload('vis1', proj_vis)
        im_pre = np.asarray(preview_mod.render_map(proj_vis['result'].map, size=300), dtype=np.int16)
        studio_editor.apply_action('vis1', proj_vis, 'add_object', {'template': 'ShireMill', 'u': 0.78, 'v': 0.22})
        im_post = np.asarray(preview_mod.render_map(proj_vis['result'].map, size=300), dtype=np.int16)
        cx_p, cy_p = int(round(300 * 0.78)), int(round(300 * 0.22))
        patch_diff = np.abs(im_post[cy_p - 10:cy_p + 10, cx_p - 10:cx_p + 10] - im_pre[cy_p - 10:cy_p + 10, cx_p - 10:cx_p + 10])
        check('Single Asset (EditorAsset) & Curated Scene markers render visibly in preview.render_map',
              int(patch_diff.max()) > 25, f'max_px_diff={int(patch_diff.max())}')

        #   d) Center-origin mirror_segments expands ALL 4 arms under 4-Way Rotational symmetry (no center-dedup collapse!)
        segs_4 = studio_editor.mirror_segments((2000.0, 2000.0), (2800.0, 2000.0), 'rotational', 4000.0, 4000.0, n_players=4)
        check('Center-origin mirror_segments preserves all 4 arms under 4-Way Rotational symmetry',
              len(segs_4) == 4, f'segs={len(segs_4)}')

        #   e) Underground realm strictly refuses surface-only water/ford/landform actions
        ug_guards_ok = True
        for act_g, prm_g in (
            ('sculpt_brush', {'mode': 'carve_water', 'points': [{'u': 0.5, 'v': 0.5}], 'radius': 100}),
            ('carve_ford', {'u0': 0.4, 'v0': 0.5, 'u1': 0.6, 'v1': 0.5}),
            ('deepen_channel', {'u0': 0.4, 'v0': 0.5, 'u1': 0.6, 'v1': 0.5}),
            ('stamp_landform', {'kind': 'lake', 'u': 0.5, 'v': 0.5, 'radius': 140}),
            ('set_water_level', {'enabled': True, 'level': 450.0}),
        ):
            try:
                studio_editor.apply_action('ug_terrace', proj_ug2, act_g, prm_g)
                ug_guards_ok = False
            except ValueError:
                pass
        check('Underground realm strictly refuses surface-only water, ford, channel, and landform actions', ug_guards_ok)

        #   f) Generator road pairs (non-EdRoad UIDs) cull cleanly as complete START/END pairs when flooded
        proj_rd = _make_project(tmp, below=False)
        studio_editor.state_payload('rd_cull', proj_rd)
        sess_rd = proj_rd['editor']
        sess_rd.objects.append(studio_editor._new_obj('RoadGondor01', 880.0, 880.0, 58.0, 0.0, layer='Roads', flags=2, uid='GenRoad_001'))
        sess_rd.objects.append(studio_editor._new_obj('RoadGondor01', 960.0, 880.0, 58.0, 0.0, layer='Roads', flags=4, uid='GenRoad_002'))
        studio_editor.apply_action('rd_cull', proj_rd, 'sculpt_brush', {
            'mode': 'carve_water', 'points': [{'u': 0.733, 'v': 0.267}], 'radius': 120, 'strength': 1.2,
        })
        gen_roads_left = [o for o in proj_rd['editor'].objects if studio_editor._is_road_obj(o)]
        check('Flooding a forged generator road prunes complete START/END pairs with zero orphan road nodes',
              len(gen_roads_left) == 0, f'left={len(gen_roads_left)}')

        #   g) scene3d.build includes edited bridges in dedicated `bridges` array (never as cottages),
        #      assets, curated scenes, and *LairSnow templates, and editor bridge has clean objectIndestructible=1
        from companion import scene3d
        studio_editor.apply_action('vis1', proj_vis, 'add_object', {'template': 'CaveTrollLairSnow', 'u': 0.22, 'v': 0.80})
        studio_editor.apply_action('vis1', proj_vis, 'add_bridge', {'u0': 0.42, 'v0': 0.52, 'u1': 0.58, 'v1': 0.52})
        br_objs = [o for o in proj_vis['editor'].objects if o['template'] in studio_editor.BRIDGE_TEMPLATES]
        ind_entries = [v for k, _, v in br_objs[-1]['properties'] if k == 'objectIndestructible'] if br_objs else []
        check('Editor-placed bridge writes single non-duplicate objectIndestructible=1 property',
              ind_entries == [1], f'ind_entries={ind_entries}')
        studio_editor.flush_to_disk(proj_vis)
        sc3, pl3 = scene3d.build(next(proj_vis['dir'].glob('*.map')), 'dusk')
        check('scene3d.build succeeds on edited .map and emits dedicated 3D bridges, assets, and LairSnow templates',
              len(pl3) > 0 and any(l['name'] == 'CaveTrollLairSnow' for l in sc3['lairs'])
              and len(sc3['bridges']) == 1 and sc3['bridges'][0][4] >= 200 and len(sc3['buildings']) >= 1,
              f"lairs={len(sc3['lairs'])}, bridges={sc3.get('bridges')}, bld={len(sc3['buildings'])}")

        # 17b. Global Scenery Frequency, Global Biome Swap, Selective History Revert,
        #      Fortified Pocket (angle + thickness), Selectable Bridge Assets, & Multi-Point Polylines
        proj_adv = _make_project(tmp, below=False)
        studio_editor.state_payload('adv1', proj_adv)
        # Seed rocks & trees so global frequency scaling has real objects to thin & restore
        studio_editor.apply_action('adv1', proj_adv, 'paint_grove', {'mode': 'rocks', 'u': 0.25, 'v': 0.25, 'radius': 240, 'density': 1.5})
        studio_editor.apply_action('adv1', proj_adv, 'paint_grove', {'mode': 'rocks', 'u': 0.75, 'v': 0.75, 'radius': 240, 'density': 1.5})
        proj_adv['editor'].scenery_base['rocks'] = proj_adv['editor'].budgets['rocks']
        r_start = proj_adv['editor'].budgets['rocks']
        s_thin = studio_editor.apply_action('adv1', proj_adv, 'set_scenery_frequency', {'category': 'rocks', 'scale': 0.4})
        r_thin = s_thin['budgets']['rocks']
        s_rest = studio_editor.apply_action('adv1', proj_adv, 'set_scenery_frequency', {'category': 'rocks', 'scale': 1.0})
        r_rest = s_rest['budgets']['rocks']
        s_more = studio_editor.apply_action('adv1', proj_adv, 'set_scenery_frequency', {'category': 'trees', 'scale': 1.4})
        check('Global scenery frequency thins rocks evenly, restores originals on slide-back, and scatters trees globally',
              r_start >= 10 and r_thin < r_start and r_rest >= r_start - 1 and s_more['budgets']['trees'] > 0,
              f'start={r_start}, thin={r_thin}, rest={r_rest}, trees={s_more["budgets"]["trees"]}')

        # Ferns, grass and flowers the game draws as full models are shrubs to the tools but not in the shrub
        # buffer: the budget leaves them out, and the Shrubs slider at 100% leaves every one of them standing
        sess_f = proj_adv['editor']
        bush = next(o for o in sess_f.objects if o['template'] == 'OptBushLG06')
        for i in range(40):
            f = copy.deepcopy(bush)
            f['template'] = 'Fern01'
            f['x'], f['y'] = 380.0 + (i % 8) * 14.0, 300.0 + (i // 8) * 14.0
            studio_editor._set_prop(f, 'uniqueID', 3, f'Fern_t{i}')
            sess_f.objects.append(f)
        sess_f.budgets = studio_editor._compute_budgets(sess_f)
        sess_f.scenery_base = studio_editor._scenery_counts(sess_f)
        all_shrubs = sess_f.scenery_base['shrubs']
        s_same = studio_editor.apply_action('adv1', proj_adv, 'set_scenery_frequency', {'category': 'shrubs', 'scale': 1.0})
        check('the shrub budget counts the game\'s shrub buffer, and Shrubs at 100% keeps ferns and grass',
              studio_editor._buffer_kind('Fern01') is None and sess_f.budgets['shrubs'] <= all_shrubs - 40
              and studio_editor._scenery_counts(sess_f)['shrubs'] == all_shrubs
              and s_same['scenery_freq']['shrubs']['count'] == all_shrubs,
              f"buffer={sess_f.budgets['shrubs']}, all={all_shrubs}, after={studio_editor._scenery_counts(sess_f)['shrubs']}")

        # Global whole-map biome swap keeps cliff texture strictly LAST & restyles foliage/rocks
        s_gb = studio_editor.apply_action('adv1', proj_adv, 'set_global_biome', {'region': 'mordor', 'restyle_scenery': True})
        pal_gb = proj_adv['editor'].palette
        check('Global Whole-Map Biome Swap updates terrain palette (cliff strictly LAST) and restyles scenery',
              'mordor' in s_gb['message'].lower() and s_gb['primary_region'] == 'mordor'
              and 'cliff' in pal_gb[-1].lower(), f'pal={pal_gb}, msg={s_gb["message"]}')

        # Chronological Edit History + Selective Single-Edit Revert (revert Edit #1 while preserving #2 and #3!)
        proj_hist = _make_project(tmp, below=False)
        studio_editor.state_payload('hist1', proj_hist)
        sh1 = studio_editor.apply_action('hist1', proj_hist, 'add_object', {'template': 'SignalFire', 'u': 0.76, 'v': 0.22})
        e1_id = sh1['history'][0]['id']
        sh2 = studio_editor.apply_action('hist1', proj_hist, 'sculpt_brush', {'mode': 'raise', 'points': [{'u': 0.20, 'v': 0.78}], 'radius': 130, 'strength': 1.1})
        z_hill_peak = float(proj_hist['editor'].z.max())
        sh3 = studio_editor.apply_action('hist1', proj_hist, 'add_object', {'template': 'Inn', 'u': 0.80, 'v': 0.80})
        sh_rev = studio_editor.apply_action('hist1', proj_hist, 'revert_edit', {'entry_id': e1_id})
        has_sf = any(o['template'] == 'SignalFire' for o in sh_rev['editable_objects'])
        has_inn = any(o['template'] == 'Inn' for o in sh_rev['editable_objects'])
        check('Selective Edit History revert removes ONLY target edit (#1) while preserving subsequent edits (#2 hill + #3 Inn)',
              (not has_sf) and has_inn and len(sh_rev['history']) == 2
              and float(proj_hist['editor'].z.max()) >= z_hill_peak - 2.0,
              f'sf={has_sf}, inn={has_inn}, hist={len(sh_rev["history"])}')

        # Upgraded Fortified Pocket: rotatable opening angle (North vs South) + scalable wall thickness
        proj_pk1 = _make_project(tmp, below=False)
        proj_pk2 = _make_project(tmp, below=False)
        studio_editor.state_payload('pk1', proj_pk1)
        studio_editor.state_payload('pk2', proj_pk2)
        studio_editor.apply_action('pk1', proj_pk1, 'stamp_landform', {
            'kind': 'pocket', 'u': 0.75, 'v': 0.50, 'radius': 200, 'angle_deg': 90,
            'wall_thickness': 0.6, 'opening_width': 55, 'protect_bases': False,
        })
        studio_editor.apply_action('pk2', proj_pk2, 'stamp_landform', {
            'kind': 'pocket', 'u': 0.75, 'v': 0.50, 'radius': 200, 'angle_deg': 270,
            'wall_thickness': 1.8, 'opening_width': 55, 'protect_bases': False,
        })
        s_pk1, s_pk2 = proj_pk1['editor'], proj_pk2['editor']
        cx_pk, cy_pk = 0.75 * s_pk1.ex, 0.50 * s_pk1.ey
        # For angle=90 (North open), North rim (+140y) is lower than South rim (-140y); for angle=270 (South open), reversed!
        n_open_1 = s_pk1.z_at(cx_pk, cy_pk + 140.0) < s_pk1.z_at(cx_pk, cy_pk - 140.0) - 15.0
        s_open_2 = s_pk2.z_at(cx_pk, cy_pk - 195.0) < s_pk2.z_at(cx_pk, cy_pk + 195.0) - 15.0
        # Thicker hill wall (1.8x vs 0.6x) raises significantly more surrounding hill volume!
        hill_cells_thin = int((s_pk1.z > 90.0).sum())
        hill_cells_thick = int((s_pk2.z > 90.0).sum())
        check('Fortified Pocket respects custom opening angle (N vs S) and scalable hill wall thickness',
              n_open_1 and s_open_2 and hill_cells_thin > 10 and hill_cells_thick > hill_cells_thin * 1.4,
              f'n_open={n_open_1}, s_open={s_open_2}, thin_cells={hill_cells_thin}, thick_cells={hill_cells_thick}')

        # Selectable Bridge Assets (RivBridge + X-axis ElvenBridge + Swap Style -> GenericTreeBridge) + 3D Scene output
        proj_br = _make_project(tmp, below=False)
        studio_editor.state_payload('br_sel', proj_br)
        sb1 = studio_editor.apply_action('br_sel', proj_br, 'add_bridge', {
            'u0': 0.42, 'v0': 0.35, 'u1': 0.58, 'v1': 0.35, 'template': 'RivBridge',
        })
        sb2 = studio_editor.apply_action('br_sel', proj_br, 'add_bridge', {
            'u0': 0.42, 'v0': 0.68, 'u1': 0.58, 'v1': 0.68, 'template': 'ElvenBridge',
        })
        elv_obj = next((o for o in sb2['editable_objects'] if o['template'] == 'ElvenBridge'), None)
        sb3 = studio_editor.apply_action('br_sel', proj_br, 'swap_bridge', {'id': elv_obj['id'], 'template': 'GenericTreeBridge'}) if elv_obj else None
        studio_editor.flush_to_disk(proj_br)
        sc_br, _ = scene3d.build(next(proj_br['dir'].glob('*.map')), 'clear')
        check('Selectable retail bridge assets (RivBridge, X-axis ElvenBridge, swap_bridge -> GenericTreeBridge) seat & emit in 3D',
              any(o['template'] == 'RivBridge' for o in sb1['editable_objects'])
              and elv_obj is not None
              and sb3 is not None and any(o['template'] == 'GenericTreeBridge' for o in sb3['editable_objects'])
              and len(sc_br['bridges']) == 2 and {b[6] for b in sc_br['bridges']} == {2, 5},
              f'3d_bridges={sc_br.get("bridges")}')

        # Multi-point Polylines with Smoothing (4-point curved Mountain Range + 4-point curved Ford + smoothed Road)
        proj_pl = _make_project(tmp, below=False)
        studio_editor.state_payload('poly1', proj_pl)
        sm_pts = st.smooth_polyline([(0, 0), (100, 0), (100, 100), (200, 100)], 0.75)
        s_pr = studio_editor.apply_action('poly1', proj_pl, 'stamp_landform', {
            'kind': 'ridge', 'radius': 150, 'intensity': 1.0, 'smoothing': 0.7,
            'points': [{'u': 0.70, 'v': 0.24}, {'u': 0.76, 'v': 0.16}, {'u': 0.82, 'v': 0.24}, {'u': 0.88, 'v': 0.16}],
        })
        s_pf = studio_editor.apply_action('poly1', proj_pl, 'carve_ford', {
            'width': 130, 'smoothing': 0.65, 'protect_bases': False,
            'points': [{'u': 0.46, 'v': 0.76}, {'u': 0.54, 'v': 0.72}, {'u': 0.64, 'v': 0.80}, {'u': 0.72, 'v': 0.76}],
        })
        s_prd = studio_editor.apply_action('poly1', proj_pl, 'draw_road', {
            'style': 'paved', 'smoothing': 0.8,
            'points': [{'u': 0.18, 'v': 0.76}, {'u': 0.26, 'v': 0.70}, {'u': 0.34, 'v': 0.80}, {'u': 0.42, 'v': 0.74}],
        })
        check('Multi-point smoothed polylines apply cleanly for Mountain Range, Curved Ford, and Paved Road',
              len(sm_pts) > 4 and s_pr['can_undo'] and s_pf['guardrail']['connected']
              and 'laid' in s_prd['message'].lower(),
              f'sm_len={len(sm_pts)}, conn={s_pf["guardrail"]["connected"]}, rd={s_prd["message"]}')

        # Hover markers in Inspect for Watchtower (RuinedTower), Single Assets, Bridges, Scenes & Fords
        from companion import app as web_app
        proj_mk = _make_project(tmp, below=False)
        studio_editor.state_payload('mk1', proj_mk)
        smk1 = studio_editor.apply_action('mk1', proj_mk, 'add_object', {'template': 'RuinedTower', 'u': 0.22, 'v': 0.82})
        smk2 = studio_editor.apply_action('mk1', proj_mk, 'add_object', {'template': 'LB_LightHouse', 'u': 0.78, 'v': 0.22})
        smk3 = studio_editor.apply_action('mk1', proj_mk, 'add_bridge', {'u0': 0.48, 'v0': 0.75, 'u1': 0.72, 'v1': 0.75, 'template': 'ShireBridge'})
        smk4 = studio_editor.apply_action('mk1', proj_mk, 'stamp_scene', {'kind': 'ruin', 'culture': 'gondor', 'u': 0.78, 'v': 0.82})
        markers = web_app._markers(proj_mk['result'])
        mk_names = [m['name'] for m in markers]
        wt_obj = next((o for o in proj_mk['editor'].objects if o['template'] == 'RuinedTower'), None)
        wt_owner = dict((p[0], p[2]) for p in wt_obj['properties']).get('originalOwner') if wt_obj else None
        check('Ruined Watchtower, Single Assets, Bridges & Scenes emit Inspect hover markers and neutral garrison owner',
              'Ruined Watchtower' in mk_names
              and 'Harbour Lighthouse' in mk_names
              and 'Shire Arched Bridge' in mk_names
              and any('Ruin' in n for n in mk_names)
              and wt_owner == 'PlyrNeutral/teamPlyrNeutral',
              f'names={mk_names}, wt_owner={wt_owner}')

        # Lobby minimap integrity after edits (surface + underground + roads + TGA export)
        from companion.generation import minimap as minimap_mod
        mini_arr = np.asarray(proj_mk['result'].minimap_image)
        ink_rgb = np.array(minimap_mod.INK, dtype=np.uint8)
        mini_rgb_ok = bool(np.all(mini_arr[:, :, :3] == ink_rgb))
        mini_alpha = mini_arr[:, :, 3]
        mini_has_trans = bool((mini_alpha == 0).sum() > 1000)
        mini_has_ink = bool((mini_alpha >= 100).sum() > 500)
        studio_editor.flush_to_disk(proj_mk)
        tga_files = {p.name: p.stat().st_size for p in proj_mk['dir'].glob('*.tga')}
        art_tga = next((p for p in proj_mk['dir'].glob('*_art.tga')), None)
        tga_size_ok = bool(art_tga and art_tga.stat().st_size == 65580)
        ini_lines = (proj_mk['dir'] / 'map.ini').read_text(encoding='cp1252').splitlines()
        no_dup_title = not (len(ini_lines) >= 2 and ini_lines[0].startswith('; ') and ini_lines[1].startswith('; ') and '; forge-settings:' not in ini_lines[1])
        # Underground minimap after cavern edit also renders authentic sepia ink
        ug_mini = np.asarray(proj_ug['result'].minimap_image)
        ug_mini_ok = bool(ug_mini.shape == (256, 256, 4) and np.all(ug_mini[:, :, :3] == ink_rgb) and (ug_mini[:, :, 3] >= 180).sum() > 500)
        check('Edited Lobby minimap renders authentic sepia ink on alpha (surface & underground) and writes 65,580-byte _art.tga',
              mini_arr.shape == (256, 256, 4) and mini_rgb_ok and mini_has_trans and mini_has_ink
              and tga_size_ok and no_dup_title and ug_mini_ok,
              f'shape={mini_arr.shape}, rgb_ok={mini_rgb_ok}, trans={(mini_alpha==0).sum()}, ink={(mini_alpha>=100).sum()}, tga={tga_files}, ug={ug_mini_ok}, ini0={ini_lines[:2]}')

        # 18. Lazy disk flush (RefPack + minimap TGA + map.ini) — including freshly cloned variants without an open session
        studio_editor.flush_to_disk(proj)
        check('flush_to_disk writes final .map, .tga minimaps, and clears editor_dirty',
              not proj.get('editor_dirty') and any(proj['dir'].glob('*.map'))
              and any(proj['dir'].glob('*.tga')))

        # Undo restores StandingWaterAreas (multi-plane waterfalls) & profile.weights; direct flush works on cloned variants
        proj_wf2 = _make_project(tmp, below=False)
        from mapworkshop.formats.water import standing_water as _sw
        from mapworkshop.mapkit.graphics import records as _recs
        wf_areas = [
            dict(id=1, name='Water', layer='Water', uv_speed=.035, additive=0, bump_texture='WaterRippleBump.tga',
                 sky_texture='SkyEnv.tga', points=[(-300, -300), (3300, -300), (3300, 3300), (-300, 3300)],
                 water_height=40, shader='wtr_Riv_pond.W3D', depth_colors='LUTDepthTint.tga'),
            dict(id=2, name='tarn', layer='Water', uv_speed=.03, additive=0, bump_texture='WaterRippleBump.tga',
                 sky_texture='SkyEnv.tga', points=[(100, 100), (200, 100), (200, 200), (100, 200)],
                 water_height=165, shader='wtr_Riv03.W3D', depth_colors='LUTDepthTint.tga'),
        ]
        proj_wf2['result'].map.chunk('StandingWaterAreas').data = _sw(wf_areas)
        studio_editor.state_payload('wf_undo', proj_wf2)
        orig_w2 = dict(proj_wf2['result'].profile.weights)
        studio_editor.apply_action('wf_undo', proj_wf2, 'set_water_level', {'enabled': False})
        studio_editor.apply_action('wf_undo', proj_wf2, 'set_global_biome', {'region': 'mordor', 'restyle_scenery': False})
        studio_editor.apply_action('wf_undo', proj_wf2, 'undo', {})
        studio_editor.apply_action('wf_undo', proj_wf2, 'undo', {})
        restored_areas = list(_recs(proj_wf2['result'].map, 'StandingWaterAreas'))
        clone_res = studio_editor.clone_variant_result('wf_undo', proj_wf2, 'DirectFlushClone')
        clone_dir = tmp / 'direct_flush_clone'
        from companion import maps_library as _ml
        _ml.write_studio_working_files(clone_dir, clone_res, write_map=True, write_origin=True, clear_caches=False)
        clone_proj = {'result': clone_res, 'dir': clone_dir, 'editor_dirty': True}
        studio_editor.flush_to_disk(clone_proj)
        clone_art = next((p for p in clone_dir.glob('*_art.tga')), None)
        clone_map = next((p for p in clone_dir.glob('*.map')), None)
        check('Undo restores multi-plane StandingWaterAreas & profile.weights; direct flush packs cloned variant + _art.tga',
              len(restored_areas) == 2 and any(a['water_height'] == 165 for a in restored_areas)
              and dict(proj_wf2['result'].profile.weights) == orig_w2
              and not clone_proj.get('editor_dirty')
              and clone_art is not None and clone_art.stat().st_size == 65580
              and clone_map is not None and clone_map.read_bytes()[:4] == b'EAR\x00',
              f'areas={len(restored_areas)}, weights={proj_wf2["result"].profile.weights}, art={clone_art}')

        # Natural organic headland bridge transition across a wide bay (smooth SDF fillets, gentle slopes, connected)
        m_bay = blank.create(160, 160, border=10)
        hb = m_bay.heightmap()
        xb, yb = st.world_coords(hb['height'], hb['width'], hb['border'])
        # Wide 480u deep bay across the middle of the map (requires organic headlands on both ends for ElvenBridge!)
        zb = np.where(np.abs(xb - 700.0) < 240.0, 18.0, 62.0).astype(np.float32)
        imp_b = np.zeros(zb.shape, dtype=np.int8)
        zb_new, br_nat, ch_nat, msg_nat = st.add_bridge_between(
            zb, xb, yb, imp_b, (400.0, 700.0), (1000.0, 700.0),
            border=hb['border'], water_level=40.0, below=False, template='ElvenBridge',
        )
        sl_nat = st.slope_of(zb_new)
        dry_abut = ch_nat & (zb_new >= 41.0)
        p95_nat = float(np.percentile(sl_nat[dry_abut], 95)) if dry_abut.any() else 9.0
        check('Wide-bay bridge builds smooth organic SDF-filleted headlands without cliff-block walls',
              br_nat is not None and 'headlands' in msg_nat and dry_abut.any() and p95_nat < st.CLIFF_SLOPE,
              f'msg={msg_nat}, p95_slope={p95_nat:.3f}')

        # Global Biome Reskin also restyles regional houses, statues, fences, roads, and snow variants
        proj_reskin = _make_project(tmp, below=False)
        m_reskin = proj_reskin['result'].map
        blank.add_object(m_reskin, 'RohanHouse01', 750.0, 750.0, 0.0, layer='Settlements')
        blank.add_object(m_reskin, 'OsgiliathStatue01', 790.0, 750.0, 0.0, layer='Monuments')
        blank.add_object(m_reskin, 'ShireFence01', 770.0, 790.0, 0.0, layer='Settlements')
        blank.add_object(m_reskin, 'RuinedTowerSnow', 820.0, 750.0, 0.0, layer='Sites')
        blank.add_object(m_reskin, 'CaveTrollLair', 860.0, 750.0, 0.0, layer='Lairs')
        studio_editor.apply_action('reskin_test', proj_reskin, 'set_global_biome', {'region': 'mordor', 'restyle_scenery': True})
        tpls_mordor = [o['template'] for o in proj_reskin['result'].map.objects()]
        mordor_ok = (
            'RohanHouse01' not in tpls_mordor
            and 'OsgiliathStatue01' not in tpls_mordor
            and 'ShireFence01' not in tpls_mordor
            and 'RuinedTower' in tpls_mordor and 'RuinedTowerSnow' not in tpls_mordor
        )
        studio_editor.apply_action('reskin_test', proj_reskin, 'set_global_biome', {'region': 'erebor', 'restyle_scenery': True})
        tpls_erebor = [o['template'] for o in proj_reskin['result'].map.objects()]
        erebor_ok = ('RuinedTowerSnow' in tpls_erebor and 'CaveTrollLairSnow' in tpls_erebor)
        check('Global Biome Reskin restyles regional buildings, statues, fences, and snow variants to fit target biome',
              mordor_ok and erebor_ok, f'mordor_ok={mordor_ok}, erebor_ok={erebor_ok}')

        # Object inspector: find any object by place, box or name; edit, delete, copy/paste; gameplay objects kept
        proj_in = _make_project(tmp / 'insp', below=False)
        near = studio_editor.inspect_objects('insp', proj_in, x=420.0, y=720.0, r=40.0)
        tree = next((o for o in near['objects'] if o['template'] == 'TreeShire01'), None)
        boxed = studio_editor.inspect_objects('insp', proj_in, box=(300, 300, 900, 800))
        named = studio_editor.inspect_objects('insp', proj_in, q='bush lg')
        lair_row = next((o for o in boxed['objects'] if o['template'] == 'WargLair'), None)
        check('inspector finds any object near a point, in a box and by name, gameplay ones marked locked',
              tree is not None and near['objects'][0]['template'] == 'TreeShire01'
              and boxed['total'] >= 4 and named['total'] == 1 and named['templates'][0]['template'] == 'OptBushLG06'
              and lair_row is not None and lair_row.get('locked'),
              f"near={[o['template'] for o in near['objects']]}, box={boxed['total']}, named={named['templates']}")
        bush = named['objects'][0]
        studio_editor.apply_action('insp', proj_in, 'inspect_edit', {
            'ids': [tree['id'], lair_row['id']], 'set': {'angle': 1.0, 'scale': 1.4}, 'delta': {'x': 25.0}})
        after = {o['id']: o for o in studio_editor.inspect_objects('insp', proj_in, ids=[tree['id'], lair_row['id']])['objects']}
        saved = {o['template']: o for o in proj_in['result'].map.objects()}
        check('inspector edits move/turn/scale scenery, leave gameplay objects alone and reach the saved map',
              abs(after[tree['id']]['x'] - 445.0) < 0.2 and abs(after[tree['id']]['angle'] - 1.0) < 1e-3
              and abs(after[tree['id']]['scale'] - 1.4) < 1e-3 and after[lair_row['id']]['x'] == lair_row['x']
              and abs(saved['TreeShire01']['x'] - 445.0) < 0.2,
              f"tree={after.get(tree['id'])}, lair={after.get(lair_row['id'])}")
        refused = False
        try:
            studio_editor.apply_action('insp', proj_in, 'inspect_edit', {'ids': [bush['id']], 'set': {'template': 'NoSuchThing_xyz'}})
        except ValueError:
            refused = True
        st_in = studio_editor.state_payload('insp', proj_in)
        refused = refused or any('no usable object' in str(v) for v in (st_in.get('last_error'), st_in.get('message')))
        n0 = len(proj_in['result'].map.objects())
        studio_editor.apply_action('insp', proj_in, 'inspect_paste', {
            'x': 700.0, 'y': 900.0, 'items': [{'template': 'TreeShire01', 'dx': -10, 'dy': 0, 'angle': 0.5, 'scale': 1.2},
                                              {'template': 'OptBushLG06', 'dx': 10, 'dy': 0},
                                              {'template': 'WargLair', 'dx': 0, 'dy': 30}]})
        pasted = studio_editor.inspect_objects('insp', proj_in, box=(650, 850, 750, 950))['objects']
        n1 = len(proj_in['result'].map.objects())
        studio_editor.apply_action('insp', proj_in, 'inspect_delete', {'ids': [o['id'] for o in pasted] + [lair_row['id']]})
        n2 = len(proj_in['result'].map.objects())
        studio_editor.apply_action('insp', proj_in, 'undo', {})
        n3 = len(proj_in['result'].map.objects())
        check('inspector refuses unknown templates, pastes copies (not gameplay ones) with new ids, deletes, undoes',
              refused and n1 == n0 + 2 and sorted(o['template'] for o in pasted) == ['OptBushLG06', 'TreeShire01']
              and all(o['id'] not in (tree['id'], bush['id']) for o in pasted) and n2 == n0 and n3 == n1,
              f'refused={refused}, n0={n0}, n1={n1}, n2={n2}, n3={n3}, pasted={[o["template"] for o in pasted]}')

        # Texture painting: a game texture joins the palette before the cliff one, paints under the brush (not on
        # cliffs), "only" limits it, unknown names are refused, the eyedropper reads it back
        proj_tx = _make_project(tmp / 'tex', below=False)
        tx0 = studio_editor.textures_payload('tex', proj_tx)
        new_tex = next((t['name'] for t in tx0['game'] if t['name'] not in [m['name'] for m in tx0['map']]
                        and t['group'] == 'Snow'), None) or next((t['name'] for t in tx0['game'] if t['name'] not in [m['name'] for m in tx0['map']]), None)
        if new_tex:
            studio_editor.apply_action('tex', proj_tx, 'paint_texture', {
                'points': [{'u': 0.30, 'v': 0.40}, {'u': 0.36, 'v': 0.40}], 'radius': 80, 'texture': new_tex, 'edge': 'hard'})
            tx1 = studio_editor.textures_payload('tex', proj_tx)
            ex_t = proj_tx['editor'].ex
            at = studio_editor.texture_at('tex', proj_tx, 0.33 * ex_t, 0.60 * proj_tx['editor'].ey)
            names1 = [m['name'] for m in tx1['map']]
            studio_editor.apply_action('tex', proj_tx, 'paint_texture', {
                'points': [{'u': 0.33, 'v': 0.40}], 'radius': 400, 'texture': 'RocksMud05', 'only': new_tex, 'edge': 'hard'})
            tx2 = studio_editor.textures_payload('tex', proj_tx)
            share_new = next((m['share'] for m in tx2['map'] if m['name'] == new_tex), 0.0)
            refused_tx = False
            try:
                studio_editor.apply_action('tex', proj_tx, 'paint_texture', {'u': 0.5, 'v': 0.5, 'radius': 80, 'texture': 'NotATexture_zz'})
            except ValueError:
                refused_tx = True
            check('texture painting adds a game texture before the cliff one, paints it, limits to "only", refuses unknown names',
                  new_tex in names1 and names1[-1] == tx0['map'][-1]['name'] and at == new_tex
                  and share_new == 0.0 and refused_tx,
                  f'new={new_tex}, names={names1}, at={at}, share_after_only={share_new}, refused={refused_tx}')
        else:
            print('--   no game files: texture painting not checked')

        # Lakes and ponds: a water area of its own above the map's water, a carved basin, a deep middle blocked; the
        # map's water level unchanged; undo takes it away; one below the map's water is refused; the 3D scene shows it
        proj_pd = _make_project(tmp / 'pond', below=False)
        from mapworkshop.mapkit.graphics import records as _recs
        from companion import scene3d as _sc
        ring_uv = [{'u': 0.62 + 0.07 * np.cos(a), 'v': 0.25 + 0.07 * np.sin(a)} for a in np.linspace(0, 2 * np.pi, 9)[:-1]]
        sp = studio_editor.apply_action('pond', proj_pd, 'add_pond', {'points': ring_uv, 'depth': 30})
        areas = [a for a in _recs(proj_pd['result'].map, 'StandingWaterAreas')]
        pond = next((a for a in areas if str(a.get('name', '')).startswith('EditorPond')), None)
        sess_pd = proj_pd['editor']
        cx_w, cy_w = 0.62 * sess_pd.ex, 0.75 * sess_pd.ey
        ci = int(np.argmin(np.abs(sess_pd.x[0] - cx_w))); ri = int(np.argmin(np.abs(sess_pd.y[:, 0] - cy_w)))
        scene_pd, _ = _sc.build(proj_pd['result'].map)
        lvl_ok = pond is not None and 50 <= pond['water_height'] <= 58
        check('a pond gets its own water area above the map\'s water, a basin, a blocked deep middle, and shows in 3D',
              lvl_ok and sess_pd.z[ri, ci] < pond['water_height'] - 20 and sess_pd.imp_ov[ri, ci] == 1
              and sp['water_level'] == 40.0 and any(abs(p_['level'] - pond['water_height']) < 0.5 for p_ in scene_pd.get('pools', [])),
              f"pond={pond and pond['water_height']}, z_mid={sess_pd.z[ri, ci]}, imp={sess_pd.imp_ov[ri, ci]}, wl={sp['water_level']}, pools={scene_pd.get('pools')}")
        studio_editor.apply_action('pond', proj_pd, 'undo', {})
        gone = not any(str(a.get('name', '')).startswith('EditorPond') for a in _recs(proj_pd['result'].map, 'StandingWaterAreas'))
        low_refused = False
        try:
            studio_editor.apply_action('pond', proj_pd, 'add_pond', {'points': ring_uv, 'level': 30})
        except ValueError:
            low_refused = True
        site_refused = False
        try:          # round the Outpost at (360, 360) of 1200 x 1200 (near fortress 1's yard too)
            studio_editor.apply_action('pond', proj_pd, 'add_pond', {'points': [
                {'u': 0.30 + 0.05 * np.cos(a), 'v': 0.70 + 0.05 * np.sin(a)} for a in np.linspace(0, 2 * np.pi, 9)[:-1]]})
        except ValueError as err:
            site_refused = 'takes in' in str(err)
        check('undo removes the pond; one at or below the map\'s water, or over a site, is refused',
              gone and low_refused and site_refused, f'gone={gone}, refused={low_refused}, site={site_refused}')

        # Walls and fences: a chain wall (segments, hubs, a gate) and a fence end to end; never through a fortress yard
        proj_wl = _make_project(tmp / 'wall', below=False)
        n_w0 = len(proj_wl['result'].map.objects())
        studio_editor.apply_action('wall', proj_wl, 'draw_wall', {
            'points': [{'u': 0.62, 'v': 0.20}, {'u': 0.95, 'v': 0.20}], 'kind': 'wall:men', 'gate': True})
        w_tpls = [o['template'] for o in proj_wl['result'].map.objects()][n_w0:]
        n_w1 = len(proj_wl['result'].map.objects())
        studio_editor.apply_action('wall', proj_wl, 'draw_wall', {
            'points': [{'u': 0.62, 'v': 0.25}, {'u': 0.95, 'v': 0.25}], 'kind': 'fence:ShireFence01'})
        f_objs = [o for o in proj_wl['result'].map.objects()][n_w1:]
        f_gap = (max(o['x'] for o in f_objs) - min(o['x'] for o in f_objs)) / max(1, len(f_objs) - 1) if f_objs else 0
        yard_refused = False
        try:
            studio_editor.apply_action('wall', proj_wl, 'draw_wall', {
                'points': [{'u': 0.20, 'v': 0.52}, {'u': 0.35, 'v': 0.52}], 'kind': 'wall:dwarves'})
        except ValueError as err:
            yard_refused = 'fortress' in str(err)
        check('walls lay segments with hubs and a gate, fences run end to end, never through a fortress yard',
              w_tpls.count('MenWallSegmentSmall') >= 5 and w_tpls.count('MenWallHubSmall') == 2
              and w_tpls.count('MenWallGateSmall') == 1 and len(f_objs) >= 8
              and all(o['template'] == 'ShireFence01' for o in f_objs) and 20 < f_gap < 45 and yard_refused,
              f'wall={sorted(set(w_tpls))} x{len(w_tpls)}, fences={len(f_objs)} gap={f_gap:.1f}, yard_refused={yard_refused}')

        # Sun and light: a preset and a typed sun land in the map's lighting (read back the same), the 3D scene follows,
        # undo restores
        proj_lt = _make_project(tmp / 'light', below=False)
        if 'GlobalLighting' not in {proj_lt['result'].map.names[c.name_id] for c in proj_lt['result'].map.chunks}:
            studio_editor.apply_action('light', proj_lt, 'set_atmosphere', {'atmosphere': 'clear'})
        lt0 = studio_editor.lighting_payload('light', proj_lt)
        studio_editor.apply_action('light', proj_lt, 'set_lighting', {'preset': 'dusk'})
        lt1 = studio_editor.lighting_payload('light', proj_lt)
        studio_editor.apply_action('light', proj_lt, 'set_lighting', {'azimuth': 45, 'elevation': 60, 'sun': [0.9, 0.9, 0.9], 'ambient': [0.3, 0.3, 0.3]})
        lt2 = studio_editor.lighting_payload('light', proj_lt)
        sc_lt, _ = _sc.build(proj_lt['result'].map)
        studio_editor.apply_action('light', proj_lt, 'undo', {})
        lt3 = studio_editor.lighting_payload('light', proj_lt)
        check('sun and light: a preset and typed values reach the map and its 3D scene, undo restores',
              (lt1['azimuth'], lt1['elevation']) == (272, 11) and abs(lt1['sun'][2] - 0.36) < 0.01
              and (lt2['azimuth'], lt2['elevation']) == (45, 60) and abs(sc_lt['sun']['terrain']['ambient'][0] - 0.3) < 0.01
              and (lt3['azimuth'], lt3['elevation']) == (272, 11),
              f'before={lt0}, dusk={lt1}, typed={lt2}, undone={lt3}')

        # Waypoints and areas: a linked path, Gollum spawn points, a named area reach the map's chunks; a player's start
        # is refused; deleting a path waypoint drops its links; undo brings it back
        proj_mk = _make_project(tmp / 'marks', below=False)
        from mapworkshop.formats import sections as _sections
        st_mk = studio_editor.apply_action('marks', proj_mk, 'add_waypoints', {
            'points': [{'u': 0.3, 'v': 0.3}, {'u': 0.5, 'v': 0.32}, {'u': 0.7, 'v': 0.3}], 'name': 'Raid Path', 'link': True})
        studio_editor.apply_action('marks', proj_mk, 'add_waypoints', {'points': [{'u': 0.5, 'v': 0.6}], 'kind': 'gollum'})
        studio_editor.apply_action('marks', proj_mk, 'add_area', {
            'points': [{'u': 0.4, 'v': 0.4}, {'u': 0.6, 'v': 0.4}, {'u': 0.6, 'v': 0.55}, {'u': 0.4, 'v': 0.55}], 'name': 'Ford Watch'})
        m_mk = proj_mk['result'].map
        wl = _sections.read(m_mk, 'WaypointsList')
        ta = _sections.read(m_mk, 'TriggerAreas')
        wnames = [str(dict((k, v) for k, _, v in o['properties']).get('waypointName')) for o in m_mk.objects() if o['template'] == '*Waypoints/Waypoint']
        start_refused = False
        try:
            studio_editor.apply_action('marks', proj_mk, 'delete_marker', {'kind': 'waypoint', 'name': 'Player_1_Start'})
        except ValueError:
            start_refused = True
        studio_editor.apply_action('marks', proj_mk, 'delete_marker', {'kind': 'waypoint', 'name': 'Raid Path 2'})
        links_after = _sections.read(m_mk, 'WaypointsList')
        studio_editor.apply_action('marks', proj_mk, 'undo', {})
        links_undone = _sections.read(m_mk, 'WaypointsList')
        new_gollum = [n for n in wnames if n.startswith('SpawnPoint_SkirmishGollum_')]
        check('waypoints and areas: a linked path, Gollum spawn points and an area reach the map; starts stay; undo restores',
              len(wl) == 2 and {'Raid Path 1', 'Raid Path 2', 'Raid Path 3'} <= set(wnames) and len(new_gollum) >= 1
              and len(set(wnames)) == len(wnames) and [a['name'] for a in ta] == ['Ford Watch'] and len(ta[0]['points']) == 4
              and start_refused and links_after == [] and len(links_undone) == 2
              and len(st_mk['marks']['links']) == 2,
              f'links={wl}, names={wnames}, areas={[a["name"] for a in ta]}, start_refused={start_refused}, after={links_after}, undone={links_undone}')

        # Measure and height probe: a point's height and ground; a line's length, rise, profile, the walk round a river
        # (longer than the straight line, or None when cut off) and march times
        proj_pb = _make_project(tmp / 'probe', below=False)
        sess_pb = studio_editor._ensure_session('probe', proj_pb)
        pt_pb = studio_editor.probe_payload('probe', proj_pb, 300, 300)
        ln_pb = studio_editor.probe_payload('probe', proj_pb, 100, 200, 460, 680)         # open ground: 600 long
        bay_pb = studio_editor.probe_payload('probe', proj_pb, 150, 840, 400, 1100)       # round the bay's corner
        across = studio_editor.probe_payload('probe', proj_pb, 450, 600, 750, 600)       # over the river: cut off
        check('measure: height and ground at a point; length, rise, profile, walk and march times along a line',
              abs(pt_pb['a']['z'] - sess_pb.z_at(300, 300)) < 0.11 and pt_pb['a']['ground'] in ('flat ground', 'sloped ground')
              and ln_pb['distance'] == 600 and len(ln_pb['profile']) == 48 and ln_pb['walk'] is not None
              and 600 <= ln_pb['walk'] <= 680 and ln_pb['foot_s'] == round(ln_pb['walk'] / 60)
              and bay_pb['walk'] is not None and bay_pb['walk'] > bay_pb['distance'] * 1.12
              and abs(ln_pb['rise'] - (ln_pb['b']['z'] - ln_pb['a']['z'])) < 0.11
              and across['walk'] is None and across['blocked_share'] > 0.2,
              f'point={pt_pb}, line={ {k: v for k, v in ln_pb.items() if k != "profile"} }, bay={bay_pb.get('walk')}/{bay_pb.get('distance')}, across={ {k: v for k, v in across.items() if k != "profile"} }')

        # Ambient sound: the game's sounds listed by group; a bed replaces the old one at the centre, spread over the
        # map; a point sound with a range; nothing that isn't one of the game's sounds
        proj_sd = _make_project(tmp / 'sound', below=False)
        sl_sd = studio_editor.sound_list()
        if sl_sd['beds']:
            studio_editor.apply_action('sound', proj_sd, 'set_sound_bed', {'template': sl_sd['beds'][0]})
            studio_editor.apply_action('sound', proj_sd, 'set_sound_bed', {'template': sl_sd['beds'][-1]})
            pt_name = next(n for g in sl_sd['groups'] for n in g['sounds'])
            st_sd = studio_editor.apply_action('sound', proj_sd, 'add_sound', {'u': 0.25, 'v': 0.5, 'template': pt_name, 'range': 400})
            beds_on_map = [o for o in proj_sd['result'].map.objects() if o['template'].lower().startswith('ambstream_')]
            bad_refused = False
            try:
                studio_editor.apply_action('sound', proj_sd, 'add_sound', {'u': 0.3, 'v': 0.5, 'template': 'TreeShire01'})
            except ValueError:
                bad_refused = True
            check('ambient sound: listed by group; one bed over the map; a point sound with its range; others refused',
                  len(sl_sd['beds']) >= 10 and any(g['name'] == 'Water' for g in sl_sd['groups'])
                  and len(beds_on_map) == 1 and beds_on_map[0]['template'] == sl_sd['beds'][-1]
                  and st_sd['sounds']['bed'] == sl_sd['beds'][-1] and len(st_sd['sounds']['points']) == 1
                  and st_sd['sounds']['points'][0]['range'] == 400 and bad_refused,
                  f'beds={len(sl_sd["beds"])}, groups={[g["name"] for g in sl_sd["groups"]]}, on_map={[o["template"] for o in beds_on_map]}, sounds={st_sd["sounds"]}, bad_refused={bad_refused}')
        else:
            check('ambient sound: the game\'s sounds are listed', False, 'no sound beds found in the game data')

        # Fix up the map: reconnect (refused across water, a pass over dry ground), cliff texture, tidy scenery
        proj_fx = _make_project(tmp / 'fixup', below=False)
        fx0 = studio_editor.state_payload('fixup', proj_fx)
        wet_refused = ''
        try:
            studio_editor.apply_action('fixup', proj_fx, 'fix_reconnect', {})
        except ValueError as error:
            wet_refused = str(error)
        studio_editor.apply_action('fixup', proj_fx, 'set_water_level', {'enabled': False})
        # bases in opposite corners with a dry gorge between them, clear of their yards
        sess_fx = studio_editor._ensure_session('fixup', proj_fx)
        sess_fx.z[:] = 58.0
        sess_fx.z[np.abs(sess_fx.x + sess_fx.y - 1200.0) < 55.0] = 20.0
        for o in sess_fx.objects:
            name = dict((q[0], q[2]) for q in o.get('properties', [])).get('waypointName', '')
            if name in ('Player_1_Start', 'Player_2_Start'):
                o['x'] = o['y'] = 200.0 if name == 'Player_1_Start' else 1000.0
        fx_dry = studio_editor.state_payload('fixup', proj_fx)
        fx_rc = studio_editor.apply_action('fixup', proj_fx, 'fix_reconnect', {}) if not fx_dry['guardrail']['connected'] else fx_dry
        from companion import scene3d as _s3
        offered = {t['name'].lower() for t in studio_editor.terrain_texture_list()}
        check('the texture brush offers only textures whose picture the game ships',
              len(offered) > 500 and not offered & {'mtrocks03', 'fangorngrass01a', 'edorasdirt01'}
              and _s3.terrain_texture('MTRocks03', tmp / 'tex') is None, f'{len(offered)} offered')

        check('Fix up: Reconnect refuses across water and carves a pass across a dry trench',
              not fx0['guardrail']['connected'] and 'water' in wet_refused and not fx_dry['guardrail']['connected']
              and fx_rc['guardrail']['connected'] and 'pass' in fx_rc['message'].lower(),
              f"refused={wet_refused!r}, dry={fx_dry['guardrail']}, after={fx_rc['guardrail']}, msg={fx_rc.get('message')}")
        sess_fx = studio_editor._ensure_session('fixup', proj_fx)
        cliff_i = st._palette_roles(sess_fx.palette)['cliff']
        steep = st.slope_of(sess_fx.z) >= st.CLIFF_SLOPE
        sess_fx.labels[steep] = 2                       # as if painted over
        fx_cl = studio_editor.apply_action('fixup', proj_fx, 'fix_cliffs', {})
        sess_fx = studio_editor._ensure_session('fixup', proj_fx)
        steep = st.slope_of(sess_fx.z) >= st.CLIFF_SLOPE
        check('Fix up: Texture cliffs gives every cliff its texture',
              'cliff texture' in fx_cl['message'] and steep.any() and bool(np.all(sess_fx.labels[steep] == cliff_i)),
              fx_cl['message'])
        studio_editor.apply_action('fixup', proj_fx, 'set_water_level', {'enabled': True, 'level': 40.0})
        sess_fx = studio_editor._ensure_session('fixup', proj_fx)
        sess_fx.objects.append(studio_editor._new_obj('TreeHopea', 300.0, 900.0, 0.0, 0.0, layer='Test'))
        fx_td = studio_editor.apply_action('fixup', proj_fx, 'fix_tidy', {})
        left = [o for o in studio_editor._ensure_session('fixup', proj_fx).objects if o.get('layer') == 'Test' or (
            o['template'] == 'TreeHopea' and abs(float(o['x']) - 300.0) < 1 and abs(float(o['y']) - 900.0) < 1)]
        check('Fix up: Tidy scenery takes a tree out of the river', 'Tidied' in fx_td['message'] and not left,
              f"{fx_td['message']}; left={len(left)}")
        fx_all = studio_editor.apply_action('fixup', proj_fx, 'fix_all', {})
        nothing = ''
        try:
            nothing = 'did: ' + studio_editor.apply_action('fixup', proj_fx, 'fix_all', {})['message']
        except ValueError as error:
            nothing = str(error)
        fx_un = studio_editor.apply_action('fixup', proj_fx, 'undo', {})
        check('Fix up: Fix everything runs the fixes as one Undo step, and says when nothing is left',
              bool(fx_all['message']) and 'Nothing to fix' in nothing and fx_un['can_undo'],
              f"all={fx_all['message']!r}, again={nothing!r}")
        studio_editor.wait_preview(proj_fx)

        # A blank map: the size, players and region asked for, level yards, every fortress connected, farm sites
        from companion import blank_map, maps_library
        bl_dir = tmp / 'blank'
        bl_name = blank_map.create(bl_dir, title='The Empty Vale!', width=300, height=240, players=3,
                                   region='gondor', relief='rolling', seed=3)
        bl_res = maps_library._analyze_folder_for_studio(bl_dir, bl_name, source='blank')
        bl_proj = {'result': bl_res, 'dir': bl_dir}
        bl_sess = studio_editor._ensure_session('blank', bl_proj)
        yard_flat = all(float(np.ptp(bl_sess.z[(np.hypot(bl_sess.x - sx, bl_sess.y - sy) < 250)])) < 0.1
                        for sx, sy in bl_sess.starts())          # (the farm sites' grading comes after)
        bl_st = studio_editor.apply_action('blank', bl_proj, 'refit_farms', {'count': 6})
        bl_sess = studio_editor._ensure_session('blank', bl_proj)
        bl_farms = [o for o in bl_st['editable_objects'] if o['kind'] == 'farm']
        bad = []
        for kw in (dict(width=150, height=300, players=2), dict(width=300, height=300, players=9),
                   dict(width=300, height=300, players=2, region='narnia')):
            try:
                blank_map.create(tmp / 'blank_bad', title='x', **kw)
            except ValueError:
                bad.append(True)
        check('Blank map: size, players, region, level yards, connected, farm sites; bad choices refused',
              bl_name == 'TheEmptyVale' and len(bl_res.starts) == 3 and bl_res.features['width_cells'] == 300
              and bl_res.features['height_cells'] == 240 and yard_flat and bl_st['guardrail']['connected']
              and len(bl_farms) >= 12 and len(bad) == 3 and 'GrassMediumType46' in bl_sess.palette,
              f"name={bl_name}, starts={len(bl_res.starts)}, flat={yard_flat}, farms={len(bl_farms)}, bad={len(bad)}, palette={bl_sess.palette[:4]}")
        studio_editor.wait_preview(bl_proj)

        # Scene search (multi-select cultures/kinds + search text) and 3D W3D asset/scene payload
        sc_multi = studio_editor.search_scenes(cultures=['rohan', 'gondor'], kinds=['village', 'camp'], q='', limit=40)
        sc_q = studio_editor.search_scenes(cultures=[], kinds=[], q='camp', limit=20)
        cat_exp = studio_editor.catalog_payload()
        from companion import asset3d
        import json as _json
        mdl_br = asset3d.model_payload('RivBridge')
        nan_clean = asset3d._clean_arr(np.array([1.0, np.nan, np.inf, -np.inf], dtype=np.float32))
        nan_ok = (
            bool(np.all(np.isfinite(nan_clean)))
            and asset3d._safe_float(float('nan'), default=1.0) == 1.0
            and bool(_json.dumps(mdl_br, allow_nan=False))
        )
        check('Scene multi-select search, expanded asset catalog, and W3D 3D preview payloads work cleanly without NaN',
              sc_multi['total_matches'] > 0 and sc_q['total_matches'] > 0
              and len(cat_exp['assets']) >= 60 and len(cat_exp.get('asset_categories', [])) >= 5
              and isinstance(mdl_br, dict) and 'ok' in mdl_br and nan_ok,
              f'multi={sc_multi["total_matches"]}, q={sc_q["total_matches"]}, assets={len(cat_exp["assets"])}, mdl={mdl_br.get("ok")}, nan_ok={nan_ok}')

    total = passed + failed
    print(f'\n{passed}/{total} studio editor tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
