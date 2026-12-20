"""Turns simple form data into recipes, loot tables, advancements, custom items and bosses (no Qt).

Formats were checked against the official data of 1.20.6, 1.21.1, 1.21.4, 1.21.5, 1.21.11, 26.1, 26.3 and 26.4.1.
Items and bosses need item components, so they start at 1.20.5 (pack format 41)."""
import json
import re
import zlib
from pathlib import Path

from .i18n import _tr
from . import datapacks as dp

COMPONENTS, NEW_ATTR, INGREDIENT_IDS, TEXT_OBJECTS, ENTITY_PARTS, TYPED_LOOT = 41, 48, 57, 71, 107, 121
ID_RE = re.compile(r"^#?([a-z0-9_.\-]+:)?[a-z0-9_.\-/]+$")


def nid(s, tag_ok=False):
    """"Diamond Sword" or "diamond_sword" -> "minecraft:diamond_sword" ("#planks" -> "#minecraft:planks" for tags)."""
    s = (s or "").strip().lower().replace(" ", "_")
    if not ID_RE.match(s) or (s.startswith("#") and not tag_ok):
        raise ValueError(_tr("“{}” is not a valid id.").format(s or "?"))
    tag, body = ("#", s[1:]) if s.startswith("#") else ("", s)
    return tag + (body if ":" in body else "minecraft:" + body)


def slug(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


# ---------- recipes ----------
RECIPES = {"shaped": _tr("Crafting table (with a shape)"), "shapeless": _tr("Crafting table (any order)"), "smelting": _tr("Furnace"),
           "blasting": _tr("Blast furnace"), "smoking": _tr("Smoker"), "campfire_cooking": _tr("Campfire"), "stonecutting": _tr("Stonecutter")}
COOK_TIME = {"smelting": 200, "blasting": 100, "smoking": 100, "campfire_cooking": 600}


def ingredient(s, fmt):
    i = nid(s, True)
    if fmt >= INGREDIENT_IDS:
        return i
    return {"tag": i[1:]} if i.startswith("#") else {"item": i}


def result(item, count, fmt):
    return {"id" if fmt >= COMPONENTS else "item": nid(item), "count": int(count)}


def recipe(kind, inputs, item, count, fmt, xp=0.0, time=None):
    """inputs: 9 cells (left to right, "" = empty) for shaped, else a list of ingredients."""
    filled = [x for x in inputs if x and x.strip()]
    if not filled:
        raise ValueError(_tr("Add at least one ingredient."))
    if kind == "shaped":
        rows = [[(c or "").strip() for c in inputs[r * 3:r * 3 + 3]] for r in range(3)]
        while rows and not any(rows[0]):
            rows.pop(0)
        while rows and not any(rows[-1]):
            rows.pop()
        cols = [c for c in range(3) if any(r[c] for r in rows)]
        rows = [r[cols[0]:cols[-1] + 1] for r in rows]
        keys, pattern = {}, []
        for r in rows:
            line = ""
            for c in r:
                line += keys.setdefault(nid(c, True), "ABCDEFGHI"[len(keys)]) if c else " "
            pattern.append(line)
        return {"type": "minecraft:crafting_shaped", "pattern": pattern,
                "key": {v: ingredient(k, fmt) for k, v in keys.items()}, "result": result(item, count, fmt)}
    if kind == "shapeless":
        return {"type": "minecraft:crafting_shapeless", "ingredients": [ingredient(x, fmt) for x in filled], "result": result(item, count, fmt)}
    ing = ingredient(filled[0], fmt)
    if kind == "stonecutting":
        if fmt >= COMPONENTS:
            return {"type": "minecraft:stonecutting", "ingredient": ing, "result": result(item, count, fmt)}
        return {"type": "minecraft:stonecutting", "ingredient": ing, "result": nid(item), "count": int(count)}
    return {"type": f"minecraft:{kind}", "ingredient": ing, "result": {"id": nid(item)} if fmt >= COMPONENTS else nid(item),
            "experience": float(xp), "cookingtime": int(time or COOK_TIME[kind])}


# ---------- loot ----------
def _cond(obj, fmt):
    """One loot condition in the spelling of this version: "condition" became "type" in 26.3."""
    k = "type" if fmt >= TYPED_LOOT else "condition"
    return {k: obj["id"], **{a: b for a, b in obj.items() if a != "id"}}


def _func(name, fmt, **kw):
    return {"type" if fmt >= TYPED_LOOT else "function": name, **kw}


def _attach(target, fmt, conditions=(), functions=()):
    if fmt >= TYPED_LOOT:
        if conditions:
            cs = [_cond(c, fmt) for c in conditions]
            target["condition"] = cs[0] if len(cs) == 1 else {"type": "minecraft:all_of", "terms": cs}
        if functions:
            target["modifier"] = list(functions)
    else:
        if conditions:
            target["conditions"] = [_cond(c, fmt) for c in conditions]
        if functions:
            target["functions"] = list(functions)
    return target


def loot_entry(e, fmt):
    """e: {item | table, min, max, weight, components}"""
    if e.get("table"):
        out = {"type": "minecraft:loot_table", "value" if fmt >= COMPONENTS else "name": e["table"]}
    else:
        out = {"type": "minecraft:item", "name": nid(e["item"])}
    lo, hi = int(e.get("min", 1)), int(e.get("max", 1))
    lo, hi = min(lo, hi), max(lo, hi)
    fs = []
    if (lo, hi) != (1, 1):
        fs.append(_func("minecraft:set_count", fmt, count=lo if lo == hi else {"type": "minecraft:uniform", "min": lo, "max": hi}))
    if e.get("components"):
        fs.append(_func("minecraft:set_components", fmt, components=e["components"]))
    if int(e.get("weight", 1)) != 1:
        out["weight"] = int(e["weight"])
    return _attach(out, fmt, functions=fs)


LOOT_TYPES = {"entity": _tr("Mob drops"), "chest": _tr("Chest"), "block": _tr("Block"), "generic": _tr("Generic (for /loot)")}


def loot_table(entries, fmt, kind="entity", each=True, rolls=1, by_player=False):
    """each=True: every item has its own chance (e["chance"], 0-100). each=False: `rolls` draws using the weights."""
    if not entries:
        raise ValueError(_tr("Add at least one item."))
    extra = [{"id": "minecraft:killed_by_player"}] if by_player and kind == "entity" else []
    pools = []
    if each:
        for e in entries:
            ch = float(e.get("chance", 100)) / 100
            cs = list(extra) + ([{"id": "minecraft:random_chance", "chance": round(ch, 5)}] if ch < 1 else [])
            pools.append(_attach({"rolls": 1, "entries": [loot_entry({**e, "weight": 1}, fmt)]}, fmt, cs))
    else:
        pools.append(_attach({"rolls": int(rolls), "entries": [loot_entry(e, fmt) for e in entries]}, fmt, extra))
    return {"type": f"minecraft:{kind}", "pools": pools}


# ---------- advancements ----------
TRIGGERS = {"have_item": _tr("Have an item in the inventory"), "kill": _tr("Kill a mob"), "eat": _tr("Eat or drink an item"),
            "join": _tr("Enter the world (first second)"), "manual": _tr("Only by command or function")}


def advancement(title, desc, icon, trigger, target, fmt, frame="task", parent="", hidden=False, chat=True, xp=0, function=""):
    if not title.strip():
        raise ValueError(_tr("Give it a title."))
    if trigger == "have_item":
        c = {"trigger": "minecraft:inventory_changed", "conditions": {"items": [{"items": nid(target, True)} if fmt >= COMPONENTS
             else ({"tag": nid(target, True)[1:]} if nid(target, True).startswith("#") else {"items": [nid(target)]})]}}
    elif trigger == "kill":
        if fmt >= TYPED_LOOT:
            ent = {"type": "minecraft:entity_properties", "entity": "this", "predicate": {"minecraft:entity_type": nid(target, True)}}
        else:
            kind = "minecraft:entity_type" if fmt >= ENTITY_PARTS else "type"  # renamed in 26.2
            ent = [{"condition": "minecraft:entity_properties", "entity": "this", "predicate": {kind: nid(target, True)}}]
        c = {"trigger": "minecraft:player_killed_entity", "conditions": {"entity": ent}}
    elif trigger == "eat":
        c = {"trigger": "minecraft:consume_item", "conditions": {"item": {"items": nid(target)} if fmt >= COMPONENTS else {"items": [nid(target)]}}}
    else:
        c = {"trigger": "minecraft:tick" if trigger == "join" else "minecraft:impossible"}
    d = {"icon": {"id" if fmt >= COMPONENTS else "item": nid(icon)}, "title": title.strip(), "description": desc.strip(), "frame": frame,
         "show_toast": True, "announce_to_chat": bool(chat), "hidden": bool(hidden)}
    out = {}
    if parent.strip():
        out["parent"] = nid(parent)
    else:  # a tab of its own needs a background
        d["background"] = "minecraft:gui/advancements/backgrounds/stone" if fmt >= TEXT_OBJECTS else "minecraft:textures/gui/advancements/backgrounds/stone.png"
    out.update(display=d, criteria={"done": c})
    rw = {}
    if int(xp):
        rw["experience"] = int(xp)
    if function.strip():
        rw["function"] = nid(function)
    if rw:
        out["rewards"] = rw
    return out


# ---------- SNBT ----------
class F(float):
    """A float that is written with the f suffix in SNBT."""


class B(int):
    """A byte (1b)."""


def snbt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, F):
        return f"{float(v):g}f"
    if isinstance(v, B):
        return f"{int(v)}b"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, dict):
        return "{" + ",".join(f"{k if re.fullmatch(r'[A-Za-z0-9_]+', k) else json.dumps(k)}:{snbt(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(snbt(x) for x in v) + "]"
    s = str(v).replace("\n", " ").replace("\r", " ")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def text(s, fmt, color="", italic=None, bold=False):
    """Text component: an object from 1.21.5, a JSON string inside NBT before that."""
    t = {"text": (s or "").replace("\n", " ")}
    if color:
        t["color"] = color
    if italic is not None:
        t["italic"] = italic
    if bold:
        t["bold"] = True
    return t if fmt >= TEXT_OBJECTS else json.dumps(t, ensure_ascii=False)


def need_components(fmt):
    if fmt < COMPONENTS:
        raise ValueError(_tr("Items and bosses need Minecraft 1.20.5 or newer (pack format 41+). This datapack is format {}.").format(fmt))


def attr_id(name, fmt):
    return "minecraft:" + (name if fmt >= INGREDIENT_IDS else "generic." + name)


# ---------- custom items ----------
def item_components(spec, ns, fmt):
    """spec: {id, name, color, lore[], enchants{}, damage, speed, unbreakable, glint} -> component dict (also valid as JSON)."""
    need_components(fmt)
    c = {"minecraft:custom_name": text(spec["name"], fmt, spec.get("color") or "white", italic=False, bold=bool(spec.get("bold")))}
    lore = [x for x in spec.get("lore", []) if x.strip()]
    if lore:
        c["minecraft:lore"] = [text(x, fmt, "gray", italic=False) for x in lore]
    ench = {nid(k): int(v) for k, v in (spec.get("enchants") or {}).items() if int(v) > 0}
    if ench:
        c["minecraft:enchantments"] = ench
    if spec.get("unbreakable"):
        c["minecraft:unbreakable"] = {}
    if spec.get("glint"):
        c["minecraft:enchantment_glint_override"] = True
    mods = []
    for key, attr, base in (("damage", "attack_damage", 1.0), ("speed", "attack_speed", 4.0)):
        if spec.get(key):
            m = {"type": attr_id(attr, fmt), "amount": round(float(spec[key]) - base, 3), "operation": "add_value", "slot": "mainhand"}
            if fmt >= NEW_ATTR:
                m["id"] = f"minecraft:base_{attr}"  # the ids vanilla weapons use, so the tooltip shows the real total
            else:  # 1.20.5/6 still want a uuid
                n = zlib.crc32(f"{ns}:{spec['id']}:{attr}".encode())
                m["uuid"], m["name"] = [1, 2, 3, n & 0x7FFFFFFF], f"{ns}.{spec['id']}.{attr}"
            mods.append(m)
    if mods:
        c["minecraft:attribute_modifiers"] = mods if fmt >= TEXT_OBJECTS else {"modifiers": mods}
    c["minecraft:custom_data"] = {"ib_item": f"{ns}:{spec['id']}"}
    return c


def _snbt_component(name, v):
    s = snbt(v)
    if name == "minecraft:attribute_modifiers":  # uuid is an int array
        s = re.sub(r"uuid:\[(\d)", r"uuid:[I;\1", s)
    return f"{name.removeprefix('minecraft:')}={s}"


def item_string(base, comps):
    return nid(base) + "[" + ",".join(_snbt_component(k, v) for k, v in comps.items()) + "]"


def item_files(spec, ns, fmt):
    """{relative path: text} of a custom item, plus the function ids for the load/tick tags."""
    dp.check_names(ns, spec["id"])
    comps = item_components(spec, ns, fmt)
    iid, base = spec["id"], nid(spec["base"])
    out = {dp.rel_path("function", ns, f"give/{iid}", fmt): f"# {spec['name']}: /function {ns}:give/{iid}\ngive @s {item_string(base, comps)} 1\n",
           dp.rel_path("loot_table", ns, f"items/{iid}", fmt): dump(loot_table([{"item": base, "components": comps}], fmt, "generic"))}
    tick = []
    held = [(nid(e), max(0, int(a) - 1)) for e, a in spec.get("held", []) if e]
    if held:
        lines = [f"# {spec['name']}: effects while it is in the main hand"]
        sel = f'@a[nbt={{SelectedItem:{{components:{{"minecraft:custom_data":{{ib_item:"{ns}:{iid}"}}}}}}}}]'
        for e, amp in held:
            lines.append(f"effect give {sel} {e} {15 if e.endswith('night_vision') else 2} {amp} true")
        out[dp.rel_path("function", ns, f"held/{iid}", fmt)] = "\n".join(lines) + "\n"
        tick.append(f"{ns}:held/{iid}")
    return out, [], tick


# ---------- bosses ----------
ATTACKS = {"lightning": _tr("Lightning on the nearest player"), "minions": _tr("Summon helpers"), "shockwave": _tr("Shockwave (damage around it)"),
           "effect": _tr("Bad effect on players nearby"), "teleport": _tr("Teleport to a player"), "heal": _tr("Heal itself")}
BAR_COLORS = ("red", "purple", "blue", "green", "yellow", "pink", "white")


def boss_files(b, ns, fmt):
    """b: {id, name, color, entity, health, damage, armor, speed, scale, weapon, helmet, bar, range,
           attacks: [{kind, every, power, value}], drops: [loot entries], announce}"""
    need_components(fmt)
    bid = b["id"]
    dp.check_names(ns, bid)
    tag, obj = f"ib.{ns}.{bid}", "ib_" + format(zlib.crc32(f"{ns}:{bid}".encode()), "08x")
    ent, hp, rng = nid(b["entity"]), max(1, min(1024, int(b["health"]))), int(b.get("range") or 32)
    me, base = f"@e[type={ent},tag={tag}]", f"boss/{bid}"
    near = "gamemode=!creative,gamemode=!spectator"
    fn = lambda name: dp.rel_path("function", ns, f"{base}/{name}", fmt)  # noqa: E731
    attrs = [("max_health", float(hp)), ("follow_range", float(max(rng, 32)))]
    for key in ("damage", "armor", "speed", "scale"):
        if b.get(key):
            attrs.append(({"damage": "attack_damage", "armor": "armor", "speed": "movement_speed", "scale": "scale"}[key], float(b[key])))
    nbt = {"Tags": [tag, "ib.boss"], "CustomName": text(b["name"], fmt, b.get("color") or "red", bold=True), "CustomNameVisible": B(1),
           "PersistenceRequired": B(1), "Health": F(hp), "DeathLootTable": f"{ns}:{base}"}
    if fmt >= NEW_ATTR:
        nbt["attributes"] = [{"id": attr_id(k, fmt), "base": v} for k, v in attrs]
    else:
        nbt["Attributes"] = [{"Name": attr_id(k, fmt), "Base": v} for k, v in attrs]
    gear = {"mainhand": b.get("weapon"), "head": b.get("helmet")}
    gear = {k: {"id": nid(v), "count": 1} for k, v in gear.items() if v and v.strip()}
    if gear and fmt >= TEXT_OBJECTS:
        nbt["equipment"], nbt["drop_chances"] = gear, {k: F(0) for k in gear}
    elif gear:
        nbt["HandItems"], nbt["HandDropChances"] = [gear.get("mainhand", {}), {}], [F(0), F(0)]
        nbt["ArmorItems"], nbt["ArmorDropChances"] = [{}, {}, {}, gear.get("head", {})], [F(0)] * 4
    title = text(b["name"], TEXT_OBJECTS, b.get("color") or "red", bold=True)
    jtitle = json.dumps(title, ensure_ascii=False)
    out, consts, main = {}, [], []
    attacks = [a for a in b.get("attacks", []) if a.get("kind") in ATTACKS]
    for n, a in enumerate(attacks, 1):
        ticks, pw = max(20, int(float(a.get("every") or 10) * 20)), max(1, int(a.get("power") or 1))
        consts.append(f"scoreboard players set #c{n} {obj} {ticks}")
        main += [f"scoreboard players operation #m {obj} = @s {obj}", f"scoreboard players operation #m {obj} %= #c{n} {obj}",
                 f"execute if score #m {obj} matches 0 if entity @a[distance=..{rng},{near}] run function {ns}:{base}/attack_{n}"]
        k, head = a["kind"], f"# {ATTACKS[a['kind']]}\n"
        if k == "lightning":
            body = f"execute at @p[distance=..{rng},{near}] run summon minecraft:lightning_bolt ~ ~ ~\n" * min(pw, 5)
        elif k == "minions":
            mob, mt = nid(a.get("value") or "zombie"), f"{tag}.minion"
            body = (f"execute store result score #n {obj} if entity @e[tag={mt},distance=..64]\n"
                    f"execute if score #n {obj} matches {min(pw, 10) * 3}.. run return 0\n")
            for i in range(min(pw, 10)):
                x, z = ((2, 0), (-2, 0), (0, 2), (0, -2), (2, 2), (-2, -2), (2, -2), (-2, 2), (3, 0), (-3, 0))[i]
                body += f"summon {mob} ~{x or ''} ~ ~{z or ''} {{Tags:[{snbt(mt)}]}}\n"
            body += "playsound minecraft:entity.evoker.prepare_summon hostile @a ~ ~ ~ 1 1\n"
        elif k == "shockwave":
            body = ("particle minecraft:explosion ~ ~0.5 ~ 2 0.3 2 0 20\nplaysound minecraft:entity.generic.explode hostile @a ~ ~ ~ 1 0.8\n"
                    f"execute as @a[distance=..6,{near}] run damage @s {pw} minecraft:mob_attack by @e[type={ent},tag={tag},sort=nearest,limit=1]\n")
        elif k == "effect":
            body = f"effect give @a[distance=..{min(rng, 16)},{near}] {nid(a.get('value') or 'slowness')} {min(60, 3 + pw)} {min(pw - 1, 4)}\n"
        elif k == "teleport":
            body = (f"tp @s @p[distance=..{rng},{near}]\nexecute at @s run particle minecraft:portal ~ ~1 ~ 0.5 1 0.5 0.5 60\n"
                    "execute at @s run playsound minecraft:entity.enderman.teleport hostile @a ~ ~ ~ 1 0.7\n")
        else:
            body = (f"execute store result score #h {obj} run data get entity @s Health\nscoreboard players add #h {obj} {pw}\n"
                    f"execute if score #h {obj} matches {hp}.. run scoreboard players set #h {obj} {hp}\n"
                    f"execute store result entity @s Health float 1 run scoreboard players get #h {obj}\n"
                    "particle minecraft:heart ~ ~1.5 ~ 0.6 0.6 0.6 0 10\n")
        out[fn(f"attack_{n}")] = head + body
    out[fn("load")] = "\n".join([f"# {b['name']}", f"scoreboard objectives add {obj} dummy", *consts, f"bossbar add {ns}:{bid} {jtitle}",
                                 f"bossbar set {ns}:{bid} color {b.get('bar') or 'red'}", f"bossbar set {ns}:{bid} max {hp}",
                                 f"bossbar set {ns}:{bid} visible false"]) + "\n"
    out[fn("tick")] = (f"execute as {me} at @s run function {ns}:{base}/main\n"
                       f"execute unless entity {me} run bossbar set {ns}:{bid} visible false\n")
    out[fn("main")] = "\n".join([f"scoreboard players add @s {obj} 1",
                                 f"execute store result bossbar {ns}:{bid} value run data get entity @s Health",
                                 f"bossbar set {ns}:{bid} players @a[distance=..{max(48, rng)}]", *main]) + "\n"
    ann = f"tellraw @a[distance=..64] {json.dumps({'text': b['announce'], 'color': b.get('color') or 'red'}, ensure_ascii=False)}\n" if b.get("announce", "").strip() else ""
    out[fn("summon")] = (f"# /function {ns}:{base}/summon\nsummon {ent} ~ ~ ~ {snbt(nbt)}\nbossbar set {ns}:{bid} visible true\n"
                         f"playsound minecraft:entity.wither.spawn hostile @a ~ ~ ~ 1 1\n{ann}")
    out[fn("remove")] = f"# Removes the boss and its helpers without drops\ntp {me} ~ -1000 ~\nkill @e[tag={tag}.minion]\nkill {me}\nbossbar set {ns}:{bid} visible false\n"
    drops = b.get("drops") or []
    out[dp.rel_path("loot_table", ns, base, fmt)] = dump(loot_table(drops, fmt, "entity") if drops else {"type": "minecraft:entity", "pools": []})
    return out, [f"{ns}:{base}/load"], [f"{ns}:{base}/tick"]


# ---------- writing ----------
def existing(root, files):
    return [r for r in files if (Path(root) / r).exists()]


def register(root, fmt, which, ids):
    """Add functions to the load or tick tag without touching what is already there."""
    if not ids:
        return None
    f = Path(root) / "data" / "minecraft" / dp.folder("tag_function", fmt) / f"{which}.json"
    data = {"values": []}
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            have = [v.get("id") if isinstance(v, dict) else v for v in data.setdefault("values", [])]
        except Exception:  # noqa: BLE001
            raise ValueError(_tr("{} has a JSON error. Fix it first; nothing was written.").format(f.relative_to(root).as_posix())) from None
    else:
        have = []
    new = [i for i in ids if i not in have]
    return (f, dump({**data, "values": data["values"] + new})) if new else None


def write(root, fmt, files, load=(), tick=()):
    """Write everything, or nothing when a tag file is broken. Returns the written paths."""
    root = Path(root)
    tags = [t for t in (register(root, fmt, "load", list(load)), register(root, fmt, "tick", list(tick))) if t]
    made = []
    for rel, txt in [*((root / r, t) for r, t in files.items()), *tags]:
        rel.parent.mkdir(parents=True, exist_ok=True)
        rel.write_bytes(txt) if isinstance(txt, bytes) else rel.write_text(txt, encoding="utf-8")
        made.append(rel)
    return made
