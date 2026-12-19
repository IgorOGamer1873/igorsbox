"""Modrinth .mrpack import/export and Prism/MultiMC instance import."""
import configparser
import json
import shutil
import zipfile
from pathlib import Path

from .i18n import _tr
from .core import download
from .instances import Instance
from .modfiles import sha1_file, sha512_file


def safe_target(root, rel):
    root = Path(root).resolve()
    t = (root / rel).resolve()
    if t != root and root not in t.parents:
        raise ValueError(_tr('Unsafe path in modpack: {}').format(rel))
    return t


def import_mrpack(path, prog=None, name=None):
    with zipfile.ZipFile(path) as z:
        idx = json.loads(z.read("modrinth.index.json"))
        deps = idx.get("dependencies", {})
        mc = deps.get("minecraft", "")
        loader, lv = "vanilla", ""
        for k, ld in (("fabric-loader", "fabric"), ("quilt-loader", "quilt"), ("forge", "forge"), ("neoforge", "neoforge")):
            if k in deps:
                loader, lv = ld, deps[k]
        if loader == "forge" and mc and "-" not in lv:
            lv = f"{mc}-{lv}"
        inst = Instance.create(name or idx.get("name", "Modpack"), mc, loader, lv)
        gd = inst.game_dir
        files = idx.get("files", [])
        for n, f in enumerate(files):
            if f.get("env", {}).get("client") == "unsupported":
                continue
            dst = safe_target(gd, f["path"])
            url = (f.get("downloads") or [None])[0]
            if not url:
                continue
            if prog:
                prog.status(_tr('Downloading {} ({}/{})').format(Path(f['path']).name, n + 1, len(files)))
            download(url, dst, f.get("hashes", {}).get("sha1"))
        for prefix in ("overrides/", "client-overrides/"):
            for n in z.namelist():
                if n.startswith(prefix) and not n.endswith("/"):
                    dst = safe_target(gd, n[len(prefix):])
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(n) as a, open(dst, "wb") as b:
                        shutil.copyfileobj(a, b)
    return inst


def export_mrpack(inst, dest, name=None, version="1.0.0", lookup=True):
    """Export mods/resource/shader packs; files Modrinth knows are listed, others bundled.
    Returns (listed, bundled)."""
    gd = inst.game_dir
    known = {}
    todo = [p for sub in ("mods", "resourcepacks", "shaderpacks") for p in (gd / sub).glob("*")
            if p.is_file() and not p.name.endswith(".disabled")]
    if lookup and todo:
        try:
            from .core import S
            from .modrinth import API
            hs = {sha1_file(p): p for p in todo}
            r = S.post(f"{API}/version_files", json={"hashes": list(hs), "algorithm": "sha1"}, timeout=30)
            r.raise_for_status()
            for h, ver in r.json().items():
                f = next((x for x in ver["files"] if x.get("hashes", {}).get("sha1") == h), None)
                if f:
                    known[hs[h]] = f
        except Exception:  # noqa: BLE001
            known = {}
    deps = {"minecraft": inst.mc}
    key = {"fabric": "fabric-loader", "quilt": "quilt-loader", "forge": "forge", "neoforge": "neoforge"}.get(inst.loader)
    if key:
        deps[key] = inst.loader_version.split("-", 1)[1] if inst.loader == "forge" and "-" in inst.loader_version else inst.loader_version
    listed, bundled = [], []
    files = []
    for p, f in known.items():
        files.append({"path": f"{p.parent.name}/{p.name}", "hashes": {"sha1": f["hashes"]["sha1"], "sha512": f["hashes"]["sha512"]},
                      "downloads": [f["url"]], "fileSize": p.stat().st_size})
        listed.append(p)
    index = {"formatVersion": 1, "game": "minecraft", "versionId": version, "name": name or inst.name,
             "files": files, "dependencies": deps}
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps(index, indent=2))
        for p in todo:
            if p not in known:
                z.write(p, f"overrides/{p.parent.name}/{p.name}")
                bundled.append(p)
        for sub in ("config", "kubejs", "defaultconfigs", "scripts"):
            d = gd / sub
            if d.is_dir():
                for f in d.rglob("*"):
                    if f.is_file():
                        z.write(f, f"overrides/{sub}/{f.relative_to(d).as_posix()}")
        for fn in ("options.txt", "servers.dat"):
            if (gd / fn).exists():
                z.write(gd / fn, f"overrides/{fn}")
    return listed, bundled


def import_prism(folder, name=None):
    """Import a Prism/MultiMC instance folder (copies its .minecraft/minecraft dir)."""
    folder = Path(folder)
    cfg = configparser.ConfigParser(interpolation=None)
    cf = folder / "instance.cfg"
    txt = cf.read_text(encoding="utf-8", errors="replace") if cf.exists() else ""
    cfg.read_string("[General]\n" + txt if not txt.lstrip().startswith("[") else txt)
    g = cfg["General"] if cfg.has_section("General") else {}
    pack = {}
    pj = folder / "mmc-pack.json"
    if pj.exists():
        pack = json.loads(pj.read_text())
    mc, loader, lv = "", "vanilla", ""
    for c in pack.get("components", []):
        u = c.get("uid", "")
        v = c.get("version", "")
        if u == "net.minecraft":
            mc = v
        elif u == "net.fabricmc.fabric-loader":
            loader, lv = "fabric", v
        elif u == "org.quiltmc.quilt-loader":
            loader, lv = "quilt", v
        elif u == "net.minecraftforge":
            loader, lv = "forge", f"{mc}-{v}"
        elif u == "net.neoforged":
            loader, lv = "neoforge", v
    if not mc:
        raise ValueError(_tr('Could not find the Minecraft version in this instance.'))
    inst = Instance.create(name or g.get("name", folder.name), mc, loader, lv)
    src = next((folder / d for d in (".minecraft", "minecraft") if (folder / d).is_dir()), None)
    if src:
        shutil.copytree(src, inst.game_dir, dirs_exist_ok=True)
    try:
        inst.play_seconds = int(g.get("totalTimePlayed", 0) or 0)
    except (ValueError, TypeError):
        pass
    inst.save()
    return inst
