"""SNBT <-> Python, keeping the number types (no Qt). Objects are dicts, lists are lists; typed numbers are Num and arrays are Arr."""
import json
import re

from . import valuecheck as V


class Num(float):
    """A number with its suffix: b s i l f d ("i" and "d" are written without one)."""

    def __new__(cls, v, t="i"):
        o = super().__new__(cls, v)
        o.t = t
        return o


class Arr(list):
    """[I; …] and its sisters. t: B I L"""

    def __init__(self, t, v=()):
        super().__init__(v)
        self.t = t


def from_node(n):
    if n.k == "obj":
        return {k: from_node(v) for k, _kn, v in n.v}
    if n.k == "list":
        return [from_node(x) for x in n.v]
    if n.k == "arr":
        return Arr("I", [from_node(x) for x in n.v])
    if n.k == "num":
        return Num(n.v, n.q if isinstance(n.q, str) else ("i" if float(n.v).is_integer() else "d"))
    if n.k == "null":
        return None
    return n.v


def loads(text, new=False):
    """new: the rules since 1.21.5. Raises valuecheck.Bad."""
    v = from_node(V.parse(text, "new" if new else "old")[0])
    return _arrays(text, v)


def _arrays(text, v):
    """The parser does not keep the letter of the arrays; only B and L are rare enough to look for."""
    if isinstance(v, Arr):
        m = re.match(r"\s*\[\s*([BIL])\s*;", text)
        v.t = m.group(1) if m else "I"
    return v


BARE = re.compile(r"[A-Za-z0-9_]+$|[A-Za-z_][A-Za-z0-9_.+\-]*$")


def number(v):
    if isinstance(v, Num):
        body = str(int(v)) if v.t in "bsil" else (repr(float(v)) if v.t == "d" else f"{float(v):g}")
        return body + (v.t if v.t in "bslf" else "")
    return repr(v)


def quote(s):
    if '"' in s and "'" not in s:
        return "'" + s.replace("\\", "\\\\") + "'"
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def dumps(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return number(v)
    if isinstance(v, Arr):
        suf = {"B": "b", "L": "l", "I": ""}[v.t]
        return f"[{v.t};" + ",".join(str(int(x)) + suf for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join(f"{k if BARE.match(k) else json.dumps(k, ensure_ascii=False)}:{dumps(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(dumps(x) for x in v) + "]"
    if v is None:
        return "{}"
    return quote(str(v))


def to_json(v):
    """Plain JSON values: the types of the numbers are lost, which is what datapack files want."""
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, dict):
        return {k: to_json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_json(x) for x in v]
    return int(v) if float(v).is_integer() and getattr(v, "t", "i") in "bsil" else float(v)


def item_parts(s, new=False):
    """item[a=…,b=…] -> (id, {component: value}, removed components). Raises valuecheck.Bad."""
    m = re.match(r"[^\[{]*", s)
    out, gone, i = {}, [], m.end()
    if i >= len(s) or s[i] != "[":
        return m.group(0), out, gone
    i = V.skip(s, i + 1)
    while i < len(s) and s[i] != "]":
        if s[i] == "!":
            k = re.compile(r"[^\s,\]]+").match(s, i + 1)
            gone.append(k.group(0))
            i = V.skip(s, k.end())
        else:
            k = re.compile(r"[^\s=]+").match(s, i)
            i = V.skip(s, k.end())
            if s[i:i + 1] != "=":
                raise V.Bad(i, i + 1, "=")
            node, e = V.parse(s, "new" if new else "old", i + 1, whole=False)
            out[k.group(0)] = _arrays(s[i + 1:e], from_node(node))
            i = V.skip(s, e)
        if s[i:i + 1] == ",":
            i = V.skip(s, i + 1)
    return m.group(0), out, gone


def item_text(base, comps, gone=()):
    body = [f"{k.removeprefix('minecraft:')}={dumps(v)}" for k, v in comps.items()] + [f"!{g}" for g in gone]
    return base + (f"[{','.join(body)}]" if body else "")
