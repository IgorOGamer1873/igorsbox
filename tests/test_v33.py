"""3.3.0 without windows: NBT, region files, item search, map and the world editor, with small worlds made here. WORLDS (optional): the real ones of tests/world_maker.py."""
import gzip, json, os, shutil, struct, sys, tempfile, traceback, uuid, zipfile, zlib
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import cleanup, core, gamelang, nbt, paths, world as W, worldedit as E, worldfind as F, worldfiles, worldmap as M
from igorsbox.nbt import Byte, Compound, Double, Float, Int, Ints, List, Long, Longs, Short, Str
paths.ensure(); fails = []
C = Compound


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


def boom(kind, fn, *a):
    try:
        fn(*a)
    except kind:
        return
    raise AssertionError(f"{fn} did not complain")


def region(path, chunks, how=2):
    """chunks: {(x, z): Compound or bytes already packed}"""
    path.parent.mkdir(parents=True, exist_ok=True); head, body = bytearray(8192), bytearray()
    for (x, z), c in chunks.items():
        raw = nbt.dumps(c) if isinstance(c, dict) else c
        k = how
        d = {1: gzip.compress, 2: zlib.compress, 3: bytes, 4: lz4}[how](raw)
        if len(d) > 4096 * 20:
            (path.parent / f"c.{x}.{z}.mcc").write_bytes(d); d, k = b"", how | 128
        piece = struct.pack(">IB", len(d) + 1, k) + d; piece += b"\0" * (-len(piece) % 4096)
        i = 4 * ((x & 31) + (z & 31) * 32); head[i:i + 4] = (2 + len(body) // 4096).to_bytes(3, "big") + bytes([len(piece) // 4096]); head[i + 4096:i + 4100] = b"\0\0\0\1"; body += piece
    path.write_bytes(bytes(head + body))


def lz4(raw):
    """LZ4Block of lz4-java: one packed with a repetition, the rest as it is"""
    out = b""
    for at in range(0, len(raw), 60000):
        p = raw[at:at + 60000]; out += b"LZ4Block" + bytes([0x10 | 6]) + struct.pack("<III", len(p), len(p), 0) + p
    run = b"ab" * 20; seq = bytes([0x2F]) + b"ab" + struct.pack("<H", 2) + bytes([40 - 2 - 19 - 5]) + bytes([0x50]) + run[-5:]
    assert W.lz4_block(seq, 40) == run
    return out + b"LZ4Block" + bytes([0x10]) + struct.pack("<III", 0, 0, 0)


def longs(vals, bits):
    per, out = 64 // bits, []
    for a in range(0, len(vals), per):
        out.append(sum(v << (bits * n) for n, v in enumerate(vals[a:a + per])))
    return Longs(struct.pack(f">{len(out)}Q", *out))


def spanning(vals, bits):
    big = sum(v << (bits * n) for n, v in enumerate(vals)); n = (len(vals) * bits + 63) // 64
    return Longs(struct.pack(f">{n}Q", *((big >> (64 * k)) & (2 ** 64 - 1) for k in range(n))))


def chunk(x, z, items=(), extra=None, old=False):
    """Stone up to y 3, and at y 4 a row of 20 kinds of wool; with or without numbers across two longs"""
    names = ["stone", "air"] + [f"kind{n}" for n in range(18)]; cells = [0] * 1024 + [2 + i % 18 for i in range(256)] + [1] * (4096 - 1280)
    pal = List([C(Name=Str("minecraft:" + n)) for n in names]); box = C(id=Str("minecraft:chest"), x=Int(x * 16 + 1), y=Int(4), z=Int(z * 16 + 2), Items=List(list(items)))
    if old:
        return C(DataVersion=Int(2200), Level=C(xPos=Int(x), zPos=Int(z), Status=Str("full"), Sections=List([C(Y=Byte(0), Palette=pal, BlockStates=spanning(cells, 5))]), TileEntities=List([box]), Entities=List(), Heightmaps=C(WORLD_SURFACE=spanning([5] * 256, 9))))
    return C(DataVersion=Int(3465), Status=Str("minecraft:full"), xPos=Int(x), zPos=Int(z), yPos=Int(0), sections=List([C(Y=Byte(0), block_states=C(palette=pal, data=longs(cells, 5)))]), block_entities=List([box]), Heightmaps=C(WORLD_SURFACE=longs([5] * 256, 9)), **(extra or {}))


def stack(i, n, slot=None, **tag):
    return C({**({"Slot": Byte(slot)} if slot is not None else {}), "id": Str("minecraft:" + i), "Count": Byte(n), **({"tag": C(tag)} if tag else {})})


ME = uuid.UUID("a9ebbbea-891b-3b65-be59-5c7c8972e072")


def player(**more):
    return C(DataVersion=Int(3465), UUID=Ints(ME.bytes), Pos=List([Double(1.5), Double(5), Double(2.5)]), Dimension=Str("minecraft:overworld"), Health=Float(20), foodLevel=Int(20), XpLevel=Int(3), playerGameType=Int(0),
             Motion=List([Double(0)] * 3), FallDistance=Float(9), Inventory=List([stack("stick", 5, 0), stack("iron_boots", 1, 100)]), EnderItems=List(), **more)


def world(name, level=None, alone=True, regions=None):
    d = Path(tmp) / name; d.mkdir(); p = player()
    data = C(DataVersion=Int(3465), LevelName=Str(name), GameType=Int(0), Difficulty=Byte(2), hardcore=Byte(0), allowCommands=Byte(0), DayTime=Long(50123), raining=Byte(0), thundering=Byte(0), rainTime=Int(5), thunderTime=Int(5), clearWeatherTime=Int(0),
             SpawnX=Int(1), SpawnY=Int(5), SpawnZ=Int(2), GameRules=C(keepInventory=Str("false"), randomTickSpeed=Str("3")), Version=C(Name=Str("1.20.1")), **({"Player": p} if alone else {}), **(level or {}))
    (d / "level.dat").write_bytes(nbt.pack(C(Data=data))); (d / "playerdata").mkdir(); (d / "playerdata" / f"{ME}.dat").write_bytes(nbt.pack(p))
    for rel, (cs, how) in (regions or {"region/r.0.0.mca": ({(0, 0): chunk(0, 0, [stack("diamond", 5, 0)])}, 2)}).items():
        region(d / rel, cs, how)
    return d


def nbts():
    c = C(a=Byte(-1), b=Short(-2), c=Int(3), d=Long(-4), e=Float(0.1), f=Double(0.1), g=nbt.Bytes(b"\1\2"), h=Str("é\0😀"), i=List([Str("x")]), j=List(), k=C(), l=Ints.of([1, -2]), m=Longs.of([-3]), n=List([List([Int(1)]), List([], 3)]))
    raw = nbt.dumps(c, "raiz"); name, back = nbt.loads(raw); assert name == "raiz" and nbt.dumps(back, name) == raw and back["h"] == "é\0😀" and nbt.plain(back["l"]) == [1, -2] and b"\xc0\x80" in raw and b"\xed\xa0" in raw
    for n in range(len(raw) - 1):
        boom(nbt.BadNBT, nbt.loads, raw[:n])
    boom(nbt.BadNBT, nbt.loads, b"lixo"); boom(nbt.BadNBT, nbt.unpack, gzip.compress(raw)[:-9]); boom(nbt.BadNBT, nbt.dumps, C(a=List([Int(1), Str("x")]))); boom(nbt.BadNBT, nbt.unpack, gzip.compress(bytes(5000)), 100)
    boom(nbt.BadNBT, nbt.loads, b"\x0a\0\0" + b"\x09\0\1a" + b"\x09\0\0\0\1" * 3000)


def regions():
    big = chunk(3, 3, extra={"pad": nbt.Bytes(os.urandom(200000))})
    for how in (1, 2, 3, 4):
        f = Path(tmp) / f"how{how}" / "r.-1.0.mca"; region(f, {(-32, 0): chunk(-32, 0), (-1, 31): chunk(-1, 31), (-29, 3): big}, how)
        got = {(x, z): raw for x, z, raw in W.chunks(f)}; assert set(got) == {(-32, 0), (-1, 31), (-29, 3)} == W.present(f) and got[-29, 3] == nbt.dumps(big), how
        assert [c[:2] for c in W.chunks(f, {(-1, 31)})] == [(-1, 31)]
    d = bytearray(f.read_bytes()); d[8192 + 5:8192 + 60] = b"\xff" * 55; f.write_bytes(d); (f.parent / "c.-29.3.mcc").unlink()
    assert sorted(raw is None for _x, _z, raw in W.chunks(f)) == [False, True, True]
    f.write_bytes(b"\0\0\2\1" * 3); assert list(W.chunks(f)) and all(raw is None for *_a, raw in W.chunks(f)); f.write_bytes(b""); assert not list(W.chunks(f)) and not W.present(f)


def finding():
    inner = C(Items=List([stack("diamond", 7, 0), stack("stone", 1, 1)])); trade = C(id=Str("minecraft:villager"), Pos=List([Double(-0.5), Double(5), Double(3)]), Offers=C(Recipes=List([C(buy=stack("diamond", 9), sell=stack("diamond", 9))])), Inventory=List([stack("diamond", 2)]))
    ride = C(id=Str("minecraft:chest_minecart"), Pos=List([Double(1), Double(5), Double(3)]), Items=List([stack("diamond", 1, 0)]), Passengers=List([C(id=Str("minecraft:item"), Item=stack("diamond", 3))]))
    named = stack("stick", 1, 2, display=C(Name=Str('{"text":"Cajado do ","extra":["Hastor"]}')))
    d = world("acha", regions={"region/r.0.0.mca": ({(0, 0): chunk(0, 0, [stack("diamond", 5, 0), stack("shulker_box", 1, 1, BlockEntityTag=inner), named]), (1, 0): b"\x0a\0\0\x03\0\5Count"}, 2), "entities/r.-1.0.mca": ({(-1, 0): C(Entities=List([trade, ride]))}, 2),
                               "dimensions/mod/lua/region/r.0.0.mca": ({(0, 0): chunk(0, 0, [stack("diamond", 11, 0)])}, 2)})
    w = W.World(d); assert [x.id for x in w.dims()] == ["minecraft:overworld", "mod:lua"]; s = F.scan(w); r = F.by_place(s, F.search(s, "DIAMÔND"))
    assert [x[1] for x in r] == [12, 11, 3, 2, 1] and s.damaged == 1 and s.totals()["minecraft:stick"] == 6, ([x[1] for x in r], s.damaged, s.totals())
    assert any(f.inside == ("minecraft:shulker_box",) for f in r[0][2]) and (r[0][0].x, r[0][0].y, r[0][0].z) == (1, 4, 2) and r[1][0].dim == "mod:lua" and next(x[0].x for x in r if x[1] == 2) == -1
    assert F.search(s, "hastor")[0].name == "Cajado do Hastor" and F.search(s, "bau do") == [] and len(F.search(s, "graveto", {"minecraft:stick": "Graveto"})) == 2

    class Stop(core.Progress):
        def check(self):
            raise core.Cancelled()
    boom(core.Cancelled, F.scan, w, Stop())
    paper = world("papel", alone=False); region(Path(tmp) / "papel_nether/DIM-1/region/r.0.0.mca", {(0, 0): chunk(0, 0, [stack("diamond", 4, 0)])}); w = W.World(paper); assert [x.id for x in w.dims()][1] == "minecraft:the_nether" and F.scan(w).totals()["minecraft:diamond"] == 9


def maps():
    assert len(M.OLD) == 253 and M.OLD[35] == "white_wool" and M.old_name(35, 14) == "red_wool" and M.OLD[133] == "emerald_block" and M.OLD[152] == "redstone_block" and M.OLD[173] == "coal_block" and M.OLD[208] == "dirt_path" and M.old_name(4000, 1) == "#4000"
    for old in (False, True):
        cols = M.columns(chunk(0, 0, old=old)); assert [c[:2] for c in cols] == [(f"kind{i % 18}", 4) for i in range(256)], cols[:20]
    assert M.columns(C(Status=Str("minecraft:noise"), sections=List([]))) is None
    d = world("mapa", regions={"region/r.0.0.mca": ({(0, 0): chunk(0, 0), (2, 1): chunk(2, 1), (3, 1): b"x"}, 2)}); f = W.World(d).dims()[0].regions()[0, 0]
    t = M.tile(f, "minecraft:overworld"); assert t.damaged == 1 and t.at(33, 17) == ("kind17", 4) and t.at(100, 100) is None and len(list(M.CACHE.glob("*.tile"))) == 1
    raw = M.paint(t); assert len(raw) == 512 * 512 * 4 and raw[3] == 255 and raw[4 * 100] == 0 and M.tile(f, "minecraft:overworld").at(33, 17) == ("kind17", 4)
    region(f, {(0, 0): chunk(0, 0), (9, 9): chunk(9, 9)}); assert M.tile(f, "minecraft:overworld").at(145, 145) and len(list(M.CACHE.glob("*.tile"))) == 1
    next(M.CACHE.glob("*.tile")).write_bytes(b"x"); assert M.tile(f, "minecraft:overworld").at(145, 145); assert M.build(f, stop=lambda: True) is None
    assert any(i.key == "cache:world-maps" for i in cleanup.scan(core.Settings())) and M.color("stone") == (125, 125, 125) and M.color("mod_block") == M.color("mod_block") and all(32 <= sum(M.color(n)) for n in ("dirt_path", "grass", "oak_leaves"))


def editing():
    d = world("edita"); before = {p: p.read_bytes() for p in d.rglob("*") if p.is_file()}
    s = E.Session(d); s.rules.set_rule("keepInventory", True); s.rules.set_rule("randomTickSpeed", 9); s.rules.put("time", 18000); s.rules.put("weather", "rain"); s.rules.put("difficulty", "hard"); s.rules.put("spawn", [7, 8, 9])
    p = s.player(str(ME)); assert p.player.in_level and len(p.copies) == 2; p.put("level", 50); p.put("pos", ("minecraft:the_nether", 1, 2, 3)); p.set_item(0, p.recount(p.bag()[0], 64)); p.set_item(p.free(), p.new_item("Diamond".lower(), 2)); p.set_item(100); copy = s.save("tudo")
    for q in (nbt.read(d / "level.dat")[1]["Data"]["Player"], nbt.read(d / "playerdata" / f"{ME}.dat")[1]):  # the two copies change together
        assert q["XpLevel"] == 50 and q["Dimension"] == "minecraft:the_nether" and q["FallDistance"] == 0 and [(int(i["Slot"]), int(i["Count"])) for i in q["Inventory"]] == [(0, 64), (1, 2)] and isinstance(q["Inventory"][1]["Count"], Byte)
    r = E.Rules(d); assert r.game_rules() == {"keepInventory": True, "randomTickSpeed": 9} and r.get("time") == 18000 and r.data["DayTime"] == 2 * 24000 + 18000 and r.get("weather") == "rain" and r.get("difficulty") == "hard" and r.get("spawn") == [7, 8, 9]
    assert copy and len(E.copies(d)) == 1 and E.Session(d).save("nada") is None; E.undo(d, E.copies(d)[0]); assert {p: p.read_bytes() for p in d.rglob("*") if p.is_file() and p.name != "session.lock"} == before
    assert len(E.copies(d)) == 2 and E.copies(d)[0].what.startswith("Undid")
    # changed by somebody else, and an error in the middle: the world stays whole
    s = E.Session(d); s.rules.put("time", 1); o = E.Rules(d); o.put("time", 2); o.save("outro"); boom(W.Busy, s.save, "x"); assert E.Rules(d).get("time") == 2
    now = {p: p.read_bytes() for p in d.rglob("*") if p.is_file() and p.name != "session.lock"}; real, calls = E._put, []

    def fails_second(path, how):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, how)
    E._put = fails_second; s = E.Session(d); s.player(str(ME)).put("level", 1)
    try:
        boom(OSError, s.save, "x")
    finally:
        E._put = real
    assert len(calls) > 2 and {p: p.read_bytes() for p in d.rglob("*") if p.is_file() and p.name != "session.lock"} == now and not list(d.rglob("*.part"))
    for n in range(14):
        r = E.Rules(d); r.put("time", n); r.save(str(n))
    assert len(E.copies(d)) == E.KEEP and E.copies(d)[0].what == "13"
    # a copy somebody tampered with cannot write outside the world
    z = E.copies(d)[0].path
    with zipfile.ZipFile(z, "w") as q:
        q.writestr("igorsbox-edit.json", json.dumps({"when": 9e9, "what": "x", "world": "", "files": [["../fora.txt", True]]})); q.writestr("files/0", "x")
    boom(ValueError, E.undo, d, E.copies(d)[0]); assert not (Path(tmp) / "fora.txt").exists()


def players():
    d = world("gente"); s = E.Session(d); p = s.player(str(ME)); boom(ValueError, p.new_item, "com espaço", 1)
    for c in p.copies:
        c["RootVehicle"] = C()
    boom(ValueError, p.put, "pos", ("minecraft:overworld", 1, 2, 3))
    old = E.PlayerEdit(d, W.World(d).players()[0]); old.version = 1343
    for c in old.copies:
        c["Dimension"] = Int(0)
    old.put("pos", ("minecraft:the_end", 1, 2, 3)); assert old.data["Dimension"] == 1 and isinstance(old.data["Dimension"], Int); boom(ValueError, old.put, "pos", ("mod:lua", 1, 2, 3))
    new = E.PlayerEdit(d, W.World(d).players()[0]); new.version = 5141
    for c in new.copies:
        c["equipment"] = C(head=C(id=Str("minecraft:stone"), count=Int(1))); c["Inventory"] = List()
    assert new.bag()[103]["id"] == "minecraft:stone"; new.set_item(103); new.set_item(-106, new.new_item("shield", 1)); assert set(new.data["equipment"]) == {"offhand"} and "Slot" not in new.data["equipment"]["offhand"] and isinstance(new.data["equipment"]["offhand"]["count"], Int)
    solo = world("solo26", {"singleplayer_uuid": Ints(ME.bytes)}, alone=False); q = W.World(solo).players(); assert q[0].name == "Owner of the world" and not q[0].in_level and W.World(solo).players({str(ME): "Igor"})[0].name == "Igor"
    (solo / "usercache.json").write_text("x"); (solo.parent / "usercache.json").write_text(json.dumps([{"uuid": str(ME), "name": "Ana"}])); assert W.World(solo).players()[0].name == "Ana"; (solo / "playerdata" / f"{uuid.uuid4()}.dat").write_bytes(b"x"); assert len(W.World(solo).players()) == 1


def chunks():
    big = chunk(5, 5, extra={"pad": nbt.Bytes(os.urandom(200000))}); d = world("corta", regions={"region/r.0.0.mca": ({(0, 0): chunk(0, 0), (5, 5): big, (6, 5): chunk(6, 5)}, 2), "entities/r.0.0.mca": ({(5, 5): C(Entities=List())}, 2), "poi/r.0.0.mca": ({(6, 5): C()}, 2)})
    over = W.World(d).dims()[0]; before = {p: p.read_bytes() for p in d.rglob("*") if p.is_file()}; mcc = d / "region/c.5.5.mcc"; assert mcc.exists()
    E.delete_chunks(d, over, {(5, 5), (40, 40)}, "x"); f = d / "region/r.0.0.mca"; assert W.present(f) == {(0, 0), (6, 5)} and not mcc.exists() and not W.present(d / "entities/r.0.0.mca") and W.present(d / "poi/r.0.0.mca") == {(6, 5)}
    E.undo(d, E.copies(d)[0]); assert {p: p.read_bytes() for p in d.rglob("*") if p.is_file() and p.name != "session.lock"} == before; assert E.delete_chunks(d, over, {(9, 9)}, "x") is None


def real_worlds():
    for d in sorted(Path(os.environ["WORLDS"]).iterdir()):
        k = json.loads((d / "known.json").read_text()); w = W.World(d / "world"); s = F.scan(w); assert s.totals()["minecraft:diamond"] == sum(k["diamonds"].values()) and not s.damaged, d.name
        assert worldfiles.world_info(d / "world").seed, (d.name, "seed")


step("NBT", nbts); step("region files", regions); step("finding", finding); step("maps", maps); step("editing", editing); step("players", players); step("chunks", chunks)
if os.environ.get("WORLDS"):
    step("real worlds", real_worlds)
print("FAILED:", fails); sys.exit(bool(fails))
