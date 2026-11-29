"""Update notice and self-update from the project's GitHub releases.

One anonymous request to GitHub's public API per session: no account, no
personal data, only a generic User-Agent. Any failure (offline, rate limit,
the repo still private and answering 404) quietly reads as "no update".
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

REPO = 'tylerb96/bfme2-map-forge'
LATEST_URL = f'https://api.github.com/repos/{REPO}/releases/latest'
RELEASES_PAGE = f'https://github.com/{REPO}/releases'
ASSET_NAME = 'BFME2MapForge-Setup.exe'    # the name 0.9.0 and older look for: every release keeps a copy for them
USER_AGENT = 'BFME2-Map-Forge'
TIMEOUT = 5
# Inno Setup: no wizard, no message boxes, close the running app (we are it).
SILENT_ARGS = ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CLOSEAPPLICATIONS']

NO_UPDATE = {'available': False}
_cache = None
_lock = threading.Lock()


def parse_version(text):
    """'v1.2.3' -> (1, 2, 3); a fourth part for a small follow-up release ('0.9.6.1' -> (0, 9, 6, 1), newer
    than 0.9.6). None for anything else, pre-releases ('1.2.0-beta') included, so they are never offered."""
    match = re.fullmatch(r'v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?', (text or '').strip())
    if not match:
        return None
    *main, extra = match.groups()
    return tuple(int(part or 0) for part in main) + ((int(extra),) if extra else ())


def is_newer(tag, current):
    latest, mine = parse_version(tag), parse_version(current)
    return bool(latest and mine and latest > mine)


def parse_sha256(notes):
    """The installer's hash from the release notes' line
    "SHA-256 of the installer: `<hex>`", or None."""
    match = re.search(r'SHA-?256[^`\n]*`([0-9a-fA-F]{64})`', notes or '')
    return match.group(1).lower() if match else None


def asset_name(version):
    """The installer people download, named by its version ('0.9.5' -> BFME2MapForge-0.9.5-Setup.exe), so
    each release's download has its own name (owner, 2026-11-29)."""
    return f'BFME2MapForge-{version}-Setup.exe'


def fetch_latest():
    """GitHub's latest-release JSON. Raises on any network or HTTP error."""
    request = urllib.request.Request(LATEST_URL, headers={'User-Agent': USER_AGENT,
                                                           'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode('utf-8'))


def _evaluate(release, current):
    if not isinstance(release, dict) or release.get('draft') or release.get('prerelease'):
        return dict(NO_UPDATE)
    tag = release.get('tag_name') or ''
    if not is_newer(tag, current):
        return dict(NO_UPDATE)
    version = '.'.join(map(str, parse_version(tag)))
    assets = release.get('assets') or []
    # The versioned installer first; the old name for releases made before it.
    asset = (next((a for a in assets if a.get('name') == asset_name(version)), None)
             or next((a for a in assets if a.get('name') == ASSET_NAME), None))
    return {
        'available': True,
        'version': version,
        'notes_url': release.get('html_url') or RELEASES_PAGE,
        'asset_url': asset.get('browser_download_url') if asset else None,
        'sha256': parse_sha256(release.get('body')),
        'size': asset.get('size') if asset else None,
    }


def check(refresh=False):
    """Whether a newer release exists; asked once per session."""
    global _cache
    with _lock:
        if _cache is None or refresh:
            from companion import __version__
            try:
                _cache = _evaluate(fetch_latest(), __version__)
            except Exception:
                _cache = dict(NO_UPDATE)
        return dict(_cache)


def can_install():
    """Only the installed .exe replaces itself; a source checkout updates
    through git, so it gets a link to the releases page instead."""
    return bool(getattr(sys, 'frozen', False))


def download(info, folder=None):
    """Stream the installer to a fresh temp folder and check it is the file
    the release describes (size, and SHA-256 when the notes give one).
    Returns its path; raises ValueError on a mismatch."""
    folder = Path(folder or tempfile.mkdtemp(prefix='bfme2-forge-update-'))
    target = folder / ASSET_NAME
    digest, size = hashlib.sha256(), 0
    request = urllib.request.Request(info['asset_url'], headers={'User-Agent': USER_AGENT,
                                                                  'Accept': 'application/octet-stream'})
    with urllib.request.urlopen(request, timeout=30) as response, open(target, 'wb') as out:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
            size += len(chunk)
            out.write(chunk)
    try:
        if info.get('size') and size != info['size']:
            raise ValueError(f'the download is {size} bytes, the release says {info["size"]}')
        if info.get('sha256') and digest.hexdigest() != info['sha256']:
            raise ValueError('the download does not match the SHA-256 in the release notes')
    except ValueError:
        target.unlink(missing_ok=True)
        raise
    return target


def launch_installer(path):
    """Start the installer on its own: it closes this app, replaces it and
    starts the new version (installer.iss's silent [Run] entry)."""
    log = Path(path).with_name('install.log')
    args = [str(path), *SILENT_ARGS, f'/LOG={log}']
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        # Out of any job the app runs in, so closing the app can't end it too.
        subprocess.Popen(args, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, close_fds=True)
    except OSError:
        subprocess.Popen(args, creationflags=flags, close_fds=True)
