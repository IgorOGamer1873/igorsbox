"""Checks what is *inside* a command argument or a datapack JSON file: selectors, SNBT/JSON, item components,
block states, text components (colours included), ranges. The rules were measured on real Minecraft servers
(1.20.6 to 26.4.1, see tests/command_truth.json) and follow the pack format: no guessing for other versions."""
import difflib
import functools
import re

from .i18n import _tr

TEXT_OBJECTS, NEW_SNBT, COMPONENTS, LATEST = 71, 71, 41, 9999
COLORS = ("black dark_blue dark_green dark_aqua dark_red dark_purple gold gray dark_gray blue green aqua red "
          "light_purple yellow white").split()
DYES = ("white orange magenta light_blue yellow lime pink gray light_gray cyan purple blue brown green red black").split()
ID = re.compile(r"^([a-z0-9_.\-]*:)?[a-z0-9_./\-]*$")
INT_MIN, INT_MAX = -2147483648, 2147483647


class Bad(Exception):
    """One problem between two columns of the checked text."""

    def __init__(self, a, b, msg, level="error"):
        super().__init__(msg)
        self.a, self.b, self.msg, self.level = a, max(b, a + 1), msg, level


@functools.lru_cache(maxsize=2000)
def _nearest(word, options, cutoff):
    return difflib.get_close_matches(word, options, n=1, cutoff=cutoff)


def close_to(word, options, cutoff=0.6):
    hit = _nearest(str(word), tuple(sorted(options)), cutoff)
    return _tr(" Did you mean “{}”?").format(hit[0]) if hit else ""


def one_of(options, limit=8):
    o = list(options)
    return ", ".join(o[:limit]) + (" …" if len(o) > limit else "")


def full(i):
    return i if ":" in i else "minecraft:" + i


def short(i):
    return i.removeprefix("minecraft:")


# ---------- SNBT / JSON with positions ----------
class N:
    """k: obj list arr str num bool null   v: value (obj: [(key, key node, value node)])   q: the string had quotes"""
    __slots__ = ("k", "v", "a", "b", "q")

    def __init__(self, k, v, a, b, q=False):
        self.k, self.v, self.a, self.b, self.q = k, v, a, b, q

    def get(self, *names):
        if self.k == "obj":
            for key, _kn, val in self.v:
                if key in names:
                    return val
        return None

    def keys(self):
        return [k for k, _n, _v in self.v] if self.k == "obj" else []

    @property
    def items(self):
        return self.v if self.k in ("list", "arr") else []


WORD = re.compile(r"[A-Za-z0-9_.+\-]+")
JSON_NUM = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?")
OLD_NUM = re.compile(r"^[-+]?(?:(?:0|[1-9]\d*)([bslBSL])?|(?:\d+\.?|\d*\.\d+)(?:[eE][-+]?\d+)?([fdFD])?)$")
NEW_INT = re.compile(r"^([-+]?)(0[xX][0-9a-fA-F_]+?|0[bB][01_]+|0|[1-9][0-9_]*)([uUsS]?[bBsSiIlL])?$")
NEW_FLOAT = re.compile(r"^[-+]?(?:\d[\d_]*\.?(?:\d[\d_]*)?|\.\d[\d_]*)(?:[eE][-+]?\d+)?[fFdD]?$")
BITS = {"b": 8, "s": 16, "i": 32, "l": 64}


class Parser:
    """mode: json (strict), loose (JSON as the old item components read it), old / new (SNBT before / since 1.21.5)"""

    def __init__(self, s, mode, i=0):
        self.s, self.i, self.mode = s, i, mode

    def ws(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def peek(self):
        return self.s[self.i] if self.i < len(self.s) else ""

    def value(self):
        self.ws()
        c = self.peek()
        if c == "{":
            return self.obj()
        if c == "[":
            return self.list()
        if c == '"' or (c == "'" and self.mode != "json"):
            return self.string()
        return self.word()

    def string(self):
        a, q = self.i, self.s[self.i]
        self.i += 1
        buf = []
        while True:
            c = self.peek()
            if not c:
                raise Bad(a, len(self.s), _tr("This text is never closed: missing {}").format(q))
            if c == q:
                self.i += 1
                return N("str", "".join(buf), a, self.i, True)
            if c == "\\":
                buf.append(self.escape(q))
                continue
            buf.append(c)
            self.i += 1

    def escape(self, q):
        a = self.i
        c = self.s[a + 1:a + 2]
        self.i = a + 2
        if c in ("\\", q) and c:
            return c
        if self.mode == "old":
            raise Bad(a, a + 2, _tr("Before 1.21.5 only \\\\ and \\{} can be escaped here (inside JSON text write \\\\{})").format(q, c))
        simple = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", '"': '"', "'": "'"}
        if self.mode == "new":
            simple["s"] = " "
        else:
            simple["/"] = "/"
            if self.mode == "json":
                del simple["'"]
        if c in simple:
            return simple[c]
        size = {"u": 4, "x": 2, "U": 8}.get(c) if self.mode == "new" else {"u": 4}.get(c)
        if size:
            h = self.s[self.i:self.i + size]
            if len(h) == size and re.fullmatch("[0-9a-fA-F]+", h) and int(h, 16) <= 0x10FFFF:
                self.i += size
                return chr(int(h, 16))
            raise Bad(a, a + 2 + size, _tr("\\{} needs {} hexadecimal digits").format(c, size))
        if c == "N" and self.mode == "new":
            m = re.compile(r"\{[^}]+\}").match(self.s, self.i)
            if m:
                self.i = m.end()
                return "?"
        raise Bad(a, a + 2, _tr("Unknown escape “\\{}”. For a real backslash write \\\\").format(c))

    def key(self):
        self.ws()
        c = self.peek()
        if c == '"' or (c == "'" and self.mode != "json"):
            n = self.string()
        else:
            m = None if self.mode == "json" else WORD.match(self.s, self.i)
            if not m:
                if self.mode == "json" and c and (c.isalpha() or c == "'"):
                    raise Bad(self.i, self.i + 1, _tr("Names need double quotes here: \"name\": value"))
                raise Bad(min(self.i, max(0, len(self.s) - 1)), self.i + 1, _tr("Expected a name here"))
            n = N("str", m.group(0), m.start(), m.end())
            self.i = m.end()
        if not n.v and self.mode in ("old", "new"):
            raise Bad(n.a, n.b, _tr("A name cannot be empty"))
        return n

    def obj(self):
        a = self.i
        self.i += 1
        out = []
        self.ws()
        if self.peek() == "}":
            self.i += 1
            return N("obj", out, a, self.i)
        while True:
            k = self.key()
            self.ws()
            if self.peek() != ":":
                raise Bad(k.a, max(k.b, self.i), _tr("Missing “:” after “{}”").format(k.v))
            self.i += 1
            out.append((k.v, k, self.value()))
            if self.close("}", a):
                return N("obj", out, a, self.i)

    def list(self):
        a = self.i
        self.i += 1
        m = re.compile(r"\s*([A-Za-z])\s*;").match(self.s, self.i) if self.mode in ("old", "new") else None
        arr = m.group(1) if m else ""
        if m:
            if arr not in "BIL":
                raise Bad(m.start(1), m.end(1), _tr("Arrays start with B; I; or L;"))
            self.i = m.end()
        out = []
        self.ws()
        if self.peek() == "]":
            self.i += 1
            return N("arr" if arr else "list", out, a, self.i)
        while True:
            v = self.value()
            if arr:
                suf = v.q if v.k == "num" else None
                same = {"B": "b", "I": "i", "L": "l"}[arr]
                if v.k != "num" or suf in ("f", "d") or (self.mode == "old" and (suf or "i") != same):
                    raise Bad(v.a, v.b, _tr("A [{};…] list only takes whole numbers{}").format(
                        arr, {"B": " (1b)", "L": " (1L)"}.get(arr, "")))
            elif self.mode == "old" and out and kind(out[0]) != kind(v):
                raise Bad(v.a, v.b, _tr("Before 1.21.5 all the values of a list must be of the same type"))
            out.append(v)
            if self.close("]", a):
                return N("arr" if arr else "list", out, a, self.i)

    def close(self, end, a):
        """After a value: True when the object/list ends, False when another value follows."""
        self.ws()
        c = self.peek()
        if c == end:
            self.i += 1
            return True
        if c == ",":
            comma = self.i
            self.i += 1
            self.ws()
            if self.peek() == end:
                if self.mode == "json":
                    raise Bad(comma, comma + 1, _tr("Extra comma before “{}”").format(end))
                self.i += 1
                return True
            if self.peek() == ",":
                raise Bad(self.i, self.i + 1, _tr("Two commas in a row"))
            return False
        start = self.s[a]
        if not c:
            raise Bad(a, a + 1, _tr("This “{}” is never closed: missing “{}”").format(start, end))
        if c in "]}":
            raise Bad(self.i, self.i + 1, _tr("Found “{}” but “{}” was expected").format(c, end))
        raise Bad(self.i, self.i + 1, _tr("Missing comma or “{}” here").format(end))

    def word(self):
        a = self.i
        if self.mode == "json":
            m = JSON_NUM.match(self.s, a)
            if m and not WORD.match(self.s, m.end()):
                self.i = m.end()
                return N("num", float(m.group(0)), a, self.i)
            m = WORD.match(self.s, a)
            w = m.group(0) if m else ""
            if w in ("true", "false", "null"):
                self.i = m.end()
                return N("null" if w == "null" else "bool", w == "true", a, self.i)
            if w:
                raise Bad(a, m.end(), _tr("Text needs double quotes: \"{}\"").format(w))
            raise Bad(min(a, max(0, len(self.s) - 1)), a + 1, _tr("Expected a value here"))
        m = WORD.match(self.s, a)
        if not m:
            c = self.peek()
            if c and c not in ",:;]}=":
                raise Bad(a, a + 1, _tr("“{}” needs quotes around the text").format(c))
            raise Bad(min(a, max(0, len(self.s) - 1)), a + 1, _tr("Expected a value here"))
        w, self.i = m.group(0), m.end()
        nxt = self.peek()
        if self.mode == "new" and nxt == "(" and w in ("bool", "uuid"):
            self.i += 1
            v = self.value()
            self.ws()
            if self.peek() != ")":
                raise Bad(a, self.i + 1, _tr("Missing “{}”").format(")"))
            self.i += 1
            if w == "bool":
                if v.k not in ("num", "bool"):
                    raise Bad(v.a, v.b, _tr("Expected a number or true/false"))
                return N("bool", True, a, self.i)
            return N("arr", [], a, self.i)
        if nxt and not nxt.isspace() and nxt not in ",:;]}=)":
            e = self.i
            while e < len(self.s) and self.s[e] not in ",]} ":
                e += 1
            raise Bad(a, e, _tr("“{}” needs quotes").format(self.s[a:e]))
        if w.lower() in ("true", "false"):
            return N("bool", w.lower() == "true", a, self.i)
        return self.number(w, a)

    def number(self, w, a):
        b = a + len(w)
        if self.mode in ("old", "loose"):
            m = OLD_NUM.match(w)
            if not m:
                return N("str", w, a, b)
            suf = (m.group(1) or m.group(2) or ("i" if re.fullmatch(r"[-+]?\d+", w) else "d")).lower()
            v = float(w.rstrip("bslfdBSLFD"))
            if suf in BITS and not -2 ** (BITS[suf] - 1) <= v < 2 ** (BITS[suf] - 1):
                return N("str", w, a, b)
            return N("num", v, a, b, suf)
        if not re.match(r"[-+.\d]", w):
            return N("str", w, a, b)
        m = NEW_INT.match(w)
        if m:
            sign, body, suf = m.group(1), m.group(2).replace("_", "").lower(), (m.group(3) or "").lower()
            base = 16 if body.startswith("0x") else 2 if body.startswith("0b") else 10
            n = int(body, base) if base != 2 else int(body[2:], 2)
            v = -n if sign == "-" else n
            unsigned = suf.startswith("u") or (base != 10 and suf[:1] != "s")
            t = suf[-1:] or "i"
            bits = BITS[t]
            lo, hi = (0, 2 ** bits - 1) if unsigned else (-2 ** (bits - 1), 2 ** (bits - 1) - 1)
            if not (lo <= v <= hi or (base != 10 and abs(v) <= hi)):
                raise Bad(a, b, _tr("“{}” is out of range ({} to {})").format(w, lo, hi))
            if unsigned and v > 2 ** (bits - 1) - 1:
                v -= 2 ** bits
            return N("num", float(v), a, b, t)
        if NEW_FLOAT.match(w) and not re.match(r"[-+]?0\d+$", w):
            suf = w[-1].lower() if w[-1] in "fFdD" else "d"
            return N("num", float(w.rstrip("fFdD").replace("_", "")), a, b, suf)
        raise Bad(a, b, _tr("“{}” is not a valid number (text that starts with a digit, + - or . needs quotes)").format(w))


def kind(n):
    return (n.k, n.q) if n.k == "num" else ("num", "b") if n.k == "bool" else n.k


def parse(s, mode, i=0, whole=True):
    """-> (node, end). Raises Bad."""
    p = Parser(s, mode, i)
    n = p.value()
    if whole:
        p.ws()
        if p.i < len(s):
            raise Bad(p.i, len(s), _tr("Unexpected text after the end: “{}”").format(s[p.i:p.i + 12]))
    return n, p.i


# ---------- the checker of one value ----------
class Ctx:
    """What the rules need to know: the pack format, the registries and the open project. Warnings pile up in .notes."""

    def __init__(self, eng=None, fmt=None):
        self.reg = getattr(eng, "registry", None)
        self.proj = getattr(eng, "project", None)
        self.fmt = fmt or getattr(eng, "fmt", None) or LATEST
        self.exact = getattr(eng, "exact", True)
        self.notes = []

    @property
    def mode(self):
        return "new" if self.fmt >= NEW_SNBT else "old"

    def note(self, a, b, msg, level="warn"):
        self.notes.append(Bad(a, b, msg, level))

    def ids(self, name):
        r = self.reg
        return r.idset(name) if r is not None and getattr(r, "loaded", False) else set()

    def in_project(self, name, i):
        """The open datapack may define this id itself (data/minecraft/enchantment/…)."""
        root = getattr(self.proj, "root", None)
        if not root:
            return False
        ns, _, path = full(i).partition(":")
        return (root / "data" / ns / name / f"{path}.json").exists()

    def known(self, name, i, a, b, label=None, tags=False):
        """Registry lookup: only judges the minecraft: namespace (mods and other packs add their own)."""
        if not isinstance(i, str):
            raise Bad(a, b, _tr("{} must be text").format(_tr("This id")))
        if i.startswith("#"):
            if not tags:
                raise Bad(a, b, _tr("A #tag is not allowed here"))
            have, i, name, label = self.ids("tag/" + name), i[1:], "tags/" + name, _tr("tag")
        else:
            have = self.ids(name)
        if not ID.match(i):
            raise Bad(a, b, bad_id(i))
        f = full(i)
        if not have or not f.startswith("minecraft:") or f in have or self.in_project(name, f):
            return
        label = label or name.split("/")[-1].replace("_", " ")
        soft = not self.exact or (name.startswith("tags/") and self.fmt < 61)  # older versions accept a missing #tag
        raise Bad(a, b, _tr("Unknown {} “{}”.").format(label, i) + close_to(short(f), [short(x) for x in have]),
                  "warn" if soft else "error")


def bad_id(i):
    if i.lower() != i and ID.match(i.lower()):
        return _tr("Ids are always lowercase: “{}”").format(i.lower())
    return _tr("“{}” is not a valid id (only a-z 0-9 _ - . / and one “:”)").format(i)


def number(n, lo=None, hi=None, what=""):
    if n.k not in ("num", "bool"):
        raise Bad(n.a, n.b, _tr("{} must be a number").format(what or _tr("This value")))
    v = float(n.v)
    if lo is not None and v < lo or hi is not None and v > hi:
        if hi is None:
            raise Bad(n.a, n.b, _tr("{} must be {} or more").format(what or _tr("This value"), lo))
        raise Bad(n.a, n.b, _tr("{} must be between {} and {}").format(what or _tr("This value"), lo, hi))


def need_map(n, what):
    if n.k != "obj":
        raise Bad(n.a, n.b, _tr("{} must be a {{…}} block").format(what))


def need_str(n, what):
    if n.k != "str":
        raise Bad(n.a, n.b, _tr("{} must be text").format(what))


def enum(n, options, what):
    if n.k != "str" or n.v not in options:
        raise Bad(n.a, n.b, _tr("Unknown {} “{}”. Use: {}").format(what, n.v, one_of(options)) + close_to(n.v, options))


# ---------- text components ----------
TEXT_KEYS = ("type text translate fallback with score selector separator keybind nbt block entity storage interpret plain "
             "source object atlas sprite player hat extra color font bold italic underlined strikethrough obfuscated "
             "shadow_color insertion click_event hover_event").split()
STYLES = ("bold", "italic", "underlined", "strikethrough", "obfuscated")
CONTENT = ("text", "translate", "score", "selector", "keybind", "nbt")
TEXT_TYPES = ("text", "translatable", "score", "selector", "keybind", "nbt", "object")
CLICKS = {"open_url": "url", "run_command": "command", "suggest_command": "command", "change_page": "page",
          "copy_to_clipboard": "value", "show_dialog": "dialog", "custom": "id"}
HEX = re.compile(r"^#[0-9a-fA-F]{1,6}$")


def color_problem(v):
    """-> message when this text is not a valid colour of a text component, else None."""
    if v in COLORS or HEX.match(v):
        return None
    if v.startswith("#"):
        return _tr("“{}” is not a valid colour: use # and 6 digits from 0-9 A-F, like #FF8800").format(v)
    if re.fullmatch("[0-9a-fA-F]{6}", v):
        return _tr("Hex colours need a “#”: “#{}”").format(v)
    low = v.lower().replace(" ", "_").removeprefix("minecraft:")
    if low in COLORS:
        return _tr("Write this colour as “{}”").format(low)
    return _tr("Unknown colour “{}”. Use a name ({}) or a hex colour like #FF8800 (Tools → Colours).").format(
        v, one_of(COLORS, 5)) + close_to(low, COLORS)


def check_text(cx, n, json_rules=False):
    """A text component already parsed. json_rules: written as JSON (before 1.21.5), where booleans are strict."""
    if n.k == "str":
        return
    if n.k == "list":
        if not n.v:
            raise Bad(n.a, n.b, _tr("The text list is empty"))
        for x in n.v:
            check_text(cx, x, json_rules)
        return
    if n.k != "obj":
        raise Bad(n.a, n.b, _tr("A text must be \"quoted text\", an object or a list"))
    keys = n.keys()
    objects = cx.fmt >= 88 and ("object" in keys or "sprite" in keys or "player" in keys)
    if not any(k in keys for k in CONTENT) and not objects:
        msg = _tr("This text has no content: add “text”")
        for k in keys:
            hint = close_to(k, CONTENT, 0.7)
            if hint and k not in TEXT_KEYS:
                msg = _tr("Unknown key “{}”.").format(k) + hint
                break
        raise Bad(n.a, n.b, msg)
    new = cx.fmt >= TEXT_OBJECTS
    for key, kn, v in n.v:
        if key == "color":
            if v.k != "str":
                raise Bad(v.a, v.b, _tr("The colour must be text, like \"red\" or \"#FF8800\""))
            msg = color_problem(v.v)
            if msg:
                raise Bad(v.a, v.b, msg)
        elif key in STYLES:
            if v.k != "bool" and (json_rules or v.k != "num"):
                raise Bad(v.a, v.b, _tr("“{}” must be true or false, without quotes").format(key))
        elif key in ("text", "translate", "keybind", "nbt", "insertion"):
            if v.k != "str":
                raise Bad(v.a, v.b, _tr("“{}” must be text: put it in quotes").format(key))
        elif key == "extra":
            if v.k != "list":
                raise Bad(v.a, v.b, _tr("“extra” must be a list [ ]"))
            check_text(cx, v, json_rules)
        elif key == "with":
            for x in v.items:
                if x.k == "obj":
                    check_text(cx, x, json_rules)
        elif key == "type":
            enum(v, TEXT_TYPES, _tr("text type"))
        elif key == "font":
            if v.k == "str" and not ID.match(v.v):
                raise Bad(v.a, v.b, bad_id(v.v))
        elif key == "score":
            if not (v.get("name") and v.get("objective")):
                raise Bad(v.a, v.b, _tr("“score” needs “name” and “objective”"))
        elif key == "selector":
            need_str(v, "“selector”")
            if v.v.startswith("@"):
                try:
                    check_selector(Ctx2(cx), v.v)
                except Bad as e:
                    raise Bad(v.a, v.b, e.msg, "error" if cx.fmt >= 61 else "warn")
        elif key == "shadow_color":
            if cx.fmt >= 61 and not (v.k == "num" or v.k == "list" and len(v.v) == 4):
                raise Bad(v.a, v.b, _tr("“shadow_color” is a number (ARGB) or a list of 4 values from 0 to 1"))
        elif key in ("click_event", "clickEvent"):
            check_click(cx, key, kn, v, new)
        elif key in ("hover_event", "hoverEvent"):
            check_hover(cx, key, kn, v, new, json_rules)
        elif key not in TEXT_KEYS:
            cx.note(kn.a, kn.b, _tr("Unknown key “{}”: Minecraft ignores it.").format(key) + close_to(key, TEXT_KEYS))
    if "nbt" in keys and not any(k in keys for k in ("block", "entity", "storage")):
        raise Bad(n.a, n.b, _tr("“nbt” needs “storage”, “entity” or “block”"))


def _renamed(cx, key, kn, new):
    good = {"clickEvent": "click_event", "hoverEvent": "hover_event"}
    if new and key in good:
        cx.note(kn.a, kn.b, _tr("Since 1.21.5 “{}” is ignored: use “{}”.").format(key, good[key]))
        return False
    if not new and key in good.values():
        old = next(k for k, v in good.items() if v == key)
        cx.note(kn.a, kn.b, _tr("Before 1.21.5 “{}” is ignored: use “{}”.").format(key, old))
        return False
    return True


def check_click(cx, key, kn, v, new):
    if not _renamed(cx, key, kn, new):
        return
    need_map(v, f"“{key}”")
    act = v.get("action")
    if act is None:
        raise Bad(v.a, v.b, _tr("“{}” needs “{}”").format(key, "action"))
    enum(act, list(CLICKS), _tr("click action"))
    if not new:
        return
    field = CLICKS[act.v]
    val = v.get(field)
    if val is None:
        wrong = " " + _tr("Since 1.21.5 it is not “value” anymore.") if v.get("value") else ""
        raise Bad(v.a, v.b, _tr("“{}” needs “{}”").format(act.v, field) + wrong)
    if act.v == "open_url" and not (val.k == "str" and re.match(r"https?://", val.v)):
        raise Bad(val.a, val.b, _tr("The link must start with https:// or http://"))
    if act.v == "change_page":
        number(val, 1)


def check_hover(cx, key, kn, v, new, json_rules):
    if not _renamed(cx, key, kn, new):
        return
    need_map(v, f"“{key}”")
    act = v.get("action")
    if act is None:
        raise Bad(v.a, v.b, _tr("“{}” needs “{}”").format(key, "action"))
    enum(act, ["show_text", "show_item", "show_entity"], _tr("hover action"))
    if act.v == "show_text":
        val = v.get("value") if new else v.get("contents", "value")
        if val is None:
            raise Bad(v.a, v.b, _tr("“{}” needs “{}”").format("show_text", "value" if new else "contents"))
        check_text(cx, val, json_rules)
    elif act.v == "show_item" and new:
        i = v.get("id")
        if i is not None and i.k == "str":
            cx.known("item", i.v, i.a, i.b)


class Ctx2(Ctx):
    """Same knowledge, separate notes (columns of a text inside another text mean nothing outside)."""

    def __init__(self, cx):
        self.reg, self.proj, self.fmt, self.exact, self.notes = cx.reg, cx.proj, cx.fmt, cx.exact, []


def text_value(cx, n):
    """A text component inside NBT/components: an object since 1.21.5, JSON inside a string before."""
    if cx.fmt >= TEXT_OBJECTS:
        if n.k == "str" and re.match(r'^\s*(\{\s*"|\[\s*[{"]|"[^"]*"\s*$)', n.v):
            cx.note(n.a, n.b, _tr("Since 1.21.5 this shows the JSON as it is written. Remove the quotes around it: {text:\"…\"}"))
            return
        return check_text(cx, n)
    if n.k != "str":
        raise Bad(n.a, n.b, _tr("Before 1.21.5 this text is JSON inside quotes: '{\"text\":\"…\"}'"))
    if not n.v.strip():
        raise Bad(n.a, n.b, _tr("This text is JSON inside quotes and cannot be empty: use '\"\"'"))
    if n.v.lstrip()[0] not in '{["':
        return
    sub = Ctx2(cx)
    try:
        check_text(sub, parse(n.v, "loose")[0], True)
    except Bad as e:
        raise Bad(n.a, n.b, e.msg, e.level)
    for x in sub.notes:
        cx.note(n.a, n.b, x.msg, x.level)


def check_component_arg(cx, s):
    """The argument of tellraw, title, bossbar…"""
    if cx.fmt >= TEXT_OBJECTS:
        return check_text(cx, parse(s, "new")[0])
    check_text(cx, parse(s, "json")[0], True)


# ---------- item components ----------
RENAMED = {"hide_tooltip": "tooltip_display={hide_tooltip:true}", "hide_additional_tooltip": "tooltip_display={hidden_components:[…]}",
           "fire_resistant": "damage_resistant", "unbreakble": "unbreakable", "lore_text": "lore", "name": "custom_name",
           "display": "custom_name / lore", "color": "dyed_color", "glint": "enchantment_glint_override", "attributes": "attribute_modifiers"}
SLOTS = "any mainhand offhand hand feet legs chest head armor body saddle".split()


def ench(cx, n):
    need_map(n, _tr("The enchantment list"))
    if cx.fmt < TEXT_OBJECTS and n.get("levels") is not None:
        n = n.get("levels")
        need_map(n, "“levels”")
    for key, kn, v in n.v:
        if key == "levels" and v.k == "obj":
            raise Bad(kn.a, kn.b, _tr("Since 1.21.5 there is no “levels”: write {sharpness:5} directly"))
        if key == "show_in_tooltip":
            raise Bad(kn.a, kn.b, _tr("“show_in_tooltip” was removed in 1.21.5: use the tooltip_display component"))
        cx.known("enchantment", key, kn.a, kn.b)
        number(v, 1 if cx.fmt >= 61 else 0, 255, _tr("The level"))


def dyed(cx, n):
    if n.k == "num":
        return
    hint = _tr("dyed_color is one number, like 16711680 for red (Tools → Colours makes it).")
    if cx.fmt >= TEXT_OBJECTS:
        if n.k == "list" and len(n.v) == 3 and all(x.k == "num" for x in n.v):
            return
    elif n.k == "obj" and n.get("rgb") is not None and n.get("rgb").k == "num":
        return
    raise Bad(n.a, n.b, hint)


def attrs(cx, n):
    if n.k == "obj" and cx.fmt < TEXT_OBJECTS and n.get("modifiers") is not None:
        n = n.get("modifiers")
    if n.k != "list":
        raise Bad(n.a, n.b, _tr("attribute_modifiers is a list [ ]"))
    for m in n.v:
        need_map(m, _tr("Each modifier"))
        for k in ("type", "amount", "operation") + (("id",) if cx.fmt >= 48 else ("name", "uuid")):
            if m.get(k) is None:
                raise Bad(m.a, m.b, _tr("Each modifier needs “{}”").format(k))
        t = m.get("type")
        if t.k == "str":
            attribute(cx, t.v, t.a, t.b)
        number(m.get("amount"), what="“amount”")
        enum(m.get("operation"), ["add_value", "add_multiplied_base", "add_multiplied_total"], _tr("operation"))
        if m.get("slot") is not None:
            enum(m.get("slot"), SLOTS, _tr("slot"))


def attribute(cx, i, a, b):
    """The attribute ids lost their generic./player. prefix in 1.21.2."""
    have = cx.ids("attribute")
    f = full(i)
    if have and f.startswith("minecraft:") and f not in have:
        bare = short(f).split(".")[-1]
        hit = next((x for x in sorted(have) if short(x).split(".")[-1] == bare), None)
        if hit:
            raise Bad(a, b, _tr("In this version the attribute is called “{}”").format(short(hit)))
    cx.known("attribute", i, a, b)


def item_obj(cx, n):
    need_map(n, _tr("The item"))
    i = n.get("id")
    if i is None:
        raise Bad(n.a, n.b, _tr("The item needs “{}”").format("id"))
    need_str(i, "“id”")
    cx.known("item", i.v, i.a, i.b)
    comps = n.get("components")
    if comps is not None and comps.k == "obj":
        for key, kn, v in comps.v:
            component(cx, key.removeprefix("!"), kn.a, kn.b, None if key.startswith("!") else v)


def texts(cx, n):
    if n.k != "list":
        raise Bad(n.a, n.b, _tr("This is a list: put the lines inside [ ]"))
    for x in n.v:
        text_value(cx, x)


def food(cx, n):
    need_map(n, "food")
    for k in ("nutrition", "saturation"):
        if n.get(k) is None:
            raise Bad(n.a, n.b, _tr("“{}” needs “{}”").format("food", k))
    number(n.get("nutrition"), 0, what="“nutrition”")
    number(n.get("saturation"), what="“saturation”")


def potion(cx, n):
    p = n if n.k == "str" else n.get("potion")
    if p is not None and p.k == "str":
        cx.known("potion", p.v, p.a, p.b)
    c = n.get("custom_color")
    if c is not None:
        number(c, what="“custom_color”")
    for e in (n.get("custom_effects") or N("list", [], 0, 0)).items:
        i = e.get("id")
        if i is not None and i.k == "str":
            cx.known("mob_effect", i.v, i.a, i.b, _tr("effect"))


def container(cx, n):
    for x in n.items:
        need_map(x, _tr("Each slot"))
        if x.get("slot") is None or x.get("item") is None:
            raise Bad(x.a, x.b, _tr("Each slot needs “slot” and “item”"))
        number(x.get("slot"), 0, 255, "“slot”")
        item_obj(cx, x.get("item"))


def model_data(cx, n):
    if cx.fmt >= 61:
        if n.k != "obj":
            raise Bad(n.a, n.b, _tr("Since 1.21.4 custom_model_data is {floats:[1.0]} (or flags, strings, colors)"))
    elif n.k != "num":
        raise Bad(n.a, n.b, _tr("Before 1.21.4 custom_model_data is one whole number"))


def keyed(reg, *keys):
    def run(cx, n):
        need_map(n, _tr("This component"))
        for k, r in zip(keys, reg):
            v = n.get(k)
            if v is None:
                raise Bad(n.a, n.b, _tr("“{}” is missing").format(k))
            if v.k == "str":
                cx.known(r, v.v, v.a, v.b)
    return run


def field(name, test, required=False):
    def run(cx, n):
        need_map(n, _tr("This component"))
        v = n.get(name)
        if v is None:
            if required:
                raise Bad(n.a, n.b, _tr("“{}” is missing").format(name))
            return
        test(cx, v)
    return run


def num(lo=None, hi=None):
    return lambda cx, n: number(n, lo, hi)


def choice(options, what):
    return lambda cx, n: enum(n, options, _tr(what) if what else what)


def boolean(cx, n):
    if n.k not in ("bool", "num"):
        raise Bad(n.a, n.b, _tr("Use true or false, without quotes"))


def empty_map(cx, n):
    if n.k != "obj":
        raise Bad(n.a, n.b, _tr("This component is just turned on: write ={}"))


def ident(cx, n):
    need_str(n, _tr("This id"))
    if not ID.match(n.v):
        raise Bad(n.a, n.b, bad_id(n.v))


def states_map(cx, n):
    need_map(n, "block_state")
    for k, _kn, v in n.v:
        if v.k != "str":
            raise Bad(v.a, v.b, _tr("Block state values need quotes: {}:\"…\"").format(k))


def entity_data(cx, n):
    if n.k == "obj" and n.get("id") is None:
        raise Bad(n.a, n.b, _tr("entity_data needs “id”, like {id:\"minecraft:pig\",…}"))


def hidden(cx, n):
    need_map(n, "tooltip_display")
    for x in (n.get("hidden_components") or N("list", [], 0, 0)).items:
        if x.k == "str":
            cx.known("data_component_type", x.v, x.a, x.b, _tr("item component"))


def positive(cx, n):
    number(n)
    if float(n.v) <= 0:
        raise Bad(n.a, n.b, _tr("This value must be more than 0"))


ANIMATIONS = "none eat drink block bow spear crossbow spyglass toot_horn brush bundle trident".split()
EQUIP = "mainhand offhand feet legs chest head body saddle".split()


def custom(cx, n):
    if n.k != "obj" and (cx.fmt < 48 or n.k != "str"):
        raise Bad(n.a, n.b, _tr("{} must be a {{…}} block").format("custom_data"))


def pot(cx, n):
    """A list of four until 26.2, a map of sides from 26.3."""
    if cx.fmt >= 121:
        need_map(n, _tr("The drawings of the pot"))
    elif n.k != "list":
        raise Bad(n.a, n.b, _tr("{} must be a list [ ]").format("pot_decorations"))


COMPONENT = {
    "custom_data": custom,     "custom_name": text_value, "item_name": text_value, "lore": texts, "dyed_color": dyed, "enchantments": ench,
    "stored_enchantments": ench, "max_stack_size": num(1, 99), "max_damage": num(1), "damage": num(0), "repair_cost": num(0),
    "rarity": choice(["common", "uncommon", "rare", "epic"], "rarity"), "unbreakable": empty_map, "glider": empty_map,
    "intangible_projectile": empty_map, "creative_slot_lock": empty_map, "enchantment_glint_override": boolean, "food": food,
    "potion_contents": potion, "attribute_modifiers": attrs, "container": container, "custom_model_data": model_data,
    "trim": keyed(("trim_pattern", "trim_material"), "pattern", "material"), "base_color": choice(DYES, "dye colour"),
    "block_state": states_map, "entity_data": entity_data, "item_model": ident, "tooltip_style": ident, "tooltip_display": hidden,
    "enchantable": field("value", num(1), True), "use_cooldown": field("seconds", positive, True),
    "consumable": field("animation", choice(ANIMATIONS, "animation")),
    "equippable": field("slot", choice(EQUIP, "slot"), True),
    "firework_explosion": field("shape", choice(["small_ball", "large_ball", "star", "creeper", "burst"], "shape"), True),
    "bundle_contents": lambda cx, n: [item_obj(cx, x) for x in n.items],
    "jukebox_playable": lambda cx, n: need_map(n, _tr("The song")) if cx.fmt < 71 else need_str(n, _tr("The song")),
    "pot_decorations": lambda cx, n: pot(cx, n),
    "charged_projectiles": lambda cx, n: [item_obj(cx, x) for x in n.items],
}


def component(cx, name, a, b, value, predicate=False):
    regs = ("data_component_type",) if not predicate else ("data_component_type", "data_component_predicate_type", "item_sub_predicate_type")
    if not ID.match(name):
        raise Bad(a, b, bad_id(name))
    f = full(name)
    have = cx.ids("data_component_type")
    if have and f.startswith("minecraft:") and not any(f in cx.ids(r) for r in regs) and not (predicate and short(f) == "count"):
        new = RENAMED.get(short(f))
        msg = _tr("Unknown item component “{}”.").format(name)
        if new and full(re.split(r"[={ ]", new)[0]) in have:
            raise Bad(a, b, msg + _tr(" In this version use “{}”.").format(new))
        raise Bad(a, b, msg + close_to(short(f), [short(x) for x in have]), "error" if cx.exact else "warn")
    rule = COMPONENT.get(short(f))
    if rule and value is not None:
        rule(cx, value)


def check_item(cx, s, predicate=False):
    """item, item[component=value], and for predicates also *, #tag and item[component~…|!…]."""
    m = re.match(r"[^\[{]*", s)
    name, i = m.group(0), m.end()
    if name == "*" and predicate:
        pass
    elif not name:
        raise Bad(0, 1, _tr("Missing item id"))
    else:
        cx.known("item", name, 0, len(name), tags=predicate)
    if i >= len(s):
        return
    if s[i] == "{":
        if cx.fmt >= COMPONENTS:
            raise Bad(i, len(s), _tr("Since 1.20.5 items use components in [ ] instead of NBT in { }, like item[custom_data=…]"))
        need_map(parse(s, "old", i)[0], "NBT")
        return
    if cx.fmt < COMPONENTS:
        raise Bad(i, len(s), _tr("Item components [ ] need 1.20.5 or newer (this pack uses item{nbt})"))
    start, seen, vals = i, {}, {}
    i += 1
    while True:
        i = skip(s, i)
        if i < len(s) and s[i] == "]":
            break
        neg = i < len(s) and s[i] == "!"
        if neg:
            i = skip(s, i + 1)
        m = re.compile(r"[^\s=~,\]|\[{}]*").match(s, i)
        key, a, b = m.group(0), m.start(), m.end()
        if not key:
            if b >= len(s):
                raise Bad(start, start + 1, _tr("This “{}” is never closed: missing “{}”").format("[", "]"))
            raise Bad(b, b + 1, _tr("Expected a component name here"))
        i = skip(s, b)
        op = s[i:i + 1]
        node = None
        if neg and not predicate:
            if cx.fmt < 48:
                raise Bad(a - 1, b, _tr("Removing a component with “!” needs 1.21 or newer"))
        elif op in ("=", "~") and op:
            if op == "~" and not predicate:
                raise Bad(i, i + 1, _tr("Use “=” here (“~” only works when testing items)"))
            if skip(s, i + 1) >= len(s):
                raise Bad(a, len(s), _tr("Missing value after “{}=”").format(key))
            node, i = parse(s, cx.mode, i + 1, whole=False)
        elif not predicate:
            raise Bad(a, b, _tr("“{}” needs a value: {}=…").format(key, key))
        if not predicate:
            if full(key) in seen:
                raise Bad(a, b, _tr("“{}” appears twice").format(key))
            seen[full(key)] = 1
            vals[short(full(key))] = node
        component(cx, key, a, b, None if op == "~" else node, predicate)
        i = skip(s, i)
        c = s[i:i + 1]
        if c == "," or (c == "|" and predicate):
            i += 1
            continue
        if c == "]":
            break
        if not c:
            raise Bad(start, start + 1, _tr("This “{}” is never closed: missing “{}”").format("[", "]"))
        raise Bad(i, i + 1, _tr("Missing comma or “{}” here").format("]"))
    if i + 1 < len(s):
        raise Bad(i + 1, len(s), _tr("Unexpected text after the end: “{}”").format(s[i + 1:i + 13]))
    size, dmg = vals.get("max_stack_size"), vals.get("max_damage")
    if size is not None and dmg is not None and cx.fmt < 101 and size.k == "num" and size.v > 1:
        raise Bad(size.a, size.b, _tr("An item with max_damage cannot stack: use max_stack_size=1"))


def skip(s, i):
    while i < len(s) and s[i].isspace():
        i += 1
    return i


# ---------- blocks ----------
def check_block(cx, s, predicate=False):
    m = re.match(r"[^\[{]*", s)
    name, i = m.group(0), m.end()
    if not name:
        raise Bad(0, 1, _tr("Missing block id"))
    cx.known("block", name, 0, len(name), tags=predicate)
    states = getattr(cx.reg, "states", None) or {}
    info = states.get(short(full(name)))
    props = info[0] if info else ({} if states and full(name) in cx.ids("block") else None)
    if s[i:i + 1] == "[":
        start, seen = i, set()
        i += 1
        while True:
            i = skip(s, i)
            if s[i:i + 1] == "]":
                i += 1
                break
            m = re.compile(r"\"[^\"]*\"|[^\s=,\]]*").match(s, i)
            key, a, b = m.group(0).strip('"'), m.start(), m.end()
            if not key:
                if b >= len(s):
                    raise Bad(start, start + 1, _tr("This “{}” is never closed: missing “{}”").format("[", "]"))
                raise Bad(b, b + 1, _tr("Expected a block state name here"))
            if props is not None and key not in props:
                if not props:
                    raise Bad(a, b, _tr("“{}” has no block states").format(name))
                raise Bad(a, b, _tr("“{}” has no state “{}”. It has: {}").format(name, key, one_of(props)) + close_to(key, props))
            if key in seen:
                raise Bad(a, b, _tr("“{}” appears twice").format(key))
            seen.add(key)
            i = skip(s, b)
            if s[i:i + 1] != "=":
                raise Bad(a, b, _tr("“{}” needs a value: {}=…").format(key, key))
            i = skip(s, i + 1)
            m = re.compile(r"\"[^\"]*\"|[^\s=,\]]*").match(s, i)
            val, a, b = m.group(0).strip('"'), m.start(), m.end()
            if props is not None and val not in props[key]:
                raise Bad(a, b, _tr("“{}” cannot be “{}”. Use: {}").format(key, val, one_of(props[key])) + close_to(val, props[key]))
            i = skip(s, b)
            c = s[i:i + 1]
            if c == ",":
                i += 1
            elif c != "]":
                if not c:
                    raise Bad(start, start + 1, _tr("This “{}” is never closed: missing “{}”").format("[", "]"))
                raise Bad(i, i + 1, _tr("Missing comma or “{}” here").format("]"))
    if i < len(s):
        if s[i] != "{":
            raise Bad(i, len(s), _tr("Unexpected text after the end: “{}”").format(s[i:i + 12]))
        parse(s, cx.mode, i)


# ---------- selectors ----------
OPTIONS = ("x y z dx dy dz distance x_rotation y_rotation scores tag team limit sort level gamemode name type nbt "
           "predicate advancements").split()
ONCE = set("x y z dx dy dz distance x_rotation y_rotation scores limit sort level advancements".split())
GAMEMODES = ["survival", "creative", "adventure", "spectator"]
SORTS = ["nearest", "furthest", "random", "arbitrary"]
FLOAT = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")
INT = re.compile(r"^-?\d+$")


def check_range(text, a, whole, lowest=None, ordered=True, what=""):
    """1..5, ..5, 1.., 3"""
    b = a + len(text)
    lo, dots, hi = text.partition("..")
    if not text or text == "..":
        raise Bad(a, max(b, a + 1), _tr("Expected a number or a range like 1..5"))
    if whole and re.fullmatch(r"-?\d*\.?\d*", lo) and re.fullmatch(r"-?\d*\.?\d*", hi) and ("." in lo or "." in hi):
        raise Bad(a, b, _tr("Only whole numbers here: “{}”").format(text))
    rx = INT if whole else FLOAT
    for part in (lo, hi):
        if part and not rx.match(part):
            raise Bad(a, b, _tr("“{}” is not a valid range (use 5, 1..5, 1.. or ..5)").format(text))
        if part and whole and not INT_MIN <= int(part) <= INT_MAX:
            raise Bad(a, b, _tr("“{}” is out of range ({} to {})").format(part, INT_MIN, INT_MAX))
    if lowest is not None and any(p and float(p) < lowest for p in (lo, hi)):
        raise Bad(a, b, _tr("“{}” cannot be negative").format(what))
    if ordered and lo and hi and float(lo) > float(hi):
        raise Bad(a, b, _tr("The range is backwards: write {}..{}").format(hi, lo))


def check_selector(cx, s, i=0, whole=True):
    """@e[type=pig,limit=1] -> (end, letter, options {name: [(negated, value)]}). Raises Bad."""
    c = s[i + 1:i + 2]
    letters = "parsen" if cx.fmt >= 48 else "parse"
    if c not in letters or not c:
        raise Bad(i, i + 2, _tr("Unknown selector “{}”. Use: {}").format("@" + c, " ".join("@" + x for x in letters)))
    i += 2
    opts = {}
    if s[i:i + 1] == "[":
        i = _options(cx, s, i, c, opts)
    if whole and i < len(s):
        raise Bad(i, len(s), _tr("Unexpected text after the end: “{}”").format(s[i:i + 12]))
    return i, c, opts


def _options(cx, s, i, letter, opts):
    start = i
    never = _tr("This “{}” is never closed: missing “{}”").format("[", "]")
    i = skip(s, i + 1)
    while True:
        if i >= len(s):
            raise Bad(start, start + 1, never)
        if s[i] == "]":
            return i + 1
        m = re.compile(r"\"[^\"]*\"|[^\s=,\]]*").match(s, i)
        key, a, b = m.group(0), m.start(), m.end()
        if key not in OPTIONS:
            extra = {"r": "distance=..", "rm": "distance=..", "c": "limit", "m": "gamemode", "l": "level", "lm": "level"}.get(key)
            hint = _tr(" In Java Edition use “{}”.").format(extra) if extra else close_to(key.lower(), OPTIONS)
            raise Bad(a, max(b, a + 1), _tr("Unknown selector option “{}”.").format(key) + hint)
        i = skip(s, b)
        if s[i:i + 1] != "=":
            raise Bad(a, b, _tr("“{}” needs a value: {}=…").format(key, key))
        i = skip(s, i + 1)
        _allowed(cx, key, a, b, letter, opts)
        neg = False
        if s[i:i + 1] == "!" and key in ("tag", "team", "gamemode", "name", "type", "nbt", "predicate"):
            neg, i = True, skip(s, i + 1)
        va = i
        if key in ("scores", "advancements"):
            i = _submap(cx, s, i, key)
        elif key == "nbt":
            if s[i:i + 1] != "{":
                raise Bad(va, va + 1, _tr("“nbt” needs a {…} block"))
            _n, i = parse(s, cx.mode, i, whole=False)
        elif key in ("name", "tag", "team") and s[i:i + 1] in ('"', "'"):
            if key != "name":
                raise Bad(i, i + 1, _tr("“{}” does not take quotes").format(key))
            p = Parser(s, "old", i)
            p.string()
            i = p.i
        else:
            i = re.compile(r"[^\s,\]]*").match(s, i).end()
        val = s[va:i]
        _value(cx, key, val, va, neg, opts)
        opts.setdefault(key, []).append((neg, val))
        j = skip(s, i)
        ch = s[j:j + 1]
        if ch == ",":
            i = skip(s, j + 1)
        elif ch == "]":
            return j + 1
        elif not ch:
            raise Bad(start, start + 1, never)
        else:
            e = re.compile(r"[^,\]]*").match(s, j).end()
            hint = _tr(". Names with spaces need quotes: name=\"…\"") if key == "name" else ""
            raise Bad(va, e, _tr("Missing comma or “{}” here").format("]") + hint)


def _allowed(cx, key, a, b, letter, opts):
    """Options Minecraft refuses to repeat or to use with this selector."""
    had = opts.get(key, [])
    if key in ONCE and had:
        raise Bad(a, b, _tr("“{}” can only be used once").format(key))
    if letter == "s" and key in ("limit", "sort"):
        raise Bad(a, b, _tr("“{}” makes no sense with @s (it is always one entity)").format(key))
    if key == "type" and letter in "par" and cx.fmt < 107:
        raise Bad(a, b, _tr("@{} only finds players: “type” is not allowed, use @e").format(letter))
    if key in ("name", "team", "gamemode", "type") and any(not neg and not v.startswith("#") for neg, v in had):
        raise Bad(a, b, _tr("“{}” was already decided by the previous one; only !values can repeat").format(key))


def _submap(cx, s, i, key):
    start = i
    if s[i:i + 1] != "{":
        raise Bad(i, i + 1, _tr("“{}” needs a {{…}} block").format(key))
    i = skip(s, i + 1)
    while True:
        if i >= len(s):
            raise Bad(start, start + 1, _tr("This “{}” is never closed: missing “{}”").format("{", "}"))
        if s[i] == "}":
            return i + 1
        m = re.compile(r"[^\s=,}:\]]*(?::[a-z0-9_./\-]+(?==|\s*=))?").match(s, i)
        name, a, b = m.group(0), m.start(), m.end()
        i = skip(s, b)
        if s[i:i + 1] != "=" or not name:
            raise Bad(a, max(b, i + 1), _tr("Here it is name=value (with “=”)"))
        i = skip(s, i + 1)
        if key == "advancements" and s[i:i + 1] == "{":
            i = _submap(cx, s, i, "advancements")
        else:
            m = re.compile(r"[^\s,}\]]*").match(s, i)
            if key == "scores":
                check_range(m.group(0), m.start(), True)
            elif m.group(0) not in ("true", "false"):
                raise Bad(m.start(), m.end(), _tr("Use true or false, without quotes"))
            i = m.end()
        i = skip(s, i)
        if s[i:i + 1] == ",":
            i = skip(s, i + 1)
        elif s[i:i + 1] not in ("}", ""):
            raise Bad(i, i + 1, _tr("Missing comma or “{}” here").format("}"))


def _value(cx, key, v, a, neg, opts):
    b = a + len(v)
    if key in ("distance", "level"):
        check_range(v, a, key == "level", 0, what=key)
    elif key in ("x_rotation", "y_rotation"):
        check_range(v, a, False, ordered=False)
    elif key in ("x", "y", "z", "dx", "dy", "dz"):
        if not FLOAT.match(v):
            raise Bad(a, b, _tr("“{}” must be a plain number (no ~ or ^)").format(key))
    elif key == "limit":
        if not INT.match(v) or int(v) < 1:
            raise Bad(a, b, _tr("“limit” must be a whole number, 1 or more"))
    elif key == "sort":
        if v not in SORTS:
            raise Bad(a, b, _tr("Unknown {} “{}”. Use: {}").format("sort", v, one_of(SORTS)) + close_to(v, SORTS))
    elif key == "gamemode":
        if v not in GAMEMODES:
            raise Bad(a, b, _tr("Unknown {} “{}”. Use: {}").format(_tr("game mode"), v, one_of(GAMEMODES)) + close_to(v.lower(), GAMEMODES))
    elif key == "type":
        if v[:1] in ('"', "'") or not v:
            raise Bad(a, b, _tr("Write the entity type without quotes"))
        if v.startswith("#"):
            if not ID.match(v[1:]):
                raise Bad(a, b, bad_id(v[1:]))
        else:
            cx.known("entity_type", v, a, b)
    elif key in ("tag", "team", "name") and v[:1] not in ('"', "'"):
        if v and not re.fullmatch(r"[A-Za-z0-9_.+\-]+", v):
            raise Bad(a, b, _tr("“{}” has characters that are not allowed here (only letters, numbers, _ - . +)").format(v))
    elif key == "predicate" and not ID.match(v):
        raise Bad(a, b, bad_id(v))
    if key in ("name", "gamemode", "type") or (key == "team" and cx.fmt >= 107):
        plain = not neg and not (key == "type" and v.startswith("#"))
        if plain and any(n for n, _v in opts.get(key, [])) or (
                plain and key == "type" and cx.fmt >= 107 and opts.get("type")):
            raise Bad(a, b, _tr("“{}” cannot mix !values and a normal value").format(key))


def selector_kind(letter, opts):
    """-> (can be more than one entity, can include non-players)"""
    limit = opts.get("limit")
    many = letter in "ae" if not limit else int(limit[0][1]) > 1
    others = letter in "esn" and not any(not neg and full(v) == "minecraft:player" for neg, v in opts.get("type", []))
    return many, others and letter != "s"


def check_entity(cx, s, props):
    if not s.startswith("@"):
        return
    _end, letter, opts = check_selector(cx, s)
    many, others = selector_kind(letter, opts)
    if props.get("amount") == "single" and many:
        raise Bad(0, len(s), _tr("Only one target is allowed here: add limit=1"))
    if props.get("type") == "players" and others:
        raise Bad(0, len(s), _tr("Only players are allowed here: use @a, @p or @e[type=player]"))


def check_message(cx, s):
    """say/msg: free text, but selectors with [ ] inside it are read by the game."""
    for m in re.finditer(r"@[parsen](?=\[)", s):
        check_selector(cx, s, m.start(), whole=False)


# ---------- other arguments ----------
PARTICLE_NEEDS = {"dust": ("color", "scale"), "dust_color_transition": ("from_color", "to_color", "scale"), "block": ("block_state",),
                  "falling_dust": ("block_state",), "block_marker": ("block_state",), "dust_pillar": ("block_state",), "item": ("item",)}


def check_particle(cx, s):
    m = re.match(r"[^{]*", s)
    name, i = m.group(0), m.end()
    cx.known("particle_type", name, 0, len(name), _tr("particle"))
    if cx.fmt < COMPONENTS:
        return
    need = PARTICLE_NEEDS.get(short(full(name)), ())
    n = N("obj", [], 0, len(s))
    if i < len(s):
        n = parse(s, cx.mode, i)[0]
    for k in need:
        if n.get(k) is None:
            raise Bad(0, len(s), _tr("The {} particle needs “{}”: {}").format(
                short(name), k, short(name) + "{" + ",".join(f"{x}:…" for x in need) + "}"))
    if short(name) == "dust":
        c = n.get("color")
        if c.k == "num" and cx.fmt < 57 or c.k not in ("num", "list") or c.k == "list" and len(c.v) != 3:
            raise Bad(c.a, c.b, _tr("The colour is [red,green,blue] with values from 0.0 to 1.0"))
        number(n.get("scale"), 0.01, 4, "“scale”")
    b = n.get("block_state")
    if b is not None and b.k == "str":
        cx.known("block", b.v, b.a, b.b)


def check_path(cx, s):
    """NBT path: a.b[0].c{d:1}."x y" """
    i, first = 0, True
    while i < len(s):
        c = s[i]
        if c == "[":
            j = skip(s, i + 1)
            if s[j:j + 1] == "{":
                _n, j = parse(s, cx.mode, j, whole=False)
            else:
                j = re.compile(r"-?\d*").match(s, j).end()
            j = skip(s, j)
            if s[j:j + 1] != "]":
                raise Bad(i, len(s), _tr("Inside [ ] goes a number, {…} or nothing"))
            i = j + 1
        elif c == "{":
            _n, i = parse(s, cx.mode, i, whole=False)
        elif c == "." and not first:
            i += 1
            if i >= len(s) or s[i] in ".[]}":
                raise Bad(i - 1, i + 1, _tr("Expected a name here"))
            i = _path_name(s, i)
        elif first:
            i = _path_name(s, i)
        else:
            raise Bad(i, len(s), _tr("Unexpected text after the end: “{}”").format(s[i:i + 12]))
        first = False


def _path_name(s, i):
    if s[i] in "\"'":
        p = Parser(s, "old", i)
        p.string()
        return p.i
    m = re.compile(r"[^\s\"'\[\].{}]+").match(s, i)
    if not m:
        raise Bad(i, i + 1, _tr("Expected a name here"))
    return m.end()


SLOT_LIMITS = {"container": 54, "hotbar": 9, "inventory": 27, "enderchest": 27, "villager": 8, "horse": 15, "player.crafting": 4}


def check_slot(cx, s):
    """Only the numbered families: the named ones (weapon.mainhand…) change between versions."""
    if s == "saddle" and cx.fmt < 71:
        raise Bad(0, len(s), _tr("The “{}” slot needs 1.21.5 or newer").format(s))
    fam, dot, n = s.rpartition(".")
    if dot and fam in SLOT_LIMITS and n.isdigit() and int(n) >= SLOT_LIMITS[fam]:
        raise Bad(0, len(s), _tr("The last slot of “{}” is {}.{}").format(fam, fam, SLOT_LIMITS[fam] - 1))
    named = {"weapon": ["mainhand", "offhand", "*"], "armor": ["head", "chest", "legs", "feet", "body", "*"]}.get(fam)
    if named and n not in named:
        raise Bad(0, len(s), _tr("Unknown {} “{}”. Use: {}").format(_tr("slot"), s, one_of(f"{fam}.{x}" for x in named)))


def check_criteria(cx, s):
    simple = "dummy trigger deathCount playerKillCount totalKillCount health food air armor xp level".split()
    if s in simple or re.fullmatch(r"(teamkill|killedByTeam)\.(%s)" % "|".join(COLORS), s):
        return
    m = re.fullmatch(r"minecraft\.(\w+):(?:minecraft\.)?([a-z0-9_]+)", s)
    if not m:
        if ":" in s:
            return
        raise Bad(0, len(s), _tr("Unknown {} “{}”. Use: {}").format(_tr("criterion"), s, one_of(simple)) + close_to(s, simple))
    reg = {"mined": "block", "killed": "entity_type", "killed_by": "entity_type", "custom": "custom_stat"}.get(m.group(1), "item")
    cx.known(reg, m.group(2), 0, len(s))


def check_time(cx, s, lo=None):
    m = re.fullmatch(r"(-?\d*\.?\d*)([a-z]*)", s)
    if not m or not FLOAT.match(m.group(1)) or m.group(2) not in ("", "t", "s", "d"):
        raise Bad(0, len(s), _tr("Times end in t (ticks), s (seconds) or d (days), like 5s"))
    if float(m.group(1)) < 0 and (lo is None or lo >= 0):
        raise Bad(0, len(s), _tr("“{}” cannot be negative").format(s))


def check_swizzle(cx, s):
    if not s or len(set(s)) != len(s) or set(s) - set("xyz"):
        raise Bad(0, len(s), _tr("Use a combination of x, y and z without repeating, like xz"))


def check_choice(cx, s, options, what):
    if s not in options:
        raise Bad(0, len(s), _tr("Unknown {} “{}”. Use: {}").format(what, s, one_of(options)) + close_to(s, options))


def check_coords(toks, whole):
    """toks: [(text, start, end)] of one position. ^ and ~ cannot be mixed."""
    local = [t for t in toks if t[0].startswith("^")]
    if local and len(local) != len(toks):
        raise Bad(toks[0][1], toks[-1][2], _tr("^ cannot be mixed with ~ or plain numbers: use ^ in all of them"))
    for t, a, b in toks:
        body = t[1:] if t[:1] in "~^" else t
        if "+" in body:
            raise Bad(a, b, _tr("Write {} without “+”").format(t.replace("+", "")))
        if whole and t[:1] not in "~^" and "." in t:
            raise Bad(a, b, _tr("Block positions are whole numbers here: “{}”").format(t))


def check_arg(cx, parser, props, tok):
    """Check one argument by its parser. Raises Bad (columns relative to the token); warnings go to cx.notes."""
    p = parser.removeprefix("minecraft:")
    if p in ("entity", "game_profile"):
        check_entity(cx, tok, props if p == "entity" else {"type": "players"})
    elif p == "score_holder":
        if tok.startswith("@"):
            check_selector(cx, tok)
    elif p in ("item_stack", "item_predicate"):
        check_item(cx, tok, p == "item_predicate")
    elif p in ("block_state", "block_predicate"):
        check_block(cx, tok, p == "block_predicate")
    elif p == "component":
        check_component_arg(cx, tok)
    elif p in ("nbt_compound_tag", "nbt_tag"):
        n = parse(tok, cx.mode)[0]
        if p == "nbt_compound_tag":
            need_map(n, _tr("The data"))
    elif p == "nbt_path":
        check_path(cx, tok)
    elif p == "particle":
        check_particle(cx, tok)
    elif p in ("int_range", "float_range"):
        check_range(tok, 0, p == "int_range")
    elif p == "gamemode":
        check_choice(cx, tok, GAMEMODES, _tr("game mode"))
    elif p == "entity_anchor":
        check_choice(cx, tok, ["eyes", "feet"], _tr("anchor"))
    elif p in ("color", "team_color"):
        check_choice(cx, tok, COLORS + ["reset"], _tr("colour"))
    elif p == "operation":
        check_choice(cx, tok, ["=", "+=", "-=", "*=", "/=", "%=", "<", ">", "><"], _tr("operation"))
    elif p == "scoreboard_slot":
        check_choice(cx, tok, ["list", "sidebar", "below_name"] + ["sidebar.team." + c for c in COLORS], _tr("display slot"))
    elif p == "swizzle":
        check_swizzle(cx, tok)
    elif p == "time":
        check_time(cx, tok, props.get("min"))
    elif p == "objective_criteria":
        check_criteria(cx, tok)
    elif p in ("item_slot", "item_slots", "slot_source"):
        if p == "slot_source" and tok.startswith("{"):
            parse(tok, cx.mode)
        else:
            check_slot(cx, tok.removeprefix("minecraft:"))
    elif p in ("function", "resource_location", "loot_table", "loot_predicate", "loot_modifier", "dialog", "resource",
               "resource_key", "resource_or_tag", "resource_or_tag_key", "entity_summon", "mob_effect", "dimension"):
        if tok.startswith("{"):
            n = parse(tok, cx.mode)[0]
            if p in ("loot_predicate", "loot_modifier"):  # written inside the command
                so = Soft(cx)
                walk(so, n, "term" if p == "loot_predicate" else "modifier")
                if so.found:
                    raise so.found[0]
        elif not ID.match(tok.removeprefix("#")):
            raise Bad(0, len(tok), bad_id(tok))


# ---------- datapack JSON files ----------
def line_col(text, pos):
    ln = text.count("\n", 0, pos)
    return ln, pos - (text.rfind("\n", 0, pos) + 1)


def check_file(eng, kind_, text, fmt=None):
    """Problems of a (valid) JSON file of the datapack: [(line0, col0, col1, level, message)]"""
    cx = Ctx(eng, fmt)
    rule = FILES.get(kind_)
    if not rule:
        return []
    try:
        root = parse(text, "json")[0]
    except (Bad, RecursionError):
        return []  # datapacks.json_error already explains syntax problems
    soft = Soft(cx)
    soft.run(rule, root)
    out = []
    for e in soft.found + cx.notes:
        ln, c0 = line_col(text, e.a)
        eol = text.find("\n", e.a)
        end = min(e.b, eol if eol >= 0 else len(text))
        out.append((ln, c0, c0 + max(1, end - e.a), e.level, e.msg))
    return sorted(set(out))


class Soft:
    """Runs rules one by one so that a file shows all of its problems, not only the first."""

    def __init__(self, cx):
        self.cx, self.found = cx, []

    def run(self, fn, *args):
        try:
            return fn(self, *args)
        except Bad as e:
            self.found.append(e)

    def try_(self, fn, *args):
        try:
            return fn(*args)
        except Bad as e:
            self.found.append(e)


def f_recipe(so, n):
    cx = so.cx
    need_map(n, _tr("The recipe"))
    t = n.get("type")
    if t is None:
        raise Bad(n.a, n.a + 1, _tr("The recipe needs “{}”").format("type"))
    so.try_(cx.known, "recipe_serializer", t.v, t.a, t.b, _tr("recipe type"))
    name = short(full(str(t.v)))
    need = {"crafting_shaped": ("pattern", "key", "result"), "crafting_shapeless": ("ingredients", "result"),
            "smelting": ("ingredient", "result"), "blasting": ("ingredient", "result"), "smoking": ("ingredient", "result"),
            "campfire_cooking": ("ingredient", "result"), "stonecutting": ("ingredient", "result"),
            "crafting_transmute": ("input", "material", "result")}.get(name, ())
    for k in need:
        if n.get(k) is None:
            so.found.append(Bad(t.a, t.b, _tr("“{}” needs “{}”").format(name, k)))
    for k in ("ingredient", "base", "addition", "template", "input", "material"):
        if name in ("smelting", "blasting", "smoking", "campfire_cooking", "stonecutting", "smithing_transform", "smithing_trim",
                    "crafting_transmute") and n.get(k) is not None:
            so.run(ingredient, n.get(k))
    if name == "crafting_shapeless" and n.get("ingredients") is not None:
        ing = n.get("ingredients")
        if ing.k != "list" or not 1 <= len(ing.v) <= 9:
            so.found.append(Bad(ing.a, ing.a + 1, _tr("A shapeless recipe takes a list of 1 to 9 ingredients")))
        for x in ing.items:
            so.run(ingredient, x)
    if name == "crafting_shaped":
        so.run(shaped, n)
    r = n.get("result")
    if r is not None and name in need_result():
        so.run(result, r)


def need_result():
    return ("crafting_shaped", "crafting_shapeless", "smelting", "blasting", "smoking", "campfire_cooking", "stonecutting",
            "smithing_transform", "crafting_transmute")


def ingredient(so, n):
    cx = so.cx
    if n.k == "list":
        for x in n.v:
            so.run(ingredient, x)
        return
    if cx.fmt >= 57:
        if n.k != "str":
            raise Bad(n.a, n.b, _tr("Since 1.21.2 an ingredient is just \"minecraft:stone\" or \"#minecraft:logs\""))
        return tagged(cx, "item", n)
    if n.k != "obj" or (n.get("item") is None and n.get("tag") is None):
        raise Bad(n.a, n.b, _tr("Before 1.21.2 an ingredient is {\"item\":\"…\"} or {\"tag\":\"…\"}"))
    i = n.get("item")
    if i is not None and i.k == "str":
        cx.known("item", i.v, i.a, i.b)
    t = n.get("tag")
    if t is not None and t.k == "str":
        if t.v.startswith("#"):
            raise Bad(t.a, t.b, _tr("“tag” goes without the #"))


def tagged(cx, reg, n):
    """An id or a #tag that may be in this very datapack."""
    if n.v.startswith("#"):
        have = cx.ids("tag/" + reg)
        mine = getattr(cx.proj, "ids", {}).get("tag_" + reg.split("_")[0], []) if cx.proj else []
        f = full(n.v[1:])
        if have and f.startswith("minecraft:") and f not in have and "#" + f not in mine:
            raise Bad(n.a, n.b, _tr("Unknown {} “{}”.").format(_tr("tag"), n.v) + close_to(short(f), [short(x) for x in have]))
        return
    cx.known(reg, n.v, n.a, n.b)


def shaped(so, n):
    pat, key = n.get("pattern"), n.get("key")
    if pat is None or key is None or key.k != "obj":
        return
    rows = [r for r in pat.items if r.k == "str"]
    if not rows or len(rows) > 3 or any(len(r.v) > 3 for r in rows):
        so.found.append(Bad(pat.a, pat.a + 1, _tr("The pattern has 1 to 3 rows of up to 3 characters")))
    bad = next((r for r in rows if len(r.v) != len(rows[0].v)), None)
    if bad:
        so.found.append(Bad(bad.a, bad.b, _tr("All the rows of the pattern must have the same width (complete with spaces)")))
    used = set("".join(r.v for r in rows))
    for r in rows:
        for ch in sorted(set(r.v) - set(key.keys()) - {" "}):
            so.found.append(Bad(r.a, r.b, _tr("“{}” is in the pattern but not in “key”").format(ch)))
    for k, kn, v in key.v:
        if len(k) != 1 or k == " ":
            so.found.append(Bad(kn.a, kn.b, _tr("Each key is one character (not a space)")))
        elif k not in used:
            so.found.append(Bad(kn.a, kn.b, _tr("“{}” is in “key” but the pattern never uses it").format(k)))
        so.run(ingredient, v)


def result(so, n):
    cx = so.cx
    if n.k == "str":
        if cx.fmt >= COMPONENTS and cx.fmt < 57:
            raise Bad(n.a, n.b, _tr("The result must be {\"id\":\"…\"} in this version"))
        return cx.known("item", n.v, n.a, n.b)
    if n.k != "obj":
        return
    want, other = ("id", "item") if cx.fmt >= COMPONENTS else ("item", "id")
    i = n.get(want)
    if i is None:
        # some recipes since 26.x may leave the item out; only the old name is certainly wrong
        if n.get(other) is not None:
            raise Bad(n.a, n.b, _tr("In this version the result uses “{}”, not “{}”").format(want, other))
        return
    if i.k == "str":
        cx.known("item", i.v, i.a, i.b)
    c = n.get("count")
    if c is not None:
        try:
            number(c, 1, 99, "“count”")
        except Bad as e:  # older versions load it anyway
            cx.note(e.a, e.b, e.msg, "error" if cx.fmt >= 101 or (cx.fmt < 48 and c.k == "num" and c.v > 99) else "warn")
    comps = n.get("components")
    if comps is not None and comps.k == "obj":
        for key, kn, v in comps.v:
            so.try_(component, cx, key.removeprefix("!"), kn.a, kn.b, None if key.startswith("!") else v)


def f_advancement(so, n):
    cx = so.cx
    need_map(n, _tr("The advancement"))
    crit = n.get("criteria")
    if crit is None or crit.k != "obj" or not crit.v:
        so.found.append(Bad(n.a, n.a + 1, _tr("The advancement needs at least one entry in “criteria”")))
    for _k, kn, v in (crit.v if crit is not None and crit.k == "obj" else []):
        t = v.get("trigger")
        if t is None:
            so.found.append(Bad(kn.a, kn.b, _tr("“{}” needs “{}”").format(kn.v, "trigger")))
        elif t.k == "str":
            so.try_(cx.known, "trigger_type", t.v, t.a, t.b, _tr("trigger"))
        for part in (v.get("conditions").v if v.get("conditions") is not None and v.get("conditions").k == "obj" else []):
            if part[2].k == "list" or part[2].get("condition") is not None:  # a list of loot conditions, as entity checks are written
                walk(so, part[2], "conditions")
    names = set(crit.keys()) if crit is not None else set()
    req = n.get("requirements")
    for group in (req.items if req is not None else []):
        for x in (group.items if group.k == "list" else [group]):
            if x.k == "str" and x.v not in names:
                so.found.append(Bad(x.a, x.b, _tr("“{}” is not one of the criteria").format(x.v) + close_to(x.v, names)))
    d = n.get("display")
    if d is not None and d.k == "obj":
        for k in ("title", "description", "icon"):
            if d.get(k) is None:
                so.found.append(Bad(d.a, d.a + 1, _tr("“{}” needs “{}”").format("display", k)))
            elif k != "icon":
                so.try_(check_text, cx, d.get(k), cx.fmt < TEXT_OBJECTS)
        ic = d.get("icon")
        if ic is not None and ic.k == "obj":
            so.run(result, ic)
        fr = d.get("frame")
        if fr is not None:
            so.try_(enum, fr, ["task", "goal", "challenge"], _tr("frame"))
        if n.get("parent") is None and d.get("background") is None:
            cx.note(d.a, d.a + 1, _tr("A first advancement (without “parent”) needs “background” to appear as a tab"))
    _mine(cx, n.get("parent"), "advancement")
    rw = n.get("rewards")
    if rw is not None:
        _mine(cx, rw.get("function"), "function")
        for x in (rw.get("loot").items if rw.get("loot") is not None else []):
            _mine(cx, x, "loot_table")
        for x in (rw.get("recipes").items if rw.get("recipes") is not None else []):
            _mine(cx, x, "recipe")


def _mine(cx, n, kind_):
    """A reference to a file of this datapack that does not exist."""
    p = cx.proj
    if n is None or n.k != "str" or not getattr(p, "root", None):
        return
    i = full(n.v)
    if i.split(":")[0] in p.namespaces - {"minecraft"} and i not in p.ids.get(kind_, []):
        cx.note(n.a, n.b, _tr("“{}” does not exist in this datapack.").format(n.v) + close_to(i, p.ids.get(kind_, [])))


def f_loot(so, n):
    """Loot tables, predicates and item modifiers: the same conditions and functions appear everywhere."""
    walk(so, n, "")


def walk(so, n, key):
    cx = so.cx
    if n.k == "list":
        for x in n.v:
            walk(so, x, key)
        return
    if n.k != "obj":
        return
    typed = cx.fmt >= 121
    for field_, reg, label in (("condition", "loot_condition_type", _tr("condition")), ("function", "loot_function_type", _tr("loot function"))):
        v = n.get(field_)
        if v is not None and v.k == "str" and not typed:
            so.try_(cx.known, reg, v.v, v.a, v.b, label)
    t = n.get("type")
    if key in ("entries", "children") and t is not None and t.k == "str":
        so.try_(cx.known, "loot_pool_entry_type", t.v, t.a, t.b, _tr("entry type"))
        name = n.get("name")
        if short(full(t.v)) == "item" and name is not None and name.k == "str":
            so.try_(cx.known, "item", name.v, name.a, name.b)
    if typed and key in ("condition", "conditions", "term", "terms", "modifier", "modifiers", "functions"):
        what = "condition" if key[:4] in ("cond", "term") else "modifier"
        for old in ("condition", "function"):
            v = n.get(old)
            if v is not None and v.k == "str" and t is None:
                so.found.append(Bad(v.a, v.b, _tr("Since 26.3 this is “type”, not “{}”").format(old)))
        if t is not None and t.k == "str":
            reg = "loot_condition_type" if what == "condition" else "loot_function_type"
            so.try_(cx.known, reg, t.v, t.a, t.b, _tr("condition") if what == "condition" else _tr("loot function"))
    fn = (t if typed else n.get("function"))
    if fn is not None and fn.k == "str" and key in ("functions", "modifier", "modifiers", ""):
        f = short(full(fn.v))
        if f == "set_name" and n.get("name") is not None:
            so.try_(check_text, cx, n.get("name"), cx.fmt < TEXT_OBJECTS)
        if f == "set_lore" and n.get("lore") is not None:
            for x in n.get("lore").items:
                so.try_(check_text, cx, x, cx.fmt < TEXT_OBJECTS)
        if f == "set_components" and n.get("components") is not None and n.get("components").k == "obj":
            for k, kn, v in n.get("components").v:
                so.try_(component, cx, k.removeprefix("!"), kn.a, kn.b, None if k.startswith("!") else v)
    cond = n.get("type") if typed else n.get("condition")
    pred = n.get("predicate")
    if cx.fmt >= 107 and cond is not None and cond.k == "str" and short(full(cond.v)) == "entity_properties" and pred is not None:
        for k, kn, _v in (pred.v if pred.k == "obj" else []):  # since 26.2 each part is an id: minecraft:entity_type, minecraft:flags…
            if k == "type":
                so.found.append(Bad(kn.a, kn.b, _tr("Since 26.2 this is “{}”, not “{}”").format("minecraft:entity_type", "type")))
            else:
                so.try_(cx.known, "entity_sub_predicate_type", k, kn.a, kn.b, _tr("entity condition"))
    for k, _kn, v in n.v:
        if k not in ("components", "predicate", "predicates"):
            walk(so, v, k)


def f_tag(reg, mine):
    def run(so, n):
        cx = so.cx
        need_map(n, _tr("The tag"))
        vals = n.get("values")
        if vals is None or vals.k != "list":
            raise Bad(n.a, n.a + 1, _tr("A tag needs a “values” list"))
        for x in vals.v:
            if x.k == "obj":
                if x.get("id") is None:
                    so.found.append(Bad(x.a, x.b, _tr("“{}” is missing").format("id")))
                continue  # {"id":…, "required":false}: allowed to be missing
            if x.k != "str":
                so.found.append(Bad(x.a, x.b, _tr("Tag values are ids in quotes")))
            elif reg:
                so.try_(tagged, cx, reg, x)
            elif not x.v.startswith("#"):
                _mine(cx, x, mine)
            elif not ID.match(x.v[1:]):
                so.found.append(Bad(x.a, x.b, bad_id(x.v)))
    return run


FILES = {"recipe": f_recipe, "advancement": f_advancement, "loot_table": f_loot, "predicate": f_loot, "item_modifier": f_loot,
         "tag_function": f_tag("", "function"), "tag_item": f_tag("item", ""), "tag_block": f_tag("block", "")}


def check_macro(body):
    """A line that starts with $: -> None when fine. Raises Bad (columns relative to the text after the $)."""
    found = False
    i = body.find("$(")
    while i >= 0:
        e = body.find(")", i)
        if e < 0:
            raise Bad(i, len(body), _tr("This $( is never closed: missing “)”"))
        name = body[i + 2:e]
        if not re.fullmatch(r"[A-Za-z0-9_]*", name):
            raise Bad(i, e + 1, _tr("“{}” is not a valid macro name (only letters, numbers and _)").format(name))
        found, i = True, body.find("$(", e)
    if not found:
        raise Bad(0, len(body), _tr("A line that starts with $ needs at least one $(name): remove the $ or add one"))

