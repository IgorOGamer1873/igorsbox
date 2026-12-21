"""Fusion: Minecraft 26.4.1 in Rust (github.com/IgorOGamer1873/fusion), opened by Igor's Box (no Qt).

Igor's Box is its launcher: it downloads the release (SHA-256 checked), downloads the files of Minecraft 26.4.1
the usual way, lets Fusion's own tool turn them into its resources, and starts the game with the account of
Igor's Box. No file of Minecraft ever comes from Fusion. The worlds are in DATA/fusion/game and stay when
Fusion is removed or updated."""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
from pathlib import Path

from .i18n import _tr
from . import paths, java as javamod
from .core import S, NO_WINDOW, download, github_latest, limited, rule_ok

REPO = "IgorOGamer1873/fusion"
MC = "26.4.1"
ASSET = "linux-x86_64.tar.gz"


def home():
    return paths.DATA / "fusion"


def app():
    return home() / "app"


def resources():
    return home() / "resources"


def game():
    return home() / "game"


def why_not():
    """"" when Fusion can run on this computer, else the reason."""
    if paths.IS_WIN or platform.system() != "Linux":
        return _tr("Fusion runs on Linux for now. A Windows version will come later.")
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return _tr("Fusion needs a 64-bit Intel or AMD processor for now.")
    return ""


def installed():
    """The version installed, or ""."""
    try:
        return (app() / "version.txt").read_text().strip() if (app() / "fusion").is_file() else ""
    except OSError:
        return ""


def latest():
    """(version, archive url, SHA256SUMS url) of the newest release."""
    r = S.get(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=20)
    try:
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        if not limited(e):
            raise
        # the API limits this connection for a while: github.com's own pages, and the file names every release uses
        tag = github_latest(REPO)[0]
        version, base = tag.lstrip("v"), f"https://github.com/{REPO}/releases/download/{tag}"
        return version, f"{base}/fusion-{version}-{ASSET}", f"{base}/SHA256SUMS"
    rel = r.json()
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    arc = next((n for n in assets if n.endswith(ASSET)), None)
    if not arc or "SHA256SUMS" not in assets:
        raise RuntimeError(_tr("The newest Fusion has no file for this computer yet."))
    return rel["tag_name"].lstrip("v"), assets[arc], assets["SHA256SUMS"]


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def extract(archive, dest):
    """The archive holds one folder (fusion/); its contents go in dest. No absolute paths, '..', links or devices."""
    dest = Path(dest)
    dest.mkdir(parents=True)
    root = dest.resolve()
    with tarfile.open(archive) as t:
        members = []
        for m in t.getmembers():
            parts = Path(m.name).parts
            if not parts or m.issym() or m.islnk() or m.isdev() or Path(m.name).is_absolute() or ".." in parts:
                raise RuntimeError(_tr('Unsafe entry in archive: {}').format(m.name))
            if len(parts) == 1:
                continue
            m.name = str(Path(*parts[1:]))
            if not (root / m.name).resolve().is_relative_to(root):
                raise RuntimeError(_tr('Unsafe entry in archive: {}').format(m.name))
            members.append(m)
        t.extractall(dest, members=members, filter="tar" if hasattr(tarfile, "tar_filter") else None)


def install(prog):
    """Downloads the newest Fusion if it is not the one installed. -> the version."""
    prog.status(_tr("Looking for the newest Fusion…"))
    version, url, sums_url = latest()
    if installed() == version:
        return version
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    sums = S.get(sums_url, timeout=20)
    sums.raise_for_status()
    want = next((line.split()[0].lower() for line in sums.text.splitlines() if line.strip().endswith(url.rsplit("/", 1)[1])), "")
    if not want:
        raise RuntimeError(_tr("The release of Fusion has no checksum for its file."))
    arc = h / "download.tar.gz"
    arc.unlink(missing_ok=True)
    prog.status(_tr("Downloading Fusion {}…").format(version))
    download(url, arc, prog=prog)
    if sha256(arc) != want:
        arc.unlink(missing_ok=True)
        raise RuntimeError(_tr("The downloaded Fusion is damaged (wrong checksum). Try again."))
    new, old = h / "app.new", h / "app.old"
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    prog.status(_tr("Unpacking Fusion…"))
    extract(arc, new)
    arc.unlink(missing_ok=True)
    (new / "version.txt").write_text(version + "\n")
    if app().exists():
        app().rename(old)
    new.rename(app())
    shutil.rmtree(old, ignore_errors=True)
    return version


def prepared():
    """True when the resources fit the installed Fusion."""
    tool = app() / "fusion-prepare"
    if not tool.is_file() or not resources().is_dir():
        return False
    r = subprocess.run([str(tool), "--check", "--root", str(app()), "--output", str(resources())],
                       capture_output=True, timeout=120, creationflags=NO_WINDOW)
    return r.returncode == 0


def _minecraft(prog):
    """The files of Minecraft 26.4.1 that Fusion's tool reads: version json, client jar, libraries, assets. -> version json"""
    from .installer import fetch_all, lib_files, load_version_json
    v = load_version_json(MC)
    cl = v["downloads"]["client"]
    tasks = [(cl["url"], paths.VERSIONS / MC / f"{MC}.jar", cl.get("sha1"), cl.get("size"))]
    for lib in v["libraries"]:
        if rule_ok(lib.get("rules")):
            main, nat = lib_files(lib)
            tasks += [t for t in (main, nat[:4] if nat else None) if t]
    ai = v["assetIndex"]
    idx_file = paths.ASSETS / "indexes" / f"{ai['id']}.json"
    download(ai["url"], idx_file, ai.get("sha1"), ai.get("size"), prog)
    objs = json.loads(idx_file.read_text())["objects"]
    tasks += [(f"https://resources.download.minecraft.net/{h[:2]}/{h}", paths.ASSETS / "objects" / h[:2] / h, h, s)
              for h, s in {o["hash"]: o["size"] for o in objs.values()}.items()]
    fetch_all(tasks, prog, _tr("Downloading Minecraft {}…").format(MC))
    return v


def prepare(settings, prog, log=print):
    """Makes Fusion's resources from Minecraft 26.4.1, once per version of Fusion. Takes a few minutes."""
    if prepared():
        return
    v = _minecraft(prog)
    java = javamod.ensure_java(settings["java_path"], 25, prog, auto=bool(settings["auto_java"]))
    srv = v["downloads"]["server"]
    jar = home() / "server.jar"
    download(srv["url"], jar, srv.get("sha1"), srv.get("size"), prog)
    prog.status(_tr("Preparing the game files of Fusion (a few minutes, only once)…"))
    env = {**os.environ, "JAVA_HOME": str(Path(java).resolve().parent.parent)}
    cmd = [str(app() / "fusion-prepare"), "--prepare", "--complete", "--root", str(app()), "--output", str(resources()),
           "--server-jar", str(jar), "--version-json", str(paths.VERSIONS / MC / f"{MC}.json"),
           "--client-jar", str(paths.VERSIONS / MC / f"{MC}.jar"), "--libraries-dir", str(paths.LIBS), "--assets-dir", str(paths.ASSETS)]
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", creationflags=NO_WINDOW)
    tail = []
    for line in p.stdout:
        tail = (tail + [line.rstrip()])[-30:]
        log(line.rstrip())
        if prog.cancel.is_set():
            p.kill()
    code = p.wait()
    jar.unlink(missing_ok=True)
    shutil.rmtree(app() / ".local", ignore_errors=True)
    prog.check()
    if code != 0:
        raise RuntimeError(_tr("Fusion could not prepare its files:") + "\n" + "\n".join(tail[-8:]))


def session(acct):
    """The account for the game: JSON for --session-stdin (Microsoft), or None (offline)."""
    if acct is None or acct.kind != "msa":
        return None
    return json.dumps({"name": acct.name, "uuid": acct.uuid, "access_token": acct.access, "user_type": "msa"})


def command(acct, game_dir=None):
    """(command, text for its stdin or None). game_dir: the folder of a Fusion instance (worlds, settings, mods)."""
    g = Path(game_dir) if game_dir else game()
    g.mkdir(parents=True, exist_ok=True)
    cmd = [str(app() / "fusion"), "--resources", str(resources()), "--game-dir", str(g), "--home", str(g)]
    s = session(acct)
    if s:
        return cmd + ["--session-stdin"], s
    return cmd + (["--name", acct.name] if acct else []), None


def remove():
    """Takes away the program and its prepared files. The worlds and settings in game/ stay."""
    for d in (app(), resources(), home() / "app.new", home() / "app.old"):
        shutil.rmtree(d, ignore_errors=True)
