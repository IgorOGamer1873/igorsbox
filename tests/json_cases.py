"""Small datapack JSON files, good and bad. cases(fmt) -> [(kind, name, object)] written for that pack format."""


def cases(fmt):
    ing = (lambda i: i) if fmt >= 57 else (lambda i: {"tag": i[1:]} if i[0] == "#" else {"item": i})
    other = (lambda i: {"item": i}) if fmt >= 57 else (lambda i: i)
    res = {"id": "minecraft:stick"}
    shaped = {"type": "minecraft:crafting_shaped", "pattern": ["A ", "AB"], "key": {"A": ing("stone"), "B": ing("#minecraft:logs")}, "result": res}
    less = {"type": "minecraft:crafting_shapeless", "ingredients": [ing("stone")], "result": res}
    smelt = {"type": "minecraft:smelting", "ingredient": ing("stone"), "result": res}
    R = lambda n, o: ("recipe", n, o)  # noqa: E731
    crit = {"a": {"trigger": "minecraft:impossible"}}
    disp = {"icon": {"id": "minecraft:stone"}, "title": {"text": "x"}, "description": "y", "background": "minecraft:block/stone"}
    A = lambda n, o: ("advancement", n, o)  # noqa: E731
    T = lambda n, o: ("loot_table", n, o)  # noqa: E731
    pool = lambda **k: {"pools": [{"rolls": 1, "entries": [{"type": "minecraft:item", "name": "minecraft:stone", **k}]}]}  # noqa: E731
    return [
        R("good_shaped", shaped), R("good_less", less), R("good_smelt", smelt), R("count", {**less, "result": {**res, "count": 4}}),
        R("comp", {**less, "result": {**res, "components": {"minecraft:rarity": "epic"}}}),
        R("bad_type", {**less, "type": "minecraft:crafting_shapless"}), R("no_type", {"result": res}),
        R("bad_item", {**less, "ingredients": [ing("stoen")]}), R("bad_result", {**less, "result": {"id": "minecraft:stik"}}),
        R("other_form", {**less, "ingredients": [other("stone")]}), R("no_result", {"type": less["type"], "ingredients": less["ingredients"]}),
        R("result_item", {**less, "result": {"item": "minecraft:stick"}}), R("empty", {**less, "ingredients": []}),
        R("ten", {**less, "ingredients": [ing("stone")] * 10}), R("count0", {**less, "result": {**res, "count": 0}}),
        R("count100", {**less, "result": {**res, "count": 100}}),
        R("bad_comp", {**less, "result": {**res, "components": {"minecraft:raridade": "epic"}}}),
        R("bad_comp_value", {**less, "result": {**res, "components": {"minecraft:rarity": "lendario"}}}),
        R("missing_key", {**shaped, "pattern": ["AC", "AB"]}), R("unused_key", {**shaped, "pattern": ["A"]}),
        R("width", {**shaped, "pattern": ["A", "AB"]}), R("wide", {**shaped, "pattern": ["AAAA", "BBBB"]}),
        R("tall", {**shaped, "pattern": ["A", "A", "A", "B"]}), R("long_key", {**shaped, "key": {**shaped["key"], "CC": ing("stone")}}),
        R("no_ingredient", {"type": "minecraft:smelting", "result": res}),
        A("good", {"criteria": crit}), A("good_display", {"display": disp, "criteria": crit}),
        A("no_criteria", {"display": disp}), A("empty_criteria", {"criteria": {}}),
        A("bad_trigger", {"criteria": {"a": {"trigger": "minecraft:imposible"}}}), A("no_trigger", {"criteria": {"a": {}}}),
        A("req", {"criteria": crit, "requirements": [["a"]]}), A("bad_req", {"criteria": crit, "requirements": [["b"]]}),
        A("bad_frame", {"display": {**disp, "frame": "epic"}, "criteria": crit}),
        A("bad_icon", {"display": {**disp, "icon": {"id": "minecraft:stoen"}}, "criteria": crit}),
        A("icon_item", {"display": {**disp, "icon": {"item": "minecraft:stone"}}, "criteria": crit}),
        A("bad_color", {"display": {**disp, "title": {"text": "x", "color": "azul"}}, "criteria": crit}),
        A("hex_color", {"display": {**disp, "title": {"text": "x", "color": "#ff00aa"}}, "criteria": crit}),
        A("no_title", {"display": {"icon": disp["icon"], "description": "y"}, "criteria": crit}),
        A("kill", {"criteria": {"a": {"trigger": "minecraft:player_killed_entity", "conditions": {"entity": [
            {"condition": "minecraft:entity_properties", "entity": "this", "predicate": {"minecraft:entity_type" if fmt >= 107 else "type": "minecraft:pig"}}]}}}}),
        A("bad_kill", {"criteria": {"a": {"trigger": "minecraft:player_killed_entity", "conditions": {"entity": [
            {"condition": "minecraft:entity_propertis", "entity": "this", "predicate": {}}]}}}}),
        T("bad_entity", pool(conditions=[{"condition": "minecraft:entity_properties", "entity": "this", "predicate": {"type" if fmt >= 107 else "minecraft:entity_type": "minecraft:pig"}}])),
        T("good", pool()), T("good_fn", pool(functions=[{"function": "minecraft:set_count", "count": 2}])),
        T("good_cond", pool(conditions=[{"condition": "minecraft:random_chance", "chance": 0.5}])),
        T("bad_item", pool(name="minecraft:stoen")), T("bad_entry", pool(type="minecraft:itm")),
        T("bad_fn", pool(functions=[{"function": "minecraft:set_cont", "count": 2}])),
        T("bad_cond", pool(conditions=[{"condition": "minecraft:random_chace", "chance": 0.5}])),
        T("name", pool(functions=[{"function": "minecraft:set_name", "name": {"text": "x", "color": "red"}}])),
        T("bad_name", pool(functions=[{"function": "minecraft:set_name", "name": {"text": "x", "color": "azul"}}])),
        T("comps", pool(functions=[{"function": "minecraft:set_components", "components": {"minecraft:damage": 1}}])),
        T("bad_comps", pool(functions=[{"function": "minecraft:set_components", "components": {"minecraft:dano": 1}}])),
        ("predicate", "good", {"condition": "minecraft:random_chance", "chance": 0.5}),
        ("predicate", "bad", {"condition": "minecraft:random_chanc", "chance": 0.5}),
        ("predicate", "nested", {"condition": "minecraft:inverted", "term": {"condition": "minecraft:nada"}}),
        ("item_modifier", "good", {"function": "minecraft:set_count", "count": 1}),
        ("item_modifier", "bad", {"function": "minecraft:set_coun", "count": 1}),
        ("tag_item", "good", {"values": ["stone", "#minecraft:logs", {"id": "minecraft:nada", "required": False}]}),
        ("tag_item", "bad", {"values": ["minecraft:stoen"]}), ("tag_item", "bad_tag", {"values": ["#minecraft:nada"]}),
        ("tag_item", "no_values", {}), ("tag_block", "bad", {"values": ["minecraft:stoen"]}),
    ]
