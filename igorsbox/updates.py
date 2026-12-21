"""New versions of Igor's Box: reads the latest GitHub release, downloads its package and checks it (no Qt).

Only one plain GET to GitHub is made; nothing about the person or the computer is sent. Nothing is installed without asking."""
import hashlib
import os
import re
import shutil
from pathlib import Path

from .i18n import _tr
from . import __version__, paths
from .core import S, download, github_latest, limited

REPO = "IgorOGamer1873/igorsbox"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
SITE = "https://igorogamer1873.github.io/igorsbox/"


def vkey(v):
    """Sortable key: "v2.10.0" > "2.9.1"."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v).split("-")[0])[:4]) or (0,)


def asset_name():
    if paths.BUNDLE:
        return {"exe": "IgorsBox-setup.exe", "appimage": "IgorsBox-x86_64.AppImage"}.get(paths.BUNDLE, "")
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
    try:
        r.raise_for_status()
    except Exception as e:  # noqa: BLE001
        if not limited(e):
            raise
        return from_site()
    return parse(r.json())


def from_site():
    """The same as `parse`, from github.com's pages, for when the API limits this connection. Without the notes."""
    tag, title = github_latest(REPO)
    base, name = f"https://github.com/{REPO}/releases/download/{tag}", asset_name()
    return {"version": tag.lstrip("v"), "title": title[:80], "url": f"https://github.com/{REPO}/releases/tag/{tag}",
            "notes": _tr("GitHub is limiting questions from this connection for a while, so the notes did not come. They are on the release page."),
            "asset": {"name": name, "url": f"{base}/{name}", "size": None} if name else None, "sha256": "", "sums_url": f"{base}/SHA256SUMS"}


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
    """How this copy can be updated: pacman (system package), script (installed for the user), exe, appimage or source (just a folder)."""
    if here is None and paths.BUNDLE == "exe":
        return "exe"
    if here is None and paths.BUNDLE == "appimage":
        return "appimage" if appimage() else "source"
    here = str(Path(here or __file__).resolve())
    if not paths.IS_WIN and here.startswith("/usr/"):
        return "pacman"
    try:
        inside = Path(here).is_relative_to(paths.INSTALL_DIR.resolve())
    except OSError:
        inside = False
    return "script" if inside and updater_script().exists() else "source"


# ---------- AppImage and .exe ----------
def appimage():
    """The file of the AppImage that is running."""
    p = os.environ.get("APPIMAGE", "")
    return Path(p) if paths.BUNDLE == "appimage" and p and Path(p).is_file() else None


def is_package(path):
    """Is this file the kind that updates this copy?"""
    try:
        with open(path, "rb") as f:
            head = f.read(11)
    except OSError:
        return False
    return head[:4] == b"\x7fELF" and head[8:11] == b"AI\x02" if paths.BUNDLE == "appimage" else head[:2] == b"MZ"


def replace_appimage(new):
    """Puts the new file where the old one is, all at once. The one that is open goes on working until it closes."""
    old = appimage()
    if not old or not is_package(new):
        raise RuntimeError(_tr("That file is not an Igor's Box package for this system."))
    old = old.resolve()
    tmp = old.with_name(old.name + ".part")
    try:
        shutil.copyfile(new, tmp)
        tmp.chmod(old.stat().st_mode | 0o111)
        tmp.replace(old)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(_tr("Could not write in {}. Download the new version from the site and put it there.").format(old.parent)) from e
    return old


ENTRY = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications" / "igorsbox.desktop"
MARK = "X-IgorsBox-AppImage=true"


def in_menu():
    """Is the AppImage in the app menu? (an installed Igor's Box has an entry too, and it is left alone)"""
    try:
        return MARK in ENTRY.read_text(encoding="utf-8")
    except OSError:
        return False


def add_to_menu():
    f = appimage()
    if not f or (ENTRY.exists() and not in_menu()):
        return False
    pic = ENTRY.parents[1] / "icons/hicolor/scalable/apps/igorsbox.svg"
    pic.parent.mkdir(parents=True, exist_ok=True)
    ENTRY.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).parent / "assets" / "igorsbox.svg", pic)
    exe = re.sub(r'([\\"`$])', lambda m: "\\" + m.group(1), str(f)).replace("\\", "\\\\").replace("%", "%%")  # quoted for Exec, and then for the file
    ENTRY.write_text(f'[Desktop Entry]\nType=Application\nName=Igor\'s Box\nComment=Minecraft tools and your games\nExec="{exe}" %f\nIcon=igorsbox\nTerminal=false\nCategories=Game;\nStartupWMClass=igorsbox\n{MARK}\n', encoding="utf-8")
    return True


def remove_from_menu():
    if in_menu():
        ENTRY.unlink(missing_ok=True)


def follow_appimage():
    """The file was moved or renamed: the entry of the menu goes along."""
    if appimage() and in_menu():
        add_to_menu()
