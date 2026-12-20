"""The map of a world: drag to move, wheel to zoom, and a mode to choose chunks."""
import collections
import math
import threading

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .i18n import _tr
from . import world as W, worldmap as M
from .ui import ui_call

SIDE = M.SIDE
ZOOMS = [1 / 32, 1 / 16, 1 / 8, 1 / 4, 1 / 2, 1, 2, 3, 4, 6, 8, 12, 16]
FULL = 40  # regions kept in full size; of the others only a small picture stays
DOTS = {"spawn": "#f6c177", "player": "#58a6ff", "found": "#e5383b"}


class Loader:
    """Makes the pictures outside the window thread, the ones in sight first."""

    def __init__(self, got):
        self.got, self.want, self.cond, self.over, self.round = got, [], threading.Condition(), False, 0
        self.thread = None

    def ask(self, jobs):
        """jobs: [(key, file, dimension)], the most important first"""
        with self.cond:
            self.want = list(jobs)
            if not self.thread and jobs:
                self.thread = threading.Thread(target=self._work, daemon=True)
                self.thread.start()
            self.cond.notify()

    def stop(self):
        with self.cond:
            self.over, self.want = True, []
            self.cond.notify()

    def _work(self):
        while True:
            with self.cond:
                while not self.want and not self.over:
                    self.cond.wait()
                if self.over:
                    return
                key, f, dim = self.want.pop(0)
            t = raw = None
            try:
                t = M.tile(f, dim, lambda: self.over)
                raw = M.paint(t) if t else None
            except (OSError, ValueError, MemoryError):
                pass
            if self.over:
                return
            self.got(key, t, raw)


class MapView(QWidget):
    under_mouse = Signal(str)
    chosen = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(320, 220)
        self.setCursor(Qt.OpenHandCursor)
        self.dim, self.files = None, {}
        self.cx = self.cz = 0.0
        self.zoom = 1.0
        self.full, self.small, self.failed = collections.OrderedDict(), {}, set()
        self.marks, self.marked, self.picking = [], set(), False
        self.drag = self.box = None
        self.loader = None

    # --- what it shows
    def show_dim(self, dim, marks=(), at=None):
        self.close_loader()
        self.dim, self.files = dim, dim.regions() if dim else {}
        self.full.clear()
        self.small.clear()
        self.failed.clear()
        self.marked = set()
        self.marks = list(marks)
        self.loader = Loader(lambda *a, me=dim: ui_call(lambda: self.got_tile(me, *a)))
        if at:
            self.cx, self.cz = at
        elif self.files:
            rx, rz = min(self.files, key=lambda r: r[0] ** 2 + r[1] ** 2)
            self.cx, self.cz = rx * SIDE + 256, rz * SIDE + 256
        self.chosen.emit(0)
        self.ask_tiles()
        self.update()

    def close_loader(self):
        if self.loader:
            self.loader.stop()
            self.loader = None

    def go_to(self, x, z, zoom=None):
        self.cx, self.cz = float(x), float(z)
        if zoom:
            self.zoom = zoom
        self.ask_tiles()
        self.update()

    def pick_chunks(self, on):
        self.picking = on
        self.setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)
        self.box = None
        if not on:
            self.marked = set()
            self.chosen.emit(0)
        self.update()

    def ready(self):
        """True when everything in sight has its picture."""
        return all(k in self.small or k in self.failed for k in self.seen())

    def got_tile(self, dim, key, tile, raw):
        if dim is not self.dim:
            return
        if raw is None:
            self.failed.add(key)
        else:
            img = QImage(raw, SIDE, SIDE, SIDE * 4, QImage.Format_ARGB32)
            self.small[key] = QPixmap.fromImage(img.scaled(64, 64, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            self.full[key] = (QPixmap.fromImage(img), tile)
            seen = set(self.seen())
            for old in list(self.full):
                if len(self.full) <= FULL:
                    break
                if old not in seen or len(seen) > FULL:
                    del self.full[old]
        self.update()

    # --- places
    def to_world(self, p):
        return self.cx + (p.x() - self.width() / 2) / self.zoom, self.cz + (p.y() - self.height() / 2) / self.zoom

    def to_screen(self, x, z):
        return QPointF((x - self.cx) * self.zoom + self.width() / 2, (z - self.cz) * self.zoom + self.height() / 2)

    def seen(self):
        """The regions in sight that exist, from the middle to the edges."""
        x0, z0 = self.to_world(QPointF(0, 0))
        x1, z1 = self.to_world(QPointF(self.width(), self.height()))
        out = [k for k in self.files if x0 < (k[0] + 1) * SIDE and k[0] * SIDE < x1 and z0 < (k[1] + 1) * SIDE and k[1] * SIDE < z1]
        return sorted(out, key=lambda k: (k[0] * SIDE + 256 - self.cx) ** 2 + (k[1] * SIDE + 256 - self.cz) ** 2)

    def ask_tiles(self):
        if self.loader:
            far = self.zoom <= 1 / 8
            self.loader.ask([(k, self.files[k], self.dim.id) for k in self.seen()[:400] if k not in self.failed and k not in (self.small if far or len(self.full) >= FULL else self.full)])

    # --- drawing
    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#12151a"))
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 1)
        for k in self.seen():
            a = self.to_screen(k[0] * SIDE, k[1] * SIDE)
            r = QRectF(a.x(), a.y(), SIDE * self.zoom, SIDE * self.zoom)
            full = self.full.get(k)
            pm = full[0] if full and self.zoom > 1 / 8 else self.small.get(k)
            if pm:
                p.drawPixmap(r, pm, QRectF(pm.rect()))
            else:
                p.fillRect(r.adjusted(1, 1, -1, -1), QColor("#1b2028"))
                if r.width() > 120:
                    p.setPen(QColor("#8b95a5"))
                    p.drawText(r, Qt.AlignCenter, _tr("This piece could not be read") if k in self.failed else _tr("Drawing…"))
        if self.picking and self.zoom >= 0.5:
            self._grid(p)
        if self.marked:
            s = 16 * self.zoom
            for x, z in self.marked:
                a = self.to_screen(x * 16, z * 16)
                if -s < a.x() < self.width() and -s < a.y() < self.height():
                    p.fillRect(QRectF(a.x(), a.y(), s, s), QColor(229, 56, 59, 120))
        if self.box:
            x0, z0, x1, z1 = self._cells()
            p.setPen(QPen(QColor("#ffffff"), 1))
            p.drawRect(QRectF(self.to_screen(x0 * 16, z0 * 16), self.to_screen((x1 + 1) * 16, (z1 + 1) * 16)))
        self._marks(p)
        p.end()

    def _grid(self, p):
        p.setPen(QColor(255, 255, 255, 35))
        x0, z0 = self.to_world(QPointF(0, 0))
        x, z = math.floor(x0 / 16) * 16, math.floor(z0 / 16) * 16
        while (a := self.to_screen(x, 0).x()) < self.width():
            p.drawLine(QPointF(a, 0), QPointF(a, self.height()))
            x += 16
        while (b := self.to_screen(0, z).y()) < self.height():
            p.drawLine(QPointF(0, b), QPointF(self.width(), b))
            z += 16

    def _marks(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        fm, used = QFontMetricsF(self.font()), []
        for x, z, text, kind in self.marks:
            a = self.to_screen(x + 0.5, z + 0.5)
            if not self.rect().adjusted(-200, -20, 20, 20).contains(a.toPoint()):
                continue
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.setBrush(QColor(DOTS[kind]))
            p.drawEllipse(a, 5.5, 5.5)
            box = QRectF(a.x() + 9, a.y() - fm.height() / 2 - 2, fm.horizontalAdvance(text) + 10, fm.height() + 4)
            if not text or any(box.intersects(u) for u in used):  # names one over the other cannot be read
                continue
            used.append(box)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(10, 12, 16, 190))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignCenter, text)

    # --- mouse and keyboard
    def _cells(self):
        (ax, az), (bx, bz) = self.box
        xs, zs = sorted((math.floor(ax / 16), math.floor(bx / 16))), sorted((math.floor(az / 16), math.floor(bz / 16)))
        return xs[0], zs[0], xs[1], zs[1]

    def mousePressEvent(self, e):
        if self.picking and e.button() in (Qt.LeftButton, Qt.RightButton):
            at = self.to_world(e.position())
            self.box, self.drag = [at, at], e.button()
        elif e.button() in (Qt.LeftButton, Qt.MiddleButton):
            self.drag = (e.position(), self.cx, self.cz)
            self.setCursor(Qt.ClosedHandCursor)
        self.update()

    def mouseMoveEvent(self, e):
        if self.box:
            self.box[1] = self.to_world(e.position())
            self.update()
        elif self.drag:
            p, cx, cz = self.drag
            self.cx, self.cz = cx - (e.position().x() - p.x()) / self.zoom, cz - (e.position().y() - p.y()) / self.zoom
            self.update()
        self.tell(e.position())

    def mouseReleaseEvent(self, e):
        if self.box:
            x0, z0, x1, z1 = self._cells()
            have = set()
            for k in {(x >> 5, z >> 5) for x in range(x0, x1 + 32, 32) for z in range(z0, z1 + 32, 32)} | {(x1 >> 5, z1 >> 5), (x0 >> 5, z1 >> 5), (x1 >> 5, z0 >> 5)}:
                if k in self.files:
                    have |= W.present(self.files[k])
            cells = {(x, z) for x, z in have if x0 <= x <= x1 and z0 <= z <= z1}
            if self.drag == Qt.RightButton:
                self.marked -= cells
            elif len(cells) == 1 and cells <= self.marked:  # clicking a chosen one again leaves it out
                self.marked -= cells
            else:
                self.marked |= cells
            self.chosen.emit(len(self.marked))
        else:
            self.setCursor(Qt.OpenHandCursor)
        self.box = self.drag = None
        self.ask_tiles()
        self.update()

    def tell(self, pos):
        x, z = (math.floor(v) for v in self.to_world(pos))
        full, text = self.full.get((x // SIDE, z // SIDE)), f"X {x}  Z {z}"
        at = full and full[1].at(x % SIDE, z % SIDE)
        if at:
            from . import gamelang
            text = f"X {x}  Y {at[1]}  Z {z}  ·  {gamelang.name('minecraft:' + at[0] if ':' not in at[0] else at[0])}"
        self.under_mouse.emit(text + "  ·  " + _tr("chunk {} {}").format(x >> 4, z >> 4))

    def step_zoom(self, up, at=None):
        at = at or QPointF(self.width() / 2, self.height() / 2)
        x, z = self.to_world(at)
        i = min(range(len(ZOOMS)), key=lambda n: abs(ZOOMS[n] - self.zoom))
        self.zoom = ZOOMS[max(0, min(len(ZOOMS) - 1, i + (1 if up else -1)))]
        self.cx, self.cz = x - (at.x() - self.width() / 2) / self.zoom, z - (at.y() - self.height() / 2) / self.zoom  # the place under the mouse stays there
        self.ask_tiles()
        self.update()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if d:
            self.step_zoom(d > 0, e.position())

    def keyPressEvent(self, e):
        step = 80 / self.zoom
        move = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}.get(e.key())
        if move:
            self.go_to(self.cx + move[0], self.cz + move[1])
        elif e.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.step_zoom(True)
        elif e.key() == Qt.Key_Minus:
            self.step_zoom(False)
        else:
            super().keyPressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.ask_tiles()
