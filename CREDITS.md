# Credits

BFME2 Map Forge stands on other people's open-source work. Thank you to everyone below. Each project
keeps its own licence. Where Map Forge ships a project's code, it ships that project's licence and
notices with it, and it says where the exact source is.

## bfme2-map-studio, the map toolkit Map Forge is built on

**By NotNBR:** <https://github.com/NotNBR/bfme2-map-studio> · GPL-3.0

Map Forge's generator writes its maps through this toolkit. Map Forge uses:
- the `.map` format, terrain, water, objects, roads, sites and lighting (`mapworkshop.formats`,
  `mapworkshop.mapkit`);
- its reading of the game's own data (`mapworkshop.assets`);
- the War of the Ring board;
- the renders;
- the Godot viewer, which draws the **game engine view**.

Map Forge includes the toolkit as a Git submodule (`vendor/bfme2-map-studio`), pinned to one commit,
and packs it into the installed app. The submodule comes from our fork,
<https://github.com/tylerb96/bfme2-map-studio>. Its `forge` branch is NotNBR's toolkit with a few small
changes Map Forge needs, such as the viewer kept open between game engine pictures (`PictureServer`).
Each change is described in its commit, so it can be offered back to NotNBR.

## OpenBFME, the engine behind the game engine view

**By the Open-BFME project:** <https://github.com/Open-BFME/openbfme-godot> · GPL-3.0 with Electronic
Arts' additional terms

OpenBFME is The Rise of the Witch-king 2.01 rebuilt in Godot. Map Forge's game engine view is OpenBFME
drawing your map from your own game files. The engine is the installer's optional *Game engine view*
download, built from NotNBR's fork <https://github.com/NotNBR/openbfme-godot>, which adds what
bfme2-map-studio needs. Each engine download carries:
- OpenBFME's LICENSE and NOTICE, with EA's terms and the third-party code built into it;
- those parts' own licences;
- a `CREDITS.txt` naming the exact revision. The revision is kept at
  <https://github.com/tylerb96/openbfme-godot>.

Open-BFME also made the BFME2 reference rebuild
[Open-BFME-2](https://github.com/Open-BFME/Open-BFME-2) (now
[BFME2-Rebuild](https://github.com/Open-BFME/BFME2-Rebuild)) and
[Open-BFME-1](https://github.com/Open-BFME/Open-BFME-1). bfme2-map-studio was built with help from
them.

OpenBFME is not made by, affiliated with or endorsed by Electronic Arts, and neither is Map Forge.

## Godot Engine

**By the Godot Engine contributors:** <https://godotengine.org> · MIT

Runs OpenBFME. Its licence and the notices of the code in it come with the engine download
(`licenses/Godot-LICENSE.txt`).

## In the app itself

- **[three.js](https://threejs.org)** (MIT): the 3D view. Shipped unchanged with its licence
  (`src/companion/web/static/vendor/three/`).
- **Python libraries, packed into the installed app:** [FastAPI](https://fastapi.tiangolo.com) (MIT),
  [Uvicorn](https://www.uvicorn.org) (BSD-3-Clause), [Pydantic](https://docs.pydantic.dev) (MIT),
  [Jinja2](https://jinja.palletsprojects.com) (BSD-3-Clause), [pywebview](https://pywebview.flowrl.com)
  (BSD-3-Clause), [NumPy](https://numpy.org) (BSD-3-Clause), [Pillow](https://python-pillow.org)
  (MIT-CMU), [Shapely](https://shapely.readthedocs.io) (BSD-3-Clause), [PyYAML](https://pyyaml.org)
  (MIT), [Python-Markdown](https://python-markdown.github.io) (BSD-3-Clause) and their dependencies.
  The packing is done by [PyInstaller](https://pyinstaller.org), which is GPL-2.0 with an exception for
  the programs it packs.

## The game

The Battle for Middle-earth II, The Rise of the Witch-king and The Lord of the Rings are trademarks of
their respective owners. Map Forge is an unofficial fan project. It includes no game files and reads
them from your own installed copy.
