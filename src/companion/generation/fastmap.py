"""The map's objects read back faster: Map.objects() of the toolkit decodes the whole ObjectsList from its bytes on every
call, and a forge asks some fifty times (a tenth of its time). Here each object's bytes are decoded once and remembered;
what is returned is a fresh dict each time, as before, so a caller may change it."""
import struct

HEAD = struct.Struct('<IHI')            # a chunk's name, version and size


def objects(self):
    chunk = self.chunk('ObjectsList')
    if chunk.version != 3:
        return _original(self)
    data, known = bytes(chunk.data), self.__dict__.setdefault('_decoded', {})
    out, at, end = [], 0, len(data)
    while at < end:
        if at + HEAD.size > end:
            return _original(self)          # (cut short: the toolkit says what is wrong)
        name, version, size = HEAD.unpack_from(data, at)
        whole = data[at:at + HEAD.size + size]
        at += HEAD.size + size
        o = known.get(whole)
        if o is None:
            if at > end or version != 3 or self.names.get(name) != 'Object':
                return _original(self)
            o = known[whole] = _one(self, whole)
        out.append(dict(index=len(out), **o) if 'properties' not in o else
                   dict(dict(index=len(out), **o), properties=list(o['properties'])))
    return out


def _one(m, whole):
    """One object chunk's values, by the toolkit's own reader."""
    from mapworkshop.formats import sections
    (o,) = sections.decode('ObjectsList', 3, whole, m)
    return o


def install():
    global _original
    from mapworkshop.formats.map import Map
    if Map.objects is not objects:
        _original, Map.objects = Map.objects, objects
