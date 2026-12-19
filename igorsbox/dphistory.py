"""History of a datapack: saved versions, what changed between them, and the way back (no Qt).

Versions are made by hand, or by themselves when the person turns that on. Everything lives outside the datapack, in
<data>/datapack-history/<name>-<sum of its path>/: objects/ (file contents, each stored once) and versions/<id>.json."""
import difflib
import hashlib
import json
import os
import re
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from .i18n import _tr
from . import paths

KEEP_AUTO = 100  # automatic versions; the ones made by hand are never removed by themselves
TEXT = {".json", ".mcfunction", ".mcmeta", ".txt", ".md", ".snbt"}


@dataclass
class Version:
    id: str
    time: float
    kind: str  # manual | auto | before
    note: str
    files: dict  # relative path -> sha256


def folder(root):
    root = Path(root).resolve()
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", root.name)[:40] or "pack"
    return paths.DATA / "datapack-history" / f"{name}-{hashlib.sha1(str(root).encode()).hexdigest()[:12]}"


def pack_files(root):
    """Relative names of the datapack's files. Links are not followed: they may point outside it."""
    root, out = Path(root), []
    for r, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".git") and not (Path(r) / d).is_symlink())
        out += [(Path(r) / f).relative_to(root).as_posix() for f in sorted(files) if not f.startswith(".git") and (Path(r) / f).is_file() and not (Path(r) / f).is_symlink()]
    return sorted(out)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _obj(root, h):
    return folder(root) / "objects" / h[:2] / h


def versions(root):
    """Newest first. A damaged file is skipped."""
    out = []
    for f in (folder(root) / "versions").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out.append(Version(f.stem, float(d["time"]), d["kind"], d.get("note", ""), dict(d["files"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda v: (v.time, v.id), reverse=True)


def current(root):
    """{file: sha256} of what is on disk now."""
    return {n: hashlib.sha256((Path(root) / n).read_bytes()).hexdigest() for n in pack_files(root)}


def save(root, kind="manual", note=""):
    """Make a version. None when nothing changed since the last one (a note given by hand is then kept on that one)."""
    root, old, files = Path(root), versions(root), {}
    for n in pack_files(root):
        data = (root / n).read_bytes()
        h = hashlib.sha256(data).hexdigest()
        files[n] = h
        f = _obj(root, h)
        if not f.exists():
            _write(f, zlib.compress(data, 6))
    if old and old[0].files == files:
        if kind == "manual" and (note or old[0].kind != "manual"):
            _put(root, Version(old[0].id, old[0].time, "manual", note or old[0].note, files))
        return None
    now = time.time()
    vid, n = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), 1
    base = vid
    while (folder(root) / "versions" / f"{vid}.json").exists():
        n += 1
        vid = f"{base}-{n}"
    v = Version(vid, now, kind, note.strip(), files)
    _put(root, v)
    _write(folder(root) / "pack.json", json.dumps({"path": str(root.resolve())}).encode())
    extra = [x for x in versions(root) if x.kind == "auto"][KEEP_AUTO:]
    if extra:
        delete(root, [x.id for x in extra])
    return v


def _put(root, v):
    _write(folder(root) / "versions" / f"{v.id}.json",
           json.dumps({"time": v.time, "kind": v.kind, "note": v.note, "files": v.files}, ensure_ascii=False).encode())


def auto(root, minutes=0):
    """An automatic version, unless the last one is younger than `minutes`."""
    old = versions(root)
    if old and minutes and 0 <= time.time() - old[0].time < minutes * 60:
        return None
    return save(root, "auto")


def delete(root, ids):
    """Remove versions, and the contents that no other version uses."""
    for i in ids:
        (folder(root) / "versions" / f"{Path(i).name}.json").unlink(missing_ok=True)
    left = list((folder(root) / "versions").glob("*.json"))
    good = versions(root)
    if len(left) != len(good):  # a version could not be read: its contents may still matter
        return
    used = {h for v in good for h in v.files.values()}
    for f in (folder(root) / "objects").glob("*/*"):
        if f.name not in used:
            f.unlink(missing_ok=True)


def content(root, files, name):
    """Bytes of a file in a version; None when it is not there. files: a version's table, or None for what is on disk."""
    if files is None:
        f = Path(root) / name
        return f.read_bytes() if f.is_file() else None
    h = files.get(name)
    if h is None:
        return None
    data = zlib.decompress(_obj(root, h).read_bytes())
    if hashlib.sha256(data).hexdigest() != h:
        raise OSError(_tr("The saved copy of {} is damaged.").format(name))
    return data


def compare(old, new):
    """[(status, file)] with status added | removed | changed, going from old to new (tables of file -> sum)."""
    out = [("removed" if n not in new else "added" if n not in old else "changed", n) for n in old.keys() | new.keys() if old.get(n) != new.get(n)]
    return sorted(out, key=lambda t: t[1])


def diff(a, b, name):
    """Lines ("+", "-", " ", "@") between two contents (bytes or None); None when it is not text."""
    if Path(name).suffix.lower() not in TEXT and any(b"\0" in (x or b"")[:4096] for x in (a, b)):
        return None
    try:
        la, lb = ((x or b"").decode("utf-8").splitlines() for x in (a, b))
    except UnicodeDecodeError:
        return None
    out = []
    for ln in list(difflib.unified_diff(la, lb, n=3, lineterm=""))[2:]:
        out.append((ln[0], ln[1:] if ln[0] != "@" else ln.split("@@")[1].strip()))
    return out


def restore(root, version, names=None):
    """Put a version back (or only some of its files). What is on disk now becomes a version first. Returns that version (or None when it already was one)."""
    root = Path(root)
    now = current(root)
    todo = [(s, n) for s, n in compare(now, version.files) if names is None or n in names]
    new = {}
    for status, n in todo:
        if status != "removed":
            p = root / n
            if root.resolve() not in p.resolve().parents:
                raise ValueError(_tr("Unsafe path in backup: ") + n)
            new[n] = content(root, version.files, n)  # read everything before touching anything
    kept = save(root, "before", _tr("Before going back to {}").format(time.strftime("%d/%m/%Y %H:%M", time.localtime(version.time))))
    for status, n in todo:  # first what must leave: a file may give its name to a folder
        if status == "removed":
            p = root / n
            p.unlink()
            for d in p.relative_to(root).parents:
                if d.parts and not any((root / d).iterdir()):
                    (root / d).rmdir()
    for n, data in new.items():
        _write(root / n, data)
    return kept
