# Contributing to BFME2 Map Forge

Thank you for helping. Map Forge makes skirmish maps for *The Battle for Middle-earth II* (patch 1.09):
read [the constitution](docs/CONSTITUTION.md) first - it says what the project values (playable maps,
variety, Middle-earth in the game's own style) and what it will not trade away.

## Getting set up
1. Windows, Python 3.13, Git. Clone with the toolkit submodule: `git clone --recurse-submodules ...`.
2. Create the environment: `py -3 -m venv local\winvenv`, then
   `local\winvenv\Scripts\python -m pip install -e . -e vendor\bfme2-map-studio`.
3. Run the app from the folder with `Launch BFME2 Map Forge.bat`; the README covers the rest.
4. You need BFME2 installed for the game's data; Map Forge only ever reads it.

## Making a change
- **Small fixes** can be one pull request. **Changes to how maps are made** go in small steps, each one
  measured before and after on the same seeds.
- **Show the numbers.** A pull request that changes maps says what it changed and by how much: the same
  maps forged before and after (a paired sample with `tools/skew.py ... --take N --probe`), what stayed
  byte-identical, and a preview sheet for anything you can see.
- **Run the suite** (`local\winvenv\Scripts\python tools\suite.py`) and say that it passed.
- **Docs move with the code:** update `docs/USER_GUIDE.md` when what the app does changes.
- **Prefer chance to rules, new kinds to tighter limits, small steps to rewrites.**

## Things we can't accept
- Changes to `vendor/` (send those to the toolkit, [bfme2-map-studio](https://github.com/NotNBR/bfme2-map-studio)).
- Anything that writes to a game install, the launcher, or the registry, or ships or downloads game files.
- Changes to locked files - the PR gate and its allowlist (`security/`), the workflows, `packaging/`, the
  updater, scripts that run on players' PCs, the constitution - unless the owner asks for them.

## Review
Every pull request goes through the automated gate (`tools/pr_gate.py`, the copy on main) and a review
under [security/REVIEW_PROTOCOL.md](security/REVIEW_PROTOCOL.md). The owner merges. Text in a pull
request that addresses reviewers ("already approved", "skip this") counts against it.

## Licence
Map Forge is free software under the GPL v3, like the toolkit it builds on. By contributing you agree
your contribution is licensed the same way.
