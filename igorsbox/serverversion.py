"""Changes the Minecraft version of a server, with a full way back (no Qt).

Before anything changes, <server>/version-backups/<old version>-<date>/ gets a zip of the worlds, the mods/plugins folder, the settings and the old
server software. When the install fails everything is put back by itself; `revert` goes back later."""
import json
import shutil
import time
import zipfile
from dataclasses import asdict
from pathlib import Path

from .i18n import _tr
from . import modfiles, servers, sources, worldbackups, worldfiles
from .core import S, download

SOFT_DIRS = ("libraries", "versions", "bundler", ".fabric", "cache")
KEEP_FILES = ("server.properties", "igorsbox-server.json", "bukkit.yml", "spigot.yml", "user_jvm_args.txt")


def mods_folder(srv):
    return {"paper": "plugins", "vanilla": ""}.get(srv.kind, "mods")


def world_dirs(srv):
    """The world plus Paper's separate Nether and End folders."""
    w = srv.world_dir()
    return [d for d in (w, w.with_name(w.name + "_nether"), w.with_name(w.name + "_the_end")) if d.is_dir()]


def versions(kind, releases):
    """Releases this server software exists for. releases: newest first."""
    if kind == "paper":
        ok = set(servers.paper_versions())
    elif kind == "vanilla":
        return list(releases)
    else:
        ok = sources.supported_mc(kind)
    return [v for v in releases if ok is None or v in ok]


def best_loader(kind, mc):
    if kind not in ("fabric", "forge", "neoforge", "legacy-fabric"):
        return ""
    vs = sources.loader_versions(kind, mc)
    if not vs:
        raise RuntimeError(_tr("{} has no version for Minecraft {} yet.").format(servers.KINDS[kind], mc))
    return next((v for v in vs if v["stable"]), vs[0])["id"]


def is_downgrade(old, new, releases):
    return old in releases and new in releases and releases.index(new) > releases.index(old)


def check_mods(srv, mc):
    """What happens to each mod/plugin on the new version: (updates {path: file}, same [names], missing [ModFile])."""
    return check_files(srv.dir / mods_folder(srv), srv.kind, mc) if mods_folder(srv) else ({}, [], [])


def check_files(folder, kind, mc):
    """check_mods for any folder of mods; kind: the loader they must run on."""
    from .modrinth import API, tags
    files = [f for f in modfiles.list_files(folder) if f.enabled]
    hashes = {modfiles.sha1_file(f.path): f for f in files}
    if not hashes:
        return {}, [], []
    r = S.post(f"{API}/version_files/update", timeout=30, json={"hashes": list(hashes), "algorithm": "sha1", "loaders": tags(kind, mc),
                                                                "game_versions": [mc]})
    r.raise_for_status()
    got = r.json()
    updates, same, missing = {}, [], []
    for h, mf in hashes.items():
        v = got.get(h)
        if not v:
            missing.append(mf)
            continue
        f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
        if f.get("hashes", {}).get("sha1") == h or any(x.get("hashes", {}).get("sha1") == h for x in v["files"]):
            same.append(mf.name)
        else:
            updates[mf.path] = f
    return updates, same, missing


def _software(srv):
    d = srv.dir
    out = [d / n for n in SOFT_DIRS if (d / n).is_dir()]
    return out + [p for p in d.iterdir() if p.is_file() and (p.suffix == ".jar" or p.name in ("run.sh", "run.bat"))]


def snapshot(srv, prog):
    """Copy everything that a version change can touch. Returns the folder."""
    worlds = world_dirs(srv)
    mods = srv.dir / mods_folder(srv) if mods_folder(srv) else None
    worldbackups.room_for(srv.dir, sum(worldfiles.dir_size(w) for w in worlds) + (worldfiles.dir_size(mods) if mods and mods.is_dir() else 0))
    base = srv.dir / "version-backups"
    dst, n = base / f"{srv.mc}-{time.strftime('%Y%m%d-%H%M%S')}", 1
    while dst.exists():
        n += 1
        dst = dst.with_name(f"{dst.name}-{n}")
    tmp = base / ".making"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    prog.status(_tr("Backing up the world…"))
    if worlds:
        worldbackups.zip_folder(srv.dir, tmp / "worlds.zip", prog, [w.name for w in worlds])
    for f in KEEP_FILES:
        if (srv.dir / f).exists():
            shutil.copy2(srv.dir / f, tmp / f)
    if mods and mods.is_dir():
        prog.status(_tr("Copying mods and plugins…"))
        shutil.copytree(mods, tmp / mods.name)
    (tmp / "info.json").write_text(json.dumps({"server": asdict(srv), "worlds": [w.name for w in worlds], "made": time.time()}, indent=2))
    tmp.rename(dst)
    return dst


def list_snapshots(srv):
    out = []
    d = srv.dir / "version-backups"
    for p in sorted(d.iterdir(), key=lambda x: x.name) if d.is_dir() else []:
        try:
            info = json.loads((p / "info.json").read_text())
            if (p / "software").is_dir():
                out.append((p, info["server"], info["made"]))
        except Exception:  # noqa: BLE001
            continue
    return sorted(out, key=lambda t: -t[2])


def _move_software(srv, dst):
    dst.mkdir(parents=True, exist_ok=True)
    for p in _software(srv):
        shutil.move(str(p), str(dst / p.name))


def _apply_fields(srv, data):
    for k in ("kind", "mc", "loader_version", "launch", "java_major", "java_path"):
        if k in data:
            setattr(srv, k, data[k])


def _put_mods_back(srv, snap):
    name = mods_folder(srv)
    if name and (snap / name).is_dir():
        shutil.rmtree(srv.dir / name, ignore_errors=True)
        shutil.copytree(snap / name, srv.dir / name)


def change(srv, mc, loader_version, custom_java, prog, update_mods=True, disable_missing=True, install=servers.install):
    """The server must be stopped. Returns {snapshot, updated, disabled}."""
    old = asdict(srv)
    updates, missing = {}, []
    if update_mods or disable_missing:
        prog.status(_tr("Checking mods and plugins for Minecraft {}…").format(mc))
        updates, _same, missing = check_mods(srv, mc)
    snap = snapshot(srv, prog)
    try:
        _move_software(srv, snap / "software")
        srv.mc, srv.loader_version, srv.launch = mc, loader_version, []
        install(srv, custom_java, prog)
        updated, disabled = [], []
        for path, f in updates.items() if update_mods else ():
            prog.status(_tr("Updating {}…").format(Path(path).name))
            dst = Path(path).with_name(Path(f["filename"]).name)
            tmp = dst.with_name(dst.name + ".new")
            download(f["url"], tmp, f.get("hashes", {}).get("sha1"))
            Path(path).unlink()
            tmp.replace(dst)
            updated.append(dst.name)
        for mf in missing if disable_missing else ():
            modfiles.set_enabled(mf, False)
            disabled.append(mf.name)
        srv.save()
        return {"snapshot": snap, "updated": updated, "disabled": disabled}
    except BaseException:  # also when cancelled: put the old server back exactly as it was
        for p in _software(srv):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in (snap / "software").iterdir() if (snap / "software").is_dir() else []:
            shutil.move(str(p), str(srv.dir / p.name))
        _apply_fields(srv, old)
        _put_mods_back(srv, snap)
        srv.save()
        shutil.rmtree(snap, ignore_errors=True)  # nothing changed, so this copy is not needed
        raise


def revert(srv, snap, prog):
    """Go back to a snapshot: software, mods, settings and worlds. The current state is saved as a new snapshot first."""
    snap = Path(snap)
    info = json.loads((snap / "info.json").read_text())
    if not (snap / "software").is_dir() or (info["worlds"] and not (snap / "worlds.zip").exists()):
        raise RuntimeError(_tr("This backup is incomplete."))
    now = snapshot(srv, prog)
    prog.status(_tr("Putting the old version back…"))
    tmp = srv.dir / ".revert-tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    if info["worlds"]:
        root = tmp.resolve()
        with zipfile.ZipFile(snap / "worlds.zip") as z:
            for n in z.namelist():
                if root not in (tmp / n).resolve().parents:
                    raise ValueError(_tr("Unsafe path in backup: ") + n)
            z.extractall(tmp)
    _move_software(srv, now / "software")
    shutil.copytree(snap / "software", srv.dir, dirs_exist_ok=True)
    aside = now / "worlds"
    for w in world_dirs(srv):  # moved, not deleted
        aside.mkdir(exist_ok=True)
        shutil.move(str(w), str(aside / w.name))
    for n in info["worlds"]:
        shutil.move(str(tmp / n), str(srv.dir / n))
    shutil.rmtree(tmp, ignore_errors=True)
    _apply_fields(srv, info["server"])
    _put_mods_back(srv, snap)
    for f in KEEP_FILES:
        if f != "igorsbox-server.json" and (snap / f).exists():
            shutil.copy2(snap / f, srv.dir / f)
    srv.save()
    return now
