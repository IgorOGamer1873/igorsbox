"""Modrinth .mrpack import/export and Prism/MultiMC instance import."""
import configparser
import json
import shutil
import zipfile
from pathlib import Path

from .i18n import _tr
from . import sources
from .core import download
from .instances import Instance
from .modfiles import sha1_file, sha512_file


INVITE = "igorsbox.json"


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
        loader, lv = sources.from_pack(deps)
        inst = Instance.create(name or idx.get("name", "Modpack"), mc, loader, lv)
        try:
            _fill(z, idx, inst, prog)
            inst.join_server = invite_address(z)
            inst.save()
        except BaseException:  # half an instance is worse than none
            inst.delete()
            raise
    return inst


def invite_address(z):
    """The server a pack made by Igor's Box leads to ("" = none). Other launchers ignore this file."""
    from .packcode import good_address
    try:
        if z.getinfo(INVITE).file_size > 4096:
            return ""
        return good_address(json.loads(z.read(INVITE)).get("join", ""))
    except (KeyError, ValueError, AttributeError):
        return ""


def _fill(z, idx, inst, prog):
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
    deps = {"minecraft": inst.mc, **sources.to_pack(inst.loader, inst.loader_version)}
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
            loader, lv = "forge", v
        elif u == "net.neoforged":
            loader, lv = "neoforge", v
    loader, lv = sources.from_names(loader, lv, mc)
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


# ---------- servers ----------
SERVER_LOADERS = {"fabric": "fabric-loader", "forge": "forge", "neoforge": "neoforge", "legacy-fabric": "fabric-loader"}
PROTECTED = {"igorsbox-server.json", "eula.txt", "version-backups", "backups"}  # a pack may never write these into a server


def servers_dat(name, address):
    """The multiplayer list file (uncompressed NBT) with one server in it."""
    import struct

    def s(x):
        b = x.encode("utf-8")
        return struct.pack(">H", len(b)) + b

    entry = b"\x08" + s("name") + s(name) + b"\x08" + s("ip") + s(address) + b"\x00"
    return b"\x0a" + s("") + b"\x09" + s("servers") + b"\x0a" + struct.pack(">i", 1) + entry + b"\x00"


def known(todo):
    """{path: (version dict, file dict, project dict)} for the files Modrinth knows."""
    from .core import S
    from .modrinth import API
    hs = {sha1_file(p): p for p in todo}
    r = S.post(f"{API}/version_files", json={"hashes": list(hs), "algorithm": "sha1"}, timeout=30)
    r.raise_for_status()
    found = r.json()
    ids = sorted({v["project_id"] for v in found.values()})
    projects = {}
    if ids:
        r = S.get(f"{API}/projects", params={"ids": json.dumps(ids)}, timeout=30)
        r.raise_for_status()
        projects = {p["id"]: p for p in r.json()}
    out = {}
    for h, v in found.items():
        f = next((x for x in v["files"] if x.get("hashes", {}).get("sha1") == h), None)
        if f and h in hs:
            out[hs[h]] = (v, f, projects.get(v["project_id"], {}))
    return out


def _lookup(todo):
    return {p: (f, proj) for p, (_v, f, proj) in known(todo).items()}


def export_server_mrpack(srv, dest, address="", include_config=False, version="1.0.0", lookup=_lookup):
    """A modpack for the friends who will play on this server: same Minecraft, same loader, the mods players need.
    Server-only mods are left out; files Modrinth does not know are bundled. Server files, worlds and passwords never go in.
    Returns (listed, bundled, left_out) as lists of paths."""
    deps = {"minecraft": srv.mc}
    key = SERVER_LOADERS.get(srv.kind)
    deps.update(sources.to_pack(srv.kind, srv.loader_version))
    todo = [p for p in sorted((srv.dir / "mods").glob("*.jar")) if p.is_file()] if key else []
    known = lookup(todo) if todo else {}
    files, listed, bundled, left = [], [], [], []
    for p in todo:
        f, proj = known.get(p, (None, {}))
        if f is None:
            bundled.append(p)
            continue
        if proj.get("client_side") == "unsupported":
            left.append(p)
            continue
        env = {"client": "required", "server": "unsupported" if proj.get("server_side") == "unsupported" else "required"}
        files.append({"path": f"mods/{p.name}", "hashes": {"sha1": f["hashes"]["sha1"], "sha512": f["hashes"]["sha512"]}, "env": env,
                      "downloads": [f["url"]], "fileSize": p.stat().st_size})
        listed.append(p)
    index = {"formatVersion": 1, "game": "minecraft", "versionId": version, "name": srv.name, "files": files, "dependencies": deps}
    dest = Path(dest)
    tmp = dest.with_name(dest.name + ".part")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("modrinth.index.json", json.dumps(index, indent=2))
            for p in bundled:
                z.write(p, f"overrides/mods/{p.name}")
            if address.strip():
                z.writestr("client-overrides/servers.dat", servers_dat(srv.name, address.strip()))
                z.writestr(INVITE, json.dumps({"join": address.strip()}))
            cfg = srv.dir / "config"
            if include_config and key and cfg.is_dir():
                for f in sorted(cfg.rglob("*")):
                    if f.is_file():
                        z.write(f, f"overrides/config/{f.relative_to(cfg).as_posix()}")
        tmp.replace(dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return listed, bundled, left


def read_index(path):
    """(index, minecraft version, loader kind, loader version) of a .mrpack."""
    with zipfile.ZipFile(path) as z:
        idx = json.loads(z.read("modrinth.index.json"))
    deps = idx.get("dependencies", {})
    mc = deps.get("minecraft", "")
    if "quilt-loader" in deps:
        raise RuntimeError(_tr("This modpack uses Quilt, and Igor's Box does not create Quilt servers."))
    kind, lv = sources.from_pack(deps)
    if not mc:
        raise RuntimeError(_tr("This modpack does not say which Minecraft version it needs."))
    return idx, mc, kind, lv


def import_server_mrpack(path, name, port, max_mem, prog=None):
    """Create a server from a modpack (server files only). The caller installs the server software afterwards."""
    from . import servers
    idx, mc, kind, lv = read_index(path)
    srv = servers.create(name or idx.get("name", "Modpack"), kind, mc, lv, port, max_mem)
    try:
        files = [f for f in idx.get("files", []) if f.get("env", {}).get("server") != "unsupported"]

        def target(rel):
            t = safe_target(srv.dir, rel)
            return None if t == srv.dir.resolve() or t.relative_to(srv.dir.resolve()).parts[0].lower() in PROTECTED else t

        for n, f in enumerate(files):
            dst, url = target(f["path"]), next((u for u in f.get("downloads") or [] if u.startswith("https://")), None)
            if not dst:
                continue
            if not url:
                raise RuntimeError(_tr("The modpack has no safe download address for {}.").format(Path(f["path"]).name))
            if prog:
                prog.status(_tr('Downloading {} ({}/{})').format(dst.name, n + 1, len(files)))
            download(url, dst, f.get("hashes", {}).get("sha1"))
        with zipfile.ZipFile(path) as z:
            for prefix in ("overrides/", "server-overrides/"):
                for n in z.namelist():
                    if n.startswith(prefix) and not n.endswith("/"):
                        dst = target(n[len(prefix):])
                        if dst is None:
                            continue
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(n) as a, open(dst, "wb") as b:
                            shutil.copyfileobj(a, b)
        props = srv.dir / "server.properties"
        said = servers.read_props(props)
        servers.write_props(props, {**(servers.DEFAULT_PROPS if not said else {} if "white-list" in said else {"white-list": "false"}), "server-port": srv.port})
    except BaseException:
        srv.delete()
        raise
    return srv
