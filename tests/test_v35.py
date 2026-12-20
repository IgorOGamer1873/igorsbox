"""3.5.0 without windows: mod problems, the performance pack (with a false Modrinth), video settings, Java, power, Paper, the official launcher and NBT."""
import hashlib, io, json, os, sys, tempfile, traceback, zipfile
from pathlib import Path
tmp = tempfile.mkdtemp(); T = Path(tmp)
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import boost as B, modcheck as C, nbt, nbtedit as N, official as O, papermode as P, paths, servers, tune, videoopts as V, world as W, worldedit
from igorsbox.instances import Instance
paths.ensure(); fails = []


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


def jar(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in files.items():
            z.writestr(k, v if isinstance(v, (str, bytes)) else json.dumps(v))
    return b.getvalue()


def fab(i, v="1.0.0", **k):
    return jar({"fabric.mod.json": {"schemaVersion": 1, "id": i, "version": v, "name": i.title(), **k}})


def toml(i, v="1.0", deps="", fn="META-INF/neoforge.mods.toml", **more):
    return jar({fn: f'modLoader="javafml"\n[[mods]]\nmodId="{i}"\nversion="{v}"\ndisplayName="{i.title()}"\n{deps}', **more})


def versions():
    for rules, have, want in (([">=1.2"], "1.2.0", True), ([">=1.2"], "1.1.9", False), (["~1.2"], "1.2.9", True), (["~1.2"], "1.3", False), (["^1.2"], "1.9", True), (["^1.2"], "2.0", False), (["1.2.x"], "1.2.7", True), (["1.2.x"], "1.3", False),
                              ([">=1.0 <2.0"], "1.5", True), ([">=1.0 <2.0"], "2.0", False), (["1.0", "3.0"], "3.0", True), (["*"], "abc", True), ([">=1.0"], "abc", None), ([">1.0-beta.2"], "1.0", True), (["1.0-beta.10"], "1.0-beta.9", False),
                              ([">= 26.4"], "26.4.1", True), ([">=26.4-"], "26.4-beta.1", True), (["=0.8.15+mc1"], "0.8.13+mc1", False), (["<0.5"], "0.5+x", False), ([], "1", True)):
        assert C.fits(rules, have) is want, (rules, have, C.fits(rules, have))
    for r, have, want in (("[1.2,2.0)", "1.5", True), ("[1.2,2.0)", "2.0", False), ("[1.2,)", "9", True), ("(1.2,)", "1.2", False), ("[1.2]", "1.2", True), ("[1.2]", "1.3", False), ("[1.0,1.1),[2.0,)", "2.5", True), ("1.2", "0.1", None), ("", "x", True), ("[1,)", "1.20.1-0.5", True), ("[1,)", "abc", None)):
        assert C.in_range(r, have) is want, (r, have)


def checks():
    d = T / "mods"; d.mkdir()
    put = lambda n, b: (d / n).write_bytes(b)  # noqa: E731
    put("a.jar", fab("a", depends={"minecraft": ">=26.4", "b": "*", "fabricloader": ">=0.99", "fabric-rendering-v1": "*", "java": ">=99"})); put("b.jar.disabled", fab("b")); put("old.jar", fab("old", depends={"minecraft": "~1.20", "zzz": "*"}))
    put("c1.jar", fab("c", "1.0")); put("c2.jar", fab("c", "1.1")); put("x.jar", fab("x", breaks={"c": "*", "minecraft": "<1.0"})); put("n.jar", toml("n")); put("bad.jar", b"zip?"); put("srv.jar", fab("srv", environment="server", depends={"nope": "*"}))
    put("w.jar", fab("w", depends={"lib": ">=2", "in": ">=1"})); put("lib.jar", fab("lib", "1.5"))
    put("holder.jar", jar({"fabric.mod.json": {"id": "holder", "version": "1", "jars": [{"file": "j/in.jar"}, {"file": "missing.jar"}]}, "j/in.jar": fab("in", "1.4")})); put("readme.txt", b"x")
    i = C.scan(d); got = {(p.kind, p.info.id or p.info.path.name, p.dep) for p in C.problems(i, "26.4.1", "fabric", "0.20.1")}
    assert got == {("off", "a", "b"), ("old", "a", "fabricloader"), ("missing", "a", "fabric-rendering-v1"), ("game", "old", "minecraft"), ("missing", "old", "zzz"), ("twice", "c", ""), ("breaks", "x", "c"), ("loader", "n", ""), ("broken", "bad.jar", ""), ("old", "w", "lib")}, got
    tw = next(p for p in C.problems(i, "26.4.1", "fabric") if p.kind == "twice"); assert tw.info.version == "1.0" and tw.other.version == "1.1"
    assert not next(p for p in C.problems(i, "26.4.1", "fabric") if p.kind == "loader").stops and C.scan(d) == i
    f = T / "forge"; f.mkdir(); both = {**{"fabric.mod.json": {"id": "both", "version": "1"}}}
    (f / "both.jar").write_bytes(toml("both", deps='[[dependencies.both]]\nmodId="minecraft"\ntype="required"\nversionRange="[1.21,1.21.1)"\n[[dependencies.both]]\nmodId="kotlinforforge"\ntype="REQUIRED"\nversionRange="[5,)"\n[[dependencies.both]]\nmodId="foe"\ntype="incompatible"\nversionRange="[0,)"\n', **both))
    assert {p.dep for p in C.problems(C.scan(f, "neoforge"), "1.21.1", "neoforge")} == {"kotlinforforge"} and C.scan(f, "fabric")[0].loader == "fabric"
    (f / "kff.jar").write_bytes(jar({"META-INF/jarjar/k.jar": toml("kotlinforforge", "5.3")})); assert not C.problems(C.scan(f, "neoforge"), "1.21.1", "neoforge")
    (f / "exact.jar").write_bytes(toml("exact", deps='[[dependencies.exact]]\nmodId="minecraft"\nversionRange="[1.21.0]"\n[[dependencies.exact]]\nmodId="nothing"\nmandatory=false\nversionRange="[1,)"\n')); assert [(p.info.id, p.kind) for p in C.problems(C.scan(f, "neoforge"), "1.21.1", "neoforge")] == [("exact", "game")]; (f / "exact.jar").unlink()
    (f / "foe.jar").write_bytes(toml("foe")); assert [p.kind for p in C.problems(C.scan(f, "neoforge"), "1.21.1", "neoforge")] == ["breaks"]
    assert [p.kind for p in C.problems(C.scan(f, "neoforge"), "1.22", "neoforge")][0] in ("game", "breaks") and any(p.kind == "game" for p in C.problems(C.scan(f, "neoforge"), "1.22", "neoforge"))


SHOP = {}


def shop(slug, data, kind="release", deps=(), mc=("26.4.1",), loaders=("fabric",)):
    v = {"id": f"v-{slug}-{len(SHOP.get(slug, []))}", "project_id": "P" + slug, "version_type": kind, "version_number": "1", "name": slug, "game_versions": list(mc), "loaders": list(loaders),
         "files": [{"primary": True, "url": f"mem:{slug}-{len(SHOP.get(slug, []))}", "filename": f"{slug}-{len(SHOP.get(slug, []))}.jar", "hashes": {"sha1": hashlib.sha1(data).hexdigest()}}], "dependencies": [{"dependency_type": "required", **d} for d in deps], "data": data}
    SHOP.setdefault(slug, []).insert(0, v); return v


def fake(url, ttl=0, params=None):
    part = url.split("/v2/")[1].split("/")
    if part[0] == "version":
        return next(v for vs in SHOP.values() for v in vs if v["id"] == part[1])
    vs = SHOP.get(part[1]) or SHOP.get(part[1][1:], []); return [v for v in vs if json.loads(params["game_versions"])[0] in v["game_versions"] and set(json.loads(params["loaders"])) & set(v["loaders"])]


class Web:
    def post(self, url, json=None, timeout=0):  # noqa: A002
        hit = {h: v for h in json["hashes"] for vs in SHOP.values() for v in vs if v["files"][0]["hashes"]["sha1"] == h}
        return type("R", (), {"raise_for_status": lambda s: None, "json": lambda s: hit})()


def get(url, dest, sha1=None, *a, **k):
    if url == "mem:boom": raise OSError("no internet")
    Path(dest).write_bytes(next(v["data"] for vs in SHOP.values() for v in vs if v["files"][0]["url"] == url)); return dest


def pack():
    B.get_json, B.S, B.download = fake, Web(), get
    shop("sodium", fab("sodium", "0.9")); pinned = SHOP["sodium"][0]["id"]; shop("sodium", fab("sodium", "1.0")); shop("sodium", fab("sodium", "1.1-beta"), "beta")
    shop("lithium", fab("lithium")); shop("ferrite-core", fab("ferritecore")); shop("cull-leaves", fab("cullleaves", depends={"fabric-api": "*"}), deps=({"project_id": "Pfabric-api"},)); shop("fabric-api", fab("fabric-api"))
    shop("rrls", fab("rrls", breaks={"lithium": "*"})); shop("badoptimizations", fab("badoptimizations", depends={"unlisted": "*"}), deps=({"project_id": "Plonely"},)); shop("lonely", fab("lonely"))
    shop("iris", fab("iris", depends={"sodium": "0.9.x"}), deps=({"project_id": "Psodium", "version_id": pinned},))
    i = Instance.create("Pack", "26.4.1", "fabric", "0.20.1"); mods = i.game_dir / "mods"; mods.mkdir(); (mods / "meu.jar").write_bytes(fab("meu", depends={"fabric-api": "*"})); (mods / "fc.jar").write_bytes(SHOP["ferrite-core"][0]["data"])
    r = B.install(i, ["engine", "logic", "memory", "faces", "packs", "small", "hud"])
    assert {n for n, _v in r.added} == {"Sodium", "Lithium", "Cullleaves"} and r.had == ["Ferritecore"], r
    sk = dict(r.skipped); assert "Lithium" in sk["Resource packs"] and "unlisted" in sk["Small things"] and "no mod" in sk["Screen, texts and items"], sk
    assert sorted(p.name for p in mods.iterdir()) == ["cull-leaves-0.jar", "fabric-api-0.jar", "fc.jar", "lithium-0.jar", "meu.jar", "sodium-1.jar"] and not list(i.game_dir.glob(".boost*"))
    now = B.active(i); assert now == {"engine": "Sodium", "logic": "Lithium", "memory": "Ferritecore", "faces": "Cullleaves"}, now
    assert not B.install(i, ["engine", "logic"]).added
    (mods / "lithium-0.jar").rename(mods / "lithium-0.jar.disabled"); assert "logic" not in B.active(i)
    gone, stay = B.remove(i); assert set(gone) == {"Sodium", "Lithium", "Cullleaves"} and stay == ["Fabric-Api"] and sorted(p.name for p in mods.iterdir()) == ["fabric-api-0.jar", "fc.jar", "meu.jar"] and not B.store_of(i).exists()
    r = B.install(i, ["engine", "shaders"]); assert dict(r.added) == {"Sodium": "0.9", "Iris": "1.0.0"}, r  # the build Iris asks for
    B.remove(i); SHOP["lithium"][0]["files"][0]["url"] = "mem:boom"; before = sorted(mods.iterdir())
    try: B.install(i, ["engine", "logic"]); raise AssertionError
    except OSError: assert sorted(mods.iterdir()) == before and not list(i.game_dir.glob(".boost*"))
    (mods / "OptiFine_HD.jar").write_bytes(b"x")
    try: B.install(i, ["engine"]); raise AssertionError
    except RuntimeError as e: assert "OptiFine" in str(e)
    assert B.supported("vanilla", "1.21") and not B.supported("quilt", "1.21")
    (mods / "OptiFine_HD.jar").unlink(); s = servers.create("S", "fabric", "26.4.1", "0.20.1"); SHOP["lithium"][0]["files"][0]["url"] = "mem:lithium-0"
    r = B.install(s, [p.key for p in B.parts_for("server") if p.on], side="server"); assert {n for n, _ in r.added} == {"Lithium", "Ferritecore"} and (s.dir / "mods/lithium-0.jar").exists() and B.mine(s)
    from igorsbox import sources
    q = Instance.create("Q", "1.21.1", "quilt", "0.24.0"); j = paths.LIBS / "org/quiltmc/quilt-loader/0.24.0/quilt-loader-0.24.0.jar"; j.parent.mkdir(parents=True); j.write_bytes(jar({"quilt.mod.json": {"quilt_loader": {"provides": [{"id": "fabricloader", "version": "0.15.7"}]}}}))
    assert B.loader_version(q) == "0.15.7" and B.loader_version(i) == "0.20.1"; real, sources.get_json = sources.get_json, lambda *a, **k: [{"loader": {"version": v}} for v in ("0.20.0-beta.9", "0.24.0", "0.31.0-beta.9", "0.30.2", "0.30.2-beta.1")]
    assert [v["id"] for v in sources.loader_versions("quilt", "1.21.1")] == ["0.31.0-beta.9", "0.30.2", "0.30.2-beta.1", "0.24.0", "0.20.0-beta.9"] and next(v["id"] for v in sources.loader_versions("quilt", "1.21.1") if v["stable"]) == "0.30.2"; sources.get_json = real
    h = T / "hold"; h.mkdir(); (h / "s.jar").write_bytes(jar({"fabric.mod.json": {"id": "s", "version": "1", "depends": {"base": "*"}, "jars": [{"file": "b.jar"}, {"file": "c.jar"}]}, "b.jar": fab("base", depends={"fabricloader": ">=0.20.0"}), "c.jar": fab("extra", depends={"fabricloader": ">=9"})}))
    assert [p.dep for p in C.problems(C.scan(h, "quilt"), "26.4.1", "quilt", "0.19.5")] == ["fabricloader"] and not C.problems(C.scan(h, "quilt"), "26.4.1", "quilt", "0.20.1") and not C.problems(C.scan(h), "26.4.1", "fabric", "0.19.5")
    # fixing
    (mods / "a.jar").write_bytes(fab("a", depends={"b": "*", "lonely": "*", "ghost": "*"})); (mods / "b.jar.disabled").write_bytes(fab("b")); ps = C.problems(B.scan(i), i.mc, i.loader, i.loader_version)
    assert all(B.plan_of(p) for p in ps); said = " ".join(t for _p, t in B.repair(i, ps)); assert "“B” was turned on" in said and "“Lonely” was installed" in said and "“A” was turned off" in said, said
    assert not C.problems(B.scan(i), i.mc, i.loader) and (mods / "a.jar.disabled").exists()


def video():
    i = Instance.create("Vid", "26.4.1", "fabric", "0.20.1"); f = V.file_of(i)
    assert V.apply(i, "light") is None and V.level_of(i) == "light" and V.pending(i) is None
    raw = 'version:5141\nrenderDistance:16\nrenderClouds:"true"\nentityDistanceScaling:1\nkey_key.jump:key.keyboard.space\nresourcePacks:["a:b"]\nmaxFps:120\nlang:pt_br\n'; f.write_text(raw)
    assert V.pending(i) == 3 and 'renderClouds:"fast"' in f.read_text() and "renderDistance:8" in f.read_text() and 'resourcePacks:["a:b"]' in f.read_text() and "entityDistanceScaling:1\n" in f.read_text()
    f.write_text(f.read_text().replace("maxFps:260", "maxFps:60")); assert V.apply(i, "medium") == 2; f.write_text(f.read_text().replace("renderDistance:12", "renderDistance:20"))
    assert V.undo(i) == 2 and f.read_text() == raw.replace("renderDistance:16", "renderDistance:20"), f.read_text()
    f.write_text("renderClouds:true\nfancyGraphics:true\n"); V.apply(i, "light"); assert f.read_text() == "renderClouds:fast\nfancyGraphics:false\n"


def java():
    d = {"arguments": {"default-user-jvm": [{"value": ["-Xms2G", "-XX:ErgoHeapSizeLimit=4G", "-XX:MaxRAMPercentage=25", "-XX:+UseCompactObjectHeaders", "-XX:+AlwaysPreTouch"]}, {"rules": [{"action": "allow", "os": {"name": "linux"}}, {"action": "allow", "os": {"name": "windows", "versionRange": {"min": "10.0.17134"}}}], "value": ["-XX:+UseZGC"]},
         {"rules": [{"action": "allow", "os": {"name": "windows", "versionRange": {"max": "10.0.17134"}}}], "value": ["-XX:+UseG1GC", "-XX:G1NewSizePercent=20"]}]}}
    assert tune.java_args(d, 25) == ["-XX:+UseCompactObjectHeaders", "-XX:+AlwaysPreTouch", "-XX:+UseZGC"] and "-XX:+UseCompactObjectHeaders" not in tune.java_args(d, 21)
    assert tune.java_args(d, 25, ["-XX:+UseG1GC"]) == ["-XX:+UseCompactObjectHeaders", "-XX:+AlwaysPreTouch"] and "-XX:+UseG1GC" in tune.java_args({}, 8) and not any("G1" in a for a in tune.java_args({}, 17, ["-XX:+UseZGC"]))
    assert tune.good_memory(0, 16000) == 3072 and tune.good_memory(100, 16000) == 6144 and tune.good_memory(300, 8000) == 3584 and tune.good_memory(9, 3000) == 2048
    assert not tune.server_args(1024, 21) and "-XX:G1HeapRegionSize=8M" in tune.server_args(4096, 21) and "-XX:G1HeapRegionSize=16M" in tune.server_args(16384, 21)
    from igorsbox import installer; load, installer.load_version_json = installer.load_version_json, lambda v: {"f": {"id": "f", "inheritsFrom": "g", "libraries": [], "arguments": {"jvm": ["-Da"]}}, "g": {"id": "g", "libraries": [], **{"arguments": {**d["arguments"], "game": ["x"]}}}}[v]
    assert "-XX:+UseZGC" in tune.java_args(installer.merged("f"), 25) and installer.merged("f")["arguments"]["jvm"] == ["-Da"]; installer.load_version_json = load
    s = servers.Server("x", "x", "paper", "26.4.1", max_mem=4096, launch=["-jar", "server.jar"], tuned=True); c = s.command("java"); assert c[3].startswith("-XX") and c[-3:] == ["-jar", "server.jar", "nogui"]; s.tuned = False; assert s.command("java")[3] == "-jar"
    for n, v in (("card0", "0x8086"), ("card1", "0x10de"), ("card1-HDMI-A-1", "")):
        (T / "drm" / n / "device").mkdir(parents=True); (T / "drm" / n / "device/vendor").write_text(v); (T / "drm" / n / "device/boot_vga").write_text("1" if n == "card0" else "0")
    assert tune.cards(str(T / "drm")) == [("intel", True), ("nvidia", False)]
    one = tune.cards; tune.cards = lambda: [("intel", True), ("amd", False)]; assert tune.wrap({"gpu": True, "glthread": True}, "java", {}) == ([], {"DRI_PRIME": "1", "mesa_glthread": "true"}) and tune.wrap({"gpu": True}, "java", {"DRI_PRIME": "0"}) == ([], {}) and tune.wrap({}, "java", {}) == ([], {}); tune.cards = one
    assert len(tune.choices()) == 5  # 3.5.1: FPS above the monitor


def power():
    st = {"v": "balanced"}; tune._power_now, tune._power_set = lambda: st["v"], lambda v: st.update(v=v) or True
    assert tune.power_on() and st["v"] == "performance" and not tune.power_on() and tune.power_back() and st["v"] == "balanced" and not tune.POWER.exists() and not tune.power_back()
    tune.power_on(); st["v"] = "power-saver"; tune.power_back(); assert st["v"] == "power-saver"
    st["v"] = "performance"; assert not tune.power_on() and not tune.POWER.exists(); tune._power_set = lambda v: False; st["v"] = "balanced"; assert not tune.power_on() and not tune.POWER.exists()
    reg = {("k", "AppCaptureEnabled"): [1, 4]}; tune._reg_read = lambda k, n: reg.get((k, n)); tune._reg_write = lambda k, n, v: reg.pop((k, n), None) if v is None else reg.__setitem__((k, n), v); old, rec = paths.IS_WIN, tune.REC
    paths.IS_WIN, tune.REC = True, (("k", "AppCaptureEnabled"), ("k", "Other")); exe = T / "java.exe"; exe.write_text("")
    tune.windows_apply({"gpu": True, "record": True}, str(exe)); assert reg[("k", "AppCaptureEnabled")] == [0, 4] and reg[("k", "Other")] == [0, 4] and reg[(tune.GPU_KEY, str(exe))][0] == "GpuPreference=2;"
    tune.windows_apply({"gpu": True, "record": True}, str(exe)); tune.windows_apply({"gpu": True}, str(exe)); assert reg[("k", "AppCaptureEnabled")] == [1, 4] and ("k", "Other") not in reg and (tune.GPU_KEY, str(exe)) in reg
    reg[(tune.GPU_KEY, str(exe))] = ["GpuPreference=1;", 1]; assert tune.windows_back(["gpu"]) == 0 and reg[(tune.GPU_KEY, str(exe))][0] == "GpuPreference=1;" and not tune.REG.exists(); paths.IS_WIN, tune.REC = old, rec


def paper():
    d = T / "paper"; (d / "config").mkdir(parents=True)
    try: P.turn_on(d); raise AssertionError
    except RuntimeError: pass
    g = "# top\nunsupported-settings:\n  # says\n  allow-piston-duplication: false # yes\n  other: 1\nlist:\n  - a: b\n"; w = "collisions:\n  max-entity-collisions: 8\nentities:\n  activation-range:\n    animals: 32\n  spawning:\n    animals: 5\nhopper:\n  cooldown-when-full: true\n"
    (d / P.NOTE).unlink(missing_ok=True); (d / "config/paper-global.yml").write_text(g); (d / "config/paper-world-defaults.yml").write_text(w)
    assert P.turn_on(d) == 4 and P.is_on(d); a, b = (d / "config/paper-global.yml").read_text(), (d / "config/paper-world-defaults.yml").read_text()
    assert a == g.replace("duplication: false", "duplication: true") and "    animals: 0\n  spawning:\n    animals: 5" in b and "cooldown-when-full: false" in b, b
    (d / "config/paper-world-defaults.yml").write_text(b.replace("animals: 0", "animals: 48")); assert P.turn_off(d) == 3 and (d / "config/paper-global.yml").read_text() == g and "animals: 48" in (d / "config/paper-world-defaults.yml").read_text() and not P.is_on(d)


def official():
    r = T / ".minecraft"; other = T / "other"
    for p in ("saves/Casa", "mods"): (r / p).mkdir(parents=True)
    (r / "saves/Casa/level.dat").write_bytes(b"x" * 10); (r / "mods/a.jar").write_bytes(b"j"); (r / "options.txt").write_text("lang:pt_br\n"); (other / "saves/B").mkdir(parents=True); (other / "saves/B/level.dat").write_bytes(b"y")
    for v, d in (("26.4.1", {}), ("1.20.1", {}), ("fabric-loader-0.20.1-1.20.1", {"inheritsFrom": "1.20.1"}), ("1.20.1-OptiFine", {"inheritsFrom": "1.20.1"}), ("strange", {})): (r / "versions" / v).mkdir(parents=True); (r / "versions" / v / f"{v}.json").write_text(json.dumps(d))
    (r / "launcher_profiles.json").write_text(json.dumps({"profiles": {"1": {"name": "", "lastVersionId": "latest-release", "lastUsed": "2"}, "2": {"name": "Mods", "lastVersionId": "fabric-loader-0.20.1-1.20.1", "gameDir": str(other), "lastUsed": "3"}, "3": {"name": "Opt", "lastVersionId": "1.20.1-OptiFine"}, "4": {"name": "?", "lastVersionId": "strange"}, "5": 3}}))
    f = O.look(r); assert [(x.name, x.mc, x.loader) for x in f] == [("Mods", "1.20.1", "fabric"), ("26.4.1", "26.4.1", "vanilla"), ("Opt", "1.20.1", "vanilla")] and f[1].has == {"saves": 1, "mods": 1}, f
    i = O.bring(f[1], ["saves"]); assert (i.game_dir / "saves/Casa/level.dat").read_bytes() == b"x" * 10 and not (i.game_dir / "mods").exists() and (i.game_dir / "options.txt").exists() and (r / "saves/Casa/level.dat").exists()
    assert O.bring(f[0], ["saves", "mods"]).loader_version == "0.20.1" and O.look(T / "nothing") == []


def nbt_files():
    w = T / "world"; w.mkdir(); C_ = nbt.Compound; root = C_({"Data": C_({"LevelName": nbt.Str("Olá"), "Time": nbt.Long(5), "raining": nbt.Byte(0), "xs": nbt.List([nbt.Int(1)], 3), "arr": nbt.Ints.of([1, -2]), "b": nbt.Bytes(b"\x01\xff"), "f": nbt.Float(1.5)})}); (w / "level.dat").write_bytes(nbt.pack(root))
    f = N.File(w / "level.dat", w); d = f.root["Data"]; assert N.kind(d["raining"]) == "byte" and N.text(d["arr"]) == "1 -2" and N.text(d["b"]) == "1 -1" and not f.changed()
    f.put(d, "raining", N.parse("byte", "true")); f.add(d, "new", N.parse("double", "2,5")); f.add(d["xs"], None, N.parse("int", "7")); f.rename(d, "Time", "Tempo"); f.drop(d, "f")
    for bad in (lambda: N.parse("byte", "200"), lambda: N.parse("int", "x"), lambda: N.parse("float", "a"), lambda: f.add(d, "new", nbt.Int(1)), lambda: f.add(d, "", nbt.Int(1)), lambda: f.add(d["xs"], None, nbt.Str("a")), lambda: f.rename(d, "arr", "new"), lambda: N.parse("ints", "1 b"), lambda: N.parse("text", "a" * 70000)):
        try: bad(); raise AssertionError("accepted")
        except ValueError: pass
    assert f.changed(); f.save(); n, r = nbt.read(w / "level.dat"); r = r["Data"]; assert r["raining"] == 1 and r["new"] == 2.5 and list(r["xs"]) == [1, 7] and "Tempo" in r and "f" not in r and type(r["Tempo"]) is nbt.Long and not f.changed()
    assert worldedit.copies(w)[0].what == "NBT of level.dat"; f.put(d, "raining", nbt.Byte(0)); f.drop(d, "arr"); f.rename(d, "new", "x"); f.undo(); f.undo(); f.undo(); assert not f.changed() and list(d)[-2:] == list(r)[-2:]
    worldedit.undo(w, worldedit.copies(w)[0]); assert nbt.read(w / "level.dat")[1]["Data"]["Time"] == 5
    f.put(d, "raining", nbt.Byte(0))
    try: f.save(); raise AssertionError
    except W.Busy: pass
    o = T / "solta.nbt"; o.write_bytes(nbt.dumps(C_({"a": nbt.Int(1)}))); g = N.File(o); g.put(g.root, "a", nbt.Int(2)); copy = g.save(); assert nbt.read(o)[1]["a"] == 2 and nbt.read(copy)[1]["a"] == 1 and o.read_bytes()[:1] == b"\x0a"
    (w / "playerdata").mkdir(); (w / "playerdata/u.dat").write_bytes(b""); assert [p.name for _t, p in N.files_of(w)] == ["level.dat", "u.dat"]


for n, f in (("versions and ranges", versions), ("mod problems", checks), ("performance pack", pack), ("video settings", video), ("java and servers", java), ("power and Windows registry", power), ("paper like vanilla", paper), ("official launcher", official), ("nbt", nbt_files)):
    step(n, f)
print("FAILED:" if fails else "all ok", *fails); sys.exit(bool(fails))
