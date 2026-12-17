"""engine_install (Get the game engine view): the download is checked before anything is unpacked, an unsafe archive
is refused, a cancel leaves nothing behind, and a good engine ends up in place, replacing an older one.

A local web server stands in for GitHub, serving the build's engine zip (dist/BFME2MapForge-Engine-<id>.zip) when
it is there; without it the full install is skipped and the refusals are still checked with small archives.

    local\\winvenv\\Scripts\\python tools\\test_engine_install.py
"""
import hashlib
import http.server
import io
import shutil
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor' / 'bfme2-map-studio' / 'src')]
from companion import engine_install as ei  # noqa: E402

results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f'  - {detail}' if detail and not ok else ''), flush=True)


class Files(http.server.SimpleHTTPRequestHandler):
    slow = False

    def log_message(self, *args):
        pass

    def copyfile(self, source, out):
        if not Files.slow:
            return super().copyfile(source, out)
        import time
        try:
            while chunk := source.read(256 * 1024):
                out.write(chunk)
                time.sleep(0.05)
        except OSError:            # the client stopped reading (a cancel)
            pass


def serve(folder):
    handler = lambda *a, **k: Files(*a, directory=str(folder), **k)  # noqa: E731
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def zip_bytes(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for name, data in entries:
            z.writestr(name, data)
    return buffer.getvalue()


def use(data_dir, url, zip_sha, zip_size):
    ei.data_root = lambda: data_dir
    ei.URL, ei.ZIP_SHA256, ei.ZIP_SIZE = url, zip_sha, zip_size


def main():
    work = Path(tempfile.mkdtemp(prefix='forge-engine-get-'))
    site = work / 'site'
    site.mkdir()
    server = serve(site)
    base = f'http://127.0.0.1:{server.server_address[1]}'
    real = dict(url=ei.URL, sha=ei.ZIP_SHA256, size=ei.ZIP_SIZE, hash=ei.ENGINE_HASH)
    # 0. The app downloads the engine the build ships (dist/engine.iss, which the installer uses), when it is here.
    for iss in (ROOT / 'dist' / 'engine.iss', Path('E:/Projects/bfme2-companion/dist/engine.iss')):
        if iss.is_file():
            import re
            built = dict(re.findall(r'#define (\w+) "?([^"\n]*)"?', iss.read_text(encoding='utf-8')))
            mine = dict(EngineId=ei.ENGINE_ID, EngineHash=ei.ENGINE_HASH, EngineZip=ei.ZIP_NAME, EngineUrl=ei.URL,
                        EngineZipHash=ei.ZIP_SHA256, EngineZipSize=str(ei.ZIP_SIZE))
            wrong = {k: (v, built.get(k)) for k, v in mine.items() if built.get(k) != v}
            check(f'the app gets the engine the build ships ({iss})', not wrong, wrong)
            break
    else:
        print('--   no dist/engine.iss: the engine constants are not compared with the build', flush=True)
    try:
        # 1. A download that is not the expected file: refused before unpacking, nothing installed.
        bad = zip_bytes([('runtime.json', b'{}')])
        (site / 'bad.zip').write_bytes(bad)
        data = work / 'data1'
        use(data, f'{base}/bad.zip', real['sha'], len(bad))
        ei.install()
        p = ei.progress()
        check('a download with the wrong SHA-256 is refused', p['state'] == 'failed' and 'SHA-256' in p['error'], p)
        check('...and nothing is unpacked or left behind', not (data / 'engine').exists()
              and not (data / 'engine.new').exists() and not (data / 'engine-download').exists(),
              sorted(x.name for x in data.iterdir()) if data.exists() else [])

        # 2. A download of the wrong size: refused.
        use(data, f'{base}/bad.zip', hashlib.sha256(bad).hexdigest(), len(bad) + 5)
        ei.install()
        p = ei.progress()
        check('a download of the wrong size is refused', p['state'] == 'failed' and 'bytes' in p['error'], p)

        # 3. An archive with an entry outside its folder (its SHA-256 the expected one): refused, nothing written
        #    outside.
        for evil in ('../escaped.txt', '/abs.txt', 'a/../../escaped.txt', 'C:/x.txt', 'dir\\..\\x.txt'):
            z = zip_bytes([('runtime.json', b'{}'), (evil, b'x')])
            (site / 'evil.zip').write_bytes(z)
            use(data, f'{base}/evil.zip', hashlib.sha256(z).hexdigest(), len(z))
            ei.install()
            p = ei.progress()
            check(f'an archive entry {evil!r} is refused', p['state'] == 'failed' and 'unsafe' in p['error'], p)
        check('...and nothing was written outside the engine folder', not (work / 'escaped.txt').exists()
              and not (data / 'escaped.txt').exists() and not (data / 'engine').exists())

        # 4. An archive that is not this version's engine (its manifest differs): refused after unpacking, the
        #    unpacked files removed.
        z = zip_bytes([('runtime.json', b'{"not": "the engine"}'), ('game/x.txt', b'x')])
        (site / 'other.zip').write_bytes(z)
        use(data, f'{base}/other.zip', hashlib.sha256(z).hexdigest(), len(z))
        ei.install()
        p = ei.progress()
        check('an engine that is not the expected one is refused', p['state'] == 'failed'
              and 'not the expected one' in p['error'] and not (data / 'engine.new').exists(), p)

        # 5. The real engine, when the build made one.
        engine_zip = ROOT / 'dist' / real['url'].rsplit('/', 1)[1]
        if not engine_zip.is_file():
            engine_zip = Path('E:/Projects/bfme2-companion/dist') / engine_zip.name
        if engine_zip.is_file():
            shutil.copyfile(engine_zip, site / engine_zip.name)
            data = work / 'data2'
            use(data, f'{base}/{engine_zip.name}', real['sha'], real['size'])
            # an older engine already there: replaced
            (data / 'engine').mkdir(parents=True)
            (data / 'engine' / 'runtime.json').write_text('{"older": true}')
            check('an older engine reads as outdated', ei.outdated() and ei.installed() is None)
            Files.slow = True
            ei.start()
            import time
            seen = set()
            while ei.progress()['state'] in ('downloading', 'checking', 'unpacking'):
                seen.add(ei.progress()['state'])
                if ei.progress()['done'] > 2_000_000:
                    ei.cancel()
                time.sleep(0.05)
            p = ei.progress()
            check('a cancel stops the download and leaves the older engine as it was',
                  p['state'] == 'cancelled' and (data / 'engine' / 'runtime.json').read_text() == '{"older": true}'
                  and not (data / 'engine-download').exists(), p)
            Files.slow = False
            swapped = []
            ei.start(before_swap=lambda: swapped.append(True))
            while ei.progress()['state'] in ('downloading', 'checking', 'unpacking'):
                time.sleep(0.1)
            p = ei.progress()
            check('the real engine downloads, checks out and is put in place', p['state'] == 'done'
                  and ei.installed() == data / 'engine', p)
            check('...the app is told just before the older engine is replaced', swapped == [True])
            check('...no partial files are left', sorted(x.name for x in data.iterdir()) == ['engine'],
                  [str(x.relative_to(data)) for x in data.rglob('*') if not x.is_relative_to(data / 'engine')])
            from mapworkshop.native import engine_bundle
            try:
                engine_bundle.load(data / 'engine')
                complete = True
            except Exception as error:
                complete = str(error)
            check('...and every engine file matches its manifest', complete is True, complete)
        else:
            print('--   the build\'s engine zip is not here: the full install is not checked', flush=True)
    finally:
        server.shutdown()
        shutil.rmtree(work, ignore_errors=True)
    print(f'\n{sum(results)}/{len(results)} engine install checks passed')
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
