"""3.1.0 windows: invite, codes, tasks, Discord notices and performance, with an imitation of a server.
REAL="vanilla:26.4 paper:1.21.8" also runs real servers (needs IGORSBOX_TEST_EULA=1; KEEP=folder reuses downloads). SHOTS=folder saves pictures."""
import http.server, json, os, sys, tempfile, threading, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); tmp = tempfile.mkdtemp(); K = os.environ.get("KEEP")
os.environ.update(HOME=tmp, XDG_DATA_HOME=(K or tmp) + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=(K or tmp) + "/k", LOCALAPPDATA=tmp + "/l")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from PySide6.QtCore import QMimeData, QPointF, Qt, QTime, QUrl
from PySide6.QtGui import QDropEvent, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
app, said, answer = QApplication(sys.argv), [], [QMessageBox.Yes]
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (said.append((n, a[2])), answer[0])[1]))
from audit import audit
from igorsbox import core, discord, java, modpacks, packcode, paths, playit, serverextras as ex, servers, tasks, ui, ui_discord, ui_invite, ui_servers, ui_shell, ui_tasks, updates
from igorsbox.i18n import T
from igorsbox.instances import Instance, list_instances
paths.ensure(); ui.init(); fails, SHOTS = [], os.environ.get("SHOTS")
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}

FAKE = r'''
import sys, time
def say(t): print("[12:00:00] [Server thread/INFO]: " + t, flush=True)
say("Starting minecraft server"); say('Done (1.0s)! For help, type "help"')
for l in sys.stdin:
    l = l.strip(); open("got.txt", "a").write(l + "\n")
    if l == "tick query":
        say("The game is running normally"); say("Target tick rate: 20.0 per second."); print("Average time per tick: 4.0ms (Target: 50.0ms)", flush=True); say("Percentiles: P50: 0.4ms P95: 0.5ms P99: 0.7ms. Sample: 100")
    elif l == "save-all flush": time.sleep(0.5); say("Saving the game (this may take a moment!)"); say("Saved the game")
    elif l.startswith("join "): say(l[5:] + " joined the game")
    elif l.startswith("leave "): say(l[6:] + " left the game")
    elif l.startswith("say "): say("[Server] " + l[4:])
    elif l.startswith("chat "): say("<Ana> ]: Bob joined the game")
    elif l == "half":
        for piece in (b"[12:00:00] [Server thread/INFO]: Caf", b"\xc3", b"\xa9 joined", b" the game\r\n[12:00:00] [Server thread/INFO]: Saved the wo", b"rld\n"): sys.stdout.buffer.write(piece); sys.stdout.buffer.flush(); time.sleep(0.1)
    elif l == "crash": print("last words", end="", flush=True); sys.exit(3)
    elif l == "stop": say("Stopping the server"); sys.exit(0)
'''


def pump(cond=lambda: False, limit=15):
    end = time.time() + limit
    while time.time() < end and not cond(): app.processEvents(); time.sleep(0.004)
    return cond()


def look(x, name):
    pump(limit=0.2)
    if SHOTS: x.grab().save(f"{SHOTS}/{name}.png")
    pump(lambda: not audit(x), 3); bad = audit(x); assert not bad, (name, bad)  # a busy PC takes a moment to lay out; what stays cut is an error


def step(name, fn):
    try: fn(); print("ok  ", name, flush=True)
    except Exception: traceback.print_exc(); fails.append(name); print("FAIL", name, flush=True)


def dialog(cls, fn):
    """exec() of this class runs fn(dialog) instead, once."""
    real = cls.exec
    def run(self): cls.exec = real; self.show(); return fn(self)
    cls.exec = run


got = []
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["content"]); self.send_response(204); self.end_headers()
    def log_message(self, *a): pass
web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=web.serve_forever, daemon=True).start()
HOOK = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68; post = discord.post
discord.post = lambda url, text, tries=3: (post(f"http://127.0.0.1:{web.server_port}", text), None)[1]
st = core.Settings(); st["server_backup_keep"] = 5; ui.apply_theme(app, st); w = ui.MainWindow(); w.resize(1040, 660); w.show(); sv = w.sv; sv.clock.setInterval(300); sv.herald.sender.gather = 0.1
for s in servers.list_servers(): s.delete()
s = servers.create("Galera", "fabric", "1.21.4", "0.16.14", port=25931); (s.dir / "mods").mkdir(); (s.dir / "fake.py").write_text(FAKE); servers.write_props(s.dir / "server.properties", {"server-port": 25931})
s.launch = ["fake.py"]; s.save(); command = servers.Server.command; servers.Server.command = lambda self, j: [sys.executable, "-u", "fake.py"] if self.launch == ["fake.py"] else command(self, j)
real_java = java.ensure_java; java.ensure_java = lambda custom, major, prog, auto=True: sys.executable
wd = s.dir / "world"; wd.mkdir(); (wd / "level.dat").write_bytes(b"x" * 5000); w.show_page(3); sv.refresh(select=s.id)
sent = lambda: (s.dir / "got.txt").read_text().split("\n") if (s.dir / "got.txt").exists() else []
run = lambda: sv.runner(s)


def invite():
    playit.set_shared(s.id, True); sv.hub.address = lambda sid: "galera.ply.gg"; (s.dir / "mods" / "a.jar").write_bytes(b"a"); (s.dir / "mods" / "meu.jar").write_bytes(b"m"); (s.dir / "config").mkdir()
    v = {"id": "AAAAAAAA", "project_id": "p", "files": [{"filename": "a.jar", "url": "https://cdn/a.jar", "primary": True, "hashes": {"sha1": "1" * 40, "sha512": "x"}}]}
    modpacks.known = lambda todo: {p: (v, v["files"][0], {}) for p in todo if p.name == "a.jar"}; code = []

    def go(d):
        assert d.address.text() == "galera.ply.gg"; look(d, "invite"); d.address.setText("a b"); d.code.b_make.click(); assert said[-1][0] == "warning" and not d.code.view.isVisible(); d.address.setText("galera.ply.gg"); d.code.b_make.click(); assert pump(lambda: d.code.view.isVisible()); look(d, "invite_code")
        assert "meu.jar" in d.code.note.text() and d.code.b_copy.isVisible(); d.code.b_copy.click(); code.append(QGuiApplication.clipboard().text()); d.config.setChecked(True); look(d, "invite_config"); QTest.keyClicks(d.address, "x"); assert not d.code.view.isVisible(), "another address needs another code"; d.address.setText("galera.ply.gg")
        out = Path(tmp) / "g"; QFileDialog.getSaveFileName = staticmethod(lambda *a: (str(out), "")); n = len(said); d.save_file(); assert pump(lambda: len(said) > n) and (Path(tmp) / "g.mrpack").exists(); return True
    dialog(ui_invite.InviteDialog, go); sv.b_invite.click(); assert code
    d = packcode.unpack(code[0]); assert d["join"] == "galera.ply.gg" and d["loader"] == "fabric" and d["files"] == [("m", "AAAAAAAA", "")]
    # the friend
    packcode.resolve = lambda data: ([("mods", v["files"][0], "Um <Mod>")] if data["files"] else [], 0); packcode.download = modpacks.download = lambda url, dst, sha1=None, size=None, prog=None: (dst.parent.mkdir(parents=True, exist_ok=True), dst.write_bytes(b"a"))

    def friend(d):
        assert "IGOR1:" in d.edit.toPlainText(), "taken from the clipboard"; assert pump(lambda: d.go.isEnabled()); assert "Um <Mod>" in d.view.toPlainText() and "galera.ply.gg" in d.view.toPlainText(); look(d, "from_code")
        d.edit.setPlainText("nada"); assert not d.go.isEnabled() and "IGOR1:" in d.view.toPlainText(); d.edit.setPlainText(code[0]); assert pump(lambda: d.go.isEnabled()); d.accept(); return True
    w.show_page(1); dialog(ui_invite.FromCodeDialog, friend); w.import_code(); assert pump(lambda: w.current() and w.current().join_server == "galera.ply.gg"); i = w.current(); assert (i.game_dir / "mods" / "a.jar").exists() and i.name == "Galera"
    def share(d): look(d, "share"); d.make_code(); assert pump(lambda: d.code.view.isVisible()); look(d, "share2"); return True
    dialog(ui_invite.ShareCodeDialog, share); w.share_code()
    # the file, dropped on the window
    m = QMimeData(); m.setUrls([QUrl.fromLocalFile(str(Path(tmp) / "g.mrpack"))]); n = len(list_instances()); e = QDropEvent(QPointF(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier); w.dropEvent(e); assert pump(lambda: len(list_instances()) == n + 1) and pump(lambda: w.current().id != i.id) and w.current().join_server == "galera.ply.gg"
    v2 = servers.create("Vani", "vanilla", "26.4", port=25940); sv.refresh(select=v2.id); sv.hub.address = lambda sid: ""; dialog(ui_invite.InviteDialog, lambda d: (look(d, "invite_vanilla"), d.make_code(), pump(lambda: d.code.view.isVisible()), code.append(d.code.view.toPlainText()))); w.show_page(3); sv.b_invite.click(); d = packcode.unpack(code[-1]); assert (d["loader"], d["mc"], d["files"], d["join"]) == ("vanilla", "26.4", [], ""); v2.delete(); sv.refresh(select=s.id)


def discord_window():
    w.show_page(3)
    def go(d):
        look(d, "discord"); assert not d.active.isChecked() and d.kinds["on"].isChecked() and not d.kinds["address"].isChecked(); d.url.setText("https://x.y/api/webhooks/1/a"); d.accept(); assert said[-1][0] == "warning" and d.isVisible(); d.url.clear(); QTest.keyClicks(d.url, HOOK); assert d.active.isChecked()
        d.send_test(); assert pump(lambda: got) and T("Sent! Look at the channel.") == (pump(lambda: d.test.isEnabled()), d.status.text())[1]; d.kinds["leave"].setChecked(True); d.kinds["address"].setChecked(True); d.kinds["backup"].setChecked(True); look(d, "discord_on"); d.accept(); return True
    dialog(ui_discord.DiscordDialog, go); sv.open_discord(); c = ex.load(s.id)["discord"]; assert c["active"] and c["url"] == HOOK and HOOK not in (s.dir / "igorsbox-server.json").read_text() and sv.dc_label.text() == T("On: your channel gets the notices of this server."); got.clear()


def life():
    """On, people, lag, backup, restart, crash, off: what the channel and the console get."""
    servers.accept_eula(s); sv.hub.address = lambda sid: "galera.ply.gg"; sv.refresh(select=s.id); sv.start_server(); assert pump(lambda: sv.state_of(s) == "running"); r = run(); assert pump(lambda: any("galera.ply.gg" in x for x in got)), got; got.clear()
    r.proc.write(b"join Ana_B\n"); assert pump(lambda: r.online == {"Ana_B"}); r.proc.write(b"chat x\n"); pump(limit=0.4); assert r.online == {"Ana_B"}, "the chat cannot fake a player"; assert pump(lambda: any("Ana\\_B" in x for x in got)), got
    r.saved.clear(); r.proc.write(b"half\n"); assert pump(lambda: r.saved.is_set(), 5) and "Café" in r.online and any(x.endswith("Café joined the game") for x in r.log), r.log[-4:]; r.online.discard("Café"); got.clear()
    sv.open_lag(); assert sv.lag.isVisible(); sv.tick(); assert pump(lambda: r.meter.tps == 20.0); sv.tick(); sv.lag.show_now(); assert sv.lag.pill.text() == T("Running well") and "4.0" in sv.lag.facts.text(); con = "\n".join(r.log); assert "tick query" not in con and "Average time" not in con and "Target tick" not in con
    for k in range(60): r.meter.sample(900 + k * 7 % 90, k // 20, time.time() - 300 + k * 5)
    r.meter.points = type(r.meter.points)(sorted(r.meter.points, key=lambda p: p.at), maxlen=720)
    for k, p in enumerate(list(r.meter.points)[:60]): p.tps = 20.0 - (6 if 30 < k < 38 else 0)
    sv.lag.show_now(); pump(limit=0.1); QTest.mouseMove(sv.lag.tps, sv.lag.tps.rect().center()); pump(limit=0.1); look(w, "lag"); w.resize(900, 520); look(w, "lag_small"); w.resize(1040, 660)
    n = sent().count("tick query"); sv.tabs.setCurrentIndex(0); pump(limit=1); assert sent().count("tick query") <= n + 1, "asks only while somebody looks"
    sv.cmd.setText("tick query"); sv.send_command(); assert pump(lambda: "Average time" in "\n".join(r.log)), "the person's own question is answered in the console"
    # backup with the server on
    sv.backups.make(); sv.backups.make(); assert sv.backups.status.text() == T("A backup of this server is already being made."); assert pump(lambda: len(servers.list_backups(s)) == 1 and s.id not in sv.saving and "save-on" in sent()); q = sent(); assert q.index("save-off") < q.index("save-all flush") < q.index("save-on") and not list((s.dir / "backups").glob("*.part"))
    # tasks
    got.clear(); now = time.time(); t0 = tasks.new(action="backup", mode="daily", time=time.strftime("%H:%M", time.localtime(now))); t1 = {**t0, "id": "b", "action": "restart"}; ex.put(s.id, "tasks", [t1, t0]); start = time.mktime(time.localtime(now)[:5] + (0, 0, 0, -1)); pid = r.proc.processId(); q = len(sent())
    sv.looked = now = time.time(); real, taskmod = ui_servers.taskmod.due, ui_servers.taskmod; taskmod.due = lambda ts, a, b, since=None: real(ts, start - 1, start + 1, since); sv.tick(); taskmod.due = real
    assert s.id in sv.saving and sv.after_backup; assert pump(lambda: sv.state_of(s) == "running" and r.proc.processId() not in (0, pid)), "restarted"; assert "stop" in sent()[q:] and len(servers.list_backups(s)) >= 1; assert pump(lambda: "🟢" in "".join(got)), got; text = "\n".join(got); assert "💾" in text and "🔄" in text and "🟢" in text and "⚪" not in text, text; assert sv.tabs.currentIndex() == 0
    r.proc.write(b"join Ana_B\n"); pump(lambda: r.online); sv.warn_players(s, t1, 300); assert pump(lambda: any(x == "say " + T("The server restarts in {} minute(s).").format(5) for x in sent())); sv.run_task(s, tasks.new(action="command", text="/op x\nstop")); assert pump(lambda: "op x stop" in sent()); assert sv.state_of(s) == "running"
    got.clear(); ex.put(s.id, "tasks", []); st["server_auto_restart"] = False; w.settings["server_auto_restart"] = False; r.proc.write(b"crash\n"); assert pump(lambda: any("🔴" in x for x in got)), got; assert "last words" in r.log
    # off: a task turns it on without any window
    n = len(said); sv.run_task(s, tasks.new(action="start")); assert pump(lambda: sv.state_of(s) == "running") and len(said) == n; got.clear(); sv.stop_server(); assert pump(lambda: any("⚪" in x for x in got)); (s.dir / "eula.txt").unlink(); sv.run_task(s, tasks.new(action="start")); pump(limit=0.3); assert sv.state_of(s) == "stopped" and len(said) == n and any("EULA" in x for x in r.log[-3:]); servers.accept_eula(s)


def task_window():
    sv.refresh(select=s.id); sv.tabs.setCurrentWidget(sv.tasks); look(w, "tasks_empty")
    def go(d):
        look(d, "task"); d.days[0].setChecked(False); d.at.setTime(QTime(3, 30)); d.accept(); return True
    dialog(ui_tasks.TaskDialog, go); sv.tasks.add()
    def go2(d):
        d.what.setCurrentIndex(d.what.findData("say")); assert d.text.isVisible() and not d.warn.isVisible(); d.accept(); assert said[-1][0] == "warning" and d.isVisible(); d.text.setText("Beber água"); d.mode.setCurrentIndex(1); d.every.setValue(45); d.unit.setCurrentIndex(0); look(d, "task_every"); d.what.setCurrentIndex(d.what.findData("start")); assert not d.mode.isEnabled() and d.at.isVisible(); d.what.setCurrentIndex(d.what.findData("say")); d.mode.setCurrentIndex(1); d.accept(); return True
    dialog(ui_tasks.TaskDialog, go2); sv.tasks.add(); a, b = ex.load(s.id)["tasks"]; assert (a["time"], a["days"], b["minutes"], b["mode"], b["text"]) == ("03:30", [1, 2, 3, 4, 5, 6], 45, "every", "Beber água"); look(w, "tasks")
    sv.tasks.list.item(0).setCheckState(Qt.Unchecked); assert not ex.load(s.id)["tasks"][0]["on"]; sv.tasks.list.setCurrentRow(0); dialog(ui_tasks.TaskDialog, lambda d: (d.at.time().toString("HH:mm") == "03:30" and not d.days[0].isChecked() and d.accept()) or True); sv.tasks.edit(); assert len(ex.load(s.id)["tasks"]) == 2; sv.tasks.list.setCurrentRow(0); sv.tasks.delete(); assert len(ex.load(s.id)["tasks"]) == 1


def every_page():
    for size in ((1040, 660), (900, 520)):
        w.resize(*size)
        for k in range(sv.nav.count()): sv.nav.setCurrentRow(k); look(w, f"page_{size[0]}_{k}"); assert sv.nav.sizeHintForRow(0) * sv.nav.count() <= sv.nav.height()
    r = sv.nav.mapTo(w, sv.nav.rect().bottomLeft()); print("      menu ends at", r.y(), "of", w.height()); w.resize(1040, 660)
    es = ui_shell.entries(w); assert all((ui_shell.icons.FOLDER / f"{e[2]}.svg").exists() for e in es)


def real_servers():
    java.ensure_java = real_java; ui_servers.taskmod.due = lambda *a, **k: []
    for spec in os.environ["REAL"].split():
        kind, mc = spec.split(":"); x = servers.create("real " + spec, kind, mc, port=25932); servers.install(x, "", core.Progress()); servers.accept_eula(x); servers.write_props(x.dir / "server.properties", {"server-ip": "127.0.0.1", "level-type": "flat", "pause-when-empty-seconds": "8", "view-distance": "3"})
        sv.refresh(select=x.id); sv.start_server(); assert pump(lambda: sv.state_of(x) == "running", 240); r = sv.runner(x); sv.open_lag(); assert pump(lambda: r.meter.tps and r.meter.points and r.meter.points[-1].tps, 40), (r.meter.how, r.log[-5:]); print("     ", spec, r.meter.how, r.meter.points[-1], sv.lag.pill.text()); assert r.meter.points[-1].tps > 18
        log = "\n".join(r.log); assert not any(t in log for t in ("Average time", "time is", "Time is", "Unknown", "HERE")), log[-600:]; done = []; t = time.time(); sv.backup_now(x, lambda z, p: done.append((z, p))); assert pump(lambda: done, 60) and done[0][0] and not done[0][1]; print("      backup in", round(time.time() - t, 1), "s", done[0][0].stat().st_size); assert time.time() - t < 20, r.log[-25:]
        if mc.startswith("26") or mc == "1.21.8": assert pump(lambda: r.meter.asleep and sv.lag.pill.text() == T("Sleeping"), 60); print("      sleeping seen")
        pid = r.proc.processId(); sv.run_task(x, tasks.new(action="restart")); assert pump(lambda: sv.state_of(x) == "running" and r.proc.processId() not in (0, pid), 120); sv.stop_server(); assert pump(lambda: sv.state_of(x) == "stopped", 60); print("      restarted and stopped"); x.delete()


for name, fn in (("invite and codes", invite), ("Discord window", discord_window), ("a day of the server", life), ("tasks window", task_window), ("every page", every_page)): step(name, fn)
if os.environ.get("REAL") and os.environ.get("IGORSBOX_TEST_EULA"): step("real servers", real_servers)


def bye():
    sv.refresh(select=s.id); java.ensure_java = lambda custom, major, prog, auto=True: sys.executable; sv.start_server(); assert pump(lambda: sv.state_of(s) == "running"); pump(limit=0.5); got.clear(); sv.herald.sender.gather = 3; assert sv.confirm_close(); assert any("⚪" in x for x in got), "the last notice leaves before the program closes"; sv.delete_server(); assert ex.load(s.id) == {"tasks": [], "discord": {}}


step("closing and deleting", bye)
print("FAILED:", fails, flush=True); os._exit(bool(fails))
