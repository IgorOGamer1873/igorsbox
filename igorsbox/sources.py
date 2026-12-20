"""Live version sources. Everything is fetched on demand, so new releases show up without updating Igor's Box."""
import functools
import re
import xml.etree.ElementTree as ET

from .i18n import _tr
from .core import get_json, S

MOJANG = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
PRISM = "https://meta.prismlauncher.org/v1"
FABRIC = "https://meta.fabricmc.net/v2"
QUILT = "https://meta.quiltmc.org/v3"
FORGE_META = "https://files.minecraftforge.net/net/minecraftforge/forge/maven-metadata.json"
FORGE_PROMOS = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"
NEO_API = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge"
NEO_XML = "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml"
# NeoForge's first version (Minecraft 1.20.1) lives under another name; its versions here keep the "1.20.1-" prefix
NEO_FIRST = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/forge"
LEGACY_FABRIC = "https://meta.legacyfabric.net/v2"
META = {"fabric": FABRIC, "quilt": QUILT, "legacy-fabric": LEGACY_FABRIC}  # loaders that share Fabric's kind of API
LOADERS = {"vanilla": "Vanilla", "fabric": "Fabric", "forge": "Forge", "neoforge": "NeoForge", "quilt": "Quilt", "legacy-fabric": "Legacy Fabric"}
TTL = 120
STATUS = {}  # per-source result of the last minecraft_versions() call


def minecraft_versions():
    """Mojang manifest merged with the Prism Launcher meta (which carries extra/old versions)."""
    out = {}
    STATUS.clear()
    try:
        for v in get_json(MOJANG, ttl=TTL)["versions"]:
            out[v["id"]] = {"id": v["id"], "type": v["type"], "time": v["releaseTime"],
                            "url": v["url"], "source": "mojang"}
        STATUS["Mojang"] = "ok"
    except Exception as e:  # noqa: BLE001
        STATUS["Mojang"] = str(e)
    try:
        for v in get_json(f"{PRISM}/net.minecraft/index.json", ttl=TTL)["versions"]:
            if v["version"] not in out:
                out[v["version"]] = {"id": v["version"], "type": v.get("type", "release"),
                                     "time": v.get("releaseTime", ""), "source": "prism",
                                     "url": f"{PRISM}/net.minecraft/{v['version']}.json"}
        STATUS["Prism"] = "ok"
    except Exception as e:  # noqa: BLE001
        STATUS["Prism"] = str(e)
    if not out:
        raise RuntimeError(_tr('Could not load Minecraft versions (check your internet connection).'))
    return sorted(out.values(), key=lambda v: v["time"], reverse=True)


def prism_to_mojang(pj):
    """Convert a Prism meta version file into a Mojang-style version json."""
    libs = list(pj.get("libraries", []))
    for r in pj.get("requires", []):
        if r.get("uid") in ("org.lwjgl", "org.lwjgl3"):
            ver = r.get("equals") or r.get("suggests")
            if ver:
                try:
                    libs += get_json(f"{PRISM}/{r['uid']}/{ver}.json", ttl=86400).get("libraries", [])
                except Exception:  # noqa: BLE001
                    pass
    jar = pj.get("mainJar", {}).get("downloads", {}).get("artifact")
    majors = pj.get("compatibleJavaMajors") or [8]
    return {"id": pj["version"], "type": pj.get("type", "release"), "mainClass": pj["mainClass"],
            "minecraftArguments": pj.get("minecraftArguments", ""), "assetIndex": pj["assetIndex"],
            "libraries": libs, "downloads": {"client": jar}, "javaVersion": {"majorVersion": min(majors)},
            "_source": "prism"}


def _game_set(base):
    return {g["version"] for g in get_json(f"{base}/versions/game", ttl=300)}


def forge_meta():
    try:
        return get_json(FORGE_META, ttl=300)
    except Exception:  # noqa: BLE001
        promos = get_json(FORGE_PROMOS, ttl=300)["promos"]
        out = {}
        for k, v in promos.items():
            mc = k.rsplit("-", 1)[0]
            out.setdefault(mc, [])
            if f"{mc}-{v}" not in out[mc]:
                out[mc].append(f"{mc}-{v}")
        return out


def neo_first(v):
    return v.startswith("1.20.1-")


def neo_installer(v):
    name = "forge" if neo_first(v) else "neoforge"
    return f"https://maven.neoforged.net/releases/net/neoforged/{name}/{v}/{name}-{v}-installer.jar"


def mod_loaders(loader, mc):
    """The loaders whose mods run on this one, its own first. NeoForge 1.20.1 still runs Forge mods."""
    if loader == "quilt":
        return ["quilt", "fabric"]
    if loader == "neoforge" and mc == "1.20.1":
        return ["neoforge", "forge"]
    return [loader]


def is_old(mc):
    """Releases before 1.14, where only Legacy Fabric exists."""
    m = re.match(r"1\.(\d+)", mc or "")
    return bool(m) and int(m.group(1)) < 14


def from_pack(deps):
    """(loader, version as Igor's Box keeps it) from the dependencies of a Modrinth pack."""
    mc = deps.get("minecraft", "")
    for key, ld in (("fabric-loader", "fabric"), ("quilt-loader", "quilt"), ("forge", "forge"), ("neoforge", "neoforge")):
        if key in deps:
            return from_names(ld, deps[key], mc)
    return "vanilla", ""


def from_names(ld, lv, mc):
    if ld == "fabric" and is_old(mc):
        ld = "legacy-fabric"
    if mc and not lv.startswith(mc + "-") and (ld == "forge" or (ld == "neoforge" and mc == "1.20.1")):
        lv = f"{mc}-{lv}"
    return ld, lv


def to_pack(ld, lv):
    """{dependency name: version} of a Modrinth pack for a loader."""
    key = {"fabric": "fabric-loader", "legacy-fabric": "fabric-loader", "quilt": "quilt-loader", "forge": "forge", "neoforge": "neoforge"}.get(ld)
    if not key:
        return {}
    return {key: lv.split("-", 1)[1] if (ld == "forge" and "-" in lv) or (ld == "neoforge" and neo_first(lv)) else lv}


def neo_mc(v):
    if neo_first(v):
        return "1.20.1"
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", v)
    if not m:
        return None
    a, b, c = map(int, m.groups())
    if a >= 26:  # year-based Minecraft versions (26.1, 26.1.1 ...)
        return f"{a}.{b}" if c == 0 else f"{a}.{b}.{c}"
    return f"1.{a}" if b == 0 else f"1.{a}.{b}"


def neo_versions():
    """Oldest first, as the server sends them."""
    try:
        first = [v for v in get_json(NEO_FIRST, ttl=300)["versions"] if neo_first(v)]
    except Exception:  # noqa: BLE001  (the other versions still work)
        first = []
    return first + _neo_versions()


def _neo_versions():
    try:
        return get_json(NEO_API, ttl=300)["versions"]
    except Exception:  # noqa: BLE001
        r = S.get(NEO_XML, timeout=20)
        r.raise_for_status()
        return [e.text for e in ET.fromstring(r.text).iter("version")]


def supported_mc(kind):
    """Set of Minecraft versions a loader supports (None = all)."""
    if kind in META:
        return _game_set(META[kind])
    if kind == "forge":  # up to 1.5.1 there is no installer; 1.5.2 ignores the instance folder and writes in the user's own .minecraft
        return {m.replace("_", "-") for m in forge_meta() if not re.match(r"1\.[1-5](\D|$)", m)}
    if kind == "neoforge":
        return {m for m in map(neo_mc, neo_versions()) if m}
    return None


def loader_versions(kind, mc):
    """Newest-first list of {id, label, stable}."""
    if kind in META:
        base = META[kind]
        res = []
        for e in get_json(f"{base}/versions/loader/{mc}", ttl=300):
            v = e["loader"]["version"]
            res.append({"id": v, "label": v,
                        "stable": e["loader"].get("stable", not re.search(r"alpha|beta|rc|pre", v))})
        if kind == "quilt":  # the list of Quilt comes out of order, with versions of 2024 before the newest
            from .modcheck import compare
            res.sort(key=functools.cmp_to_key(lambda a, b: compare(a["id"], b["id"]) or 0), reverse=True)
        return res
    if kind == "forge":
        full = forge_meta().get(mc.replace("-", "_"), [])
        return [{"id": f, "label": f.split("-", 1)[1] if "-" in f else f, "stable": True} for f in reversed(full)]
    if kind == "neoforge":
        vs = [v for v in neo_versions() if neo_mc(v) == mc]
        return [{"id": v, "label": v, "stable": not re.search(r"alpha|beta|snapshot", v)} for v in reversed(vs)]
    return []
