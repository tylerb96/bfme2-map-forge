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

from companion.generation import odds

STREAM = 8100
KINDS = ('classic',)
AUTO_WEIGHTS = {'classic': 1.0}


def choose(option, seed, player_count, teams):
    """The map's flow kind. A typed choice is used as given; Auto draws it
    (F1: always classic)."""
    if option and option != 'auto':
        return option
    rng = random.Random(seed + STREAM)
    return odds.draw('flow', list(AUTO_WEIGHTS), list(AUTO_WEIGHTS.values()), rng)
