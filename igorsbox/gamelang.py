"""Names of items and blocks in the language of the app, from the translation of the game itself (no Qt)."""
import json

from . import completions, paths, sources
from .core import download, get_json
from .i18n import detect_language

FILES = {"pt": "pt_br", "en": "en_us"}
_names = {}
words = {}  # everything the translation has, by key


def _read(index_file, lang, fetch=False):
    o = json.loads(index_file.read_text(encoding="utf-8"))["objects"].get(f"minecraft/lang/{lang}.json")
    if not o:
        return None
    f = paths.ASSETS / "objects" / o["hash"][:2] / o["hash"]
    if not f.exists():
        if not fetch:
            return None
        download(f"https://resources.download.minecraft.net/{o['hash'][:2]}/{o['hash']}", f, o["hash"], o["size"])
    return json.loads(f.read_text(encoding="utf-8"))


def parse(d):
    """{"minecraft:diamond": "Diamante"}. Blocks and mobs too, and an item wins over a block of the same id."""
    out = {}
    for kind in ("entity", "block", "item"):
        for k, v in d.items():
            p = k.split(".")
            if len(p) == 3 and p[0] == kind:
                out[f"{p[1]}:{p[2]}"] = v
    return out


def load():
    """Slow the first time (it may download 0.5 MB): call it outside the window thread. {} when there is no internet: the ids are used then."""
    lang = FILES.get(detect_language(), "en_us")
    if _names:
        return _names
    old = sorted((paths.ASSETS / "indexes").glob("*.json"), key=lambda p: -p.stat().st_mtime) if (paths.ASSETS / "indexes").is_dir() else []
    for f in old:
        try:
            d = _read(f, lang)
        except (OSError, ValueError, KeyError):
            continue
        if d:
            _names.update(parse(d))
            words.update(d)
            return _names
    try:
        j = get_json(completions.pick_version(None, sources.minecraft_versions())["url"], ttl=86400 * 30)
        ai = j["assetIndex"]
        idx = paths.ASSETS / "indexes" / f"{ai['id']}.json"
        download(ai["url"], idx, ai.get("sha1"), ai.get("size"))
        d = _read(idx, lang, True) or {}
        _names.update(parse(d))
        words.update(d)
    except Exception:  # noqa: BLE001 - the ids are enough to go on
        pass
    return _names


def name(i):
    """The name of minecraft:something, in the language of the app when it is known."""
    if i in _names:
        return _names[i]
    t = i.split(":", 1)[-1].split("/")[-1].replace("_", " ")
    return t[:1].upper() + t[1:]
