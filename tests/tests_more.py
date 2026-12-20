"""A tiny NBT writer, to make the structure file the tests use."""
import gzip, struct


def nbt(v):
    """(tag, payload) of a small NBT writer: int, str, list of one type, dict."""
    if isinstance(v, int):
        return 3, struct.pack(">i", v)
    if isinstance(v, str):
        b = v.encode(); return 8, struct.pack(">H", len(b)) + b
    if isinstance(v, list):
        xs = [nbt(x) for x in v]
        return 9, bytes([xs[0][0] if xs else 0]) + struct.pack(">i", len(xs)) + b"".join(x[1] for x in xs)
    out = b""
    for k, x in v.items():
        t, p = nbt(x); out += bytes([t]) + struct.pack(">H", len(k)) + k.encode() + p
    return 10, out + b"\0"


def cube(version):
    """A 3x3x3 gold cube, as a structure block would save it."""
    d = {"DataVersion": version, "size": [3, 3, 3], "palette": [{"Name": "minecraft:gold_block"}], "entities": [],
         "blocks": [{"pos": [x, y, z], "state": 0} for x in range(3) for y in range(3) for z in range(3)]}
    return gzip.compress(b"\x0a\x00\x00" + nbt(d)[1])
