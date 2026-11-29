"""The player's own presets: named sets of forge settings, kept in
presets.json in the app's settings folder. A name is only ever a JSON key,
never part of a path."""
import json
import os
import threading
from datetime import datetime

from companion import config

LIMIT = 100
LAST_FORGE = 'Last forge'      # kept automatically by the page after every Forge; not one of the user's 100
MAX_NAME = 40
_BAD = set('/\\:*?"<>|')
_lock = threading.Lock()


class PresetError(ValueError):
    pass


def _file():
    return config.STORE / 'presets.json'


def clean_name(name):
    name = (name or '').strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise PresetError(f'A preset name is 1 to {MAX_NAME} characters.')
    if any(c in _BAD or ord(c) < 32 for c in name):
        raise PresetError('A preset name can\'t contain / \\ : * ? " < > |')
    return name


def _read():
    try:
        data = json.loads(_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _write(data):
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, indent=2), encoding='utf-8')
    # Replace in one step, so a crash mid-write never leaves a half file.
    os.replace(tmp, path)


def list_presets():
    """In the order they were first saved."""
    return [{'name': k, 'settings': v.get('settings', {}), 'saved': v.get('saved')} for k, v in _read().items()]


def save(name, settings):
    name = clean_name(name)
    if not isinstance(settings, dict):
        raise PresetError('Preset settings must be an object.')
    # Presets hold settings, not a place: the spot and the seed stay out.
    settings = {k: v for k, v in settings.items() if k not in ('polygon', 'seed')}
    with _lock:
        data = _read()
        if name not in data and name != LAST_FORGE and sum(n != LAST_FORGE for n in data) >= LIMIT:
            raise PresetError(f'You have {LIMIT} presets already - delete one first.')
        data[name] = {'settings': settings, 'saved': datetime.now().isoformat(timespec='seconds')}
        _write(data)
    return {'name': name, **data[name]}


def delete(name):
    name = (name or '').strip()
    with _lock:
        data = _read()
        if name not in data:
            return False
        del data[name]
        _write(data)
    return True
