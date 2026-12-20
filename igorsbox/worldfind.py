"""Finds items in a world (no Qt, only reads): chests, shulker boxes inside chests, mobs, minecarts, players and ender chests."""
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .i18n import _tr
from . import nbt, world as W

# Places where something looks like an item but is not one that exists
NOT_ITEMS = {"Offers", "Recipes", "SpawnData", "SpawnPotentials", "minecraft:use_remainder", "recipeBook", "structures", "spawn_data", "spawn_potentials"}
LEVELS = 40


@dataclass(slots=True)
class Found:
    id: str
    n: int
    name: str  # the name somebody gave it in an anvil
    place: int  # number in Scan.places
    inside: tuple  # what is around it inside the place: ("minecraft:white_shulker_box",)


@dataclass(slots=True)
class Place:
    dim: str
    x: int
    y: int
    z: int
    what: str  # id of the block or mob
    kind: str  # block, entity, player, ender
    owner: str = ""


class Scan:
    def __init__(self):
        self.places, self.items = [], []
        self.unopened = 0  # chests of structures that nobody opened: what is inside is only decided then
        self.damaged = 0
        self.chunks = 0

    def totals(self):
        out = {}
        for f in self.items:
            out[f.id] = out.get(f.id, 0) + f.n
        return out


def text_of(v):
    """The text of a name: JSON (until 1.21.4) or NBT."""
    if isinstance(v, str):
        if v[:1] in '{["':
            import json
            try:
                return text_of(json.loads(v))
            except ValueError:
                return v
        return v
    if isinstance(v, dict):
        return str(v.get("text", "")) + "".join(text_of(x) for x in v.get("extra") or [])
    if isinstance(v, list):
        return "".join(text_of(x) for x in v)
    return ""


def is_item(v):
    return isinstance(v.get("id"), str) and ("Count" in v or "count" in v)


def given_name(v):
    comps = v.get("components")
    if isinstance(comps, dict) and "minecraft:custom_name" in comps:
        return text_of(comps["minecraft:custom_name"])
    tag = v.get("tag")
    disp = tag.get("display") if isinstance(tag, dict) else None
    return text_of(disp["Name"]) if isinstance(disp, dict) and "Name" in disp else ""


def collect(v, place, out, inside=(), depth=0):
    """Every item under v."""
    if depth > LEVELS:
        return
    if isinstance(v, dict):
        if is_item(v):
            i, n = str(v["id"]), int(v.get("count", v.get("Count", 1)))
            if ":" not in i:
                i = "minecraft:" + i
            if n > 0 and i != "minecraft:air":
                out.append(Found(i, n, given_name(v), place, inside))
                inside = (*inside, i)
        for k, x in v.items():
            if isinstance(x, (dict, list)) and k not in NOT_ITEMS:
                collect(x, place, out, inside, depth + 1)
    elif isinstance(v, list) and v and isinstance(v[0], (dict, list)):
        for x in v:
            collect(x, place, out, inside, depth + 1)


def _add(scan, place, v):
    got = []
    collect(v, len(scan.places), got)
    if got:
        scan.places.append(place)
        scan.items += got


def _entity(scan, dim, e, depth=0):
    pos = e.get("Pos")
    if not isinstance(pos, list) or len(pos) != 3:
        return
    if "LootTable" in e:
        scan.unopened += 1
    riders = e.get("Passengers")
    body = {k: v for k, v in e.items() if k not in ("Passengers", "id")}
    _add(scan, Place(dim, *(int(x // 1) for x in pos), str(e.get("id", "")), "entity"), body)
    if isinstance(riders, list) and depth < LEVELS:
        for r in riders:
            if isinstance(r, dict):
                _entity(scan, dim, {"Pos": pos, **r}, depth + 1)


def read_chunk(scan, dim, root):
    c = root.get("Level") if isinstance(root.get("Level"), dict) else root
    for key in ("block_entities", "TileEntities"):
        for b in c.get(key) or []:
            if "LootTable" in b:
                scan.unopened += 1
            _add(scan, Place(dim, int(b.get("x", 0)), int(b.get("y", 0)), int(b.get("z", 0)), str(b.get("id", "")), "block"), {k: v for k, v in b.items() if k != "id"})
    for key in ("Entities", "entities"):
        for e in c.get(key) or []:
            if isinstance(e, dict):
                _entity(scan, dim, e)


def scan(world, prog=None, names=None):
    """Reads the whole world. -> Scan"""
    out = Scan()
    for p in world.players(names):
        pos = W.player_pos(p.data) or ("minecraft:overworld", 0, 0, 0)
        at = (pos[0], *(int(x // 1) for x in pos[1:]))
        rest = {k: v for k, v in p.data.items() if k not in ("EnderItems", "RootVehicle")}
        _add(out, Place(*at, "", "player", p.name), rest)
        _add(out, Place(*at, "minecraft:ender_chest", "ender", p.name), p.data.get("EnderItems") or nbt.List())
    files = [(d.id, f) for d in world.dims() for kind in ("region", "entities") for f in d.regions(kind).values()]
    if prog:
        prog.begin(_tr("Reading the world…"), len(files))

    def load(job):
        dim, f = job
        good, bad, seen = [], 0, 0
        for _x, _z, raw in W.chunks(f):
            if prog and prog.cancel.is_set():
                break
            seen += 1
            if raw is None:
                bad += 1
            elif b"\x05Count" in raw or b"\x05count" in raw or b"LootTable" in raw:  # nearly every chunk has no item at all
                good.append(raw)
        return dim, good, bad, seen

    with ThreadPoolExecutor(4) as ex:  # opening the packed chunks runs outside Python, so it goes in parallel
        pending, it = [], iter(files)
        while True:
            while len(pending) < 6 and (job := next(it, None)):  # a few at a time, so a huge world does not fill the memory
                pending.append(ex.submit(load, job))
            if not pending:
                break
            dim, good, bad, seen = pending.pop(0).result()
            if prog:
                prog.check()
            out.damaged += bad
            out.chunks += seen
            for raw in good:
                try:
                    read_chunk(out, dim, nbt.loads(raw)[1])
                except (ValueError, TypeError, AttributeError):
                    out.damaged += 1
            if prog:
                prog.step()
    return out


def flat(s):
    """Without accents and capitals, so "bau" finds "Baú"."""
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def search(scan, text, names=None):
    """The items whose id, name in the game or given name have all the words. names: {id: name in the game}. -> [Found]"""
    words = flat(text).replace("_", " ").split()
    names = names or {}
    ok = {}

    def fits(f):
        if f.id not in ok:
            ok[f.id] = flat(f.id.removeprefix("minecraft:").replace("_", " ") + " " + names.get(f.id, ""))
        hay = ok[f.id] + (" " + flat(f.name) if f.name else "")
        return all(w in hay for w in words)

    return [f for f in scan.items if fits(f)]


def by_place(scan, found):
    """-> [(Place, how many, [Found])], the places with more first"""
    out = {}
    for f in found:
        out.setdefault(f.place, []).append(f)
    rows = [(scan.places[p], sum(f.n for f in fs), fs) for p, fs in out.items()]
    return sorted(rows, key=lambda r: (-r[1], r[0].dim, r[0].x, r[0].z))
