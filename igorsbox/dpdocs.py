"""What is under the mouse in the Datapack Editor: finds the command, selector, component, id or JSON key at a position and explains it (no Qt)."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .i18n import _tr
from . import cmdtree, completions as C, datapacks as dp, dpdocdata as D, dpmap, valuecheck as V

WORD = re.compile(r"#?[A-Za-z0-9_.\-]+(?::[A-Za-z0-9_./\-]+)?")
SUBS = {"align", "anchored", "as", "at", "facing", "if", "in", "on", "positioned", "rotated", "run", "store", "summon", "unless"}
TABLES = {"mob_effect": (D.EFFECTS, _tr("effect")), "enchantment": (D.ENCHANTMENTS, _tr("enchantment")), "attribute": (D.ATTRIBUTES, _tr("attribute")),
          "game_rule": (D.GAMERULES, _tr("game rule"))}
PARSER_REG = {"minecraft:mob_effect": "mob_effect"}
KIND_NAME = {"function": _tr("function"), "advancement": _tr("advancement"), "recipe": _tr("recipe"), "loot_table": _tr("loot table"),
             "predicate": _tr("predicate"), "item_modifier": _tr("item modifier"), "tag_function": _tr("function tag"), "tag_item": _tr("item tag"),
             "tag_block": _tr("block tag")}


@dataclass
class Doc:
    title: str
    what: str  # "command", "component"…
    text: str
    example: str = ""
    a: int = 0  # columns in the line
    b: int = 0
    opens: bool = False  # F12 opens it


# ---------- examples ----------
_good = {}


def example(eng, options, before="", after=""):
    """The first example that this version of the game accepts, or "" when none does."""
    for x in options:
        if not eng.tree:
            return x
        key = (eng.data_version, x)
        if key not in _good:
            _good[key] = not any(p[3] == "error" for p in cmdtree.lint(eng, before + x + after))
        if _good[key]:
            return x
    return ""


def command(eng, key, a, b):
    text, ex = D.COMMANDS[key]
    return Doc(key, _tr("command"), text, example(eng, ex), a, b)


def component(eng, name, a, b):
    short = name.removeprefix("minecraft:")
    hit = D.COMPONENTS.get(short)
    if not hit and "/" in short:  # cat/variant, sheep/color…: one for each animal
        return Doc(short, _tr("item component"), _tr("How the animal that comes out of this item looks or sounds (spawn egg, bucket)."), "", a, b)
    if not hit:
        return None
    return Doc(name.removeprefix("minecraft:"), _tr("item component"), hit[0], example(eng, hit[1], "give @s "), a, b)


def from_table(reg, word, a, b):
    table, what = TABLES[reg]
    k = word.removeprefix("minecraft:").removeprefix("generic.").removeprefix("player.").removeprefix("zombie.")
    return Doc(k, what, table[k], "", a, b) if k in table else None


# ---------- things of the open datapack ----------
def head_comment(text):
    """The comment at the top of a function: what its author wrote about it."""
    out = []
    for ln in text.split("\n"):
        s = ln.strip()
        if not s.startswith("#"):
            if s or out:
                break
            continue
        s = s.lstrip("#>@ ").strip()
        if s and re.search(r"\w", s):
            out.append(s)
    return " ".join(out)[:300]


def project_map(proj):
    """Who calls whom, built once after each save (ProjectIndex.refresh forgets it)."""
    if getattr(proj, "map", None) is None:
        proj.map = dpmap.build(proj.root)
    return proj.map


def of_project(eng, rid, before, a, b):
    """A file of this datapack that an id names."""
    proj = eng.project
    if not proj.root:
        return None
    rid = rid if ":" in rid else dpmap.full(rid)
    hits = dp.find_id(proj.root, rid, before)
    if not hits:
        return None
    f = hits[0]
    rel = f.relative_to(proj.root).as_posix()
    from .json_hints import kind_for
    kind = "function" if f.suffix == ".mcfunction" else kind_for(rel)
    bits = []
    try:
        text = f.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        text = ""
    if kind == "function":
        said = head_comment(text)
        bits += [said if said[-1] in ".!?…" else said + "."] if said else []
        bits.append(_tr("{} command(s).").format(sum(1 for _ in dpmap.lines_of(text))))
        args = sorted(set(re.findall(r"\$\((\w+)\)", text)))
        if args:
            bits.append(_tr("Needs these arguments: {}.").format(", ".join(args)))
    if kind in ("function", "tag_function"):
        m = project_map(proj)
        who = list(dict.fromkeys(c.target for c in m.used_by.get(rid, [])))
        bits.append(_tr("Called by: {}.").format(", ".join(who[:4]) + (" …" if len(who) > 4 else "")) if who else _tr("Nothing in this datapack calls it."))
    if kind and kind.startswith("tag_"):
        try:
            vals = [v.get("id", "") if isinstance(v, dict) else str(v) for v in json.loads(text).get("values", [])]
            bits.append(_tr("Has: {}.").format(", ".join(vals[:6]) + (" …" if len(vals) > 6 else "")))
        except (ValueError, AttributeError):
            pass
    if kind == "advancement":
        try:
            d = json.loads(text).get("display") or {}
            names = [x.get("text", "") if isinstance(x, dict) else x for x in (d.get("title"), d.get("description")) if x]
            bits.append(" — ".join(str(x) for x in names if x))
        except (ValueError, AttributeError):
            pass
    return Doc(rid, KIND_NAME.get(kind, _tr("file")), " ".join(x for x in bits if x), "", a, b, True)


def objective(eng, name, a, b):
    proj = eng.project
    if not proj.root or name not in proj.objectives:
        return None
    m = project_map(proj)
    rx = re.compile(rf"scoreboard\s+objectives\s+add\s+{re.escape(name)}\s+(\S+)")
    for fid, rel in m.functions.items():
        try:
            hit = rx.search((Path(proj.root) / rel).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError):
            continue
        if hit:
            return Doc(name, _tr("objective"), _tr("Created in {}. It counts: {}.").format(fid, hit.group(1)), "", a, b)
    return None


# ---------- functions ----------
def logical(text, line0, col):
    """The whole command when it is continued with \\ at the end of lines -> (command, column in it, shift to the physical column)."""
    lines = text.split("\n")
    first = line0
    while first > 0 and lines[first - 1].rstrip().endswith("\\"):
        first -= 1
    buf = ""
    for i in range(first, line0):
        buf += lines[i].rstrip()[:-1] if i == first else lines[i].strip()[:-1]
    if first == line0:
        return lines[line0], col, 0
    cur = lines[line0]
    lead = len(cur) - len(cur.lstrip())
    return buf + cur.lstrip(), len(buf) + col - lead, lead - len(buf)


def in_function(eng, text, line0, col):
    lines = text.split("\n")
    if not 0 <= line0 < len(lines) or col > len(lines[line0]):
        return None
    s, col, shift = logical(text, line0, col)
    body = s.lstrip()
    off = len(s) - len(body)
    if not body or body[0] == "#":
        return None
    cut = 1 if body[0] in "$/" else 0
    body, off = body[cut:], off + cut
    col -= off
    doc = _in_command(eng, body, col)
    if doc:
        doc.a, doc.b = doc.a + off + shift, doc.b + off + shift
    return doc


def _in_command(eng, body, col):
    states, words, start = [(eng.tree.root, 0)] if eng.tree else [], [], True
    for tok, a, b in cmdtree.spans(body):
        if states:
            literal = any(c.kind == "literal" and n == tok for node, rem in states if rem == 0 for n, c in eng.tree.kids(node).items())
            states, matched = cmdtree.advance(eng.tree, states, tok)
        else:
            matched, literal = [], start or " ".join(words + [tok]) in D.COMMANDS
        if literal:
            if words[:1] == ["execute"] and tok in SUBS:
                words = ["execute", tok]
            elif words[-1:] == ["run"] and words[0] in ("execute", "return"):
                words = [tok]
            else:
                words = words + [tok]
        start = False
        if a <= col < b or (col == b and b == len(body)):
            if literal:
                key = " ".join(words)
                if words[0] == "gamerule" and len(words) == 2:  # in the command tree each rule is a word of its own
                    return from_table("game_rule", tok, a, b)
                return command(eng, key, a, b) if key in D.COMMANDS else None
            return _in_value(eng, body, tok, a, col - a, matched)
        if words[-1:] == ["run"]:
            start = True
    return None


def _in_value(eng, body, tok, at, col, nodes):
    """Inside one argument. col: column inside the token."""
    if tok.startswith("@") and col <= 1:
        hit = D.SELECTORS.get(tok[:2])
        return hit and Doc(tok[:2], _tr("selector"), hit[0], example(eng, hit[1], "execute as ", " run say x"), at, at + 2)
    m = next((m for m in WORD.finditer(tok) if m.start() <= col < m.end()), None)
    if not m:
        return None
    w, a, b = m.group(0), at + m.start(), at + m.end()
    num = re.fullmatch(r"([a-z0-9_.\-]+):[\d.]+\w?", w)
    if num and tok[:1] != "@" and "{" in tok[:m.start()]:  # {sharpness:5} is a name and a number, not an id
        w, b = num.group(1), a + len(num.group(1))
    after, left = tok[b - at:].lstrip(), tok[:m.start()].rstrip()
    depth = _depth(tok, m.start())
    if after[:1] in ("=", "~") and depth == 1:
        if tok.startswith("@") and w in D.SELECTOR_KEYS:
            hit = D.SELECTOR_KEYS[w]
            return Doc(w, _tr("selector option"), hit[0], example(eng, hit[1], "execute as ", " run say x"), a, b)
        if not tok.startswith("@") and re.match(r"[#\w:./*\-]+\[", tok):
            return component(eng, w, a, b)
    if after[:1] in ("=", ":") and tok.startswith("@") and re.search(r"scores=\{[^}]*$", left):
        return objective(eng, w, a, b)
    owner = _component_at(tok, m.start())
    if owner in ("enchantments", "stored_enchantments"):
        return from_table("enchantment", w, a, b)
    if owner in ("potion_contents", "suspicious_stew_effects", "consumable", "death_protection") and w.removeprefix("minecraft:") in D.EFFECTS and re.search(r"id\"?:\s*\"?$", left):
        return from_table("mob_effect", w, a, b)
    if owner == "attribute_modifiers" and re.search(r"type\"?:\s*\"?$", left):
        return from_table("attribute", w, a, b)
    for n in nodes:
        reg = (n.props.get("registry") or "").removeprefix("minecraft:") or PARSER_REG.get(n.parser)
        if reg in TABLES and not depth:
            return from_table(reg, w, a, b)
        if n.parser == "minecraft:objective":
            return objective(eng, w, a, b)
    if ":" in w or any(n.parser == "minecraft:function" for n in nodes):
        return of_project(eng, w, body[:a], a, b)
    return None


def _depth(s, i):
    d, q = 0, ""
    for k, c in enumerate(s[:i]):
        if q:
            if c == q and s[k - 1] != "\\":
                q = ""
        elif c in "\"'":
            q = c
        elif c in "[{":
            d += 1
        elif c in "]}":
            d -= 1
    return d


def _component_at(tok, i):
    """Name of the component (item[name=…]) whose value has the position i."""
    m = re.match(r"[#\w:./*\-]+\[", tok)
    if not m or tok.startswith("@"):
        return ""
    last, q, d = m.end(), "", 0
    for k in range(m.end(), i):
        c = tok[k]
        if q:
            q = "" if c == q and tok[k - 1] != "\\" else q
        elif c in "\"'":
            q = c
        elif c in "[{":
            d += 1
        elif c in "]}":
            d -= 1
        elif c == "," and d == 0:
            last = k + 1
    h = re.match(r"\s*!?([\w:/]+)\s*[=~]", tok[last:i + 1])
    return h.group(1).removeprefix("minecraft:") if h else ""


# ---------- JSON files ----------
GROUP = {"advancement": "advancement", "recipe": "recipe", "loot_table": "loot", "predicate": "loot", "item_modifier": "loot",
         "tag_function": "tag", "tag_item": "tag", "tag_block": "tag"}


def in_json(eng, kind, text, line0, col):
    group = GROUP.get(kind)
    lines = text.split("\n")
    if not group or not 0 <= line0 < len(lines) or col > len(lines[line0]):
        return None
    start = sum(len(x) + 1 for x in lines[:line0])
    try:
        root = V.parse(text, "json")[0]
    except (V.Bad, RecursionError):
        return None
    found = _find(root, start + col, [])
    if not found:
        return None
    path, node, is_key = found
    word, a, b = node.v, node.a - start + 1, node.b - start - 1
    bare = word.removeprefix("minecraft:") if isinstance(word, str) else ""
    if is_key:
        if len(path) > 1 and path[-2] == "components":
            return component(eng, word, a, b)
        if len(path) > 1 and path[-2] in ("enchantments", "stored_enchantments", "levels"):
            return from_table("enchantment", word, a, b)
        hit = D.JSON_KEYS.get(f"{group}:{word}")
        return Doc(word, _tr("key"), hit, "", a, b) if hit else None
    if node.k != "str" or not bare:
        return None
    key = path[-1] if path else ""
    names = [p for p in path if p]
    owner = names[-2] if len(names) > 1 else ""
    if key == "trigger":
        return _plain(D.TRIGGERS, bare, _tr("trigger"), a, b)
    if key == "condition" or (key == "type" and (owner in ("condition", "conditions", "term", "terms") or (kind == "predicate" and not owner))):
        return _plain(D.CONDITIONS, bare, _tr("condition"), a, b)
    if (key == "function" and group == "loot") or (key == "type" and (owner in ("modifier", "functions") or (kind == "item_modifier" and not owner))):
        return _plain(D.LOOT_FUNCTIONS, bare, _tr("change to the item"), a, b)
    if key == "type" and owner in ("entries", "children"):
        return _plain(D.ENTRIES, bare, _tr("loot entry"), a, b)
    if key == "type" and kind == "recipe" and not owner:
        return _plain(D.RECIPES, bare, _tr("recipe"), a, b)
    if key in ("effect", "effects", "potion") and bare in D.EFFECTS:
        return from_table("mob_effect", word, a, b)
    if key in ("enchantment", "enchantments") and bare in D.ENCHANTMENTS:
        return from_table("enchantment", word, a, b)
    if ":" in word:
        hint = {"function": "function ", "parent": "advancement ", "loot": "loot ", "recipes": "recipe "}.get(key, "loot " if owner in ("entries", "children") else "")
        return of_project(eng, word, hint, a, b)
    return None


def _plain(table, word, what, a, b):
    return Doc(word, what, table[word], "", a, b) if word in table else None


def _find(n, pos, path):
    """-> (path of keys, node, it is a key) for the string at pos. Lists do not add to the path."""
    if not n.a <= pos < n.b:
        return None
    if n.k == "obj":
        for k, kn, v in n.v:
            if kn.a <= pos < kn.b:
                return path + [k], kn, True
            if v.a <= pos < v.b:
                return _find(v, pos, path + [k])
        return None
    if n.k in ("list", "arr"):
        return next((r for x in n.v if (r := _find(x, pos, path))), None)
    return path, n, False


def at(eng, mode, kind, text, line0, col):
    """Doc of what is at a position, or None. mode: "function" | "json"; kind: the kind of JSON file."""
    if mode == "function":
        return in_function(eng, text, line0, col)
    if mode == "json":
        return in_json(eng, kind, text, line0, col)
    return None
