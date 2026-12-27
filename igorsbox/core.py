"""HTTP helpers, settings, progress reporting and Mojang-style rule evaluation."""
import hashlib
import json
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

from .i18n import _tr
from . import paths

UA = "IgorsBox/2.0 (Minecraft toolbox)"
S = requests.Session()
S.headers["User-Agent"] = UA


def limited(e):
    """Whether an error is GitHub's API saying "too many questions from this address" (60 an hour without an account)."""
    r = getattr(e, "response", None)
    return isinstance(e, requests.HTTPError) and r is not None and r.status_code in (403, 429)


def github_latest(repo):
    """(tag, title) of a repository's newest release, from github.com itself and not from its API (which has that limit):
    /releases/latest redirects to the release's own page, whose <title> names it."""
    import html as _html
    import re as _re
    from urllib.parse import unquote
    r = S.get(f"https://github.com/{repo}/releases/latest", timeout=15, allow_redirects=False)
    m = _re.search(r"/releases/tag/([^/?#]+)$", r.headers.get("Location", ""))
    if r.status_code not in (301, 302, 303, 307, 308) or not m:
        raise RuntimeError(_tr("GitHub did not say which version is the newest. Try again later."))
    tag, title = unquote(m.group(1)), ""
    try:
        page = S.get(r.headers["Location"], timeout=15)
        t = _re.search(r"<title>Release (.*?) · ", page.text)
        title = _html.unescape(t.group(1)) if t else ""
    except requests.RequestException:
        pass
    return tag, title
ARM = platform.machine().lower() in ("aarch64", "arm64")
OS_NAME = "windows" if paths.IS_WIN else ("osx" if sys.platform == "darwin" else "linux")
CP_SEP = ";" if paths.IS_WIN else ":"  # classpath separator
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if paths.IS_WIN else 0  # no console flashing on Windows


class Cancelled(Exception):
    pass


class Progress:
    def __init__(self, cb=None, cancel=None):
        self.cb = cb or (lambda text, frac: None)
        self.cancel = cancel or threading.Event()
        self.total, self.done, self.text = 1, 0, ""
        self.lock = threading.Lock()

    def check(self):
        if self.cancel.is_set():
            raise Cancelled()

    def status(self, text, frac=-1):
        self.check()
        self.text = text
        self.cb(text, frac)

    def begin(self, text, total):
        self.total, self.done = max(total, 1), 0
        self.status(text, 0)

    def step(self, n=1):
        with self.lock:
            self.done += n
            frac = self.done / self.total
        self.cb(self.text, frac)
        self.check()


def get_json(url, ttl=0, params=None):
    """GET json. Falls back to the on-disk cache when offline."""
    key = hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    f = paths.CACHE / "http" / key
    if ttl and f.exists() and time.time() - f.stat().st_mtime < ttl:
        return json.loads(f.read_text())
    try:
        r = S.get(url, params=params, timeout=20)
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, ValueError):
        if f.exists():
            return json.loads(f.read_text())
        raise
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data))
    return data


def download(url, dest, sha1=None, size=None, prog=None, headers=None):
    dest = Path(dest)
    if dest.exists() and (size is None or dest.stat().st_size == size):
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    last = None
    for _ in range(3):
        try:
            with S.get(url, stream=True, timeout=30, headers=headers) as r:
                r.raise_for_status()
                h = hashlib.sha1()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(65536):
                        if prog:
                            prog.check()
                        h.update(chunk)
                        f.write(chunk)
            if sha1 and h.hexdigest() != sha1:
                raise IOError(_tr('Checksum mismatch for {}').format(dest.name))
            tmp.replace(dest)
            return dest
        except Cancelled:
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1)
    raise IOError(_tr('Download failed: {} ({})').format(url, last))


DEFAULTS = {
    "java_path": "", "min_mem": 512, "max_mem": 4096, "jvm_args": "", "ms_client_id": "", "curseforge_key": "", "auto_java": True,
    "win_w": 854, "win_h": 480, "fullscreen": False, "game_args": "",
    "after_launch": "keep",  # keep | minimize | close
    "show_console": True, "confirm_quit_running": True, "close_to_tray": False, "x11_mode": False,
    "language": "en", "update_url": "", "check_updates": False, "allow_log_upload": True, "http_proxy": "",
    "steam_path": "", "theme": "dark", "accent": "red", "ui_font_size": 10, "icon_size": 48,
    "editor_font_size": 11, "editor_tab_size": 2, "editor_suggest": True, "editor_lint": True,
    "editor_autosave": False, "editor_hover": True,
    "server_ram": 2048, "server_port": 25565, "server_auto_restart": False, "server_backup_keep": 5,
    "server_backup_on_stop": False, "view": "grid",
    "auto_check_updates": True, "skipped_version": "",
    "world_backup": False, "world_backup_keep": 5, "world_backup_max_mb": 2048, "world_backup_dir": "", "test_eula": False, "live_mc": {},
    "dp_history_auto": False, "dp_history_minutes": 5, "last_respack": "", "feats": True, "java_tune": True, "check_mods": True, "pc_tune": {}, "menu_asked": False,
}


def apply_proxy(settings):
    """Route all HTTP(S) traffic through the configured proxy (empty = system default)."""
    p = (settings["http_proxy"] or "").strip()
    S.proxies = {"http": p, "https": p} if p else {}


class Settings:
    def __init__(self):
        self.file = paths.CONFIG / "settings.json"
        self.d = dict(DEFAULTS)
        try:
            self.d.update(json.loads(self.file.read_text()))
        except Exception:  # noqa: BLE001
            pass

    def __getitem__(self, k):
        return self.d.get(k, DEFAULTS.get(k))

    def __setitem__(self, k, v):
        self.d[k] = v

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        if not self.file.exists():
            self.file.touch()
        if os.name == "posix":
            self.file.chmod(0o600)  # it may hold the user's CurseForge key
        self.file.write_text(json.dumps(self.d, indent=2))


def rule_ok(rules, features=()):
    """Evaluate Mojang-style allow/disallow rules for Linux."""
    if not rules:
        return True
    allowed = False
    for r in rules:
        m = True
        o = r.get("os")
        if o:
            names = (OS_NAME, f"{OS_NAME}-arm64" if ARM else f"{OS_NAME}-x86_64")
            if o.get("name") and o["name"] not in names:
                m = False
            arch = o.get("arch")
            if m and arch:
                m = {"x86_64": not ARM, "amd64": not ARM, "arm64": ARM, "aarch64": ARM}.get(arch, False)
        feat = r.get("features")
        if feat and not all(k in features for k, v in feat.items() if v):
            m = False
        if m:
            allowed = r.get("action") == "allow"
    return allowed


class new_zip:
    """`with new_zip(dest) as z:` writes a zip to `dest.part` and only names it `dest` once it is whole, so a half-written or
    failed export never sits under the real name (importing one gave "File is not a zip file")."""

    def __init__(self, dest):
        import zipfile
        self.dest = Path(dest)
        self.tmp = self.dest.with_name(self.dest.name + ".part")
        self.zip = zipfile.ZipFile(self.tmp, "w", zipfile.ZIP_DEFLATED)

    def __enter__(self):
        return self.zip

    def __exit__(self, kind, value, tb):
        try:
            self.zip.close()
            if kind is None:
                os.replace(self.tmp, self.dest)
        finally:
            if kind is not None or self.tmp.exists():
                self.tmp.unlink(missing_ok=True)
        return False

