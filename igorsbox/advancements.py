"""What each player already did in a world: the advancements (1.12+) and the old achievements (until 1.11). No Qt, only reads."""
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import gamelang, paths
from .i18n import _tr, detect_language

FRAMES = ("task", "goal", "challenge")
BIG = 4 << 20  # no advancement nor language file comes near this


@dataclass
class Goal:
    id: str
    title: str
    text: str = ""
    icon: str = ""
    frame: str = "task"
    parent: str = ""
    hidden: bool = False
    source: str = ""  # name of the datapack or mod, "" = Minecraft
    groups: list = field(default_factory=list)  # every group needs one of its criteria

    @property
    def tab(self):
        ns, _, p = self.id.partition(":")
        return f"{ns}:{p.split('/')[0]}"


@dataclass
class State:
    goal: Goal
    done: bool = False
    when: str = ""
    have: list = field(default_factory=list)  # names of what is already done
    missing: list = field(default_factory=list)
    count: tuple = (0, 1)


# ---------- texts ----------
def read_lang(data, name=""):
    if name.endswith(".lang"):  # until 1.12: key=value
        out = {}
        for line in data.decode("utf-8", "replace").splitlines():
            k, eq, v = line.partition("=")
            if eq and not k.startswith("#"):
                out[k.strip()] = v.strip()
        return out
    d = json.loads(data.decode("utf-8-sig", "replace"))
    return {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}


def say(t, lang):
    """The words of a text component, translated."""
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        return "".join(say(x, lang) for x in t)
    if not isinstance(t, dict):
        return ""
    if "translate" in t:
        s = lang.get(t["translate"], t.get("fallback") or str(t["translate"]))
        args = [say(x, lang) for x in t.get("with") or []]
        n = iter(args)

        def put(m):
            if m.group(0) == "%%":
                return "%"
            i = int(m.group(1)) - 1 if m.group(1) else None
            return (args[i] if i < len(args) else "") if i is not None else next(n, "")
        s = re.sub(r"%(?:(\d+)\$)?s|%%", put, s)
    else:
        s = str(t.get("text", ""))
    return s + "".join(say(x, lang) for x in t.get("extra") or [])


def thing(name, lang):
    """minecraft:bamboo_jungle -> its name in the game: a biome, an animal, an item..."""
    ns, sep, p = name.partition(":")
    if not sep:
        ns, p = "minecraft", name
    key = p.replace("/", ".")
    for kind in ("biome", "entity", "item", "block", "effect"):
        v = lang.get(f"{kind}.{ns}.{key}")
        if v:
            return v
    t = p.split("/")[-1].replace("_", " ")
    return t[:1].upper() + t[1:]


# ---------- what exists ----------
def _goal(gid, d, lang, source):
    show = d.get("display")
    if not isinstance(show, dict):
        return None  # recipes and the inner ones of a datapack: the game does not show them either
    crit = d.get("criteria") if isinstance(d.get("criteria"), dict) else {}
    groups = [[str(c) for c in g] for g in d.get("requirements") or [] if isinstance(g, list) and g] or [[c] for c in crit]
    ic = show.get("icon") if isinstance(show.get("icon"), dict) else {}
    frame = show.get("frame", "task")
    return Goal(gid, say(show.get("title"), lang) or gid, say(show.get("description"), lang), str(ic.get("id") or ic.get("item") or ""),
                frame if frame in FRAMES else "task", str(d.get("parent") or ""), bool(show.get("hidden")), source, groups)


ADV = re.compile(r"(?:^|/)data/([a-z0-9_.-]+)/advancements?/(.+)\.json$")


def from_zip(path, lang, source="", only=None):
    """Advancements inside a jar or a zipped datapack: {id: Goal}, and the words it brings."""
    out, words = {}, {}
    with zipfile.ZipFile(path) as z:
        names = [i for i in z.infolist() if i.file_size < BIG]
        want = {"en_us": 0, {"pt": "pt_br"}.get(detect_language(), "en_us"): 1}
        for i in sorted((i for i in names if re.search(r"assets/[^/]+/lang/\w+\.(json|lang)$", i.filename) and Path(i.filename).stem.lower() in want), key=lambda i: want[Path(i.filename).stem.lower()]):
            try:
                words.update(read_lang(z.read(i), i.filename))
            except (ValueError, OSError):
                continue
        lang = {**words, **lang}
        for i in names:
            m = ADV.search(i.filename)
            if not m or (only and m.group(1) != only):
                continue
            try:
                d = json.loads(z.read(i).decode("utf-8-sig"))
                g = _goal(f"{m.group(1)}:{m.group(2)}", d, lang, source) if isinstance(d, dict) else None
            except (ValueError, OSError, AttributeError, TypeError):
                continue
            if g:
                out[g.id] = g
    return out, words


def from_folder(folder, lang, source=""):
    out = {}
    for f in sorted(Path(folder).glob("data/*/advancement*/**/*.json")):
        m = ADV.search(f.as_posix())
        try:
            if not m or f.stat().st_size > BIG:
                continue
            d = json.loads(f.read_text(encoding="utf-8-sig"))
            g = _goal(f"{m.group(1)}:{m.group(2)}", d, lang, source) if isinstance(d, dict) else None
        except (ValueError, OSError, AttributeError, TypeError):
            continue
        if g:
            out[g.id] = g
    return out


def old_ones(lang):
    """The achievements of 1.8 to 1.11 are only in the words of the game."""
    out = {}
    for k, v in lang.items():
        m = re.fullmatch(r"achievement\.(\w+)", k)
        if m and k + ".desc" in lang:
            gid = "achievement." + m.group(1)
            out[gid] = Goal(gid, v, lang[k + ".desc"].replace("%1$s", "E"), groups=[[m.group(1)]])
    return out


def game_jar(mc, server_dir=None):
    """The file of the game, when this computer has it."""
    f = paths.VERSIONS / mc / f"{mc}.jar"
    if f.is_file():
        return f
    if server_dir:
        d = Path(server_dir)
        for f in [*d.glob(f"versions/{mc}/*.jar"), *d.glob(f"minecraft_server*{mc}.jar"), *d.glob(".fabric/server/*-server.jar"), *d.glob("server.jar"), *d.glob("*.jar")]:
            try:
                with zipfile.ZipFile(f) as z:
                    if "data/minecraft/advancement/story/root.json" in z.NameToInfo or "data/minecraft/advancements/story/root.json" in z.NameToInfo or "assets/minecraft/lang/en_US.lang" in z.NameToInfo or "assets/minecraft/advancements/story/root.json" in z.NameToInfo:
                        return f
            except (OSError, zipfile.BadZipFile):
                continue
    f = paths.CACHE / "game-files" / f"{mc}.jar"
    return f if f.is_file() else None


def fetch_jar(mc, prog=None):
    """Only for worlds whose version is not installed, and only when the person asks."""
    from .core import download, get_json
    from .sources import minecraft_versions
    v = next((v for v in minecraft_versions() if v["id"] == mc), None)
    if not v:
        raise RuntimeError(_tr("Minecraft {} was not found.").format(mc))
    c = get_json(v["url"], ttl=86400 * 30)["downloads"]["client"]
    return download(c["url"], paths.CACHE / "game-files" / f"{mc}.jar", c.get("sha1"), c.get("size"), prog)


def catalog(jar, world, mods=()):
    """{id: Goal} of the game, the datapacks of the world and the mods, and the words used. Slow the first time."""
    gamelang.load()
    lang = {} if not gamelang.words else dict(gamelang.words)
    out = {}
    if jar:
        # until 1.12 the advancements of the game were in assets
        game, words = from_zip(jar, lang, only="minecraft")
        lang = {**words, **lang}
        if not game:
            game = _assets_112(jar, lang)
        out.update(game or old_ones(lang))
    for m in mods:
        try:
            got, words = from_zip(m, lang, Path(m).stem)
        except (OSError, zipfile.BadZipFile, RuntimeError):
            continue
        out.update({k: g for k, g in got.items() if k not in out})
        lang = {**words, **lang}
    packs = Path(world) / "datapacks"
    for p in sorted(packs.iterdir()) if packs.is_dir() else []:
        try:
            got = from_zip(p, lang, p.stem)[0] if p.suffix == ".zip" else from_folder(p, lang, p.name) if p.is_dir() else {}
        except (OSError, zipfile.BadZipFile, RuntimeError):
            continue
        out.update(got)
    for f in sorted((Path(world) / "data" / "advancements").glob("*/**/*.json")):  # 1.12: in the world itself
        rel = f.relative_to(Path(world) / "data" / "advancements").with_suffix("").as_posix()
        try:
            g = _goal(rel.replace("/", ":", 1), json.loads(f.read_text(encoding="utf-8-sig")), lang, _tr("This world"))
        except (ValueError, OSError, AttributeError, TypeError):
            continue
        if g:
            out[g.id] = g
    return out, lang


def _assets_112(jar, lang):
    out = {}
    with zipfile.ZipFile(jar) as z:
        for n in z.namelist():
            m = re.fullmatch(r"assets/minecraft/advancements/(.+)\.json", n)
            if m:
                try:
                    g = _goal("minecraft:" + m.group(1), json.loads(z.read(n)), lang, "")
                except (ValueError, AttributeError, TypeError):
                    continue
                if g:
                    out[g.id] = g
    return out


# ---------- what a player did ----------
def folder_of(world, kind):
    """kind: advancements or stats. Since 26.1 they are inside players/"""
    new = Path(world) / "players" / kind
    return new if new.is_dir() else Path(world) / kind


def read_json(path):
    try:
        if path.stat().st_size > 64 << 20:
            return {}
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mine(world, uuid, goals, lang):
    """[State] of one player, in the order of the catalog."""
    got = read_json(folder_of(world, "advancements") / f"{uuid}.json")
    if goals and next(iter(goals)).startswith("achievement."):
        got = {}
        for k, v in read_json(folder_of(world, "stats") / f"{uuid}.json").items():
            n = v.get("value", 0) if isinstance(v, dict) else v
            if k.startswith("achievement.") and isinstance(n, (int, float)) and n > 0:
                got[k] = {"done": True}
    out = []
    for gid, g in goals.items():
        p = got.get(gid) if isinstance(got.get(gid), dict) else {}
        crit = p.get("criteria") if isinstance(p.get("criteria"), dict) else {}
        s = State(g, bool(p.get("done")), max((str(v) for v in crit.values()), default="")[:16])
        ok = [any(c in crit for c in grp) for grp in g.groups]
        s.count = (len(ok), len(ok)) if s.done and ok else (sum(ok), max(len(ok), 1))
        if len(g.groups) > 1:
            s.have = sorted(thing(next(c for c in grp if c in crit), lang) for grp, y in zip(g.groups, ok) if y)
            if not s.done:
                s.missing = sorted(" / ".join(thing(c, lang) for c in grp[:4]) for grp, y in zip(g.groups, ok) if not y)
        out.append(s)
    return out


def players(world):
    """The uuid of everybody who has something saved."""
    return {f.stem for k in ("advancements", "stats") for f in folder_of(world, k).glob("*-*-*-*-*.json")}
