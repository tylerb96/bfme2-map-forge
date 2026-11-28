"""Load biomes/regions.yaml (each region's place on the map and its height
style) and the toolkit's object catalogue. Which textures and plants a
region uses lives in ecology.py, as explicit lists checked against the
install."""
import threading
from functools import lru_cache
from pathlib import Path

import yaml

from companion.biomes.model import RegionProfile

REGIONS_FILE = Path(__file__).parent / 'regions.yaml'



@lru_cache(maxsize=1)
def load_regions() -> dict[str, RegionProfile]:
    data = yaml.safe_load(REGIONS_FILE.read_text(encoding="utf-8"))
    return {region_id: RegionProfile(id=region_id, **fields) for region_id, fields in data.items()}


_CATALOG_LOCK = threading.Lock()
_CATALOG = []


def _catalog_index():
    """The toolkit's index of the game's objects, textures and effects. The
    first time ever it takes about a minute (it reads every stock map), so the
    app starts it in the background as it opens (app._prewarm_caches); a forge
    that comes sooner waits for it here instead of indexing a second time
    alongside it (an unlocked cache let both run at once: a new install's
    first forge took ~70 s)."""
    with _CATALOG_LOCK:
        if not _CATALOG:
            from mapworkshop.render import catalog
            _CATALOG.append(catalog.load())
        return _CATALOG[0]

