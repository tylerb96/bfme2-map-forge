"""The ground a forged map was really made from, for the measuring tools.

A map may be tried several times and an earlier try kept, so the last terrain built isn't always the map's own
(the stress test of 2026-12-24 found redone maps measured on a discarded try's ground)."""
from contextlib import contextmanager


@contextmanager
def watch():
    """with watch() as ground: r = pipeline.generate(...); t = ground(r)"""
    from companion.generation import pipeline, terrain, underground
    last, tries = [None], []
    was = [(terrain, 'build', terrain.build), (underground, 'build', underground.build),
           (pipeline, '_generate_once', pipeline._generate_once)]

    def built(build):
        def run(*a, **k):
            last[0] = build(*a, **k)
            return last[0]
        return run

    def once(*a, **k):
        out = was[2][2](*a, **k)
        tries.append((out[0], last[0]))             # a try's own ground is the last one it built
        return out
    try:
        terrain.build, underground.build = built(terrain.build), built(underground.build)
        pipeline._generate_once = once
        yield lambda result: next((t for r, t in tries if r is result), last[0])
    finally:
        for mod, name, fn in was:
            setattr(mod, name, fn)
