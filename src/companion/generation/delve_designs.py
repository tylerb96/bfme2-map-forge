"""Whole floor plans for a delving (owner 2026-12-25: "So much circularity ... why does every underground map sort of look
the same? ... Every base is like a lobe all the time").

Until then every delving was one recipe - a round room for each base, smaller rooms stuck to it, tunnels to a hub - and
its "layouts" only changed the tunnels; a dwarf hall was that wheel cut to square tiles. Here a delving is drawn whole,
the bases standing inside it. A dwarf plan is architecture: laid out about an axis, in balance, on the masonry's own
tiles. A cave is geology: a gorge, slots along a fault, one vast vault. Each drawing is tried for play before it is
used: room for farms round every base, enemies apart, no single way between neighbours.

choose() gives a Plan (floor mask on cells of R, starts, maybe a chasm) or None: then underground.build digs as before."""
import math
import random

import numpy as np

R = 50.0          # a drawing's cell
T = 100.0         # a masonry tile (dwarf_halls.TILE)
FARMS_LEAST = 6   # of the 12 spots tried round a base, this many clear
FOES_APART = {2: 2600.0, 3: 2400.0, 4: 2300.0, 5: 2200.0, 6: 2050.0, 7: 1950.0, 8: 1850.0}   # by players
MATES_APART = 1450.0
CHANCE = .88      # of a delving being drawn whole (the rest: the old rooms and tunnels)
FORCE = None      # tests: this plan
WORKS = .5        # of finished halls with a mine still being worked beside them
DIG = None        # tests: that chance


def noise(x, y, scale, rng, octaves=3):
    out, amp, tot = np.zeros_like(x), 1.0, 0.0
    for o in range(octaves):
        for _ in range(4):
            a, b, p = rng.uniform(0, math.tau), rng.uniform(0, math.tau), rng.uniform(0, math.tau)
            f = rng.uniform(.75, 1.3) / scale * 2 ** o
            bend = 1.7 * np.sin(math.tau * f * .6 * (x * math.cos(b) + y * math.sin(b)))
            out += amp * np.sin(math.tau * f * (x * math.cos(a) + y * math.sin(a)) + p + bend)
        tot += amp * 2
        amp *= .5
    return out / tot


def q(v):
    return round(v / T) * T


class Plan:
    """A drawing: `f` the floor, `deep` a chasm in it (its crossings are the `ways` over it), `starts` the bases."""

    def __init__(self, E):
        self.E = E
        k = int(E / R)
        a = (np.arange(k) + .5) * R
        self.x, self.y = np.meshgrid(a, a)
        self.f = np.zeros(self.x.shape, bool)
        self.deep = None
        self.starts, self.name, self.kind, self.ways = [], '', '', []
        self.middle, self.great = (E / 2, E / 2), 0.0
        self.rooms = []           # (middle u, v, width, height, kind): chambers cut in the rock between the halls
        self.rows, self.inlay = [], []          # lines of great columns; gold lines let into the floor
        self.lift = np.zeros(self.x.shape)      # how far the floor stands over the lowest
        self.raw = np.zeros(self.x.shape, bool)      # the part of the floor still being dug: rough rock, no masonry
        self.fold = None          # a Mirror map's sides: whatever one gets, each gets (open_ground)
        self.digs = []            # the galleries' middles there (a mine's tracks run down them)

    # --- a mason's shapes ---
    def rect(self, u0, v0, u1, v1, on=True):
        self.f[(self.x >= min(u0, u1)) & (self.x <= max(u0, u1)) & (self.y >= min(v0, v1)) & (self.y <= max(v0, v1))] = on

    def box(self, u, v, w, h=None, on=True):
        h = h or w
        self.rect(u - w / 2, v - h / 2, u + w / 2, v + h / 2, on)

    def octa(self, u, v, w, cut=.3, on=True):
        a, b = np.abs(self.x - u), np.abs(self.y - v)
        self.f[(a <= w / 2) & (b <= w / 2) & (a + b <= w * (1 - cut))] = on

    def bar(self, p, r, w, square=True):
        L = math.dist(p, r)
        ux, uy = (r[0] - p[0]) / L, (r[1] - p[1]) / L
        a = (self.x - p[0]) * ux + (self.y - p[1]) * uy
        b = np.abs((self.y - p[1]) * ux - (self.x - p[0]) * uy)
        e = w / 2 if square else 0
        self.f[(a >= -e) & (a <= L + e) & (b <= w / 2)] = True

    def pier(self, u, v, size=200.0):
        """A great pier of living rock, on whole tiles."""
        u0, v0 = q(u - size / 2), q(v - size / 2)
        self.rect(u0 + 1, v0 + 1, u0 + size - 1, v0 + size - 1, False)

    def tidy(self):
        from companion.generation import dwarf_halls
        k = int(T / R)
        h = self.f.shape[0] // k * k
        g = (self.f & ~self.raw)[:h, :h].reshape(h // k, k, h // k, k).mean((1, 3)) >= .5
        g = dwarf_halls.clean(g, floor=2, rock=2)
        cut = np.zeros_like(self.f)
        cut[:h, :h] = np.kron(g, np.ones((k, k), bool))
        self.raw &= ~cut
        self.f = cut | self.raw

    def alike(self):
        """The ways of turning the drawing over that leave it as it was."""
        return [s for s, _ in self._turns()]

    def _turns(self):
        """alike(), each with what it does to a point."""
        E = self.E
        every = ((lambda a: a[::-1], lambda z: (z[0], E - z[1])), (lambda a: a[:, ::-1], lambda z: (E - z[0], z[1])),
                 (lambda a: a[::-1, ::-1], lambda z: (E - z[0], E - z[1])),
                 (lambda a: np.rot90(a, 1), lambda z: (z[1], E - z[0])), (lambda a: np.rot90(a, 3), lambda z: (E - z[1], z[0])))
        return [(s, f) for s, f in every if (s(self.f) == self.f).mean() > .985]

    def dig(self, rng, exact=False):
        """A mine still being worked beside the finished halls (owner 2026-12-25: "Doesn't always have to be all perfect"):
        rough galleries driven through the rock from one hall to another, or a quarter of the halls not yet squared off."""
        turns = self.alike() if exact else []
        for work in rng.sample((self._galleries, self._unfinished), 2):
            if work(rng, turns):
                return True
        return False

    def _galleries(self, rng, turns):
        from companion.generation.terrain import distance_to
        far = np.min([np.hypot(self.x - u, self.y - v) for u, v in self.starts], axis=0)
        lip = self.f & (distance_to(~self.f) * R < 130) & (far > 1000)
        spots = [(float(self.x[r, c]), float(self.y[r, c])) for r, c in zip(*np.nonzero(lip))]
        if len(spots) < 2:
            return False

        def rock(a, b):
            z = [(a[0] + (b[0] - a[0]) * i / 13, a[1] + (b[1] - a[1]) * i / 13) for i in range(1, 13)]
            return sum(not self.f[int(v / R), int(u / R)] for u, v in z) / 12
        best = None
        for _ in range(500):
            a, b = rng.choice(spots), rng.choice(spots)
            d = math.dist(a, b)
            if 1100 < d < 4200 and (share := rock(a, b)) > .6:
                worth = share * min(d, 3000) * rng.uniform(.75, 1)
                if best is None or worth > best[0]:
                    best = (worth, a, b)
        if best is None:
            return False
        _, a, b = best
        d, n = math.dist(a, b), 2 if math.dist(a, b) < 2200 else 3
        nx, ny = -(b[1] - a[1]) / d, (b[0] - a[0]) / d
        joints = [(a[0] + (b[0] - a[0]) * (i + 1) / (n + 1) + nx * o, a[1] + (b[1] - a[1]) * (i + 1) / (n + 1) + ny * o)
                  for i in range(n) for o in [rng.uniform(-.16, .16) * d]]
        self.digs = [[a, *joints, b]]
        inside = self.along(self.digs[0], 210)
        for i, z in enumerate(joints):
            wide = rng.uniform(300, 560)                       # a cavern where the ore was good
            inside = np.maximum(inside, wide - np.hypot(self.x - z[0], (self.y - z[1]) * rng.uniform(.8, 1.3)))
            if wide > 380:
                self.rooms.append((z[0], z[1], wide * 1.2, wide * 1.2, 'mine'))
            for _ in range(rng.randint(1, 2)):                 # and a heading that goes nowhere yet
                h, run = rng.uniform(0, math.tau), rng.uniform(550, 950)
                e = (z[0] + run * math.cos(h), z[1] + run * math.sin(h))
                if 500 < min(e) and max(e) < self.E - 500 and rock(z, e) > .8:
                    self.digs.append([z, e])
                    inside = np.maximum(inside, self.along([z, e], 170))
        new = inside + 90 * noise(self.x, self.y, 620, rng) + 40 * noise(self.x, self.y, 260, rng) > 0
        new &= (self.edge() > 450) & (far > 950)
        if self.deep is not None:
            new &= distance_to(self.deep) * R > 300
        if (new & ~self.f).sum() * R * R < 9e5:                # (a crack through a thin wall is no mine)
            self.digs, self.rooms = [], [z for z in self.rooms if z[4] != 'mine']
            return False
        rooms, digs = list(self.rooms), list(self.digs)
        for s in turns:
            new = new | s(new)
        if turns:                                              # (the other side's the same: tracks and rooms too)
            flips = [f for _, f in self._turns()]
            self.digs += [[f(z) for z in line] for f in flips for line in digs]
            self.rooms += [(*f(r_[:2]), *r_[2:]) for f in flips for r_ in rooms]
        self.raw |= new & ~self.f
        self.f |= new
        return True

    def tracks(self):
        """Where a mine's tracks would run through workings that were drawn as an area: from end to end of each."""
        from companion.generation import delve_plan
        from companion.generation.terrain import distance_to
        k = int(T / R)
        size = self.f.shape[0] // k * k
        ok = self.f[:size, :size].reshape(size // k, k, size // k, k).mean((1, 3)) > .9
        raw = self.raw[:size, :size].reshape(size // k, k, size // k, k).mean((1, 3)) > .6
        cost = np.where(ok, np.where(raw, 1.0, 3.0) + 2.0 * np.clip(3 - distance_to(~ok), 0, 3), np.inf)
        left = raw & ok & (distance_to(~ok) >= 2)
        for _ in range(5):
            at = np.argwhere(left)
            if len(at) < 12:
                break
            a = at[0]
            for _ in range(2):                                 # (the far end, and the far end from there)
                b, a = a, at[int(np.argmax(((at - a) ** 2).sum(1)))]
            path = delve_plan._astar(cost, tuple(int(v) for v in a), tuple(int(v) for v in b)) if math.dist(a, b) >= 7 else None
            if not path:
                left[tuple(a)] = False
                continue
            line = path[::5] + ([path[-1]] if (len(path) - 1) % 5 else [])
            self.digs.append([((c + .5) * T, (r + .5) * T) for r, c in line])
            for r, c in path:
                left[max(0, r - 9):r + 10, max(0, c - 9):c + 10] = False

    def _unfinished(self, rng, turns):
        from companion.generation.terrain import distance_to
        if self.deep is not None:
            return False
        far = np.min([np.maximum(np.abs(self.x - u), np.abs(self.y - v)) for u, v in self.starts], axis=0)     # (square halls)
        h = rng.uniform(0, math.tau)
        s = (self.x - self.E / 2) * math.cos(h) + (self.y - self.E / 2) * math.sin(h) + 520 * noise(self.x, self.y, 2000, rng)
        if turns:                                              # (balanced: the middle is what they haven't finished)
            bend = noise(self.x, self.y, 1500, rng)
            for z in turns:
                bend = bend + z(noise(self.x, self.y, 1500, rng))
            a, b = np.abs(self.x - self.E / 2), np.abs(self.y - self.E / 2)
            k_ = rng.uniform(.45, 1)
            s = -np.maximum(a, k_ * b) - 900 * sum((z(bend) for z in turns), bend) / (1 + len(turns))
        part = s > np.quantile(s[self.f], 1 - rng.uniform(.22, .4))
        for z in turns:
            part = part | z(part)
        part &= far > 1000
        if (part & self.f).sum() < .1 * self.f.sum():
            return False
        d = np.where(self.f, distance_to(~self.f) - .5, .5 - distance_to(self.f)) * R
        rough = d + 70 + 210 * noise(self.x, self.y, 700, rng) + 60 * noise(self.x, self.y, 280, rng) > 0
        for z in turns:
            rough = rough | z(rough)
        self.raw = part & rough & (self.edge() > 430)
        self.f = (self.f & ~part) | self.raw
        return True

    def hollow(self, rng, most=10):
        """Chambers in the rock between the halls - tombs, forges, guard rooms - each entered by a door or two, so a block
        of rock is something to go into, and a way through it a flank. Where the plan is balanced so are they."""
        from companion.generation import dwarf_halls
        k = int(T / R)
        n = self.f.shape[0] // k
        block = lambda a: a[:n * k, :n * k].reshape(n, k, n, k).any((1, 3))                                # noqa: E731
        tiles, dug = block(self.f & ~self.raw), block(self.raw)
        turns = self.alike()
        inside = np.zeros_like(tiles)
        inside[4:n - 4, 4:n - 4] = True
        sizes = [(w, h) for w in (12, 10, 8, 7, 6, 5) for h in (12, 10, 8, 7, 6, 5) if max(w, h) <= 2.1 * min(w, h)]
        rng.shuffle(sizes)
        sizes.sort(key=lambda s: -min(s) + rng.uniform(0, 3))
        for h, w in sizes:
            if len(self.rooms) >= most:
                break
            # where a room and two tiles of wall all round it are rock
            rock = np.cumsum(np.cumsum(np.pad((~tiles & ~dug & inside).astype(int), ((1, 0), (1, 0))), 0), 1)
            H, W = h + 4, w + 4
            full = rock[H:, W:] - rock[:-H, W:] - rock[H:, :-W] + rock[:-H, :-W] == H * W
            spots = list(zip(*np.nonzero(full)))
            rng.shuffle(spots)
            for r, c in spots[:12]:
                r0, c0 = r + 2, c + 2
                doors = []
                rm, cm = r0 + h // 2, c0 + w // 2
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    r1, c1 = (r0 + h if dr > 0 else r0 - 1 if dr else rm), (c0 + w if dc > 0 else c0 - 1 if dc else cm)
                    for d in range(9):
                        a, b = r1 + dr * d, c1 + dc * d
                        if not (1 <= a < n - 1 and 1 <= b < n - 1):
                            break
                        three = tiles[a - 1:a + 2, b] if dc else tiles[a, b - 1:b + 2]
                        if three.all():
                            doors.append((d, dr, dc, r1, c1))
                            break
                        if three.any():
                            break
                if not doors:
                    continue
                doors.sort()
                keep = doors[:1] + [z for z in doors[1:] if (z[1], z[2]) == (-doors[0][1], -doors[0][2])][:1]
                if len(keep) < 2 and len(doors) > 1 and rng.random() < .6:
                    keep = doors[:2]
                new = np.zeros_like(tiles)
                new[r0:r0 + h, c0:c0 + w] = True
                if min(h, w) >= 8 and rng.random() < .6:                      # its corners cut: an octagon
                    for i, j in ((0, 0), (0, 1), (1, 0)):
                        for a in (r0 + i, r0 + h - 1 - i):
                            for b in (c0 + j, c0 + w - 1 - j):
                                new[a, b] = False
                for d, dr, dc, r1, c1 in keep:
                    for e in range(d + 1):
                        a, b = r1 + dr * e, c1 + dc * e
                        if dc:
                            new[a - 1:a + 2, b] = True
                        else:
                            new[a, b - 1:b + 2] = True
                kind = rng.choices(('tomb', 'guard', 'forge', 'store'), weights=(.3, .25, .25, .2))[0]
                done = []
                for s in [lambda a: a] + turns:
                    m = s(new)
                    if any((m & o).any() for o in done):
                        continue
                    room = np.zeros_like(tiles)
                    room[r0:r0 + h, c0:c0 + w] = True
                    rr, cc = np.nonzero(s(room))
                    if done and (tiles & s(room)).any():
                        continue
                    done.append(m)
                    self.rooms.append(((cc.mean() + .5) * T, (rr.mean() + .5) * T, (np.ptp(cc) + 1) * T, (np.ptp(rr) + 1) * T, kind))
                for m in done:
                    tiles |= m
                break
        tiles = dwarf_halls.clean(tiles, floor=2, rock=2)
        cut = np.zeros_like(self.f)
        cut[:n * k, :n * k] = np.kron(tiles, np.ones((k, k), bool))
        self.raw &= ~cut
        self.f = cut | self.raw

    def raise_(self, d, rise, over=300.0):
        """The floor `rise` higher where the distance d is past `over`, a slope between 0 and `over`."""
        self.lift = self.lift + rise * np.clip(d / over, 0, 1)

    def lift_at(self, x, y):
        k = self.lift.shape[0]
        u, v = np.clip(x / R - .5, 0, k - 1.001), np.clip(y / R - .5, 0, k - 1.001)
        i, j = v.astype(int), u.astype(int)
        a, b, z = v - i, u - j, self.lift
        return (z[i, j] * (1 - a) + z[i + 1, j] * a) * (1 - b) + (z[i, j + 1] * (1 - a) + z[i + 1, j + 1] * a) * b

    # --- water's and goblins' ---
    def edge(self):
        return np.minimum(np.minimum(self.x, self.E - self.x), np.minimum(self.y, self.E - self.y))

    def rough(self, d, rng, amp=260, scale=1300):
        """The floor where the distance `d` is above 0, its walls bent like worn stone."""
        self.f = (d + amp * noise(self.x, self.y, scale, rng) + 45 * noise(self.x, self.y, 380, rng)) > 0
        self.rim(rng)

    def rim(self, rng):
        self.f &= self.edge() + 90 * noise(self.x, self.y, 700, rng) > 480

    def along(self, pts, w):
        """How far inside a way of half-width w along pts."""
        d = np.full(self.x.shape, -1e9)
        for a, b in zip(pts, pts[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = np.clip(((self.x - a[0]) * dx + (self.y - a[1]) * dy) / (dx * dx + dy * dy or 1), 0, 1)
            d = np.maximum(d, w - np.hypot(self.x - a[0] - t * dx, self.y - a[1] - t * dy))
        return d

    def yards(self, rng, r=860):
        """Ground for a town where a base stands, its edge as uneven as the rest."""
        for u, v in self.starts:
            self.f |= np.hypot(self.x - u, self.y - v) < r * (.88 + .24 * noise(self.x, self.y, 900, rng))

    def settle(self, rng, n, sides, clear=480):
        """The bases where the cave stands widest and enemies furthest apart."""
        from companion.generation.terrain import distance_to
        room = distance_to(~self.f) * R
        pts = [(float(self.x[r, c]), float(self.y[r, c])) for r in range(6, self.f.shape[0] - 6, 5)
               for c in range(6, self.f.shape[1] - 6, 5) if room[r, c] > clear and self.edge()[r, c] > 1050]
        if len(pts) < n:
            return False
        self.starts = spread(pts, n, sides, rng, self)
        return True


    # --- what underground.build reads ---
    def _smooth_at(self, mask, x, y):
        """mask on the map's own cells: its outline smoothed (a coarse drawing's steps are no cave wall)."""
        from companion.generation.terrain import distance_to
        d = np.where(mask, distance_to(~mask) - .5, .5 - distance_to(mask))
        k = mask.shape[0]
        u, v = np.clip(x / R - .5, 0, k - 1.001), np.clip(y / R - .5, 0, k - 1.001)
        i, j = v.astype(int), u.astype(int)
        a, b = v - i, u - j
        s = (d[i, j] * (1 - a) + d[i + 1, j] * a) * (1 - b) + (d[i, j + 1] * (1 - a) + d[i + 1, j + 1] * a) * b
        return (s > 0) & (x > 0) & (y > 0) & (x < self.E) & (y < self.E)

    def floor_at(self, x, y):
        return self._smooth_at(self.f, x, y)

    def raw_at(self, x, y):
        return self._smooth_at(self.raw, x, y) if self.raw.any() else np.zeros(x.shape, bool)

    def deep_at(self, x, y):
        return self._smooth_at(self.deep, x, y)

    def _crossable(self):
        ok = self.f.copy()
        if self.deep is not None:
            ok &= ~self.deep
            for w in self.ways:
                ok |= self.along(w, 150) > 0
        return ok

    def routes(self, teams):
        """The ways an army takes between neighbouring enemies, down the middle of the floor: what the tracks, carpets and
        dressing follow. A chasm's crossings first."""
        from companion.generation import delve_plan, dwarf_halls, flowmeasure
        from companion.generation.terrain import chaikin, distance_to
        k = int(T / R)
        size = self.f.shape[0] // k * k
        ok = self._crossable()[:size, :size].reshape(size // k, k, size // k, k).mean((1, 3)) > .9
        room = distance_to(~ok)
        cost = np.where(ok, 1.0 + 2.0 * np.clip(4 - room, 0, 3), np.inf)
        out = [list(w) for w in self.ways]
        n = len(self.starts)
        tid = flowmeasure.team_ids(n, teams)
        pairs = flowmeasure.pairs_of(self.starts, tid)
        for i, j in pairs:
            a, b = (tuple(int(v / T) for v in self.starts[z][::-1]) for z in (i, j))
            cost[a] = cost[b] = 1.0
            path = dwarf_halls._route(cost, a, b) if self.kind == 'dwarf' else delve_plan._astar(cost, a, b)
            if not path:
                continue
            pts = [((c + .5) * T, (r + .5) * T) for r, c in path]
            if self.kind == 'dwarf':
                pts = [pts[0]] + [pts[z] for z in range(1, len(pts) - 1) if (pts[z][0] - pts[z - 1][0], pts[z][1] - pts[z - 1][1])
                                  != (pts[z + 1][0] - pts[z][0], pts[z + 1][1] - pts[z][1])] + [pts[-1]]
            else:
                pts = chaikin([pts[0]] + pts[3:-3:4] + [pts[-1]], 2)
            out.append(pts)
        return out

    def open_ground(self, most):
        """The widest floor away from the bases: [(middle, radius, nearest base)] - ground worth taking."""
        from companion.generation.terrain import distance_to
        room = distance_to(~self._crossable()) * R
        far = np.min([np.hypot(self.x - u, self.y - v) for u, v in self.starts], axis=0)
        room = np.where(far > 1350, room, 0)
        out, twins = [], []
        if self.fold:
            turns = [f for _, f in self._turns()]
            home = lambda z: min(range(len(self.starts)), key=lambda i: math.dist(z, self.starts[i]))        # noqa: E731
            fits = [f for f in turns if all(math.dist(f(z), self.starts[home(f(z))]) < 160 and home(f(z)) != i
                                            for i, z in enumerate(self.starts))]
            side = len(self.starts) // self.fold
            fits = [f for f in fits if all(home(f(z)) // side != i // side for i, z in enumerate(self.starts))]
            twins = fits[-3:] if self.fold == 4 else fits[:1]
        while len(out) + len(twins) < most:
            r, c = np.unravel_index(int(np.argmax(room)), room.shape)
            wide = float(room[r, c])
            if wide < 330:
                break
            here = (float(self.x[r, c]), float(self.y[r, c]))
            every = [here] + [f(here) for f in twins]
            apart = min([math.dist(a, b) for i, a in enumerate(every) for b in every[:i]] or [1e9])
            for at in every:
                if apart > 1100:                 # (ground on the line between the sides is no one's)
                    out.append((at, min(wide, 750.0), min(range(len(self.starts)), key=lambda i: math.dist(at, self.starts[i]))))
                room = np.where(np.hypot(self.x - at[0], self.y - at[1]) > (1300 if apart > 1100 else 500), room, 0)
        return out


def groups(n, sides):
    out, k = [], 0
    for s in sides or [1] * n:
        out.append(list(range(k, k + s)))
        k += s
    return out


def spread(pts, n, sides, rng, p, tries=60, steps=260):
    """Bases on some of `pts`: enemies far apart, mates a hall's length, the floor shared evenly. A few dozen draws, the
    best three of them bettered one base at a time."""
    E = p.E
    side = [k for k, s in enumerate(sides or [1] * n) for _ in range(s)]
    foes, mates = FOES_APART.get(n, 1850.0) * 1.08, MATES_APART * 1.05
    rows, cols = np.nonzero(p.f)
    some = np.random.default_rng(rng.randrange(1 << 30)).integers(len(rows), size=min(len(rows), 400))
    fx, fy = p.x[0, cols[some]], p.y[rows[some], 0]

    def apart(at):
        return min([min(math.dist(at[i], at[j]) / (mates if side[i] == side[j] else foes), 1.0)
                    for i in range(n) for j in range(i)])

    def off(at):
        near = np.argmin([(fx - u) ** 2 + (fy - v) ** 2 for u, v in at], axis=0)
        return float(np.abs(np.bincount(near, minlength=n) * n / len(fx) - 1).max())
    found = []
    for _ in range(tries):
        at = rng.sample(pts, n)
        if sides:
            a = rng.uniform(0, math.tau)
            if len(sides) == 2:
                at.sort(key=lambda z: z[0] * math.cos(a) + z[1] * math.sin(a))
            else:
                at.sort(key=lambda z: (math.atan2(z[1] - E / 2, z[0] - E / 2) - a) % math.tau)
        found.append((apart(at), at))
    found.sort(key=lambda z: -z[0])
    best = None
    for near, at in found[:3]:
        worth = 3 * near - off(at)
        for _ in range(steps):
            i = rng.randrange(n)
            new = at[:i] + [rng.choice(pts)] + at[i + 1:]
            d = apart(new)
            if len(set(new)) < n or 3 * d <= worth:          # (evenness only takes away: no need to work it out)
                continue
            w = 3 * d - off(new)
            if w > worth:
                at, worth = new, w
        if best is None or worth > best[0]:
            best = (worth, at)
    return best[1]


def seat(p, n, sides, one, other):
    """Two rows of places handed to the sides: a row each for two sides, else going round."""
    S = [None] * n
    a, b = groups(n, sides) if sides and len(sides) == 2 else (list(range((n + 1) // 2)), list(range((n + 1) // 2, n))[::-1])
    for row, places in ((a, one), (b, other)):
        for i, at in zip(row, places(len(row))):
            S[i] = at
    p.starts = S


# ---------------------------------------------------------------- the dwarves' halls

def nave(p, rng, n, sides):
    """A great nave between rows of piers, an apse at each end, side chapels behind gateways of three openings, and
    vestry ways from chapel to chapel."""
    E, c, m = p.E, p.E / 2, 500
    W = q(rng.uniform(1500, 2000))
    p.rect(m + 300, c - W / 2, E - m - 300, c + W / 2)
    for u in (m + W * .45, E - m - W * .45):
        p.octa(u, c, W * .98)
    gates = []

    def row(sg):
        def places(cnt):
            out, full, d = [], E - 2 * m, c - W / 2 - m
            for j in range(cnt):
                u = m + full * (j + .5) / cnt
                w = q(min(2000, full / cnt - (900 if full / cnt > 2500 else 300)))
                p.rect(u - w / 2, c + sg * (W / 2 - 100), u + w / 2, c + sg * (W / 2 + d))
                out.append((u, c + sg * (W / 2 + d * .55)))
                if w > 1300:
                    gates.extend((u + s * w * .32, c + sg * (W / 2 + 100)) for s in (-1, 1))
            for j in range(cnt - 1):
                u = m + full * (j + 1) / cnt
                p.rect(u - 300, c + sg * (W / 2 + d * .62), u + 300, c + sg * (W / 2 + d * .62 + 400))
            if cnt == 1:
                for s in (-1, 1):
                    p.rect(c + s * 900, c + sg * (W / 2 + d * .45), c + s * 1500, c + sg * (W / 2 + d * .45 + 400))
                    p.rect(c + s * 1300, c + sg * (W / 2 - 100), c + s * 1700, c + sg * (W / 2 + d * .45 + 400))
            return out
        return places
    seat(p, n, sides, row(1), row(-1))
    for g in gates:
        p.pier(*g)
    step = rng.choice((600, 700, 800))
    k = int((E - 2 * m - W * 1.5) / 2 // step)
    for j in range(-k, k + 1):
        for s in (-1, 1):
            p.pier(c + j * step, c + s * W * .24)
    p.great = 0.0
    a, b = m + W * .5, E - m - W * .5
    for s in (-1, 1):
        p.rows.append(((a, c + s * W * .4), (b, c + s * W * .4)))
        p.inlay += [((a, c + s * W * z), (b, c + s * W * z)) for z in (.1, .14)]
    if rng.random() < .75:                       # the chapels a flight above the nave
        p.raise_(np.abs(p.y - c) - W / 2 + 50, rng.uniform(30, 50))


def procession(p, rng, n, sides):
    """Gate to gate: a forecourt, a causeway hall, the octagon of the throne ringed with piers, and the same again; a
    long gallery with buttressed walls down either side."""
    E, c, m = p.E, p.E / 2, 450
    O, w, D = q(E * rng.uniform(.33, .4)), q(rng.uniform(900, 1200)), 2000
    p.octa(c, c, O)
    piers = []

    def end(sg):
        def places(cnt):
            wd = q(min(E - 2 * m, 1900 * cnt))
            p.rect(c - wd / 2, c + sg * (E / 2 - m), c + wd / 2, c + sg * (E / 2 - m - D))
            p.rect(c - w / 2, c, c + w / 2, c + sg * (E / 2 - m - D + 200))
            for j in range(cnt - 1):
                u = c - wd / 2 + wd * (j + 1) / cnt
                piers.extend(((u, c + sg * (E / 2 - m - 200), 300.), (u, c + sg * (E / 2 - m - D + 300), 300.)))
            return [(c - wd / 2 + wd * (j + .5) / cnt, c + sg * (E / 2 - m - D / 2)) for j in range(cnt)]
        return places
    seat(p, n, sides, end(1), end(-1))
    g = 700
    x = E / 2 - m - g / 2
    for s in (-1, 1):
        p.rect(c + s * (x - g / 2), m, c + s * (x + g / 2), E - m)
        p.rect(c, c - 250, c + s * x, c + 250)
        for v in (m + 350, E - m - 350):
            p.rect(c, v - 250, c + s * x, v + 250)
        for i in range(int((E - 2 * m) // 900)):
            piers.append((c + s * (x + g / 2 - 100), m + 450 + 900 * i, 200.))
    for i in range(8):
        a = (i + .5) * math.pi / 4
        piers.append((c + O * .3 * math.cos(a), c + O * .3 * math.sin(a), 200.))
    for z in piers:
        p.pier(*z)
    p.great = O / 2
    a, b = np.abs(p.x - c), np.abs(p.y - c)      # the throne's octagon stands over everything, its ways climbing to it
    p.raise_(O / 2 + 350 - np.maximum(np.maximum(a, b), (a + b) / 1.4), rng.uniform(35, 60), 350.0)
    for s in (-1, 1):
        for e in (-1, 1):
            p.inlay.append(((c + e * w * .3, c + s * O / 2), (c + e * w * .3, c + s * (E / 2 - m - D + 300))))
            p.rows.append(((c + e * w * .42, c + s * (O / 2 + 150)), (c + e * w * .42, c + s * (E / 2 - m - D - 50))))
            p.rows.append(((c + s * (x + 180), c + e * 500), (c + s * (x + 180), c + e * (E / 2 - m - 300))))


def wards(p, rng, n, sides):
    """Walls within walls: a broad outer ward with buttresses, an inner ring, a pillared citadel; gates never in line."""
    E, c, m = p.E, p.E / 2, 450
    o = E / 2 - m
    w = 1500 if E > 6000 else 1300
    p.box(c, c, 2 * o)
    i1 = o - w
    p.box(c, c, 2 * i1, on=False)
    i1 -= 300
    i2 = i1 - q(rng.uniform(600, 800)) - 300
    p.box(c, c, 2 * i1)
    if i2 > 500:
        p.box(c, c, 2 * (i2 + 300), on=False)
        p.box(c, c, 2 * i2)
    core = i2 if i2 > 500 else i1
    tilt = rng.choice((-1, 1))
    for ux, uy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        vx, vy = -uy, ux
        gates = [(o - w - 150, s * .55 * i1 + tilt * 150) for s in (-1, 1)] + ([(i2 + 150, 0.0)] if i2 > 500 else [])
        for r, of in gates:
            p.box(c + ux * r + vx * of, c + uy * r + vy * of, 600)
        for s in (-1, 1):
            p.pier(c + ux * (o - 150) + vx * s * o * .45, c + uy * (o - 150) + vy * s * o * .45, 300.)
    if core > 900:
        k = max(1, int(core // 700))
        for i in range(-k, k + 1):
            for j in range(-k, k + 1):
                if (i or j) and abs(i * 600) < core - 300 and abs(j * 600) < core - 300:
                    p.pier(c + i * 600, c + j * 600)
    ring = [(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]
    pick = {2: [0, 4], 3: [0, 2, 5], 4: [0, 2, 4, 6], 5: [0, 2, 3, 5, 7], 6: [0, 1, 2, 4, 5, 6], 7: range(7)}.get(n, range(8))
    r = o - w / 2 - 50
    p.starts = [(c + ring[k][0] * r, c + ring[k][1] * r) for k in pick]
    p.great = core
    far, rise = np.maximum(np.abs(p.x - c), np.abs(p.y - c)), rng.uniform(30, 50)
    p.raise_(i1 + 300 - far, rise)                # each ward stands over the one outside it
    if i2 > 500:
        p.raise_(i2 + 300 - far, rise)
    for s in (-1, 1):
        for a in (-1, 1):
            g = (i1 + i2 + 300) / 2 if i2 > 500 else o - 450
            p.rows += [((c + a * 450, c + s * g), (c + a * g, c + s * g)), ((c + s * g, c + a * 450), (c + s * g, c + a * g))]
        z = i1 - 160
        p.inlay += [((c - z, c + s * z), (c + z, c + s * z)), ((c + s * z, c - z), (c + s * z, c + z))]


RUNES = {        # strokes on a unit square, each cut as a great straight hall
    'M': (((.1, .05), (.1, .95)), ((.9, .05), (.9, .95)), ((.1, .95), (.5, .5)), ((.9, .95), (.5, .5))),
    'H': (((.12, .05), (.12, .95)), ((.88, .05), (.88, .95)), ((.12, .35), (.88, .65))),
    'N': (((.12, .05), (.12, .95)), ((.88, .05), (.88, .95)), ((.12, .85), (.88, .15))),
    'K': (((.2, .05), (.2, .95)), ((.2, .5), (.85, .95)), ((.2, .5), (.85, .05))),
    'X': (((.08, .08), (.92, .92)), ((.08, .92), (.92, .08)), ((.5, .1), (.5, .9))),
    'B': (((.15, .05), (.15, .95)), ((.15, .95), (.8, .72)), ((.8, .72), (.15, .5)), ((.15, .5), (.8, .28)), ((.8, .28), (.15, .05))),
    'Z': (((.08, .9), (.92, .9)), ((.92, .9), (.08, .1)), ((.08, .1), (.92, .1))),
    'O': (((.5, .04), (.96, .5)), ((.96, .5), (.5, .96)), ((.5, .96), (.04, .5)), ((.04, .5), (.5, .04)), ((.5, .04), (.5, .96)))}


def rune(p, rng, n, sides):
    """A dwarf rune, each stroke a great straight hall: seen from above, the mountain is signed. Narrow service galleries
    close the letter's open ends."""
    E, m, W = p.E, 1250, q(rng.uniform(1100, 1400))
    k = rng.choice(sorted(RUNES))
    L = [tuple((m + a[0] * (E - 2 * m), m + a[1] * (E - 2 * m)) for a in s) for s in RUNES[k]]
    for a, b in L:
        p.bar(a, b, W, square=a[0] == b[0] or a[1] == b[1])
    p.starts = spread([(a[0] + (b[0] - a[0]) * s / 12, a[1] + (b[1] - a[1]) * s / 12) for a, b in L for s in range(13)],
                      n, sides, rng, p)
    ends = [z for s in L for z in s]
    for z in set(ends):
        p.octa(*z, W * 1.35)
    for z in p.starts:
        p.octa(*z, 1900)
    x0, x1, y0, y1 = (f(z[i] for z in ends) for i, f in ((0, min), (0, max), (1, min), (1, max)))
    across = (((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)))
    up = (((x0, y0), (x0, y1)), ((x1, y0), (x1, y1)))
    for a, b in (across if k in 'HNMKX' else up if k in 'ZB' else ()):
        p.bar(a, b, 500)
    for a, b in L:
        c = int(math.dist(a, b) // 600)
        for s in range(1, c):
            z = (a[0] + (b[0] - a[0]) * s / c, a[1] + (b[1] - a[1]) * s / c)
            if min(math.dist(z, st) for st in p.starts) > 950:
                p.pier(*z)
        ux, uy = (b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)
        for s in (-1, 1):
            z = [(e[0] - uy * s * W * .34, e[1] + ux * s * W * .34) for e in (a, b)]
            p.rows.append(tuple(z))
            if abs(ux) < .02 or abs(uy) < .02:
                p.inlay.append(tuple((e[0] - uy * s * W * .22, e[1] + ux * s * W * .22) for e in (a, b)))


def quarters(p, rng, n, sides):
    """A city cut in the rock: avenues round blocks, some with a court inside entered by one arch, and squares with a
    great pier at each corner where the bases stand."""
    E, m = p.E, 450
    full, A, B = E - 2 * m, q(rng.uniform(700, 900)), 500
    U, V = ([q(m + full * z + (rng.uniform(-.05, .05) * full if 0 < z < 1 else 0)) for z in (0, 1 / 3, 2 / 3, 1)] for _ in 'uv')
    broad = rng.randint(1, 2), rng.randint(1, 2)
    for a, lines in enumerate((U, V)):
        for i, u in enumerate(lines):
            t = A if i == broad[a] else B
            lo = u if i == 0 else u - t if i == 3 else u - t / 2
            if a == 0:
                p.rect(lo, m, lo + t, E - m)
            else:
                p.rect(m, lo, E - m, lo + t)
    cells = [((U[i] + U[i + 1]) / 2, (V[j] + V[j + 1]) / 2, U[i + 1] - U[i], V[j + 1] - V[j]) for i in range(3) for j in range(3)]
    p.starts = spread([c[:2] for c in cells], n, sides, rng, p)
    for u, v, a, b in cells:
        if (u, v) in p.starts:
            p.box(u, v, a, b)
            for s in (-1, 1):
                for r in (-1, 1):
                    p.pier(u + s * a * .42, v + r * b * .42, 300.)
        elif rng.random() < .5:
            p.box(u, v, q(a * .42), q(b * .42))
            sx, sy = rng.choice(((0, 1), (0, -1), (1, 0), (-1, 0)))
            p.box(u + sx * a / 4, v + sy * b / 4, a / 2 if sx else 400, b / 2 if sy else 400)
        elif rng.random() < .5:
            p.octa(u, v, min(a, b) * .5)
            p.box(u, v, *((a, 400) if rng.random() < .5 else (400, b)))
    i, j = broad
    for s in (-1, 1):                             # the great avenues between columns
        p.rows += [((U[i] + s * A * .33, m + 200), (U[i] + s * A * .33, E - m - 200)), ((m + 200, V[j] + s * A * .33), (E - m - 200, V[j] + s * A * .33))]
        p.inlay += [((U[i] + s * A * .15, m + 200), (U[i] + s * A * .15, E - m - 200)), ((m + 200, V[j] + s * A * .15), (E - m - 200, V[j] + s * A * .15))]


def ziggurat(p, rng, n, sides):
    """Tiers: long pillared halls one above another, each broader or narrower than the last, broad stairs between."""
    E, m, gap = p.E, 450, 300
    t = 3
    h, c = (E - 2 * m - (t - 1) * gap) / t, E / 2
    shape = rng.choice(('up', 'waist', 'diamond'))
    wide, cand = [], []
    for r in range(t):
        z = r / (t - 1)
        f = dict(up=1 - .42 * z, waist=.62 + .38 * abs(2 * z - 1), diamond=1 - .38 * abs(2 * z - 1))[shape]
        w, v = q((E - 2 * m) * f), m + r * (h + gap) + h / 2
        wide.append(w)
        p.box(c, v, w, h)
        k = max(1, int(w // 1900))
        cand += [(c - w / 2 + w * (j + .5) / k, v) for j in range(k)]
    if len(cand) < n:
        return False
    p.starts = spread(cand, n, sides, rng, p)
    for r in range(t - 1):
        v, w = m + r * (h + gap) + h + gap / 2, min(wide[r], wide[r + 1])
        for s in ((-1, 1) if r % 2 == 0 else (-1, 0, 1)):
            p.box(c + s * (w / 2 - 500), v, 700 if s else 500, gap + 300)
    for r in range(t):
        v, k = m + r * (h + gap) + h / 2, int((wide[r] / 2 - 300) // 800)
        for j in range(-k, k + 1):
            for s in (-.36, .36):
                if min(math.dist((c + j * 800, v + s * h), z) for z in p.starts) > 450:
                    p.pier(c + j * 800, v + s * h)
        for s in (-.14, .14):
            p.inlay.append(((c - wide[r] / 2 + 250, v + s * h), (c + wide[r] / 2 - 250, v + s * h)))
        if r:                                     # each tier a flight above the last
            p.raise_(p.y - (v - h / 2 - gap), 48.0 if shape == 'up' else 40.0)
    if shape != 'up' and t % 2:                   # ...or climbing to the middle one from either end
        top = p.lift.max()
        p.lift = np.minimum(p.lift, top - p.lift) * (2 if rng.random() < .5 else 1)


def chasm(p, rng, n, sides):
    """Two halls face each other over the deep; a few narrow spans between, a row of piers along each lip."""
    E, c, m = p.E, p.E / 2, 450
    gap = rng.choice((400, 400, 500))         # (as wide as the game's stone bridges span)
    d = (E - 2 * m - gap) / 2
    p.rect(m, m, E - m, E - m)
    walls = []

    def half(sg):
        def places(cnt):
            for j in range(cnt - 1):
                u = m + (E - 2 * m) * (j + 1) / cnt
                walls.append((u, c + sg * (gap / 2 + 750), c + sg * (gap / 2 + d - 600)))
            return [(m + (E - 2 * m) * (j + .5) / cnt, c + sg * (gap / 2 + d * .6)) for j in range(cnt)]
        return places
    seat(p, n, sides, half(1), half(-1))
    for u, a, b in walls:
        p.rect(q(u) - 149, a, q(u) + 149, b, False)
    p.deep = np.abs(p.y - c) < gap / 2
    for s in (-1, 1):
        p.rows.append(((m + 150, c + s * (gap / 2 + 260)), (E - m - 150, c + s * (gap / 2 + 260))))
        p.inlay += [((m + 200, c + s * (gap / 2 + z)), (E - m - 200, c + s * (gap / 2 + z))) for z in (130, 720)]
    spans = 3 if E < 8000 else 4
    at = [m + (E - 2 * m) * (j + .5) / spans for j in range(spans)]
    k = int((E / 2 - m - 300) // 700)
    for j in range(-k, k + 1):
        for s in (-1, 1):
            if min(abs(c + j * 700 - u) for u in at) > 280:            # clear of the bridge heads
                p.pier(c + j * 700, c + s * (gap / 2 + 500))
    p.ways = [[(m + (E - 2 * m) * (j + .5) / spans, c - gap / 2 - 350), (m + (E - 2 * m) * (j + .5) / spans, c + gap / 2 + 350)]
              for j in range(spans)]


# ---------------------------------------------------------------- the caves

def mine(p, rng, n, sides):
    """A great mine still being worked: rough caverns and galleries, and finished halls only where they live - one square
    hall to a base and a pillared road driven straight through the workings."""
    E, c = p.E, p.E / 2
    k, seeds = 9 + 2 * n, []
    for _ in range(k * 4):
        z = (rng.uniform(300, E - 300), rng.uniform(300, E - 300))
        if all(math.dist(z, o) > E / math.sqrt(k) * .72 for o in seeds):
            seeds.append(z)
    wx, wy = p.x + 240 * noise(p.x, p.y, 1000, rng), p.y + 240 * noise(p.x, p.y, 1000, rng)
    D = np.sort(np.stack([np.hypot(wx - a, wy - b) for a, b in seeds]), 0)
    p.f = D[1] - D[0] < 560 + 300 * noise(p.x, p.y, 2400, rng, 1)
    p.f |= noise(p.x, p.y, 2300, rng, 2) > .3                    # caverns where the ore was good
    p.rim(rng)
    pts = [(rng.uniform(1300, E - 1300), rng.uniform(1300, E - 1300)) for _ in range(60)]
    p.starts = spread([(q(u), q(v)) for u, v in pts], n, sides, rng, p)
    dug, p.f = p.f, np.zeros_like(p.f)
    for u, v in p.starts:
        w = q(rng.uniform(1700, 2050))
        p.octa(u, v, w, rng.choice((.25, .3))) if rng.random() < .4 else p.box(u, v, w)
    W, at = q(rng.uniform(600, 800)), q(c + rng.uniform(-.12, .12) * E)
    p.rect(550, at - W / 2, E - 550, at + W / 2)
    p.box(q(c + rng.uniform(-.15, .15) * E), at, q(rng.uniform(1300, 1700)))
    for s in (-1, 1):
        p.rows.append(((700, at + s * W * .3), (E - 700, at + s * W * .3)))
        p.inlay.append(((700, at + s * W * .14), (E - 700, at + s * W * .14)))
    p.raw = dug & ~p.f
    p.f |= dug


def vault(p, rng, n, sides):
    """One vast cavern, its roof lost in the dark, great masses of rock left standing in it."""
    p.rough(p.edge() - 650, rng, 380, 2600)
    p.f &= ~(noise(p.x, p.y, rng.uniform(2400, 3300), rng, 2) > rng.uniform(.26, .36))
    if not p.settle(rng, n, sides, 450):
        return False
    p.yards(rng)


def gorge(p, rng, n, sides):
    """A dry river's gorge winding from one end of the dark to the other, short cuts through the necks of its bends."""
    E, k, turn = p.E, 3 if n <= 4 else 4, rng.random() < .5
    lean = rng.uniform(.12, .28)
    pts = []
    for i in range(121):
        t = i / 120
        u, v = 900 + t * (E - 1800), E / 2 + (E / 2 - 1250) * math.sin(t * math.pi * k) * (1 - lean + lean * math.sin(5 * t))
        pts.append((u, v) if turn else (v, u))
    p.rough(p.along(pts, 690), rng, 200, 1100)
    for z in range(k):
        t = (z + .5) / k
        cut = [pts[max(0, int(120 * (t - .33)))], pts[min(120, int(120 * (t + .33)))]]
        p.f |= p.along(cut, 200) + 60 * noise(p.x, p.y, 500, rng) > 0
    if not p.settle(rng, n, sides):
        return False
    p.yards(rng, 800)


def faults(p, rng, n, sides):
    """The mountain slipped: long slots side by side along the fault, each set off from the next, breaches between."""
    E, a, k = p.E, rng.uniform(.25, 1.3), 4 if n <= 5 else 5
    ux, uy, gap, c = math.cos(a), math.sin(a), (E - 900) / k * 1.02, E / 2
    d, rows = np.full(p.x.shape, -1e9), []
    for i in range(k):
        o, off, L = (i - (k - 1) / 2) * gap, rng.uniform(.1, .24) * E * (1 if i % 2 else -1), E * rng.uniform(.34, .46)
        mx, my = c - uy * o + ux * off, c + ux * o + uy * off
        rows.append(((mx - ux * L, my - uy * L), (mx + ux * L, my + uy * L)))
        d = np.maximum(d, p.along(rows[-1], gap * .36))
    p.rough(d, rng, 150, 1000)
    for (A, B), (C, D) in zip(rows, rows[1:]):
        for t in (rng.uniform(.25, .4), rng.uniform(.62, .78)):
            cut = [(A[0] + (B[0] - A[0]) * t, A[1] + (B[1] - A[1]) * t), (C[0] + (D[0] - C[0]) * t, C[1] + (D[1] - C[1]) * t)]
            p.f |= p.along(cut, rng.uniform(190, 300)) + 50 * noise(p.x, p.y, 420, rng) > 0
    p.rim(rng)
    if not p.settle(rng, n, sides, 420):
        return False
    p.yards(rng, 800)


def warren(p, rng, n, sides):
    """Rock cracked like dried mud, ways of every width in the cracks: the goblins' own."""
    E, k, seeds = p.E, rng.randint(12, 17) + n, []
    for _ in range(k * 4):
        z = (rng.uniform(300, E - 300), rng.uniform(300, E - 300))
        if all(math.dist(z, o) > E / math.sqrt(k) * .74 for o in seeds):
            seeds.append(z)
    wx, wy = p.x + 260 * noise(p.x, p.y, 1000, rng), p.y + 260 * noise(p.x, p.y, 1000, rng)
    D = np.sort(np.stack([np.hypot(wx - a, wy - b) for a, b in seeds]), 0)
    p.f = D[1] - D[0] < 460 + 260 * noise(p.x, p.y, 2600, rng, 1)
    p.rim(rng)
    pts = [z for z in seeds if min(z[0], z[1], E - z[0], E - z[1]) > 1050]
    pts += [(rng.uniform(1100, E - 1100), rng.uniform(1100, E - 1100)) for _ in range(24)]
    p.starts = spread(pts, n, sides, rng, p)
    p.yards(rng, 1020)


def coil(p, rng, n, sides):
    """A worm's coil: one broad way winding in on itself, broken through where the walls between have fallen."""
    if n < 4:
        return False                  # (two would stand at its ends, half the coil bare)
    E, t0, s, turns = p.E, rng.uniform(0, math.tau), rng.choice((1, -1)), 1.45 if n <= 5 else 1.8
    flat, reach, pts = rng.uniform(.8, 1.0), E / 2 - 1200, []
    for i in range(161):
        t = i / 160
        r, a = reach * (1 - .86 * t), t0 + s * t * math.tau * turns
        pts.append((E / 2 + r * math.cos(a), E / 2 + r * math.sin(a) * flat))
    p.rough(p.along(pts, min(680, reach * .86 / turns * .43)), rng, 150, 1000)
    for t in (.12, .36, .6):
        i = int(160 * t)
        p.f |= p.along([pts[i], pts[min(160, i + int(160 / turns))]], 230) + 60 * noise(p.x, p.y, 420, rng) > 0
    if not p.settle(rng, n, sides, 420):
        return False
    p.yards(rng, 800)


def crescent(p, rng, n, sides):
    """A cavern bent like a horn round a mass of the mountain that never fell, broad in the back and narrowing to its
    tips; a low way or two under the mass from side to side."""
    E, a0, s = p.E, rng.uniform(0, math.tau), rng.choice((1, -1))
    reach, bend, pts = E / 2 - 1250, rng.uniform(3.7, 4.4), []
    d = np.full(p.x.shape, -1e9)
    for i in range(49):
        t = i / 24 - 1                                       # -1 one tip, 0 the back, 1 the other
        a = a0 + s * t * bend / 2
        pts.append((E / 2 + reach * math.cos(a) * (1 - .1 * t), E / 2 + reach * math.sin(a) * (1 - .1 * t)))
    for i in range(48):
        t = abs(i / 24 - 1)
        d = np.maximum(d, p.along(pts[i:i + 2], 1150 - 480 * t))
    p.rough(d, rng, 260, 1700)
    for i, j in ((6, 34), (14, 42)) if n > 3 else ((8, 40),):
        p.f |= p.along([pts[i], pts[j]], rng.uniform(220, 320)) + 60 * noise(p.x, p.y, 420, rng) > 0
    p.rim(rng)
    if not p.settle(rng, n, sides):
        return False
    p.yards(rng)


PLANS = {'dwarf': ((nave, 1.0), (procession, 1.0), (wards, .8), (rune, .9), (quarters, .8), (ziggurat, 1.0), (chasm, .9),
                   (mine, 1.2)),
         'goblin': ((warren, 1.3), (faults, 1.0), (vault, .7), (coil, .8), (gorge, .6)),
         'natural': ((vault, 1.0), (gorge, 1.0), (faults, .9), (crescent, 1.0), (coil, .6))}
EVEN = ('nave', 'procession', 'chasm', 'wards')       # the same for either side (a Mirror map)
WORDS = dict(nave='a great nave', procession='a processional way', wards='walls within walls', rune='halls cut as a rune',
             quarters='a city in the rock', ziggurat='stepped halls', chasm='two halls over a chasm', mine='a mine still being dug',
             vault='one vast vault',
             gorge='a winding gorge', faults='slots along a fault', warren='a warren', coil='a coiling way',
             crescent='a crescent cavern')


def uneven(p, n):
    """How far the base with the least floor nearest to it is off an equal share (0 = all alike)."""
    near = np.argmin(np.stack([np.hypot(p.x - u, p.y - v) for u, v in p.starts]), axis=0)[p._crossable()]
    share = np.bincount(near, minlength=n) * n / max(1, near.size)
    return float(np.abs(share - 1).max())


def allowed(dial):
    """How uneven a drawing may be: by the symmetry dial (Mirror 90, Balanced 60, Natural 40, Wild 10)."""
    return float(np.interp(dial, (10, 40, 60, 85, 100), (.9, .6, .3, .16, .1)))


def folds(n, sides):
    """How many equal sides a Mirror map has, where a square drawing can be the same for each: 2, 4, or None."""
    k = len(sides) if sides else n
    return k if k in (2, 4) and (not sides or len(set(sides)) == 1) else None


def twinned(p, rng, n, sides):
    """A drawing for a Mirror map of two or four sides: one side's share of it kept, the others the same turned round. (A
    mason's share is cut along the grid.)"""
    k, c = folds(n, sides), p.E / 2
    step = 4 // k
    a = rng.randrange(4) * math.pi / 2 if p.kind == 'dwarf' else rng.uniform(0, math.tau)
    if p.kind != 'dwarf':                        # (the seam between the shares wanders as it goes out: no ruled line)
        out = np.hypot(p.x - c, p.y - c)
        a = a + .3 * np.sin(out / rng.uniform(330, 520) + rng.uniform(0, 6)) + .22 * np.sin(out / rng.uniform(150, 240))
    way = (np.arctan2(p.y - c, p.x - c) - a) % math.tau
    mine = way < math.tau / k

    def round_(m):
        return np.any([np.rot90(m & mine, step * j) for j in range(k)], axis=0)

    def spin(z, j):
        for _ in range(step * j):
            z = (z[1], p.E - z[0])
        return z
    p.raw = round_(p.raw)
    p.f = round_(p.f)
    p.raw &= p.f
    if p.lift.any():
        p.lift = np.mean([np.rot90(p.lift, step * j) for j in range(k)], axis=0)
    p.rows, p.inlay = ([(spin(u, j), spin(v, j)) for u, v in lines for j in range(k)] for lines in (p.rows, p.inlay))
    from companion.generation.terrain import distance_to
    room = distance_to(~p.f) * R
    pts = [(float(p.x[i, j]), float(p.y[i, j])) for i in range(6, p.f.shape[0] - 6, 4) for j in range(6, p.f.shape[1] - 6, 4)
           if mine[i, j] and room[i, j] > 420 and p.edge()[i, j] > 1050]
    each, far = n // k, FOES_APART.get(n, 1850.0)
    if len(pts) < each:
        return False

    def worth(at):
        foes = min(math.dist(u, spin(v, j)) for u in at for v in at for j in range(1, k))
        mates = min([math.dist(u, v) for i, u in enumerate(at) for v in at[:i]] or [1e9])
        return min(foes / far, mates / (MATES_APART * 1.05), 1.25)
    best = max((rng.sample(pts, each) for _ in range(300)), key=worth)
    p.starts = [spin(z, j) for j in range(k) for z in best]
    for u, v in p.starts:
        if p.kind == 'dwarf':
            p.box(u, v, 1600)
        else:
            p.f |= np.hypot(p.x - u, p.y - v) < 760
    if p.kind == 'dwarf':
        for u, v in p.starts:
            p.raw &= np.maximum(np.abs(p.x - u), np.abs(p.y - v)) > 800
            here = np.maximum(np.abs(p.x - u), np.abs(p.y - v)) < 700
            if np.ptp(p.lift[here]) > 6:             # (its yard would lie across a slope)
                p.lift = np.zeros_like(p.lift)
    p.f = np.any([np.rot90(p.f, step * j) for j in range(k)], axis=0)


def fault(p, n, sides, dial=60):
    """Why a drawing can't be played, or None."""
    from companion.generation import flowmeasure as F
    st, tid = p.starts, F.team_ids(n, sides)
    size = p.f.shape[0]
    for u, v in st:
        good = 0
        for r in (520, 790):
            for k in range(6):
                j, i = int((u + r * math.cos(k * math.pi / 3)) / R), int((v + r * math.sin(k * math.pi / 3)) / R)
                if 3 <= i < size - 3 and 3 <= j < size - 3:
                    good += p.f[i - 3:i + 4, j - 3:j + 4].mean() > .93
        if good < FARMS_LEAST:
            return 'farms'
    for i in range(n):
        for j in range(i):
            if math.dist(st[i], st[j]) < (MATES_APART if tid[i] == tid[j] else FOES_APART.get(n, 1850.0)):
                return 'close'
    if uneven(p, n) > allowed(dial):
        return 'uneven'
    floor = p._crossable()
    cost = F._pool(floor.astype(float), int(F.FLOW / R))
    cells = [(v / F.FLOW, u / F.FLOW) for u, v in st]
    if any(F.single_way(z) for z in F.measure_grid(cost, np.zeros_like(cost), cells, st, tid)):
        return 'single way'
    from companion.generation.fastflood import flood
    seen = flood(floor, [(int(st[0][1] / R), int(st[0][0] / R))])
    return None if all(seen[int(v / R), int(u / R)] for u, v in st) else 'cut off'


def turned(p, k):
    """The drawing a quarter turn round, k times."""
    for _ in range(k % 4):
        p.f = np.rot90(p.f, 1)
        p.deep = None if p.deep is None else np.rot90(p.deep, 1)
        # rot90 on (row = y, col = x): a point (x, y) goes to (y, E - x)
        spin = lambda z: (z[1], p.E - z[0])                                     # noqa: E731
        p.lift, p.raw = np.rot90(p.lift, 1), np.rot90(p.raw, 1)
        p.digs = [[spin(z) for z in w] for w in p.digs]
        p.starts = [spin(z) for z in p.starts]
        p.rooms = [(*spin((u, v)), h, w, kind) for u, v, w, h, kind in p.rooms]
        p.rows, p.inlay = ([tuple(spin(z) for z in s) for s in lines] for lines in (p.rows, p.inlay))
        p.ways = [[spin(z) for z in w] for w in p.ways]
    return p


def choose(delving, n, sides, extent, seed, exact=False, dial=60):
    """The delving's floor, drawn whole, or None (a rectangle, a Mirror map of any but two or four equal sides, nothing that plays in
    two dozen drawings, or the dice). `dial`: the bases' symmetry. Own dice (seed + 9870)."""
    rng = random.Random(seed + 9870)
    if abs(extent[0] - extent[1]) > 1 or (rng.random() > CHANCE and not FORCE):
        return None
    menu = [(f, w) for f, w in PLANS[delving] if not FORCE or f.__name__ == FORCE]
    fold = folds(n, sides) if exact else None
    if exact:
        # the same for every side: what is so already, or one side's share turned round (twinned); three, five sides: none
        menu = [(f, w) for f, w in menu if fold and (fold == 2 or f not in (chasm, coil, crescent))]     # (four of these make a wheel)
    failed = {}
    for k in range(24 if n < 7 or sides else 12):       # (a crowd of eight, each alone: few drawings hold them, and each is slow to try)
        menu = [(f, w) for f, w in menu if failed.get(f, 0) < (5 if len(menu) < 3 else 3)]     # (a drawing that won't fit: others)
        if not menu:
            return None
        f = rng.choices([f for f, _ in menu], weights=[w for _, w in menu])[0]
        p = Plan(float(extent[0]))
        p.kind, p.fold = delving, fold
        even = f.__name__ in EVEN if fold == 2 else f is wards and n == 4
        if f(p, random.Random(seed + 9871 + 17 * k), n, sides) is False or (
                exact and not even and twinned(p, rng, n, sides) is False):
            failed[f] = failed.get(f, 0) + 1
            continue
        if exact and even:
            # each side's bases in the order the first's are in, turned round: what places lairs and sites goes by it
            each, turn = n // fold, lambda z: (z[1], p.E - z[0])                                    # noqa: E731
            seats = [list(p.starts[:each])]
            for _ in range(fold - 1):
                seats.append([turn(z) if fold == 4 else turn(turn(z)) for z in seats[-1]])
            seats = [z for s in seats for z in s]
            if all(min(math.dist(z, o) for o in p.starts) < 160 for z in seats):
                p.starts = seats
        if delving == 'dwarf':
            p.tidy()
            work = random.Random(seed + 9873 + 17 * k)
            if f is not mine and work.random() < (WORKS if DIG is None else DIG):
                p.dig(work, exact)
            p.hollow(random.Random(seed + 9872 + 17 * k), 8 + 2 * n)
        why = fault(p, n, sides, dial)
        failed[f] = failed.get(f, 0) + 1
        TRIED.append((f.__name__, why))
        if why is None:
            p.name, p.kind = f.__name__, delving
            if p.raw.any() and not p.digs:
                p.tracks()
            return turned(p, rng.randrange(4))
    return None


TRIED = []        # (drawing, why it was put aside): studies read it
