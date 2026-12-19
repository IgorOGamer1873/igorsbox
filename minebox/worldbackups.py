"""Optional automatic backups of instance worlds (no Qt). Off by default; see Settings > Backups.

Layout: <backup folder>/<instance id>/<world folder>/<date>.zip. A world is only copied when it changed since its last backup."""
import os
import shutil
import time
import zipfile
from pathlib import Path

from .i18n import _tr
from . import paths, worldfiles

SKIP = {"session.lock"}


def root(settings):
    custom = (settings["world_backup_dir"] or "").strip()
    return Path(custom) if custom else paths.DATA / "world-backups"


def folder_for(settings, inst_id, world_folder):
    return root(settings) / inst_id / world_folder


def list_backups(settings, inst_id, world_folder):
    d = folder_for(settings, inst_id, world_folder)
    return sorted(d.glob("*.zip"), key=lambda p: (p.stem[:15], p.stat().st_mtime_ns), reverse=True) if d.is_dir() else []


def newest_change(world):
    t = 0.0
    for r, _d, files in os.walk(world):
        for f in files:
            if f not in SKIP:
                try:
                    t = max(t, os.path.getmtime(os.path.join(r, f)))
                except OSError:
                    pass
    return t


def needs_backup(settings, inst_id, world):
    old = list_backups(settings, inst_id, Path(world).name)
    return not old or newest_change(world) > old[0].stat().st_mtime


def zip_folder(src, dst, prog=None, names=None):
    """Zip folders or files (each kept under its own name). Written to a .part file first, so a half-written backup never looks valid."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    srcs = [Path(src)] if names is None else [Path(src) / n for n in names]
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for base in srcs:
                if base.is_file():
                    z.write(base, base.name)
                    continue
                for r, _d, files in os.walk(base):
                    for f in files:
                        if f in SKIP:
                            continue
                        if prog:
                            prog.check()
                        full = Path(r) / f
                        z.write(full, Path(base.name) / full.relative_to(base))
        tmp.replace(dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dst


def room_for(folder, need):
    folder = Path(folder)
    while not folder.exists():
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    if free < need + 200 * 1024 * 1024:
        raise OSError(_tr("Not enough free disk space for the backup ({} MB needed, {} MB free).").format(need // 1048576 + 200, free // 1048576))


def backup_world(settings, inst_id, world, prog=None):
    world = Path(world)
    size = worldfiles.dir_size(world)
    d = folder_for(settings, inst_id, world.name)
    room_for(d, size)
    if prog:
        prog.status(_tr("Backing up the world “{}”…").format(world.name))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst, n = d / f"{stamp}.zip", 1
    while dst.exists():
        n += 1
        dst = d / f"{stamp}-{n}.zip"
    out = zip_folder(world, dst, prog)
    keep = max(1, int(settings["world_backup_keep"]))
    for old in list_backups(settings, inst_id, world.name)[keep:]:
        old.unlink(missing_ok=True)
    return out


def backup_instance(settings, inst, prog=None, only=None):
    """Back up every changed world of an instance (or only one). Worlds over the size limit are skipped.
    Returns (made, skipped_names)."""
    limit = int(settings["world_backup_max_mb"]) * 1048576
    made, skipped = [], []
    saves = inst.game_dir / "saves"
    for w in sorted(saves.iterdir()) if saves.is_dir() else []:
        if not (w / "level.dat").exists() or (only and w.name != only):
            continue
        if not needs_backup(settings, inst.id, w):
            continue
        if limit and worldfiles.dir_size(w) > limit:
            skipped.append(w.name)
            continue
        made.append(backup_world(settings, inst.id, w, prog))
    return made, skipped


def restore(zip_path, game_dir, world_folder):
    """Put a backup back. The current world is never deleted: it moves to saves-before-restore/ next to saves/."""
    saves = Path(game_dir) / "saves"
    new = worldfiles.import_world(zip_path, game_dir)  # unpacks next to the current one, with path checks
    cur = saves / world_folder
    aside = None
    if new != cur and cur.exists():
        park = Path(game_dir) / "saves-before-restore"
        park.mkdir(exist_ok=True)
        aside = worldfiles._unique_dir(park, f"{world_folder}-{time.strftime('%Y%m%d-%H%M%S')}")
        cur.rename(aside)
    if new != cur:
        new.rename(cur)
    return cur, aside
