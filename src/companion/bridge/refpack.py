"""RefPack compression for .map files, the way the stock maps are stored.

Every stock and community map is an "EAR\\0" container: the uncompressed
size, then a RefPack (EA's LZ77 variant) stream. The toolkit writes plain
"CkMp" maps, which the game also reads, but at 6-7 MB a generated map is
eight times the size of a typical community map - and BFME2's multiplayer
map transfer, which sends the host's map to every player, is slow and
fragile with files that large (players reported it hanging). Compressed, a
generated map is typically well under 1 MB.

The encoder is a greedy LZ77 with a hash of the next three bytes; it writes
only the command forms the toolkit's own decoder
(mapworkshop.formats.map_archive.refpack) accepts, and pack_map() checks
its output by decoding it again before returning.
"""
import struct

MAX_DISTANCE = 131072
MAX_COUNT = 1028
MIN_MATCH = 3


def _emit_literals(out, data, start, end):
    """Literal-only blocks (4..112 bytes, multiples of 4). Returns the
    leftover 0-3 literals' start, to ride on the next copy command."""
    while end - start >= 4:
        n = min(112, (end - start) // 4 * 4)
        out.append(0xE0 | (n // 4 - 1))
        out += data[start:start + n]
        start += n
    return start


def _emit_copy(out, data, lit_start, lit_end, distance, count):
    literal = lit_end - lit_start
    d = distance - 1
    if count <= 10 and distance <= 1024:
        out.append(((d >> 8) << 5) | ((count - 3) << 2) | literal)
        out.append(d & 0xFF)
    elif count <= 67 and distance <= 16384:
        out.append(0x80 | (count - 4))
        out.append((literal << 6) | (d >> 8))
        out.append(d & 0xFF)
    else:
        c = count - 5
        out.append(0xC0 | ((d >> 16) << 4) | ((c >> 8) << 2) | literal)
        out.append((d >> 8) & 0xFF)
        out.append(d & 0xFF)
        out.append(c & 0xFF)
    out += data[lit_start:lit_end]


def compress(data: bytes) -> bytes:
    """RefPack stream (header 0x10FB + 3- or 4-byte size) for `data`."""
    n = len(data)
    out = bytearray()
    if n < 1 << 24:
        out += b'\x10\xfb' + n.to_bytes(3, 'big')
    else:
        out += b'\x90\xfb' + n.to_bytes(4, 'big')
    table = {}
    i = 0
    lit = 0                      # start of pending literals
    mv = memoryview(data)
    while i + MIN_MATCH <= n:
        key = data[i:i + 3]
        cand = table.get(key)
        table[key] = i
        best_len = 0
        if cand is not None and i - cand <= MAX_DISTANCE:
            # Extend the match quickly: grow in doubling steps, then refine.
            limit = min(MAX_COUNT, n - i)
            length = 3
            step = 4
            while length < limit:
                nxt = min(limit, length + step)
                if mv[cand + length:cand + nxt] == mv[i + length:i + nxt]:
                    length = nxt
                    step *= 2
                elif step > 1:
                    step //= 2
                else:
                    break
            best_len = length
            distance = i - cand
            # Short copies at long distances cost more than literals.
            if best_len == 3 and distance > 1024:
                best_len = 0
            elif best_len == 4 and distance > 16384:
                best_len = 0
        if best_len >= MIN_MATCH:
            lit = _emit_literals(out, data, lit, i)
            _emit_copy(out, data, lit, i, distance, best_len)
            # Index a few positions inside the match so later data can find it.
            end = i + best_len
            for j in range(i + 1, min(end, n - 2), 1 if best_len < 16 else 4):
                table[data[j:j + 3]] = j
            i = end
            lit = i
        else:
            i += 1
    lit = _emit_literals(out, data, lit, n)
    out.append(0xFC | (n - lit))
    out += data[lit:n]
    return bytes(out)


def exit_with_parent(every=2.0):
    """In the app's compression worker (app._pack_in_worker): end this
    process when the app that started it is gone. A worker whose app was
    killed - not closed - otherwise waited forever, holding memory and its
    files (in the installed app: a stray BFME2MapForge.exe)."""
    import multiprocessing
    import os
    import threading
    import time
    parent = multiprocessing.parent_process()
    if parent is None:
        return

    def watch():
        while parent.is_alive():
            time.sleep(every)
        os._exit(0)
    threading.Thread(target=watch, name='exit-with-parent', daemon=True).start()


def pack_map(plain: bytes) -> bytes:
    """A plain CkMp map as an EAR container, verified by decoding it again."""
    if plain[:4] != b'CkMp':
        raise ValueError('Not a plain CkMp map')
    packed = b'EAR\0' + struct.pack('<I', len(plain)) + compress(plain)
    from mapworkshop.formats.map_archive import unpack
    if unpack(packed) != plain:
        raise ValueError('RefPack round trip failed')
    return packed
