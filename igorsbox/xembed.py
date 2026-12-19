"""Find the window of an app we started, so Igor's Box can show it inside its own window (X11 / XWayland only, no Qt).

How it works: Igor's Box must itself be an X11 client (Qt platform "xcb"; on a Wayland desktop that means XWayland).
The app is started with environment variables that make it use X11 too, then we watch the X server for a new
top-level window that belongs to the app (its process tree, or a matching WM_CLASS) and the UI reparents it
into a widget. Nothing here changes the app itself."""
import os
import time

from .i18n import _tr

try:
    import psutil
except ImportError:
    psutil = None
try:
    from Xlib import X, Xatom, display, error, protocol
except ImportError:  # python-xlib is optional: the UI explains what to install
    X = None

MIN_W, MIN_H = 100, 60
SKIP_TYPES = ("NOTIFICATION", "DOCK", "TOOLTIP", "POPUP_MENU", "DROPDOWN_MENU", "COMBO", "DND", "MENU", "SPLASH", "DESKTOP")
X11_ENV = {"GDK_BACKEND": "x11", "QT_QPA_PLATFORM": "xcb", "SDL_VIDEODRIVER": "x11", "MOZ_ENABLE_WAYLAND": "0",
           "ELECTRON_OZONE_PLATFORM_HINT": "x11", "CLUTTER_BACKEND": "x11", "XDG_SESSION_TYPE": "x11"}


def available():
    """(True, '') or (False, reason)."""
    if os.name != "posix":
        return False, _tr("Running apps inside Igor's Box is only available on Linux for now.")
    if X is None:
        return False, _tr("This needs the python-xlib package. Arch: sudo pacman -S python-xlib · Other: pip install python-xlib")
    if not os.environ.get("DISPLAY"):
        return False, _tr("No X11 display found. Start Igor's Box in X11 mode (Settings → Window).")
    try:
        display.Display().close()
    except Exception:  # noqa: BLE001
        return False, _tr("Could not connect to the X11 display.")
    return True, ""


def child_env():
    """Environment changes that make toolkits use X11 instead of Wayland (a None value removes the variable)."""
    return {**X11_ENV, "WAYLAND_DISPLAY": None}  # None = remove the variable


def prepare_argv(argv):
    """Flatpak apps ignore our environment, so ask flatpak to hide the Wayland socket from them."""
    argv = list(argv)
    if len(argv) >= 2 and os.path.basename(argv[0]) == "flatpak" and argv[1] == "run" and "--nosocket=wayland" not in argv:
        argv.insert(2, "--nosocket=wayland")
    return argv


def process_tree(pid):
    pids = {pid}
    if psutil:
        try:
            pids.update(c.pid for c in psutil.Process(pid).children(recursive=True))
        except Exception:  # noqa: BLE001
            pass
    return pids


def class_hints(argv, desktop_id=""):
    """Lower-case words a window class of this app is likely to contain."""
    hints = set()
    for a in argv[:3]:
        b = os.path.basename(a).lower()
        if b and not b.startswith("-") and b not in ("env", "flatpak", "run", "sh", "bash", "python3", "python"):
            hints.add(b.split(".")[0])
    if desktop_id:
        stem = desktop_id.lower().removesuffix(".desktop")
        hints.add(stem)
        hints.add(stem.split(".")[-1])
    return {h for h in hints if len(h) >= 3}


class Watcher:
    """Looks for new top-level windows on the X server."""

    def __init__(self):
        self.d = display.Display()
        self.root = self.d.screen().root
        self.me = os.getpid()
        self.atoms = {n: self.d.intern_atom(n) for n in ("_NET_WM_PID", "_NET_WM_WINDOW_TYPE", "_NET_WM_NAME")}
        self.before = {w["id"] for w in self.windows()}
        self.taken = set()

    def close(self):
        try:
            self.d.close()
        except Exception:  # noqa: BLE001
            pass

    def _walk(self, win, depth):
        try:
            kids = win.query_tree().children
        except error.XError:
            return
        for c in kids:
            yield c
            if depth > 0:
                yield from self._walk(c, depth - 1)

    def windows(self):
        """Viewable windows that look like application windows."""
        out = []
        for w in self._walk(self.root, 3):
            try:
                if w.get_attributes().map_state != X.IsViewable:
                    continue
                pid_prop = w.get_full_property(self.atoms["_NET_WM_PID"], X.AnyPropertyType)
                cls = w.get_wm_class()
                if pid_prop is None and not cls:
                    continue  # a window-manager frame or a helper window
                g = w.get_geometry()
                if g.width < MIN_W or g.height < MIN_H:
                    continue
                types = w.get_full_property(self.atoms["_NET_WM_WINDOW_TYPE"], X.AnyPropertyType)
                names = [self.d.get_atom_name(a) for a in (types.value if types else [])]
                if any(n.endswith(t) for n in names for t in SKIP_TYPES):
                    continue
                out.append({"id": w.id, "pid": int(pid_prop.value[0]) if pid_prop is not None and len(pid_prop.value) else 0,
                            "class": " ".join(cls).lower() if cls else "", "w": g.width, "h": g.height})
            except (error.XError, AttributeError, IndexError):
                continue
        return out

    def find(self, pids, hints):
        """Id of a new window of the app (process tree first, then class name), or 0."""
        new = [w for w in self.windows() if w["id"] not in self.before and w["id"] not in self.taken and w["pid"] != self.me]
        for w in new:
            if w["pid"] in pids:
                return w["id"]
        for w in new:
            if hints and any(h in w["class"] for h in hints):
                return w["id"]
        return 0

    def wait(self, pids_fn, hints, timeout=25.0, step=0.3):
        """Blocking helper for tests and scripts: poll until a window shows up."""
        end = time.time() + timeout
        while time.time() < end:
            wid = self.find(pids_fn(), hints)
            if wid:
                return wid
            time.sleep(step)
        return 0


def close_window(wid):
    """Politely ask a window to close (WM_DELETE_WINDOW). Returns True if the request was sent."""
    if X is None:
        return False
    try:
        d = display.Display()
        w = d.create_resource_object("window", wid)
        proto, delete = d.intern_atom("WM_PROTOCOLS"), d.intern_atom("WM_DELETE_WINDOW")
        ev = protocol.event.ClientMessage(window=w, client_type=proto, data=(32, [delete, X.CurrentTime, 0, 0, 0]))
        w.send_event(ev, event_mask=X.NoEventMask)
        d.flush()
        d.sync()
        d.close()
        return True
    except Exception:  # noqa: BLE001
        return False
