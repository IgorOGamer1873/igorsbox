"""Takes a datapack from one Minecraft version to a newer one (no Qt). The original is never touched: a converted copy is made.

What each version changed was read from the official data of 12 versions (1.20.1 to 26.4.1), and the result of converting the official files of
1.20.1 is opened by a real server of the newest version (tests/test_minecraft_convert.py). What cannot be converted is told, not guessed."""
import json
import re
import shutil
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import cmdtree, datapacks as dp, snbt, valuecheck as V
from .snbt import Num

EFFECT_IDS, SHORT_GRASS, ITEMS, FOLDERS, ENCH_DATA, PLAIN, MODEL, TEXT, CHAIN, RULES, PREDICATES, TYPED = 18, 26, 41, 45, 48, 57, 61, 71, 88, 94, 107, 121

OPS = {0: "add_value", 1: "add_multiplied_base", 2: "add_multiplied_total", "addition": "add_value", "multiply_base": "add_multiplied_base", "multiply_total": "add_multiplied_total",
       "add": "add_value", "multiply": "add_multiplied_total"}
EFFECTS = ("speed slowness haste mining_fatigue strength instant_health instant_damage jump_boost nausea regeneration resistance fire_resistance water_breathing invisibility blindness "
           "night_vision hunger weakness poison wither health_boost absorption saturation glowing levitation luck unluck slow_falling conduit_power dolphins_grace bad_omen "
           "hero_of_the_village darkness").split()
LOOTERS = {"killer": "attacker", "direct_killer": "direct_attacker", "killer_player": "attacking_player"}
GAMERULES = {
    "doDaylightCycle": "advance_time", "doWeatherCycle": "advance_weather", "allowEnteringNetherUsingPortals": "allow_entering_nether_using_portals", "doTileDrops": "block_drops",
    "doEntityDrops": "entity_drops", "doImmediateRespawn": "immediate_respawn", "doLimitedCrafting": "limited_crafting", "commandModificationBlockLimit": "max_block_modifications",
    "maxCommandForkCount": "max_command_forks", "maxCommandChainLength": "max_command_sequence_length", "minecartMaxSpeed": "max_minecart_speed", "snowAccumulationHeight": "max_snow_accumulation_height",
    "doMobLoot": "mob_drops", "naturalRegeneration": "natural_health_regeneration", "spawnRadius": "respawn_radius", "announceAdvancements": "show_advancement_messages",
    "doMobSpawning": "spawn_mobs", "doPatrolSpawning": "spawn_patrols", "doInsomnia": "spawn_phantoms", "doTraderSpawning": "spawn_wandering_traders", "doWardenSpawning": "spawn_wardens",
    "doVinesSpread": "spread_vines"}  # the others only change how they are written: keepInventory -> keep_inventory
OPPOSITE = {"disableElytraMovementCheck": "elytra_movement_check", "disablePlayerMovementCheck": "player_movement_check", "disableRaids": "raids"}
HIDE = ("enchantments", "attribute_modifiers", "unbreakable", "can_break", "can_place_on", None, "dyed_color", "trim")
EXTRA_TOOLTIP = ("banner_patterns bees block_entity_data block_state bundle_contents charged_projectiles container container_loot firework_explosion fireworks instrument map_id "
                 "painting/variant pot_decorations potion_contents tropical_fish/pattern written_book_content").split()
STACKS = {"SelectedItem", "Item", "item", "buy", "buyB", "sell", "RecordItem", "Book", "Trident", "FireworksItem", "Items", "Inventory", "EnderItems", "HandItems", "ArmorItems", "ArmorItem", "SaddleItem",
          "body_armor_item", "DecorItem", "ChargedProjectiles", "weapon"}
COOKING = {"smelting": 200, "blasting": 100, "smoking": 100, "campfire_cooking": 100}
HANDS, WEAR = ("mainhand", "offhand"), ("feet", "legs", "chest", "head")
SUBPREDICATES = {"cat", "frog", "axolotl", "fox", "mooshroom", "rabbit", "horse", "llama", "villager", "parrot", "salmon", "wolf", "tropical_fish", "painting", "pig", "cow", "chicken"}
ID_KEYS = {"id", "item", "items", "name", "block", "blocks", "Name"}


def bare(i):
    return str(i).removeprefix("minecraft:")


def full(i):
    i = str(i)
    return i if ":" in i else ("#minecraft:" + i[1:] if i.startswith("#") else "minecraft:" + i)


def truthy(v):
    return bool(v) and v not in (0, "false")


@dataclass
class Report:
    out: Path
    old: int
    new: int
    files: dict = field(default_factory=dict)  # relative path -> {what changed: times}
    notes: list = field(default_factory=list)  # (relative path, line or 0, what the person has to look at)
    left: list = field(default_factory=list)   # (level, path, message) of the checker after converting

    @property
    def changes(self):
        return sum(sum(c.values()) for c in self.files.values())


class Drop(Exception):
    """A file that must not go to the new version; the text tells why."""


class Conv:
    """Everything that changes between two pack formats. x(n): whether the conversion goes over format n."""

    def __init__(self, a, b, tell=None, note=None):
        self.a, self.b = a, b
        self.tell, self.note = tell or (lambda what: None), note or (lambda what: None)

    def x(self, n):
        return self.a < n <= self.b

    # ----- names -----
    def rename(self, i, kind="item"):
        """The id of a block, item or entity in the new version, written the way it was (with or without minecraft:)."""
        if not isinstance(i, str) or i.startswith("#"):
            return i
        table = {}
        if kind != "entity":
            if self.x(SHORT_GRASS):
                table["grass"] = "short_grass"
            if self.x(ITEMS):
                table["scute"] = "turtle_scute"
            if self.x(CHAIN):
                table["chain"] = "iron_chain"
        elif self.x(TEXT):
            table["potion"] = "splash_potion"
        new = table.get(bare(i))
        if not new:
            return i
        self.tell(_tr("names that changed"))
        return ("minecraft:" if i.startswith("minecraft:") else "") + new

    def attr(self, i):
        if not self.x(PLAIN):
            return i
        new = re.sub(r"^(minecraft:)?(generic|player|zombie|horse)\.", r"\1", i)
        if new != i:
            self.tell(_tr("attribute names"))
        return new

    def mod_id(self, name, uid):
        """Attribute modifiers have an id since 1.21; the game turns the old numbers into minecraft:<uuid>, and so do we."""
        u = None
        if isinstance(uid, (list, tuple)) and len(uid) == 4:
            u = uuid.UUID(bytes=b"".join((int(n) & 0xFFFFFFFF).to_bytes(4, "big") for n in uid))
        elif isinstance(uid, str):
            try:
                p = [int(x, 16) for x in uid.split("-")]
                u = uuid.UUID(f"{p[0]:08x}-{p[1]:04x}-{p[2]:04x}-{p[3]:04x}-{p[4]:012x}")
            except (ValueError, IndexError):
                pass
        return f"minecraft:{u}" if u else "minecraft:" + (re.sub(r"[^a-z0-9_./-]+", "_", str(name or "modifier").lower()).strip("_") or "modifier")

    # ----- texts -----
    def text(self, t):
        """A text component as Python data."""
        if isinstance(t, list):
            return [self.text(x) for x in t]
        if not isinstance(t, dict):
            return t
        out = {}
        for k, v in t.items():
            if k == "clickEvent" and self.x(TEXT) and isinstance(v, dict):
                self.tell(_tr("clickable texts"))
                act, val = v.get("action"), v.get("value", "")
                key = {"open_url": "url", "run_command": "command", "suggest_command": "command", "change_page": "page", "open_file": "path"}.get(act, "value")
                if key == "page":
                    val = int(str(val) or 1)
                if key == "command":
                    val = self.in_command(str(val))
                out["click_event"] = {"action": act, key: val}
            elif k in ("clickEvent", "click_event") and isinstance(v, dict):
                out[k] = {a: self.in_command(b) if a in ("value", "command") and v.get("action") in ("run_command", "suggest_command") else b for a, b in v.items()}
            elif k in ("hoverEvent", "hover_event") and isinstance(v, dict):
                out.update(self.hover(k, v))
            elif k in ("extra", "with"):
                out[k] = self.text(v)
            elif k == "nbt" and isinstance(v, str):
                out[k] = self.path(v)
            elif k in ("selector", "entity") and isinstance(v, str):
                out[k] = self.selector(v)
            else:
                out[k] = v
        return out

    def hover(self, k, v):
        new = self.x(TEXT)
        if k == "hover_event":  # already the form of 1.21.5
            return {k: {**v, **({"components": snbt.to_json(self.components(v["components"]))} if isinstance(v.get("components"), dict) else {}),
                        **({"id": self.rename(v["id"])} if v.get("action") == "show_item" and "id" in v else {}), **({"value": self.text(v["value"])} if "value" in v else {})}}
        act, val = v.get("action"), v.get("contents", v.get("value", ""))
        if act == "show_item":
            if isinstance(val, str) and not val.strip().startswith("{"):
                val = {"id": val}
            elif isinstance(val, str):
                try:
                    val = snbt.loads(val)
                except V.Bad:
                    return {k: v}
            if isinstance(val, dict):
                tag = val.pop("tag", None) if "tag" in val else None
                val = {"id": self.rename(val.get("id", "minecraft:stone")), **({"count": int(val.get("count", val.get("Count", 1)))} if "count" in val or "Count" in val else {}),
                       **({"components": val["components"]} if "components" in val else {})}
                if tag and self.x(ITEMS):
                    val["components"] = self.item_tag(val["id"], snbt.loads(tag) if isinstance(tag, str) else tag)
                if "components" in val:
                    val["components"] = snbt.to_json(val["components"] if tag else self.components(val["components"]))
                return {"hover_event" if new else k: {"action": act, **val} if new else {"action": act, "contents": val}}
        if new:
            self.tell(_tr("texts with a box on hover"))
            if act == "show_entity" and isinstance(val, dict):
                return {"hover_event": {"action": act, "id": val.get("type", "minecraft:pig"), "uuid": val.get("id", ""), **({"name": self.text(val["name"])} if "name" in val else {})}}
            return {"hover_event": {"action": act, "value": self.text(val)}}
        return {k: {**v, **({"contents": self.text(v["contents"])} if "contents" in v and act == "show_text" else {})}}

    def json_string(self, s):
        """A text that was JSON inside quotes ('{"text":"x"}'): since 1.21.5 it is the object itself."""
        if not isinstance(s, str):
            return self.text(s)
        try:
            v = json.loads(s)
        except ValueError:
            return s
        v = self.text(v)
        if self.b >= TEXT:
            if self.x(TEXT):
                self.tell(_tr("texts that stopped being JSON inside quotes"))
            return v
        return json.dumps(v, ensure_ascii=False)

    # ----- items -----
    def item_tag(self, item, tag):
        """The old NBT of an item as components of 1.20.5 (and then of the new version)."""
        self.tell(_tr("item data became components"))
        tag, c, hide = dict(tag), {}, int(tag.get("HideFlags", 0) or 0)
        tag.pop("HideFlags", None)
        show = {name: not hide >> n & 1 for n, name in enumerate(HIDE) if name}

        def seen(name, body):
            return body if show[name] else {**body, "show_in_tooltip": False}

        for old, name in (("Enchantments", "enchantments"), ("StoredEnchantments", "stored_enchantments")):
            if old in tag:
                levels = {full("sweeping_edge" if bare(e["id"]) == "sweeping" else e["id"]): Num(max(0, min(255, int(e.get("lvl", 1))))) for e in tag.pop(old) if isinstance(e, dict) and e.get("id")}
                if levels:
                    c[name] = seen("enchantments", {"levels": levels})
                else:
                    c["enchantment_glint_override"] = True
        d = tag.pop("display", None)
        if isinstance(d, dict):
            if "Name" in d:
                c["custom_name"] = d["Name"]
            if "Lore" in d:
                c["lore"] = list(d["Lore"])
            if "color" in d:
                c["dyed_color"] = seen("dyed_color", {"rgb": Num(int(d["color"]))})
            if "MapColor" in d:
                c["map_color"] = Num(int(d["MapColor"]))
        for old, name in (("Damage", "damage"), ("CustomModelData", "custom_model_data"), ("RepairCost", "repair_cost"), ("map", "map_id")):
            if old in tag:
                c[name] = Num(int(tag.pop(old)))
        if truthy(tag.pop("Unbreakable", 0)):
            c["unbreakable"] = seen("unbreakable", {})
        if "AttributeModifiers" in tag:
            rows = [{"type": full(m.get("AttributeName", "")), "name": m.get("Name", ""), "uuid": m.get("UUID"), "amount": Num(float(m.get("Amount", 0)), "d"), "operation": OPS.get(int(m.get("Operation", 0)), "add_value"),
                     "slot": m.get("Slot", "any")} for m in tag.pop("AttributeModifiers")]
            c["attribute_modifiers"] = seen("attribute_modifiers", {"modifiers": rows})
        for old, name in (("CanDestroy", "can_break"), ("CanPlaceOn", "can_place_on")):
            if old in tag:
                rows = []
                for b in tag.pop(old):
                    m = re.match(r"([^\[{]+)(?:\[([^\]]*)\])?", b)
                    st = dict(p.split("=", 1) for p in (m.group(2) or "").split(",") if "=" in p)
                    rows.append({"blocks": full(self.rename(m.group(1).strip())), **({"state": st} if st else {})})
                c[name] = seen(name, {"predicates": rows})
        pot = {}
        if "Potion" in tag:
            pot["potion"] = full(tag.pop("Potion"))
        if "CustomPotionColor" in tag:
            pot["custom_color"] = Num(int(tag.pop("CustomPotionColor")))
        for k in ("CustomPotionEffects", "custom_potion_effects"):
            if k in tag:
                pot["custom_effects"] = [self.effect(e) for e in tag.pop(k)]
        if pot:
            c["potion_contents"] = pot
        if "SkullOwner" in tag:
            c["profile"] = self.profile(tag.pop("SkullOwner"))
        if "Trim" in tag:
            c["trim"] = seen("trim", dict(tag.pop("Trim")))
        if "pages" in tag:
            pages = list(tag.pop("pages"))
            if "title" in tag or "author" in tag or bare(item) == "written_book":
                c["written_book_content"] = {"title": str(tag.pop("title", "")), "author": str(tag.pop("author", "")), **({"generation": Num(int(tag.pop("generation")))} if "generation" in tag else {}), "pages": pages}
                for k in ("resolved", "filtered_title", "filtered_pages"):
                    tag.pop(k, None)
            else:
                c["writable_book_content"] = {"pages": pages}
        if "Fireworks" in tag:
            f = tag.pop("Fireworks")
            c["fireworks"] = {"flight_duration": Num(int(f.get("Flight", 1)), "b"), "explosions": [self.burst(e) for e in f.get("Explosions", [])]}
        if "Explosion" in tag:
            c["firework_explosion"] = self.burst(tag.pop("Explosion"))
        if "ChargedProjectiles" in tag or "Charged" in tag:
            c["charged_projectiles"] = [self.stack(x) for x in tag.pop("ChargedProjectiles", []) if x]
            tag.pop("Charged", None)
        if "Items" in tag and bare(item).endswith("bundle"):
            c["bundle_contents"] = [self.stack(x) for x in tag.pop("Items")]
        if "LodestonePos" in tag:
            p = tag.pop("LodestonePos")
            c["lodestone_tracker"] = {"target": {"pos": snbt.Arr("I", [Num(int(p.get(k, 0))) for k in "XYZ"]), "dimension": full(tag.pop("LodestoneDimension", "overworld"))}, "tracked": truthy(tag.pop("LodestoneTracked", 1))}
        be = tag.pop("BlockEntityTag", None)
        if isinstance(be, dict):
            be = dict(be)
            if "Items" in be:
                c["container"] = [{"slot": Num(int(x.get("Slot", 0))), "item": self.stack({k: v for k, v in x.items() if k != "Slot"})} for x in be.pop("Items")]
            if "LootTable" in be:
                c["container_loot"] = {"loot_table": be.pop("LootTable"), **({"seed": be.pop("LootTableSeed")} if "LootTableSeed" in be else {})}
            if "Patterns" in be or "Base" in be:
                self.note(_tr("The patterns of a banner or shield have to be made again."))
                be.pop("Patterns", None), be.pop("Base", None)
            be.pop("id", None)
            if be:
                c["block_entity_data"] = {"id": full(re.sub(r"^(minecraft:)?(white|light_gray|gray|black|brown|red|orange|yellow|lime|green|cyan|light_blue|blue|purple|magenta|pink)_(shulker_box|banner)$", r"\3", item or "chest")), **self.nbt(be)}
        en = tag.pop("EntityTag", None)
        if isinstance(en, dict):
            egg = bare(item).removesuffix("_spawn_egg") if bare(item).endswith("_spawn_egg") else bare(item)
            c["entity_data"] = {"id": full(en.get("id", egg)), **self.nbt({k: v for k, v in en.items() if k != "id"})}
        if hide >> 5 & 1:
            c["hide_additional_tooltip"] = {}
        if tag:
            c["custom_data"] = tag
        return Conv(ITEMS, self.b, self.tell, self.note).components(c) if self.b > ITEMS else {full(k): v for k, v in c.items()}

    def effect(self, e):
        """{Id:1,Amplifier:0b} -> {id:"minecraft:speed",amplifier:0}"""
        if not isinstance(e, dict):
            return e
        i = e.get("Id", e.get("id", 1))
        if not isinstance(i, str):
            i = full(EFFECTS[int(i) - 1] if 0 < int(i) <= len(EFFECTS) else "speed")
        out = {"id": full(i)}
        for old, new, t in (("Amplifier", "amplifier", "b"), ("Duration", "duration", "i"), ("Ambient", "ambient", "b"), ("ShowParticles", "show_particles", "b"), ("ShowIcon", "show_icon", "b")):
            v = e.get(old, e.get(new))
            if v is not None:
                out[new] = Num(int(v), t)
        return out

    @staticmethod
    def profile(o):
        if isinstance(o, str):
            return {"name": o}
        props = [{"name": "textures", "value": t.get("Value", ""), **({"signature": t["Signature"]} if "Signature" in t else {})} for t in o.get("Properties", {}).get("textures", [])]
        name = o.get("Name")
        return {**({"name": name} if isinstance(name, str) and re.fullmatch(r"[!-~]{1,16}", name) else {}), **({"id": o["Id"]} if "Id" in o else {}), **({"properties": props} if props else {})}

    @staticmethod
    def burst(e):
        shape = ("small_ball", "large_ball", "star", "creeper", "burst")[min(4, int(e.get("Type", 0)))]
        return {"shape": shape, **({"colors": e["Colors"]} if "Colors" in e else {}), **({"fade_colors": e["FadeColors"]} if "FadeColors" in e else {}),
                **({"has_trail": True} if truthy(e.get("Trail", 0)) else {}), **({"has_twinkle": True} if truthy(e.get("Flicker", 0)) else {})}

    def stack(self, s):
        """An item inside NBT: {id,Count,tag} -> {id,count,components}."""
        if not isinstance(s, dict) or not s:
            return s
        out = {}
        for k, v in s.items():
            if k == "id":
                out[k] = self.rename(v)
            elif k == "Count" and self.x(ITEMS):
                self.tell(_tr("item data became components"))
                out["count"] = Num(int(v))
            elif k == "tag" and self.x(ITEMS) and isinstance(v, dict):
                if v:
                    out["components"] = self.item_tag(s.get("id", ""), v)
            elif k == "components" and isinstance(v, dict):
                out[k] = self.components(v)
            else:
                out[k] = v
        return out

    def components(self, comps):
        """Components of one version as they are written in the new one. Keys starting with ! and ~ rules are left alone."""
        c = {(full(k)): v for k, v in comps.items()}
        n = "minecraft:"
        hidden = []
        if self.x(ENCH_DATA) or self.x(PLAIN):
            am = c.get(n + "attribute_modifiers")
            rows = am.get("modifiers", []) if isinstance(am, dict) else am if isinstance(am, list) else []
            new = []
            for m in rows:
                m = dict(m)
                if "id" not in m:
                    m["id"] = self.mod_id(m.get("name"), m.get("uuid"))
                m.pop("name", None), m.pop("uuid", None)
                m["type"] = self.attr(m.get("type", ""))
                new.append(m)
            if rows:
                c[n + "attribute_modifiers"] = {**am, "modifiers": new} if isinstance(am, dict) else new
        if self.x(PLAIN):
            if c.pop(n + "fire_resistant", None) is not None:
                c[n + "damage_resistant"] = {"types": "#minecraft:is_fire"}
            f = c.get(n + "food")
            if isinstance(f, dict) and set(f) & {"eat_seconds", "effects", "using_converts_to"}:
                f = dict(f)
                eat = {"consume_seconds": f.pop("eat_seconds", Num(1.6, "f"))}
                eff = f.pop("effects", [])
                if eff:
                    eat["on_consume_effects"] = [{"type": "minecraft:apply_effects", "effects": [e.get("effect", e)], "probability": e.get("probability", Num(1.0, "f"))} for e in eff]
                c[n + "consumable"] = eat
                if "using_converts_to" in f:
                    c[n + "use_remainder"] = f.pop("using_converts_to")
                c[n + "food"] = f
                self.tell(_tr("food became two components"))
        cmd = c.get(n + "custom_model_data")
        if self.x(MODEL) and isinstance(cmd, (int, float)):
            c[n + "custom_model_data"] = {"floats": [Num(float(cmd), "f")]}
            self.tell(_tr("custom_model_data became a list"))
        for k in ("custom_name", "item_name"):
            if n + k in c:
                c[n + k] = self.json_string(c[n + k])
        if isinstance(c.get(n + "lore"), list):
            c[n + "lore"] = [self.json_string(x) for x in c[n + "lore"]]
        book = c.get(n + "written_book_content")
        if isinstance(book, dict) and "pages" in book:
            c[n + "written_book_content"] = {**book, "pages": [{**p, "raw": self.json_string(p["raw"])} if isinstance(p, dict) and "raw" in p else self.json_string(p) for p in book["pages"]]}
        if self.x(TEXT):
            for k in ("enchantments", "stored_enchantments", "dyed_color", "attribute_modifiers", "unbreakable", "can_break", "can_place_on", "trim", "jukebox_playable"):
                v = c.get(n + k)
                if not isinstance(v, dict):
                    continue
                v = dict(v)
                if v.pop("show_in_tooltip", True) in (False, 0):
                    hidden.append(n + k)
                c[n + k] = v.get("levels", v) if k.endswith("enchantments") else v.get("rgb", v) if k == "dyed_color" else v.get("modifiers", v) if k == "attribute_modifiers" else \
                    v.get("predicates", v) if k.startswith("can_") else v.get("song", v) if k == "jukebox_playable" else v
            tip = {}
            if c.pop(n + "hide_additional_tooltip", None) is not None:
                hidden += [n + k for k in EXTRA_TOOLTIP]
            if c.pop(n + "hide_tooltip", None) is not None:
                tip["hide_tooltip"] = True
            if hidden:
                tip["hidden_components"] = hidden
            if tip:
                c[n + "tooltip_display"] = tip
                self.tell(_tr("hidden lines of items"))
        pot = c.get(n + "pot_decorations")
        if self.x(TYPED) and isinstance(pot, list):
            c[n + "pot_decorations"] = {side: {"id": i} for side, i in zip(("back", "left", "right", "front"), pot) if bare(i) != "brick"}
        for k in ("container", "bundle_contents", "charged_projectiles"):
            v = c.get(n + k)
            if isinstance(v, list):
                c[n + k] = [{**x, "item": self.stack(x["item"])} if isinstance(x, dict) and "item" in x else self.stack(x) for x in v]
        if isinstance(c.get(n + "use_remainder"), dict):
            c[n + "use_remainder"] = self.stack(c[n + "use_remainder"])
        for k in ("entity_data", "block_entity_data", "bucket_entity_data"):
            if isinstance(c.get(n + k), dict):
                c[n + k] = self.nbt(c[n + k])
        return c

    # ----- entities and blocks -----
    def nbt(self, v, key=""):
        """Any NBT: entities, block entities, storages. Only what is recognized changes."""
        if isinstance(v, snbt.Arr):
            return v
        if isinstance(v, list):
            return [self.nbt(x, key) for x in v]
        if not isinstance(v, dict):
            return v
        if (isinstance(v.get("id"), str) and ("Count" in v or "tag" in v or "components" in v)) or (key in STACKS and ("tag" in v or "Count" in v or "components" in v)):
            return self.stack(v)
        out, eq, drop = {}, {}, {}
        for k, x in v.items():
            if k == "CustomName":
                out[k] = self.json_string(x)
            elif k == "text" and isinstance(x, str) and x[:1] in '{["' and self.x(TEXT):
                out[k] = self.json_string(x)
            elif k == "messages" and isinstance(x, list):
                out[k] = [self.json_string(m) for m in x]
            elif k in ("Attributes", "attributes") and isinstance(x, list):
                out["attributes" if self.b >= ENCH_DATA else k] = [self.attribute(m) for m in x]
            elif k == "SkullOwner" and self.x(ITEMS):
                out["profile"] = self.profile(x)
            elif k in ("ActiveEffects", "active_effects") and self.x(EFFECT_IDS):
                self.tell(_tr("effect data"))
                out["active_effects"] = [self.effect(e) for e in x]
            elif k == "Effects" and self.x(ITEMS) and isinstance(x, list):
                out["potion_contents"] = {"custom_effects": [self.effect(e) for e in x]}
            elif k in ("Fuse",) and self.x(SHORT_GRASS) and "ExplosionRadius" not in v and "powered" not in v:
                out["Fuse"] = x
            elif self.x(TEXT) and k in ("HandItems", "ArmorItems") and isinstance(x, list):
                self.tell(_tr("equipment of mobs"))
                eq.update({s: self.stack(i) for s, i in zip(HANDS if k == "HandItems" else WEAR, x) if i})
            elif self.x(TEXT) and k in ("HandDropChances", "ArmorDropChances") and isinstance(x, list):
                drop.update(dict(zip(HANDS if k[0] == "H" else WEAR, x)))
            elif self.x(TEXT) and k in ("SaddleItem", "ArmorItem", "body_armor_item"):
                eq["saddle" if k == "SaddleItem" else "body"] = self.stack(x)
            elif self.x(TEXT) and k == "FallDistance":
                out["fall_distance"] = Num(float(x), "d")
            elif k == "Passengers" and isinstance(x, list):
                out[k] = [self.nbt(p) for p in x]
            elif k == "id" and isinstance(x, str):
                out[k] = self.rename(x, "entity")
            elif k == "Name" and isinstance(x, str):
                out[k] = self.rename(x, "block")
            else:
                out[k] = self.nbt(x, k)
        if eq:
            out["equipment"] = {**out.get("equipment", {}), **eq}
        if drop:
            out["drop_chances"] = drop
        return out

    def attribute(self, m):
        if not isinstance(m, dict):
            return m
        if not self.x(ENCH_DATA):
            return {k: self.attr(v) if k in ("Name", "id") and isinstance(v, str) else v for k, v in m.items()}
        self.tell(_tr("attribute data"))
        out = {"id": self.attr(full(m.get("Name", m.get("id", ""))))}
        if "Base" in m or "base" in m:
            out["base"] = m.get("Base", m.get("base"))
        mods = m.get("Modifiers", m.get("modifiers"))
        if mods:
            out["modifiers"] = [{"id": self.mod_id(x.get("Name"), x.get("UUID")), "amount": x.get("Amount", Num(0, "d")), "operation": OPS.get(int(x.get("Operation", 0)), "add_value")} for x in mods]
        return out

    def path(self, p):
        """An NBT path: SelectedItem.tag.x -> SelectedItem.components."minecraft:custom_data".x"""
        old = p
        if self.x(ITEMS):
            simple = {"Damage": "damage", "Enchantments": "enchantments", "CustomModelData": "custom_model_data", "display.Name": "custom_name", "display.Lore": "lore", "Potion": "potion_contents.potion"}

            def tag(m):
                rest = m.group(2) or ""
                for k, n in simple.items():
                    if rest == "." + k or rest.startswith(f".{k}.") or rest.startswith(f".{k}["):
                        a, _, b = n.partition(".")
                        return f'{m.group(1)}.components."minecraft:{a}"' + (f".{b}" if b else "") + rest[len(k) + 1:]
                return f'{m.group(1)}.components."minecraft:custom_data"{rest}'

            p = re.sub(r"^((?:[\w.\[\]{}:\"-]*\.)?(?:SelectedItem|Item|HandItems\[[^\]]*\]|ArmorItems\[[^\]]*\]|Inventory\[[^\]]*\]|EnderItems\[[^\]]*\]|Items\[[^\]]*\]|item))\.tag\b(.*)$", tag, p)
            p = re.sub(r"^((?:[\w.\[\]{}:\"-]*\.)?(?:SelectedItem|Item|HandItems\[[^\]]*\]|ArmorItems\[[^\]]*\]|Inventory\[[^\]]*\]|EnderItems\[[^\]]*\]|Items\[[^\]]*\]|item))\.Count$", r"\1.count", p)
        if self.x(TEXT):
            for k, names in (("HandItems", HANDS), ("ArmorItems", WEAR)):
                p = re.sub(rf"\b{k}\[([0-3])\]", lambda m, names=names: "equipment." + names[min(int(m.group(1)), len(names) - 1)], p)
            p = re.sub(r"\bFallDistance\b", "fall_distance", p)
        p = re.sub(r"\{.*?\}(?=[.\]]|$)", lambda m: self.snbt_text(m.group(0)), p) if "{" in p else p
        if p != old:
            self.tell(_tr("paths to item data"))
        return p

    def snbt_text(self, s, key=""):
        """The text of a NBT value converted; as it was when nothing changes (to keep how the person wrote it) or when it cannot be read."""
        try:
            v = snbt.loads(s, self.a >= TEXT)
        except V.Bad:
            return s
        new = self.nbt(v, key)
        return s if new == v else snbt.dumps(new)

    def selector(self, s):
        if "nbt=" not in s:
            return s
        out, i = "", 0
        for m in re.finditer(r"\bnbt\s*=\s*!?\s*", s):
            if m.end() < i or s[m.end():m.end() + 1] != "{":
                continue
            try:
                _n, e = V.parse(s, "new" if self.a >= TEXT else "old", m.end(), whole=False)
            except V.Bad:
                continue
            out += s[i:m.end()] + self.snbt_text(s[m.end():e])
            i = e
        return out + s[i:]

    # ----- commands -----
    def item(self, tok, predicate=False):
        """minecraft:stick{a:1} or stick[custom_data={a:1}]"""
        m = re.match(r"([^\[{]+)", tok)
        if not m:
            return tok
        name, rest = m.group(1), tok[m.end():]
        new = self.rename(name)
        if rest[:1] == "{" and self.x(ITEMS):
            comps = self.item_tag(name, snbt.loads(rest))
            if not predicate:
                return snbt.item_text(new, comps)
            body = []
            for k, v in comps.items():
                k = bare(k)
                if k == "custom_data":
                    body.append(f"{k}~{snbt.dumps(v)}")
                elif k.endswith("enchantments"):
                    lv = v.get("levels", v)
                    body.append(f"{k}~[" + ",".join(f'{{enchantments:"{e}",levels:{int(n)}}}' for e, n in lv.items()) + "]")
                elif k == "damage":
                    body.append(f"damage~{{damage:{int(v)}}}")
                else:
                    body.append(f"{k}={snbt.dumps(v)}")
            return new + (f"[{','.join(body)}]" if body else "")
        if rest[:1] == "[" and not predicate and self.a >= ITEMS:
            base, comps, gone = snbt.item_parts(tok, self.a >= TEXT)
            c2 = self.components(comps)
            return new + rest if c2 == {full(k): v for k, v in comps.items()} else snbt.item_text(new, c2, gone)
        return new + rest

    def block(self, tok):
        m = re.match(r"([^\[{]+)(\[[^\]]*\])?(\{.*)?$", tok, re.S)
        return self.rename(m.group(1), "block") + (m.group(2) or "") + (self.snbt_text(m.group(3)) if m.group(3) else "") if m else tok

    def in_command(self, s):
        """A command inside a text ("/give ...")."""
        slash = "/" if s.startswith("/") else ""
        return slash + self.command(s[len(slash):]) if s[len(slash):] else s

    def command(self, line):
        toks = [t for t, _a, _b in cmdtree.spans(line)]
        if not toks:
            return line
        new, heads = list(toks), [0] + [i + 1 for i, t in enumerate(toks) if t == "run" and i + 1 < len(toks)]
        for n, h in enumerate(heads):
            self.one(new, h, heads[n + 1] - 1 if n + 1 < len(heads) else len(toks))
        for i, t in enumerate(new):
            if t and t[:1] == "@" and t == toks[i]:
                new[i] = self.selector(t)
        if new == toks:
            return line
        out, at = "", 0
        for (_t, a, b), n in zip(cmdtree.spans(line), new):
            if n is None:
                at = b
                continue
            out += line[at:a] + n
            at = b
        return out + line[at:]

    def one(self, t, h, end):
        """Changes in place the tokens h..end of one command."""
        cmd = t[h].removeprefix("minecraft:")

        def each(fn, frm=h + 1):
            for i in range(frm, end):
                r = fn(t[i], i) if t[i] else None
                if r is not None:
                    t[i] = r

        def get(i):
            return t[i] if i < end else ""

        if cmd in ("give", "clear") and get(h + 2):
            t[h + 2] = self.item(t[h + 2], cmd == "clear")
        elif cmd == "item":
            each(lambda x, i: self.item(x) if get(i - 1) == "with" else None)
        elif cmd == "loot":
            each(lambda x, i: self.item(x) if re.match(r"[a-z0-9_.:]+[\[{]", x) else None)
        elif cmd in ("setblock", "fill", "clone"):
            each(lambda x, i: self.block(x) if re.match(r"#?[a-z]", x) and x not in ("destroy", "hollow", "keep", "outline", "replace", "filtered", "force", "masked", "move", "normal", "strict") else None)
        elif cmd == "summon":
            if get(h + 1):
                t[h + 1] = self.rename(t[h + 1], "entity")
                if self.x(PLAIN) and bare(t[h + 1]) in ("boat", "chest_boat"):
                    m = re.search(r'\bType:"?(\w+)"?,?', get(h + 5))
                    wood = m.group(1) if m else "oak"
                    t[h + 1] = wood + ("_chest" if bare(t[h + 1]).startswith("chest") else "") + ("_raft" if wood == "bamboo" else "_boat")
                    self.tell(_tr("names that changed"))
            each(lambda x, i: self.snbt_text(x) if x[:1] == "{" else None)
        elif cmd in ("data", "execute"):
            self.data(t, h, end)
            if cmd == "execute":
                each(lambda x, i: self.block(x) if i - 5 >= h and t[i - 4] == "block" and t[i - 5] in ("if", "unless") and t[i - 4] != "data" else None)
                each(lambda x, i: self.item(x, True) if i - 5 >= h and t[i - 4] == "items" and self.a >= ITEMS else None)
        elif cmd == "attribute":
            self.attribute_command(t, h, end)
        elif cmd == "gamerule" and get(h + 1) and self.x(RULES):
            self.gamerule(t, h)
        elif cmd == "particle" and get(h + 1) and self.x(ITEMS):
            self.particle(t, h, end)
        elif cmd == "particle" and get(h + 1):
            if self.a < ITEMS and bare(t[h + 1]) in ("block", "block_marker", "falling_dust") and get(h + 2):
                t[h + 2] = self.block(t[h + 2])
            t[h + 1] = re.sub(r"(block_state:\"?(?:minecraft:)?)grass\b", r"\1short_grass", t[h + 1]) if self.x(SHORT_GRASS) else t[h + 1]
        elif cmd == "enchant" and self.x(ITEMS) and bare(get(h + 2)) == "sweeping":
            t[h + 2] = "sweeping_edge"
        elif cmd in ("tellraw", "title", "bossbar", "team", "scoreboard", "kick", "dialog"):
            each(lambda x, i: self.text_token(x) if x[:1] in "{[" or (x[:1] == '"' and cmd != "kick") else None)

    def text_token(self, x):
        try:
            v = json.loads(x)
        except ValueError:
            if self.x(TEXT) and re.search(r"clickEvent|hoverEvent", x):
                try:
                    v = snbt.to_json(snbt.loads(x, True))
                except V.Bad:
                    return x
            else:
                return x
        new = self.text(v)
        return x if new == v else json.dumps(new, ensure_ascii=False, separators=(",", ":"))

    def data(self, t, h, end):
        """data get/merge/modify/remove, and the same targets in execute store / if data."""
        i = h + 1
        last = ""
        while i < end:
            w = t[i]
            if w in ("entity", "storage", "block") and i + 1 < end and t[i - 1] in ("get", "modify", "remove", "from", "string", "data", "result", "success", "merge"):
                i += 4 if w == "block" else 2
                if i < end and t[i][:1] == "{":
                    t[i] = self.snbt_text(t[i])
                elif i < end and not (t[i] in ("run", "if", "unless", "as", "at") and t[h] == "execute"):
                    last = t[i]
                    t[i] = self.path(t[i])
            elif w == "value" and i + 1 < end:
                v = t[i + 1]
                if v[:1] in "{[":
                    t[i + 1] = self.snbt_text(v, re.split(r"[.\[]", last)[-1] if last else "")
                elif v[:1] in "'\"" and self.x(TEXT) and re.search(r"(CustomName|custom_name\"?|item_name\"?|\btext|messages\[\d+\]|Lore\[.*\])$", last):
                    try:
                        t[i + 1] = snbt.dumps(self.json_string(snbt.loads(v)))
                    except V.Bad:
                        pass
                i += 1
            i += 1

    def attribute_command(self, t, h, end):
        if h + 2 < end:
            t[h + 2] = self.attr(t[h + 2])
        if h + 4 < end and t[h + 3] == "modifier" and self.x(ENCH_DATA):
            i = h + 5 + (t[h + 4] == "value")  # modifier value get <uuid>
            if i < end and re.fullmatch(r"[0-9a-fA-F]+(-[0-9a-fA-F]+){4}", t[i]):
                t[i] = self.mod_id("", t[i])
                self.tell(_tr("attribute modifiers"))
                if t[h + 4] == "add" and i + 3 < end:
                    t[i + 1] = None  # the name does not exist any more
        if h + 4 < end and t[h + 3] == "modifier" and t[h + 4] == "add" and self.x(ITEMS):
            t[end - 1] = OPS.get(t[end - 1], t[end - 1])

    def gamerule(self, t, h):
        old = t[h + 1]
        if old in OPPOSITE:
            t[h + 1] = OPPOSITE[old]
            if h + 2 < len(t) and t[h + 2] in ("true", "false"):
                t[h + 2] = "false" if t[h + 2] == "true" else "true"
            self.note(_tr("“{}” became “{}”, which means the opposite.").format(old, t[h + 1]))
        elif old == "doFireTick":
            t[h + 1] = "fire_spread_radius_around_player"
            if h + 2 < len(t):
                t[h + 2] = {"true": "128", "false": "0"}.get(t[h + 2], t[h + 2])
        elif old in ("spawnChunkRadius", "allowFireTicksAwayFromPlayer"):
            return self.note(_tr("The gamerule “{}” does not exist any more.").format(old))
        else:
            t[h + 1] = GAMERULES.get(old) or re.sub(r"([A-Z])", lambda m: "_" + m.group(1).lower(), old)
        if t[h + 1] != old:
            self.tell(_tr("gamerule names"))

    def particle(self, t, h, end):
        """particle dust 1 0 0 1 -> particle dust{color:[1,0,0],scale:1}"""
        p, a = bare(t[h + 1]), h + 2
        if "{" in p:
            return
        take = {"dust": 4, "dust_color_transition": 7, "block": 1, "block_marker": 1, "falling_dust": 1, "item": 1, "sculk_charge": 1, "shriek": 1}.get(p, 0)
        v = t[a:a + take]
        if p == "ambient_entity_effect":
            t[h + 1] = "entity_effect{color:[1.0,1.0,1.0,0.5]}"
        elif p == "entity_effect":
            t[h + 1] = "entity_effect{color:[1.0,1.0,1.0,1.0]}"
            self.note(_tr("The particle entity_effect has its colour in itself now: choose it."))
        elif not take or len(v) < take or a + take > end:
            return
        elif p == "dust":
            t[h + 1] = f"dust{{color:[{','.join(map(flt, v[:3]))}],scale:{flt(v[3])}}}"
        elif p == "dust_color_transition":
            t[h + 1] = f"dust_color_transition{{from_color:[{','.join(map(flt, v[:3]))}],scale:{flt(v[3])},to_color:[{','.join(map(flt, v[4:7]))}]}}"
        elif p == "item":
            t[h + 1] = f'item{{item:{self.particle_item(v[0])}}}'
        elif p in ("sculk_charge", "shriek"):
            t[h + 1] = f"{p}{{{'roll' if p == 'sculk_charge' else 'delay'}:{v[0]}}}"
        else:
            m = re.match(r"([^\[]+)(?:\[([^\]]*)\])?", v[0])
            st = dict(x.split("=", 1) for x in (m.group(2) or "").split(",") if "=" in x)
            name = self.rename(m.group(1), "block")
            t[h + 1] = f"{p}{{block_state:" + (f'{{Name:"{full(name)}",Properties:{snbt.dumps(st)}}}' if st else f'"{full(name)}"') + "}"
        for i in range(a, a + take):
            t[i] = None
        self.tell(_tr("particles"))

    def particle_item(self, s):
        name, _, tag = s.partition("{")
        return snbt.dumps({"id": full(self.rename(name)), "components": self.item_tag(name, snbt.loads("{" + tag))}) if tag else f'"{full(self.rename(name))}"'

    def function(self, text, at=lambda n: None):
        """A whole .mcfunction. at(line number) is told before each line, for the notes."""
        out, lines, i = [], text.split("\n"), 0
        while i < len(lines):
            at(i + 1)
            line = lines[i]
            while line.rstrip().endswith("\\") and i + 1 < len(lines):  # one command in several lines
                i += 1
                line = line.rstrip()[:-1] + lines[i].lstrip()
            i += 1
            body = line.lstrip()
            lead, dollar = line[:len(line) - len(body)], body.startswith("$")
            body = body[1:] if dollar else body
            if not body or body[0] == "#":
                out.append(line)
                continue
            try:
                out.append(lead + ("$" + self.macro(body) if dollar else self.command(body)))
            except (V.Bad, ValueError, TypeError, KeyError, AttributeError, IndexError):
                out.append(line)
                self.note(_tr("This line was left as it was: it could not be understood."))
        return "\n".join(out)

    def macro(self, body):
        """A line with $(name): each one is a word while the line is converted, and goes back to its place."""
        names = []

        def hide(m):
            names.append(m.group(0))
            return f"zq{len(names) - 1}zq"

        new = self.command(re.sub(r"\$\([^)]*\)", hide, body))
        for n, name in enumerate(names):
            if f'"zq{n}zq"' in new and f'"{name}"' not in body:
                new = new.replace(f'"zq{n}zq"', name)
            new = new.replace(f"zq{n}zq", name)
        return new

    # ----- JSON files -----
    def block_predicate(self, p):
        p = dict(p)
        if self.x(ITEMS) and "tag" in p:
            p["blocks"] = "#" + p.pop("tag").lstrip("#")
        if isinstance(p.get("blocks"), list):
            p["blocks"] = [self.rename(b, "block") for b in p["blocks"]]
        elif "blocks" in p:
            p["blocks"] = self.rename(p["blocks"], "block")
        if isinstance(p.get("nbt"), str):
            p["nbt"] = self.snbt_text(p["nbt"])
        return p

    def location(self, p):
        p = dict(p)
        if self.x(ITEMS):
            for old, new in (("biome", "biomes"), ("structure", "structures")):
                if old in p:
                    p[new] = p.pop(old)
        if isinstance(p.get("block"), dict):
            p["block"] = self.block_predicate(p["block"])
        return p

    def item_predicate(self, p):
        if not isinstance(p, dict):
            return p
        p = dict(p)
        if self.x(ENCH_DATA) and p.get("items") in ("#minecraft:music_discs", "#music_discs"):
            p.pop("items")
            p["predicates"] = {**p.get("predicates", {}), "minecraft:jukebox_playable": {}}
        if isinstance(p.get("items"), list):
            p["items"] = [self.rename(i) for i in p["items"]]
        elif "items" in p:
            p["items"] = self.rename(p["items"])
        if isinstance(p.get("components"), dict) and not self.x(ITEMS):
            p["components"] = snbt.to_json(self.components(p["components"]))
        if not self.x(ITEMS):
            return p
        if "item" in p:
            p["items"] = self.rename(p.pop("item"))
        pred = {}
        if bare(p.get("tag", "")) == "music_discs" and self.x(ENCH_DATA):  # that group does not exist any more
            p.pop("tag")
            pred["minecraft:jukebox_playable"] = {}
        if "tag" in p:
            p["items"] = "#" + p.pop("tag").lstrip("#")
        if "durability" in p:
            pred["minecraft:damage"] = {"durability": p.pop("durability")}
        for old in ("enchantments", "stored_enchantments"):
            if old in p:
                rows = [{("enchantments" if k == "enchantment" else k): ("minecraft:sweeping_edge" if v in ("minecraft:sweeping", "sweeping") else v) for k, v in e.items()} for e in p.pop(old)]
                pred["minecraft:" + old] = rows
        if "potion" in p:
            pred["minecraft:potion_contents"] = p.pop("potion")
        if "nbt" in p:
            comps = self.item_tag("", snbt.loads(p.pop("nbt")))
            data = comps.pop("minecraft:custom_data", None)
            if data is not None:
                pred["minecraft:custom_data"] = snbt.dumps(data)  # as text, to keep the 1b
            for k in ("enchantments", "stored_enchantments"):
                lv = comps.pop("minecraft:" + k, None)
                if lv:
                    pred.setdefault("minecraft:" + k, []).extend({"enchantments": e, "levels": int(n)} for e, n in lv.get("levels", lv).items())
            if "minecraft:damage" in comps:
                pred.setdefault("minecraft:damage", {})["damage"] = int(comps.pop("minecraft:damage"))
            if comps:
                p["components"] = snbt.to_json(comps)
        if pred:
            p["predicates"] = pred
            self.tell(_tr("conditions about items"))
        return p

    def entity(self, p):
        if not isinstance(p, dict):
            return p
        out = {}
        for k, v in p.items():
            k2 = bare(k)
            if k2 == "equipment" and isinstance(v, dict):
                v = {s: self.item_predicate(i) for s, i in v.items()}
            elif k2 == "slots" and isinstance(v, dict):
                v = {s: self.item_predicate(i) for s, i in v.items()}
            elif k2 in ("location", "stepping_on", "movement_affected_by") and isinstance(v, dict):
                v = self.location(v)
            elif k2 in ("vehicle", "passenger", "targeted_entity") and isinstance(v, dict):
                v = self.entity(v)
            elif k2 == "nbt" and isinstance(v, str):
                v = self.snbt_text(v)
            elif k2 in ("type", "entity_type"):
                v = [self.entity_type(x) for x in v] if isinstance(v, list) else self.entity_type(v)
            elif k2 == "type_specific" and isinstance(v, dict):
                v = dict(v)
                kind = bare(v.pop("type", "any"))
                if "looking_at" in v:
                    v["looking_at"] = self.entity(v["looking_at"])
                if self.x(ENCH_DATA) and isinstance(v.get("gamemode"), str):
                    v["gamemode"] = [v["gamemode"]]
                if self.x(TEXT) and kind in SUBPREDICATES and "variant" in v:
                    out["minecraft:components" if self.b >= PREDICATES else "components"] = {f"minecraft:{kind}/variant": v["variant"]}
                    self.tell(_tr("conditions about entities"))
                    continue
                if self.b >= PREDICATES:
                    out["minecraft:type_specific/" + {"slime": "cube_mob"}.get(kind, kind)] = v
                    self.tell(_tr("conditions about entities"))
                    continue
                v = {"type": kind if self.a < ITEMS and self.b < ITEMS else full(kind), **v}
            if self.x(PREDICATES):
                k = "minecraft:" + {"type": "entity_type"}.get(k2, k2)
                self.tell(_tr("conditions about entities"))
            out[k] = v
        return out

    def entity_type(self, t):
        if self.x(PLAIN) and bare(t) in ("boat", "chest_boat"):
            self.tell(_tr("names that changed"))
            return "#minecraft:boat" if bare(t) == "boat" else "minecraft:oak_chest_boat"
        return self.rename(t, "entity")

    def damage(self, p):
        if not isinstance(p, dict):
            return p
        p = {k: self.entity(v) if k in ("source_entity", "direct_entity") and isinstance(v, dict) else self.damage(v) if k == "type" else v for k, v in p.items()}
        if self.x(TYPED) and isinstance(p.get("tags"), list):
            p["tags"] = [{**t, "id": "#" + t["id"].lstrip("#")} if isinstance(t, dict) and "id" in t else t for t in p["tags"]]
        return p

    def someone(self, p):
        """An entity written without a condition around it: since 26.3 the condition is needed."""
        p = self.entity(p)
        return {"type": "minecraft:entity_properties", "entity": "this", "predicate": p} if self.x(TYPED) else p

    def who(self, v):
        return LOOTERS.get(v, v) if self.x(ENCH_DATA) and isinstance(v, str) else v

    def conditions(self, v):
        """A list of conditions: since 26.3 it is one condition."""
        if not isinstance(v, list):
            return self.condition(v) if isinstance(v, dict) and ("condition" in v or self.a >= TYPED) else v
        v = [self.condition(c) for c in v]
        if not self.x(TYPED):
            return v
        return v[0] if len(v) == 1 else {"type": "minecraft:all_of", "terms": v}

    def condition(self, c):
        if not isinstance(c, dict):
            return c
        c = dict(c)
        key = "condition" if "condition" in c else "type"
        kind = bare(c.get(key, ""))
        if kind == "random_chance_with_looting" and self.x(ENCH_DATA):
            base, more = c.pop("chance", 0), c.pop("looting_multiplier", 0)
            c.update({key: "minecraft:random_chance_with_enchanted_bonus", "unenchanted_chance": base, "enchanted_chance": {"type": "minecraft:linear", "base": round(base + more, 6), "per_level_above_first": more}, "enchantment": "minecraft:looting"})
            self.tell(_tr("looting in loot tables"))
        elif kind == "alternative":
            c[key] = "minecraft:any_of"
        if "terms" in c:
            c["terms"] = [self.condition(x) for x in c["terms"]]
        if "term" in c:
            c["term"] = self.condition(c["term"])
        if "entity" in c:
            c["entity"] = self.who(c["entity"])
        if "predicate" in c:
            fn = {"entity_properties": self.entity, "match_tool": self.item_predicate, "location_check": self.location, "damage_source_properties": self.damage}.get(kind)
            c["predicate"] = fn(c["predicate"]) if fn and isinstance(c["predicate"], dict) else c["predicate"]
        if "block" in c and kind == "block_state_property":
            c["block"] = self.rename(c["block"], "block")
        for k in ("value", "chance", "range"):
            if k in c:
                c[k] = self.provider(c[k])
        if self.x(TYPED) and key == "condition":
            self.tell(_tr("loot tables and conditions of 26.3"))
            if kind == "reference":
                return c.get("name", "")
            if kind == "block_state_property":
                return {"type": "minecraft:match_block", "blocks": full(c["block"]), **({"state": c["properties"]} if c.get("properties") else {})}
            c = {"type": full(c.pop("condition")), **c}
        return c

    def provider(self, v):
        """Numbers that come from a score: {type: score, target: {type: context, target: killer}}"""
        if isinstance(v, dict):
            if self.x(TYPED) and "type" not in v and "min" in v and "max" in v:
                v = {"type": "minecraft:uniform", **v}
            return {k: self.who(x) if k == "target" and isinstance(x, str) else self.provider(x) for k, x in v.items()}
        return v

    def functions(self, v):
        if isinstance(v, dict):
            v = [v]
        if not isinstance(v, list):
            return v
        return [y for x in v for y in self.loot_function(x)]

    def loot_function(self, f):
        """One item function -> a list, because set_nbt may become two."""
        if not isinstance(f, dict):
            return [f]
        f, more = dict(f), []
        key = "function" if "function" in f else "type"
        kind = bare(f.get(key, ""))
        conds = {"conditions": self.conditions(f.pop("conditions"))} if "conditions" in f else {}
        if self.x(TYPED) and conds:
            conds = {"condition": conds["conditions"]}
        if "condition" in f and key == "type":
            f["condition"] = self.condition(f["condition"])
        if "modifier" in f:
            f["modifier"] = self.functions(f["modifier"])
        if kind == "sequence" and "functions" in f:
            f["functions"] = self.functions(f["functions"])
        for k in ("entity", "source"):
            if k in f:
                f[k] = self.who(f[k])
        if isinstance(f.get("source"), dict):
            f["source"] = self.provider(f["source"])
        for k in ("count", "limit", "levels", "damage"):
            if k in f:
                f[k] = self.provider(f[k])
        if self.x(ITEMS):
            if kind == "set_nbt":
                comps = self.item_tag("", snbt.loads(f.pop("tag", "{}")))
                data = comps.pop("minecraft:custom_data", None)
                rows = ([{"function": "minecraft:set_custom_data", "tag": snbt.dumps(data)}] if data is not None else []) + ([{"function": "minecraft:set_components", "components": snbt.to_json(comps)}] if comps else [])
                if not rows:
                    return []
                f, more = rows[0], rows[1:]
            elif kind == "copy_nbt":
                ops = [o for o in f.get("ops", []) if not str(o.get("target", "")).startswith("BlockEntityTag")]
                if len(ops) != len(f.get("ops", [])):
                    f = {"function": "minecraft:copy_components", "source": "block_entity", "include": ["minecraft:custom_name", "minecraft:container", "minecraft:lock", "minecraft:container_loot", "minecraft:block_entity_data"]}
                else:
                    f = {**f, "function": "minecraft:copy_custom_data", "ops": ops}
                self.tell(_tr("item data became components"))
            elif kind == "set_contents":
                f.pop("type", None)
                f["component"] = "minecraft:container"
            elif kind == "set_lore" and "mode" not in f:
                f["mode"] = "replace_all" if f.pop("replace", False) else "append"
            elif kind == "set_attributes":
                f["modifiers"] = [{**m, "operation": OPS.get(m.get("operation"), m.get("operation"))} for m in f.get("modifiers", [])]
        if kind == "set_attributes" and (self.x(ENCH_DATA) or self.x(PLAIN)):
            f["modifiers"] = [{**{k: v for k, v in m.items() if k not in ("name", "id")}, "attribute": self.attr(full(m.get("attribute", ""))), "id": m.get("id") if ":" in str(m.get("id", "")) else self.mod_id(m.get("name"), m.get("id"))} for m in f.get("modifiers", [])]
        if self.x(ENCH_DATA):
            if kind == "looting_enchant":
                f[key], f["enchantment"] = "minecraft:enchanted_count_increase", "minecraft:looting"
                self.tell(_tr("looting in loot tables"))
            elif kind == "enchant_randomly":
                f["options"] = f.pop("enchantments", None) or f.get("options") or "#minecraft:on_random_loot"
            elif kind == "enchant_with_levels" and "options" not in f:
                f["options"] = "#minecraft:on_random_loot" if f.get("treasure") else "#minecraft:in_enchanting_table"
            f.pop("treasure", None)
        if kind == "set_custom_model_data" and self.x(MODEL) and "value" in f:
            f["floats"] = {"values": [f.pop("value")], "mode": "replace_all"}
        if kind == "copy_components" and self.x(TEXT):
            for k in ("include", "exclude"):
                if k in f:
                    f[k] = list(dict.fromkeys("minecraft:tooltip_display" if bare(c) in ("hide_additional_tooltip", "hide_tooltip") else c for c in f[k]))
        if kind == "set_components" and not self.x(ITEMS) and isinstance(f.get("components"), dict):
            f["components"] = snbt.to_json(self.components(f["components"]))
        if "name" in f and kind == "set_name":
            f["name"] = self.text(f["name"])
        if kind == "set_lore":
            f["lore"] = [self.text(x) for x in f.get("lore", [])]
        if "entries" in f:
            f["entries"] = [self.entry(e) for e in f["entries"]]
        if "item_filter" in f:
            f["item_filter"] = self.item_predicate(f["item_filter"])
        out = []
        for n, x in enumerate([f, *more]):
            x = {**x, **conds}
            if self.x(TYPED) and "function" in x:
                self.tell(_tr("loot tables and conditions of 26.3"))
                if bare(x["function"]) == "reference":
                    out.append(x.get("name", ""))
                    continue
                if bare(x["function"]) == "exploration_map":
                    x["destination"] = "#" + x.get("destination", "minecraft:on_treasure_maps").lstrip("#")
                x = {"type": full(x.pop("function")), **x}
            out.append(x)
        return out

    def entry(self, e):
        e = dict(e)
        kind = bare(e.get("type", ""))
        if kind == "loot_table" and self.x(ITEMS) and "name" in e:
            e["value"] = e.pop("name")
        if kind == "item" and "name" in e:
            e["name"] = self.rename(e["name"])
        if kind == "tag" and self.x(TYPED) and "name" in e:
            e["items"] = "#" + e.pop("name").lstrip("#")
        if "children" in e:
            e["children"] = [self.entry(x) for x in e["children"]]
        if isinstance(e.get("value"), dict):
            e["value"] = self.table(e["value"])
        return self.holder(e)

    def holder(self, o):
        """What has conditions and functions: entries, pools and tables."""
        if "conditions" in o:
            v = self.conditions(o.pop("conditions"))
            if v != [] and not (isinstance(v, dict) and v.get("terms") == []):
                o["condition" if self.x(TYPED) else "conditions"] = v
        elif "condition" in o and self.a >= TYPED:
            o["condition"] = self.condition(o["condition"])
        for k in ("functions", "modifier"):
            if k in o:
                v = self.functions(o.pop(k))
                if v:
                    o["modifier" if self.b >= TYPED else "functions"] = v
                break
        return o

    def table(self, t):
        t = dict(t)
        pools = []
        for p in t.get("pools", []):
            p = dict(p)
            p["entries"] = [self.entry(e) for e in p.get("entries", [])]
            for k in ("rolls", "bonus_rolls"):
                if k in p:
                    p[k] = self.provider(p[k])
            pools.append(self.holder(p))
        if "pools" in t:
            t["pools"] = pools
        t = self.holder(t)
        return whole(t) if self.x(TYPED) else t

    def icon(self, i):
        i = dict(i)
        if self.x(ITEMS):
            if "item" in i:
                i["id"] = i.pop("item")
            if "nbt" in i:
                comps = self.item_tag(i.get("id", ""), snbt.loads(i.pop("nbt")))
                comps = {k: v for k, v in comps.items() if not (k == "minecraft:damage" and v == 0)}
                if comps:
                    i["components"] = snbt.to_json(comps)
        elif isinstance(i.get("components"), dict):
            i["components"] = snbt.to_json(self.components(i["components"]))
        if "id" in i:
            i["id"] = self.rename(i["id"])
        return i

    def advancement(self, d):
        d = dict(d)
        show = d.get("display")
        if isinstance(show, dict):
            show = dict(show)
            if isinstance(show.get("icon"), dict):
                show["icon"] = self.icon(show["icon"])
            for k in ("title", "description"):
                if k in show:
                    show[k] = self.text(show[k])
            bg = show.get("background")
            if isinstance(bg, str) and self.x(TEXT):
                show["background"] = re.sub(r"^((?:[^:]+:)?)textures/(.*)\.png$", r"\1\2", bg)
            d["display"] = show
        crit = {}
        for name, c in (d.get("criteria") or {}).items():
            c = dict(c)
            trig = bare(c.get("trigger", ""))
            if isinstance(c.get("conditions"), dict):
                c["conditions"] = self.criterion(trig, c["conditions"])
            if trig == "killed_by_crossbow" and self.x(PLAIN):
                c["trigger"] = "minecraft:killed_by_arrow"
                c["conditions"] = {**c.get("conditions", {}), "fired_from_weapon": {"items": "minecraft:crossbow"}}
                self.tell(_tr("names that changed"))
            crit[name] = c
        if crit:
            d["criteria"] = crit
        return d

    def criterion(self, trig, c):
        out = {}
        for k, v in c.items():
            if k in ("item", "rod", "tool", "fired_from_weapon"):
                v = self.item_predicate(v)
            elif k in ("items", "ingredients") and isinstance(v, list):
                v = [self.item_predicate(x) for x in v]
            elif k in ("damage", "killing_blow") and isinstance(v, dict):
                v = self.damage(v)
            elif k == "victims" and isinstance(v, list):
                v = [self.conditions(x) if isinstance(x, list) or "condition" in x else self.someone(x) for x in v]
            elif k == "block" and isinstance(v, str):
                v = self.rename(v, "block")
            elif k in ("distance", "effects", "slots", "duration", "level", "state", "signal_strength", "unique_entity_types", "num_bees_inside", "delta"):
                pass
            elif isinstance(v, list) or (isinstance(v, dict) and ("condition" in v or self.a >= TYPED)):
                v = self.conditions(v)
            elif k in ("entity", "player", "source", "victim", "villager", "zombie", "child", "parent", "partner", "lightning", "bystander", "projectile", "shooter", "attacker") and isinstance(v, dict):
                v = self.someone(v)
            elif k == "location" and isinstance(v, dict):
                v = self.location(v)
            if self.x(TYPED):
                k = {"recipe": "recipes", "recipe_id": "recipes", "loot_table": "loot_tables"}.get(k, k)
            out[k] = v
        return out

    def recipe(self, r):
        r = dict(r)
        kind = bare(r.get("type", ""))

        def ingredient(i):
            if isinstance(i, list):
                rows = [ingredient(x) for x in i]
                if self.x(PLAIN) and any(isinstance(x, str) and x.startswith("#") for x in rows):
                    if len(rows) == 1:
                        return rows[0]
                    self.note(_tr("An ingredient that mixes groups (#) and items has to become a tag of yours."))
                return rows[0] if self.x(PLAIN) and len(rows) == 1 else rows
            if isinstance(i, dict) and ("item" in i or "tag" in i):
                i = {k: self.rename(v) if k == "item" else v for k, v in i.items()}
                if self.x(PLAIN):
                    self.tell(_tr("recipe ingredients"))
                    return i["item"] if "item" in i else "#" + i["tag"].lstrip("#")
            return self.rename(i) if isinstance(i, str) else i

        gone = (PLAIN, ("suspiciousstew", "shulkerboxcoloring")), (101, ("armordye", "mapcloning", "tippedarrow"))
        if kind.startswith("crafting_special_") and (self.x(TYPED) or any(self.x(n) and kind[17:] in names for n, names in gone)):
            raise Drop(_tr("Left out: the game already has this special recipe, and the new version does not accept another one."))
        if kind == "crafting_decorated_pot" and self.x(TYPED) and "back" not in r:
            raise Drop(_tr("Left out: the game already has this special recipe, and the new version does not accept another one."))
        if kind in COOKING and self.x(TYPED):
            r.setdefault("cookingtime", COOKING[kind])
        if kind == "smithing_trim" and self.x(TEXT) and "pattern" not in r:
            m = re.search(r"([a-z0-9_]+)_armor_trim_smithing_template", json.dumps(r.get("template", "")))
            if m:
                r["pattern"] = "minecraft:" + m.group(1)
            else:
                self.note(_tr("This recipe needs a “pattern” (the drawing of the armour trim) now."))
        if "key" in r:
            r["key"] = {k: ingredient(v) for k, v in r["key"].items()}
        if "ingredients" in r:
            r["ingredients"] = [ingredient(v) for v in r["ingredients"]]
        for k in ("ingredient", "base", "addition", "template", "input", "material"):
            if k in r:
                r[k] = ingredient(r[k])
        res = r.get("result")
        if self.x(ITEMS) and res is not None:
            if isinstance(res, str):
                res = {"id": res, **({"count": r.pop("count")} if kind == "stonecutting" and "count" in r else {})}
                r["result"] = res
                self.tell(_tr("recipe results"))
            elif "item" in res:
                r["result"] = {"id": res["item"], **{k: v for k, v in res.items() if k != "item"}}
                self.tell(_tr("recipe results"))
        if isinstance(r.get("result"), dict):
            res = dict(r["result"])
            if "id" in res:
                res["id"] = self.rename(res["id"])
            if isinstance(res.get("components"), dict):
                res["components"] = snbt.to_json(self.components(res["components"]))
            r["result"] = res
        return r

    def tag(self, d, kind):
        def one(v):
            if isinstance(v, dict):
                return {**v, "id": one(v.get("id", ""))}
            return self.rename(v, {"entity_type": "entity", "block": "block"}.get(kind, "item")) if kind in ("item", "block", "entity_type") else v
        return {**d, "values": [one(v) for v in d.get("values", [])]}

    def file(self, kind, d):
        """kind: the new name of the folder. -> the converted data, or None when this kind of file is not converted."""
        if kind == "loot_table":
            return self.table(d)
        if kind == "predicate":
            return self.conditions(d)
        if kind == "item_modifier":
            v = self.functions(d)
            return v[0] if len(v) == 1 else v
        if kind == "advancement":
            return self.advancement(d)
        if kind == "recipe":
            return self.recipe(d)
        if kind.startswith("tags/"):
            return self.tag(d, kind[5:])
        return None


def flt(s):
    return s if "." in s else s + ".0"


def whole(v, key=""):
    """1.0 -> 1 where 26.3 wants whole numbers (rolls and counts)."""
    if isinstance(v, dict):
        fn = bare(v.get("type", "")) if isinstance(v.get("type"), str) else ""
        return {k: ints(x) if k in ("rolls", "limit") or (k == "count" and fn == "set_count") else whole(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [whole(x) for x in v]
    return v


def ints(v):
    if isinstance(v, dict):
        return {k: ints(x) for k, x in v.items()}
    return int(v) if isinstance(v, float) and v.is_integer() else v


# ---------- the whole datapack ----------
TOP = {"advancements": "advancement", "recipes": "recipe", "loot_tables": "loot_table", "predicates": "predicate", "item_modifiers": "item_modifier", "functions": "function", "structures": "structure"}
TAGS = {"functions": "function", "items": "item", "blocks": "block", "entity_types": "entity_type", "fluids": "fluid", "game_events": "game_event"}
WORLD = ("worldgen", "dimension", "dimension_type", "damage_type", "enchantment", "enchantment_provider", "villager_trade", "trade_set", "jukebox_song", "painting_variant", "trim_material", "trim_pattern",
         "banner_pattern", "instrument", "wolf_variant", "dialog", "chat_type", "trial_spawner")


def new_place(parts, b):
    """(namespace, folder, ...) of a file in the new version, and its kind."""
    ns, rest = parts[0], list(parts[1:])
    if not rest:
        return parts, ""
    if rest[0] == "tags" and len(rest) > 2:
        kind = TAGS.get(rest[1], rest[1])
        if b >= FOLDERS:
            rest[1] = kind
        return (ns, *rest), "tags/" + kind
    kind = TOP.get(rest[0], rest[0])
    if b >= FOLDERS:
        rest[0] = kind
    return (ns, *rest), kind


def convert(src, parent, new, name="", prog=None, engine=None):
    """Makes the converted copy inside `parent` and returns the Report. engine: the checker of the new version, to tell what is left."""
    src, parent, new = Path(src), Path(parent), int(new)
    old = dp.read_format(src)
    if old is None:
        raise ValueError(_tr("The pack.mcmeta of this datapack has no version."))
    if new <= old:
        raise ValueError(_tr("It only goes to a newer version: this datapack is format {} and the chosen one is {}.").format(old, new))
    if not (src / "data").is_dir():
        raise ValueError(_tr('There is no data/ folder yet.'))
    name = (name or f"{src.name} ({new})").strip()
    out, n = parent / name, 2
    while out.exists():
        out, n = parent / f"{name} {n}", n + 1
    part = parent / f".{out.name}.converting"
    shutil.rmtree(part, ignore_errors=True)
    rep = Report(out, old, new)
    files = [f for f in sorted(src.rglob("*")) if f.is_file() and not f.is_symlink() and ".git" not in f.relative_to(src).parts]
    try:
        for n, f in enumerate(files):
            if prog:
                prog.check()
                prog.status(_tr("Converting… {} of {}").format(n + 1, len(files)), n / len(files))
            _one(f, src, part, rep, old, new)
        loot_notes(part, rep)
        part.rename(out)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    check(rep, engine)
    return rep


def loot_notes(root, rep):
    """26.3 refuses a whole function when it spawns a loot table that asks who killed or with which tool."""
    root = Path(root)
    if not rep.old < TYPED <= rep.new:
        return
    for f in sorted((root / "data").rglob("*.mcfunction")):
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            m = None if line.lstrip().startswith("#") else re.search(r"\bloot (?:give|spawn|insert|replace) .*?\bloot ([a-z0-9_.-]+:[a-z0-9_./-]+)", line)
            t = dp.find_id(root, m.group(1)) if m else None
            for p in ([t] if t and not isinstance(t, list) else t or []):
                if Path(p).suffix == ".json" and re.search(r'"(attacker|direct_attacker|attacking_player)"|enchanted_count_increase|enchanted_bonus|match_tool', Path(p).read_text(encoding="utf-8", errors="replace")):
                    rep.notes.append((f.relative_to(root).as_posix(), n, _tr("This line gives the loot of {}, which asks who killed or which tool was used. The new version does not load the function like this: take those parts out of the table.").format(m.group(1))))
                    break


def check(rep, engine):
    if engine:
        engine.set_root(rep.out)
    rep.left = [x for x in dp.validate(rep.out, engine) if x[0] in ("error", "warn")]
    return rep.left


def _one(f, src, part, rep, old, new):
    rel = f.relative_to(src)
    if rel.as_posix() == "pack.mcmeta":
        meta = json.loads(f.read_text(encoding="utf-8-sig"))
        fresh = {"pack": dp.pack_meta(new, Conv(old, new).text(meta.get("pack", {}).get("description", "")))}
        fresh.update({k: v for k, v in meta.items() if k not in ("pack", "overlays")})
        if "overlays" in meta:
            rep.notes.append((rel.as_posix(), 0, _tr("This datapack had parts for other versions (overlays). They were copied, but the converted one does not use them.")))
        put(part / rel, json.dumps(fresh, indent=2, ensure_ascii=False))
        rep.files[rel.as_posix()] = {_tr("version of the datapack"): 1}
        return
    if rel.parts[0] != "data" or len(rel.parts) < 3:
        (part / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, part / rel)
        return
    parts, kind = new_place(rel.parts[1:], new)
    to = Path("data", *parts)
    seen, where = Counter(), [0]
    if to != rel:
        seen[_tr("folder names")] += 1
    name = to.as_posix()
    c = Conv(old, new, lambda what: seen.update([what]), lambda what: rep.notes.append((name, where[0], what)))
    dest = part / to
    if f.suffix == ".mcfunction" or (f.suffix == ".json" and kind):
        try:
            text = f.read_text(encoding="utf-8-sig")
            if f.suffix == ".mcfunction":
                fixed = c.function(text.replace("\r\n", "\n"), lambda n: where.__setitem__(0, n))
            else:
                data = json.loads(text)
                made = c.file(kind, data)
                if made is None and kind.split("/")[0] in WORLD:
                    rep.notes.append((name, 0, _tr("This kind of file (world, enchantments and the like) is only copied. Check it in the live test.")))
                fixed = text if made is None or made == data else json.dumps(made, indent=2, ensure_ascii=False) + "\n"
            put(dest, fixed)
            if fixed != text and not seen:
                seen[_tr("small changes")] += 1
        except Drop as e:
            rep.notes.append((rel.as_posix(), 0, str(e)))
            return
        except (ValueError, UnicodeDecodeError, KeyError, TypeError, AttributeError, IndexError, V.Bad) as e:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
            rep.notes.append((name, 0, _tr("Left as it was, because it could not be read: {}").format(getattr(e, "msg", None) or e)))
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)
    if seen:
        rep.files[name] = dict(seen)


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
