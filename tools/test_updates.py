"""Unit tests for the update check (src/companion/updates.py). No network:
GitHub's answer is stubbed.

    local\\winvenv\\Scripts\\python tools\\test_updates.py

Exits non-zero if any check fails.
"""
import hashlib
import io
import sys
import tempfile
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import companion  # noqa: E402
from companion import updates  # noqa: E402

SHA = 'ab' * 32


def release(tag, **extra):
    return {'tag_name': tag, 'html_url': f'https://github.com/{updates.REPO}/releases/tag/{tag}', 'draft': False,
            'prerelease': False, 'body': f'Fixes.\n\nSHA-256 of the installer: `{SHA}`\n',
            'assets': [{'name': updates.ASSET_NAME, 'size': 1234,
                        'browser_download_url': f'https://github.com/{updates.REPO}/releases/download/{tag}/x.exe'}],
            **extra}


def with_fetch(answer):
    """check() as it would go with GitHub answering `answer` (a release
    dict, or an exception to raise)."""
    def fake():
        if isinstance(answer, Exception):
            raise answer
        return answer
    original = updates.fetch_latest
    updates.fetch_latest = fake
    try:
        return updates.check(refresh=True)
    finally:
        updates.fetch_latest = original


def test_versions():
    assert updates.parse_version('v1.2.3') == (1, 2, 3)
    assert updates.parse_version('0.10') == (0, 10, 0)
    assert updates.parse_version('1.2.0-beta') is None
    assert updates.parse_version('') is None and updates.parse_version(None) is None
    assert updates.is_newer('v0.10.0', '0.9.9')
    assert updates.is_newer('0.5.3', '0.5.2')
    assert updates.is_newer('v1.0', '0.99.99')
    assert not updates.is_newer('v0.5.2', '0.5.2')
    assert not updates.is_newer('v0.5.1', '0.5.2')
    assert not updates.is_newer('v0.9.9', '0.10.0')
    assert not updates.is_newer('nightly', '0.5.2')
    assert updates.parse_version('0.9.6.1') == (0, 9, 6, 1) and updates.is_newer('v0.9.6.1', '0.9.6')
    assert updates.is_newer('v0.9.7', '0.9.6.1') and not updates.is_newer('v0.9.6', '0.9.6.1')


def test_sha_from_notes():
    assert updates.parse_sha256(f'SHA-256 of the installer: `{SHA}`') == SHA
    assert updates.parse_sha256(f'Notes\r\nSHA-256 of the installer: `{SHA.upper()}`\r\nmore') == SHA
    assert updates.parse_sha256('SHA-256 of the installer: `abc`') is None
    assert updates.parse_sha256('no hash here') is None
    assert updates.parse_sha256(None) is None


def test_check():
    current = companion.__version__
    major, minor, patch = updates.parse_version(current)[:3]
    newer = f'v{major}.{minor}.{patch + 1}'
    got = with_fetch(release(newer))
    assert got['available'] and got['version'] == newer[1:], got
    assert got['sha256'] == SHA and got['size'] == 1234 and got['asset_url'].endswith('x.exe')
    assert got['notes_url'].endswith(newer)
    assert with_fetch(release(f'v{current}')) == {'available': False}
    older = f'v{major}.{minor}.{patch - 1}' if patch else f'v{major}.{minor - 1}.99' if minor else 'v0.0.0'
    assert with_fetch(release(older)) == {'available': False}
    assert with_fetch(release(newer, prerelease=True)) == {'available': False}
    assert with_fetch(release(newer, draft=True)) == {'available': False}
    assert with_fetch(RuntimeError('offline')) == {'available': False}
    not_found = urllib.error.HTTPError(updates.LATEST_URL, 404, 'Not Found', {}, io.BytesIO(b''))
    assert with_fetch(not_found) == {'available': False}
    # The versioned installer (BFME2MapForge-<version>-Setup.exe) is preferred over the old name, which
    # releases keep for 0.9.0 and older; either alone is found.
    v = newer[1:]
    both = release(newer, assets=[{'name': updates.ASSET_NAME, 'size': 1, 'browser_download_url': 'old.exe'},
                                  {'name': updates.asset_name(v), 'size': 2, 'browser_download_url': 'new.exe'}])
    got = with_fetch(both)
    assert got['asset_url'] == 'new.exe' and got['size'] == 2, got
    only_new = release(newer, assets=[{'name': f'BFME2MapForge-{v}-Setup.exe', 'size': 3,
                                       'browser_download_url': 'new.exe'}])
    assert with_fetch(only_new)['asset_url'] == 'new.exe'
    wrong = release(newer, assets=[{'name': 'BFME2MapForge-0.0.1-Setup.exe', 'size': 4, 'browser_download_url': 'x'}])
    assert with_fetch(wrong)['asset_url'] is None          # another version's installer is never taken
    # No installer attached: still a notice, nothing to install.
    bare = with_fetch(release(newer, assets=[]))
    assert bare['available'] and bare['asset_url'] is None
    # The answer is kept for the session: a later failure doesn't change it.
    with_fetch(release(newer))
    original = updates.fetch_latest
    updates.fetch_latest = lambda: (_ for _ in ()).throw(RuntimeError('should not be asked'))
    try:
        assert updates.check()['available']
    finally:
        updates.fetch_latest = original


def test_download_verifies():
    data = b'installer bytes' * 1000
    folder = Path(tempfile.mkdtemp(prefix='forge-update-test-'))
    source = folder / 'source.exe'
    source.write_bytes(data)
    url = source.as_uri()
    good = {'asset_url': url, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    out = folder / 'out'
    out.mkdir()
    assert updates.download(good, out).read_bytes() == data
    for bad in ({**good, 'size': len(data) + 1}, {**good, 'sha256': SHA}):
        try:
            updates.download(bad, out)
        except ValueError:
            assert not (out / updates.ASSET_NAME).exists()
        else:
            raise AssertionError('a mismatched download was accepted')
    assert updates.download({**good, 'sha256': None}, out).exists()


def main():
    tests = [test_versions, test_sha_from_notes, test_check, test_download_verifies]
    failed = 0
    for test in tests:
        try:
            test()
            print(f'ok   {test.__name__}')
        except Exception as error:
            failed += 1
            print(f'FAIL {test.__name__}: {type(error).__name__} {error}')
    print(f'\n{len(tests) - failed}/{len(tests)} update tests passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
