"""What nobody wants to see in a window: text cut, a button without an icon. audit(window) gives the list of problems."""
from PySide6.QtWidgets import QAbstractScrollArea, QDialogButtonBox, QLabel, QPushButton, QScrollArea


def audit(win):
    bad = []
    for b in win.findChildren(QPushButton):
        if not b.isVisibleTo(win) or not b.text().strip():
            continue
        inbox = isinstance(b.parent(), QDialogButtonBox)
        if b.icon().isNull() and not b.isFlat() and not b.isCheckable() and not inbox and not b.text().startswith("#"):
            bad.append("no icon: " + b.text())
        if b.width() < b.fontMetrics().horizontalAdvance(b.text().replace("&", "")) + (b.iconSize().width() if not b.icon().isNull() else 0):
            bad.append(f"cut button ({b.width()}): {b.text()}")
        if b.height() < b.fontMetrics().height():
            bad.append("squashed button: " + b.text())
        if not inbox and any(x.isVisibleTo(win) and x.geometry().intersects(b.geometry()) for x in b.parent().children() if isinstance(x, QAbstractScrollArea)):
            bad.append("button over a list: " + b.text())
    for x in win.findChildren(QLabel):
        if x.isVisibleTo(win) and x.text() and x.width() > 60 and x.pixmap().isNull():
            need = x.heightForWidth(x.width()) if x.wordWrap() else x.fontMetrics().height()
            if x.height() < need - 3:
                bad.append(f"cut text ({x.height()} of {need}): {x.text()[:70]}")
    for x in win.findChildren(QScrollArea):  # wider than the window = things hidden at the right
        if x.isVisibleTo(win) and x.horizontalScrollBar().maximum() > 0 and win.width() >= 1000:
            bad.append(f"scrolls sideways by {x.horizontalScrollBar().maximum()}: {type(x.widget()).__name__}")
    return bad
