"""Logic of 2.7.0: old and new loaders (real version lists), pack names, old Forge, CurseForge against a fake server."""
import io, json, os, sys, tempfile, zipfile
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", IGORSBOX_LANG="en")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import cf_fake as F
from igorsbox import core, curseforge as C, installer, modpacks, modrinth, paths, servers, sources as s
from igorsbox.instances import Instance
paths.ensure()
bad = []


def check(ok, name):
    print("ok  " if ok else "FAIL", name)
    if not ok:
        bad.append(name)


# --- versions (real lists)
rel = [v["id"] for v in s.minecraft_versions() if v["type"] == "release"]
neo = s.loader_versions("neoforge", "1.20.1")
check("1.20.1" in s.supported_mc("neoforge") and neo[0]["id"].startswith("1.20.1-47.1.") and len(neo) > 50, f"NeoForge 1.20.1 listed, newest {neo[0]['id']}")
check({"1.20.2", "1.21.1", "26.1"} <= s.supported_mc("neoforge") and all(not v["id"].startswith("1.20.1") for v in s.loader_versions("neoforge", "1.21.1")), "the other NeoForge versions are as before")
lf = s.supported_mc("legacy-fabric")
check({"1.8.9", "1.12.2", "1.7.10", "1.13.2"} <= lf and not {v for v in lf & s.supported_mc("fabric")} and s.loader_versions("legacy-fabric", "1.8.9")[0]["stable"], "Legacy Fabric covers what Fabric does not")
fo = s.supported_mc("forge")
check({"1.6.4", "1.7.10", "1.8.9", "1.20.1", "1.21.1", "1.10"} <= fo and not {"1.1", "1.2.5", "1.4.7", "1.5", "1.5.1", "1.5.2"} & fo and "1.7.10-pre4" in fo and s.loader_versions("forge", "1.7.10-pre4"), "Forge: versions without an installer are not offered")
check(s.mod_loaders("neoforge", "1.20.1") == ["neoforge", "forge"] and s.mod_loaders("neoforge", "1.21.1") == ["neoforge"] and modrinth.tags("paper", "1.21") == ["paper", "spigot", "bukkit"], "which mods run where")
check(s.neo_installer("1.20.1-47.1.106").endswith("/neoforged/forge/1.20.1-47.1.106/forge-1.20.1-47.1.106-installer.jar") and s.neo_installer("21.1.5").endswith("/neoforge/21.1.5/neoforge-21.1.5-installer.jar"), "installer addresses")
for ld, lv, mc, key, out in (("neoforge", "1.20.1-47.1.106", "1.20.1", "neoforge", "47.1.106"), ("neoforge", "21.1.5", "1.21.1", "neoforge", "21.1.5"), ("forge", "1.20.1-47.2.0", "1.20.1", "forge", "47.2.0"),
                             ("forge", "1.7.10-10.13.4.1614-1.7.10", "1.7.10", "forge", "10.13.4.1614-1.7.10"), ("fabric", "0.16.5", "1.21.1", "fabric-loader", "0.16.5"), ("legacy-fabric", "0.20.1", "1.8.9", "fabric-loader", "0.20.1"),
                             ("quilt", "0.26", "1.21", "quilt-loader", "0.26")):
    check(s.to_pack(ld, lv) == {key: out} and s.from_pack({"minecraft": mc, key: out}) == (ld, lv), f"pack names there and back: {ld} {lv}")
i = Instance.create("x", "1.20.1", "neoforge", "1.20.1-47.1.106"); z = Path(tmp) / "x.mrpack"
modpacks.export_mrpack(i, z); b = modpacks.import_mrpack(z)
check((b.mc, b.loader, b.loader_version) == ("1.20.1", "neoforge", "1.20.1-47.1.106") and modpacks.read_index(z)[1:] == ("1.20.1", "neoforge", "1.20.1-47.1.106"), "a real .mrpack goes out and comes back")

# --- old Forge
buf = Path(tmp) / "inst.jar"
with zipfile.ZipFile(buf, "w") as zz:
    zz.writestr("install_profile.json", json.dumps({"install": {"path": "net.minecraftforge:forge:1.8.9-1", "filePath": "u.jar"}, "versionInfo": {
        "id": "1.8.9-forge1", "mainClass": "m", "libraries": [{"name": "net.minecraftforge:forge:1.8.9-1", "url": "http://files.minecraftforge.net/maven/"}, {"name": "a:b:1", "url": "http://files.minecraftforge.net/maven/"}, {"name": "c:d:1"}]}}))
    zz.writestr("u.jar", "UNI")
vid = installer.install_old_forge(buf, "1.8.9"); j = json.loads((paths.VERSIONS / vid / f"{vid}.json").read_text())
check(j["inheritsFrom"] == "1.8.9" and (paths.LIBS / "net/minecraftforge/forge/1.8.9-1/forge-1.8.9-1.jar").read_text() == "UNI" and j["libraries"][1]["url"] == "https://maven.minecraftforge.net/"
      and installer.lib_files(j["libraries"][0])[0][0] == "" + installer.maven_path("net.minecraftforge:forge:1.8.9-1"), "old Forge unpacked from its installer")
d = Path(tmp) / "sv"; d.mkdir(); (d / "minecraft_server.1.8.9.jar").write_bytes(b"x" * 99); (d / "forge-1.8.9-universal.jar").write_bytes(b"x")
check(servers.detect_launch(d) == ["-jar", "forge-1.8.9-universal.jar"], "old Forge servers start through Forge, not plain Minecraft")
sv = servers.create("f", "forge", "1.8.9", "x", 25599, 1024); sv.launch = ["-jar", "minecraft_server.1.8.9.jar"]; (sv.dir / "minecraft_server.1.8.9.jar").write_bytes(b"xx"); (sv.dir / "forge-u.jar").write_bytes(b"x")
check(servers.fix_launch(sv) and sv.launch == ["-jar", "forge-u.jar"] and not servers.fix_launch(sv), "servers made before are repaired once")

check([installer.needs_java_fixer("forge", *x) for x in (("1.7.2", "1.7.2-10.12.2.1161-mc172"), ("1.7.10", "1.7.10-10.13.0.1150"), ("1.7.10", "1.7.10-10.13.4.1614-1.7.10"), ("1.8.9", "1.8.9-11.15.1.2318-1.8.9"))] == [True, True, False, False]
      and installer.old_forge_args("forge", "1.6.4") and not installer.old_forge_args("forge", "1.7.10"), "old Forge on Java 8")
nat = installer.lib_files({"name": "o:lwjgl-platform:2", "url": "https://m/", "natives": {"linux": "natives-linux", "windows": "natives-windows"}})
check(nat[0] is None and nat[1][0] == f"https://m/o/lwjgl-platform/2/lwjgl-platform-2-natives-{core.OS_NAME}.jar", "old style native libraries")

# --- CurseForge
core.S.get = F.get
K, V = F.KEY, F.V
for key in ("", "wrong", "ключ"):
    try:
        C.search(key, "", V, "forge", "mod"); check(False, f"key {key!r} refused")
    except C.KeyProblem:
        check(True, f"key {key!r}: clear message")
try:
    C.search(F.NEW, "", V, "forge", "mod"); check(False, "search closed")
except C.SearchClosed:
    check(True, "a good key that only the search refuses is not called wrong")
try:
    C.search("wrong", "", V, "forge", "mod"); check(False, "bad key")
except C.KeyProblem as e:
    check(not isinstance(e, C.SearchClosed), "a bad key is still called bad")
check([x["title"] for x in C.search(F.NEW, "1", V, "forge", "mod")] == ["Big"] and C.search(K, "999", V, "forge", "mod") == [] and C.search(K, "1", V, "forge", "shader") == [], "by Project ID, also while the search is closed")
real = F.get
core.S.get = lambda *a, **k: (_ for _ in ()).throw(UnicodeError("latin-1"))
try:
    C.search("ключ", "", V, "forge", "mod"); check(False, "odd characters in the key")
except C.KeyProblem:
    check(True, "odd characters in the key: clear message")
core.S.get = real
h = C.search(K, "", V, "forge", "mod")
check([x["title"] for x in h] == ["Big", "Closed", "NeoOnly"] and h[1]["blocked"] and not h[0]["blocked"], "search")
check([x["title"] for x in C.search(K, "", V, "neoforge", "mod")] == ["NeoOnly", "Big", "Closed"], "NeoForge 1.20.1 finds NeoForge and Forge mods, none twice")
check(C.search(K, "zzz", V, "forge", "mod") == [], "nothing found is not an error")
q = [x for x in F.LOG if x[1].endswith("search")]
check(q[0][2]["gameId"] == 432 and q[0][2]["classId"] == 6 and q[0][2]["gameVersion"] == V, "search parameters")
C.search(K, "", V, "forge", "shader"); check("modLoaderType" not in F.LOG[-1][2] and F.LOG[-1][2]["classId"] == 6552, "shaders are not filtered by loader")
g = Path(tmp) / "game"
r = C.install(K, 1, V, "forge", "mod", g)
check(r["files"] == ["big-new.jar", "lib.jar"] and sorted(p.name for p in (g / "mods").iterdir()) == ["big-new.jar", "lib.jar"], f"newest release plus what it requires, no server pack/beta/optional: {r['files']}")
check(r["manual"] == [("Closed", "https://www.curseforge.com/minecraft/mc-mods/m3/files/30")] and len(r["problems"]) == 1 and "Gone" in r["problems"][0], "forbidden downloads only point to the page; missing ones are reported")
check(C.install(K, 4, V, "neoforge", "mod", g)["files"] == ["neo.jar"] and C.install(K, 4, V, "forge", "mod", g)["files"] == ["forge.jar"], "the loader's own file comes first")
C.install(K, 6, V, "forge", "mod", g); check((g / "mods/evil.jar").exists() and not list(Path(tmp).glob("evil.jar")) and not (g.parent / "evil.jar").exists(), "names cannot leave the folder")
F.LOG.clear(); r = C.install(K, 7, V, "forge", "mod", g)
check(r["files"] == ["r.jar"] and all(k is None for host, _p, _q, k in F.LOG if host == "cdn.elsewhere.net") and all(k == K for host, _p, _q, k in F.LOG if host != "cdn.elsewhere.net"), "the key never goes to another site")
try:
    C.install(K, 5, V, "forge", "mod", g); check(False, "no version")
except RuntimeError as e:
    check(V in str(e), "no version: says so")
http = paths.CACHE / "http"
check(not any(b"curseforge.com/minecraft" in p.read_bytes() for p in http.iterdir()), "answers are not cached (terms of the API)")
st = core.Settings(); st["curseforge_key"] = K; st.save()
check(oct(st.file.stat().st_mode)[-3:] == "600" and core.Settings()["curseforge_key"] == K, "the settings file is private")
print("FAILED" if bad else "ALL OK", bad); sys.exit(bool(bad))
