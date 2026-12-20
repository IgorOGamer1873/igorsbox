"""Performance tab of the Server Manager: is there lag, in words, and three small charts."""
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from . import icons
from .i18n import _tr

LINE = {True: "#4c9bff", False: "#2a6fd6"}  # dark / light surface. Not the accent: red would look like an error


def clock(at):
    return time.strftime("%H:%M:%S", time.localtime(at))


class Chart(QWidget):
    """One line over time. `top` is the smallest height of the scale."""

    def __init__(self, title, top, show, hint=""):
        super().__init__()
        self.title, self.top, self.show_value, self.hint = title, top, show, hint
        self.data, self.cursor = [], None  # [(time, value or None)]
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(84)

    def sizeHint(self):
        return QSize(400, 88)

    def set_data(self, data, top=None):
        self.data = data
        self.top = top or self.top
        self.update()

    def area(self):
        return QRectF(58, 26, max(10, self.width() - 70), max(10, self.height() - 46))

    def span(self):
        end = self.data[-1][0] if self.data else time.time()
        return min(self.data[0][0] if self.data else end, end - 300), end

    def scale(self):
        return max([v for _t, v in self.data if v is not None] + [self.top])

    def where(self, t, v):
        a, (t0, t1), m = self.area(), self.span(), self.scale()
        return QPointF(a.left() + (t - t0) / (t1 - t0) * a.width(), a.bottom() - v / m * a.height())

    def paintEvent(self, _e):
        p, a, c = QPainter(self), self.area(), icons.colors
        p.setRenderHint(QPainter.Antialiasing)
        text, muted = QColor(c["text"]), QColor(c["muted"])
        known = [(t, v) for t, v in self.data if v is not None]
        p.setPen(text)
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(0, 0, self.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        w = p.fontMetrics().horizontalAdvance(self.title)
        f.setBold(False)
        p.setFont(f)
        p.setPen(muted)
        line = self.hint if not known else (_tr("now {}").format(self.show_value(self.data[-1][1])) if self.data[-1][1] is not None else _tr("now: no value")) + "  ·  " + _tr("lowest {}, highest {}").format(
            self.show_value(min(v for _t, v in known)), self.show_value(max(v for _t, v in known)))
        p.drawText(QRectF(w + 12, 0, self.width() - w - 12, 20), Qt.AlignLeft | Qt.AlignVCenter, line)
        grid = QColor(muted)
        grid.setAlpha(60)
        for k in (0, 0.5, 1):
            y = a.bottom() - k * a.height()
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            if k != 0.5:
                p.setPen(muted)
                p.drawText(QRectF(0, y - 9, 52, 18), Qt.AlignRight | Qt.AlignVCenter, self.show_value(self.scale() * k))
        t0, t1 = self.span()
        p.setPen(muted)
        p.drawText(QRectF(a.left(), a.bottom() + 2, 200, 18), Qt.AlignLeft | Qt.AlignVCenter, _tr("{} min ago").format(round((t1 - t0) / 60)))
        p.drawText(QRectF(a.right() - 100, a.bottom() + 2, 100, 18), Qt.AlignRight | Qt.AlignVCenter, _tr("now"))
        if not known:
            return
        color = QColor(LINE[text.lightness() > 128])
        path, last = QPainterPath(), None
        for t, v in self.data:
            if v is None:
                last = None
                continue
            pt = self.where(t, v)
            if last is None or t - last > 25:  # the server was off in between
                path.moveTo(pt)
                path.lineTo(pt + QPointF(0.1, 0))
            else:
                path.lineTo(pt)
            last = t
        p.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        if self.cursor is not None:
            t, v = min(known, key=lambda x: abs(self.where(x[0], 0).x() - self.cursor))
            pt = self.where(t, v)
            p.setPen(QPen(muted, 1))
            p.drawLine(QPointF(pt.x(), a.top()), QPointF(pt.x(), a.bottom()))
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(pt, 4, 4)

    def mouseMoveEvent(self, e):
        self.cursor = e.position().x()
        known = [(t, v) for t, v in self.data if v is not None]
        if known:
            t, v = min(known, key=lambda x: abs(self.where(x[0], 0).x() - self.cursor))
            QToolTip.showText(e.globalPosition().toPoint(), f"{clock(t)}\n{self.title}: {self.show_value(v)}", self)
        self.update()

    def leaveEvent(self, _e):
        self.cursor = None
        self.update()


class LagTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.srv = page, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        row = QHBoxLayout()
        self.pill, self.text, self.facts = QLabel(""), QLabel(""), QLabel("")
        self.pill.setObjectName("pill")
        row.addWidget(self.pill)
        row.addWidget(self.facts)
        row.addStretch()
        self.facts.setObjectName("muted")
        self.text.setWordWrap(True)
        cl.addLayout(row)
        cl.addWidget(self.text)
        lay.addWidget(card)
        self.tps = Chart(_tr("Speed (TPS)"), 20, lambda v: f"{v:.1f}", _tr("20 is perfect. Measured while this tab is open."))
        self.mem = Chart(_tr("Memory"), 512, lambda v: f"{v:.0f} MB")
        self.ppl = Chart(_tr("Players"), 4, lambda v: f"{v:.0f}")
        for c in (self.tps, self.mem, self.ppl):
            lay.addWidget(c, 1)
        note = QLabel(_tr("To measure the speed, Igor's Box asks the server every few seconds while this tab is open. The questions do not show up in the console, but they do in the server's own log."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)

    def set_server(self, srv):
        self.srv = srv
        self.show_now()

    def showEvent(self, e):
        super().showEvent(e)
        self.page.measure()
        self.show_now()

    def show_now(self):
        if not self.srv or not self.isVisible():
            return
        r = self.page.runner(self.srv)
        if not r or r.state != "running":
            state, title, text = "off", _tr("Turned off"), _tr("Start the server to measure it.")
            if r and r.state == "starting":
                title, text = _tr("Starting…"), ""
        else:
            state, title, text = r.meter.verdict()
        self.pill.setText(title)
        self.pill.setProperty("state", "" if state == "off" else state)
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        pts = list(r.meter.points) if r else []
        ms = r.meter.ms if r and r.state == "running" and r.meter.how == "tick" and pts and pts[-1].tps is not None else None
        self.facts.setText(_tr("Each step of the world takes {} ms (up to 50 is fine)").format(f"{ms:.1f}") if ms else "")
        self.tps.set_data([(x.at, x.tps) for x in pts])
        self.mem.set_data([(x.at, x.mem) for x in pts], self.srv.max_mem)
        self.ppl.set_data([(x.at, x.players) for x in pts])
