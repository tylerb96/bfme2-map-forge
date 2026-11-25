"""Load biomes/regions.yaml and resolve each region's texture/vegetation
keywords against this install's real GameAssets - never hardcoded asset
names, so a renamed template (confirmed to happen on this AIO/BT2DC install,
see the plan's Milestone 1 audit) degrades to a generic fallback instead of
breaking.
"""
from functools import lru_cache
from pathlib import Path

import yaml

from companion.biomes.model import RegionProfile

REGIONS_FILE = Path(__file__).parent / 'regions.yaml'

# Generic fallbacks when a region's keywords hit nothing in this install
# (observed during the audit: several lore regions have no uniquely-named
# terrain textures, only generically-named ones like DirtMordor01).
GENERIC_TEXTURE_FALLBACK = ['dirtmediumtype', 'rockstype', 'grasstype']
GENERIC_VEGETATION_FALLBACK = []  # bare ground is a legitimate fallback (e.g. Moria's underground halls)


@lru_cache(maxsize=1)
def load_regions() -> dict[str, RegionProfile]:
    data = yaml.safe_load(REGIONS_FILE.read_text(encoding="utf-8"))
    return {region_id: RegionProfile(id=region_id, **fields) for region_id, fields in data.items()}


@lru_cache(maxsize=1)
def _terrain_texture_names():
    from mapworkshop.assets.library import GameAssets
    return list(GameAssets.shared().terrain_textures.keys())


@lru_cache(maxsize=1)
def _catalog_index():
    from mapworkshop.render import catalog
    return catalog.load()


def resolve_textures(region: RegionProfile) -> list[str]:
    names = _terrain_texture_names()
    hits = [n for kw in region.texture_keywords for n in names if kw in n.lower()]
    if not hits:
        hits = [n for kw in GENERIC_TEXTURE_FALLBACK for n in names if kw in n.lower()]
    return sorted(set(hits))


def _resolve_group(region: RegionProfile, groups: tuple[str, ...]) -> list[str]:
    from mapworkshop.render import catalog
    index = _catalog_index()
    hits = []
    for kw in region.vegetation_keywords:
        hits += [h['name'] for h in catalog.find_objects(index, type='tree', region=kw) if not h['concerns']]
        hits += [h['name'] for h in index['objects']
                 if kw in h['name'].lower() and not h['concerns'] and h['group'] in groups]
    return sorted(set(hits))


def resolve_vegetation(region: RegionProfile) -> list[str]:
    """Trees/rocks/shrubs (group Nature) for scatter - not built scenery."""
    return _resolve_group(region, ('Nature',)) or GENERIC_VEGETATION_FALLBACK


def resolve_scenery(region: RegionProfile) -> list[str]:
    """Ruins, bridges and other built-but-not-faction props (group Built
    scenery) for landmark/detail placement - the "interesting details" the
    vegetation scatter alone doesn't cover."""
    return _resolve_group(region, ('Built scenery',))
