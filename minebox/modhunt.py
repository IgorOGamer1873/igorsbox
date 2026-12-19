"""Finds the mod that causes a problem by testing halves, always together with the mods each one requires (no Qt).

The mods are put in an order where each comes after what it requires, so "the first N mods" is always a working set. The smallest N that shows the problem
ends at a guilty mod. When that mod alone (with its requirements) is fine, it fights with another one: the search goes on until the group is complete.
State is kept in <instance>/mod-hunt.json, so the original mods can always be put back, even if the computer dies halfway."""
import io
import json
import re
import zipfile
from pathlib import Path

from . import modfiles, modprofiles

try:
    import tomllib
except ImportError:
    tomllib = None

PLATFORM = {"minecraft", "java", "fabricloader", "fabric-loader", "quilt_loader", "quilt_base", "forge", "neoforge", "fml", "mcp", "mixinextras"}


def _ids(v):
    """Ids in a Fabric (dict) or Quilt (list of text/objects) dependency list; optional ones are left out."""
    if isinstance(v, dict):
        return set(v)
    return {x if isinstance(x, str) else x.get("id", "") for x in v or [] if isinstance(x, str) or (isinstance(x, dict) and not x.get("optional"))}


def read_ids(source, depth=0):
    """(ids this jar provides, ids it requires), looking into the jars it carries."""
    have, need, inner = set(), set(), []
    try:
        with zipfile.ZipFile(source) as z:
            names = set(z.namelist())
            if "fabric.mod.json" in names:
                d = modfiles._read_json(z, "fabric.mod.json") or {}
                have |= {d.get("id", "")} | _ids(d.get("provides"))
                need |= _ids(d.get("depends"))
                inner = [j.get("file") for j in d.get("jars") or [] if isinstance(j, dict)]
            elif "quilt.mod.json" in names:
                d = (modfiles._read_json(z, "quilt.mod.json") or {}).get("quilt_loader", {})
                have |= {d.get("id", "")} | _ids(d.get("provides"))
                need |= _ids(d.get("depends"))
                inner = [j for j in d.get("jars") or [] if isinstance(j, str)]
            for fn in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if fn in names and tomllib:
                    try:
                        d = tomllib.loads(z.read(fn).decode("utf-8-sig"))
                    except (ValueError, UnicodeDecodeError):
                        continue
                    have |= {m.get("modId", "") for m in d.get("mods") or [] if isinstance(m, dict)}
                    deps = d.get("dependencies")
                    for li in deps.values() if isinstance(deps, dict) else []:
                        for x in li if isinstance(li, list) else []:
                            if x.get("mandatory", str(x.get("type", "required")).lower() == "required"):
                                need.add(x.get("modId", ""))
            if "mcmod.info" in names and not have:
                d = modfiles._read_json(z, "mcmod.info")
                d = d.get("modList", []) if isinstance(d, dict) else d
                for m in d if isinstance(d, list) else []:
                    if isinstance(m, dict):
                        have.add(m.get("modid", ""))
                        need |= {re.split(r"[@:]", str(x))[-1 if ":" in str(x) else 0].split("@")[0] for x in m.get("requiredMods") or []}
            if "META-INF/jarjar/metadata.json" in names:
                inner += [j.get("path") for j in (modfiles._read_json(z, "META-INF/jarjar/metadata.json") or {}).get("jars") or [] if isinstance(j, dict)]
            for n in inner if depth < 3 else []:
                if n in names:
                    h, nd = read_ids(io.BytesIO(z.read(n)), depth + 1)
                    have |= h
                    need |= nd
    except (zipfile.BadZipFile, OSError, AttributeError, KeyError, RuntimeError):
        pass
    have = {str(x).lower() for x in have if x}
    return have, {str(x).lower() for x in need if x} - have - PLATFORM


def requirements(files):
    """{base file name: {base file names it requires}} among these files."""
    info = {modprofiles.base(f.filename): read_ids(f.path) for f in files}
    owner = {}
    for name, (have, _n) in info.items():
        for i in have:
            owner.setdefault(i, name)
    return {name: {owner[i] for i in need if owner.get(i, name) != name} for name, (_h, need) in info.items()}


def closure(names, req):
    out, todo = set(), list(names)
    while todo:
        n = todo.pop()
        if n not in out:
            out.add(n)
            todo += req.get(n, ())
    return out


def order(names, req):
    """Requirements first. A circle of mods that require each other just stays together in the result of closure()."""
    out, seen = [], set()
    for n in sorted(names, key=str.lower):
        stack = [(n, iter(sorted(req.get(n, ()))))] if n not in seen else []
        seen.add(n)
        while stack:
            top, it = stack[-1]
            nxt = next((x for x in it if x not in seen and x in names), None)
            if nxt is None:
                out.append(top)
                stack.pop()
            else:
                seen.add(nxt)
                stack.append((nxt, iter(sorted(req.get(nxt, ())))))
    return out


class Hunt:
    """answers: True = the problem happened. Everything is worked out again from the answers, so going back is just dropping the last one."""

    def __init__(self, inst, state):
        self.inst, self.state = inst, state
        self.work_out()

    # --- starting and keeping
    @staticmethod
    def file(inst):
        return inst.dir / "mod-hunt.json"

    @classmethod
    def start(cls, inst):
        files = modfiles.list_files(inst.game_dir / "mods")
        on = {modprofiles.base(f.filename): f.name for f in files if f.enabled}
        req = requirements([f for f in files if f.enabled])
        h = cls(inst, {"names": on, "req": {k: sorted(v) for k, v in req.items()}, "answers": []})
        h.keep()
        return h

    @classmethod
    def resume(cls, inst):
        try:
            d = json.loads(cls.file(inst).read_text(encoding="utf-8"))
            return cls(inst, {"names": dict(d["names"]), "req": {k: list(v) for k, v in d["req"].items()}, "answers": [bool(a) for a in d["answers"]]})
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            return None

    def keep(self):
        f = self.file(self.inst)
        tmp = f.with_name(f.name + ".part")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)

    # --- the search
    def work_out(self):
        req = {k: set(v) for k, v in self.state["req"].items()}
        names, answers = list(self.state["names"]), iter(self.state["answers"])
        self.guilty, self.tries, self.result = [], 0, None
        self.testing, self.left = set(), 0
        while True:
            fixed = closure(self.guilty, req)
            # ---- does the group found so far show the problem alone? (the empty group: is it a mod at all?)
            if self.guilty:
                a = next(answers, None)
                if a is None:
                    return self._ask(fixed, 1)
                self.tries += 1
                if a:
                    self.result = "found"
                    return
            rest = [n for n in order(names, req) if n not in fixed]
            # ---- the smallest number of the rest that shows it, on top of the group. All of them do: that is why we are here.
            lo, hi = (0 if self.guilty else -1), len(rest)
            while hi - lo > 1:
                mid = (lo + hi) // 2
                a = next(answers, None)
                if a is None:
                    return self._ask(fixed | set(rest[:mid]), hi - lo)
                self.tries += 1
                lo, hi = (lo, mid) if a else (mid, hi)
            if hi == 0 and not self.guilty:
                self.result = "not_a_mod"
                return
            if not rest or (self.guilty and hi == 0):
                self.result = "unclear"
                return
            self.guilty.append(rest[hi - 1])
            if len(self.guilty) > 6:
                self.result = "unclear"
                return
            if (hi == len(rest) and len(closure(self.guilty, req)) == len(names)):  # that is everything, and everything shows it
                self.result = "found"
                return

    def _ask(self, on, width):
        self.testing, self.left = set(on), max(1, width.bit_length())

    def answer(self, problem):
        self.state["answers"].append(bool(problem))
        self.keep()
        self.work_out()

    def back(self):
        if self.state["answers"]:
            self.state["answers"].pop()
            self.keep()
            self.work_out()

    # --- the mods folder
    def _put(self, on):
        files = [f for f in modfiles.list_files(self.inst.game_dir / "mods") if modprofiles.base(f.filename) in self.state["names"]]
        modprofiles.switch([(f, modprofiles.base(f.filename) in on) for f in files if f.enabled != (modprofiles.base(f.filename) in on)])
        return set(self.state["names"]) - {modprofiles.base(f.filename) for f in files}

    def prepare(self):
        """Turn on only the mods of the current test. Returns files that disappeared since the start."""
        return self._put(self.testing)

    def needed_by(self, name):
        """Names of the mods that stop working without this one."""
        req = {k: set(v) for k, v in self.state["req"].items()}
        return sorted(self.state["names"][n] for n in self.state["names"] if n != name and name in closure([n], req))

    def finish(self, without=()):
        """Put the original mods back (minus `without` and what requires them) and forget the search."""
        req = {k: set(v) for k, v in self.state["req"].items()}
        self._put({n for n in self.state["names"] if not closure([n], req) & set(without)})
        self.file(self.inst).unlink(missing_ok=True)
