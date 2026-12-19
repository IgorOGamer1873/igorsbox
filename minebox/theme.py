"""Colours and Qt style sheet (dark/light + accent colours)."""
ACCENTS = {"green": "#2fd18b", "blue": "#4c9bff", "purple": "#a47bff", "orange": "#ff9f43",
           "pink": "#ff6fb1", "red": "#e5383b", "teal": "#27c4c4", "yellow": "#f2c94c"}
SCHEMES = {
    "dark": dict(bg="#14171c", panel="#1a1e25", card="#20252d", hover="#2a303a", border="#2c333d",
                 text="#e6e9ee", muted="#8b95a5", input="#171b21"),
    "light": dict(bg="#f4f6f9", panel="#ffffff", card="#ffffff", hover="#e8ecf2", border="#d5dbe4",
                  text="#1d2430", muted="#667085", input="#ffffff"),
}


def colors(theme="dark", accent="red"):
    c = dict(SCHEMES.get(theme, SCHEMES["dark"]))
    a = ACCENTS.get(accent, accent if str(accent).startswith("#") else ACCENTS["red"])
    c["accent"] = a
    r, g, b = int(a[1:3], 16), int(a[3:5], 16), int(a[5:7], 16)
    c["on_accent"] = "#14090a" if (r * 299 + g * 587 + b * 114) / 1000 > 140 else "#ffffff"
    c["accent_soft"] = f"rgba({r},{g},{b},0.16)"
    return c


def qss(c, font_pt=10):
    return f"""
* {{ font-size: {font_pt}pt; }}
QWidget {{ background: {c['bg']}; color: {c['text']}; }}
QDialog, QMainWindow {{ background: {c['bg']}; }}
QLabel {{ background: transparent; }}
QFrame#sidebar {{ background: {c['panel']}; border-right: 1px solid {c['border']}; }}
QPushButton {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 6px 14px; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:disabled, QPushButton:default:disabled {{ color: {c['muted']}; background: {c['card']}; }}
QPushButton#primary, QPushButton[primary="true"] {{ background: {c['accent']}; color: {c['on_accent']}; border: none; font-weight: 600; }}
QPushButton#primary:hover, QPushButton[primary="true"]:hover {{ background: {c['accent']}; }}
QPushButton[nav="true"] {{ text-align: left; padding: 10px 14px; border: none; border-radius: 8px; background: transparent; }}
QPushButton[nav="true"]:hover {{ background: {c['hover']}; }}
QPushButton[nav="true"]:checked {{ background: {c['accent_soft']}; color: {c['accent']}; font-weight: 600; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {{
  background: {c['input']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 5px 8px;
  selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']}; selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
QListWidget, QTreeWidget, QTableWidget, QListView, QTreeView {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 8px; outline: 0; alternate-background-color: {c['card']}; }}
QListWidget::item, QTreeWidget::item {{ padding: 4px; border-radius: 4px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {c['hover']}; }}
QListWidget#navlist {{ border: none; background: transparent; }}
QHeaderView::section {{ background: {c['card']}; color: {c['muted']}; border: none; border-bottom: 1px solid {c['border']}; padding: 6px; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{ background: transparent; padding: 8px 16px; color: {c['muted']}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {c['accent']}; border-bottom: 2px solid {c['accent']}; }}
QTabBar::tab:hover {{ color: {c['text']}; }}
QToolBar {{ background: {c['panel']}; border: none; spacing: 4px; padding: 4px; }}
QToolBar QWidget {{ background: transparent; }}
QStatusBar QWidget {{ background: transparent; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px 9px; }}
QToolButton:hover {{ background: {c['hover']}; border-color: {c['border']}; }}
QToolButton:checked {{ background: {c['accent_soft']}; color: {c['accent']}; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: 8px; margin-top: 14px; padding: 12px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px; color: {c['muted']}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {c['border']}; background: {c['input']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}
QProgressBar {{ border: 1px solid {c['border']}; border-radius: 6px; background: {c['input']}; text-align: center; height: 14px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 5px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c['accent_soft']}; }}
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; }}
QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#card:hover {{ border-color: {c['accent']}; }}
QLabel#drop {{ border: 2px dashed {c['border']}; border-radius: 10px; color: {c['muted']}; padding: 14px; }}
QLabel#dropActive {{ border: 2px dashed {c['accent']}; border-radius: 10px; color: {c['accent']}; background: {c['accent_soft']}; padding: 14px; }}
QLabel#muted {{ color: {c['muted']}; }}
QLabel#title {{ font-size: {font_pt + 6}pt; font-weight: 700; }}
"""
