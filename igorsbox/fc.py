"""FC (Fusion Compatibility) 0.1: Fabric mods with Fusion. No Qt.

A Fabric server of Minecraft 26.4.1 runs hidden in this computer (127.0.0.1 only) with the mods, and Fusion
joins it. The mods run in Java on the server; Fusion draws what the server sends. FC 0.1 runs mods that only
the server needs (commands, recipes, game rules, things made of vanilla blocks and items). Mods that bring new
blocks, items or screens need the client too: that is FC 0.2 and later.

Folders: DATA/fusion/fc/server (the server and its world) and DATA/fusion/fc/mods (the person's mods)."""
import json
import random
import shutil
import zipfile

from .i18n import _tr
from . import fusion, java as javamod, servers, sources
from .core import S, download, get_json

VERSION = "0.1.0"
MC = fusion.MC
API = "fabric-api"  # Modrinth project; every mod of FC needs it


def home():
    return fusion.home() / "fc"


def server_dir():
    return home() / "server"


def mods_dir():
    return home() / "mods"


def eula_ok():
    try:
        return any(line.strip().lower() == "eula=true" for line in (server_dir() / "eula.txt").read_text().splitlines())
    except OSError:
        return False


def accept_eula():
    """Only after the person agreed to the Minecraft EULA."""
    server_dir().mkdir(parents=True, exist_ok=True)
    (server_dir() / "eula.txt").write_text(f"# You agreed to the Minecraft EULA ({servers.EULA_URL}) in Igor's Box\neula=true\n")


def read_mod(jar):
    """(id, name, environment, has client code) of a Fabric mod, or None when it is not one."""
    try:
        with zipfile.ZipFile(jar) as z:
            data = json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    points = data.get("entrypoints") or {}
    return data.get("id", jar.stem), data.get("name") or data.get("id", jar.stem), data.get("environment", "*"), bool(points.get("client"))


def mods():
    """[(file, id, name, note, used)] of the person's mods. note = "" (runs), or why it may not work with FC 0.1."""
    out = []
    d = mods_dir()
    if not d.is_dir():
        return out
    for jar in sorted(d.glob("*.jar")):
        info = read_mod(jar)
        if info is None:
            out.append((jar, jar.stem, jar.name, _tr("Not a Fabric mod: it is left out."), False))
            continue
        mid, name, env, client = info
        used = env != "client" and mid != API
        if env == "client":
            note = _tr("Only for the client (Java): Fusion does not run it. It is left out.")
        elif mid == API:
            note = _tr("Igor's Box already brings Fabric API.")
        elif client:
            note = _tr("Has parts for the client (Java), which Fusion does not run yet. What the server does still works.")
        else:
            note = ""
        out.append((jar, mid, name, note, used))
    return out


def loader():
    """The newest stable Fabric Loader for 26.4.1."""
    meta = sources.META["fabric"]
    for v in get_json(f"{meta}/versions/loader/{MC}", ttl=3600):
        if v["loader"].get("stable", True):
            return v["loader"]["version"]
    raise RuntimeError(_tr("Fabric has no loader for Minecraft {} yet.").format(MC))


def _fabric_api(prog):
    """The newest Fabric API for 26.4.1 in the server's mods, from Modrinth (sha1 checked)."""
    r = S.get(f"https://api.modrinth.com/v2/project/{API}/version", params={"game_versions": json.dumps([MC]), "loaders": json.dumps(["fabric"])}, timeout=20)
    r.raise_for_status()
    vers = r.json()
    if not vers:
        raise RuntimeError(_tr("Fabric API has no version for Minecraft {} yet.").format(MC))
    f = next((x for x in vers[0]["files"] if x.get("primary")), vers[0]["files"][0])
    dest = server_dir() / "mods" / f["filename"]
    if not dest.exists():
        for old in (server_dir() / "mods").glob("fabric-api-*.jar"):
            old.unlink()
        prog.status(_tr("Downloading Fabric API…"))
        download(f["url"], dest, f["hashes"].get("sha1"), f.get("size"), prog)


def install(settings, prog):
    """The Fabric server, Fabric API and the person's mods in place. -> java"""
    d = server_dir()
    (d / "mods").mkdir(parents=True, exist_ok=True)
    mods_dir().mkdir(parents=True, exist_ok=True)
    java = javamod.ensure_java(settings["java_path"], 25, prog, auto=bool(settings["auto_java"]))
    launcher = d / "fabric-server-launch.jar"
    stamp = d / "fc-loader.txt"
    lv = loader()
    if not launcher.exists() or (stamp.read_text().strip() if stamp.exists() else "") != lv:
        meta = sources.META["fabric"]
        inst = next(i["version"] for i in get_json(f"{meta}/versions/installer", ttl=3600) if i.get("stable", True))
        prog.status(_tr("Downloading Fabric server {}…").format(MC))
        download(f"{meta}/versions/loader/{MC}/{lv}/{inst}/server/jar", launcher, prog=prog)
        stamp.write_text(lv + "\n")
    _fabric_api(prog)
    # the person's mods: copied in again each time, so removing one from the FC folder removes it from the server
    for old in (d / "mods").glob("*.jar"):
        if not old.name.startswith("fabric-api-"):
            old.unlink()
    for jar, _mid, _name, _note, used in mods():
        if used:
            shutil.copy2(jar, d / "mods" / jar.name)
    return java


def pick_port():
    for _ in range(50):
        p = random.randint(30000, 60000)
        if servers.port_free(p):
            return p
    raise RuntimeError(_tr("No free port for the FC server."))


def setup(port):
    """server.properties: only this computer can join, and Fusion joins as the person (offline mode, 127.0.0.1)."""
    props = server_dir() / "server.properties"
    if not props.exists():
        servers.write_props(props, {**servers.DEFAULT_PROPS, "motd": "FC"})
    servers.write_props(props, {"server-ip": "127.0.0.1", "server-port": port, "online-mode": "false", "enforce-secure-profile": "false",
                                "white-list": "false", "enable-rcon": "false", "enable-query": "false"})


def server_command(java, max_mem=3072):
    return [java, f"-Xms{min(1024, max_mem)}M", f"-Xmx{max_mem}M", "-jar", "fabric-server-launch.jar", "nogui"]


def is_ready(line):
    """The server line that says it accepts players."""
    return "]: Done (" in line or line.startswith("Done (")
