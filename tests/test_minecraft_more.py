"""Runs what the 3.2.0 creators make (enchantment, trades, dialog, structure, biome) inside REAL vanilla servers, and checks that it works there.

You must have accepted the Minecraft EULA (https://aka.ms/MinecraftEULA) to run this:
    IGORSBOX_TEST_EULA=1 python3 tests/test_minecraft_more.py 1.21.1 26.4.1
CHECKER_HOME: an XDG-like folder (k, d) with the game data and servers already downloaded."""
import json, os, re, sys, tempfile, zipfile
from pathlib import Path
if os.environ.get("IGORSBOX_TEST_EULA") != "1":
    sys.exit(__doc__)
tmp = tempfile.mkdtemp()
base = os.environ.get("CHECKER_HOME") or tmp
os.environ.update(HOME=tmp, XDG_DATA_HOME=base + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=base + "/k", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
from tests_more import cube
from igorsbox import cmdtree, completions, core, datapacks as dp, dpbuild as B, dpmore as M, dptest, paths, servers
paths.ensure()
bad = 0
_props = servers.write_props
servers.write_props = lambda p, u: _props(p, {**u, "generate-structures": "true"})


def check(ok, what):
    global bad
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    bad += not ok


for mc in sys.argv[1:]:
    cmdtree.fetch_versions()
    fmt, prog = dp.format_for_mc(mc), core.Progress()
    java, jar = dptest.prepare(mc, "", prog)
    data_version = json.loads(zipfile.ZipFile(jar).read("version.json"))["world_version"]
    root = dp.create_pack(tmp, f"more-{mc}", "x", fmt, "mais")
    files, load, tick = {}, [], []

    def add(res):
        files.update(res[0]); load.extend(res[1]); tick.extend(res[2])
        B.write(root, fmt, *res)

    add(({dp.rel_path("function", "mais", "hit", fmt): "scoreboard players add #hits hits 1\n", dp.rel_path("function", "mais", "start", fmt): "scoreboard objectives add hits dummy\n"}, ["mais:start"], []))
    cmds, expect = ["forceload add -32 -32 47 47"], []
    if fmt >= B.COMPONENTS:
        spec = {"id": "espada", "name": "Espada d'Ouro \"x\"", "base": "golden_sword", "color": "gold", "bold": True, "lore": ["linha é 1"], "enchants": {"sharpness": 7}, "damage": 20, "speed": 2.5}
        add(B.item_files(spec, "mais", fmt))
        trades = [{"want": "emerald", "want_n": 5, "want2": "stick", "want2_n": 2, "give": "★ mais:items/espada", "give_n": 1, "uses": 3, "xp": 5}, {"want": "dirt", "want_n": 64, "want2": "", "want2_n": 1, "give": "diamond", "give_n": 2, "uses": 99, "xp": 0}]
        add(M.trade_files({"id": "loja", "where": "own", "profession": "librarian", "level": 1, "name": "Zé da 'Loja' \"1\"", "still": True, "trades": trades}, "mais", fmt, root, "★ "))
        sel = "@e[tag=ib.mais.loja,limit=1]"
        cmds += ["execute positioned 3 -60 3 run function mais:merchant/loja", f"data get entity {sel} Offers.Recipes[0].sell.id", f'data get entity {sel} Offers.Recipes[0].sell.components."minecraft:custom_data"', f"data get entity {sel} Offers.Recipes[1].sell", f"data get entity {sel} CustomName"]
        expect += [("merchant sells the custom item", r'entity data: "minecraft:golden_sword"'), ("the custom item keeps its data", r"entity data: \{ib_item"), ("second trade", r"entity data: \{.*minecraft:diamond"), ("name", r"entity data: .*Zé da")]
    if fmt >= M.TRADE_FILES:
        add(M.trade_files({"id": "fazendeiro", "where": "all", "profession": "farmer", "level": 1, "name": "", "still": False, "trades": trades}, "mais", fmt, root, "★ "))
        tag = root / "data/minecraft/tags/villager_trade/farmer/level_1.json"
        check(len(json.loads(tag.read_text())["values"]) == 2 and "replace" not in json.loads(tag.read_text()), f"{mc}: the trades join the ones of the game")
        tag.write_text(json.dumps({**json.loads(tag.read_text()), "replace": True}))  # only ours, so the draw of the game always takes them
        cmds += ["time set 2000", "fill 4 -60 4 6 -57 6 glass hollow", "setblock 6 -59 5 composter",
                 'summon villager 5.5 -59 5.5 {Tags:["f"],Xp:1,VillagerData:{profession:"minecraft:farmer",level:1,type:"minecraft:plains"}}', "tick sprint 4000",
                 ("data get entity @e[tag=f,limit=1] Offers.Recipes[0].sell.id", "entity data"), "data get entity @e[tag=f,limit=1] Offers.Recipes[1].sell.id"]
        expect += [("ordinary farmers learned the trade", r'Farmer has the following entity data: "minecraft:(golden_sword|diamond)"')]
    if fmt >= M.ENCHANT_FILES:
        kinds = [{"kind": k, "power": 2, "value": {"potion": "minecraft:glowing", "function": "mais:hit"}.get(k, "")} for k in M.EFFECTS]
        kinds[[x["kind"] for x in kinds].index("lightning")]["power"] = 100
        for it in M.ITEMS:
            add(M.enchantment_files({"id": f"enc_{it}", "name": f"Enc {it}", "color": "red", "items": it, "levels": 3, "rarity": "2", "effects": kinds}, "mais", fmt, root, True, True))
        add(M.enchantment_files({"id": "so", "name": "Só", "color": "", "items": "sword", "levels": 3, "rarity": "10", "effects": [k for k in kinds if k["kind"] in ("potion", "function", "burn", "health")]}, "mais", fmt, root))
        ench = '{"mais:so":2}' if fmt >= 71 else '{levels:{"mais:so":2}}'
        sword = f'{{id:"minecraft:iron_sword",count:1,components:{{"minecraft:enchantments":{ench}}}}}'
        hand = f"equipment:{{mainhand:{sword}}}" if fmt >= 71 else f"HandItems:[{sword},{{}}]"
        cmds += ["time set midnight", "fill 8 -60 8 12 -57 12 glass hollow", f'summon zombie 10.5 -59 10.5 {{Tags:["z"],{hand}}}', 'summon villager 10.5 -59 11.5 {Tags:["v"],NoAI:1b,Health:400f,attributes:[{id:"' + ("" if fmt >= 57 else "generic.") + 'max_health",base:400}]}',
                 'effect give @e[tag=v] resistance 999 3']
    probe = []
    if fmt >= M.ENCHANT_FILES:
        probe = [("scoreboard players get #hits hits", "has [1-9]"), ("data get entity @e[tag=v,limit=1] active_effects", "glowing"), "attribute @e[tag=z,limit=1] " + ("" if fmt >= 57 else "generic.") + "max_health get"]
        expect += [("the enchantment ran the function when it hit", r"#hits has [1-9]"), ("the enchantment put its effect", r"entity data: \[.*glowing"), ("the enchantment gave life (20 + 2 levels of 2 hearts)", r"is 28\.0")]
    if fmt >= M.DIALOGS:
        for n, bt in enumerate([[], [("Ok", "close", "")], [("Sim", "function", "mais:hit"), ("Não", "close", "")], [("A", "function", "mais:hit"), ("Site", "url", "https://minecraft.net"), ("Copiar", "copy", "x y"), ("Nada", "close", "")]]):
            add(M.dialog_files({"id": f"janela{n}", "title": "Olá \"tu\"", "lines": ["linha 1", "", "é 2"], "columns": 2, "buttons": [{"label": a, "kind": b, "value": c} for a, b, c in bt]}, "mais", fmt, root, True))
        cmds += ["dialog show @a mais:janela3", "scoreboard objectives list"]
        expect += [("dialog buttons have their objective", r"ib_[0-9a-f]{8}")]
    ver = cmdtree.resolve_version(fmt)
    for gen, name in (("minecraft:overworld", "plains"), ("minecraft:nether", "nether_wastes"), ("minecraft:end", "the_end"), ("minecraft:amplified", "forest"), ("minecraft:caves", "lush_caves"), ("minecraft:floating_islands", "desert")):
        b = {"id": "bio_" + gen.split(":")[1], "sky": "#ff0000", "fog": "00ff00", "water": "#0000ff", "grass": "#123456", "foliage": "#654321", "temperature": 0.5, "rain": False, "only_mine": True,
             "mobs": [{"mob": "pig", "group": "creature", "weight": 10, "min": 1, "max": 3}, {"mob": "blaze", "group": "monster", "weight": 10, "min": 2, "max": 2}], "world": True, "generator": gen}
        add(M.biome_files(b, M.biome_base(ver, name), "mais", fmt))
    add(M.biome_files({"id": "pintado", "sky": "#00ffff", "mobs": []}, M.biome_base(ver, "swamp"), "mais", fmt))
    for under in (False, True):
        add(M.structure_files({"id": f"cubo_{'baixo' if under else 'cima'}", "biomes": ["mais:bio_overworld", "minecraft:plains"], "spacing": 12, "under": under, "low": -30, "high": 20, "air": under}, "mais", fmt, [cube(data_version)] * (2 if under else 1)))
    for g in M.GENERATORS:
        i = "mais:bio_" + g.split(":")[1]
        cmds += [f"execute in {i} run forceload add 0 0", f"execute in {i} positioned 8 60 8 if biome ~ ~ ~ {i} run say biome-{g}"]
        expect += [(f"world {g} has the biome", rf"biome-{g}")]
    cmds += ["execute in mais:bio_overworld run locate structure mais:cubo_cima", "execute in mais:bio_overworld run locate structure mais:cubo_baixo", "execute in mais:bio_overworld run place structure mais:cubo_cima 8 70 8",
             "execute positioned 8 -60 8 run function mais:paint/pintado", "execute positioned 8 -60 8 if biome ~ ~ ~ mais:pintado run say biome-painted"]
    expect += [("the structure is found on the surface", r"mais:cubo_cima.*\[-?\d"), ("and underground", r"mais:cubo_baixo.*\[-?\d"), ("the structure is placed", r"Generated structure"), ("biome painted", "biome-painted")]
    r = dptest.run(root, mc, java, jar, prog, (), eula=True, extra=cmds, settle=0.1) if not probe else None
    if probe:  # give the zombie time to hit: "tick sprint" would hide what we want to see
        r = dptest.run(root, mc, java, jar, prog, ["mais:hit"], eula=True, extra=cmds + probe, settle=0.1)
    check(r.started, f"{mc} (format {fmt}): opened with {len(files)} files")
    for p in r.problems:
        print("   ", p.level, p.file, p.line, p.message[:700].replace("\n", " | "))
    check(not [p for p in r.problems if p.level == "error"], f"{mc}: Minecraft accepted every file")
    for what, rx in expect:
        check(re.search(rx, r.log) is not None, f"{mc}: {what}")
    if bad and os.environ.get("SHOWLOG"):
        print("\n".join(x[:400] for x in r.log.split("\n")))
    eng = completions.Engine(); eng.apply(cmdtree.fetch_bundle(fmt)); eng.set_root(root)
    lint = [x for x in dp.validate(root, eng) if x[0] == "error"]
    for x in lint[:6]:
        print("    lint", x)
    check(not lint, f"{mc}: the editor's own checker agrees")
print("FAILURES:", bad)
sys.exit(bool(bad))
