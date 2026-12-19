"""Newer versions of installed mods: Modrinth by file hash, CurseForge by fingerprint for the files Modrinth does not know (no Qt).

CurseForge needs the user's own key and its terms forbid keeping answers, so nothing it says is written to disk. The fingerprints are our own sums."""
import json
import tempfile
from array import array
from dataclasses import dataclass
from pathlib import Path

from .i18n import _tr
from . import curseforge, modfiles, paths
from .core import S, download

GAPS = b"\t\n\r "  # CurseForge leaves these bytes out of its sum


@dataclass
class Update:
    site: str  # modrinth | curseforge
    version: str
    filename: str
    url: str = ""  # empty: the author only allows downloading on the page
    sha1: str = None
    page: str = ""


def murmur2(data, seed=1):
    """32-bit MurmurHash2, the sum CurseForge identifies files with."""
    m, mask = 0x5BD1E995, 0xFFFFFFFF
    n = len(data)
    h = (seed ^ n) & mask
    words = array("I", data[:n & ~3])
    if words.itemsize != 4:
        raise RuntimeError("unexpected integer size")
    if memoryview(array("H", [1])).tobytes()[0] != 1:
        words.byteswap()
    for k in words:
        k = k * m & mask
        h = (h * m ^ (k ^ k >> 24) * m) & mask
    tail = data[n & ~3:]
    if tail:
        h = (h ^ int.from_bytes(tail, "little")) * m & mask
    h = (h ^ h >> 13) * m & mask
    return h ^ h >> 15


def fingerprint(path):
    return murmur2(Path(path).read_bytes().translate(None, GAPS))


def fingerprints(files, prog=None):
    """{sum: ModFile}. Sums are kept by size and date, because reading every jar again is slow."""
    store, out = paths.CACHE / "fingerprints.json", {}
    try:
        old = json.loads(store.read_text())
    except (OSError, ValueError):
        old = {}
    new = {}
    for mf in files:
        if prog:
            prog.check()
        st = Path(mf.path).stat()
        key = f"{mf.path}|{st.st_size}|{st.st_mtime_ns}"
        fp = old.get(key)
        fp = fp if isinstance(fp, int) else fingerprint(mf.path)
        new[key] = fp
        out[fp] = mf
    if new.keys() - old.keys():
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(dict(list({**old, **new}.items())[-5000:])))
    return out


def _known(hashes):
    """The hashes Modrinth has a file for."""
    from .modrinth import API
    r = S.post(f"{API}/version_files", json={"hashes": list(hashes), "algorithm": "sha1"}, timeout=30)
    r.raise_for_status()
    return set(r.json())


def from_curseforge(key, files, mc, loader):
    """({path: Update}, {paths CurseForge knows})."""
    prints = fingerprints(files)
    if not prints:
        return {}, set()
    found = curseforge.send(key, f"fingerprints/{curseforge.GAME}", {"fingerprints": list(prints)})["data"].get("exactMatches") or []
    have = {}
    for m in found:
        f = m.get("file") or {}
        mf = prints.get(f.get("fileFingerprint"))
        if mf:
            have[mf.path] = f
    if not have:
        return {}, set()
    mods = {m["id"]: m for m in curseforge.send(key, "mods", {"modIds": sorted({f["modId"] for f in have.values()})})["data"]}
    want = {}
    for path, cur in have.items():
        best = _newest((mods.get(cur["modId"]) or {}).get("latestFilesIndexes") or [], mc, loader, cur.get("releaseType") or 1)
        if best and best != cur["id"]:
            want[path] = best
    if not want:
        return {}, set(have)
    files = {f["id"]: f for f in curseforge.send(key, "mods/files", {"fileIds": sorted(set(want.values()))})["data"]}
    out = {}
    for path, fid in want.items():
        f, cur = files.get(fid), have[path]
        if not f or curseforge.when(f) <= curseforge.when(cur) or not f.get("isAvailable", True):
            continue
        base = curseforge.page(mods[cur["modId"]]).rstrip("/")
        out[path] = Update("curseforge", f.get("displayName") or f["fileName"], curseforge.safe_name(f["fileName"]), f.get("downloadUrl") or "",
                           curseforge.sha1_of(f), f"{base}/files/{fid}" if base else "https://www.curseforge.com/minecraft")
    return out, set(have)


def _newest(index, mc, loader, stability):
    """File id of the newest file for this game and loader that is at least as stable as the installed one (1 release, 2 beta, 3 alpha)."""
    for t in curseforge.loader_types(loader, mc, "mod"):
        fit = [x for x in index if x.get("gameVersion") == mc and (t is None or x.get("modLoader") in (t, None, 0)) and (x.get("releaseType") or 1) <= stability]
        if fit:
            return max(x["fileId"] for x in fit)
    return None


def check(files, mc, loader, key=""):
    """Returns {"updates": {path: Update}, "unknown": [names nobody knows], "note": text}. A CurseForge problem never hides the Modrinth answer."""
    files = [f for f in files if f.enabled and Path(f.path).is_file()]
    if not files:
        return {"updates": {}, "unknown": [], "note": ""}
    updates = {p: Update("modrinth", v.get("version_number", "?"), curseforge.safe_name(f["filename"]), f["url"], f.get("hashes", {}).get("sha1"),
                         f"https://modrinth.com/project/{v.get('project_id', '')}") for p, (v, f) in modfiles.check_updates(files, mc, loader).items()}
    known = _known({modfiles.sha1_file(f.path) for f in files})
    rest, note = [f for f in files if f.path not in updates and modfiles.sha1_file(f.path) not in known], ""
    if rest and not key:
        note = _tr("{} mod(s) are not on Modrinth. With a CurseForge key in Settings, they are checked there too.").format(len(rest))
    elif rest:
        try:
            more, cf = from_curseforge(key, rest, mc, loader)
            updates.update(more)
            rest = [f for f in rest if f.path not in cf]
        except Exception as e:  # noqa: BLE001
            note = _tr("CurseForge could not be checked: {}").format(e)
    return {"updates": updates, "unknown": [f.name for f in rest], "note": note}


def apply(mf, up, key=""):
    """Replace one mod file. The old one only goes away after the new one arrived whole."""
    p = Path(mf.path)
    if not up.url:
        raise RuntimeError(_tr("This one can only be downloaded on its page."))
    dst = p.with_name(up.filename)
    if dst != p and dst.exists():
        raise FileExistsError(_tr("“{}” is already in the folder.").format(dst.name))
    with tempfile.TemporaryDirectory(dir=p.parent.parent, prefix=".mod-update-") as td:
        new = Path(td) / "new"
        if up.site == "curseforge":
            curseforge.fetch(key, up.url, new, up.sha1)
        else:
            download(up.url, new, up.sha1)
        new.replace(dst)
    if dst != p:
        p.unlink(missing_ok=True)
    mf.path = dst
    return dst
