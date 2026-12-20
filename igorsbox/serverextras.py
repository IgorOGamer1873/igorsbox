"""What Igor's Box keeps about a server outside its folder: scheduled tasks and the Discord notices (no Qt).

Outside on purpose: the Discord address is a secret, so it must never travel in a copy, a modpack or a version backup of the server."""
import json
import os
import re

from . import paths

FOLDER = paths.DATA / "server-extras"


def _file(sid):
    return FOLDER / (re.sub(r"[^A-Za-z0-9_-]", "_", sid) + ".json")


def load(sid):
    try:
        d = json.loads(_file(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    tasks, discord = d.get("tasks"), d.get("discord")
    return {"tasks": [t for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else [], "discord": discord if isinstance(discord, dict) else {}}


def save(sid, data):
    FOLDER.mkdir(parents=True, exist_ok=True)
    f, tmp = _file(sid), _file(sid).with_suffix(".tmp")
    tmp.touch()
    if os.name == "posix":
        tmp.chmod(0o600)
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def put(sid, key, value):
    save(sid, {**load(sid), key: value})


def drop(sid):
    _file(sid).unlink(missing_ok=True)
