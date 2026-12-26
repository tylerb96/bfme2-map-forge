"""One place for every weighted Auto draw (land kind, water, rock, landform,
mood, lair and site kinds...).

Why: several systems will lean on the same dice - the Geography dial (what
is really around the spot), Wild (rugged lands get their extreme forms), map
flow. Each leaning is a TILT: a multiplier per outcome. Applied one by one in
each module they would compound unpredictably (a mountain spot at Wild with
a flow goal could push one outcome to near-certainty). Here every tilt for a
draw is multiplied together and the PRODUCT is clipped to [1/20, 10] of the
outcome's own odds, whatever stacks: never impossible, never certain by
accident. Every draw is also logged, so a map can say why it came out the
way it did, and tests can see exactly what leaned on what.

Callers keep their own random stream and their own base weights; they don't
pass tilts. A forge opens a session (pipeline) holding the tilt providers;
draws made outside a session (tests, tools) are plain draws.

With no tilts, draw() and chance() make exactly the call the code made
before (`rng.choices(outcomes, weights, k)`, `rng.random() < p`): the same
number of draws and the same floats, so maps are byte-identical.
"""
import contextlib
import contextvars

FLOOR = 1 / 20      # an outcome's odds never fall below 1/20 of its own...
CAP = 10.0          # ...nor rise above 10x, however many tilts stack

# Variety (owner 2026-12-01: 20 maps "look the same at a glance"; "a few common map types are dominating"):
# the draws that make the land's structure are spread - the region's and the spot's leanings keep their
# order, flattened (shares ** SPREAD_POWER), and no one outcome takes more than SPREAD_CAP of a spot's maps.
# Flavour (lairs, weather, sites) keeps its regional character.
# (Not the land, water and landform: their odds are each region's own since 2026-12-25, region_odds.)
SPREADS = frozenset({'massif', 'cave_variant', 'cave_plan', 'cave_heart', 'grow_kind'})
SPREAD_POWER = .6
SPREAD_CAP = .3


def spread(weights):
    """Weights flattened and capped (see SPREADS); the same length, summing to 1."""
    w = [max(float(x), 0.0) for x in weights]
    total = sum(w) or 1.0
    p = [(x / total) ** SPREAD_POWER if x > 0 else 0.0 for x in w]
    total = sum(p) or 1.0
    p = [x / total for x in p]
    live = sum(1 for x in p if x > 0)
    cap = max(SPREAD_CAP, 1.0 / max(live, 1))
    for _ in range(len(p)):
        over = [i for i, x in enumerate(p) if x > cap + 1e-12]
        if not over:
            break
        excess = sum(p[i] - cap for i in over)
        for i in over:
            p[i] = cap
        free = [i for i, x in enumerate(p) if 0 < x < cap]
        room = sum(p[i] for i in free) or 1.0
        for i in free:
            p[i] += excess * p[i] / room
    return p

_current = contextvars.ContextVar('odds_session', default=None)


class Session:
    """One forge attempt's tilt providers and log. A provider is
    (source, fn): fn(name, outcomes) -> {outcome: multiplier} or None."""

    def __init__(self, providers=()):
        self.providers = list(providers)
        self.log = []

    def tilts(self, name, outcomes):
        out = []
        for source, fn in self.providers:
            t = fn(name, outcomes)
            if t:
                out.append((source, dict(t)))
        return out


@contextlib.contextmanager
def session(providers=()):
    s = Session(providers)
    token = _current.set(s)
    try:
        yield s
    finally:
        _current.reset(token)


def add_provider(source, fn):
    """Add a tilt provider to the running session (once the forge knows
    what it needs, e.g. the spot); a no-op outside a session or for None."""
    s = _current.get()
    if s is not None and fn is not None:
        s.providers.append((source, fn))


def factor(outcome, tilts):
    """The clipped product of every tilt on one outcome."""
    m = 1.0
    for _, t in tilts:
        m *= float(t.get(outcome, 1.0))
    return min(CAP, max(FLOOR, m))


def _shares(weights):
    total = float(sum(weights)) or 1.0
    return [round(w / total, 4) for w in weights]


def draw_many(name, outcomes, weights, rng, k):
    """k draws with replacement (rng.choices), tilted and logged."""
    outcomes = list(outcomes)
    s = _current.get()
    tilts = s.tilts(name, outcomes) if s else []
    final = weights
    if tilts:
        base = list(weights) if weights is not None else [1.0] * len(outcomes)
        final = [w * factor(o, tilts) for o, w in zip(outcomes, base)]
    if name in SPREADS and len(outcomes) > 2:
        final = spread(final if final is not None else [1.0] * len(outcomes))
        tilts = tilts or [('variety', {})]                 # logged with its final shares
    picks = rng.choices(outcomes, weights=final, k=k) if final is not None else rng.choices(outcomes, k=k)
    if s is not None:
        entry = dict(name=name, outcomes=[str(o) for o in outcomes],
                     base=_shares(weights if weights is not None else [1.0] * len(outcomes)),
                     picked=[str(p) for p in picks] if k != 1 else str(picks[0]))
        if tilts:
            entry['final'] = _shares(final)
            entry['tilts'] = [(src, {str(o): round(m, 3) for o, m in t.items()}) for src, t in tilts]
        s.log.append(entry)
    return picks


def draw(name, outcomes, weights, rng):
    """One weighted draw: the same as rng.choices(outcomes, weights)[0]
    when nothing tilts it."""
    return draw_many(name, outcomes, weights, rng, 1)[0]


def chance(name, p, rng):
    """A yes/no draw with probability p: rng.random() < p when nothing tilts
    it. A tilt {'yes': m} multiplies the ODDS (p/(1-p)) by m, clipped like
    any other, so 0 and 1 stay 0 and 1 and small chances scale gently."""
    s = _current.get()
    tilts = s.tilts(name, ('yes', 'no')) if s else []
    q = p
    if tilts and 0 < p < 1:
        m = factor('yes', tilts) / factor('no', tilts)
        m = min(CAP, max(FLOOR, m))
        q = p * m / (p * m + (1 - p))
    hit = rng.random() < q
    if s is not None:
        entry = dict(name=name, outcomes=['yes', 'no'], base=[round(p, 4), round(1 - p, 4)],
                     picked='yes' if hit else 'no')
        if tilts:
            entry['final'] = [round(q, 4), round(1 - q, 4)]
            entry['tilts'] = [(src, {str(o): round(v, 3) for o, v in t.items()}) for src, t in tilts]
        s.log.append(entry)
    return hit
