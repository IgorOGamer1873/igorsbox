"""Mod profiles: named lists of which mods are on, made by the person, switched with one click (no Qt).

Kept in <instance>/mod-profiles.json. A mod is remembered by file name and by its own name, so it survives updates that rename the file."""
import json
from pathlib import Path

from .i18n import _tr
from . import modfiles


def base(name):
    return name[:-9] if name.endswith(".disabled") else name


def _store(inst):
    return inst.dir / "mod-profiles.json"


def load(inst):
    """{"profiles": {name: [{"file", "name", "on"}]}, "active": name or ""}"""
    try:
        d = json.loads(_store(inst).read_text(encoding="utf-8"))
        ps = {str(k): [m for m in v if isinstance(m, dict) and m.get("file")] for k, v in d["profiles"].items() if isinstance(v, list)}
        return {"profiles": ps, "active": d.get("active") if d.get("active") in ps else ""}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {"profiles": {}, "active": ""}


def _write(inst, d):
    f = _store(inst)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def save(inst, name, files, on, old=None):
    """Create or change a profile. on: the base file names that are enabled in it. old: its previous name when renaming."""
    name = name.strip()
    if not name:
        raise ValueError(_tr("Give the profile a name."))
    d = load(inst)
    if name != old and name in d["profiles"]:
        raise ValueError(_tr("There is already a profile called “{}”.").format(name))
    mods = [{"file": base(f.filename), "name": f.name, "on": base(f.filename) in on} for f in files]
    d["profiles"] = {(name if k == old else k): (mods if k == old else v) for k, v in d["profiles"].items()}
    d["profiles"][name] = mods
    if old and d["active"] == old:
        d["active"] = name
    _write(inst, d)


def delete(inst, name):
    d = load(inst)
    d["profiles"].pop(name, None)
    if d["active"] == name:
        d["active"] = ""
    _write(inst, d)


def plan(profile, files):
    """Compare a profile with the folder: (changes [(ModFile, on)], new [names the profile never saw], gone [names that left the folder])."""
    by_file = {m["file"]: m for m in profile}
    here = {base(f.filename) for f in files}
    by_name = {}
    for m in profile:
        if m["file"] not in here:  # the file was renamed by an update
            by_name.setdefault(m.get("name"), m)
    changes, new, used = [], [], set()
    for f in files:
        m = by_file.get(base(f.filename)) or by_name.get(f.name)
        if not m:
            new.append(f.name)
            continue
        used.add(m["file"])
        if bool(m["on"]) != f.enabled:
            changes.append((f, bool(m["on"])))
    return changes, new, [m.get("name") or m["file"] for m in profile if m["file"] not in used]


def switch(changes):
    """Turn the mods on and off; everything goes back when one of them fails."""
    done = []
    try:
        for f, on in changes:
            target = Path(f.path).with_name(base(f.filename) + ("" if on else ".disabled"))
            if target != Path(f.path) and target.exists():
                raise FileExistsError(_tr("“{}” exists twice, on and off. Delete one of them first.").format(base(f.filename)))
            was = f.enabled
            modfiles.set_enabled(f, on)
            done.append((f, was))
    except OSError:
        for f, was in reversed(done):
            modfiles.set_enabled(f, was)
        raise


def use(inst, name):
    """Switch to a profile. Returns (number of mods changed, new, gone)."""
    d = load(inst)
    files = modfiles.list_files(inst.game_dir / "mods")
    changes, new, gone = plan(d["profiles"][name], files)
    switch(changes)
    d["active"] = name
    _write(inst, d)
    return len(changes), new, gone


def changed(inst, files):
    """True when the folder no longer matches the active profile."""
    d = load(inst)
    if not d["active"]:
        return False
    ch, new, gone = plan(d["profiles"][d["active"]], files)
    return bool(ch or new or gone)
