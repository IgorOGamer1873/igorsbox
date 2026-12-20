"""How well a server is running: TPS, memory and players over time (no Qt).

Measured on real servers: `tick query` exists since 1.20.3; before that, the age of the world asked twice gives the ticks per second.
Since 1.21.2 an empty server sleeps, and then no tick goes by: that is not lag."""
import re
import time
from collections import deque
from dataclasses import dataclass

from .i18n import _tr

KEEP = 720  # points
HEAD = r"^(?:\[[^\]]*\]\s*)+:\s+(?:System chat: )?"
AVG = re.compile(r"^Average time per tick: ([\d.,]+)\s*ms")
RATE = re.compile(HEAD + r"Target tick rate: ([\d.,]+) per second")
STATE = re.compile(HEAD + r"The game is (running normally|running|frozen|sprinting|lagging|not keeping up)[^<]*$")
PERC = re.compile(HEAD + r"Percentiles: P50")
AGE = re.compile(HEAD + r"(?:The time is|Time is|The game time is) (\d+)(?: tick\(s\))?\s*$")
UNKNOWN = re.compile(HEAD + r"(?:Unknown (?:or incomplete )?command.*|tick(?: query)?<--\[HERE\]|time query gametime<--\[HERE\])\s*$")
BEHIND = re.compile(r"Can't keep up!.*?(?:Running |running )(\d+)\s*ms")
ASLEEP = re.compile(HEAD + r"Server empty for \d+ seconds, pausing")
WAKE = re.compile(HEAD + r"\w{1,16} joined the game")


def num(t):
    return float(t.replace(",", "."))


@dataclass
class Point:
    at: float
    tps: float = None
    mem: int = None
    players: int = 0


class Meter:
    """Feed it the lines of the server; it says which ones were answers to its own questions (the console hides them)."""

    def __init__(self):
        self.points, self.behind = deque(maxlen=KEEP), deque(maxlen=200)
        self.reset()

    def reset(self):
        self.how, self.waiting, self.asked, self.age, self.rate = "tick", False, 0.0, None, 20.0
        self.tps = self.ms = self.measured = None
        self.asleep, self.frozen = False, False

    def question(self, now=None):
        """The command to send now ("" = there is no way to ask, or the last answer did not come yet)."""
        now = now or time.time()
        if self.waiting and now - self.asked < 15:
            return ""
        if not self.how:
            return ""
        self.waiting, self.asked = True, now
        return "tick query" if self.how == "tick" else "time query gametime"

    def feed(self, line, now=None):
        """True = this line answers our question."""
        now = now or time.time()
        if ASLEEP.search(line):
            self.asleep, self.tps, self.age = True, None, None
        elif WAKE.search(line):
            self.asleep, self.age = False, None
        m = BEHIND.search(line)
        if m:
            self.behind.append((now, int(m.group(1))))
        if not self.waiting or now - self.asked > 15:
            return False
        if UNKNOWN.search(line):
            if "HERE" in line:  # the second line of the refusal
                self.waiting = False
            elif self.how == "tick":
                self.how = "age"
                self.waiting = "incomplete" in line or "See below" in line
            else:
                self.how, self.waiting = "", False
            return True
        if self.how == "tick":
            if STATE.search(line):
                self.frozen = "frozen" in line
                return True
            m = RATE.search(line)
            if m:
                self.rate = num(m.group(1)) or 20.0
                return True
            m = AVG.search(line)
            if m:
                self.ms = num(m.group(1))
                self.tps = None if self.asleep else min(self.rate, 1000 / self.ms) if self.ms > 0 else self.rate
                self.measured = now
                return True
            if PERC.search(line):
                self.waiting = False
                return True
            return False
        m = AGE.search(line)
        if not m:
            return False
        self.waiting, ticks = False, int(m.group(1))
        if self.age and 0 <= now - self.age[0] < 2:  # too close together to count anything
            return True
        if self.age:
            speed = max(0.0, (ticks - self.age[1]) / (now - self.age[0]))
            self.tps, self.measured = min(20.0, speed), now
        self.age = (now, ticks)
        return True

    def sample(self, mem, players, now=None):
        now = now or time.time()
        fresh = self.measured and now - self.measured < 30 and not self.asleep
        self.points.append(Point(now, self.tps if fresh else None, mem, players))

    def verdict(self, limit_mb=0, now=None):
        """(pill state, title, what it means)"""
        now = now or time.time()
        lately = [ms for at, ms in self.behind if now - at < 300]
        last = self.points[-1] if self.points else None
        if self.asleep:
            return "off", _tr("Sleeping"), _tr("Nobody is playing, so Minecraft paused the world to save the PC. It wakes up when somebody joins.")
        if self.frozen:
            return "wait", _tr("Frozen"), _tr("Somebody used the command /tick freeze. /tick unfreeze puts the game back.")
        if last and last.tps is not None:
            rate = last.tps / self.rate
            if rate < 0.6:
                return "bad", _tr("A lot of lag"), _tr("The world runs at {}% of the normal speed: mobs stop and blocks come back after being broken. Lower the view distance and look for farms with too many mobs or items.").format(round(rate * 100))
            if rate < 0.93:
                return "wait", _tr("Some lag"), _tr("The world runs at {}% of the normal speed. Lowering the view distance in Settings usually helps the most.").format(round(rate * 100))
            if lately:
                return "wait", _tr("It choked a little"), _tr("It is fine now, but it fell behind {} time(s) in the last 5 minutes. That is normal while new places are being generated.").format(len(lately))
            return "on", _tr("Running well"), _tr("The server has no lag. If a player feels it, the problem is their internet or their PC.")
        if lately:
            return "wait", _tr("It choked a little"), _tr("It fell behind {} time(s) in the last 5 minutes.").format(len(lately))
        return "off", _tr("Measuring…") if self.how else _tr("No TPS here"), "" if self.how else _tr("This Minecraft version has no command that tells the speed. Memory and players still work.")
