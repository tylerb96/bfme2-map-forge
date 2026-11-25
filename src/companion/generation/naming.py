"""Map titles: weighted-sample adjective/noun banks from the blended regions
by their overlap weight, rather than always taking the top region - so two
maps drawn over similar-but-not-identical polygons name differently, and a
genuinely mixed polygon can pull its adjective from one region and its noun
from another (e.g. a Mordor/Gondor border map getting "Ashen Rampart").

Deliberately plain-English descriptive names (adjective + noun), matching the
convention already used by the game's own stock maps ("Ashen March") and the
community maps found on this install ("Ithilien Frontier", "Crown of
Cardolan") - not invented constructed-language words.
"""
import random

from companion.biomes.library import load_regions


def _weighted_choice(rng, items_by_region, weights):
    pool, pool_weights = [], []
    for region_id, w in weights.items():
        if region_id == 'neutral' or w <= 0:
            continue
        for item in items_by_region.get(region_id, ()):
            pool.append(item)
            pool_weights.append(w)
    if not pool:
        pool, pool_weights = ['Middle', 'Forgotten', 'Wild'], [1, 1, 1]
    return rng.choices(pool, weights=pool_weights, k=1)[0]


def generate_title(weights: dict[str, float], seed=None) -> str:
    rng = random.Random(seed)
    regions = load_regions()
    adjectives = {rid: r.naming.adjectives for rid, r in regions.items()}
    nouns = {rid: r.naming.nouns for rid, r in regions.items()}
    adjective = _weighted_choice(rng, adjectives, weights)
    noun = _weighted_choice(rng, nouns, weights)
    if adjective.split()[-1].lower() == noun.lower():  # avoid "Golden Golden..."-style collisions
        noun = rng.choice([n for r in nouns.values() for n in r if n.lower() != adjective.lower()])
    return f'{adjective} {noun}'
