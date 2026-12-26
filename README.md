# BFME2 Map Forge

A procedural skirmish-map generator for **The Battle for Middle-earth II**. Pick a spot
on a map of Middle-earth, choose players and a few options, and it builds a complete,
installable skirmish map in about 10–30 seconds: terrain, rivers and lakes, forests,
hamlets, ruins, roads, lairs, capturable sites, weather, ambient sound, an
official-style lobby minimap, and the AI farm markers the computer players need.

It runs locally as a small web app (FastAPI) on top of the
[bfme2-map-studio](https://github.com/NotNBR/bfme2-map-studio) toolkit, which reads
the game's own data from your install. No game files are included in this repository:
the map of Middle-earth you pick a spot on is the game's own War of the Ring board, read
from your install when the app runs (or a simple drawn schematic if the game can't be read).

## Download

**[Download the latest release](https://github.com/tylerb96/bfme2-map-forge/releases/latest)** -
take `BFME2MapForge-<version>-Setup.exe` (for example `BFME2MapForge-1.0.0-Setup.exe`) from the release's *Assets*, run it, and launch
**BFME2 Map Forge**. No coding, Python or Git needed. Windows may say "Windows protected
your PC" because the app isn't code-signed: click *More info*, then *Run anyway*. It
installs for your Windows user only (no admin rights) and needs BFME2 installed on the
same PC.

Every release is listed on the [releases page](https://github.com/tylerb96/bfme2-map-forge/releases),
with what changed.

## For players

**[The user guide](docs/USER_GUIDE.md)** explains every setting, the symmetry dials, water,
installing, and playing online with friends (it's also the **Guide** button in the app).

The app opens in its own window (F11 for full screen; no browser, no console). It finds
your BFME2 install and reads its data on first run.

## For developers

Requirements: Windows and BFME2 installed. Git and Python 3.11+ are installed for you
if missing.

**One step:** download [`Setup.bat`](Setup.bat) from this repo (open it on GitHub,
then the download button) and double-click it. It installs Git and Python if they're
missing (via winget, asking first), clones the repo, fetches the toolkit, builds the
Python environment, reads your game data, and offers to start the app. Run it again any
time to repair or update a checkout; inside a clone it just uses that copy.

Or by hand:

```powershell
git clone https://github.com/tylerb96/bfme2-map-forge.git
cd bfme2-map-forge
# Fetch the toolkit (our fork of NotNBR's bfme2-map-studio, see CREDITS.md), but not its own (very
# large) nested submodules - we don't use them.
git submodule update --init vendor/bfme2-map-studio
```

Then double-click **`Launch BFME2 Map Forge.bat`**. The first time it creates a
private environment in `local\winvenv`, installs this app and the toolkit into it, and
starts the server at <http://localhost:8420> (it reads your game data the first time,
about a minute). Later runs start in seconds.

Working from a terminal instead:

```powershell
py -3.13 -m venv local\winvenv
local\winvenv\Scripts\python -m pip install -e . -e vendor\bfme2-map-studio
local\winvenv\Scripts\python tools\build_kernels.py  # optional: maps in about 40% less time, the same maps
local\winvenv\Scripts\python run.py            # the app in its own window (--browser: in a tab; --no-browser: serve only)
local\winvenv\Scripts\python run.py --check    # just check the install
local\winvenv\Scripts\python tools\smoke.py    # generate a few maps and report on them
local\winvenv\Scripts\python tools\knobs.py    # check every setting has its effect (~15 min)
local\winvenv\Scripts\python tools\gui_test.py # click through the interface in Edge (pip install playwright once)
local\winvenv\Scripts\python tools\test_studio_editor.py  # the map editor's tools on throwaway maps
local\winvenv\Scripts\python tools\test_maps.py           # the Map Library in a throwaway folder
local\winvenv\Scripts\python tools\suite.py    # all of the above side by side and the unit tests (~20 min)
local\winvenv\Scripts\python tools\test_assets.py  # every template the generator names draws from the game's files
local\winvenv\Scripts\python tools\stress.py 200   # many random maps through every hard playability check
local\winvenv\Scripts\python tools\variety.py 150  # how varied Auto maps are (--save / --compare before and after)
local\winvenv\Scripts\python tools\skew.py 40     # full-Auto grid: every player count, team makeup and preset
local\winvenv\Scripts\python tools\skew.py 40 --take 10 --probe   # a quarter of it, map for map, + playability
local\winvenv\Scripts\python tools\golden.py render DIR    # the 48 golden maps: sheet + fingerprints + numbers
local\winvenv\Scripts\python tools\golden.py compare A B   # before|after sheet of what a change did
local\winvenv\Scripts\python tools\golden.py check DIR     # exit 1 if any golden map's bytes changed
```

`local\` (the environment, game data, scratch output) and `dist\` (builds) are not
tracked. Your settings live in `%USERPROFILE%\.bfme2-companion`.

### Building the .exe and installer

`packaging\build_exe.bat` builds `dist\BFME2MapForge\BFME2MapForge.exe`
(PyInstaller) and, if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed
(`winget install JRSoftware.InnoSetup`), `dist\BFME2MapForge-<version>-Setup.exe`.
See [packaging/BUILD_EXE.md](packaging/BUILD_EXE.md).

## How it works

`src/companion/generation/pipeline.py` runs the whole thing in order; each step is its
own module with a docstring explaining the why:

| Step | Module | What it does |
|---|---|---|
| Region | `biomes/board.py`, `biomes/blend.py`, `biomes/regions.yaml`, `biomes/ecology.py`, `biomes/pools.py` | the clicked spot's region mix (nearest pins on the War of the Ring board) and its palette, trees and creatures; each map's own choice of them |
| Landform | `generation/landforms.py` | the map's big shape: hill, plateau, crater, basin, ridges, vales, canyon, terraces, dunes, drumlins, badlands, plus set pieces and an asymmetric massif |
| Waterfalls | `generation/falls.py` | surface waterfalls where the land already makes a cliff by low ground: a stream from a tarn across the top, the sheer step, the pool below |
| Land & sea | `generation/landmass.py` | continent, coast, bay, isthmus, island realm, inland sea, islands, island chain - drawn first, as it sets the map's size and where the bases stand |
| Region odds | `generation/region_odds.py` | each region's own odds of its land against the sea and its waters, brought in by the Geography dial (`geo_odds.py` then leans them toward the exact spot); only for what is left to Auto |
| Team layouts | `generation/team_layouts.py` | where a team game's bases stand: arcs facing, front lines, staggered depths, corner camps; below Balanced also mixed and crossed |
| Fronts | `generation/flow.py`, `generation/front.py` | how two sides meet (1v1 and two-team maps): open ground, or a ridge with two or three ways, two narrow passes, a block with the ways round its ends, or a river crossed at fords; taken back if it would leave one way or cut a base off (`flowmeasure.py` checks) |
| Pockets | `generation/pocket.py` | uneven teams: the smaller side's walled pocket and its passes (gaps, defiles, saddles, ruined walls); Help for the smaller side adds outposts and ruined towers (`capturable_sites.side_outposts`, `pass_towers`) |
| Terrain | `generation/terrain.py` | warped fractal relief, mirrored between players by the Fairness setting, rivers, lakes, marshes, roads with fords and ramps; `generation/fastnoise.py` runs the noise on several cores (same result) |
| Economy | `generation/economy.py` | FarmTemplate markers (~9 per base) so the AI builds its farms, fitted round the land (rock pulled back only for a base short of its minimum: `terrain.ease_rock`) |
| Fairness | `generation/fairness.py` | what each side's land can earn by 1.09's farm rules (the opening's six farms, then the whole game's); `pipeline.py` makes a lopsided map again, a little less strictly each time |
| Objectives | `lairs.py`, `capturable_sites.py`, `fair_placement.py` | creep lairs and capturable sites, placed fairly and clear of the bases (now and then a nest of one kind); ports on lakes and seas where a fleet is worth having (`generation/harbours.py`) |
| Features | `generation/features.py` | hamlets with fields, camps, ruins, monuments, battlefields, a central landmark, roads and trails (drawn by the land, merged where they run side by side), stone bridges over fords in settled land |
| Places' designs | `generation/ruins.py`, `monuments.py`, `battles.py` | what stands at a ruin, round a statue and on an old battlefield: whole arrangements in the stone of the land, tried against the ground before they are set down (signature places have their own: `signatures.py`) |
| Camps | `generation/camps.py` | how a camp is pitched: each region's looks (Rohan, Gondor, hunters, travellers, orcs, goblins, Easterlings, dwarves), tents facing the fire, arms, stores, seats, horses; `pieces` lists them for the editor |
| Ground & life | `texturing.py`, `vegetation.py`, `ambience.py`, `atmosphere.py` | textures, forests within the game's draw limits, sounds and crows, weather and sky |
| Finishing | `generation/finish.py`, `biomes/asset_rules.py`, `biomes/rock_shapes.py` | after every placer, each object checked against its kind's rule on the final ground: rocks settled into their slopes (shapes measured from the game's models), turned or moved where they'd hang, else removed |
| Caves' characters | `generation/cave_looks.py` | what a wild cave is made of (limestone, drowned, ice, ember-lit, roots, rust, a spider's lair...): its ground, walls, light and stones, likelier where the land above suits it |
| Underground | `generation/underground.py` | Moria-style delvings: halls, galleries, chasms, an underground lake |
| Underground, drawn whole | `generation/delve_designs.py`, `dwarf_halls.py`, `hall_dress.py` | Whole floor plans for dwarf halls, mines and caves; the masonry, paving and mine workings that dress them |
| Output | `minimap.py`, `preview.py`, `bridge/build.py`, `bridge/refpack.py` | the lobby minimap, the GUI preview, and the compressed `.map` written like the stock maps |

The web UI is `src/companion/web/` (plain HTML/CSS/JS: `app.js` the rooms, `blueprint.js` the War
Table's sketch, `view3d.js` the 3D view, `studio_editor.js` the map editor, `asset_preview3d.js` its model
preview) and the API is `src/companion/app.py`. Behind them: `maps_library.py` (the Map Library: active
and stored maps, groups, trash, imports), `overlays.py` (the plan's overlays and clash heatmap),
`scene3d.py` and `asset3d.py` (the 3D view's scene and the game's models, read from the install),
`engine_view.py` (the Game view, the live engine view, engine snapshots and battles, through OpenBFME),
`generation/kernels.c` is the heaviest arithmetic (noise, blur, distances) in C: `tools/build_kernels.py` compiles it to
`kernels.dll`, which makes a map in about 40% less time; without it the same maps are made in NumPy.
`battle_data.py` (battles between computer players: who plays what, and what the report makes of them),
`engine_install.py` (getting the engine from inside the app: a fixed download checked by size and SHA-256),
`option_rules.py` (which War Table settings go together), and the map editor's `studio_editor.py` (the
edit session, undo and checks, and its object, water, wall, light, waypoint, sound and measure tools)
and `studio_terrain.py` (its ground tools: brushes, stamps, bridges, passes, roads, texture paint).

Things learned about the game (stock-map measurements, AI farm markers, camera height,
lobby-preview orientation, map transfer) are noted in the docstrings where they're used.

## Contributing

Start with **[the project constitution](docs/CONSTITUTION.md)**: what Map Forge is for, what
it values, and what no change may trade away. It applies to people and coding agents alike.
Then **[CONTRIBUTING.md](CONTRIBUTING.md)** (setting up, making and showing a change, what can't be
accepted), **[CLAUDE.md](CLAUDE.md)** (the same as working practice for coding agents) and
**[SECURITY.md](SECURITY.md)** (what the app promises and how to report a problem privately).

- Branch off `main`, keep commits focused, open a pull request.
- Run `tools\suite.py` (or at least `tools\smoke.py`) before pushing changes to generation; it catches crashes and
  playability regressions (cut-off bases, missing farm sites, lopsided territory).
- Run `tools\knobs.py` too when you touch a setting: it generates maps that differ in one
  setting only and fails if that setting stops having its effect (water, forest, relief,
  the four symmetry dials, ...). `tools\knobs.py water forest` runs just those checks.
- Never commit game files, generated maps or anything under `local\` or `dist\`.

## Credits

Map Forge is built on [bfme2-map-studio](https://github.com/NotNBR/bfme2-map-studio) by NotNBR, the map
toolkit that reads and writes the game's maps and data. Its game engine view is
[OpenBFME](https://github.com/Open-BFME/openbfme-godot), the Open-BFME project's rebuild of The Rise of the
Witch-king in Godot, from whose work ([Open-BFME-2](https://github.com/Open-BFME/Open-BFME-2), now
[BFME2-Rebuild](https://github.com/Open-BFME/BFME2-Rebuild)) the toolkit was also built. It runs on
[Godot](https://godotengine.org). [CREDITS.md](CREDITS.md) lists everything Map Forge uses, how, under
which licence, and where the exact source of what it ships is kept.

## License

GPL-3.0-only (see [LICENSE](LICENSE)), the same as the bfme2-map-studio toolkit it is
built on. The Battle for Middle-earth II and The Lord of the Rings are trademarks of
their respective owners; this is an unofficial fan project.
