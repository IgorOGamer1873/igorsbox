"""Command suggestions for .mcfunction files (no Qt): grammar, registries from the game's own data, project index."""
import json
import re
from pathlib import Path

from .i18n import _tr
from . import datapacks as dp, paths, sources
from .core import download, get_json

GRAMMAR = """
say <message:text>
me <action:text>
msg|tell|w <targets:player> <message:text>
teammsg|tm <message:text>
tellraw <targets:player> <message:json>
title <targets:player> clear|reset
title <targets:player> title|subtitle|actionbar <text:json>
title <targets:player> times <fadeIn:int> <stay:int> <fadeOut:int>
give <targets:player> <item:item> <count:int>
clear <targets:player> <item:itempred> <maxCount:int>
summon <entity:entity_type> <pos:pos3> <nbt:nbt>
kill <targets:sel>
teleport|tp <destination:sel>
teleport|tp <location:pos3>
teleport|tp <targets:sel> <destination:sel>
teleport|tp <targets:sel> <location:pos3> <rotation:rot>
teleport|tp <targets:sel> <location:pos3> facing <facingLocation:pos3>
teleport|tp <targets:sel> <location:pos3> facing entity <facingEntity:sel> eyes|feet
setblock <pos:pos3> <block:block> destroy|keep|replace
fill <from:pos3> <to:pos3> <block:block> destroy|hollow|keep|outline
fill <from:pos3> <to:pos3> <block:block> replace <filter:blockpred>
fillbiome <from:pos3> <to:pos3> <biome:biome> replace <filter:biome>
clone <begin:pos3> <end:pos3> <destination:pos3> replace|masked normal|force|move
clone <begin:pos3> <end:pos3> <destination:pos3> filtered <filter:blockpred> normal|force|move
effect give <targets:sel> <effect:effect> <seconds:int> <amplifier:int> true|false
effect clear <targets:sel> <effect:effect>
enchant <targets:sel> <enchantment:enchant> <level:int>
gamemode survival|creative|adventure|spectator <target:player>
defaultgamemode survival|creative|adventure|spectator
difficulty peaceful|easy|normal|hard
gamerule <rule:gamerule> <value:word>
time set day|night|noon|midnight
time set <time:time>
time add <time:time>
time query daytime|gametime|day
weather clear|rain|thunder <duration:time>
function <name:function> <arguments:nbt>
return <value:int>
return fail
return run @cmd
reload
schedule function <function:function> <time:time> append|replace
schedule clear <function:function>
tag <targets:sel> add|remove <name:tag>
tag <targets:sel> list
trigger <objective:objective> add|set <value:int>
scoreboard objectives list
scoreboard objectives add <objective:word> <criteria:criteria> <displayName:json>
scoreboard objectives remove <objective:objective>
scoreboard objectives setdisplay <slot:displayslot> <objective:objective>
scoreboard objectives modify <objective:objective> displayname <displayName:json>
scoreboard objectives modify <objective:objective> rendertype hearts|integer
scoreboard players list <target:scoreholder>
scoreboard players get <target:scoreholder> <objective:objective>
scoreboard players set|add|remove <targets:scoreholder> <objective:objective> <score:int>
scoreboard players reset <targets:scoreholder> <objective:objective>
scoreboard players enable <targets:scoreholder> <objective:objective>
scoreboard players operation <targets:scoreholder> <targetObjective:objective> <operation:operation> <source:scoreholder> <sourceObjective:objective>
data get block <pos:pos3> <path:path> <scale:float>
data get entity <target:sel> <path:path> <scale:float>
data get storage <source:storage> <path:path> <scale:float>
data merge block <pos:pos3> <nbt:nbt>
data merge entity <target:sel> <nbt:nbt>
data merge storage <target:storage> <nbt:nbt>
data remove block <pos:pos3> <path:path>
data remove entity <target:sel> <path:path>
data remove storage <target:storage> <path:path>
bossbar add <id:word> <name:json>
bossbar remove <id:bossbar>
bossbar list
bossbar get <id:bossbar> max|players|value|visible
bossbar set <id:bossbar> color blue|green|pink|purple|red|white|yellow
bossbar set <id:bossbar> max|value <value:int>
bossbar set <id:bossbar> name <name:json>
bossbar set <id:bossbar> players <targets:sel>
bossbar set <id:bossbar> style notched_10|notched_12|notched_20|notched_6|progress
bossbar set <id:bossbar> visible true|false
team add <team:word> <displayName:json>
team remove|empty <team:team>
team list <team:team>
team join <team:team> <members:scoreholder>
team leave <members:scoreholder>
team modify <team:team> color <value:color>
team modify <team:team> friendlyFire|seeFriendlyInvisibles true|false
team modify <team:team> nametagVisibility|deathMessageVisibility always|never|hideForOtherTeams|hideForOwnTeam
team modify <team:team> collisionRule always|never|pushOtherTeams|pushOwnTeam
team modify <team:team> displayName|prefix|suffix <value:json>
attribute <target:sel> <attribute:attribute> get <scale:float>
attribute <target:sel> <attribute:attribute> base get <scale:float>
attribute <target:sel> <attribute:attribute> base set <value:float>
attribute <target:sel> <attribute:attribute> base reset
attribute <target:sel> <attribute:attribute> modifier add <id:word> <value:float> add_value|add_multiplied_base|add_multiplied_total|add|multiply|multiply_base
attribute <target:sel> <attribute:attribute> modifier remove <id:word>
attribute <target:sel> <attribute:attribute> modifier value get <id:word>
advancement grant|revoke <targets:player> everything
advancement grant|revoke <targets:player> only <advancement:advancement> <criterion:word>
advancement grant|revoke <targets:player> from|through|until <advancement:advancement>
recipe give|take <targets:player> *
recipe give|take <targets:player> <recipe:recipe>
loot give <targets:player> loot <table:loot>
loot give <targets:player> kill <target:sel>
loot give <targets:player> mine <pos:pos3>
loot give <targets:player> fish <table:loot> <pos:pos3>
loot insert <pos:pos3> loot <table:loot>
loot spawn <pos:pos3> loot <table:loot>
loot spawn <pos:pos3> kill <target:sel>
loot spawn <pos:pos3> mine <pos2:pos3>
loot spawn <pos:pos3> fish <table:loot> <pos2:pos3>
loot replace entity <targets:sel> <slot:slot> loot <table:loot>
loot replace block <pos:pos3> <slot:slot> loot <table:loot>
item replace block <pos:pos3> <slot:slot> with <item:item> <count:int>
item replace entity <targets:sel> <slot:slot> with <item:item> <count:int>
item modify block <pos:pos3> <slot:slot> <modifier:predicate>
item modify entity <targets:sel> <slot:slot> <modifier:predicate>
xp|experience add|set <targets:player> <amount:int> points|levels
xp|experience query <targets:player> points|levels
playsound <sound:sound> master|music|record|weather|block|hostile|neutral|player|ambient|voice <targets:player> <pos:pos3> <volume:float> <pitch:float> <minVolume:float>
stopsound <targets:player> master|music|record|weather|block|hostile|neutral|player|ambient|voice|* <sound:sound>
particle <name:particle> <pos:pos3> <delta:pos3> <speed:float> <count:int> force|normal <viewers:player>
worldborder add|set <distance:float> <time:int>
worldborder center <pos:pos2>
worldborder damage amount|buffer <value:float>
worldborder get
worldborder warning distance|time <value:int>
spawnpoint <targets:player> <pos:pos3> <angle:float>
setworldspawn <pos:pos3> <angle:float>
forceload add|remove <from:pos2> <to:pos2>
forceload remove all
forceload query <pos:pos2>
random value|roll <range:range> <sequence:word>
random reset <sequence:word>
damage <target:sel> <amount:float> <type:damagetype> at <location:pos3>
damage <target:sel> <amount:float> <type:damagetype> by <entity:sel> from <cause:sel>
ride <target:sel> mount <vehicle:sel>
ride <target:sel> dismount
rotate <target:sel> <rotation:rot>
rotate <target:sel> facing <pos:pos3>
rotate <target:sel> facing entity <entity:sel> eyes|feet
spreadplayers <center:pos2> <spreadDistance:float> <maxRange:float> false|true <targets:sel>
spreadplayers <center:pos2> <spreadDistance:float> under <maxHeight:int> false|true <targets:sel>
tick query|freeze|unfreeze|stop
tick rate <rate:float>
tick step|sprint <time:time>
datapack list available|enabled
datapack enable <name:word> first|last
datapack enable <name:word> before|after <existing:word>
datapack disable <name:word>
locate structure|biome|poi <name:word>
waypoint list
waypoint modify <waypoint:sel> color <value:color>
waypoint modify <waypoint:sel> color hex <hex:word>
waypoint modify <waypoint:sel> color reset
waypoint modify <waypoint:sel> style set <style:word>
waypoint modify <waypoint:sel> style reset
dialog show <targets:player> <dialog:word>
dialog clear <targets:player>
execute run @cmd
execute as|at <targets:sel> @execute
execute positioned <pos:pos3> @execute
execute positioned as <targets:sel> @execute
execute positioned over world_surface|motion_blocking|motion_blocking_no_leaves|ocean_floor @execute
execute rotated <rotation:rot> @execute
execute rotated as <targets:sel> @execute
execute align <axes:word> @execute
execute anchored eyes|feet @execute
execute facing <pos:pos3> @execute
execute facing entity <targets:sel> eyes|feet @execute
execute in <dimension:dimension> @execute
execute on attacker|controller|leasher|origin|owner|passengers|target|vehicle @execute
execute summon <entity:entity_type> @execute
execute if|unless block <pos:pos3> <block:blockpred> @execute
execute if|unless blocks <start:pos3> <end:pos3> <destination:pos3> all|masked @execute
execute if|unless biome <pos:pos3> <biome:biome> @execute
execute if|unless data block <pos:pos3> <path:path> @execute
execute if|unless data entity <source:sel> <path:path> @execute
execute if|unless data storage <source:storage> <path:path> @execute
execute if|unless dimension <dimension:dimension> @execute
execute if|unless entity <entities:sel> @execute
execute if|unless function <function:function> @execute
execute if|unless items block <pos:pos3> <slots:slot> <itemPredicate:itempred> @execute
execute if|unless items entity <entities:sel> <slots:slot> <itemPredicate:itempred> @execute
execute if|unless loaded <pos:pos3> @execute
execute if|unless predicate <predicate:predicate> @execute
execute if|unless score <target:scoreholder> <targetObjective:objective> =|<|<=|>|>= <source:scoreholder> <sourceObjective:objective> @execute
execute if|unless score <target:scoreholder> <targetObjective:objective> matches <range:range> @execute
execute store result|success score <targets:scoreholder> <objective:objective> @execute
execute store result|success bossbar <id:bossbar> value|max @execute
execute store result|success storage <target:storage> <path:path> int|float|double|byte|short|long <scale:float> @execute
execute store result|success entity <target:sel> <path:path> int|float|double|byte|short|long <scale:float> @execute
execute store result|success block <pos:pos3> <path:path> int|float|double|byte|short|long <scale:float> @execute
"""
ANY_COMMANDS = ("ban ban-ip banlist debug deop help jfr kick list op pardon pardon-ip perf place publish save-all "
                "save-off save-on seed setidletimeout spectate stop transfer whitelist").split()

SEL_KEYS = ["advancements", "distance", "dx", "dy", "dz", "gamemode", "level", "limit", "name", "nbt", "predicate",
            "scores", "sort", "tag", "team", "type", "x", "y", "z", "x_rotation", "y_rotation"]
STATIC = {
    "dimension": ["minecraft:overworld", "minecraft:the_nether", "minecraft:the_end"],
    "slot": ["weapon.mainhand", "weapon.offhand", "armor.head", "armor.chest", "armor.legs", "armor.feet",
             "armor.body", "hotbar.0", "inventory.0", "enderchest.0", "container.0", "horse.saddle", "horse.chest.0",
             "villager.0", "player.cursor"],
    "displayslot": ["sidebar", "list", "below_name"] + [f"sidebar.team.{c}" for c in ("red", "blue", "green", "yellow")],
    "criteria": ["dummy", "trigger", "deathCount", "playerKillCount", "totalKillCount", "health", "xp", "level",
                 "food", "air", "armor", "minecraft.custom:minecraft.jump", "minecraft.custom:minecraft.play_time"],
    "operation": ["=", "+=", "-=", "*=", "/=", "%=", "<", ">", "><"],
    "color": ["black", "dark_blue", "dark_green", "dark_aqua", "dark_red", "dark_purple", "gold", "gray",
              "dark_gray", "blue", "green", "aqua", "red", "light_purple", "yellow", "white", "reset"],
    "time": ["1t", "1s", "1d"],
    "range": ["..", "1..", "..5", "1..5"],
    "nbt": ["{}"],
    "json": ['{"text":""}'],
    "damagetype": ["minecraft:generic", "minecraft:player_attack", "minecraft:mob_attack", "minecraft:fall",
                   "minecraft:in_fire", "minecraft:magic", "minecraft:explosion", "minecraft:out_of_world"],
}
SEL_VALUES = {"gamemode": ["survival", "creative", "adventure", "spectator"],
              "sort": ["nearest", "furthest", "random", "arbitrary"]}
NUMERIC_FIRST = {"coord": 0, "int": 0, "float": 0, "range": 1, "json": 1, "nbt": 1}
VALID = {"int": re.compile(r"^-?\d+$"), "float": re.compile(r"^-?\d*\.?\d+$"),
         "coord": re.compile(r"^([~^][-+]?\d*\.?\d*|-?\d+(\.\d+)?)$"),
         "sel": re.compile(r"^(@[aeprsn](\[.*)?|[A-Za-z0-9_]{1,16}|[0-9a-fA-F-]{32,36})$", re.S),
         "player": re.compile(r"^(@[aeprsn](\[.*)?|[A-Za-z0-9_]{1,16}|[0-9a-fA-F-]{32,36})$", re.S),
         "json": re.compile(r'^([\[{"]|true$|false$|-?\d)', re.S), "nbt": re.compile(r"^\{", re.S)}
ARG = re.compile(r"^<([\w.]+):(\w+)>$")


class Node:
    __slots__ = ("lit", "arg", "redirect", "any")

    def __init__(self):
        self.lit, self.arg, self.redirect, self.any = {}, [], None, False


def _expand(tokens):
    out = []
    for t in tokens:
        m = ARG.match(t)
        kind = m.group(2) if m else ""
        if kind == "pos3":
            out += [f"<{m.group(1)}.{a}:coord>" for a in "xyz"]
        elif kind == "pos2":
            out += [f"<{m.group(1)}.{a}:coord>" for a in "xz"]
        elif kind == "rot":
            out += [f"<{m.group(1)}.{a}:coord>" for a in ("yaw", "pitch")]
        else:
            out.append(t)
    return out


def build(lines):
    root = Node()
    for line in lines:
        nodes = [root]
        for tok in _expand(line.split()):
            if tok in ("@execute", "@cmd"):
                for n in nodes:
                    n.redirect = tok
                break
            m = ARG.match(tok)
            if m:
                nxt = []
                for n in nodes:
                    child = next((c for a, t, c in n.arg if a == m.group(1) and t == m.group(2)), None)
                    if child is None:
                        child = Node()
                        n.arg.append((m.group(1), m.group(2), child))
                    nxt.append(child)
                nodes = nxt
            else:
                nodes = [n.lit.setdefault(w, Node()) for n in nodes for w in tok.split("|")]
    return root


def _lines():
    out = [l.strip() for l in GRAMMAR.strip().splitlines() if l.strip()]
    sources_ = ["from block <sourcePos:pos3> <sourcePath:path>", "from entity <source:sel> <sourcePath:path>",
                "from storage <source:storage> <sourcePath:path>", "value <value:nbt>",
                "string block <sourcePos:pos3> <sourcePath:path> <start:int> <end:int>",
                "string entity <source:sel> <sourcePath:path> <start:int> <end:int>",
                "string storage <source:storage> <sourcePath:path> <start:int> <end:int>"]
    for tgt in ("block <pos:pos3>", "entity <target:sel>", "storage <target:storage>"):
        for op in ("append|prepend|set|merge", "insert <index:int>"):
            out += [f"data modify {tgt} <targetPath:path> {op} {s}" for s in sources_]
    return out


ROOT = build(_lines())
for _name in ANY_COMMANDS:
    ROOT.lit.setdefault(_name, Node()).any = True
EXEC = ROOT.lit["execute"]


def children(node):
    lits, args = dict(node.lit), list(node.arg)
    if node.redirect:
        tgt = ROOT if node.redirect == "@cmd" else EXEC
        for k, v in tgt.lit.items():
            lits.setdefault(k, v)
        args += tgt.arg
    return lits, args


def valid(typ, tok):
    rx = VALID.get(typ)
    return True if rx is None else bool(rx.match(tok))


def step_all(nodes, tok):
    """Advance every candidate node by one token (the grammar is ambiguous, e.g. tp). -> (nodes, arg types used)."""
    out, typs, seen = [], set(), set()
    for node in nodes:
        if node.any:
            cand = [node]
        else:
            lits, args = children(node)
            cand = ([lits[tok]] if tok in lits else []) + [c for _n, t, c in args if valid(t, tok)]
            typs.update(t for _n, t, _c in args if valid(t, tok))
        for c in cand:
            if id(c) not in seen:
                seen.add(id(c))
                out.append(c)
    return out, typs


def tokenize(s):
    """Split on spaces outside brackets/quotes. -> (completed tokens, current fragment, its start index)."""
    toks, buf, depth, quote, esc, start = [], "", 0, "", False, 0
    for i, ch in enumerate(s):
        if quote:
            buf += ch
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = ""
            continue
        if ch == " " and depth == 0:
            if buf:
                toks.append(buf)
                buf = ""
            start = i + 1
            continue
        if not buf:
            start = i
        if ch == '"' or (ch == "'" and (not buf or (depth and s[i - 1] in "[{(,:= !"))):  # not the ' of "it's"
            quote = ch
        elif ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth = max(0, depth - 1)
        buf += ch
    return toks, buf, start


_DEFAULT = None


def default_engine():
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Engine()
    return _DEFAULT


def lint_function(text):
    """[(line number from 1, message)] using the built-in grammar (kept for simple callers)."""
    return [(n + 1, msg) for n, _a, _b, _lv, msg in default_engine().lint(text)]


# ---------- registries (blocks, items, entities...) from the game's own language file ----------
def _ids(text):
    return ["minecraft:" + x for x in text.split()]


class Registry:
    def __init__(self):
        self.blocks = self.items = self.entities = self.effects = self.enchants = self.biomes = []
        self.attributes = self.gamerules = self.sounds = []
        self.particles = _ids("angry_villager block bubble cloud crit damage_indicator dragon_breath dust "
                              "effect enchant end_rod explosion firework flame flash glow happy_villager heart "
                              "item lava note poof portal smoke snowflake soul soul_fire_flame splash sweep_attack "
                              "totem_of_undying witch")
        self.loaded, self.source = False, "built-in list"
        self.raw, self._sets, self.states = {}, {}, {}  # states: {block: [{property: [values]}, {defaults}]}

    def ids(self, name):
        """All ids of a registry (blocks, loot_function_type, worldgen/biome...), prefixed with minecraft:."""
        name = name.removeprefix("minecraft:")
        if name in self.raw:
            return self.raw[name]
        return {"block": self.blocks, "item": self.items, "entity_type": self.entities, "mob_effect": self.effects,
                "enchantment": self.enchants, "worldgen/biome": self.biomes, "attribute": self.attributes,
                "particle_type": self.particles}.get(name, [])

    def idset(self, name):
        if name not in self._sets:
            self._sets[name] = set(self.ids(name))
        return self._sets[name]

    @staticmethod
    def fallback():
        r = Registry()
        r.blocks = _ids("stone dirt grass_block cobblestone oak_planks oak_log sand gravel glass iron_block gold_block "
                        "diamond_block emerald_block obsidian bedrock water lava air netherrack end_stone chest "
                        "crafting_table furnace tnt barrier command_block redstone_block stone_bricks white_wool "
                        "oak_door oak_sign torch ladder")
        r.items = sorted(set(r.blocks) | set(_ids(
            "diamond diamond_sword diamond_pickaxe iron_ingot gold_ingot emerald stick apple golden_apple bread "
            "cooked_beef arrow bow shield elytra firework_rocket ender_pearl totem_of_undying netherite_ingot "
            "experience_bottle name_tag written_book compass clock lead saddle bucket water_bucket")))
        r.entities = _ids("zombie skeleton creeper spider enderman villager pig cow sheep chicken horse wolf cat "
                          "iron_golem snow_golem armor_stand item item_display block_display text_display "
                          "marker interaction area_effect_cloud arrow fireball tnt player blaze ghast slime "
                          "witch phantom bat")
        r.effects = _ids("speed slowness haste strength instant_health instant_damage jump_boost nausea regeneration "
                         "resistance fire_resistance water_breathing invisibility blindness night_vision hunger "
                         "weakness poison wither health_boost absorption saturation glowing levitation luck "
                         "slow_falling")
        r.enchants = _ids("sharpness protection fire_protection feather_falling unbreaking mending efficiency "
                          "fortune silk_touch looting power punch flame infinity respiration thorns knockback "
                          "fire_aspect sweeping_edge smite bane_of_arthropods")
        r.biomes = _ids("plains forest desert taiga swamp jungle savanna badlands ocean river beach snowy_plains "
                        "mountains nether_wastes the_end deep_dark lush_caves")
        r.attributes = _ids("generic.max_health generic.movement_speed generic.attack_damage generic.armor "
                            "generic.attack_speed generic.luck max_health movement_speed attack_damage armor")
        r.gamerules = "doDaylightCycle doMobSpawning keepInventory mobGriefing doFireTick commandBlockOutput " \
                      "naturalRegeneration randomTickSpeed showDeathMessages announceAdvancements".split()
        r.sounds = "entity.experience_orb.pickup entity.player.levelup block.note_block.pling ui.toast.challenge_complete " \
                   "entity.lightning_bolt.thunder block.anvil.land entity.enderman.teleport".split()
        return r


def registry_from_dict(d, source):
    """Registry from the online summary ({registry: [ids]}), e.g. Spyglass / mcmeta."""
    norm = {}
    for k, v in d.items():
        if isinstance(v, dict):
            v = list(v)
        if isinstance(v, list):
            norm[k.removeprefix("minecraft:")] = sorted("minecraft:" + str(x).removeprefix("minecraft:") for x in v)
    r = Registry.fallback()
    r.raw = norm
    r.blocks, r.items = norm.get("block") or r.blocks, norm.get("item") or r.items
    r.entities, r.effects = norm.get("entity_type") or r.entities, norm.get("mob_effect") or r.effects
    r.enchants, r.biomes = norm.get("enchantment") or r.enchants, norm.get("worldgen/biome") or r.biomes
    r.attributes, r.particles = norm.get("attribute") or r.attributes, norm.get("particle_type") or r.particles
    r.sounds = sorted(x.removeprefix("minecraft:") for x in norm.get("sound_event", [])) or r.sounds
    r.loaded, r.source = True, source
    return r


def _parse(lang_path, sounds_path, source):
    lang = json.loads(Path(lang_path).read_text(encoding="utf-8"))
    cats = {"block": set(), "item": set(), "entity": set(), "effect": set(), "enchantment": set(), "biome": set()}
    attrs, rules = set(), set()
    for k in lang:
        m = re.fullmatch(r"(block|item|entity|effect|enchantment|biome)\.minecraft\.([a-z0-9_]+)", k)
        if m:
            cats[m.group(1)].add(m.group(2))
        m = re.fullmatch(r"attribute\.name\.([a-z0-9_.]+)", k)
        if m:
            attrs.add(m.group(1))
        m = re.fullmatch(r"gamerule\.([A-Za-z]+)", k)
        if m:
            rules.add(m.group(1))
    r = Registry.fallback()
    pick = lambda s, fb: sorted("minecraft:" + x for x in s) if len(s) > 5 else fb  # noqa: E731
    r.blocks, r.entities = pick(cats["block"], r.blocks), pick(cats["entity"], r.entities)
    r.items = sorted(set(pick(cats["item"], [])) | set(r.blocks)) if cats["item"] else r.items
    r.effects, r.enchants = pick(cats["effect"], r.effects), pick(cats["enchantment"], r.enchants)
    r.biomes = pick(cats["biome"], r.biomes)
    r.attributes = pick(attrs, r.attributes)
    r.gamerules = sorted(rules) if rules else r.gamerules
    if sounds_path:
        try:
            r.sounds = sorted(json.loads(Path(sounds_path).read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
    r.loaded, r.source = True, source
    return r


def _assets(index_file):
    try:
        objs = json.loads(Path(index_file).read_text())["objects"]
    except Exception:  # noqa: BLE001
        return None

    def obj(key):
        o = objs.get(key)
        f = paths.ASSETS / "objects" / o["hash"][:2] / o["hash"] if o else None
        return f if f and f.exists() else None

    lang = obj("minecraft/lang/en_us.json")
    return (lang, obj("minecraft/sounds.json")) if lang else None


def load_local(fmt=None):
    """Registry from already-downloaded game assets (prefers a version matching the pack format)."""
    cands = []
    if paths.VERSIONS.exists():
        for d in paths.VERSIONS.iterdir():
            try:
                aid = json.loads((d / f"{d.name}.json").read_text())["assetIndex"]["id"]
                match = fmt is not None and dp.format_for_mc(d.name) == fmt
                cands.append((0 if match else 1, -d.stat().st_mtime, aid, d.name))
            except Exception:  # noqa: BLE001
                continue
    for _m, _t, aid, name in sorted(cands):
        found = _assets(paths.ASSETS / "indexes" / f"{aid}.json")
        if found:
            return _parse(*found, f"Minecraft {name} data")
    return None


def pick_version(fmt, versions):
    rel = [v for v in versions if v["type"] == "release"] or versions
    return next((v for v in rel if dp.table_format(v["id"]) == fmt), rel[0])


def fetch_registry(fmt=None):
    """Download the language file of the right version (small), so suggestions match new Minecraft versions."""
    reg = load_local(fmt)
    if reg:
        return reg
    entry = pick_version(fmt, sources.minecraft_versions())
    j = get_json(entry["url"], ttl=86400 * 30)
    if entry["source"] == "prism":
        j = sources.prism_to_mojang(j)
    ai = j["assetIndex"]
    idx = paths.ASSETS / "indexes" / f"{ai['id']}.json"
    download(ai["url"], idx, ai.get("sha1"), ai.get("size"))
    objs = json.loads(idx.read_text())["objects"]
    for key in ("minecraft/lang/en_us.json", "minecraft/sounds.json"):
        o = objs.get(key)
        if o:
            h = o["hash"]
            download(f"https://resources.download.minecraft.net/{h[:2]}/{h}", paths.ASSETS / "objects" / h[:2] / h, h, o["size"])
    found = _assets(idx)
    if not found:
        raise RuntimeError("language file not available")
    return _parse(*found, f"Minecraft {entry['id']} data")


# ---------- what the open datapack defines ----------
class ProjectIndex:
    def __init__(self, root=None):
        self.root = Path(root) if root else None
        self.refresh()

    def refresh(self):
        self.ids = {k[0]: [] for k in dp.KINDS + dp.MORE_KINDS}
        self.objectives, self.tags, self.teams, self.storages, self.bossbars = set(), set(), set(), set(), set()
        self.namespaces, self.map = set(), None  # map: who calls whom, built when dpdocs asks
        data = self.root / "data" if self.root else None
        if not data or not data.is_dir():
            return
        rx = {"objectives": re.compile(r"scoreboard\s+objectives\s+add\s+(\S+)"),
              "tags": re.compile(r"\btag\s+\S+\s+add\s+([\w.+\-]+)|[\[,]\s*!?tag=([\w.+\-]+)"),
              "teams": re.compile(r"\bteam\s+add\s+(\S+)"),
              "storages": re.compile(r"\bstorage\s+([a-z0-9_.\-]+:[a-z0-9_./\-]+)"),
              "bossbars": re.compile(r"\bbossbar\s+add\s+(\S+)")}
        self.namespaces = {p.name for p in data.iterdir() if p.is_dir()}
        for ns in (p for p in data.iterdir() if p.is_dir()):
            for key, _label, plural, single, ext in dp.KINDS + dp.MORE_KINDS:
                for folder in {plural, single}:
                    base = ns / folder
                    for f in list(base.rglob(f"*{ext}"))[:20000] if base.is_dir() else []:
                        pid = f"{ns.name}:{f.relative_to(base).with_suffix('').as_posix()}"
                        self.ids[key].append(("#" + pid) if key.startswith("tag_") else pid)
                        if key == "function":
                            try:
                                text = f.read_text(encoding="utf-8")
                            except (OSError, UnicodeDecodeError):
                                continue
                            self.objectives.update(rx["objectives"].findall(text))
                            self.tags.update(a or b for a, b in rx["tags"].findall(text))
                            self.teams.update(rx["teams"].findall(text))
                            self.storages.update(rx["storages"].findall(text))
                            self.bossbars.update(rx["bossbars"].findall(text))
        for k in self.ids:
            self.ids[k] = sorted(set(self.ids[k]))


# ---------- suggestion engine ----------
class Suggestion:
    def __init__(self, items=None, start=0, hint="", suffix=""):
        self.items, self.start, self.hint = items or [], start, hint  # items: [(text, add_space)]
        self.suffix = suffix  # text to add after an accepted item ('"' closes a JSON string, '": ' ends a key)


def _filter(frag, cands, limit=150):
    f = frag.lower()
    f0 = f[10:] if f.startswith("minecraft:") else f
    first, rest = [], []
    for c in cands:
        l = c.lower()
        b = l[10:] if l.startswith("minecraft:") else l
        if b.startswith(f0) or l.startswith(f):
            first.append(c)
        elif f0 in b:
            rest.append(c)
    return (first + rest)[:limit]


class Engine:
    def __init__(self):
        self.registry, self.project = Registry.fallback(), ProjectIndex()
        self.tree, self.data_version = None, ""
        self.fmt, self.exact = None, True  # pack format of the loaded data; exact: it is the version of the open pack

    def apply(self, bundle, note=""):
        """Use the official command tree + registries of a Minecraft version (see cmdtree.fetch_bundle)."""
        from . import cmdtree
        if bundle.get("commands"):
            self.tree = cmdtree.Tree(bundle["commands"])
        if bundle.get("registries"):
            self.registry = registry_from_dict(bundle["registries"], f"Minecraft {bundle['version']} data{note}")
        self.registry.states = bundle.get("states") or {}
        self.data_version = bundle["version"]
        self.fmt, self.exact = bundle.get("format"), bundle.get("exact", True)

    def status_text(self):
        extra = _tr(" · full command checker") if self.tree else ""
        return _tr("Suggestions: {}{}").format(self.registry.source, extra)

    def lint_json(self, kind, text):
        """Problems of a datapack JSON file (recipe, loot table…), same shape as lint()."""
        if not self.registry.loaded:
            return []
        from . import valuecheck
        return valuecheck.check_file(self, kind, text)

    def lint(self, text):
        """-> [(line0, col_start, col_end, level, message)]"""
        if self.tree:
            from . import cmdtree
            return cmdtree.lint(self, text)
        out, cont = [], False
        for n, raw in enumerate(text.splitlines()):
            line = raw.strip()
            was, cont = cont, line.endswith("\\")
            if was or not line or line[0] in "#$":
                continue
            body = raw.lstrip()
            lead = len(raw) - len(body)
            if body.startswith("/"):
                body, lead = body[1:], lead + 1
            name = body.split(None, 1)[0] if body.strip() else ""
            if name and name not in ROOT.lit:
                out.append((n, lead, lead + len(name), "warn", f"Unknown command “{name}”"))
        return out

    def suggest_json(self, kind, before):
        from . import json_hints
        return json_hints.suggest(self, kind, before)

    def set_root(self, root):
        self.project = ProjectIndex(root)

    def values(self, typ, cur):
        """-> (list of (text, add_space), offset of the replaced fragment inside the current token)."""
        r, p = self.registry, self.project
        if typ in ("sel", "player", "scoreholder"):
            if cur.startswith("@") and "[" in cur:
                return self.selector(cur)
            base = ["@a", "@p", "@r", "@s"] + ([] if typ == "player" else ["@e", "@n"]) + (["*"] if typ == "scoreholder" else [])
            return [(x, False) for x in base], 0
        table = {"coord": ["~", "^"], "block": r.blocks, "blockpred": r.blocks, "item": r.items, "itempred": r.items,
                 "entity_type": r.entities, "effect": r.effects, "enchant": p.ids["enchantment"] + r.enchants, "biome": p.ids["biome"] + r.biomes,
                 "attribute": r.attributes, "gamerule": r.gamerules, "sound": r.sounds, "particle": r.particles,
                 "function": p.ids["function"] + p.ids["tag_function"], "advancement": p.ids["advancement"],
                 "recipe": p.ids["recipe"], "loot": p.ids["loot_table"],
                 "predicate": p.ids["predicate"] + p.ids["item_modifier"], "objective": sorted(p.objectives),
                 "tag": sorted(p.tags), "team": sorted(p.teams), "storage": sorted(p.storages),
                 "bossbar": sorted(p.bossbars)}
        cands = table.get(typ) or STATIC.get(typ, [])
        return [(c, False) for c in _filter(cur, cands)], 0

    def selector(self, cur):
        r, p = self.registry, self.project
        open_at = cur.index("[") + 1
        inner = cur[open_at:]
        if "]" in inner:
            return [], 0
        depth = last = 0
        for i, ch in enumerate(inner):
            if ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
            elif ch == "," and depth == 0:
                last = i + 1
        raw = inner[last:]
        seg = raw.lstrip()
        off = open_at + last + (len(raw) - len(seg))
        if "scores={" in seg and "}" not in seg.split("scores={", 1)[1]:
            tail = seg.split("scores={", 1)[1].split(",")[-1]
            if "=" in tail:
                return [], 0
            base = off + seg.index("scores={") + 8 + len(seg.split("scores={", 1)[1]) - len(tail)
            return [(o + "=", False) for o in _filter(tail, sorted(p.objectives))], base
        if "=" not in seg:
            return [(k + "=", False) for k in SEL_KEYS if k.startswith(seg)], off
        key, _, val = seg.partition("=")
        neg = val.startswith("!")
        val = val[1:] if neg else val
        cands = {"type": r.entities, "tag": sorted(p.tags), "team": sorted(p.teams),
                 "predicate": p.ids["predicate"]}.get(key) or SEL_VALUES.get(key, [])
        return [(c, False) for c in _filter(val, cands)], off + len(key) + 1 + (1 if neg else 0)

    def suggest(self, line):
        if self.tree:
            from . import cmdtree
            return cmdtree.suggest(self, line)
        s = line.lstrip()
        if s.startswith("$"):
            s = s[1:].lstrip()
        if s.startswith("/"):
            s = s[1:]
        base = len(line) - len(s)
        if s.startswith("#"):
            return Suggestion([], len(line), "Comment")
        toks, cur, cur_start = tokenize(s)
        nodes = [ROOT]
        for tok in toks:
            nodes, typs = step_all(nodes, tok)
            if "text" in typs:
                return Suggestion([], len(line), "Free text")
            if not nodes:
                return Suggestion([], len(line), "Unknown syntax here: check the command spelling")
        if all(n.any for n in nodes):
            return Suggestion([], len(line), "No suggestions for this command yet")
        lits, args = {}, []
        for n in nodes:
            ls, ar = children(n)
            for k, v in ls.items():
                lits.setdefault(k, v)
            args += [x for x in ar if all((x[0], x[1]) != (y[0], y[1]) for y in args)]
        expected = list(lits)[:6] + [f"<{n}>" for n, _t, _c in args]
        groups = [(0, [(w, True) for w in lits if w.startswith(cur)])]
        for typ in dict.fromkeys(t for _n, t, _c in args):
            if typ != "text":
                its, off = self.values(typ, cur)
                groups.append((off, its))
        deep = [g for g in groups if g[0] > 0]
        pool = deep or groups
        items, seen = [], set()
        for _off, its in pool:
            for t, sp in its:
                if t not in seen:
                    seen.add(t)
                    items.append((t, sp))
        start = base + cur_start + (pool[0][0] if deep else 0)
        if not toks and not cur:
            hint = "Type a command (Ctrl+Space for suggestions)"
        elif not expected:
            hint = "End of command"
        else:
            hint = "Expecting: " + "  ".join(expected[:9]) + (" …" if len(expected) > 9 else "")
        return Suggestion(items, start, hint)
