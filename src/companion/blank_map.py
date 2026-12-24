"""A blank map: an empty canvas for the editor, of the size, player count and region the player picks.

The toolkit's mapkit.blank builds the document (no donor map); the ground is the generator's own palette for the
region (biomes.ecology.resolve, the textures a forged map of that region gets, cliff last), so the editor's tools
texture what is sculpted on it as they do on a forged map. The fortresses stand on a ring round the middle, each
on a level yard; the editor then lays out their AI farm sites (app.py, refit_farms).
"""
from __future__ import annotations

import math
import re

import numpy as np

REGIONS = {
    'rohan': 'Rohan', 'gondor': 'Gondor', 'shire': 'The Shire', 'dale': 'Dale', 'erebor': 'Erebor',
    'lothlorien': 'Lothlórien', 'mirkwood': 'Mirkwood', 'fangorn': 'Fangorn', 'fornost': 'Fornost',
    'ettenmoors': 'Ettenmoors', 'isengard': 'Isengard', 'mordor': 'Mordor', 'harad': 'Harad', 'rhun': 'Rhûn',
    'neutral': 'Plain grassland',
}
SIZES = dict(small=400, medium=500, large=600, huge=720)      # pipeline.SIZE_CELLS
MIN_CELLS, MAX_CELLS = 200, 900
BORDER = 30
GROUND = 100.0          # the ground's height: room below it for lakes and rivers, above for hills
RELIEF = dict(flat=0.0, gentle=10.0, rolling=24.0)
YARD = 260.0            # a fortress's level yard, map units


def folder_name(title: str) -> str:
    """A map folder name from the title: its letters and digits, words capitalised (The Green Fields ->
    TheGreenFields); 'BlankMap' when nothing is left."""
    words = re.findall(r'[A-Za-z0-9]+', title or '')
    name = ''.join(w[:1].upper() + w[1:] for w in words)[:40]
    return name or 'BlankMap'


def ring_starts(width: float, height: float, players: int) -> list[tuple[float, float]]:
    """The fortresses on an ellipse round the middle (36% of each side out), Player 1 in the south-west, the
    others going round."""
    cx, cy = width / 2.0, height / 2.0
    rx, ry = width * 0.36, height * 0.36
    out = []
    for i in range(players):
        a = math.radians(225.0) + 2.0 * math.pi * i / players
        out.append((round(cx + rx * math.cos(a), 1), round(cy + ry * math.sin(a), 1)))
    return out


def create(project_dir, *, title: str, width: int, height: int, players: int, region: str = 'rohan',
           relief: str = 'flat', seed: int = 1) -> str:
    """Write <Folder>.map, a blank map, into project_dir; the folder name back.
    ValueError on a size, player count, region or relief outside the choices."""
    from mapworkshop.mapkit import blank
    from companion.biomes import ecology
    from companion.generation import fastnoise

    width, height, players = int(width), int(height), int(players)
    if not (MIN_CELLS <= width <= MAX_CELLS and MIN_CELLS <= height <= MAX_CELLS):
        raise ValueError(f'A side is {MIN_CELLS} to {MAX_CELLS} cells.')
    if not 2 <= players <= 8:
        raise ValueError('A skirmish map has 2 to 8 players.')
    if region not in REGIONS:
        raise ValueError(f'Unknown region: {region}')
    if relief not in RELIEF:
        raise ValueError(f'Unknown ground: {relief}')
    title = (title or '').strip()[:60] or f'Blank {REGIONS[region]}'
    name = folder_name(title)

    m = blank.create(width, height, border=BORDER, title=title, elevation=GROUND, player_count=players,
                     description=f'A blank {REGIONS[region]} map for {players} players, made in Map Forge.')
    H, W = height + 2 * BORDER, width + 2 * BORDER
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = (xs - BORDER) * 10.0, (ys - BORDER) * 10.0
    starts = ring_starts(width * 10.0, height * 10.0, players)

    z = np.full((H, W), GROUND, dtype=np.float32)
    if RELIEF[relief]:
        swell = fastnoise.fbm(x, y, scale=900.0, seed=seed, octaves=3).astype(np.float32)
        z += RELIEF[relief] * swell
        for sx, sy in starts:                    # each yard level, easing into the swells round it
            d = np.hypot(x - sx, y - sy)
            w = np.clip((d - YARD) / 220.0, 0.0, 1.0)
            w = w * w * (3.0 - 2.0 * w)
            here = float(z[int(round(sy / 10.0)) + BORDER, int(round(sx / 10.0)) + BORDER])
            z = z * w + here * (1.0 - w)
    blank.set_heights(m, np.clip(z, 0.0, 2500.0))

    eco = ecology.resolve({region: 1.0})
    palette, ri = list(eco.textures), eco.role_index
    mid = fastnoise.fbm(x + 3000, y, scale=280.0, seed=seed + 2, octaves=2)
    fine = fastnoise.fbm(x, y + 3000, scale=85.0, seed=seed + 3, octaves=2)
    labels = np.full((H, W), ri['grass'], dtype=np.uint16)
    labels[(mid + 0.45 * fine) > 0.16] = ri['grass_alt']
    labels[(mid > 0.44) & (fine > 0.12)] = ri['dirt']
    blank.set_materials(m, palette, labels, cell_sizes=blank.terrain_cell_sizes(palette))
    blank.starts(m, starts)

    project_dir.mkdir(parents=True, exist_ok=True)
    from companion.generation import atmosphere
    atmosphere.full_light(m)               # the toolkit's bare map is lit at half strength
    (project_dir / f'{name}.map').write_bytes(m.encode())
    return name
