"""Optional notices in a Discord channel through a webhook the person makes there (no Qt, no bot, no account).

The address of a webhook is a secret: who has it can write in the channel. It is never logged nor shown in an error."""
import queue
import re
import threading
import time

from .i18n import _tr
from .core import S

HOOK = re.compile(r"https://(?:(?:ptb|canary)\.)?(?:discord|discordapp)\.com/api(?:/v\d+)?/webhooks/\d{5,25}/[\w-]{20,120}")
KINDS = ("on", "off", "crash", "join", "leave", "address", "backup")
DEFAULT = {"on": True, "off": True, "crash": True, "join": True, "leave": False, "address": False, "backup": False}


class HookError(RuntimeError):
    pass


def clean_url(text):
    """The address, or "" when it is not one of Discord's."""
    t = (text or "").strip()
    return t if HOOK.fullmatch(t) else ""


def wants(cfg, kind):
    return bool(cfg.get("active") and clean_url(cfg.get("url")) and cfg.get("kinds", DEFAULT).get(kind))


def plain(text):
    """Names with _ or * must not turn into formatting."""
    return re.sub(r"([\\*_~`|>#\[\]()-])", r"\\\1", str(text))


def message(kind, server, who="", address=""):
    s = plain(server)
    where = "\n" + _tr("Address: {}").format(f"`{address}`") if address else ""
    return {"on": "🟢 " + _tr("**{}** is on. Come and play!").format(s) + where,
            "off": "⚪ " + _tr("**{}** was turned off.").format(s),
            "restart": "🔄 " + _tr("**{}** is restarting. It comes back soon.").format(s),
            "crash": "🔴 " + _tr("**{}** stopped by itself.").format(s),
            "again": "🔴 " + _tr("**{}** stopped by itself and is being started again.").format(s),
            "join": "➡️ " + _tr("**{}** joined {}.").format(plain(who), s),
            "leave": "⬅️ " + _tr("**{}** left {}.").format(plain(who), s),
            "address": "🌐 " + _tr("Address of **{}**: {}").format(s, f"`{address}`"),
            "backup": "💾 " + _tr("The world of **{}** was backed up.").format(s),
            "test": "👋 " + _tr("It works! The notices of **{}** will show up here.").format(s)}[kind]


def post(url, text, tries=3):
    """One message. Waits when Discord asks to slow down."""
    body = {"content": text[:1990], "username": "Igor's Box", "allowed_mentions": {"parse": []}}
    for n in range(tries):
        try:
            r = S.post(url, json=body, timeout=15, allow_redirects=False)
        except Exception as e:  # noqa: BLE001  (its text has the address, so it is not repeated)
            if n + 1 < tries:
                time.sleep(1)
                continue
            raise HookError(_tr("Could not reach Discord. Check your internet.")) from None
        if r.status_code in (200, 204):
            return
        if r.status_code in (401, 403, 404):
            raise HookError(_tr("Discord does not know this webhook anymore. Make another one in the channel settings."))
        if r.status_code == 429:
            try:
                wait = float(r.json().get("retry_after", 2))
            except Exception:  # noqa: BLE001
                wait = 2.0
            time.sleep(min(max(wait, 0.2), 30))
        else:
            time.sleep(1)
    raise HookError(_tr("Discord did not accept the message (error {}).").format(r.status_code))


class Sender:
    """One background thread. Notices close together go in one message, so many players joining do not become a flood."""

    def __init__(self, on_result=None, gather=1.0):
        self.q, self.on_result, self.gather, self.thread = queue.Queue(), on_result or (lambda sid, problem: None), gather, None
        self.lock, self.hurry = threading.Lock(), threading.Event()

    def put(self, sid, url, text):
        self.q.put((sid, url, text))
        with self.lock:
            if self.thread is None:
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()

    def _loop(self):
        while True:
            items = [self.q.get()]
            self.hurry.wait(self.gather)
            while len(items) < 15:
                try:
                    items.append(self.q.get_nowait())
                except queue.Empty:
                    break
            groups = {}
            for sid, url, text in items:
                groups.setdefault((sid, url), []).append(text)
            for (sid, url), texts in groups.items():
                try:
                    post(url, "\n".join(texts))
                    problem = ""
                except Exception as e:  # noqa: BLE001
                    problem = str(e) if isinstance(e, HookError) else _tr("Could not send to Discord.")
                try:
                    self.on_result(sid, problem)
                except Exception:  # noqa: BLE001  (the window may be gone)
                    pass
            for _ in items:
                self.q.task_done()

    def flush(self, limit=4):
        """Igor's Box is closing: give the last notices a moment to leave."""
        self.hurry.set()
        end = time.time() + limit
        while self.q.unfinished_tasks and time.time() < end:
            time.sleep(0.02)
        self.hurry.clear()
        return not self.q.unfinished_tasks
