"""Where a team game's bases stand on the surface (owner 2026-12-10: team maps "were almost always very circular in
fortress positioning with a central feature ... we have lost some of the uniqueness that makes team surface maps
special"; "more diversity and dynamic gameplay and also especially when the fairness sliders are lower").

Every team map had its teams as arcs on one ring round the middle, loosened only by the scatter below Mirror. Now a
pattern by chance (own dice, seed + 3320):

  facing     the arcs on the ring (as before)
  front      each of two teams in a row along its own side of the map, a long battle ground between the rows
  staggered  a team's bases at two depths by turns, one forward, one held back
  corners    each of two teams camped round opposite corners: a long diagonal fight, the flanks open
  mixed      (Natural and Wild) each side its own shape - a row against an arc, a camp against a row
  crossed    (Natural and Wild, open land) teammates on opposite sides of the middle, an enemy between them
  camps      (three or more teams, even or not) each team camped in its own part of the map, the parts drawn
             anywhere and evened to about the same ground - no ring round the middle (owner 2026-12-12)

Fair settings (Balanced and up) draw only the patterns a half-turn copies (point mirrors: every side the same), and the
pipeline keeps them exact there; below Balanced every pattern may come up and the scatter loosens it. A pattern that
doesn't fit the map (each base's farm rings inside it, enemies apart, teammates their room) is redrawn, else the
arcs are kept. Islands keep their own layout (an island a team)."""
import math
import random

from companion.generation import odds

FAIR_TWO = (('facing', .3), ('front', .25), ('staggered', .2), ('corners', .2))
LOOSE_TWO = (('facing', .18), ('front', .2), ('staggered', .12), ('corners', .15), ('mixed', .18), ('crossed', .1))
UNEVEN_TWO = (('facing', .4), ('front', .3), ('mixed', .2))        # 2v3, 3v4, 3v5: rows of unequal length
MANY = (('facing', .5), ('staggered', .25), ('camps', 1.0))         # three or more teams of one size
MANY_UNEVEN = (('facing', .4), ('camps', 1.0))                       # 2v2v3, 3v3v1...: every team its own camp
# The arcs' weight by the Bases dial: a third of it at 50 and below, all of it from 90 (owner 2026-12-12: "balanced is
# still far too symmetrical and ring like ... The constant rings and symmetry is not the point of the procedural
# generation"; as layouts.RING_LOW).
FACING_LOW = .3
MARGIN = 1300.0          # a base's farm rings inside the map: this far in, or as far as the arcs stand
ENEMY_GAP = 2300.0       # enemies apart (or 92% of what the arcs had)
MATE_GAP = 950.0         # teammates apart (the arcs keep ~900-1,200)
FORCE = None             # tests and studies: this pattern where it applies
WORDS = dict(front='front lines', staggered='staggered', corners='corner camps', mixed='mixed', crossed='crossed',
             camps='team camps')


def _inside(p, extent, margin):
    return margin <= p[0] <= extent[0] - margin and margin <= p[1] <= extent[1] - margin


def _front(center, radius, teams, up, rng, extent, margin=MARGIN):
    """Each team in a row along its own side, the rows `radius` x .8-.95 from the middle (point mirrors): bases
    1,250-1,600 apart, closer (down to 1,000) where a long row would run off the map."""
    d = radius * rng.uniform(.8, .95)
    want = rng.uniform(1250, 1600)
    out = []
    for gap in [want - step for step in range(0, int(want - 1000) + 1, 50)]:
        out = []
        for t, size in enumerate(teams):
            side = up + (0 if t == 0 else math.pi)
            nx, ny = math.cos(side), math.sin(side)
            tx, ty = -ny, nx
            for i in range(size):
                k = (i - (size - 1) / 2) * gap
                out.append((center[0] + nx * d + tx * k, center[1] + ny * d + ty * k))
        if all(_inside(p, extent, margin) for p in out):
            break
    return out


def _staggered(starts, center, teams, rng, extent=None, margin=MARGIN):
    """A team's bases at two depths by turns (x .76-.85 / x 1.0-1.16 of their distance from the middle), alike for
    every team - the held-back ones as deep as the map's margin lets them."""
    fwd = rng.uniform(.76, .85)
    out = []
    for back in [rng.uniform(1.08, 1.16), 1.1, 1.07, 1.04, 1.0]:      # 1.0: held back on the arc, the other forward
        out, k = [], 0
        for size in teams:
            for i in range(size):
                p = starts[k]
                f = (fwd if i % 2 == 0 else back) if size > 1 else fwd
                out.append((center[0] + (p[0] - center[0]) * f, center[1] + (p[1] - center[1]) * f))
                k += 1
        if extent is None or all(_inside(p, extent, margin) for p in out):
            break
    return out


def _corners(center, teams, up, rng, extent, margin=MARGIN):
    """Each of two teams camped towards opposite corners: its bases round a small circle (teammates ~1,000-1,150
    apart) whose middle stands on the diagonal far enough in that every farm ring is inside the map - the corner
    nearest `up` for the first team, the second its point mirror."""
    ex, ey = extent
    corners = [(0.0, 0.0), (ex, 0.0), (ex, ey), (0.0, ey)]
    k = max(range(4), key=lambda c: math.cos(math.atan2(corners[c][1] - center[1], corners[c][0] - center[0]) - up))
    c0 = corners[k]
    inward = math.atan2(center[1] - c0[1], center[0] - c0[0])
    size = teams[0]
    # three or more round one circle share its middle, and ~1,000 apart each kept only its outward half for farms
    # (3v3 and 4v4 corners: 3-5 farm sites at a base, play probe 2026-12-11): wider apart, or the pattern doesn't fit
    # the map and another is drawn
    spread_ = rng.uniform(1.05, 1.2) * (1.0 if size <= 2 else 1.5)
    rho = spread_ * MATE_GAP / (2 * math.sin(math.pi / size)) if size > 1 else 0.0
    d = (margin + rho) / math.sin(math.pi / 4) * rng.uniform(1.02, 1.15)
    hub = (c0[0] + d * math.cos(inward), c0[1] + d * math.sin(inward))
    turn = rng.uniform(0, 2 * math.pi)
    out = [(hub[0] + rho * math.cos(turn + 2 * math.pi * i / size), hub[1] + rho * math.sin(turn + 2 * math.pi * i / size))
           for i in range(size)]
    return out + [(2 * center[0] - x, 2 * center[1] - y) for x, y in out]


def _crossed(center, radius, teams, up, rng):
    """Teammates on opposite sides: the bases evenly round the ring, the teams taking turns (each base an enemy on
    both sides). Returned in team order."""
    k = teams[0]
    n = 2 * k
    r = radius * rng.uniform(.95, 1.05)
    ring = [(center[0] + r * math.cos(up + 2 * math.pi * j / n), center[1] + r * math.sin(up + 2 * math.pi * j / n))
            for j in range(n)]
    return ring[0::2] + ring[1::2]


def _mixed(starts, center, radius, teams, up, rng, extent, margin=MARGIN):
    """Each side its own shape: one team as it stands (arcs), in a row or camped in a corner, the other another."""
    shapes = {'arc': list(starts), 'row': _front(center, radius, teams, up, rng, extent, margin)}
    if len(set(teams)) == 1:
        shapes['camp'] = _corners(center, teams, up, rng, extent, margin)
    a, b = rng.sample(sorted(shapes), 2)
    first = shapes[a][:teams[0]]
    second = shapes[b][teams[0]:]
    return first + second


def _ok(starts, teams, extent, closest, margin):
    side = [t for t, size in enumerate(teams) for _ in range(size)]
    ex, ey = extent
    if not all(margin <= x <= ex - margin and margin <= y <= ey - margin for x, y in starts):
        return False
    gap = min(ENEMY_GAP, .92 * closest)
    return all(math.dist(a, b) >= (MATE_GAP if side[i] == side[j] else gap)
               for i, a in enumerate(starts) for j, b in enumerate(starts) if i < j)


def _camps(center, teams, up, rng, extent, margin):
    """Each team camped in its own part of the map, at its corners and the middles of its sides (the places farthest
    apart: a ring was the only way to keep 6-8 bases apart before) - which of them, how far along the side and how each
    row lies, by chance among the draws that keep enemies farthest apart; each team in a short row along its edge, a
    team of three or more in two rows, bricked."""
    ex, ey = extent
    cx, cy = center
    side = [t for t, size in enumerate(teams) for _ in range(size)]
    if len(teams) > 8:
        return None

    def draw():
        out = []
        for t, k in enumerate(rng.sample(range(8), len(teams))):
            size = teams[t]
            inset = margin + (450.0 if size <= 2 else 750.0)
            lo_x, hi_x, lo_y, hi_y = inset, ex - inset, inset, ey - inset
            slide = rng.uniform(-.12, .12)
            mx, my = [(lo_x, lo_y), (hi_x, lo_y), (hi_x, hi_y), (lo_x, hi_y), (cx + slide * ex, lo_y),
                      (hi_x, cy + slide * ey), (cx + slide * ex, hi_y), (lo_x, cy + slide * ey)][k]
            inward = math.atan2(cy - my, cx - mx)
            across = inward + math.pi / 2 + rng.uniform(-.3, .3)
            gap = rng.uniform(1000, 1250)
            front = size if size <= 2 else (size + 1) // 2
            rows = [(front, gap * .45 if size > 2 else 0.0)] + ([(size - front, -gap * rng.uniform(.45, .55))]
                                                                 if size > front else [])
            for count, d in rows:
                for i in range(count):
                    k_ = (i - (count - 1) / 2) * gap
                    # (a row at a corner would hang off one edge: it's pushed in along that edge, keeping its line)
                    out.append((min(max(mx + math.cos(across) * k_ + math.cos(inward) * d, margin), ex - margin),
                                min(max(my + math.sin(across) * k_ + math.sin(inward) * d, margin), ey - margin)))
        return out

    def apart(out):
        return min(math.dist(a, b) for i, a in enumerate(out) for j, b in enumerate(out) if i < j and side[i] != side[j])
    tries = [draw() for _ in range(24)]
    return max(tries, key=lambda o: apart(o) + rng.uniform(0, 250))


def fits(teams, land='continent'):
    """The patterns this lineup can take on this land at all (whatever the dial): what a player may pick."""
    if not teams or len(teams) < 2:
        return ['facing']
    if len(teams) == 2 and teams[0] == teams[1]:
        out = [k for k, _ in LOOSE_TWO if not (teams[0] < 2 and k in ('staggered', 'crossed'))]
    elif len(teams) == 2:
        out = [k for k, _ in UNEVEN_TWO]
    else:
        out = [k for k, _ in (MANY if min(teams) >= 2 and len(set(teams)) == 1 else MANY_UNEVEN)]
    return [k for k in out if land == 'continent' or k != 'crossed']


def choose(starts, center, radius, teams, up, extent, seed, fair, land='continent', dial=60.0, want=None):
    """(pattern, starts) for a team game: `starts` the teams' arcs (symmetry.mirrored_positions, stretched); `fair` =
    the Fortress dial at Balanced or up (only point mirrors); `land` the landmass kind (crossed: open land only).
    want: the pattern the player picked (Base layout): taken at any dial where the lineup and land allow it (fits);
    when it can't be laid out on this map the arcs are kept (the pipeline says so)."""
    rng = random.Random(seed + 3320)
    if not teams or len(teams) < 2:
        return 'facing', list(starts)
    if len(teams) == 2 and teams[0] == teams[1]:
        menu = FAIR_TWO if fair else LOOSE_TWO
        if teams[0] < 2:
            menu = [(k, w) for k, w in menu if k not in ('staggered', 'crossed')]
        if land != 'continent':
            # coasts, bays, isthmuses and island realms shape their seas round each team's side of the map (landmass
            # _ring): teammates on opposite sides were cut off on islets of their own
            menu = [(k, w) for k, w in menu if k != 'crossed']
    elif len(teams) == 2:
        menu = UNEVEN_TWO if not fair else [(k, w) for k, w in UNEVEN_TWO if k != 'mixed']
    else:
        menu = MANY if min(teams) >= 2 and len(set(teams)) == 1 else MANY_UNEVEN
        # (camps on every landmass: a team keeps together, so a coast or bay shaped round its side never cuts it off)
    facing = FACING_LOW + (1 - FACING_LOW) * min(max((dial - 50.0) / 40.0, 0.0), 1.0)
    # camps fade out toward Mirror and are gone there: they unfold the copied land (pipeline), and Mirror is copies
    camps = min(max((90.0 - dial) / 40.0, 0.0), 1.0)
    menu = [(k, w * (facing if k == 'facing' else camps if k == 'camps' else 1.0)) for k, w in menu]
    menu = [(k, w) for k, w in menu if w > 0]
    kinds = [k for k, _ in menu]
    pick = FORCE if FORCE in kinds else odds.draw('team_layout', kinds, [w for _, w in menu], rng)
    if want in fits(teams, land):
        pick, menu = want, [(want, 1.0)]
    side = [t for t, size in enumerate(teams) for _ in range(size)]
    closest = min((math.dist(a, b) for i, a in enumerate(starts) for j, b in enumerate(starts)
                   if i < j and side[i] != side[j]), default=ENEMY_GAP)
    ex, ey = extent
    margin = min(MARGIN, .97 * min(min(x, ex - x, y, ey - y) for x, y in starts))   # as far in as the arcs, or 1,300
    left = [(k, w) for k, w in menu if k != 'facing']
    while True:
        out = _try(pick, starts, center, radius, teams, up, rng, extent, margin, closest,
                   tries=60 if pick == want else 4)
        if out is not None:
            return pick, out
        # the pattern drawn doesn't fit this map: another of the menu's by the same odds, the arcs only when none fits
        left = [(k, w) for k, w in left if k != pick]
        if not left or FORCE:
            return 'facing', list(starts)
        pick = odds.draw('team_layout_next', [k for k, _ in left], [w for _, w in left], rng)


def _try(pick, starts, center, radius, teams, up, rng, extent, margin, closest, tries=4):
    """The bases in pattern `pick`, or None when every try crowds or leaves the map: four by chance, many more for
    one the player picked (a few ms; at four, team camps were refused on 3 maps of 5, 2026-12-25)."""
    for _ in range(tries):
        if pick == 'front':
            out = _front(center, radius, teams, up, rng, extent, margin)
        elif pick == 'staggered':
            out = _staggered(starts, center, teams, rng, extent, margin)
        elif pick == 'corners':
            out = _corners(center, teams, up, rng, extent, margin)
        elif pick == 'crossed':
            out = _crossed(center, radius, teams, up, rng)
        elif pick == 'camps':
            out = _camps(center, teams, up, rng, extent, margin)
        elif pick == 'mixed':
            out = _mixed(starts, center, radius, teams, up, rng, extent, margin)
        else:
            return list(starts)
        if _ok(out, teams, extent, closest, margin):
            return out
    return None
