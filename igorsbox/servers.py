"""Local Minecraft servers: create, configure and launch (no Qt)."""
import json
import os
import re
import zipfile
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, asdict, field, fields
from pathlib import Path

from .i18n import _tr
from . import paths, sources, installer, java as javamod
from .core import NO_WINDOW, download, get_json

SERVERS = paths.DATA / "servers"
KINDS = {"vanilla": "Vanilla", "paper": "Paper", "fabric": "Fabric", "forge": "Forge", "neoforge": "NeoForge", "legacy-fabric": "Legacy Fabric"}
EULA_URL = "https://aka.ms/MinecraftEULA"
PAPER = "https://fill.papermc.io/v3/projects/paper"  # the old api.papermc.io/v2 was shut down


@dataclass
class Server:
    id: str
    name: str
    kind: str
    mc: str
    loader_version: str = ""
    port: int = 25565
    min_mem: int = 1024
    max_mem: int = 2048
    java_path: str = ""
    java_major: int = 21
    launch: list = field(default_factory=list)  # arguments after "java -Xms -Xmx" and before "nogui"
    created: float = 0.0
    tuned: bool = False  # the arguments of Java made for servers

    @property
    def dir(self):
        return SERVERS / self.id

    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "igorsbox-server.json").write_text(json.dumps(asdict(self), indent=2))

    def delete(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def props(self):
        return read_props(self.dir / "server.properties")

    def world_dir(self):
        return self.dir / (self.props().get("level-name") or "world")

    def datapacks_dir(self):
        return self.world_dir() / "datapacks"

    def list_datapacks(self):
        d = self.datapacks_dir()
        if not d.is_dir():
            return []
        return [p for p in sorted(d.iterdir()) if (p.is_dir() and (p / "pack.mcmeta").exists()) or p.suffix == ".zip"]

    def eula_ok(self):
        try:
            return re.search(r"^\s*eula\s*=\s*true\s*$", (self.dir / "eula.txt").read_text(), re.M | re.I) is not None
        except OSError:
            return False

    def command(self, java):
        from . import tune
        fast = tune.server_args(self.max_mem, self.java_major) if self.tuned else []
        return [java, f"-Xms{min(self.min_mem, self.max_mem)}M", f"-Xmx{self.max_mem}M", *fast, *self.launch, "nogui"]


def accept_eula(srv):
    """Only call this after the person explicitly agreed to the Minecraft EULA."""
    srv.dir.mkdir(parents=True, exist_ok=True)
    (srv.dir / "eula.txt").write_text(f"# You agreed to the Minecraft EULA ({EULA_URL}) in Igor's Box\neula=true\n")


def list_servers():
    out, names = [], {f.name for f in fields(Server)}
    if SERVERS.exists():
        for d in sorted(SERVERS.iterdir()):
            try:
                data = json.loads((d / "igorsbox-server.json").read_text())
                out.append(Server(**{k: v for k, v in data.items() if k in names}))
            except Exception:  # noqa: BLE001
                continue
    return out


def create(name, kind, mc, loader_version="", port=25565, max_mem=2048):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "server"
    sid, n = base, 1
    while (SERVERS / sid).exists():
        n += 1
        sid = f"{base}-{n}"
    srv = Server(sid, name, kind, mc, loader_version, int(port), min(1024, int(max_mem)), int(max_mem), created=time.time(), tuned=True)
    srv.save()
    from . import feats
    feats.mark("first_server")
    return srv


# ---------- server.properties ----------
def read_props(path):
    out = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def write_props(path, updates):
    """Change/add keys while keeping the file's comments and order."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    todo = dict(updates)
    for i, line in enumerate(lines):
        k = line.partition("=")[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and k in todo:
            lines[i] = f"{k}={todo.pop(k)}"
    lines += [f"{k}={v}" for k, v in todo.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------- where to download from ----------
def _vkey(v):
    return tuple(int(x) for x in v.split("."))


def paper_versions():
    d = get_json(PAPER, ttl=300)
    flat = []

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            flat.append(x)

    walk(d.get("versions", []))
    return sorted({v for v in flat if re.fullmatch(r"\d+(\.\d+)+", v)}, key=_vkey, reverse=True)


def paper_latest(mc):
    """-> (build number, {name, url, checksums...})"""
    b = get_json(f"{PAPER}/versions/{mc}/builds/latest")
    dl = b.get("downloads", {})
    pick = dl.get("server:default") or next((x for x in dl.values() if str(x.get("url", "")).endswith(".jar")), None)
    if not pick:
        raise RuntimeError(_tr('Paper has no download for Minecraft {} yet.').format(mc))
    return b.get("id"), pick


def detect_launch(d):
    """How to start a Forge/NeoForge server after its installer ran."""
    d = Path(d)
    (d / "user_jvm_args.txt").touch(exist_ok=True)
    args = sorted(d.glob("libraries/**/" + ("win_args.txt" if paths.IS_WIN else "unix_args.txt")))
    if args:
        return ["@user_jvm_args.txt", "@" + args[0].relative_to(d).as_posix()]
    # old Forge: its jar loads minecraft_server.X.jar, which is bigger but is plain Minecraft without mods
    jars = [j for j in d.glob("*.jar") if "installer" not in j.name and not j.name.startswith("minecraft_server")]
    if jars:
        return ["-jar", max(jars, key=lambda j: j.stat().st_size).name]
    raise RuntimeError(_tr('The installer finished but no server launcher was found.'))


def fix_launch(srv):
    """Up to 2.6.1 old Forge servers were started through minecraft_server.X.jar, so no mod was loaded."""
    if srv.kind == "forge" and any(Path(a).name.startswith("minecraft_server") for a in srv.launch):
        srv.launch = installer.old_forge_args(srv.kind, srv.mc) + detect_launch(srv.dir)
        srv.save()
        return True
    return False


# white-list: new versions of Minecraft turn it on when the file does not say
DEFAULT_PROPS = {"online-mode": "true", "enable-command-block": "false", "white-list": "false"}


def install(srv, custom_java, prog):
    """Download/install the server software into its folder."""
    d = srv.dir
    d.mkdir(parents=True, exist_ok=True)
    prog.status(_tr('Reading version data…'))
    base = installer.load_version_json(srv.mc)
    srv.java_major = (base.get("javaVersion") or {}).get("majorVersion", 8)
    java = javamod.ensure_java(srv.java_path or custom_java, srv.java_major, prog)
    k = srv.kind
    if k == "vanilla":
        dl = (base.get("downloads") or {}).get("server")
        if not dl:
            raise RuntimeError(_tr('Minecraft {} has no official server download.').format(srv.mc))
        prog.status(_tr('Downloading Minecraft {} server…').format(srv.mc))
        download(dl["url"], d / "server.jar", dl.get("sha1"), dl.get("size"), prog)
        srv.launch = ["-jar", "server.jar"]
    elif k == "paper":
        prog.status(_tr('Finding the latest Paper build for {}…').format(srv.mc))
        build, pick = paper_latest(srv.mc)
        prog.status(_tr('Downloading Paper {} (build {})…').format(srv.mc, build))
        sha = (pick.get("checksums") or {}).get("sha256")
        _download_sha256(pick["url"], d / "server.jar", sha, prog)
        srv.launch, srv.loader_version = ["-jar", "server.jar"], str(build)
    elif k in ("fabric", "legacy-fabric"):
        meta = sources.META[k]
        inst = next((i["version"] for i in get_json(f"{meta}/versions/installer", ttl=3600) if i.get("stable", True)), None)
        if not inst:
            raise RuntimeError(_tr('Could not find the Fabric installer version.'))
        prog.status(_tr('Downloading Fabric server {}…').format(srv.mc))
        download(f"{meta}/versions/loader/{srv.mc}/{srv.loader_version}/{inst}/server/jar", d / "fabric-server-launch.jar", prog=prog)
        srv.launch = ["-jar", "fabric-server-launch.jar"]
    elif k in ("forge", "neoforge"):
        if k == "forge":
            full = srv.loader_version
            url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{full}/forge-{full}-installer.jar"
        else:
            url = sources.neo_installer(srv.loader_version)
        jar = paths.CACHE / "installers" / Path(url).name
        prog.status(_tr('Downloading the {} installer…').format(KINDS[k]))
        download(url, jar, prog=prog)
        prog.status(_tr('Installing {} server (this can take a few minutes)…').format(KINDS[k]))
        p = subprocess.run([java, "-jar", str(jar), "--installServer"], cwd=str(d), capture_output=True, text=True,
                           creationflags=NO_WINDOW)
        if p.returncode != 0:
            tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-12:])
            raise RuntimeError(_tr('{} installer failed:\n{}').format(KINDS[k], tail))
        srv.launch = detect_launch(d)
        srv.launch = installer.old_forge_args(k, srv.mc) + srv.launch
        installer.add_java_fixer(k, srv.mc, srv.loader_version, d, prog)
    else:
        raise RuntimeError(_tr('Unknown server software: {}').format(k))
    props = d / "server.properties"
    if not props.exists():
        write_props(props, {**DEFAULT_PROPS, "server-port": srv.port, "motd": _tr("{} - made with Igor's Box").format(srv.name)})
    srv.save()
    return java


def _download_sha256(url, dest, sha256, prog):
    import hashlib
    download(url, dest, None, None, prog)
    if sha256:
        h = hashlib.sha256(Path(dest).read_bytes()).hexdigest()
        if h != sha256:
            Path(dest).unlink(missing_ok=True)
            raise RuntimeError(_tr('The downloaded server file is corrupted (checksum mismatch). Try again.'))


# ---------- network info ----------
def port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if not paths.IS_WIN:  # like Java on Linux: a just-stopped server must not look "in use" (Windows: REUSEADDR would hide real conflicts)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the local interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------- backups ----------
def backups_dir(srv):
    return srv.dir / "backups"


def list_backups(srv):
    d = backups_dir(srv)
    return sorted(d.glob("*.zip"), key=lambda p: -p.stat().st_mtime) if d.is_dir() else []


def backup(srv, keep=5):
    """Zip the world folder into backups/. Returns the zip path (None when there is no world yet)."""
    w = srv.world_dir()
    if not w.is_dir():
        return None
    d = backups_dir(srv)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"{w.name}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    tmp = dst.with_name(dst.name + ".part")  # a copy cut in the middle must not look like a good one
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(w):
            for f in files:
                if f == "session.lock":
                    continue
                full = Path(root) / f
                try:
                    z.write(full, Path(w.name) / full.relative_to(w))
                except OSError:
                    pass  # a file changed while it was written; the rest is still valid
    tmp.replace(dst)
    for old in list_backups(srv)[max(1, int(keep)):]:
        old.unlink(missing_ok=True)
    return dst


def restore_backup(srv, zip_path):
    """Replace the world with a backup. The server must be stopped. The old world is kept next to it."""
    w = srv.world_dir()
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        if not any(n.endswith("level.dat") for n in names):
            raise ValueError(_tr('This backup has no level.dat, so it does not look like a world.'))
        tmp = srv.dir / ".restore-tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        root = tmp.resolve()
        for n in names:
            t = (tmp / n).resolve()
            if root not in t.parents:
                raise ValueError(_tr('Unsafe path in backup: ') + n)
            t.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as a, open(t, "wb") as b:
                shutil.copyfileobj(a, b)
    src = next((p for p in tmp.iterdir() if (p / "level.dat").exists()), None)
    if src is None:
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError(_tr('Could not find the world inside the backup.'))
    if w.exists():
        w.rename(w.with_name(f"{w.name}.before-restore-{time.strftime('%Y%m%d-%H%M%S')}"))
    src.rename(w)
    shutil.rmtree(tmp, ignore_errors=True)


def rss_mb(pid):
    """Resident memory of a process in MB (None = unknown)."""
    if paths.IS_WIN:
        try:
            import psutil
            return psutil.Process(int(pid)).memory_info().rss // 1048576
        except Exception:  # noqa: BLE001
            return None
    try:
        for line in open(f"/proc/{int(pid)}/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def import_existing(folder, name, kind, mc, port=25565, max_mem=2048):
    """Copy an existing server folder into Igor's Box."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(_tr('Choose the server folder.'))
    srv = create(name, kind, mc, "", port, max_mem)
    shutil.copytree(folder, srv.dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("igorsbox-server.json", "session.lock"))
    try:
        srv.launch = detect_launch(srv.dir)
    except RuntimeError:
        shutil.rmtree(srv.dir, ignore_errors=True)
        raise RuntimeError(_tr('No server .jar found in that folder.'))
    try:
        srv.java_major = (installer.load_version_json(mc).get("javaVersion") or {}).get("majorVersion", 21)
    except Exception:  # noqa: BLE001
        pass
    p = read_props(srv.dir / "server.properties") if (srv.dir / "server.properties").exists() else {}
    srv.port = int(p.get("server-port", port) or port)
    srv.save()
    return srv
