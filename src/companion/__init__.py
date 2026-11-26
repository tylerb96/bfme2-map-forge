"""BFME2 Map Forge: procedural skirmish maps for The Battle for Middle-earth II."""
import os

# The one place the version is set: the app shows it (title bar, header,
# /api/status); keep pyproject.toml and packaging/installer.iss in step.
__version__ = '0.5.2'

# The vendored toolkit's @pure memo keeps every large array result on disk,
# keyed by its inputs. Each generated map is unique, so that cache would only
# grow (and cost a hash and a file write per noise call) without ever being
# reused. The toolkit's own asset catalog cache is separate and unaffected.
os.environ.setdefault('MW_NO_CACHE', '1')
