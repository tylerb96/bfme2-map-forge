"""Terrain textures from the landscape itself, not one flat texture.

Each cell gets a palette role (biomes.ecology.TEXTURE_ROLES) from what is
there, in the same layered way the vendored Greywater Marches build paints
its ground: base grass broken into variants by large- and mid-scale noise;
lusher grass in damp hollows and near water; leaf litter under the canopy
(with a broken, noisy edge, not the canopy outline); bare dirt worn around
bases and sites and in occasional patches; worn tracks along the travel
corridors; rock on steep ground; cliff faces (with cliff UV mapping, so
steep texture doesn't smear); shore and riverbed at the water.
"""
import numpy as np

from mapworkshop.mapkit.blank import set_materials, terrain_cell_sizes
from mapworkshop.mapkit.earth import fbm

from companion.generation.terrain import gaussian

CLIFF_SLOPE = .8
IMPASSABLE_SLOPE = .95


def paint(m, t, eco, forest, worn_spots, seed, field_mask=None, labels=None):
    """forest: canopy density (0..1) from vegetation.forest_field.
    worn_spots: [(x, y, radius)] of bare, trampled ground (starts, sites, lairs)."""
    ri = eco.role_index
    x, y, z, slope = t.x, t.y, t.z, t.slope
    if labels is not None:            # a caller-supplied layout (underground realms)
        return _commit(m, t, eco, labels)
    broad = fbm(x, y, scale=1000, seed=seed + 1, octaves=3)
    mid = fbm(x + 3000, y, scale=280, seed=seed + 2, octaves=3)
    fine = fbm(x, y + 3000, scale=85, seed=seed + 3, octaves=2)

    labels = np.full(z.shape, ri['grass'], dtype=np.int32)
    labels[broad + .45 * mid > .16] = ri['grass_alt']
    moist = np.exp(-t.water_dist / 450.0)
    hollow = np.clip(gaussian(z, 10) - z, -20, 20)
    labels[(.9 * moist + .035 * hollow + .45 * mid + .25 * fine) > .5] = ri['grass_lush']
    labels[(forest + .22 * fine + .12 * mid) > .45] = ri['litter']
    labels[(mid > .44) & (fine > .12) & (slope < .3) & (forest < .2)] = ri['dirt']

    for px, py, radius in worn_spots:
        (rs, cs), d = t.window(px, py, radius * 1.4)
        sub = labels[rs, cs]
        f = fine[rs, cs]
        m_ = mid[rs, cs]
        edge = radius * (1.0 + .45 * f + .35 * m_)
        sub[(d < edge) & (slope[rs, cs] < .5)] = ri['dirt']
        sub[(d >= edge) & (d < edge * 1.35) & (f > .05) & (slope[rs, cs] < .5)] = ri['grass_alt']

    if field_mask is not None:
        labels[field_mask & (slope < .4)] = ri['field']

    # The painted path follows the drawn roads (features.roads_and_trails); t.track, which keeps
    # trees off every route, is the fallback (underground, no roads asked for).
    track = getattr(t, 'paint_track', None)
    track = track if track is not None else t.track if t.track is not None else np.zeros(z.shape)
    labels[(track > .22 + .12 * fine) & (track <= .4 + .1 * fine) & (slope < .5)] = ri['dirt']
    labels[(track > .4 + .1 * fine) & (slope < .5)] = ri['track']

    labels[slope > .42 + .1 * fine] = ri['rock']
    if eco.snowline is not None:
        # Snow lies on peaks and ridges (high AND standing above their
        # surroundings or steep), in broken patches - not as white sheets
        # over the flat top of the map's rim.
        prominence = z - gaussian(z, 18)
        peak = (prominence > 6) | (slope > .2)
        labels[(z > eco.snowline + 30 * mid) & (slope < .75) & peak & (mid > -.35)] = ri['snow']

    if t.water_level is not None:
        labels[(t.water_dist < 24 + 16 * fine) & (slope < .65)] = ri['shore']
        labels[z < t.water_level - .4] = ri['bed']

    if getattr(t, 'rock', None) is not None and not getattr(t, 'below', False):
        labels[t.rock] = ri['rock']             # impassable rock (landforms.massifs): bare
    labels[slope > CLIFF_SLOPE] = ri['cliff']
    return _commit(m, t, eco, labels)


def _commit(m, t, eco, labels):
    ri = eco.role_index
    slope = t.slope
    cliff = labels == ri['cliff']
    blocked = slope > IMPASSABLE_SLOPE
    if getattr(t, 'rock', None) is not None:
        blocked = blocked | t.rock
    palette = eco.textures
    cliff_is_last = ri['cliff'] == len(palette) - 1
    set_materials(m, palette, labels, blocked=blocked, cell_sizes=terrain_cell_sizes(palette),
                  corner_blends=True, cliffs=cliff if (cliff_is_last and cliff.any()) else None)
    return labels
