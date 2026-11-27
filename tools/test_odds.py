"""generation/odds.py: with no tilts it must draw exactly what rng.choices /
rng.random draw (same outcome, same stream state after); tilts multiply and
the product is clipped to [1/20, 10]; every draw in a session is logged."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'src', ROOT / 'vendor' / 'bfme2-map-studio' / 'src'):
    sys.path.insert(0, str(p))

from companion.generation import odds  # noqa: E402

KINDS = ['a', 'b', 'c', 'd']
W = [.5, .3, .15, .05]


def main():
    bad = []

    def ok(cond, what):
        if not cond:
            bad.append(what)

    # 1. no session, empty session, all-1.0 tilts: the plain draw, same stream state
    for seed in range(200):
        r0, r1, r2, r3 = (random.Random(seed) for _ in range(4))
        plain = r0.choices(KINDS, weights=W)[0], r0.choices(KINDS, k=3), r0.random() < .3
        a = odds.draw('x', KINDS, W, r1), odds.draw_many('y', KINDS, None, r1, 3), odds.chance('z', .3, r1)
        with odds.session():
            b = odds.draw('x', KINDS, W, r2), odds.draw_many('y', KINDS, None, r2, 3), odds.chance('z', .3, r2)
        with odds.session([('flat', lambda n, o: {k: 1.0 for k in o})]):
            c = odds.draw('x', KINDS, W, r3), odds.draw_many('y', KINDS, None, r3, 3), odds.chance('z', .3, r3)
        ok(plain == a == b == c, f'seed {seed}: plain draw changed {plain} {a} {b} {c}')
        ok(r0.random() == r1.random() == r2.random() == r3.random(), f'seed {seed}: stream state differs')

    # 2. clipping: stacked tilts never push an outcome past 10x or under 1/20
    ok(odds.factor('a', [('g', {'a': 8}), ('w', {'a': 8})]) == odds.CAP, 'cap')
    ok(odds.factor('a', [('g', {'a': .1}), ('w', {'a': .1})]) == odds.FLOOR, 'floor')
    ok(abs(odds.factor('a', [('g', {'a': 2}), ('w', {'a': 3})]) - 6) < 1e-12, 'product')

    # 3. a tilt moves the odds the right way, and is logged with its source
    def share(tilt, n=4000):
        rng = random.Random(1)
        with odds.session([('geo', lambda name, o: tilt)]) as s:
            hits = sum(odds.draw('land', KINDS, W, rng) == 'd' for _ in range(n))
        return hits / n, s.log
    base, _ = share({})
    up, log = share({'d': 10})
    ok(base < .08 and .25 < up < .4, f'tilt d x10: {base:.3f} -> {up:.3f} (expected ~.05 -> ~.34)')
    ok(log and log[0]['tilts'] == [('geo', {'d': 10})] and 'final' in log[0], 'tilt logged')
    zero, _ = share({'d': 0.0})
    ok(.001 < zero < .01, f'tilt d x0 floored to 1/20: {zero:.4f} (expected ~.0026)')

    # 4. chance tilts the odds ratio; 0 and 1 stay put
    rng = random.Random(2)
    with odds.session([('geo', lambda n, o: {'yes': 10})]):
        ok(not any(odds.chance('u', 0.0, rng) for _ in range(500)), 'chance 0 stays 0')
        ok(all(odds.chance('u', 1.0, rng) for _ in range(500)), 'chance 1 stays 1')
        hits = sum(odds.chance('u', .1, rng) for _ in range(4000)) / 4000
    ok(.47 < hits < .58, f'chance .1 with odds x10: {hits:.3f} (expected ~.53)')

    print('odds: ok' if not bad else 'odds: FAILED\n  ' + '\n  '.join(bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
