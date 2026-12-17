"""The game engine view's engine as its own download: build_exe.bat runs this before the installer.

Exports the OpenBFME runtime built in the toolkit (Godot, the OpenBFME library and its Godot project; no game
files) to dist/engine, packs it as dist/BFME2MapForge-Engine-<id>.zip, and writes dist/engine.iss with the
installer's #defines: EngineId (the first 12 hex of runtime.json's SHA-256 - the engine's identity, from its
manifest of every file and hash), EngineHash (runtime.json's full SHA-256: setup compares the installed one),
EngineZip, EngineZipHash (the zip's SHA-256, checked after download) and EngineZipSize.

The zip is made the same way every time (sorted names, fixed dates), so the same engine gives the same bytes:
one engine release (tag engine-<id>, a pre-release so the app's update check never takes it for a new
version) serves every app release until the engine changes. The installer downloads it only when the engine
is ticked and not already installed at that id (installer.iss).

    python packaging/engine_archive.py
"""
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
REPO = 'tylerb96/bfme2-map-forge'
STAMP = (2020, 1, 1, 0, 0, 0)


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor' / 'bfme2-map-studio' / 'src')]
    from mapworkshop.native import openbfme
    out = DIST / 'engine'
    if out.exists():
        shutil.rmtree(out)
    for old in DIST.glob('BFME2MapForge-Engine-*.zip'):
        old.unlink()
    (DIST / 'engine.iss').unlink(missing_ok=True)
    openbfme.runtime_bundle(destination=out)
    manifest = sha256(out / 'runtime.json')
    engine_id = manifest[:12]
    archive = DIST / f'BFME2MapForge-Engine-{engine_id}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(p for p in out.rglob('*') if p.is_file()):
            info = zipfile.ZipInfo(path.relative_to(out).as_posix(), STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with path.open('rb') as src, z.open(info, 'w') as dst:
                shutil.copyfileobj(src, dst, 1 << 22)
    url = f'https://github.com/{REPO}/releases/download/engine-{engine_id}/{archive.name}'
    (DIST / 'engine.iss').write_text(
        f'#define EngineId "{engine_id}"\n#define EngineHash "{manifest}"\n#define EngineZip "{archive.name}"\n'
        f'#define EngineUrl "{url}"\n#define EngineZipHash "{sha256(archive)}"\n'
        f'#define EngineZipSize "{archive.stat().st_size}"\n', encoding='utf-8')
    print(f'engine {engine_id}: {archive.name} {archive.stat().st_size / 1e6:.0f} MB -> {url}')


if __name__ == '__main__':
    main()
