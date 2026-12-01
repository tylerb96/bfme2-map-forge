"""Several maps at once, side by side (owner 2026-11-30: "When a user wants more than 1 map at once can we use
parallel processing based on available cores to create them?").

Each map is forged in a worker process (spawn, as the map packer's), the finished result sent back whole
(pickled; ~14 MB, 0.02 s) and kept as a project exactly as a single forge is. Workers: half the cores (a
forge's noise already uses threads - each worker gets 2, as the test tools run), no more than the free
memory allows (~1.5 GB a forge) and never more than the maps asked for."""
import ctypes
import os
import threading
import uuid

GB_PER_FORGE = 1.5
NOISE_THREADS = '2'
MOST = 8

_lock = threading.Lock()
_pool = {'executor': None, 'size': 0}
BATCHES = {}


def free_gb():
    """Free physical memory in GB (Windows); None if it can't be read."""
    try:
        class Status(ctypes.Structure):
            _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                        ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                        ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                        ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                        ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
        s = Status()
        s.dwLength = ctypes.sizeof(Status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return s.ullAvailPhys / 2 ** 30
    except Exception:
        pass
    return None


def workers_for(count):
    """How many maps to forge side by side for `count` asked for."""
    by_cores = max(1, (os.cpu_count() or 2) // 2)
    gb = free_gb()
    by_memory = max(1, int(gb // GB_PER_FORGE)) if gb is not None else by_cores
    return max(1, min(count, by_cores, by_memory, MOST))


def _init():
    """In each worker, before the generator is imported: a couple of noise threads (it runs beside others),
    and end with the app."""
    os.environ['BFME2_FBM_WORKERS'] = NOISE_THREADS
    from companion.bridge.refpack import exit_with_parent
    exit_with_parent()


def _job(body):
    from companion import forging
    try:
        return 'ok', forging.forge(body)
    except forging.BadRequest as error:
        return 'bad', str(error)


def _executor(size):
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    with _lock:
        if _pool['executor'] is not None and _pool['size'] >= size:
            return _pool['executor']
        if _pool['executor'] is not None:
            _pool['executor'].shutdown(wait=False, cancel_futures=False)
        _pool['executor'] = ProcessPoolExecutor(size, mp_context=multiprocessing.get_context('spawn'), initializer=_init)
        _pool['size'] = size
        return _pool['executor']


def start(bodies, register):
    """Forge every request (dicts as forging.forge takes) side by side. `register(result)` turns a finished
    result into the page's response (a project); it runs here, as each map finishes. Returns the batch id."""
    batch_id = uuid.uuid4().hex
    size = workers_for(len(bodies))
    ex = _executor(size)
    batch = BATCHES[batch_id] = dict(total=len(bodies), done=[], errors=[], futures=[], workers=size,
                                     stopped=False, lock=threading.Lock())

    def finished(future):
        if future.cancelled():
            return
        try:
            kind, value = future.result()
            out = register(value) if kind == 'ok' else None
        except Exception as error:           # a worker that died, or a register failure
            kind, value, out = 'bad', f'{type(error).__name__}: {error}', None
        with batch['lock']:
            if kind == 'ok':
                batch['done'].append(out)
            else:
                batch['errors'].append(value)
    for body in bodies:
        f = ex.submit(_job, body)
        f.add_done_callback(finished)
        batch['futures'].append(f)
    return batch_id


def status(batch_id):
    b = BATCHES.get(batch_id)
    if b is None:
        return None
    with b['lock']:
        cancelled = sum(1 for f in b['futures'] if f.cancelled())
        left = b['total'] - len(b['done']) - len(b['errors']) - cancelled
        return dict(total=b['total'], done=list(b['done']), errors=list(b['errors']), left=max(0, left),
                    workers=b['workers'], stopped=b['stopped'])


def stop(batch_id):
    """Maps not yet started are dropped; the ones being forged finish."""
    b = BATCHES.get(batch_id)
    if b is not None:
        b['stopped'] = True
        for f in b['futures']:
            f.cancel()


def shutdown():
    ex = _pool['executor']
    if ex is not None:
        ex.shutdown(wait=False, cancel_futures=True)
