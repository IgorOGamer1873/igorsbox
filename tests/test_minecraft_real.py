"""Runs everything the datapack creators make inside a REAL vanilla server, through dptest (the app's own tester).

You must have accepted the Minecraft EULA (https://aka.ms/MinecraftEULA) to run this:
    IGORSBOX_TEST_EULA=1 python3 tests/test_minecraft_real.py 1.21.1 26.4.1
Options by environment: TEST_JAVA=/path/to/java, TEST_JARS=folder with <version>.jar files already downloaded."""
import json, os, sys, tempfile
from pathlib import Path
if os.environ.get("IGORSBOX_TEST_EULA") != "1":
    sys.exit(__doc__)
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import cmdtree, completions, core, datapacks as dp, dpbuild as B, dptest, paths
paths.ensure()
bad = 0


def check(ok, what):
    global bad
    print(("ok   " if ok else "FAIL ") + what)
    bad += not ok


def build(root, fmt):
    ns, files, load, tick = "teste", {}, [], []
    rec = {"shaped": B.recipe("shaped", ["diamond", "#planks", "", "", "stick", "", "", "", ""], "diamond_sword", 1, fmt),
           "shapeless": B.recipe("shapeless", ["dirt", "dirt", "#wool"], "bread", 2, fmt),
           "cut": B.recipe("stonecutting", ["stone"], "stick", 4, fmt)}
    rec.update({k: B.recipe(k, ["rotten_flesh"], "leather", 1, fmt, 0.5) for k in B.COOK_TIME})
    for k, r in rec.items():
        files[dp.rel_path("recipe", ns, k, fmt)] = B.dump(r)
    ents = [{"item": "diamond", "min": 1, "max": 3, "chance": 50, "weight": 2}, {"item": "stick", "min": 2, "max": 2, "chance": 100, "weight": 5}]
    for k in B.LOOT_TYPES:
        files[dp.rel_path("loot_table", ns, f"{k}_each", fmt)] = B.dump(B.loot_table(ents, fmt, k, True, by_player=True))
        files[dp.rel_path("loot_table", ns, f"{k}_one", fmt)] = B.dump(B.loot_table(ents, fmt, k, False, 3))
    adv = {"root": ("join", "", ""), "have": ("have_item", "#planks", "teste:root"), "have2": ("have_item", "diamond", "teste:root"),
           "kill": ("kill", "zombie", "teste:root"), "eat": ("eat", "bread", "teste:root"), "manual": ("manual", "", "teste:root")}
    for k, (t, target, parent) in adv.items():
        files[dp.rel_path("advancement", ns, k, fmt)] = B.dump(B.advancement(k, "desc é \"x\"", "diamond", t, target, fmt, parent=parent, xp=10))
    if fmt >= B.COMPONENTS:
        spec = {"id": "espada", "name": "Espada do \"Fogo\" d'Água \\o/", "base": "netherite_sword", "color": "gold", "bold": True, "lore": ["linha é 1", "linha 2"],
                "enchants": {"sharpness": 7, "fire_aspect": 2}, "damage": 20, "speed": 2.5, "unbreakable": True, "glint": True, "held": [("speed", 2), ("night_vision", 1)]}
        f, l, t = B.item_files(spec, ns, fmt); files.update(f); load += l; tick += t
        boss = {"id": "rei", "name": "Rei \"Zumbi\" d'Ouro", "entity": "zombie", "health": 300, "damage": 12, "armor": 8, "speed": 0.3, "scale": 2.0,
                "weapon": "iron_axe", "helmet": "golden_helmet", "bar": "purple", "range": 32, "announce": "O rei \"acordou\"!",
                "attacks": [{"kind": k, "every": 1, "power": 3, "value": ""} for k in B.ATTACKS],
                "drops": [{"item": "nether_star", "chance": 100}, {"table": "teste:items/espada", "chance": 100}]}
        f, l, t = B.boss_files(boss, ns, fmt); files.update(f); load += l; tick += t
    for k in [x[0] for x in dp.KINDS]:  # the editor's own templates must load too
        files[dp.rel_path(k, "modelo", "x", fmt)] = dp.template(k, "modelo", "x", fmt)
    B.write(root, fmt, files, load, tick)


for mc in sys.argv[1:]:
    print("==", mc)
    cmdtree.fetch_versions()
    fmt = dp.format_for_mc(mc)
    prog = core.Progress()
    if os.environ.get("TEST_JARS"):
        java, jar = os.environ["TEST_JAVA"], Path(os.environ["TEST_JARS"]) / f"{mc}.jar"
    else:
        java, jar = dptest.prepare(mc, os.environ.get("TEST_JAVA", ""), prog)
    root = dp.create_pack(tmp, f"pack-{mc}", "x", fmt, "teste")
    build(root, fmt)
    fns, extra = [], ["forceload add 0 0"]
    if fmt >= B.COMPONENTS:
        fns = ["teste:boss/rei/summon", "teste:boss/rei/attack_2", "teste:boss/rei/attack_6"]
        extra += ["loot spawn 0 100 0 loot teste:items/espada", "recipe take @a *"]
    r = dptest.run(root, mc, java, jar, prog, fns, eula=True, extra=extra, settle=4)
    check(r.started, f"{mc}: server started with format {fmt}")
    for p in r.problems:
        print("   ", p.level, p.file, p.line, p.message[:600].replace("\n", " | "))
    check(not [p for p in r.problems if p.level == "error"], f"{mc}: Minecraft accepted every generated file")
    for fn, ans in r.outputs:
        print("   ", fn, "->", [a[:140] for a in ans][:4])
    eng = completions.Engine(); eng.apply(cmdtree.fetch_bundle(fmt)); eng.set_root(root)
    lint = [x for x in dp.validate(root, eng) if x[0] == "error"]
    for x in lint[:8]:
        print("    lint", x)
    check(not lint, f"{mc}: the editor's own checker agrees with Minecraft")
    # behaviour: the boss really exists with its life, loses no files, and drops its loot when it dies
    if fmt >= B.COMPONENTS:
        sel = "@e[tag=ib.teste.rei,limit=1]"
        probe = {"hp": f"data get entity {sel} Health", "name": f"data get entity {sel} CustomName", "bar": "bossbar get teste:rei value",
                 "scale": f"attribute {sel} {'minecraft:scale' if fmt >= 57 else 'minecraft:generic.scale'} get",
                 "hand": f"data get entity {sel} " + ("equipment.mainhand.id" if fmt >= 71 else "HandItems[0].id"),
                 "kill": f"damage {sel} 100000 minecraft:out_of_world",
                 "star": 'execute if entity @e[type=item,nbt={Item:{id:"minecraft:nether_star"}}]',
                 "sword": 'execute if entity @e[type=item,nbt={Item:{id:"minecraft:netherite_sword"}}]',
                 "glow": 'data get entity @e[type=item,nbt={Item:{id:"minecraft:netherite_sword"}},limit=1] Item.components',
                 "minions": "execute if entity @e[tag=ib.teste.rei.minion]"}
        if True:
            run2 = dptest.run(root, mc, java, jar, prog, (), eula=True, settle=0.2,
                              extra=["forceload add 0 0", "execute positioned 0 100 0 run setblock 0 99 0 stone", "execute positioned 0.5 100 0.5 run function teste:boss/rei/summon",
                                     "execute as " + sel + " at @s run function teste:boss/rei/attack_2", "tick step 1", *[f"{c}" for c in probe.values()]])
        log = run2.log
        for k, want in (("health 300", "300.0f"), ("name", "Rei"), ("star dropped", "Test passed"), ("sword keeps its name", "Espada do"), ("sharpness", "sharpness")):
            check(want in log, f"{mc}: boss/item {k}")
        print("    ", *[x[33:260] for x in log.splitlines() if "has the following" in x or "Test " in x or "value" in x or "Applied" in x or "attribute" in x.lower()][:12], sep="\n     ")
    # a broken pack must be reported with file and line
    brk = dp.create_pack(tmp, f"broken-{mc}", "x", fmt, "quebrado")
    B.write(brk, fmt, {dp.rel_path("recipe", "quebrado", "ruim", fmt): '{"type":"minecraft:crafting_shaped"}',
                       dp.rel_path("loot_table", "quebrado", "ruim", fmt): '{"pools":[{"rolls":1,"entries":[{"type":"minecraft:nada"}]}]}'})
    r = dptest.run(brk, mc, java, jar, prog, eula=True, settle=0.2)
    for p in r.problems:
        print("   ", p.level, p.file, p.line, "|", p.message[:200].replace("\n", " | "))
    got = {p.file: p.line for p in r.problems}
    check(r.blocked == (fmt >= 121), f"{mc}: knows whether the broken JSON stops the world")
    brk = dp.create_pack(tmp, f"broken2-{mc}", "x", fmt, "quebrado")
    B.write(brk, fmt, {dp.rel_path("function", "quebrado", "ruim", fmt): "say ok\n\ngivee @a dirt\n"}, ["quebrado:nao_existe"])
    r = dptest.run(brk, mc, java, jar, prog, eula=True, settle=0.2)
    for p in r.problems:
        print("   ", p.level, p.file, p.line, "|", p.message[:200].replace("\n", " | "))
    got.update({p.file: p.line for p in r.problems})
    check(got.get(dp.rel_path("function", "quebrado", "ruim", fmt)) == 3, f"{mc}: finds the wrong command and its line")
    check(dp.rel_path("recipe", "quebrado", "ruim", fmt) in got, f"{mc}: finds the broken recipe")
    check(dp.rel_path("loot_table", "quebrado", "ruim", fmt) in got, f"{mc}: finds the broken loot table")
    check(any("nao_existe" in p.message for p in r.problems), f"{mc}: finds the missing load function")
    check(not any(dptest.BASE.glob("run-*")), f"{mc}: the test world was deleted")
print("FAILURES:", bad)
sys.exit(bool(bad))
