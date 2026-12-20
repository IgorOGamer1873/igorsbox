"""A datapack of 1.20.1 that uses what changed in the following versions. The converter has to take it to any newer one."""
import json
from pathlib import Path

START = r'''scoreboard objectives add t dummy
forceload add 0 0
gamerule doFireTick false
gamerule keepInventory true
gamerule disableRaids true
gamerule doMobSpawning false
setblock 1 -60 1 chest{Items:[{Slot:0b,id:"minecraft:scute",Count:2b},{Slot:1b,id:"minecraft:stick",Count:1b,tag:{magia:7,display:{Name:'{"text":"Varinha","color":"gold"}'}}}]}
setblock 1 -60 3 grass
fill 2 -60 3 3 -60 4 grass replace air
setblock 1 -60 5 player_head{SkullOwner:{Name:"Notch",Id:[I;1,2,3,4],Properties:{textures:[{Value:"e30="}]}}}
setblock 1 -60 7 oak_sign{front_text:{messages:['{"text":"placa"}','""','""','""']}}
summon zombie 4 -60 4 {Tags:["z"],NoAI:1b,PersistenceRequired:1b,CustomName:'{"text":"Zé \'1\'","color":"red"}',Health:40f,HandItems:[{id:"minecraft:diamond_sword",Count:1b,tag:{Enchantments:[{id:"minecraft:sharpness",lvl:5s},{id:"sweeping",lvl:2s}],Unbreakable:1b,HideFlags:5,CustomModelData:12,AttributeModifiers:[{AttributeName:"generic.attack_damage",Name:"dano",Amount:7.0d,Operation:0,UUID:[I;1,2,3,4],Slot:"mainhand"}]}},{}],ArmorItems:[{id:"minecraft:leather_boots",Count:1b,tag:{display:{color:255},Damage:5}},{},{},{id:"minecraft:player_head",Count:1b,tag:{SkullOwner:"Notch"}}],ArmorDropChances:[0.0f,0.0f,0.0f,1.0f],HandDropChances:[0.5f,0.0f],Attributes:[{Name:"generic.max_health",Base:40.0d}],ActiveEffects:[{Id:14,Amplifier:0b,Duration:20000}]}
attribute @e[tag=z,limit=1] generic.max_health modifier add 0-0-0-1-2 extra 4 add
attribute @e[tag=z,limit=1] minecraft:generic.armor modifier add 0-0-0-1-3 pele 0.5 multiply_base
item replace entity @e[tag=z] weapon.offhand with potion{Potion:"minecraft:strong_healing",CustomPotionColor:255,CustomPotionEffects:[{Id:5,Amplifier:1b,Duration:200}]} 1
summon item 5 -60 5 {Tags:["i"],Item:{id:"minecraft:written_book",Count:1b,tag:{title:"Livro",author:"Eu",pages:['{"text":"oi","clickEvent":{"action":"change_page","value":"2"}}','["a","b"]']}}}
summon item 5 -60 6 {Tags:["f"],Item:{id:"minecraft:firework_rocket",Count:3b,tag:{Fireworks:{Flight:2b,Explosions:[{Type:1b,Colors:[I;255,65280],Trail:1b}]}}}}
summon item 5 -60 7 {Tags:["o"],Item:{id:"minecraft:zombie_spawn_egg",Count:1b,tag:{EntityTag:{id:"minecraft:creeper",CustomName:'"Bum"'},display:{Lore:['{"text":"linha"}','"outra"']}}}}
summon item 5 -60 8 {Tags:["p"],Item:{id:"minecraft:diamond_pickaxe",Count:1b,tag:{CanDestroy:["minecraft:stone","#minecraft:logs","oak_stairs[half=top]"],CanPlaceOn:["grass"],Trim:{material:"minecraft:gold",pattern:"minecraft:coast"}}}}
summon item 5 -60 9 {Tags:["s"],Item:{id:"minecraft:shulker_box",Count:1b,tag:{BlockEntityTag:{Items:[{Slot:3b,id:"minecraft:apple",Count:4b}]}}}}
summon villager 7 -60 4 {Tags:["v"],NoAI:1b,Offers:{Recipes:[{buy:{id:"minecraft:emerald",Count:2b},sell:{id:"minecraft:stick",Count:1b,tag:{magia:1b}},maxUses:5}]}}
summon boat 8 -60 8 {Type:"birch",Tags:["b"]}
summon text_display 4 -58 4 {Tags:["t"],text:'{"text":"flutua","clickEvent":{"action":"run_command","value":"/say oi"}}'}
particle dust 1 0 0 1 0 -58 0 0 0 0 1 10 force
particle minecraft:block grass 0 -58 0 0 0 0 1 10
particle item diamond_sword{Damage:1} 0 -58 0 0 0 0 1 10
particle dust_color_transition 1 0 0 1 0 1 0 0 -58 0 0 0 0 0 1
tellraw @a {"text":"x","clickEvent":{"action":"run_command","value":"/give @s stick{a:1b}"},"hoverEvent":{"action":"show_item","contents":{"id":"minecraft:stick","count":1,"tag":"{a:1b}"}}}
title @a title [{"text":"oi","hoverEvent":{"action":"show_text","contents":{"text":"dica"}}}]
data modify storage velho:x item set value {id:"minecraft:stick",Count:1b,tag:{x:1}}
execute as @e[tag=z] if data entity @s HandItems[0].tag.Enchantments run scoreboard players set #path t 1
execute as @e[type=zombie,nbt={HandItems:[{id:"minecraft:diamond_sword"}]}] run scoreboard players set #nbt t 1
execute as @e[tag=v] if data entity @s Offers.Recipes[{sell:{id:"minecraft:stick",tag:{magia:1b}}}] run scoreboard players set #offer t 1
execute store result score #count t run data get block 1 -60 1 Items[0].Count
data modify block 1 -60 1 Items[1].tag.magia set value 8
execute store result score #magia t run data get block 1 -60 1 Items[1].tag.magia
execute if predicate velho:chuva run scoreboard players set #rain t 1
execute if block 1 -60 1 chest{Items:[{Slot:0b,Count:2b}]} run scoreboard players set #block t 1
loot spawn 9 -60 9 loot velho:mina
item modify entity @e[tag=z] weapon.mainhand velho:mexe
give @a diamond_sword{Enchantments:[{}],display:{Name:'"A"'}} 1
clear @a stick{magia:1b} 0
enchant @a sweeping 1
effect give @e[tag=z] speed 10 1
scoreboard players set #end t 1
'''
TABLE = {"type": "minecraft:entity", "pools": [{"rolls": {"type": "minecraft:uniform", "min": 1.0, "max": 1.0}, "bonus_rolls": 0.0, "conditions": [{"condition": "minecraft:any_of", "terms": [
    {"condition": "minecraft:random_chance_with_looting", "chance": 0.2, "looting_multiplier": 0.1}, {"condition": "minecraft:random_chance", "chance": 1.0}]}], "entries": [
    {"type": "minecraft:item", "name": "minecraft:diamond", "functions": [
        {"function": "minecraft:set_count", "count": 3.0}, {"function": "minecraft:set_nbt", "tag": "{magia:1b,CustomModelData:4,display:{Lore:['\"oi\"']}}"},
        {"function": "minecraft:set_name", "name": {"text": "Joia", "clickEvent": {"action": "run_command", "value": "/say x"}}, "entity": "killer"},
        {"function": "minecraft:set_lore", "lore": [{"text": "a"}], "replace": True},
        {"function": "minecraft:set_attributes", "modifiers": [{"name": "dano", "attribute": "generic.attack_damage", "operation": "addition", "amount": 3.0, "slot": "mainhand"}]},
        {"function": "minecraft:looting_enchant", "count": {"min": 0, "max": 1}, "limit": 5, "conditions": [{"condition": "minecraft:killed_by_player"}]}]}]},
    {"rolls": 1, "entries": [{"type": "minecraft:loot_table", "name": "velho:mina", "conditions": [{"condition": "minecraft:reference", "name": "velho:chuva"}]}]}]}
TOOL = {"condition": "minecraft:inverted", "term": {"condition": "minecraft:match_tool", "predicate": {"items": ["minecraft:shears"], "nbt": "{magia:1b}", "enchantments": [{"enchantment": "minecraft:sweeping", "levels": {"min": 1}}]}}}
MINE = {"type": "minecraft:generic", "pools": [{"rolls": 1, "entries": [{"type": "minecraft:item", "name": "minecraft:scute", "functions": [{"function": "minecraft:enchant_randomly"}, {"function": "minecraft:reference", "name": "velho:mexe"}],
        "conditions": [{"condition": "minecraft:random_chance", "chance": 1}]}]}]}
# only asked by the game, when a block breaks: since 26.x a table that asks for the tool where there is none is refused
BLOCK = {"type": "minecraft:block", "pools": [{"rolls": 1, "entries": [{"type": "minecraft:item", "name": "minecraft:stick", "conditions": [TOOL]}], "conditions": [
    {"condition": "minecraft:block_state_property", "block": "minecraft:chest", "properties": {"facing": "north"}}]}]}
PREDICATE = [{"condition": "minecraft:inverted", "term": {"condition": "minecraft:weather_check", "raining": True}},
             {"condition": "minecraft:inverted", "term": {"condition": "minecraft:entity_properties", "entity": "this", "predicate": {"type": "minecraft:cat", "type_specific": {"type": "cat", "variant": "minecraft:black"}, "nbt": "{HandItems:[{Count:1b}]}",
              "equipment": {"mainhand": {"tag": "minecraft:swords", "durability": {"min": 5}}}, "location": {"biome": "minecraft:desert", "block": {"tag": "minecraft:logs"}}}}}]
ADVANCE = {"display": {"icon": {"item": "minecraft:diamond_sword", "nbt": "{Damage:0,CustomModelData:3}"}, "title": {"text": "T"}, "description": "d", "background": "minecraft:textures/gui/advancements/backgrounds/stone.png"},
           "criteria": {"a": {"trigger": "minecraft:inventory_changed", "conditions": {"items": [{"items": ["minecraft:stick"], "nbt": "{magia:1b}"}, {"tag": "minecraft:planks"}]}},
                        "b": {"trigger": "minecraft:killed_by_crossbow", "conditions": {"unique_entity_types": 2}},
                        "c": {"trigger": "minecraft:player_killed_entity", "conditions": {"entity": {"type": "minecraft:zombie", "equipment": {"head": {"items": ["minecraft:stone"]}}}, "killing_blow": {"source_entity": {"type": "minecraft:player"}}}},
                        "d": {"trigger": "minecraft:recipe_unlocked", "conditions": {"recipe": "velho:varinha"}},
                        "e": {"trigger": "minecraft:tick", "conditions": {"player": [{"condition": "minecraft:entity_properties", "entity": "this", "predicate": {"type_specific": {"type": "player", "gamemode": "survival"}}}]}}},
           "rewards": {"function": "velho:nada"}}


def make(parent):
    root = Path(parent) / "velho"
    files = {"pack.mcmeta": {"pack": {"pack_format": 15, "description": {"text": "pacote antigo"}}}, "data/velho/functions/comeca.mcfunction": START, "data/velho/functions/nada.mcfunction": "# nada\n",
             "data/velho/loot_tables/coisas.json": TABLE, "data/velho/loot_tables/mina.json": MINE, "data/velho/loot_tables/blocks/bloco.json": BLOCK, "data/velho/predicates/chuva.json": PREDICATE, "data/velho/advancements/a.json": ADVANCE,
             "data/velho/item_modifiers/mexe.json": {"function": "minecraft:set_count", "count": 1, "conditions": [{"condition": "minecraft:random_chance", "chance": 1}]},
             "data/velho/tags/items/meus.json": {"values": ["minecraft:scute", {"id": "minecraft:stick", "required": False}]}, "data/velho/tags/blocks/meus.json": {"values": ["minecraft:grass", "#minecraft:logs"]},
             "data/velho/tags/entity_types/meus.json": {"values": ["minecraft:potion", "minecraft:zombie"]}, "data/velho/tags/functions/todos.json": {"values": ["velho:nada"]},
             "data/velho/recipes/varinha.json": {"type": "minecraft:crafting_shaped", "pattern": ["a", "b"], "key": {"a": {"item": "minecraft:scute"}, "b": [{"item": "minecraft:stick"}, {"item": "minecraft:bone"}]}, "result": {"item": "minecraft:blaze_rod", "count": 2}},
             "data/velho/recipes/forno.json": {"type": "minecraft:smelting", "ingredient": {"tag": "minecraft:logs"}, "result": "minecraft:coal", "experience": 0.1},
             "data/velho/recipes/pedra.json": {"type": "minecraft:stonecutting", "ingredient": [{"item": "minecraft:stone"}], "result": "minecraft:gravel", "count": 2}}
    for rel, x in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(x if isinstance(x, str) else json.dumps(x, indent=1), encoding="utf-8")
    return root
