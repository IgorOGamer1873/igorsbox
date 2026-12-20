"""The video settings of the game (options.txt), changed from outside and put back later (no Qt).

Only lines that the game itself wrote are changed: each version has its own names, and one that is not there is left alone."""
import re
from pathlib import Path

from .i18n import _tr
from . import boost

# {name in the file: value}. Text values are written between quotes, like the game does since 1.19
LIGHT = {"renderDistance": "8", "simulationDistance": "6", "graphicsMode": "0", "graphicsPreset": '"custom"', "fancyGraphics": "false", "cutoutLeaves": "false", "improvedTransparency": "false",
         "improvedFog": "false", "entityShadows": "false", "entityDistanceScaling": "0.75", "particles": "1", "renderClouds": '"fast"', "cloudRange": "32", "biomeBlendRadius": "1", "weatherRadius": "5",
         "textureFiltering": "0", "maxAnisotropyBit": "0", "menuBackgroundBlurriness": "0", "mipmapLevels": "4", "enableVsync": "false", "maxFps": "260"}
MEDIUM = {**LIGHT, "renderDistance": "12", "simulationDistance": "8", "graphicsMode": "1", "fancyGraphics": "true", "cutoutLeaves": "true", "entityShadows": "true", "entityDistanceScaling": "1.0",
          "particles": "0", "renderClouds": '"fast"', "cloudRange": "64", "biomeBlendRadius": "2", "weatherRadius": "10", "improvedFog": "true"}
LEVELS = {"light": (_tr("Most FPS"), _tr("Less distance and simpler leaves, clouds and shadows. For weak PCs, or to feel everything instant."), LIGHT),
          "medium": (_tr("Balanced"), _tr("Keeps the look of the game and takes away only what costs a lot."), MEDIUM)}


def file_of(inst):
    return Path(inst.game_dir) / "options.txt"


def read(inst):
    try:
        text = file_of(inst).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return {}
    return dict(line.split(":", 1) for line in text.splitlines() if ":" in line)


def value(key, v, now):
    """The same value the way this version writes it: old ones have no quotes."""
    if key == "renderClouds" and not now.startswith('"'):
        return v.strip('"')
    if key == "entityDistanceScaling" and re.fullmatch(r"-?\d+", now):
        return now
    return v


def write(inst, changes):
    """Changes these lines and nothing else."""
    f = file_of(inst)
    raw = f.read_bytes().decode("utf-8")
    end = "\r\n" if "\r\n" in raw else "\n"
    out = []
    for line in raw.splitlines():
        k = line.split(":", 1)[0]
        out.append(f"{k}:{changes[k]}" if k in changes and ":" in line else line)
    tmp = f.with_name("options.txt.igorsbox.part")
    tmp.write_bytes((end.join(out) + end).encode("utf-8"))
    tmp.replace(f)


def apply(inst, level):
    """-> how many settings changed, or None when the game never opened: then it waits for the first time (see pending)."""
    now, d = read(inst), boost.load(inst)
    if not now:
        d["video_wait"] = level
        boost.save(inst, d)
        return None
    d.pop("video_wait", None)
    new = {k: value(k, v, now[k]) for k, v in LEVELS[level][2].items() if k in now}
    new = {k: v for k, v in new.items() if now[k] != v}
    old = d.get("video", {}).get("before", {})
    d["video"] = {"level": level, "before": {**{k: now[k] for k in new}, **old}, "put": {**d.get("video", {}).get("put", {}), **new}}
    boost.save(inst, d)  # what was there is kept before anything changes
    if new:
        write(inst, new)
    return len(new)


def pending(inst):
    """Called when the game is going to open: what was asked before options.txt existed."""
    level = boost.load(inst).get("video_wait")
    return apply(inst, level) if level in LEVELS and file_of(inst).exists() else None


def undo(inst):
    """Puts back what was there. A setting the person changed later inside the game stays as they left it."""
    d, now = boost.load(inst), read(inst)
    v = d.pop("video", None) or {}
    d.pop("video_wait", None)
    back = {k: b for k, b in v.get("before", {}).items() if now.get(k) == v.get("put", {}).get(k)}
    if back:
        write(inst, back)
    boost.save(inst, d)
    return len(back)


def level_of(inst):
    d = boost.load(inst)
    return d.get("video", {}).get("level") or d.get("video_wait", "")
