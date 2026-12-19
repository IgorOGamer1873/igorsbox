"""Apps: programs installed on this PC, AppImage install, Flatpak bundles and .exe files (no Qt).

Nothing here downloads anything and nothing is removed except what Igor's Box itself installed
(AppImages it copied, the .desktop entry and icon it wrote)."""
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import games, i18n, paths

FIELD_CODE = re.compile(r"%[a-zA-Z]")
TERMINALS = (("konsole", "-e"), ("gnome-terminal", "--"), ("xfce4-terminal", "-x"), ("alacritty", "-e"), ("kitty", "-e"),
             ("foot", "-e"), ("xterm", "-e"))


def appimages_dir():
    return paths.DATA / "appimages"


def user_apps_dir():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"


@dataclass
class AppEntry:
    id: str
    name: str
    exec: str = ""
    comment: str = ""
    icon: str = ""
    categories: list = field(default_factory=list)
    terminal: bool = False
    cwd: str = ""
    source: str = "system"  # system | user | flatpak | appimage | windows
    file: str = ""
    uses: int = 0
    fav: bool = False
    hidden: bool = False
    args: str = ""  # extra arguments added when Igor's Box starts it
    env: str = ""  # "NAME=value NAME2=value"


# ---------- state (launch counts) ----------
def _state_file():
    return paths.DATA / "apps.json"


def load_state():
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save_state(st):
    try:
        _state_file().parent.mkdir(parents=True, exist_ok=True)
        _state_file().write_text(json.dumps(st, indent=2), encoding="utf-8")
    except OSError:
        pass


def set_flag(app_id, key, on):
    """key: 'favorites' or 'hidden'."""
    st = load_state()
    items = [i for i in st.get(key, []) if i != app_id]
    if on:
        items.append(app_id)
    st[key] = items
    _save_state(st)


def set_options(app_id, args="", env=""):
    st = load_state()
    opts = dict(st.get("options", {}))
    if args.strip() or env.strip():
        opts[app_id] = {"args": args.strip(), "env": env.strip()}
    else:
        opts.pop(app_id, None)
    st["options"] = opts
    _save_state(st)


def bump(app_id):
    st = load_state()
    st.setdefault("launches", {})
    st["launches"][app_id] = st["launches"].get(app_id, 0) + 1
    _save_state(st)


# ---------- .desktop parsing ----------
def _locales():
    lang = i18n.detect_language()
    return {"pt": ["pt_BR", "pt"]}.get(lang, [])


def parse_desktop(path):
    """AppEntry for a launchable .desktop file, or None (hidden, not an application, missing program...)."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    data, in_main = {}, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_main = line == "[Desktop Entry]"
            continue
        if in_main and "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            data.setdefault(k.strip(), v.strip())
    if data.get("Type", "Application") != "Application" or not data.get("Exec"):
        return None
    if data.get("NoDisplay", "").lower() == "true" or data.get("Hidden", "").lower() == "true":
        return None
    try_exec = data.get("TryExec")
    if try_exec and not (shutil.which(try_exec) or Path(try_exec).exists()):
        return None
    name = data.get("Name", "")
    for loc in _locales():
        name = data.get(f"Name[{loc}]") or name
    if not name:
        return None
    comment = data.get("Comment", "")
    for loc in _locales():
        comment = data.get(f"Comment[{loc}]") or comment
    p = Path(path)
    return AppEntry(id=p.name, name=name, exec=data["Exec"], comment=comment, icon=data.get("Icon", ""),
                    categories=[c for c in data.get("Categories", "").split(";") if c],
                    terminal=data.get("Terminal", "").lower() == "true", cwd=data.get("Path", ""), file=str(p))


def _linux_dirs():
    home = Path.home()
    dirs = [user_apps_dir(), home / ".local/share/flatpak/exports/share/applications", Path("/var/lib/flatpak/exports/share/applications")]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(Path(d) / "applications")
    return dirs


def scan_linux(dirs=None):
    found = {}
    user_dir = user_apps_dir()
    for d in (dirs if dirs is not None else _linux_dirs()):
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*.desktop")):
            if f.name in found:
                continue
            e = parse_desktop(f)
            if not e:
                continue
            if "flatpak" in str(f):
                e.source = "flatpak"
            elif f.name.startswith("igorsbox-appimage-"):
                e.source = "appimage"
            elif d == user_dir:
                e.source = "user"
            found[f.name] = e
    return list(found.values())


def scan_windows():
    out = {}
    roots = [os.environ.get("ProgramData"), os.environ.get("APPDATA")]
    for r in roots:
        if not r:
            continue
        base = Path(r) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if not base.is_dir():
            continue
        for f in sorted(base.rglob("*.lnk")):
            if "uninstall" in f.stem.lower() or f.stem.lower() in out:
                continue
            out[f.stem.lower()] = AppEntry(id=str(f), name=f.stem, source="windows", file=str(f))
    return list(out.values())


def scan():
    apps = scan_windows() if paths.IS_WIN else scan_linux()
    st = load_state()
    uses, favs, hid, opts = st.get("launches", {}), set(st.get("favorites", [])), set(st.get("hidden", [])), st.get("options", {})
    for a in apps:
        a.uses, a.fav, a.hidden = uses.get(a.id, 0), a.id in favs, a.id in hid
        a.args, a.env = opts.get(a.id, {}).get("args", ""), opts.get(a.id, {}).get("env", "")
    apps.sort(key=lambda a: (not a.fav, -a.uses, a.name.lower()))
    return apps


# ---------- launching ----------
def exec_argv(line):
    """Command line of a .desktop Exec= value without the %f/%U style placeholders."""
    try:
        parts = shlex.split(line)
    except ValueError:
        parts = line.split()
    out = []
    for a in parts:
        if a in ("@@", "@@u", "@@U"):  # flatpak markers
            continue
        a = FIELD_CODE.sub("", a.replace("%%", "\0")).replace("\0", "%")
        if a:
            out.append(a)
    return out


def find_terminal():
    for name, flag in TERMINALS:
        if shutil.which(name):
            return [name, flag]
    return []


def entry_command(app, in_app=False):
    """(argv, cwd) to start a desktop entry. Terminal apps get a terminal window unless they run inside Igor's Box."""
    argv = exec_argv(app.exec)
    if not argv:
        raise RuntimeError(_tr('This entry has no command to run.'))
    if app.args.strip():
        try:
            argv += shlex.split(app.args)
        except ValueError:
            raise RuntimeError(_tr('The extra arguments of this app are not valid (check the quotes).'))
    if app.terminal and not in_app:
        term = find_terminal()
        if not term:
            raise RuntimeError(_tr('This app needs a terminal, but no terminal program was found. Use "Run in Igor\'s Box" instead.'))
        argv = term + argv
    cwd = app.cwd if app.cwd and Path(app.cwd).is_dir() else str(Path.home())
    return argv, cwd


def entry_env(app):
    """Extra environment variables set in the app's launch options ('NAME=value NAME2=value')."""
    out = {}
    try:
        items = shlex.split(app.env)
    except ValueError:
        items = []
    for item in items:
        k, eq, v = item.partition("=")
        if eq and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
            out[k] = v
    return out


def launch(app):
    """Start an app the normal way (its own window). Returns the Popen, or None on Windows."""
    if app.source == "windows" or paths.IS_WIN:
        os.startfile(app.file)  # noqa: S606  (Windows only: opens the Start Menu shortcut)
        bump(app.id)
        return None
    argv, cwd = entry_command(app)
    proc = subprocess.Popen(argv, cwd=cwd, env={**os.environ, **entry_env(app)}, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    bump(app.id)
    return proc


# ---------- AppImage ----------
def is_appimage(path):
    try:
        with open(path, "rb") as f:
            head = f.read(11)
    except OSError:
        return False
    return head[:4] == b"\x7fELF" and head[8:10] == b"AI" and head[10] in (1, 2)


def has_fuse2():
    if not shutil.which("ldconfig"):
        return True  # cannot tell: do not nag
    try:
        out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return True
    return "libfuse.so.2" in out


def exec_quote(path):
    """Quote a path for a .desktop Exec= line."""
    return '"' + re.sub(r'(["`$\\])', r"\\\1", str(path)) + '"'


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:40] or "app"


def _safe_file(root, rel):
    """A file inside root (symlinks resolved), or None. Keeps hostile AppImages from pointing us elsewhere."""
    try:
        p = (Path(root) / rel).resolve()
        if p.is_file() and Path(root).resolve() in p.parents:
            return p
    except OSError:
        pass
    return None


def _extract(appimage, tmp, pattern):
    try:
        subprocess.run([str(appimage), "--appimage-extract", pattern], cwd=tmp, capture_output=True, timeout=120,
                       env={**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1"})
    except (OSError, subprocess.SubprocessError):
        pass


def _index_file():
    return appimages_dir() / "index.json"


def list_appimages():
    try:
        return json.loads(_index_file().read_text(encoding="utf-8")).get("items", [])
    except Exception:  # noqa: BLE001
        return []


def _save_index(items):
    appimages_dir().mkdir(parents=True, exist_ok=True)
    _index_file().write_text(json.dumps({"items": items}, indent=2), encoding="utf-8")


def install_appimage(src, compat=False, verify=True):
    """Copy an AppImage into Igor's Box's folder and add it to the app menu. The original file is left alone.
    compat=True starts it with APPIMAGE_EXTRACT_AND_RUN=1 (works without FUSE, a bit slower to start)."""
    src = Path(src)
    if not src.is_file():
        raise RuntimeError(_tr('File not found: {}').format(src))
    if verify and not is_appimage(src):
        raise RuntimeError(_tr('This does not look like an AppImage.'))
    appimages_dir().mkdir(parents=True, exist_ok=True)
    base = slug(re.sub(r"(?i)\.appimage$", "", src.name))
    dst = appimages_dir() / f"{base}.AppImage"
    n = 2
    while dst.exists():
        dst = appimages_dir() / f"{base}-{n}.AppImage"
        n += 1
    shutil.copy2(src, dst)
    dst.chmod(0o755)
    name, comment, cats, icon_src = "", "", "", ""
    with tempfile.TemporaryDirectory(prefix="igorsbox-ai-") as tmp:
        _extract(dst, tmp, "*.desktop")
        root = Path(tmp) / "squashfs-root"
        d = next(iter(sorted(root.glob("*.desktop"))), None) if root.is_dir() else None
        info = {}
        if d and _safe_file(root, d.name):
            for line in _safe_file(root, d.name).read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in line and not line.startswith(("#", "[")):
                    k, _, v = line.partition("=")
                    info.setdefault(k.strip(), v.strip())
        name = info.get("Name") or base
        comment = info.get("Comment", "")
        cats = "".join(c + ";" for c in re.findall(r"[A-Za-z]+", info.get("Categories", "")))
        icon_name = info.get("Icon", "")
        icon_dest = ""
        if icon_name and "/" not in icon_name:
            for pat in (f"{icon_name}.png", f"{icon_name}.svg", ".DirIcon"):
                _extract(dst, tmp, pat)
                f = _safe_file(root, pat)
                if f and f.stat().st_size < 8 * 1024 * 1024:
                    ext = ".svg" if f.suffix.lower() == ".svg" or f.read_bytes()[:5] == b"<?xml" or b"<svg" in f.read_bytes()[:400] else ".png"
                    (appimages_dir() / "icons").mkdir(parents=True, exist_ok=True)
                    icon_dest = str(appimages_dir() / "icons" / f"{dst.stem}{ext}")
                    shutil.copy2(f, icon_dest)
                    break
    name = re.sub(r"[\r\n]+", " ", name).strip() or base
    ex = ("env APPIMAGE_EXTRACT_AND_RUN=1 " if compat else "") + exec_quote(dst) + " %U"
    lines = ["[Desktop Entry]", "Type=Application", f"Name={name}", f"Exec={ex}", "Terminal=false"]
    if comment:
        lines.append("Comment=" + re.sub(r"[\r\n]+", " ", comment))
    if icon_dest:
        lines.append(f"Icon={icon_dest}")
    if cats:
        lines.append(f"Categories={cats}")
    lines.append("X-IgorsBox-AppImage=true")
    user_apps_dir().mkdir(parents=True, exist_ok=True)
    desk = user_apps_dir() / f"igorsbox-appimage-{dst.stem}.desktop"
    desk.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rec = {"id": dst.stem, "name": name, "file": str(dst), "desktop": str(desk), "icon": icon_dest, "compat": bool(compat),
           "installed": time.time()}
    items = [i for i in list_appimages() if i.get("id") != rec["id"]] + [rec]
    _save_index(items)
    if shutil.which("update-desktop-database"):
        try:
            subprocess.run(["update-desktop-database", str(user_apps_dir())], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
    return rec


def remove_appimage(rec_id):
    """Remove an AppImage that Igor's Box installed: its copy, menu entry and icon. Returns the paths removed."""
    items = list_appimages()
    rec = next((i for i in items if i.get("id") == rec_id), None)
    if not rec:
        return []
    removed = []
    for key, base in (("file", appimages_dir()), ("icon", appimages_dir() / "icons"), ("desktop", user_apps_dir())):
        p = Path(rec.get(key) or "")
        if rec.get(key) and p.is_file() and p.parent.resolve() == base.resolve():
            p.unlink()
            removed.append(str(p))
    _save_index([i for i in items if i.get("id") != rec_id])
    return removed


# ---------- Flatpak ----------
def flatpak_available():
    return bool(shutil.which("flatpak"))


def flatpak_cmd(path):
    """Command that installs a .flatpak bundle or a .flatpakref for the current user."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".flatpakref":
        return ["flatpak", "install", "--user", "--noninteractive", "--from", str(p)]
    if ext == ".flatpak":
        return ["flatpak", "install", "--user", "--noninteractive", "--bundle", str(p)]
    raise RuntimeError(_tr('Choose a .flatpak or .flatpakref file.'))


def gearlever_installed():
    if not flatpak_available():
        return False
    try:
        return subprocess.run(["flatpak", "info", "it.mijorus.gearlever"], capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


GEARLEVER_CMD = ["flatpak", "run", "it.mijorus.gearlever"]  # opens Gear Lever itself; we do not drive its CLI


# ---------- Windows programs ----------
def exe_plan(path):
    """How to run a .exe here (Linux: umu/Proton or Wine with one shared prefix named "apps"). Raises RuntimeError."""
    p = Path(path)
    g = games.Game(id="apps", name=p.stem, exe=str(p), runner="auto")
    return games.build_plan(g)


def run_exe_open(path):
    """Run a program in its own window; no output is captured."""
    if paths.IS_WIN:
        os.startfile(str(path))  # noqa: S606  (lets Windows ask for administrator rights when an installer needs them)
        return None
    plan = exe_plan(path)
    return subprocess.Popen(plan.cmd, cwd=plan.cwd, env={**os.environ, **plan.env}, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def kind_of(path):
    """appimage | flatpak | exe | '' for a dropped or chosen file."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".flatpak", ".flatpakref"):
        return "flatpak"
    if ext in (".exe", ".bat", ".cmd", ".msi", ".com"):
        return "exe"
    if ext == ".appimage" or (p.is_file() and is_appimage(p)):
        return "appimage"
    return ""


# ---------- uninstall / manage ----------
def owner_package(path):
    """(package manager, package name) that owns a file, or ('', ''). Read-only queries."""
    tries = (("pacman", ["pacman", "-Qo", "-q", str(path)], lambda o: o.strip().splitlines()[0] if o.strip() else ""),
             ("apt", ["dpkg", "-S", str(path)], lambda o: o.split(": ")[0].split(":")[0].strip() if ": " in o else ""),
             ("dnf", ["rpm", "-qf", "--qf", "%{NAME}", str(path)], lambda o: o.strip() if o.strip() and " " not in o.strip() else ""))
    for mgr, cmd, parse in tries:
        if not shutil.which(cmd[0]):
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            continue
        name = parse(r.stdout) if r.returncode == 0 else ""
        if name:
            return mgr, name
    return "", ""


REMOVE_CMDS = {"pacman": "sudo pacman -Rns {}", "apt": "sudo apt remove {}", "dnf": "sudo dnf remove {}"}


def uninstall_plan(app):
    """What 'uninstall' means for this app. Nothing is executed here.
    kind: flatpak | appimage | menu | package | windows | none. System packages are never removed by Igor's Box:
    it only shows the command, because removing system packages needs root and can take other software with it."""
    if app.source == "windows" or paths.IS_WIN:
        return {"kind": "windows"}
    if app.source == "flatpak":
        appid = Path(app.file).stem
        scope = "--user" if str(Path.home()) in app.file else "--system"
        return {"kind": "flatpak", "appid": appid, "scope": scope, "cmd": ["flatpak", "uninstall", scope, "-y", "--noninteractive", appid]}
    if app.source == "appimage":
        rec = next((r for r in list_appimages() if r.get("desktop") == app.file), None)
        return {"kind": "appimage", "rec_id": rec["id"]} if rec else {"kind": "menu"}
    if app.source == "user":
        return {"kind": "menu"}
    mgr, pkg = owner_package(app.file)
    if mgr:
        return {"kind": "package", "manager": mgr, "package": pkg, "command": REMOVE_CMDS[mgr].format(shlex.quote(pkg))}
    return {"kind": "none"}


def flatpak_uninstall_cmd(plan, delete_data=False):
    cmd = list(plan["cmd"])
    if delete_data:
        cmd.insert(-1, "--delete-data")
    return cmd


def remove_menu_entry(app):
    """Delete a .desktop file from the user's own applications folder (the program itself stays). Returns the path."""
    p = Path(app.file)
    base = user_apps_dir()
    if not p.is_file() or p.parent.resolve() != base.resolve() or p.suffix != ".desktop":
        raise RuntimeError(_tr('Only menu entries in your own applications folder can be removed here.'))
    p.unlink()
    return str(p)
