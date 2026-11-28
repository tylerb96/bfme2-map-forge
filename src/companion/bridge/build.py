"""Write and install a generated map, bypassing project.py/`mw build`.

Milestone 2 found that `project.find()`/`mw build` only resolve projects from
folders with a map.toml inside the vendored toolkit's own maps/ directory
(project.py:97) - no external-project-path support. Generated maps don't need
map.py's human-authoring ergonomics, so this module drives the same lower-level
pieces project.Build.save() and game.install() use, directly, keeping every
generated artifact in our own scratch store instead of the pinned submodule.
"""
from pathlib import Path

from companion import config


def write_map(m, out_dir: Path, native_name: str, title: str, ini: str = '', minimap=None, pack=None):
    """Write <native_name>.map, a minimal map.ini and the minimap TGAs into
    out_dir. Mirrors project.Build.save() (project.py:172) and
    project._write_minimap() (project.py:197) - written here as the single
    <name>.tga the community maps carry (see write_minimap); the toolkit
    itself also writes <name>_art.tga/_pic.tga (what
    game.install()'s prefix-match copy step will pick up either way)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    map_file = out_dir / f'{native_name}.map'
    # Stored RefPack-compressed, as every stock and community map is (and with
    # WorldInfo's compression flag set to match): a generated map shrinks from
    # ~7 MB to under 1 MB, which multiplayer map transfer needs - large
    # uncompressed maps hung for players joining a game.
    from mapworkshop.mapkit.blank import set_world
    from companion.bridge.refpack import pack_map
    set_world(m, compression=1)
    map_file.write_bytes((pack or pack_map)(m.encode()))   # pack: e.g. the app's worker process
    (out_dir / 'map.ini').write_text(f'; {title}\n{ini}' if ini else f'; {title}\n', encoding='ascii')
    if minimap is not None:
        write_minimap(out_dir, native_name, minimap)
    return map_file


def write_minimap(out_dir: Path, native_name: str, image, picture=None) -> None:
    """Write the map's pictures as the official maps carry them:

    - <name>_art.tga: the parchment ink drawing (ink on alpha) that BFME2
      shows as the in-game minimap and in the lobby - 128x128, 32-bit,
      uncompressed, 8 alpha bits (65,580 bytes, as every stock _art.tga).
      Without it the game falls back to a radar picture of its own, oddly
      coloured with only the water readable (what dropping it on
      2026-11-25 caused).
    - <name>.tga: the same drawing, as World Builder writes beside a map.
    - <name>_pic.tga: the loading-screen picture, 220x220 24-bit (`picture`,
      else the drawing on parchment).

    The game reads these rows top-first whatever the origin flag says
    (measured: a north-up image stored bottom-up showed upside down; the
    stock _art.tga files are stored the same way), so each file's first row
    is the image's top (north) row."""
    import numpy as np
    from PIL import Image
    image = image.convert('RGBA').resize((128, 128), Image.Resampling.LANCZOS)
    for stale in out_dir.glob(f'{native_name}*.tga'):
        stale.unlink()
    pixels = np.asarray(image)[:, :, [2, 1, 0, 3]].tobytes()          # BGRA, north row first
    footer = bytes(8) + b'TRUEVISION-XFILE.' + bytes(1)
    for suffix, descriptor in (('.tga', 0), ('_art.tga', 8)):
        header = bytes([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 128, 0, 128, 0, 32, descriptor])
        (out_dir / f'{native_name}{suffix}').write_bytes(header + pixels + footer)
    if picture is None:
        picture = Image.new('RGBA', image.size, (232, 216, 172, 255))
        picture.alpha_composite(image)
    pic = np.asarray(picture.convert('RGB').resize((220, 220), Image.Resampling.LANCZOS))[:, :, ::-1]
    header = bytes([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 220, 0, 220, 0, 24, 0])
    (out_dir / f'{native_name}_pic.tga').write_bytes(header + pic.tobytes() + footer)


def install(out_dir: Path, native_name: str, target_dir: Path = None):
    """Copy a written map folder into a Maps directory. Reuses the toolkit's
    own game.install() copy logic (game.py:178) rather than reimplementing it,
    temporarily pointing its USER_MAPS at our override (config.user_maps_dir())
    or an explicit target_dir (used for the scratch smoke test)."""
    from mapworkshop import game

    target_dir = Path(target_dir) if target_dir else config.user_maps_dir()
    original = game.USER_MAPS
    game.USER_MAPS = target_dir
    try:
        return game.install(out_dir, native_name)
    finally:
        game.USER_MAPS = original
