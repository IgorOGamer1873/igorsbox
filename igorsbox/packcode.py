"""An instance as a short text: Minecraft version, loader and which Modrinth files it uses (no Qt).

Only Modrinth goes in: the code carries the ids, and who receives it downloads the files from Modrinth itself. Nothing of the person travels: no worlds, settings or names of folders."""
import base64
import json
import re
import zlib
from pathlib import Path

from .i18n import _tr
from . import sources
from .core import S, download
from .instances import Instance

MARK = "IGOR1:"
CODE = re.compile(r"IGOR1:([A-Za-z0-9_-]+)")
FOLDERS = {"m": "mods", "r": "resourcepacks", "s": "shaderpacks"}
MAX_TEXT, MAX_DATA, MAX_FILES = 60_000, 400_000, 1500


class BadCode(ValueError):
    pass


def good_address(text):
    """host or host:port; "" for anything else."""
    t = str(text or "").strip()
    m = re.fullmatch(r"([A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)(?::(\d{1,5}))?", t)
    return t if m and (not m.group(2) or 0 < int(m.group(2)) < 65536) else ""


def pack(name, mc, loader, loader_version, files, join=""):
    """files: [(folder letter, version id, start of the sha1 or "")]"""
    d = {"n": name[:60], "m": mc, "l": loader, "v": loader_version, "f": ["".join((k, vid, "." + h if h else "")) for k, vid, h in files]}
    if good_address(join):
        d["j"] = good_address(join)
    raw = json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode()
    return MARK + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("=")


def unpack(text):
    """The code can come with other words around it. -> dict(name, mc, loader, loader_version, files, join)"""
    text = text or ""
    m = CODE.search(text)
    if not m:
        raise BadCode(_tr("This is not a code of Igor's Box. It starts with {}").format(MARK))
    b = m.group(1)
    if len(b) > MAX_TEXT:
        raise BadCode(_tr("This code is too big."))
    try:
        z = zlib.decompressobj()
        raw = z.decompress(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)), MAX_DATA)
        if not z.eof:
            raise ValueError("cut")
        d = json.loads(raw)
        name, mc, loader, lv = str(d["n"]).strip()[:60], d["m"], d["l"], d["v"]
        files = []
        for x in d["f"]:
            f = re.fullmatch(r"([mrs])([A-Za-z0-9]{6,12})(?:\.([0-9a-f]{8}))?", x)
            files.append((f.group(1), f.group(2), f.group(3) or ""))
        ok = re.fullmatch(r"[A-Za-z0-9][\w.+ -]{0,60}", mc) and loader in sources.LOADERS and re.fullmatch(r"[\w.+-]{0,60}", lv) and len(files) <= MAX_FILES and bool(lv) == (loader != "vanilla")
        if not ok:
            raise ValueError("fields")
    except Exception:  # noqa: BLE001
        raise BadCode(_tr("This code is incomplete or was changed. Copy all of it again.")) from None
    return {"name": re.sub(r"[\x00-\x1f]", " ", name) or _tr("From a friend"), "mc": mc, "loader": loader, "loader_version": lv, "files": files, "join": good_address(d.get("j", ""))}


def make(folder, name, mc, loader, loader_version, join="", kinds="mrs", for_friends=False, lookup=None):
    """Code of the files inside `folder`. Returns (code, [paths in it], [paths Modrinth does not know], [server-only mods left out])."""
    from .modpacks import known
    todo = [(k, p) for k in kinds for p in sorted((Path(folder) / FOLDERS[k]).glob("*")) if p.is_file() and not p.name.endswith(".disabled") and p.suffix in (".jar", ".zip")]
    if loader == "vanilla":
        todo = [x for x in todo if x[0] != "m"]
    found = (lookup or known)([p for _k, p in todo]) if todo else {}
    files, inside, missing, left = [], [], [], []
    for k, p in todo:
        if p not in found:
            missing.append(p)
            continue
        v, f, proj = found[p]
        if for_friends and proj.get("client_side") == "unsupported":
            left.append(p)
            continue
        first = next((x for x in v["files"] if x.get("primary")), v["files"][0])
        sha = f["hashes"]["sha1"]
        files.append((k, v["id"], "" if first["hashes"]["sha1"] == sha else sha[:8]))
        inside.append(p)
    return pack(name, mc, loader, loader_version, files, join), inside, missing, left


def resolve(data):
    """Asks Modrinth what the ids are. Returns ([(folder, file dict, title)], how many do not exist anymore)."""
    from .modrinth import API
    ids, vers, titles = sorted({vid for _k, vid, _h in data["files"]}), {}, {}
    for n in range(0, len(ids), 100):
        r = S.get(f"{API}/versions", params={"ids": json.dumps(ids[n:n + 100])}, timeout=30)
        r.raise_for_status()
        vers.update({v["id"]: v for v in r.json()})
    pids = sorted({v["project_id"] for v in vers.values()})
    for n in range(0, len(pids), 100):
        r = S.get(f"{API}/projects", params={"ids": json.dumps(pids[n:n + 100])}, timeout=30)
        r.raise_for_status()
        titles.update({p["id"]: p["title"] for p in r.json()})
    out, gone = [], 0
    for k, vid, h in data["files"]:
        v = vers.get(vid)
        fs = v["files"] if v else []
        f = next((x for x in fs if x["hashes"]["sha1"].startswith(h)), None) if h else next((x for x in fs if x.get("primary")), fs[0] if fs else None)
        if not f or not str(f.get("url", "")).startswith("https://"):
            gone += 1
            continue
        out.append((FOLDERS[k], f, titles.get(v["project_id"]) or f["filename"]))
    return out, gone


def build(data, found, prog, name=None):
    """Make the instance. If anything fails nothing is left behind."""
    inst = Instance.create(name or data["name"], data["mc"], data["loader"], data["loader_version"])
    try:
        for n, (folder, f, title) in enumerate(found):
            prog.status(_tr('Downloading {} ({}/{})').format(title, n + 1, len(found)), n / len(found))
            fn = Path(f["filename"].replace("\\", "/")).name
            if not fn or fn.startswith(".") or not f["hashes"].get("sha1"):
                raise RuntimeError(_tr("Modrinth answered something strange about {}.").format(title))
            download(f["url"], inst.game_dir / folder / fn, f["hashes"]["sha1"], prog=prog)
        inst.join_server = data["join"]
        inst.save()
    except BaseException:
        inst.delete()
        raise
    return inst
