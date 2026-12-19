"""Changes the Minecraft version (and loader) of an instance, with an optional backup and a way back (no Qt).

The backup is <instance>/version-backups/<old version>-<date>/ with backup.zip (worlds, mods, configs, options) and info.json. Even without a backup
a failed change leaves the instance as it was: new files are downloaded first and the old mods only go away at the end."""
import json
import shutil
import time
import zipfile
from dataclasses import asdict
from pathlib import Path

from .i18n import _tr
from . import installer, modfiles, serverversion, worldbackups, worldfiles
from .core import download

# not touched by a version change, so not copied (and left alone when going back)
SKIP = {"logs", "crash-reports", "screenshots", "resourcepacks", "shaderpacks", "saves-before-restore", "natives", ".cache", "debug"}
FIELDS = ("mc", "loader", "loader_version", "version_id")


def parts(inst):
    """The top-level files and folders of the game folder that a backup covers."""
    d = inst.game_dir
    return sorted(p for p in d.iterdir() if p.name not in SKIP) if d.is_dir() else []


def backup_size(inst):
    return sum(worldfiles.dir_size(p) if p.is_dir() else p.stat().st_size for p in parts(inst))


def has_worlds(inst):
    d = inst.game_dir / "saves"
    return d.is_dir() and any((w / "level.dat").exists() for w in d.iterdir())


def check_mods(inst, mc, loader):
    """What happens to each enabled mod: (updates {path: file}, same [names], missing [ModFile]). Nothing for Vanilla: mods are just not loaded."""
    if loader == "vanilla" or (mc, loader) == (inst.mc, inst.loader):  # only the loader's own version changes: the mods keep working
        return {}, [], []
    return serverversion.check_files(inst.game_dir / "mods", loader, mc)


def backup(inst, prog):
    """Copy what a version change can touch. Returns the folder."""
    items = parts(inst)
    worldbackups.room_for(inst.dir, backup_size(inst))
    base = inst.dir / "version-backups"
    dst, n = base / f"{inst.mc}-{time.strftime('%Y%m%d-%H%M%S')}", 1
    first = dst
    while dst.exists():
        n += 1
        dst = first.with_name(f"{first.name}-{n}")
    tmp = base / ".making"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        prog.status(_tr("Backing up the instance…"))
        worldbackups.zip_folder(inst.game_dir, tmp / "backup.zip", prog, [p.name for p in items])
        (tmp / "info.json").write_text(json.dumps({"instance": {k: v for k, v in asdict(inst).items() if k in FIELDS}, "parts": [p.name for p in items],
                                                   "made": time.time()}, indent=2))
        tmp.rename(dst)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return dst


def list_backups(inst):
    """[(folder, saved fields, time)], newest first."""
    out, d = [], inst.dir / "version-backups"
    for p in d.iterdir() if d.is_dir() else []:
        try:
            info = json.loads((p / "info.json").read_text())
            if (p / "backup.zip").is_file():
                out.append((p, info["instance"], info["made"]))
        except Exception:  # noqa: BLE001
            continue
    return sorted(out, key=lambda t: -t[2])


def _set(inst, data):
    for k in FIELDS:
        setattr(inst, k, data.get(k, ""))
    inst.save()


def _clear(stage):
    """Remove the working folder. Files parked in old/ (the computer died halfway, or undoing failed) are the only copy: they are kept aside."""
    old = stage / "old"
    if old.is_dir() and any(old.iterdir()):
        keep, n = stage.with_name(f"version-leftovers-{time.strftime('%Y%m%d-%H%M%S')}"), 1
        first = keep
        while keep.exists():
            n += 1
            keep = first.with_name(f"{first.name}-{n}")
        old.rename(keep)
    shutil.rmtree(stage, ignore_errors=True)


def change(inst, mc, loader, loader_version, prog, with_backup=True, updates=None, missing=()):
    """The game must be closed. updates/missing come from check_mods. Returns {backup, updated, disabled}."""
    old = {k: getattr(inst, k) for k in FIELDS}
    updates = updates or {}
    stage = inst.dir / ".version-tmp"
    _clear(stage)
    snap, undo = None, []

    def move(src, dst):
        shutil.move(str(src), str(dst))  # not rename: the mods folder may be a link to another disk
        undo.append((dst, src))

    try:
        prog.status(_tr("Checking Minecraft {}…").format(mc))
        installer.load_version_json(mc)  # fails here, before anything changes, when the version cannot be downloaded
        (stage / "old").mkdir(parents=True)
        (stage / "new").mkdir()
        ready = []
        for i, (path, f) in enumerate(updates.items()):
            prog.status(_tr("Updating {}…").format(Path(path).name))
            prog.check()
            tmp = stage / "new" / str(i)
            download(f["url"], tmp, f.get("hashes", {}).get("sha1"))
            ready.append((Path(path), tmp, Path(f["filename"]).name))
        if with_backup:
            snap = backup(inst, prog)
        updated, disabled = [], []
        for path, tmp, _name in ready:
            move(path, stage / "old" / tmp.name)
        for path, tmp, name in ready:
            dst = modfiles.unique(path.parent, name)
            move(tmp, dst)
            updated.append(dst.name)
        for mf in missing:
            p = Path(mf.path)
            move(p, modfiles.unique(p.parent, p.name + ".disabled"))
            disabled.append(mf.name)
        _set(inst, {"mc": mc, "loader": loader, "loader_version": loader_version})
        shutil.rmtree(stage, ignore_errors=True)  # the old mod files; version_id empties: the loader installs on the next launch
        return {"backup": snap, "updated": updated, "disabled": disabled}
    except BaseException:  # also when cancelled
        for now, before in reversed(undo):
            shutil.move(str(now), str(before))
        _set(inst, old)
        if snap:
            shutil.rmtree(snap, ignore_errors=True)  # nothing changed, so this copy is not needed
        raise
    finally:
        _clear(stage)


def _drop(p):
    if p.is_symlink() or not p.is_dir():
        p.unlink()
    else:
        shutil.rmtree(p)


def revert(inst, snap, prog):
    """Put a backup back: version, worlds, mods and settings. What is there now becomes a new backup first. Returns that backup."""
    snap = Path(snap)
    info = json.loads((snap / "info.json").read_text())
    stage = inst.dir / ".version-tmp"
    _clear(stage)
    new, old, root = stage / "new", stage / "old", (stage / "new").resolve()
    new.mkdir(parents=True)
    old.mkdir()
    moved = []
    try:
        with zipfile.ZipFile(snap / "backup.zip") as z:
            for n in z.namelist():
                if root not in (new / n).resolve().parents:
                    raise ValueError(_tr("Unsafe path in backup: ") + n)
            worldbackups.room_for(inst.dir, sum(i.file_size for i in z.infolist()))
            prog.status(_tr("Opening the backup…"))
            for n in z.namelist():
                prog.check()
                z.extract(n, new)
        now = backup(inst, prog)
        inst.game_dir.mkdir(parents=True, exist_ok=True)
        prog.status(_tr("Putting the old version back…"))
        try:
            for p in parts(inst):
                p.rename(old / p.name)
                moved.append((old / p.name, p))
            for p in sorted(new.iterdir()):
                dst = inst.game_dir / p.name
                p.rename(dst)
                moved.append((dst, p))
            _set(inst, info["instance"])
        except BaseException:
            for a, b in reversed(moved):
                a.rename(b)
            raise
        for p in old.iterdir():
            _drop(p)
        return now
    finally:
        _clear(stage)
