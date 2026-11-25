"""BFME2 procedural skirmish map companion."""
import os

# The vendored toolkit's @pure memo keeps every large array result on disk,
# keyed by its inputs. Each generated map is unique, so that cache would only
# grow (and cost a hash and a file write per noise call) without ever being
# reused. The toolkit's own asset catalog cache is separate and unaffected.
os.environ.setdefault('MW_NO_CACHE', '1')
