"""Load biomes/regions.yaml (each region's place on the map and its height
style) and the toolkit's object catalogue. Which textures and plants a
region uses lives in ecology.py, as explicit lists checked against the
install."""
from functools import lru_cache
from pathlib import Path

import yaml

from companion.biomes.model import RegionProfile

REGIONS_FILE = Path(__file__).parent / 'regions.yaml'



@lru_cache(maxsize=1)
def load_regions() -> dict[str, RegionProfile]:
    data = yaml.safe_load(REGIONS_FILE.read_text(encoding="utf-8"))
    return {region_id: RegionProfile(id=region_id, **fields) for region_id, fields in data.items()}


@lru_cache(maxsize=1)
@lru_cache(maxsize=1)
def _catalog_index():
    from mapworkshop.render import catalog
    return catalog.load()
