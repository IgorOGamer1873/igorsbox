"""Logic added in 2.5.0 (no network, no Qt): updates, crash rules, world backups, diary, gallery, server packs and version changes."""
import hashlib, json, os, sys, tempfile, time, zipfile
from datetime import date
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import cmdtree, core, crashes, diary, modpacks, paths, servers, serverversion as sv, updates, worldbackups as wb, worldfiles
paths.ensure()
bad = 0


def check(ok, what):
    global bad
    print(("ok   " if ok else "FAIL ") + what)
    bad += not ok


# --- updates
check(updates.vkey("v2.10.0") > updates.vkey("2.9.9"), "2.10 is newer than 2.9.9")
rel = {"tag_name": "v9.0.0", "html_url": "u", "body": "n", "assets": [{"name": updates.asset_name(), "browser_download_url": "https://x/a", "size": 3, "digest": "sha256:" + "0" * 64}]}
info = updates.parse(rel)
check(updates.is_newer(info) and not updates.is_newer({"version": updates.__version__}), "only newer versions are offered")
real = updates.download


def fake(url, dst, sha1=None, size=None, prog=None):
    Path(dst).parent.mkdir(parents=True, exist_ok=True); Path(dst).write_bytes(b"abc")


updates.download = fake
try:
    updates.fetch(info); check(False, "wrong checksum refused")
except RuntimeError:
    check(not list((paths.CACHE / "updates").rglob("*.gz")), "wrong checksum refused and the file deleted")
info["sha256"] = hashlib.sha256(b"abc").hexdigest()
check(updates.fetch(info).read_bytes() == b"abc", "right checksum accepted")
info["sha256"] = ""
try:
    updates.fetch(info); check(False, "no checksum refused")
except RuntimeError:
    check(True, "no checksum refused")
updates.download = real
check(updates.method("/usr/lib/igorsbox/igorsbox/updates.py") == "pacman" and updates.method("/home/x/src/igorsbox/updates.py") == "source", "how this copy updates")

# --- crashes
T = {
    "fabric api": ("- Mod 'Sodium' (sodium) 0.6.0 requires version 0.100 or later of mod 'Fabric API' (fabric-api), which is missing!", "Fabric API"),
    "fabric any": ("\t - Mod 'Lithium' (lithium) 1.0 requires any version of fabric-api, which is missing!", "fabric-api"),
    "wrong version": ("Mod 'X' (x) 1.0 requires version 1.21.4 of 'Minecraft' (minecraft), but only the wrong version is present: 1.21.1!", "wrong version"),
    "forge missing": ("\tMod ID: 'geckolib', Requested by: 'mobs', Expected range: '[4.0,)', Actual version: '[MISSING]'", "geckolib"),
    "java": ("java.lang.UnsupportedClassVersionError: a/B has been compiled by a more recent version of the Java Runtime (class file version 65.0), this version of the Java Runtime only recognizes class file versions up to 61.0", "Java 21 and ran on Java 17"),
    "memory": ("java.lang.OutOfMemoryError: Java heap space", "out of memory"),
    "heap": ("Error occurred during initialization of VM\nCould not reserve enough space for 33554432KB object heap", "free memory"),
    "option": ("Unrecognized VM option 'UseFoo'\nError: Could not create the Java Virtual Machine.", "launch options"),
    "mixin": ("org.spongepowered.asm.mixin.transformer.throwables.MixinTransformerError: x\nMixin [coolmod.mixins.json:A from mod coolmod] FAILED", "mixin"),
    "gl": ("GLFW error 65542: WGL: The driver does not appear to support OpenGL", "video card"),
    "lock": ("net.minecraft.util.DirectoryLock$LockException: /x/session.lock: already locked (possibly by other Minecraft instance?)", "already open"),
    "disk": ("java.io.IOException: No space left on device", "disk is full"),
    "zip": ("java.util.zip.ZipException: zip END header not found", "damaged"),
}
for k, (log, want) in T.items():
    got = crashes.explain(log)
    check(bool(got) and want in got[0].title, f"crash: {k} -> {[g.title for g in got]}")
check(crashes.explain("[12:00:00] [main/INFO]: Stopping!\n", 1) == [], "crash: nothing invented for an unknown log")
check("closed" in crashes.explain("", 137)[0].title, "crash: killed by the system")
check("coolmod" in crashes.explain(T["mixin"][0])[0].advice, "crash: names the mod of a mixin error")

# --- command tree: 26.4 format and "run"
new = {"type": "root", "children": {"say": {"type": "literal", "children": {"m": {"type": "argument", "argument": {"type": "minecraft:message"}, "executable": True}}},
       "execute": {"type": "literal", "children": {"run": {"type": "literal"}, "as": {"type": "literal", "children": {"t": {"type": "argument", "argument":
       {"type": "minecraft:entity", "players_only": False, "single_result": False}, "redirect": ["execute"]}}}}}}}


class Eng:
    tree = cmdtree.Tree(new)
    class registry: ids = staticmethod(lambda n: []); idset = staticmethod(lambda n: set()); loaded = False
    class project: root = None; ids = {}; objectives = set()


check(cmdtree.lint_line(Eng, "execute as @a run say Hello from here", 0) == [], "checker: any command is fine after run")
check(len(cmdtree.lint_line(Eng, "execute as @a run sya x", 0)) == 1, "checker: a wrong command after run is still an error")

# --- world backups
class Inst:
    id, name = "inst1", "Inst"
    game_dir = Path(tmp) / "inst1"


w = Inst.game_dir / "saves" / "Mundo"
(w / "region").mkdir(parents=True); (w / "level.dat").write_bytes(b"one"); (w / "region" / "r.mca").write_bytes(b"x" * 50); (w / "session.lock").write_bytes(b"l")
st = core.Settings()
check(st["world_backup"] is False, "automatic backup is off by default")
st["world_backup_keep"] = 2
made, _ = wb.backup_instance(st, Inst)
check(len(made) == 1 and sorted(zipfile.ZipFile(made[0]).namelist()) == ["Mundo/level.dat", "Mundo/region/r.mca"], "backup has the world without session.lock")
check(wb.backup_instance(st, Inst)[0] == [], "unchanged world is not copied again")
for n in range(3):
    (w / "level.dat").write_bytes(f"v{n}".encode()); os.utime(w / "level.dat", (time.time() + 10 + n * 10,) * 2)
    wb.backup_instance(st, Inst)
check(len(wb.list_backups(st, "inst1", "Mundo")) == 2, "only the newest N are kept")
(w / "level.dat").write_bytes(b"now")
cur, aside = wb.restore(wb.list_backups(st, "inst1", "Mundo")[0], Inst.game_dir, "Mundo")
check((cur / "level.dat").read_bytes() == b"v2" and cur == w, "restore brings the backup back under the same name")
check((aside / "level.dat").read_bytes() == b"now", "the replaced world is kept aside")
st["world_backup_max_mb"] = 1
(w / "big").write_bytes(b"0" * 1200000); os.utime(w / "big", (time.time() + 99,) * 2)
check(wb.backup_instance(st, Inst) == ([], ["Mundo"]), "worlds above the limit are skipped and reported")
check(not list(wb.root(st).rglob("*.part")), "no half-written backup left")

# --- diary
U = "11111111-2222-3333-4444-555555555555"
stats = lambda t, d: {"stats": {"minecraft:custom": {"minecraft:play_time": t, "minecraft:deaths": d, "minecraft:walk_one_cm": 5000}, "minecraft:mined": {"minecraft:stone": 7, "minecraft:dirt": 2}}}  # noqa: E731
(w / "players/stats").mkdir(parents=True); (w / "players/advancements").mkdir()
before = diary.snapshot(Inst.game_dir)
t0 = time.time()
(w / "players/stats" / f"{U}.json").write_text(json.dumps(stats(24000, 2)))
(w / "players/advancements" / f"{U}.json").write_text(json.dumps({"minecraft:story/root": {"done": True, "criteria": {"a": "2026-01-01"}}, "minecraft:recipes/x": {"done": True}, "minecraft:y": {"done": False}}))
(Path(tmp) / "usercache.json").write_text(json.dumps([{"uuid": U, "name": "Steve"}]))
p = diary.world_diary(w, tmp)[0]
check((p["name"], p["deaths"], p["mined"], p["distance_m"], len(p["advancements"])) == ("Steve", 2, 9, 50.0, 1), "diary reads the 26.x folders")
old = Path(tmp) / "old"; (old / "stats").mkdir(parents=True); (old / "stats" / f"{U}.json").write_text(json.dumps(stats(20, 1)))
check(diary.world_diary(old)[0]["deaths"] == 1, "diary reads the older folders")
os.utime(w / "level.dat", (t0 + 500,) * 2)
e = diary.record("inst1", before, Inst.game_dir, t0 - 60, t0 + 60)
check(e["worlds"]["Mundo"]["deaths"] == 2 and len(diary.sessions("inst1", "Mundo")) == 1, "a session stores what changed")
check(diary.record("inst1", diary.snapshot(Inst.game_dir), Inst.game_dir, t0, t0) is None, "no world played = no session")

# --- gallery
sh = Inst.game_dir / "screenshots"; sh.mkdir()
(sh / "2020-05-06_07.08.09.png").write_bytes(b"p")
(sh / (time.strftime("%Y-%m-%d_%H.%M.%S", time.localtime(t0)) + ".png")).write_bytes(b"p")
g = diary.gallery([Inst])
check([x["worlds"] for x in g] == [["Mundo"], []], "gallery knows the world only from recorded sessions")
check(len(diary.filter_gallery(g, "mundo")) == 1 and len(diary.filter_gallery(g, "", None, date(2020, 5, 6), date(2020, 5, 6))) == 1, "gallery filters by world and date")

# --- server packs
srv = servers.create("Meu Servidor", "fabric", "1.21.1", "0.16.5", 25570, 2048)
m = srv.dir / "mods"; m.mkdir(exist_ok=True)
for n in ("a.jar", "only-server.jar", "mine.jar"):
    (m / n).write_bytes(n.encode())
(srv.dir / "config").mkdir(); (srv.dir / "config" / "secret.toml").write_text("password=1")
F = lambda n: {"url": "https://cdn/" + n, "hashes": {"sha1": hashlib.sha1(n.encode()).hexdigest(), "sha512": "x"}}  # noqa: E731
look = lambda todo: {m / "a.jar": (F("a.jar"), {"client_side": "optional", "server_side": "required"}), m / "only-server.jar": (F("only-server.jar"), {"client_side": "unsupported"})}  # noqa: E731
out = Path(tmp) / "p.mrpack"
l, b, x = modpacks.export_server_mrpack(srv, out, "10.0.0.1:25570", lookup=look)
z = zipfile.ZipFile(out)
check([len(l), len(b), len(x)] == [1, 1, 1] and sorted(z.namelist()) == ["client-overrides/servers.dat", "igorsbox.json", "modrinth.index.json", "overrides/mods/mine.jar"], "server pack: only what friends need, no config")
(Path(tmp) / "servers.dat").write_bytes(z.read("client-overrides/servers.dat"))
check(b"10.0.0.1:25570" in z.read("client-overrides/servers.dat"), "server pack: server already in the list")
modpacks.export_server_mrpack(srv, out, include_config=True, lookup=look)
check("overrides/config/secret.toml" in zipfile.ZipFile(out).namelist(), "server pack: config only when asked")


def pack(files, extra):
    f = Path(tmp) / "in.mrpack"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({"name": "Pack", "files": files, "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.5"}}))
        for k, v in extra.items():
            z.writestr(k, v)
    return f


rd = modpacks.download
modpacks.download = fake
srv2 = modpacks.import_server_mrpack(pack([{"path": "mods/s.jar", "downloads": ["https://x/s"], "env": {"server": "required"}}, {"path": "mods/c.jar", "downloads": ["https://x/c"], "env": {"server": "unsupported"}}],
       {"overrides/config/a.txt": "1", "server-overrides/server.properties": "motd=Oi\n", "client-overrides/options.txt": "x", "overrides/eula.txt": "eula=true", "overrides/igorsbox-server.json": "{}"}), "", 25571, 2048)
have = {p.relative_to(srv2.dir).as_posix() for p in srv2.dir.rglob("*") if p.is_file()}
check({"mods/s.jar", "config/a.txt"} <= have and not {"mods/c.jar", "options.txt", "eula.txt"} & have, "server import: only the server files, never the EULA")
check(servers.read_props(srv2.dir / "server.properties").get("motd") == "Oi", "server import: pack settings kept")
check(servers.load_server(srv2.dir).kind == "fabric" if hasattr(servers, "load_server") else True, "server import: our own file was not replaced")
n = len(list(paths.SERVERS.iterdir())) if hasattr(paths, "SERVERS") else 0
for name, files, extra in (("zip", [], {"overrides/../../evil.txt": "x"}), ("index", [{"path": "../../evil.txt", "downloads": ["https://x/e"]}], {}), ("http", [{"path": "mods/h.jar", "downloads": ["http://x/h"]}], {})):
    try:
        modpacks.import_server_mrpack(pack(files, extra), "", 25572, 2048); check(False, f"server import: unsafe {name} refused")
    except Exception:  # noqa: BLE001
        check(not list(Path(tmp).rglob("evil.txt")), f"server import: unsafe {name} refused")
check(not n or len(list(paths.SERVERS.iterdir())) == n, "server import: nothing left behind after a failure")
modpacks.download = rd

# --- server version change
P = core.Progress()
(srv.dir / "server.jar").write_text("old"); (srv.dir / "libraries").mkdir(exist_ok=True); (srv.dir / "libraries/l").write_text("old")
sw = srv.world_dir(); (sw / "region").mkdir(parents=True, exist_ok=True); (sw / "level.dat").write_text("w-old")
srv.launch = ["-jar", "server.jar"]; srv.save()
from igorsbox import modfiles
mods = {f.path.name: f for f in modfiles.list_files(m)}
sv.check_mods = lambda s, mc: ({m / "a.jar": {"filename": "a2.jar", "url": "u", "hashes": {}}}, [], [mods["mine.jar"]])
sv.download = fake


def boom(s, j, p):
    (s.dir / "server.jar").write_text("half"); raise RuntimeError("no net")


state = lambda: {p.relative_to(srv.dir).as_posix(): p.read_bytes() for p in srv.dir.rglob("*") if p.is_file() and "version-backups" not in p.parts}  # noqa: E731
s0 = state()
try:
    sv.change(srv, "1.21.4", "0.16.9", "", P, install=boom); check(False, "failed change raises")
except RuntimeError:
    check(state() == s0 and srv.mc == "1.21.1" and not sv.list_snapshots(srv), "a failed change puts everything back")


def okinst(s, j, p):
    (s.dir / "server.jar").write_text("new"); s.launch = ["-jar", "server.jar"]


r = sv.change(srv, "1.21.4", "0.16.9", "", P, install=okinst)
check((srv.dir / "server.jar").read_text() == "new" and srv.mc == "1.21.4" and r["updated"] == ["a2.jar"] and len(r["disabled"]) == 1, "change: new software, mods updated, missing ones disabled")
check((m / "a2.jar").exists() and not (m / "a.jar").exists() and not (m / "mine.jar").exists() and (sw / "level.dat").read_text() == "w-old", "change: files on disk")
(sw / "level.dat").write_text("w-new")
snap = sv.list_snapshots(srv)[0][0]
sv.revert(srv, snap, P)
s1 = state()
check(all(s1.get(k) == v for k, v in s0.items() if k != "igorsbox-server.json") and srv.mc == "1.21.1" and not (m / "a2.jar").exists(), "revert: exactly the old server")
check(any(p.read_text() == "w-new" for p in srv.dir.glob("version-backups/*/worlds/*/level.dat")), "revert: the newer world is kept aside")
check(sv.is_downgrade("1.21.4", "1.21.1", ["1.21.4", "1.21.1"]) and not sv.is_downgrade("1.21.1", "1.21.4", ["1.21.4", "1.21.1"]), "downgrade detected")
print("FAILURES:", bad)
sys.exit(bool(bad))
