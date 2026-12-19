"""The official command tree of a Minecraft version (Mojang's data generator, published by Spyglass / mcmeta):
version-exact suggestions plus a real command checker, with an offline cache."""
import difflib
import json
import re
import time

from . import completions as C, paths
from .core import S

API = "https://api.spyglassmc.com/mcje"
RAW = "https://raw.githubusercontent.com/misode/mcmeta"
CDN = "https://cdn.jsdelivr.net/gh/misode/mcmeta@"
DIR = paths.CACHE / "mcdata"
TTL = 7 * 86400


# ---------- downloading (several sources, cached on disk) ----------
def _fetch_json(urls, name, ttl, check):
    f = DIR / name
    if f.exists() and time.time() - f.stat().st_mtime < ttl:
        try:
            return json.loads(f.read_text())
        except ValueError:
            pass
    last = None
    for u in urls:
        try:
            r = S.get(u, timeout=(10, 60))
            r.raise_for_status()
            data = r.json()
            if not check(data):
                raise ValueError("unexpected format")
            DIR.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(data))
            return data
        except Exception as e:  # noqa: BLE001
            last = e
    if f.exists():  # offline: an old copy is better than nothing
        return json.loads(f.read_text())
    raise RuntimeError(f"could not download {name}: {last}")


def fetch_versions():
    """[{id, type, format}] with each version's data pack format; also feeds datapacks.dynamic_format."""
    d = _fetch_json([f"{API}/versions"], "versions.json", 86400, lambda x: isinstance(x, list) and x)
    out = []
    for v in d:
        pv = v.get("data_pack_version", v.get("data_pack_format"))
        if isinstance(pv, dict):
            pv = pv.get("major", pv.get("data"))
        out.append({"id": v.get("id") or v.get("name"), "type": v.get("type", "release"),
                    "format": int(pv) if isinstance(pv, (int, float)) else None})
    (DIR / "formats.json").write_text(json.dumps({v["id"]: v["format"] for v in out if v["id"] and v["format"]}))
    return out


def resolve_version(fmt):
    try:
        rel = [v for v in fetch_versions() if v["type"] == "release"]
    except Exception:  # noqa: BLE001
        rel = []
    hit = next((v for v in rel if fmt and v["format"] == fmt), None)
    return hit["id"] if hit else (rel[0]["id"] if rel else None)


def fetch_bundle(fmt):
    """{'version', 'commands', 'registries'} (whatever could be downloaded)."""
    ver = resolve_version(fmt)
    ref = f"{ver}-summary" if ver else "summary"
    out, errs = {"version": ver or "latest"}, []
    checks = {"commands": lambda x: isinstance(x, dict) and "children" in x, "registries": lambda x: isinstance(x, dict) and x}
    for kind in ("commands", "registries"):
        urls = ([f"{API}/versions/{ver}/{kind}"] if ver else []) + [
            f"{RAW}/{ref}/{kind}/data.min.json", f"{RAW}/{ref}/{kind}/data.json", f"{CDN}{ref}/{kind}/data.min.json"]
        try:
            out[kind] = _fetch_json(urls, f"{kind}-{ver or 'latest'}.json", TTL, checks[kind])
        except Exception as e:  # noqa: BLE001
            errs.append(str(e))
    if "commands" not in out and "registries" not in out:
        raise RuntimeError("; ".join(errs) or "no data")
    return out


def load_cached(fmt):
    """Bundle from disk only (instant start, works offline); None if nothing was downloaded yet."""
    try:
        formats = json.loads((DIR / "formats.json").read_text())
    except Exception:  # noqa: BLE001
        formats = {}
    wanted = [v for v, f in formats.items() if fmt and f == fmt]
    files = sorted(DIR.glob("commands-*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if DIR.exists() else []
    pick = next((DIR / f"commands-{v}.json" for v in wanted if (DIR / f"commands-{v}.json").exists()), files[0] if files else None)
    if not pick:
        return None
    ver = pick.name[len("commands-"):-len(".json")]
    out = {"version": ver}
    try:
        out["commands"] = json.loads(pick.read_text())
        reg = DIR / f"registries-{ver}.json"
        if reg.exists():
            out["registries"] = json.loads(reg.read_text())
    except ValueError:
        return None
    return out


# ---------- the tree ----------
class TNode:
    __slots__ = ("name", "kind", "parser", "props", "executable", "children", "redirect")


BRIGADIER = {"minecraft:bool": "bool", "minecraft:integer": "integer", "minecraft:long": "long", "minecraft:float": "float",
             "minecraft:double": "double", "minecraft:word": "word", "minecraft:quoted_string": "phrase", "minecraft:greedy_string": "greedy"}


def _argument(d):
    """(parser, properties) of an argument node. 26.4 replaced "parser"/"properties" by one "argument" object with other names."""
    a = d.get("argument")
    if not isinstance(a, dict):
        return d.get("parser"), d.get("properties") or {}
    pr = {k: v for k, v in a.items() if k != "type"}
    p = a.get("type")
    b = BRIGADIER.get(p)
    if b in ("word", "phrase", "greedy"):
        return "brigadier:string", {"type": b}
    if b:
        return "brigadier:" + b, pr
    if p == "minecraft:entity":
        pr = {"type": "players" if pr.get("players_only") else "entities", "amount": "single" if pr.get("single_result") else "multiple"}
    return p, pr


class Tree:
    def __init__(self, data):
        self.root = self._build("", data)

    def _build(self, name, d):
        n = TNode()
        n.name, n.kind = name, d.get("type", "literal")
        n.parser, n.props = _argument(d)
        n.executable, n.redirect = bool(d.get("executable")), d.get("redirect")
        n.children = {k: self._build(k, v) for k, v in (d.get("children") or {}).items()}
        return n

    def target(self, path):
        node = self.root
        for name in path:
            node = node.children.get(name)
            if node is None:
                return None
        return node

    def kids(self, node):
        kids = dict(node.children)
        if not kids and node.redirect is None and not node.executable:
            return self.root.children  # "execute ... run" and "return run": any command may follow
        if node.redirect is not None:
            t = self.target(node.redirect)
            if t:
                for k, v in t.children.items():
                    kids.setdefault(k, v)
        return kids


TOKENS = {"minecraft:block_pos": 3, "minecraft:vec3": 3, "minecraft:column_pos": 2, "minecraft:vec2": 2,
          "minecraft:rotation": 2}
COORD = re.compile(r"^([~^][-+]?\d*\.?\d*|-?\d*\.?\d+)$")
INT = re.compile(r"^-?\d+$")
FLOAT = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")
SEL = re.compile(r"^(@[aeprsn](\[.*\])?|[A-Za-z0-9_.\-]{1,64}|[0-9a-fA-F-]{32,36})$", re.S)
TIME = re.compile(r"^(\d*\.?\d+)[dst]?$")
RANGE = re.compile(r"^-?\d*\.?\d*(\.\.)?-?\d*\.?\d*$")


def accepts(node, tok):
    """-> (token fits this argument, tokens it spans, takes the rest of the line)"""
    p, pr = node.parser, node.props
    if p == "brigadier:string":
        return True, 1, pr.get("type") == "greedy"
    if p == "minecraft:message":
        return True, 1, True
    ok = {"brigadier:integer": INT, "brigadier:long": INT, "brigadier:float": FLOAT, "brigadier:double": FLOAT,
          "minecraft:angle": COORD, "minecraft:entity": SEL, "minecraft:game_profile": SEL, "minecraft:time": TIME,
          "minecraft:int_range": RANGE, "minecraft:float_range": RANGE}.get(p)
    if p in TOKENS:
        return bool(COORD.match(tok)), TOKENS[p], False
    if p == "brigadier:bool":
        return tok in ("true", "false"), 1, False
    if p == "minecraft:nbt_compound_tag":
        return tok.startswith("{"), 1, False
    return (bool(ok.match(tok)) if ok else True), 1, False


def advance(tree, states, tok):
    """Move every candidate state (grammar can be ambiguous) by one token. -> (states, matched argument nodes)"""
    out, seen, matched = [], set(), []

    def add(node, rem):
        if (id(node), rem) not in seen:
            seen.add((id(node), rem))
            out.append((node, rem))

    for node, rem in states:
        if rem == -1:
            add(node, -1)
        elif rem > 0:
            if COORD.match(tok):
                add(node, rem - 1)
        else:
            for name, child in tree.kids(node).items():
                if child.kind == "literal":
                    if name == tok:
                        add(child, 0)
                else:
                    ok, n, greedy = accepts(child, tok)
                    if ok:
                        matched.append(child)
                        add(child, -1 if greedy else n - 1)
    return out, matched


def is_end(state):
    node, rem = state
    return node.executable and rem in (0, -1)


def spans(s):
    """[(token, start, end)] using the same bracket/quote rules as C.tokenize."""
    out, i = [], 0
    toks, buf, start = C.tokenize(s + " ")[0], "", 0
    for t in toks:
        i = s.index(t, i)
        out.append((t, i, i + len(t)))
        i += len(t)
    return out


# ---------- value lists for each argument type ----------
PARSER_TYPE = {"minecraft:block_state": "block", "minecraft:block_predicate": "blockpred", "minecraft:item_stack": "item",
               "minecraft:item_predicate": "itempred", "minecraft:entity_summon": "entity_type",
               "minecraft:mob_effect": "effect", "minecraft:particle": "particle", "minecraft:dimension": "dimension",
               "minecraft:function": "function", "minecraft:objective": "objective", "minecraft:team": "team",
               "minecraft:scoreboard_slot": "displayslot", "minecraft:operation": "operation", "minecraft:color": "color",
               "minecraft:time": "time", "minecraft:item_slot": "slot", "minecraft:item_slots": "slot",
               "minecraft:objective_criteria": "criteria", "minecraft:component": "json",
               "minecraft:nbt_compound_tag": "nbt", "minecraft:int_range": "range", "minecraft:loot_table": "loot",
               "minecraft:loot_predicate": "predicate", "minecraft:loot_modifier": "predicate",
               "minecraft:score_holder": "scoreholder", "minecraft:game_profile": "player"}
ENUMS = {"minecraft:gamemode": ["survival", "creative", "adventure", "spectator"],
         "minecraft:heightmap": ["world_surface", "motion_blocking", "motion_blocking_no_leaves", "ocean_floor"],
         "minecraft:template_mirror": ["none", "left_right", "front_back"],
         "minecraft:template_rotation": ["none", "clockwise_90", "180", "counterclockwise_90"],
         "brigadier:bool": ["true", "false"]}
NAMEHINT = {"target": "storage", "source": "storage", "id": "bossbar", "advancement": "advancement", "recipe": "recipe"}
REGISTRY_PARSERS = {"minecraft:resource", "minecraft:resource_or_tag", "minecraft:resource_key", "minecraft:resource_or_tag_key"}


def values_for(eng, node, cur):
    p = node.parser
    if p in TOKENS or p == "minecraft:angle":
        return [(x, False) for x in ("~", "^") if x.startswith(cur)], 0
    if p in ENUMS:
        return [(x, False) for x in C._filter(cur, ENUMS[p])], 0
    if p == "minecraft:entity":
        return eng.values("player" if node.props.get("type") == "players" else "sel", cur)
    if p in REGISTRY_PARSERS:
        return [(x, False) for x in C._filter(cur, eng.registry.ids(node.props.get("registry", "")))], 0
    if p == "minecraft:resource_location":
        t = NAMEHINT.get(node.name)
        if t == "storage":
            return eng.values("storage", cur)
        return (eng.values(t, cur) if t else ([], 0))
    t = PARSER_TYPE.get(p)
    return eng.values(t, cur) if t else ([], 0)


def strip_line(line):
    s = line.lstrip()
    if s.startswith("$"):
        s = s[1:].lstrip()
    if s.startswith("/"):
        s = s[1:]
    if s.startswith("#"):
        return None, 0
    return s, len(line) - len(s)


def suggest(eng, line):
    tree = eng.tree
    s, base = strip_line(line)
    if s is None:
        return C.Suggestion([], len(line), "Comment")
    toks, cur, cur_start = C.tokenize(s)
    states = [(tree.root, 0)]
    for tok in toks:
        states, _ = advance(tree, states, tok)
        if not states:
            return C.Suggestion([], len(line), "Unknown syntax here: check the command spelling")
    groups, expected, can_end, free = [], [], False, 0
    for node, rem in states:
        if rem == -1:
            free += 1
            can_end = can_end or node.executable
            continue
        if rem > 0:
            groups.append((0, [("~", False), ("^", False)]))
            expected.append("<coordinate>")
            continue
        can_end = can_end or node.executable
        for name, child in tree.kids(node).items():
            if child.kind == "literal":
                expected.append(name)
                if name.startswith(cur):
                    groups.append((0, [(name, True)]))
            else:
                expected.append(f"<{name}>")
                its, off = values_for(eng, child, cur)
                groups.append((off, its))
    if free == len(states):
        return C.Suggestion([], len(line), "Free text")
    deep = [g for g in groups if g[0] > 0]
    pool = deep or groups
    items, seen = [], set()
    for _off, its in pool:
        for t, sp in its:
            if t not in seen:
                seen.add(t)
                items.append((t, sp))
    uniq = list(dict.fromkeys(expected))
    if not toks and not cur:
        hint = "Type a command (Ctrl+Space for suggestions)"
    elif not uniq:
        hint = "End of command"
    else:
        hint = "Expecting: " + "  ".join(uniq[:9]) + (" …" if len(uniq) > 9 else "") + ("   (or end of command)" if can_end else "")
    return C.Suggestion(items, base + cur_start + (pool[0][0] if deep else 0), hint)


# ---------- the checker ----------
def _expected(tree, states):
    lits, args = [], []
    for node, rem in states:
        if rem > 0:
            args.append("<coordinate>")
        elif rem == 0:
            for name, child in tree.kids(node).items():
                (lits if child.kind == "literal" else args).append(name if child.kind == "literal" else f"<{name}>")
    return list(dict.fromkeys(lits)), list(dict.fromkeys(args))


def expected_text(tree, states, tok):
    lits, args = _expected(tree, states)
    close = difflib.get_close_matches(tok, lits, n=1, cutoff=0.6)
    first = states and states[0][0] is tree.root
    what = "command" if first else "option"
    msg = f"Unknown {what} “{tok}”" if lits and not args else f"Unexpected “{tok}”"
    if close:
        msg += f". Did you mean “{close[0]}”?"
    shown = (lits[:6] + args)[:8]
    if shown and not first:
        msg += "  Expected: " + " ".join(shown) + (" …" if len(lits) + len(args) > 8 else "")
    return msg


def _suggest_word(word, options):
    close = difflib.get_close_matches(word, options, n=1, cutoff=0.7)
    return f" Did you mean “{close[0]}”?" if close else ""


def check_value(eng, node, tok):
    """-> (level, message) for a value that parses but is clearly wrong, else None."""
    p, pr, reg, proj = node.parser, node.props, eng.registry, eng.project
    if p in ("brigadier:integer", "brigadier:long", "brigadier:float", "brigadier:double"):
        try:
            v = float(tok)
        except ValueError:
            return None
        lo, hi = pr.get("min"), pr.get("max")
        if lo is not None and v < lo or hi is not None and v > hi:
            return "error", f"Value must be between {lo if lo is not None else '-∞'} and {hi if hi is not None else '∞'}"
        return None
    regname = {"minecraft:block_state": "block", "minecraft:block_predicate": "block", "minecraft:item_stack": "item",
               "minecraft:item_predicate": "item", "minecraft:entity_summon": "entity_type", "minecraft:mob_effect": "mob_effect",
               "minecraft:particle": "particle_type"}.get(p)
    if p in REGISTRY_PARSERS:
        regname = pr.get("registry", "").removeprefix("minecraft:")
    if regname and reg.loaded and not tok.startswith("#"):
        m = re.match(r"([a-z0-9_.\-]+:)?[a-z0-9_./\-]+", tok)
        if m:
            name = m.group(0)
            if ":" in name and not name.startswith("minecraft:"):
                return None  # another namespace (mods, other datapacks)
            full = "minecraft:" + name.removeprefix("minecraft:")
            ids = reg.idset(regname)
            if ids and full not in ids:
                label = regname.split("/")[-1].replace("_", " ")
                return "warn", f"Unknown {label} “{name}”." + _suggest_word(full, ids).replace("minecraft:", "")
        return None
    ref = {"minecraft:function": ("function", "tag_function"), "minecraft:loot_table": ("loot_table",),
           "minecraft:loot_predicate": ("predicate",), "minecraft:loot_modifier": ("item_modifier",)}.get(p)
    if p == "minecraft:resource_location" and node.name in ("advancement", "recipe"):
        ref = (node.name,)
    if ref and proj.root:
        bare = tok.lstrip("#")
        ns = bare.split(":")[0] if ":" in bare else "minecraft"
        if ns in proj.namespaces and tok not in {x for k in ref for x in proj.ids[k]}:
            return "warn", f"“{tok}” does not exist in this datapack."
    if p == "minecraft:objective" and proj.root and proj.objectives and tok not in proj.objectives:
        return "info", f"Objective “{tok}” is never created in this datapack (it may come from another pack)."
    return None


def lint_line(eng, line, ln):
    tree, out = eng.tree, []
    body = line.lstrip()
    off = len(line) - len(body)
    if not body.strip() or body[0] in "#$":
        return out
    if body.startswith("/"):
        out.append((ln, off, off + 1, "warn", "Functions don't need a leading “/”"))
        body, off = body[1:], off + 1
    toks = spans(body)
    states = prev = [(tree.root, 0)]
    for tok, a, b in toks:
        states, matched = advance(tree, states, tok)
        if not states:
            out.append((ln, off + a, off + b, "error", expected_text(tree, prev, tok)))
            return out
        uniq = {id(n): n for n in matched}
        if len(uniq) == 1:
            bad = check_value(eng, next(iter(uniq.values())), tok)
            if bad:
                out.append((ln, off + a, off + b, bad[0], bad[1]))
        prev = states
    if toks and not any(is_end(st) for st in states):
        a, b = toks[-1][1], toks[-1][2]
        lits, args = _expected(tree, states)
        shown = (lits[:6] + args)[:8]
        out.append((ln, off + a, off + b, "error", "Incomplete command" + (". Expected: " + " ".join(shown) if shown else "")))
    return out


def lint(eng, text):
    """-> [(line0, col_start, col_end, level, message)]; lines continued with a trailing \\ are checked together."""
    out, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        start, joined = i, lines[i].rstrip("\r")
        while joined.rstrip().endswith("\\") and i + 1 < len(lines):
            i += 1
            joined = joined.rstrip()[:-1] + " " + lines[i].strip()
        found = lint_line(eng, joined, start)
        if i > start:  # multi-line command: columns no longer map to one physical line
            found = [(start, 0, max(1, len(lines[start])), lv, m) for _l, _a, _b, lv, m in found]
        out += found
        i += 1
    return out
