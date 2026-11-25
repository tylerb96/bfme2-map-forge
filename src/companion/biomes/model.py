"""Schema for a region's biome profile and the result of blending several."""
from pydantic import BaseModel


class HeightStyle(BaseModel):
    roughness: float
    ridge: float
    billow: float
    elevation_bias: float
    water_frequency: float


class Naming(BaseModel):
    adjectives: list[str]
    nouns: list[str]


class RegionProfile(BaseModel):
    id: str
    display: str
    color: str
    center: tuple[float, float]
    radius: float
    lore: str
    height: HeightStyle
    texture_keywords: list[str]
    vegetation_keywords: list[str]
    faction_affinity: list[str]
    lair_affinity: dict[str, float]
    climate_forbidden: list[str]
    naming: Naming


class BlendedProfile(BaseModel):
    """What generation/pipeline.py actually consumes: numeric fields are
    weighted averages across the overlapping regions; categorical fields
    (textures, vegetation, naming, lair affinity) are weighted-sampled, not
    averaged, so a 70/30 blend looks mostly like the dominant region with
    pockets of the other - not a muddy average of both."""
    weights: dict[str, float]  # region id -> normalized weight, for weighted sampling downstream
    height: HeightStyle
    lair_affinity: dict[str, float]
    climate_forbidden: set[str]
    origin: tuple[float, float] | None = None  # the randomly-sampled point blend() drew from, if any
