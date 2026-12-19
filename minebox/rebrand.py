"""MineBox became Igor's Box: move or copy the old data folders to the new ones.

Worlds are never rewritten. Only small .json files get the old folder path replaced by the new one,
so absolute paths stored in instances, servers and settings keep working.
"""
import json
import shutil
from pathlib import Path

from . import paths
from .i18n import _tr

REWRITE_NAMES = {"instance.json", "settings.json", "minebox-server.json", "accounts.json"}


def pending():
    """Old folders that exist while the new ones do not hold data yet: [(old, new)]."""
    out = []
    for old, new in paths.LEGACY:
        if old.exists() and old.resolve() != new.resolve() and not (new.exists() and any(new.iterdir())):
            out.append((old, new))
    return out


def _rewrite_paths(root, replacements):
    """Replace old folder strings inside small json files (no worlds, no big files)."""
    n = 0
    for f in root.rglob("*.json"):
        if f.name not in REWRITE_NAMES:
            continue
        try:
            if f.stat().st_size > 2_000_000:
                continue
            txt = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new = txt
        for old, nw in replacements:
            for a, b in ((str(old), str(nw)), (json.dumps(str(old))[1:-1], json.dumps(str(nw))[1:-1])):
                new = new.replace(a, b)
        if new != txt:
            f.write_text(new, encoding="utf-8")
            n += 1
    return n


def migrate(mode, prog=None):
    """mode: 'move' (rename the old folders, nothing is left behind) or 'copy' (keep the old ones too).
    Returns a short report. Raises RuntimeError and leaves the old data untouched on failure."""
    todo = pending()
    if not todo:
        return _tr('Nothing to transfer.')
    if mode not in ("move", "copy"):
        raise ValueError(_tr('mode must be move or copy'))
    done = []
    try:
        for old, new in todo:
            if prog:
                prog((_tr("Moving {}…") if mode == "move" else _tr("Copying {}…")).format(old.name))
            new.parent.mkdir(parents=True, exist_ok=True)
            if new.exists():
                new.rmdir()  # only an empty folder can be here (pending() checked)
            if mode == "move":
                try:
                    old.rename(new)
                except OSError:  # another drive: copy, verify, then delete the old one
                    shutil.copytree(old, new, symlinks=True)
                    shutil.rmtree(old)
            else:
                shutil.copytree(old, new, symlinks=True)
            done.append((old, new))
    except Exception as e:  # noqa: BLE001
        if mode == "copy":  # undo partial copies; the originals were never touched
            for _o, n in done + [(None, new)]:
                if n.exists():
                    shutil.rmtree(n, ignore_errors=True)
        raise RuntimeError(_tr('Transfer failed: {}').format(e)) from e
    changed = 0
    for new_root in {n for _o, n in done}:
        changed += _rewrite_paths(new_root, done)
    return _tr("Moved {} folder(s); updated {} settings file(s).") .format(len(done), changed) if mode == "move" else \
        _tr("Copied {} folder(s); updated {} settings file(s).").format(len(done), changed)


def legacy_exists():
    return any(old.exists() and old.resolve() != new.resolve() for old, new in paths.LEGACY)


def merge_legacy():
    """Copy old MineBox data into the current folders without ever overwriting anything that exists.
    For people who chose 'Start fresh' and changed their mind. The old folders are left as they are."""
    added, copied_roots = 0, []
    for old, new in paths.LEGACY:
        if not old.exists() or old.resolve() == new.resolve():
            continue
        new.mkdir(parents=True, exist_ok=True)
        for src in old.iterdir():
            if src.name in ("meta.json", "backups", "igorsbox.log", "minebox.log"):
                continue
            if src.is_dir():  # e.g. instances/, servers/: merge one level down so nothing existing is replaced
                (new / src.name).mkdir(exist_ok=True)
                for child in src.iterdir():
                    dst = new / src.name / child.name
                    if dst.exists():
                        continue
                    shutil.copytree(child, dst, symlinks=True) if child.is_dir() else shutil.copy2(child, dst)
                    added += 1
                    copied_roots.append(dst)
            else:
                dst = new / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)
                    added += 1
                    copied_roots.append(dst)
    reps = list(paths.LEGACY)
    for r in copied_roots:
        if r.is_dir():
            _rewrite_paths(r, reps)
        elif r.name in REWRITE_NAMES:
            _rewrite_paths(r.parent, reps)  # top-level settings.json / accounts.json
    return added
