"""Screenshots for the site (docs/img), made with sample data in a temporary home. Run: python3 tools/site_shots.py"""
import json, os, sys, tempfile, zipfile
from pathlib import Path
root = Path(__file__).resolve().parent.parent
tmp = tempfile.mkdtemp()
os.environ.update(QT_QPA_PLATFORM="offscreen", HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c",
                  XDG_CACHE_HOME=tmp + "/k", IGORSBOX_LANG="pt")
sys.path.insert(0, str(root))
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
from igorsbox import paths, ui, instances, core, servers, datapacks
paths.ensure(); ui.init()
st = core.Settings(); ui.apply_theme(app, st)
out = root / "docs" / "img"


def shot(w, name):
    app.processEvents()
    w.grab().save(str(out / f"{name}.webp"), "WEBP", 90)


i = instances.Instance.create("Survival", "1.21", "fabric", "0.16")
for name, mc, loader in (("Criativo", "1.21", "vanilla"), ("Tech", "1.20.1", "forge"), ("Aventura", "1.21.1", "neoforge")):
    instances.Instance.create(name, mc, loader, "")
(i.game_dir / "mods").mkdir(parents=True, exist_ok=True)
for n in ("Sodium", "Lithium", "Iris", "Mod Menu"):
    with zipfile.ZipFile(i.game_dir / "mods" / f"{n.lower().replace(' ', '-')}.jar", "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": n.lower(), "name": n, "version": "1.0.0"}))
w = ui.MainWindow(); w.resize(1100, 640); w.show()
w.show_page(1); w.list.setCurrentRow(0); shot(w, "launcher")
pack = datapacks.create_pack(Path(tmp), "Espada de Fogo", "Exemplo", 48, "fogo")
f = datapacks.create_file(pack, "function", "fogo", "dar_espada", 48)
Path(f).write_text("""# Entrega a espada e avisa todo mundo
give @p diamond_sword[enchantments={fire_aspect:2}] 1
effect give @p fire_resistance 30 0 true
playsound minecraft:item.firecharge.use player @a ~ ~ ~
particle minecraft:flame ~ ~1 ~ 0.4 0.6 0.4 0.02 60
tellraw @a {"text":"A espada acordou!","color":"red"}

execute as @a[tag=fogo] at @s run function fogo:tick
scoreboard players add @p usos 1
""", encoding="utf-8")
dp = next(x for x in w.findChildren(__import__("igorsbox.ui_datapacks", fromlist=["x"]).DatapackPage))
w.show_page(2); dp.open_pack(str(pack)); dp.open_file(Path(f))
import time
end = time.time() + 60
while not dp.engine.exact and time.time() < end:
    app.processEvents(); time.sleep(0.02)
shot(w, "editor")
s = servers.create("Servidor da galera", "paper", "1.21", "", 25565, 2048)
w.show_page(3); w.sv.refresh(s.id); w.sv.tabs.setCurrentIndex(1); shot(w, "servidor")
world = os.environ.get("MAP_WORLD")  # a world of tests/world_maker.py, without anything of the user
if world:
    import shutil
    (i.game_dir / "saves").mkdir(parents=True, exist_ok=True); shutil.copytree(world, i.game_dir / "saves" / "Minha casa")
    from igorsbox import worldedit
    r = worldedit.Rules(i.game_dir / "saves" / "Minha casa"); r.put("name", "Minha casa"); r.save("x")
    w.worlds.open_path(i.game_dir / "saves" / "Minha casa", 1)
    end = time.time() + 60
    while not (w.worlds.ref and w.worlds.map.view.files and w.worlds.map.view.ready()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    w.worlds.map.view.step_zoom(True)
    shot(w, "mundos")
os._exit(0)
