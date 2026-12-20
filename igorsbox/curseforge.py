"""CurseForge search and downloads (no Qt). Needs the user's own API key: the terms of the API forbid sharing one, and also caching answers.

Authors can forbid downloads outside CurseForge. Those files come without an address; Igor's Box respects that and only points to the page."""
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from .i18n import _tr
from . import sources
from .core import S, download

API = "https://api.curseforge.com/v1"
GAME = 432
CLASS = {"mod": 6, "resourcepack": 12, "shader": 6552}
PLUGINS = 5  # Bukkit plugins
LOADER = {"forge": 1, "fabric": 4, "legacy-fabric": 4, "quilt": 5, "neoforge": 6}
FOLDER = {"mod": "mods", "resourcepack": "resourcepacks", "shader": "shaderpacks"}
REQUIRED = 3
PAGE = 30


class KeyProblem(Exception):
    """No key, or CurseForge refuses it."""


class SearchClosed(KeyProblem):
    """The key is good, but CurseForge's search server refuses it (seen for a while with a new key)."""


def ask(key, path, **params):
    return _call(S.get, key, path, params=params)


def send(key, path, body):
    """Questions with a list inside (POST). They change nothing on CurseForge."""
    return _call(S.post, key, path, json=body)


def _call(method, key, path, **what):
    if not key:
        raise KeyProblem(_tr("CurseForge needs an API key. Put yours in Settings."))
    try:
        # no redirects: the key must never travel to another address
        r = method(f"{API}/{path}", headers={"x-api-key": key, "Accept": "application/json"}, timeout=20, allow_redirects=False, **what)
    except (UnicodeError, requests.exceptions.InvalidHeader):
        raise KeyProblem(_tr("CurseForge refused the key. Check it in Settings.")) from None
    if r.status_code in (401, 403):
        raise KeyProblem(_tr("CurseForge refused the key. Check it in Settings."))
    r.raise_for_status()
    return r.json()


def loader_types(loader, mc, ptype):
    """modLoaderType values to ask for, best first; [None] = do not filter."""
    if ptype != "mod" or loader not in LOADER:
        return [None]
    return [LOADER[x] for x in sources.mod_loaders(loader, mc)]


def _filter(mc, t):
    return {"gameVersion": mc, **({"modLoaderType": t} if t else {})}


def page(m):
    url = (m.get("links") or {}).get("websiteUrl") or ""
    return url if url.startswith("https://") else ""


def safe_name(name):
    """Only the name: a file can never be written outside its folder."""
    name = Path(str(name).replace("\\", "/")).name
    if not name or name in (".", ".."):
        raise RuntimeError(_tr("CurseForge gave an unsafe download address."))
    return name


def sha1_of(f):
    return next((h["value"] for h in f.get("hashes") or [] if h.get("algo") == 1), None)


def _hit(m):
    return {"project_id": m["id"], "title": m["name"], "author": ", ".join(a["name"] for a in m.get("authors") or []) or "?",
            "downloads": int(m.get("downloadCount") or 0), "description": m.get("summary") or "", "url": page(m),
            "blocked": m.get("allowModDistribution") is False}


def _class(loader, ptype):
    return PLUGINS if ptype == "mod" and loader == "paper" else CLASS[ptype]


def search(key, query, mc, loader, ptype):
    cls = _class(loader, ptype)
    if query.isascii() and query.isdigit():  # the Project ID shown on the mod's page
        try:
            m = ask(key, f"mods/{query}")["data"]
        except requests.HTTPError:
            return []
        return [_hit(m)] if m.get("gameId") == GAME and m.get("classId", cls) == cls else []
    try:
        return _search(key, query, mc, loader, ptype)
    except KeyProblem:
        if not key:
            raise
        ask(key, f"games/{GAME}")  # raises the same when the key really is bad
        raise SearchClosed(_tr("Your key is right, but CurseForge's search does not accept it yet. Try again later.")) from None


def _search(key, query, mc, loader, ptype):
    cls = _class(loader, ptype)
    found, seen = [], set()
    lists = [ask(key, "mods/search", gameId=GAME, classId=cls, searchFilter=query, sortField=2 if query else 6, sortOrder="desc", pageSize=PAGE,
                 **_filter(mc, t))["data"] for t in loader_types(loader, mc, ptype)]
    for i in range(max(map(len, lists))):  # one from each list at a time keeps CurseForge's order
        for li in lists:
            if i < len(li) and li[i]["id"] not in seen:
                seen.add(li[i]["id"])
                found.append(_hit(li[i]))
    return found


def when(f):
    try:
        return datetime.fromisoformat(str(f.get("fileDate", "")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def pick_file(key, pid, mc, loader, ptype):
    """The newest file that fits; releases before betas before alphas. None when there is none."""
    for t in loader_types(loader, mc, ptype):
        fs = [f for f in ask(key, f"mods/{int(pid)}/files", pageSize=50, **_filter(mc, t))["data"]
              if f.get("isAvailable", True) and not f.get("isServerPack") and mc in f.get("gameVersions", [mc])]
        if fs:
            return min(fs, key=lambda f: (f.get("releaseType") or 3, -when(f)))
    return None


def _ours(url):
    u = urlparse(url)
    host = u.hostname or ""
    return u.scheme == "https" and any(host == d or host.endswith("." + d) for d in ("forgecdn.net", "curseforge.com"))


def fetch(key, url, dest, sha1):
    """Download with the key, which only goes to CurseForge's own addresses."""
    for _ in range(5):
        if not _ours(url):
            break
        with S.get(url, headers={"x-api-key": key}, stream=True, timeout=30, allow_redirects=False) as r:
            if r.status_code in (401, 403):
                raise KeyProblem(_tr("CurseForge refused the download. Check your key in Settings."))
            if not r.is_redirect:
                break
            url = urljoin(url, r.headers["location"])
    if not url.startswith("https://"):
        raise RuntimeError(_tr("CurseForge gave an unsafe download address."))
    return download(url, dest, sha1, headers={"x-api-key": key} if _ours(url) else None)


def install(key, pid, mc, loader, ptype, game_dir, folder=None):
    """Install a project and what it requires. Returns {"files": [names], "manual": [(title, page)], "problems": [text]}.
    manual: the author only allows downloading on the site."""
    out, seen = {"files": [], "manual": [], "problems": []}, set()
    where = Path(game_dir) / (folder or FOLDER[ptype])

    def one(pid, top):
        if pid in seen:
            return
        seen.add(pid)
        info = _hit(ask(key, f"mods/{int(pid)}")["data"])
        f = pick_file(key, pid, mc, loader, ptype)
        if not f:
            if top:
                raise RuntimeError(_tr('No compatible version for Minecraft {}.').format(mc))
            return out["problems"].append(_tr("{}: no version for Minecraft {}").format(info["title"], mc))
        if not f.get("downloadUrl"):
            base = info["url"].rstrip("/")
            out["manual"].append((info["title"], f"{base}/files/{f['id']}" if base else "https://www.curseforge.com/minecraft"))
        else:
            name = safe_name(f["fileName"])
            fetch(key, f["downloadUrl"], where / name, sha1_of(f))
            out["files"].append(name)
            if ptype == "mod":
                from . import feats
                feats.mark("mod")
        for d in (f.get("dependencies") or []) if ptype == "mod" else ():
            if d.get("relationType") == REQUIRED:
                try:
                    one(d["modId"], False)
                except KeyProblem:
                    raise
                except Exception as e:  # noqa: BLE001  (the mod itself is fine; say what is missing)
                    out["problems"].append(_tr("A required mod could not be downloaded: {}").format(e))

    one(pid, True)
    return out
