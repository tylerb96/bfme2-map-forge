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

Beside the runtime (outside runtime.json, so the engine's id is unchanged) the zip carries what its licences
ask of anyone who passes it on: licenses/ (OpenBFME's NOTICE with Electronic Arts' additional GPL terms, the
licences of the third-party code built into OpenBFME, and Godot's licence with its third-party notices, as
Engine.get_license_text/get_copyright_info/get_license_info print them; packaging/engine_licenses/) and
CREDITS.txt: who made it and where the exact source of this build is.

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
LICENSES = Path(__file__).resolve().parent / 'engine_licenses'
STUDIO_FORK = 'https://github.com/tylerb96/bfme2-map-studio'
ENGINE_FORK = 'https://github.com/tylerb96/openbfme-godot'


def credits(revision, godot):
    """CREDITS.txt: who made the engine and where this build's exact source is (GPL-3.0 section 6)."""
    return f"""BFME2 Map Forge - the game engine view's engine
=================================================

This download is OpenBFME, run by the Godot engine. It is not Map Forge's own code, and it is not made
by, affiliated with or endorsed by Electronic Arts. It contains no game files: it reads your own installed
copy of The Rise of the Witch-king.

OpenBFME - The Battle for Middle-earth II: The Rise of the Witch-king 2.01 rebuilt in Godot
  by the Open-BFME project: https://github.com/Open-BFME/openbfme-godot
  (Open-BFME also made the BFME2 reference rebuild https://github.com/Open-BFME/Open-BFME-2, now
  https://github.com/Open-BFME/BFME2-Rebuild, and https://github.com/Open-BFME/Open-BFME-1.)
  This build is from NotNBR's fork https://github.com/NotNBR/openbfme-godot (OpenBFME with the
  additions bfme2-map-studio needs), revision {revision}.
  Licence: GNU GPL version 3 with Electronic Arts' additional terms: licenses/OpenBFME-LICENSE and
  licenses/OpenBFME-NOTICE.txt. The NOTICE also names the third-party code built into OpenBFME; their
  licences are in licenses/.

bfme2-map-studio - the map toolkit Map Forge is built on, whose Godot viewer draws the pictures
  by NotNBR: https://github.com/NotNBR/bfme2-map-studio
  Licence: GNU GPL version 3.

Godot Engine {godot} - https://godotengine.org
  Licence: MIT, with the notices of the third-party code in it: licenses/Godot-LICENSE.txt

Source code
  OpenBFME as built here: revision {revision}, at {ENGINE_FORK}/tree/{revision}
  (also NotNBR's https://github.com/NotNBR/openbfme-godot).
  bfme2-map-studio: {STUDIO_FORK} (each Map Forge release pins the commit it uses:
  https://github.com/{REPO}).
  Godot {godot}: https://github.com/godotengine/godot/tree/{godot}-stable
"""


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
    import json
    runtime = json.loads((out / 'runtime.json').read_text(encoding='utf-8'))
    shutil.copytree(LICENSES, out / 'licenses', dirs_exist_ok=True)     # beside OpenBFME's LICENSE
    (out / 'CREDITS.txt').write_text(credits(runtime['engine']['revision'], runtime['godot']), encoding='utf-8')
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
