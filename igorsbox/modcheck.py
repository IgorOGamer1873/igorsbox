"""Do the mods of a folder work together? Reads what each jar says about itself (no Qt, no internet).

Only what is certain becomes a problem: a rule or a version that is not understood says nothing."""
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import paths

try:
    import tomllib
except ImportError:
    tomllib = None

FABRIC = ("fabric", "quilt", "legacy-fabric")
BUILTIN = {"minecraft", "java", "fabricloader", "fabric-loader", "quilt_loader", "forge", "neoforge", "mixinextras", "fabric_loader"}
ALIAS = {"fabric": "fabric-api", "quilted_fabric_api": "fabric-api", "qsl": "fabric-api"}
SHOWN = 40


@dataclass
class Info:
    path: Path
    id: str = ""
    name: str = ""
    version: str = ""
    loader: str = ""  # fabric | quilt | forge | neoforge | "" when the jar says nothing
    side: str = "*"  # client | server | *
    gives: dict = field(default_factory=dict)  # {id: version}, with the mods that come inside
    needs: list = field(default_factory=list)  # [[id, [rules]]]
    breaks: list = field(default_factory=list)
    inner: list = field(default_factory=list)  # what the mods that come inside, and that it can't live without, ask of the loader
    broken: bool = False

    @property
    def on(self):
        return not self.path.name.endswith(".disabled")


@dataclass
class Problem:
    kind: str  # broken | twice | missing | off | old | game | loader | breaks
    info: Info
    text: str
    dep: str = ""
    other: Info = None
    stops: bool = True  # the game does not open with it


# ---------- versions ----------
def parts(v):
    """(numbers, text after the "-" or None) or None when it is not a version like 1.2.3"""
    m = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)(-[0-9A-Za-z.\-_]*)?(?:\+.*)?", (v or "").strip())
    return ([int(x) for x in m.group(1).split(".")], m.group(2)[1:] if m.group(2) else None) if m else None


def _pre(a, b):
    for x, y in zip(a.split("."), b.split(".")):
        if x != y:
            if x.isdigit() and y.isdigit():
                return -1 if int(x) < int(y) else 1
            if x.isdigit() != y.isdigit():
                return -1 if x.isdigit() or not x else 1
            return -1 if x < y else 1
    return (a.count(".") > b.count(".")) - (a.count(".") < b.count("."))


def compare(a, b):
    """-1, 0, 1 or None"""
    a, b = parts(a), parts(b)
    if not a or not b:
        return None
    n = max(len(a[0]), len(b[0]))
    x, y = a[0] + [0] * (n - len(a[0])), b[0] + [0] * (n - len(b[0]))
    if x != y:
        return -1 if x < y else 1
    if a[1] is None or b[1] is None:
        return 0 if a[1] == b[1] else 1 if a[1] is None else -1
    return _pre(a[1], b[1])


def _one(rule, have):
    if rule in ("*", ""):
        return True
    m = re.match(r"(>=|<=|>|<|=|~|\^)?\s*(.+)$", rule)
    op, want = m.group(1) or "", m.group(2)
    w = re.fullmatch(r"(\d+(?:\.\d+)*)\.[xX*](?:\.[xX*])*", want)
    if w:
        if op not in ("", "=") or not parts(have):
            return None
        n = [int(x) for x in w.group(1).split(".")]
        return (parts(have)[0] + [0] * len(n))[:len(n)] == n
    c = compare(have, want)
    if c is None:
        return None
    if op in ("", "="):
        return c == 0
    if op in ("~", "^"):
        n = 2 if op == "~" else 1
        h, p = parts(have)[0] + [0, 0], parts(want)[0] + [0, 0]
        return c >= 0 and h[:n] == p[:n]
    return {">=": c >= 0, "<=": c <= 0, ">": c > 0, "<": c < 0}[op]


def fits(rules, have):
    """rules: a list where one is enough (the way of Fabric). True, False or None when nobody can tell."""
    sure = True
    for r in rules or ["*"]:
        got = [_one(x, have) for x in re.sub(r"(>=|<=|>|<|=|~|\^)\s+", r"\1", str(r)).split()] or [True]
        if all(g is True for g in got):
            return True
        if not any(g is False for g in got):
            sure = False
    return False if sure else None


def in_range(text, have):
    """The ranges of Forge and NeoForge: [1.2,2.0) and friends."""
    text = (text or "").strip()
    if not text or text == "*" or not parts(have):
        return True if not text or text == "*" else None
    if text[0] not in "[(":
        return None  # only a suggestion
    sure = True
    for m in re.finditer(r"([\[(])([^\[\]()]*)([\])])", text):
        lo, comma, hi = m.group(2).partition(",")
        a, b = compare(have, lo) if lo.strip() else 1, compare(have, hi) if hi.strip() else -1
        if not comma:
            a = b = compare(have, lo)
            if a == 0:
                return True
            sure &= a is not None
            continue
        if a is None or b is None:
            sure = False
        elif (a > 0 or a == 0 and m.group(1) == "[") and (b < 0 or b == 0 and m.group(3) == "]"):
            return True
    return False if sure else None


# ---------- what a jar says ----------
def _rules(v):
    if isinstance(v, dict):  # Quilt
        v = v.get("any") or v.get("all") or []
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]


def _json(z, name):
    try:
        d = json.loads(z.read(name).decode("utf-8-sig"), strict=False)
        return d if isinstance(d, dict) else {}
    except (ValueError, OSError, KeyError, zipfile.BadZipFile):
        return {}


def _quilt_list(v):
    out = []
    for d in v if isinstance(v, list) else []:
        if isinstance(d, str):
            out.append([d.split(":")[-1], ["*"]])
        elif isinstance(d, dict) and isinstance(d.get("id"), str) and not d.get("optional"):
            out.append([d["id"].split(":")[-1], _rules(d.get("versions", "*"))])
    return out


def _fill(z, info, family="fabric", depth=0):
    """family: some jars work on Fabric and on Forge at the same time, and only one half of them counts."""
    names = set(z.namelist())
    inside = []
    tomls = [f for f in (("META-INF/neoforge.mods.toml", "META-INF/mods.toml") if family != "forge" else ("META-INF/mods.toml", "META-INF/neoforge.mods.toml")) if f in names]
    other = family in ("forge", "neoforge") and tomls
    if "fabric.mod.json" in names and not other:
        d = _json(z, "fabric.mod.json")
        info.loader, info.id, info.version = "fabric", str(d.get("id") or ""), str(d.get("version") or "")
        info.name, info.side = str(d.get("name") or info.id), d.get("environment") if d.get("environment") in ("client", "server") else "*"
        info.needs = [[k, _rules(v)] for k, v in (d.get("depends") or {}).items()] if isinstance(d.get("depends"), dict) else []
        info.breaks = [[k, _rules(v)] for k, v in (d.get("breaks") or {}).items()] if isinstance(d.get("breaks"), dict) else []
        info.gives = {i: info.version for i in [info.id, *[x for x in d.get("provides") or [] if isinstance(x, str)]] if i}
        inside = [j.get("file") for j in d.get("jars") or [] if isinstance(j, dict)]
    elif "quilt.mod.json" in names and not other:
        q = _json(z, "quilt.mod.json").get("quilt_loader") or {}
        info.loader, info.id, info.version = "quilt", str(q.get("id") or ""), str(q.get("version") or "")
        info.name = str((q.get("metadata") or {}).get("name") or info.id)
        info.needs, info.breaks = _quilt_list(q.get("depends")), _quilt_list(q.get("breaks"))
        info.gives = {i: info.version for i in [info.id, *[x if isinstance(x, str) else x.get("id", "") for x in q.get("provides") or []]] if i}
        inside = [j for j in q.get("jars") or [] if isinstance(j, str)]
    else:
        fn = tomls[0] if tomls else None
        if fn and tomllib:
            try:
                d = tomllib.loads(z.read(fn).decode("utf-8-sig"))
            except ValueError:
                d = {}
            mods = [m for m in d.get("mods") or [] if isinstance(m, dict) and m.get("modId")]
            info.loader = "neoforge" if "neoforge" in fn else "forge"
            for m in mods:
                v = str(m.get("version") or "")
                info.gives[m["modId"]] = "" if "${" in v else v
            if mods:
                info.id, info.name, info.version = mods[0]["modId"], str(mods[0].get("displayName") or mods[0]["modId"]), info.gives[mods[0]["modId"]]
            deps = d.get("dependencies") if isinstance(d.get("dependencies"), dict) else {}
            for m in mods:
                for x in deps.get(m["modId"]) or []:
                    kind = str(x.get("type") or ("required" if x.get("mandatory", True) else "optional")).lower()
                    if x.get("modId") and str(x.get("side", "BOTH")).upper() != "SERVER" and kind in ("required", "incompatible"):
                        (info.needs if kind == "required" else info.breaks).append([x["modId"], [str(x.get("versionRange") or "*")]])
        inside = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
    for n in inside if depth < 3 else []:
        try:
            with zipfile.ZipFile(io.BytesIO(z.read(n))) as sub:
                child = Info(info.path)
                _fill(sub, child, family, depth + 1)
            for k, v in child.gives.items():
                info.gives.setdefault(k, v)
            info.loader = info.loader or child.loader
            if child.id and any(d == child.id for d, _r in info.needs):
                info.inner += [n for n in [*child.needs, *child.inner] if n[0] == "fabricloader" and n not in info.inner]
        except (KeyError, TypeError, OSError, zipfile.BadZipFile):
            continue


def family_of(loader):
    return loader if loader in ("forge", "neoforge") else "fabric"


def read(path, loader="fabric"):
    info = Info(Path(path))
    try:
        with zipfile.ZipFile(path) as z:
            _fill(z, info, family_of(loader))
            info.id = info.id or next(iter(info.gives), "")
    except (OSError, zipfile.BadZipFile, RuntimeError):
        info.broken = True
    info.name = info.name or info.path.name.removesuffix(".disabled").removesuffix(".jar")
    return info


_FIELDS = ("id", "name", "version", "loader", "side", "gives", "needs", "breaks", "inner", "broken")


def scan(folder, loader="fabric"):
    """The Info of every jar, the turned off ones too. What was read is kept by size and date."""
    folder, store = Path(folder), paths.CACHE / "mod-infos.json"
    try:
        old = json.loads(store.read_text())
        old = old["mods"] if old.get("v") == 4 else {}
    except (OSError, ValueError, KeyError, AttributeError):
        old = {}
    out, new = [], {}
    for f in sorted(folder.iterdir(), key=lambda p: p.name.lower()) if folder.is_dir() else []:
        if not f.is_file() or not f.name.lower().removesuffix(".disabled").endswith(".jar"):
            continue
        st = f.stat()
        key = f"{f.name.removesuffix('.disabled')}|{st.st_size}|{st.st_mtime_ns}|{family_of(loader)}"
        d = old.get(key)
        info = Info(f, **{k: d[k] for k in _FIELDS}) if d else read(f, loader)
        if not d:
            new[key] = {k: getattr(info, k) for k in _FIELDS}
        out.append(info)
    if new:
        try:
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_text(json.dumps({"v": 4, "mods": dict(list({**old, **new}.items())[-3000:])}))
        except OSError:
            pass
    return out


# ---------- problems ----------
def given(infos):
    out = {}
    for i in infos:
        for k, v in i.gives.items():
            out.setdefault(k, (i, v))
    return out


def canon(dep):
    return ALIAS.get(dep, dep)


def _loads(info, loader, mc):
    from .sources import mod_loaders
    return not info.loader or info.loader in mod_loaders("fabric" if loader == "legacy-fabric" else loader, mc)


def problems(infos, mc, loader, loader_version="", side="client"):
    on = [i for i in infos if i.on]
    out = [Problem("broken", i, _tr("“{}” is damaged and can't be read.").format(i.path.name)) for i in on if i.broken]
    on = [i for i in on if not i.broken]
    for i in on:
        if not _loads(i, loader, mc):
            out.append(Problem("loader", i, _tr("“{}” is for {}, and this one uses {}.").format(i.name, i.loader.capitalize(), loader.capitalize()), stops=loader not in FABRIC))
    on = [i for i in on if _loads(i, loader, mc) and i.side in ("*", side)]
    seen = {}
    for i in on:
        if i.id in seen:
            a, b = seen[i.id], i
            worse = a if (compare(a.version, b.version) or 0) < 0 else b
            out.append(Problem("twice", worse, _tr("“{}” is there twice: {} and {}.").format(i.name, a.path.name, b.path.name), other=b if worse is a else a))
        elif i.id:
            seen[i.id] = i
    have, off = given(on), given([i for i in infos if not i.on and not i.broken])
    test = in_range if loader in ("forge", "neoforge") else None
    ok = (lambda rules, v: test(rules[0], v)) if test else fits
    for i in on:
        for dep, rules in [*i.needs, *(i.inner if loader == "quilt" else [])]:  # Quilt stands for an older Fabric Loader
            want = " / ".join(rules)
            if dep == "minecraft":
                rule = [re.sub(r"\)\s*$", "]", rules[0])] if test else rules  # the official template of NeoForge says [1.21,1.21.1) for 1.21.1
                if ok(rule, mc) is False:
                    out.append(Problem("game", i, _tr("“{}” is for another version of Minecraft ({}).").format(i.name, want), dep=dep))
                continue
            if dep in BUILTIN:
                if loader_version and dep in ("fabricloader", "neoforge") and ok(rules, loader_version) is False:
                    out.append(Problem("old", i, _tr("“{}” needs {} {}, and this one has {}.").format(i.name, _tr("the mod loader"), want, loader_version), dep=dep))
                continue
            c = canon(dep)
            got = have.get(dep) or have.get(c)
            if not got and dep.startswith("fabric-") and "fabric-api" in have:
                continue
            if not got:
                o = off.get(dep) or off.get(c)
                if o:
                    out.append(Problem("off", i, _tr("“{}” needs “{}”, which is turned off.").format(i.name, o[0].name), dep=dep, other=o[0]))
                else:
                    out.append(Problem("missing", i, _tr("“{}” needs “{}”, which is not installed.").format(i.name, c), dep=c))
            elif dep in have and got[1] and ok(rules, got[1]) is False:
                out.append(Problem("old", i, _tr("“{}” needs {} {}, and this one has {}.").format(i.name, got[0].name if got[0].id == dep else dep, want, got[1]), dep=dep, other=got[0]))
        for dep, rules in i.breaks:
            got = have.get(dep)
            if got and got[0] is not i and (ok(rules, got[1]) if got[1] else rules == ["*"]) is True:
                out.append(Problem("breaks", i, _tr("“{}” does not work together with “{}” {}.").format(i.name, got[0].name if got[0].id == dep else dep, got[1]), dep=dep, other=got[0]))
            elif dep == "minecraft" and ok(rules, mc) is True:
                out.append(Problem("game", i, _tr("“{}” is for another version of Minecraft ({}).").format(i.name, " / ".join(rules)), dep=dep))
    return out


def users_of(infos, ids):
    """Mods that are on and need one of these ids."""
    ids = set(ids) | ({"fabric"} if "fabric-api" in ids else set())
    api = "fabric-api" in ids
    return [i for i in infos if i.on and any(d in ids or canon(d) in ids or api and d.startswith("fabric-") for d, _r in i.needs)]
