"""Desper in the terminal (curses). Run:  igorsbox --desper   (Linux/macOS; Windows needs the windows-curses package).
Keys: c/m/n/p sort by CPU/Memory/Name/PID · g or Home top · j or arrows move · / filter · t toggle only-mine
      Press x to end (asks y/n), X to force end (asks y/n) · space pause updates · q quit"""
import time

from .i18n import _tr
from . import desper


def run(stdscr):
    import curses
    curses.curs_set(0)
    stdscr.timeout(250)
    sampler = desper.Sampler()
    procs, stats = sampler.snapshot()
    last, sort, top, cur, flt, mine, frozen, msg = time.time(), "cpu", 0, 0, "", True, False, ""

    def view():
        q = flt.lower()
        rows = [p for p in procs if (not mine or p.mine) and (not q or q in p.name.lower() or q in str(p.pid) or q in p.cmd.lower())]
        return desper.sort_procs(rows, sort)

    def ask(text):
        h, w = stdscr.getmaxyx()
        stdscr.addstr(h - 1, 0, (text + " [y/N] ")[:w - 1].ljust(w - 1), curses.A_REVERSE)
        stdscr.refresh()
        stdscr.timeout(-1)
        ch = stdscr.getch()
        stdscr.timeout(250)
        return ch in (ord("y"), ord("Y"))

    def prompt(label):
        h, w = stdscr.getmaxyx()
        curses.curs_set(1)
        curses.echo()
        stdscr.addstr(h - 1, 0, label.ljust(w - 1), curses.A_REVERSE)
        stdscr.timeout(-1)
        s = stdscr.getstr(h - 1, len(label), 60).decode(errors="ignore")
        stdscr.timeout(250)
        curses.noecho()
        curses.curs_set(0)
        return s

    while True:
        if not frozen and time.time() - last > 2:
            procs, stats = sampler.snapshot()
            last = time.time()
        rows = view()
        cur = max(0, min(cur, len(rows) - 1))
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        stdscr.addstr(0, 0, ("Desper  " + _tr("CPU {:.0f}%  Memory {} / {}  Up {}").format(
            stats.cpu, desper.fmt_bytes(stats.mem_used), desper.fmt_bytes(stats.mem_total), desper.fmt_uptime(stats.uptime)))[:w - 1], curses.A_BOLD)
        stdscr.addstr(1, 0, (_tr("Sort: {}  Filter: {}  Only mine: {}  {}").format(sort, flt or "-", mine, "[paused]" if frozen else ""))[:w - 1])
        stdscr.addstr(2, 0, f"{'PID':>7} {'CPU%':>6} {'MEM':>9}  {'USER':<10} NAME"[:w - 1], curses.A_REVERSE)
        body = h - 5
        if cur < top:
            top = cur
        if cur >= top + body:
            top = cur - body + 1
        for i, p in enumerate(rows[top:top + body]):
            line = f"{p.pid:>7} {p.cpu:>6.1f} {desper.fmt_bytes(p.rss):>9}  {p.user[:10]:<10} {p.name}"
            stdscr.addstr(3 + i, 0, line[:w - 1], curses.A_REVERSE if top + i == cur else 0)
        stdscr.addstr(h - 2, 0, (msg or "c/m/n/p sort · g top · / filter · t mine · x end · X force · space pause · q quit")[:w - 1])
        stdscr.refresh()
        ch = stdscr.getch()
        if ch == -1:
            continue
        msg = ""
        if ch in (ord("q"), 27):
            return
        elif ch in (ord("c"), ord("m"), ord("n"), ord("p")):
            sort, cur, top = {"c": "cpu", "m": "ram", "n": "name", "p": "pid"}[chr(ch)], 0, 0
        elif ch in (ord("g"), curses.KEY_HOME):
            cur, top = 0, 0
        elif ch in (curses.KEY_DOWN, ord("j")):
            cur += 1
        elif ch in (curses.KEY_UP,):
            cur -= 1
        elif ch == curses.KEY_NPAGE:
            cur += body
        elif ch == curses.KEY_PPAGE:
            cur -= body
        elif ch == ord("t"):
            mine = not mine
        elif ch == ord(" "):
            frozen = not frozen
        elif ch == ord("/"):
            flt, cur, top = prompt("/ ").strip(), 0, 0
        elif ch in (ord("x"), ord("X")) and rows:
            p = rows[cur]
            why = desper.check_end(p)
            if why:
                msg = why
            elif ask((_tr("Force end {}?") if ch == ord("X") else _tr("End {}?")).format(f"{p.name} ({p.pid})")
                     + (" " + _tr("(looks important!)") if p.critical else "")):
                ok, m = desper.end(p, force=(ch == ord("X")))
                msg = m or _tr("Done.")
                procs, stats = sampler.snapshot()


def main():
    if not desper.AVAILABLE:
        raise SystemExit(_tr("Desper needs the psutil package. Arch: sudo pacman -S python-psutil · Other: pip install psutil"))
    import curses
    curses.wrapper(run)


if __name__ == "__main__":
    main()
