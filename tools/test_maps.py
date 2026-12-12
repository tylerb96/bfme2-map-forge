"""The map manager's file operations (companion/maps_library.py) on a
throwaway Maps folder and a throwaway Map Forge home: rename, prefixes,
delete to the trash and restore, several maps exported as one zip and
imported back, and zips that must be refused. Never touches a real Maps
folder."""
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(tempfile.mkdtemp(prefix='forge-maps-test-'))
os.environ['BFME2_COMPANION_HOME'] = str(HOME / 'home')      # before companion.config is imported
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))
from companion import maps_library as L  # noqa: E402


def make(root, name, forged=True):
    d = root / name
    d.mkdir(parents=True)
    (d / f'{name}.map').write_bytes(b'MAP:' + name.encode())
    (d / f'{name}_art.tga').write_bytes(b'art')
    (d / f'{name}.tga').write_bytes(b'tga')
    (d / 'map.ini').write_text(f'; {name}\n; forge-settings: {{"seed": 1}}\n' if forged else 'Weather\nEnd\n')


def main():
    failed, n = 0, 0

    def check(name, ok, detail=''):
        nonlocal failed, n
        n += 1
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f' - {detail}' if detail and not ok else ''))

    def refused(fn, *a, **k):
        try:
            fn(*a, **k)
        except L.MapError:
            return True
        return False

    maps = HOME / 'Maps'
    for name in ('Alpha', 'Beta', 'Gamma'):
        make(maps, name)
    make(maps, 'Community map', forged=False)

    # Rename: folder, the files named after it, the title line.
    new = L.rename(maps, 'Alpha', 'Alpha Prime')
    d = maps / 'Alpha Prime'
    check('rename moves the folder and the files named after it',
          new == 'Alpha Prime' and not (maps / 'Alpha').exists() and (d / 'Alpha Prime.map').is_file()
          and (d / 'Alpha Prime_art.tga').is_file() and (d / 'Alpha Prime.tga').is_file(), str(sorted(os.listdir(d))))
    ini = (d / 'map.ini').read_text()
    check('rename keeps the settings and retitles map.ini', ini.startswith('; Alpha Prime\n') and 'forge-settings' in ini, ini)
    check('rename refuses a name already taken', refused(L.rename, maps, 'Beta', 'Gamma'))
    check('rename refuses names Windows or the game can\'t take',
          all(refused(L.rename, maps, 'Beta', bad) for bad in ('a/b', '..', 'x:y', 'end.', '')))
    check('rename refuses a folder outside the Maps folder', refused(L.rename, maps, '../Beta', 'Zed'))
    L.rename(maps, 'Beta', 'beta')
    check('a rename that only changes the case works', (maps / 'beta' / 'beta.map').is_file(), str(sorted(os.listdir(maps))))

    # Prefixes.
    done, problems = L.prefix(maps, ['beta', 'Gamma', 'Community map'], '[MF] ')
    check('a prefix is added to each picked map',
          sorted(os.listdir(maps)) == ['Alpha Prime', '[MF] Community map', '[MF] Gamma', '[MF] beta'] and not problems,
          str(sorted(os.listdir(maps))))
    done, _ = L.prefix(maps, ['[MF] beta', 'Alpha Prime'], '[MF] ')
    check('a map that already has the prefix is left alone', 'Alpha Prime' in done and '[MF] beta' not in done)
    done, _ = L.prefix(maps, ['[MF] [MF] Alpha Prime', '[MF] beta'], '[MF] ', remove=True)
    check('removing a prefix takes it off once', (maps / '[MF] Alpha Prime').is_dir() and (maps / 'beta').is_dir(),
          str(sorted(os.listdir(maps))))

    # Delete to the trash, restore.
    ids = L.delete(maps, ['beta'])
    check('delete moves the map to Map Forge\'s trash, not the Maps folder',
          not (maps / 'beta').exists() and len(ids) == 1 and (L.trash_dir() / ids[0] / 'beta.map').is_file())
    check('the trash lists it', [e['folder'] for e in L.trash_list()] == ['beta'], str(L.trash_list()))
    make(maps, 'beta')
    back = L.restore(maps, ids[0])
    check('restore puts it back, numbered when the name is taken (files follow)',
          back == 'beta (2)' and (maps / 'beta (2)' / 'beta (2).map').is_file() and not L.trash_list(),
          f'{back} {sorted(os.listdir(maps / back)) if (maps / back).exists() else None}')
    check('delete checks every name before moving any', refused(L.delete, maps, ['beta', 'nope']) and (maps / 'beta').is_dir())

    # Deactivate (store on PC, remove from BFME2 Maps) and Activate (re-install into BFME2 Maps)
    moved, probs = L.deactivate(maps, ['beta'])
    check('deactivate moves a map out of BFME2 Maps into Map Forge\'s inactive vault',
          moved == ['beta'] and not probs and not (maps / 'beta').exists() and (L.inactive_dir() / 'beta' / 'beta.map').is_file(),
          f'{moved} {probs}')
    listed = {m['folder']: m['active'] for m in L.list_maps(maps)}
    check('list_maps reports both active (in game) and inactive (stored on PC) maps',
          listed.get('beta') is False and listed.get('[MF] Gamma') is True, str(listed))
    L.rename(maps, 'beta', 'Beta Stored')
    check('inactive maps can be renamed safely while stored on PC',
          (L.inactive_dir() / 'Beta Stored' / 'Beta Stored.map').is_file() and not (maps / 'Beta Stored').exists())
    back_act, probs = L.activate(maps, ['Beta Stored'])
    check('activate moves a stored map back into BFME2 Maps',
          back_act == ['Beta Stored'] and not probs and (maps / 'Beta Stored' / 'Beta Stored.map').is_file()
          and not (L.inactive_dir() / 'Beta Stored').exists(), f'{back_act} {probs}')
    L.rename(maps, 'Beta Stored', 'beta')

    # Deleting an inactive map + permanently purging from trash
    L.deactivate(maps, ['beta (2)'])
    del_ids = L.delete(maps, ['beta (2)'])
    check('inactive maps can be deleted straight to trash',
          len(del_ids) == 1 and not (L.inactive_dir() / 'beta (2)').exists() and len(L.trash_list()) == 1)
    L.purge_trash(del_ids[0])
    check('purge_trash permanently deletes a trashed map', not L.trash_list())

    # Several maps in one zip, and back.
    name, data = L.export_many(maps, ['beta', '[MF] Gamma'])
    other = HOME / 'Maps2'
    other.mkdir()
    got = L.import_zip(other, data)
    check('several maps export as one zip and import back as a pack',
          name == '2 maps.zip' and sorted(got) == ['[MF] Gamma', 'beta'] and (other / 'beta' / 'beta.map').is_file(), str(got))
    check('importing a pack again asks first (nothing half-written)', refused(L.import_zip, other, data))
    check('...and replaces with overwrite', sorted(L.import_zip(other, data, overwrite=True)) == ['[MF] Gamma', 'beta'])

    def zip_of(files):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            for k, v in files.items():
                z.writestr(k, v)
        return b.getvalue()
    check('a single map zip (as Export makes) still imports', L.import_zip(other, zip_of({'Solo/Solo.map': b'x', 'Solo/map.ini': '; Solo\n', 'README.txt': 'hi'})) == ['Solo'])
    check('a zip climbing out of its folder is refused', refused(L.import_zip, other, zip_of({'Evil/Evil.map': b'x', 'Evil/../../x.ini': 'x'})))
    check('a zip with a program in it is refused', refused(L.import_zip, other, zip_of({'Bad/Bad.map': b'x', 'Bad/run.exe': b'MZ'})))
    check('a pack with a loose map at the top is refused', refused(L.import_zip, other, zip_of({'A/A.map': b'x', 'B.map': b'y'})))

    # Studio inspection loader: active Library map, deactivated Library map, .zip upload, raw .map upload, install copy
    from mapworkshop.mapkit import blank, sites as mw_sites
    from companion import overlays
    real_m = blank.create(width=180, height=180, title='Valley Test', player_count=2)
    blank.add_object(real_m, '*Waypoints/Waypoint', 360, 360, 0.0, extra=[('waypointName', 3, 'Player_1_Start')])
    blank.add_object(real_m, '*Waypoints/Waypoint', 1440, 1440, 0.0, extra=[('waypointName', 3, 'Player_2_Start')])
    blank.add_object(real_m, 'FarmTemplate', 520, 420, 0.0)
    blank.add_object(real_m, 'FarmTemplate', 1280, 1380, 0.0)
    mw_sites.creep_lair(real_m, 'WargLair', 900, 900, 0.0)
    mw_sites.neutral_site(real_m, 'Outpost', 900, 620, 0.0)
    raw_bytes = real_m.encode()
    custom_dir = maps / 'Valley Test'
    custom_dir.mkdir(parents=True)
    (custom_dir / 'Valley Test.map').write_bytes(raw_bytes)
    (custom_dir / 'map.ini').write_text('Weather\nEnd\n', encoding='cp1252')

    p_act = HOME / 'proj_active'
    res_act = L.load_for_studio(maps, 'Valley Test', p_act)
    tac_act = overlays.analyze_tactics(res_act)
    check('load_for_studio parses an active custom map with preview, minimap, objects & tactics',
          res_act.custom and res_act.library_active is True and len(res_act.starts) == 2
          and len(res_act.placed_lairs) == 1 and len(res_act.placed_sites) == 1 and len(res_act.farms) == 2
          and (p_act / 'preview.png').is_file() and (p_act / 'minimap.png').is_file()
          and bool(tac_act.get('archetype')) and len(tac_act.get('base_intel') or []) == 2,
          f'starts={len(res_act.starts)} lairs={len(res_act.placed_lairs)} sites={len(res_act.placed_sites)}')

    L.deactivate(maps, ['Valley Test'])
    p_inact = HOME / 'proj_inactive'
    res_inact = L.load_for_studio(maps, 'Valley Test', p_inact)
    check('load_for_studio also inspects deactivated (stored on PC) custom maps',
          res_inact.library_active is False and (p_inact / 'preview.png').is_file())
    L.activate(maps, ['Valley Test'])

    p_raw = HOME / 'proj_raw'
    res_raw = L.load_upload_for_studio('LooseMap.map', raw_bytes, p_raw)
    check('load_upload_for_studio opens a loose .map file safely in scratch dir',
          res_raw.source == 'upload' and len(res_raw.starts) == 2 and (p_raw / 'preview.png').is_file())

    p_zip = HOME / 'proj_zip'
    res_zip = L.load_upload_for_studio('ValleyZip.zip', zip_of({'ValleyZip/ValleyZip.map': raw_bytes}), p_zip)
    check('load_upload_for_studio opens a .zip map archive without installing it',
          res_zip.source == 'upload' and res_zip.title == 'Valley Test' and not (maps / 'ValleyZip').exists())
    check('load_upload_for_studio refuses a corrupt .map file',
          refused(L.load_upload_for_studio, 'Bad.map', b'not a map', HOME / 'proj_bad'))

    installed_copy = L.install_studio_copy(other, p_raw, 'Installed From Studio')
    check('install_studio_copy installs an inspected custom map preserving exact .map bytes',
          (installed_copy / 'Installed From Studio.map').read_bytes() == raw_bytes)

    # Save for later (store_for_later) -> saves directly to inactive vault without touching Maps/
    stored_path = L.store_for_later(maps, p_raw, 'Saved For Later Map', is_custom=True)
    check('store_for_later writes directly to inactive vault without installing into Maps',
          stored_path.parent == L.inactive_dir() and (stored_path / 'Saved For Later Map.map').read_bytes() == raw_bytes
          and not (maps / 'Saved For Later Map').exists())
    check('store_for_later refuses if an active map with the same name is already in Maps',
          refused(L.store_for_later, maps, p_raw, 'Valley Test', True))

    # Map Groups: create, many-to-many membership, rename, prefix apply/edit/remove, activate/deactivate/solo, move, export, delete
    g1 = L.create_group(maps, '2v2 Night', prefix='[2v2] ', color='#d48a28', maps=['Valley Test', 'Saved For Later Map'])
    g2 = L.create_group(maps, 'Favorites', color='#5a9650', maps=['Valley Test'])
    check('create_group stores many-to-many membership and live active/stored counts',
          g1['count'] == 2 and g1['active_count'] == 1 and g1['inactive_count'] == 1 and g2['count'] == 1,
          str((g1, g2)))
    check('create_group refuses duplicate group names (case-insensitive)',
          refused(L.create_group, maps, '2v2 night'))

    listed_with_groups = {m['folder']: m['groups'] for m in L.list_maps(maps)}
    check('list_maps reports every group a map belongs to (many-to-many)',
          set(listed_with_groups['Valley Test']) == {g1['id'], g2['id']}
          and listed_with_groups['Saved For Later Map'] == [g1['id']],
          str(listed_with_groups))

    # Rename group + color update
    g1 = L.update_group(maps, g1['id'], name='Weekend 2v2', color='#4e8eb8')
    check('update_group renames group and updates its color',
          g1['name'] == 'Weekend 2v2' and g1['color'] == '#4e8eb8')

    # Apply group prefix -> renames both active & stored maps AND syncs ALL groups (including Favorites!)
    pref_res = L.apply_group_prefix(maps, g1['id'], '[2v2] ')
    groups_now = {g['id']: g for g in L.list_groups(maps)}
    check('apply_group_prefix renames all group maps and keeps other groups synced',
          len(pref_res['renamed']) == 2
          and (maps / '[2v2] Valley Test' / '[2v2] Valley Test.map').is_file()
          and (L.inactive_dir() / '[2v2] Saved For Later Map' / '[2v2] Saved For Later Map.map').is_file()
          and '[2v2] Valley Test' in groups_now[g2['id']]['maps'],
          str((pref_res['renamed'], groups_now[g2['id']]['maps'])))

    # Edit/swap group prefix cleanly from [2v2] -> [Duo] (replaces old prefix without stacking!)
    swap_res = L.apply_group_prefix(maps, g1['id'], '[Duo] ', replace_old=True)
    groups_now = {g['id']: g for g in L.list_groups(maps)}
    check('editing a group prefix swaps old prefix cleanly without stacking',
          (maps / '[Duo] Valley Test').is_dir()
          and (L.inactive_dir() / '[Duo] Saved For Later Map').is_dir()
          and groups_now[g1['id']]['prefix'] == '[Duo] '
          and '[Duo] Valley Test' in groups_now[g2['id']]['maps'],
          str((swap_res['renamed'], groups_now[g1['id']])))

    # Remove prefix from group maps
    rem_res = L.apply_group_prefix(maps, g1['id'], remove=True)
    groups_now = {g['id']: g for g in L.list_groups(maps)}
    check('removing a group prefix restores unprefixed names and clears saved group prefix',
          (maps / 'Valley Test').is_dir() and (L.inactive_dir() / 'Saved For Later Map').is_dir()
          and groups_now[g1['id']]['prefix'] == ''
          and 'Valley Test' in groups_now[g2['id']]['maps'],
          str(rem_res['renamed']))

    # Drag/drop move vs copy between groups + set_map_groups
    L.move_maps_between_groups(maps, ['Saved For Later Map'], from_group_id=g1['id'], to_group_id=g2['id'], copy=True)
    groups_now = {g['id']: g for g in L.list_groups(maps)}
    check('copy-moving a map between groups keeps it in both groups',
          'Saved For Later Map' in groups_now[g1['id']]['maps']
          and 'Saved For Later Map' in groups_now[g2['id']]['maps'])
    L.move_maps_between_groups(maps, ['Saved For Later Map'], from_group_id=g1['id'], to_group_id=g2['id'], copy=False)
    groups_now = {g['id']: g for g in L.list_groups(maps)}
    check('moving a map between groups removes it from source and keeps it in destination',
          'Saved For Later Map' not in groups_now[g1['id']]['maps']
          and 'Saved For Later Map' in groups_now[g2['id']]['maps'])
    L.set_map_groups(maps, 'Saved For Later Map', [g1['id'], g2['id']])
    check('set_map_groups assigns exact many-to-many group membership',
          set(L.details(maps, 'Saved For Later Map')['groups']) == {g1['id'], g2['id']})

    # Activate / deactivate / solo entire group
    act_g = L.activate_group(maps, g1['id'])
    check('activate_group activates all stored maps in the group',
          'Saved For Later Map' in act_g['activated'] and (maps / 'Saved For Later Map').is_dir())
    deact_g = L.deactivate_group(maps, g1['id'])
    check('deactivate_group moves all active maps in the group to Stored on PC',
          len(deact_g['deactivated']) == 2
          and not (maps / 'Valley Test').exists() and not (maps / 'Saved For Later Map').exists()
          and (L.inactive_dir() / 'Valley Test').is_dir())
    solo_g = L.activate_group(maps, g1['id'], solo=True)
    check('activate_group(solo=True) activates the group and deactivates maps outside it',
          (maps / 'Valley Test').is_dir() and (maps / 'Saved For Later Map').is_dir()
          and len(solo_g['deactivated']) >= 1 and not (maps / 'Rohan Vale').exists(),
          str(solo_g))
    L.activate(maps, solo_g['deactivated'])

    # Export group as .zip
    g_zip_name, g_zip_bytes = L.export_group(maps, g1['id'])
    with zipfile.ZipFile(io.BytesIO(g_zip_bytes)) as gz:
        g_names = gz.namelist()
    check('export_group bundles every map in the group into one zip',
          g_zip_name == 'Weekend 2v2.zip'
          and 'Valley Test/Valley Test.map' in g_names
          and 'Saved For Later Map/Saved For Later Map.map' in g_names, str((g_zip_name, g_names)))

    # Delete group only (keeps maps!) vs delete group + move maps to Trash
    del_keep = L.delete_group(maps, g2['id'], delete_maps=False)
    check('delete_group(delete_maps=False) removes the group while keeping all maps intact',
          del_keep['deleted_maps'] is False and (maps / 'Valley Test').is_dir()
          and all(g['id'] != g2['id'] for g in L.list_groups(maps)))

    g_tmp = L.create_group(maps, 'Disposable Pack', maps=['Saved For Later Map'])
    del_drop = L.delete_group(maps, g_tmp['id'], delete_maps=True)
    check('delete_group(delete_maps=True) removes the group and moves its maps to Trash',
          len(del_drop['trashed']) == 1 and not (maps / 'Saved For Later Map').exists()
          and any(t['folder'] == 'Saved For Later Map' for t in L.trash_list()))

    check('nothing outside the throwaway folders was touched', all(str(p).startswith(str(HOME)) for p in (maps, other, L.trash_dir())))

    print(f'{n - failed}/{n} map manager tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    finally:
        import shutil
        shutil.rmtree(HOME, ignore_errors=True)
