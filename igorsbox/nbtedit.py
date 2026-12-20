"""Any NBT file as a tree that can be changed (no Qt). Inside a world the saving goes through worldedit.commit, so it can be undone."""
import re
import time
from pathlib import Path

from .i18n import _tr
from . import nbt, worldedit

NUMBERS = {"byte": (nbt.Byte, 8), "short": (nbt.Short, 16), "int": (nbt.Int, 32), "long": (nbt.Long, 64)}
TYPES = {**{k: v[0] for k, v in NUMBERS.items()}, "float": nbt.Float, "double": nbt.Double, "text": nbt.Str, "list": nbt.List, "group": nbt.Compound, "bytes": nbt.Bytes, "ints": nbt.Ints, "longs": nbt.Longs}
TITLES = {"byte": _tr("Byte"), "short": _tr("Short"), "int": _tr("Whole number"), "long": _tr("Long"), "float": _tr("Decimal (float)"), "double": _tr("Decimal (double)"), "text": _tr("Text"), "list": _tr("List"),
          "group": _tr("Group"), "bytes": _tr("List of bytes"), "ints": _tr("List of whole numbers"), "longs": _tr("List of longs")}
BIG = 4096  # arrays above this are not shown to edit


def kind(v):
    for k in ("byte", "short", "int", "long", "float", "double", "text", "list", "group", "bytes", "ints", "longs"):
        if type(v) is TYPES[k]:
            return k
    return next((k for k, t in TYPES.items() if isinstance(v, t)), "text")


def items(v):
    """[(name or number, value)] of what is inside."""
    if isinstance(v, dict):
        return sorted(v.items(), key=lambda x: (not isinstance(x[1], (dict, list)), x[0].lower()))
    return list(enumerate(v)) if isinstance(v, list) else []


def text(v):
    k = kind(v)
    if k == "group" or k == "list":
        return _tr("{} things").format(len(v)) if len(v) != 1 else _tr("1 thing")
    if k == "bytes":
        return " ".join(str(b - 256 if b > 127 else b) for b in v) if len(v) <= BIG else _tr("{} values").format(len(v))
    if k in ("ints", "longs"):
        return " ".join(map(str, v.values())) if len(v) <= BIG else _tr("{} values").format(len(v))
    if k in ("float", "double"):
        return repr(float(v))
    return str(v)


def editable(v):
    k = kind(v)
    return k not in ("group", "list") and not (k in ("bytes", "ints", "longs") and len(v) > BIG)


def parse(k, s):
    """What the person typed -> the value, or ValueError with a text for people."""
    s = s.strip() if k != "text" else s
    if k == "text":
        if len(nbt._raw(s)) > 65535:
            raise ValueError(_tr("The text is too long."))
        return nbt.Str(s)
    if k in NUMBERS:
        t, bits = NUMBERS[k]
        s = {"true": "1", "false": "0"}.get(s.lower(), s) if k == "byte" else s
        if not re.fullmatch(r"[+-]?\d{1,20}", s):
            raise ValueError(_tr("This has to be a whole number."))
        n, top = int(s), 1 << bits - 1
        if not -top <= n < top:
            raise ValueError(_tr("It has to be between {} and {}.").format(-top, top - 1))
        return t(n)
    if k in ("float", "double"):
        try:
            return TYPES[k](float(s.replace(",", ".")))
        except ValueError:
            raise ValueError(_tr("This has to be a number, like 1.5")) from None
    if k == "bytes":
        return nbt.Bytes(bytes(parse("byte", x) % 256 for x in re.split(r"[\s,;]+", s) if x))
    if k in ("ints", "longs"):
        return TYPES[k].of([int(parse(k[:-1], x)) for x in re.split(r"[\s,;]+", s) if x])
    return TYPES[k]()


class File:
    """One open file. `steps` are for Undo: each one is a function that takes the change back."""

    def __init__(self, path, world=None):
        self.path = Path(path)
        self.world = Path(world) if world else next((d for d in self.path.absolute().parents if (d / "level.dat").is_file()), None)  # any file of a world is saved with the care of a world
        if self.path.stat().st_size > 64 * 1024 * 1024:
            raise ValueError(_tr("This file is too big to open here."))
        self.dat = worldedit.Dat(self.path)
        self.root, self.steps = self.dat.root, []

    def changed(self):
        return bool(self.steps) and self.dat.changed()

    def put(self, box, key, v):
        old = box[key]
        box[key] = v
        self.steps.append(lambda: box.__setitem__(key, old))

    def add(self, box, key, v):
        if isinstance(box, dict):
            if not key:
                raise ValueError(_tr("It needs a name."))
            if key in box:
                raise ValueError(_tr("There is already one with this name."))
            box[key] = v
            self.steps.append(lambda: box.pop(key))
        else:
            if len(box) and type(box[0]) is not type(v):
                raise ValueError(_tr("Everything in this list is of the type “{}”.").format(TITLES[kind(box[0])]))
            before = box.of
            box.append(v)
            box.of = box.of if len(box) > 1 else v.tag
            self.steps.append(lambda: (box.pop(), setattr(box, "of", before)))

    def drop(self, box, key):
        if isinstance(box, dict):
            order = list(box.items())
            del box[key]
            self.steps.append(lambda: (box.clear(), box.update(order)))
        else:
            v = box.pop(key)
            self.steps.append(lambda: box.insert(key, v))

    def rename(self, box, key, new):
        if not new or new in box:
            raise ValueError(_tr("It needs a name that is not there yet."))
        order = list(box.items())
        box.clear()
        box.update((new if k == key else k, v) for k, v in order)
        self.steps.append(lambda: (box.clear(), box.update(order)))

    def undo(self):
        if self.steps:
            self.steps.pop()()

    def save(self):
        """-> where the copy of the old one is"""
        data = self.dat.bytes()
        if self.world:
            copy = worldedit.commit(self.world, {self.path: data}, _tr("NBT of {}").format(self.path.name), {self.path: self.dat.seen})
        else:
            if worldedit.digest(self.path) != self.dat.seen:
                raise OSError(_tr("The file changed since it was opened here. Open it again."))
            copy = self.path.with_name(self.path.name + time.strftime(".%Y%m%d-%H%M%S.bak"))
            copy.write_bytes(self.path.read_bytes())
            worldedit._put(self.path, data)
        self.dat = worldedit.Dat(self.path)
        self.dat.root = self.root  # the tree on the screen keeps pointing at the same things
        self.steps = []
        return copy


def files_of(world):
    """[(title, file)] of what is worth opening in a world, without its chunks."""
    world = Path(world)
    out = [(_tr("The world (level.dat)"), world / "level.dat")] if (world / "level.dat").is_file() else []
    for d in ("players/data", "playerdata", "data", "dimensions"):
        for f in sorted((world / d).rglob("*.dat"))[:3000] if (world / d).is_dir() else []:
            out.append((f.relative_to(world).as_posix(), f))
    return out
