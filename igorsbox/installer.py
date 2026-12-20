"""Downloads game files, installs loaders and builds the launch command."""
import json
import os
import re
import shlex
import shutil
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import requests

from .i18n import _tr
from . import paths, sources, java as javamod, accounts as accmod
from .core import CP_SEP, NO_WINDOW, OS_NAME, get_json, download, rule_ok

VAR = re.compile(r"\$\{(\w+)\}")


@dataclass
class Plan:
    cmd: list
    cwd: Path
    env: dict = field(default_factory=dict)  # NAME=value written in the Java field: they are for the system, not for Java
    moved: list = field(default_factory=list)


ENV_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*")


def split_env(text):
    """'-Xss2M vblank_mode=0' -> (['-Xss2M'], {'vblank_mode': '0'}). Java would take NAME=value as the program to open and not start."""
    args, env = [], {}
    for a in shlex.split(text or ""):
        if ENV_WORD.fullmatch(a):
            k, v = a.split("=", 1)
            env[k] = v
        else:
            args.append(a)
    return args, env


def maven_path(name):
    ext = "jar"
    if "@" in name:
        name, ext = name.split("@")
    p = name.split(":")
    cls = f"-{p[3]}" if len(p) > 3 else ""
    return f"{p[0].replace('.', '/')}/{p[1]}/{p[2]}/{p[1]}-{p[2]}{cls}.{ext}"


def lib_key(name):
    p = name.split("@")[0].split(":")
    return ":".join(p[:2] + p[3:4])


def load_version_json(vid):
    f = paths.VERSIONS / vid / f"{vid}.json"
    if f.exists():
        return json.loads(f.read_text())
    entry = next((v for v in sources.minecraft_versions() if v["id"] == vid), None)
    if not entry:
        raise RuntimeError(_tr('Unknown Minecraft version: {}').format(vid))
    j = get_json(entry["url"], ttl=86400 * 30)
    if entry["source"] == "prism":
        j = sources.prism_to_mojang(j)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(j))
    return j


def merged(vid):
    j = load_version_json(vid)
    parent = j.get("inheritsFrom")
    if not parent:
        r = dict(j)
        r["_jar"] = j.get("jar", j["id"])
        return r
    base = merged(parent)
    r = dict(base)
    for k, v in j.items():
        if k not in ("libraries", "arguments", "inheritsFrom"):
            r[k] = v
    r["libraries"] = j.get("libraries", []) + base.get("libraries", [])
    if "arguments" in j or ("arguments" in base and "minecraftArguments" not in j):
        a, b = base.get("arguments", {}), j.get("arguments", {})
        r["arguments"] = {k: a.get(k, []) + b.get(k, []) for k in ("jvm", "game", "default-user-jvm") if k in a or k in b or k != "default-user-jvm"}
    else:
        r.pop("arguments", None)
    r["_jar"], r["id"] = base["_jar"], j["id"]
    return r


def lib_files(lib):
    """Return (main_artifact, native) tuples of (url, dest, sha1, size[, excludes])."""
    main = native = None
    dl = lib.get("downloads")
    if dl:
        a = dl.get("artifact")
        if a:
            main = (a.get("url", ""), paths.LIBS / (a.get("path") or maven_path(lib["name"])), a.get("sha1"), a.get("size"))
        nat = lib.get("natives", {}).get(OS_NAME)
        if nat:
            c = dl.get("classifiers", {}).get(nat.replace("${arch}", "64"))
            if c:
                excl = lib.get("extract", {}).get("exclude", ["META-INF/"])
                native = (c["url"], paths.LIBS / c["path"], c.get("sha1"), c.get("size"), excl)
    elif lib.get("natives"):  # old style: only the system's own jar exists, there is no main one
        nat = lib["natives"].get(OS_NAME)
        if nat:
            p = maven_path(f"{lib['name']}:{nat.replace('${arch}', '64')}")
            native = (lib.get("url", "https://libraries.minecraft.net/") + p, paths.LIBS / p, None, None, lib.get("extract", {}).get("exclude", ["META-INF/"]))
    else:
        p = maven_path(lib["name"])
        main = (lib.get("url", "https://libraries.minecraft.net/") + p, paths.LIBS / p, lib.get("sha1"), None)
    return main, native


def fetch_all(tasks, prog, label):
    tasks = [t for t in tasks if t[0]]
    prog.begin(label, len(tasks))

    def one(t):
        download(t[0], t[1], t[2], t[3], prog)
        prog.step()

    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, tasks))


def expand(items, ctx):
    out = []
    for it in items:
        if isinstance(it, str):
            vals = [it]
        else:
            if not rule_ok(it.get("rules")):
                continue
            vals = it["value"] if isinstance(it["value"], list) else [it["value"]]
        out += [VAR.sub(lambda m: str(ctx.get(m.group(1), m.group(0))), x) for x in vals]
    return out


def run_installer(kind, inst, java, prog):
    root = paths.DATA
    lp = root / "launcher_profiles.json"
    if not lp.exists():
        lp.write_text('{"profiles":{},"version":3}')
    if kind == "forge":
        full = inst.loader_version
        url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{full}/forge-{full}-installer.jar"
        token = full.split("-")[1] if "-" in full else full
    else:
        url, token = sources.neo_installer(inst.loader_version), inst.loader_version
    jar = paths.CACHE / "installers" / Path(url).name
    prog.status(_tr('Downloading {} installer…').format(sources.LOADERS[kind]))
    download(url, jar, prog=prog)
    paths.VERSIONS.mkdir(parents=True, exist_ok=True)
    if kind == "forge":
        vid = install_old_forge(jar, inst.mc)
        if vid:
            return vid
    first = kind == "neoforge" and sources.neo_first(inst.loader_version)
    if first:  # it installs as "1.20.1-forge-47.1.x", the same name real Forge uses: keep that one safe and rename ours
        build = inst.loader_version.split("-", 1)[1]
        given, ours = paths.VERSIONS / f"1.20.1-forge-{build}", f"1.20.1-neoforge-{build}"
        aside = given.with_name(given.name + ".forge-aside")
        if aside.exists() and not given.exists():  # interrupted last time
            aside.rename(given)
        if given.exists():
            given.rename(aside)
        try:
            run_jar(kind, java, jar, root, prog)
            j = json.loads((given / f"{given.name}.json").read_text())
            j["id"] = ours
            (paths.VERSIONS / ours).mkdir(exist_ok=True)
            (paths.VERSIONS / ours / f"{ours}.json").write_text(json.dumps(j))
            return ours
        finally:
            shutil.rmtree(given, ignore_errors=True)
            if aside.exists():
                aside.rename(given)
    before = set(os.listdir(paths.VERSIONS))
    run_jar(kind, java, jar, root, prog)
    after = set(os.listdir(paths.VERSIONS))
    for pool in (after - before, after):
        for name in sorted(pool):
            if kind in name.lower() and token in name and (paths.VERSIONS / name / f"{name}.json").exists():
                return name
    raise RuntimeError(_tr('The installer finished but no version was created.'))


def install_old_forge(jar, mc):
    """Forge installers up to 1.12.2 have no command line mode, but carry the finished version file. Returns its id, None for a newer installer."""
    with zipfile.ZipFile(jar) as z:
        prof = json.loads(z.read("install_profile.json"))
        v = prof.get("versionInfo")
        if not v:
            return None
        name = prof["install"]["path"]
        lib = paths.LIBS / maven_path(name)
        lib.parent.mkdir(parents=True, exist_ok=True)
        lib.write_bytes(z.read(prof["install"]["filePath"]))
    v["inheritsFrom"] = v.get("inheritsFrom") or mc  # the oldest ones repeat the whole game instead
    for x in v["libraries"]:
        if x.get("url"):
            x["url"] = x["url"].replace("http://files.minecraftforge.net/maven/", "https://maven.minecraftforge.net/").replace("http://", "https://")
        if x["name"] == name:
            x["url"] = ""  # unpacked above, there is nothing to download
    f = paths.VERSIONS / v["id"] / f"{v['id']}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(v))
    return v["id"]


JAVA_FIXER = ("https://maven.minecraftforge.net/net/minecraftforge/lex/legacyjavafixer/1.0/legacyjavafixer-1.0.jar", "a11b502bef19f49bfc199722b94da5f3d7b470a8")


def needs_java_fixer(kind, mc, lv):
    """Forge for 1.7.2, and for 1.7.10 before build 1291, stops on Java 8 without Forge's own LegacyJavaFixer."""
    if kind != "forge" or mc not in ("1.7.2", "1.7.10"):
        return False
    m = re.match(r"[\d.]+-\d+\.\d+\.\d+\.(\d+)", lv)
    return mc == "1.7.2" or bool(m and int(m.group(1)) < 1291)


def old_forge_args(kind, mc):
    """Forge 1.6 and 1.7.2 do not accept the old signature of Minecraft's jar on today's Java (the download was already checked)."""
    return ["-Dfml.ignoreInvalidMinecraftCertificates=true"] if kind == "forge" and (mc.startswith("1.6") or mc == "1.7.2") else []


def add_java_fixer(kind, mc, lv, folder, prog):
    if needs_java_fixer(kind, mc, lv):
        url, sha = JAVA_FIXER
        download(url, Path(folder) / "mods" / Path(url).name, sha, prog=prog)


def run_jar(kind, java, jar, root, prog):
    prog.status(_tr('Running {} installer (this can take a minute)…').format(sources.LOADERS[kind]))
    p = subprocess.run([java, "-jar", str(jar), "--installClient", str(root)],
                       capture_output=True, text=True, cwd=str(root), creationflags=NO_WINDOW)
    if p.returncode != 0:
        tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-12:])
        raise RuntimeError(_tr('{} installer failed:\n{}').format(sources.LOADERS[kind], tail))


def ensure_loader(inst, java, prog):
    k = inst.loader
    if k == "vanilla":
        return inst.mc
    if inst.version_id and (paths.VERSIONS / inst.version_id / f"{inst.version_id}.json").exists():
        return inst.version_id
    if k in sources.META:
        base = sources.META[k]
        prog.status(_tr('Installing {} {}…').format(sources.LOADERS[k], inst.loader_version))
        try:
            j = get_json(f"{base}/versions/loader/{inst.mc}/{inst.loader_version}/profile/json")
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code != 404:
                raise
            raise RuntimeError(_tr("{} {} is not available for Minecraft {} yet. Use “Change version” in the instance and choose another one.").format(sources.LOADERS[k], inst.loader_version, inst.mc)) from None
        vid = j["id"]
        f = paths.VERSIONS / vid / f"{vid}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(j))
    else:
        vid = run_installer(k, inst, java, prog)
    inst.version_id = vid
    inst.save()
    return vid


def quick_args(inst, v, settings):
    """Extra game arguments: fullscreen, quick-join and user-supplied arguments."""
    extra = []
    if inst.fullscreen or settings["fullscreen"]:
        extra.append("--fullscreen")
    modern = any(isinstance(a, dict) and any("quickPlay" in str(x) for x in (a.get("value"),))
                 for a in (v.get("arguments") or {}).get("game", []))
    if inst.join_server:
        host, _, port = inst.join_server.partition(":")
        if modern:
            extra += ["--quickPlayMultiplayer", inst.join_server]
        else:
            extra += ["--server", host] + (["--port", port] if port else [])
    elif inst.join_world and modern:
        extra += ["--quickPlaySingleplayer", inst.join_world]
    for src in (settings["game_args"], inst.game_args):
        if src:
            extra += shlex.split(src, posix=not paths.IS_WIN)
    return extra


def ignore_jar(arg, jar_name):
    """Forge/NeoForge start through BootstrapLauncher, which builds modules from every classpath jar except the ones named
    in -DignoreList. That list holds `${version_name}.jar` (the name of the loader's own version), but the vanilla client jar
    on our classpath has the base version's name (for example 1.20.1.jar). Left alone it becomes a second "minecraft" module
    and the game dies with "Module minecraft contains package ...". Adding the real jar name fixes it."""
    if not arg.startswith("-DignoreList="):
        return arg
    names = arg.split("=", 1)[1].split(",")
    return arg if jar_name in names else arg + "," + jar_name


def prepare(inst, acct, settings, prog):
    prog.status(_tr('Reading version data…'))
    base = load_version_json(inst.mc)
    major = (base.get("javaVersion") or {}).get("majorVersion", 8)
    java = javamod.ensure_java(inst.java_path or settings["java_path"], major, prog, auto=bool(settings["auto_java"]))
    vid = ensure_loader(inst, java, prog)
    v = merged(vid)
    jar_id = v["_jar"]
    cl = load_version_json(jar_id)["downloads"]["client"]
    jar = paths.VERSIONS / jar_id / f"{jar_id}.jar"
    tasks = [(cl["url"], jar, cl.get("sha1"), cl.get("size"))]
    cp, natives, seen = [], [], set()
    for lib in v["libraries"]:
        if not rule_ok(lib.get("rules")):
            continue
        key = lib_key(lib["name"])
        if key in seen:
            continue
        seen.add(key)
        main, nat = lib_files(lib)
        if main:
            tasks.append(main)
            cp.append(str(main[1]))
        if nat:
            tasks.append(nat[:4])
            natives.append((nat[1], nat[4]))
    ai = v["assetIndex"]
    idx_file = paths.ASSETS / "indexes" / f"{ai['id']}.json"
    download(ai["url"], idx_file, ai.get("sha1"), ai.get("size"), prog)
    idx = json.loads(idx_file.read_text())
    objs = idx["objects"]
    hashes = {o["hash"]: o["size"] for o in objs.values()}
    tasks += [(f"https://resources.download.minecraft.net/{h[:2]}/{h}", paths.ASSETS / "objects" / h[:2] / h, h, s)
              for h, s in hashes.items()]
    logarg = ""
    lg = (v.get("logging") or {}).get("client")
    if lg:
        lf = paths.ASSETS / "log_configs" / lg["file"]["id"]
        tasks.append((lg["file"]["url"], lf, lg["file"].get("sha1"), lg["file"].get("size")))
        logarg = lg["argument"].replace("${path}", str(lf))
    fetch_all(tasks, prog, _tr('Downloading game files…'))

    game_dir = inst.game_dir
    game_dir.mkdir(parents=True, exist_ok=True)
    add_java_fixer(inst.loader, inst.mc, inst.loader_version, game_dir, prog)
    game_assets = paths.ASSETS
    if idx.get("map_to_resources") or idx.get("virtual"):
        game_assets = game_dir / "resources" if idx.get("map_to_resources") else paths.ASSETS / "virtual" / ai["id"]
        for name, o in objs.items():
            dst = game_assets / name
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(paths.ASSETS / "objects" / o["hash"][:2] / o["hash"], dst)

    nd = inst.dir / "natives"
    shutil.rmtree(nd, ignore_errors=True)
    nd.mkdir(parents=True)
    for dest, excl in natives:
        with zipfile.ZipFile(dest) as z:
            for n in z.namelist():
                if not n.endswith("/") and not any(n.startswith(e) for e in excl):
                    z.extract(n, nd)

    acct = accmod.ensure_fresh(acct, accmod.client_id(settings))
    cp.append(str(jar))
    ctx = {"auth_player_name": acct.name, "auth_uuid": acct.uuid, "auth_access_token": acct.access or "0",
           "auth_session": f"token:{acct.access}:{acct.uuid}", "auth_xuid": "0", "clientid": "",
           "user_type": "msa" if acct.kind == "msa" else "legacy", "user_properties": "{}",
           "version_name": vid, "version_type": v.get("type", "release"), "game_directory": str(game_dir),
           "assets_root": str(paths.ASSETS), "assets_index_name": ai["id"], "game_assets": str(game_assets),
           "natives_directory": str(nd), "launcher_name": "IgorsBox", "launcher_version": "1.0",
           "classpath": CP_SEP.join(cp), "library_directory": str(paths.LIBS), "classpath_separator": CP_SEP,
           "resolution_width": str(inst.win_w or settings["win_w"] or 854),
           "resolution_height": str(inst.win_h or settings["win_h"] or 480),
           "quickPlayPath": "", "quickPlaySingleplayer": "", "quickPlayMultiplayer": "", "quickPlayRealms": ""}
    if "arguments" in v:
        jvm, game = expand(v["arguments"].get("jvm", []), ctx), expand(v["arguments"].get("game", []), ctx)
        jvm = [ignore_jar(a, jar.name) for a in jvm]
    else:
        jvm = [f"-Djava.library.path={nd}", "-cp", ctx["classpath"]]
        game = expand(v.get("minecraftArguments", "").split(), ctx)
    game += quick_args(inst, v, settings)
    mn = inst.min_mem or settings["min_mem"]
    mx = inst.max_mem or settings["max_mem"]
    a1, e1 = split_env(settings["jvm_args"])
    a2, e2 = split_env(inst.jvm_args)
    extra, env = a1 + a2, {**e1, **e2}
    if settings["java_tune"]:
        from . import tune
        extra = tune.java_args(v, javamod.java_major(java), extra, mx) + extra
    cmd = [java, f"-Xms{mn}M", f"-Xmx{mx}M", *old_forge_args(inst.loader, inst.mc), *extra, *jvm, *([logarg] if logarg else []), v["mainClass"], *game]
    return Plan(cmd, game_dir, env, [f"{k}={v}" for k, v in env.items()])
