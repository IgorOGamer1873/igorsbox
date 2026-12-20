"""The achievements of Igor's Box itself: just for fun, kept only in this computer, and they can be turned off (no Qt)."""
import json
import threading
import time

from . import paths
from .i18n import _tr

FILE = paths.DATA / "feats.json"
# id -> (icon, name, what to do)
ALL = {
    "first_instance": ("pickaxe", _tr("It Begins"), _tr("Create your first instance")),
    "first_game": ("play", _tr("One Click Away"), _tr("Open Minecraft from here")),
    "five_instances": ("layers", _tr("One for Each Mood"), _tr("Have five instances")),
    "mod": ("puzzle", _tr("Something Extra"), _tr("Install a mod")),
    "first_server": ("server", _tr("Home Host"), _tr("Create a server")),
    "server_on": ("users", _tr("The Door Is Open"), _tr("Turn a server on")),
    "playit": ("earth", _tr("From Anywhere"), _tr("Give a server a public address with playit.gg")),
    "invite": ("ticket", _tr("Come Play!"), _tr("Make an invitation or a pack for a friend")),
    "first_datapack": ("braces", _tr("Rules Are Mine"), _tr("Create or open a datapack")),
    "test_ok": ("flask-conical", _tr("It Works on My Machine"), _tr("Test a datapack and get no errors")),
    "converter": ("replace", _tr("Time Machine"), _tr("Convert a datapack to another version")),
    "respack": ("palette", _tr("Artist"), _tr("Create or open a resource pack")),
    "finder": ("search", _tr("Where Did I Leave It?"), _tr("Find an item in a world")),
    "map": ("map", _tr("Seen from Above"), _tr("Open the map of a world")),
    "editor": ("pencil", _tr("Only a Little Change"), _tr("Change a world in the editor")),
    "undo": ("undo-2", _tr("Never Mind"), _tr("Undo a change in a world")),
    "recap": ("image", _tr("What a Story"), _tr("Save the recap of a world")),
    "all": ("trophy", _tr("The Whole Box"), _tr("Get all the others")),
}
on = True
listener = None  # called with the id of each new one, from any thread
_lock = threading.Lock()
_got = None


def got():
    """{id: when}"""
    global _got
    if _got is None:
        try:
            d = json.loads(FILE.read_text(encoding="utf-8"))
            _got = {k: float(v) for k, v in d.items() if k in ALL}
        except (OSError, ValueError, AttributeError, TypeError):
            _got = {}
    return _got


def mark(fid, quiet=False):
    """Says that it was done. Cheap to call again, and never in the way: a problem here does not stop what the person was doing."""
    if not on or fid not in ALL:
        return False
    with _lock:
        g = got()
        if fid in g:
            return False
        new = [fid]
        g[fid] = time.time()
        if len(g) == len(ALL) - 1 and "all" not in g:
            g["all"] = time.time()
            new.append("all")
        try:
            tmp = FILE.with_suffix(".part")
            tmp.write_text(json.dumps(g), encoding="utf-8")
            tmp.replace(FILE)
        except OSError:
            pass
    if listener and not quiet:
        for x in new:
            listener(x)
    return True


def catch_up(**done):
    """What was already done before this existed comes without a notice."""
    for k, v in done.items():
        if v:
            mark(k, quiet=True)


def reset():
    global _got
    with _lock:
        _got = {}
        FILE.unlink(missing_ok=True)
