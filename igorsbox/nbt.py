"""Reads and writes NBT without losing anything (no Qt): what is not changed comes out byte for byte as it was.

Numbers keep their type (Byte, Short, Int, Long, Float, Double), and so do lists (the type of what is inside) and arrays."""
import gzip
import struct
import zlib
from array import array

from .i18n import _tr

MAX_DEPTH = 512


class Byte(int):
    tag = 1


class Short(int):
    tag = 2


class Int(int):
    tag = 3


class Long(int):
    tag = 4


class Float(float):
    tag = 5


class Double(float):
    tag = 6


class Bytes(bytes):
    """A byte array."""
    tag = 7


class Str(str):
    tag = 8


class List(list):
    tag = 9

    def __init__(self, items=(), of=0):
        super().__init__(items)
        self.of = of


class Compound(dict):
    tag = 10


class _Array:
    """Numbers kept as the bytes of the file; they are only opened when somebody asks."""
    __slots__ = ("raw",)

    def __init__(self, raw=b""):
        self.raw = bytes(raw)

    def __len__(self):
        return len(self.raw) // self.size

    def __eq__(self, o):
        return type(o) is type(self) and o.raw == self.raw

    __hash__ = None

    def values(self):
        a = array(self.code, self.raw)
        if struct.pack("=H", 1) != struct.pack(">H", 1):
            a.byteswap()
        return a

    @classmethod
    def of(cls, values):
        return cls(struct.pack(f">{len(values)}{cls.code}", *values))

    def __repr__(self):
        return f"{type(self).__name__}({len(self)})"


class Ints(_Array):
    tag, size, code = 11, 4, "i"


class Longs(_Array):
    tag, size, code = 12, 8, "q"


class BadNBT(ValueError):
    pass


def _text(raw):
    """Java writes text in its own UTF-8: character 0 in two bytes and emojis as a pair of three bytes."""
    try:
        s = raw.decode("ascii")
        return s
    except UnicodeDecodeError:
        pass
    try:
        s = raw.replace(b"\xc0\x80", b"\0").decode("utf-8", "surrogatepass")
        return s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")  # joins the pairs
    except UnicodeDecodeError as e:
        raise BadNBT(str(e)) from None


def _raw(s):
    if s.isascii() and "\0" not in s:
        return s.encode("ascii")
    out = bytearray()
    for c in s:
        n = ord(c)
        if n == 0:
            out += b"\xc0\x80"
        elif n > 0xFFFF:
            n -= 0x10000
            out += (chr(0xD800 + (n >> 10)) + chr(0xDC00 + (n & 0x3FF))).encode("utf-8", "surrogatepass")
        else:
            out += c.encode("utf-8", "surrogatepass")
    return bytes(out)


_H, _h, _i, _q, _f, _d, _b = (struct.Struct(">" + c) for c in "Hhiqfdb")
_NUM = {1: (_b, 1, Byte), 2: (_h, 2, Short), 3: (_i, 4, Int), 4: (_q, 8, Long), 5: (_f, 4, Float), 6: (_d, 8, Double)}
_ARR = {7: (1, Bytes), 11: (4, Ints), 12: (8, Longs)}


def _payload(data, pos, t, depth):
    if t in _NUM:
        st, n, cls = _NUM[t]
        return cls(st.unpack_from(data, pos)[0]), pos + n
    if t == 8:
        n = _H.unpack_from(data, pos)[0]
        pos += 2
        if pos + n > len(data):
            raise BadNBT("text")
        return Str(_text(data[pos:pos + n])), pos + n
    if t in _ARR:
        size, cls = _ARR[t]
        n = _i.unpack_from(data, pos)[0] * size
        pos += 4
        if n < 0 or pos + n > len(data):
            raise BadNBT("array")
        return cls(data[pos:pos + n]), pos + n
    if depth > MAX_DEPTH:
        raise BadNBT("depth")
    if t == 10:
        out = Compound()
        while True:
            t = data[pos]
            pos += 1
            if not t:
                return out, pos
            n = _H.unpack_from(data, pos)[0]
            pos += 2
            k = _text(data[pos:pos + n])
            out[k], pos = _payload(data, pos + n, t, depth + 1)
    if t == 9:
        of, n = data[pos], _i.unpack_from(data, pos + 1)[0]
        pos += 5
        out = List(of=of)
        if n > len(data) or (n > 0 and not of):
            raise BadNBT("list")
        for _ in range(n):
            v, pos = _payload(data, pos, of, depth + 1)
            out.append(v)
        return out, pos
    raise BadNBT(_tr('bad tag {}').format(t))


def loads(data):
    """-> (name of the root, Compound)"""
    try:
        if data[0] != 10:
            raise BadNBT(_tr('bad tag {}').format(data[0]))
        n = _H.unpack_from(data, 1)[0]
        root, _end = _payload(data, 3 + n, 10, 0)
        return _text(data[3:3 + n]), root
    except (IndexError, struct.error) as e:
        raise BadNBT(_tr("The file ends in the middle.")) from e


def _write(out, v):
    t = v.tag
    if t in _NUM:
        out += _NUM[t][0].pack(v)
    elif t == 8:
        raw = _raw(v)
        if len(raw) > 65535:
            raise BadNBT(_tr("A text is too long for Minecraft."))
        out += _H.pack(len(raw))
        out += raw
    elif t == 7:
        out += _i.pack(len(v))
        out += v
    elif t in (11, 12):
        out += _i.pack(len(v))
        out += v.raw
    elif t == 9:
        of = v[0].tag if v else v.of
        if any(x.tag != of for x in v):
            raise BadNBT("mixed list")
        out.append(of)
        out += _i.pack(len(v))
        for x in v:
            _write(out, x)
    else:
        for k, x in v.items():
            raw = _raw(k)
            out.append(x.tag)
            out += _H.pack(len(raw))
            out += raw
            _write(out, x)
        out.append(0)


def dumps(root, name=""):
    raw = _raw(name)
    out = bytearray(b"\x0a" + _H.pack(len(raw)) + raw)
    _write(out, root)
    return bytes(out)


def unpack(data, limit=512 * 1024 * 1024):
    """Opens gzip or zlib, or gives it back when it is not packed."""
    if data[:2] == b"\x1f\x8b":
        d = zlib.decompressobj(31)
    elif data[:1] == b"\x78":
        d = zlib.decompressobj()
    else:
        return data
    try:
        out = d.decompress(data, limit)
    except zlib.error as e:
        raise BadNBT(_tr("The file is damaged.")) from e
    if d.unconsumed_tail:
        raise BadNBT(_tr("The file is too big."))
    if not d.eof:
        raise BadNBT(_tr("The file ends in the middle."))
    return out


def read(path):
    """-> (name, Compound) of a .dat file"""
    with open(path, "rb") as f:
        return loads(unpack(f.read()))


def pack(root, name=""):
    return gzip.compress(dumps(root, name), 6, mtime=0)


def plain(v):
    """Numbers, texts, lists and dicts of Python, to look at or compare."""
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [plain(x) for x in v]
    if isinstance(v, _Array):
        return list(v.values())
    if isinstance(v, Bytes):
        return list(v)
    return str(v) if isinstance(v, str) else float(v) if isinstance(v, float) else int(v)
