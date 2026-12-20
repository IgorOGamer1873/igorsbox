"""More datapack creators: enchantments, villager trades, dialogs, structures and biomes (no Qt).

The formats were read from the official data of each version (1.21.1 to 26.4.1) and everything made here was opened by real servers
(tests/test_minecraft_more.py). Each maker returns ({relative path: text or bytes}, functions for load, functions for tick)."""
import gzip
import json
import re
import zlib
from pathlib import Path

from .i18n import _tr
from . import cmdtree, datapacks as dp, snbt
from .dpbuild import COMPONENTS, INGREDIENT_IDS, TEXT_OBJECTS, TYPED_LOOT, dump, nid

ENCHANT_FILES, DIALOGS, TRADE_FILES, BIOME_ATTRIBUTES, HEX_FOLDER = 48, 80, 101, 94, 45


def need(fmt, at, what, version):
    if fmt < at:
        raise ValueError(_tr("{} need Minecraft {} or newer (pack format {}+). This datapack is format {}.").format(what, version, at, fmt))


def in_tag(root, rel, ids):
    """Text of a tag file with these ids added to what it already has."""
    f = Path(root) / rel
    data = {"values": []}
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            have = [v.get("id") if isinstance(v, dict) else v for v in data.setdefault("values", [])]
        except Exception:  # noqa: BLE001
            raise ValueError(_tr("{} has a JSON error. Fix it first; nothing was written.").format(rel)) from None
    else:
        have = []
    return dump({**data, "values": data["values"] + [i for i in ids if i not in have]})


def colored(s, color=""):
    return {"text": s.strip(), **({"color": color} if color else {})}


# ---------- enchantments ----------
ITEMS = {"sharp_weapon": _tr("Swords and axes"), "sword": _tr("Swords"), "mining": _tr("Tools that mine"), "bow": _tr("Bows"), "crossbow": _tr("Crossbows"),
         "trident": _tr("Tridents"), "mace": _tr("Maces"), "armor": _tr("Any armour"), "head_armor": _tr("Helmets"), "chest_armor": _tr("Chestplates"), "leg_armor": _tr("Leggings"),
         "foot_armor": _tr("Boots"), "fishing": _tr("Fishing rods"), "durability": _tr("Anything that wears out")}
EFFECTS = {"damage": _tr("More damage"), "protection": _tr("Less damage taken"), "burn": _tr("Sets on fire who you hit (seconds)"), "potion": _tr("Puts an effect on who you hit"),
           "lifesteal": _tr("Heals you when you hit"), "lightning": _tr("Calls lightning when you hit (chance %)"), "speed": _tr("Walks faster (%)"), "health": _tr("More life (hearts)"),
           "mining": _tr("Mines faster (%)"), "jump": _tr("Jumps higher (%)"), "function": _tr("Runs a function on who you hit")}
RARITY = {"10": _tr("Common"), "5": _tr("Uncommon"), "2": _tr("Rare"), "1": _tr("Very rare")}


def _level(base):
    """A number that grows the same amount at each level."""
    return {"type": "minecraft:linear", "base": base, "per_level_above_first": base}


def _when(fmt, name, **kw):
    return {"type" if fmt >= TYPED_LOOT else "condition": f"minecraft:{name}", **kw}


def _attr(name, fmt):
    old = {"block_break_speed": "player.block_break_speed"}
    return "minecraft:" + (name if fmt >= INGREDIENT_IDS else old.get(name, "generic." + name))


def enchantment(e, ns, fmt):
    """e: {id, name, color, items, levels, rarity, effects: [{kind, power, value}]}"""
    need(fmt, ENCHANT_FILES, _tr("Enchantments"), "1.21")
    if not e["name"].strip():
        raise ValueError(_tr("Give it a name."))
    if not e["effects"]:
        raise ValueError(_tr("Add at least one thing that it does."))
    eff = {}

    def hit(effect, affected="victim", req=None):
        direct = _when(fmt, "damage_source_properties", predicate={"is_direct": True})
        row = {"enchanted": "attacker", "affected": affected, "effect": effect}
        if e["items"] not in ("bow", "crossbow"):  # an arrow is never a direct hit
            row["requirements"] = _when(fmt, "all_of", terms=[direct, req]) if req else direct
        elif req:
            row["requirements"] = req
        eff.setdefault("minecraft:post_attack", []).append(row)

    for n, x in enumerate(e["effects"]):
        k, p = x["kind"], float(x["power"])
        if k in ("damage", "protection"):
            eff.setdefault("minecraft:damage" if k == "damage" else "minecraft:damage_protection", []).append({"effect": {"type": "minecraft:add", "value": _level(p)}})
        elif k == "burn":
            hit({"type": "minecraft:ignite", "duration": _level(p)})
        elif k in ("potion", "lifesteal"):
            which = nid(x["value"] or "poison") if k == "potion" else "minecraft:instant_health"
            secs = p if k == "potion" and not which.startswith("minecraft:instant_") else 0.05
            hit({"type": "minecraft:apply_mob_effect", "to_apply": which, "min_duration": secs, "max_duration": secs, "min_amplifier": _steps(0 if k == "potion" else max(0, p - 1)),
                 "max_amplifier": _steps(0 if k == "potion" else max(0, p - 1))}, "victim" if k == "potion" else "attacker")
        elif k == "lightning":
            chance = {"type": "minecraft:enchantment_level", "amount": _level(round(min(p, 100) / 100, 4))}
            hit({"type": "minecraft:summon_entity", "entity": "minecraft:lightning_bolt"}, req=_when(fmt, "random_chance", chance=chance))
        elif k == "function":
            if not x["value"].strip():
                raise ValueError(_tr("Type which function it runs, like my_pack:my_function."))
            hit({"type": "minecraft:run_function", "function": nid(x["value"])})
        else:
            attr, amount, op = {"speed": ("movement_speed", p / 100, "add_multiplied_base"), "health": ("max_health", p * 2, "add_value"),
                                "mining": ("block_break_speed", p / 100, "add_multiplied_base"), "jump": ("jump_strength", p / 100, "add_multiplied_base")}[k]
            eff.setdefault("minecraft:attributes", []).append({"id": f"{ns}:enchantment.{e['id'].replace('/', '.')}.{n}", "attribute": _attr(attr, fmt), "amount": _level(round(amount, 4)), "operation": op})
    armor = e["items"] in ("armor", "head_armor", "chest_armor", "leg_armor", "foot_armor")
    slot = {"head_armor": "head", "chest_armor": "chest", "leg_armor": "legs", "foot_armor": "feet"}.get(e["items"], "armor" if armor else "any" if e["items"] == "durability" else "mainhand")
    group = "melee_weapon" if e["items"] == "sword" and fmt >= BIOME_ATTRIBUTES else e["items"]  # the tag for swords changed name in 1.21.11
    return {"description": colored(e["name"], e.get("color", "")), "supported_items": f"#minecraft:enchantable/{group}", "weight": int(e.get("rarity", 10)),
            "max_level": int(e["levels"]), "min_cost": {"base": 5, "per_level_above_first": 8}, "max_cost": {"base": 30, "per_level_above_first": 8}, "anvil_cost": 2,
            "slots": [slot], "effects": eff}


def _steps(first):
    """Level I is the first value, and each level adds one."""
    return {"type": "minecraft:linear", "base": float(first), "per_level_above_first": 1.0}


def enchantment_files(e, ns, fmt, root, table=True, trades=False):
    body = enchantment(e, ns, fmt)
    fid = f"{ns}:{e['id']}"
    book = {"minecraft:stored_enchantments": {fid: snbt.Num(int(e["levels"]))} if fmt >= TEXT_OBJECTS else {"levels": {fid: snbt.Num(int(e["levels"]))}}}
    out = {f"data/{ns}/enchantment/{e['id']}.json": dump(body),
           dp.rel_path("function", ns, f"book/{e['id']}", fmt): f"# {e['name'].strip()}: /function {ns}:book/{e['id']}\ngive @s {snbt.item_text('minecraft:enchanted_book', book)}\n"}
    for on, tags in ((table, ("in_enchanting_table",)), (trades, ("tradeable", "on_random_loot"))):
        for t in tags if on else ():
            rel = f"data/minecraft/tags/enchantment/{t}.json"
            out[rel] = in_tag(root, rel, [fid])
    return out, [], []


# ---------- trades ----------
PROFESSIONS = {"farmer": _tr("Farmer"), "librarian": _tr("Librarian"), "cleric": _tr("Cleric"), "armorer": _tr("Armorer"), "weaponsmith": _tr("Weaponsmith"), "toolsmith": _tr("Toolsmith"),
               "butcher": _tr("Butcher"), "fisherman": _tr("Fisherman"), "fletcher": _tr("Fletcher"), "leatherworker": _tr("Leatherworker"), "mason": _tr("Mason"),
               "shepherd": _tr("Shepherd"), "cartographer": _tr("Cartographer")}


def custom_item(root, rid, fmt):
    """An item made by the item creator (ns:items/name): what its give function gives. -> (id, {component: value})"""
    ns, _, path = rid.partition(":")
    f = Path(root) / dp.rel_path("function", ns, "give/" + path.removeprefix("items/"), fmt)
    try:
        line = next(x for x in f.read_text(encoding="utf-8").split("\n") if x.startswith("give @s "))
    except (OSError, StopIteration):
        raise ValueError(_tr("The function that gives {} was not found.").format(rid)) from None
    tok = cmdtree.spans(line)[2][0]
    base, comps, _gone = snbt.item_parts(tok, fmt >= TEXT_OBJECTS)
    return base, comps


def _stack(root, name, count, fmt, custom):
    """(id, components) of what the person typed; names that start with the star are items of the datapack."""
    if custom and name.startswith(custom):
        return (*custom_item(root, name[len(custom):], fmt), int(count))
    return nid(name), {}, int(count)


def trade_files(t, ns, fmt, root, star=""):
    """t: {id, where: "all" | "own", profession, level, name, still, trades: [{want, want_n, want2, want2_n, give, give_n, uses, xp}]}"""
    if t["where"] == "all":
        need(fmt, TRADE_FILES, _tr("Trades for every villager"), "26.1")
    else:
        need(fmt, COMPONENTS, _tr("Villagers with trades"), "1.20.5")
    rows = [r for r in t["trades"] if r["want"] and r["give"]]
    if not rows:
        raise ValueError(_tr("Add at least one trade, with what is asked and what is given."))
    stacks = [(_stack(root, r["want"], r["want_n"], fmt, star), _stack(root, r["want2"], r["want2_n"], fmt, star) if r["want2"] else None, _stack(root, r["give"], r["give_n"], fmt, star), r) for r in rows]
    if t["where"] == "all":
        def side(s):
            return {"id": s[0], **({"count": s[2]} if s[2] != 1 else {}), **({"components": {k if ":" in k else "minecraft:" + k: snbt.to_json(v) for k, v in s[1].items()}} if s[1] else {})}

        out, ids = {}, []
        for n, (a, b, g, r) in enumerate(stacks, 1):
            name = t["id"] if len(stacks) == 1 else f"{t['id']}_{n}"
            body = {"wants": side(a), **({"additional_wants": side(b)} if b else {}), "gives": side(g), "max_uses": int(r["uses"]), "reputation_discount": 0.05, "xp": int(r["xp"])}
            out[f"data/{ns}/villager_trade/{name}.json"] = dump(body)
            ids.append(f"{ns}:{name}")
        rel = f"data/minecraft/tags/villager_trade/{t['profession']}/level_{int(t['level'])}.json"
        out[rel] = in_tag(root, rel, ids)
        return out, [], []

    def nbt(s):
        return {"id": s[0], "count": snbt.Num(s[2]), **({"components": {k if ":" in k else "minecraft:" + k: v for k, v in s[1].items()}} if s[1] else {})}

    recipes = [{"buy": nbt(a), **({"buyB": nbt(b)} if b else {}), "sell": nbt(g), "maxUses": snbt.Num(int(r["uses"])), "xp": snbt.Num(int(r["xp"])), "rewardExp": snbt.Num(1, "b"), "priceMultiplier": snbt.Num(0, "f")}
               for a, b, g, r in stacks]
    name = colored(t["name"], "gold") if t["name"].strip() else None
    data = {"Tags": ["ib.merchant", f"ib.{ns}.{t['id'].replace('/', '.')}"], "VillagerData": {"profession": f"minecraft:{t['profession']}", "level": snbt.Num(5), "type": "minecraft:plains"},
            "Offers": {"Recipes": recipes}, "PersistenceRequired": snbt.Num(1, "b"), "Invulnerable": snbt.Num(1, "b")}
    if name:
        data["CustomName"] = name if fmt >= TEXT_OBJECTS else json.dumps(name, ensure_ascii=False)
        data["CustomNameVisible"] = snbt.Num(1, "b")
    if t["still"]:
        data["NoAI"] = snbt.Num(1, "b")
    fn = dp.rel_path("function", ns, f"merchant/{t['id']}", fmt)
    return {fn: f"# /function {ns}:merchant/{t['id']}\nsummon minecraft:villager ~ ~ ~ {snbt.dumps(data)}\n"}, [], []


# ---------- dialogs ----------
BUTTONS = {"function": _tr("Run a function"), "url": _tr("Open a site"), "copy": _tr("Copy a text"), "close": _tr("Only close")}


def dialog_files(d, ns, fmt, root, pause=False):
    """d: {id, title, lines, columns, buttons: [{label, kind, value}]}. The buttons use /trigger, so they also work for who is not an operator."""
    need(fmt, DIALOGS, _tr("Dialogs"), "1.21.6")
    if not d["title"].strip():
        raise ValueError(_tr("Give it a title."))
    did, fid = d["id"], f"{ns}:{d['id']}"
    obj = "ib_" + format(zlib.crc32(fid.encode()), "08x")
    actions, runs = [], []
    for b in d["buttons"]:
        if not b["label"].strip():
            continue
        row = {"label": {"text": b["label"].strip()}}
        if b["kind"] != "close" and not b["value"].strip():
            raise ValueError(_tr("The button “{}” needs something in the last column.").format(b["label"]))
        if b["kind"] == "function":
            runs.append(nid(b["value"], True))
            row["action"] = {"type": "minecraft:run_command", "command": f"trigger {obj} set {len(runs)}"}
        elif b["kind"] == "url":
            if not re.match(r"https?://[^\s]+$", b["value"].strip()):
                raise ValueError(_tr("A site starts with https://"))
            row["action"] = {"type": "minecraft:open_url", "url": b["value"].strip()}
        elif b["kind"] == "copy":
            row["action"] = {"type": "minecraft:copy_to_clipboard", "value": b["value"]}
        actions.append(row)
    body = [{"type": "minecraft:plain_message", "contents": {"text": x.strip()}, "width": 300} for x in d["lines"] if x.strip()]
    head = {"title": {"text": d["title"].strip()}, **({"body": body} if body else {}), "can_close_with_escape": True, "after_action": "close"}
    if len(actions) <= 1:
        out = {"type": "minecraft:notice", **head, **({"action": actions[0]} if actions else {})}
    elif len(actions) == 2:
        out = {"type": "minecraft:confirmation", **head, "yes": actions[0], "no": actions[1]}
    else:
        out = {"type": "minecraft:multi_action", **head, "actions": actions, "columns": int(d.get("columns", 1))}
    files = {f"data/{ns}/dialog/{did}.json": dump(out),
             dp.rel_path("function", ns, f"dialog/{did}/open", fmt): f"# /function {ns}:dialog/{did}/open   (for another player: /dialog show <player> {fid})\ndialog show @s {fid}\n"}
    load, tick = [], []
    if runs:
        files[dp.rel_path("function", ns, f"dialog/{did}/load", fmt)] = f"# The buttons of {fid} write a number here\nscoreboard objectives add {obj} trigger\n"
        files[dp.rel_path("function", ns, f"dialog/{did}/tick", fmt)] = "\n".join(
            ["# Runs what the button asked for, as who pressed it"] + [f"execute as @a[scores={{{obj}={n}}}] at @s run function {f}" for n, f in enumerate(runs, 1)]
            + [f"scoreboard players reset @a[scores={{{obj}=1..}}] {obj}", f"scoreboard players enable @a {obj}"]) + "\n"
        load, tick = [f"{ns}:dialog/{did}/load"], [f"{ns}:dialog/{did}/tick"]
    if pause:
        rel = "data/minecraft/tags/dialog/pause_screen_additions.json"
        files[rel] = in_tag(root, rel, [fid])
    return files, load, tick


# ---------- structures ----------
PLACES = {"#minecraft:is_overworld": _tr("Anywhere in the Overworld"), "#minecraft:is_forest": _tr("Forests"), "#minecraft:is_taiga": _tr("Taigas"), "#minecraft:is_jungle": _tr("Jungles"),
          "#minecraft:is_savanna": _tr("Savannas"), "#minecraft:is_mountain": _tr("Mountains"), "#minecraft:is_ocean": _tr("Oceans"), "#minecraft:is_beach": _tr("Beaches"),
          "minecraft:plains": _tr("Plains"), "minecraft:desert": _tr("Desert"), "minecraft:swamp": _tr("Swamp"), "#minecraft:is_nether": _tr("Nether"), "#minecraft:is_end": _tr("The End")}
HOW_OFTEN = {"12": _tr("Very common"), "24": _tr("Common"), "40": _tr("Like a village"), "80": _tr("Rare"), "200": _tr("Very rare")}


def read_structure(path):
    """(size, number of the version that saved it, gzip bytes) of a .nbt file from a structure block."""
    from .worldfiles import read_nbt
    raw = Path(path).read_bytes()
    try:
        data = read_nbt(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        size = [int(x) for x in data["size"]]
        assert len(size) == 3 and ("palette" in data or "palettes" in data)
    except Exception:  # noqa: BLE001
        raise ValueError(_tr("{} is not a structure saved by a structure block.").format(Path(path).name)) from None
    return size, int(data.get("DataVersion", 0)), raw if raw[:2] == b"\x1f\x8b" else gzip.compress(raw)


def structure_files(s, ns, fmt, blobs):
    """s: {id, biomes: [ids or one #tag], spacing, under, low, high, air}. blobs: the .nbt files, one is drawn each time."""
    need(fmt, 15, _tr("Structures"), "1.20")
    if not blobs:
        raise ValueError(_tr("Choose the .nbt file that the structure block saved."))
    if not s["biomes"]:
        raise ValueError(_tr("Choose where it appears."))
    sid, fid = s["id"], f"{ns}:{s['id']}"
    folder = "structure" if fmt >= HEX_FOLDER else "structures"
    files, elements = {}, []
    for n, blob in enumerate(blobs, 1):
        name = sid if len(blobs) == 1 else f"{sid}_{n}"
        files[f"data/{ns}/{folder}/{name}.nbt"] = blob
        elements.append({"weight": 1, "element": {"element_type": "minecraft:single_pool_element" if s["air"] else "minecraft:legacy_single_pool_element", "location": f"{ns}:{name}",
                                                  "processors": "minecraft:empty", "projection": "rigid"}})
    spacing = int(s["spacing"])
    body = {"type": "minecraft:jigsaw", "biomes": s["biomes"][0] if len(s["biomes"]) == 1 else s["biomes"], "step": "underground_structures" if s["under"] else "surface_structures",
            "spawn_overrides": {}, "terrain_adaptation": "bury" if s["under"] else "beard_thin", "start_pool": fid, "size": 1, "max_distance_from_center": 80, "use_expansion_hack": False}
    if s["under"]:
        lo, hi = sorted((int(s["low"]), int(s["high"])))
        body["start_height"] = {"type": "minecraft:uniform", "min_inclusive": {"absolute": lo}, "max_inclusive": {"absolute": hi}}
    else:
        body.update(start_height={"absolute": 0}, project_start_to_heightmap="WORLD_SURFACE_WG")
    files[f"data/{ns}/worldgen/structure/{sid}.json"] = dump(body)
    files[f"data/{ns}/worldgen/template_pool/{sid}.json"] = dump({"fallback": "minecraft:empty", "elements": elements})
    files[f"data/{ns}/worldgen/structure_set/{sid}.json"] = dump({"structures": [{"structure": fid, "weight": 1}], "placement": {
        "type": "minecraft:random_spread", "spacing": spacing, "separation": max(1, spacing // 2), "salt": zlib.crc32(fid.encode()) & 0x7FFFFFFF}})
    # what "locate" answers is not shown when a function runs it, so the function writes the command for the person to press
    cmd, new = f"/locate structure {fid}", fmt >= TEXT_OBJECTS
    say = {"text": f"[{cmd}]", "color": "green", "underlined": True, **({"click_event": {"action": "run_command", "command": cmd}} if new else {"clickEvent": {"action": "run_command", "value": cmd}})}
    files[dp.rel_path("function", ns, f"find/{sid}", fmt)] = (f"# /function {ns}:find/{sid}   shows a text to press that tells where the nearest one is (only in land that did not exist yet)\n"
                                                               f"tellraw @s {json.dumps(say, ensure_ascii=False)}\n")
    return files, [], []


# ---------- biomes ----------
BIOME_BASES = ("plains forest birch_forest dark_forest flower_forest cherry_grove taiga snowy_taiga snowy_plains ice_spikes jungle sparse_jungle bamboo_jungle savanna desert "
               "badlands swamp mangrove_swamp meadow mushroom_fields beach ocean warm_ocean deep_dark lush_caves dripstone_caves nether_wastes soul_sand_valley crimson_forest "
               "warped_forest basalt_deltas the_end").split()
GROUPS = {"monster": _tr("Monster"), "creature": _tr("Animal"), "water_creature": _tr("Water animal"), "ambient": _tr("Bat and the like")}
GENERATORS = {"minecraft:overworld": _tr("Like the Overworld"), "minecraft:amplified": _tr("Amplified (giant mountains)"), "minecraft:nether": _tr("Like the Nether"), "minecraft:end": _tr("Like the End"),
              "minecraft:caves": _tr("Only caves"), "minecraft:floating_islands": _tr("Floating islands")}


def biome_base(version, name):
    """The official biome of a version, downloaded from the same place as the command data and kept on disk."""
    path = f"{version}-data/data/minecraft/worldgen/biome/{name}.json"
    return cmdtree._fetch_json([f"{cmdtree.RAW}/{path}", f"{cmdtree.CDN}{path}"], f"biome-{version}-{name}.json", cmdtree.TTL * 8,
                               lambda x: isinstance(x, dict) and "features" in x)


def biome(b, base, fmt):
    """b: {sky, fog, water, grass, foliage (#RRGGBB or ""), temperature, rain (None = as it is), only_mine, mobs: [{mob, group, weight, min, max}]}"""
    out = json.loads(json.dumps(base))
    eff, attrs = out.setdefault("effects", {}), None
    if fmt >= BIOME_ATTRIBUTES:
        attrs = out.setdefault("attributes", {})
    for key in ("sky", "fog", "water", "water_fog", "grass", "foliage"):
        c = (b.get(key) or "").strip()
        if not c:
            continue
        if not re.fullmatch(r"#?[0-9a-fA-F]{6}", c):
            raise ValueError(_tr("“{}” is not a colour. Write it like #78A7FF.").format(c))
        c = "#" + c.lstrip("#").lower()
        if attrs is None:
            eff[f"{key}_color"] = int(c[1:], 16)
        elif key in ("sky", "fog", "water_fog"):
            attrs[f"minecraft:visual/{key}_color"] = c
        else:
            eff[f"{key}_color"] = c
    if b.get("temperature") is not None:
        out["temperature"] = round(float(b["temperature"]), 2)
    if b.get("rain") is not None:
        out["has_precipitation"] = bool(b["rain"])
    mobs = [m for m in b.get("mobs", []) if m["mob"]]
    if mobs or b.get("only_mine"):
        if fmt >= TYPED_LOOT:
            spawn = attrs.setdefault("minecraft:gameplay/natural_mob_spawns", {"argument": {"spawn_costs": {}, "spawns_by_category": {}}, "modifier": "overlay"})
            spawn = spawn.setdefault("argument", {}).setdefault("spawns_by_category", {}) if "argument" in spawn else spawn.setdefault("spawns_by_category", {})
        else:
            spawn = out.setdefault("spawners", {})
        if b.get("only_mine"):
            for k in list(spawn):
                spawn[k] = []
        for m in mobs:
            lo, hi = sorted((int(m["min"]), int(m["max"])))
            row = {"type": nid(m["mob"]), "weight": int(m["weight"])}
            if fmt >= TYPED_LOOT:
                row["count"] = lo if lo == hi else {"type": "minecraft:uniform", "min_inclusive": lo, "max_inclusive": hi}
            else:
                row.update(minCount=lo, maxCount=hi)
            spawn.setdefault(m["group"], []).append(row)
    return out


def biome_files(b, base, ns, fmt):
    """The biome and, with b["world"], a dimension made only of it, with the functions to go and come back."""
    need(fmt, 15, _tr("Biomes"), "1.20")
    bid, fid = b["id"], f"{ns}:{b['id']}"
    files = {f"data/{ns}/worldgen/biome/{bid}.json": dump(biome(b, base, fmt))}
    if b.get("world"):
        gen = b.get("generator") or "minecraft:overworld"
        kind = {"minecraft:nether": "minecraft:the_nether", "minecraft:caves": "minecraft:the_nether", "minecraft:end": "minecraft:the_end", "minecraft:floating_islands": "minecraft:overworld"}.get(gen, "minecraft:overworld")
        files[f"data/{ns}/dimension/{bid}.json"] = dump({"type": kind, "generator": {"type": "minecraft:noise", "settings": gen, "biome_source": {"type": "minecraft:fixed", "biome": fid}}})
        under = " under 120" if kind == "minecraft:the_nether" else ""
        files[dp.rel_path("function", ns, f"go/{bid}", fmt)] = f"# /function {ns}:go/{bid}   takes you to the new world\nexecute in {fid} run spreadplayers 0 0 0 200{under} false @s\n"
        files[dp.rel_path("function", ns, f"back/{bid}", fmt)] = "# Takes you back to the Overworld\nexecute in minecraft:overworld run spreadplayers 0 0 0 100 false @s\n"
    else:
        files[dp.rel_path("function", ns, f"paint/{bid}", fmt)] = f"# /function {ns}:paint/{bid}   changes the biome around you\nfillbiome ~-12 ~-3 ~-12 ~12 ~20 ~12 {fid}\n"
    return files, [], []
