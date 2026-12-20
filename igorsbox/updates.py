"""New versions of Igor's Box: reads the latest GitHub release, downloads its package and checks it (no Qt).

Only one plain GET to GitHub is made; nothing about the person or the computer is sent. Nothing is installed without asking."""
import hashlib
import re
from pathlib import Path

from .i18n import _tr
from . import __version__, paths
from .core import S, download

REPO = "IgorOGamer1873/igorsbox"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
SITE = "https://igorogamer1873.github.io/igorsbox/"


def vkey(v):
    """Sortable key: "v2.10.0" > "2.9.1"."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v).split("-")[0])[:4]) or (0,)


def asset_name():
    return "igorsbox-windows.zip" if paths.IS_WIN else "igorsbox.tar.gz"


def parse(data):
    """GitHub's release JSON -> {version, url, notes, asset, sums}."""
    assets = {a["name"]: a for a in data.get("assets", [])}
    a = assets.get(asset_name())
    return {"version": str(data.get("tag_name", "")).lstrip("v"), "title": str(data.get("name") or "")[:80], "url": data.get("html_url", SITE), "notes": data.get("body") or "",
            "asset": {"name": a["name"], "url": a["browser_download_url"], "size": a.get("size")} if a else None,
            "sha256": (a or {}).get("digest", "").removeprefix("sha256:") if a and a.get("digest") else "",
            "sums_url": assets["SHA256SUMS"]["browser_download_url"] if "SHA256SUMS" in assets else ""}


def latest():
    r = S.get(API, timeout=15, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return parse(r.json())


def is_newer(info, current=__version__):
    return vkey(info.get("version", "0")) > vkey(current)


def expected_sha256(info):
    if info.get("sha256"):
        return info["sha256"].lower()
    if info.get("sums_url"):
        r = S.get(info["sums_url"], timeout=15)
        r.raise_for_status()
        for line in r.text.splitlines():
            m = re.match(r"([0-9a-fA-F]{64})\s+\*?(\S+)$", line.strip())
            if m and m.group(2) == info["asset"]["name"]:
                return m.group(1).lower()
    return ""


def fetch(info, prog=None):
    """Download the package of this release and verify it. Returns its path; a file that does not match is deleted."""
    a = info.get("asset")
    if not a:
        raise RuntimeError(_tr("This release has no package for your system yet."))
    want = expected_sha256(info)
    if not want:
        raise RuntimeError(_tr("This release has no checksum, so it was not downloaded."))
    ver = re.sub(r"[^0-9A-Za-z.\-]", "", info["version"]) or "new"
    dst = paths.CACHE / "updates" / ver / a["name"]
    if prog:
        prog.status(_tr("Downloading Igor's Box {}…").format(info["version"]))
    download(a["url"], dst, None, a.get("size"), prog)
    if hashlib.sha256(dst.read_bytes()).hexdigest() != want:
        dst.unlink(missing_ok=True)
        raise RuntimeError(_tr("The downloaded update is damaged (wrong checksum). Try again."))
    return dst


def updater_script():
    return paths.INSTALL_DIR / "update.ps1" if paths.IS_WIN else Path.home() / ".local/bin/igorsbox-update"


def method(here=None):
    """How this copy can be updated: pacman (system package), script (installed for the user) or source (just a folder)."""
    here = str(Path(here or __file__).resolve())
    if not paths.IS_WIN and here.startswith("/usr/"):
        return "pacman"
    try:
        inside = Path(here).is_relative_to(paths.INSTALL_DIR.resolve())
    except OSError:
        inside = False
    return "script" if inside and updater_script().exists() else "source"
