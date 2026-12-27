"""3D skin preview, drawn in software with QPainter (no OpenGL needed).

Every body part is a box. With an orthographic camera each box face is a
parallelogram, so a plain affine transform maps the skin texture onto it
exactly. Faces are culled when they point away and drawn far-to-near.
"""
import math

from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QTransform
from PySide6.QtWidgets import QWidget

from .i18n import _tr

# light factor per face type (fixed in model space: simple, cheap, looks fine)
SHADE = {"top": 1.0, "front": 0.9, "right": 0.8, "left": 0.8, "back": 0.7, "bottom": 0.55}
FACE_ORDER = ("top", "bottom", "right", "front", "left", "back")


def face_rects(u, v, w, h, d):
    """Texture rectangles (x, y, w, h) of the 6 faces of a box whose texture origin is (u, v)."""
    return {"top": (u + d, v, w, d), "bottom": (u + d + w, v, w, d),
            "right": (u, v + d, d, h), "front": (u + d, v + d, w, h),
            "left": (u + d + w, v + d, d, h), "back": (u + 2 * d + w, v + d, w, h)}


def parts(slim, legacy):
    """Body parts: dicts with name, uv, size, centre, grow, swing group, pivot. y is up, feet at 0."""
    aw = 3 if (slim and not legacy) else 4
    pr, pl = (-4 - aw / 2, 18, 0), (4 + aw / 2, 18, 0)
    out = [
        dict(name="rleg", uv=(0, 16), size=(4, 12, 4), c=(-2, 6, 0), grow=0, grp="rleg", pivot=(-2, 12, 0)),
        dict(name="lleg", uv=(16, 48), size=(4, 12, 4), c=(2, 6, 0), grow=0, grp="lleg", pivot=(2, 12, 0)),
        dict(name="body", uv=(16, 16), size=(8, 12, 4), c=(0, 18, 0), grow=0, grp=None, pivot=(0, 18, 0)),
        dict(name="rarm", uv=(40, 16), size=(aw, 12, 4), c=pr, grow=0, grp="rarm", pivot=(pr[0], 22, 0)),
        dict(name="larm", uv=(32, 48), size=(aw, 12, 4), c=pl, grow=0, grp="larm", pivot=(pl[0], 22, 0)),
        dict(name="head", uv=(0, 0), size=(8, 8, 8), c=(0, 28, 0), grow=0, grp=None, pivot=(0, 24, 0)),
    ]
    over = [("hat", (32, 0), (8, 8, 8), (0, 28, 0), 0.5, None, (0, 24, 0))]
    if not legacy:
        over += [
            ("rpants", (0, 32), (4, 12, 4), (-2, 6, 0), 0.25, "rleg", (-2, 12, 0)),
            ("lpants", (0, 48), (4, 12, 4), (2, 6, 0), 0.25, "lleg", (2, 12, 0)),
            ("jacket", (16, 32), (8, 12, 4), (0, 18, 0), 0.25, None, (0, 18, 0)),
            ("rsleeve", (40, 32), (aw, 12, 4), pr, 0.25, "rarm", (pr[0], 22, 0)),
            ("lsleeve", (48, 48), (aw, 12, 4), pl, 0.25, "larm", (pl[0], 22, 0)),
        ]
    for name, uv, size, c, grow, grp, pivot in over:
        out.append(dict(name=name, uv=uv, size=size, c=c, grow=grow, grp=grp, pivot=pivot))
    return out


def box_faces(p):
    """Corner points (top-left, top-right, bottom-right, bottom-left, seen from outside) of each face."""
    cx, cy, cz = p["c"]
    w, h, d = p["size"]
    g = p["grow"]
    x0, x1, y0, y1, z0, z1 = cx - w / 2 - g, cx + w / 2 + g, cy - h / 2 - g, cy + h / 2 + g, cz - d / 2 - g, cz + d / 2 + g
    return {
        "front": ((x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)),
        "back": ((x1, y1, z0), (x0, y1, z0), (x0, y0, z0), (x1, y0, z0)),
        "right": ((x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0)),
        "left": ((x1, y1, z1), (x1, y1, z0), (x1, y0, z0), (x1, y0, z1)),
        "top": ((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)),
        "bottom": ((x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)),
    }


def rot_x(pt, pivot, a):
    x, y, z = pt
    py, pz = pivot[1], pivot[2]
    c, s = math.cos(a), math.sin(a)
    return (x, py + (y - py) * c - (z - pz) * s, pz + (y - py) * s + (z - pz) * c)


def view(pt, yaw, pitch):
    x, y, z = pt
    cy_, sy_ = math.cos(yaw), math.sin(yaw)
    x, z = x * cy_ + z * sy_, -x * sy_ + z * cy_
    cp, sp = math.cos(pitch), math.sin(pitch)
    return (x, y * cp - z * sp, y * sp + z * cp)


def legacy_to_modern(img):
    """64x32 skins only have the right limbs: build the left ones (mirrored) on a 64x64 canvas."""
    out = QImage(64, 64, QImage.Format_ARGB32)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.drawImage(0, 0, img)
    for (su, sv), (du, dv) in (((40, 16), (32, 48)), ((0, 16), (16, 48))):
        src, dst = face_rects(su, sv, 4, 12, 4), face_rects(du, dv, 4, 12, 4)
        for face, from_face in (("top", "top"), ("bottom", "bottom"), ("front", "front"), ("back", "back"),
                                ("right", "left"), ("left", "right")):
            sx, sy, w, h = src[from_face]
            dx, dy = dst[face][:2]
            p.drawImage(dx, dy, img.copy(sx, sy, w, h).mirrored(True, False))
    p.end()
    return out


def shaded(img, factor):
    if factor >= 1:
        return img
    out = QImage(img)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    p.fillRect(out.rect(), QColor(0, 0, 0, int(255 * (1 - factor))))
    p.end()
    return out


def build_textures(img, plist):
    """{(part name, face): shaded QImage} cropped from the skin."""
    tex = {}
    for p in plist:
        w, h, d = p["size"]
        for face, (x, y, fw, fh) in face_rects(*p["uv"], w, h, d).items():
            crop = img.copy(x, y, fw, fh)
            if face == "bottom":    # vanilla: the bottom texture's top row is at the back, box_faces starts at the front
                crop = crop.mirrored(False, True)
            tex[(p["name"], face)] = shaded(crop, SHADE[face])
    return tex


def project(plist, swing, yaw, pitch):
    """Visible faces as (depth, part name, face, [4 (x, y) points in model-ish units]); sorted far to near."""
    out = []
    for p in plist:
        a = swing.get(p["grp"], 0.0) if p["grp"] else 0.0
        for face, corners in box_faces(p).items():
            pts = [view(rot_x(c, p["pivot"], a) if a else c, yaw, pitch) for c in corners]
            tl, tr, _br, bl = pts[0], pts[1], pts[2], pts[3]
            ax, ay, az = tr[0] - tl[0], tr[1] - tl[1], tr[2] - tl[2]
            bx, by, bz = bl[0] - tl[0], bl[1] - tl[1], bl[2] - tl[2]
            nz = bx * ay - by * ax          # z of (down x right): outward normal seen from the camera
            if nz <= 1e-9:
                continue
            depth = sum(q[2] for q in pts) / 4
            out.append((depth, p["name"], face, [(q[0], q[1]) for q in pts]))
    out.sort(key=lambda t: t[0])
    return out


class SkinView3D(QWidget):
    """Drag to rotate, scroll to zoom, double-click to reset."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 340)
        self.setCursor(Qt.OpenHandCursor)
        self.img = None
        self.slim = False
        self.plist, self.tex = [], {}
        self.yaw, self.pitch, self.zoom_f = -0.55, 0.18, 1.0
        self.spinning, self.walking, self.phase = True, False, 0.0
        self.last = None
        self.ticker = QTimer(self)
        self.ticker.setInterval(33)
        self.ticker.timeout.connect(self.tick)

    # --- public -------------------------------------------------------
    def load_skin(self, path, slim):
        img = QImage(str(path)).convertToFormat(QImage.Format_ARGB32)
        if img.isNull() or img.width() != 64 or img.height() not in (32, 64):
            self.clear_skin()
            return False
        legacy = img.height() == 32
        if legacy:
            img = legacy_to_modern(img)
        self.img, self.slim = img, slim
        self.plist = parts(slim, legacy)
        self.tex = build_textures(img, self.plist)
        self.refresh_timer()
        self.repaint()
        return True

    def clear_skin(self):
        self.img, self.plist, self.tex = None, [], {}
        self.refresh_timer()
        self.repaint()

    def set_spin(self, on):
        self.spinning = bool(on)
        self.refresh_timer()

    def set_walk(self, on):
        self.walking = bool(on)
        if not on:
            self.phase = 0.0
            self.repaint()
        self.refresh_timer()

    def reset_view(self):
        self.yaw, self.pitch, self.zoom_f = -0.55, 0.18, 1.0
        self.repaint()

    def pose(self):
        a = 0.6 * math.sin(self.phase) if self.walking else 0.0
        return {"rarm": a, "larm": -a, "rleg": -a, "lleg": a}

    def refresh_timer(self):
        want = self.img is not None and self.isVisible() and (self.spinning or self.walking) and self.last is None
        if want and not self.ticker.isActive():
            self.ticker.start()
        elif not want and self.ticker.isActive():
            self.ticker.stop()

    def tick(self):
        if self.spinning:
            self.yaw += 0.025
        if self.walking:
            self.phase += 0.14
        self.repaint()

    # --- events ---------------------------------------------------------
    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_timer()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.refresh_timer()

    def mousePressEvent(self, e):
        self.last = e.position()
        self.setCursor(Qt.ClosedHandCursor)
        self.refresh_timer()

    def mouseMoveEvent(self, e):
        if self.last is None:
            return
        dx, dy = e.position().x() - self.last.x(), e.position().y() - self.last.y()
        self.last = e.position()
        self.yaw += dx * 0.012
        self.pitch = max(-1.3, min(1.3, self.pitch + dy * 0.012))
        self.repaint()

    def mouseReleaseEvent(self, e):
        self.last = None
        self.setCursor(Qt.OpenHandCursor)
        self.refresh_timer()

    def mouseDoubleClickEvent(self, e):
        self.reset_view()

    def wheelEvent(self, e):
        self.zoom_f = max(0.5, min(2.5, self.zoom_f * (1.1 if e.angleDelta().y() > 0 else 1 / 1.1)))
        self.repaint()

    # --- drawing ----------------------------------------------------------
    def paintEvent(self, e):
        p = QPainter(self)
        if self.img is None:
            p.setPen(self.palette().mid().color())
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, _tr('Add a skin to get started.'))
            p.end()
            return
        s = min(self.height() / 40.0, self.width() / 26.0) * self.zoom_f
        ox, oy = self.width() / 2, self.height() / 2 + 16 * s
        for _depth, name, face, pts in project(self.plist, self.pose(), self.yaw, self.pitch):
            q = [(ox + x * s, oy - y * s) for x, y in pts]
            tex = self.tex[(name, face)]
            w, h = tex.width(), tex.height()
            t = QTransform((q[1][0] - q[0][0]) / w, (q[1][1] - q[0][1]) / w,
                           (q[3][0] - q[0][0]) / h, (q[3][1] - q[0][1]) / h, q[0][0], q[0][1])
            p.setTransform(t)
            p.drawImage(QRectF(0, 0, w, h), tex)
        p.resetTransform()
        p.setPen(self.palette().mid().color())
        p.drawText(self.rect().adjusted(6, 0, -6, -4), Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap,
                   _tr('Drag to rotate · scroll to zoom · double-click to reset'))
        p.end()
