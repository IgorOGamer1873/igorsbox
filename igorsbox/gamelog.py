"""Game log handling: levels, filtering, crash reports, saved launch log, mclo.gs upload."""
import gzip
import html
import re
import time
from pathlib import Path

from .i18n import _tr
from . import paths
from .core import S

LEVELS = ["TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
COLORS = {"TRACE": "#6b7280", "DEBUG": "#8b95a5", "INFO": "#d6dbe3", "WARN": "#f5b942",
          "ERROR": "#ff6b6b", "FATAL": "#ff3b6b"}
_LV = re.compile(r"\b(TRACE|DEBUG|INFO|WARN|WARNING|ERROR|SEVERE|FATAL)\b")
_BRACKET = re.compile(r"\[[^\]]*/(TRACE|DEBUG|INFO|WARN|WARNING|ERROR|SEVERE|FATAL)\]")


def level_of(line):
    m = _BRACKET.search(line) or _LV.search(line[:80])
    if not m:
        return None
    lv = m.group(1)
    return {"WARNING": "WARN", "SEVERE": "ERROR"}.get(lv, lv)


def classify(lines):
    """[(level, text)]; continuation lines (stack traces) inherit the previous level."""
    out, cur = [], "INFO"
    for ln in lines:
        lv = level_of(ln)
        if lv:
            cur = lv
        elif re.match(r"^(\s+at |Caused by:|Exception in|java\.|\.\.\. \d+ more)", ln):
            cur = cur if cur in ("WARN", "ERROR", "FATAL") else "ERROR"
        out.append((lv or cur, ln))
    return out


def keep(level, text, levels, needle=""):
    if levels is not None and level not in levels:
        return False
    return not needle or needle.lower() in text.lower()


def to_html(items, wrap=True):
    rows = []
    for lv, t in items:
        rows.append(f'<span style="color:{COLORS.get(lv, "#d6dbe3")}">{html.escape(t)}</span>')
    style = "white-space:pre-wrap;" if wrap else "white-space:pre;"
    return f'<pre style="margin:0;{style}font-family:monospace">' + "<br>".join(rows) + "</pre>"


def read_text(path):
    p = Path(path)
    data = p.read_bytes()
    if p.suffix == ".gz":
        data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def list_log_files(game_dir):
    """[(label, path)] latest.log, debug.log, old logs, crash reports."""
    g = Path(game_dir)
    out = []
    for n in ("latest.log", "debug.log"):
        if (g / "logs" / n).exists():
            out.append((n, g / "logs" / n))
    d = g / "logs"
    if d.is_dir():
        for f in sorted(d.glob("*.log.gz"), key=lambda x: -x.stat().st_mtime)[:30]:
            out.append((f.name, f))
    d = g / "crash-reports"
    if d.is_dir():
        for f in sorted(d.glob("*.txt"), key=lambda x: -x.stat().st_mtime)[:30]:
            out.append(("crash: " + f.name, f))
    return out


def find_crash(game_dir, since):
    d = Path(game_dir) / "crash-reports"
    if not d.is_dir():
        return None
    c = [f for f in d.glob("crash-*.txt") if f.stat().st_mtime >= since - 2]
    return max(c, key=lambda f: f.stat().st_mtime) if c else None


def crash_summary(text):
    desc = re.search(r"^Description:\s*(.+)$", text, re.M)
    exc = re.search(r"^(?:java|net|org|com|[a-z]+\.)[\w.$]*(?:Exception|Error)[^\n]*", text, re.M)
    return (desc.group(1).strip() if desc else _tr('Unknown crash')) + ("\n" + exc.group(0).strip() if exc else "")


def _launch_log_path(iid):
    return paths.DATA / "instances" / iid / "last-launch.log"


def save_launch_log(iid, text):
    p = _launch_log_path(iid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def load_launch_log(iid):
    p = _launch_log_path(iid)
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def share(text):
    """Upload to mclo.gs. Caller must ask the person first. Returns the URL."""
    r = S.post("https://api.mclo.gs/1/log", data={"content": text}, timeout=30)
    r.raise_for_status()
    j = r.json()
    if not j.get("success"):
        raise RuntimeError(j.get("error", _tr("Upload failed")))
    return j["url"]
