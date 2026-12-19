"""A fake CurseForge (answers shaped like docs.curseforge.com) put in place of the network session."""
import hashlib
import requests
from urllib.parse import urlparse
KEY, NEW, LOG = "good-key", "new-key", []


def f(fid, mod, name, vers, rel=1, date="2024-01-01T00:00:00Z", url=True, deps=(), **k):
    return {"id": fid, "modId": mod, "fileName": name, "gameVersions": vers, "releaseType": rel, "fileDate": date, "isAvailable": True,
            "downloadUrl": (url if isinstance(url, str) else f"https://edge.forgecdn.net/files/{fid}/{name}") if url else None,
            "hashes": [{"value": hashlib.md5(b"x").hexdigest(), "algo": 2}, {"value": hashlib.sha1(b"data " + str(fid).encode()).hexdigest(), "algo": 1}],
            "dependencies": [{"modId": m, "relationType": r} for m, r in deps], **k}


def mod(i, name, n=10, **k):
    return {"id": i, "gameId": 432, "classId": 6, "name": name, "summary": f"{name} <b>sum</b>", "downloadCount": n, "authors": [{"name": "Ann"}], "links": {"websiteUrl": f"https://www.curseforge.com/minecraft/mc-mods/m{i}"}, "allowModDistribution": True, **k}


MODS = {1: mod(1, "Big"), 2: mod(2, "Lib"), 3: mod(3, "Closed", allowModDistribution=False), 4: mod(4, "NeoOnly"), 5: mod(5, "Gone"), 6: mod(6, "Bad"), 7: mod(7, "Redirect")}
V = "1.20.1"
FILES = {1: {1: [f(10, 1, "big-old.jar", [V, "Forge"]), f(11, 1, "big-new.jar", [V, "Forge"], date="2024-03-01T00:00:00Z", deps=[(2, 3), (3, 3), (5, 3), (4, 2), (1, 3)]),
                 f(12, 1, "big-beta.jar", [V], rel=2, date="2025-01-01T00:00:00Z"), f(13, 1, "server.zip", [V], date="2025-01-01T00:00:00Z", isServerPack=True)]},
         2: {1: [f(20, 2, "lib.jar", [V])]}, 3: {1: [f(30, 3, "closed.jar", [V], url=False)]}, 4: {6: [f(40, 4, "neo.jar", [V])], 1: [f(41, 4, "forge.jar", [V])]},
         5: {}, 6: {1: [f(60, 6, "../../evil.jar", [V])]}, 7: {1: [f(70, 7, "r.jar", [V], url="https://www.curseforge.com/api/r")]}}


class R:
    def __init__(self, code=200, js=None, body=b"", loc=None):
        self.status_code, self.js, self.body, self.headers, self.is_redirect = code, js, body, {"location": loc} if loc else {}, bool(loc)

    def json(self): return self.js
    def raise_for_status(self):
        if self.status_code >= 400: raise requests.HTTPError(self.status_code)
    def iter_content(self, _n): yield self.body
    def __enter__(self): return self
    def __exit__(self, *a): pass


def get(url, params=None, headers=None, **k):
    u, p, key = urlparse(url), params or {}, (headers or {}).get("x-api-key")
    LOG.append((u.hostname, u.path, dict(p), key))
    if u.hostname == "cdn.elsewhere.net":
        return R(body=b"data 70")
    if key not in (KEY, NEW) or (key == NEW and u.path.endswith("/search")):
        return R(403)
    if u.path == "/api/r":
        return R(302, loc="https://cdn.elsewhere.net/r.jar")
    if u.hostname == "edge.forgecdn.net":
        return R(body=b"data " + u.path.split("/")[2].encode())
    parts = u.path.split("/")[2:]
    if parts[0] == "games":
        return R(js={"data": {"id": 432}})
    if parts == ["mods", "search"]:
        ids = {1: [1, 3, 4], 6: [4], 4: [2], None: [1]}.get(p.get("modLoaderType"), [])
        return R(js={"data": [MODS[i] for i in ids if p["searchFilter"].lower() in MODS[i]["name"].lower()]})
    if len(parts) == 3:
        return R(js={"data": FILES[int(parts[1])].get(p.get("modLoaderType"), [])})
    return R(js={"data": MODS[int(parts[1])]}) if int(parts[1]) in MODS else R(404)


# --- questions with a list inside (2.8.0): update checks
PRINTS, INDEX, BYID = {}, {}, {}  # fingerprint -> file; mod id -> latestFilesIndexes; file id -> file


def post(url, json=None, headers=None, **k):
    u, key = urlparse(url), (headers or {}).get("x-api-key")
    LOG.append((u.hostname, u.path, dict(json or {}), key))
    if key != KEY:
        return R(403)
    if u.path == "/v1/fingerprints/432":
        return R(js={"data": {"exactMatches": [{"id": PRINTS[p]["modId"], "file": PRINTS[p]} for p in json["fingerprints"] if p in PRINTS]}})
    if u.path == "/v1/mods":
        return R(js={"data": [{**MODS[i], "latestFilesIndexes": INDEX.get(i, [])} for i in json["modIds"]]})
    if u.path == "/v1/mods/files":
        return R(js={"data": [BYID[i] for i in json["fileIds"] if i in BYID]})
    return R(404)
