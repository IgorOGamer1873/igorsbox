"""Fusion instances (no Qt): each one has its own game folder (worlds, settings, Fusion mods) and, for FC, its own
Fabric mods and FC worlds. The program of Fusion, its prepared resources and the FC server program are shared.

The first instance is the Fusion of 4.0 and 4.1 as it is on disk: its record only points at DATA/fusion/game,
DATA/fusion/fc/mods, DATA/fusion/fc/worlds and the FC world from before the list (fc/server/world). Nothing of it
is copied or moved. New instances live in DATA/fusion/instances/<id>/."""
import json
import re
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .i18n import _tr
from . import fusion

FILE = "fusion-instance.json"
LEGACY = "first"  # the id of the instance made of what was there before


def root():
    return fusion.home() / "instances"


@dataclass
class FInst:
    id: str
    name: str
    fc: bool = False  # play with Fabric mods through FC
    server_mem: int = 3072  # MB for the FC server
    boost: bool = False  # the performance mods in the FC server (fc.BOOST)
    java_mods: str = "off"  # Fabric client mods with Fusion's Java bridge: off, ahead (translated) or live (a Java machine)
    created: float = 0
    last_played: float = 0
    play_seconds: int = 0
    legacy: bool = False
    extra: dict = field(default_factory=dict)  # keys a newer Igor's Box wrote: kept as they are

    @property
    def path(self):
        return root() / self.id

    @property
    def game_dir(self):
        return fusion.game() if self.legacy else self.path / "game"

    @property
    def fc_mods(self):
        return fusion.home() / "fc" / "mods" if self.legacy else self.path / "fc-mods"

    @property
    def java_dir(self):
        """The Fabric client mods for Fusion's Java bridge (javabridge)."""
        return self.path / "java-mods"

    @property
    def fc_worlds(self):
        return fusion.home() / "fc" / "worlds" if self.legacy else self.path / "fc-worlds"

    @property
    def old_world(self):
        """The FC world from before worlds had a list (only the first instance has one)."""
        return fusion.home() / "fc" / "server" / "world" if self.legacy else None


JAVA_MODES = ("off", "ahead", "live")  # same as javabridge.MODES
_KEYS = {"id", "name", "fc", "server_mem", "boost", "java_mods", "created", "last_played", "play_seconds", "legacy"}


def _read(folder):
    try:
        data = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("id") != folder.name:
        return None
    inst = FInst(id=folder.name, name=str(data.get("name") or "Fusion")[:64], legacy=bool(data.get("legacy")),
                 extra={k: v for k, v in data.items() if k not in _KEYS})
    for key, kind in (("fc", bool), ("boost", bool), ("server_mem", int), ("created", float), ("last_played", float), ("play_seconds", int)):
        try:
            setattr(inst, key, kind(data.get(key, getattr(inst, key))))
        except (TypeError, ValueError):
            pass
    inst.server_mem = min(max(inst.server_mem, 1024), 32768)
    inst.java_mods = data.get("java_mods") if data.get("java_mods") in JAVA_MODES else "off"
    return inst


def save(inst):
    inst.path.mkdir(parents=True, exist_ok=True)
    data = {**inst.extra, **{k: v for k, v in asdict(inst).items() if k != "extra"}}
    tmp = inst.path / (FILE + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(inst.path / FILE)


def _had_fusion():
    """Whether the Fusion of 4.0/4.1 was used here: its game folder or FC data."""
    fc_home = fusion.home() / "fc"
    return fusion.game().is_dir() or any((fc_home / d).is_dir() for d in ("mods", "worlds", "server/world"))


def all_instances():
    """The instances, the last played first. The first time, what Fusion had before becomes the first one."""
    if not (root() / LEGACY / FILE).exists() and _had_fusion():
        uses_fc = any((fusion.home() / "fc" / d).is_dir() for d in ("worlds", "server/world")) or any((fusion.home() / "fc" / "mods").glob("*.jar"))
        save(FInst(id=LEGACY, name="Fusion", fc=uses_fc, legacy=True, created=time.time()))
    found = []
    if root().is_dir():
        for folder in root().iterdir():
            if folder.is_dir():
                inst = _read(folder)
                if inst:
                    found.append(inst)
    return sorted(found, key=lambda i: (-i.last_played, i.name.lower()))


def get(iid):
    folder = root() / iid
    return _read(folder) if re.fullmatch(r"[a-z0-9-]{1,40}", iid or "") and folder.is_dir() else None


def create(name, fc=False, server_mem=3072, boost=False):
    name = " ".join(str(name).split())[:64]
    if not name:
        raise ValueError(_tr("Give the instance a name."))
    inst = FInst(id=uuid.uuid4().hex[:12], name=name, fc=bool(fc), server_mem=int(server_mem), boost=bool(boost), created=time.time())
    save(inst)
    for d in (inst.game_dir, inst.fc_mods, inst.fc_worlds):
        d.mkdir(parents=True, exist_ok=True)
    return inst


def edit(inst, **opts):
    if "name" in opts:
        name = " ".join(str(opts["name"]).split())[:64]
        if not name:
            raise ValueError(_tr("Give the instance a name."))
        inst.name = name
    if "fc" in opts:
        inst.fc = bool(opts["fc"])
    if "boost" in opts:
        inst.boost = bool(opts["boost"])
    if "server_mem" in opts:
        inst.server_mem = min(max(int(opts["server_mem"]), 1024), 32768)
    if "java_mods" in opts:
        if opts["java_mods"] not in JAVA_MODES:
            raise ValueError(opts["java_mods"])
        inst.java_mods = opts["java_mods"]
        if inst.java_mods != "off":
            inst.java_dir.mkdir(parents=True, exist_ok=True)
    save(inst)


def played(inst, seconds=0):
    inst.last_played = time.time()
    inst.play_seconds += max(0, int(seconds))
    save(inst)


def delete(inst):
    """Everything of the instance, after the person confirmed. The first instance takes its old folders along."""
    if inst.legacy:
        for d in (inst.game_dir, inst.fc_mods, inst.fc_worlds, inst.old_world):
            if d is not None and d.is_dir():
                shutil.rmtree(d)
    if inst.path.parent != root() or not (inst.path / FILE).exists():
        raise ValueError(_tr("This folder is not a Fusion instance."))
    shutil.rmtree(inst.path)
