"""Worlds, screenshots and NBT helpers for the instance window."""
import gzip
from .i18n import _tr
import os
import shutil
import struct
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path


def read_nbt(data):
    """Minimal NBT reader (big-endian). Returns the root compound as a dict."""
    pos = 0

    def u(fmt, n):
        nonlocal pos
        v = struct.unpack_from(">" + fmt, data, pos)[0]
        pos += n
        return v

    def string():
        nonlocal pos
        n = u("H", 2)
        s = data[pos:pos + n].decode("utf-8", "replace")
        pos += n
        return s

    def payload(t):
        nonlocal pos
        if t == 1: return u("b", 1)
        if t == 2: return u("h", 2)
        if t == 3: return u("i", 4)
        if t == 4: return u("q", 8)
        if t == 5: return u("f", 4)
        if t == 6: return u("d", 8)
        if t == 7:
            n = u("i", 4); pos += n; return None
        if t == 8: return string()
        if t == 9:
            it = u("b", 1); n = u("i", 4)
            return [payload(it) for _ in range(n)]
        if t == 10:
            d = {}
            while True:
                tt = u("b", 1)
                if tt == 0:
                    return d
                k = string()
                d[k] = payload(tt)
        if t == 11:
            n = u("i", 4); pos += 4 * n; return None
        if t == 12:
            n = u("i", 4); pos += 8 * n; return None
        raise ValueError(_tr('bad tag {}').format(t))

    t = u("b", 1)
    string()
    return payload(t)


@dataclass
class World:
    path: Path
    name: str
    folder: str
    last_played: float
    size: int
    game_mode: int
    version: str = ""
    hardcore: bool = False
    seed: str = ""


def dir_size(p):
    tot = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                tot += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return tot


def world_info(folder):
    folder = Path(folder)
    name, lp, gm, ver, hc, seed = folder.name, 0.0, 0, "", False, ""
    try:
        root = read_nbt(gzip.decompress((folder / "level.dat").read_bytes()))
        d = root.get("Data", {})
        name = d.get("LevelName", name)
        lp = (d.get("LastPlayed") or 0) / 1000
        gm = d.get("GameType", 0) or 0
        hc = bool(d.get("hardcore", 0))
        ver = (d.get("Version") or {}).get("Name", "")
        s = (d.get("WorldGenSettings") or {}).get("seed", d.get("RandomSeed"))
        gen = folder / "data" / "minecraft" / "world_gen_settings.dat"  # since 26.1
        if s is None and gen.is_file():
            s = read_nbt(gzip.decompress(gen.read_bytes())).get("data", {}).get("seed")
        hard = d.get("difficulty_settings")
        hc = bool(hard.get("hardcore", 0)) if isinstance(hard, dict) else hc
        seed = "" if s is None else str(s)
    except Exception:  # noqa: BLE001
        try:
            lp = (folder / "level.dat").stat().st_mtime
        except OSError:
            pass
    return World(folder, name, folder.name, lp, 0, gm, ver, hc, seed)


def list_worlds(game_dir):
    saves = Path(game_dir) / "saves"
    out = []
    if saves.is_dir():
        for d in saves.iterdir():
            if (d / "level.dat").exists():
                w = world_info(d)
                w.size = dir_size(d)
                out.append(w)
    return sorted(out, key=lambda w: -w.last_played)


def export_world(folder, dest_zip):
    folder = Path(folder)
    with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(folder):
            for f in files:
                if f == "session.lock":
                    continue
                full = Path(root) / f
                z.write(full, Path(folder.name) / full.relative_to(folder))
    return dest_zip


def _unique_dir(base, name):
    p = Path(base) / name
    n = 1
    while p.exists():
        n += 1
        p = Path(base) / f"{name} ({n})"
    return p


def import_world(src, game_dir):
    """Import a world from a zip (or folder) into saves/. Returns the new folder."""
    saves = Path(game_dir) / "saves"
    saves.mkdir(parents=True, exist_ok=True)
    src = Path(src)
    if src.is_dir():
        dst = _unique_dir(saves, src.name)
        shutil.copytree(src, dst)
        return dst
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if not n.startswith("__MACOSX")]
        lv = [n for n in names if n.endswith("level.dat")]
        if not lv:
            raise ValueError(_tr('This zip does not contain a Minecraft world (level.dat missing).'))
        lv.sort(key=lambda n: n.count("/"))
        prefix = lv[0][:-len("level.dat")]
        dst = _unique_dir(saves, (Path(prefix.rstrip("/")).name if prefix else src.stem) or src.stem)
        root = dst.resolve()
        for n in names:
            if not n.startswith(prefix) or n.endswith("/"):
                continue
            target = (dst / n[len(prefix):]).resolve()
            if root != target and root not in target.parents:
                raise ValueError(_tr('Unsafe path in zip: ') + n)
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as a, open(target, "wb") as b:
                shutil.copyfileobj(a, b)
    return dst


def duplicate_world(folder):
    folder = Path(folder)
    dst = _unique_dir(folder.parent, folder.name + " copy")
    shutil.copytree(folder, dst, ignore=shutil.ignore_patterns("session.lock"))
    return dst


def screenshots(game_dir):
    d = Path(game_dir) / "screenshots"
    if not d.is_dir():
        return []
    return sorted([f for f in d.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg")],
                  key=lambda f: -f.stat().st_mtime)


def recent_worlds(instances, limit=6):
    """[(instance, World)] ordered by last played across all instances."""
    out = []
    for i in instances:
        for w in list_worlds(i.game_dir)[:3]:
            out.append((i, w))
    out.sort(key=lambda t: -t[1].last_played)
    return out[:limit]


def ago(ts, now=None):
    if not ts:
        return _tr("never")
    s = int((now or time.time()) - ts)
    if s < 60:
        return _tr("just now")
    for n, one, many in ((86400 * 365, _tr('{} year ago'), _tr('{} years ago')), (86400 * 30, _tr('{} month ago'), _tr('{} months ago')),
                         (86400, _tr('{} day ago'), _tr('{} days ago')), (3600, _tr('{} hour ago'), _tr('{} hours ago')),
                         (60, _tr('{} minute ago'), _tr('{} minutes ago'))):
        if s >= n:
            k = s // n
            return _tr(one if k == 1 else many).format(k)
    return _tr("just now")
