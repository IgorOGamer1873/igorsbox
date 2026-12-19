"""Who calls whom in a datapack: functions, function tags and the JSON files that start them; what nobody uses and what is missing (no Qt)."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ID = r"[a-z0-9_.\-]+:[a-z0-9_./\-]+|[a-z0-9_./\-]+"
CALL = re.compile(rf"\bfunction\s+(#?(?:{ID}))(?![\w:./$-])")
MACRO = re.compile(r"\bfunction\s+(#?[a-z0-9_.\-:/]*(?:\$\(\w+\)[a-z0-9_.\-:/]*)+)")
FULL = re.compile(r"#?[a-z0-9_.\-]+:[a-z0-9_./\-]+")


@dataclass
class Call:
    target: str  # id, "#tag", or a pattern with * for macros
    file: str
    line: int = 0


@dataclass
class Map:
    functions: dict = field(default_factory=dict)  # id -> relative file
    tags: dict = field(default_factory=dict)  # "#id" -> relative file
    calls: dict = field(default_factory=dict)  # id or "#tag" -> [Call]
    starts: list = field(default_factory=list)  # [(label, [Call])] load, tick and JSON files that run functions
    missing: list = field(default_factory=list)  # [Call]
    unused: list = field(default_factory=list)  # [id]
    used_by: dict = field(default_factory=dict)  # id -> [Call with target = who calls]


def full(i):
    tag = i.startswith("#")
    i = i.lstrip("#")
    return ("#" if tag else "") + (i if ":" in i else "minecraft:" + i)


def lines_of(text):
    """(line number, command) with backslash lines joined and comments left out."""
    buf, at = "", 0
    for n, ln in enumerate(text.split("\n"), 1):
        s = ln.strip()
        if not buf:
            at = n
            if s.startswith("#"):
                continue
        if s.endswith("\\"):
            buf += s[:-1]
            continue
        if buf or s:
            yield at, buf + s
        buf = ""
    if buf:
        yield at, buf


def calls_in(command):
    """Targets in one command, also inside `execute`, `return run`, `schedule` and text with click events."""
    out = [full(m.group(1)) for m in CALL.finditer(command)]
    if command.startswith("$"):
        out += [re.sub(r"\$\(\w+\)", "*", m.group(1)) for m in MACRO.finditer(command)]
    return out


def _json_lines(text, value):
    i = text.find(json.dumps(value, ensure_ascii=False))
    return text.count("\n", 0, i) + 1 if i >= 0 else 0


def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def matches(target, names):
    if "*" not in target:
        return [target] if target in names else []
    rx = re.compile("".join(".*" if p == "*" else re.escape(p) for p in re.split(r"(\*)", target if ":" in target.split("*")[0] or target.startswith("*") else "*" + target)))
    return [n for n in names if rx.fullmatch(n)]


def build(root):
    root, m = Path(root), Map()
    data, texts, jsons = root / "data", {}, []
    for ns in sorted(p for p in data.iterdir() if p.is_dir()) if data.is_dir() else []:
        for sub, where, mark, ext in (("function", m.functions, "", ".mcfunction"), ("functions", m.functions, "", ".mcfunction"),
                                      ("tags/function", m.tags, "#", ".json"), ("tags/functions", m.tags, "#", ".json")):
            base = ns / sub
            for f in sorted(base.rglob("*" + ext)) if base.is_dir() else []:
                where[f"{mark}{ns.name}:{f.relative_to(base).as_posix()[:-len(ext)]}"] = f.relative_to(root).as_posix()
        jsons += [f for f in sorted(ns.rglob("*.json")) if "tags" not in f.relative_to(ns).parts[:1]]

    def read(rel):
        try:
            return (root / rel).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return ""

    for i, rel in m.functions.items():
        texts[i] = read(rel)
        m.calls[i] = [Call(t, rel, n) for n, cmd in lines_of(texts[i]) for t in calls_in(cmd)]
    optional = set()
    for i, rel in m.tags.items():
        text = read(rel)
        try:
            values = json.loads(text).get("values", [])
        except (ValueError, AttributeError):
            values = []
        m.calls[i] = []
        for v in values if isinstance(values, list) else []:
            t = v.get("id", "") if isinstance(v, dict) else v
            if isinstance(t, str) and t:
                m.calls[i].append(Call(full(t), rel, _json_lines(text, t)))
                if isinstance(v, dict) and v.get("required") is False:
                    optional.add((rel, full(t)))
    for tag in ("#minecraft:load", "#minecraft:tick"):
        if tag in m.tags:
            m.starts.append((tag, [Call(tag, m.tags[tag])]))
    for f in jsons:
        rel = f.relative_to(root).as_posix()
        text = read(rel)
        if "function" not in text and not any(i in text for i in m.functions):
            continue
        try:
            d = json.loads(text)
        except ValueError:
            continue
        found = []
        for s in _strings(d):
            hits = [s] if s in m.functions else [full(x.group(1)) for x in CALL.finditer(s)]
            found += [Call(t, rel, _json_lines(text, s)) for t in hits]
        rewards = d.get("rewards") if isinstance(d, dict) else None
        if isinstance(rewards, dict) and isinstance(rewards.get("function"), str) and FULL.fullmatch(full(rewards["function"])) and not any(c.target == full(rewards["function"]) for c in found):
            found.append(Call(full(rewards["function"]), rel, _json_lines(text, rewards["function"])))
        if found:
            m.starts.append((rel, found))

    names = {**m.functions, **m.tags}
    own = {n.split(":")[0] for n in m.functions}
    reached, todo = set(), [(label, c) for label, cs in m.starts for c in cs]
    while todo:
        _who, c = todo.pop()
        for t in matches(c.target, names):
            if t not in reached:
                reached.add(t)
                todo += [(t, x) for x in m.calls.get(t, [])]
    for who, cs in [*m.calls.items(), *m.starts]:
        for c in cs:
            hit = matches(c.target, names)
            for t in hit:
                if who != t:
                    m.used_by.setdefault(t, []).append(Call(who, c.file, c.line))
            # only names this datapack owns can be called missing; others may come from another datapack
            if not hit and "*" not in c.target and (c.file, c.target) not in optional and c.target.lstrip("#").split(":")[0] in own:
                m.missing.append(c)
    m.unused = sorted(i for i in m.functions if i not in reached)
    return m
