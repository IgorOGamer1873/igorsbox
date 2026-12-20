"""What is in the folder of the official launcher (and of the ones that copy it): profiles and worlds, to bring here (no Qt). Everything is a copy."""
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import paths, sources
from .instances import Instance

BRING = ("saves", "mods", "config", "resourcepacks", "shaderpacks", "screenshots")


@dataclass
class Found:
    name: str
    mc: str
    loader: str
    loader_version: str
    folder: Path  # where its worlds and mods are
    has: dict = field(default_factory=dict)  # {folder: how many things}


def default_folder():
    if paths.IS_WIN:
        return Path(os.environ.get("APPDATA", str(Path.home()))) / ".minecraft"
    flat = Path.home() / ".var/app/com.mojang.Minecraft/.minecraft"
    mine = Path.home() / ".minecraft"
    return flat if flat.is_dir() and not mine.is_dir() else mine


def split_id(vid, parent=""):
    """The name of a version in the official folder -> (minecraft, loader, version of the loader), or None."""
    for pat, loader in ((r"fabric-loader-([\w.+\-]+?)-(\d[\w.\-]*)$", "fabric"), (r"quilt-loader-([\w.+\-]+?)-(\d[\w.\-]*)$", "quilt")):
        m = re.fullmatch(pat, vid)
        if m:
            return m.group(2), loader, m.group(1)
    m = re.fullmatch(r"(\d[\w.]*)-forge-?(?:\1-)?([\d.]+)(?:-\1)?", vid)
    if m:
        return m.group(1), "forge", f"{m.group(1)}-{m.group(2)}"
    m = re.fullmatch(r"neoforge-([\w.\-]+)", vid)
    if m:
        return parent or neo_game(m.group(1)), "neoforge", m.group(1)
    if re.fullmatch(r"\d+\.\d+(\.\d+)?(-(pre|rc|snapshot)-?\d+)?|\d\dw\d\d[a-z]", vid):
        return vid, "vanilla", ""
    return None


def neo_game(v):
    """NeoForge 21.1.5 is for 1.21.1 and 26.4.1.3 is for 26.4.1."""
    n = v.split("-")[0].split(".")
    if len(n) > 3:
        return ".".join(n[:3] if n[2] != "0" else n[:2])
    return "1." + n[0] + (f".{n[1]}" if len(n) > 1 and n[1] != "0" else "")


def _parent(root, vid):
    try:
        d = json.loads((root / "versions" / vid / f"{vid}.json").read_text(encoding="utf-8"))
        return str(d.get("inheritsFrom") or "") if isinstance(d, dict) else ""
    except (OSError, ValueError):
        return ""


def content(folder):
    out = {}
    for b in BRING:
        try:
            n = sum(1 for e in os.scandir(folder / b) if not e.name.startswith("."))
        except OSError:
            n = 0
        if n:
            out[b] = n
    return out


def look(root=None):
    """The profiles of the launcher, and the versions that have a folder of their own (as other launchers do)."""
    root = Path(root or default_folder())
    out, seen = [], set()
    try:
        prof = json.loads((root / "launcher_profiles.json").read_text(encoding="utf-8")).get("profiles") or {}
    except (OSError, ValueError, AttributeError):
        prof = {}
    vids = sorted(d.name for d in (root / "versions").iterdir() if d.is_dir()) if (root / "versions").is_dir() else []

    def add(name, vid, folder):
        s = split_id(vid, _parent(root, vid)) if vid else None
        if not s and vid and _parent(root, vid):
            s = split_id(_parent(root, vid))  # OptiFine and other installers: the game below it
        if not s or (vid, str(folder)) in seen or not folder.is_dir():
            return
        seen.add((vid, str(folder)))
        out.append(Found(name, *s, folder, content(folder)))

    newest = {}
    for p in sorted((p for p in prof.values() if isinstance(p, dict)), key=lambda p: str(p.get("lastUsed", "")), reverse=True):
        vid = str(p.get("lastVersionId") or "")
        if vid in ("latest-release", "latest-snapshot"):
            if not newest:
                newest = _latest(vids)
            vid = newest.get(vid, "")
        add(str(p.get("name") or "").strip() or vid, vid, Path(p["gameDir"]) if p.get("gameDir") else root)
    for vid in vids:
        if content(root / "versions" / vid):
            add(vid, vid, root / "versions" / vid)
        elif not prof:
            add(vid, vid, root)
    return out


def _latest(vids):
    """Without internet: the newest one that is installed."""
    rel = [v for v in vids if re.fullmatch(r"\d+(\.\d+)+", v)]
    best = max(rel, key=lambda v: [int(x) for x in v.split(".")], default="")
    return {"latest-release": best, "latest-snapshot": best}


def bring(found, what, prog=None):
    """Makes an instance with copies. -> Instance"""
    loader, lv = sources.from_names(found.loader, found.loader_version, found.mc)
    sizes = [(f, f.stat().st_size) for b in what for f in (found.folder / b).rglob("*") if f.is_file() and not f.is_symlink()]
    from . import worldbackups
    worldbackups.room_for(paths.INSTANCES, sum(s for _f, s in sizes))
    inst = Instance.create(found.name, found.mc, loader, lv)
    try:
        if prog:
            prog.begin(_tr("Copying {}…").format(found.name), sum(s for _f, s in sizes))
        for f, s in sizes:
            if prog:
                prog.check()
            dst = inst.game_dir / f.relative_to(found.folder)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            if prog:
                prog.step(s)
        opt = found.folder / "options.txt"
        if opt.is_file():
            shutil.copy2(opt, inst.game_dir)
    except BaseException:
        inst.delete()
        raise
    return inst
