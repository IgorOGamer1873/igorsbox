"""Resource Pack Editor page: textures (with a small pixel editor), sounds, texts, new items, files and checks."""
import json
import shutil
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QBuffer, QByteArray, QIODevice, QPoint, QRect, QSize, QSortFilterProxyModel, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListView, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QStyle,
                               QTableView, QTabWidget, QToolBar, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .i18n import _tr
from . import paths, rp, sources
from .ui import EscDialog, err_text, run_async
from .ui_extras import buttons, run_job

IMAGES = "(*.png *.jpg *.jpeg *.webp *.bmp *.gif)"
SOUNDS = "(*.ogg *.mp3 *.wav *.flac *.m4a *.opus)"


def png_bytes(img):
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.convertToFormat(QImage.Format_RGBA8888).save(buf, "PNG")
    buf.close()
    return bytes(data)


def big(img, size):
    """Pixel art stays sharp: whole-number zoom when it grows."""
    k = min(size / max(1, img.width()), size / max(1, img.height()))
    k = max(1, int(k)) if k >= 1 else k
    return QPixmap.fromImage(img.scaled(max(1, int(img.width() * k)), max(1, int(img.height() * k)), Qt.KeepAspectRatio,
                                        Qt.FastTransformation if k >= 1 else Qt.SmoothTransformation))


def first_frame(img):
    """Animated textures are a tall strip; the list shows only the first picture."""
    return img.copy(0, 0, img.width(), img.width()) if img.height() > img.width() and img.height() % max(1, img.width()) == 0 else img


# ---------- windows ----------
class PackDialog(EscDialog):
    """New pack, or the settings of an open one."""

    def __init__(self, page, root=None):
        super().__init__(page)
        self.root, self.path, self.icon = root, None, None
        self.setWindowTitle(_tr("Resource pack settings") if root else _tr("New resource pack"))
        self.setMinimumWidth(460)
        f = QFormLayout(self)
        self.name_edit = QLineEdit(root.name if root else "")
        self.name_edit.setEnabled(not root)
        desc = (rp.read_meta(root) or {}).get("pack", {}).get("description", "") if root else ""
        self.keep_desc = None if isinstance(desc, str) else desc  # a text component: only replaced when something is typed
        self.desc = QLineEdit(desc if isinstance(desc, str) else "")
        if self.keep_desc is not None:
            self.desc.setPlaceholderText(_tr("(formatted text, kept as it is)"))
        self.mc = QComboBox()
        self.mc.setEditable(False)
        for v, fmt in page.versions:
            self.mc.addItem(v, fmt)
        self.mc.setCurrentIndex(max(0, self.mc.findText(page.mc if root else (page.best_version() or ""))))
        pick = QPushButton(_tr("Choose image…"))
        pick.setAutoDefault(False)
        pick.clicked.connect(self.pick)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.store)
        bb.rejected.connect(self.reject)
        self.pic = pick
        f.addRow(_tr("Name"), self.name_edit)
        f.addRow(_tr("Description"), self.desc)
        f.addRow(_tr("Minecraft version"), self.mc)
        f.addRow(_tr("Icon"), pick)
        f.addRow(self.msg)
        f.addRow(bb)

    def pick(self):
        fn = QFileDialog.getOpenFileName(self, _tr("Pack icon"), str(Path.home()), _tr("Images") + " " + IMAGES)[0]
        img = QImage(fn) if fn else QImage()
        if not img.isNull():
            side = min(img.width(), img.height())
            img = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)
            self.icon = png_bytes(img.scaled(128, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation if side > 128 else Qt.FastTransformation))
            self.pic.setText(Path(fn).name)

    def store(self):
        fmt = self.mc.currentData()
        if not fmt:
            return self.msg.setText(_tr("The list of versions could not be loaded. Check your internet connection."))
        desc = self.desc.text() if self.desc.text() or self.keep_desc is None else self.keep_desc
        try:
            if self.root:
                rp.set_meta(self.root, fmt, desc)
                self.path = self.root
            else:
                parent = paths.DATA / "resourcepacks"
                parent.mkdir(parents=True, exist_ok=True)
                self.path = rp.create(parent, self.name_edit.text(), desc, fmt)
            if self.icon:
                rp.write(self.path / "pack.png", self.icon)
        except (OSError, ValueError) as e:
            return self.msg.setText(err_text(e))
        self.accept()


class Canvas(QWidget):
    """The picture being painted, enlarged."""
    picked = Signal(QColor)

    def __init__(self, img):
        super().__init__()
        self.img, self.undo_list, self.redo_list = img.convertToFormat(QImage.Format_ARGB32), [], []
        self.tool, self.color, self.zoom, self.last, self.lines = "pencil", QColor("#e5383b"), max(1, min(32, 512 // max(img.width(), 1))), None, True
        self.fit()

    def fit(self):
        self.setFixedSize(self.img.width() * self.zoom, self.img.height() * self.zoom)
        self.update()

    def set_zoom(self, z):
        self.zoom = max(1, min(64, z))
        self.fit()

    def paintEvent(self, e):
        p, z = QPainter(self), self.zoom
        r = e.rect()
        s = max(4, z // 2)
        for y in range(r.top() // s, r.bottom() // s + 1):
            for x in range(r.left() // s, r.right() // s + 1):
                p.fillRect(x * s, y * s, s, s, QColor(90, 90, 90) if (x + y) % 2 else QColor(120, 120, 120))
        p.drawImage(QRect(0, 0, self.width(), self.height()), self.img)
        if self.lines and z >= 8:
            p.setPen(QColor(0, 0, 0, 60))
            for x in range(0, self.width(), z):
                p.drawLine(x, r.top(), x, r.bottom())
            for y in range(0, self.height(), z):
                p.drawLine(r.left(), y, r.right(), y)

    def at(self, e):
        p = e.position().toPoint()
        return QPoint(p.x() // self.zoom, p.y() // self.zoom)

    def inside(self, p):
        return self.img.rect().contains(p)

    def remember(self):
        self.undo_list = self.undo_list[-99:] + [self.img.copy()]
        self.redo_list.clear()

    def step_back(self):
        if self.undo_list:
            self.redo_list.append(self.img)
            self.img = self.undo_list.pop()
            self.update()

    def step_on(self):
        if self.redo_list:
            self.undo_list.append(self.img)
            self.img = self.redo_list.pop()
            self.update()

    def mousePressEvent(self, e):
        p = self.at(e)
        if not self.inside(p) or e.button() not in (Qt.LeftButton, Qt.RightButton):
            return
        if self.tool == "picker" or e.button() == Qt.RightButton:
            return self.picked.emit(self.img.pixelColor(p))
        self.remember()
        if self.tool == "fill":
            self.flood(p)
        else:
            self.last = p
            self.line(p, p)
        self.update()

    def mouseMoveEvent(self, e):
        if self.last is not None and e.buttons() & Qt.LeftButton:
            p = self.at(e)
            self.line(self.last, p)
            self.last = p
            self.update()

    def mouseReleaseEvent(self, _e):
        self.last = None

    def line(self, a, b):
        c = QColor(0, 0, 0, 0) if self.tool == "eraser" else self.color
        n = max(abs(a.x() - b.x()), abs(a.y() - b.y()), 1)
        for i in range(n + 1):
            p = QPoint(round(a.x() + (b.x() - a.x()) * i / n), round(a.y() + (b.y() - a.y()) * i / n))
            if self.inside(p):
                self.img.setPixelColor(p, c)

    def flood(self, p):
        old, new = self.img.pixel(p), self.color.rgba()
        if old == new:
            return
        todo = [(p.x(), p.y())]
        w, h = self.img.width(), self.img.height()
        while todo:
            x, y = todo.pop()
            if 0 <= x < w and 0 <= y < h and self.img.pixel(x, y) == old:
                self.img.setPixel(x, y, new)
                todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]


class PaintDialog(EscDialog):
    def __init__(self, parent, img, title):
        super().__init__(parent)
        self.setWindowTitle(_tr("Paint — {}").format(title))
        self.resize(760, 680)
        lay, row = QVBoxLayout(self), QHBoxLayout()
        self.canvas = Canvas(img)
        self.start = self.canvas.img.copy()
        group = QButtonGroup(self)
        for k, t, key in (("pencil", _tr("Pencil"), "P"), ("eraser", _tr("Eraser"), "E"), ("fill", _tr("Fill"), "F"), ("picker", _tr("Pick colour"), "I")):
            b = QToolButton()
            b.setText(t)
            b.setToolTip(f"{t} ({key})")
            b.setCheckable(True)
            b.setChecked(k == "pencil")
            b.setShortcut(QKeySequence(key))
            b.clicked.connect(lambda _=False, k=k: setattr(self.canvas, "tool", k))
            group.addButton(b)
            row.addWidget(b)
        self.swatch = QPushButton()
        self.swatch.setAutoDefault(False)
        self.swatch.setToolTip(_tr("Colour (right-click on the picture also picks one)"))
        self.swatch.clicked.connect(self.ask_color)
        row.addWidget(self.swatch)
        for t, fn in ((_tr("Undo"), self.canvas.step_back), (_tr("Redo"), self.canvas.step_on), ("−", lambda: self.canvas.set_zoom(self.canvas.zoom - max(1, self.canvas.zoom // 4))),
                      ("+", lambda: self.canvas.set_zoom(self.canvas.zoom + max(1, self.canvas.zoom // 4)))):
            b = QPushButton(t)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        row.addStretch()
        for keys, fn in (("Ctrl+Z", self.canvas.step_back), ("Ctrl+Y", self.canvas.step_on), ("Ctrl+Shift+Z", self.canvas.step_on)):
            QShortcut(QKeySequence(keys), self).activated.connect(fn)
        area = QScrollArea()
        area.setAlignment(Qt.AlignCenter)
        area.setWidget(self.canvas)
        self.canvas.picked.connect(self.set_color)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addLayout(row)
        lay.addWidget(area, 1)
        lay.addWidget(bb)
        self.set_color(self.canvas.color)

    def set_color(self, c):
        self.canvas.color = c
        dark = c.lightness() < 128 and c.alpha() > 127
        self.swatch.setText(c.name(QColor.HexArgb if c.alpha() < 255 else QColor.HexRgb).upper())
        self.swatch.setStyleSheet(f"background: {c.name()}; color: {'#ffffff' if dark else '#000000'}; border: 1px solid #888;")

    def ask_color(self):
        c = QColorDialog.getColor(self.canvas.color, self, _tr("Colour"), QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self.set_color(c)

    def reject(self):
        if self.canvas.img != self.start and QMessageBox.question(self, _tr("Paint"), _tr("Throw away what you painted?")) != QMessageBox.Yes:
            return
        super().reject()


class ItemDialog(EscDialog):
    """A new look for an item, kept apart from the normal one."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.image, self.model, self.command = page, None, None, ""
        fmt = page.fmt
        self.setWindowTitle(_tr("New item look"))
        self.setMinimumWidth(520)
        f = QFormLayout(self)
        about = QLabel(_tr("Gives an item a second look, for example a diamond sword that looks like a ruby one. The normal item does not change: only the one from the command below shows it."))
        about.setWordWrap(True)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("ruby_sword")
        self.ns = QLineEdit(rp.own_namespace(page.root))
        self.base = QComboBox()
        self.base.setEditable(True)
        names = page.game.names if page.game else ()
        where = "minecraft/items/" if fmt >= rp.ITEMS_FROM else "minecraft/models/item/"
        self.base.addItems(sorted(n[len(where):-5] for n in names if n.startswith(where) and n.endswith(".json")) or ["diamond_sword", "stick"])
        self.base.setCurrentText("diamond_sword")
        self.base.currentTextChanged.connect(self.sync)
        self.style_box = QComboBox()
        for k, t in (("tool", _tr("Tool or weapon (held like a sword)")), ("flat", _tr("Flat item")), ("block", _tr("Block with the same image on every side")), ("model", _tr("3D model (.json from Blockbench)"))):
            self.style_box.addItem(t, k)
        self.style_box.currentIndexChanged.connect(self.sync)
        self.b_img, self.b_mod = QPushButton(_tr("Choose image…")), QPushButton(_tr("Choose .json…"))
        self.b_img.clicked.connect(self.pick_image)
        self.b_mod.clicked.connect(self.pick_model)
        self.number = QSpinBox()
        self.number.setRange(1, 16_777_216)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ok = QPushButton(_tr("Create"))
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.make)
        for b in (self.b_img, self.b_mod):
            b.setAutoDefault(False)
        f.addRow(about)
        for t, w in ((_tr("Name"), self.name_edit), (_tr("Namespace"), self.ns), (_tr("Item that gets it"), self.base), (_tr("Kind"), self.style_box), (_tr("Image"), self.b_img),
                     (_tr("Model"), self.b_mod), (_tr("Number (custom_model_data)"), self.number)):
            f.addRow(t, w)
        f.addRow(self.msg)
        f.addRow(self.ok)
        self.form = f
        self.sync()

    def sync(self, *_):
        old = self.page.fmt < rp.ITEM_MODEL_FROM
        self.form.setRowVisible(self.number, old)
        self.form.setRowVisible(self.b_mod, self.style_box.currentData() == "model")
        if old:
            self.number.setValue(rp.next_number(self.page.root, self.base.currentText().strip()) if rp.NAME.match(self.base.currentText().strip()) else 1)

    def pick_image(self):
        fn = QFileDialog.getOpenFileName(self, _tr("Choose image…"), str(Path.home()), _tr("Images") + " " + IMAGES)[0]
        img = QImage(fn) if fn else QImage()
        if fn and img.isNull():
            return self.msg.setText(_tr("This image could not be opened."))
        if fn:
            self.image = png_bytes(img)
            self.msg.clear()
            self.b_img.setText(f"{Path(fn).name} ({img.width()}x{img.height()})")
            if not self.name_edit.text():
                self.name_edit.setText("".join(c if c in "abcdefghijklmnopqrstuvwxyz0123456789_-" else "_" for c in Path(fn).stem.lower()))

    def pick_model(self):
        fn = QFileDialog.getOpenFileName(self, _tr("Choose .json…"), str(Path.home()), "JSON (*.json)")[0]
        if fn:
            try:
                d = json.loads(Path(fn).read_text(encoding="utf-8-sig"))
                if not isinstance(d, dict) or not ("elements" in d or "parent" in d):
                    raise ValueError(_tr("this is not a Minecraft Java model"))
            except (OSError, ValueError) as e:
                return self.msg.setText(err_text(e))
            self.model = d
            self.msg.clear()
            self.b_mod.setText(Path(fn).name)

    def make(self):
        style, base = self.style_box.currentData(), self.base.currentText().strip().removeprefix("minecraft:")
        if style == "model" and not self.model:
            return self.msg.setText(_tr("Choose the .json of the model."))
        if style != "model" and not self.image:
            return self.msg.setText(_tr("Choose the image."))
        g, name = self.page.game, f"minecraft/models/item/{base}.json"
        try:
            if g and self.page.fmt >= rp.ITEMS_FROM and f"minecraft/items/{base}.json" not in g.names:
                raise ValueError(_tr("This Minecraft version has no item called “{}”.").format(base))
            self.command = rp.add_item(self.page.root, self.ns.text().strip(), self.name_edit.text().strip(), base, self.image, style, self.page.fmt,
                                       json.loads(g.read(name)) if g and name in g.names else None, self.model if style == "model" else None, self.number.value())
        except (OSError, ValueError) as e:
            return self.msg.setText(err_text(e))
        self.accept()


# ---------- tabs ----------
class TextureTab(QWidget):
    GROUPS = (("", _tr("All")), ("block", _tr("Blocks")), ("item", _tr("Items")), ("entity", _tr("Mobs and entities")), ("gui", _tr("Screens and menus")), ("particle", _tr("Particles")),
              ("painting", _tr("Paintings")), ("environment", _tr("Sky and weather")))

    def __init__(self, page):
        super().__init__()
        self.page, self.names, self.shown = page, [], 0
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText(_tr("Search textures, for example: stone"))
        self.find_edit.setClearButtonEnabled(True)
        self.group = QComboBox()
        for k, t in self.GROUPS:
            self.group.addItem(t, k)
        self.only = QComboBox()
        self.only.addItem(_tr("All textures"), False)
        self.only.addItem(_tr("Only the ones I changed"), True)
        for w in (self.find_edit, self.group, self.only):
            top.addWidget(w, 1 if w is self.find_edit else 0)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(48, 48))
        self.list.setGridSize(QSize(112, 84))
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setUniformItemSizes(True)
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.itemDoubleClicked.connect(lambda _i: self.paint_it())
        self.list.currentItemChanged.connect(lambda *_: self.show_one())
        self.list.setAcceptDrops(True)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.list, 1)
        ll.addWidget(self.count)
        right = QWidget()
        rl = QVBoxLayout(right)
        self.title = QLabel("")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        pics = QHBoxLayout()
        self.before, self.after = QLabel(), QLabel()
        for lb, t in ((self.before, _tr("Original")), (self.after, _tr("In your pack"))):
            col = QVBoxLayout()
            cap = QLabel(t)
            cap.setObjectName("muted")
            lb.setFixedSize(150, 150)
            lb.setAlignment(Qt.AlignCenter)
            col.addWidget(cap, 0, Qt.AlignHCenter)
            col.addWidget(lb)
            pics.addLayout(col)
        rl.addWidget(self.title)
        rl.addLayout(pics)
        self.acts = []
        for t, fn in ((_tr("Paint…"), self.paint_it), (_tr("Replace with an image…"), self.replace), (_tr("Open in another program"), self.outside), (_tr("Save the original as…"), self.save_original),
                      (_tr("Back to the original"), self.reset)):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            rl.addWidget(b)
            self.acts.append(b)
        rl.addStretch()
        sp = QSplitter()
        sp.addWidget(left)
        sp.addWidget(right)
        sp.setSizes([520, 330])
        lay.addLayout(top)
        lay.addWidget(sp, 1)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.setInterval(250)
        self.wait.timeout.connect(self.refill)
        self.find_edit.textChanged.connect(lambda _t: self.wait.start())
        self.group.currentIndexChanged.connect(self.refill)
        self.only.currentIndexChanged.connect(self.refill)
        self.more_timer = QTimer(self)
        self.more_timer.setInterval(0)
        self.more_timer.timeout.connect(self.draw_some)

    def own(self):
        """Textures of the pack: {game name: path}."""
        a = self.page.root / "assets"
        return {p.relative_to(a).as_posix(): p for p in sorted(a.glob("*/textures/**/*.png")) if p.is_file()} if a.is_dir() else {}

    def data(self, name):
        p = self.page.root / "assets" / name
        return p.read_bytes() if p.is_file() else (self.page.game.read(name) if self.page.game else None)

    def refill(self, *_):
        self.more_timer.stop()
        keep = self.current()
        self.list.clear()
        if not self.page.root:
            return
        mine, t, g = self.own(), self.find_edit.text().strip().lower().replace(" ", "_"), self.group.currentData()
        names = set(mine) if self.only.currentData() else set(mine) | set(self.page.game.textures() if self.page.game else ())
        pick = [n for n in names if (not g or n.split("/")[2:3] == [g] or n.split("/")[2:3] == [g + "s"]) and t in n.split("/", 2)[2].lower()]
        blank = QPixmap(48, 48)  # every row needs an icon from the start, or the list makes room for none
        blank.fill(Qt.transparent)
        blank = QIcon(blank)
        short = lambda n: n.rsplit("/", 1)[1][:-4]
        self.names = sorted(pick, key=lambda n: (n not in mine, not short(n).startswith(t), short(n)))
        for n in self.names[:1500]:
            it = QListWidgetItem(blank, ("● " if n in mine else "") + short(n))
            it.setToolTip(n)
            it.setData(Qt.UserRole, n)
            it.setTextAlignment(Qt.AlignHCenter)
            self.list.addItem(it)
            if n == keep:
                self.list.setCurrentItem(it)
        self.tell()
        self.shown = 0
        self.more_timer.start()
        self.show_one()

    def tell(self):
        mine, extra = self.own(), len(self.names) - self.list.count()
        self.count.setText(_tr("{} textures, {} changed by you").format(len(self.names), sum(n in mine for n in self.names)) + (" — " + _tr("showing the first {}, search to see the others").format(self.list.count()) if extra > 0 else ""))

    def draw_some(self):
        """Icons come a few at a time, so typing never waits."""
        for _ in range(40):
            it = self.list.item(self.shown)
            if not it:
                return self.more_timer.stop()
            self.draw(it)
            self.shown += 1

    def draw(self, it):
        img = QImage.fromData(self.data(it.data(Qt.UserRole)) or b"")
        if not img.isNull():
            it.setIcon(QIcon(big(first_frame(img), 48)))

    def current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def show_one(self):
        n = self.current()
        for i, b in enumerate(self.acts):
            b.setEnabled(bool(n))
        for lb in (self.before, self.after):
            lb.clear()
        if not n:
            return self.title.setText(_tr("Pick a texture on the left. Double-click to paint it."))
        g, p = self.page.game, self.page.root / "assets" / n
        old = QImage.fromData((g.read(n) if g else None) or b"")
        new = QImage(str(p)) if p.is_file() else QImage()
        text = f"<b>{n.rsplit('/', 1)[1][:-4]}</b><br>{n}"
        for lb, im in ((self.before, old), (self.after, new)):
            if not im.isNull():
                lb.setPixmap(big(first_frame(im), 144))
        size = old if not old.isNull() else new
        if not size.isNull():
            text += f"<br>{size.width()}x{size.height()}" + (" — " + _tr("animated: each square is one picture") if first_frame(size) is not size else "")
        self.title.setText(text)
        self.acts[3].setEnabled(not old.isNull())
        self.acts[4].setEnabled(p.is_file())
        self.acts[4].setText(_tr("Back to the original") if not old.isNull() or not p.is_file() else _tr("Remove from the pack"))

    def put(self, name, data):
        dst = rp.where(self.page.root, name)
        g, anim = self.page.game, name + ".mcmeta"
        a, b = QImage.fromData(data), QImage.fromData((g.read(name) if g else None) or b"")
        # an animated texture needs its .mcmeta in the pack only when the new picture is a strip too
        if not b.isNull() and first_frame(b) is not b and first_frame(a) is not a and g.read(anim) and not rp.where(self.page.root, anim).exists():
            rp.write(rp.where(self.page.root, anim), g.read(anim))
        rp.write(dst, data)
        self.refresh_one(name)

    def refresh_one(self, name):
        it = self.list.currentItem()
        if it and it.data(Qt.UserRole) == name:
            own = (self.page.root / "assets" / name).is_file()
            it.setText(("● " if own else "") + name.rsplit("/", 1)[1][:-4])
            self.draw(it)
            self.show_one()
            self.tell()
        else:
            self.refill()

    def paint_it(self):
        n = self.current()
        img = QImage.fromData(self.data(n) or b"") if n else QImage()
        if img.isNull():
            return
        d = PaintDialog(self, img, n.rsplit("/", 1)[1])
        if d.exec():
            self.save_image(n, d.canvas.img)

    def save_image(self, n, img):
        try:
            self.put(n, png_bytes(img))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, _tr("Textures"), err_text(e))

    def replace(self):
        n = self.current()
        fn = QFileDialog.getOpenFileName(self, _tr("Replace with an image…"), str(Path.home()), _tr("Images") + " " + IMAGES)[0] if n else ""
        if not fn:
            return
        img = QImage(fn)
        if img.isNull():
            return QMessageBox.warning(self, _tr("Textures"), _tr("This image could not be opened."))
        old = QImage.fromData(self.data(n) or b"")
        if not old.isNull() and img.width() * old.height() != img.height() * old.width():
            r = QMessageBox.question(self, _tr("Textures"), _tr("The original is {}x{} and this image is {}x{}, with another shape, so it can look stretched in the game. Use it anyway?").format(
                old.width(), old.height(), img.width(), img.height()))
            if r != QMessageBox.Yes:
                return
        self.save_image(n, img)

    def outside(self):
        """Copy the original into the pack and open it; the list updates when this window gets the focus back."""
        n = self.current()
        if not n:
            return
        p = self.page.root / "assets" / n
        try:
            if not p.is_file():
                self.put(n, self.page.game.read(n))
        except (OSError, ValueError) as e:
            return QMessageBox.warning(self, _tr("Textures"), err_text(e))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        self.page.say(_tr("Save in the other program and come back here: the texture updates by itself."), 9000)

    def save_original(self):
        n = self.current()
        data = self.page.game.read(n) if n and self.page.game else None
        fn = QFileDialog.getSaveFileName(self, _tr("Save the original as…"), str(Path.home() / n.rsplit("/", 1)[1]), "PNG (*.png)")[0] if data else ""
        if fn:
            Path(fn).write_bytes(data)

    def reset(self):
        n = self.current()
        if n and (self.page.root / "assets" / n).is_file() and QMessageBox.question(self, _tr("Textures"), _tr("Remove your version of {} from the pack?").format(n)) == QMessageBox.Yes:
            rp.reset(self.page.root, n)
            self.refill()


class SoundTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.player = page, None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText(_tr("Search sounds, for example: creeper"))
        self.find_edit.setClearButtonEnabled(True)
        self.only = QComboBox()
        self.only.addItem(_tr("All sounds"), False)
        self.only.addItem(_tr("Only the ones I changed"), True)
        top.addWidget(self.find_edit, 1)
        top.addWidget(self.only)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.play())
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.note)
        lay.addLayout(buttons((_tr("▶  Listen"), self.play), (_tr("■  Stop"), self.quiet), (_tr("Replace with a sound…"), self.replace), (_tr("Back to the original"), self.reset),
                              (_tr("New sound…"), self.new)))
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.setInterval(250)
        self.wait.timeout.connect(self.refill)
        self.find_edit.textChanged.connect(lambda _t: self.wait.start())
        self.only.currentIndexChanged.connect(self.refill)

    def refill(self, *_):
        keep = self.current()
        self.list.clear()
        if not self.page.root:
            return
        a, t = self.page.root / "assets", self.find_edit.text().strip().lower().replace(" ", "_")
        mine = {p.relative_to(a).as_posix() for p in a.glob("*/sounds/**/*.ogg")} if a.is_dir() else set()
        names = set(mine) if self.only.currentData() else mine | set(self.page.game.sounds() if self.page.game else ())
        for n in sorted((n for n in names if t in n.lower()), key=lambda n: (n not in mine, n)):
            it = QListWidgetItem(("● " if n in mine else "    ") + n.replace("/sounds/", ":", 1)[:-4])
            it.setData(Qt.UserRole, n)
            self.list.addItem(it)
            if n == keep:
                self.list.setCurrentItem(it)
        self.note.setText(_tr("{} sounds, {} changed by you. Minecraft uses .ogg; other kinds are converted when ffmpeg is installed.").format(self.list.count(), len(mine)))

    def current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def play(self):
        n = self.current()
        if not n:
            return
        p = self.page.root / "assets" / n

        def got(f):
            self.quiet()
            try:
                from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
                if self.player is None:
                    self.player, self.speaker = QMediaPlayer(self), QAudioOutput(self)
                    self.player.setAudioOutput(self.speaker)
                    self.player.errorOccurred.connect(lambda _e, text: self.note.setText(_tr("This sound could not be played here: {}").format(text)))
                self.player.setSource(QUrl.fromLocalFile(str(f)))
                self.player.play()
            except ImportError:  # some installs of PySide6 come without sound
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

        def fetch():
            if p.is_file():
                return p
            f = paths.CACHE / "listen.ogg"
            rp.write(f, self.page.game.read(n))
            return f

        run_async(fetch, got, lambda e: self.note.setText(err_text(e)))

    def quiet(self):
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())

    def ask_file(self, title, use):
        fn = QFileDialog.getOpenFileName(self, title, str(Path.home()), _tr("Sounds") + " " + SOUNDS)[0]
        if fn:
            self.note.setText(_tr("Preparing the sound…"))
            run_async(rp.to_ogg, use, lambda e: self.note.setText(err_text(e)), fn)

    def replace(self):
        n, root = self.current(), self.page.root
        if not n:
            return self.note.setText(_tr("Pick a sound first."))

        def use(data):
            self.quiet()
            rp.write(rp.where(root, n), data)
            self.page.refresh_tabs()
            self.note.setText(_tr("Replaced. Some sounds have several files (step1, step2…): the game picks one at random."))

        self.ask_file(_tr("Replace with a sound…"), use)

    def reset(self):
        n = self.current()
        if n and (self.page.root / "assets" / n).is_file() and QMessageBox.question(self, _tr("Sounds"), _tr("Remove your version of {} from the pack?").format(n)) == QMessageBox.Yes:
            self.quiet()
            rp.reset(self.page.root, n)
            self.refill()

    def new(self):
        name, ok = QInputDialog.getText(self, _tr("New sound…"), _tr("Name of the sound, for example: boss.roar"))
        if not ok or not name.strip():
            return
        root = self.page.root

        def use(data):
            try:
                cmd = rp.add_sound(root, rp.own_namespace(root), name.strip(), data)
            except (OSError, ValueError) as e:
                return self.note.setText(err_text(e))
            self.page.refresh_tabs()
            QGuiApplication.clipboard().setText(cmd)
            self.note.setText(_tr("Created. To hear it in the game (already copied): {}").format(cmd))

        self.ask_file(_tr("New sound…"), use)


class TextModel(QAbstractTableModel):
    """key | the game's text | yours"""
    failed = Signal(str)

    def __init__(self, page):
        super().__init__()
        self.page, self.keys, self.game, self.mine, self.lang = page, [], {}, {}, "en_us"

    def load(self, lang, game, mine):
        self.beginResetModel()
        self.lang, self.game, self.mine = lang, game, mine
        self.keys = sorted(set(game) | set(mine))
        self.endResetModel()

    def rowCount(self, _p=None):
        return len(self.keys)

    def columnCount(self, _p=None):
        return 3

    def headerData(self, i, o, role=Qt.DisplayRole):
        return (_tr("Text in the game"), _tr("Your text"), _tr("Code"))[i] if o == Qt.Horizontal and role == Qt.DisplayRole else None

    def data(self, ix, role=Qt.DisplayRole):
        k = self.keys[ix.row()]
        if role in (Qt.DisplayRole, Qt.EditRole):
            if ix.column() == 1 and role == Qt.EditRole:
                return self.mine.get(k, self.game.get(k, ""))
            return (self.game.get(k, ""), self.mine.get(k, ""), k)[ix.column()]
        if role == Qt.ToolTipRole:
            return f"{k}\n{self.game.get(k, '')}"
        return None

    def flags(self, ix):
        return super().flags(ix) | (Qt.ItemIsEditable if ix.column() == 1 else Qt.NoItemFlags)

    def setData(self, ix, value, role=Qt.EditRole):
        if role != Qt.EditRole or ix.column() != 1:
            return False
        k = self.keys[ix.row()]
        new = None if value == "" or (value == self.game.get(k) and k not in self.mine) else value
        if new == self.mine.get(k):
            return False
        try:
            rp.set_text(self.page.root, self.lang, k, new)
        except (OSError, ValueError) as e:
            self.failed.emit(err_text(e))
            return False
        self.mine.pop(k, None) if new is None else self.mine.__setitem__(k, new)
        self.dataChanged.emit(ix, ix)
        return True


class TextFilter(QSortFilterProxyModel):
    needle, only = "", False

    def filterAcceptsRow(self, row, _p):
        m = self.sourceModel()
        k = m.keys[row]
        if self.only and k not in m.mine:
            return False
        return not self.needle or self.needle in k or self.needle in m.game.get(k, "").lower() or self.needle in m.mine.get(k, "").lower()


class TextTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.turn = page, 0
        self.wanted = "pt_br" if _tr("Texts") != "Texts" else "en_us"  # the app's language, until another one is picked
        lay, top = QVBoxLayout(self), QHBoxLayout()
        self.lang = QComboBox()
        self.lang.currentIndexChanged.connect(self.load)
        self.lang.activated.connect(lambda _i: setattr(self, "wanted", self.lang.currentText()))
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText(_tr("Search a text, for example: diamond"))
        self.find_edit.setClearButtonEnabled(True)
        self.only = QComboBox()
        self.only.addItem(_tr("All texts"), False)
        self.only.addItem(_tr("Only the ones I changed"), True)
        for w in (QLabel(_tr("Language")), self.lang, self.find_edit, self.only):
            top.addWidget(w, 1 if w is self.find_edit else 0)
        self.model, self.proxy = TextModel(page), TextFilter()
        self.proxy.setSourceModel(self.model)
        self.proxy.setDynamicSortFilter(False)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        self.model.failed.connect(self.note.setText)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.note)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.setInterval(250)
        self.wait.timeout.connect(self.narrow)
        self.find_edit.textChanged.connect(lambda _t: self.wait.start())
        self.only.currentIndexChanged.connect(self.narrow)

    def refill(self):
        self.lang.blockSignals(True)
        self.lang.clear()
        a = self.page.root / "assets/minecraft/lang"
        have = {p.stem for p in a.glob("*.json")} if a.is_dir() else set()
        self.lang.addItems(sorted(have | set(self.page.game.languages() if self.page.game else ["en_us"])))
        self.lang.setCurrentIndex(max(0, self.lang.findText(self.wanted)))
        self.lang.blockSignals(False)
        self.load()

    def load(self, *_):
        lang, g, root = self.lang.currentText(), self.page.game, self.page.root
        if not lang or not root:
            return
        self.turn += 1
        turn = self.turn
        self.note.setText(_tr("Loading…"))

        def work():
            mine = rp.read_json(rp.where(root, f"minecraft/lang/{lang}.json"))
            return (g.texts(lang) if g else {}), {k: v for k, v in mine.items() if isinstance(v, str)}

        def ok(res):
            if turn == self.turn and root == self.page.root:
                self.model.load(lang, *res)
                self.narrow()

        run_async(work, ok, lambda e: self.note.setText(err_text(e)) if turn == self.turn else None)

    def narrow(self, *_):
        self.proxy.needle, self.proxy.only = self.find_edit.text().strip().lower(), bool(self.only.currentData())
        self.proxy.invalidate()
        self.note.setText(_tr("{} texts, {} changed by you. Double-click “Your text” to change; leave it empty to go back to the original. Only who plays in this language sees it.").format(
            self.proxy.rowCount(), len(self.model.mine)))


class FileTab(QWidget):
    """Every file of the pack, with a text editor for the JSON ones."""

    def __init__(self, page):
        super().__init__()
        self.page, self.open_path = page, None
        lay = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(lambda *_: self.pick())
        from .ui_datapacks import CodeEdit, Highlighter
        self.edit = CodeEdit()
        self.hl = Highlighter(self.edit.document(), "json")
        self.edit.textChanged.connect(self.judge)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        sp = QSplitter()
        sp.addWidget(self.tree)
        sp.addWidget(self.edit)
        sp.setSizes([300, 560])
        lay.addWidget(sp, 1)
        lay.addWidget(self.msg)
        row = buttons((_tr("Save"), self.save), (_tr("Open in another program"), self.outside), (_tr("Delete file"), self.drop))
        self.b_save = row.itemAt(0).widget()
        lay.addLayout(row)
        sc = QShortcut(QKeySequence("Ctrl+S"), self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.save)
        self.show_text(None)

    def unsaved(self):
        return self.open_path is not None and self.edit.document().isModified()

    def settle(self):
        """Ask about unsaved text. False = stay here."""
        if not self.unsaved():
            return True
        r = QMessageBox.question(self, _tr("Unsaved changes"), _tr("Save changes to {}?").format(self.open_path.name), QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        if r == QMessageBox.Discard:
            self.edit.document().setModified(False)
        return r == QMessageBox.Discard

    def refill(self):
        keep = self.open_path
        self.tree.blockSignals(True)
        self.tree.clear()
        if self.page.root:
            nodes = {}
            for n in rp.files(self.page.root):
                parent, parts = self.tree.invisibleRootItem(), n.split("/")
                for i in range(len(parts)):
                    key = "/".join(parts[:i + 1])
                    if key not in nodes:
                        it = QTreeWidgetItem([parts[i]])
                        it.setIcon(0, self.style().standardIcon(QStyle.SP_FileIcon if i == len(parts) - 1 else QStyle.SP_DirIcon))
                        it.setData(0, Qt.UserRole, n if i == len(parts) - 1 else "")
                        parent.addChild(it)
                        it.setExpanded(i < 3)
                        nodes[key] = it
                    parent = nodes[key]
                if keep == self.page.root / n:
                    self.tree.setCurrentItem(parent)
        self.tree.blockSignals(False)
        if keep and not keep.exists():
            self.show_text(None)
        elif keep and not self.unsaved():
            self.show_text(keep)

    def current(self):
        it = self.tree.currentItem()
        n = it.data(0, Qt.UserRole) if it else ""
        return self.page.root / n if n else None

    def pick(self):
        p = self.current()
        if not p or p == self.open_path:
            return
        if not self.settle():
            return QTimer.singleShot(0, self.refill)  # puts the selection back on the open file
        self.show_text(p)

    def show_text(self, p):
        text = None
        if p and p.suffix.lower() in (".json", ".mcmeta", ".txt", ".vsh", ".fsh", ".glsl", ".properties") and p.stat().st_size < 3_000_000:
            try:
                text = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                text = None
        self.open_path = p if text is not None else None
        self.edit.blockSignals(True)
        self.edit.setPlainText(text or "")
        self.edit.blockSignals(False)
        self.edit.document().setModified(False)
        self.edit.setReadOnly(text is None)
        self.b_save.setEnabled(text is not None)
        self.msg.setText("" if text is not None else _tr("Pick a .json file to edit it here.") if not p or p.is_dir() else _tr("This file is not text. Use the other tabs or open it in another program."))
        if text is not None:
            self.judge()

    def judge(self):
        if self.open_path and self.open_path.suffix in (".json", ".mcmeta"):
            try:
                json.loads(self.edit.toPlainText())
                self.msg.setText(_tr("✔ No problems found"))
            except ValueError as e:
                self.msg.setText(_tr("JSON error: {}").format(e))

    def save(self):
        if not self.open_path:
            return True
        try:
            rp.write(self.open_path, self.edit.toPlainText().encode())
        except OSError as e:
            QMessageBox.warning(self, _tr("Save"), err_text(e))
            return False
        self.edit.document().setModified(False)
        self.page.say(_tr("Saved {}").format(self.open_path.name))
        self.page.refresh_tabs(self)
        return True

    def outside(self):
        p = self.current()
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def drop(self):
        p = self.current()
        if not p:
            return
        if p == self.page.root / "pack.mcmeta":
            return QMessageBox.information(self, _tr("Delete file"), _tr("pack.mcmeta is required, so it can't be deleted."))
        if QMessageBox.question(self, _tr("Delete file"), _tr("Delete “{}”? This cannot be undone.").format(p.relative_to(self.page.root).as_posix())) == QMessageBox.Yes:
            try:
                p.unlink()
            except OSError as e:
                return QMessageBox.warning(self, _tr("Delete file"), err_text(e))
            if p == self.open_path:
                self.show_text(None)
            self.page.refresh_tabs()


# ---------- page ----------
class ResourcePackPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.root, self.game, self.mc, self.fmt, self.versions, self.turn, self.asked = win, None, None, "", 0, [], 0, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.tb = QToolBar()
        self.tb.setMovable(False)
        self.tb.setIconSize(QSize(26, 26))
        self.tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        SP, st = QStyle.StandardPixmap, self.style()
        self.pack_acts = []
        for entry in ((_tr("New pack"), SP.SP_FileDialogNewFolder, self.new_pack, False), (_tr("Open folder"), SP.SP_DirOpenIcon, self.open_dialog, False),
                                     (_tr("Open .zip"), SP.SP_DialogOpenButton, self.open_zip, False), (_tr("From an instance"), SP.SP_DriveHDIcon, self.open_from_instance, False), None,
                                     (_tr("New item look"), SP.SP_FileDialogListView, self.new_item, True), (_tr("Check"), SP.SP_DialogApplyButton, self.check_pack, True),
                                     (_tr("Pack settings"), SP.SP_FileDialogInfoView, self.edit_pack, True), (_tr("Show Folder"), SP.SP_DirIcon, self.show_folder, True), None,
                                     (_tr("Install"), SP.SP_DialogSaveButton, self.install, True), (_tr("Export .zip"), SP.SP_FileDialogContentsView, self.export, True)):
            if entry is None:
                self.tb.addSeparator()
                continue
            text, icon, fn, need = entry
            a = self.tb.addAction(st.standardIcon(icon), text)
            a.triggered.connect(lambda _=False, fn=fn: fn())
            if need:
                self.pack_acts.append(a)
        lay.addWidget(self.tb)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setAlignment(Qt.AlignCenter)
        el.setSpacing(12)
        title = QLabel(_tr("Resource Pack Editor"))
        title.setObjectName("hero")
        sub = QLabel(_tr("Change textures, sounds and texts of the game, or give items a new look."))
        sub.setObjectName("muted")
        row = QHBoxLayout()
        row.setAlignment(Qt.AlignCenter)
        for text, fn, first in ((_tr("New resource pack"), self.new_pack, True), (_tr("Open folder"), self.open_dialog, False), (_tr("Open .zip"), self.open_zip, False)):
            b = QPushButton(text)
            b.setDefault(first)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        self.recent = QPushButton("")
        self.recent.clicked.connect(lambda: self.open_pack(self.win.settings["last_respack"]))
        for w in (title, sub):
            el.addWidget(w, 0, Qt.AlignHCenter)
        el.addLayout(row)
        el.addWidget(self.recent, 0, Qt.AlignHCenter)
        self.stack.addWidget(empty)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(10, 8, 10, 8)
        self.head = QLabel("")
        self.head.setWordWrap(True)
        self.get_game = QPushButton(_tr("Download the original textures, sounds and texts"))
        self.get_game.clicked.connect(self.load_game)
        self.tabs = QTabWidget()
        self.textures, self.sounds, self.texts, self.files = TextureTab(self), SoundTab(self), TextTab(self), FileTab(self)
        for w, t in ((self.textures, _tr("Textures")), (self.sounds, _tr("Sounds")), (self.texts, _tr("Texts")), (self.files, _tr("Files"))):
            self.tabs.addTab(w, t)
        self.tabs.currentChanged.connect(lambda _i: self.sounds.quiet())
        bl.addWidget(self.head)
        bl.addWidget(self.get_game)
        bl.addWidget(self.tabs, 1)
        self.stack.addWidget(body)
        self.sync()

    def say(self, text, ms=5000):
        self.win.statusBar().showMessage(text, ms)

    def sync(self):
        for a in self.pack_acts:
            a.setEnabled(self.root is not None)
        last = self.win.settings["last_respack"]
        ok = bool(last) and Path(last).is_dir()
        self.recent.setVisible(ok)
        if ok:
            self.recent.setText(_tr("Reopen {}").format(Path(last).name))

    # --- versions
    def on_show(self):
        if not self.asked:
            self.asked = True
            self.load_versions()
        self.sync()

    def load_versions(self, then=None):
        def work():
            online = rp.online_formats()
            names = [v["id"] for v in sources.minecraft_versions() if v["type"] == "release"]
            return rp.known(online, names)

        def ok(vs):
            self.versions = vs
            if then:
                then()

        def fail(e):
            self.versions = [(hi[0] and f"{hi[0]}.{hi[1]}" + (f".{hi[2]}" if hi[2] else ""), f) for _lo, hi, f in reversed(rp._TABLE)]
            if then:
                then()

        run_async(work, ok, fail)

    def with_versions(self, then):
        if self.versions:
            return then()
        self.say(_tr("Loading the list of versions…"))
        self.load_versions(then)

    def best_version(self):
        """The version of the instance played last, when a pack can be made for it."""
        known = {v for v, _f in self.versions}
        mine = sorted((i for i in self.win.instances if i.mc in known), key=lambda i: -i.last_played)
        return mine[0].mc if mine else (self.versions[0][0] if self.versions else "")

    # --- open and close
    def confirm_close(self):
        return self.files.settle()

    def new_pack(self):
        self.with_versions(self._new_pack)

    def _new_pack(self):
        d = PackDialog(self)
        if d.exec() and d.path:
            self.open_pack(d.path, d.mc.currentText())

    def edit_pack(self):
        if self.root and self.files.settle():
            self.with_versions(self._edit_pack)

    def _edit_pack(self):
        d = PackDialog(self, self.root)
        if d.exec():
            self.open_pack(self.root, d.mc.currentText())

    def open_dialog(self):
        last = self.win.settings["last_respack"]
        d = QFileDialog.getExistingDirectory(self, _tr("Open a resource pack folder"), last if last and Path(last).is_dir() else str(paths.DATA / "resourcepacks"))
        if d:
            self.open_pack(d)

    def open_zip(self, start=None):
        fn = QFileDialog.getOpenFileName(self, _tr("Open .zip"), start or str(Path.home() / _tr("Downloads")), "Zip (*.zip)")[0]
        if fn:
            self.unpack(fn)

    def unpack(self, fn):
        parent = paths.DATA / "resourcepacks"
        parent.mkdir(parents=True, exist_ok=True)

        def ok(p):
            self.open_pack(p)
            self.say(_tr("Opened a copy to edit in {}. The .zip was not changed.").format(p), 9000)

        run_job(self, _tr("Opening the .zip"), lambda prog: (prog.status(Path(fn).name), rp.unpack(fn, parent))[1], ok)

    def open_from_instance(self):
        found = []
        for i in self.win.instances:
            d = i.game_dir / "resourcepacks"
            for p in sorted(d.iterdir()) if d.is_dir() else []:
                if (p.is_dir() and (p / "pack.mcmeta").exists()) or p.suffix.lower() == ".zip":
                    found.append((f"{i.name} — {p.name}", p))
        if not found:
            return QMessageBox.information(self, _tr("Resource pack"), _tr("None of your instances has a resource pack."))
        names = [n for n, _p in found]
        name, ok = QInputDialog.getItem(self, _tr("Resource pack"), _tr("Which one?"), names, 0, False)
        if ok:
            p = found[names.index(name)][1]
            self.open_pack(p) if p.is_dir() else self.unpack(p)

    def open_pack(self, path, mc=None):
        self.with_versions(lambda: self._open_pack(Path(path), mc))

    def _open_pack(self, path, mc):
        if not path.is_dir():
            return QMessageBox.warning(self, _tr("Resource pack"), _tr("{} is not a folder.").format(path))
        if rp.read_format(path) is None:
            return QMessageBox.warning(self, _tr("Resource pack"), _tr("This folder has no valid pack.mcmeta, so it is not a resource pack."))
        if not self.files.settle():
            return
        self.sounds.quiet()
        self.files.show_text(None)
        self.root, self.fmt = path, rp.read_format(path)
        # several versions share one format: prefer the one that is already on this computer
        same = [v for v, f in self.versions if f == self.fmt]
        self.mc = mc or next((v for v in same if rp.jar_of(v).exists()), None) or rp.mc_for(self.fmt, self.versions)
        self.win.settings["last_respack"] = str(path)
        self.win.settings.save()
        self.stack.setCurrentIndex(1)
        self.sync()
        self.set_game(None)
        if rp.jar_of(self.mc).exists():
            self.load_game()

    def set_game(self, g):
        if self.game:
            self.game.close()
        self.game = g
        self.head.setText(f"<b>{self.root.name}</b>   <span style='color:#7d8794'>Minecraft {self.mc} · format {self.fmt}</span>")
        self.get_game.setVisible(g is None)
        self.refresh_tabs()

    def load_game(self):
        root, mc = self.root, self.mc

        def ok(g):
            if self.root == root and self.mc == mc:
                self.set_game(g)
            else:
                g.close()

        run_job(self, _tr("Files of Minecraft {}").format(mc), lambda prog: rp.game(mc, prog), ok)

    def refresh_tabs(self, but=None):
        for t in (self.textures, self.sounds, self.texts, self.files):
            if t is not but:
                t.refill()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.ActivationChange and self.isActiveWindow() and self.root and self.isVisible():
            QTimer.singleShot(0, self.textures.show_one)  # a texture may have been saved in another program
            it = self.textures.list.currentItem()
            if it:
                self.textures.draw(it)

    # --- pack tools
    def new_item(self):
        if not self.root:
            return
        d = ItemDialog(self)
        if d.exec():
            self.refresh_tabs()
            QGuiApplication.clipboard().setText(d.command)
            QMessageBox.information(self, _tr("New item look"), _tr("Created. Install the pack, turn it on in the game and run this command (already copied):\n\n{}").format(d.command))

    def check_pack(self):
        if not self.root or not self.files.settle():
            return
        from .ui_datapacks import ProblemsDialog
        problems = rp.check(self.root, self.game)
        if not problems:
            return QMessageBox.information(self, _tr("Check"), _tr("No problems found."))

        def show(n):
            self.tabs.setCurrentWidget(self.files)
            self.files.show_text(self.root / n)

        ProblemsDialog(self, problems, show).exec()

    def show_folder(self):
        if self.root:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root)))

    def install(self):
        if not self.root or not self.files.settle():
            return
        insts = sorted(self.win.instances, key=lambda i: (i.mc != self.mc, -i.last_played))
        if not insts:
            return QMessageBox.information(self, _tr("Install"), _tr("Create an instance in the Launcher first."))
        names = [f"{i.name} ({i.mc})" for i in insts]
        name, ok = QInputDialog.getItem(self, _tr("Install"), _tr("Into which instance?"), names, 0, False)
        if not ok:
            return
        inst = insts[names.index(name)]
        dest = inst.game_dir / "resourcepacks" / self.root.name
        if dest.exists() and dest.resolve() != self.root.resolve() and QMessageBox.question(self, _tr("Install"), _tr("“{}” is already in this instance. Replace it?").format(self.root.name)) != QMessageBox.Yes:
            return
        try:
            rp.install(self.root, inst.game_dir)
        except (OSError, shutil.Error) as e:
            return QMessageBox.warning(self, _tr("Install"), err_text(e))
        self.say(_tr("Installed. In the game: Options → Resource Packs. If it was already on, press F3 + T."), 12000)

    def export(self):
        if not self.root or not self.files.settle():
            return
        fn = QFileDialog.getSaveFileName(self, _tr("Export .zip"), str(Path.home() / f"{self.root.name}.zip"), "Zip (*.zip)")[0]
        if fn:
            try:
                rp.export(self.root, fn if fn.endswith(".zip") else fn + ".zip")
            except OSError as e:
                return QMessageBox.warning(self, _tr("Export .zip"), err_text(e))
            self.say(_tr("Exported to {}").format(fn))
