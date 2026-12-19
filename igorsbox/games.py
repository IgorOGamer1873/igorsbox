"""Games library: Steam games (read only, opened through Steam itself) and local games you add.

Nothing here logs in to a store or downloads games. Steam games are listed from Steam's own files and
started with steam://rungameid/<id>. Local games run directly; Windows programs on Linux run through
umu-launcher (Proton) or Wine when one of them is installed.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .i18n import _tr
from . import paths

SKIP_PREFIXES = ("Proton", "Steam Linux Runtime", "Steamworks Common Redistributables", "Steam Controller Configs")
WIN_EXT = {".exe", ".bat", ".cmd", ".msi", ".com", ".lnk"}
RUNNERS = ("auto", "native", "umu", "wine")


# ---------- Steam (read only)
def parse_vdf(text):
    """Valve's KeyValues text format (libraryfolders.vdf, appmanifest_*.acf) -> nested dicts."""
    toks = re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text)
    pos = 0

    def unesc(s):
        return re.sub(r"\\(.)", r"\1", s)

    def block():
        nonlocal pos
        d = {}
        while pos < len(toks):
            s, b = toks[pos]
            pos += 1
            if b == "}":
                return d
            if b == "{" or pos >= len(toks):
                continue
            s2, b2 = toks[pos]
            if b2 == "{":
                pos += 1
                d[unesc(s)] = block()
            elif b2 == "":
                d[unesc(s)] = unesc(s2)
                pos += 1
        return d

    return block()


@dataclass
class SteamGame:
    appid: str
    name: str
    size: int = 0
    last_played: int = 0
    library: str = ""
    icon: str = ""


def steam_roots(custom=""):
    """Steam install folders that exist (the one from Settings first)."""
    cands = [Path(custom)] if custom else []
    if paths.IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                cands.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except Exception:  # noqa: BLE001
            pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(env):
                cands.append(Path(os.environ[env]) / _tr('Steam'))
    else:
        h = Path.home()
        cands += [h / ".local/share/Steam", h / ".steam/steam", h / ".steam/root",
                  h / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    out, seen = [], set()
    for c in cands:
        try:
            r = c.resolve()
            if r not in seen and (c / "steamapps").is_dir():
                seen.add(r)
                out.append(c)
        except OSError:
            pass
    return out


def steam_libraries(root):
    libs = [Path(root)]
    for rel in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
        f = Path(root) / rel
        if f.is_file():
            try:
                data = parse_vdf(f.read_text(encoding="utf-8", errors="replace"))
            except Exception:  # noqa: BLE001
                continue
            for v in (data.get("libraryfolders") or {}).values():
                p = v.get("path") if isinstance(v, dict) else v if isinstance(v, str) else None
                if p:
                    libs.append(Path(p))
            break
    out, seen = [], set()
    for p in libs:
        if str(p) not in seen and (p / "steamapps").is_dir():
            seen.add(str(p))
            out.append(p)
    return out


def _icon_for(root, appid):
    cache = Path(root) / "appcache" / "librarycache"
    for name in (f"{appid}_icon.jpg", f"{appid}_library_600x900.jpg", f"{appid}_header.jpg"):
        if (cache / name).is_file():
            return str(cache / name)
    d = cache / str(appid)
    if d.is_dir():
        for f in sorted(d.rglob("*.jpg")):
            return str(f)
    return ""


def steam_games(custom=""):
    out, seen = [], set()
    for root in steam_roots(custom):
        for lib in steam_libraries(root):
            for f in sorted((lib / "steamapps").glob("appmanifest_*.acf")):
                try:
                    st = parse_vdf(f.read_text(encoding="utf-8", errors="replace")).get("AppState", {})
                    appid, name = str(st.get("appid", "")), st.get("name", "")
                    if not appid.isdigit() or not name or appid in seen or name.startswith(SKIP_PREFIXES):
                        continue
                    if not int(st.get("StateFlags", "0") or 0) & 4:  # 4 = fully installed
                        continue
                    seen.add(appid)
                    out.append(SteamGame(appid, name, int(st.get("SizeOnDisk", "0") or 0), int(st.get("LastPlayed", "0") or 0),
                                         str(lib), _icon_for(root, appid)))
                except (OSError, ValueError):
                    continue
    return sorted(out, key=lambda g: g.name.lower())


def steam_install_dir(g):
    f = Path(g.library) / "steamapps" / f"appmanifest_{g.appid}.acf"
    try:
        d = parse_vdf(f.read_text(encoding="utf-8", errors="replace")).get("AppState", {}).get("installdir", "")
        p = Path(g.library) / "steamapps" / "common" / d
        return p if d and p.is_dir() else None
    except OSError:
        return None


def steam_command(appid):
    appid = str(appid)
    if not appid.isdigit():
        raise ValueError(_tr('Invalid Steam app id'))
    url = f"steam://rungameid/{appid}"
    if paths.IS_WIN:
        return ["cmd", "/c", "start", "", url]
    if shutil.which("steam"):
        return ["steam", url]
    if shutil.which("xdg-open"):
        return ["xdg-open", url]
    raise RuntimeError(_tr('Steam was not found. Install Steam first.'))


def launch_steam(appid):
    return subprocess.Popen(steam_command(appid), start_new_session=not paths.IS_WIN)


# ---------- local games
@dataclass
class Game:
    id: str
    name: str
    exe: str
    args: str = ""
    cwd: str = ""
    runner: str = "auto"  # auto | native | umu | wine
    env: str = ""  # "NAME=value NAME2=value"
    icon: str = ""
    play_seconds: int = 0
    last_played: float = 0.0


def games_file():
    return paths.DATA / "games.json"


def load_games():
    try:
        raw = json.loads(games_file().read_text(encoding="utf-8")).get("games", [])
    except Exception:  # noqa: BLE001
        return []
    names = {f.name for f in fields(Game)}
    return [Game(**{k: v for k, v in g.items() if k in names}) for g in raw if g.get("id") and g.get("exe")]


def save_games(games):
    games_file().parent.mkdir(parents=True, exist_ok=True)
    tmp = games_file().with_suffix(".tmp")
    tmp.write_text(json.dumps({"games": [asdict(g) for g in games]}, indent=2), encoding="utf-8")
    tmp.replace(games_file())


def new_game(name, exe, **kw):
    name, exe = name.strip(), str(exe).strip()
    if not name or not exe:
        raise ValueError(_tr('A name and a program are required.'))
    if kw.get("runner", "auto") not in RUNNERS:
        raise ValueError(_tr('Unknown runner'))
    return Game(id=uuid.uuid4().hex[:10], name=name, exe=exe, **kw)


def is_windows_program(exe):
    return Path(exe).suffix.lower() in WIN_EXT


def prefix_dir(game):
    return paths.DATA / "prefixes" / game.id


@dataclass
class Plan:
    cmd: list
    env: dict
    cwd: str
    runner: str


def _split(s):
    if not s.strip():
        return []
    if not paths.IS_WIN:
        return shlex.split(s)
    # Windows: double quotes group words; shlex(posix=False) keeps the quote characters, so drop them
    return [t[1:-1] if len(t) >= 2 and t[0] == t[-1] == '"' else t for t in shlex.split(s, posix=False)]


def build_plan(game):
    """The exact command to run a local game. Raises RuntimeError with a plain explanation."""
    exe = Path(game.exe)
    if not exe.is_file():
        raise RuntimeError(_tr('The program was not found:\n{}').format(exe))
    args = _split(game.args)
    extra = {}
    for item in _split(game.env):
        k, _, v = item.partition("=")
        if k and _:
            extra[k] = v
    cwd = game.cwd if game.cwd and Path(game.cwd).is_dir() else str(exe.parent)
    if paths.IS_WIN:
        return Plan([str(exe), *args], extra, cwd, "native")
    runner = game.runner if game.runner in RUNNERS else "auto"
    if runner == "auto":
        if is_windows_program(exe):
            runner = "umu" if shutil.which("umu-run") else "wine" if shutil.which("wine") else "missing"
        else:
            runner = "native"
    if runner == "missing":
        raise RuntimeError(_tr('This is a Windows program. Install umu-launcher (Proton) or Wine to run it on Linux.'))
    if runner == "native":
        if exe.suffix.lower() == ".sh" and not os.access(exe, os.X_OK):
            return Plan(["sh", str(exe), *args], extra, cwd, "native")
        if not os.access(exe, os.X_OK):
            raise RuntimeError(_tr('{} is not executable. Run: chmod +x "{}"').format(exe.name, exe))
        return Plan([str(exe), *args], extra, cwd, "native")
    tool = "umu-run" if runner == "umu" else "wine"
    if not shutil.which(tool):
        raise RuntimeError(_tr('{} is not installed.').format(tool))
    env = {"WINEPREFIX": str(prefix_dir(game))}
    if runner == "umu":
        env.update({"GAMEID": "umu-0", "PROTONPATH": "GE-Proton"})
    env.update(extra)
    prefix_dir(game).mkdir(parents=True, exist_ok=True)
    return Plan([tool, str(exe), *args], env, cwd, runner)


def launch(game):
    plan = build_plan(game)
    env = {**os.environ, **plan.env}
    return subprocess.Popen(plan.cmd, cwd=plan.cwd, env=env, start_new_session=not paths.IS_WIN,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def fmt_time(seconds):
    return f"{seconds // 3600}h {seconds // 60 % 60}m" if seconds >= 60 else ""


def fmt_size(n):
    return _tr('{:.1f} GB').format(n / 1e9) if n >= 1e9 else _tr('{:.0f} MB').format(n / 1e6) if n else ""
