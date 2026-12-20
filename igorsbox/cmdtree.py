"""The official command tree of a Minecraft version (Mojang's data generator, published by Spyglass / mcmeta):
version-exact suggestions plus a real command checker, with an offline cache."""
import difflib
import json
import os
import re
import time

from . import completions as C, paths, valuecheck as V
from .core import S
from .i18n import _tr

API = "https://api.spyglassmc.com/mcje"
RAW = "https://raw.githubusercontent.com/misode/mcmeta"
CDN = "https://cdn.jsdelivr.net/gh/misode/mcmeta@"
DIR = paths.CACHE / "mcdata"
TTL = 7 * 86400


# ---------- downloading (several sources, cached on disk) ----------
def save(f, data):
    """In one move, so another Igor's Box that is open never reads half a file."""
    part = f.with_name(f"{f.name}.{os.getpid()}.part")
    part.write_text(json.dumps(data))
    os.replace(part, f)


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
            save(f, data)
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
    save(DIR / "formats.json", {v["id"]: v["format"] for v in out if v["id"] and v["format"]})
    return out


def _resolve(fmt):
    """-> (version id, its pack format, whether it is exactly the wanted format)"""
    try:
        rel = [v for v in fetch_versions() if v["type"] == "release"]
    except Exception:  # noqa: BLE001
        rel = []
    hit = next((v for v in rel if fmt and v["format"] == fmt), None)
    v = hit or (rel[0] if rel else {"id": None, "format": None})
    return v["id"], v["format"], bool(hit)


def resolve_version(fmt):
    return _resolve(fmt)[0]


def fetch_bundle(fmt):
    """{'version', 'format', 'exact', 'commands', 'registries', 'states'} (whatever could be downloaded)."""
    ver, got, exact = _resolve(fmt)
    ref = f"{ver}-summary" if ver else "summary"
    out, errs = {"version": ver or "latest", "format": got, "exact": exact}, []
    checks = {"commands": lambda x: isinstance(x, dict) and "children" in x, "registries": lambda x: isinstance(x, dict) and x,
              "states": lambda x: isinstance(x, dict) and x}
    names = {"states": ("block_states", "blocks")}  # each source has its own name for the block states
    for kind in ("commands", "registries", "states"):
        api, raw = names.get(kind, (kind, kind))
        urls = ([f"{API}/versions/{ver}/{api}"] if ver else []) + [
            f"{RAW}/{ref}/{raw}/data.min.json", f"{RAW}/{ref}/{raw}/data.json", f"{CDN}{ref}/{raw}/data.min.json"]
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
    out = {"version": ver, "format": formats.get(ver), "exact": ver in wanted}
    try:
        out["commands"] = json.loads(pick.read_text())
        for kind in ("registries", "states"):
            f = DIR / f"{kind}-{ver}.json"
            if f.exists():
                out[kind] = json.loads(f.read_text())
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
COORD = re.compile(r"^([~^][-+]?\d*\.?\d*|-?(\d+\.?\d*|\.\d+))$")
INT = re.compile(r"^-?\d+$")
FLOAT = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")
SEL = re.compile(r"^(@[a-z]?(\[.*)?|[A-Za-z0-9_.\-]{1,64}|[0-9a-fA-F-]{32,36})$", re.S)  # valuecheck looks inside the [ ]
TIME = re.compile(r"^(-?\d*\.?\d+)[a-z]?$")
RANGE = re.compile(r"^-?\d*\.?\d*(\.\.)?\.?-?\d*\.?\d*$")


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
    """[(token, start, end)] using the same bracket/quote rules as C.tokenize. An unclosed one takes the rest of the line."""
    out, i = [], 0
    toks, rest, _start = C.tokenize(s)
    for t in toks + ([rest] if rest.strip() else []):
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
    if lits and not args:
        msg = (_tr("Unknown command “{}”") if first else _tr("Unknown option “{}”")).format(tok)
    elif not lits and not args:
        msg = _tr("The command already ended: “{}” is extra").format(tok)
    else:
        msg = _tr("Unexpected “{}”").format(tok)
    if close:
        msg += _tr(". Did you mean “{}”?").format(close[0])
    shown = (lits[:6] + args)[:8]
    if shown and not first:
        msg += "  " + _tr("Expected: {}").format(" ".join(shown)) + (" …" if len(lits) + len(args) > 8 else "")
    return msg


REGISTRY_OF = {"minecraft:entity_summon": "entity_type", "minecraft:mob_effect": "mob_effect"}
OLD_PARTICLES = {"dust": 4, "dust_color_transition": 7, "block": 1, "item": 1, "falling_dust": 1, "block_marker": 1,
                 "sculk_charge": 1, "shriek": 1}  # words after the particle name before 1.20.5


def check_value(eng, node, tok):
    """-> [(start, end, level, message)] for a value that has the right shape but is wrong (columns inside the token)."""
    cx = V.Ctx(eng)
    try:
        _check_value(cx, eng, node, tok)
    except V.Bad as e:
        return [(x.a, x.b, x.level, x.msg) for x in [e] + cx.notes]
    return [(x.a, x.b, x.level, x.msg) for x in cx.notes]


def _check_value(cx, eng, node, tok):
    p, pr, proj, end = node.parser or "", node.props, eng.project, len(tok)
    if p in ("brigadier:integer", "brigadier:long", "brigadier:float", "brigadier:double"):
        whole = (V.INT_MIN, V.INT_MAX) if p == "brigadier:integer" else (None, None)
        lo, hi, v = pr.get("min", whole[0]), pr.get("max", whole[1]), float(tok)
        if lo is not None and v < lo or hi is not None and v > hi:
            raise V.Bad(0, end, _tr("The value must be between {} and {}").format(lo if lo is not None else "-∞", hi if hi is not None else "∞"))
        return
    V.check_arg(cx, p, pr, tok)
    if tok.startswith("{"):
        return
    regname = pr.get("registry", "").removeprefix("minecraft:") if p in REGISTRY_PARSERS else REGISTRY_OF.get(p)
    if regname == "attribute":
        return V.attribute(cx, tok, 0, end)
    if regname:
        bare = tok.lstrip("#")
        if not (proj.root and bare.split(":")[0] in proj.namespaces and ":" in bare) and not tok.startswith("#"):
            try:
                cx.known(regname, tok, 0, end)
            except V.Bad as e:  # place/locate: the function loads, only that command fails
                raise V.Bad(e.a, e.b, e.msg, "warn" if p.endswith("_key") else e.level)
    ref = {"minecraft:function": ("function", "tag_function"), "minecraft:loot_table": ("loot_table",),
           "minecraft:loot_predicate": ("predicate",), "minecraft:loot_modifier": ("item_modifier",)}.get(p)
    if p == "minecraft:resource_location" and node.name in ("advancement", "recipe"):
        ref = (node.name,)
    if ref and proj.root:
        bare = tok.lstrip("#")
        ns = bare.split(":")[0] if ":" in bare else "minecraft"
        mine = {x for k in ref for x in proj.ids[k]}
        if ns in proj.namespaces - {"minecraft"} and tok not in mine:
            # a missing function only does nothing; a missing loot table/predicate/modifier breaks the whole function
            hard = p != "minecraft:function" and p != "minecraft:resource_location" and cx.fmt >= 41
            raise V.Bad(0, end, _tr("“{}” does not exist in this datapack.").format(tok) + V.close_to(tok, mine), "error" if hard else "warn")
    if p == "minecraft:loot_table":
        cx.known("loot_table", tok, 0, end)
    if p == "minecraft:objective" and proj.root and proj.objectives and tok not in proj.objectives:
        raise V.Bad(0, end, _tr("Objective “{}” is never created in this datapack (it may come from another pack).").format(tok)
                    + V.close_to(tok, proj.objectives), "info")


def lint_line(eng, line, ln):
    tree, out = eng.tree, []
    body = line.lstrip()
    off = len(line) - len(body)
    macro = body.startswith("$")
    if not body.strip() or body[0] == "#":
        return out
    if macro:
        body, off = body[1:], off + 1
        try:
            V.check_macro(body)
        except V.Bad as e:
            return [(ln, off + e.a, off + e.b, e.level, e.msg)]
    elif body.startswith("//"):
        return [(ln, off, off + 2, "error", _tr("Comments start with “#”, not “//”"))]
    if body.startswith("/"):
        out.append((ln, off, off + 1, "error", _tr("Functions don't accept the leading “/”: remove it")))
        body, off = body[1:], off + 1
    toks = spans(body)
    states = prev = [(tree.root, 0)]
    broken, skip, fmt = False, 0, getattr(eng, "fmt", None) or V.LATEST
    for n, (tok, a, b) in enumerate(toks):
        if macro and "$(" in tok:
            return out  # from here on the line depends on the values
        if skip:
            skip -= 1
            continue
        literal = any(c.kind == "literal" and name == tok for node, rem in states if rem == 0 for name, c in tree.kids(node).items())
        fresh = [rem == 0 for _node, rem in states]
        states, matched = advance(tree, states, tok)
        if not states:
            out.append((ln, off + a, off + b, "error", expected_text(tree, prev, tok)))
            return out
        uniq = {id(x): x for x in matched}
        if uniq and not literal:
            greedy = [x for x in uniq.values() if x.parser == "minecraft:message"]
            if greedy and len(uniq) == 1:
                try:
                    V.check_message(V.Ctx(eng), body[a:])
                except V.Bad as e:
                    out.append((ln, off + a + e.a, off + a + e.b, e.level, e.msg))
                return out
            found = {}
            for k, x in uniq.items():
                if x.parser in TOKENS and any(fresh):
                    group = toks[n:n + TOKENS[x.parser]]
                    try:
                        V.check_coords(group, x.parser in ("minecraft:block_pos", "minecraft:column_pos"))
                        if x.parser == "minecraft:rotation" and any(t[0].startswith("^") for t in group):
                            raise V.Bad(group[0][1], group[-1][2], _tr("A rotation uses numbers or ~, never ^"))
                    except V.Bad as e:
                        found[k] = [(e.a - a, e.b - a, e.level, e.msg)]
                else:
                    found[k] = check_value(eng, x, tok)
            wrong = {k for k, v in found.items() if any(p[2] == "error" for p in v)}
            if wrong and len(wrong) == len(uniq):  # no reading of this word works
                best = max((found[k] for k in wrong), key=lambda v: v[0][0])
                out += [(ln, off + a + c0, off + a + c1, lv, m) for c0, c1, lv, m in best]
                broken = True
                if any(p[1] >= len(tok) - 1 and p[0] == 0 for p in best) and n == len(toks) - 1:
                    return out
            else:
                states = [st for st in states if id(st[0]) not in wrong]
                if len(uniq) - len(wrong) == 1:
                    k = next(k for k in uniq if k not in wrong)
                    out += [(ln, off + a + c0, off + a + c1, lv, m) for c0, c1, lv, m in found.get(k, [])]
            if fmt < V.COMPONENTS and any(x.parser == "minecraft:particle" for x in uniq.values()):
                skip = OLD_PARTICLES.get(tok.removeprefix("minecraft:"), 0)
        prev = states
    if toks and not broken and not any(is_end(st) for st in states):
        a, b = toks[-1][1], toks[-1][2]
        lits, args = _expected(tree, states)
        shown = (lits[:6] + args)[:8]
        out.append((ln, off + a, off + b, "error", _tr("Incomplete command") + (_tr(". Expected: {}").format(" ".join(shown)) if shown else "")))
    if not macro and "$(" in body:
        i = body.index("$(")
        out.append((ln, off + i, off + len(body), "warn", _tr("$(…) only works in a line that starts with $")))
    return out


def lint(eng, text):
    """-> [(line0, col_start, col_end, level, message)]; lines continued with a trailing \\ are checked together."""
    out, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        start, joined = i, lines[i].rstrip("\r")
        pieces = [(0, i, 0)]  # (column in the joined command, physical line, column there)
        while joined.rstrip().endswith("\\") and i + 1 < len(lines):
            i += 1
            joined = joined.rstrip()[:-1]
            nxt = lines[i].rstrip("\r")
            pieces.append((len(joined), i, len(nxt) - len(nxt.lstrip())))
            joined += nxt.lstrip()
        found = lint_line(eng, joined, start)
        if len(pieces) > 1:
            found = [_place(pieces, lines, *x) for x in found]
        out += found
        i += 1
    return out


def _place(pieces, lines, _ln, c0, c1, level, msg):
    at, ln, col = next(x for x in reversed(pieces) if x[0] <= c0 or x[0] == 0)
    a = min(c0 - at + col, max(0, len(lines[ln]) - 1))
    return ln, a, max(a + 1, min(len(lines[ln]), a + c1 - c0)), level, msg
