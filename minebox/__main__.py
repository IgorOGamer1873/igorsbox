from .i18n import _tr
import json
import os
import sys


def ask_transfer(app):
    """Old MineBox data found: offer to move or copy it to Igor's Box before anything is created."""
    from PySide6.QtWidgets import QMessageBox
    from . import rebrand
    if not rebrand.pending():
        return
    box = QMessageBox()
    box.setWindowTitle("Igor's Box")
    box.setIcon(QMessageBox.Question)
    box.setText(_tr("MineBox is now Igor's Box.\n\nBring your instances, worlds, servers, skins and accounts over?"))
    box.setInformativeText(_tr('Move: renames your data folders (fast, nothing is left in the old place).\nCopy: keeps the old MineBox data too (needs free disk space).\nStart fresh: leaves the old data alone and starts empty; you can transfer later in Settings.'))
    mv = box.addButton(_tr('Move'), QMessageBox.AcceptRole)
    cp = box.addButton(_tr('Copy'), QMessageBox.AcceptRole)
    box.addButton(_tr('Start fresh'), QMessageBox.RejectRole)
    box.exec()
    mode = "move" if box.clickedButton() is mv else "copy" if box.clickedButton() is cp else None
    if mode:
        try:
            rebrand.migrate(mode)
        except RuntimeError as e:
            QMessageBox.warning(None, "Igor's Box", _tr('{}\n\nYour old MineBox data was not changed.').format(e))


def _qt_translations(app):
    """Standard Qt dialog buttons (Yes/No/Cancel, file dialogs) in the chosen language, when Qt ships the file."""
    from . import i18n
    code = {"pt": "pt_BR"}.get(i18n.detect_language())
    if not code:
        return
    from PySide6.QtCore import QLibraryInfo, QTranslator
    tr = QTranslator(app)
    for name in ("qtbase_", "qt_"):
        if tr.load(name + code, QLibraryInfo.path(QLibraryInfo.TranslationsPath)) or tr.load(name + "pt", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(tr)
            app._qt_tr = tr
            return


def _apply_x11_mode(paths):
    """Settings → "X11 mode": on a Wayland desktop run through XWayland, so apps can be shown inside the window."""
    if os.name != "posix" or os.environ.get("QT_QPA_PLATFORM") or not os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("DISPLAY"):
        return
    try:
        if json.loads((paths.CONFIG / "settings.json").read_text()).get("x11_mode"):
            os.environ["QT_QPA_PLATFORM"] = "xcb"
    except Exception:  # noqa: BLE001
        pass


def main():
    if "--desper" in sys.argv:  # terminal version of the Desper task manager, no Qt needed
        from . import desper_tui
        return desper_tui.main()
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        sys.exit(_tr("Igor's Box needs PySide6 and requests.\nArch Linux: sudo pacman -S pyside6 python-requests"))
    from . import paths, ui
    _apply_x11_mode(paths)

    if paths.IS_WIN:
        try:  # own taskbar icon/grouping
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("IgorsBox.App")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("Igor's Box")
    app.setApplicationDisplayName("Igor's Box")
    app.setDesktopFileName("igorsbox")
    _qt_translations(app)
    ask_transfer(app)
    paths.ensure()
    if sys.stderr is None or sys.stdout is None:  # pythonw has no console: keep errors in a log file you can send me
        log = open(paths.DATA / "igorsbox.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    from . import migrate

    migrate.run()
    ui.init()
    from .core import Settings
    ui.apply_theme(app, Settings())
    win = ui.MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
