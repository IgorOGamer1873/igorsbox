"""What takes space in Igor's Box and can go (no Qt). Nothing is removed unless the person ticked it; worlds, mods and settings are never offered."""
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import dplive, instances, java, paths, servers, worldbackups

STAMP = re.compile(r"^\d{8}-\d{6}")


@dataclass
class Item:
    key: str
    group: str  # versions | shared | java | cache | logs | backups
    title: str
    detail: str
    paths: list = field(default_factory=list)
    size: int = 0
    again: bool = True  # Igor's Box downloads it again when it is needed


def size_of(p):
    """Bytes of a file or folder, without following links."""
    try:
        if os.path.islink(p):
            return 0
        if not os.path.isdir(p):
            return os.lstat(p).st_size
    except OSError:
        return 0
    total = 0
    for r, _d, files in os.walk(p):
        for f in files:
            try:
                total += os.lstat(os.path.join(r, f)).st_size
            except OSError:
                pass
    return total


def _json(p):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return None


def _version(vid):
    return _json(paths.VERSIONS / vid / f"{vid}.json")


def used_versions(insts):
    """Folder names in versions/ that some instance needs, with everything they build on."""
    out, todo = set(), [v for i in insts for v in (i.mc, i.version_id) if v]
    while todo:
        v = todo.pop()
        if v in out:
            continue
        out.add(v)
        j = _version(v) or {}
        todo += [x for x in (j.get("inheritsFrom"), j.get("jar")) if x]
    return out


def needed_files(vids):
    """(library files, asset index ids) the versions use. None when one of them cannot be read: then nothing shared is offered."""
    from .installer import lib_files
    libs, indexes = set(), set()
    for v in vids:
        if not (paths.VERSIONS / v).is_dir():
            continue  # never downloaded
        j = _version(v)
        if j is None:
            return None
        for lib in j.get("libraries", []):
            libs |= {str(x[1]) for x in lib_files(lib) if x}
        if j.get("assetIndex"):
            indexes.add(j["assetIndex"]["id"])
    return libs, indexes


def _shared(used):
    """Libraries and sounds that only unused versions need and that can be downloaded again."""
    need = needed_files(used)
    if need is None:
        return []
    from .installer import lib_files
    libs, indexes, out = *need, set()
    for d in paths.VERSIONS.iterdir() if paths.VERSIONS.is_dir() else []:
        if d.name in used:
            continue
        for lib in (_version(d.name) or {}).get("libraries", []):
            out |= {str(x[1]) for x in lib_files(lib) if x and x[0] and str(x[1]) not in libs and Path(x[1]).is_file()}
    keep, gone, all_idx = set(), set(), paths.ASSETS / "indexes"
    for f in all_idx.glob("*.json") if all_idx.is_dir() else []:
        idx = _json(f)
        if idx is None:
            return []
        hashes = {o["hash"] for o in idx.get("objects", {}).values()}
        if f.stem in indexes:
            keep |= hashes
        else:
            gone |= hashes
            out.add(str(f))
    for h in gone - keep:
        p = paths.ASSETS / "objects" / h[:2] / h
        if p.is_file():
            out.add(str(p))
    return sorted(out)


def _java(insts, srvs):
    if not paths.JAVA.is_dir():
        return []
    need = {java.wanted_major(s.java_major) for s in srvs}
    for i in insts:
        j = _version(i.mc)
        if j is None:
            if (paths.VERSIONS / i.mc).exists() or not i.last_played:
                continue
            return []
        need.add(java.wanted_major((j.get("javaVersion") or {}).get("majorVersion", 8)))
    if any(i.java_path for i in insts) or any(s.java_path for s in srvs):
        custom = [Path(x.java_path).resolve() for x in [*insts, *srvs] if x.java_path]
    else:
        custom = []
    out = []
    for d in sorted(paths.JAVA.glob("jre-*")):
        n = d.name[4:]
        if n.isdigit() and int(n) not in need and not any(d.resolve() in c.parents for c in custom):
            out.append(Item(f"java:{n}", "java", f"Java {n}", _tr("No instance or server asks for it."), [d]))
    return out


def _date(p):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(p.stat().st_mtime))


def _backups(settings, insts, srvs):
    out = []

    def add(p, owner, what):
        out.append(Item(f"backup:{p}", "backups", f"{owner} — {what}", _date(p), [p], again=False))

    names = {i.id: i.name for i in insts}
    root = worldbackups.root(settings)
    for inst in sorted(root.iterdir()) if root.is_dir() else []:
        for w in sorted(inst.iterdir()) if inst.is_dir() and not inst.is_symlink() else []:
            for z in sorted(w.glob("*.zip")) if w.is_dir() and not w.is_symlink() else []:
                if STAMP.match(z.name):  # the folder may be one of the person's own: only our files
                    add(z, names.get(inst.name) or _tr("Deleted instance “{}”").format(inst.name), _tr("world “{}”").format(w.name))
    for i in insts:
        for d in sorted(i.dir.glob("version-backups/*")):
            if (d / "info.json").is_file():
                add(d, i.name, _tr("before changing the version ({})").format(d.name.split("-2")[0]))
        for d in sorted(i.game_dir.glob("saves-before-restore/*")):
            add(d, i.name, _tr("world replaced when a backup was restored"))
    for s in srvs:
        for z in servers.list_backups(s):
            if Path(z).is_file():
                add(Path(z), s.name, _tr("server backup"))
        for d in sorted(s.dir.glob("version-backups/*")):
            if d.is_dir() and not d.name.startswith("."):
                add(d, s.name, _tr("before changing the version ({})").format(d.name.split("-2")[0]))
    return out


def _logs(insts, srvs):
    out = []
    for owner, key, base in [(i.name, f"i:{i.id}", i.game_dir) for i in insts] + [(s.name, f"s:{s.id}", s.dir) for s in srvs]:
        ps = [p for p in base.glob("logs/*") if p.is_file() and p.name not in ("latest.log", "debug.log")]
        ps += [p for p in base.glob("crash-reports/*.txt") if p.is_file()]
        if ps:
            out.append(Item(f"logs:{key}", "logs", owner, _tr("{} old logs and crash reports").format(len(ps)), ps, again=False))
    return out


def scan(settings):
    """Everything that can be cleaned, biggest first inside each group."""
    insts, srvs, out = instances.list_instances(), servers.list_servers(), []
    used = used_versions(insts)
    for d in sorted(paths.VERSIONS.iterdir()) if paths.VERSIONS.is_dir() else []:
        if d.is_dir() and d.name not in used and (d / f"{d.name}.json").is_file():
            out.append(Item(f"version:{d.name}", "versions", d.name, _tr("No instance uses it."), [d]))
    shared = _shared(used)
    if shared:
        out.append(Item("shared", "shared", _tr("Libraries, sounds and languages of unused versions"), _tr("{} files that no instance needs").format(len(shared)), shared))
    out += _java(insts, srvs)
    for name, label in (("installers", _tr("Forge and NeoForge installers already used")), ("updates", _tr("Downloaded updates of Igor's Box")),
                        ("world-maps", _tr("Saved drawings of the world maps")), ("game-files", _tr("Game files kept for the lists of advancements")), ("dptest", _tr("Server files of the datapack test")), ("http", _tr("Lists of versions and mods (they also help without internet)"))):
        d = paths.CACHE / name
        if d.is_dir() and any(d.iterdir()):
            out.append(Item(f"cache:{name}", "cache", label, _tr("Temporary files"), sorted(d.iterdir())))
    tests = paths.DATA / "test-worlds"  # of the live test; never the ones that are on
    old = [d for d in sorted(tests.iterdir()) if d.is_dir() and d not in dplive.OPEN] if tests.is_dir() else []
    if old:
        out.append(Item("cache:test-worlds", "cache", _tr("Worlds of the live test"), _tr("Made again when needed"), old))
    out += _logs(insts, srvs) + _backups(settings, insts, srvs)
    for i in out:
        i.size = sum(size_of(p) for p in i.paths)
    return sorted((i for i in out if i.size), key=lambda i: -i.size)


def _allowed(settings):
    return [Path(p).resolve() for p in (paths.DATA, paths.CACHE, worldbackups.root(settings))]


def clean(settings, keys, prog=None):
    """Remove the chosen items. They are looked up again first: something may have come into use meanwhile. Returns (bytes freed, problems)."""
    keys, freed, problems = set(keys), 0, []
    roots = _allowed(settings)
    items = [i for i in scan(settings) if i.key in keys]
    if prog:
        prog.begin(_tr("Cleaning…"), len(items))
    for it in items:
        for p in map(Path, it.paths):
            if prog:
                prog.check()
            if p.is_symlink() or not any(r in p.resolve().parents for r in roots):
                continue
            n = size_of(p)
            try:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                freed += n
            except OSError as e:
                problems.append(f"{p.name}: {e}")
        if prog:
            prog.step()
    return freed, problems
