"""Resource pack logic: formats, the game's own textures/sounds/texts, what the pack replaces, item models and checks (no Qt)."""
import json
import os
import re
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path

from .i18n import _tr
from . import paths
from .core import NO_WINDOW, download

# (first version, last version, resource pack format); newer ones come from the game's jar or from the online list
_TABLE = [((1, 13, 0), (1, 14, 4), 4), ((1, 15, 0), (1, 16, 1), 5), ((1, 16, 2), (1, 16, 5), 6), ((1, 17, 0), (1, 17, 1), 7),
          ((1, 18, 0), (1, 18, 2), 8), ((1, 19, 0), (1, 19, 2), 9), ((1, 19, 3), (1, 19, 3), 12), ((1, 19, 4), (1, 19, 4), 13),
          ((1, 20, 0), (1, 20, 1), 15), ((1, 20, 2), (1, 20, 2), 18), ((1, 20, 3), (1, 20, 4), 22), ((1, 20, 5), (1, 20, 6), 32),
          ((1, 21, 0), (1, 21, 1), 34), ((1, 21, 2), (1, 21, 3), 42), ((1, 21, 4), (1, 21, 4), 46), ((1, 21, 5), (1, 21, 5), 55),
          ((1, 21, 6), (1, 21, 6), 63), ((1, 21, 7), (1, 21, 8), 64), ((1, 21, 9), (1, 21, 10), 69), ((1, 21, 11), (1, 21, 11), 75)]
MIN_MAX_FROM = 65  # min_format/max_format instead of pack_format
ITEMS_FROM = 46  # 1.21.4: assets/<ns>/items/*.json choose the model
ITEM_MODEL_FROM = 42  # 1.21.2: the item_model component
COMPONENTS_FROM = 32  # 1.20.5: give item[component=value]
NAME = re.compile(r"^[a-z0-9_.\-]+$")
PATH = re.compile(r"^[a-z0-9_.\-/]+$")
PNG = b"\x89PNG\r\n\x1a\n"
MAX_FILE, MAX_PACK = 200 << 20, 2 << 30


# ---------- versions and formats ----------
def _key(mc):
    return tuple(int(x) for x in (mc + ".0.0").split(".")[:3]) if re.fullmatch(r"\d+(\.\d+){1,2}", mc) else None


def jar_of(mc):
    return paths.VERSIONS / mc / f"{mc}.jar"


def jar_format(mc):
    try:
        with zipfile.ZipFile(jar_of(mc)) as z:
            pv = json.loads(z.read("version.json")).get("pack_version")
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    if isinstance(pv, dict):
        pv = pv.get("resource", pv.get("resource_major"))
    return int(pv) if isinstance(pv, (int, float)) and pv > 0 else None


def online_formats():
    """{version: format} from the same list the Datapack Editor uses (kept on disk for a day)."""
    from . import cmdtree
    out = {}
    for v in cmdtree._fetch_json([f"{cmdtree.API}/versions"], "versions.json", 86400, lambda x: isinstance(x, list) and x):
        pv = v.get("resource_pack_version")
        if v.get("type", "release") == "release" and isinstance(pv, (int, float)):
            out[v.get("id") or v.get("name")] = int(pv)
    return out


def format_for(mc, online=None):
    k = _key(mc)
    return (online or {}).get(mc) or jar_format(mc) or next((f for lo, hi, f in _TABLE if k and lo <= k <= hi), None)


def known(online=None, releases=()):
    """[(version, format)] newest first, for the lists in the windows. releases: newest first."""
    names = list(dict.fromkeys([*releases, *(online or {})]))
    out = [(v, format_for(v, online)) for v in names if _key(v) and _key(v) >= (1, 13, 0)]
    return [(v, f) for v, f in out if f]


def mc_for(fmt, versions):
    """The newest version with this format; else the newest one below it."""
    exact = [v for v, f in versions if f == fmt]
    below = [v for v, f in versions if f < fmt]
    return (exact or below or [v for v, _f in versions] or [""])[0]


# ---------- the pack ----------
def read_meta(root):
    try:
        d = json.loads((Path(root) / "pack.mcmeta").read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) and isinstance(d.get("pack"), dict) else None
    except (OSError, ValueError):
        return None


def read_format(root):
    p = (read_meta(root) or {}).get("pack", {})
    v = p.get("pack_format", p.get("max_format", p.get("min_format")))
    v = v[0] if isinstance(v, list) and v else v
    return int(v) if isinstance(v, (int, float)) else None


def set_meta(root, fmt, desc):
    """Write the version and description, keeping whatever else pack.mcmeta has (filters, overlays, languages)."""
    d = read_meta(root) or {"pack": {}}
    for k in ("pack_format", "supported_formats", "min_format", "max_format"):
        d["pack"].pop(k, None)
    new = {"min_format": fmt, "max_format": fmt} if fmt >= MIN_MAX_FROM else {"pack_format": fmt}
    d["pack"] = {**new, **d["pack"], "description": desc}
    write_json(Path(root) / "pack.mcmeta", d)


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_json(path, d):
    write(path, (json.dumps(d, indent=2, ensure_ascii=False) + "\n").encode())


def read_json(path):
    """{} when the file does not exist; ValueError when it is broken, so nobody overwrites it by accident."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError(_tr("{} has an error, fix it first: {}").format(path.name, e)) from None
    if not isinstance(d, dict):
        raise ValueError(_tr("{} has an error, fix it first: {}").format(path.name, "{ }"))
    return d


def folder_name(name):
    name = name.strip()
    if not name or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
        raise ValueError(_tr("Pick a simple folder name for the resource pack."))
    return name


def create(parent, name, desc, fmt):
    dest = Path(parent) / folder_name(name)
    if dest.exists():
        raise FileExistsError(_tr("“{}” already exists in that folder.").format(dest.name))
    (dest / "assets" / "minecraft").mkdir(parents=True)
    set_meta(dest, fmt, desc)
    return dest


def own_namespace(root):
    """The namespace for new things: the pack's only folder besides minecraft, or its name."""
    a = Path(root) / "assets"
    own = sorted(p.name for p in a.iterdir() if p.is_dir() and p.name != "minecraft") if a.is_dir() else []
    return own[0] if own else (re.sub(r"[^a-z0-9_.\-]+", "_", Path(root).name.lower()).strip("_.-") or "pack")


def files(root):
    root, out = Path(root), []
    for r, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".git") and not (Path(r) / d).is_symlink())
        out += [(Path(r) / n).relative_to(root).as_posix() for n in sorted(names) if not n.startswith(".git") and not (Path(r) / n).is_symlink()]
    return sorted(out)


def unpack(zip_path, parent):
    """Open a .zip pack as a folder that can be edited; the zip stays as it is."""
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        metas = sorted((i.filename for i in infos if i.filename.split("/")[-1] == "pack.mcmeta"), key=lambda n: n.count("/"))
        if not metas:
            raise ValueError(_tr("This .zip has no pack.mcmeta, so it is not a resource pack."))
        top = metas[0][:-len("pack.mcmeta")]
        infos = [i for i in infos if i.filename.startswith(top)]
        if any(i.file_size > MAX_FILE for i in infos) or sum(i.file_size for i in infos) > MAX_PACK:
            raise ValueError(_tr("This pack is too big to open here."))
        dest, n = Path(parent) / (zip_path.stem.strip(" .") or "pack"), 1
        first = dest
        while dest.exists():
            n += 1
            dest = first.with_name(f"{first.name} ({n})")
        tmp = Path(parent) / f".opening-{dest.name}"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            tmp.mkdir(parents=True)
            for i in infos:
                p = tmp / i.filename[len(top):]
                if tmp.resolve() not in p.resolve().parents:
                    raise ValueError(_tr("Unsafe path in the .zip: {}").format(i.filename))
                p.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as src, open(p, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            tmp.rename(dest)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    return dest


def export(root, zip_path):
    zip_path = Path(zip_path)
    tmp = zip_path.with_name(zip_path.name + ".part")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for n in files(root):
                if not n.endswith(".part") and (Path(root) / n).resolve() != tmp.resolve():
                    z.write(Path(root) / n, n)
        tmp.replace(zip_path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def install(root, game_dir):
    """Copy the pack into an instance. A copy that is already there is replaced only after the new one is complete."""
    root = Path(root)
    dest = Path(game_dir) / "resourcepacks" / root.name
    if dest.resolve() == root.resolve():
        return dest
    tmp, old = dest.with_name(f".new-{root.name}"), dest.with_name(f".old-{root.name}")
    shutil.rmtree(tmp, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, tmp, ignore=shutil.ignore_patterns(".git*", "*.part"))
    if dest.exists():
        shutil.rmtree(old, ignore_errors=True)
        dest.rename(old)
    tmp.rename(dest)
    shutil.rmtree(old, ignore_errors=True)
    return dest


# ---------- the game's own files ----------
class Game:
    """Reads one Minecraft version: textures and models from its jar, sounds and languages from the downloaded assets."""

    def __init__(self, mc):
        self.mc = mc
        self.zip = zipfile.ZipFile(jar_of(mc))
        self.names = {n[len("assets/"):] for n in self.zip.namelist() if n.startswith("assets/") and not n.endswith("/")}
        self.objects = self._index()

    def close(self):
        self.zip.close()

    def _index(self):
        try:
            ai = json.loads((paths.VERSIONS / self.mc / f"{self.mc}.json").read_text())["assetIndex"]["id"]
            return json.loads((paths.ASSETS / "indexes" / f"{ai}.json").read_text())["objects"]
        except (OSError, ValueError, KeyError):
            return {}

    def textures(self):
        return sorted(n for n in self.names if n.startswith("minecraft/textures/") and n.endswith(".png"))

    def sounds(self):
        return sorted(n for n in self.objects if n.startswith("minecraft/sounds/") and n.endswith(".ogg"))

    def languages(self):
        return sorted({"en_us"} | {n[len("minecraft/lang/"):-5] for n in self.objects if n.startswith("minecraft/lang/") and n.endswith(".json")})

    def read(self, name):
        """Bytes of minecraft/…; None when this version does not have it. Sounds and languages may need one small download."""
        if name in self.names:
            return self.zip.read("assets/" + name)
        o = self.objects.get(name)
        if not o:
            return None
        h = o["hash"]
        return download(f"https://resources.download.minecraft.net/{h[:2]}/{h}", paths.ASSETS / "objects" / h[:2] / h, h, o["size"]).read_bytes()

    def texts(self, lang):
        d = json.loads(self.read(f"minecraft/lang/{lang}.json") or b"{}")
        return {k: v for k, v in d.items() if isinstance(v, str)}


def game(mc, prog=None):
    """Open a version, downloading its jar and file list when they are missing."""
    from .installer import load_version_json
    j = load_version_json(mc)
    cl, ai = j["downloads"]["client"], j["assetIndex"]
    if prog:
        prog.status(_tr("Downloading Minecraft {}…").format(mc))
    download(cl["url"], jar_of(mc), cl.get("sha1"), cl.get("size"), prog)
    download(ai["url"], paths.ASSETS / "indexes" / f"{ai['id']}.json", ai.get("sha1"), ai.get("size"), prog)
    return Game(mc)


# ---------- replacing ----------
def where(root, name):
    """File of the pack for a game name like minecraft/textures/block/stone.png."""
    p = Path(root) / "assets" / name
    if not PATH.match(name) or (Path(root) / "assets").resolve() not in p.resolve().parents:
        raise ValueError(_tr("Names can only have a-z, 0-9, _ - . and /"))
    return p


def png_size(data):
    return struct.unpack(">II", data[16:24]) if data[:8] == PNG and data[12:16] == b"IHDR" and len(data) >= 24 else None


def ogg_kind(data):
    """vorbis | opus | other | None (not an .ogg)"""
    if data[:4] != b"OggS":
        return None
    return "vorbis" if b"\x01vorbis" in data[:200] else "opus" if b"OpusHead" in data[:200] else "other"


def converter():
    return shutil.which("ffmpeg")


def to_ogg(src):
    """The sound as Ogg Vorbis, the only kind Minecraft plays. Other kinds are converted when ffmpeg is installed."""
    src = Path(src)
    data = src.read_bytes()
    if ogg_kind(data) == "vorbis":
        return data
    if not converter():
        raise ValueError(_tr("Minecraft only plays .ogg (Vorbis). Install ffmpeg to have other sounds converted here."))
    tmp = paths.CACHE / f"sound-{os.getpid()}.ogg"
    paths.CACHE.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([converter(), "-v", "error", "-nostdin", "-y", "-i", str(src.resolve()), "-vn", "-map_metadata", "-1", "-c:a", "libvorbis", "-q:a", "4", str(tmp)],
                           capture_output=True, text=True, errors="replace", timeout=300, creationflags=NO_WINDOW)
        if r.returncode or not tmp.exists():
            raise ValueError(_tr("ffmpeg could not convert this sound: {}").format((r.stderr or "?").strip()[-300:]))
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def reset(root, name):
    """Forget the pack's version of a file (and the animation that goes with a texture)."""
    p = where(root, name)
    for f in (p, p.with_name(p.name + ".mcmeta")):
        f.unlink(missing_ok=True)
    top = Path(root) / "assets" / name.split("/")[0]
    for d in p.parents:
        if d == top or top not in d.parents or not d.is_dir() or any(d.iterdir()):
            break
        d.rmdir()


def set_text(root, lang, key, value):
    """value None: back to the game's own text."""
    f = where(root, f"minecraft/lang/{lang}.json")
    d = read_json(f)
    if value is None:
        d.pop(key, None)
    else:
        d[key] = value
    if d:
        write_json(f, d)
    elif f.exists():
        reset(root, f"minecraft/lang/{lang}.json")


def add_sound(root, ns, event, data, stream=False):
    """A new sound with its own name, played with /playsound ns:event."""
    if not NAME.match(ns) or not NAME.match(event):
        raise ValueError(_tr("Names can only have a-z, 0-9, _ - and ."))
    f, dst = where(root, f"{ns}/sounds.json"), where(root, f"{ns}/sounds/{event.replace('.', '/')}.ogg")
    d = read_json(f)
    if event in d:
        raise FileExistsError(_tr("This pack already has “{}”.").format(f"{ns}:{event}"))
    d[event] = {"sounds": [{"name": f"{ns}:{event.replace('.', '/')}", **({"stream": True} if stream else {})}]}
    write(dst, data)
    write_json(f, d)
    return f"/playsound {ns}:{event} master @s"


def add_item(root, ns, name, base, texture, style, fmt, vanilla=None, model=None, number=1):
    """A new look for an item, without replacing the normal one. texture: png bytes. style: flat | tool | block. model: a 3D model (dict) from Blockbench.
    vanilla: the game's own model for `base` (dict), needed before 1.21.4. Returns the /give command that shows it."""
    if not NAME.match(ns) or not NAME.match(name) or not NAME.match(base):
        raise ValueError(_tr("Names can only have a-z, 0-9, _ - and ."))
    if model is None and (style not in ("flat", "tool", "block") or not texture):
        raise ValueError(style)
    m = where(root, f"{ns}/models/item/{name}.json")
    if m.exists():
        raise FileExistsError(_tr("This pack already has “{}”.").format(f"{ns}:{name}"))
    tex = f"{ns}:item/{name}"
    if model is not None:
        out = dict(model)
        if texture:
            out["textures"] = {k: tex for k in (model.get("textures") or {"0": ""})}
    elif style == "block":
        out = {"parent": "minecraft:block/cube_all", "textures": {"all": tex}}
    else:
        out = {"parent": "minecraft:item/handheld" if style == "tool" else "minecraft:item/generated", "textures": {"layer0": tex}}
    old = None
    if fmt < ITEM_MODEL_FROM:  # the normal item's model gets an exception for one custom_model_data number
        f = where(root, f"minecraft/models/item/{base}.json")
        old = read_json(f) or dict(vanilla or {})
        if not old:
            raise ValueError(_tr("This Minecraft version has no item called “{}”.").format(base))
        over = [o for o in old.get("overrides", []) if isinstance(o, dict)]
        if any((o.get("predicate") or {}).get("custom_model_data") == number for o in over):
            raise FileExistsError(_tr("The number {} is already used for {} in this pack.").format(number, base))
        over.append({"predicate": {"custom_model_data": number}, "model": f"{ns}:item/{name}"})
        # Minecraft uses the last one that fits, so the numbers must go up
        old["overrides"] = sorted(over, key=lambda o: (o.get("predicate") or {}).get("custom_model_data", -1))
    if texture:
        write(where(root, f"{ns}/textures/item/{name}.png"), texture)
    write_json(m, out)
    if old is not None:
        write_json(f, old)
        return f"/give @s {base}[custom_model_data={number}]" if fmt >= COMPONENTS_FROM else f"/give @s {base}{{CustomModelData:{number}}}"
    if fmt >= ITEMS_FROM:
        write_json(where(root, f"{ns}/items/{name}.json"), {"model": {"type": "minecraft:model", "model": f"{ns}:item/{name}"}})
        return f'/give @s {base}[item_model="{ns}:{name}"]'
    return f'/give @s {base}[item_model="{ns}:{name}"]'


def next_number(root, base):
    try:
        d = read_json(where(root, f"minecraft/models/item/{base}.json"))
    except ValueError:
        return 1
    return 1 + max([int((o.get("predicate") or {}).get("custom_model_data", 0)) for o in d.get("overrides", []) if isinstance(o, dict)], default=0)


# ---------- checking ----------
def _model_refs(d):
    """(textures, models) a model file names."""
    tex = [v for v in (d.get("textures") or {}).values() if isinstance(v, str) and not v.startswith("#")] if isinstance(d.get("textures"), dict) else []
    mod = [d["parent"]] if isinstance(d.get("parent"), str) else []
    mod += [o["model"] for o in d.get("overrides") or [] if isinstance(o, dict) and isinstance(o.get("model"), str)]
    return tex, mod


def _item_models(v):
    if isinstance(v, dict):
        if str(v.get("type", "")).removeprefix("minecraft:") == "model" and isinstance(v.get("model"), str):
            yield v["model"]
        for x in v.values():
            yield from _item_models(x)
    elif isinstance(v, list):
        for x in v:
            yield from _item_models(x)


def check(root, game=None):
    """[(error|warn, file, message)]. Things the game itself has are only judged when `game` is open."""
    root, out, mine = Path(root), [], files(root)
    meta = read_meta(root)
    if meta is None:
        out.append(("error", "pack.mcmeta", _tr("Missing or broken pack.mcmeta: Minecraft will not show this pack.")))
    elif read_format(root) is None:
        out.append(("error", "pack.mcmeta", _tr("pack.mcmeta does not say its version.")))
    have = {n[len("assets/"):] for n in mine if n.startswith("assets/")}

    def ref(text, kind, ext):
        ns, _, p = text.rpartition(":")
        ns = ns or "minecraft"
        full = f"{ns}/{kind}/{p}{ext}"
        if full in have or p.startswith("builtin/") or (ns == "minecraft" and (game is None or full in game.names)):
            return None
        return full

    for n in mine:
        data = None
        if n.startswith("assets/") and not PATH.match(n):
            out.append(("error", n, _tr("File and folder names must be lowercase (a-z, 0-9, _ - .).")))
        if n.endswith((".json", ".mcmeta")) and n != "pack.mcmeta":
            try:
                data = json.loads((root / n).read_text(encoding="utf-8-sig"))
            except (ValueError, OSError) as e:
                out.append(("error", n, _tr("JSON error: {}").format(e)))
                continue
        parts = n.split("/")
        kind = parts[2] if len(parts) > 3 and parts[0] == "assets" else ""
        if n.endswith(".png"):
            with open(root / n, "rb") as f:
                size = png_size(f.read(32))
            if not size:
                out.append(("error", n, _tr("This is not a real PNG image (maybe only the name was changed).")))
            elif kind == "textures" and len(parts) > 4 and parts[3] in ("block", "item") and size[1] != size[0] and n + ".mcmeta" not in mine:
                out.append(("warn", n, _tr("{}x{} is not square and has no animation file (.mcmeta): it will look wrong.").format(*size)))
        elif n.endswith(".ogg"):
            with open(root / n, "rb") as f:
                if ogg_kind(f.read(400)) != "vorbis":
                    out.append(("error", n, _tr("Not an Ogg Vorbis sound: Minecraft will not play it.")))
        elif kind == "models" and isinstance(data, dict):
            tex, mod = _model_refs(data)
            out += [("error", n, _tr("Texture not found: {}").format(r)) for r in (ref(t, "textures", ".png") for t in tex) if r]
            out += [("error", n, _tr("Model not found: {}").format(r)) for r in (ref(m, "models", ".json") for m in mod) if r]
        elif kind == "items" and n.endswith(".json"):
            out += [("error", n, _tr("Model not found: {}").format(r)) for r in (ref(m, "models", ".json") for m in _item_models(data)) if r]
        elif len(parts) == 3 and parts[2] == "sounds.json" and isinstance(data, dict):
            for ev in data.values():
                for s in ev.get("sounds") or [] if isinstance(ev, dict) else []:
                    if isinstance(s, dict) and s.get("type") == "event":
                        continue
                    name = s.get("name", "") if isinstance(s, dict) else str(s)
                    ns, _, p = name.rpartition(":")
                    full = f"{ns or 'minecraft'}/sounds/{p}.ogg"
                    if full not in have and not (ns in ("", "minecraft") and (game is None or not game.objects or full in game.objects)):
                        out.append(("error", n, _tr("Sound not found: {}").format(full)))
    return out
