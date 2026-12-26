"""Compile the generator's kernels (src/companion/generation/kernels.c) to kernels.dll beside it, with the compiler the
toolkit builds the game engine with (llvm-mingw), or the clang or gcc on the PATH. Without the file the generator works
the same, only slower. Run it again after changing kernels.c.

    local\\winvenv\\Scripts\\python tools\\build_kernels.py
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src' / 'companion' / 'generation' / 'kernels.c'
# No contraction into fused multiply-adds and no fast-math: the result must be NumPy's to the last bit. SSE4.1 (every PC
# since 2008) for floor().
FLAGS = ['-O3', '-msse4.1', '-ffp-contract=off', '-fno-fast-math', '-Wall', '-shared', '-s']


def compiler():
    toolkit = Path(os.environ.get('MAP_WORKSHOP_ROOT') or ROOT / 'vendor' / 'bfme2-map-studio')
    found = sorted((toolkit / 'local' / 'openbfme' / 'tools').glob('llvm-mingw-*/bin/x86_64-w64-mingw32-clang.exe'))
    return str(found[-1]) if found else shutil.which('clang') or shutil.which('gcc')


def main():
    out = SOURCE.with_suffix('.dll')
    out.unlink(missing_ok=True)         # never an old one left behind for a build to pack
    cc = compiler()
    if not cc:
        print('No C compiler found: the generator will do this work in NumPy (slower, the same maps).')
        return 1
    subprocess.run([cc, *FLAGS, '-o', str(out), str(SOURCE)], check=True)
    print(f'{out} ({out.stat().st_size:,} bytes)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
