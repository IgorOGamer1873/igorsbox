"""World diary (no Qt): totals read from the world's own files, plus play sessions recorded by Igor's Box."""
import json
import re
import time
from pathlib import Path

from . import paths, worldfiles

DIST = ("walk", "sprint", "swim", "fly", "aviate", "boat", "horse", "minecart", "crouch", "climb", "pig", "strider", "happy_ghast",
        "walk_on_water", "walk_under_water")


def _sub(world, old, new):
    """Player data moved into players/ in Minecraft 26.1; both places are read."""
    return [d for d in (Path(world) / new, Path(world) / old) if d.is_dir()]


def _strip(k):
    return k.split(":", 1)[-1]


def names(*roots):
    """uuid -> player name, from usercache.json files and the accounts known to the launcher."""
    out = {}
    for r in roots:
        try:
            for e in json.loads((Path(r) / "usercache.json").read_text(encoding="utf-8")):
                out[e["uuid"].replace("-", "").lower()] = e["name"]
        except Exception:  # noqa: BLE001
            pass
    return out


def read_stats(path):
    """One stats file -> a small dict of friendly numbers."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    st = d.get("stats", {})
    c = {_strip(k): v for k, v in st.get("minecraft:custom", {}).items()}

    def top(name, n=5):
        return sorted(((_strip(k), v) for k, v in st.get(f"minecraft:{name}", {}).items()), key=lambda t: -t[1])[:n]

    return {"play_ticks": c.get("play_time", c.get("play_one_minute", 0)), "deaths": c.get("deaths", 0), "mob_kills": c.get("mob_kills", 0),
            "player_kills": c.get("player_kills", 0), "jumps": c.get("jump", 0), "sleeps": c.get("sleep_in_bed", 0),
            "damage_dealt": c.get("damage_dealt", 0) / 10, "damage_taken": c.get("damage_taken", 0) / 10,
            "distance_m": sum(c.get(f"{k}_one_cm", 0) for k in DIST) / 100,
            "mined": sum(st.get("minecraft:mined", {}).values()), "crafted": sum(st.get("minecraft:crafted", {}).values()),
            "top_mined": top("mined"), "top_killed": top("killed"), "top_killed_by": top("killed_by", 3)}


def advancements(path):
    """[(when, id)] of finished advancements, oldest first (recipes are left out)."""
    out = []
    for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items():
        if isinstance(v, dict) and v.get("done") and "recipes/" not in k:
            out.append((max((str(x) for x in (v.get("criteria") or {}).values()), default=""), k))
    return sorted(out)


def world_diary(world, *name_roots):
    """[{uuid, name, stats..., advancements}] for each player of a world, the one who played most first."""
    who, out = names(*name_roots), {}
    for d in _sub(world, "stats", "players/stats"):
        for f in d.glob("*.json"):
            try:
                out.setdefault(f.stem, {"uuid": f.stem, **read_stats(f)})
            except Exception:  # noqa: BLE001  (half-written or foreign file)
                continue
    for d in _sub(world, "advancements", "players/advancements"):
        for f in d.glob("*.json"):
            try:
                adv = advancements(f)
            except Exception:  # noqa: BLE001
                continue
            if f.stem in out and "advancements" not in out[f.stem]:
                out[f.stem]["advancements"] = adv
    for u, p in out.items():
        p.setdefault("advancements", [])
        p["name"] = who.get(u.replace("-", "").lower(), u[:8])
    return sorted(out.values(), key=lambda p: -p["play_ticks"])


# ---------- sessions ----------
KEYS = ("play_ticks", "deaths", "mob_kills", "mined", "distance_m")


def _file(iid):
    return paths.DATA / "diary" / f"{iid}.json"


def snapshot(game_dir):
    """Totals of every world right now, to compare after playing."""
    out = {}
    saves = Path(game_dir) / "saves"
    for w in saves.iterdir() if saves.is_dir() else []:
        if (w / "level.dat").exists():
            ps = world_diary(w)
            out[w.name] = {**{k: sum(p[k] for p in ps) for k in KEYS}, "advancements": sum(len(p["advancements"]) for p in ps),
                           "_mtime": (w / "level.dat").stat().st_mtime}
    return out


def record(iid, before, game_dir, start, end=None):
    """Save one play session with what changed in each world. Returns the entry (None when no world was played)."""
    end = end or time.time()
    worlds = {}
    for name, now in snapshot(game_dir).items():
        old = before.get(name, {})
        if now["_mtime"] <= old.get("_mtime", start - 1):
            continue
        worlds[name] = {k: max(0, round(now[k] - old.get(k, 0), 1)) for k in (*KEYS, "advancements")}
    if not worlds:
        return None
    entry = {"start": start, "end": end, "worlds": worlds}
    f = _file(iid)
    data = {"sessions": sessions(iid) + [entry]}
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".part")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(f)
    return entry


def sessions(iid, world=None):
    try:
        out = json.loads(_file(iid).read_text(encoding="utf-8"))["sessions"]
    except Exception:  # noqa: BLE001
        return []
    return [s for s in out if world is None or world in s.get("worlds", {})]


# ---------- gallery ----------
def shot_time(path):
    """When a screenshot was taken: from Minecraft's file name (2026-12-19_13.05.10.png), else the file's date."""
    m = re.match(r"(\d{4}-\d\d-\d\d_\d\d\.\d\d\.\d\d)", Path(path).name)
    if m:
        try:
            return time.mktime(time.strptime(m.group(1), "%Y-%m-%d_%H.%M.%S"))
        except (ValueError, OverflowError):
            pass
    return Path(path).stat().st_mtime


def gallery(instances):
    """[{inst, path, time, worlds}] newest first. Worlds come from the recorded sessions, so old pictures may have none."""
    out = []
    for i in instances:
        ses = sessions(i.id)
        for f in worldfiles.screenshots(i.game_dir):
            t = shot_time(f)
            ws = next((list(s["worlds"]) for s in ses if s["start"] - 5 <= t <= s["end"] + 5), [])
            out.append({"inst": i, "path": f, "time": t, "worlds": ws})
    return sorted(out, key=lambda x: -x["time"])


def filter_gallery(items, text="", inst_id=None, day_from=None, day_to=None):
    """Text matches the instance, the world or the file name. Days are datetime.date, inclusive."""
    from datetime import date
    out, q = [], text.strip().lower()
    for x in items:
        d = date.fromtimestamp(x["time"])
        if (inst_id and x["inst"].id != inst_id) or (day_from and d < day_from) or (day_to and d > day_to):
            continue
        if q and q not in " ".join([x["inst"].name, *x["worlds"], x["path"].name]).lower():
            continue
        out.append(x)
    return out
