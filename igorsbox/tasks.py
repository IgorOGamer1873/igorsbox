"""Scheduled tasks of the servers: when they are due (no Qt).

A task is a dict: id, on, action, text, mode ("daily" | "every"), time "HH:MM", days [0 = Monday], minutes, warn.
They only run while Igor's Box is open; what was missed while the PC slept is skipped, never run late."""
import re
import uuid
from datetime import datetime, timedelta

from .i18n import _tr

ACTIONS = ("restart", "backup", "say", "command", "start", "stop")
WARN = (300, 60)  # seconds before a restart or stop when the players are told
LATE = 120  # a bigger hole than this between two looks means the PC was asleep
MIN_EVERY = 5


def new(**kw):
    return {"id": uuid.uuid4().hex[:8], "on": True, "action": "restart", "text": "", "mode": "daily", "time": "04:00", "days": list(range(7)), "minutes": 360, "warn": True, **kw}


def clean(text):
    """One line only: a line break would send a second command to the server."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(text)).strip()


def problem(t):
    """Why this task cannot be saved ("" = fine)."""
    if t.get("action") not in ACTIONS:
        return _tr("Choose what to do.")
    if t["action"] in ("say", "command") and not clean(t.get("text", "")).lstrip("/"):
        return _tr("Write the text.")
    if t.get("mode") == "every":
        if t["action"] == "start":
            return _tr("Starting the server needs a time of the day.")
        return "" if isinstance(t.get("minutes"), int) and t["minutes"] >= MIN_EVERY else _tr("The interval is too short.")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(t.get("time", ""))):
        return _tr("That time does not exist.")
    days = t.get("days")
    return "" if isinstance(days, list) and any(d in range(7) for d in days) else _tr("Choose at least one day.")


def next_time(t, now, since=None):
    """When it runs next after `now` (None: never, or the server is off and the count starts with it). `since` = when the server got ready."""
    if not t.get("on") or problem(t):
        return None
    if t["mode"] == "every":
        if not since:
            return None
        step = t["minutes"] * 60
        return since + (int(max(now - since, 0) // step) + 1) * step
    h, m = map(int, t["time"].split(":"))
    day = datetime.fromtimestamp(now)
    for n in range(9):
        at = (day + timedelta(days=n)).replace(hour=h, minute=m, second=0, microsecond=0)
        if at.weekday() in t["days"] and at.timestamp() > now:
            return at.timestamp()
    return None


def due(tasks, before, now, since=None):
    """What must happen between two looks at the clock: [(task, seconds left)]. 0 left = do it, more = only tell the players."""
    if now <= before:  # the clock went back
        return []
    before, out = max(before, now - LATE), []
    for t in tasks:
        leads = (0,) + (WARN if t.get("warn") and t.get("action") in ("restart", "stop") else ())
        for lead in leads:
            if lead and t.get("mode") == "every" and t.get("minutes", 0) * 60 <= lead:
                continue
            at = next_time(t, before + lead, since)
            if at is not None and at <= now + lead:
                out.append((t, lead))
    order = {a: n for n, a in enumerate(("start", "say", "command", "backup", "restart", "stop"))}
    return sorted(out, key=lambda x: (order[x[0]["action"]], -x[1]))  # at the same minute, the backup comes before the restart


def describe(t):
    """(what, when) in words."""
    text = clean(t.get("text", ""))
    what = {"restart": _tr("Restart the server"), "backup": _tr("Back up the world"), "start": _tr("Start the server"), "stop": _tr("Stop the server"),
            "say": _tr("Write in the chat: {}").format(text), "command": _tr("Run the command: {}").format("/" + text.lstrip("/"))}.get(t.get("action"), "?")
    if t.get("mode") == "every":
        m = t.get("minutes", 0)
        h = _tr("Every {} hours").format(m // 60) if m % 60 == 0 and m > 60 else _tr("Every hour") if m == 60 else _tr("Every {} minutes").format(m)
        return what, h + " " + _tr("while the server is on")
    names = (_tr("Mon"), _tr("Tue"), _tr("Wed"), _tr("Thu"), _tr("Fri"), _tr("Sat"), _tr("Sun"))
    days = sorted(d for d in t.get("days", []) if d in range(7))
    when = _tr("Every day") if len(days) == 7 else _tr("Monday to Friday") if days == [0, 1, 2, 3, 4] else _tr("Weekends") if days == [5, 6] else ", ".join(names[d] for d in days)
    return what, _tr("{} at {}").format(when, t.get("time", "?"))
