"""Moving things between instances and servers (worlds, mods, packs, settings). Copies only: the source is never changed."""
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from .i18n import _tr
from . import modfiles, worldfiles

CATEGORIES = {
    "worlds": "Worlds",
    "mods": _tr("Mods / plugins"),
    "resourcepacks": "Resource packs",
    "shaderpacks": "Shader packs",
    "settings": _tr("Game settings (options.txt, servers.dat)"),
}
SETTINGS_FILES = ("options.txt", "servers.dat")


@dataclass
class Endpoint:
    kind: str      # "instance" or "server"
    obj: object
    label: str

    @property
    def mc(self):
        return self.obj.mc

    @property
    def loader(self):
        return self.obj.loader if self.kind == "instance" else self.obj.kind

    @property
    def game_dir(self):
        return self.obj.game_dir if self.kind == "instance" else self.obj.dir

    def folder_for(self, cat):
        if cat == "mods":
            return self.game_dir / ("plugins" if self.loader == "paper" else "mods")
        return self.game_dir / cat

    def supports(self, cat):
        if self.kind == "server":
            return cat in ("worlds", "mods")
        return True


@dataclass
class Item:
    label: str
    path: Path
    version: str = ""


def endpoints(instances, servers):
    out = [Endpoint("instance", i, _tr('{}  (instance, {} {})').format(i.name, i.loader, i.mc)) for i in instances]
    out += [Endpoint("server", s, _tr('{}  (server, {} {})').format(s.name, s.kind, s.mc)) for s in servers]
    return out


def list_items(ep, cat):
    if cat == "worlds":
        if ep.kind == "server":
            w = ep.obj.world_dir()
            if (w / "level.dat").exists():
                info = worldfiles.world_info(w)
                return [Item(_tr('{}  (server world)').format(w.name), w, info.version)]
            return []
        return [Item(w.name, w.path, w.version) for w in worldfiles.list_worlds(ep.game_dir)]
    if cat == "settings":
        return [Item(n, ep.game_dir / n) for n in SETTINGS_FILES if (ep.game_dir / n).is_file()]
    return [Item(m.filename, m.path) for m in modfiles.list_files(ep.folder_for(cat), cat)]


def _nums(v):
    return tuple(int(x) for x in v.split(".")) if re.fullmatch(r"\d+(\.\d+)*", v or "") else None


def version_warning(world_version, target_mc):
    """Text to show before copying a world to another Minecraft version ('' when nothing to warn about)."""
    w, t = _nums(world_version), _nums(target_mc)
    if w is None or t is None:
        return (_tr('Could not compare versions automatically. Worlds can be opened in a newer version (they get upgraded), but not safely in an older one.'))
    n = max(len(w), len(t))
    w, t = w + (0,) * (n - len(w)), t + (0,) * (n - len(t))
    if w > t:
        return (_tr('This world was last saved in {}, which is NEWER than {}. Older versions can refuse to load it or corrupt it. Only continue if you know what you are doing.').format(world_version, target_mc))
    if w < t:
        return _tr("This world is from {}. {} will upgrade it on first load, and it can't go back afterwards.").format(world_version, target_mc)
    return ""


def _unique_dir(base, name):
    p = Path(base) / name
    n = 1
    while p.exists():
        n += 1
        p = Path(base) / f"{name} ({n})"
    return p


def _safe_name(n):
    return re.sub(r'[\\/:*?"<>|]', "_", n).strip() or "world"


def copy_item(src, item, dst, cat):
    """Copy one item. Returns (new path, notes). The caller must make sure a destination server is stopped."""
    notes = []
    if cat == "worlds":
        warn = version_warning(item.version, dst.mc)
        if warn:
            notes.append(warn)
        ignore = shutil.ignore_patterns("session.lock")
        if dst.kind == "instance":
            name = _safe_name(src.obj.name + " world" if src.kind == "server" else item.path.name)
            target = _unique_dir(dst.game_dir / "saves", name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(item.path, target, ignore=ignore)
            if src.kind == "server":  # Paper/Spigot keep the Nether and End in sibling folders
                for sib, inner in (("_nether", "DIM-1"), ("_the_end", "DIM1")):
                    s = item.path.parent / (item.path.name + sib) / inner
                    if s.is_dir() and not (target / inner).exists():
                        shutil.copytree(s, target / inner, ignore=ignore)
                        notes.append(_tr('Merged the {} folder from {}{}.').format(inner, item.path.name, sib))
            return target, notes
        target = dst.obj.world_dir()
        if target.exists():
            aside = target.with_name(f"{target.name}.before-transfer-{time.strftime('%Y%m%d-%H%M%S')}")
            target.rename(aside)
            notes.append(_tr("The server's old world was kept as {} (delete it yourself when you are sure).").format(aside.name))
        shutil.copytree(item.path, target, ignore=ignore)
        if dst.loader == "paper":
            notes.append(_tr('Paper stores the Nether and End in separate folders; if they look empty, check that the server converted them.'))
        return target, notes
    if cat == "settings":
        target = dst.game_dir / item.path.name
        if target.exists():
            target.rename(target.with_name(target.name + f".before-transfer-{time.strftime('%H%M%S')}"))
            notes.append(_tr('The old {} was kept with “.before-transfer” in its name.').format(item.path.name))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item.path, target)
        return target, notes
    if cat == "mods":
        if src.loader != dst.loader:
            notes.append(_tr('Loader differs ({} to {}); the mod may not load.').format(src.loader, dst.loader))
        if src.mc != dst.mc:
            notes.append(_tr('Minecraft version differs ({} to {}); mods are usually built for one version.').format(src.mc, dst.mc))
        if dst.kind == "server":
            notes.append(_tr('Client-only mods (shaders, minimaps, UI) can crash a server.'))
    path = item.path
    if path.name.endswith(".disabled"):
        notes.append(_tr('This file was disabled; it stays disabled in the destination.'))
    return modfiles.add_files([path], dst.folder_for(cat))[0], notes
