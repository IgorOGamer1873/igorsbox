"""The performance mods: which ones exist for this version and loader, how they are put together and how they come out again (no Qt).

Each part has a job; the first mod that does that job and has a build for the version wins. Before anything goes into the folder, the jars
are read (modcheck): one that does not go along with the rest stays out, and the game never finds half of an installation."""
import json
import re
import shutil
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import modcheck as C, paths
from .core import S, download, get_json
from .modrinth import API, tags

STORE = "boost.json"


@dataclass
class Part:
    key: str
    title: str
    note: str
    mods: tuple  # slugs on Modrinth, the preferred one first
    on: bool = True
    side: str = "client"  # client: only in the game | both
    extra: bool = False  # it changes how the game looks, it does not make it faster


PARTS = [
    Part("engine", _tr("Drawing the world"), _tr("The one that gives the most FPS: a new engine that draws the blocks."), ("sodium", "embeddium", "rubidium")),
    Part("logic", _tr("Game logic"), _tr("Mobs, physics and redstone take less of the processor, with the same behaviour."), ("lithium", "radium", "canary"), side="both"),
    Part("memory", _tr("Less memory"), _tr("The models of the blocks take much less memory."), ("ferrite-core",), side="both"),
    Part("hidden", _tr("What you can't see"), _tr("Mobs and chests behind walls are not drawn."), ("entityculling",)),
    Part("faces", _tr("Hidden faces"), _tr("Faces of leaves and blocks that nobody sees are skipped."), ("moreculling", "cull-leaves", "cull-less-leaves")),
    Part("hud", _tr("Screen, texts and items"), _tr("Faster hotbar, signs, maps and items on the ground."), ("immediatelyfast",)),
    Part("chests", _tr("Chests, signs and beds"), _tr("Places full of chests and signs stop dropping the FPS."), ("better-block-entities", "ebe")),
    Part("particles", _tr("Particles"), _tr("Particles out of sight are not drawn."), ("particle-core",)),
    Part("small", _tr("Small things"), _tr("Many small savings outside the drawing."), ("badoptimizations",)),
    Part("chunks", _tr("Loading chunks"), _tr("New places are made by all the cores of the processor."), ("c2me-fabric", "c2me-neoforge", "noisium"), side="both"),
    Part("light", _tr("Light of the world"), _tr("Light is calculated much faster."), ("scalablelux", "starlight", "phosphor"), side="both"),
    Part("structures", _tr("Villages and structures"), _tr("Less freezing when a big structure is born."), ("structure-layout-optimizer",), side="both"),
    Part("xp", _tr("Experience"), _tr("Many orbs become one, so farms don't lag."), ("clumps",), side="both"),
    Part("start", _tr("Opening the game"), _tr("The game opens faster and leaks less memory."), ("modernfix", "memoryleakfix"), side="both"),
    Part("packs", _tr("Resource packs"), _tr("Packs load without the waiting screen."), ("rrls",)),
    Part("net", _tr("Multiplayer"), _tr("Lighter network, and servers with a number address open without waiting."), ("krypton",), side="both"),
    Part("ping", _tr("Server list"), _tr("Entering a server by its number no longer freezes for seconds."), ("fast-ip-ping",)),
    Part("away", _tr("Window in the background"), _tr("The game rests (1 FPS) while you are in another window, even if you can still see it. Off by default because of that."), ("dynamic-fps",), on=False),
    Part("menu", _tr("Video settings screen"), _tr("A better organised screen for the new options."), ("reeses-sodium-options",)),
    Part("redstone", _tr("Redstone dust"), _tr("Big machines lag less. A few odd machines that depend on the order of the dust can change."), ("alternate-current",), on=False, side="both"),
    Part("shaders", _tr("Shaders"), _tr("To use shader packs. Off by default, because shaders cost FPS."), ("iris", "oculus"), on=False, extra=True),
    Part("far", _tr("See very far"), _tr("Simple terrain beyond the normal distance. It takes disk space and memory."), ("distanthorizons",), on=False, extra=True),
]
CROWD = Part("crowd", _tr("Many players"), _tr("Less work for each player online."), ("vmp-fabric",), side="both")
IDS = {"c2me-fabric": "c2me", "c2me-neoforge": "c2me", "vmp-fabric": "vmp", "ebe": "enhancedblockentities", "better-block-entities": "betterblockentities", "fast-ip-ping": "fastipping"}  # where the id is not the name on the site
LOADERS = ("fabric", "quilt", "neoforge", "forge")


def parts_for(side="client"):
    return PARTS if side == "client" else [p for p in PARTS if p.side == "both"] + [CROWD]


def loader_version(inst):
    """The version the mods compare with. Quilt says inside its jar which Fabric Loader it stands for; "" when that can't be known."""
    v = inst.loader_version
    if loader_of(inst) != "quilt" or not v:
        return v
    jar = paths.LIBS / "org/quiltmc/quilt-loader" / v / f"quilt-loader-{v}.jar"
    try:
        if not jar.is_file():
            jar.parent.mkdir(parents=True, exist_ok=True)
            download(f"https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-loader/{v}/{jar.name}", jar)
        with zipfile.ZipFile(jar) as z:
            return next((str(p["version"]) for p in json.loads(z.read("quilt.mod.json"))["quilt_loader"]["provides"] if p["id"] == "fabricloader"), "")
    except (OSError, RuntimeError, KeyError, TypeError, ValueError, zipfile.BadZipFile):
        return ""


def supported(loader, mc):
    """Why it is not possible, or an empty text."""
    if loader in ("vanilla", "paper"):
        return _tr("This one has no mod loader, so it can't have mods.")
    if loader not in LOADERS:
        return _tr("There are no performance mods for this loader in the list.")
    return ""


@dataclass
class Pick:
    part: str  # empty: it only came because another one needs it
    slug: str
    project: str
    version: dict
    by: str = ""

    @property
    def file(self):
        fs = self.version["files"]
        return next((f for f in fs if f.get("primary")), fs[0])


@dataclass
class Result:
    added: list = field(default_factory=list)  # [(title, version)]
    had: list = field(default_factory=list)
    skipped: list = field(default_factory=list)  # [(title, why)]


def newest(versions):
    """The newest release; a beta only when there is no release."""
    for kind in ("release", "beta", "alpha"):
        for v in versions:
            if v.get("version_type") == kind and v.get("files"):
                return v
    return next((v for v in versions if v.get("files")), None)


def versions_of(project, mc, loader):
    try:
        return get_json(f"{API}/project/{project}/version", params={"game_versions": json.dumps([mc]), "loaders": json.dumps(tags(loader, mc))}) or []
    except OSError as e:
        if getattr(getattr(e, "response", None), "status_code", 0) == 404:
            return []
        raise


def find(part, mc, loader):
    for slug in part.mods:
        v = newest(versions_of(slug, mc, loader))
        if v:
            return Pick(part.key, slug, v["project_id"], v)
    return None


def installed(infos):
    """{project id on Modrinth: Info} of the jars of a folder."""
    from .modfiles import sha1_file
    by = {sha1_file(i.path): i for i in infos if not i.broken}
    if not by:
        return {}
    r = S.post(f"{API}/version_files", json={"hashes": list(by), "algorithm": "sha1"}, timeout=30)
    r.raise_for_status()
    return {v["project_id"]: by[h] for h, v in r.json().items() if h in by}


def resolve(parts, mc, loader, have, prog=None):
    """Chooses the builds. -> ([Pick], Result)"""
    res, picks = Result(), {}
    if prog:
        prog.status(_tr("Looking for the mods for Minecraft {}…").format(mc))
    with ThreadPoolExecutor(6) as ex:
        found = list(ex.map(lambda p: find(p, mc, loader), parts))
    for p, f in zip(parts, found):
        if f is None:
            res.skipped.append((p.title, _tr("no mod of the list does this in Minecraft {} with {} yet").format(mc, loader.capitalize())))
        elif f.project in have:
            res.had.append(have[f.project].name)
        else:
            picks[f.project] = f
    todo = list(picks.values())
    while todo:
        if prog:
            prog.check()
        p = todo.pop(0)
        for d in p.version.get("dependencies") or []:
            pid, vid = d.get("project_id"), d.get("version_id")
            if d.get("dependency_type") != "required" or not (pid or vid):
                continue
            exact = get_json(f"{API}/version/{vid}", ttl=86400) if vid else None
            pid = pid or exact["project_id"]
            if pid in have:
                continue
            old = picks.get(pid)
            if old and (not exact or old.version["id"] == exact["id"]):
                continue
            v = exact if exact and mc in exact.get("game_versions", []) else None if old else newest(versions_of(pid, mc, loader))
            if not v:
                continue
            new = Pick(old.part if old else "", old.slug if old else "", pid, v, p.project)
            picks[pid] = new
            todo.append(new)
    return list(picks.values()), res


def store_of(inst):
    return Path(inst.dir) / STORE


def load(inst):
    try:
        d = json.loads(store_of(inst).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(inst, d):
    f = store_of(inst)
    if not d:
        return f.unlink(missing_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(d, indent=1))
    tmp.replace(f)


def folder_of(inst):
    return Path(getattr(inst, "game_dir", inst.dir)) / "mods"


def loader_of(inst):
    return getattr(inst, "loader", None) or inst.kind


def scan(inst):
    return C.scan(folder_of(inst), loader_of(inst))


def title_of(pick):
    return next((p.title for p in [*PARTS, CROWD] if p.key == pick.part), "") or pick.version.get("name") or pick.slug


def install(inst, keys, prog=None, side="client"):
    """Puts the chosen parts in the mods folder: all that fit, or nothing when something goes wrong. -> Result"""
    loader = loader_of(inst)
    why = supported(loader, inst.mc)
    if why:
        raise RuntimeError(why)
    mods = folder_of(inst)
    old = C.scan(mods, loader)
    if any("optifine" in i.path.name.lower() and i.on for i in old):
        raise RuntimeError(_tr("OptiFine is installed here, and it does not work together with these mods. Turn it off in Mods and try again."))
    parts = [p for p in parts_for(side) if p.key in keys]
    have = installed(old)
    picks, res = resolve(parts, inst.mc, loader, have, prog)
    lver = loader_version(inst)
    before = {(p.kind, p.info.path.name, p.dep) for p in C.problems(old, inst.mc, loader, lver, side)}
    mods.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=mods.parent, prefix=".boost-") as td:
        td, lock, done = Path(td), threading.Lock(), [0]

        def fetch(p):
            if prog:
                prog.check()
            f = p.file
            name = re.sub(r"[^\w.+\-()\[\] ]", "_", Path(f["filename"]).name)
            download(f["url"], td / name, f.get("hashes", {}).get("sha1"))
            with lock:
                done[0] += 1
                if prog:
                    prog.status(_tr("Downloading the mods… {} of {}").format(done[0], len(picks)), done[0] / max(1, len(picks)))
            return p, C.read(td / name, loader)

        with ThreadPoolExecutor(4) as ex:
            new = list(ex.map(fetch, picks))
        names = {i.path.name.removesuffix(".disabled") for i in old}
        for p, i in list(new):  # the same file, or the same mod from another site
            if i.path.name in names or any(i.id and i.id == o.id for o in old):
                new.remove((p, i))
                res.had.append(i.name)
        order = {p.key: n for n, p in enumerate(parts)}
        while True:
            mine = {i.path.name: (p, i) for p, i in new}
            bad = None
            for pr in C.problems([*old, *[i for _p, i in new]], inst.mc, loader, lver, side):
                if (pr.kind, pr.info.path.name, pr.dep) in before:
                    continue
                hit = [x for x in (pr.info, pr.other if pr.kind in ("breaks", "twice") else None) if x and x.path.name in mine]
                if hit:
                    bad = max(hit, key=lambda i: order.get(mine[i.path.name][0].part, 99)), pr  # the less important of the two leaves
                    break
            if not bad:
                wanted = {d for _p, i in new for d, _r in i.needs}
                spare = next(((p, i) for p, i in new if not p.part and not any(g in wanted or any(C.canon(w) == g for w in wanted) or g == "fabric-api" and any(w.startswith("fabric-") for w in wanted) for g in i.gives)), None)
                if not spare:
                    break
                new.remove(spare)
                continue
            p, i = mine[bad[0].path.name]
            new.remove((p, i))
            res.skipped.append((title_of(p) if p.part else i.name, bad[1].text))
        if prog:
            prog.check()
        d = load(inst)
        mine = d.setdefault("mods", [])
        moved = []
        try:
            for p, i in new:
                dst = mods / i.path.name
                shutil.move(str(i.path), dst)
                moved.append(dst)
                mine[:] = [m for m in mine if m["id"] != i.id or not i.id] + [{"id": i.id, "file": dst.name, "part": p.part, "name": i.name}]
                if p.part:
                    res.added.append((i.name, i.version))
            save(inst, d)
        except BaseException:
            for f in moved:
                f.unlink(missing_ok=True)
            raise
    if res.added:
        from . import feats
        feats.mark("mod")
    return res


def active(inst, infos=None):
    """The parts that this one has now: {key: name of the mod}. Counts the mods the person installed by hand too."""
    infos = [i for i in (scan(inst) if infos is None else infos) if i.on]
    ids = C.given(infos)
    parts = {m["id"]: m["part"] for m in load(inst).get("mods", []) if m.get("part")}
    out = {}
    for p in [*PARTS, CROWD]:
        for slug in p.mods:
            for i in (slug, slug.replace("-", "_"), slug.replace("-", ""), IDS.get(slug, slug)):
                if i in ids:
                    out.setdefault(p.key, ids[i][0].name)
    for i, part in parts.items():
        if i in ids:
            out.setdefault(part, ids[i][0].name)
    return out


def mine(inst, infos=None):
    """The jars that are still here from what install() put."""
    infos = scan(inst) if infos is None else infos
    ids = {m["id"] for m in load(inst).get("mods", []) if m["id"]}
    files = {m["file"] for m in load(inst).get("mods", [])}
    return [i for i in infos if i.id in ids or i.path.name.removesuffix(".disabled") in files]


def remove(inst):
    """Takes out what install() put. One that another mod of the person needs stays. -> (names that left, names that stayed)"""
    infos = scan(inst)
    go = mine(inst, infos)
    stay = []
    while True:  # what stays can need others
        rest = [i for i in infos if i not in go]
        keep = next((g for g in go if C.users_of(rest, g.gives)), None)
        if not keep:
            break
        go.remove(keep)
        stay.append(keep.name)
    for i in go:
        i.path.unlink(missing_ok=True)
    d = load(inst)
    d.pop("mods", None)
    save(inst, d)
    return [i.name for i in go], stay


def add_missing(inst, dep, prog=None):
    """Looks on Modrinth for the mod another one asks for, and installs it. -> name or None"""
    loader = loader_of(inst)
    for slug in dict.fromkeys((dep, dep.replace("_", "-"), dep.replace("_", ""))):
        if not re.fullmatch(r"[\w!@$()`.+,\"\-']{3,64}", slug):
            continue
        for v in versions_of(slug, inst.mc, loader)[:3]:
            p = Pick("", slug, v["project_id"], v)
            with tempfile.TemporaryDirectory(dir=folder_of(inst).parent, prefix=".boost-") as td:
                f = Path(td) / Path(p.file["filename"]).name
                download(p.file["url"], f, p.file.get("hashes", {}).get("sha1"))
                i = C.read(f, loader)
                if dep not in i.gives and C.canon(dep) not in i.gives:
                    break  # another mod with the same name on the site
                dst = folder_of(inst) / f.name
                if not dst.exists():
                    shutil.move(str(f), dst)
                return i.name
    return None



# ---------- fixing what modcheck found ----------
def plan_of(p, key=""):
    """What repair() does with a problem, in words for the person."""
    if p.kind == "off":
        return _tr("“{}” will be turned on.").format(p.other.name)
    if p.kind == "missing":
        return _tr("“{}” will be downloaded from Modrinth.").format(p.dep)
    if p.kind == "old" and p.other is None:
        return _tr("The mod loader will be updated.")
    if p.kind == "old" and p.other is not p.info:
        return _tr("“{}” will be updated.").format(p.other.name)
    return _tr("“{}” will be turned off. The file stays in the folder.").format(p.info.name)


def _off(info):
    if info.path.exists() and info.on:
        dst = info.path.with_name(info.path.name + ".disabled")
        info.path.replace(dst)


def repair(inst, problems, prog=None):
    """-> [(problem, what happened)]. A mod is only turned off when there is no other way, and never deleted."""
    from . import modfiles, sources
    out, done = [], set()
    for p in problems:
        if prog:
            prog.status(p.text)
        key = (p.kind, p.dep or p.info.path.name)
        if key in done and p.kind in ("off", "missing", "old"):
            continue
        done.add(key)
        said = ""
        try:
            if p.kind == "off":
                if p.other.path.exists():
                    p.other.path.replace(p.other.path.with_name(p.other.path.name.removesuffix(".disabled")))
                said = _tr("“{}” was turned on.").format(p.other.name)
            elif p.kind == "missing":
                name = add_missing(inst, p.dep, prog)
                said = _tr("“{}” was installed.").format(name) if name else ""
            elif p.kind == "old" and p.other is None:
                best = next((v for v in sources.loader_versions(inst.loader, inst.mc) if v["stable"]), None)
                if best and best["id"] != inst.loader_version:
                    inst.loader_version, inst.version_id = best["id"], ""
                    inst.save()
                    said = _tr("The mod loader is now {}.").format(best["id"])
            elif p.kind == "old" and p.other is not p.info:
                mf = modfiles.ModFile(p.other.path, p.other.name)
                up = modfiles.check_updates([mf], inst.mc, loader_of(inst)).get(mf.path)
                if up:
                    modfiles.apply_update(mf, up[1])
                    said = _tr("“{}” was updated.").format(p.other.name)
        except OSError as e:
            said = ""
            out.append((p, str(e)))
        if not said:
            _off(p.info)
            said = _tr("“{}” was turned off.").format(p.info.name)
        out.append((p, said))
    return out


def ready(mc, loader="fabric"):
    """Does the engine, the part that gives the most FPS, already exist for this version?"""
    from . import sources
    part = next(p for p in PARTS if p.key == "engine")
    try:
        return bool(sources.loader_versions(loader, mc)) and any(get_json(f"{API}/project/{slug}/version", params={"loaders": json.dumps([loader]), "game_versions": json.dumps([mc])}) for slug in part.mods)
    except OSError:
        return False
