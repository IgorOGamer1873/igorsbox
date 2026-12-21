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
from .core import download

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


def mods(inst):
    """[(jar, id, name, note, used)] of the instance's Java mods."""
    out = []
    d = mods_dir(inst)
    for jar in sorted(d.glob("*.jar")) if d.is_dir() else ():
        mid, name, env, err = read_mod(jar)
        note = err or (_tr("server only") if env == "server" else "")
        out.append((jar, mid, name, note, not note))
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
    return [java, "-XX:+UseSerialGC", "-Xmx256m", *extra, f"-Dfabric.gameJarPath={game}", "-cp", cp,
            "net.fabricmc.loader.impl.launch.knot.KnotClient", "--gameDir", str(folder)]


def prepare_live(inst, java, prog):
    """-> the file with the Java machine's command for Fusion's real-time mode."""
    used = [j for j, _m, _n, _note, ok in mods(inst) if ok]
    libs = loader_libs(prog)
    folder = out_dir(inst) / "live"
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
    prog.status(_tr("Applying the Java mods' mixins (Fabric Loader)…"))
    folder = b / "run"
    game = _run_dir(folder, used)
    log = _run(_knot_command(java, game, libs, folder, ["-Dmixin.debug.export=true"]), _tr("The Fabric Loader stopped"), prog, cwd=folder, timeout=600)
    bad = [line for line in log if re.search(r"\bERROR\b|Exception|Mixin apply .* failed", line)]
    if bad:
        raise RuntimeError(_tr("The Fabric Loader stopped") + ":\n" + "\n".join(bad[:10]))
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
