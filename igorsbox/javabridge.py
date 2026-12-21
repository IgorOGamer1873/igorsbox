"""Java mods of a Fusion instance: Fabric client mods (the person's jars in the instance's java-mods folder) run with
Fusion's built-in java_bridge mod, in one of two ways the person picks:

- "ahead": translated before the game starts. The real Fabric Loader + Mixin apply the mods' mixins onto a facade of
  Minecraft's classes (our code with Minecraft's names, tools/javafacade), then TeaVM (Java -> C) and clang (C ->
  WebAssembly with exceptions) make one module that Fusion runs in wasmtime. Needs the translator's tools (TeaVM and
  WASI's C library, downloaded once, ~45 MB) and clang. Light on RAM; only what TeaVM can translate.
- "live": a real Java machine runs the real Fabric Loader + Mixin with the same facade and talks to Fusion through a
  socket. Nothing to translate; full Java; ~110 MB more RAM.

Both only see what the facade has (for now: HUD text and item tooltips, the Fabric API's ItemTooltipCallback).
The translated module is made on the person's computer and stays there: a mod's licence may forbid sharing it."""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tarfile
import zipfile
from pathlib import Path

from .i18n import _tr
from . import fusion
from .core import Cancelled, download

MODES = ("off", "ahead", "live")
JAVA_NEEDED = "0.3.0"  # the first Fusion with the java_bridge built-in mod (not released yet)
ASSETS = Path(__file__).parent / "assets" / "javabridge"
FACADE = ("game", "fabric-api", "configlib", "runtime")
STAND_INS = ("fabric-api", "configlib")  # facade jars that are mods of their own (fabric.mod.json)

CENTRAL = "https://repo1.maven.org/maven2/"
FABRIC_MAVEN = "https://maven.fabricmc.net/"
# The Fabric Loader and what it needs at run time (the game's own libraries for gson, guava and slf4j): path -> sha1
LOADER_LIBS = {
    FABRIC_MAVEN + "net/fabricmc/fabric-loader/0.20.1/fabric-loader-0.20.1.jar": "7c7f9831e9f27b303d5d08decb5f4258a9f03296",
    FABRIC_MAVEN + "net/fabricmc/sponge-mixin/0.17.5+mixin.0.8.7/sponge-mixin-0.17.5+mixin.0.8.7.jar": "0cef8519a91129d0c21fa03bb9378f0e8ca810e5",
    CENTRAL + "org/ow2/asm/asm/9.10.1/asm-9.10.1.jar": "ada2141c0cc52ee8f5c48cd5fa4ce0e794f22236",
    CENTRAL + "org/ow2/asm/asm-tree/9.10.1/asm-tree-9.10.1.jar": "e244332a17564c1d1572449399a842de35881be2",
    CENTRAL + "org/ow2/asm/asm-analysis/9.10.1/asm-analysis-9.10.1.jar": "8d49f14d51f632cb1d87c88d1ceaf50db0d8af1b",
    CENTRAL + "org/ow2/asm/asm-commons/9.10.1/asm-commons-9.10.1.jar": "4229e4c55fd8e01c23f9fe9884075cc628aacc50",
    CENTRAL + "org/ow2/asm/asm-util/9.10.1/asm-util-9.10.1.jar": "7bb9d450e8d4cbf9f9e04096c44bbfe7fba80b15",
    CENTRAL + "com/google/code/gson/gson/2.15.0/gson-2.15.0.jar": "3c8f3903bd90f774de74f126be756bbc1408abcb",
    CENTRAL + "com/google/guava/guava/33.8.0-jre/guava-33.8.0-jre.jar": "bb3b79346325315062192205fa6636dd5873151f",
    CENTRAL + "com/google/guava/failureaccess/1.0.3/failureaccess-1.0.3.jar": "aeaffd00d57023a2c947393ed251f0354f0985fc",
    CENTRAL + "org/slf4j/slf4j-api/2.0.20/slf4j-api-2.0.20.jar": "7fea9d92ba67e9b3c8f03515fb202b86a1fe44f6",
}
MIXIN_JAR = "sponge-mixin-0.17.5+mixin.0.8.7.jar"
# TeaVM 0.14.1, only the jars its command line needs to make C (measured: the same output as the full set)
TEAVM = {
    "teavm-classlib": "0d20db71825e9da49be926092ff146d8e566871b", "teavm-cli": "1fd8452651265a161a02c64bc26dda1004451b83",
    "teavm-core": "11f2bf7f8ed7ef213e37cddc4f69133b72817c58", "teavm-interop": "27bd0306ac432560d224627bc0dc212dcae40a94",
    "teavm-jso": "302ac974df830ff778d80d89293ba675174eb6f5", "teavm-jso-apis": "0fbb8bf591c3a157e9232cd8883763a97c81b4f3",
    "teavm-jso-impl": "3a97a8d3b4f923702ec32df24a696729dbfc118a", "teavm-metaprogramming-api": "97e3ff47ec8918340f1e8ba9844d9ab84a5d28d7",
    "teavm-metaprogramming-impl": "da292660f12970b7931e12a2ffb8321de48a1512", "teavm-platform": "e99fab1c3f44449199208d183c9c02220fc9cc9f",
    "teavm-relocated-libs-asm": "f746b39e4d2db6e5dac979cba0b630fc358770a1", "teavm-relocated-libs-asm-analysis": "65ac69292aa28307f73a61c149da3f877ba5426b",
    "teavm-relocated-libs-asm-commons": "20f0ca058ba290048d2a17e9f5014a2ec90539b0", "teavm-relocated-libs-asm-tree": "d709372e6eb5f80877b7f505f1f02a916af6b1cb",
    "teavm-relocated-libs-asm-util": "e0cc59407083aa266185f9c5c4f59d5a04c1d6b7", "teavm-relocated-libs-commons-cli": "f771efb6f35f819db3b4105db3d19e5a4bfd609e",
    "teavm-relocated-libs-commons-io": "8aec42811000fabc73b2d097483a40b59248e299", "teavm-relocated-libs-hppc": "d7b3043e84b9202a5f252df6322271a30de3a5a3",
    "teavm-tooling": "8a80e1292a67e30b44d956fbd86946bb90ea2fe6",
}
TEAVM_VERSION = "0.14.1"
WASI_SDK = "https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-35/"
WASI = {  # file -> (sha1, size); only the wasm32-wasip1 parts are kept
    "wasi-sysroot-35.0+m.tar.gz": ("7b8bed82d3acbd6729a27fe34c2c453f1b968e48", 121534285),
    "libclang_rt-35.0+m.tar.gz": ("10139a19dadc8a9828b9727dcfed100f67044e3f", 903050),
}


def home():
    return fusion.home() / "java"


def mods_dir(inst):
    return inst.java_dir


def out_dir(inst):
    return inst.path / "java"


def fusion_ok():
    def nums(v):
        try:
            return tuple(int(x) for x in v.split("-")[0].split("."))
        except ValueError:
            return ()
    return nums(fusion.installed() or "") >= nums(JAVA_NEEDED)


def clang():
    """The clang that makes WebAssembly, or None."""
    c = shutil.which("clang")
    if not c:
        return None
    try:
        out = subprocess.run([c, "--print-targets"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return c if "wasm32" in out else None


def read_mod(jar):
    """(id, name, environment, error) of a Fabric mod jar."""
    try:
        with zipfile.ZipFile(jar) as z:
            meta = json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None, jar.stem, "*", _tr("not a Fabric mod")
    return meta.get("id"), meta.get("name") or meta.get("id") or jar.stem, meta.get("environment", "*"), None


def _fc_ids(inst):
    """The ids of the mods in the instance's FC mods folder (they run on FC's server, not on the bridge)."""
    d = getattr(inst, "fc_mods", None)
    if not getattr(inst, "fc", False) or d is None or not d.is_dir():
        return set()
    return {mid for mid, *_x in map(read_mod, d.glob("*.jar")) if mid}


def _check_file(inst):
    return out_dir(inst) / "check.json"


def _failed(inst, jars):
    """{jar name: why} of the mods the last load check (see check()) left out, if it checked these same jars."""
    try:
        data = json.loads(_check_file(inst).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("stamp") != _stamp(jars, "check"):
        return {}
    return {k: v for k, v in (data.get("failed") or {}).items() if isinstance(k, str) and isinstance(v, str)}


def mods(inst, checked=True):
    """[(jar, id, name, note, used)] of the instance's Java mods. With `checked`, the mods the last load check left out
    are marked too."""
    out = []
    d = mods_dir(inst)
    fc_ids = _fc_ids(inst)
    for jar in sorted(d.glob("*.jar")) if d.is_dir() else ():
        mid, name, env, err = read_mod(jar)
        note = err or (_tr("server only") if env == "server" else "") \
            or (_tr("in the FC mods: it runs on FC's server") if mid and mid in fc_ids else "")
        out.append((jar, mid, name, note, not note))
    if checked:
        failed = _failed(inst, [j for j, *_x, ok in out if ok])
        out = [(j, m, n, _tr("didn't load: {}").format(failed[j.name]) if ok and j.name in failed else note, ok and j.name not in failed)
               for j, m, n, note, ok in out]
    return out


# ---------------- downloads ----------------

def _safe_names(names):
    for n in names:
        if n.startswith("/") or ".." in Path(n).parts:
            raise RuntimeError(_tr("Unsafe path in a download: {}").format(n))


def loader_libs(prog):
    d = home() / "libs"
    out = []
    for url, sha1 in LOADER_LIBS.items():
        out.append(download(url, d / url.rsplit("/", 1)[1], sha1, prog=prog))
    return out


def teavm(prog):
    d = home() / "teavm"
    prog.status(_tr("Downloading the translator (TeaVM)…"))
    return [download(f"{CENTRAL}org/teavm/{a}/{TEAVM_VERSION}/{a}-{TEAVM_VERSION}.jar", d / f"{a}-{TEAVM_VERSION}.jar", sha1, prog=prog)
            for a, sha1 in TEAVM.items()]


def wasi(prog):
    """-> (sysroot folder, libclang_rt.builtins.a) for wasm32-wasip1."""
    d = home() / "wasi"
    root, rt = d / "sysroot", d / "libclang_rt.builtins.a"
    if (d / "ok").exists() and rt.exists():
        return root, rt
    prog.status(_tr("Downloading WASI's C library for the translator…"))
    archives = {}
    for name, (sha1, size) in WASI.items():
        archives[name] = download(WASI_SDK + name, d / "dl" / name, sha1, size, prog=prog)
    shutil.rmtree(root, ignore_errors=True)
    with tarfile.open(archives["wasi-sysroot-35.0+m.tar.gz"]) as t:
        members = [m for m in t.getmembers() if m.isfile()]
        _safe_names(m.name for m in members)
        for m in members:
            parts = Path(m.name).parts  # wasi-sysroot-35.0+m/include/... or .../lib/wasm32-wasip1/...
            if len(parts) < 3 or parts[1] not in ("include", "lib") or (parts[1] == "lib" and parts[2] != "wasm32-wasip1") \
                    or (parts[1] == "include" and parts[2] == "c++"):
                continue
            dest = root.joinpath(*parts[1:]); dest.parent.mkdir(parents=True, exist_ok=True)
            with t.extractfile(m) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    with tarfile.open(archives["libclang_rt-35.0+m.tar.gz"]) as t:
        m = next(m for m in t.getmembers() if m.name.endswith("wasm32-unknown-wasip1/libclang_rt.builtins.a"))
        _safe_names([m.name])
        with t.extractfile(m) as src, open(rt, "wb") as out:
            shutil.copyfileobj(src, out)
    shutil.rmtree(d / "dl", ignore_errors=True)
    (d / "ok").write_text("35.0\n")
    return root, rt


# ---------------- the Fabric Loader on the facade ----------------

def facade_jar(part):
    return ASSETS / f"facade-{part}.jar"


def _run_dir(folder, mod_jars):
    """A Fabric Loader game folder: the facade as the game, the stand-ins and the person's mods in mods/."""
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "mods").mkdir(parents=True)
    game = folder / "facade-game.jar"
    shutil.copy2(facade_jar("game"), game)
    for s in STAND_INS:
        shutil.copy2(facade_jar(s), folder / "mods" / f"facade-{s}.jar")
    for j in mod_jars:
        shutil.copy2(j, folder / "mods" / j.name)
    return game


def _knot_command(java, game, libs, folder, extra=()):
    cp = os.pathsep.join([str(game), *map(str, libs)])
    return [java, "-XX:+UseSerialGC", "-Xmx256m", "-Djava.awt.headless=true", *extra, f"-Dfabric.gameJarPath={game}", "-cp", cp,
            "net.fabricmc.loader.impl.launch.knot.KnotClient", "--gameDir", str(folder)]


def _ids_of(jar):
    """Every mod id a jar brings: its own, what it provides, and the mods inside it (jar-in-jar), one level down."""
    ids = set()
    try:
        with zipfile.ZipFile(jar) as z:
            def add(meta):
                ids.add(meta.get("id"))
                ids.update(p if isinstance(p, str) else (p or {}).get("id") for p in meta.get("provides", []))
            meta = json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False)
            add(meta)
            for inner in meta.get("jars", []):
                f = inner.get("file") if isinstance(inner, dict) else None
                if not f or f not in z.namelist():
                    continue
                try:
                    import io
                    with zipfile.ZipFile(io.BytesIO(z.read(f))) as zz:
                        add(json.loads(zz.read("fabric.mod.json").decode("utf-8", "replace"), strict=False))
                except (KeyError, ValueError, zipfile.BadZipFile):
                    pass
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, AttributeError):
        pass
    ids.discard(None)
    return ids


# What names the mod behind a failure in the Fabric Loader's output, most precise first
_CULPRIT = (
    (re.compile(r"from mod ([\w.-]+)"), "mixin"),
    (re.compile(r"provided by '([\w.-]+)'"), "start"),
    (re.compile(r"Mod '[^']*' \(([\w.-]+)\)"), "needs"),
)
_WHY = {
    "mixin": "it changes a part of Minecraft that Fusion's facade doesn't have yet",
    "start": "it stopped while starting (it uses a part of Minecraft that Fusion's facade doesn't have yet)",
    "needs": "a mod it needs is missing or was left out",
}


def _culprit(lines, jars):
    """(jar, why) of the mod an error names, or (None, first error line)."""
    owners = {}
    for j in jars:
        for i in _ids_of(j):
            owners.setdefault(i, j)
    for rx, kind in _CULPRIT:
        for line in lines:
            for m in rx.finditer(line):
                if m.lastindex and m.group(1) in owners:
                    return owners[m.group(1)], _tr(_WHY[kind])
    first = next((l.strip() for l in lines if re.search(r"\bERROR\b|Exception|Error:", l)), "")
    return None, first[:200]


def _knot(cmd, prog, cwd, timeout=600):
    """(ok, every line) of a Fabric Loader run on the facade: a mod that fails makes it say ERROR or stop."""
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    lines = []
    for line in p.stdout:
        lines.append(line.rstrip())
        if prog.cancel.is_set():
            p.kill()
    p.wait(timeout)
    bad = p.returncode != 0 or any(re.search(r"\bERROR\b|Mixin apply .* failed|has crashed", l) for l in lines)
    return not bad, lines


def check(inst, java, libs, prog, folder, extra=()):
    """Loads the instance's Java mods with the Fabric Loader on the facade (in `folder`) and leaves out, one at a time,
    each mod that makes it fail, so one mod that needs what the facade doesn't have yet doesn't stop the others.
    -> the jars that load. What was left out and why is kept for the panel (check.json). The last run in `folder` is
    the one with the jars that load (ahead mode reads the mixins it exported there)."""
    cands = [j for j, _m, _n, _note, ok in mods(inst, checked=False) if ok]
    failed = {}
    good = list(cands)
    prog.status(_tr("Checking the Java mods (Fabric Loader)…"))
    while good:
        game = _run_dir(folder, good)
        ok, lines = _knot(_knot_command(java, game, libs, folder, extra), prog, folder)
        if prog.cancel.is_set():
            raise Cancelled()
        if ok:
            break
        jar, why = _culprit(lines, good)
        if jar is None:  # an error no mod is named in: none of them can be trusted
            for j in good:
                failed[j.name] = _tr("the Fabric Loader stopped: {}").format(why) if why else _tr("the Fabric Loader stopped")
            good = []
            break
        failed[jar.name] = why
        good.remove(jar)
    out_dir(inst).mkdir(parents=True, exist_ok=True)
    _check_file(inst).write_text(json.dumps({"stamp": _stamp(cands, "check"), "failed": failed}, indent=1) + "\n")
    return good


def prepare_live(inst, java, prog):
    """-> the file with the Java machine's command for Fusion's real-time mode."""
    libs = loader_libs(prog)
    folder = out_dir(inst) / "live"
    cands = [j for j, _m, _n, _note, ok in mods(inst, checked=False) if ok]
    try:
        fresh = json.loads(_check_file(inst).read_text()).get("stamp") == _stamp(cands, "check")
    except (OSError, ValueError, AttributeError):
        fresh = False
    used = [j for j, _m, _n, _note, ok in mods(inst) if ok] if fresh else check(inst, java, libs, prog, out_dir(inst) / "check")
    shutil.rmtree(out_dir(inst) / "check", ignore_errors=True)
    if not used:
        raise RuntimeError(_tr("None of the Java mods loaded: {}").format("; ".join(f"{n}: {note}" for _j, _m, n, note, _ok in mods(inst) if note)))
    game = _run_dir(folder, used)
    args = out_dir(inst) / "jvm.args"
    args.write_text("\n".join(_knot_command(java, game, libs, folder)) + "\n")
    return args


# ---------------- translating ahead ----------------

def _modified_utf8(s):
    out = bytearray()
    for ch in s:
        c = ord(ch)
        units = [c] if c < 0x10000 else [0xD800 + ((c - 0x10000) >> 10), 0xDC00 + ((c - 0x10000) & 0x3FF)]
        for u in units:
            if 0 < u < 0x80:
                out.append(u)
            elif u < 0x800:
                out += bytes([0xC0 | u >> 6, 0x80 | u & 0x3F])
            else:
                out += bytes([0xE0 | u >> 12, 0x80 | u >> 6 & 0x3F, 0x80 | u & 0x3F])
    return bytes(out)


class _Pool:
    def __init__(self):
        self.items, self.index = [], {}

    def _add(self, key, data):
        if key not in self.index:
            self.items.append(data)
            self.index[key] = len(self.items)
        return self.index[key]

    def utf8(self, s):
        b = _modified_utf8(s)
        return self._add(("u", s), b"\x01" + struct.pack(">H", len(b)) + b)

    def cls(self, name):
        return self._add(("c", name), b"\x07" + struct.pack(">H", self.utf8(name)))

    def string(self, s):
        return self._add(("s", s), b"\x08" + struct.pack(">H", self.utf8(s)))

    def _nat(self, name, desc):
        return self._add(("n", name, desc), b"\x0c" + struct.pack(">HH", self.utf8(name), self.utf8(desc)))

    def field(self, owner, name, desc):
        return self._add(("f", owner, name, desc), b"\x09" + struct.pack(">HH", self.cls(owner), self._nat(name, desc)))

    def method(self, owner, name, desc, iface=False):
        return self._add(("m", owner, name, desc, iface), (b"\x0b" if iface else b"\x0a") + struct.pack(">HH", self.cls(owner), self._nat(name, desc)))

    def bytes(self):
        return struct.pack(">H", len(self.items) + 1) + b"".join(self.items)


def start_class(lang, mod_ids, main, client):
    """The class file of net.minecraft.fusion.Start (made here: the person's Java has no compiler). Straight code, no
    branches (so class version 52 needs no stack map frames): the language lines, the mods present, the entrypoints as
    Fabric runs them, then Fusion's event loop."""
    p = _Pool()
    methods = []

    def method(name, code, max_stack):
        code += b"\xb1"  # return
        body = struct.pack(">HHI", max_stack, 1, len(code)) + code + b"\x00\x00\x00\x00"
        methods.append(struct.pack(">HHHH", 0x0009, p.utf8(name), p.utf8("([Ljava/lang/String;)V" if name == "main" else "()V"), 1)
                       + struct.pack(">HI", p.utf8("Code"), len(body)) + body)

    def ldc(s):
        return b"\x13" + struct.pack(">H", p.string(s))  # ldc_w

    put = p.method("net/minecraft/fusion/Lang", "put", "(Ljava/lang/String;Ljava/lang/String;)V")
    lines = [(k, v) for k, v in sorted(lang.items()) if isinstance(k, str) and isinstance(v, str)]
    chunks = [lines[i:i + 4000] for i in range(0, len(lines), 4000)]
    main_code = b""
    for n, chunk in enumerate(chunks):
        method(f"lang{n}", b"".join(ldc(k) + ldc(v) + b"\xb8" + struct.pack(">H", put) for k, v in chunk), 2)
        main_code += b"\xb8" + struct.pack(">H", p.method("net/minecraft/fusion/Start", f"lang{n}", "()V"))
    ids = sorted(set(mod_ids))
    main_code += b"\x11" + struct.pack(">h", len(ids)) + b"\xbd" + struct.pack(">H", p.cls("java/lang/String"))
    for i, mid in enumerate(ids):
        main_code += b"\x59" + b"\x11" + struct.pack(">h", i) + ldc(mid) + b"\x53"  # dup, sipush, ldc, aastore
    main_code += b"\xb8" + struct.pack(">H", p.method("java/util/Set", "of", "([Ljava/lang/Object;)Ljava/util/Set;", iface=True))
    main_code += b"\xb3" + struct.pack(">H", p.field("net/minecraft/fusion/Loader", "mods", "Ljava/util/Set;"))
    for classes, iface, name in ((main, "net/fabricmc/api/ModInitializer", "onInitialize"), (client, "net/fabricmc/api/ClientModInitializer", "onInitializeClient")):
        for c in classes:
            c = c.replace(".", "/")
            main_code += b"\xbb" + struct.pack(">H", p.cls(c)) + b"\x59" + b"\xb7" + struct.pack(">H", p.method(c, "<init>", "()V"))
            main_code += b"\xb9" + struct.pack(">HBB", p.method(iface, name, "()V", iface=True), 1, 0)
    mc, file, gg = "net/minecraft/client/Minecraft", "java/io/File", "net/minecraft/client/gui/GuiGraphics"
    main_code += b"\xbb" + struct.pack(">H", p.cls(mc)) + b"\x59" + b"\xbb" + struct.pack(">H", p.cls(file)) + b"\x59" + ldc(".")
    main_code += b"\xb7" + struct.pack(">H", p.method(file, "<init>", "(Ljava/lang/String;)V"))
    main_code += b"\xb7" + struct.pack(">H", p.method(mc, "<init>", "(Ljava/io/File;)V"))
    main_code += b"\xbb" + struct.pack(">H", p.cls(gg)) + b"\x59" + b"\xb7" + struct.pack(">H", p.method(gg, "<init>", "()V"))
    main_code += b"\xb8" + struct.pack(">H", p.method("net/minecraft/fusion/Bridge", "loop", f"(L{mc};L{gg};)V"))
    method("main", main_code, 6)
    this, sup = p.cls("net/minecraft/fusion/Start"), p.cls("java/lang/Object")
    return (b"\xca\xfe\xba\xbe" + struct.pack(">HH", 0, 52) + p.bytes() + struct.pack(">HHHHH", 0x0031, this, sup, 0, 0)
            + struct.pack(">H", len(methods)) + b"".join(methods) + b"\x00\x00")


def _entrypoints(jars):
    ids, main, client = [], [], []
    for j in jars:
        with zipfile.ZipFile(j) as z:
            m = json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False)
        ids.append(m["id"])
        ids += [p if isinstance(p, str) else p.get("id") for p in m.get("provides", []) if p]
        for kind, out in (("main", main), ("client", client)):
            for e in m.get("entrypoints", {}).get(kind, []):
                v = e if isinstance(e, str) else e.get("value", "")
                if not isinstance(e, str) and e.get("adapter", "default") != "default":
                    raise RuntimeError(_tr("{}: entrypoints in another language ({}) can't be translated yet.").format(m["id"], e["adapter"]))
                if "::" in v:
                    raise RuntimeError(_tr("{}: an entrypoint that is a method or a field ({}) can't be translated yet.").format(m["id"], v))
                out.append(v)
    return ids, main, client


def _lang(jars, lang):
    lines = {}
    for j in jars:
        with zipfile.ZipFile(j) as z:
            for want in ("en_us", lang):
                for n in z.namelist():
                    if re.fullmatch(rf"assets/[^/]+/lang/{re.escape(want)}\.json", n):
                        try:
                            lines.update(json.loads(z.read(n).decode("utf-8", "replace"), strict=False))
                        except ValueError:
                            pass
    return lines


def _extract(jar, dest, keep):
    with zipfile.ZipFile(jar) as z:
        names = [n for n in z.namelist() if not n.endswith("/") and keep(n)]
        _safe_names(names)
        for n in names:
            p = dest / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(z.read(n))


def patch_c(d):
    """TeaVM's C for WASI (wasm32-wasip1): the paths it keeps for Emscripten (no signals, malloc heap), a fixed home
    folder, and 8-aligned runtime array classes (class pointers are stored divided by 8; 4-byte pointers break that)."""
    def sub(name, pairs):
        p = d / name
        s = p.read_text()
        for a, b in pairs:
            if a not in s:
                raise RuntimeError(_tr("The translator's C changed ({}); this Igor's Box needs an update.").format(name))
            s = s.replace(a, b)
        p.write_text(s)
    sub("fiber.c", [("#ifndef __EMSCRIPTEN__", "#if !defined(__EMSCRIPTEN__) && !defined(__wasi__)"), ("#ifdef __EMSCRIPTEN__", "#if defined(__EMSCRIPTEN__) || defined(__wasi__)")])
    sub("memory.c", [("#if defined(__EMSCRIPTEN__)", "#if defined(__EMSCRIPTEN__) || defined(__wasi__)")])
    sub("file.c", [("#include <pwd.h>", "#ifndef __wasi__\n#include <pwd.h>\n#endif"),
                   ("    struct passwd *pw = getpwuid(getuid());\n    int32_t length;\n    *result = teavm_mbToChar16(pw->pw_dir, &length);",
                    "    int32_t length;\n#ifdef __wasi__\n    *result = teavm_mbToChar16(\"/home\", &length);\n#else\n    struct passwd *pw = getpwuid(getuid());\n    *result = teavm_mbToChar16(pw->pw_dir, &length);\n#endif")])
    sub("arrayclass.c", [("static TEAVM_OBJECT_CLASS teavm_dynamicClassPool[TEAVM_DYNAMIC_CLASS_POOL_CAPACITY];",
                          "typedef union { TEAVM_OBJECT_CLASS cls; int64_t align8; } teavm_PoolEntry;\n"
                          "static teavm_PoolEntry teavm_dynamicClassPool[TEAVM_DYNAMIC_CLASS_POOL_CAPACITY];"),
                         ("TEAVM_OBJECT_CLASS* ptr = &teavm_dynamicClassPool[teavm_dynamicClassPoolSize++];", "TEAVM_OBJECT_CLASS* ptr = &teavm_dynamicClassPool[teavm_dynamicClassPoolSize++].cls;"),
                         ("return &teavm_dynamicClassPool[index].parent;", "return &teavm_dynamicClassPool[index].cls.parent;")])


def _run(cmd, what, prog, cwd=None, timeout=1800):
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    tail = []
    for line in p.stdout:
        tail = (tail + [line.rstrip()])[-40:]
        if prog.cancel.is_set():
            p.kill()
    p.wait(timeout)
    if p.returncode != 0:
        raise RuntimeError(f"{what}:\n" + "\n".join(tail[-15:]))
    return tail


def _stamp(jars, lang):
    h = hashlib.sha1(f"{lang}|{TEAVM_VERSION}".encode())
    for f in [*jars, *(facade_jar(p) for p in FACADE), Path(__file__)]:
        h.update(f.name.encode())
        h.update(hashlib.sha1(f.read_bytes()).digest())
    return h.hexdigest()


def prepare_ahead(inst, java, lang, prog):
    """-> the translated module (made again only when a mod, the facade or the language changes)."""
    used = [j for j, _m, _n, _note, ok in mods(inst) if ok]
    out = out_dir(inst)
    wasm, stamp = out / "mods.wasm", out / "mods.stamp"
    want = _stamp(used, lang)
    if wasm.exists() and stamp.exists() and stamp.read_text().strip() == want:
        return wasm
    cc = clang()
    if not cc:
        raise RuntimeError(_tr("Translating Java mods needs clang (with WebAssembly): install it, or pick \"in real time\"."))
    libs = loader_libs(prog)
    tv = teavm(prog)
    sysroot, rt = wasi(prog)
    b = out / "build"
    shutil.rmtree(b, ignore_errors=True)
    b.mkdir(parents=True)
    folder = b / "run"
    used = check(inst, java, libs, prog, folder, ["-Dmixin.debug.export=true"])
    if not used:
        raise RuntimeError(_tr("None of the Java mods loaded: {}").format("; ".join(f"{n}: {note}" for _j, _m, n, note, _ok in mods(inst) if note)))
    want = _stamp(used, lang)
    if wasm.exists() and stamp.exists() and stamp.read_text().strip() == want:
        shutil.rmtree(b, ignore_errors=True)
        return wasm
    classes = b / "classes"
    classes.mkdir()
    for part in FACADE:
        _extract(facade_jar(part), classes, lambda n: n.endswith(".class"))
    for j in used:
        _extract(j, classes, lambda n: n.endswith(".class") and not n.startswith("META-INF/"))
    mixin = next(lib for lib in libs if lib.name == MIXIN_JAR)
    _extract(mixin, classes, lambda n: n.startswith("org/spongepowered/asm/mixin/injection/callback/") and n.endswith(".class"))
    mixed = folder / ".mixin.out" / "class"
    if mixed.is_dir():
        shutil.copytree(mixed, classes, dirs_exist_ok=True)
    stand = [facade_jar(s) for s in STAND_INS]
    ids, main, client = _entrypoints([*stand, *used])
    (classes / "net/minecraft/fusion/Start.class").write_bytes(start_class(_lang(used, lang), ids, main, client))
    prog.status(_tr("Translating the Java mods (TeaVM)…"))
    c = b / "c"
    _run([java, "-cp", os.pathsep.join([*map(str, tv), str(classes)]), "org.teavm.cli.TeaVMRunner", "-t", "C", "-O", "2",
          "--min-heap", "4", "--max-heap", "64", "-d", c, "net.minecraft.fusion.Start"], _tr("The translator (TeaVM) stopped"), prog, timeout=900)
    patch_c(c)
    inc = b / "include"
    inc.mkdir()
    shutil.copy2(ASSETS / "facade.h", inc / "facade.h")
    prog.status(_tr("Making WebAssembly (clang, a minute or two)…"))
    _run([cc, "--target=wasm32-wasip1", f"--sysroot={sysroot}", "-O2", "-w", f"-I{inc}", "-D_WASI_EMULATED_SIGNAL", "-D_WASI_EMULATED_PROCESS_CLOCKS",
          "-D_WASI_EMULATED_MMAN", "-nodefaultlibs", "-mllvm", "-wasm-enable-sjlj", "-mllvm", "-wasm-use-legacy-eh=false", "-o", b / "mods.wasm", "all.c",
          "-lsetjmp", "-lc", "-lm", "-lwasi-emulated-signal", "-lwasi-emulated-process-clocks", "-lwasi-emulated-mman", rt],
         _tr("clang stopped"), prog, cwd=c)
    (b / "mods.wasm").replace(wasm)
    stamp.write_text(want + "\n")
    shutil.rmtree(b, ignore_errors=True)
    return wasm


def _sha512(path):
    h = hashlib.sha512()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def asset_mods(inst):
    """Fusion mods (folders, for --dev-mod) that bring the used Java mods' own files (sprites, textures, language
    files) into the game: each takes the `assets/` of its jar from Fusion's jar store (game/jars), as FC does."""
    out = out_dir(inst) / "assets"
    shutil.rmtree(out, ignore_errors=True)
    store = inst.game_dir / "jars"
    folders = []
    for jar, mid, _name, _note, ok in mods(inst):
        if not ok or not mid:
            continue
        with zipfile.ZipFile(jar) as z:
            spaces = sorted({n.split("/")[1] for n in z.namelist() if n.startswith("assets/") and n.count("/") >= 2 and n.split("/")[1]})
            version = str(json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False).get("version", "0"))
        if not spaces:
            continue
        sha = _sha512(jar)
        store.mkdir(parents=True, exist_ok=True)
        if not (store / f"{sha}.jar").exists():
            shutil.copy2(jar, store / f"{sha}.jar")
        safe = re.sub(r"[^a-z0-9_]", "_", mid.lower())
        d = out / safe
        d.mkdir(parents=True)
        (d / "horizon-mod.toml").write_text("\n".join([
            f'id = "{safe}_java"', f'name = {json.dumps(mid + " (Java)")}', 'version = "0.0.0"', 'api = "0.2"', 'side = "client"', 'capabilities = ["registries"]',
            "", "[[jar]]", f"id = {json.dumps(mid)}", f"version = {json.dumps(version)}", f'sha512 = "{sha}"',
            "take = [" + ", ".join(json.dumps(f"assets/{n}") for n in spaces) + "]"]) + "\n")
        folders.append(d)
    return folders


def game_lang(inst):
    """The language the instance's game uses (options.txt), for the mods' own lines."""
    try:
        for line in (inst.game_dir / "options.txt").read_text(errors="replace").splitlines():
            if line.startswith("lang:"):
                return line[5:].strip() or "en_us"
    except OSError:
        pass
    return "en_us"


def env(inst, java, prog):
    """The variables that turn Fusion's Java bridge on for this instance ({} when it has no Java mods or the mode is off)."""
    mode = getattr(inst, "java_mods", "off")
    if mode not in ("ahead", "live") or not any(ok for *_x, ok in mods(inst)):
        return {}
    if not fusion_ok():
        raise RuntimeError(_tr("Java mods need Fusion {} or newer.").format(JAVA_NEEDED))
    lang = game_lang(inst)
    if mode == "live":
        return {"FUSION_JAVA_JVM": str(prepare_live(inst, java, prog)), "FUSION_JAVA_LANG": lang}
    return {"FUSION_JAVA_MOD": str(prepare_ahead(inst, java, lang, prog))}
