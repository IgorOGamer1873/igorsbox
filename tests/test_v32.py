"""3.2.0 without windows: explanations, rename, creators and the converter. CHECKER_HOME: folder with game data (k/igorsbox/mcdata)."""
import json, os, shutil, sys, tempfile, traceback
from pathlib import Path
data_home = os.environ.get("CHECKER_HOME")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l", IGORSBOX_LANG="en")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import old_pack
from tests_more import cube
from igorsbox import cleanup, cmdtree, completions, core, datapacks as dp, dpbuild as B, dpconvert as C, dpdocdata as D, dpdocs, dphistory, dplive, dpmore as M, dprename as R, paths, snbt
paths.ensure()
if data_home:
    shutil.copytree(Path(data_home) / "k/igorsbox/mcdata", cmdtree.DIR, dirs_exist_ok=True)
fails, ENG = [], {}


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


def engine(fmt, root=None):
    if fmt not in ENG:
        ENG[fmt] = completions.Engine(); ENG[fmt].apply(cmdtree.fetch_bundle(fmt))
    ENG[fmt].set_root(root)
    return ENG[fmt]


def pack(name="p", fmt=129):
    root = dp.create_pack(tempfile.mkdtemp(), name, "x", fmt, "demo")
    dp.create_load_tick(root, "demo", fmt)

    def w(rel, x):
        f = root / "data" / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(x if isinstance(x, str) else json.dumps(x, indent=1), encoding="utf-8")
    return root, w


def docs():
    root, w = pack()
    w("demo/function/boss/hit.mcfunction", "# Hits everybody\nsay hit\n"); w("demo/function/load.mcfunction", "function demo:boss/hit\n")
    for fmt in (129, 48, 15):
        e = engine(fmt, root)
        at = lambda text, word: dpdocs.at(e, "function", "", text, 0, text.index(word) + 1)
        assert at("execute as @a run say oi", "execute").what
        assert at("give @a[distance=..5] stick", "distance").what
        assert at("gamerule keepInventory true" if fmt < 94 else "gamerule keep_inventory true", "nventory").what
        assert at("# only a comment with execute", "execute") is None
    e = engine(129, root)
    d = dpdocs.at(e, "function", "", "function demo:boss/hit", 0, 14)
    assert "Hits everybody" in d.what + d.text and d.opens, d
    assert dpdocs.at(e, "function", "", "give @s stick[enchantments={sharpness:5}]", 0, 30).title.endswith("sharpness")
    assert dpdocs.at(e, "json", "recipe", '{"type": "minecraft:smelting"}', 0, 3)


def rename():
    root, w = pack()
    w("demo/function/boss/hit.mcfunction", "# demo:boss/hit is the hit\nsay hit\n")
    w("demo/function/boss/hit2.mcfunction", "say 2\n$function demo:boss/$(x)\n")
    w("demo/function/load.mcfunction", 'function demo:boss/hit\nfunction demo:boss/hit2\nschedule function demo:boss/hit 1s\nfunction #demo:boss/hit\ndata modify storage demo:boss/hit a set value 1\n'
      'tellraw @a {text:"x",click_event:{action:"run_command",command:"/function demo:boss/hit"}}\nloot give @s loot demo:boss/hit\n')
    w("demo/tags/function/boss/hit.json", {"values": ["demo:boss/hit", {"id": "demo:boss/hit2", "required": False}]})
    w("demo/loot_table/boss/hit.json", {"pools": []})
    p = R.plan(root, root / "data/demo/function/boss/hit.mcfunction", "chefe/golpe")
    n, ver = R.apply(root, p)
    t = (root / "data/demo/function/load.mcfunction").read_text()
    assert t.count("demo:chefe/golpe") == 3 and "demo:boss/hit2" in t and "function #demo:boss/hit" in t and "storage demo:boss/hit" in t and "loot demo:boss/hit" in t, t
    assert json.loads((root / "data/demo/tags/function/boss/hit.json").read_text())["values"][0] == "demo:chefe/golpe"
    assert p.notes and dphistory.versions(root)
    R.apply(root, R.plan(root, root / "data/demo", "novo"))
    assert "demo:" not in (root / "data/novo/function/load.mcfunction").read_text() and (root / "data/novo/tags/function/boss/hit.json").is_file()
    for bad in ("", "Com Espaço", "../x", "a//b"):
        try:
            R.plan(root, root / "data/novo/function/load.mcfunction", bad); raise AssertionError(bad)
        except ValueError:
            pass


def nbt_text():
    for s in ('{a:1b,b:[I;1,2],c:"x y",d:1.5f,"e f":{g:[1L,2L]}}', "{text:'ele disse \"oi\"'}"):
        assert snbt.loads(snbt.dumps(snbt.loads(s))) == snbt.loads(s), s
    assert snbt.dumps(snbt.loads("{a:1b,b:2s,c:3L,d:1.5f,e:2.0d,duration:3}")) == "{a:1b,b:2s,c:3l,d:1.5f,e:2.0,duration:3}"
    base, comps, gone = snbt.item_parts('stick[custom_data={a:1b},!damage,lore=["x, ]"]]')
    assert base == "stick" and gone == ["damage"] and comps["lore"] == ["x, ]"]


def creators():
    for fmt in (129, 107, 71, 48, 41, 15):
        root, w = pack("c", fmt); w(f"demo/{dp.folder('function', fmt)}/hit.mcfunction", "say hit\n")

        def put(res):
            B.write(root, fmt, *res)
        trades = [{"want": "emerald", "want_n": 5, "want2": "stick", "want2_n": 2, "give": "★ demo:items/espada", "give_n": 1, "uses": 3, "xp": 5}]
        if fmt >= 41:
            put(B.item_files({"id": "espada", "name": "Espada \"d'Ouro\"", "base": "golden_sword", "enchants": {"sharpness": 7}, "damage": 20, "speed": 2.5}, "demo", fmt))
            put(M.trade_files({"id": "loja", "where": "own", "profession": "librarian", "level": 1, "name": "Zé", "still": True, "trades": trades}, "demo", fmt, root, "★ "))
        for at, fn in ((M.ENCHANT_FILES, lambda: M.enchantment_files({"id": "x", "name": "X", "items": "sword", "levels": 3, "effects": [{"kind": k, "power": 1.0, "value": "demo:hit" if k == "function" else ""} for k in M.EFFECTS]}, "demo", fmt, root, True, True)),
                       (M.TRADE_FILES, lambda: M.trade_files({"id": "f", "where": "all", "profession": "farmer", "level": 2, "name": "", "still": False, "trades": trades}, "demo", fmt, root, "★ ")),
                       (M.DIALOGS, lambda: M.dialog_files({"id": "d", "title": "Oi", "lines": ["a"], "buttons": [{"label": "b", "kind": "function", "value": "demo:hit"}]}, "demo", fmt, root, True))):
            try:
                put(fn()); ok = True
            except ValueError as e:
                ok = False; assert str(fmt) in str(e)
            assert ok == (fmt >= at), (fmt, at)
        put(M.structure_files({"id": "s", "biomes": ["#minecraft:is_forest"], "spacing": 12, "under": True, "low": 20, "high": -20, "air": True}, "demo", fmt, [cube(3000)]))
        errs = [x for x in dp.validate(root, engine(fmt, root)) if x[0] == "error"]
        assert not errs, (fmt, errs)
    f = Path(tmp) / "s.nbt"; f.write_bytes(cube(3000)); assert M.read_structure(f)[0] == [3, 3, 3]
    f.write_bytes(b"lixo")
    try:
        M.read_structure(f); raise AssertionError("junk was accepted")
    except ValueError:
        pass
    rel = "data/minecraft/tags/enchantment/in_enchanting_table.json"
    root, w = pack(); w(rel[5:], {"values": ["a:b"]}); assert json.loads(M.in_tag(root, rel, ["c:d", "a:b"]))["values"] == ["a:b", "c:d"]
    base = {"effects": {"sky_color": 1, "water_color": 2}, "spawners": {"monster": [{"type": "minecraft:zombie"}], "creature": []}}
    b = M.biome({"sky": "#ff0000", "only_mine": True, "mobs": [{"mob": "pig", "group": "creature", "weight": 1, "min": 3, "max": 1}]}, base, 48)
    assert b["effects"]["sky_color"] == 0xFF0000 and b["spawners"]["monster"] == [] and b["spawners"]["creature"][0] == {"type": "minecraft:pig", "weight": 1, "minCount": 1, "maxCount": 3}
    b = M.biome({"sky": "ff0000"}, {"effects": {}}, 129); assert b["attributes"]["minecraft:visual/sky_color"] == "#ff0000"


def converter():
    old = old_pack.make(tmp); before = {f: f.read_bytes() for f in old.rglob("*") if f.is_file()}
    for fmt in (26, 41, 48, 57, 61, 71, 80, 94, 107, 121, 129):
        rep = C.convert(old, tmp, fmt, "novo", None, engine(fmt))
        errs = [x for x in rep.left if x[0] == "error"]
        assert not errs, (fmt, errs)
        twice = C.convert(rep.out, tmp, 129, "de novo", None, engine(129)) if fmt < 129 else None  # in two trips it also arrives well
        assert not twice or not [x for x in twice.left if x[0] == "error"], (fmt, twice.left)
    assert {f: f.read_bytes() for f in old.rglob("*") if f.is_file()} == before, "the original changed"
    assert C.convert(old, tmp, 129, "novo").out.name not in ("novo", "velho"), "an existing folder is never used"
    for fmt in (15, 10):
        try:
            C.convert(old, tmp, fmt, "x"); raise AssertionError("went back")
        except ValueError:
            pass
    assert not list(Path(tmp).glob(".*converting"))

    class Stop:
        def status(self, *a): pass
        def check(self): raise core.Cancelled()
    try:
        C.convert(old, tmp, 129, "parado", Stop()); raise AssertionError
    except core.Cancelled:
        assert not (Path(tmp) / "parado").exists() and not list(Path(tmp).glob(".*converting"))
    notes = []
    c = C.Conv(15, 129, note=notes.append)
    for a, b in {"say oi   dois  espaços": "say oi   dois  espaços", "# give @s stick{a:1}": "# give @s stick{a:1}", "  give @s stick{a:1b} 2": "  give @s stick[custom_data={a:1b}] 2",
                 "$give @s stick{a:$(x),b:\"$(y)\"}": "$give @s stick[custom_data={a:$(x),b:\"$(y)\"}]", "gamerule disableRaids true": "gamerule raids false",
                 "attribute @s generic.max_health modifier add 1-2-3-4-5 vida 4 multiply": "attribute @s max_health modifier add minecraft:00000001-0002-0003-0004-000000000005 4 add_multiplied_total",
                 "execute if data entity @s SelectedItem.tag.foo run give @s grass": "execute if data entity @s SelectedItem.components.\"minecraft:custom_data\".foo run give @s short_grass",
                 "give @s stick{quebrado": "give @s stick{quebrado", "": ""}.items():
        assert c.function(a) == b, (a, c.function(a))
    assert any("left as it was" in n for n in notes)
    same = C.Conv(121, 129)
    t = 'give @s diamond_sword[enchantments={sharpness:5},custom_name={text:"a"}] 1\ntellraw @a {text:"x",hover_event:{action:"show_text",value:"oi"}}'
    assert same.function(t) == t


def cleaning():
    a, b = dplive.WORLDS / "old", dplive.WORLDS / "on"
    for d in (a, b):
        d.mkdir(parents=True); (d / "x").write_text("x" * 99)
    dplive.OPEN.add(b)
    it = next(i for i in cleanup.scan(core.Settings()) if i.key == "cache:test-worlds")
    assert it.paths == [a]; cleanup.clean(core.Settings(), [it.key]); assert b.exists() and not a.exists()
    dplive.OPEN.discard(b)


def tables():
    pt = json.loads((Path(__file__).resolve().parents[1] / "igorsbox/lang/pt.json").read_text())
    assert len(D.COMMANDS) > 60 and len(D.COMPONENTS) > 60 and all(k for k in D.ENCHANTMENTS) and pt


step("tables", tables); step("explanations", docs); step("rename", rename); step("NBT text", nbt_text); step("creators", creators); step("converter", converter); step("cleaning", cleaning)


def whitelist():
    """New versions of Minecraft turn it on when nothing is said (3.2.1)."""
    import inspect
    from igorsbox import dptest, modpacks, servers
    assert servers.DEFAULT_PROPS["white-list"] == "false"
    assert all('"white-list": "false"' in inspect.getsource(x) for x in (dplive.Live._do_start, dptest, modpacks))


def joining():
    for pre in ("", "System chat: "):
        for who, what in (("Igor_1", "joined"), ("Igor_1", "left")):
            m = dplive.JOINED.match(f"[01:13:21] [Server thread/INFO]: {pre}{who} {what} the game"); assert m and m.groups() == (who, what)
    for fake in ("[Not Secure] <Ana> Bob joined the game", "<Ana> Bob joined the game", "<Ana> System chat: Bob joined the game", "[Server] Bob joined the game"):
        assert not dplive.JOINED.match("[01:13:21] [Server thread/INFO]: " + fake), fake


step("whitelist", whitelist); step("joining", joining)
print("FAILED:", fails)
sys.exit(bool(fails))
