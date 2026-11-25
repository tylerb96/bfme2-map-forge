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


def write_map(m, out_dir: Path, native_name: str, title: str, ini: str = '', minimap=None):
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
    map_file.write_bytes(pack_map(m.encode()))
    (out_dir / 'map.ini').write_text(f'; {title}\n{ini}' if ini else f'; {title}\n', encoding='ascii')
    if minimap is not None:
        write_minimap(out_dir, native_name, minimap)
    return map_file


def write_minimap(out_dir: Path, native_name: str, image) -> None:
    """Write the lobby preview exactly as the community maps that transfer
    reliably in multiplayer do: one <name>.tga, 128x128, 32-bit,
    uncompressed, bottom-left origin, TGA 2.0 footer (65,580 bytes - every
    such map in the install measures the same). No _art/_pic copies: fewer
    files for the game's fragile map transfer to send.

    The game reads a preview's rows top-first whatever the origin flag says
    (measured: a north-up image stored bottom-up showed upside down), so the
    file's first row is the image's top (north) row."""
    import numpy as np
    from PIL import Image
    image = image.convert('RGBA').resize((128, 128), Image.Resampling.LANCZOS)
    for stale in out_dir.glob(f'{native_name}*.tga'):
        stale.unlink()
    pixels = np.asarray(image)[:, :, [2, 1, 0, 3]]          # BGRA, north row first
    header = bytes([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 128, 0, 128, 0, 32, 0])
    footer = bytes(8) + b'TRUEVISION-XFILE.' + bytes(1)
    (out_dir / f'{native_name}.tga').write_bytes(header + pixels.tobytes() + footer)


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
