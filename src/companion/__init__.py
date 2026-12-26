"""BFME2 Map Forge: procedural skirmish maps for The Battle for Middle-earth II."""
import os

# The one place the version is set: the app shows it (title bar, header,
# /api/status); keep pyproject.toml and packaging/installer.iss in step.
__version__ = '0.9.9.10'

# The vendored toolkit's @pure memo keeps every large array result on disk,
# keyed by its inputs. Each generated map is unique, so that cache would only
# grow (and cost a hash and a file write per noise call) without ever being
# reused. The toolkit's own asset catalog cache is separate and unaffected.
os.environ.setdefault('MW_NO_CACHE', '1')

# The generator's noise (fbm) in parallel row blocks - the same numbers, ~3x
# faster (generation/fastnoise.py). Installed before any generation module
# binds the toolkit's own; skipped if the toolkit isn't importable yet.
# BFME2_NO_FASTNOISE=1 keeps the toolkit's (for checking they match).
if os.environ.get('BFME2_NO_FASTNOISE', '') in ('', '0'):
    try:
        from companion.generation import fastnoise as _fastnoise
        _fastnoise.install()
    except ImportError:
        pass
