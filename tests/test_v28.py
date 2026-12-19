"""2.8.0 logic: mod updates from CurseForge, profiles, the search for the guilty mod, datapack history and map, cleanup, calculators, resource packs."""
import io, itertools, json, os, random, shutil, struct, subprocess, sys, tempfile, time, zipfile, zlib
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from igorsbox import calc, cleanup, core, curseforge, dphistory as H, dpmap, instances, modfiles, modhunt, modprofiles as P, modupdates as U, paths, rp, servers
import cf_fake as F
paths.ensure(); bad = []


def check(ok, what):
    print("ok  " if ok else "FAIL", what)
    if not ok: bad.append(what)


def raises(kind, fn, what):
    try:
        fn(); check(False, what)
    except kind:
        check(True, what)


def jar(path, meta=None, data=b"", **files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        if meta: z.writestr("fabric.mod.json", json.dumps(meta))
        for k, v in files.items(): z.writestr(k, v)
        z.writestr("data", data)


def fab(i, *deps, **k):
    return {"id": i, "name": k.pop("name", i.title()), "version": "1", "depends": {**{d: "*" for d in deps}, "minecraft": "*", "fabricloader": ">=0.1"}, **k}


# ---------- updates
check([U.murmur2(x) for x in (b"", b"a", b"ab", b"abc", b"abcd")] == [1540447798, 626045324, 1692487918, 1621425345, 3376380438], "the sum CurseForge uses (numbers from the published C code; also compared with real files)")
inst = instances.Instance.create("Mods", F.V, "forge", "1"); mods = inst.game_dir / "mods"
for n in ("big", "same", "modrinth", "beta", "closed", "nobody"): jar(mods / f"{n}-1.jar", fab(n), n.encode())
fp = {n: U.fingerprint(mods / f"{n}-1.jar") for n in ("big", "same", "modrinth", "beta", "closed", "nobody")}
old = {n: F.f(100 + i, m, f"{n}-1.jar", [F.V], rel=rel, fileFingerprint=fp[n]) for i, (n, m, rel) in enumerate((("big", 1, 1), ("same", 2, 1), ("modrinth", 4, 1), ("beta", 5, 2), ("closed", 3, 1)))}
F.PRINTS.update({v["fileFingerprint"]: v for v in old.values()})
new = {i: F.f(i, m, n, [F.V], rel=rel, date="2025-01-01T00:00:00Z", url=u, displayName=n[:-4].upper()) for i, m, n, rel, u in
       ((201, 1, "big-2.jar", 1, True), (202, 1, "big-3-beta.jar", 2, True), (203, 1, "big-neo.jar", 1, True), (205, 5, "beta-2.jar", 2, True), (206, 3, "closed-2.jar", 1, False))}
F.BYID.update(new)
ix = lambda fid, rel=1, mod=1, v=F.V: {"gameVersion": v, "fileId": fid, "releaseType": rel, "modLoader": mod}
F.INDEX.update({1: [ix(201), ix(202, 2), ix(203, 1, 6), ix(299, 1, 1, "1.21")], 2: [ix(old["same"]["id"])], 5: [ix(205, 2)], 3: [ix(206)], 4: [ix(201)]})
h_mod = modfiles.sha1_file(mods / "modrinth-1.jar")


class J:
    def __init__(self, d): self.d = d
    def raise_for_status(self): pass
    def json(self): return self.d


def post(url, json=None, headers=None, **k):
    if "modrinth" in url:
        assert not headers, "the key must not go to Modrinth"
        if url.endswith("/update"):
            return J({h_mod: {"version_number": "9", "project_id": "x", "files": [{"primary": True, "filename": "modrinth-2.jar", "url": "https://cdn.modrinth.com/m2", "hashes": {"sha1": "z"}}]}} if h_mod in json["hashes"] else {})
        return J({h_mod: {}})
    return F.post(url, json=json, headers=headers, **k)


core.S.post, core.S.get = post, F.get
files = modfiles.list_files(mods)
F.LOG.clear(); r = U.check(files, F.V, "forge", "")
check(list(r["updates"]) == [mods / "modrinth-1.jar"] and "5" in r["note"] and not F.LOG, "without a key only Modrinth is asked")
r = U.check(files, F.V, "forge", F.KEY); up = {p.name: u for p, u in r["updates"].items()}
check({k: (u.site, u.filename) for k, u in up.items()} == {"modrinth-1.jar": ("modrinth", "modrinth-2.jar"), "big-1.jar": ("curseforge", "big-2.jar"), "beta-1.jar": ("curseforge", "beta-2.jar"), "closed-1.jar": ("curseforge", "closed-2.jar")},
      f"CurseForge: newest for the game and loader, beta only for who has a beta: {[(k, u.filename) for k, u in up.items()]}")
check(r["unknown"] == ["Nobody"] and not r["note"], "says what nobody knows")
check(up["closed-1.jar"].url == "" and up["closed-1.jar"].page.endswith("/m3/files/206"), "a blocked one only has its page")
raises(RuntimeError, lambda: U.apply(files[0], up["closed-1.jar"], F.KEY), "a blocked one is never downloaded")
big = next(f for f in files if f.name == "Big"); U.apply(big, up["big-1.jar"], F.KEY)
check((mods / "big-2.jar").read_bytes() == b"data 201" and not (mods / "big-1.jar").exists() and not list(inst.game_dir.glob(".mod-update*")), "applied: new file in, old one out")
beta = next(f for f in files if f.name == "Beta"); up["beta-1.jar"].sha1 = "0" * 40; core.time.sleep = lambda _s: None
raises(OSError, lambda: U.apply(beta, up["beta-1.jar"], F.KEY), "a damaged download is refused")
check((mods / "beta-1.jar").exists() and not (mods / "beta-2.jar").exists(), "... and the old mod stays")
same = U.Update("curseforge", "x", "beta-1.jar", "https://edge.forgecdn.net/files/205/b.jar", None); U.apply(beta, same, F.KEY)
check((mods / "beta-1.jar").read_bytes() == b"data 205", "an update with the same file name really replaces the file")
r = U.check(modfiles.list_files(mods), F.V, "forge", "wrong"); check(r["note"] and len(r["updates"]) == 1, "a bad CurseForge key does not hide Modrinth's answer")
check(not any(b"latestFiles" in p.read_bytes() or b"curseforge.com" in p.read_bytes() for p in paths.CACHE.rglob("*") if p.is_file()), "nothing CurseForge said is kept on disk")
t = time.time(); U.murmur2(os.urandom(4 << 20)); print(f"      4 MB fingerprint: {time.time() - t:.2f}s")

# ---------- profiles
inst = instances.Instance.create("Prof", F.V, "fabric", "1"); mods = inst.game_dir / "mods"
for n in "abcd": jar(mods / f"{n}.jar", fab(n))
ls = lambda i=inst: {f.filename for f in modfiles.list_files(i.game_dir / "mods")}
check(P.load(inst) == {"profiles": {}, "active": ""}, "no profiles until the person makes one")
fl = modfiles.list_files(mods); P.save(inst, "light", fl, {"a.jar"}); P.save(inst, "all", fl, {"a.jar", "b.jar", "c.jar", "d.jar"})
raises(ValueError, lambda: P.save(inst, "light", fl, set()), "no two profiles with one name"); raises(ValueError, lambda: P.save(inst, "  ", fl, set()), "a name is needed")
check(P.use(inst, "light") == (3, [], []) and ls() == {"a.jar", "b.jar.disabled", "c.jar.disabled", "d.jar.disabled"}, "switch")
(mods / "b.jar.disabled").rename(mods / "b-2.0.jar.disabled"); jar(mods / "new.jar", fab("new")); (mods / "d.jar.disabled").unlink()
check(P.use(inst, "all") == (2, ["New"], ["D"]) and ls() == {"a.jar", "b-2.0.jar", "c.jar", "new.jar"}, "survives an update that renamed the file; new mods stay as they are; missing ones are named")
check(P.changed(inst, modfiles.list_files(mods)), "knows when the folder no longer matches")
P.save(inst, "all 2", modfiles.list_files(mods), {"a.jar"}, old="all"); check(list(P.load(inst)["profiles"]) == ["light", "all 2"] and P.load(inst)["active"] == "all 2", "rename")
P.delete(inst, "all 2"); check(P.load(inst)["active"] == "" and "b-2.0.jar" in ls(), "deleting a profile deletes no mod")
jar(mods / "c.jar.disabled", fab("c")); before = ls(); raises(OSError, lambda: P.switch([(f, not f.enabled) for f in modfiles.list_files(mods)]), "the same mod twice: refused")
check(ls() == before, "... and everything goes back")
(inst.dir / "mod-profiles.json").write_text("{broken"); check(P.load(inst)["profiles"] == {}, "a broken file does not crash")

# ---------- guilty mod
inner = io.BytesIO()
with zipfile.ZipFile(inner, "w") as z: z.writestr("fabric.mod.json", json.dumps(fab("api-base")))
d = Path(tmp) / "ids"
jar(d / "api.jar", fab("api", provides=["old-api"], jars=[{"file": "in/base.jar"}]), **{"in/base.jar": inner.getvalue()}); jar(d / "x.jar", fab("x", "api-base")); jar(d / "y.jar", fab("y", "x", "old-api", "absent"))
jar(d / "f.jar", **{"META-INF/mods.toml": '[[mods]]\nmodId="f"\n[[dependencies.f]]\nmodId="forge"\nmandatory=true\n[[dependencies.f]]\nmodId="x"\nmandatory=true\n[[dependencies.f]]\nmodId="y"\nmandatory=false\n'})
jar(d / "n.jar", **{"META-INF/neoforge.mods.toml": '[[mods]]\nmodId="n"\n[[dependencies.n]]\nmodId="f"\ntype="required"\n[[dependencies.n]]\nmodId="y"\ntype="optional"\n'}); (d / "broken.jar").write_bytes(b"no")
req = modhunt.requirements(modfiles.list_files(d))
check(req == {"api.jar": set(), "x.jar": {"api.jar"}, "y.jar": {"x.jar", "api.jar"}, "f.jar": {"x.jar"}, "n.jar": {"f.jar"}, "broken.jar": set()}, f"requirements, also from jars inside jars: {req}")


def hunt(n, deps, guilty, seed):
    """guilty: list of sets; the problem shows when one whole set is on. Returns (Hunt, tests)."""
    st = {"names": {f"m{i}": f"M{i}" for i in range(n)}, "req": {f"m{i}": [f"m{j}" for j in deps.get(i, ())] for i in range(n)}, "answers": []}
    h = modhunt.Hunt(inst, st); h.keep = lambda: None
    while not h.result:
        assert modhunt.closure(h.testing, {k: set(v) for k, v in st["req"].items()}) == h.testing, "a test never misses a requirement"
        h.answer(any({f"m{g}" for g in gs} <= h.testing for gs in guilty)); assert h.tries < 60
    return h


random.seed(3); ok, most = True, 0
for t in range(400):
    n = random.randint(1, 60); deps = {i: random.sample(range(i), min(i, random.choice((0, 0, 1, 2)))) for i in range(n)}
    g = set(random.sample(range(n), min(n, random.choice((1, 1, 1, 2, 3)))))
    h = hunt(n, deps, [g], t); want = {f"m{i}" for i in g}; rq = {f"m{i}": {f"m{j}" for j in d_} for i, d_ in deps.items()}
    if h.result != "found" or not want <= modhunt.closure(h.guilty, rq) or any(want <= modhunt.closure(set(h.guilty) - {x}, rq) for x in h.guilty): ok = False; print(n, g, h.guilty, h.result); break
    if len(g) == 1: most = max(most, h.tries); ok &= h.guilty == [f"m{min(g)}"] or len(h.guilty) == 1
check(ok, f"400 made-up cases: always finds one mod, or the two or three that fight (one mod among 60: at most {most} tests)")
h = hunt(40, {}, [set()], 0); check(h.result == "not_a_mod" and h.tries <= 8, "says when it is not a mod")
h = modhunt.Hunt(inst, {"names": {"a": "A", "b": "B"}, "req": {}, "answers": []}); h.keep = lambda: None; h.answer(False); h.answer(False)
check(not h.result and (h.back(), h.testing)[1] != set() and len(h.state["answers"]) == 1, "the last answer can be taken back")
cyc = {"a": {"b"}, "b": {"a"}}; check(set(modhunt.order(["a", "b", "c"], cyc)) == {"a", "b", "c"} and modhunt.closure(["a"], cyc) == {"a", "b"}, "mods that require each other")
inst = instances.Instance.create("Hunt", F.V, "fabric", "1"); mods = inst.game_dir / "mods"
jar(mods / "api.jar", fab("api")); jar(mods / "bad.jar", fab("bad", "api")); jar(mods / "addon.jar", fab("addon", "bad")); jar(mods / "ok.jar", fab("ok")); jar(mods / "off.jar.disabled", fab("off")); start = ls(inst)
h = modhunt.Hunt.start(inst)
while not h.result:
    h.prepare(); on = {x for x in ls(inst) if x.endswith(".jar")}
    if h.tries == 1: h = modhunt.Hunt.resume(inst)  # Igor's Box was closed halfway
    h.answer("bad.jar" in on)
check(h.guilty == ["bad.jar"] and h.needed_by("bad.jar") == ["Addon"], "finds it in a real folder")
h.finish(["bad.jar"]); check(ls(inst) == {"api.jar", "ok.jar", "bad.jar.disabled", "addon.jar.disabled", "off.jar.disabled"} and modhunt.Hunt.resume(inst) is None, "ends with the guilty one (and what needs it) off")
for f in modfiles.list_files(mods): modfiles.set_enabled(f, f.name != "Off")
h = modhunt.Hunt.start(inst); h.prepare(); modhunt.Hunt.resume(inst).finish(); check(ls(inst) == start, "giving up puts every mod back")

# ---------- datapack history
root = Path(tmp) / "my pack"; fn = root / "data/a/function"; fn.mkdir(parents=True); (root / "pack.mcmeta").write_text("{}"); (fn / "x.mcfunction").write_text("say 1\nsay 2\n"); (root / ".git").mkdir(); (root / ".git/z").write_text("z")
v1 = H.save(root, note="first"); check(v1 and H.save(root) is None and len(H.versions(root)) == 1 and set(v1.files) == {"pack.mcmeta", "data/a/function/x.mcfunction"}, "a version only when something changed; .git stays out")
(fn / "x.mcfunction").write_text("say 1\nsay 3\n"); (fn / "y.mcfunction").write_bytes(b"say y\r\n"); (root / "pack.mcmeta").unlink()
check(H.auto(root, 5) is None, "automatic: not before its time"); v2 = H.auto(root)
check(H.compare(v1.files, v2.files) == [("changed", "data/a/function/x.mcfunction"), ("added", "data/a/function/y.mcfunction"), ("removed", "pack.mcmeta")], "what changed")
dl = H.diff(H.content(root, v1.files, "data/a/function/x.mcfunction"), H.content(root, None, "data/a/function/x.mcfunction"), "x.mcfunction")
check(("-", "say 2") in dl and ("+", "say 3") in dl and (" ", "say 1") in dl and H.diff(b"\0a", b"b", "x.nbt") is None, "lines that changed")
(fn / "x.mcfunction").write_text("unsaved idea\n"); kept = H.restore(root, v1)
check((fn / "x.mcfunction").read_text() == "say 1\nsay 2\n" and (root / "pack.mcmeta").exists() and not (fn / "y.mcfunction").exists() and (root / ".git/z").exists(), "going back")
check(H.content(root, kept.files, "data/a/function/x.mcfunction") == b"unsaved idea\n", "what was there becomes a version first")
H.restore(root, v2, ["data/a/function/y.mcfunction"]); check((fn / "y.mcfunction").read_bytes() == b"say y\r\n" and (fn / "x.mcfunction").read_text() == "say 1\nsay 2\n", "only one file back, byte by byte")
n = len(list((H.folder(root) / "objects").glob("*/*"))); H.delete(root, [kept.id]); check(len(list((H.folder(root) / "objects").glob("*/*"))) == n - 1 and H.content(root, v1.files, "pack.mcmeta") == b"{}", "deleting a version only drops what no other uses")
evil = H.Version("e", 0, "manual", "", {"../../out.txt": v1.files["pack.mcmeta"]}); raises(ValueError, lambda: H.restore(root, evil), "a version cannot write outside the datapack"); check(not (Path(tmp).parent / "out.txt").exists(), "... and nothing was written")
H.KEEP_AUTO = 3
for i in range(6): (fn / "x.mcfunction").write_text(str(i)); H.auto(root)
check(sum(v.kind == "auto" for v in H.versions(root)) == 3 and any(v.id == v1.id for v in H.versions(root)), "old automatic versions go, the ones made by hand stay")

# ---------- datapack map
root = Path(tmp) / "map"; D = root / "data"


def put(rel, text):
    p = D / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text if isinstance(text, str) else json.dumps(text))


put("minecraft/tags/function/load.json", {"values": ["p:init", {"id": "other:thing", "required": False}]}); put("minecraft/tags/function/tick.json", {"values": ["#p:loop"]})
put("p/tags/function/loop.json", {"values": ["p:tick", "p:gone2"]}); put("p/function/init.mcfunction", "# function p:commented\nscoreboard objectives add a dummy\nexecute as @a \\\n  run function p:sub/a\nfunction p:gone\nfunction lib:x")
put("p/function/sub/a.mcfunction", "schedule function p:later 5s\nfunction p:sub/a\n$function p:macro/$(n)"); put("p/function/later.mcfunction", 'tellraw @a {"text":"x","click_event":{"action":"run_command","command":"/function p:clicked"}}')
for f in ("tick", "clicked", "macro/one", "macro/two", "commented", "reward", "effect", "alone"): put(f"p/function/{f}.mcfunction", "function p:alone2" if f == "alone" else "say hi")
put("p/function/alone2.mcfunction", ""); put("p/advancement/a.json", {"rewards": {"function": "p:reward"}}); put("p/enchantment/e.json", {"effects": {"minecraft:tick": [{"effect": {"type": "minecraft:run_function", "function": "p:effect"}}]}})
put("p/loot_table/l.json", {"functions": [{"function": "minecraft:set_count"}]}); put("p/recipe/broken.json", "{ p:tick")
m = dpmap.build(root)
check(m.unused == ["p:alone", "p:alone2", "p:commented"], f"unused: {m.unused}")
check(sorted(c.target for c in m.missing) == ["p:gone", "p:gone2"] and next(c for c in m.missing if c.target == "p:gone").line == 5, "missing, with the line; other datapacks are not judged")
check([s for s, _c in m.starts] == ["#minecraft:load", "#minecraft:tick", "data/p/advancement/a.json", "data/p/enchantment/e.json"], f"what starts things: {[s for s, _c in m.starts]}")
check([c.target for c in m.used_by["p:sub/a"]] == ["p:init"] and m.used_by["p:sub/a"][0].line == 3 and dpmap.build(Path(tmp) / "nothing").functions == {}, "who calls a function; an empty folder is fine")

# ---------- cleanup
shutil.rmtree(paths.INSTANCES); paths.INSTANCES.mkdir()


def ver(vid, libs=(), idx=None, sounds=(), **k):
    d = paths.VERSIONS / vid; d.mkdir(parents=True); (d / f"{vid}.jar").write_bytes(b"j" * 100)
    (d / f"{vid}.json").write_text(json.dumps({"id": vid, "libraries": [{"name": n, "downloads": {"artifact": {"url": u, "path": n.replace(":", "/")}}} for n, u in libs], **({"assetIndex": {"id": idx}} if idx else {}), **k}))
    for n, _u in libs: p = paths.LIBS / n.replace(":", "/"); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"l" * 10)
    if idx:
        (paths.ASSETS / "indexes").mkdir(parents=True, exist_ok=True); (paths.ASSETS / f"indexes/{idx}.json").write_text(json.dumps({"objects": {s: {"hash": s, "size": 1} for s in sounds}}))
        for s in sounds: p = paths.ASSETS / "objects" / s[:2] / s; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"s" * 7)


ver("1.1", [("a:shared", "u"), ("a:mine", "u")], "i1", ["aa1", "bb1"], javaVersion={"majorVersion": 17}); ver("1.1-forge", [("f:made", "")], inheritsFrom="1.1"); ver("1.2", [("a:shared", "u"), ("a:old", "u"), ("a:local", "")], "i2", ["aa1", "cc1"])
i = instances.Instance.create("Keep", "1.1", "forge", "9"); i.version_id = "1.1-forge"; i.save()
for p in ("logs/latest.log", "logs/2020.log.gz", "crash-reports/crash-1.txt", "saves/w/level.dat", "mods/m.jar"): q = i.game_dir / p; q.parent.mkdir(parents=True, exist_ok=True); q.write_bytes(b"x" * 50)
(i.dir / "version-backups/1.0-20240101-000000").mkdir(parents=True); (i.dir / "version-backups/1.0-20240101-000000/info.json").write_text("{}")
for j in ("jre-17", "jre-8"): (paths.JAVA / j).mkdir(parents=True); (paths.JAVA / j / "x").write_text("x")
st = core.Settings(); own = Path(tmp) / "mine"; (own / "keep/w").mkdir(parents=True); (own / "keep/w/20240101-000000.zip").write_bytes(b"z"); (own / "keep/w/holiday.zip").write_bytes(b"z"); st["world_backup_dir"] = str(own)
(paths.CACHE / "installers").mkdir(exist_ok=True); (paths.CACHE / "installers/f.jar").write_bytes(b"x"); os.symlink(own, paths.CACHE / "installers/link")
it = {x.key: x for x in cleanup.scan(st)}
check({"version:1.2", "shared", "java:8", "cache:installers", f"logs:i:{i.id}"} <= set(it) and not {"version:1.1", "version:1.1-forge", "java:17"} & set(it), f"offers only what nothing uses: {sorted(it)}")
check({Path(p).name for p in it["shared"].paths} == {"old", "i2.json", "cc1"}, "shared files: nothing an instance needs, nothing that cannot be downloaded again")
check(sum(x.group == "backups" for x in it.values()) == 2 and not any("holiday" in k for k in it), "backups: each one, never files that are not ours")
check(all(not x.again for x in it.values() if x.group in ("logs", "backups")), "says what cannot come back")
freed, pr = cleanup.clean(st, []); check(freed == 0 and len(cleanup.scan(st)) == len(it), "nothing chosen, nothing removed")
freed, pr = cleanup.clean(st, ["version:1.2", "shared", "java:8", "cache:installers", "version:1.1", f"logs:i:{i.id}", "../x"])
check(not pr and freed > 0 and (paths.VERSIONS / "1.1").exists() and not (paths.VERSIONS / "1.2").exists() and (paths.LIBS / "a/shared").exists() and not (paths.LIBS / "a/old").exists() and (paths.JAVA / "jre-17").exists(), "removes only the chosen ones")
check(all((i.game_dir / p).exists() for p in ("logs/latest.log", "saves/w/level.dat", "mods/m.jar")) and not (i.game_dir / "logs/2020.log.gz").exists() and (own / "keep/w/holiday.zip").exists(), "worlds, mods, the last log and linked folders stay")
(paths.VERSIONS / "1.1/1.1.json").write_text("{bad"); check("shared" not in {x.key for x in cleanup.scan(st)}, "when a version cannot be read, shared files are left alone")

# ---------- calculators
def brute(vals, prior):
    best = [1e9]

    def go(st, cost):
        if cost >= best[0]: return
        if len(st) == 1: best[0] = cost; return
        for a, b in itertools.permutations(range(len(st)), 2):
            if b == 0: continue
            (va, wa), (vb, wb) = st[a], st[b]; s = vb + 2 ** wa + 2 ** wb - 2
            if s < 40:
                rest = [x for k, x in enumerate(st) if k not in (a, b)]; nw = (va + vb, max(wa, wb) + 1)
                go([nw] + rest if a == 0 else rest + [nw], cost + s)
    go([(0, prior)] + [(v, 0) for v in vals], 0); return best[0]


random.seed(1); ok = True
for _ in range(40):
    bs = [(e, random.randint(1, calc.ENCH[e][0])) for e in random.sample(list(calc.ENCH), random.randint(1, 5))]; pr = random.randint(0, 2); r = calc.anvil(bs, pr)
    ok &= brute([calc.book_value(*x) for x in bs], pr) == (r["total"] if r["ok"] else 1e9) and r["total"] == sum(s[2] for s in r["steps"])
check(ok, "anvil: never worse than trying every order"); check(not calc.anvil([("mending", 1)], 6)["ok"], "an item used too often: too expensive")
check(all(e in calc.ENCH for v in calc.ITEMS.values() for e in v.split()) and all(a in calc.ENCH[b][2].split() for a in calc.ENCH for b in calc.ENCH[a][2].split()), "enchantment table agrees with itself")
check([calc.xp_at(x) for x in (0, 1, 16, 17, 30, 31, 32, 50)] == [0, 7, 352, 394, 1395, 1507, 1628, 5345] and all(calc.level_at(calc.xp_at(x)) == (x, 0) for x in range(200)) and calc.level_at(351)[0] == 15, "experience")
check(calc.to_nether(-1, 800) == (-1, 100) and calc.to_overworld(-1, 100) == (-8, 800), "Nether")
rows = calc.ellipse(9, 9); check(rows == rows[::-1] == [r[::-1] for r in rows] and calc.runs(rows[0]) == [(2, 5)] and [len(calc.runs(x)) for x in calc.ellipse(9, 9, True)] == [1] * 9, "circle")
sp = [calc.sphere(9, y) for y in range(9)]; check(sp == sp[::-1] and sum(map(sum, sp[0])) == sum(map(sum, calc.sphere(9, 0, True))), "sphere")
s = calc.stacks(1730); check((s["stacks"], s["rest"], s["slots"], s["chest"], s["double"]) == (27, 2, 28, 2, 1) and calc.stacks(0)["chest"] == 0 and calc.stacks(17, 16)["rest"] == 1, "stacks")


# ---------- resource packs
def png(w=16, h=16):
    ch = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    return rp.PNG + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + ch(b"IDAT", zlib.compress((b"\0" + b"\xff\0\0\xff" * w) * h)) + ch(b"IEND", b"")


W = Path(tmp) / "packs"; W.mkdir(); a = rp.create(W, "My Pack", "hi", 15); b = rp.create(W, "New", "hi", 104)
check(rp.read_format(a) == 15 and json.loads((b / "pack.mcmeta").read_text())["pack"] == {"min_format": 104, "max_format": 104, "description": "hi"} and rp.read_format(b) == 104, "pack.mcmeta for old and new versions")
(a / "pack.mcmeta").write_text('{"pack":{"pack_format":15,"supported_formats":[15,18],"description":"x"},"language":{"x":{}}}'); rp.set_meta(a, 70, "y"); check(json.loads((a / "pack.mcmeta").read_text()) == {"pack": {"min_format": 70, "max_format": 70, "description": "y"}, "language": {"x": {}}}, "changing the version keeps the rest"); rp.set_meta(a, 15, "y")
for n in ("../x", "a/b", "", ".x"): raises(ValueError, lambda: rp.create(W, n, "", 15), f"folder name {n!r} refused")
raises(ValueError, lambda: rp.where(a, "minecraft/../../../x.png"), "nothing outside the pack"); check(rp.own_namespace(a) == "my_pack", "own namespace")
t = "minecraft/textures/block/stone.png"; rp.write(rp.where(a, t), png()); rp.write(rp.where(a, t + ".mcmeta"), b"{}"); rp.reset(a, t); check(not (a / "assets/minecraft/textures").exists() and (a / "assets/minecraft").exists(), "back to the original also cleans empty folders")
rp.set_text(a, "pt_br", "block.minecraft.stone", "Pedrão"); rp.set_text(a, "pt_br", "x", "y"); rp.set_text(a, "pt_br", "x", None); f = rp.where(a, "minecraft/lang/pt_br.json"); check(json.loads(f.read_text()) == {"block.minecraft.stone": "Pedrão"}, "texts: only what was changed is kept")
rp.set_text(a, "pt_br", "block.minecraft.stone", None); check(not f.exists(), "... and the file goes when it is empty"); rp.write(f, b"{broken"); raises(ValueError, lambda: rp.set_text(a, "pt_br", "a", "b"), "a broken file is not overwritten"); check(f.read_bytes() == b"{broken", "... it stays as it was"); f.unlink()
van = {"parent": "minecraft:item/handheld", "textures": {"layer0": "minecraft:item/diamond_sword"}}
c1 = rp.add_item(a, "me", "ruby", "diamond_sword", png(), "tool", 15, van, number=5); c2 = rp.add_item(a, "me", "opal", "diamond_sword", png(), "tool", 15, van, number=2)
ov = json.loads((a / "assets/minecraft/models/item/diamond_sword.json").read_text()); check(c1 == "/give @s diamond_sword{CustomModelData:5}" and [o["predicate"]["custom_model_data"] for o in ov["overrides"]] == [2, 5] and ov["textures"] == van["textures"] and rp.next_number(a, "diamond_sword") == 6, "item model before 1.20.5")
raises(FileExistsError, lambda: rp.add_item(a, "me", "x", "diamond_sword", png(), "flat", 15, van, number=5), "a number is not used twice"); check(not (a / "assets/me/textures/item/x.png").exists(), "... and leaves nothing behind")
check(rp.add_item(b, "me", "ruby", "stick", png(), "flat", 104) == '/give @s stick[item_model="me:ruby"]' and json.loads((b / "assets/me/items/ruby.json").read_text())["model"]["model"] == "me:item/ruby", "item model from 1.21.4")
check(rp.add_item(b, "me", "tri", "stick", png(), "flat", 104, model={"elements": [], "textures": {"0": "a", "particle": "a"}}) and json.loads((b / "assets/me/models/item/tri.json").read_text())["textures"] == {"0": "me:item/tri", "particle": "me:item/tri"}, "a 3D model gets its texture")
ogg = b"OggS" + b"\0" * 24 + b"\x01vorbis" + b"\0" * 30; check(rp.add_sound(b, "me", "boss.roar", ogg) == "/playsound me:boss.roar master @s" and (b / "assets/me/sounds/boss/roar.ogg").exists() and rp.ogg_kind(b"OggS....OpusHead") == "opus", "new sound")
check(rp.check(b) == [] and rp.check(a) == [], f"a good pack has no problems: {rp.check(a) + rp.check(b)}")
rp.write(b / "assets/me/textures/item/ruby.png", b"GIF89a"); rp.write(b / "assets/minecraft/textures/block/stone.png", png(16, 32)); rp.write(b / "assets/me/models/item/z.json", b'{"parent":"me:no","textures":{"a":"me:item/none"}}'); rp.write(b / "assets/me/Bad.json", b"{"); (b / "assets/me/sounds/boss/roar.ogg").write_bytes(b"ID3")
pr = rp.check(b); check(len(pr) == 7 and sum(p[0] == "warn" for p in pr) == 1, f"problems: {pr}")
rp.export(a, W / "a.zip"); o = rp.unpack(W / "a.zip", W); check(o.name == "a" and rp.files(o) == rp.files(a) and rp.unpack(W / "a.zip", W).name == "a (2)", "export and open a .zip")
with zipfile.ZipFile(W / "evil.zip", "w") as z: z.writestr("pack.mcmeta", "{}"); z.writestr("../../evil.txt", "x")
raises(ValueError, lambda: rp.unpack(W / "evil.zip", W), "a .zip cannot write outside its folder"); check(not (Path(tmp) / "evil.txt").exists() and not list(W.glob(".opening*")), "... and leaves nothing behind")
with zipfile.ZipFile(W / "in.zip", "w") as z: z.writestr("Folder/pack.mcmeta", "{}"); z.writestr("Folder/assets/a.txt", "x")
check(rp.files(rp.unpack(W / "in.zip", W)) == ["assets/a.txt", "pack.mcmeta"], "a .zip with the pack inside a folder")
g = Path(tmp) / "game"; rp.install(a, g); (a / "assets/extra.txt").write_text("x"); rp.install(a, g); check(sorted(p.name for p in (g / "resourcepacks").iterdir()) == ["My Pack"] and (g / "resourcepacks/My Pack/assets/extra.txt").exists(), "install and install again")
check(rp.format_for("1.20.1") == 15 and rp.format_for("1.21.11") == 75 and rp.format_for("99.1", {"99.1": 300}) == 300 and rp.mc_for(34, [("1.21.1", 34), ("1.21", 34), ("1.20.6", 32)]) == "1.21.1", "formats")
if shutil.which("ffmpeg"):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=0.2", str(W / "t.wav")], check=True); check(rp.ogg_kind(rp.to_ogg(W / "t.wav")) == "vorbis", "sounds are converted")
    (W / "no.mp3").write_bytes(b"nothing"); raises(ValueError, lambda: rp.to_ogg(W / "no.mp3"), "a broken sound: clear message")
print("FAILED" if bad else "ALL OK", bad); shutil.rmtree(tmp, ignore_errors=True); sys.exit(bool(bad))
