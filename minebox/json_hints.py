"""Suggestions inside datapack JSON files (advancements, recipes, loot tables, predicates, tags)."""
import re
from pathlib import Path

from . import completions as C, datapacks as dp

FOLDER_KIND = {}
for _key, _label, _plural, _single, _ext in dp.KINDS:
    FOLDER_KIND[_plural] = FOLDER_KIND[_single] = _key


def kind_for(rel):
    """'data/ns/recipe/x.json' -> 'recipe' (None when the file is not a known datapack JSON)."""
    parts = Path(rel).parts
    if len(parts) < 4 or parts[0] != "data":
        return None
    folder = f"tags/{parts[3]}" if parts[2] == "tags" and len(parts) >= 5 else parts[2]
    return FOLDER_KIND.get(folder)


KEYS = {
    "advancement": {"": ["display", "parent", "criteria", "requirements", "rewards", "sends_telemetry_event"],
                    "display": ["icon", "title", "description", "frame", "background", "show_toast", "announce_to_chat", "hidden"],
                    "icon": ["id", "item", "count", "components"], "criteria.*": ["trigger", "conditions"],
                    "rewards": ["experience", "function", "loot", "recipes"]},
    "recipe": {"": ["type", "category", "group", "pattern", "key", "result", "ingredients", "ingredient", "count", "id",
                    "experience", "cookingtime", "base", "addition", "template", "show_notification"],
               "result": ["id", "item", "count", "components"]},
    "loot_table": {"": ["type", "pools", "functions", "random_sequence"],
                   "pools[]": ["rolls", "bonus_rolls", "entries", "conditions", "functions"],
                   "entries[]": ["type", "name", "weight", "quality", "conditions", "functions", "children", "expand"],
                   "children[]": ["type", "name", "weight", "quality", "conditions", "functions", "children", "expand"],
                   "functions[]": ["function", "conditions", "count", "enchantments", "name", "lore", "damage", "components"],
                   "conditions[]": ["condition", "chance", "term", "terms", "entity", "predicate", "properties", "block", "tool"]},
    "predicate": {"": ["condition", "chance", "term", "terms", "entity", "predicate", "properties", "block", "tool", "value",
                       "range", "scores", "source", "tag"]},
    "item_modifier": {"": ["function", "conditions", "count", "enchantments", "name", "lore", "damage", "components",
                           "entity", "source", "tag", "modifiers", "attribute"]},
    "tag_function": {"": ["replace", "values"]}, "tag_item": {"": ["replace", "values"]}, "tag_block": {"": ["replace", "values"]},
}
STATIC = {
    "trigger": "impossible tick location inventory_changed player_killed_entity entity_killed_player consume_item "
               "recipe_unlocked placed_block item_used_on_block enter_block effects_changed bred_animals tame_animal".split(),
    "condition": "random_chance entity_properties block_state_property match_tool survives_explosion killed_by_player "
                 "inverted all_of any_of location_check table_bonus time_check weather_check value_check "
                 "damage_source_properties entity_scores reference".split(),
    "function": "set_count set_name set_lore set_nbt enchant_randomly enchant_with_levels looting_enchant furnace_smelt "
                "explosion_decay apply_bonus limit_count copy_name set_components set_item set_damage".split(),
    "entry": "item tag loot_table alternatives sequence group dynamic empty".split(),
    "recipe": "crafting_shaped crafting_shapeless smelting blasting smoking campfire_cooking stonecutting "
              "smithing_transform smithing_trim crafting_transmute".split(),
    "loot": "block entity chest fishing gift barter command generic equipment advancement_reward advancement_entity "
            "archaeology vault shearing entity_interact block_interact selector empty".split(),
}
PLAIN = {"frame": ["task", "challenge", "goal"], "category": ["building", "redstone", "equipment", "misc", "food", "blocks"],
         "dimension": ["minecraft:overworld", "minecraft:the_nether", "minecraft:the_end"]}


def _pre(items):
    return ["minecraft:" + x for x in items]


def context(before):
    """Where is the cursor inside the JSON text? -> dict(role, fragment, key, owner) or None."""
    stack, buf, in_str, esc = [], "", False, False
    for ch in before:
        if in_str:
            if esc:
                esc, buf = False, buf + ch
            elif ch == "\\":
                esc, buf = True, buf + ch
            elif ch == '"':
                in_str = False
                if stack and stack[-1]["t"] == "{" and stack[-1]["state"] == "key":
                    stack[-1]["key"] = buf
            else:
                buf += ch
            continue
        if ch == '"':
            in_str, buf = True, ""
        elif ch in "{[":
            parent = stack[-1] if stack else None
            if parent is None:
                owner = ""
            elif parent["t"] == "{":
                owner = "criteria.*" if parent["owner"] == "criteria" else (parent["key"] or "")
            else:
                owner = (parent["owner"] + "[]") if ch == "{" else parent["owner"]
            stack.append({"t": ch, "key": None, "state": "key" if ch == "{" else "value", "owner": owner})
        elif ch in "}]":
            if stack:
                stack.pop()
        elif ch == ":" and stack and stack[-1]["t"] == "{":
            stack[-1]["state"] = "value"
        elif ch == "," and stack:
            stack[-1]["state"] = "key" if stack[-1]["t"] == "{" else "value"
    if not stack:
        return None
    top = stack[-1]
    is_key = top["t"] == "{" and top["state"] == "key"
    key = None if is_key else (top["key"] if top["t"] == "{" else top["owner"].split(".")[-1].rstrip("[]"))
    return {"role": ("key" if is_key else "value"), "in_string": in_str, "fragment": buf if in_str else "",
            "key": key, "owner": top["owner"]}


def values(eng, kind, owner, key):
    reg, proj = eng.registry, eng.project
    if key == "trigger":
        return reg.ids("trigger_type") or _pre(STATIC["trigger"])
    if key == "condition":
        return reg.ids("loot_condition_type") or _pre(STATIC["condition"])
    if key == "function":
        return proj.ids["function"] if kind == "advancement" else (reg.ids("loot_function_type") or _pre(STATIC["function"]))
    if key == "type":
        if kind == "recipe":
            return reg.ids("recipe_serializer") or _pre(STATIC["recipe"])
        if kind == "loot_table":
            if "entries" in owner or "children" in owner:
                return reg.ids("loot_pool_entry_type") or _pre(STATIC["entry"])
            return _pre(STATIC["loot"])
        return []
    if key in ("item", "id", "items") or (key == "name" and kind == "loot_table" and "entries" in owner):
        return reg.items
    if key in ("block", "blocks"):
        return reg.blocks
    if key in ("biome", "biomes"):
        return reg.biomes
    if key in ("effect", "effects"):
        return reg.effects
    if key in ("enchantment", "enchantments"):
        return reg.enchants
    if key in PLAIN:
        return PLAIN[key]
    if key == "parent":
        return proj.ids["advancement"]
    if key == "loot":
        return proj.ids["loot_table"]
    if key == "recipes":
        return proj.ids["recipe"]
    if key == "values":
        return {"tag_item": reg.items + proj.ids["tag_item"], "tag_block": reg.blocks + proj.ids["tag_block"],
                "tag_function": proj.ids["function"] + proj.ids["tag_function"]}.get(kind, [])
    return []


def suggest(eng, kind, before):
    empty = C.Suggestion([], 0, "")
    if not kind or not before:
        return empty
    ctx = context(before[-60000:])
    if not ctx:
        return empty
    col = len(before) - (before.rfind("\n") + 1)
    frag = ctx["fragment"]
    if ctx["role"] == "key":
        keys = KEYS.get(kind, {}).get(ctx["owner"], [])
        if not keys:
            return empty
        if ctx["in_string"]:
            return C.Suggestion([(k, False) for k in C._filter(frag, keys)], col - len(frag), "Keys", '": ')
        bare = re.search(r"[A-Za-z_]*$", before).group(0)
        return C.Suggestion([(f'"{k}": ', False) for k in C._filter(bare, keys)], col - len(bare), "Keys")
    vals = values(eng, kind, ctx["owner"], ctx["key"])
    if not vals:
        return empty
    hint = f"Values for “{ctx['key']}”"
    if ctx["in_string"]:
        return C.Suggestion([(v, False) for v in C._filter(frag, vals)], col - len(frag), hint, '"')
    bare = re.search(r"[A-Za-z0-9_:./#\-]*$", before).group(0)
    return C.Suggestion([(f'"{v}"', False) for v in C._filter(bare, vals)], col - len(bare), hint)
