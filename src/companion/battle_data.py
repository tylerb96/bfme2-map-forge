"""Battle data: what computer players make of a forged map.

A skirmish between Brutal computer players runs on OpenBFME without a window or a picture (SCRIPT, a Godot script; the
engine is started by engine_view.battle_data), stepped as fast as the processor allows. The script logs what happens on
the flat map as JSON lines: where each side builds, who holds which outpost, inn, signal fire and shipwright and when,
where units fall, what each side earns, and which fortress goes. summary() turns one log into a battle, combine()
several battles into what the map does: the strongest and weakest starts, the busiest ground, the sites fought over and
the ones no one takes.

Every side plays the same faction, another in each battle, so what differs between the starts is the map. The rules are
the player's own game's (engine_view.battle_rules: BFME2 1.09 on a patched install), the engine OpenBFME's and the
players computers: a hint, never proof.
"""
import json
import math

FACTIONS = ('Men', 'Mordor', 'Elves', 'Isengard', 'Dwarves', 'Wild')
MINUTES = 20            # a battle's length in game minutes, unless one side wins sooner
WALL = 420              # seconds of the player's time a battle may take
CELL = 200.0            # the grid units' falls are counted on, map units
SITES = {'Outpost': 'Outpost', 'Inn': 'Inn', 'SignalFire': 'Signal fire', 'ShipWright': 'Shipwright'}

SCRIPT = r'''# OpenBFME's game without a window, stepped as fast as it goes and logged as JSON lines (companion/battle_data.py).
# -- msg=<GameWorld.prepare_new_game's message, a json file> out=<jsonl> seconds=<game seconds> wall=<real seconds>
extends SceneTree
const EVERY := 5.0                     # game seconds between two looks
const SITES := ["Outpost", "Inn", "SignalFire", "ShipWright"]
const CREST := 100000.0                # a thing with more health than this is a marker, not a unit
var world: Node
var a := {}
var out: FileAccess
var next := 0.0
var money_at := 0.0
var started := 0
var built := {}                        # building id -> [template, owner, x, y]
var held := {}                         # site id -> owner
var idle := {}                         # id of a thing no player holds and no one can take -> when to look at it again
var units := {}                        # unit id -> [owner, x, y, since when it stood there, told, template]
func say(d: Dictionary) -> void:
	out.store_line(JSON.stringify(d))
	out.flush()
func fail(what: String, why) -> void:
	say({"error": what, "why": str(why).left(400)})
	world = null
func now() -> float:
	return world.get_frame() / 5.0
func _initialize() -> void:
	for s in OS.get_cmdline_user_args():
		var k := s.split("=", true, 1)
		if k.size() == 2: a[k[0]] = k[1]
	out = FileAccess.open(a.out, FileAccess.WRITE)
	if out == null:
		quit(3)
		return
	var fs = ClassDB.instantiate("RetailFileSystem")
	var mount: Dictionary = fs.mount_retail()
	if not mount.ok: return fail("mount", mount.errors)
	world = ClassDB.instantiate("GameWorld")
	var setup: Dictionary = world.setup(fs)
	if not setup.ok: return fail("setup", setup.get("errors", []))
	world.set_simulation_profile("uber")
	var msg = JSON.parse_string(FileAccess.get_file_as_string(a.msg))
	for k in msg:
		if msg[k] is float: msg[k] = int(msg[k])
	for s in msg.slots:
		for k in s:
			if s[k] is float: s[k] = int(s[k])
	var p: Dictionary = world.prepare_new_game(msg)
	if not p.ok: return fail("prepare", p.get("errors", []))
	var r: Dictionary = world.start_new_game({"logic_thread": false, "max_frames_per_advance": 200})
	if not r.ok: return fail("start", r.get("errors", []))
	root.add_child(world)
	world.set_auto_advance(false)
	started = Time.get_ticks_msec()
	say({"loaded": started})
func _process(_d: float) -> bool:
	if world == null: return true
	world.advance(EVERY)                   # (one long step: every step also brings a picture up to date that no one sees)
	var t := now()
	if t < next: return false
	next = t + EVERY
	look(t)
	var v: Dictionary = world.get_victory_report()
	var won: bool = int(v.get("end_frame", 0)) > 0 or bool(v.get("single_alliance", false))
	var wall := (Time.get_ticks_msec() - started) / 1000.0
	if won or t >= float(a.seconds) or wall > float(a.wall):
		money(t)
		say({"end": t, "wall": wall, "won": won, "defeated": v.get("defeated", [])})
		out.close()
		return true
	return false
func look(t: float) -> void:
	var sums := {}
	var here := {}
	var up := {}
	for id in world.get_object_ids():
		if idle.get(id, 0.0) > t: continue
		var o: Dictionary = world.get_object(id)
		if not o.get("ok", false) or o.get("destroyed", false): continue
		var who := String(o.get("owner", ""))
		var kind := String(o.get("template", ""))
		if kind in SITES and held.get(id, "?") != who:
			held[id] = who
			say({"t": t, "site": kind, "id": id, "owner": who, "x": o.x, "y": o.y})
		if not who.begins_with("Player_"):
			if not kind in SITES: idle[id] = t + 60.0
			continue
		if o.get("structure", false):
			if kind in SITES or kind == "CaptureFlag": continue
			up[id] = 1
			if not built.has(id):
				built[id] = [kind, who, o.x, o.y]
				say({"t": t, "built": kind, "id": id, "owner": who, "x": o.x, "y": o.y})
			continue
		var full := float(o.get("max_health", 0.0))
		if full <= 1.0 or full > CREST or int(o.get("members", []).size()) > 0: continue
		here[id] = 1
		var s: Array = sums.get(who, [0, 0.0])
		s[0] += 1
		s[1] += float(o.get("health", 0.0))
		sums[who] = s
		var q: Array = units.get(id, [who, o.x, o.y, t, false, kind])
		if Vector2(q[1], q[2]).distance_to(Vector2(o.x, o.y)) > 15.0 or not o.get("moving", false):
			q = [who, o.x, o.y, t, false, kind]
		elif t - q[3] > 60.0 and not q[4]:
			q[4] = true                    # on the march for a minute and not a step further, its goal well off
			var g = world.get_object_path(id).get("goal", null)
			if g is Vector3 and (g.x != 0.0 or g.y != 0.0) and Vector2(g.x, g.y).distance_to(Vector2(o.x, o.y)) > 300.0:
				say({"t": t, "stuck": kind, "id": id, "owner": who, "x": o.x, "y": o.y, "goal": [int(g.x), int(g.y)]})
		units[id] = q
	var lost := []
	for id in units.keys():
		if here.has(id): continue
		var q: Array = units[id]
		units.erase(id)
		lost.append([String(q[0]).trim_prefix("Player_"), int(q[1]), int(q[2])])
	for id in built.keys():
		if up.has(id): continue
		var b: Array = built[id]
		built.erase(id)
		say({"t": t, "razed": b[0], "id": id, "owner": b[1], "x": b[2], "y": b[3]})
	say({"t": t, "armies": sums, "lost": lost})
	if t >= money_at:
		money_at = t + 60.0
		money(t)
func money(t: float) -> void:
	var m := {}
	for p in world.get_economy().players:
		if p.playable: m[p.name] = [p.earned, p.spent]
	say({"t": t, "money": m})
'''


def sides_of(count, teams=None):
    """The side of each start: 0 on its own, else its team from 1. `teams`: the sides' sizes in order of the starts."""
    return [k + 1 for k, size in enumerate(teams) for _ in range(size)] if teams and sum(teams) == count else [0] * count


def seats(sides, picks=None, auto=None, level='brutal', seed=0):
    """One computer player per start. `sides`: as sides_of; `picks`: a faction for each start, 'random' (drawn from the
    seed) or 'auto': the faction `auto` for all of those, or without one the factions in turn."""
    import random
    rng = random.Random(seed)
    out = []
    for i, side in enumerate(sides):
        pick = picks[i] if picks else 'auto'
        faction = (rng.choice(FACTIONS) if pick == 'random' else pick if pick != 'auto' else auto or FACTIONS[i % len(FACTIONS)])
        out.append(dict(faction=faction, ai=level, team=side - 1))
    return out


def read(path):
    """A log's lines (a line half written when the engine stopped is left out)."""
    out = []
    with open(path, encoding='utf-8', errors='replace') as lines:
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def _player(owner):
    tail = str(owner)[7:]
    return int(tail) if str(owner).startswith('Player_') and tail.isdigit() else 0


def summary(log, starts, farms=()):
    """One battle: {minutes, seconds, won, players: [{start, earned, units, lost, fell, farms, first_site}],
    sites: [{kind, x, y, taken: [[minute, player]]}], falls: {(cx, cy): n}, stuck, farm_use: [n per farm spot]}.
    Raises RuntimeError with the engine's own words when the battle didn't start."""
    broken = [d for d in log if 'error' in d]
    if broken:
        raise RuntimeError(f"the battle did not start ({broken[0]['error']}): {broken[0].get('why', '')}"[:300])
    armies = [d for d in log if 'armies' in d]
    if not armies:
        raise RuntimeError('the battle did not start')
    n = len(starts)
    players = [dict(start=i + 1, earned=0, units=0, lost=0, fell=None, farms=0, first_site=None) for i in range(n)]
    falls, stuck, sites, use = {}, [], {}, [0] * len(farms)
    for d in log:
        t = d.get('t', 0) / 60.0
        if 'armies' in d:
            for who, x, y in d.get('lost', ()):
                k = int(who) if str(who).isdigit() else 0
                if 1 <= k <= n:
                    players[k - 1]['lost'] += 1
                    cell = (int(x // CELL), int(y // CELL))
                    falls[cell] = falls.get(cell, 0) + 1
        elif 'money' in d:
            for who, (earned, _spent) in d['money'].items():
                k = _player(who)
                if 1 <= k <= n:
                    players[k - 1]['earned'] = max(players[k - 1]['earned'], int(earned))
        elif 'site' in d:
            s = sites.setdefault(d['id'], dict(kind=SITES[d['site']], x=d['x'], y=d['y'], taken=[]))
            k = _player(d['owner'])
            if 1 <= k <= n:
                s['taken'].append([round(t, 1), k])
                if players[k - 1]['first_site'] is None:
                    players[k - 1]['first_site'] = round(t, 1)
        elif 'razed' in d or 'built' in d:
            k = _player(d['owner'])
            if not 1 <= k <= n:
                continue
            what = d.get('razed') or d['built']
            if what.endswith('Fortress') and 'razed' in d and math.dist((d['x'], d['y']), starts[k - 1][:2]) < 400:
                players[k - 1]['fell'] = round(t, 1)
            elif 'built' in d and not what.endswith('Fortress'):
                near = min(range(len(farms)), key=lambda i: math.dist(farms[i][:2], (d['x'], d['y'])), default=None)
                if near is not None and math.dist(farms[near][:2], (d['x'], d['y'])) < 120:
                    use[near] += 1
        elif 'stuck' in d:
            stuck.append(dict(what=d['stuck'], minute=round(t, 1), x=d['x'], y=d['y'], player=_player(d['owner'])))
    for who, (count, _health) in armies[-1]['armies'].items():
        k = _player(who)
        if 1 <= k <= n:
            players[k - 1]['units'] = count
    end = next((d for d in reversed(log) if 'end' in d), {})
    return dict(minutes=round(armies[-1]['t'] / 60.0, 1), seconds=round(end.get('wall', 0)), won=bool(end.get('won')),
                players=players, sites=list(sites.values()), falls=falls, stuck=stuck, farm_use=use)


def combine(battles, starts, sides=None):
    """What the battles say of the map: {battles, minutes, starts: [{start, side, income (1.0 the average), lost,
    fell, first_site}], sites: [{kind, x, y, first (minute, the middle battle's), changes (a battle), holders,
    untaken}], hot: [[x, y, share of the busiest]], stuck: [...]}. Shares are averages over the battles."""
    n, many = len(starts), max(1, len(battles))
    side = list(sides or [0] * n)
    out = []
    for i in range(n):
        rows = [b['players'][i] for b in battles]
        income = []
        for b in battles:
            mean = sum(p['earned'] for p in b['players']) / n
            if mean > 0:
                income.append(b['players'][i]['earned'] / mean)
        firsts = sorted(r['first_site'] for r in rows if r['first_site'] is not None)
        out.append(dict(start=i + 1, side=side[i], income=round(sum(income) / len(income), 2) if income else None,
                        lost=round(sum(r['lost'] for r in rows) / many), fell=sum(r['fell'] is not None for r in rows),
                        first_site=firsts[len(firsts) // 2] if firsts else None))
    places = {}
    for b in battles:
        for s in b['sites']:
            places.setdefault((s['kind'], round(s['x']), round(s['y'])), []).append(s['taken'])
    sites = []
    for (kind, x, y), taken in sorted(places.items()):
        firsts = sorted(t[0][0] for t in taken if t)
        holders = sorted({p for t in taken for _, p in t})
        turns = sum(sum(1 for a, b in zip(t, t[1:]) if a[1] != b[1]) for t in taken)
        sites.append(dict(kind=kind, x=x, y=y, first=firsts[len(firsts) // 2] if firsts else None,
                          changes=round(turns / many, 1), holders=holders, untaken=not firsts))
    falls = {}
    for b in battles:
        for cell, count in b['falls'].items():
            falls[cell] = falls.get(cell, 0) + count
    top = max(falls.values(), default=0)
    hot = [[(cx + .5) * CELL, (cy + .5) * CELL, round(c / top, 3)] for (cx, cy), c in sorted(falls.items()) if c >= .05 * top] if top else []
    return dict(battles=len(battles), minutes=round(sum(b['minutes'] for b in battles) / many, 1),
                won=sum(b['won'] for b in battles), starts=out, sites=sites, hot=hot, cell=CELL,
                stuck=[s for b in battles for s in b['stuck']])
