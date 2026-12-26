"""Battle data (companion/battle_data.py, engine_view.battle_data_*): a made-up battle's log is added up as it should
be; and, where the engine is set up, a real battle is fought without a picture on a small map, on the player's own
game's rules. The real one also proves the map loads in the engine: a name the game doesn't know stops it.

    local\\winvenv\\Scripts\\python tools\\test_battle_data.py          (about 40 s with the engine, 1 s without)
"""
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor' / 'bfme2-map-studio' / 'src')]
from companion import battle_data as bd  # noqa: E402

results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f'  - {detail}' if detail and not ok else ''), flush=True)


def made_up():
    starts, farms = [(500, 500), (2500, 500)], [(700, 500), (2300, 500)]
    log = [{'loaded': 1},
           {'t': 1, 'site': 'Inn', 'id': 9, 'owner': 'PlyrCivilian', 'x': 1500, 'y': 500},
           {'t': 1, 'built': 'MenFortress', 'id': 1, 'owner': 'Player_1', 'x': 500, 'y': 500},
           {'t': 1, 'built': 'MenFortress', 'id': 2, 'owner': 'Player_2', 'x': 2500, 'y': 500},
           {'t': 30, 'built': 'GondorFarm', 'id': 3, 'owner': 'Player_1', 'x': 710, 'y': 505},
           {'t': 60, 'site': 'Inn', 'id': 9, 'owner': 'Player_2', 'x': 1500, 'y': 500},
           {'t': 90, 'site': 'Inn', 'id': 9, 'owner': 'Player_1', 'x': 1500, 'y': 500},
           {'t': 120, 'armies': {'Player_1': [10, 900.0], 'Player_2': [4, 100.0]}, 'lost': [['2', 1510, 520], ['2', 1590, 560], ['1', 610, 520]]},
           {'t': 120, 'money': {'Player_1': [3000, 2000], 'Player_2': [1000, 900]}},
           {'t': 180, 'razed': 'MenFortress', 'id': 2, 'owner': 'Player_2', 'x': 2500, 'y': 500},
           {'t': 180, 'armies': {'Player_1': [9, 800.0]}, 'lost': []},
           {'end': 180, 'wall': 20.0, 'won': True, 'defeated': []}]
    s = bd.summary(log, starts, farms)
    check('a battle adds up: income, losses, a fallen fortress, a farm on its spot',
          [p['earned'] for p in s['players']] == [3000, 1000] and [p['lost'] for p in s['players']] == [1, 2]
          and [p['fell'] for p in s['players']] == [None, 3.0] and s['farm_use'] == [1, 0] and s['won'], str(s))
    c = bd.combine([s, s], starts, bd.sides_of(2, [1, 1]))
    check('two battles together: shares of the income, first sites, the busiest ground',
          [p['income'] for p in c['starts']] == [1.5, .5] and [p['first_site'] for p in c['starts']] == [1.5, 1.0]
          and [p['side'] for p in c['starts']] == [1, 2] and c['starts'][1]['fell'] == 2
          and c['hot'][0][2] <= 1 and max(c['hot'], key=lambda h: h[2])[:2] == [1500.0, 500.0], str(c))
    check('a site: when first taken, who held it, how often it changed hands',
          c['sites'] == [dict(kind='Inn', x=1500, y=500, first=1.0, changes=1.0, holders=[1, 2], untaken=False)], str(c['sites']))
    try:
        bd.summary([{'error': 'start', 'why': 'no such object'}], starts)
        check('a battle that did not start says why', False)
    except RuntimeError as error:
        check('a battle that did not start says why', 'no such object' in str(error), str(error))
    check('seats keep the teams, or each their own side',
          [s['team'] for s in bd.seats(bd.sides_of(5, [2, 3]))] == [0, 0, 1, 1, 1] and {s['team'] for s in bd.seats([0, 0, 0])} == {-1})
    picked = bd.seats([1, 1, 2, 2], ['Dwarves', 'auto', 'random', 'auto'], 'Elves', 'hard', seed=3)
    check('a picked faction stays, the automatic ones play the battle\'s, a random one is drawn',
          [picked[i]['faction'] for i in (0, 1, 3)] == ['Dwarves', 'Elves', 'Elves'] and picked[2]['faction'] in bd.FACTIONS
          and {s['ai'] for s in picked} == {'hard'}, str(picked))
    check('with nothing picked to watch, the factions take turns', [s['faction'] for s in bd.seats([0] * 3)] == list(bd.FACTIONS[:3]))


def real():
    from companion import engine_view
    if engine_view.status()['state'] != 'ready':
        print('the real battle skipped: the game engine is not set up here')
        return
    from shapely.geometry import Polygon
    from companion.biomes.library import load_regions
    from companion.generation import pipeline
    folder = Path(tempfile.mkdtemp(prefix='forge-battle-'))
    bd.MINUTES, length = 4, bd.MINUTES                     # long enough to build, march and take a site
    try:
        x, y = load_regions()['rohan'].center
        res = pipeline.generate(Polygon([(x - .004, y - .006), (x + .004, y - .006), (x + .004, y + .006), (x - .004, y + .006)]),
                                player_count=2, fairness=60, seed=5, options=pipeline.Options(water='none', landmass='continent'))
        path = folder / 'battle test.map'
        path.write_bytes(res.map.encode())
        (folder / 'map.ini').write_bytes(res.ini.encode('latin-1'))
        rules = engine_view.battle_rules()
        from mapworkshop.formats.big import BigArchive
        from mapworkshop.assets.library import GameAssets
        first = min((Path(p) for p in GameAssets.shared().archive_paths if Path(p).stat().st_size > 64
                     and 'data/ini/weapon.ini' in BigArchive(p).entries), key=lambda p: p.name.lower())
        check('the battle plays by the rules the player\'s own game reads (the first archive by name wins)',
              BigArchive(rules[-1]).read_bytes('data/ini/weapon.ini') == BigArchive(first).read_bytes('data/ini/weapon.ini'), str(first))
        engine_view.battle_data_start(folder, path, res.starts, [1, 2], [f[:2] for f in res.farms], res.extent, 1, ['Wild', 'auto'])
        until, steps = time.time() + 240, set()
        while (state := engine_view.battle_data_read(folder, path))['state'] == 'working' and time.time() < until:
            steps.add(state['step'])
            time.sleep(1)
        check('a real battle is fought without a picture', state['state'] == 'done', json.dumps(state)[:400])
        if state['state'] == 'done':
            check('both sides earned and built', all(s['income'] for s in state['starts']) and state['minutes'] >= 3.9, json.dumps(state['starts']))
            check('an edit marks the battles as out of date', not state['stale'] and path.write_bytes(path.read_bytes() + b' ')
                  and engine_view.battle_data_read(folder, path)['stale'])
        check('nothing keeps running', not engine_view._fight['running'])
    finally:
        bd.MINUTES = length
        engine_view.battle_data_stop()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == '__main__':
    made_up()
    real()
    print(f'{sum(results)}/{len(results)} checks passed')
    sys.exit(0 if all(results) else 1)
