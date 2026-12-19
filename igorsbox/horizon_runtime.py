"""Fetch and drive the OFFICIAL Horizon launcher (github.com/horizon-rust/horizon).

Igor's Box never downloads Horizon game builds itself and never touches Horizon's signing, account or
registration checks: it downloads the official launcher once (verified against the release's SHA256SUMS)
and calls its documented CLI (`versions`, `install`, `play`, `settings`).
"""
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import requests

from .i18n import _tr
from . import core, paths

REPO = "horizon-rust/horizon"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=40"
TAG_RE = re.compile(r"^v?\d[\w.\-]*$")


def home():
    return paths.DATA / "horizon-launcher"


def asset_name():
    """Launcher archive for this platform (the game itself is x86-64 Linux/Windows only)."""
    return "horizon-launcher-windows-x64.zip" if paths.IS_WIN else "horizon-launcher-linux-x86_64.tar.gz"


def _exe_name():
    return "horizon-launcher.exe" if paths.IS_WIN else "horizon-launcher"


def managed_launcher():
    """The launcher Igor's Box itself downloaded, if any."""
    if home().exists():
        for p in sorted(home().rglob(_exe_name())):
            if p.is_file():
                return p
    return None


def detect_external(hint=""):
    """An already installed Horizon launcher: the saved path, PATH, then usual places."""
    cands = [Path(hint)] if hint else []
    w = shutil.which("horizon-launcher")
    if w:
        cands.append(Path(w))
    h = Path.home()
    if paths.IS_WIN:
        loc = Path(os.environ.get("LOCALAPPDATA") or h / "AppData" / "Local")
        cands += [loc / _tr('Programs') / d / _exe_name() for d in ("Horizon", "horizon", _tr('Horizon Launcher'), "horizon-launcher")]
    else:
        cands += [h / ".local/bin" / _exe_name(), h / _tr('Applications') / _exe_name(), Path("/usr/bin") / _exe_name(),
                  Path("/usr/local/bin") / _exe_name(), Path("/opt/horizon-launcher") / _exe_name(), Path("/opt/horizon") / _exe_name()]
    for c in cands:
        try:
            if c.is_file() and (paths.IS_WIN or os.access(c, os.X_OK)):
                return c
        except OSError:
            pass
    return None


_hint = ""


def set_hint(path):
    global _hint
    _hint = path or ""


def find_launcher():
    """Managed copy first, otherwise an installed one."""
    return managed_launcher() or detect_external(_hint)


def is_managed():
    return managed_launcher() is not None


def pick_release(releases):
    """First launcher@ release (newest first) that carries our archive and SHA256SUMS."""
    for r in releases:
        if not str(r.get("tag_name", "")).startswith("launcher@") or r.get("draft"):
            continue
        assets = {a["name"]: a["browser_download_url"] for a in r.get("assets", [])}
        if asset_name() in assets and "SHA256SUMS" in assets:
            return r["tag_name"], assets[asset_name()], assets["SHA256SUMS"]
    raise RuntimeError(_tr('No Horizon launcher release for this platform was found.'))


def parse_sums(text):
    out = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            out[parts[1].lstrip("*")] = parts[0].lower()
    return out


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def safe_extract(archive, dest):
    dest = Path(dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    def inside(name):
        t = (dest / name).resolve()
        return t == dest or dest in t.parents

    if str(archive).endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if not inside(n):
                    raise RuntimeError(_tr('Unsafe path in archive: {}').format(n))
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if not inside(m.name) or m.issym() or m.islnk() or m.isdev():
                    raise RuntimeError(_tr('Unsafe entry in archive: {}').format(m.name))
            t.extractall(dest)
    exe = managed_launcher()
    if exe and not paths.IS_WIN:
        exe.chmod(exe.stat().st_mode | 0o111)


def install_launcher(prog=None, session=None):
    """Download the official launcher into Igor's Box's own folder. Returns (tag, exe)."""
    s = session or requests
    r = s.get(API, timeout=30)
    r.raise_for_status()
    tag, url, sums_url = pick_release(r.json())
    sums = parse_sums(s.get(sums_url, timeout=30).text)
    want = sums.get(asset_name())
    if not want:
        raise RuntimeError(_tr('SHA256SUMS does not list the launcher archive; not installing.'))
    tmp = paths.CACHE / "horizon" / asset_name()
    tmp.parent.mkdir(parents=True, exist_ok=True)
    core.download(url, tmp, prog=prog)
    if sha256_file(tmp) != want:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(_tr('Checksum mismatch for the Horizon launcher download; it was discarded.'))
    safe_extract(tmp, home())
    tmp.unlink(missing_ok=True)
    exe = managed_launcher()
    if not exe:
        raise RuntimeError(_tr('The archive did not contain horizon-launcher.'))
    return tag, exe


def run(args, timeout=600):
    exe = find_launcher()
    if not exe:
        raise RuntimeError(_tr('The Horizon launcher is not installed yet.'))
    p = subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=timeout, cwd=str(exe.parent))
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip() or _tr('horizon-launcher exited with {}').format(p.returncode))
    return p.stdout


def list_versions(installed=False):
    out = run(["versions", *(["--installed"] if installed else [])], timeout=60)
    return [l.strip() for l in out.splitlines() if l.strip()]


def install_version(tag):
    if tag != "latest" and not TAG_RE.match(tag):
        raise ValueError(_tr('Invalid version tag'))
    return run(["install", tag])


# Igor's Box profile: only settings the launcher documents. Keeps disk use low for people who never
# open Horizon's own window. Account sign-in and the first game preparation stay in Horizon itself.
PROFILE = [("prune-old-versions", "on"), ("keep-versions", "2"), ("while-playing", "minimize")]


def apply_profile():
    for k, v in PROFILE:
        run(["settings", k, v], timeout=60)


def play_command(server=None, world=None, instance=None, version=None):
    exe = find_launcher()
    if not exe:
        raise RuntimeError(_tr('The Horizon launcher is not installed yet.'))
    cmd = [str(exe), "play"]
    if server:
        cmd += ["--server", server]
    if world:
        cmd += ["--world", world]
    if instance:
        cmd += ["--instance", instance]
    if version:
        cmd += ["--version", version]
    return cmd


def open_launcher_window():
    exe = find_launcher()
    if not exe:
        raise RuntimeError(_tr('The Horizon launcher is not installed yet.'))
    return subprocess.Popen([str(exe)], cwd=str(exe.parent), start_new_session=not paths.IS_WIN)


def play(**kw):
    return subprocess.Popen(play_command(**kw), cwd=str(find_launcher().parent), start_new_session=not paths.IS_WIN)


NAME_RE = re.compile(r"^[\w][\w .\-]{0,39}$")


def list_instances():
    """Raw lines of `instance list` (format is the launcher's own; '*' marks the selected one)."""
    return [l.rstrip() for l in run(["instance", "list"], timeout=60).splitlines() if l.strip()]


def create_instance(name):
    name = name.strip()
    if not NAME_RE.match(name):
        raise ValueError(_tr('Use 1-40 letters, digits, spaces, dots, dashes or underscores.'))
    return run(["instance", "create", name], timeout=120)


def remove_version(tag):
    if not TAG_RE.match(tag):
        raise ValueError(_tr('Invalid version tag'))
    return run(["remove", tag], timeout=300)


def remove_managed_launcher():
    """Delete only the launcher program Igor's Box downloaded. Never touches an external install,
    and not Horizon's own data (worlds, builds): remove builds first with remove_version()."""
    h = home().resolve()
    if paths.DATA.resolve() not in h.parents:
        raise RuntimeError(_tr("Refusing to delete outside Igor's Box's data folder."))
    if not h.exists():
        raise RuntimeError(_tr("Igor's Box did not install a Horizon launcher."))
    shutil.rmtree(h)
