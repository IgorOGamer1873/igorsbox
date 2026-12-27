"""FC (Fusion Compatibility) 0.2: Fabric mods with Fusion. No Qt.

A Fabric server of Minecraft 26.4.1 runs hidden in this computer (127.0.0.1 only) with the mods, and Fusion
joins it. The mods run in Java on the server; Fusion draws what the server sends. FC 0.1 runs mods that only
the server needs (commands, recipes, game rules, things made of vanilla blocks and items).
FC 0.2 adds blocks and items: FC Bridge (a server mod that comes with Igor's Box) puts them in Fusion's order and
writes fc-content.json; `make_content` turns that into Fusion content mods (a vanilla template per block, the
mod's own textures and models from its jar); Fusion takes Fabric's registry sync (FUSION_FC=1) and checks the ids.
Mods with their own screens, entities or drawing code still need the client part in Java: later versions.

Folders: DATA/fusion/fc/server (the server), DATA/fusion/fc/worlds (one folder per world, its settings in
igorsbox-fc.json) and DATA/fusion/fc/mods (the person's mods). The world made before worlds existed stays in
server/world and is listed like the others."""
import hashlib
import json
import math
import random
import re
import shutil
import time
import zipfile
from pathlib import Path

from .i18n import _tr
from . import fusion, java as javamod, servers, sources
from .core import S, download, get_json

VERSION = "0.5.0"
BRIDGE = Path(__file__).parent / "assets" / "fc" / "fcbridge-0.6.0.jar"
MC = fusion.MC
API = "fabric-api"  # Modrinth project; every mod of FC needs it
FUSION_NEEDED = "0.4.0"  # the first Fusion with mods' menus, mobs, sounds, particles and fluids (FC 0.5.0)


def fusion_ok():
    """Whether the Fusion installed can join an FC server."""
    def nums(v):
        try:
            return tuple(int(x) for x in v.split("-")[0].split("."))
        except ValueError:
            return ()
    return nums(fusion.installed()) >= nums(FUSION_NEEDED)


def home():
    return fusion.home() / "fc"


def server_dir():
    return home() / "server"


_inst = None  # the Fusion instance being played (fusioninst.FInst); None = the folders of 4.0 and 4.1


def select(inst):
    """FC works with this Fusion instance's mods, worlds and game folder from now on."""
    global _inst
    _inst = inst


def game_dir():
    """Fusion's game folder of the instance: where the mods' jars are staged."""
    return _inst.game_dir if _inst is not None else fusion.game()


def mods_dir():
    return _inst.fc_mods if _inst is not None else home() / "mods"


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


# "Optimize the FC server": mods that make the server lighter, never mixed with the person's mods (Modrinth project, mod id)
# Measured (hidden screen, a player flown over new land, 3 runs each): chunks reaching Fusion 3314 -> 5181, FPS 28.9 -> 26.3.
# C2ME (alpha) added nothing over these three, so it is not in the list.
BOOST = (("lithium", "lithium"), ("ferrite-core", "ferritecore"), ("scalablelux", "scalablelux"))


def boost_dir():
    """The performance mods, shared by every instance (DATA/fusion/fc/boost, with boost.json: project -> file)."""
    return home() / "boost"


def boost_jars(prog, have_ids=()):
    """The newest version of each performance mod for 26.4.1 (sha1 checked), downloaded once and checked again once a day.
    A mod the person already put in their own mods is left out. Without network, the ones already downloaded are used."""
    d = boost_dir()
    d.mkdir(parents=True, exist_ok=True)
    index = d / "boost.json"
    try:
        known = json.loads(index.read_text())
    except (OSError, ValueError):
        known = {}
    fresh = index.exists() and time.time() - index.stat().st_mtime < 86400
    out = []
    for slug, mid in BOOST:
        if mid in have_ids:
            continue
        name = known.get(slug)  # None = it had no version for this Minecraft when asked
        if not (fresh and slug in known and (name is None or (d / name).exists())):
            try:
                r = S.get(f"https://api.modrinth.com/v2/project/{slug}/version", params={"game_versions": json.dumps([MC]), "loaders": json.dumps(["fabric"])}, timeout=20)
                r.raise_for_status()
                vers = r.json()
                if vers:
                    f = next((x for x in vers[0]["files"] if x.get("primary")), vers[0]["files"][0])
                    name = Path(f["filename"]).name
                    if not (d / name).exists():
                        prog.status(_tr("Downloading {}…").format(vers[0].get("name") or slug))
                        download(f["url"], d / name, f["hashes"].get("sha1"), f.get("size"), prog)
                    if known.get(slug) and known[slug] != name:
                        (d / known[slug]).unlink(missing_ok=True)
                    known[slug] = name
                else:
                    name = known[slug] = None  # no version for this Minecraft: left out until the next check
            except Exception:  # noqa: BLE001  (no network: keep what is there)
                pass
        if name and (d / name).exists():
            out.append(d / name)
    index.write_text(json.dumps(known, indent=1))
    return out


def install(settings, prog, boost=False):
    """The Fabric server, Fabric API, the person's mods and, with boost, the performance mods in place. -> java"""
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
    shutil.copy2(BRIDGE, d / "mods" / BRIDGE.name)
    (d / "fc-content.json").unlink(missing_ok=True)
    have = set()
    for jar, mid, _name, _note, used in mods():
        if used:
            shutil.copy2(jar, d / "mods" / jar.name)
            have.add(mid)
    if boost:
        for jar in boost_jars(prog, have):
            shutil.copy2(jar, d / "mods" / jar.name)
    return java


def pick_port():
    for _ in range(50):
        p = random.randint(30000, 60000)
        if servers.port_free(p):
            return p
    raise RuntimeError(_tr("No free port for the FC server."))


def setup(port, world=None):
    """server.properties: only this computer can join, and Fusion joins as the person (offline mode, 127.0.0.1).
    With a world: its game mode, difficulty and, for a new one, how it is made (seed, type, structures)."""
    props = server_dir() / "server.properties"
    if not props.exists():
        servers.write_props(props, {**servers.DEFAULT_PROPS, "motd": "FC"})
    keys = {"server-ip": "127.0.0.1", "server-port": port, "online-mode": "false", "enforce-secure-profile": "false",
            "white-list": "false", "enable-rcon": "false", "enable-query": "false"}
    if world is not None:
        w = settings(world)
        keys.update({"level-name": world.name, "gamemode": w["gamemode"], "force-gamemode": "false", "difficulty": w["difficulty"],
                     "hardcore": str(bool(w["hardcore"])).lower(), "level-seed": w["seed"], "level-type": w["level_type"].replace(":", "\\:"),
                     "generate-structures": str(bool(w["structures"])).lower(),
                     # a flat world needs its layers ("{}" makes the server log "No key layers"): vanilla's classic flat
                     "generator-settings": FLAT if w["level_type"] == "minecraft:flat" else "{}"})
    servers.write_props(props, keys)


def server_command(java, max_mem=3072, world=None):
    cmd = [java, f"-Xms{min(1024, max_mem)}M", f"-Xmx{max_mem}M", "-jar", "fabric-server-launch.jar", "nogui"]
    if world is not None:
        cmd += ["--universe", str(world.parent), "--world", world.name]
    return cmd


def is_ready(line):
    """The server line that says it accepts players."""
    return "]: Done (" in line or line.startswith("Done (")


# ---------- worlds ----------

META = "igorsbox-fc.json"
MODES = ("survival", "creative", "adventure", "spectator")
DIFFICULTIES = ("peaceful", "easy", "normal", "hard")
TYPES = ("minecraft:normal", "minecraft:flat", "minecraft:large_biomes", "minecraft:amplified")
FLAT = json.dumps({"biome": "minecraft:plains", "layers": [{"block": "minecraft:bedrock", "height": 1}, {"block": "minecraft:dirt", "height": 2},
                                                         {"block": "minecraft:grass_block", "height": 1}]}, separators=(",", ":"))
_DEFAULTS = {"name": "", "gamemode": "survival", "difficulty": "normal", "cheats": False, "hardcore": False, "seed": "",
             "level_type": "minecraft:normal", "structures": True, "created": 0, "last_played": 0}


def worlds_dir():
    return _inst.fc_worlds if _inst is not None else home() / "worlds"


def old_world():
    """The world FC 0.1 and 0.2 made, before there was a list. Only the first instance has it."""
    if _inst is not None and not _inst.legacy:
        return None
    return server_dir() / "world"


def settings(world):
    """A world's settings, with the defaults for what is missing."""
    try:
        data = json.loads((Path(world) / META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    out = {**_DEFAULTS, **{k: v for k, v in data.items() if k in _DEFAULTS or k == "mode_changed"}}
    out["name"] = str(out["name"] or Path(world).name)[:64]
    if out["gamemode"] not in MODES:
        out["gamemode"] = "survival"
    if out["difficulty"] not in DIFFICULTIES:
        out["difficulty"] = "normal"
    if out["level_type"] not in TYPES:
        out["level_type"] = "minecraft:normal"
    return out


def save_settings(world, data):
    Path(world).mkdir(parents=True, exist_ok=True)
    (Path(world) / META).write_text(json.dumps({**settings(world), **data}, indent=1, ensure_ascii=False), encoding="utf-8")


def worlds():
    """[path] of the FC worlds, the last played first. The old world gets its settings file the first time
    (what the server used for it: survival, easy, commands off)."""
    found = []
    old = old_world()
    if old is not None and old.is_dir():
        if not (old / META).exists():
            level = old / "level.dat"
            save_settings(old, {"name": _tr("FC world"), "difficulty": "easy", "created": old.stat().st_mtime,
                                "last_played": level.stat().st_mtime if level.exists() else 0})
        found.append(old)
    if worlds_dir().is_dir():
        found += [p for p in worlds_dir().iterdir() if p.is_dir() and ((p / META).exists() or (p / "level.dat").exists())]
    return sorted(found, key=lambda p: (-float(settings(p)["last_played"] or 0), settings(p)["name"].lower()))


def create_world(name, **opts):
    """A new world's folder with its settings; the server makes the world the first time it is played."""
    name = " ".join(str(name).split())[:64]
    if not name:
        raise ValueError(_tr("Give the world a name."))
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")[:40] or "world"
    worlds_dir().mkdir(parents=True, exist_ok=True)
    folder, n = worlds_dir() / base, 2
    while folder.exists():
        folder, n = worlds_dir() / f"{base}-{n}", n + 1
    folder.mkdir()
    data = {k: v for k, v in opts.items() if k in _DEFAULTS}
    save_settings(folder, {**data, "name": name, "created": time.time(), "last_played": 0})
    return folder


def edit_world(world, **opts):
    """Name, game mode, difficulty and commands of a world. A new game mode is given to the player when they join."""
    old = settings(world)
    data = {k: v for k, v in opts.items() if k in ("name", "gamemode", "difficulty", "cheats")}
    if "name" in data:
        data["name"] = " ".join(str(data["name"]).split())[:64]
        if not data["name"]:
            raise ValueError(_tr("Give the world a name."))
    if data.get("gamemode", old["gamemode"]) != old["gamemode"]:
        data["mode_changed"] = True
    save_settings(world, data)


def delete_world(world):
    """Only a folder of the FC world list, after the person confirmed."""
    world = Path(world)
    if (old_world() is None or world != old_world()) and world.parent != worlds_dir():
        raise ValueError(_tr("This folder is not an FC world."))
    shutil.rmtree(world)


def played(world):
    save_settings(world, {"last_played": time.time()})


def on_join(world, name):
    """Server commands for a player who joined this world: operator or not (commands), and a new game mode."""
    w = settings(world)
    out = [f"op {name}" if w["cheats"] else f"deop {name}"]
    if w.get("mode_changed"):
        out.append(f"gamemode {w['gamemode']} {name}")
        data = json.loads((Path(world) / META).read_text(encoding="utf-8"))
        data.pop("mode_changed", None)
        (Path(world) / META).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


# ---------- FC 0.2: content mods for Fusion ----------

def content_dir():
    return home() / "content"


def _sha512(path):
    h = hashlib.sha512()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _asset_namespaces(jar):
    with zipfile.ZipFile(jar) as z:
        return sorted({n.split("/")[1] for n in z.namelist() if n.startswith("assets/") and n.count("/") >= 2 and n.split("/")[1]})


def _boxes(rows, props, states):
    """Shapes per state as Fusion's `shapes` (keyed by every property), or a single default."""
    if all(r == rows[0] for r in rows):
        return {"default": rows[0]}
    names = [p[0] for p in props]
    return {"properties": names, "values": {",".join(st[n] for n in names): row for st, row in zip(states, rows)}}


def state_light(b):
    """Fusion's `state_light` for a block whose light changes with its state (a lamp that turns on), from the light of
    each state FC Bridge exported; None when every state has the same light (`properties.light` says it)."""
    props, states, lights = b.get("properties") or [], b.get("states") or [], b.get("state_light") or []
    if not props or len(states) != len(lights) or len(set(lights)) < 2:
        return None
    names = [p[0] for p in props]
    default = max(set(lights), key=lights.count)
    values = {}
    for st, light in zip(states, lights):
        if light != default and all(n in st for n in names):
            values[",".join(str(st[n]) for n in names)] = int(light)
    return {"properties": names, "values": values, "default": int(default)}


def block_declaration(b):
    """A Fusion block declaration from what FC Bridge exported. None = it can not be made yet (the reason is logged)."""
    props = b["properties"]
    decl = {"item": False}
    if b.get("template"):
        decl["template"] = b["template"]  # same properties and values, in the same order: the states match one to one
    else:
        # no vanilla block has these states: stone (no properties) and the block's own, in Java's order
        decl["template"] = "minecraft:stone"
        decl["state_properties"] = {p[0]: {"type": "boolean"} if sorted(p[1:]) == ["false", "true"] else {"type": "enum", "values": p[1:]}
                                    for p in props}
        # Fusion numbers the states with each property's default first; Java numbers them in the
        # property's own order. The server says which state a block is in, so the "default" here is
        # only what makes both count the same way: Java's first value.
        decl["default_state"] = {p[0]: p[1] for p in props}
    decl["properties"] = {k: b[k] for k in ("hardness", "explosion_resistance", "light", "requires_tool", "friction", "map_color", "occludes") if k in b}
    if str(b.get("sounds", "")).startswith("minecraft:"):  # Fusion takes a vanilla block's sounds
        decl["properties"]["sounds"] = b["sounds"]
    sl = state_light(b)
    if sl:
        decl["state_light"] = sl
    if not b.get("same_outline_as_template", False):
        decl["shapes"] = _boxes(b["outline"], props, b["states"])
    if not b.get("same_collision_as_template", False):
        decl["collision_shapes"] = _boxes(b["collision"], props, b["states"])
    return decl


def _fluid_sprite(jar, fluid_id):
    """The block texture a mod's fluid most likely draws (its client code names it, not its files): <path>_still,
    then <path>, in the mod's assets. None = Fusion draws water's."""
    ns, path = fluid_id.split(":", 1)
    try:
        with zipfile.ZipFile(jar) as z:
            names = set(z.namelist())
    except (OSError, zipfile.BadZipFile):
        return None
    for folder in ("block", "fluid", "block/fluid"):
        for name in (f"{path}_still", path):
            if f"assets/{ns}/textures/{folder}/{name}.png" in names:
                return f"{ns}:{folder}/{name}"
    return None


def fluid_declaration(f, jar=None):
    """Fusion's `fluid/` declaration (a fluid in the world, its block and bucket) for a mod fluid FC Bridge exported,
    or None when Fusion's names for them would not be the mod's (then the block stays a declared block)."""
    if f.get("block") != f["id"]:
        return None
    world = {}
    flowing = f.get("flowing")
    ns, path = f["id"].split(":", 1)
    if flowing and flowing != f["id"] and flowing != f"{ns}:flowing_{path}":
        world["flowing"] = flowing
    for key, java, low, high in (("tick_delay", "getTickDelay", 1, 1000), ("drop_off", "getDropOff", 1, 7),
                                 ("slope_find_distance", "getSlopeFindDistance", 1, 4)):
        if isinstance(f.get(java), int) and low <= f[java] <= high:
            world[key] = f[java]
    decl = {"world": world}
    bucket = f.get("bucket")
    if not bucket or bucket == "minecraft:air":
        world["bucket"] = False
    elif bucket != f["id"] + "_bucket":
        decl["bucket_item"] = bucket
    if f.get("light"):
        decl["light_level"] = int(f["light"])
    sprite = _fluid_sprite(jar, f["id"]) if jar else None
    if sprite:
        decl["sprite"] = sprite
    return decl


def _menu_background(jar, names, width, height):
    """The texture a mod's menu screen most likely draws (its client code names it): textures/gui/container/<name>.png
    or textures/gui/<name>.png for the menu's or its block's name, and at least as big as the panel. None = a plain panel."""
    try:
        with zipfile.ZipFile(jar) as z:
            have = set(z.namelist())
            for ident in names:
                ns, path = ident.split(":", 1)
                for folder in ("gui/container", "gui"):
                    f = f"assets/{ns}/textures/{folder}/{path}.png"
                    if f not in have:
                        continue
                    head = z.open(f).read(24)
                    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
                        continue
                    w, h = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
                    if w >= width and h >= height:
                        return f"{ns}:{folder}/{path}"
    except (OSError, zipfile.BadZipFile, KeyError):
        pass
    return None


def menu_declaration(m, jar=None):
    """Fusion's `menu/` declaration with a `screen` for a mod menu FC Bridge made on the server: its container slots
    where the mod's menu puts them, then the player's 36 in vanilla's grid. None when Fusion can not lay it out that way
    (the reason is returned instead, as a text). With the mod's jar, the screen gets the mod's own panel texture."""
    slots, player = m.get("slots") or [], m.get("player") or []
    if not 1 <= len(slots) <= 256:
        return None, f"{len(slots)} container slots"
    if len(player) != 36:
        return None, f"{len(player)} player slots"
    x0, y0 = player[0][0], player[0][1]
    for n, (x, y, inv) in enumerate(player):
        row, col = (n // 9, n % 9) if n < 27 else (3, n - 27)
        want = (x0 + col * 18, y0 + row * 18 + (4 if n >= 27 else 0), n + 9 if n < 27 else n - 27)
        if (x, y, inv) != want:
            return None, "the player's slots are not in vanilla's grid"
    right = max([x for x, _y in slots] + [x0 + 8 * 18]) + 16 + 8
    decl = {"slots": len(slots), "data_slots": min(int(m.get("data_slots") or 0), 256),
            "screen": {"width": max(176, right), "height": y0 + 82, "slots": [[x, y] for x, y in slots], "inventory": [x0, y0]}}
    results = [r for r in m.get("results") or [] if 0 <= r < len(slots)]
    if results:
        decl["results"] = sorted(set(results))
    if jar:
        screen = decl["screen"]
        picture = _menu_background(jar, [m["id"]] + ([m["from"]] if m.get("from") else []), screen["width"], screen["height"])
        if picture:
            screen["background"] = picture
    return decl, None


def entity_declaration(e):
    """Fusion's `entity_type/` declaration for a mod's living mob FC Bridge listed: a copy of the vanilla mob that moves
    most like it (one that flies, one that swims, a monster, an animal), with the mod's box, life and speed. None for
    what Fusion can only copy as a thrown thing (arrows, boats, effects): those stay unknown to Fusion."""
    if not e.get("living") or not e.get("mob"):
        return None
    if e.get("flying"):
        template = "minecraft:parrot"
    elif e.get("swimming"):
        template = "minecraft:drowned"
    elif e.get("category") == "monster":
        template = "minecraft:zombie"
    else:
        template = "minecraft:wolf"
    decl = {"template": template}
    w, h = e.get("width"), e.get("height")
    if isinstance(w, (int, float)) and isinstance(h, (int, float)) and 0 < w <= 16 and 0 < h <= 16:
        decl["width"], decl["height"] = round(float(w), 4), round(float(h), 4)
    attributes = {}
    if isinstance(e.get("max_health"), (int, float)) and 0 < e["max_health"] <= 1024:
        attributes["minecraft:max_health"] = float(e["max_health"])
    if isinstance(e.get("speed"), (int, float)) and 0 <= e["speed"] <= 1024:
        attributes["minecraft:movement_speed"] = float(e["speed"])
    if attributes:
        decl["attributes"] = attributes
    return decl


# A cube's faces as vanilla's ModelPart.Cube makes them (the corners: which of x, y, z take the max; the
# normal), in box-UV order: up, down, -x, north, +x, south. Same table as Fusion's CEM reader.
_CORNER = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
_FACES = [([5, 4, 0, 1], [0, -1, 0]), ([2, 3, 7, 6], [0, 1, 0]), ([0, 4, 7, 3], [-1, 0, 0]),
          ([1, 0, 3, 2], [0, 0, -1]), ([5, 1, 2, 6], [1, 0, 0]), ([4, 5, 6, 7], [0, 0, 1])]
# Bedrock's face names for those, in vanilla's frame: Bedrock's x is vanilla's mirrored, so its east (+x) is -x
_GEO_FACES = ["up", "down", "east", "north", "west", "south"]


def _box_rects(u, v, w, h, d):
    """ModelPart.Cube's box UV: each face's [u1, v1, u2, v2] in _FACES order."""
    return [[u + d, v, u + d + w, v + d], [u + d + w, v + d, u + d + w + w, v], [u, v + d, u + d, v + d + h],
            [u + d, v + d, u + d + w, v + d + h], [u + d + w, v + d, u + d + w + d, v + d + h],
            [u + d + w + d, v + d, u + 2 * (d + w), v + d + h]]


def _java_point(p):
    """A Bedrock model point (pixels, y up, x to the model's left) in vanilla's model frame (y down, feet at 24)."""
    return [-float(p[0]), 24.0 - float(p[1]), float(p[2])]


def geo_part(geo, limit=4096):
    """A GeckoLib/Bedrock `.geo.json` (format 1.12+) -> Fusion's model part (`entity-models.json`'s shape: pose,
    polygons of four [x, y, z, u, v], normals, children by name). None when it is not such a model or is too big."""
    try:
        g = (geo.get("minecraft:geometry") or [])[0]
        desc = g.get("description") or {}
        tw, th = float(desc.get("texture_width", 64)), float(desc.get("texture_height", 64))
        bones = g["bones"]
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None
    if tw <= 0 or th <= 0 or not isinstance(bones, list):
        return None
    left = [limit]

    def num3(v, default=0.0):
        try:
            return [float(v[0]), float(v[1]), float(v[2])]
        except (TypeError, IndexError, ValueError):
            return [default] * 3

    def pose(at, rot):
        r = num3(rot)
        return [at[0], at[1], at[2], -math.radians(r[0]), -math.radians(r[1]), math.radians(r[2]), 1.0, 1.0, 1.0]

    def cube(c, pivot_j, mirror):
        o, sz, grow = num3(c.get("origin")), num3(c.get("size")), float(c.get("inflate") or 0)
        mirror = bool(c.get("mirror", mirror))
        lo = [-(o[0] + sz[0] + grow), 24.0 - (o[1] + sz[1] + grow), o[2] - grow]
        hi = [-(o[0] - grow), 24.0 - (o[1] - grow), o[2] + sz[2] + grow]
        lo = [lo[i] - pivot_j[i] for i in range(3)]
        hi = [hi[i] - pivot_j[i] for i in range(3)]
        uv = c.get("uv")
        if isinstance(uv, list) and len(uv) >= 2:
            rects = _box_rects(float(uv[0]), float(uv[1]), sz[0], sz[1], sz[2])
            boxed = True
        elif isinstance(uv, dict):
            rects, boxed = [], False
            for name in _GEO_FACES:
                f = uv.get(name)
                if not isinstance(f, dict) or "uv" not in f:
                    rects.append(None)
                    continue
                u0, v0 = float(f["uv"][0]), float(f["uv"][1])
                w, h = (float(f["uv_size"][0]), float(f["uv_size"][1])) if "uv_size" in f else (0.0, 0.0)
                rects.append([u0, v0, u0 + w, v0 + h] if (w or h) else None)
        else:
            return [], []
        if boxed and mirror:
            lo[0], hi[0] = hi[0], lo[0]
        polys, normals = [], []
        for (corners, normal), r in zip(_FACES, rects):
            if r is None:
                continue
            u1, v1, u2, v2 = r
            uvs = [(u2, v1), (u1, v1), (u1, v2), (u2, v2)]
            verts = []
            for k, ci in enumerate(corners):
                cx = [hi[a] if _CORNER[ci][a] else lo[a] for a in range(3)]
                verts.append([round(cx[0], 5), round(cx[1], 5), round(cx[2], 5), uvs[k][0] / tw, uvs[k][1] / th])
            n = list(normal)
            if boxed and mirror:
                verts.reverse()
                n[0] = -n[0]
            polys.append(verts)
            normals.append(n)
        return polys, normals

    by_name = {b.get("name"): b for b in bones if isinstance(b, dict) and isinstance(b.get("name"), str)}
    kids = {}
    for b in by_name.values():
        kids.setdefault(b.get("parent") if b.get("parent") in by_name else None, []).append(b)

    def build(b, parent_pivot_j):
        left[0] -= 1
        if left[0] < 0:
            raise OverflowError
        pj = _java_point(num3(b.get("pivot")))
        part = {"pose": pose([pj[i] - parent_pivot_j[i] for i in range(3)], b.get("rotation")),
                "polygons": [], "normals": [], "children": {}}
        for i, c in enumerate(b.get("cubes") or []):
            if not isinstance(c, dict):
                continue
            if c.get("rotation"):
                cj = _java_point(num3(c.get("pivot")))
                polys, normals = cube(c, cj, b.get("mirror", False))
                sub = {"pose": pose([cj[k] - pj[k] for k in range(3)], c.get("rotation")),
                       "polygons": polys, "normals": normals, "children": {}}
                part["children"][f"{b['name']}#cube{i}"] = sub
            else:
                polys, normals = cube(c, pj, b.get("mirror", False))
                part["polygons"] += polys
                part["normals"] += normals
            left[0] -= len(polys) + 1
            if left[0] < 0:
                raise OverflowError
        for child in kids.get(b["name"], []):
            part["children"][child["name"]] = build(child, pj)
        return part

    try:
        children = {b["name"]: build(b, [0.0, 0.0, 0.0]) for b in kids.get(None, [])}
    except (OverflowError, RecursionError, TypeError, ValueError, KeyError):
        return None
    return {"pose": [0, 0, 0, 0, 0, 0, 1, 1, 1], "polygons": [], "normals": [], "children": children}


class _Molang:
    """The bit of Molang GeckoLib animations write in keyframes: numbers, + - * /, parentheses, math.sin/cos (degrees),
    math.abs and query.anim_time (q.anim_time, query.life_time). Anything else raises ValueError: that channel is left
    out rather than guessed."""
    TOKEN = re.compile(r"\s*(?:(\d+\.?\d*|\.\d+)|([A-Za-z_][A-Za-z_0-9.]*)|(.))")

    def __init__(self, text):
        self.tokens = [m.groups() for m in self.TOKEN.finditer(text.strip().rstrip(";")) if any(m.groups())]
        if len(self.tokens) > 256:
            raise ValueError("too long")
        self.at = 0
        self.tree = self.sum()
        if self.at != len(self.tokens):
            raise ValueError("left over")

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else (None, None, None)

    def take(self):
        t = self.peek()
        self.at += 1
        return t

    def sum(self):
        node = self.product()
        while self.peek()[2] in ("+", "-"):
            op = self.take()[2]
            node = (op, node, self.product())
        return node

    def product(self):
        node = self.unary()
        while self.peek()[2] in ("*", "/"):
            op = self.take()[2]
            node = (op, node, self.unary())
        return node

    def unary(self):
        if self.peek()[2] == "-":
            self.take()
            return ("neg", self.unary())
        return self.atom()

    def atom(self):
        number, name, sym = self.take()
        if number is not None:
            return ("num", float(number))
        if sym == "(":
            node = self.sum()
            if self.take()[2] != ")":
                raise ValueError("no )")
            return node
        if name is not None:
            name = name.lower()
            if name in ("query.anim_time", "q.anim_time", "query.life_time", "q.life_time"):
                return ("time",)
            if name == "math.pi":
                return ("num", math.pi)
            if name in ("math.sin", "math.cos", "math.abs"):
                if self.take()[2] != "(":
                    raise ValueError("no (")
                arg = self.sum()
                if self.take()[2] != ")":
                    raise ValueError("no )")
                return (name, arg)
        raise ValueError(f"unknown {name or sym}")

    def value(self, t, node=None):
        node = self.tree if node is None else node
        kind = node[0]
        if kind == "num":
            return node[1]
        if kind == "time":
            return t
        if kind == "neg":
            return -self.value(t, node[1])
        if kind == "math.sin":
            return math.sin(math.radians(self.value(t, node[1])))
        if kind == "math.cos":
            return math.cos(math.radians(self.value(t, node[1])))
        if kind == "math.abs":
            return abs(self.value(t, node[1]))
        a, b = self.value(t, node[1]), self.value(t, node[2])
        if kind == "/":
            return a / b if b else 0.0
        return {"+": a + b, "-": a - b, "*": a * b}[kind]


def _geo_channel(channel, length, kind):
    """A Bedrock animation channel -> [[seconds, x, y, z], ...] in vanilla's frame (rotation radians with x and y
    negated, position pixels with x and y negated, scale as it is). None when it holds something unknown."""
    def vec(v):
        for _ in range(2):  # {"post"/"pre": ...}, and GeckoLib's {"vector": [...], "easing": ...}
            if isinstance(v, dict):
                v = v.get("post", v.get("pre", v.get("vector")))
        if isinstance(v, (int, float, str)):
            v = [v, v, v]
        if not isinstance(v, list) or len(v) < 3:
            raise ValueError("not a vector")
        return [x if isinstance(x, (int, float)) else _Molang(str(x)) for x in v[:3]]

    def at(v, t):
        return [x.value(t) if isinstance(x, _Molang) else float(x) for x in v]

    try:
        if isinstance(channel, dict) and not ({"post", "pre", "vector"} & set(channel)):
            keys = sorted((float(k), vec(v)) for k, v in channel.items())[:512]
        else:
            keys = [(0.0, vec(channel))]
        sampled = []
        if any(isinstance(x, _Molang) for _t, v in keys for x in v):
            # a formula: sampled over the clip (20 a second, at most 64), between its keyframes
            n = max(2, min(64, int(max(length, 0.05) * 20) + 1))
            for i in range(n):
                t = max(length, 0.05) * i / (n - 1)
                v = next((v for kt, v in reversed(keys) if kt <= t), keys[0][1])
                sampled.append((t, at(v, t)))
        else:
            sampled = [(t, at(v, t)) for t, v in keys]
    except (ValueError, TypeError, ZeroDivisionError, OverflowError, RecursionError):
        return None
    out = []
    for t, (x, y, z) in sampled:
        if kind == "rotation":
            x, y, z = -math.radians(x), -math.radians(y), math.radians(z)
        elif kind == "position":
            x, y = -x, -y
        if not all(math.isfinite(c) for c in (t, x, y, z)):
            return None
        out.append([round(t, 4), round(x, 5), round(y, 5), round(z, 5)])
    return out


def geo_animations(data):
    """A GeckoLib `.animation.json` -> the `walk` and `idle` clips Fusion plays (each `{length, loop, bones}`), by the
    animation whose name ends in walk / idle. {} when it has neither."""
    anims = (data or {}).get("animations") if isinstance(data, dict) else None
    if not isinstance(anims, dict):
        return {}
    out = {}
    for want in ("walk", "idle"):
        name = next((n for n in anims if n.lower().rsplit(".", 1)[-1] == want), None) or \
            next((n for n in anims if want in n.lower()), None)
        a = anims.get(name) if name else None
        if not isinstance(a, dict) or not isinstance(a.get("bones"), dict):
            continue
        try:
            length = float(a.get("animation_length") or 0)
        except (TypeError, ValueError):
            length = 0.0
        bones = {}
        for bone, channels in list(a["bones"].items())[:512]:
            if not isinstance(channels, dict):
                continue
            ch = {}
            for kind in ("rotation", "position", "scale"):
                if kind in channels:
                    keys = _geo_channel(channels[kind], length, kind)
                    if keys:
                        ch[kind] = keys
            if ch:
                bones[bone] = ch
        if not length:
            length = max([k[0] for ch in bones.values() for keys in ch.values() for k in keys] + [0.0])
        loop = a.get("loop", False)
        out[want] = {"length": length, "loop": loop is True or loop == "loop", "bones": bones}
    return out


def geckolib_model(jar, entity_id):
    """A mod mob's GeckoLib model as Fusion's own model (`{"part", "texture"}`): its `.geo.json` and texture named after
    the entity (its client code names them; this is where GeckoLib's mods put them). None when the jar has neither."""
    ns, path = entity_id.split(":", 1)
    try:
        with zipfile.ZipFile(jar) as z:
            names = set(z.namelist())
            geo = next((f for f in (f"assets/{ns}/geckolib/models/entity/{path}.geo.json", f"assets/{ns}/geo/entity/{path}.geo.json",
                                    f"assets/{ns}/geo/{path}.geo.json", f"assets/{ns}/geckolib/models/{path}.geo.json") if f in names), None)
            tex = next((t for t in (f"entity/{path}", f"entity/{path}/{path}") if f"assets/{ns}/textures/{t}.png" in names), None)
            if not geo or not tex or z.getinfo(geo).file_size > 4 << 20:
                return None
            part = geo_part(json.loads(z.read(geo)))
            anim = next((f for f in (f"assets/{ns}/geckolib/animations/entity/{path}.animation.json",
                                     f"assets/{ns}/animations/entity/{path}.animation.json",
                                     f"assets/{ns}/animations/{path}.animation.json") if f in names), None)
            clips = geo_animations(json.loads(z.read(anim))) if anim and z.getinfo(anim).file_size <= 4 << 20 else {}
    except (OSError, zipfile.BadZipFile, KeyError, ValueError):
        return None
    if not part:
        return None
    model = {"part": part, "texture": f"{ns}:{tex}"}
    if clips:
        model["animations"] = clips
    return model


def wait_menus(seconds=15):
    """fc-menus.json, which FC Bridge writes just after the server says it is ready (its menus need a level). None if
    it did not come."""
    f = server_dir() / "fc-menus.json"
    end = time.time() + seconds
    while time.time() < end:
        if f.exists():
            try:
                return json.loads(f.read_text())
            except ValueError:
                pass
        time.sleep(0.1)
    return None


def make_content(log=print):
    """fc-content.json (written by FC Bridge when the server starts) -> one Fusion content mod per namespace,
    in content_dir(); the mods' jars are staged in Fusion's jar store. -> list of content mod folders."""
    data = json.loads((server_dir() / "fc-content.json").read_text())
    if data.get("format") != 1:
        raise RuntimeError(_tr("FC Bridge wrote a format this Igor's Box does not know. Update Igor's Box."))
    out = content_dir()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    store = game_dir() / "jars"
    store.mkdir(parents=True, exist_ok=True)
    by_ns = {}
    for b in data["blocks"]:
        by_ns.setdefault(b["id"].split(":")[0], {"blocks": [], "items": []})["blocks"].append(b)
    # Fusion gives a block the item of its template: a template without one (water) cannot take the mod's item,
    # which is then declared on its own
    block_ids = {b["id"] for b in data["blocks"] if b.get("template_item") != "minecraft:air"}
    for i in data["items"]:
        by_ns.setdefault(i["id"].split(":")[0], {"blocks": [], "items": []})["items"].append(i)
    jars = {mid: Path(j["path"]) for mid, j in data["jars"].items() if mid not in ("minecraft", "fabricloader", "java", "fcbridge")}

    def jar_of(ns):  # the jar with this namespace's assets: the Fabric mod with that id, else the first that has assets/<ns>
        return jars.get(ns) or next((p for p in jars.values() if p.is_file() and ns in _asset_namespaces(p)), None)
    # a mod's fluid becomes a Fusion fluid, which brings its own block and bucket: those are not declared again
    fluids, fluid_blocks, fluid_items = {}, set(), set()
    for f in data.get("fluids", []):
        jar = jar_of(f["id"].split(":")[0])
        decl = fluid_declaration(f, jar if jar and jar.is_file() else None)
        if decl is None:
            log(f"[FC] {f['id']}: its block has another name, so it stays a block that looks like water")
            continue
        fluids[f["id"]] = decl
        fluid_blocks.add(f["block"])
        if decl["world"].get("bucket", True):
            fluid_items.add(decl.get("bucket_item", f["id"] + "_bucket"))
        by_ns.setdefault(f["id"].split(":")[0], {"blocks": [], "items": []})
    menus, mobs = {}, {}
    late = wait_menus() or {}
    for e in late.get("entities", []):
        decl = entity_declaration(e)
        if decl is not None:
            jar = jar_of(e["id"].split(":")[0])
            model = geckolib_model(jar, e["id"]) if jar and jar.is_file() else None
            if model:
                decl["model"] = model
            mobs[e["id"]] = decl
            by_ns.setdefault(e["id"].split(":")[0], {"blocks": [], "items": []})
    for m in late.get("menus", []):
        jar = jar_of(m["id"].split(":")[0])
        decl, why = menu_declaration(m, jar if jar and jar.is_file() else None)
        if decl is None:
            log(f"[FC] {m['id']}: its screen can not be shown yet ({why})")
            continue
        menus[m["id"]] = decl
        by_ns.setdefault(m["id"].split(":")[0], {"blocks": [], "items": []})
    folders = []
    for ns, entries in sorted(by_ns.items()):
        d = out / ns
        (d / "data" / ns / "horizon" / "block").mkdir(parents=True)
        (d / "data" / ns / "horizon" / "item").mkdir(parents=True)
        block_items = set()
        entries = {"blocks": [b for b in entries["blocks"] if b["id"] not in fluid_blocks],
                   "items": [i for i in entries["items"] if i["id"] not in fluid_items]}
        for mid, decl in menus.items():
            if mid.split(":")[0] == ns:
                (d / "data" / ns / "horizon" / "menu").mkdir(parents=True, exist_ok=True)
                (d / "data" / ns / "horizon" / "menu" / f"{mid.split(':', 1)[1]}.json").write_text(json.dumps(decl, indent=1))
        for eid, decl in mobs.items():
            if eid.split(":")[0] == ns:
                (d / "data" / ns / "horizon" / "entity_type").mkdir(parents=True, exist_ok=True)
                (d / "data" / ns / "horizon" / "entity_type" / f"{eid.split(':', 1)[1]}.json").write_text(json.dumps(decl, indent=1))
        for fid, decl in fluids.items():
            if fid.split(":")[0] == ns:
                (d / "data" / ns / "horizon" / "fluid").mkdir(parents=True, exist_ok=True)
                (d / "data" / ns / "horizon" / "fluid" / f"{fid.split(':', 1)[1]}.json").write_text(json.dumps(decl, indent=1))
        for b in entries["blocks"]:
            decl = block_declaration(b)
            path = b["id"].split(":", 1)[1]
            (d / "data" / ns / "horizon" / "block" / f"{path}.json").write_text(json.dumps(decl, indent=1))
        for i in entries["items"]:
            path = i["id"].split(":", 1)[1]
            if i.get("block") == i["id"] and i["id"] in block_ids:
                block_items.add(i["id"])
                continue
            decl = {"template": "minecraft:stick", "max_stack_size": i["max_stack_size"]}
            if i.get("rarity") and i["rarity"] != "common":
                decl["rarity"] = i["rarity"]
            if i.get("block") and i["block"] in block_ids:
                decl["block"] = i["block"]
            (d / "data" / ns / "horizon" / "item" / f"{path}.json").write_text(json.dumps(decl, indent=1))
        for b in entries["blocks"]:  # a block whose item has its own id keeps "item": false
            if b["id"] in block_items:
                f = d / "data" / ns / "horizon" / "block" / f"{b['id'].split(':', 1)[1]}.json"
                decl = json.loads(f.read_text()); decl["item"] = True; f.write_text(json.dumps(decl, indent=1))
        jar = jar_of(ns)
        lines = [f'id = "{ns}"', f'name = "{ns} (FC)"', 'version = "0.0.0"', 'api = "0.2"', 'side = "both"', 'capabilities = ["registries"]']
        if jar and jar.is_file():
            sha = _sha512(jar)
            if not (store / f"{sha}.jar").exists():
                shutil.copy2(jar, store / f"{sha}.jar")
            mid = next((m for m, p in jars.items() if p == jar), ns)
            take = [f"assets/{n}" for n in _asset_namespaces(jar)]
            lines += ["", "[[jar]]", f'id = "{mid}"', f'version = "{data["jars"][mid]["version"]}"', f'sha512 = "{sha}"']
            if take:
                lines.append("take = [" + ", ".join(json.dumps(t) for t in take) + "]")
        else:
            log(f"[FC] {ns}: no jar with its textures was found; its blocks will have no model")
        (d / "horizon-mod.toml").write_text("\n".join(lines) + "\n")
        folders.append(d)
        nf = sum(1 for fid in fluids if fid.split(":")[0] == ns)
        nm = sum(1 for mid in menus if mid.split(":")[0] == ns)
        nb = sum(1 for eid in mobs if eid.split(":")[0] == ns)
        log(f"[FC] {ns}: {len(entries['blocks'])} blocks, {len(entries['items'])} items" + (f", {nf} fluids" if nf else "")
            + (f", {nm} menus" if nm else "") + (f", {nb} mobs" if nb else "") + " for Fusion")
    return folders
