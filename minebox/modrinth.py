import json

from .i18n import _tr
from . import paths
from .core import get_json, download

API = "https://api.modrinth.com/v2"
TAGS = {"fabric": ["fabric"], "quilt": ["quilt", "fabric"], "forge": ["forge"], "neoforge": ["neoforge"],
        "paper": ["paper", "spigot", "bukkit"]}
FOLDER = {"mod": "mods", "resourcepack": "resourcepacks", "shader": "shaderpacks"}


def search(query, mc, loader, ptype, offset=0):
    facets = [[f"project_type:{ptype}"], [f"versions:{mc}"]]
    if ptype == "mod" and loader in TAGS:
        facets.append([f"categories:{t}" for t in TAGS[loader]])
    params = {"query": query, "facets": json.dumps(facets), "limit": 30, "offset": offset,
              "index": "relevance" if query else "downloads"}
    return get_json(f"{API}/search", params=params)["hits"]


def install_project(pid, mc, loader, ptype, game_dir, seen=None, out=None, top=True, folder=None):
    seen = set() if seen is None else seen
    out = [] if out is None else out
    if pid in seen:
        return out
    seen.add(pid)
    params = {"game_versions": json.dumps([mc])}
    if ptype == "mod":
        params["loaders"] = json.dumps(TAGS.get(loader, [loader]))
    versions = get_json(f"{API}/project/{pid}/version", params=params)
    if not versions:
        if top:
            raise RuntimeError(_tr('No compatible version for Minecraft {}.').format(mc))
        return out
    v = versions[0]
    f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
    download(f["url"], game_dir / (folder or FOLDER[ptype]) / f["filename"], f.get("hashes", {}).get("sha1"))
    out.append(f["filename"])
    if ptype == "mod":
        for d in v.get("dependencies", []):
            if d.get("dependency_type") == "required" and d.get("project_id"):
                try:
                    install_project(d["project_id"], mc, loader, ptype, game_dir, seen, out, top=False, folder=folder)
                except Exception:  # noqa: BLE001
                    pass
    return out
