"""Datapack logic: pack formats, templates, validation, worlds, zip export (no Qt)."""
import json
import re
import shutil
import zipfile
from pathlib import Path

from .i18n import _tr
from . import paths

NAME_RE = re.compile(r"^[a-z0-9_.\-]+$")
PATH_RE = re.compile(r"^[a-z0-9_.\-/]+$")
MIN_MAX_FROM = 82
TYPED_LOOT_FROM = 121  # 26.3: loot conditions and functions are named by "type"
SINGULAR_FROM = 45  # registry folders became singular in 1.21 (pack_format 45+)

# (first version, last version, data pack format)
_TABLE = [((1, 13, 0), (1, 14, 4), 4), ((1, 15, 0), (1, 16, 1), 5), ((1, 16, 2), (1, 16, 5), 6),
          ((1, 17, 0), (1, 17, 1), 7), ((1, 18, 0), (1, 18, 1), 8), ((1, 18, 2), (1, 18, 2), 9),
          ((1, 19, 0), (1, 19, 3), 10), ((1, 19, 4), (1, 19, 4), 12), ((1, 20, 0), (1, 20, 1), 15),
          ((1, 20, 2), (1, 20, 2), 18), ((1, 20, 3), (1, 20, 4), 26), ((1, 20, 5), (1, 20, 6), 41),
          ((1, 21, 0), (1, 21, 1), 48), ((1, 21, 2), (1, 21, 3), 57), ((1, 21, 4), (1, 21, 4), 61),
          ((1, 21, 5), (1, 21, 5), 71), ((1, 21, 6), (1, 21, 6), 80), ((1, 21, 7), (1, 21, 8), 81),
          ((1, 21, 9), (1, 21, 10), 88)]
COMMON_VERSIONS = ["1.21.8", "1.21.4", "1.21.1", "1.20.6", "1.20.4", "1.20.1", "1.19.4", "1.18.2", "1.17.1",
                   "1.16.5", "1.15.2", "1.14.4", "1.13.2"]

# key, label, plural folder, singular folder, extension
KINDS = [("function", _tr("Function (.mcfunction)"), "functions", "function", ".mcfunction"),
         ("advancement", _tr("Advancement"), "advancements", "advancement", ".json"),
         ("recipe", _tr("Recipe (shaped crafting)"), "recipes", "recipe", ".json"),
         ("loot_table", _tr("Loot table"), "loot_tables", "loot_table", ".json"),
         ("predicate", _tr("Predicate"), "predicates", "predicate", ".json"),
         ("item_modifier", _tr("Item modifier"), "item_modifiers", "item_modifier", ".json"),
         ("tag_function", _tr("Function tag"), "tags/functions", "tags/function", ".json"),
         ("tag_item", _tr("Item tag"), "tags/items", "tags/item", ".json"),
         ("tag_block", _tr("Block tag"), "tags/blocks", "tags/block", ".json")]
# found in the datapack for the suggestions, but with no "New file" of their own: the creators make them
MORE_KINDS = [(k.rpartition("/")[2], k, k, k, ".json") for k in ("enchantment", "dialog", "villager_trade", "worldgen/biome", "worldgen/structure", "dimension")]
LOAD_TICK = ("load_tick", _tr("Load & tick setup (load.mcfunction + tick.mcfunction)"))
_TOP = {"advancements": "advancement", "recipes": "recipe", "loot_tables": "loot_table", "predicates": "predicate",
        "item_modifiers": "item_modifier", "functions": "function", "structures": "structure"}
_TAGS = {"functions": "function", "items": "item", "blocks": "block", "entity_types": "entity_type",
         "fluids": "fluid", "game_events": "game_event"}


def singular(fmt):
    return fmt >= SINGULAR_FROM


def parse_mc(mc):
    m = re.match(r"^1\.(\d+)(?:\.(\d+))?$", mc.strip())
    return (1, int(m.group(1)), int(m.group(2) or 0)) if m else None


def table_format(mc):
    v = parse_mc(mc)
    return next((f for lo, hi, f in _TABLE if v and lo <= v <= hi), None)


def jar_format(mc):
    """Read the data pack format from the downloaded game jar (stays correct for new versions)."""
    try:
        with zipfile.ZipFile(paths.VERSIONS / mc / f"{mc}.jar") as z:
            pv = json.loads(z.read("version.json")).get("pack_version")
    except Exception:  # noqa: BLE001
        return None
    if isinstance(pv, dict):
        pv = pv.get("data") or pv.get("data_major")
    return int(pv) if isinstance(pv, (int, float)) and pv > 0 else None


def dynamic_format(mc):
    """Pack formats learned online (cmdtree.fetch_versions), so new Minecraft versions work without an update."""
    try:
        v = json.loads((paths.CACHE / "mcdata" / "formats.json").read_text()).get(mc)
        return int(v) if v else None
    except Exception:  # noqa: BLE001
        return None


def format_for_mc(mc):
    return jar_format(mc) or dynamic_format(mc) or table_format(mc)


def read_format(root):
    try:
        pack = json.loads((Path(root) / "pack.mcmeta").read_text(encoding="utf-8"))["pack"]
        v = pack.get("pack_format", pack.get("min_format"))
        v = v[0] if isinstance(v, list) else v
        return int(v)
    except Exception:  # noqa: BLE001
        return None


def folder(kind, fmt):
    k = next(x for x in KINDS if x[0] == kind)
    return k[3] if singular(fmt) else k[2]


def find_id(root, rid, before=""):
    """Files of the datapack for an id like ns:path or #ns:path (tags). before: text to its left, which may name the kind ("function ", "loot ")."""
    tag = rid.startswith("#")
    ns, _, path = rid.lstrip("#").partition(":")
    base, hits = Path(root) / "data" / ns, []
    for key, _label, plural, single, ext in KINDS:
        if key.startswith("tag_") != tag:
            continue
        word = key.removeprefix("tag_").split("_")[0]
        for d in (single, plural):
            f = base / d / (path + ext)
            if f.is_file() and base.resolve() in f.resolve().parents:
                hits.append((word not in before, f))
    return [f for _far, f in sorted(hits, key=lambda h: h[0])]


def kind_choices():
    return [(k[0], k[1]) for k in KINDS] + [LOAD_TICK]


def rel_path(kind, ns, name, fmt):
    ext = next(x for x in KINDS if x[0] == kind)[4]
    return f"data/{ns}/{folder(kind, fmt)}/{name}{ext}"


def _dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def template(kind, ns, name, fmt):
    if kind == "function":
        return f"# {ns}:{name}\nsay Hello from {ns}!\n"
    if kind == "advancement":
        icon = {"id" if fmt >= 41 else "item": "minecraft:diamond"}
        return _dump({"display": {"icon": icon, "title": _tr('My advancement'), "description": _tr('Describe it here'),
                                  "frame": "task", "show_toast": True, "announce_to_chat": True,
                                  "background": "minecraft:gui/advancements/backgrounds/stone" if fmt >= 71 else
                                  "minecraft:textures/gui/advancements/backgrounds/stone.png"},
                      "criteria": {"requirement": {"trigger": "minecraft:tick"}}})
    if kind == "recipe":
        stick = "minecraft:stick" if fmt >= 57 else {"item": "minecraft:stick"}
        result = {"id" if fmt >= 41 else "item": "minecraft:diamond", "count": 1}
        return _dump({"type": "minecraft:crafting_shaped", "category": "misc", "pattern": ["###", "# #", "###"],
                      "key": {"#": stick}, "result": result})
    if kind == "loot_table":
        return _dump({"type": "minecraft:block", "pools": [{"rolls": 1, "entries": [
            {"type": "minecraft:item", "name": "minecraft:diamond"}]}]})
    if kind == "predicate":
        return _dump({"type" if fmt >= TYPED_LOOT_FROM else "condition": "minecraft:random_chance", "chance": 0.5})
    if kind == "item_modifier":
        return _dump({"type" if fmt >= TYPED_LOOT_FROM else "function": "minecraft:set_count", "count": 1})
    if kind == "tag_function":
        return _dump({"values": [f"{ns}:{name}"]})
    if kind == "tag_item":
        return _dump({"values": ["minecraft:diamond"]})
    if kind == "tag_block":
        return _dump({"values": ["minecraft:stone"]})
    raise ValueError(_tr('Unknown kind: {}').format(kind))


def check_names(ns, name=None):
    if not NAME_RE.match(ns or ""):
        raise ValueError(_tr('Namespace may only use lowercase letters, numbers, _ - and .'))
    if name is not None and (not PATH_RE.match(name) or name.startswith("/") or name.endswith("/") or "//" in name
                             or ".." in name.split("/")):
        raise ValueError(_tr('Name may only use lowercase letters, numbers, _ - . and / (for sub-folders).'))


def create_file(root, kind, ns, name, fmt):
    check_names(ns, name)
    rel = rel_path(kind, ns, name, fmt)
    dest = Path(root) / rel
    if dest.exists():
        raise FileExistsError(_tr('{} already exists.').format(rel))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(template(kind, ns, name, fmt), encoding="utf-8")
    return dest


def create_load_tick(root, ns, fmt):
    check_names(ns)
    root = Path(root)
    made = []
    fn_dir = root / "data" / ns / folder("function", fmt)
    tag_dir = root / "data" / "minecraft" / folder("tag_function", fmt)
    fn_dir.mkdir(parents=True, exist_ok=True)
    tag_dir.mkdir(parents=True, exist_ok=True)
    for name, text in (("load", f"# Runs when the datapack loads (and on /reload)\nsay {ns} loaded\n"),
                       ("tick", "# Runs every game tick (20 times per second)\n")):
        f = fn_dir / f"{name}.mcfunction"
        if not f.exists():
            f.write_text(text, encoding="utf-8")
            made.append(f)
        tag = tag_dir / f"{name}.json"
        try:
            data = json.loads(tag.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            data = {"values": []}
        if f"{ns}:{name}" not in data.setdefault("values", []):
            data["values"].append(f"{ns}:{name}")
            tag.write_text(_dump(data), encoding="utf-8")
            made.append(tag)
    return made


def pack_meta(fmt, desc):
    """From 1.21.9 (format 82+) Minecraft wants min_format/max_format instead of pack_format."""
    return {"min_format": fmt, "max_format": fmt, "description": desc} if fmt >= MIN_MAX_FROM else {"pack_format": fmt, "description": desc}


def create_pack(parent, name, desc, fmt, ns):
    name = name.strip()
    if not name or any(c in name for c in '/\\:*?"<>|') or name in (".", ".."):
        raise ValueError(_tr('Pick a simple folder name for the datapack.'))
    check_names(ns)
    if int(fmt) < 1:
        raise ValueError(_tr('Pack format must be a positive number.'))
    dest = Path(parent) / name
    if dest.exists():
        raise FileExistsError(_tr('“{}” already exists in that folder.').format(name))
    (dest / "data" / ns / folder("function", int(fmt))).mkdir(parents=True)
    (dest / "pack.mcmeta").write_text(_dump({"pack": pack_meta(int(fmt), desc)}), encoding="utf-8")
    return dest


def detect_namespace(root, fallback=""):
    """The datapack's own namespace: its single non-minecraft folder under data/ (None if there are several)."""
    own = [n for n in namespaces(root) if n != "minecraft"]
    if len(own) > 1:
        return None
    return own[0] if own else (re.sub(r"[^a-z0-9_.\-]+", "_", (fallback or Path(root).name).lower()).strip("_") or "pack")


def has_load_tick(root, fmt):
    return all((Path(root) / "data" / "minecraft" / folder("tag_function", fmt) / f"{n}.json").exists() for n in ("load", "tick"))


def namespaces(root):
    d = Path(root) / "data"
    return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.is_dir() else []


def json_error(text):
    if not text.strip():
        return (1, 1, _tr('Empty file'))
    try:
        json.loads(text)
    except json.JSONDecodeError as e:
        return (e.lineno, e.colno, e.msg)
    return None


def pretty(text):
    return json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n"


def validate(root, engine=None):
    """List of (level, relative path, message)."""
    root, out = Path(root), []
    meta = root / "pack.mcmeta"
    if not meta.exists():
        return [("error", "pack.mcmeta", _tr('Missing pack.mcmeta (the datapack will not be detected).'))]
    try:
        pack = json.loads(meta.read_text(encoding="utf-8")).get("pack")
        if not isinstance(pack, dict):
            raise ValueError(_tr('needs a “pack” object'))
        if read_format(root) is None:
            out.append(("error", "pack.mcmeta", _tr('pack.pack_format must be a number.')))
        if not pack.get("description"):
            out.append(("warn", "pack.mcmeta", _tr('No description set.')))
    except (ValueError, OSError) as e:
        return [("error", "pack.mcmeta", _tr('Invalid pack.mcmeta: {}').format(e))]
    fmt = read_format(root) or 48
    data = root / "data"
    if not data.is_dir():
        out.append(("warn", "data", _tr('There is no data/ folder yet.')))
        return out
    for f in sorted(data.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if ".git" in f.relative_to(root).parts:
            continue
        if f.is_file():
            if not PATH_RE.match(f.relative_to(data).as_posix()):
                out.append(("error", rel, _tr('File and folder names must be lowercase (a-z, 0-9, _ - .).')))
            if f.suffix == ".mcfunction":
                from . import completions
                try:
                    text = f.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    text = ""
                for ln, _c0, _c1, level, msg in (engine or completions.default_engine()).lint(text):
                    out.append((level, rel, _tr('line {}: {}').format(ln + 1, msg)))
            if f.suffix in (".json", ".mcmeta"):
                text = ""
                try:
                    text = f.read_text(encoding="utf-8")
                    err = json_error(text)
                except (UnicodeDecodeError, OSError):
                    err = (1, 1, _tr('Not valid UTF-8 text'))
                if err:
                    out.append(("error", rel, _tr('JSON error at line {}, column {}: {}').format(err[0], err[1], err[2])))
                elif engine:
                    from . import json_hints
                    for ln, _c0, _c1, level, msg in engine.lint_json(json_hints.kind_for(rel), text):
                        out.append((level, rel, _tr('line {}: {}').format(ln + 1, msg)))
    for ns in (p for p in data.iterdir() if p.is_dir()):
        for sub in (p for p in ns.iterdir() if p.is_dir()):
            rel = sub.relative_to(root).as_posix()
            if singular(fmt) and sub.name in _TOP:
                out.append(("warn", rel, _tr('“{}” was renamed to “{}” in 1.21 (pack_format {}+).').format(sub.name, _TOP[sub.name], SINGULAR_FROM)))
            if not singular(fmt) and sub.name in _TOP.values():
                out.append(("warn", rel, _tr('Before 1.21 this folder is called “{}”.').format(next(k for k, v in _TOP.items() if v == sub.name))))
            if sub.name == "tags":
                for t in (p for p in sub.iterdir() if p.is_dir()):
                    trel = t.relative_to(root).as_posix()
                    if singular(fmt) and t.name in _TAGS:
                        out.append(("warn", trel, _tr('“tags/{}” was renamed to “tags/{}” in 1.21.').format(t.name, _TAGS[t.name])))
                    if not singular(fmt) and t.name in _TAGS.values():
                        out.append(("warn", trel, _tr('Before 1.21 tag folders use the plural name.')))
    return out


def worlds(game_dir):
    saves = Path(game_dir) / "saves"
    return [d for d in sorted(saves.iterdir()) if (d / "level.dat").exists()] if saves.is_dir() else []


def world_packs(world):
    dp = Path(world) / "datapacks"
    return [d for d in sorted(dp.iterdir()) if d.is_dir() and (d / "pack.mcmeta").exists()] if dp.is_dir() else []


def install(pack, world):
    dest = Path(world) / "datapacks" / Path(pack).name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(pack, dest, ignore=shutil.ignore_patterns(".git*"))
    return dest


def export_zip(pack, zip_path, extra=None):
    """Zip a datapack. extra = {name: bytes} adds files that are not in the folder (e.g. pack.png)."""
    pack = Path(pack)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (extra or {}).items():
            z.writestr(name, data)
        for f in sorted(pack.rglob("*")):
            rel = f.relative_to(pack)
            if f.is_file() and ".git" not in rel.parts:
                z.write(f, rel.as_posix())
