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
    c["accent_hover"] = "#%02x%02x%02x" % tuple(min(255, int(x + (255 - x) * 0.14)) for x in (r, g, b))
    c["good"], c["warn"] = ("#3ecf8e", "#e8b04b") if theme != "light" else ("#12805c", "#9a6700")
    c["good_soft"], c["warn_soft"] = "rgba(62,207,142,0.14)", "rgba(232,176,75,0.13)"
    return c


def qss(c, font_pt=10):
    from . import icons
    down, up, tick = icons.file("chevron-down", c["muted"]), icons.file("chevron-up", c["muted"]), icons.file("check", c["on_accent"])
    return f"""
* {{ font-size: {font_pt}pt; }}
QWidget {{ background: {c['bg']}; color: {c['text']}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QLabel a {{ color: {c['accent']}; }}
QLabel#hero {{ font-size: {font_pt + 12}pt; font-weight: 700; }}
QLabel#title {{ font-size: {font_pt + 6}pt; font-weight: 700; }}
QLabel#section {{ font-size: {font_pt + 2}pt; font-weight: 600; }}
QLabel#muted {{ color: {c['muted']}; }}
QLabel#group {{ color: {c['muted']}; font-size: {font_pt - 2}pt; font-weight: 700; padding: 0 12px; }}
QLabel#address {{ font-size: {font_pt + 5}pt; font-weight: 700; color: {c['text']}; }}
QLabel#code {{ font-size: {font_pt + 12}pt; font-weight: 700; color: {c['accent']}; letter-spacing: 4px; }}
QLabel#warn {{ background: {c['warn_soft']}; border: 1px solid {c['warn']}; border-radius: 8px; padding: 8px 12px; }}
QLabel#pill {{ border-radius: 10px; padding: 3px 10px; background: {c['card']}; color: {c['muted']}; font-weight: 600; }}
QLabel#pill[state="on"] {{ background: {c['good_soft']}; color: {c['good']}; }}
QLabel#pill[state="wait"] {{ background: {c['warn_soft']}; color: {c['warn']}; }}
QLabel#pill[state="bad"] {{ background: {c['accent_soft']}; color: {c['accent']}; }}

QFrame#sidebar, QFrame#sidebar QScrollArea, QFrame#sidebar QScrollArea > QWidget > QWidget {{ background: {c['panel']}; }}
QFrame#sidebar {{ border: none; border-right: 1px solid {c['border']}; }}
QFrame#side {{ background: {c['panel']}; border: none; border-left: 1px solid {c['border']}; }}
QFrame#side QWidget, QFrame#sidebar QWidget {{ background: transparent; }}
QFrame#side QPushButton:default {{ background: {c['accent']}; }}
QFrame#side QPushButton:default:hover {{ background: {c['accent_hover']}; }}
QFrame#side QPushButton#navitem:hover {{ background: {c['hover']}; }}
QFrame#head {{ background: {c['bg']}; border: none; }}
QFrame#subside {{ background: {c['bg']}; border: none; border-right: 1px solid {c['border']}; }}
QFrame#subside QWidget {{ background: transparent; }}
QFrame#line {{ background: {c['border']}; border: none; max-height: 1px; }}
QPushButton#brandbtn {{ background: transparent; border: none; text-align: left; font-size: {font_pt + 5}pt; font-weight: 700; padding: 4px; }}
QPushButton#navitem {{ text-align: left; background: transparent; border: none; border-radius: 8px; padding: 7px 12px; font-weight: 500; }}
QPushButton#navitem:hover, QPushButton#brandbtn:hover {{ background: {c['hover']}; border-radius: 8px; }}
QPushButton#navitem:checked {{ background: {c['accent_soft']}; font-weight: 700; }}
QFrame#sidebar QPushButton#searchbtn {{ text-align: left; background: {c['input']}; color: {c['muted']}; border: 1px solid {c['border']}; }}
QFrame#sidebar QPushButton#searchbtn:hover {{ border-color: {c['accent']}; color: {c['text']}; }}
QFrame#sidebar QToolButton {{ text-align: left; padding: 7px 10px; }}

QPushButton {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:pressed {{ background: {c['border']}; }}
QPushButton:focus {{ border-color: {c['accent']}; }}
QPushButton:default {{ background: {c['accent']}; color: {c['on_accent']}; border: 1px solid {c['accent']}; font-weight: 600; }}
QPushButton:default:hover {{ background: {c['accent_hover']}; }}
QPushButton:disabled, QPushButton:default:disabled {{ color: {c['muted']}; background: {c['panel']}; border-color: {c['border']}; }}
QPushButton:flat {{ background: transparent; border: none; color: {c['muted']}; }}
QPushButton:flat:hover {{ color: {c['accent']}; }}
QPushButton:checked {{ background: {c['accent_soft']}; border-color: {c['accent']}; }}
QPushButton:flat:checked {{ background: transparent; color: {c['text']}; }}
QPushButton#big {{ font-size: {font_pt + 2}pt; padding: 11px 18px; }}
QPushButton#tile {{ text-align: left; background: {c['card']}; border: 1px solid {c['border']}; border-radius: 12px; padding: 0; }}
QPushButton#tile:hover, QPushButton#tile:focus {{ border-color: {c['accent']}; background: {c['hover']}; }}
QPushButton#tile:checked {{ border: 2px solid {c['accent']}; background: {c['accent_soft']}; }}
QPushButton#tile QLabel {{ background: transparent; }}
QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#card QWidget {{ background: transparent; }}
QFrame#card QPushButton {{ background: {c['panel']}; }}
QFrame#card QPushButton:hover {{ background: {c['hover']}; }}
QFrame#card QPushButton:default {{ background: {c['accent']}; }}
QFrame#card QPushButton:default:hover {{ background: {c['accent_hover']}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit {{
  background: {c['input']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 6px 9px;
  selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QTextBrowser {{ background: {c['panel']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTimeEdit:focus {{ border-color: {c['accent']}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {c['muted']}; background: {c['panel']}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']}; padding: 4px; outline: 0; selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button, QTimeEdit::up-button {{ subcontrol-position: top right; border: none; width: 20px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button, QTimeEdit::down-button {{ subcontrol-position: bottom right; border: none; width: 20px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow, QTimeEdit::up-arrow {{ image: url("{up}"); width: 11px; height: 11px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow, QTimeEdit::down-arrow {{ image: url("{down}"); width: 11px; height: 11px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {c['hover']}; border-radius: 4px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QListView::indicator, QTreeView::indicator, QTableView::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {c['muted']}; background: {c['input']}; }}
QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
QCheckBox::indicator:checked, QListView::indicator:checked, QTreeView::indicator:checked, QTableView::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url("{tick}"); }}

QListWidget, QTreeWidget, QTableWidget, QListView, QTreeView, QTableView {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; outline: 0; alternate-background-color: {c['card']}; }}
QListWidget::item, QTreeWidget::item {{ padding: 5px; border-radius: 6px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {c['hover']}; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableView::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QListWidget#navlist {{ border: none; background: transparent; }}
QListWidget#navlist::item {{ padding: 7px 10px; border-radius: 8px; }}
QListWidget#navlist::item:selected {{ font-weight: 600; }}
QListWidget#instances {{ border: none; border-radius: 0; background: {c['bg']}; }}
QListWidget#instances::item {{ border-radius: 10px; padding: 8px; }}
QListWidget#instances::item:selected {{ border: 1px solid {c['accent']}; }}
QHeaderView::section {{ background: {c['card']}; color: {c['muted']}; border: none; border-bottom: 1px solid {c['border']}; padding: 7px; }}
QTabWidget::pane {{ border: none; border-top: 1px solid {c['border']}; top: -1px; }}
QTabBar::tab {{ background: transparent; padding: 9px 14px; color: {c['muted']}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {c['text']}; font-weight: 600; border-bottom: 2px solid {c['accent']}; }}
QTabBar::tab:hover {{ color: {c['text']}; }}
QToolBar {{ background: {c['panel']}; border: none; border-bottom: 1px solid {c['border']}; spacing: 2px; padding: 5px 8px; }}
QToolBar QWidget, QStatusBar QWidget {{ background: transparent; }}
QToolBar::separator {{ background: {c['border']}; width: 1px; margin: 8px 6px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 5px 9px; }}
QToolButton:hover {{ background: {c['hover']}; }}
QToolButton:checked {{ background: {c['accent_soft']}; }}
QToolButton:disabled {{ color: {c['muted']}; }}
QToolButton::menu-indicator, QPushButton::menu-indicator {{ image: none; width: 0; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: 10px; margin-top: 14px; padding: 12px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px; color: {c['muted']}; }}
QProgressBar {{ border: 1px solid {c['border']}; border-radius: 7px; background: {c['input']}; text-align: center; min-height: 18px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 6px; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 28px; }}
QScrollBar::handle:hover {{ background: {c['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {c['border']}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QStatusBar {{ background: {c['panel']}; color: {c['muted']}; border-top: 1px solid {c['border']}; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 10px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent_soft']}; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 8px; }}
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 5px; }}
QLabel#drop {{ border: 2px dashed {c['border']}; border-radius: 10px; color: {c['muted']}; padding: 14px; }}
QLabel#dropActive {{ border: 2px dashed {c['accent']}; border-radius: 10px; color: {c['accent']}; background: {c['accent_soft']}; padding: 14px; }}
"""
