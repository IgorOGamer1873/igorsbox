"""One family of line icons (Lucide, ISC licence in assets/icons/LICENSE), always in the colour of the theme."""
import weakref
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton

from . import paths

FOLDER = Path(__file__).parent / "assets" / "icons"
colors = {"text": "#e6e9ee", "muted": "#8b95a5", "accent": "#e5383b", "on_accent": "#ffffff"}  # replaced by retint()
_text, _used, _kept = {}, [], []


def svg(name, color):
    if name not in _text:
        _text[name] = (FOLDER / f"{name}.svg").read_text(encoding="utf-8")
    return _text[name].replace("currentColor", color)


def pixmap(name, color="text", size=20, gap=0):
    """Drawn at twice the size, so it stays sharp on big-pixel screens. `gap` is empty space at the right."""
    pm = QPixmap((size + gap) * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg(name, colors.get(color, color)).encode())).render(p, QRectF(0, 0, size * 2, size * 2))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def icon(name, color="text", size=24, gap=0):
    ic = QIcon(pixmap(name, color, size, gap))
    ic.addPixmap(pixmap(name, "muted", size, gap), QIcon.Disabled)
    return ic


def dress(target, name, color):
    """Qt leaves almost no space between the icon and the text of a push button, so the icon brings its own."""
    if isinstance(target, QPushButton) and target.text() and target.text()[0] != " ":
        target.setIconSize(QSize(21, 16))
        target.setIcon(icon(name, color, 16, 5))
    else:
        target.setIcon(icon(name, color))


def put(target, name, color="text"):
    """Give a button or action its icon and keep it in the right colour when the theme changes."""
    global _used
    dress(target, name, color)
    _used = [u for u in _used if u[0]() is not None and u[0]() is not target] + [(weakref.ref(target), name, color)]
    return target


def label(lb, name, color="text", size=24):
    """The same for a QLabel."""
    lb.setPixmap(pixmap(name, color, size))
    _used.append((weakref.ref(lb), name, (color, size)))
    return lb


def keep(widget, fn):
    """Runs fn(widget) now and again whenever the theme changes."""
    fn(widget)
    _kept.append((weakref.ref(widget), fn))


def retint(c):
    colors.update({k: c[k] for k in colors})
    for ref, fn in list(_kept):
        try:
            if ref() is not None:
                fn(ref())
        except RuntimeError:
            pass
    for ref, name, how in list(_used):
        t = ref()
        try:
            if t is not None:
                t.setPixmap(pixmap(name, *how)) if isinstance(how, tuple) else dress(t, name, how)
        except RuntimeError:  # the Qt object is gone
            pass


def file(name, color):
    """A coloured copy on disk, for the style sheet."""
    f = paths.CACHE / "theme" / f"{name}-{color.strip('#')}.svg"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(svg(name, color), encoding="utf-8")
    return f.as_posix()
