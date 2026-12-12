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
# 'natural' - classic plus the F3 funnel fixes (step 23): the meat grinders the land made, opened;
# P3 (owner 2026-12-11, front.py): on a map with two sides, the front between them as a goal - two or three ways
# through a wall of rock, two narrow passes, or the ways round a block across the middle. Natural stays the
# commonest: open ground is a kind too.
KINDS = ('classic', 'natural', 'two', 'three', 'passes', 'flanks', 'river')
AUTO_WEIGHTS = {'natural': 1.0}
TWO_SIDED_WEIGHTS = {'natural': .3, 'two': .17, 'three': .13, 'passes': .1, 'flanks': .15, 'river': .15}


def two_sided(player_count, teams):
    return (bool(teams) and len(teams) == 2) or (not teams and player_count == 2)


def choose(option, seed, player_count, teams):
    """The map's flow kind. A typed choice is used as given; Auto draws it: a map with two sides (two teams,
    even or not) from TWO_SIDED_WEIGHTS, the rest natural."""
    if option and option != 'auto':
        return option
    rng = random.Random(seed + STREAM)
    weights = TWO_SIDED_WEIGHTS if two_sided(player_count, teams) else AUTO_WEIGHTS
    if player_count == 2 and 'passes' in weights:
        # a 1v1 is never narrow passes (front.DUEL_GAP): their share goes to two ways
        weights = dict(weights, two=weights['two'] + weights['passes'], passes=0.0)
    return odds.draw('flow', list(weights), list(weights.values()), rng)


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
