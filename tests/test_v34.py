"""3.4.0 without windows: advancements, old achievements, statistics, ranking, the achievements of the app and the updates of AppImage and .exe."""
import json, os, stat, sys, tempfile, traceback, zipfile
from pathlib import Path
tmp = tempfile.mkdtemp(); T = Path(tmp)
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import advancements as A, feats, gamelang, paths, updates, worldstats as S
paths.ensure(); gamelang.load = lambda: {}
fails = []; U = "a9ebbbea-891b-3b65-be59-5c7c8972e072"; V = "b9ebbbea-891b-3b65-be59-5c7c8972e073"


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


def adv(title, crit, req=None, parent=None, **show):
    return json.dumps({"display": {"title": {"translate": title}, "description": "Do it", "icon": {"id": "minecraft:stone"}, **show}, "criteria": {c: {} for c in crit}, **({"requirements": req} if req else {}), **({"parent": parent} if parent else {})})


def put(world, kind, u, d, new=False):
    f = (world / "players" / kind if new else world / kind) / f"{u}.json"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(d if isinstance(d, str) else json.dumps(d))


def advancements():
    jar = T / "game.jar"
    with zipfile.ZipFile(jar, "w") as z:
        z.writestr("data/minecraft/advancement/adventure/root.json", adv("t.root", ["x"]))
        z.writestr("data/minecraft/advancement/adventure/time.json", adv("t.time", ["minecraft:plains", "minecraft:desert", "minecraft:zzz_hill"], parent="minecraft:adventure/root", frame="challenge"))
        z.writestr("data/minecraft/advancement/adventure/any.json", adv("t.any", ["minecraft:zombie", "minecraft:pig"], [["minecraft:zombie", "minecraft:pig"]], hidden=True))
        z.writestr("data/minecraft/advancement/recipes/a.json", json.dumps({"criteria": {"x": {}}}))
        z.writestr("data/minecraft/advancement/bad.json", "{"); z.writestr("data/minecraft/advancement/list.json", "[]")
        z.writestr("assets/minecraft/lang/en_us.json", json.dumps({"t.root": "Adventure", "t.time": "Time", "t.any": "Any", "biome.minecraft.plains": "Plains", "biome.minecraft.desert": "Desert"}))
    w = T / "w"; (w / "datapacks/meu/data/lua/advancement").mkdir(parents=True); (w / "datapacks/meu/data/lua/advancement/boss.json").write_text(adv("boss", ["k"]).replace('{"translate": "boss"}', '["Kill ", {"text": "him", "extra": ["!"]}]'))
    with zipfile.ZipFile(w / "datapacks/z.zip", "w") as z:
        z.writestr("data/zip/advancements/a.json", adv("zz", ["k"]))
    (w / "datapacks/estragado.zip").write_bytes(b"x")
    mod = T / "mod.jar"
    with zipfile.ZipFile(mod, "w") as z:
        z.writestr("data/mod/advancement/m.json", adv("mod.m", ["k"])); z.writestr("assets/mod/lang/en_us.json", '{"mod.m": "Modded"}')
    goals, lang = A.catalog(jar, w, [mod, T / "nope.jar"])
    assert {k: g.title for k, g in goals.items()} == {"minecraft:adventure/root": "Adventure", "minecraft:adventure/time": "Time", "minecraft:adventure/any": "Any", "mod:m": "Modded", "lua:boss": "Kill him!", "zip:a": "zz"}, goals
    assert goals["lua:boss"].source == "meu" and goals["mod:m"].source == "mod" and goals["minecraft:adventure/any"].hidden and goals["minecraft:adventure/time"].frame == "challenge"
    for new in (False, True):
        put(w, "advancements", U, {"DataVersion": 1, "minecraft:adventure/time": {"criteria": {"minecraft:plains": "2026-01-02 03:04:05 +0000"}, "done": False}, "minecraft:adventure/any": {"criteria": {"minecraft:pig": "2026-01-02 03:04:05 +0000"}, "done": True}, "lua:boss": 5}, new)
        s = {x.goal.id: x for x in A.mine(w, U, goals, lang)}; t = s["minecraft:adventure/time"]
        assert not t.done and t.count == (1, 3) and t.have == ["Plains"] and t.missing == ["Desert", "Zzz hill"] and s["minecraft:adventure/any"].done and s["minecraft:adventure/any"].count == (1, 1) and s["minecraft:adventure/any"].when == "2026-01-02 03:04" and not s["lua:boss"].done
        assert A.players(w) == {U}
    put(w, "advancements", V, "{", True); assert not any(x.done for x in A.mine(w, V, goals, lang)) and not any(x.done for x in A.mine(w, "nobody", goals, lang))
    assert A.say({"translate": "k", "with": ["a", {"text": "b"}]}, {"k": "%2$s and %1$s, 100%%"}) == "b and a, 100%" and A.say({"translate": "q", "fallback": "f"}, {}) == "f" and A.say(None, {}) == ""
    # 1.12: in assets, and the ones of the world in data/advancements
    with zipfile.ZipFile(T / "112.jar", "w") as z:
        z.writestr("assets/minecraft/advancements/story/root.json", adv("a.b", ["x"])); z.writestr("assets/minecraft/lang/en_us.lang", "a.b=Old root\n#c=d\n")
    o = T / "w112"; (o / "data/advancements/eu/b").mkdir(parents=True); (o / "data/advancements/eu/b/c.json").write_text(adv("mine", ["x"])); g, _l = A.catalog(T / "112.jar", o)
    assert {k: v.title for k, v in g.items()} == {"minecraft:story/root": "Old root", "eu:b/c": "mine"}, g
    assert A.game_jar("1.12.2") is None; f = paths.VERSIONS / "9.9" / "9.9.jar"; f.parent.mkdir(parents=True); f.write_bytes(b"x"); assert A.game_jar("9.9") == f
    sv = T / "sv"; (sv / "versions/1.0").mkdir(parents=True); jar.rename(sv / "versions/1.0/server-1.0.jar"); assert A.game_jar("1.0", sv) is None
    with zipfile.ZipFile(sv / "versions/1.0/server-1.0.jar", "a") as z:
        z.writestr("data/minecraft/advancement/story/root.json", "{}")
    assert A.game_jar("1.0", sv).name == "server-1.0.jar"


def achievements():
    with zipfile.ZipFile(T / "18.jar", "w") as z:
        z.writestr("assets/minecraft/lang/en_US.lang", "achievement.openInventory=Taking Inventory\nachievement.openInventory.desc=Press '%1$s'\nachievement.get=Achievement get!\nachievement.mineWood=Getting Wood\nachievement.mineWood.desc=Punch a tree\n")
    w = T / "w18"; w.mkdir(); g, lang = A.catalog(T / "18.jar", w); assert set(g) == {"achievement.openInventory", "achievement.mineWood"}, g
    put(w, "stats", U, {"achievement.openInventory": 1, "achievement.mineWood": {"value": 0, "progress": []}, "stat.playOneMinute": 2400}); s = A.mine(w, U, g, lang)
    assert [x.done for x in s] == [True, False] and s[0].goal.text == "Press 'E'"


def statistics():
    w = T / "ws"; old = T / "wo"
    new = {"stats": {"minecraft:custom": {"minecraft:play_time": 72000, "minecraft:deaths": 2, "minecraft:walk_one_cm": 150000, "minecraft:fall_one_cm": 999999, "minecraft:boat_one_cm": 50000, "minecraft:mob_kills": 7}, "minecraft:mined": {"minecraft:stone": 1200, "minecraft:dirt": 3}, "minecraft:killed": {"minecraft:pig": 4}}, "DataVersion": 1}
    put(w, "stats", U, new, True); put(w, "stats", V, {"stats": {"minecraft:custom": {"minecraft:play_one_minute": 1200, "minecraft:deaths": 9}}}, True); put(w, "stats", "c" + U[1:], "[]", True)
    l = S.load(w, {U: "Ana", V: "Be_to"}); a, b = l[:2]
    assert [x.name for x in l[:2]] == ["Ana", "Be_to"] and a.distance == 200000 and a.total("mined") == 1203 and a.top("mined", 1) == [("minecraft:stone", 1200)] and b.ticks == 1200
    put(old, "stats", U, {"stat.playOneMinute": 72000, "stat.deaths": 2, "stat.walkOneCm": 150000, "stat.boatOneCm": 50000, "stat.fallOneCm": 5, "stat.mobKills": 7, "stat.mineBlock.minecraft.stone": 1200, "stat.mineBlock.minecraft.dirt": 3, "stat.killEntity.Pig": 4, "stat.killEntity.CaveSpider": 1, "achievement.x": 1, "stat.drop": 4, "lixo": None})
    o = S.load(old)[0]; assert (o.ticks, o.distance, o.total("mined"), o.custom["deaths"], o.custom["mob_kills"]) == (a.ticks, a.distance, a.total("mined"), 2, 7) and o.lists["killed"]["cave_spider"] == 1 and o.top("mined", 1) == a.top("mined", 1)
    e = S.everybody(l); assert e.custom["deaths"] == 11 and e.ticks == 73200 and a.custom["deaths"] == 2
    assert [x[0].name for x in S.rank(l, "deaths")] == ["Be_to", "Ana"] and S.rank(l, "pvp") == []
    assert S.time_text(72000) == "1 h 0 min" and S.time_text(1200) == "1 min" and S.distance_text(200000) == "2.0 km" and S.distance_text(9900) == "99 m" and S.number(1234567) == "1 234 567"
    t = S.discord_text("S*rv", l, {U: 3}); assert "S\\*rv" in t and "Be\\_to" in t and "🥇" in t and len(t) < 1990 and "Players killed" not in t, t
    assert S.load(T / "nothing") == [] and len(S.discord_text("x" * 50, [S.Stats(str(n), "n" * 900, a.custom, a.lists) for n in range(9)])) <= 1990


def own():
    seen = []; feats.listener = seen.append
    assert feats.mark("first_server") and not feats.mark("first_server") and not feats.mark("nope") and seen == ["first_server"]
    feats._got = None; assert set(feats.got()) == {"first_server"}; feats.catch_up(mod=1, map=0); assert seen == ["first_server"] and set(feats.got()) == {"first_server", "mod"}
    feats.on = False; assert not feats.mark("map"); feats.on = True
    for k in list(feats.ALL):
        if k != "all":
            feats.mark(k)
    assert seen[-1] == "all" and len(feats.got()) == len(feats.ALL); feats.reset(); assert not feats.got() and not feats.FILE.exists(); feats.FILE.write_text("[1"); feats._got = None; assert feats.got() == {}
    for icon, _n, _t in feats.ALL.values():
        assert (Path(feats.__file__).parent / "assets/icons" / f"{icon}.svg").exists(), icon


def bundles():
    data = {"tag_name": "v9.0.0", "assets": [{"name": n, "browser_download_url": "u/" + n, "digest": "sha256:" + n} for n in ("igorsbox.tar.gz", "igorsbox-windows.zip", "IgorsBox-setup.exe", "IgorsBox-x86_64.AppImage")]}
    assert updates.parse(data)["asset"]["name"] == "igorsbox.tar.gz" and updates.method() == "source"
    old, good, bad = T / "a b" / "Igor's $Box.AppImage", T / "new", T / "bad"; old.parent.mkdir(); elf = b"\x7fELF\x02\x01\x01\x00AI\x02"; old.write_bytes(elf + b"old"); old.chmod(0o700); good.write_bytes(elf + b"new"); bad.write_bytes(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00")
    try:
        paths.BUNDLE = "exe"; assert updates.parse(data)["asset"]["name"] == "IgorsBox-setup.exe" and updates.method() == "exe"; bad.write_bytes(b"MZ123"); assert updates.is_package(bad) and not updates.is_package(good)
        paths.BUNDLE = "appimage"; assert updates.parse(data)["asset"]["name"] == "IgorsBox-x86_64.AppImage" and updates.method() == "source"
        os.environ["APPIMAGE"] = str(old); assert updates.method() == "appimage"
        try:
            updates.replace_appimage(bad); raise AssertionError
        except RuntimeError:
            assert old.read_bytes().endswith(b"old")
        assert updates.replace_appimage(good) == old.resolve() and old.read_bytes().endswith(b"new") and old.stat().st_mode & stat.S_IXUSR and not list(old.parent.glob("*.part"))
        assert updates.add_to_menu() and updates.in_menu(); t = updates.ENTRY.read_text(); assert "Igor's \\\\$Box.AppImage\" %f" in t, t
        moved = T / "moved.AppImage"; old.rename(moved); os.environ["APPIMAGE"] = str(moved); updates.follow_appimage(); assert f'"{moved}"' in updates.ENTRY.read_text(); updates.remove_from_menu(); assert not updates.ENTRY.exists()
        updates.ENTRY.write_text("[Desktop Entry]\nExec=/x/igorsbox\n"); assert not updates.add_to_menu(); updates.remove_from_menu(); assert updates.ENTRY.exists()  # the one of an installation stays
    finally:
        paths.BUNDLE = ""; os.environ.pop("APPIMAGE", None)


step("advancements", advancements); step("old achievements", achievements); step("statistics", statistics); step("own achievements", own); step("AppImage and .exe", bundles)
print("FAILED:", fails); sys.exit(bool(fails))
