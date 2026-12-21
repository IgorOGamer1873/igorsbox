"""3.0.0: the new interface (first steps, side menu, panel, search, simple dialogs) and the playit tab, against an imitation of playit.gg. SHOTS=folder saves pictures."""
import os, sys, tempfile, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QPushButton
app, said, answer = QApplication(sys.argv), [], [QMessageBox.Yes]
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (said.append((n, a[2])), answer[0])[1]))
from playit_fake import KEY, PROGRAM, Site
from igorsbox import accounts, core, icons, paths, playit, servers, sources, theme, ui, ui_home, ui_playit, ui_servers, ui_shell, updates
from igorsbox.instances import Instance
paths.ensure(); ui.init(); site = Site(); playit.API = site.url; opened, fails, SHOTS = [], [], os.environ.get("SHOTS")
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
sources.minecraft_versions = lambda: [{"id": v, "type": t, "time": "", "url": "", "source": "mojang"} for v, t in (("26.5-snapshot-1", "snapshot"), ("26.4", "release"), ("1.21.4", "release"))]
sources.supported_mc = lambda k: {"1.21.4"}; sources.loader_versions = lambda k, mc: [{"id": "0.16.14", "label": "0.16.14", "stable": True}]
ui_playit.QDesktopServices = type("Q", (), {"openUrl": staticmethod(lambda u: opened.append(u.toString()))})
playit.prepare = lambda prog=None: "x"; playit.command = lambda path: [sys.executable, "-u", "-c", PROGRAM]


def pump(cond=lambda: False, limit=15):
    end = time.time() + limit
    while time.time() < end and not cond(): app.processEvents(); time.sleep(0.004)
    return cond()


def shot(x, name):
    if SHOTS: pump(limit=0.3); x.grab().save(f"{SHOTS}/{name}.png")


def step(name, fn):
    try: fn(); print("ok  ", name)
    except Exception: traceback.print_exc(); fails.append(name); print("FAIL", name)


st = core.Settings(); ui.apply_theme(app, st); w = ui.MainWindow(); w.resize(1040, 660); w.show(); pump(limit=0.2); sv = w.sv


def newcomer():
    h = w.home; assert w.pages.currentIndex() == 0 and h.first.isVisible() and not h.cont.isVisible() and h.steps[0][1].isDefault() and not h.steps[2][1].isEnabled(); shot(w, "first")
    assert w.stack.currentIndex() == 0 and not w.dp.tb.isVisibleTo(w.dp) and not w.rp.tb.isVisibleTo(w.rp) and sv.stack.currentIndex() == 0
    ui_shell.AccountDialog.exec = lambda self: (self.show(), shot(self, "account"), self.pick("offline"), True)[3]; QInputDialog.getText = staticmethod(lambda *a, **k: ("Steve", True))
    h.steps[0][1].click(); assert w.accounts.selected().name == "Steve" and w.acc_btn.text().strip() == "Steve" and not h.steps[0][1].isVisible() and h.steps[1][1].isDefault()

    def make(d):
        d.show(); assert pump(lambda: d.easy_mc.count() == 2), d.easy_mc.count(); assert not d.advanced.isVisible() and d.easy_mc.currentText() == "26.4"; shot(d, "new")
        d.easy_kind["fabric"].click(); assert pump(lambda: d.lver.count() and d.easy_mc.count() == 1); d.easy_kind["fabric"].click(); assert d.easy_kind["fabric"].isChecked() and not d.easy_kind["vanilla"].isChecked()
        d.easy_kind["vanilla"].click(); assert pump(lambda: d.easy_mc.count() == 2); d.easy_mc.setCurrentText("1.21.4"); d.easy_version(0); assert d.name.text() == "1.21.4"; d.more.setChecked(True); assert d.advanced.isVisible() and not d.easy_mc.isVisible(); shot(d, "new_more"); d.name.setText("Mundo"); d.accept(); return bool(d.data)
    real = ui.NewInstanceDialog.exec; ui.NewInstanceDialog.exec = make; h.steps[1][1].click(); ui.NewInstanceDialog.exec = real
    i = w.instances[0]; assert (i.name, i.mc, i.loader) == ("Mundo", "1.21.4", "vanilla") and w.current().id == i.id and w.panel.isVisible() and w.panel.title.text() == "Mundo" and not w.panel.links["mods"].isVisible()
    w.show_page(0); assert h.steps[2][1].isEnabled() and h.steps[2][1].isDefault(); got = []; real = w.launch; w.launch = lambda *a, **k: got.append(1); h.steps[2][1].click(); assert got; w.launch = real
    i.last_played = time.time() - 4000; i.save(); w.refresh(); w.show_page(0); assert not h.first.isVisible() and h.cont.isVisible() and h.cont_name.text() == "Mundo"; shot(w, "home")


def no_account():
    """Play without an account asks for one and goes on."""
    a = w.accounts.selected(); w.accounts.remove(a) if hasattr(w.accounts, "remove") else w.accounts.accounts.clear(); w.rebuild_accounts(); assert not w.accounts.selected()
    started = []; real, ui.ProgressDialog = ui.ProgressDialog, lambda *a, **k: (_ for _ in ()).throw(InterruptedError); ask = []
    w.ask_account, old = (lambda launching=False: ask.append(launching) or False), w.ask_account; w.launch(); assert ask == [True]; w.ask_account = old; ui.ProgressDialog = real; assert old() and w.accounts.selected()


def side_menu():
    for page, b in w.nav_pages.items(): b.click(); assert w.pages.currentIndex() == page and [k for k, x in w.nav_pages.items() if x.isChecked()] == [page]
    w.resize(900, 520); pump(limit=0.1); assert w.acc_btn.isVisible() and w.home.width() > 600; w.show_page(0); pump(limit=0.1); shot(w, "small"); w.resize(1040, 660)
    for name in {p.stem for p in icons.FOLDER.glob("*.svg")}: assert not icons.pixmap(name).toImage().isNull()
    import re; used = set(re.findall(r'"([a-z0-9-]+)"', " ".join(p.read_text() for p in (icons.FOLDER.parents[1]).glob("ui*.py")))); print("      icons nobody uses:", sorted({p.stem for p in icons.FOLDER.glob("*.svg")} - used - {"check", "chevron-up"}))
    for scheme in theme.SCHEMES:
        st["theme"] = scheme; ui.apply_theme(app, st); assert icons.colors["text"] == theme.SCHEMES[scheme]["text"]; shot(w, "theme_" + scheme)
    st["theme"] = "dark"; ui.apply_theme(app, st)


def small_screen():
    """The window must fit a 1366x768 laptop."""
    for i in range(w.pages.count()): w.show_page(i)
    pump(limit=0.2); m = w.minimumSizeHint(); print("      smallest window:", m.width(), "x", m.height()); assert m.width() <= 1200 and m.height() <= 700, m


def search():
    es = ui_shell.entries(w); assert all(len(e) in (4, 5) and (icons.FOLDER / f"{e[2]}.svg").exists() and callable(e[3]) for e in es), [e[:3] for e in es if not (icons.FOLDER / f"{e[2]}.svg").exists()]
    first = lambda t: (ui_shell.match(es, t) or [("",)])[0][0]; pt = os.environ.get("IGORSBOX_LANG") == "pt"
    assert "Mundo" in first("mundo" if not pt else "jogar mundo"); assert ui_shell.match(es, "bigorna" if pt else "anvil"), "calculator"; assert ui_shell.match(es, "configuracoes" if pt else "settings"); assert not ui_shell.match(es, "zzqq")
    ran = []
    def go(d): d.show(); d.edit.setText("backup"); shot(d, "search"); QTest.keyClick(d.edit, Qt.Key_Down); QTest.keyClick(d.edit, Qt.Key_Up); QTest.keyClick(d.edit, Qt.Key_Return); ran.append(d.go); return True
    real, ui_shell.SearchDialog.exec = ui_shell.SearchDialog.exec, go; pages = []; old, w.open_settings = w.open_settings, lambda p=0: pages.append(p)
    w.activateWindow(); assert pump(lambda: w.isActiveWindow(), 3), app.activeWindow(); QTest.keyClick(w, Qt.Key_K, Qt.ControlModifier); assert pump(lambda: pages == [4]), (ran, pages); w.open_settings, ui_shell.SearchDialog.exec = old, real
    from igorsbox.ui_settings import SettingsDialog
    d = SettingsDialog(w, st); assert [d.nav.item(i).text() for i in range(d.nav.count())] == [n for n, _w in w.settings_pages()]; assert d.lang.currentData() == os.environ.get("IGORSBOX_LANG", "en")
    for e in es:  # pages and tabs open without a crash
        if e[1] in (ui._tr("Calculators"), ui._tr("Page")): e[3]()


def new_server():
    d = ui_servers.NewServerDialog(w, [25565]); d.show(); assert not d.port.isVisible() and not d.loader.isVisible() and d.about.text() and not d.net.isChecked(); shot(d, "newserver"); d.more.setChecked(True); assert d.port.isVisible() and not d.loader.isVisible(); d.kind.setCurrentIndex(d.kind.findData("fabric")); assert d.loader.isVisible(); d.more.setChecked(False); assert not d.loader.isVisible(); d.close()


def tunnel():
    a, b = servers.create("Amigos", "paper", "1.21.8"), servers.create("Criativo", "vanilla", "1.21.8", port=25566); sv.refresh(select=a.id); w.show_page(3); t, hub = sv.playit, sv.hub; state = {}
    sv.state_of, old = (lambda s: state.get(s.id, "stopped")), sv.state_of; app.clipboard = QGuiApplication.clipboard()
    assert sv.b_start.text() == ui._tr("Start") and "25565" in sv.h_addr.text(); sv.b_addr.click(); assert sv.tabs.currentWidget() is t and t.stack.currentIndex() == 0 and not opened, "nothing opens before the person asks"; shot(w, "pl_off")
    t.connect_now(); assert opened[-1] == t.claim.url and t.stack.currentIndex() == 1; shot(w, "pl_wait"); t.cancel(); assert t.stack.currentIndex() == 0 and not playit.secret()
    t.connect_now(); site.claim = "UserRejected"; assert pump(lambda: t.claim is None); assert said[-1] == ("warning", ui.T("The request was refused on the playit.gg page.")) and not hub.connected()
    site.claim = "UserAccepted"; site.slow = 1; t.connect_now(); assert pump(lambda: hub.address(a.id)), hub.problem; assert playit.secret() == KEY and playit.shared(a.id) and not playit.shared(b.id) and not hub.proc, "the server is off, so is the program"
    addr = hub.address(a.id); assert addr in sv.h_addr.text() and t.addr.text() == addr and t.warn.isVisible(); sv.b_addr.click(); assert app.clipboard.text() == addr; shot(w, "pl_ready")
    # the server goes on and off
    state[a.id] = "running"; hub.server_started(a); assert pump(lambda: hub.state()[0] == "on" and hub.link.stats.get("active_tcp") == 2); sv.on_state(); assert t.traffic.isVisible() and not t.warn.isVisible(), t.warn.text(); t.toggle_log(); shot(w, "pl_on"); t.toggle_log()
    p = hub.proc; state[b.id] = "running"; hub.server_started(b); assert hub.proc is p and list(hub.users) == [a.id], "b is not shared"; sv.refresh(select=b.id); assert not t.share.isChecked(); t.share.setChecked(True); assert pump(lambda: hub.address(b.id)); assert hub.proc is p and set(hub.users) == {a.id, b.id} and len(site.tunnels) == 2, "one program for all"
    b.props = lambda: {"online-mode": "false", "white-list": "false"}; assert any(ui.T("<b>Anyone with the address can join using any name,</b> because online mode and the whitelist are off. Turn on one of them in Settings.") in x for x in t.warnings(b, True)); del b.props
    b.port = 25570; hub.fix(b); assert pump(lambda: any(playit.field(x, "local_port") == "25570" for x in hub.data["tunnels"]))
    hub.server_stopped(a.id); assert hub.proc is p; t.share.setChecked(False); assert pump(lambda: hub.proc is None), "the last one closes the program"; assert not hub.users
    # it falls: it comes back by itself
    t.share.setChecked(True); assert pump(lambda: hub.state()[0] == "on"); real = hub.retry.start; hub.retry.start = lambda ms: real(50); pid = hub.proc.processId(); hub.proc.kill(); assert pump(lambda: hub.proc and hub.proc.processId() not in (0, pid) and hub.state()[0] == "on"), hub.state()
    # extra address, delete, notices
    ui_playit.NewAddressDialog.exec = lambda self: (self.show(), shot(self, "pl_new"), True)[2]; site.slow = 0; t.new_address(); assert pump(lambda: len(hub.data["tunnels"]) == 3); x = next(x for x in hub.data["tunnels"] if x["port_type"] == "udp"); assert playit.field(x, "local_port") == "24454"
    hub.data["notices"] = [{"message": "<script>oi", "resolve_link": "https://playit.gg/account"}, {"message": "ruim", "resolve_link": "https://playit.gg.mau.com/x"}]; hub.link.notices = []; m = "".join(t.warnings(b, True)); assert "<script" not in m and "playit.gg/account" in m and "mau.com" not in m
    n = len(site.tunnels); it = next(t.tree.topLevelItem(i) for i in range(t.tree.topLevelItemCount()) if t.tree.topLevelItem(i).data(0, Qt.UserRole) == x["id"]); t.tree.setCurrentItem(it); answer[0] = QMessageBox.No; t.delete_address(); assert len(site.tunnels) == n; answer[0] = QMessageBox.Yes; t.delete_address(); assert pump(lambda: len(site.tunnels) == n - 1)
    # problems are told, not hidden
    site.fail["/v1/agents/rundata"] = (401, {"status": "error", "data": {"type": "auth", "message": "InvalidAgentKey"}}); hub.load(); assert pump(lambda: hub.problem); assert t.warn.isVisible(); shot(w, "pl_bad"); site.fail.clear(); hub.load(); assert pump(lambda: not hub.problem)
    # deleting a server deletes its address; closing the app closes the program
    sv.refresh(select=a.id); state.clear(); tid = playit.links()[a.id]["tunnel"]; hub.users.pop(a.id, None); sv.delete_server(); assert pump(lambda: tid not in site.tunnels) and a.id not in playit.links(); p = hub.proc; assert p; sv.state_of = old; assert sv.confirm_close() and hub.proc is None
    t.disconnect_now(); assert not playit.secret() and t.stack.currentIndex() == 0 and not playit.links()


def every_window():
    """Each page and window in the new look: heading, icons, no text cut, empty lists that explain themselves."""
    from audit import audit
    from igorsbox import ui_cleanup, ui_extras, ui_fusion, ui_games, ui_look, ui_settings, ui_transfer, ui_versions
    i = Instance.create("Mods", "1.21.4", "fabric", "0.16.14"); w.refresh(); w.select(i.id); w.manage_instance(); iw = w.instance_windows[-1]; bad = []

    def look(x, name):
        pump(limit=0.15); bad.extend(f"{name}: {b}" for b in audit(x) if not b.endswith((": +", ": −")))
    assert iw.nav.count() == iw.tabs.count() == 9 and not iw.tabs.tabBar().isVisible()
    for k in range(9): iw.nav.setCurrentRow(k); assert iw.tabs.currentIndex() == k; look(iw, f"instance {k}")
    iw.go("worlds"); assert iw.nav.currentRow() == iw.tabs.currentIndex() == 1
    m = iw.mods; assert m.tree.topLevelItemCount() == 0 and any(x.box.isVisibleTo(m.tree) for x in m.tree.findChildren(ui_look.EmptyHint)) and not m.btn_toggle.isEnabled() and m.btn_update.isHidden()
    (i.game_dir / "mods").mkdir(parents=True, exist_ok=True); (i.game_dir / "mods" / "a.jar").write_bytes(b"x"); m.reload(); assert pump(lambda: m.tree.topLevelItemCount() == 1); assert not any(x.box.isVisibleTo(m.tree) for x in m.tree.findChildren(ui_look.EmptyHint))
    m.tree.topLevelItem(0).setSelected(True); assert m.btn_toggle.isEnabled() and m.btn_remove.isEnabled()
    if not sv.servers: servers.create("Look", "paper", "1.21.8", port=25590); sv.refresh()
    for p in range(w.pages.count()): w.show_page(p); look(w, f"page {p}")
    w.show_page(3)
    for k in range(sv.nav.count()): sv.nav.setCurrentRow(k); assert sv.tabs.currentIndex() == k; look(w, f"server {k}")
    srv = sv.current(); sv.f_mode.setCurrentIndex(sv.f_mode.findData("creative")); sv.f_diff.setCurrentIndex(sv.f_diff.findData("hard")); sv.save_settings(); assert (srv.props()["gamemode"], srv.props()["difficulty"]) == ("creative", "hard"), "Minecraft's words, not the translated ones"
    for make in (lambda: ui_settings.SettingsDialog(w, w.settings), lambda: ui.SkinsDialog(w, w.accounts, w.settings), lambda: ui_transfer.TransferDialog(w), lambda: ui_versions.VersionsDialog(w), lambda: ui_cleanup.CleanupDialog(w), lambda: ui_extras.GalleryDialog(w),
                 lambda: ui_games.GameDialog(w), lambda: ui_fusion.FusionInstanceDialog(w), lambda: ui.EditInstanceDialog(w, i)):
        d = make(); d.show(); look(d, type(d).__name__); n = type(d).__name__; assert n in ui_look.HEADS and d._dressed, n; d.close()
    for n in ui_look.HEADS.values(): icons.pixmap(n[0], "text", 16)
    for n in ui_look.ICON_OF: assert icons.pixmap(n, "text", 16).width(), n
    assert not bad, bad; iw.close()


def old_data():
    """Servers made by 2.8.0: the file keeps its content under the new name, also inside the version backups; only our own sentence changes in the motd."""
    import json
    OLD = ("Mine" + "Box", "mine" + "box-server.json")
    from igorsbox import migrate
    a, b = servers.create("Velho", "paper", "1.21.8", port=25600), servers.create("Meu", "vanilla", "1.21.8", port=25601)
    for s, motd in ((a, f"motd=Velho - made with {OLD[0]}\r\n"), (b, f"motd=Feito com {OLD[0]} por mim\n")):
        (s.dir / "igorsbox-server.json").rename(s.dir / OLD[1]); (s.dir / "server.properties").write_bytes(b"#x\n" + motd.encode() + b"pvp=true\n")
    snap = a.dir / "version-backups" / "1"; snap.mkdir(parents=True); (snap / OLD[1]).write_text("{}"); assert a.id not in [s.id for s in servers.list_servers()]
    migrate.META.write_text(json.dumps({"data_version": 4})); migrate.run(); now = {s.id: s for s in servers.list_servers()}
    assert now[a.id].port == 25600 and now[b.id].name == "Meu" and (snap / "igorsbox-server.json").exists() and not list(a.dir.rglob(OLD[1]))
    assert (a.dir / "server.properties").read_bytes() == b"#x\nmotd=Velho - made with Igor's Box\r\npvp=true\n" and OLD[0].encode() in (b.dir / "server.properties").read_bytes(), "what the person wrote stays"
    assert json.loads(migrate.META.read_text())["data_version"] == 5; migrate.run(); root = Path(__file__).resolve().parents[1] / "igorsbox"
    assert [p.name for p in root.rglob("*") if p.suffix in (".py", ".json") and OLD[0].lower() in p.read_text(encoding="utf-8").lower()] == ["migrate.py"], "the old name is only in the migration"


for name, fn in (("first steps", newcomer), ("play without an account", no_account), ("side menu, icons and themes", side_menu), ("small screen", small_screen), ("search", search), ("new server", new_server), ("playit", tunnel), ("every window", every_window), ("data from before 3.0.0", old_data)): step(name, fn)
print("FAILED:", fails, flush=True); os._exit(bool(fails))
