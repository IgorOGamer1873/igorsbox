"""Igor's Box GUI (PySide6)."""
import html
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QObject, Signal, Slot, QSize, QProcess, QTimer, QUrl
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QImage, QPixmap, QPainter, QColor, QPalette, QDesktopServices, QFont
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QTextBrowser, QStyledItemDelegate,
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QSpinBox, QSplitter, QStackedWidget,
    QStyle, QToolBar, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QInputDialog, QScrollArea, QSystemTrayIcon,
)
import dataclasses

from .i18n import _tr
from . import paths, sources, curseforge, installer, modrinth, skins, accounts as accmod
from . import __version__
from . import java as javamod
from .skin3d import SkinView3D
from .core import Settings, Progress, Cancelled, apply_proxy
from .i18n import T
from . import diary, gamelog, modpacks, worldbackups, worldfiles
from .instances import Instance, list_instances

LOGO = Path(__file__).parent / "assets" / "igorsbox.svg"
ACCENT = "#e5383b"  # default accent; the real one comes from Settings (see apply_theme)
LOADER_COLORS = {"fabric": "#c2a36b", "forge": "#5a78b5", "neoforge": "#e07b39", "quilt": "#9b6bd1", "legacy-fabric": "#8a7a5c"}


def legacy_qss(c):
    """Object-name based styles used by the home page, sidebar and dialogs."""
    return f"""
#sidebar {{ background:{c['panel']}; border-right:1px solid {c['border']}; }}
#brandbtn {{ background:transparent; border:none; text-align:left; font-size:21px; font-weight:700; color:{c['text']}; padding:4px; }}
#brandbtn:hover {{ background:{c['hover']}; border-radius:8px; }}
#navitem {{ text-align:left; background:transparent; border:1px solid transparent; border-radius:8px; padding:9px 12px; color:{c['text']}; font-weight:600; }}
#navitem:hover {{ background:{c['hover']}; }}
#navitem:checked {{ background:{c['accent_soft']}; border:1px solid {c['accent']}; color:{c['text']}; }}
#hero {{ font-size:30px; font-weight:700; color:{c['text']}; }}
#card {{ background:{c['card']}; border:1px solid {c['border']}; border-radius:12px; }}
#muted {{ color:{c['muted']}; font-style:italic; }}
#code {{ font-size:30px; font-weight:700; color:{c['accent']}; letter-spacing:4px; }}
QListWidget#instances {{ border:none; border-radius:0; background:{c['bg']}; }}
QListWidget#instances::item {{ border-radius:8px; padding:6px; }}
QPushButton:default {{ background:{c['accent']}; color:{c['on_accent']}; font-weight:600; border:none; }}
QPushButton:flat {{ background:transparent; border:none; color:{c['muted']}; }}
QPushButton:flat:hover {{ color:{c['accent']}; }}
QStatusBar {{ background:{c['panel']}; color:{c['muted']}; }}
QSplitter::handle {{ background:{c['border']}; }}
QToolButton::menu-indicator {{ image:none; }}
"""


def apply_theme(app, settings=None):
    from . import theme
    name = settings["theme"] if settings else "dark"
    acc = settings["accent"] if settings else "red"
    size = int(settings["ui_font_size"]) if settings else 10
    c = theme.colors(name, acc)
    app.setStyle("Fusion")
    p = QPalette()
    for role, col in ((QPalette.Window, c["bg"]), (QPalette.WindowText, c["text"]), (QPalette.Base, c["input"]),
                      (QPalette.AlternateBase, c["card"]), (QPalette.Text, c["text"]), (QPalette.Button, c["card"]),
                      (QPalette.ButtonText, c["text"]), (QPalette.Highlight, c["accent"]),
                      (QPalette.HighlightedText, c["on_accent"]), (QPalette.ToolTipBase, c["card"]),
                      (QPalette.ToolTipText, c["text"]), (QPalette.PlaceholderText, c["muted"]),
                      (QPalette.Link, c["accent"])):
        p.setColor(role, QColor(col))
    app.setPalette(p)
    app.setStyleSheet(theme.qss(c, size) + legacy_qss(c))


# ---------- thread -> UI bridge ----------
class _Bridge(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run)

    @Slot(object)
    def _run(self, fn):
        fn()


_bridge = None


def init():
    global _bridge
    _bridge = _Bridge()


def ui_call(fn):
    _bridge.call.emit(fn)


def run_async(fn, ok=None, fail=None, *args):
    def work():
        try:
            res = fn(*args)
        except Exception as e:  # noqa: BLE001
            if fail:
                ui_call(lambda e=e: fail(e))
            return
        if ok:
            ui_call(lambda: ok(res))

    threading.Thread(target=work, daemon=True).start()


def app_icon():
    return QIcon(str(LOGO))


def instance_icon(loader, custom=""):
    if custom and Path(custom).is_file():
        pm = QPixmap(custom)
        if not pm.isNull():
            return QIcon(pm.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(LOGO)).render(p)
    if loader in LOADER_COLORS:
        p.setBrush(QColor(LOADER_COLORS[loader]))
        p.setPen(QColor("#14171b"))
        p.drawEllipse(40, 40, 22, 22)
        p.setPen(QColor("#ffffff"))
        f = QFont()
        f.setBold(True)
        f.setPixelSize(13)
        p.setFont(f)
        p.drawText(40, 40, 22, 22, Qt.AlignCenter, loader[0].upper())
    p.end()
    return QIcon(pm)


def mono_icon(icon, color, size=26):
    """Recolour a one-colour standard icon so it stays visible on dark and light themes."""
    pm = icon.pixmap(size, size)
    p = QPainter(pm)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(pm.rect(), QColor(color))
    p.end()
    return QIcon(pm)


def hide_console(proc):
    """Windows: do not pop up a console window for java.exe (best effort)."""
    if paths.IS_WIN:
        try:
            proc.setCreateProcessArgumentsModifier(lambda a: setattr(a, "flags", a.flags | 0x08000000))  # CREATE_NO_WINDOW
        except Exception:  # noqa: BLE001
            pass


def err_text(e):
    return str(e) or e.__class__.__name__


# ---------- dialogs ----------
class EscDialog(QDialog):
    """Dialog that always closes with Esc."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self.reject)


class TallRows(QStyledItemDelegate):
    """Rows with several lines: symbols such as ✖ or ○ come from taller fonts, and without spare height Qt hides the last lines ("…")."""

    def sizeHint(self, option, index):
        r = super().sizeHint(option, index)
        r.setHeight(r.height() + 4 * (str(index.data() or "").count("\n") + 1))
        return r


class ProgressDialog(EscDialog):
    def __init__(self, parent, title, cancel):
        super().__init__(parent)
        self.setWindowTitle("Igor's Box")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.cancel_ev = cancel
        lay = QVBoxLayout(self)
        t = QLabel(f"<b>{title}</b>")
        self.label = QLabel(_tr('Starting…'))
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        btn = QPushButton(_tr('Cancel'))
        btn.clicked.connect(self.reject)
        for w in (t, self.label, self.bar, btn):
            lay.addWidget(w)

    def update_(self, text, frac):
        self.label.setText(text)
        if frac < 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(frac * 1000))

    def reject(self):
        self.cancel_ev.set()
        super().reject()


class ConsoleWindow(QWidget):
    """Live game console with level colours, filters, search, copy and (optional) upload."""

    def __init__(self, title, settings=None):
        super().__init__()
        from .ui_logview import LogView
        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self.close)
        self.setWindowTitle(_tr('{} — Console').format(title))
        self.resize(900, 520)
        lay = QVBoxLayout(self)
        self.log = LogView(settings, title)
        row = QHBoxLayout()
        self.kill = QPushButton(_tr('Kill game'))
        row.addStretch()
        row.addWidget(self.kill)
        lay.addWidget(self.log, 1)
        lay.addLayout(row)

    def add(self, s):
        self.log.append_text(s)


class NewInstanceDialog(EscDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(_tr('New Instance'))
        self.resize(760, 560)
        self.data = None
        self.versions, self.supported, self.touched = [], None, False
        lay = QVBoxLayout(self)
        form = self.form = QFormLayout()
        self.name = QLineEdit()
        self.name.textEdited.connect(lambda _: setattr(self, "touched", True))
        self.loader = QComboBox()
        for k, label in sources.LOADERS.items():
            self.loader.addItem(label, k)
        self.lver = QComboBox()
        form.addRow(_tr('Name'), self.name)
        form.addRow(_tr('Mod loader'), self.loader)
        form.addRow(_tr('Loader version'), self.lver)
        lay.addLayout(form)
        row = QHBoxLayout()
        self.chk = {}
        for key, label, on in (("release", _tr('Releases'), True), ("snapshot", _tr('Snapshots'), False),
                               ("old_snapshot", _tr('Old snapshots'), False), ("old_beta", _tr('Betas'), False), ("old_alpha", _tr('Alphas'), False),
                               ("experiment", _tr('Experiments'), False)):
            c = QCheckBox(label)
            c.setChecked(on)
            c.toggled.connect(self.fill)
            self.chk[key] = c
            row.addWidget(c)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        self.source = QComboBox()
        self.source.addItem(_tr('All sources'), "")
        self.source.addItem("Mojang", "mojang")
        self.source.addItem(_tr('Prism only (removed by Mojang)'), "prism")
        self.source.currentIndexChanged.connect(self.fill)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Search all versions (e.g. 12w49a)…'))
        self.search.textChanged.connect(self.fill)
        row2.addWidget(self.source)
        row2.addWidget(self.search, 1)
        lay.addLayout(row2)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([_tr('Version'), _tr('Released'), _tr('Type'), _tr('Source')])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 220)
        self.tree.currentItemChanged.connect(self.on_select)
        lay.addWidget(self.tree, 1)
        self.status = QLabel(_tr('Loading versions…'))
        self.status.setObjectName("muted")
        lay.addWidget(self.status)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.loader.currentIndexChanged.connect(self.on_loader)
        self.lver.setVisible(False)
        form.labelForField(self.lver).setVisible(False)
        run_async(sources.minecraft_versions, self._got, self._err)

    def _got(self, v):
        self.versions = v
        m = sum(x["source"] == "mojang" for x in v)
        msg = _tr('{} versions — Mojang: {}, Prism-only: {}').format(len(v), m, len(v) - m)
        for name, st in sources.STATUS.items():
            if st != "ok":
                msg += _tr('   ⚠ {} failed: {}').format(name, st[:90])
        self.status.setText(msg)
        self.fill()

    def _err(self, e):
        self.status.setText(_tr('Error: {}').format(err_text(e)))

    def on_loader(self):
        k = self.loader.currentData()
        self.lver.clear()
        self.lver.setVisible(k != "vanilla")
        self.form.labelForField(self.lver).setVisible(k != "vanilla")
        if k == "vanilla":
            self.supported = None
            self.fill()
            return
        self.status.setText(_tr('Loading {} versions…').format(sources.LOADERS[k]))

        def done(sup, k=k):
            if self.loader.currentData() == k:
                self.supported = sup
                self.fill()

        run_async(sources.supported_mc, done, self._err, k)

    def fill(self, *_):
        keep = self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else None
        types = {k for k, c in self.chk.items() if c.isChecked()}
        q = self.search.text().strip().lower()
        self.tree.blockSignals(True)
        self.tree.clear()
        first = sel = None
        for v in self.versions:
            t = v["type"] if v["type"] in self.chk else "experiment"
            if (q and q not in v["id"].lower()) or (not q and t not in types):
                continue
            if self.source.currentData() and v["source"] != self.source.currentData():
                continue
            if self.supported is not None and v["id"] not in self.supported:
                continue
            it = QTreeWidgetItem([v["id"], v["time"][:10], v["type"].replace("_", " "), v["source"]])
            it.setData(0, Qt.UserRole, v["id"])
            self.tree.addTopLevelItem(it)
            first = first or it
            if v["id"] == keep:
                sel = it
        self.tree.blockSignals(False)
        target = sel or first
        if target:
            self.tree.setCurrentItem(target)
        else:
            self.lver.clear()

    def on_select(self, cur, _prev):
        if not cur:
            return
        mc = cur.data(0, Qt.UserRole)
        if not self.touched:
            k = self.loader.currentData()
            self.name.setText(mc if k == "vanilla" else f"{sources.LOADERS[k]} {mc}")
        k = self.loader.currentData()
        if k == "vanilla":
            return
        self.lver.clear()
        self.lver.addItem(_tr('Loading…'), "")

        def done(vs, k=k, mc=mc):
            if self.loader.currentData() != k or self.tree.currentItem() is None or \
                    self.tree.currentItem().data(0, Qt.UserRole) != mc:
                return
            self.lver.clear()
            for v in vs:
                self.lver.addItem(v["label"] + ("" if v["stable"] else "  (unstable)"), v["id"])
            stable = next((i for i, v in enumerate(vs) if v["stable"]), 0)
            self.lver.setCurrentIndex(stable)

        run_async(sources.loader_versions, done, self._err, k, mc)

    def accept(self):
        it = self.tree.currentItem()
        k = self.loader.currentData()
        lv = self.lver.currentData() if k != "vanilla" else ""
        if not it:
            return QMessageBox.warning(self, "Igor's Box", _tr('Select a Minecraft version.'))
        if k != "vanilla" and not lv:
            return QMessageBox.warning(self, "Igor's Box", _tr('Select a loader version.'))
        mc = it.data(0, Qt.UserRole)
        self.data = {"name": self.name.text().strip() or mc, "mc": mc, "loader": k, "loader_version": lv or ""}
        super().accept()


class EditInstanceDialog(EscDialog):
    def __init__(self, parent, inst):
        super().__init__(parent)
        self.inst = inst
        self.setWindowTitle(_tr('Edit — {}').format(inst.name))
        self.setMinimumWidth(480)
        form = QFormLayout(self)
        self.name = QLineEdit(inst.name)
        self.java = QLineEdit(inst.java_path)
        self.java.setPlaceholderText(_tr('Automatic'))
        browse = QPushButton(_tr('Browse…'))
        browse.clicked.connect(lambda: self.java.setText(QFileDialog.getOpenFileName(self, _tr('Select java'))[0] or self.java.text()))
        jr = QHBoxLayout()
        jr.addWidget(self.java, 1)
        jr.addWidget(browse)
        self.mn, self.mx = QSpinBox(), QSpinBox()
        for sp, val in ((self.mn, inst.min_mem), (self.mx, inst.max_mem)):
            sp.setRange(0, 65536)
            sp.setSingleStep(256)
            sp.setSpecialValueText(_tr('Default'))
            sp.setSuffix(" MB")
            sp.setValue(val)
        self.args = QLineEdit(inst.jvm_args)
        info = QLabel(_tr('{} • Minecraft {}').format(sources.LOADERS[inst.loader], inst.mc) +
                      (f" • {inst.loader_version}" if inst.loader_version else ""))
        info.setObjectName("muted")
        form.addRow(_tr('Game'), info)
        form.addRow(_tr('Name'), self.name)
        form.addRow("Java", jr)
        form.addRow(_tr('Min memory'), self.mn)
        form.addRow(_tr('Max memory'), self.mx)
        form.addRow(_tr('JVM arguments'), self.args)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def accept(self):
        i = self.inst
        i.name = self.name.text().strip() or i.name
        i.java_path, i.min_mem, i.max_mem = self.java.text().strip(), self.mn.value(), self.mx.value()
        i.jvm_args = self.args.text().strip()
        i.save()
        super().accept()


class LoginDialog(EscDialog):
    def __init__(self, parent, client_id):
        super().__init__(parent)
        self.setWindowTitle(_tr('Microsoft sign-in'))
        self.setMinimumWidth(420)
        self.account, self.url = None, ""
        self.cancel_ev = threading.Event()
        lay = QVBoxLayout(self)
        self.info = QLabel(_tr('Contacting Microsoft…'))
        self.info.setWordWrap(True)
        self.code = QLabel("")
        self.code.setObjectName("code")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row = QHBoxLayout()
        self.open_btn = QPushButton(_tr('Open sign-in page'))
        self.open_btn.clicked.connect(lambda: self.url and QDesktopServices.openUrl(QUrl(self.url)))
        cancel = QPushButton(_tr('Cancel'))
        cancel.clicked.connect(self.reject)
        row.addWidget(self.open_btn)
        row.addWidget(cancel)
        for w in (self.info, self.code):
            lay.addWidget(w)
        lay.addLayout(row)
        run_async(lambda: accmod.login_device(client_id, lambda c, u: ui_call(lambda: self.show_code(c, u)),
                                              self.cancel_ev), self.on_ok, self.fail)

    def show_code(self, code, url):
        self.url = url
        self.code.setText(code)
        self.info.setText(_tr('Enter this code at <b>{}</b> and sign in with your Microsoft account.').format(url))
        QDesktopServices.openUrl(QUrl(url))

    def on_ok(self, acct):
        self.account = acct
        self.accept()

    def fail(self, e):
        if isinstance(e, Cancelled):
            return
        QMessageBox.warning(self, _tr('Sign-in failed'), err_text(e))
        self.reject()

    def reject(self):
        self.cancel_ev.set()
        super().reject()


class LegacyLoginDialog(EscDialog):
    """Microsoft sign-in. Automatic (code) first, pasted address as a fallback."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(_tr('Sign in with Microsoft'))
        self.setMinimumWidth(540)
        self.account, self.closed, self.attempt, self.url, self.last_step = None, False, 0, "", ""
        self.cancel_ev = threading.Event()
        lay = QVBoxLayout(self)
        self.pages = QStackedWidget()
        # page 0: automatic
        p0 = QWidget()
        l0 = QVBoxLayout(p0)
        self.info = QLabel(_tr('Asking Microsoft for a sign-in code…'))
        self.info.setWordWrap(True)
        self.code = QLabel("")
        self.code.setObjectName("code")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        r0 = QHBoxLayout()
        self.open_btn = QPushButton(_tr('Open sign-in page'))
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(lambda: self.url and QDesktopServices.openUrl(QUrl(self.url)))
        copy = QPushButton(_tr('Copy code'))
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.code.text()))
        alt = QPushButton(_tr('Trouble? Use a pasted address instead'))
        alt.clicked.connect(lambda: self.use_paste())
        for w in (self.open_btn, copy):
            r0.addWidget(w)
        r0.addStretch()
        r0.addWidget(alt)
        for w in (self.info, self.code):
            l0.addWidget(w)
        l0.addLayout(r0)
        # page 1: paste
        p1 = QWidget()
        l1 = QVBoxLayout(p1)
        steps = QLabel(_tr("<b>1.</b> Sign in with your Microsoft account in the browser window that opened.<br><b>2.</b> You will land on a <b>blank page</b>. That is normal.<br><b>3.</b> Copy the <b>full address</b> from the address bar. Igor's Box picks it up from the clipboard by itself, or paste it below."))
        steps.setWordWrap(True)
        self.paste = QLineEdit()
        self.paste.setPlaceholderText("https://login.live.com/oauth20_desktop.srf?code=…")
        self.paste.returnPressed.connect(self.submit)
        r1 = QHBoxLayout()
        reopen = QPushButton(_tr('Open sign-in page'))
        reopen.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(accmod.legacy_url())))
        self.go = QPushButton(_tr('Sign in'))
        self.go.setDefault(True)
        self.go.clicked.connect(self.submit)
        r1.addWidget(reopen)
        r1.addStretch()
        r1.addWidget(self.go)
        for w in (steps, self.paste):
            l1.addWidget(w)
        l1.addLayout(r1)
        self.pages.addWidget(p0)
        self.pages.addWidget(p1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        lay.addWidget(self.pages)
        lay.addWidget(self.status)
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.check_clipboard)
        self.last_clip = QApplication.clipboard().text()
        self.start_device()

    def say(self, n):
        def f(text):
            def apply():
                if n == self.attempt and not self.closed:
                    self.last_step = text
                    self.status.setText(text)
            ui_call(apply)
        return f

    # --- automatic
    def start_device(self):
        self.attempt += 1
        n = self.attempt
        self.cancel_ev = threading.Event()
        run_async(lambda: accmod.login_device_live(lambda c, u: ui_call(lambda: self.show_code(c, u, n)),
                                                   self.cancel_ev, self.say(n)),
                  lambda a: self.on_ok(a, n), lambda e: self.dev_fail(e, n))

    def show_code(self, code, url, n):
        if n != self.attempt or self.closed:
            return
        self.url = url
        self.code.setText(code)
        self.open_btn.setEnabled(True)
        self.info.setText(_tr("Open <b>{}</b>, enter this code and sign in with your Microsoft account. Igor's Box continues by itself.").format(url))
        QDesktopServices.openUrl(QUrl(url))

    def dev_fail(self, e, n):
        if n == self.attempt and not self.closed and not isinstance(e, Cancelled):
            self.use_paste(_tr('Automatic sign-in did not work ({}). Use the pasted address instead.').format(err_text(e)))

    # --- paste
    def use_paste(self, note=""):
        self.cancel_ev.set()
        self.attempt += 1
        self.pages.setCurrentIndex(1)
        self.status.setText(note)
        self.last_clip = QApplication.clipboard().text()
        self.watch.start(700)
        QDesktopServices.openUrl(QUrl(accmod.legacy_url()))

    def check_clipboard(self):
        t = QApplication.clipboard().text()
        if t != self.last_clip and "oauth20_desktop.srf" in t and "code=" in t and self.go.isEnabled():
            self.last_clip = t
            self.paste.setText(t)
            self.submit()

    def submit(self):
        try:
            code = accmod.parse_code(self.paste.text())
        except ValueError as e:
            return QMessageBox.warning(self, "Igor's Box", str(e))
        self.attempt += 1
        n = self.attempt
        self.go.setEnabled(False)
        self.status.setText(_tr('Signing in…'))
        run_async(accmod.login_legacy, lambda a: self.on_ok(a, n), lambda e: self.fail(e, n), code, self.say(n))
        QTimer.singleShot(90000, lambda: self.timeout(n))

    def timeout(self, n):
        if n == self.attempt and not self.closed and self.account is None:
            self.attempt += 1
            self.go.setEnabled(True)
            self.status.setText(_tr('This is taking too long (stuck at: {}). Check your connection and try again.').format(self.last_step or _tr('starting')))

    # --- results
    def on_ok(self, acct, n):
        if n != self.attempt or self.closed:
            return
        self.watch.stop()
        self.account = acct
        self.accept()

    def fail(self, e, n):
        if n != self.attempt or self.closed:
            return
        self.go.setEnabled(True)
        self.status.setText(_tr('Sign-in failed: {}').format(err_text(e)))
        QMessageBox.warning(self, _tr('Sign-in failed'), err_text(e))

    def reject(self):
        self.closed = True
        self.cancel_ev.set()
        self.watch.stop()
        super().reject()


def skin_pixmap(path, slim, scale=8):
    img = QImage(str(path)).convertToFormat(QImage.Format_ARGB32)
    out = QPixmap(16 * scale, 32 * scale)
    out.fill(Qt.transparent)
    p = QPainter(out)
    for sx, sy, w, h, dx, dy, mirror in skins.parts(slim, img.height() == 32):
        part = img.copy(sx, sy, w, h)
        if mirror:
            part = part.mirrored(True, False)
        p.drawImage(dx * scale, dy * scale, part.scaled(w * scale, h * scale, Qt.IgnoreAspectRatio, Qt.FastTransformation))
    p.end()
    return out


class SkinsDialog(EscDialog):
    def __init__(self, parent, accounts, settings):
        super().__init__(parent)
        self.accounts, self.settings, self.items = accounts, settings, []
        self.setWindowTitle(_tr('Skins'))
        self.resize(880, 620)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        for text, fn in ((_tr('Add from file…'), self.add_file), (_tr('Import from username…'), self.add_username),
                         (_tr('Save my current skin'), self.add_current)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            top.addWidget(b)
        top.addStretch()
        lay.addLayout(top)
        split = QSplitter()
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setIconSize(QSize(80, 160))
        self.grid.setGridSize(QSize(124, 214))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setWordWrap(True)
        self.grid.currentRowChanged.connect(self.show_row)
        right = QWidget()
        rl = QVBoxLayout(right)
        self.big = SkinView3D()
        self.spin_cb = QCheckBox(_tr('Spin'))
        self.spin_cb.setChecked(True)
        self.spin_cb.toggled.connect(self.big.set_spin)
        self.walk_cb = QCheckBox(_tr('Walk'))
        self.walk_cb.toggled.connect(self.big.set_walk)
        opts = QHBoxLayout()
        opts.addStretch()
        opts.addWidget(self.spin_cb)
        opts.addWidget(self.walk_cb)
        opts.addStretch()
        self.name = QLabel("")
        self.name.setAlignment(Qt.AlignCenter)
        self.variant = QComboBox()
        self.variant.addItem(_tr('Classic (wide arms)'), "classic")
        self.variant.addItem(_tr('Slim (thin arms)'), "slim")
        self.variant.currentIndexChanged.connect(self.change_variant)
        self.apply_btn = QPushButton(_tr('Apply to my account'))
        self.apply_btn.setDefault(True)
        self.apply_btn.clicked.connect(self.apply)
        self.del_btn = QPushButton(_tr('Delete from library'))
        self.del_btn.clicked.connect(self.delete)
        rl.addWidget(self.big, 1)
        rl.addLayout(opts)
        for w in (self.name, self.variant, self.apply_btn, self.del_btn):
            rl.addWidget(w)
        split.addWidget(self.grid)
        split.addWidget(right)
        split.setSizes([520, 340])
        lay.addWidget(split, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        lay.addWidget(self.status)
        self.reload()

    def reload(self, select=None):
        self.items = skins.load()
        self.grid.blockSignals(True)
        self.grid.clear()
        for it in self.items:
            self.grid.addItem(QListWidgetItem(QIcon(skin_pixmap(skins.path(it), it["variant"] == "slim", 5)), it["name"]))
        self.grid.blockSignals(False)
        row = next((i for i, it in enumerate(self.items) if it["id"] == select), 0 if self.items else -1)
        self.grid.setCurrentRow(row)
        self.show_row(row)

    def show_row(self, row):
        on = 0 <= row < len(self.items)
        for w in (self.apply_btn, self.del_btn, self.variant):
            w.setEnabled(on)
        if not on:
            self.big.clear_skin()
            self.name.setText("")
            return
        it = self.items[row]
        self.big.load_skin(skins.path(it), it["variant"] == "slim")
        self.name.setText(f"<b>{it['name']}</b>")
        self.variant.blockSignals(True)
        self.variant.setCurrentIndex(1 if it["variant"] == "slim" else 0)
        self.variant.blockSignals(False)

    def row_item(self):
        r = self.grid.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def change_variant(self):
        it = self.row_item()
        if it:
            it["variant"] = self.variant.currentData()
            skins.save(self.items)
            self.reload(it["id"])

    def delete(self):
        it = self.row_item()
        if it and QMessageBox.question(self, _tr('Skins'), _tr('Delete “{}” from your library?').format(it['name'])) == QMessageBox.Yes:
            skins.remove(it["id"])
            self.reload()

    def msa_account(self):
        a = self.accounts.selected()
        if not a or a.kind != "msa":
            QMessageBox.information(self, _tr('Skins'), _tr("This needs a Microsoft account. Offline accounts have no skin on Mojang's servers.\nAdd one from Account → Add Microsoft account."))
            return None
        return a

    def busy(self, text, on=True):
        self.status.setText(text)
        for w in (self.apply_btn, self.del_btn):
            w.setEnabled(not on)

    def fresh(self, acct):
        a = accmod.ensure_fresh(acct, accmod.client_id(self.settings))
        self.accounts.save()
        return a

    def finished_ok(self, msg, select=None):
        self.reload(select)
        self.status.setText(msg)

    def fail(self, e):
        self.reload(self.row_item()["id"] if self.row_item() else None)
        self.status.setText(_tr('Error: {}').format(err_text(e)))

    def apply(self):
        it, acct = self.row_item(), self.msa_account()
        if not it or not acct:
            return
        self.busy(_tr('Applying skin…'))
        run_async(lambda: skins.apply(self.fresh(acct), skins.path(it), it["variant"]),
                  lambda _: self.finished_ok(_tr('Skin applied! It can take a minute to show up in the game.'), it["id"]),
                  self.fail)

    def add_file(self):
        f = QFileDialog.getOpenFileName(self, _tr('Choose a skin'), "", _tr('PNG images (*.png)'))[0]
        if not f:
            return
        try:
            it = skins.add(f, Path(f).stem)
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, _tr('Skins'), err_text(e))
        self.reload(it["id"])
        self.status.setText(_tr('Added. Pick Classic or Slim to match the skin, then apply it.'))

    def add_username(self):
        name, ok = QInputDialog.getText(self, _tr('Import skin'), _tr('Minecraft username:'))
        if ok and name.strip():
            self.busy(_tr('Looking up skin…'))
            run_async(skins.import_username, lambda it: self.finished_ok(_tr('Skin imported.'), it["id"]), self.fail, name)

    def add_current(self):
        acct = self.msa_account()
        if acct:
            self.busy(_tr('Downloading your current skin…'))
            run_async(lambda: skins.import_current(self.fresh(acct)),
                      lambda it: self.finished_ok(_tr('Saved to your library.'), it["id"]), self.fail)


class HomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setAlignment(Qt.AlignHCenter)
        lay.setSpacing(12)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        logo = QSvgWidget(str(LOGO))
        logo.setFixedSize(132, 132)
        hero = QLabel(T("Welcome to Igor's Box"))
        hero.setObjectName("hero")
        sub = QLabel(T("IgorOGamer1873's tools for gaming and more!"))
        sub.setObjectName("muted")
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(430)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(8)
        title = QLabel("<b>Launcher</b>")
        desc = QLabel(_tr('Create instances, install mods, change skins and play Minecraft.'))
        desc.setWordWrap(True)
        open_btn = QPushButton(_tr('Open Launcher'))
        open_btn.setDefault(True)
        open_btn.clicked.connect(lambda: win.show_page(1))
        self.play_btn = QPushButton()
        self.play_btn.clicked.connect(win.play_last)
        for w in (title, desc, open_btn, self.play_btn):
            cl.addWidget(w)
        self.info = QLabel()
        self.info.setObjectName("muted")
        lay.addWidget(logo, 0, Qt.AlignHCenter)
        lay.addWidget(hero, 0, Qt.AlignHCenter)
        lay.addWidget(sub, 0, Qt.AlignHCenter)
        lay.addSpacing(10)
        card2 = QFrame()
        card2.setObjectName("card")
        card2.setFixedWidth(430)
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(20, 18, 20, 18)
        c2.setSpacing(8)
        t2 = QLabel(_tr('<b>Datapack Editor</b>'))
        d2 = QLabel(_tr('Write datapacks with command suggestions, templates and one-click install into your worlds.'))
        d2.setWordWrap(True)
        b2 = QPushButton(_tr('Open Datapack Editor'))
        b2.clicked.connect(lambda: win.show_page(2))
        for w in (t2, d2, b2):
            c2.addWidget(w)
        lay.addWidget(card, 0, Qt.AlignHCenter)
        card3 = QFrame()
        card3.setObjectName("card")
        card3.setFixedWidth(430)
        c3 = QVBoxLayout(card3)
        c3.setContentsMargins(20, 18, 20, 18)
        c3.setSpacing(8)
        t3 = QLabel(_tr('<b>Server Manager</b>'))
        d3 = QLabel(_tr('Create a server (Vanilla, Paper, Fabric, Forge, NeoForge), host it on this computer and install your datapacks into it.'))
        d3.setWordWrap(True)
        b3 = QPushButton(_tr('Open Server Manager'))
        b3.clicked.connect(lambda: win.show_page(3))
        for w in (t3, d3, b3):
            c3.addWidget(w)
        lay.addWidget(card2, 0, Qt.AlignHCenter)
        lay.addWidget(card3, 0, Qt.AlignHCenter)
        card5 = QFrame()
        card5.setObjectName("card")
        card5.setFixedWidth(430)
        c5 = QVBoxLayout(card5)
        c5.setContentsMargins(20, 18, 20, 18)
        c5.setSpacing(8)
        t5 = QLabel("<b>Apps</b>")
        d5 = QLabel(_tr("Open any program on your PC, run it inside Igor's Box, install AppImage, Flatpak and .exe files, and play your Steam and local games."))
        d5.setWordWrap(True)
        b5 = QPushButton(_tr('Open Apps'))
        b5.clicked.connect(lambda: win.show_page(4))
        b5g = QPushButton(_tr('Open Games'))
        b5g.clicked.connect(lambda: (win.show_page(4), win.apps.show_games()))
        row5 = QHBoxLayout()
        row5.addWidget(b5)
        row5.addWidget(b5g)
        for w in (t5, d5):
            c5.addWidget(w)
        c5.addLayout(row5)
        lay.addWidget(card5, 0, Qt.AlignHCenter)
        card6 = QFrame()
        card6.setObjectName("card")
        card6.setFixedWidth(430)
        c6 = QVBoxLayout(card6)
        c6.setContentsMargins(20, 18, 20, 18)
        c6.setSpacing(8)
        t6 = QLabel("<b>Desper</b>")
        d6 = QLabel(_tr('Task manager: see what is eating your memory and CPU, and wake your PC up.'))
        d6.setWordWrap(True)
        b6 = QPushButton(_tr('Open Desper'))
        b6.clicked.connect(lambda: win.show_page(5))
        for w in (t6, d6, b6):
            c6.addWidget(w)
        lay.addWidget(card6, 0, Qt.AlignHCenter)
        card4 = QFrame()
        card4.setObjectName("card")
        card4.setFixedWidth(430)
        c4 = QVBoxLayout(card4)
        c4.setContentsMargins(20, 18, 20, 18)
        c4.setSpacing(8)
        c4.addWidget(QLabel("<b>" + T("Recent worlds") + "</b>"))
        self.recent = QListWidget()
        self.recent.setFixedHeight(150)
        self.recent.itemDoubleClicked.connect(self.play_recent)
        self.recent_items = []
        self.recent_hint = QLabel(_tr('Double-click a world to jump straight into it.'))
        self.recent_hint.setObjectName("muted")
        c4.addWidget(self.recent)
        c4.addWidget(self.recent_hint)
        lay.addWidget(card4, 0, Qt.AlignHCenter)
        lay.addWidget(self.info, 0, Qt.AlignHCenter)
        upd = QPushButton(_tr("Igor's Box v{}  ·  Update from file…").format(__version__))
        upd.setFlat(True)
        upd.clicked.connect(lambda: win.update_from_file())
        lay.addWidget(upd, 0, Qt.AlignHCenter)
        look = QPushButton(_tr("Check for updates"))
        look.setFlat(True)
        look.clicked.connect(lambda: win.look_for_update())
        lay.addWidget(look, 0, Qt.AlignHCenter)

    def play_recent(self, item):
        r = self.recent.row(item)
        if 0 <= r < len(self.recent_items):
            inst, world = self.recent_items[r]
            self.win.launch(inst, world=world.folder)

    def refresh(self):
        w = self.win
        try:
            self.recent_items = worldfiles.recent_worlds(w.instances, 6)
        except Exception:  # noqa: BLE001
            self.recent_items = []
        self.recent.clear()
        for inst, wd in self.recent_items:
            self.recent.addItem(f"{wd.name}   ·   {inst.name}   ·   {worldfiles.ago(wd.last_played)}")
        self.recent_hint.setVisible(bool(self.recent_items))
        if not self.recent_items:
            self.recent.addItem(_tr('No worlds yet. Play once and they show up here.'))
        recent = max(w.instances, key=lambda i: i.last_played, default=None)
        if recent and recent.last_played:
            self.play_btn.setText(_tr('▶  Play {}').format(recent.name))
            self.play_btn.show()
        else:
            self.play_btn.hide()
        acct = w.accounts.selected()
        self.info.setText(_tr('Signed in as {}').format(acct.label) if acct else _tr('No account yet. Add one in the Launcher (top right).'))


class ModsDialog(EscDialog):
    """Search and install from Modrinth or CurseForge."""
    TYPES = (("Mods", "mod"), ("Resource packs", "resourcepack"), (_tr("Shaders"), "shader"))

    def __init__(self, parent, inst, ptype=None, folder=None):
        super().__init__(parent)
        self.inst, self.hits, self.folder, self.turn = inst, [], folder, 0
        self.main = getattr(parent, "win", parent)
        self.setWindowTitle(_tr('Download content — {}').format(inst.name))
        self.resize(860, 580)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.site = QComboBox()
        self.site.addItem("Modrinth", "modrinth")
        self.site.addItem("CurseForge", "curseforge")
        self.type = QComboBox()
        for label, key in self.TYPES:
            if key != "mod" or inst.loader != "vanilla":
                self.type.addItem(label, key)
        if ptype and self.type.findData(ptype) >= 0:
            self.type.setCurrentIndex(self.type.findData(ptype))
        self.q = QLineEdit()
        self.q.setPlaceholderText(_tr('Search for Minecraft {}…').format(inst.mc))
        self.q.returnPressed.connect(self.do_search)
        go = QPushButton(_tr('Search'))
        go.setAutoDefault(False)
        go.clicked.connect(self.do_search)
        folder = QPushButton(_tr('Open folder'))
        folder.setAutoDefault(False)
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(inst.game_dir))))
        for w in (self.site, self.type, self.q, go, folder):
            top.addWidget(w, 1 if w is self.q else 0)
        lay.addLayout(top)
        split = QSplitter()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.show_hit)
        right = QWidget()
        rl = QVBoxLayout(right)
        self.detail = QLabel(_tr('Search to find content.'))
        self.detail.setWordWrap(True)
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.install = QPushButton(_tr('Install'))
        self.install.setDefault(True)
        self.install.setEnabled(False)
        self.install.clicked.connect(self.do_install)
        self.page = QPushButton(_tr('Open page'))
        self.page.setAutoDefault(False)
        self.page.setEnabled(False)
        self.page.clicked.connect(self.open_page)
        self.setkey = QPushButton(_tr('Open Settings'))
        self.setkey.setAutoDefault(False)
        self.setkey.hide()
        self.setkey.clicked.connect(self.open_key)
        rl.addWidget(self.detail, 1)
        rl.addWidget(self.setkey)
        rl.addWidget(self.page)
        rl.addWidget(self.install)
        split.addWidget(self.list)
        split.addWidget(right)
        split.setSizes([380, 460])
        lay.addWidget(split, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.site.currentIndexChanged.connect(self.do_search)
        self.type.currentIndexChanged.connect(self.do_search)
        self.do_search()

    def cf_key(self):
        return (self.main.settings["curseforge_key"] or "").strip()

    def do_search(self, *_):
        self.turn += 1
        turn, site = self.turn, self.site.currentData()
        self.hits = []
        self.list.clear()
        self.show_hit(-1)
        self.setkey.hide()
        self.status.setText(_tr('Searching…'))
        rest = (self.q.text().strip(), self.inst.mc, self.inst.loader, self.type.currentData())

        def got(hits):
            if turn == self.turn:  # a slower search from before must not replace this one
                self.got(hits)

        def failed(e):
            if turn == self.turn:
                self.problem(e)

        if site == "curseforge":
            run_async(curseforge.search, got, failed, self.cf_key(), *rest)
        else:
            run_async(modrinth.search, got, failed, *rest)

    def problem(self, e):
        self.status.setText(_tr('Error: {}').format(err_text(e)))
        if isinstance(e, curseforge.KeyProblem):
            self.status.setText(str(e))
            if isinstance(e, curseforge.SearchClosed):
                return self.detail.setText(_tr("<h3>The search is not open for your key yet</h3><p>Your key is right: CurseForge accepts it for everything else, only its search server still refuses it. This happens on their side, usually with a new key. Try again later.</p><p>Meanwhile you can install by number: copy the <b>Project ID</b> from the mod's page on CurseForge and search for it here.</p>"))
            self.setkey.show()
            if self.cf_key():
                return self.detail.setText(_tr("<h3>CurseForge refused your key</h3><p>The key in Settings → Advanced was sent, but CurseForge says it is not valid. Copy it again with the copy button at <b>console.curseforge.com</b>. A new key can take some minutes to work.</p><p>Modrinth works without a key.</p>"))
            self.detail.setText(_tr("<h3>CurseForge needs a key</h3><p>CurseForge only answers programs with an API key, and its terms forbid sharing one. Ask for yours at <b>console.curseforge.com</b> and paste it in Settings → Advanced.</p><p>Modrinth works without a key.</p>"))

    def open_key(self):
        from .ui_settings import SettingsDialog
        d = SettingsDialog(self.main, self.main.settings)
        d.show_field(d.cf)
        if d.exec():
            self.do_search()

    def got(self, hits):
        self.hits = hits
        self.list.clear()
        for h in hits:
            self.list.addItem(f"{h['title']}  —  {h['author']}")
        self.status.setText(_tr('{} results').format(len(hits)))
        if hits:
            self.list.setCurrentRow(0)

    def page_of(self, h):
        return h["url"] if "url" in h else f"https://modrinth.com/project/{h['project_id']}"

    def show_hit(self, row):
        ok = 0 <= row < len(self.hits)
        self.install.setEnabled(ok)
        self.page.setEnabled(ok and bool(self.page_of(self.hits[row])))
        if not ok:
            return self.detail.setText("")
        h = self.hits[row]
        text = _tr('<h3>{}</h3><p>by {} • {:,} downloads</p><p>{}</p>').format(
            html.escape(h['title']), html.escape(h['author']), h.get('downloads', 0), html.escape(h.get('description', '')))
        if h.get("blocked"):
            text += "<p>⚠ " + _tr("The author only allows downloading this on the CurseForge site. Open the page, download it there and drag the file onto the instance window.") + "</p>"
            self.install.setEnabled(False)
        self.detail.setText(text)

    def open_page(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.hits):
            QDesktopServices.openUrl(QUrl(self.page_of(self.hits[row])))

    def do_install(self):
        row = self.list.currentRow()
        if row < 0:
            return
        h, ptype = self.hits[row], self.type.currentData()
        self.install.setEnabled(False)
        self.status.setText(_tr('Installing {}…').format(h['title']))

        def ok(res):
            self.show_hit(self.list.currentRow())
            res = res if isinstance(res, dict) else {"files": res, "manual": [], "problems": []}
            self.status.setText("\n".join(([_tr('Installed: ') + ", ".join(res["files"])] if res["files"] else []) + res["problems"]))
            if res["manual"]:
                self.by_hand(res["manual"])

        def fail(e):
            self.show_hit(self.list.currentRow())
            self.problem(e)

        if self.site.currentData() == "curseforge":
            run_async(curseforge.install, ok, fail, self.cf_key(), h["project_id"], self.inst.mc, self.inst.loader, ptype, self.inst.game_dir, self.folder)
        else:
            run_async(modrinth.install_project, ok, fail, h["project_id"], self.inst.mc, self.inst.loader, ptype,
                      self.inst.game_dir, None, None, True, self.folder)

    def by_hand(self, manual):
        names = "\n".join("• " + t for t, _url in manual)
        if QMessageBox.question(self, _tr("Download on the site"), _tr("The authors of these only allow downloading on the CurseForge site:\n\n{}\n\nOpen the pages now? Then drag the files onto the instance window.").format(names)) == QMessageBox.Yes:
            for _t, url in manual:
                QDesktopServices.openUrl(QUrl(url))


# ---------- main window ----------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Igor's Box")
        self.setWindowIcon(app_icon())
        self.resize(1040, 660)
        self.settings, self.accounts = Settings(), accmod.Accounts()
        self.instances, self.consoles, self.servers, self.instance_windows = [], [], [], []
        self.tray, self.quitting, self.running = None, False, {}
        self.hunts = {}  # instance id -> window that is looking for the guilty mod
        self.before_play = {}  # instance id -> world totals when the game started (for the diary)
        apply_proxy(self.settings)
        self.sync_editor_prefs()
        st = self.style()

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(230)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(18, 20, 18, 18)
        brand = QPushButton(QIcon(str(LOGO)), _tr("  Igor's Box"))
        brand.setObjectName("brandbtn")
        brand.setIconSize(QSize(40, 40))
        brand.setCursor(Qt.PointingHandCursor)
        brand.clicked.connect(lambda: self.show_page(0))
        self.nav = QPushButton(T("Launcher"))
        self.nav.setObjectName("navitem")
        self.nav.setCheckable(True)
        self.nav.setCursor(Qt.PointingHandCursor)
        self.nav.clicked.connect(lambda: self.show_page(1))
        self.nav_dp = QPushButton(T("Datapack Editor"))
        self.nav_dp.setObjectName("navitem")
        self.nav_dp.setCheckable(True)
        self.nav_dp.setCursor(Qt.PointingHandCursor)
        self.nav_dp.clicked.connect(lambda: self.show_page(2))
        self.nav_rp = QPushButton(T("Resource Pack Editor"))
        self.nav_rp.setObjectName("navitem")
        self.nav_rp.setCheckable(True)
        self.nav_rp.setCursor(Qt.PointingHandCursor)
        self.nav_rp.clicked.connect(lambda: self.show_page(6))
        self.nav_calc = QPushButton(T("Calculators"))
        self.nav_calc.setObjectName("navitem")
        self.nav_calc.setCheckable(True)
        self.nav_calc.setCursor(Qt.PointingHandCursor)
        self.nav_calc.clicked.connect(lambda: self.show_page(7))
        self.nav_sv = QPushButton(T("Server Manager"))
        self.nav_sv.setObjectName("navitem")
        self.nav_sv.setCheckable(True)
        self.nav_sv.setCursor(Qt.PointingHandCursor)
        self.nav_sv.clicked.connect(lambda: self.show_page(3))
        self.nav_games = QPushButton(T("Apps"))
        self.nav_games.setObjectName("navitem")
        self.nav_games.setCheckable(True)
        self.nav_games.setCursor(Qt.PointingHandCursor)
        self.nav_games.clicked.connect(lambda: self.show_page(4))
        self.nav_desper = QPushButton(T("Desper"))
        self.nav_desper.setObjectName("navitem")
        self.nav_desper.setCheckable(True)
        self.nav_desper.setCursor(Qt.PointingHandCursor)
        self.nav_desper.clicked.connect(lambda: self.show_page(5))
        more = QLabel(T("More coming soon..."))
        more.setObjectName("muted")
        sl.addWidget(brand)
        sl.addSpacing(18)
        sl.addWidget(self.nav)
        sl.addSpacing(4)
        sl.addWidget(self.nav_dp)
        sl.addSpacing(4)
        sl.addWidget(self.nav_rp)
        sl.addSpacing(4)
        sl.addWidget(self.nav_sv)
        sl.addSpacing(4)
        sl.addWidget(self.nav_games)
        sl.addSpacing(4)
        sl.addWidget(self.nav_calc)
        sl.addSpacing(4)
        sl.addWidget(self.nav_desper)
        sl.addSpacing(10)
        sl.addWidget(more)
        sl.addStretch()
        ver = QLabel(f"v{__version__}")
        ver.setObjectName("muted")
        sl.addWidget(ver)
        root.addWidget(side)

        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.tb = QToolBar()
        self.tb.setMovable(False)
        self.tb.setIconSize(QSize(26, 26))
        self.tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        SP = QStyle.StandardPixmap

        self.mono = []  # (action-or-button, standard icon) pairs that get recoloured with the theme

        def act(text, icon, fn):
            a = self.tb.addAction(st.standardIcon(icon), text)
            a.triggered.connect(lambda _=False: fn())
            if icon in (SP.SP_MediaPlay, SP.SP_ArrowDown):
                self.mono.append((a, st.standardIcon(icon)))
            return a

        act(T("Add Instance"), SP.SP_FileDialogNewFolder, self.add_instance)
        act(_tr('Versions'), SP.SP_ComputerIcon, self.open_versions)
        act(_tr('Transfer'), SP.SP_BrowserReload, self.open_transfer)
        act(_tr('Gallery'), SP.SP_FileDialogContentsView, self.open_gallery)
        act(_tr('Cleanup'), SP.SP_DialogResetButton, self.open_cleanup)
        imp = QToolButton()
        imp.setText(_tr('Import'))
        imp.setIcon(st.standardIcon(SP.SP_ArrowDown))
        self.mono.append((imp, st.standardIcon(SP.SP_ArrowDown)))
        imp.setIconSize(QSize(26, 26))
        imp.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        imp.setPopupMode(QToolButton.InstantPopup)
        im = QMenu(self)
        im.addAction(_tr('Modpack (.mrpack)…')).triggered.connect(self.import_mrpack)
        im.addAction(_tr('Prism / MultiMC instance folder…')).triggered.connect(self.import_prism)
        imp.setMenu(im)
        self.tb.addWidget(imp)
        self.tb.addSeparator()
        act(T("Launch"), SP.SP_MediaPlay, lambda: self.launch())
        act(T("Manage"), SP.SP_FileDialogDetailedView, self.manage_instance)
        act(T("Folder"), SP.SP_DirOpenIcon, self.open_folder)
        act(T("Delete"), SP.SP_TrashIcon, self.delete_instance)
        spacer = QWidget()
        spacer.setStyleSheet("background: transparent;")
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.tb.addWidget(spacer)
        act(T("Skins"), SP.SP_DesktopIcon, self.open_skins)
        act(T("Settings"), SP.SP_FileDialogInfoView, self.open_settings)
        self.acc_btn = QToolButton()
        self.acc_btn.setIcon(st.standardIcon(SP.SP_DialogYesButton))
        self.acc_btn.setIconSize(QSize(26, 26))
        self.acc_btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.acc_btn.setPopupMode(QToolButton.InstantPopup)
        self.acc_menu = QMenu(self)
        self.acc_btn.setMenu(self.acc_menu)
        self.tb.addWidget(self.acc_btn)
        cl.addWidget(self.tb)

        self.stack = QStackedWidget()
        empty = QLabel(_tr('No instances yet.\nClick “Add Instance” to create one.'))
        empty.setAlignment(Qt.AlignCenter)
        empty.setObjectName("muted")
        self.list = QListWidget()
        self.list.setObjectName("instances")
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setWordWrap(True)
        self.list.setSpacing(6)
        self.list.itemDoubleClicked.connect(lambda _: self.launch())
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Search instances…'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self.refresh())
        self.group_filter = QComboBox()
        self.group_filter.currentIndexChanged.connect(lambda _: self.refresh())
        self.apply_view()
        listpage = QWidget()
        lp = QVBoxLayout(listpage)
        lp.setContentsMargins(10, 8, 10, 0)
        fr = QHBoxLayout()
        fr.addWidget(self.search, 1)
        fr.addWidget(self.group_filter)
        lp.addLayout(fr)
        lp.addWidget(self.list, 1)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.context_menu)
        self.stack.addWidget(empty)
        self.stack.addWidget(listpage)
        cl.addWidget(self.stack, 1)
        self.pages = QStackedWidget()
        self.home = HomePage(self)
        self.pages.addWidget(self.home)
        self.pages.addWidget(content)
        from .ui_datapacks import DatapackPage  # imported here: it needs this module fully loaded
        self.dp = DatapackPage(self)
        self.pages.addWidget(self.dp)
        from .ui_servers import ServerPage
        self.sv = ServerPage(self)
        self.pages.addWidget(self.sv)
        from .ui_apps import AppsPage
        self.apps = AppsPage(self)
        self.games = self.apps.games  # Games is a sub-tab of Apps
        self.pages.addWidget(self.apps)
        from .ui_desper import DesperPage
        self.desper = DesperPage(self)
        self.pages.addWidget(self.desper)
        from .ui_rp import ResourcePackPage
        self.rp = ResourcePackPage(self)
        self.pages.addWidget(self.rp)
        from .ui_calc import CalcPage
        self.calc = CalcPage(self)
        self.pages.addWidget(self.calc)
        root.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        self.acc_label = QLabel()
        self.statusBar().addPermanentWidget(self.acc_label)
        self.refresh()
        self.rebuild_accounts()
        self.show_page(0)
        run_async(sources.minecraft_versions)  # warm the cache in the background
        self.setup_tray()
        self.tint_icons()
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self.open_settings)
        new = QShortcut(QKeySequence("Ctrl+N"), self)
        new.activated.connect(self.add_instance)
        new.setEnabled(self.pages.currentIndex() == 1)
        self.pages.currentChanged.connect(lambda i: new.setEnabled(i == 1))  # other pages have their own Ctrl+N; two active ones cancel each other
        if self.settings["check_updates"] and self.settings["update_url"]:
            run_async(self.fetch_update_info, self.show_update_info)
        elif self.settings["auto_check_updates"]:
            self.look_for_update(quiet=True)

    # --- navigation ---
    def show_page(self, i):
        self.pages.setCurrentIndex(i)
        self.nav.setChecked(i == 1)
        self.nav_dp.setChecked(i == 2)
        self.nav_sv.setChecked(i == 3)
        self.nav_games.setChecked(i == 4)
        self.nav_desper.setChecked(i == 5)
        self.nav_rp.setChecked(i == 6)
        self.nav_calc.setChecked(i == 7)
        if i == 6:
            self.rp.on_show()
        if i == 5:
            self.desper.on_show()
        else:
            self.desper.on_hide()
        if i == 4:
            self.apps.on_show()
        if i == 0:
            self.home.refresh()
        elif i == 2:
            self.dp.on_show()
        elif i == 3:
            self.sv.on_show()

    def play_last(self):
        recent = max(self.instances, key=lambda i: i.last_played, default=None)
        if not recent:
            return
        self.show_page(1)
        for r in range(self.list.count()):
            if self.list.item(r).data(Qt.UserRole) == recent.id:
                self.list.setCurrentRow(r)
        self.launch()

    def closeEvent(self, e):
        live = [p for (_c, p) in self.consoles if p.state() != QProcess.NotRunning]
        if self.tray and self.settings["close_to_tray"] and not self.quitting:
            e.ignore()
            self.hide()
            return
        if live and self.settings["confirm_quit_running"] and QMessageBox.question(
                self, _tr('Game running'), _tr("A game is still running. Closing Igor's Box will close it too. Quit anyway?")) != QMessageBox.Yes:
            e.ignore()
            return
        if hasattr(self, "apps") and self.apps.running_count() and self.settings["confirm_quit_running"] and QMessageBox.question(
                self, _tr('Apps'), _tr("{} app(s) started from Igor's Box are still running. Closing Igor's Box will close them too. Quit anyway?").format(self.apps.running_count())) != QMessageBox.Yes:
            e.ignore()
        elif hasattr(self, "dp") and not self.dp.confirm_close():
            e.ignore()
        elif hasattr(self, "sv") and not self.sv.confirm_close():
            e.ignore()
        elif hasattr(self, "rp") and not self.rp.confirm_close():
            e.ignore()
        else:
            super().closeEvent(e)

    def update_from_file(self):
        if not paths.IS_WIN and str(Path(__file__).resolve()).startswith("/usr/"):
            return QMessageBox.information(self, _tr("Update Igor's Box"), _tr("Igor's Box was installed with pacman, so update it the same way: build the new version with makepkg -si. Your worlds and settings are not touched."))
        script = paths.INSTALL_DIR / "update.ps1" if paths.IS_WIN else Path.home() / ".local/bin/igorsbox-update"
        if not script.exists():
            return QMessageBox.information(self, _tr("Update Igor's Box"), _tr("Run the installer from the new Igor's Box package once; it sets up the updater. Your worlds are never touched."))
        f = QFileDialog.getOpenFileName(self, _tr("Choose the new Igor's Box package"), str(Path.home() / _tr('Downloads')),
                                        _tr("Igor's Box package (*.zip)") if paths.IS_WIN else _tr("Igor's Box package (*.tar.gz *.tgz)"))[0]
        if f:
            self.run_updater(f)

    def busy_with_games(self):
        return any(p.state() != QProcess.NotRunning for p in self.running.values()) or any(r.running() for r in self.sv.runners.values())

    def look_for_update(self, quiet=False):
        """Ask GitHub for the newest release. quiet = at startup: only speak when there is something new."""
        from . import updates
        from .ui_extras import UpdateDialog

        def ok(info):
            if updates.is_newer(info) and not (quiet and info["version"] == self.settings["skipped_version"]):
                self.update_dialog = UpdateDialog(self, info)
                self.update_dialog.show()
            elif not quiet:
                QMessageBox.information(self, _tr("Update Igor's Box"), _tr("You already have the newest version ({}).").format(__version__))

        def fail(e):
            if not quiet:
                QMessageBox.warning(self, _tr("Update Igor's Box"), _tr("Could not check for updates: {}").format(err_text(e)))

        run_async(updates.latest, ok, fail)

    def open_gallery(self):
        from .ui_extras import GalleryDialog
        self.gallery = GalleryDialog(self)
        self.gallery.show()

    def open_cleanup(self):
        from .ui_cleanup import CleanupDialog
        CleanupDialog(self).exec()

    def run_updater(self, f):
        from . import updates
        script, f = updates.updater_script(), str(f)
        con = ConsoleWindow(_tr("Update Igor's Box"))
        con.kill.setText(_tr('Cancel update'))
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(lambda: con.add(bytes(proc.readAllStandardOutput()).decode(errors="replace")))

        def finished(code, _status):
            con.add(_tr("\n[Igor's Box] Updater exited with code {}").format(code))
            QMessageBox.information(self, _tr("Update Igor's Box"), _tr("Update finished. Your worlds were not touched. Restart Igor's Box to use the new version.") if code == 0 else _tr('The update did not finish. See the console.'))

        proc.finished.connect(finished)
        con.kill.clicked.connect(proc.kill)
        if paths.IS_WIN:
            proc.start("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Package", f, "-Silent"])
        else:
            proc.start("bash", [str(script), "--yes", f])
        con.show()
        self.consoles.append((con, proc))

    def open_skins(self):
        SkinsDialog(self, self.accounts, self.settings).exec()

    # --- state ---
    def refresh(self):
        keep = self.current().id if self.current() else None
        self.instances = list_instances()
        groups = sorted({i.group for i in self.instances if i.group})
        cur_group = self.group_filter.currentData()
        self.group_filter.blockSignals(True)
        self.group_filter.clear()
        self.group_filter.addItem(_tr('All groups'), None)
        for g in groups:
            self.group_filter.addItem(g, g)
        idx = self.group_filter.findData(cur_group)
        self.group_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.group_filter.setVisible(bool(groups))
        self.group_filter.blockSignals(False)
        gsel, needle = self.group_filter.currentData(), self.search.text().strip().lower()
        shown = [i for i in self.instances if (gsel is None or i.group == gsel) and (not needle or needle in i.name.lower())]
        shown.sort(key=lambda i: (i.group or "\uffff", i.name.lower()))
        self.list.clear()
        for i in shown:
            sub = f"{sources.LOADERS[i.loader]} {i.mc}"
            if i.group and gsel is None:
                sub = f"[{i.group}]  " + sub
            it = QListWidgetItem(instance_icon(i.loader, i.icon), f"{i.name}\n{sub}")
            it.setData(Qt.UserRole, i.id)
            it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop if self.settings["view"] == "grid" else Qt.AlignLeft | Qt.AlignVCenter)
            tip = _tr('{}\nMinecraft {}').format(i.name, i.mc)
            if i.play_seconds:
                tip += _tr('\nPlayed {}h {}m').format(i.play_seconds // 3600, i.play_seconds // 60 % 60)
            if i.last_played:
                tip += _tr('\nLast played {}').format(worldfiles.ago(i.last_played))
            it.setToolTip(tip)
            self.list.addItem(it)
            if i.id == keep:
                self.list.setCurrentItem(it)
        self.stack.setCurrentIndex(1 if self.instances else 0)

    def apply_view(self):
        sz = int(self.settings["icon_size"])
        self.list.setIconSize(QSize(sz, sz))
        if self.settings["view"] == "list":
            self.list.setViewMode(QListView.ListMode)
            self.list.setGridSize(QSize())
        else:
            self.list.setViewMode(QListView.IconMode)
            self.list.setGridSize(QSize(sz + 70, sz + 56))

    def sync_editor_prefs(self):
        from . import ui_datapacks
        s = self.settings
        ui_datapacks.EDITOR.update(font=int(s["editor_font_size"]), tab=int(s["editor_tab_size"]),
                                   suggest=bool(s["editor_suggest"]), lint=bool(s["editor_lint"]),
                                   autosave=bool(s["editor_autosave"]))

    def tint_icons(self):
        from . import theme
        col = theme.colors(self.settings["theme"], self.settings["accent"])["text"]
        for w, ic in self.mono:
            w.setIcon(mono_icon(ic, col))
        if hasattr(self, "sv"):
            self.sv.tint(col)
        if hasattr(self, "dp"):
            for w, ic in self.dp.mono:
                w.setIcon(mono_icon(ic, col))

    def apply_settings(self):
        """Called after the Settings dialog saved."""
        apply_theme(QApplication.instance(), self.settings)
        self.tint_icons()
        self.sync_editor_prefs()
        self.apply_view()
        self.refresh()
        self.setup_tray()

    # --- tray and update notice
    def setup_tray(self):
        want = bool(self.settings["close_to_tray"]) and QSystemTrayIcon.isSystemTrayAvailable()
        if want and not self.tray:
            self.tray = QSystemTrayIcon(app_icon(), self)
            m = QMenu(self)
            m.addAction(_tr("Show Igor's Box")).triggered.connect(self.show_from_tray)
            m.addAction(_tr('Quit')).triggered.connect(self.quit_app)
            self.tray.setContextMenu(m)
            self.tray.activated.connect(lambda r: self.show_from_tray() if r == QSystemTrayIcon.Trigger else None)
            self.tray.show()
        elif not want and self.tray:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None

    def show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self.quitting = True
        self.close()
        if self.quitting:  # closeEvent may have been cancelled
            self.quitting = False

    def fetch_update_info(self):
        from .core import S
        r = S.get(self.settings["update_url"], timeout=15)
        r.raise_for_status()
        return r.json()

    def show_update_info(self, info):
        def key(v):
            return [int(x) if x.isdigit() else 0 for x in str(v).split(".")]
        if key(info.get("version", "0")) > key(__version__):
            self.statusBar().showMessage(_tr("Igor's Box {} is available. {}").format(info['version'], info.get('url', '')), 20000)

    def current(self):
        it = self.list.currentItem() if hasattr(self, "list") else None
        return next((i for i in self.instances if it and i.id == it.data(Qt.UserRole)), None)

    def need_instance(self):
        i = self.current()
        if not i:
            self.statusBar().showMessage(_tr('Select an instance first.'), 4000)
        return i

    def rebuild_accounts(self):
        m = self.acc_menu
        m.clear()
        sel = self.accounts.selected()
        for a in self.accounts.list:
            m.addAction(("✓  " if sel and a.uuid == sel.uuid else "     ") + a.label).triggered.connect(
                lambda _=False, a=a: self.select_account(a))
        if self.accounts.list:
            m.addSeparator()
        m.addAction(_tr('Add Microsoft account…')).triggered.connect(self.add_msa)
        m.addAction(_tr('Add offline account…')).triggered.connect(self.add_offline)
        if self.accounts.list:
            rm = m.addMenu(_tr('Remove account'))
            for a in self.accounts.list:
                rm.addAction(a.label).triggered.connect(lambda _=False, a=a: self.remove_account(a))
        self.acc_btn.setText(sel.name if sel else _tr('Account'))
        self.acc_label.setText(_tr('Account: {}  ').format(sel.label) if sel else _tr('No account  '))

    def select_account(self, a):
        self.accounts.selected_id = a.uuid
        self.accounts.save()
        self.rebuild_accounts()

    def remove_account(self, a):
        self.accounts.remove(a)
        self.rebuild_accounts()

    def add_offline(self):
        name, ok = QInputDialog.getText(self, _tr('Offline account'), _tr('Username:'))
        if not ok:
            return
        try:
            self.accounts.add(accmod.offline_account(name.strip()))
        except ValueError as e:
            QMessageBox.warning(self, "Igor's Box", str(e))
        self.rebuild_accounts()

    def add_msa(self):
        cid = accmod.client_id(self.settings)  # empty = normal Microsoft sign-in page
        d = LoginDialog(self, cid) if cid else LegacyLoginDialog(self)
        if d.exec() and d.account:
            self.accounts.add(d.account)
            self.rebuild_accounts()

    # --- actions ---
    def add_instance(self):
        d = NewInstanceDialog(self)
        if d.exec() and d.data:
            Instance.create(**d.data)
            self.refresh()
            self.list.setCurrentRow(self.list.count() - 1)

    def manage_instance(self, tab=None):
        i = self.need_instance()
        if not i:
            return
        from .ui_instance import InstanceWindow
        for w in self.instance_windows:
            if w.inst.id == i.id:
                w.show()
                w.raise_()
                if tab:
                    w.go(tab)
                return
        w = InstanceWindow(self, i, tab)
        self.instance_windows.append(w)
        w.show()

    def edit_instance(self):
        self.manage_instance("settings")

    def open_mods(self):
        self.manage_instance("mods")

    def duplicate_instance(self):
        i = self.need_instance()
        if not i:
            return
        name, ok = QInputDialog.getText(self, _tr('Duplicate instance'), _tr('Name of the copy:'), text=_tr('{} (copy)').format(i.name))
        if not ok or not name.strip():
            return
        self.statusBar().showMessage(_tr('Copying instance…'), 60000)
        run_async(i.duplicate, lambda _n: (self.refresh(), self.statusBar().showMessage(_tr('Instance duplicated.'), 5000)),
                  lambda e: QMessageBox.warning(self, _tr('Duplicate'), err_text(e)), name.strip())

    def change_version(self):
        from .ui_instversion import change_version
        change_version(self)

    def revert_version(self):
        from .ui_instversion import go_back
        go_back(self)

    def export_instance(self):
        i = self.need_instance()
        if not i:
            return
        dst = QFileDialog.getSaveFileName(self, _tr('Export modpack'), str(Path.home() / f"{i.name}.mrpack"), _tr('Modrinth modpack (*.mrpack)'))[0]
        if not dst:
            return
        self.statusBar().showMessage(_tr('Exporting modpack…'), 60000)

        def ok(res):
            listed, bundled = res
            self.statusBar().showMessage(_tr('Modpack exported.'), 6000)
            QMessageBox.information(self, _tr('Export modpack'), _tr('Saved {}\n\n{} file(s) are referenced from Modrinth, {} file(s) were bundled inside the pack.\nOnly share bundled files if their licenses allow it.').format(dst, len(listed), len(bundled)))

        run_async(modpacks.export_mrpack, ok, lambda e: QMessageBox.warning(self, _tr('Export'), err_text(e)), i, dst)

    def open_transfer(self):
        from .ui_transfer import TransferDialog
        TransferDialog(self).exec()
        self.refresh()

    def open_versions(self):
        from .ui_versions import VersionsDialog
        VersionsDialog(self).exec()
        self.refresh()

    def import_mrpack(self):
        f = QFileDialog.getOpenFileName(self, _tr('Import modpack'), str(Path.home() / _tr('Downloads')), _tr('Modrinth modpack (*.mrpack)'))[0]
        if f:
            self.run_import(lambda prog: modpacks.import_mrpack(f, prog), _tr('Importing modpack'))

    def import_prism(self):
        start = Path.home() / ".local/share/PrismLauncher/instances"
        d = QFileDialog.getExistingDirectory(self, _tr('Choose a Prism / MultiMC instance folder'), str(start if start.exists() else Path.home()))
        if d:
            self.run_import(lambda prog: modpacks.import_prism(d), _tr('Importing instance'))

    def run_import(self, fn, title):
        cancel = threading.Event()
        dlg = ProgressDialog(self, title, cancel)

        def work():
            return fn(Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel))

        def ok(inst):
            dlg.accept()
            self.refresh()
            self.statusBar().showMessage(_tr('Imported {}').format(inst.name), 6000)

        def fail(e):
            dlg.accept()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, title, err_text(e))

        run_async(work, ok, fail)
        dlg.exec()

    def open_folder(self):
        i = self.need_instance()
        if i:
            i.game_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(i.game_dir)))

    def delete_instance(self):
        i = self.need_instance()
        if i and QMessageBox.question(self, _tr('Delete instance'), _tr('Delete “{}” and all its worlds and mods?').format(i.name)) \
                == QMessageBox.Yes:
            i.delete()
            self.refresh()

    def open_settings(self):
        from .ui_settings import SettingsDialog
        SettingsDialog(self, self.settings).exec()

    def context_menu(self, pos):
        if not self.list.itemAt(pos):
            return
        m = QMenu(self)
        for label, fn in ((_tr('Launch'), lambda: self.launch()), (_tr('Manage…'), self.manage_instance),
                          (_tr('Mods…'), lambda: self.manage_instance("mods")), (_tr('Worlds…'), lambda: self.manage_instance("worlds")),
                          (_tr('Log…'), lambda: self.manage_instance("log")), (None, None),
                          (_tr('Change version…'), self.change_version), (_tr('Go back to a previous version…'), self.revert_version),
                          (_tr('Duplicate…'), self.duplicate_instance), (_tr('Export modpack (.mrpack)…'), self.export_instance),
                          (_tr('Open folder'), self.open_folder), (None, None), (_tr('Delete'), self.delete_instance)):
            if label is None:
                m.addSeparator()
            else:
                m.addAction(label).triggered.connect(lambda _=False, fn=fn: fn())
        m.exec(self.list.mapToGlobal(pos))

    def launch(self, inst=None, world=None, skip_backup=False):
        inst = inst or self.need_instance()
        if not inst:
            return
        if self.is_running(inst.id):
            return QMessageBox.information(self, "Igor's Box", _tr('{} is already running.').format(inst.name))
        acct = self.accounts.selected()
        if not acct:
            QMessageBox.information(self, "Igor's Box", _tr('Add an account first (top right → Account).'))
            return
        run_inst = dataclasses.replace(inst, join_world=world) if world else inst  # one-shot quick join
        cancel = threading.Event()
        dlg = ProgressDialog(self, _tr('Preparing {}').format(inst.name), cancel)

        def work():
            prog = Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel)
            if self.settings["world_backup"] and not skip_backup:
                try:
                    _made, skipped = worldbackups.backup_instance(self.settings, inst, prog)
                except Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001
                    raise BackupFailed(err_text(e)) from e
                if skipped:
                    ui_call(lambda: self.statusBar().showMessage(_tr('Too big for the automatic backup, so not copied: {}').format(", ".join(skipped)), 15000))
            plan = installer.prepare(run_inst, acct, self.settings, prog)
            self.accounts.save()
            try:
                self.before_play[inst.id] = diary.snapshot(inst.game_dir)
            except Exception:  # noqa: BLE001  (the diary must never stop the game)
                self.before_play.pop(inst.id, None)
            return plan

        def ok(plan):
            dlg.accept()
            self.start_game(inst, plan)

        def fail(e):
            dlg.accept()
            if isinstance(e, BackupFailed):
                if QMessageBox.question(self, _tr('World backup'), _tr('The automatic world backup failed:\n{}\n\nLaunch the game without a backup?').format(e)) == QMessageBox.Yes:
                    self.launch(inst, world, skip_backup=True)
            elif not isinstance(e, Cancelled):
                QMessageBox.critical(self, _tr('Could not launch'), err_text(e))

        run_async(work, ok, fail)
        dlg.exec()

    def open_tab(self, inst, tab):
        from .ui_instance import InstanceWindow
        w = InstanceWindow(self, inst, tab)
        self.instance_windows.append(w)
        w.show()

    def is_running(self, iid):
        p = self.running.get(iid)
        return p is not None and p.state() != QProcess.NotRunning

    def start_game(self, inst, plan):
        started = time.time()
        inst.last_played = started
        inst.save()
        con = ConsoleWindow(inst.name, self.settings)
        buf = []
        proc = QProcess(self)
        proc.setWorkingDirectory(str(plan.cwd))
        hide_console(proc)
        proc.setProcessChannelMode(QProcess.MergedChannels)

        def on_out():
            txt = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            buf.append(txt)
            con.add(txt)

        def finished(code, _s):
            con.add(_tr("\n[Igor's Box] Game exited with code {}").format(code))
            self.running.pop(inst.id, None)
            try:
                gamelog.save_launch_log(inst.id, "".join(buf)[-4_000_000:])
                fresh = next((i for i in list_instances() if i.id == inst.id), None)
                if fresh:
                    fresh.play_seconds += int(time.time() - started)
                    fresh.save()
            except Exception:  # noqa: BLE001
                pass
            before = self.before_play.pop(inst.id, None)
            if before is not None:
                run_async(diary.record, None, lambda e: None, inst.id, before, inst.game_dir, started)
            if self.settings["after_launch"] != "keep":
                self.showNormal()
            self.statusBar().showMessage(_tr('{} closed (code {})').format(inst.name, code), 8000)
            self.refresh()
            crash = gamelog.find_crash(inst.game_dir, started) if code != 0 else None
            if inst.id in self.hunts:
                self.hunts[inst.id].game_closed(code)
            elif code != 0:
                CrashDialog(self, inst, code, crash).show()

        proc.readyReadStandardOutput.connect(on_out)
        proc.finished.connect(finished)
        con.kill.clicked.connect(proc.kill)
        con.add(_tr("[Igor's Box] ") + " ".join(plan.cmd[:1] + ["…"]) + _tr('  (game dir: {})').format(plan.cwd))
        jm = javamod.java_major(plan.cmd[0])
        if jm:
            con.add(_tr("[Igor's Box] Java {}").format(jm))
        proc.start(plan.cmd[0], plan.cmd[1:])
        self.running[inst.id] = proc
        if self.settings["show_console"]:
            con.show()
        self.consoles.append((con, proc))
        self.statusBar().showMessage(_tr('Launched {}').format(inst.name), 5000)
        mode = self.settings["after_launch"]
        if mode == "minimize":
            self.showMinimized()
        elif mode == "hide":
            self.hide() if self.tray else self.showMinimized()


class BackupFailed(Exception):
    pass


class CrashDialog(EscDialog):
    """Shown when the game exits with an error: what happened, and quick ways to look at or share the log."""

    def __init__(self, parent, inst, code, crash_file):
        super().__init__(parent)
        self.win, self.inst, self.crash_file = parent, inst, crash_file
        self.setWindowTitle(_tr('Minecraft closed unexpectedly'))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        self.summary = ""
        text = ""
        if crash_file:
            try:
                text = gamelog.read_text(crash_file)
                self.summary = gamelog.crash_summary(text)
            except Exception:  # noqa: BLE001
                pass
        head = QLabel(_tr('<b>{}</b> exited with code {}.').format(inst.name, code))
        body = QLabel(self.summary.replace("\n", "<br>") if self.summary else
                      _tr('No crash report was found. The log tab shows the console output of this run.'))
        body.setWordWrap(True)
        body.setTextFormat(Qt.PlainText if not self.summary else Qt.RichText)
        lay.addWidget(head)
        from . import crashes
        from .ui_extras import findings_html
        try:
            mem = inst.max_mem or parent.settings["max_mem"]
            found = crashes.explain(gamelog.load_launch_log(inst.id)[-1_500_000:] + "\n" + text, code, mem)
        except Exception:  # noqa: BLE001
            found = []
        if found:
            why = QTextBrowser()
            why.setHtml(findings_html(found))
            why.setMinimumHeight(170)
            lay.addWidget(QLabel(_tr('What probably happened:')))
            lay.addWidget(why, 1)
            self.summary = "\n".join(f"- {f.title}: {f.advice}" for f in found) + "\n\n" + self.summary
            if any(f.action == "mods" for f in found) and inst.loader != "vanilla":
                mb = QPushButton(_tr('Open mods'))
                mb.clicked.connect(lambda: (self.accept(), parent.open_tab(inst, "mods")))
                lay.addWidget(mb)
        lay.addWidget(body)
        row = QHBoxLayout()
        view = QPushButton(_tr('View log'))
        view.setDefault(True)
        view.clicked.connect(self.view_log)
        copy = QPushButton(_tr('Copy summary'))
        copy.clicked.connect(lambda: QApplication.clipboard().setText(_tr('{} (code {})\n{}').format(inst.name, code, self.summary)))
        close = QPushButton(_tr('Close'))
        close.clicked.connect(self.reject)
        for w in (view, copy):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(close)
        lay.addLayout(row)

    def view_log(self):
        from .ui_instance import InstanceWindow
        w = InstanceWindow(self.win, self.inst, "log")
        self.win.instance_windows.append(w)
        if self.crash_file:
            lt = w.logtab
            lt.fill(self.crash_file)
        w.show()
        self.accept()
