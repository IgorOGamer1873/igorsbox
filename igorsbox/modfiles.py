"""Managing files in an instance folder (mods, resource packs, shaders...) without a file manager."""
import hashlib
import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .core import S

try:
    import tomllib
except Exception:  # noqa: BLE001
    tomllib = None

KINDS = {"mods": "Mods", "resourcepacks": "Resource packs", "shaderpacks": "Shader packs"}


@dataclass
class ModFile:
    path: Path
    name: str = ""
    version: str = ""
    enabled: bool = True
    size: int = 0
    loader: str = ""

    @property
    def filename(self):
        return self.path.name


def _read_json(z, name):
    try:
        return json.loads(z.read(name).decode("utf-8-sig"), strict=False)
    except Exception:  # noqa: BLE001
        return None


def read_meta(path):
    """Return (name, version, loader) read from a jar/zip; blanks when unknown."""
    p = Path(path)
    if p.name.endswith(".disabled"):
        p = p.with_name(p.name[:-9])
    try:
        z = zipfile.ZipFile(path)
    except Exception:  # noqa: BLE001
        return p.stem, "", ""
    with z:
        names = set(z.namelist())
        if "fabric.mod.json" in names:
            d = _read_json(z, "fabric.mod.json") or {}
            return d.get("name") or d.get("id") or p.stem, str(d.get("version", "")), "fabric"
        if "quilt.mod.json" in names:
            d = (_read_json(z, "quilt.mod.json") or {}).get("quilt_loader", {})
            return (d.get("metadata", {}).get("name") or d.get("id") or p.stem), str(d.get("version", "")), "quilt"
        for fn, ld in (("META-INF/neoforge.mods.toml", "neoforge"), ("META-INF/mods.toml", "forge")):
            if fn in names and tomllib:
                try:
                    d = tomllib.loads(z.read(fn).decode("utf-8-sig"))
                    m = (d.get("mods") or [{}])[0]
                    ver = str(m.get("version", ""))
                    if ver.startswith("${"):
                        ver = ""
                    return m.get("displayName") or m.get("modId") or p.stem, ver, ld
                except Exception:  # noqa: BLE001
                    pass
        if "plugin.yml" in names:
            txt = z.read("plugin.yml").decode("utf-8", "replace")
            nm = re.search(r"^name:\s*(.+)$", txt, re.M)
            vs = re.search(r"^version:\s*(.+)$", txt, re.M)
            return (nm.group(1).strip() if nm else p.stem), (vs.group(1).strip().strip("'\"") if vs else ""), "plugin"
        if "mcmod.info" in names:
            d = _read_json(z, "mcmod.info")
            if isinstance(d, dict):
                d = d.get("modList", [])
            if d and isinstance(d, list):
                return d[0].get("name") or p.stem, str(d[0].get("version", "")), "forge"
        if "pack.mcmeta" in names:
            return p.stem, "", "pack"
    return p.stem, "", ""


def list_files(folder, kind="mods"):
    folder = Path(folder)
    out = []
    if not folder.is_dir():
        return out
    for f in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        base = f.name[:-9] if f.name.endswith(".disabled") else f.name
        if f.is_dir():
            if kind == "mods":
                continue
            out.append(ModFile(f, base, "", not f.name.endswith(".disabled"), 0, "folder"))
            continue
        if not base.lower().endswith((".jar", ".zip", ".litemod")):
            continue
        name, ver, ld = read_meta(f)
        out.append(ModFile(f, name, ver, not f.name.endswith(".disabled"), f.stat().st_size, ld))
    return out


def set_enabled(mf, enabled):
    p = Path(mf.path)
    if enabled and p.name.endswith(".disabled"):
        dst = p.with_name(p.name[:-9])
    elif not enabled and not p.name.endswith(".disabled"):
        dst = p.with_name(p.name + ".disabled")
    else:
        return p
    p.rename(dst)
    mf.path, mf.enabled = dst, enabled
    return dst


def remove(mf):
    p = Path(mf.path)
    shutil.rmtree(p) if p.is_dir() else p.unlink()


def unique(folder, name):
    folder = Path(folder)
    p = folder / name
    if not p.exists():
        return p
    stem, suf = p.stem, p.suffix
    n = 1
    while p.exists():
        n += 1
        p = folder / f"{stem} ({n}){suf}"
    return p


def add_files(src_files, folder):
    """Copy files into folder (never overwriting); returns the new paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for s in src_files:
        s = Path(s)
        if s.is_dir():
            dst = unique(folder, s.name)
            shutil.copytree(s, dst)
        else:
            dst = unique(folder, s.name)
            shutil.copy2(s, dst)
        out.append(dst)
    if folder.name == "mods" and out:
        from . import feats
        feats.mark("mod")
    return out


def classify(path):
    """Guess what a dropped file is: mods/resourcepacks/shaderpacks/datapack/world/modpack/unknown."""
    p = Path(path)
    n = p.name.lower()
    if n.endswith(".mrpack"):
        return "modpack"
    if p.is_dir():
        if (p / "level.dat").exists():
            return "world"
        if (p / "pack.mcmeta").exists():
            return "resourcepacks" if (p / "assets").exists() else "datapack"
        return "unknown"
    if n.endswith(".jar") or n.endswith(".litemod"):
        return "mods"
    if n.endswith(".zip"):
        try:
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
        except Exception:  # noqa: BLE001
            return "unknown"
        top = {x.split("/")[0] for x in names}
        if "modrinth.index.json" in names:
            return "modpack"
        if "level.dat" in names or any(x.endswith("/level.dat") and x.count("/") == 1 for x in names):
            return "world"
        if "shaders" in top or any(x.startswith("shaders/") for x in names):
            return "shaderpacks"
        if "pack.mcmeta" in names or any(x.endswith("/pack.mcmeta") and x.count("/") == 1 for x in names):
            if any(x.startswith("data/") for x in names) and not any(x.startswith("assets/") for x in names):
                return "datapack"
            return "resourcepacks"
    return "unknown"


def _hash(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def sha1_file(p):
    return _hash(p, "sha1")


def sha512_file(p):
    return _hash(p, "sha512")


def check_updates(files, mc, loader):
    """Ask Modrinth for newer versions. Returns {path: (new_version_dict, file_dict)}."""
    from .modrinth import API, tags
    hashes = {}
    for mf in files:
        if mf.enabled and Path(mf.path).is_file():
            hashes[sha1_file(mf.path)] = mf
    if not hashes:
        return {}
    body = {"hashes": list(hashes), "algorithm": "sha1", "loaders": tags(loader, mc) if loader != "vanilla" else [],
            "game_versions": [mc]}
    r = S.post(f"{API}/version_files/update", json=body, timeout=30)
    r.raise_for_status()
    out = {}
    for h, ver in r.json().items():
        mf = hashes.get(h)
        if not mf:
            continue
        f = next((x for x in ver["files"] if x.get("primary")), ver["files"][0])
        if f.get("hashes", {}).get("sha1") != h:
            out[mf.path] = (ver, f)
    return out


def apply_update(mf, newfile):
    from .core import download
    p = Path(mf.path)
    dst = p.with_name(newfile["filename"])
    download(newfile["url"], dst, newfile.get("hashes", {}).get("sha1"))
    if dst != p:
        p.unlink(missing_ok=True)
    return dst
