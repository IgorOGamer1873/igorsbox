"""Changes worlds (no Qt). Everything that writes goes through commit(): the world is locked like the game does, what changes is copied first
(so it can be undone), files are never left half written, and what was written is read again."""
import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .i18n import _tr
from . import nbt, paths, world as W, worldbackups

COPIES = paths.DATA / "world-edits"
KEEP = 10
COMPONENTS = 3837  # 1.20.5: "count" in place of "Count"
EQUIPMENT = 4325  # 1.21.5: armour leaves the list of the inventory


# ---------- writing ----------
def copies_dir(world):
    p = Path(world).resolve()
    return COPIES / f"{re.sub(r'[^A-Za-z0-9_.-]+', '_', p.name)[:30] or 'world'}-{hashlib.sha1(str(p).encode()).hexdigest()[:10]}"


@dataclass
class Copy:
    path: Path
    when: float
    what: str
    files: list


def copies(world):
    """What can be undone, the newest first."""
    out = []
    for f in copies_dir(world).glob("*.zip"):
        try:
            with zipfile.ZipFile(f) as z:
                m = json.loads(z.read("igorsbox-edit.json"))
            out.append(Copy(f, float(m["when"]), str(m["what"]), list(m["files"])))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            continue
    return sorted(out, key=lambda c: (-c.when, c.path.name))


def _inside(world, rel):
    p = (Path(world) / rel).resolve()
    if Path(world).resolve() not in p.parents and not _paper(world, p):
        raise ValueError(_tr("Unsafe path in zip: ") + str(rel))
    return p


def _paper(world, p):
    """The Nether and the End of a Paper server are in folders next to the world."""
    w = Path(world).resolve()
    return any(w.with_name(w.name + s) in p.parents for s in ("_nether", "_the_end"))


def _save_copy(world, files, what, prog=None):
    d = copies_dir(world)
    sizes = sum(f.stat().st_size for f in files if f.exists())
    worldbackups.room_for(d, 2 * sizes)  # the copy, and the new file that is written next to the old one
    d.mkdir(parents=True, exist_ok=True)
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 1
    dst = d / f"{stamp}.zip"
    while dst.exists():
        n += 1
        dst = d / f"{stamp}-{n}.zip"
    tmp = dst.with_name(dst.name + ".part")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:  # region files and .dat are already packed
            names = []
            for f in files:
                if prog:
                    prog.check()
                rel = os.path.relpath(f.resolve(), Path(world).resolve()).replace(os.sep, "/")
                names.append([rel, f.exists()])
                if f.exists():
                    z.write(f, f"files/{len(names) - 1}")
            z.writestr("igorsbox-edit.json", json.dumps({"when": time.time(), "what": what, "world": str(world), "files": names}))
        tmp.replace(dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dst


def _put(path, how):
    """how: bytes, [(where, bytes)] to change pieces of the file, or None to delete it. The file is either the old or the new one, never half."""
    if how is None:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_name(path.name + ".igorsbox.part")
    try:
        if isinstance(how, bytes):
            tmp.write_bytes(how)
        else:
            shutil.copyfile(path, tmp)
            with open(tmp, "r+b") as f:
                for at, b in how:
                    f.seek(at)
                    f.write(b)
        with open(tmp, "r+b") as f:
            os.fsync(f.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def commit(world, writes, what, seen=None, prog=None):
    """writes: {file: how}, see _put. seen: {file: digest} of when it was read. -> the Path of the copy. Raises world.Busy."""
    if not writes:
        return None
    with W.Lock(world):
        for f, h in (seen or {}).items():
            if not f.exists() or digest(f) != h:
                raise W.Busy(_tr("The world changed since it was opened here. Reload it and try again."))
        copy = _save_copy(world, list(writes), what, prog)
        done = []
        try:
            for f, how in writes.items():
                done.append(f)
                _put(f, how)
                if isinstance(how, bytes) and f.read_bytes() != how:
                    raise OSError(_tr("What was written is not what was asked."))
        except BaseException:
            _put_back(world, copy, done)
            raise
        for old in copies(world)[KEEP:]:
            old.path.unlink(missing_ok=True)
    return copy


def _put_back(world, copy, only=None):
    with zipfile.ZipFile(copy) as z:
        for n, (rel, there) in enumerate(json.loads(z.read("igorsbox-edit.json"))["files"]):
            p = _inside(world, rel)
            if only is not None and p not in [o.resolve() for o in only]:
                continue
            if there:
                p.parent.mkdir(parents=True, exist_ok=True)
                _put(p, z.read(f"files/{n}"))
            else:
                _put(p, None)


def undo(world, copy, prog=None):
    """Puts the files of a copy back. What is there now is copied first, so this can be undone too."""
    with W.Lock(world):
        files = [_inside(world, rel) for rel, _there in copy.files]
        new = _save_copy(world, files, _tr("Undid: {}").format(copy.what.removeprefix(_tr("Undid: {}").format(""))), prog)
        _put_back(world, copy.path)
        for old in copies(world)[KEEP:]:
            if old.path != new:
                old.path.unlink(missing_ok=True)
    return new


# ---------- .dat files ----------
class Dat:
    def __init__(self, path):
        self.path = Path(path)
        raw = self.path.read_bytes()
        self.seen = hashlib.sha1(raw).hexdigest()
        self.packed = raw[:2] == b"\x1f\x8b"
        self.name, self.root = nbt.loads(nbt.unpack(raw))
        self.before = nbt.dumps(self.root, self.name)

    def changed(self):
        return nbt.dumps(self.root, self.name) != self.before

    def bytes(self):
        return nbt.pack(self.root, self.name) if self.packed else nbt.dumps(self.root, self.name)


# ---------- the settings of the world ----------
DIFFICULTIES = ("peaceful", "easy", "normal", "hard")
TIMES = {"day": 1000, "noon": 6000, "night": 13000, "midnight": 18000}


class Rules:
    """The settings of a world, wherever its version keeps them. get/put use plain values, and the types of the file stay."""

    def __init__(self, folder, dat=Dat):
        self.folder = Path(folder)
        self.files = {"level": dat(self.folder / "level.dat")}
        for k, n in (("rules", "game_rules"), ("weather", "weather"), ("clocks", "world_clocks")):  # since 26.1
            f = self.folder / "data" / "minecraft" / f"{n}.dat"
            if f.is_file():
                self.files[k] = dat(f)
        root = self.files["level"].root
        self.data = root["Data"] if isinstance(root.get("Data"), dict) else root

    def _file(self, k):
        d = self.files.get(k)
        d = d and d.root.get("data")
        return d if isinstance(d, dict) else None

    # --- game rules
    def _rules(self):
        new = self._file("rules")
        if new is not None:
            return new
        for k in ("game_rules", "GameRules"):  # 1.21.11, and the older ones
            if isinstance(self.data.get(k), dict):
                return self.data[k]
        return {}

    def game_rules(self):
        """{name: True/False or a number}, only the ones this world has"""
        out = {}
        for k, v in self._rules().items():
            if isinstance(v, str):
                if v in ("true", "false"):
                    out[k] = v == "true"
                elif re.fullmatch(r"-?\d+", v):
                    out[k] = int(v)
            elif isinstance(v, nbt.Byte):
                out[k] = bool(v)
            elif isinstance(v, int):
                out[k] = int(v)
        return out

    def set_rule(self, k, v):
        rules = self._rules()
        old = rules[k]
        if isinstance(old, str):
            rules[k] = nbt.Str(("true" if v else "false") if isinstance(v, bool) else str(int(v)))
        else:
            if not -2 ** 31 <= int(v) < 2 ** 31:
                raise ValueError(_tr("The number is too big."))
            rules[k] = type(old)(int(v))

    # --- the rest: name, difficulty, hardcore, mode, commands, time, weather, spawn
    def get(self, k):
        d = self.data
        hard = d.get("difficulty_settings")
        if k == "name":
            return str(d.get("LevelName", ""))
        if k == "difficulty":
            return str(hard.get("difficulty", "normal")) if isinstance(hard, dict) else DIFFICULTIES[int(d["Difficulty"]) % 4] if "Difficulty" in d else None
        if k == "hardcore":
            return bool(hard.get("hardcore", 0)) if isinstance(hard, dict) else bool(d.get("hardcore", 0))
        if k == "mode":
            return int(d.get("GameType", 0))
        if k == "commands":
            return bool(d.get("allowCommands", 0))
        if k == "time":
            t = self._ticks()
            return None if t is None else int(t) % 24000
        if k == "weather":
            w = self._file("weather")
            w = d if w is None else w
            return None if "raining" not in w else "thunder" if w.get("thundering") and w["raining"] else "rain" if w["raining"] else "clear"
        if k == "spawn":
            s = d.get("spawn")
            if isinstance(s, dict) and isinstance(s.get("pos"), nbt.Ints):
                return list(s["pos"].values())
            return [int(d[x]) for x in ("SpawnX", "SpawnY", "SpawnZ")] if "SpawnX" in d else None
        raise KeyError(k)

    def _ticks(self):
        c = self._file("clocks")
        if c is not None:
            c = c.get("minecraft:overworld")
            return c.get("total_ticks") if isinstance(c, dict) else None
        return self.data.get("DayTime")

    def put(self, k, v):
        d = self.data
        hard = d.get("difficulty_settings")
        if k == "name":
            d["LevelName"] = nbt.Str(v)
        elif k == "difficulty":
            if isinstance(hard, dict):
                hard["difficulty"] = nbt.Str(v)
            else:
                d["Difficulty"] = nbt.Byte(DIFFICULTIES.index(v))
        elif k == "hardcore":
            (hard if isinstance(hard, dict) else d)["hardcore"] = nbt.Byte(v)
        elif k == "mode":
            d["GameType"] = nbt.Int(v)
        elif k == "commands":
            d["allowCommands"] = nbt.Byte(v)
        elif k == "time":  # the number of the day stays
            t = nbt.Long(int(self._ticks()) // 24000 * 24000 + int(v) % 24000)
            c = self._file("clocks")
            if c is not None:
                c["minecraft:overworld"]["total_ticks"] = t
            else:
                d["DayTime"] = t
        elif k == "weather":
            w = self._file("weather")
            names = ("rain_time", "thunder_time", "clear_weather_time")
            if w is None:
                w, names = d, ("rainTime", "thunderTime", "clearWeatherTime")
            w["raining"], w["thundering"] = nbt.Byte(v != "clear"), nbt.Byte(v == "thunder")
            w[names[0]], w[names[1]] = nbt.Int(12000), nbt.Int(12000)
            if names[2] in w:
                w[names[2]] = nbt.Int(12000 if v == "clear" else 0)
        elif k == "spawn":
            s = d.get("spawn")
            if isinstance(s, dict):
                s["pos"] = nbt.Ints.of([int(x) for x in v])
            else:
                for n, x in zip(("SpawnX", "SpawnY", "SpawnZ"), v):
                    d[n] = nbt.Int(x)
        else:
            raise KeyError(k)

    def save(self, what):
        w = {f.path: f.bytes() for f in self.files.values() if f.changed()}
        return commit(self.folder, w, what, {f.path: f.seen for f in self.files.values()}) if w else None


# ---------- players ----------
ARMOR = {100: "feet", 101: "legs", 102: "chest", 103: "head", -106: "offhand"}


class PlayerEdit:
    """One player. Until 1.21 the owner of a world played alone is in level.dat and in a file: both change together."""

    def __init__(self, folder, player, dat=Dat):
        self.folder, self.player = Path(folder), player
        self.files, self.copies = [], []
        if player.file:
            f = dat(player.file)
            self.files.append(f)
            self.copies.append(f.root)
        if player.in_level:
            f = dat(self.folder / "level.dat")
            self.files.append(f)
            self.copies.append((f.root["Data"] if isinstance(f.root.get("Data"), dict) else f.root)["Player"])
        self.data = self.copies[-1]  # what the game uses
        self.version = int(self.data.get("DataVersion", 0) or 0)

    def get(self, k):
        d = self.data
        if k == "pos":
            return W.player_pos(d)
        v = d.get({"health": "Health", "food": "foodLevel", "level": "XpLevel", "mode": "playerGameType"}[k])
        if v is None and k == "health":
            v = d.get("HealF", 20)
        return None if v is None else float(v) if k == "health" else int(v)

    def put(self, k, v):
        for d in self.copies:
            if k == "pos":
                dim, x, y, z = v
                if "RootVehicle" in d:
                    raise ValueError(_tr("This player is riding something. Get off it in the game first, or it would be left behind."))
                old = d.get("Dimension")
                if isinstance(old, int) or (old is None and self.version < 2500):
                    n = {i: n for n, i in W.NUMBERS.items()}
                    if dim not in n:
                        raise ValueError(_tr("This version only has the three normal dimensions."))
                    d["Dimension"] = nbt.Int(n[dim])
                else:
                    d["Dimension"] = nbt.Str(dim)
                d["Pos"] = nbt.List([nbt.Double(x), nbt.Double(y), nbt.Double(z)])
                d["Motion"] = nbt.List([nbt.Double(0)] * 3)
                for f in ("FallDistance", "fall_distance"):  # or the player would be hurt on arriving
                    if f in d:
                        d[f] = type(d[f])(0)
            elif k == "health":
                d["Health"] = nbt.Float(v) if not isinstance(d.get("Health"), nbt.Short) else nbt.Short(round(v))
                if "HealF" in d:
                    d["HealF"] = nbt.Float(v)
            else:
                d[{"food": "foodLevel", "level": "XpLevel", "mode": "playerGameType"}[k]] = nbt.Int(v)

    # --- things
    def bag(self, ender=False, d=None):
        """{slot: item}: 0-8 the bar, 9-35 the rest, 100-103 armour, -106 the other hand; ender chest 0-26"""
        d = self.data if d is None else d
        out = {int(i["Slot"]): i for i in d.get("EnderItems" if ender else "Inventory") or [] if isinstance(i, dict) and "Slot" in i and has_id(i)}
        eq = d.get("equipment")
        if not ender and isinstance(eq, dict):
            out.update({n: eq[k] for n, k in ARMOR.items() if isinstance(eq.get(k), dict) and has_id(eq[k])})
        return out

    def set_item(self, slot, item=None, ender=False):
        """item: None takes it out"""
        for d in self.copies:
            worn = not ender and slot in ARMOR and (isinstance(d.get("equipment"), dict) or self.version >= EQUIPMENT)
            if worn:
                eq = d.setdefault("equipment", nbt.Compound())
                eq.pop(ARMOR[slot], None)
                if item is not None:
                    eq[ARMOR[slot]] = nbt.Compound({k: v for k, v in item.items() if k != "Slot"})
                continue
            key = "EnderItems" if ender else "Inventory"
            items = [i for i in d.get(key) or [] if int(i.get("Slot", -1)) != slot]
            if item is not None:
                items.append(nbt.Compound({**{k: v for k, v in item.items() if k != "Slot"}, "Slot": nbt.Byte(slot)}))
            d[key] = nbt.List(sorted(items, key=lambda i: int(i.get("Slot", 0))), 10 if items else 0)

    def new_item(self, i, n):
        i = i if ":" in i else "minecraft:" + i
        if not re.fullmatch(r"[a-z0-9_.-]+:[a-z0-9_./-]+", i):
            raise ValueError(_tr("“{}” is not the id of an item.").format(i))
        return with_count(nbt.Compound({"id": nbt.Str(i)}), n, self.version >= COMPONENTS)

    def recount(self, item, n):
        return with_count(nbt.Compound(item), n, "count" in item or self.version >= COMPONENTS)

    def free(self, ender=False):
        used = self.bag(ender)
        return next((s for s in range(27 if ender else 36) if s not in used), None)

    def save(self, what):
        w = {f.path: f.bytes() for f in self.files if f.changed()}
        return commit(self.folder, w, what, {f.path: f.seen for f in self.files}) if w else None


def has_id(i):
    return isinstance(i.get("id"), str) and i["id"] not in ("", "minecraft:air")


def count(i):
    return int(i.get("count", i.get("Count", 1)))


def with_count(i, n, new):
    i.pop("count", None)
    i.pop("Count", None)
    i["count" if new else "Count"] = nbt.Int(n) if new else nbt.Byte(n)
    return i


class Session:
    """The settings and the players of one world, changed together and written once."""

    def __init__(self, folder, names=None):
        self.folder, self.dats, self.edits = Path(folder), {}, {}
        self.rules = Rules(folder, self.dat)
        self.players = W.World(folder).players(names)

    def dat(self, path):
        if path not in self.dats:
            self.dats[path] = Dat(path)
        return self.dats[path]

    def player(self, uuid):
        if uuid not in self.edits:
            self.edits[uuid] = PlayerEdit(self.folder, next(p for p in self.players if p.uuid == uuid), self.dat)
        return self.edits[uuid]

    def save(self, what):
        w = {f.path: f.bytes() for f in self.dats.values() if f.changed()}
        return commit(self.folder, w, what, {f.path: f.seen for f in self.dats.values()}) if w else None


# ---------- chunks ----------
def delete_chunks(world, dim, chunks, what, prog=None):
    """Takes chunks out, so the game makes them again the next time somebody goes there. dim: world.Dim, chunks: {(x, z)}"""
    writes = {}
    for kind in ("region", "entities", "poi"):
        for (rx, rz), f in dim.regions(kind).items():
            here = {(x, z) for x, z in chunks if (x >> 5, z >> 5) == (rx, rz)} & W.present(f)
            if not here:
                continue
            cells = [(4 * ((x & 31) + (z & 31) * 32), b"\0\0\0\0") for x, z in sorted(here)]
            writes[f] = cells + [(at + 4096, b) for at, b in cells]  # where it is in the file, and when it was saved
            for x, z in here:
                big = f.parent / f"c.{x}.{z}.mcc"
                if big.exists():
                    writes[big] = None
    if not writes:
        return None
    return commit(world, writes, what, prog=prog)
