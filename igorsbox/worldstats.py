"""The statistics Minecraft keeps of each player, in one shape for every version, and the ranking of a world (no Qt)."""
import re
from collections import Counter
from dataclasses import dataclass, field

from . import gamelang
from .advancements import folder_of, read_json
from .i18n import _tr

# until 1.12: stat.mineBlock.minecraft.stone
OLD = {"mineBlock": "mined", "craftItem": "crafted", "useItem": "used", "breakItem": "broken", "pickup": "picked_up", "drop": "dropped", "killEntity": "killed", "entityKilledBy": "killed_by"}
OLD_NAMES = {"playOneMinute": "play_time", "deaths": "deaths", "mobKills": "mob_kills", "playerKills": "player_kills", "jump": "jump", "leaveGame": "leave_game", "animalsBred": "animals_bred",
             "fishCaught": "fish_caught", "damageDealt": "damage_dealt", "damageTaken": "damage_taken", "sleepInBed": "sleep_in_bed", "tradedWithVillager": "traded_with_villager",
             "chestOpened": "open_chest", "itemEnchanted": "enchant_item", "timeSinceDeath": "time_since_death", "sneakTime": "sneak_time", "raidWin": "raid_win"}
WAYS = {"walk": _tr("On foot"), "sprint": _tr("Sprinting"), "crouch": _tr("Sneaking"), "swim": _tr("Swimming"), "walk_on_water": _tr("On water"), "walk_under_water": _tr("Under water"), "fly": _tr("Flying"),
        "aviate": _tr("With elytra"), "boat": _tr("By boat"), "horse": _tr("On a horse"), "minecart": _tr("By minecart"), "pig": _tr("On a pig"), "strider": _tr("On a strider"), "climb": _tr("Climbing"),
        "fall": _tr("Falling"), "dive": _tr("Under water"), "happy_ghast": _tr("On a happy ghast"), "nautilus": _tr("On a nautilus")}


@dataclass
class Stats:
    uuid: str = ""
    name: str = ""
    custom: Counter = field(default_factory=Counter)
    lists: dict = field(default_factory=dict)  # mined, crafted... -> Counter of ids

    def top(self, kind, n=10):
        return self.lists.get(kind, Counter()).most_common(n)

    def total(self, kind):
        return sum(self.lists.get(kind, Counter()).values())

    @property
    def ticks(self):
        return self.custom["play_time"]

    @property
    def ways(self):
        """{way: centimetres}. Falling is not a way of getting anywhere, and neither is climbing."""
        return Counter({k[:-7]: v for k, v in self.custom.items() if k.endswith("_one_cm") and k not in ("fall_one_cm", "climb_one_cm") and v > 0})

    @property
    def distance(self):
        return sum(self.ways.values())

    def add(self, other):
        self.custom.update(other.custom)
        for k, c in other.lists.items():
            self.lists.setdefault(k, Counter()).update(c)


def _snake(s):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", s).lower()


def parse(d):
    s = Stats()

    def number(v):
        v = v.get("value", 0) if isinstance(v, dict) else v  # some old ones keep more than a number
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
    if isinstance(d.get("stats"), dict):
        for kind, vals in d["stats"].items():
            if not isinstance(vals, dict):
                continue
            kind = kind.split(":")[-1]
            c = Counter({k: number(v) for k, v in vals.items()})
            if kind == "custom":
                s.custom = Counter({k.split(":")[-1]: v for k, v in c.items()})
            else:
                s.lists[kind] = c
        if "play_one_minute" in s.custom:  # 1.13 to 1.16
            s.custom["play_time"] += s.custom.pop("play_one_minute")
        return s
    for k, v in d.items():
        p = k.split(".")
        if p[0] != "stat" or len(p) < 2:
            continue
        if p[1] in OLD and len(p) > 2:
            i = ":".join((p[2], ".".join(p[3:]))) if len(p) > 3 else _snake(p[2])
            s.lists.setdefault(OLD[p[1]], Counter())[i] += number(v)
        elif p[1].endswith("OneCm"):
            way = {"dive": "walk_under_water"}.get(p[1][:-5], _snake(p[1][:-5]))
            s.custom[way + "_one_cm"] += number(v)
        else:
            s.custom[OLD_NAMES.get(p[1], _snake(p[1]))] += number(v)
    return s


def load(world, names=None):
    """[Stats] of everybody who played, the ones who played the most first."""
    out = []
    for f in folder_of(world, "stats").glob("*-*-*-*-*.json"):
        s = parse(read_json(f))
        s.uuid, s.name = f.stem, (names or {}).get(f.stem) or f.stem[:8]
        out.append(s)
    return sorted(out, key=lambda s: (-s.ticks, s.name.lower()))


def everybody(stats):
    out = Stats(name=_tr("Everybody"))
    for s in stats:
        out.add(s)
    return out


# ---------- words ----------
def number(n):
    """12345 -> 12 345, which reads the same in every language"""
    return f"{int(n):,}".replace(",", " ")


def time_text(ticks):
    m = int(ticks) // 1200
    return _tr("{} h {} min").format(number(m // 60), m % 60) if m >= 60 else _tr("{} min").format(m)


def distance_text(cm):
    return _tr("{} km").format(f"{cm / 100000:.1f}" if cm < 10_000_000 else number(cm / 100000)) if cm >= 100000 else _tr("{} m").format(int(cm) // 100)


def thing(i):
    return gamelang.name(i if ":" in i else "minecraft:" + i)


def way(w):
    return WAYS.get(w) or w.replace("_", " ").capitalize()


# what the ranking compares: key -> (title, how to get it, how to write it, emoji for Discord)
RANKS = {"time": (_tr("Time played"), lambda s: s.ticks, time_text, "⏱️"), "mined": (_tr("Blocks mined"), lambda s: s.total("mined"), number, "⛏️"),
         "kills": (_tr("Mobs killed"), lambda s: s.custom["mob_kills"], number, "⚔️"), "deaths": (_tr("Deaths"), lambda s: s.custom["deaths"], number, "💀"),
         "distance": (_tr("Distance"), lambda s: s.distance, distance_text, "🥾"), "crafted": (_tr("Items crafted"), lambda s: s.total("crafted"), number, "🔨"),
         "pvp": (_tr("Players killed"), lambda s: s.custom["player_kills"], number, "🎯")}


def rank(stats, key, n=None):
    """[(Stats, value)] from the biggest, without who has nothing."""
    get = RANKS[key][1]
    return sorted(((s, get(s)) for s in stats if get(s) > 0), key=lambda x: (-x[1], x[0].name.lower()))[:n]


def discord_text(title, stats, done=None, each=3):
    """The ranking as one message of Discord. done: {uuid: advancements}"""
    from .discord import plain
    lines = ["🏆 **" + _tr("Ranking of {}").format(plain(title)) + "**"]

    def line(emoji, what, rows):
        if rows:
            lines.append(f"{emoji} **{what}:** " + " · ".join(f"{m} {plain(n)} ({v})" for m, (n, v) in zip(("🥇", "🥈", "🥉", "4.", "5."), rows)))
    for key, (what, _g, text, emoji) in RANKS.items():
        line(emoji, what, [(s.name, text(v)) for s, v in rank(stats, key, each)])
    if done:
        names = {s.uuid: s.name for s in stats}
        line("⭐", _tr("Advancements"), [(names.get(u, u[:8]), number(v)) for u, v in sorted(done.items(), key=lambda x: -x[1])[:each] if v])
    out = lines[0]
    for x in lines[1:]:
        if len(out) + len(x) > 1900:
            break
        out += "\n" + x
    return out
