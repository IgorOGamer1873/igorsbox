"""Renames a function, another file, a folder or the namespace of a datapack, and everything that mentions it (no Qt).

plan() only looks; apply() writes. Each mention is either sure (the place says which kind of file it names) or not (a storage with the same
name, text written by hand, a resource pack): those are shown to the person and stay out unless they ask."""
import re
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import datapacks as dp, dphistory, valuecheck as V
from .json_hints import kind_for

TEXT = {".mcfunction", ".json", ".mcmeta", ".txt", ".md", ".snbt"}
EDGE = r"(?<![\w.:/\-])"
KINDS = {k[0]: k for k in dp.KINDS}


@dataclass
class Edit:
    file: str  # relative path, before the rename
    line: int
    start: int  # position in the file
    end: int
    new: str
    shown: str  # the line, to show to the person
    sure: bool
    why: str = ""


@dataclass
class Plan:
    moves: list = field(default_factory=list)  # [(old relative path, new relative path)]
    edits: list = field(default_factory=list)
    notes: list = field(default_factory=list)  # what the person should know


# ---------- what a path is ----------
def describe(root, path):
    """What can be renamed at a path: (kind, namespace, name, is a folder) or None. kind "namespace" for data/<ns>."""
    try:
        parts = Path(path).relative_to(root).parts
    except ValueError:
        return None
    if len(parts) < 2 or parts[0] != "data":
        return None
    ns = parts[1]
    if len(parts) == 2:
        return ("namespace", ns, ns, True) if Path(path).is_dir() else None
    for key, _label, plural, single, ext in sorted(dp.KINDS, key=lambda k: -len(k[3])):
        for d in (plural, single):
            seg = tuple(d.split("/"))
            if parts[2:2 + len(seg)] == seg and len(parts) > 2 + len(seg):
                name = "/".join(parts[2 + len(seg):])
                if Path(path).is_dir():
                    return key, ns, name, True
                if name.endswith(ext):
                    return key, ns, name[:-len(ext)], False
    return None


# ---------- which kind of thing a mention names ----------
LEFT = [("function", r"\bfunction\s+#?$"), ("function", r"\bschedule\s+clear\s+$"),
        ("loot_table", r"\bloot\s+$|\bfish\s+$|loot_?table\"?\s*[:=]\s*\\*[\"']?$|LootTable\"?\s*:\s*\\*[\"']?$|type=minecraft:loot_table"),
        ("predicate", r"\bpredicate\s+$|\bpredicate=!?$"),
        ("advancement", r"\b(?:only|from|through|until)\s+$|\badvancements=\{[^}]*$"),
        ("recipe", r"\brecipe\s+(?:give|take)\s+\S+\s+$"),
        ("item_modifier", r"\bitem\s+modify\s+.*\s$"),
        ("storage", r"\bstorage\s+$"), ("bossbar", r"\bbossbar\s+\w+\s+$")]
LEFT = [(k, re.compile(p)) for k, p in LEFT]
PACK_LEFT = re.compile(r"(?:item_model|asset_id|font|sprite|atlas|sound|camera_overlay|tooltip_style|texture|model)\"?\s*[:=]\s*\\*[\"']?$|\b(?:playsound|stopsound\s+\S+\s+\w+)\s+$")


def named_by(before):
    """Kind that the text to the left of an id asks for, or ""."""
    before = before[-400:]
    return next((k for k, rx in LEFT if rx.search(before)), "")


def json_spots(text):
    """[(start, end, path of keys)] of every string value; None when the file is not valid JSON."""
    try:
        root = V.parse(text, "json")[0]
    except (V.Bad, RecursionError):
        return None
    out = []

    def walk(n, path):
        if n.k == "obj":
            for k, kn, v in n.v:
                out.append((kn.a, kn.b, (*path, "<key>")))
                walk(v, (*path, k))
        elif n.k in ("list", "arr"):
            for x in n.v:
                walk(x, path)
        elif n.k == "str":
            out.append((n.a, n.b, path))

    walk(root, ())
    return out


def json_kind(file_kind, path, whole):
    """Kind of file that a JSON string names. whole: the string is only the id."""
    if not whole or not path:
        return ""
    key, owner = path[-1], path[-2] if len(path) > 1 else ""
    if file_kind and file_kind.startswith("tag_") and "values" in path:
        return file_kind.removeprefix("tag_") if file_kind == "tag_function" else file_kind
    if file_kind == "advancement":
        hit = {"function": "function", "loot": "loot_table", "recipes": "recipe", "parent": "advancement", "recipe": "recipe", "recipe_id": "recipe", "loot_table": "loot_table"}.get(key)
        if hit:
            return hit
    if file_kind in ("loot_table", "predicate", "item_modifier", "advancement"):
        if key in ("name", "value") and owner in ("entries", "children"):
            return "loot_table"
        if key == "name" and owner in ("conditions", "condition", "term", "terms", "predicate"):
            return "predicate"
        if key == "name" and owner in ("functions", "modifier", "modifiers"):
            return "item_modifier"
    if key in ("loot_table", "LootTable", "DeathLootTable"):
        return "loot_table"
    if key in ("function", "on_true", "run_function"):
        return "function"
    return ""


# ---------- planning ----------
def _files(root):
    for rel in dphistory.pack_files(root):
        if Path(rel).suffix.lower() in TEXT:
            try:
                yield rel, (Path(root) / rel).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue


def _edit(rel, text, a, b, new, sure, why=""):
    line = text.count("\n", 0, a)
    s = text.rfind("\n", 0, a) + 1
    e = text.find("\n", a)
    return Edit(rel, line + 1, a, b, new, text[s:e if e >= 0 else len(text)].strip()[:200], sure, why)


def plan(root, path, new_name):
    """Plan for giving a new name to the file, folder or namespace at `path`. new_name: without the extension; may have folders (a/b) for files."""
    root, path = Path(root), Path(path)
    info = describe(root, path)
    if not info:
        raise ValueError(_tr("This file is not a function or another datapack file that commands can mention."))
    kind, ns, old, is_dir = info
    if kind == "namespace":
        dp.check_names(new_name)
        if ns == "minecraft":
            raise ValueError(_tr("The minecraft folder changes things of the game itself, so its name cannot change."))
        return _plan_namespace(root, ns, new_name)
    dp.check_names(ns, new_name)
    if new_name == old:
        raise ValueError(_tr("That is already the name."))
    ext = "" if is_dir else KINDS[kind][4]
    base = path.relative_to(root).as_posix()[:-len(old + ext)]
    dest = base + new_name + ext
    if (root / dest).exists() and not _same(root / dest, path):
        raise ValueError(_tr("{} already exists.").format(dest))
    if is_dir and (new_name + "/").startswith(old + "/"):
        raise ValueError(_tr("A folder cannot go inside itself."))
    p = Plan(moves=[(base + old + ext, dest)])
    if ns == "minecraft" and kind.startswith("tag_") and not is_dir and old in ("load", "tick"):
        p.notes.append(_tr("Minecraft only runs the tags called load and tick: with another name, this one stops running by itself."))
    elif ns == "minecraft":
        p.notes.append(_tr("Files in the minecraft folder replace the ones of the game. With another name, this one stops doing that."))
    tail = "/" if is_dir else r"(?![\w./\-])"
    want = kind.removeprefix("tag_") if kind.startswith("tag_") else kind
    rx = re.compile(EDGE + r"(#?)" + re.escape(f"{ns}:{old}") + tail)
    other = _same_id(root, kind, ns, old, is_dir)
    for rel, text in _files(root):
        fk = kind_for(rel)
        spots = json_spots(text) if rel.endswith((".json", ".mcmeta")) else None
        for m in rx.finditer(text):
            tag = m.group(1) == "#"
            if tag != kind.startswith("tag_"):
                continue
            s = text.rfind("\n", 0, m.start()) + 1
            names, command = _context(text, m, spots, fk, s)
            if tag and names == want or tag and names in ("", "function") and want in ("function", "item", "block"):
                sure = names == want or not other
            elif names:
                sure = names == kind
                if not sure:
                    continue  # it names another kind of thing with the same id
            else:
                sure = command == "comment" and (kind == "function" or not other)
            p.edits.append(_edit(rel, text, m.start(), m.end(), m.group(1) + f"{ns}:{new_name}" + ("/" if is_dir else ""), sure,
                                 "" if sure else _tr("not sure it is this one")))
        if kind == "function" and rel.endswith(".mcfunction"):
            for m in re.finditer(rf"^\s*\$.*?\bfunction\s+#?({re.escape(ns)}:[a-z0-9_./\-]*\$\([^\n]*)", text, re.M):
                lead = m.group(1).split("$(")[0]
                if not (is_dir and lead.startswith(f"{ns}:{old}/")) and f"{ns}:{old}".startswith(lead):
                    p.notes.append(_tr("{} line {} builds the name of a function with $( ). Check by hand if it can be this one.").format(rel, text.count("\n", 0, m.start(1)) + 1))
    return p


def _same(a, b):
    """The same file with another letter case (Windows)."""
    try:
        return a.samefile(b)
    except OSError:
        return False


def _same_id(root, kind, ns, name, is_dir):
    """Is there another kind of file with this same id?"""
    if is_dir:
        return True
    for key, _l, plural, single, ext in dp.KINDS:
        if key != kind and key.startswith("tag_") == kind.startswith("tag_"):
            if any((Path(root) / "data" / ns / d / (name + ext)).is_file() for d in (plural, single)):
                return True
    return False


def _context(text, m, spots, file_kind, line_start):
    """-> (kind that this place names or "", "comment" | "command" | "")"""
    if spots is not None:
        at = next(((a, b, path) for a, b, path in spots if a <= m.start() < b), None)
        if at:
            whole = m.start() == at[0] + 1 and (m.end() == at[1] - 1 or m.group(0).endswith("/"))
            k = json_kind(file_kind, at[2], whole)
            if k or whole:
                return k, ""
            return named_by(text[at[0]:m.start()]), "command"
    before = text[line_start:m.start()]
    if before.lstrip().startswith("#"):
        return "", "comment"
    return named_by(before), "command"


def _plan_namespace(root, old, new):
    if (root / "data" / new).exists() and not _same(root / "data" / new, root / "data" / old):
        raise ValueError(_tr("This datapack already has a namespace called {}.").format(new))
    if new == old:
        raise ValueError(_tr("That is already the name."))
    p = Plan(moves=[(f"data/{old}", f"data/{new}")])
    rx = re.compile(EDGE + r"([#!]?)" + re.escape(old) + r":(?=[a-z0-9_./\-*]|\$\()")
    for rel, text in _files(root):
        spots = json_spots(text) if rel.endswith((".json", ".mcmeta")) else None
        for m in rx.finditer(text):
            s = text.rfind("\n", 0, m.start()) + 1
            before = text[s:m.start()]
            key = next((path[-1] for a, b, path in spots or () if a <= m.start() < b and path), "")
            why = ""
            if PACK_LEFT.search(before[-200:]) or key in ("sound", "sound_id", "font", "item_model", "asset_id", "texture", "model", "sprite"):
                why = _tr("it comes from a resource pack, which keeps its own name")
            elif re.match(r"\s*(?:say|me|msg|tell|w|teammsg|tm)\s", before) and not before.lstrip().startswith("#"):
                why = _tr("it is text of a message")
            p.edits.append(_edit(rel, text, m.start(), m.end(), f"{m.group(1)}{new}:", not why, why))
    p.notes.append(_tr("Worlds that already use this datapack keep what was saved with the old name: advancements that were earned, storages, bossbars and items already in the world."))
    return p


# ---------- doing it ----------
def apply(root, p, chosen=None):
    """Write the edits (all the sure ones, or `chosen`) and move the files. The state before becomes a version in the history. -> (edits made, that version)"""
    root = Path(root)
    edits = [e for e in p.edits if e.sure] if chosen is None else list(chosen)
    by_file = {}
    for e in edits:
        by_file.setdefault(e.file, []).append(e)
    new = {}
    for rel, es in by_file.items():
        data = (root / rel).read_bytes().decode("utf-8")
        for e in sorted(es, key=lambda e: e.start, reverse=True):
            data = data[:e.start] + e.new + data[e.end:]
        new[rel] = data.encode("utf-8")
    kept = dphistory.save(root, "before", _tr("Before renaming {} to {}").format(*(Path(x).name for x in p.moves[0])))
    for rel, data in new.items():
        dphistory._write(root / rel, data)
    for old, dest in p.moves:
        (root / dest).parent.mkdir(parents=True, exist_ok=True)
        (root / old).rename(root / dest)
        d = (root / old).parent
        while d != root / "data" and d.is_dir() and not any(d.iterdir()) and d.parent != root / "data":  # folders left empty by a move to another one
            d.rmdir()
            d = d.parent
    return len(edits), kept
