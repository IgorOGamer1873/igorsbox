"""Java mods of Fusion (javabridge.py) without the network: the generated start class on a real Java machine, the C
patch, the mods folder, the environment for Fusion, the instance option. python3 tests/test_javabridge.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="igb-javabridge-"))
os.environ["XDG_DATA_HOME"] = str(TMP / "data")
os.environ["XDG_CACHE_HOME"] = str(TMP / "cache")
os.environ["XDG_CONFIG_HOME"] = str(TMP / "config")

from igorsbox import fusion, fusioninst, javabridge as jb  # noqa: E402
from igorsbox.core import Progress  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def jar(path, meta=None, files=None):
    with zipfile.ZipFile(path, "w") as z:
        if meta is not None:
            z.writestr("fabric.mod.json", json.dumps(meta))
        for n, data in (files or {}).items():
            z.writestr(n, data)
    return path


# ---- the start class: made here, checked by a real Java machine (its verifier) ----
java = shutil.which("java")
lines = {f"key.{i}": f"value {i}" for i in range(9000)}
lines.update({"accents": "ação é ü", "emoji": "😀 ✓", "nul": "a\0b", "quote": 'he said "hi" \\ there'})
cls = jb.start_class(lines, ["fabric-api", "z-mod", "a-mod"], [], [])
check("start class: a class file", cls[:4] == b"\xca\xfe\xba\xbe")
if java:
    d = TMP / "start"
    for part in jb.FACADE:
        with zipfile.ZipFile(jb.facade_jar(part)) as z:
            z.extractall(d)
    (d / "net/minecraft/fusion/Start.class").write_bytes(cls)
    r = subprocess.run([java, "-Xverify:all", "-cp", str(d), "net.minecraft.fusion.Start"], capture_output=True, text=True, timeout=60)
    check("start class: a real Java machine verifies and runs it (no events there: it ends)", r.returncode == 0, r.stderr[-500:])
    javap = shutil.which("javap")
    if javap:
        out = subprocess.run([javap, "-c", "-cp", str(d), "net.minecraft.fusion.Start"], capture_output=True, text=True).stdout
        check("start class: the language lines are split in methods of at most 4000", "lang2()" in out and "lang3()" not in out, out[:300])
        check("start class: the mods present are set", "net/minecraft/fusion/Loader.mods" in out)
else:
    print("skip start class run: no java")

# entrypoints must be real classes: with one, the class runs it (a facade class works as a stand-in "initializer")
check("start class: entrypoints are called through the Fabric interfaces",
      b"net/fabricmc/api/ClientModInitializer" in jb.start_class({}, [], [], ["a.B"]) and b"onInitializeClient" in jb.start_class({}, [], [], ["a.B"]))

# ---- the C patch ----
c = TMP / "c"
c.mkdir()
(c / "fiber.c").write_text("#ifndef __EMSCRIPTEN__\nsig\n#endif\n#ifdef __EMSCRIPTEN__\nem\n#endif\n")
(c / "memory.c").write_text("#if defined(__EMSCRIPTEN__)\nheap\n#endif\n")
(c / "file.c").write_text("#include <pwd.h>\n    struct passwd *pw = getpwuid(getuid());\n    int32_t length;\n    *result = teavm_mbToChar16(pw->pw_dir, &length);\n")
(c / "arrayclass.c").write_text("static TEAVM_OBJECT_CLASS teavm_dynamicClassPool[TEAVM_DYNAMIC_CLASS_POOL_CAPACITY];\n"
                                "    TEAVM_OBJECT_CLASS* ptr = &teavm_dynamicClassPool[teavm_dynamicClassPoolSize++];\n"
                                "    return &teavm_dynamicClassPool[index].parent;\n")
jb.patch_c(c)
check("C patch: WASI takes Emscripten's paths", "defined(__wasi__)" in (c / "fiber.c").read_text() and "defined(__wasi__)" in (c / "memory.c").read_text())
check("C patch: array classes 8-aligned", "align8" in (c / "arrayclass.c").read_text() and ".cls.parent" in (c / "arrayclass.c").read_text())
try:
    jb.patch_c(c)  # already patched: the old text is gone, as when TeaVM changes
    check("C patch: refuses C it does not know", False)
except RuntimeError:
    check("C patch: refuses C it does not know", True)

# ---- downloads never write outside their folder ----
for bad in ("../x", "/etc/x", "a/../../b"):
    try:
        jb._safe_names([bad])
        check(f"unsafe path refused: {bad}", False)
    except RuntimeError:
        check(f"unsafe path refused: {bad}", True)

# ---- the instance option and the mods folder ----
inst = fusioninst.create("Java test")
check("instance: Java mods off by default", inst.java_mods == "off")
fusioninst.edit(inst, java_mods="live")
check("instance: the option is saved", fusioninst.get(inst.id).java_mods == "live")
check("instance: the folder is made", inst.java_dir.is_dir())
try:
    fusioninst.edit(inst, java_mods="sideways")
    check("instance: an unknown mode is refused", False)
except ValueError:
    check("instance: an unknown mode is refused", True)
rec = inst.path / fusioninst.FILE
data = json.loads(rec.read_text())
data["java_mods"] = "weird"
rec.write_text(json.dumps(data))
check("instance: an unknown mode in the file reads as off", fusioninst.get(inst.id).java_mods == "off")
fusioninst.edit(inst, java_mods="ahead")

jar(inst.java_dir / "hud.jar", {"id": "hud", "name": "HUD", "environment": "client"})
jar(inst.java_dir / "srv.jar", {"id": "srv", "environment": "server"})
jar(inst.java_dir / "nope.jar", None, {"a.txt": "x"})
got = {name: (note, ok) for _j, _m, name, note, ok in jb.mods(inst)}
check("mods: a client mod is used", got.get("HUD") == ("", True), got)
check("mods: a server-only mod is left out", got.get("srv", ("", True))[1] is False, got)
check("mods: a jar that is no Fabric mod is left out", got.get("nope", ("", True))[1] is False, got)

# a mod in the instance's FC folder runs on FC's server, not on the bridge
fusioninst.edit(inst, fc=True)
inst = fusioninst.get(inst.id)
inst.fc_mods.mkdir(parents=True, exist_ok=True)
jar(inst.java_dir / "bop.jar", {"id": "biomesoplenty", "name": "BOP"})
jar(inst.fc_mods / "bop.jar", {"id": "biomesoplenty", "name": "BOP"})
got = {name: (note, ok) for _j, _m, name, note, ok in jb.mods(inst)}
check("mods: a mod that is in the FC folder too is left out", got.get("BOP", ("", True))[1] is False and got["BOP"][0], got)
check("mods: the other mods stay", got.get("HUD") == ("", True), got)

# the load check: the mod an error names is the one left out
lib = jar(TMP / "lib.jar", {"id": "glitchcore", "jars": [{"file": "META-INF/jars/inner.jar"}]},
          {"META-INF/jars/inner.jar": (lambda b: (zipfile.ZipFile(b, "w").writestr("fabric.mod.json", json.dumps({"id": "inner_lib"})), b)[1])(__import__("io").BytesIO()).getvalue()})
hud = TMP / "hud2.jar"
jar(hud, {"id": "hud2"})
log = ["[ERROR] [FabricLoader/Mixin]: Mixin apply for mod glitchcore failed glitchcore.mixins.json:client.MixinMinecraft from mod glitchcore -> x"]
check("check: a Mixin error names its mod", jb._culprit(log, [hud, lib])[0] == lib)
check("check: a mod inside a jar is its jar's", jb._culprit(["Could not execute entrypoint stage 'client' due to errors, provided by 'inner_lib'"], [hud, lib])[0] == lib)
check("check: a missing dependency names the mod that needs it",
      jb._culprit(["- Mod 'HUD 2' (hud2) 1.0 requires any version of mod somelib, which is missing!"], [hud, lib])[0] == hud)
check("check: an error naming no mod names none", jb._culprit(["java.lang.Error: something"], [hud, lib]) == (None, "java.lang.Error: something"))
fusioninst.edit(inst, fc=False)
inst = fusioninst.get(inst.id)
(inst.java_dir / "bop.jar").unlink()

(inst.game_dir).mkdir(parents=True, exist_ok=True)
(inst.game_dir / "options.txt").write_text("version:1\nlang:pt_br\n")
check("language: the instance's game language", jb.game_lang(inst) == "pt_br")

# ---- what Fusion gets ----
fusion.installed = lambda: "0.3.0"
try:
    jb.env(inst, "java", Progress())
    check("env: an old Fusion is refused with a reason", False)
except RuntimeError as e:
    check("env: an old Fusion is refused with a reason", "0.4.0" in str(e))
fusioninst.edit(inst, java_mods="off")
check("env: off gives nothing", jb.env(inst, "java", Progress()) == {})
fusioninst.edit(inst, java_mods="live")
for p in inst.java_dir.glob("*.jar"):
    p.unlink()
fusion.installed = lambda: "0.4.0"
check("env: no mods gives nothing", jb.env(inst, "java", Progress()) == {})

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
