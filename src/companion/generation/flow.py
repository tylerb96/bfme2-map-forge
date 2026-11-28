"""Map flow: how the enemies' ground connects - wide open, several lanes,
rooms with doors, or chokepoints (roadmap 0.9, flow track F1-F9).

This module owns every flow decision, drawn from its OWN random stream
(seed + 8100) through the odds composer, so turning flow on or off, or
changing its odds, never shifts any other dice: a map's land kind, rock,
water and objects stay exactly as they were for the same seed.

Today (F1) there is one kind, 'classic' - the generator as it was before the
flow track - and every map gets it: the classic lock. Later increments add
the kinds as goals the terrain builders aim at; 'classic' stays reachable
(Options.flow) until 1.0 so any increment can be compared with "flow off"
on the same seed.
"""
import random

from companion.generation import flowmeasure, odds

STREAM = 8100
# 'classic' - the generator before the flow track (kept reachable for comparison until 1.0);
# 'natural' - classic plus the F3 funnel fixes (step 23): the meat grinders the land made, opened.
KINDS = ('classic', 'natural')
AUTO_WEIGHTS = {'natural': 1.0}


def choose(option, seed, player_count, teams):
    """The map's flow kind. A typed choice is used as given; Auto draws it
    (F1: always classic)."""
    if option and option != 'auto':
        return option
    rng = random.Random(seed + STREAM)
    return odds.draw('flow', list(AUTO_WEIGHTS), list(AUTO_WEIGHTS.values()), rng)


def route_plan(t, starts, teams, kind, keep_cut=False, ports=()):
    """The route plan (F2), recorded on every map: for each pair of
    neighbouring enemies, the lanes the flow kind intends (classic: no
    intention - the land decides) and what the land actually gives (frontage,
    lanes, water - flowmeasure). Later increments (F3-F5) read the actual
    numbers to decide where a second way is needed and check they got one.
    Measurement only: the map is not changed."""
    tid = flowmeasure.team_ids(len(starts), teams)
    pairs = flowmeasure.measure(t, starts, tid, keep_cut=keep_cut)
    sea = flowmeasure.sea_pairs(t, starts, tid, ports)
    for p in pairs:
        p['intended'] = None
        p['sea'] = tuple(p['pair']) in sea
    return dict(pairs=pairs, grade=flowmeasure.classify(pairs))


def draw_overlay(image, pairs, extent_x):
    """Debug overlay (BFME2_FLOW_OVERLAY=1): each pair's narrowest cut in
    red on the preview, so the measure can be checked by eye. extent_x: the
    playable width in world units (the preview's width)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(image, 'RGBA')
    scale = image.width / extent_x
    for p in pairs:
        for x, y in p.get('cut') or ():
            u, v = x * scale, image.height - y * scale
            d.ellipse((u - 3, v - 3, u + 3, v + 3), fill=(230, 30, 30, 200))
