"""Paper fixes things that many machines of the game depend on. This gives them back: "like vanilla" (no Qt).

The two files of Paper are changed line by line, so the comments and everything else in them stay. Only lines that exist are changed:
Paper writes them the first time the server opens, and the names are the ones of Paper 26.4."""
import json
import re
import shutil
import time
from pathlib import Path

from .i18n import _tr

NO_LIMIT = "2147483647"
GLOBAL = {f"unsupported-settings.{k}": "true" for k in ("allow-headless-pistons", "allow-permanent-block-break-exploits", "allow-piston-duplication", "allow-unsafe-end-portal-teleportation",
                                                        "skip-tripwire-hook-placement-validation")}
WORLD = {**{f"entities.activation-range.{k}": "0" for k in ("animals", "flying-monsters", "misc", "monsters", "raiders", "villagers", "water")}, "entities.activation-range.tick-inactive-villagers": "true",
         "entities.spawning.filter-bad-tile-entity-nbt-from-falling-blocks": "false", "collisions.max-entity-collisions": NO_LIMIT, "fixes.max-tnt-per-tick": NO_LIMIT,
         "fixes.disable-unloaded-chunk-enderpearl-exploit": "false", "fixes.fix-items-merging-through-walls": "false", "hopper.cooldown-when-full": "false", "hopper.ignore-occluding-blocks": "false",
         "misc.redstone-implementation": "VANILLA", "misc.update-pathfinding-on-block-update": "true", "environment.optimize-explosions": "false",
         "unsupported-settings.fix-invulnerable-end-crystal-exploit": "false"}
FILES = {"config/paper-global.yml": GLOBAL, "config/paper-world-defaults.yml": WORLD}
NOTE = "igorsbox-paper.json"
LINE = re.compile(r"( *)([\w.\-]+):(\s*)([^#]*?)(\s*(?:#.*)?)$")


def walk(lines):
    """(number of the line, path with dots, the match) of every key with a value."""
    stack = []
    for n, line in enumerate(lines):
        m = LINE.match(line)
        if not m or line.lstrip().startswith(("#", "-")):
            continue
        depth = len(m.group(1))
        while stack and stack[-1][0] >= depth:
            stack.pop()
        stack.append((depth, m.group(2)))
        if m.group(4):
            yield n, ".".join(k for _d, k in stack), m


def read(path, keys):
    lines = path.read_text(encoding="utf-8").splitlines()
    return {k: m.group(4) for _n, k, m in walk(lines) if k in keys}


def write(path, values):
    raw = path.read_bytes().decode("utf-8")
    lines = raw.splitlines()
    for n, k, m in list(walk(lines)):
        if k in values:
            lines[n] = f"{m.group(1)}{m.group(2)}:{m.group(3) or ' '}{values[k]}{m.group(5)}"
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(("\r\n" if "\r\n" in raw else "\n").join([*lines, ""]).encode("utf-8"))
    tmp.replace(path)


def ready(folder):
    return all((Path(folder) / f).is_file() for f in FILES)


def is_on(folder):
    return (Path(folder) / NOTE).is_file()


def turn_on(folder):
    """With the server closed. -> how many settings changed"""
    folder = Path(folder)
    if not ready(folder):
        raise RuntimeError(_tr("Open the server once first: Paper writes its settings on the first start."))
    old = {f: read(folder / f, keys) for f, keys in FILES.items()}
    keep = folder / "config" / time.strftime("igorsbox-copy-%Y%m%d-%H%M%S")
    keep.mkdir()
    for f in FILES:
        shutil.copy2(folder / f, keep)
    if not is_on(folder):
        (folder / NOTE).write_text(json.dumps(old, indent=1))
    n = 0
    for f, keys in FILES.items():
        new = {k: v for k, v in keys.items() if k in old[f] and old[f][k] != v}
        n += len(new)
        if new:
            write(folder / f, new)
    return n


def turn_off(folder):
    """Puts back what was there before turn_on. A line the person changed later stays as it is."""
    folder, n = Path(folder), 0
    try:
        old = json.loads((folder / NOTE).read_text())
    except (OSError, ValueError):
        return 0
    for f, keys in FILES.items():
        if (folder / f).is_file():
            now = read(folder / f, keys)
            back = {k: v for k, v in old.get(f, {}).items() if k in keys and now.get(k) == keys[k] and v != keys[k]}
            n += len(back)
            if back:
                write(folder / f, back)
    (folder / NOTE).unlink(missing_ok=True)
    return n
