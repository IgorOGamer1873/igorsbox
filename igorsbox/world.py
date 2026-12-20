"""A Minecraft world on disk (no Qt): its dimensions, chunks and players, from 1.8 to the newest. Nothing here writes."""
import json
import os
import re
import sys
import uuid as uuidlib
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import nbt

NAMES = {"minecraft:overworld": _tr("Overworld"), "minecraft:the_nether": _tr("The Nether"), "minecraft:the_end": _tr("The End")}
OLD_DIRS = {"minecraft:overworld": "", "minecraft:the_nether": "DIM-1", "minecraft:the_end": "DIM1"}
NUMBERS = {0: "minecraft:overworld", -1: "minecraft:the_nether", 1: "minecraft:the_end"}
REGION = re.compile(r"r\.(-?\d+)\.(-?\d+)\.mca$")


@dataclass
class Dim:
    id: str
    path: Path

    @property
    def name(self):
        return NAMES.get(self.id, self.id)

    def regions(self, kind="region"):
        """{(x, z): file} of the files that have something"""
        out = {}
        d = self.path / kind
        try:
            for e in os.scandir(d):
                m = REGION.match(e.name)
                if m and e.stat().st_size > 8192:
                    out[int(m.group(1)), int(m.group(2))] = Path(e.path)
        except OSError:
            pass
        return out


@dataclass
class Player:
    uuid: str
    name: str
    file: Path | None
    data: nbt.Compound = field(repr=False, default=None)
    root: str = ""
    in_level: bool = False  # the owner of a world played alone: until 1.21 level.dat has another copy, and the game uses that one


class World:
    def __init__(self, folder):
        self.path = Path(folder)
        self.level_name, root = nbt.read(self.path / "level.dat")
        self.level = root
        self.data = root.get("Data") if isinstance(root.get("Data"), dict) else root
        self.version = int(self.data.get("DataVersion", 0) or 0)  # 0: 1.8 and older
        v = self.data.get("Version")
        self.mc = str(v.get("Name", "")) if isinstance(v, dict) else ""
        self.name = str(self.data.get("LevelName") or self.path.name)
        self.new_layout = (self.path / "dimensions/minecraft/overworld").is_dir()  # since 26.1

    def dims(self):
        out, seen = [], set()
        for i, old in OLD_DIRS.items():
            places = [self.path / "dimensions" / i.replace(":", "/"), self.path / old]
            if old:  # Paper keeps the Nether and the End in folders next to the world
                places.append(self.path.with_name(self.path.name + {"DIM-1": "_nether", "DIM1": "_the_end"}[old]) / old)
            for p in places:
                if (p / "region").is_dir():
                    out.append(Dim(i, p))
                    seen.add(i)
                    break
        for r in sorted((self.path / "dimensions").glob("*/**/region")):
            rel = r.parent.relative_to(self.path / "dimensions").parts
            if len(rel) > 1 and r.is_dir():
                i = rel[0] + ":" + "/".join(rel[1:])
                if i not in seen:
                    out.append(Dim(i, r.parent))
                    seen.add(i)
        return out

    def dim(self, i):
        return next((d for d in self.dims() if d.id == i), None)

    def spawn(self):
        """-> (dimension, x, y, z) or None"""
        s = self.data.get("spawn")
        if isinstance(s, dict) and isinstance(s.get("pos"), nbt.Ints) and len(s["pos"]) == 3:
            return (str(s.get("dimension", "minecraft:overworld")), *s["pos"].values())
        if "SpawnX" in self.data:
            return ("minecraft:overworld", *(int(self.data.get(k, 0)) for k in ("SpawnX", "SpawnY", "SpawnZ")))
        return None

    def player_files(self):
        for d in (self.path / "players" / "data", self.path / "playerdata"):
            if d.is_dir():
                return sorted(p for p in d.glob("*.dat") if re.fullmatch(r"[0-9a-fA-F-]{36}", p.stem))
        return []

    def players(self, names=None):
        """Everybody who has played here. names: {uuid: name} already known. Damaged files are left out."""
        names = {**names_near(self.path), **(names or {})}
        out, level = [], self.data.get("Player")
        owner = player_uuid(level) if isinstance(level, dict) else ""
        alone = self.data.get("singleplayer_uuid")  # since 26.1 there is only the file, and level.dat says whose world it is
        self.owner = owner or (player_uuid({"UUID": alone}) if isinstance(alone, nbt.Ints) else "")
        for f in self.player_files():
            try:
                root, d = nbt.read(f)
            except (OSError, ValueError):
                continue
            u = f.stem.lower()
            out.append(Player(u, names.get(u) or (_tr("Owner of the world") if u == self.owner else u[:8]), f, d, root, u == owner))
        if isinstance(level, dict) and owner not in [p.uuid for p in out]:
            out.append(Player(owner, names.get(owner) or _tr("Owner of the world"), None, level, "", True))
        for p in out:
            if p.in_level and isinstance(level, dict):
                p.data = level
        return sorted(out, key=lambda p: p.name.lower())


def player_uuid(d):
    v = d.get("UUID")
    if isinstance(v, nbt.Ints) and len(v) == 4:
        return str(uuidlib.UUID(bytes=v.raw))
    if "UUIDMost" in d:
        return str(uuidlib.UUID(int=((int(d["UUIDMost"]) & (2 ** 64 - 1)) << 64) | (int(d.get("UUIDLeast", 0)) & (2 ** 64 - 1))))
    return ""


def names_near(world):
    """Names of the players from the files the game or the server keeps next to the world."""
    out = {}
    for f in (world.parent / "usercache.json", world.parent.parent / "usercache.json"):
        try:
            for e in json.loads(f.read_text(encoding="utf-8")):
                out.setdefault(str(e["uuid"]).lower(), str(e["name"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return out


def player_pos(d):
    """-> (dimension, x, y, z) or None"""
    p = d.get("Pos")
    if not isinstance(p, list) or len(p) != 3:
        return None
    dim = d.get("Dimension", "minecraft:overworld")
    return (NUMBERS.get(int(dim), "minecraft:overworld") if isinstance(dim, int) else str(dim), *(float(x) for x in p))


# ---------- chunks ----------
def lz4_block(src, size):
    """The LZ4 of one block (server.properties can ask for region files packed like this)."""
    out, i, n = bytearray(), 0, len(src)
    while i < n:
        tok = src[i]
        i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i >= n:
            break
        off = src[i] | src[i + 1] << 8
        i += 2
        ln = (tok & 15) + 4
        if ln == 19:
            while True:
                b = src[i]
                i += 1
                ln += b
                if b != 255:
                    break
        at = len(out) - off
        if not off or at < 0 or len(out) + ln > size:
            raise nbt.BadNBT(_tr("The file is damaged."))
        while ln > 0:
            piece = out[at:at + ln]
            out += piece
            ln -= len(piece)
    return bytes(out)


def lz4_java(data):
    """LZ4BlockOutputStream of lz4-java: blocks with a small header each."""
    out, i = bytearray(), 0
    while i + 21 <= len(data) and data[i:i + 8] == b"LZ4Block":
        how, packed, size = data[i + 8] & 0xF0, int.from_bytes(data[i + 9:i + 13], "little"), int.from_bytes(data[i + 13:i + 17], "little")
        i += 21
        if not size:
            break
        body = data[i:i + packed]
        out += body if how == 0x10 else lz4_block(body, size)
        i += packed
    if not out:
        raise nbt.BadNBT(_tr("The file is damaged."))
    return bytes(out)


def chunks(path, only=None):
    """(x, z, bytes of the NBT) of every chunk in a region file. Damaged ones give (x, z, None)."""
    m = REGION.search(str(path))
    rx, rz = int(m.group(1)) * 32, int(m.group(2)) * 32
    with open(path, "rb") as f:
        head = f.read(4096)
        where = []
        for i in range(len(head) // 4):
            o = int.from_bytes(head[4 * i:4 * i + 3], "big")
            if o >= 2:
                where.append((o, head[4 * i + 3], i))
        for o, n, i in sorted(where):  # in the order of the file, which reads faster
            x, z = rx + (i & 31), rz + (i >> 5)
            if only is not None and (x, z) not in only:
                continue
            try:
                f.seek(o * 4096)
                d = f.read(max(n, 1) * 4096)
                ln, how = int.from_bytes(d[:4], "big"), d[4]
                if ln + 4 > len(d) and not how & 128:
                    d += f.read(ln + 4 - len(d)) if ln < 1 << 28 else b""
                body = d[5:4 + ln]
                if how & 128:  # too big for the region file: it has a file of its own
                    body = (Path(path).parent / f"c.{x}.{z}.mcc").read_bytes()
                    how &= 127
                if how == 2:
                    body = zlib.decompress(body)
                elif how == 1:
                    body = nbt.unpack(body)
                elif how == 4:
                    body = lz4_java(body)
                elif how != 3:
                    raise nbt.BadNBT(str(how))
            except (OSError, ValueError, IndexError, zlib.error):
                body = None
            yield x, z, body


def present(path):
    """The chunks a region file has, without opening them: {(x, z)}"""
    m = REGION.search(str(path))
    rx, rz = int(m.group(1)) * 32, int(m.group(2)) * 32
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return set()
    return {(rx + (i & 31), rz + (i >> 5)) for i in range(len(head) // 4) if int.from_bytes(head[4 * i:4 * i + 3], "big") >= 2}


# ---------- is somebody playing? ----------
class Busy(RuntimeError):
    pass


class Lock:
    """Holds session.lock like the game does, so the game and Igor's Box never write the same world together. Raises Busy."""

    def __init__(self, world):
        self.file, self.path = None, Path(world) / "session.lock"

    def __enter__(self):
        try:
            self.file = open(self.path, "r+b" if self.path.exists() else "w+b")
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.lockf(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if self.file:
                self.file.close()
                self.file = None
            raise Busy(_tr("This world is open in Minecraft. Close it there first.")) from e
        if used_by_java(self.path.parent):  # before 1.16 the game does not hold the file
            self.__exit__()
            raise Busy(_tr("This world is open in Minecraft. Close it there first."))
        return self

    def __exit__(self, *_):
        if self.file:
            if sys.platform == "win32":
                import msvcrt
                try:
                    self.file.seek(0)
                    msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            self.file.close()
            self.file = None


def used_by_java(world):
    """Linux: some Java has a file of this world open."""
    if not sys.platform.startswith("linux"):
        return False
    base = os.path.realpath(world) + os.sep
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if "java" not in Path("/proc", pid, "comm").read_text() and "java" not in os.readlink(f"/proc/{pid}/exe"):
                continue
            for fd in os.scandir(f"/proc/{pid}/fd"):
                if os.readlink(fd.path).startswith(base):
                    return True
        except OSError:
            continue
    return False


def is_open(world):
    try:
        with Lock(world):
            return False
    except Busy:
        return True
