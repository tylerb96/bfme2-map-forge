"""The generator's heaviest arithmetic, compiled: kernels.c as kernels.dll beside this file (tools/build_kernels.py).

About a third of a surface map's time was noise and blur in NumPy, whose threads mostly wait for each other (eight ran
no faster than two). The compiled versions do the same operations in the same order, so a map is the same to the last
bit with or without them (tools/test_fastnoise.py); they are only faster. Without the file, or with
BFME2_NO_KERNELS=1, `lib` is None and every caller does the work in NumPy.
"""
import ctypes
import os
from pathlib import Path

VERSION = 1             # kernels_version() in kernels.c
FILE = Path(__file__).with_name('kernels.dll')
_P, _N, _I, _D = ctypes.c_void_p, ctypes.c_int64, ctypes.c_int32, ctypes.c_double
SIGNATURES = dict(fbm=(_P, _P, _P, _N, _D, _I, _P, _P), blur_down=(_P, _P, _N, _N, _P, _I, _N, _N),
                  blur_across=(_P, _P, _P, _N, _P, _I, _N, _N), distance_to=(_P, _N, _N, _D),
                  thermal_erosion=(_P, _P, _P, _N, _N, _I, _P))


def _load():
    if os.environ.get('BFME2_NO_KERNELS', '') not in ('', '0') or not FILE.is_file():
        return None
    try:
        lib = ctypes.CDLL(str(FILE))
        if lib.kernels_version() != VERSION:
            return None
        for name, arguments in SIGNATURES.items():
            function = getattr(lib, name)
            function.argtypes, function.restype = arguments, None
        return lib
    except (OSError, AttributeError):
        return None


lib = _load()
