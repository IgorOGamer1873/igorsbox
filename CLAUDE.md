# Igor's Box

Minecraft toolbox for Linux (Arch first) and Windows. Python package: `igorsbox`. Python 3.12 + PySide6 + requests.
Sections: Launcher, Datapack Editor, Resource Pack Editor, Server Manager, Worlds, Games, Apps, Calculators, Desper. Version in `igorsbox/__init__.py`.

## Language
- The app UI source language is **English**; **Portuguese (Brasil)** is in `igorsbox/lang/pt.json` (English text is the key). Wrap every UI string in `_tr("...")` (`from .i18n import _tr`); f-strings become `_tr("... {}").format(x)`. Every new string needs a pt.json entry with the same `{}` placeholders (`python3 tests/check_i18n.py`). Language is chosen at start-up (`i18n.detect_language`: env IGORSBOX_LANG, saved setting, system locale), so module-level `_tr()` works. Never wrap NBT/JSON keys, state strings (`"starting"`), paths or commands.
- Talk to the user in **Portuguese (PT-BR)**, casual tone. The user has aphantasia: prefer text over diagrams and images.
- Be honest about what is untested. Never claim something works if it was not run.

## Layout
- `igorsbox/` package: `ui.py` (main window, launcher), `ui_instance.py` (instance window), `ui_logview.py`, `ui_settings.py`,
  `ui_datapacks.py` + `ui_dpextra.py`, `ui_servers.py` + `ui_servers_extra.py`, and logic modules without Qt
  (`core, instances, installer, sources, modrinth, modfiles, worldfiles, gamelog, modpacks, servers, datapacks, cmdtree, ...`).
- `theme.py` builds colours and the style sheet (dark/light + accent). `core.py` has the settings defaults (`DEFAULTS`).
- Interface pieces: `icons.py` (all icons), `ui_shell.py` (tiles, empty screens, search), `ui_home.py`, `ui_play.py` (panel of the selected instance), `ui_playit.py`.
- Packaging: `PKGBUILD` (Arch), `install.sh`/`update.sh`/`uninstall.sh` (user install), Windows scripts live in `windows/`. `tools/make_release.sh` builds all the packages from the last commit into `dist/`.
- User data is outside the program folder: `~/.local/share/igorsbox`, `~/.config/igorsbox`. Updates must never touch it.
  If the on-disk layout changes, bump `DATA_VERSION` and add a step in `migrate.py`.

## Hard rules
- playit: integrated in 3.0.0 at the user's explicit request (see `## 3.0.0`). Do NOT automate UPnP or router port forwarding unless it is 100% certain to work.
- Microsoft login uses the normal Microsoft account flow (like Prism). Never hard-code an Azure client secret.
- Upload of logs (mclo.gs) only after asking the user. The server EULA is accepted only after the user agrees.
- No destructive deletion without a confirmation dialog.
- Zip/mrpack extraction must stay protected against path traversal.

## Qt gotchas (these caused real bugs)
- Never name methods or attributes like Qt ones in QWidget/QDialog subclasses: `done`, `fail`, `find`, `render`, `font`, `update`...
  (`done` caused the infinite "Reading profile" login).
- Create widgets BEFORE calling methods that use them (`__init__` order).
- `tests/check_attrs.py <files>` lists `self.x` read but never assigned; everything it shows should be a Qt inherited name.

## Testing
- `QT_QPA_PLATFORM=offscreen python3 tests/test_ui_real.py` builds the real UI and exercises most features (needs PySide6).
- `python3 tests/test_new1.py` tests logic modules. `tests/shots.py dark|light` writes screenshots to /tmp.
- Simulate Windows paths: `IGORSBOX_FORCE_OS=windows LOCALAPPDATA=/tmp/x python3 tests/test_ui_real.py`.
- Run these before delivering. Real network, Microsoft login, the real game and real Windows scripts still need manual testing.

## Ready-made versions
`versions.py` + `ui_versions.py`. Presets are plain Fabric instances plus Modrinth mods resolved live. Fabric mods can NOT run on
Fusion (see `## 4.0.0`).
Check each new component supports the preset's Minecraft version before adding it. "Fabric + Rust boost" is 26.3 because its Rust mods stop there; "Ultimate" (3.5.0) finds the newest version by itself.

## Transfer
`transfer.py` + `ui_transfer.py`: copy-only moves of worlds/mods/packs/settings between instances and servers, with version warnings.
Never delete or overwrite the source; anything replaced at the destination is renamed aside (".before-transfer"). Untested with real Paper layouts.

## Not done yet
3D skin preview, embedding apps on Windows (HWND reparenting, untestable here) and on native Wayland (impossible), AppImage/.exe packaging of Igor's Box itself.

## Igor's Box 2.0.0
- Brand colour is red (`theme.ACCENTS["red"]`); `migrate._v4` turns an old saved green accent into red. Logo is `assets/igorsbox.svg` (png/ico generated from it).
- `games.py` + `ui_games.py`: Steam (read-only vdf/acf, opened via steam://rungameid) and local games (native, or Windows via umu-run/wine). No store logins, no downloads. Do not add Epic.
- Shell/PowerShell scripts install as `igorsbox`; careful with apostrophes inside single-quoted shell/PKGBUILD strings (this broke the PKGBUILD once).

## 2.1.0
- Tagline: "IgorOGamer1873's tools for gaming and more!". Full EN/PT UI (~970 strings). Test the pt UI with `IGORSBOX_LANG=pt QT_QPA_PLATFORM=offscreen python3 tests/test_ui_real.py`. Language change applies after restart.

## 2.2.0 Desper
- `desper.py` (logic, psutil) + `ui_desper.py` (sidebar page 5, tabs Processes / Awaken) + `desper_tui.py` (`igorsbox --desper`, curses). New dependency: psutil (requirements, PKGBUILD, install.sh).
- The original "desper" project source was not available, so this is a fresh implementation of the idea (eye logo, sort by CPU/RAM, go to top = Ctrl+Home, remove junk processes).
- Safety rules: suggestions only list the user's own non-critical, non-game processes and are never pre-ticked; every end needs a confirmation; `end()` refuses pid 1, itself, other users and kernel tasks, and checks (pid, create_time) to avoid pid reuse. Never add automatic killing or "kill all" without confirmation.
- Linux can only LOWER priority (nice) without root; the UI says so.
- Untested: real Windows, the TUI beyond start/keys/quit in a pty, ending real desktop programs.

## 2.3.0 Apps
- The Games sidebar entry became **Apps** (page 4; `win.apps`, `win.games` is the GamesPage inside it). Sub-tabs: Apps, Games, Install, Running.
- `apps.py` (logic) + `ui_apps.py`: scans .desktop files (user, system, flatpak exports) or Windows Start Menu .lnk; Open (own window), "Run in Igor's Box" (window embedded, see 2.3.1) or "Run command with output" (QProcess with captured output).
- AppImage: own installer (copies to `DATA/appimages`, extracts the .desktop/icon with `--appimage-extract`, writes `igorsbox-appimage-*.desktop`). Hostile symlinks are rejected (`_safe_file`); remove only deletes files inside our own folders. Gear Lever is only OPENED (`flatpak run it.mijorus.gearlever`); its CLI is deliberately not driven because it could not be verified.
- Flatpak: `flatpak install --user --noninteractive --bundle|--from FILE`. Tested only with a fake `flatpak`. .exe: Windows `os.startfile`; Linux via `games.build_plan` (umu-run/wine) with a shared prefix `prefixes/apps`. Tested only with a fake `wine`.
- Untested for real: flatpak, wine/umu, real AppImages (only fake scripts), Windows Start Menu scan.

## 2.3.1 Embedded apps (Linux, X11/XWayland)
- `xembed.py` (python-xlib, no Qt) finds the new top-level window of a started app (process tree first, then WM_CLASS hints; skips splash/menus/tooltips) and `ui_apps.py` reparents it with `QWindow.fromWinId` + `createWindowContainer` into the Running tab. Apps start with X11 env vars (`xembed.child_env`, WAYLAND_DISPLAY removed); flatpak gets `--nosocket=wayland`.
- Igor's Box itself must be an xcb client: setting `x11_mode` makes `__main__._apply_x11_mode` set QT_QPA_PLATFORM=xcb on Wayland sessions (needs DISPLAY). Without it the button offers to turn it on.
- Stop on an embedded app first sends WM_DELETE_WINDOW (polite), a second Stop terminates the process.
- Tested with Xvfb and a Qt client (`xvfb-run -a python3 tests/test_embed.py`; needs libxcb-cursor0 on Debian/Ubuntu). NOT tested: real window managers/XWayland, Electron/GTK/Firefox/flatpak apps, keyboard focus and HiDPI. Windows embedding is not implemented.

## 2.3.2 Manage apps
- `apps.uninstall_plan(app)` only DESCRIBES what uninstall means (flatpak / appimage / menu / package / windows / none); the UI runs it after confirmation. Flatpak: `flatpak uninstall --user|--system -y --noninteractive APPID` (+ `--delete-data` if asked), shown in the Running tab. System packages are NEVER removed by the app (only `pacman -Qo`, `dpkg -S`, `rpm -qf` are run to find the owner; the remove command is displayed to copy). `remove_menu_entry` deletes only a .desktop file inside the user's own applications folder.
- State in `DATA/apps.json`: launches, favorites, hidden, options (extra args + env per app id). Launch options apply to Open, Run in Igor's Box and Run command.
- Tested with fake flatpak/pacman scripts only; real flatpak uninstall (including --system with polkit) is untested.

## 2.3.3 Forge fix + Java choice
- `installer.ignore_jar`: Forge/NeoForge `-DignoreList` ends with `${version_name}.jar` but our classpath holds the BASE version jar (`1.20.1.jar`); the real jar name is appended to the list, otherwise BootstrapLauncher makes it a second "minecraft" module (error: "Module minecraft contains package com.mojang.blaze3d.platform"). Based on the user's crash log; NOT verified against a real Forge run here (no network).
- `java.ensure_java(custom, major, prog, auto)`: user path > installed Java of EXACTLY the required major (16 -> 17) > download (if `auto_java`) > closest newer Java only as an offline last resort. Never silently pick a newer Java first.

## 2.4.0 3D skin preview
- `skin3d.py`: boxes per body part, orthographic camera, faces are parallelograms so an affine QTransform maps the texture exactly; back-face culling + painter's sort. NO OpenGL/Qt3D on purpose (works on any machine). Pure geometry (`parts`, `project`, `legacy_to_modern`) is unit-tested in test_new1.py; look checked only on synthetic skins rendered offscreen, not on real skins on the user's screen.
- 64x32 skins: left limbs are built mirrored (`legacy_to_modern`), always classic arms.
- Widget attrs avoid Qt names (`load_skin`, `clear_skin`, `tick`, `reset_view`).

## 2.5.0
- Logic without Qt: `updates, crashes, worldbackups, diary, dpbuild, dptest, serverversion`, plus server packs at the end of `modpacks.py`. UI: `ui_extras.py` (`run_job` = thread + progress + cancel), `ui_serverpack.py`, `ui_dpcreators.py`.
- Datapack formats (checked with the official data): 41 item components, 48 attribute `id`, 57 plain ingredient ids and no `generic.`, 71 text objects in NBT + `equipment`, 82 `min_format/max_format`, 121 (26.3) loot/advancement conditions use `type`, `condition`, `modifier`. From 26.3 one broken recipe/loot/advancement stops the whole world from opening.
- 26.4 command data uses `argument: {type…}` instead of `parser/properties` (`cmdtree._argument`). A literal without children, redirect or `executable` (`execute run`, `return run`) means "any command".
- `dptest` listens on 127.0.0.1 only, needs the person's EULA agreement, deletes its world. Never point it at a real world.
- World backups are opt-in. `serverversion.change` must always roll back on failure; its snapshots are never pruned automatically. `ServerPage.busy` blocks start, delete and quit meanwhile.
- `.mrpack` server import never writes `eula.txt`, `igorsbox-server.json`, `backups`, `version-backups` (`modpacks.PROTECTED`). Export never includes server.properties; config only when asked.
- Multi-line list rows with symbols need the `ui.TallRows` delegate.
- Tests: `tests/test_v25.py` (logic), `tests/test_ui_v25.py` (windows, `SHOTS=folder`), `tests/test_minecraft_real.py <versions>` (real vanilla servers, needs `IGORSBOX_TEST_EULA=1`).
- Run for real: the 8 server versions 1.20.6 to 26.4.1 and a Fabric server 1.21.1 -> 1.21.4 -> back. NOT tested: boss and items with a player in the game, real crashes, the update button replacing a real install, version change with Paper/Forge/NeoForge, Windows.

## Repository and site
- Folder: `~/Projetos/igorsbox`. GitHub: `IgorOGamer1873/igorsbox`. Site: plain HTML in `docs/` (GitHub Pages, branch main, folder /docs), in English with a "Português" button (user's request, 2026-12-27). The Portuguese texts are in the `PT` table of the page's script: a translated element has `data-t="key"` (its inner HTML), a translated attribute `data-ta="attr:key"`. Every change to the site text needs both languages. The choice is kept in localStorage (`igorsbox-lang`); `?lang=pt` opens in Portuguese.
- Site screenshots use sample data only: `python3 tools/site_shots.py` rewrites `docs/img/*.webp`. Never use screenshots of the user's real data.
- Keep the site honest: do not announce something that only passed with fake programs as working.

## 2.6.0
- `valuecheck.py` checks what is inside an argument (`check_arg(cx, parser, props, token)` raises `Bad(start, end, msg, level)`) and the datapack JSON files
  (`check_file(engine, kind, text)`). One parser with positions for JSON / old SNBT / new SNBT (71+). `cmdtree.lint_line` calls it per token; when a word fits
  several arguments it is only an error if no reading works. `engine.fmt/exact` and `registry.states` come from the downloaded bundle.
- The rules were measured, not guessed: `tests/command_truth.json` = what 9 real servers refused. To add a rule: add lines to `tests/command_corpus.txt`,
  run them on real servers (`dptest.run`, one function per line), rebuild the truth file, then run `tests/test_checker.py` (must be 0 false alarms, 0 missed).
  Also run the JSON rules over the vanilla data (0 problems expected) and `tests/json_cases.py`.
- Only the `minecraft:` namespace is judged (mods/other packs add ids). A false alarm is worse than a missed error.
- `colors.py` (logic) + `ui_colors.py` (dialog). Dye formula and values: Minecraft Wiki, Dye page; the wiki's own example is in `tests/test_v26.py`.
- Tests: `tests/test_v26.py`, `tests/test_ui_v26.py`, `tests/test_checker.py` (the last two accept `CHECKER_HOME=folder` to reuse downloaded game data).

## 2.6.1
- `instversion.py` (logic) + `ui_instversion.py` (windows; `PickVersionDialog` subclasses `NewInstanceDialog`). Changing = new `mc/loader/loader_version` and an empty
  `version_id`; the game files come on the next launch. Updated mods download to `.version-tmp` before anything moves, every move is undone on failure, and files parked
  in `.version-tmp/old` after a crash become `version-leftovers-*`, never deleted. A loader-only change does not touch the mods.
- Instance windows hold their own `Instance` object: close them (`closed()`) and reload (`fresh()`) before changing files, or they save the old data back.
- `serverversion.check_files(folder, kind, mc)` is shared by servers and instances.
- A toolbar `QAction` with `WidgetWithChildrenShortcut` only works while the toolbar has the focus: also `self.addAction(a)` on the page. Two active shortcuts with
  the same keys cancel each other (the window's Ctrl+N is only enabled in the launcher). Test shortcuts with `QTest.keyClick`, not by calling the function.
- Key names given to `QKeySequence` are never translated (`_tr('Delete')` broke the key in Portuguese). After closing a tab, put the focus back inside the page.
- Tests: `tests/test_v261.py`, `tests/test_ui_v261.py` (real downloads and key presses; accepts `CHECKER_HOME`, `SHOTS`).

## 2.7.0
- Loaders: `sources.META` (Fabric-like APIs), `mod_loaders(loader, mc)` (whose mods run where), `from_pack/to_pack` (names in .mrpack). NeoForge 1.20.1 lives in
  `net/neoforged/forge`, keeps the `1.20.1-` prefix in `loader_version`, and is renamed to `1.20.1-neoforge-*` because its installer uses real Forge's folder name.
- Old Forge (installer with `versionInfo`) is unpacked by `install_old_forge`; 1.6/1.7.2 need `old_forge_args`, 1.7.2 and early 1.7.10 need LegacyJavaFixer. Old libraries with `natives` have no main jar.
- 1.5.2 is excluded on purpose: it writes in the user's real `~/.minecraft`. Java reads the home from the system, not from `HOME`: tests that start old games need `-Duser.home`.
- `servers.detect_launch` must never pick `minecraft_server*.jar` (plain game); `fix_launch` repairs servers made before.
- `curseforge.py`: the key is the user's own (terms: not shareable, answers not cached), goes only to curseforge.com/forgecdn.net, and a file without `downloadUrl` is never fetched another way.
  Only tested against `tests/cf_fake.py` until someone with a key tries it.
- Tests: `tests/test_v27.py`, `tests/test_ui_v27.py`. To check a loader for real: `installer.prepare`, then start without DISPLAY, WAYLAND_DISPLAY and XDG_RUNTIME_DIR; reaching "Could not open X display" means it loaded.

## 2.7.1
- Seen with a real new key: it was refused everywhere, minutes later it worked everywhere except `mods/search` (403 from another server of theirs) -> `SearchClosed`. `mods/search/` (final slash) accepts the key
  but its cache ignores the query and returns somebody else's search: never use it.

## 2.8.0
- Page indexes in `ui.py`: 0 home, 1 launcher, 2 datapacks, 3 servers, 4 apps, 5 Desper, 6 resource packs, 7 calculators, 8 games (3.0.0). New pages go at the end; the sidebar order is separate.
- Logic without Qt: `modupdates` (Modrinth by sha1, then CurseForge by murmur2 fingerprint), `modprofiles` (`<instance>/mod-profiles.json`), `modhunt` (`<instance>/mod-hunt.json`, so a search survives a crash),
  `dphistory` (`datapack-history/` in the data folder, 100 automatic versions at most), `dpmap`, `cleanup`, `calc` (tables from the 26.4 data), `rp`. Windows: `ui_mods`, `ui_dptools`, `ui_cleanup`, `ui_calc`, `ui_rp`.
- Profiles: none comes ready-made, the user wants to create them. Automatic datapack versions stay off until turned on.
- `cleanup.scan` must never offer worlds, mods, instances or settings. Nothing starts ticked; old backups are marked as impossible to recover.
- The hunt replaces the crash window while it runs (`MainWindow.hunts`) and always puts the mods back when it is stopped.
- CurseForge answers are never saved; only the fingerprints computed here are (`fingerprints.json` in the cache).
- Resource packs: never ship or download Mojang files another way, `rp.game` reads the user's own jar and assets. `QtMultimedia` and `ffmpeg` are optional.
- `QPlainTextEdit.setPlainText` clears the modified mark: tests must type with `insertPlainText` to see unsaved changes.
- Icon lists need an icon on every row from the start (`setUniformItemSizes` measures the first one).
- Tests: `tests/test_v28.py`, `tests/test_ui_v28.py` (`REAL=<folder of versions/26.4>` uses the real game files).

## 3.0.0
New interface (a friend of the user "understood nothing" of the old one) and playit.gg.
- **Design rules**: one main (red, `setDefault(True)`) button per screen; plain words first, jargon behind "More options"; empty screens use `ui_shell.empty_page` (what it is + next step); actions that need a selection live in the panel/header of the thing selected, not in the toolbar. Muted text = `setObjectName("muted")`.
- **Icons**: only `icons.put(widget_or_action, "lucide-name")` / `icons.label` (Lucide, ISC, SVGs in `assets/icons`); they are repainted when the theme changes. Never `standardIcon` or emoji. A new icon = a new SVG in that folder. `icons.put` on a QPushButton needs the text first (it adds the gap).
- **Sidebar** (`MainWindow.build_sidebar`): groups Play / Create / Tools; `nav_pages` maps page number → button. Page numbers did not change. Home (0) shows 3 first steps until a game was played, then "Continue playing".
- **Ctrl+K** (`ui_shell.entries`): every new page, tool or settings page must be added there, with search words.
- `NewInstanceDialog` has an easy part (`self.easy`, `easy_mc`) mirrored from the complete list (`self.tree`), which stays the source of truth; `PickVersionDialog` inherits it. `NewServerDialog` hides port, memory and loader version.
- Server page: buttons in the header (`build_head`); shortcuts live in `acts` (QActions added to the page, hidden when they make no sense).
- **playit** (`playit.py` logic, `ui_playit.py` `Hub` + `PlayitTab`): we are a client of the person's own account, NOT a partner; never bundle the program or claim affiliation (playit.gg/terms). Flow: claim code → the person approves in the browser → secret key in `DATA/playit` (0600, sent only in the `Agent-Key` header, never logged). The official agent 2.1.1 is downloaded from playit's GitHub release with a pinned sha256 (`FILES`); to update it change VERSION + hashes and re-test the protocol (`IPC = 3`, JSON lines over stdin/stdout). One program for all shared servers: starts with the first, ends with the last or with the app (closing stdin ends it). Sharing is off by default for each server. NEVER touch a playit installed by the system (`/etc/playit`, the service).
- Tests: `tests/playit_fake.py` (imitation of the API and of the program), `tests/test_playit.py` (`AGENT=1` downloads the real program and talks to it), `tests/test_ui_v30.py`.
- The real thing was confirmed on 2026-12-19 (free account, Minecraft Java tunnel, status ping through the public address). The body of `/v1/tunnels/create` follows playit's own Minecraft plugin (`protocol` + `endpoint`); the one in the agent's source is old and gets "failed to parse body". `playit_fake.py` refuses the old one too. Generic TCP needs playit Premium. Untested: real Windows.
- **The old name is gone** (user's request, 2026-12-19): never bring it back in texts, files or code. It survives only where old installs need it: `migrate._v5` (renames the server files and the automatic motd of data made before 3.0.0), the installers (delete the old program folder) and `make_release.sh` (the updater inside 2.8.0 refuses a package without that folder, so the packages carry a one-line file). Data from before 2.0 is not imported anymore.
- **Games** is page 8 (`win.games`, group Play, under Launcher), no longer a tab of Apps (tabs now: Apps, Install, Running). Icons: Launcher and instances = `pickaxe`, Games = `gamepad-2`.
- **`ui_look.py` dresses every window**: an `EscDialog` gets its heading from `HEADS` (class name -> icon, title, one line) when it first shows; buttons get icons from `ICON_OF` (keyed by the English text), so a new dialog needs a line in `HEADS` and, for a new verb, one in `ICON_OF`. `more(*buttons)` = the "More" menu made of real (hidden) buttons; `EmptyHint(view, icon, title, text)` for every list that can be empty; `needs_selection(view, *buttons)`; `side_nav(tabs, icons)` for windows with many tabs (instance, server); `popup(menu, pos)` for context menus.
- `tests/audit.py` `audit(window)` lists cut texts, buttons without icon, buttons over lists and sideways scrolling; the "every window" step of `test_ui_v30.py` runs it on all pages and main dialogs. Add new windows there.

## 3.1.0 - Servidor e Amigos
- **Every version has a name** (user's rule): `X.Y.Z - Name` in the release title and in the README. Ask for number and name before starting. The update window shows the name from the release title.
- Logic without Qt: `packcode` (instance as a text, `IGOR1:` + base64 of zlib of JSON; only Modrinth version ids), `tasks` (when things are due), `discord` (webhook), `lag` (Meter), `serverextras` (tasks and webhook of each server in `DATA/server-extras/<id>.json`, 0600). Windows: `ui_invite`, `ui_tasks`, `ui_discord`, `ui_lag`.
- **The webhook is a secret**: it lives outside the server folder so it never gets into a pack, a copy or a version backup, and errors never show it. Discord is optional and off until the person turns it on; the playit address is only sent if ticked. `allowed_mentions` is always empty.
- A code or pack from somebody else is untrusted: `unpack` limits size and checks each field, files come from what Modrinth answers for the ids, and nothing is downloaded before the person sees the list. `.mrpack` made here carries `igorsbox.json` (`{"join": address}`), which other launchers ignore.
- Tasks run in `ServerPage.tick` (5 s) and never open a window (`begin_start(quiet=True)`). What was missed while the PC slept is skipped. A restart waits for a backup in progress (`after_backup`).
- `ServerPage.backup_now` is the only way to back up a running server: save-off, save-all flush, wait for "Saved the game/world", copy, save-on.
- **Lag**: `tick query` since 1.20.3, older ones compare `time query gametime` twice; 26.4 writes "System chat: " before answers. `ServerRunner.ask` hides question and answer from the console, and only asks while the Performance tab is open. An empty server sleeps since 1.21.2 (not lag).
- `ServerRunner.read_output` only handles whole lines. Regexes on server lines must start at the beginning of the line, or the chat can fake them.
- Tests: `tests/test_v31.py` (`NET=1` asks the real Modrinth), `tests/test_ui_v31.py` (`REAL="vanilla:26.4 paper:1.21.8 vanilla:1.8.9" IGORSBOX_TEST_EULA=1 KEEP=folder` runs real servers).
- Run for real: those 3 servers (start, TPS, backup while on, sleep, restart task, stop) and the codes against Modrinth. NOT tested: a real Discord webhook, players really joining through an invitation, real lag, Forge/NeoForge answers to `tick query`, Windows.

## 3.2.0 - More for Datapacks!
- Logic without Qt: `dpdocs` (what is under the mouse) with the texts in `dpdocdata`, `dprename`, `dplive`, `dpmore` (enchantment, trades, dialog, structure, biome), `dpconvert`, `snbt` (SNBT <-> Python, keeps the number types). Windows: `ui_dprename`, `ui_dplive`, `ui_dpmore`, `ui_dpconvert`.
- **Explanations:** each entry of `dpdocdata` has several examples, and the first one that passes the checker of the datapack's version is shown. Run every new example in a real server.
- **Rename:** `plan()` only looks, `apply()` writes (and saves a History version first). An edit is `sure` only when the place tells the kind (`function x`, the key of a JSON); the rest comes unticked. Never change what is uncertain without asking.
- **Live test:** worlds in `DATA/test-worlds`, address 127.0.0.1 only, EULA asked, whoever joins gets op. `/reload` does not read enchantments, dialogs, trades, worldgen...: `needs_restart` opens the world again. Commands end with `help igorsbox-end`, whose answer marks the end. `dplive.OPEN` has the worlds in use, so the cleaning skips them.
- **Output of commands inside a function is not shown to the player** (locate, for example): a function that has to tell something uses tellraw.
- **Converter:** forward only, always to a new folder, written in a hidden `.name.converting` that is renamed in the end. `Conv.x(n)` = the conversion goes over format n. What it cannot do goes to `report.notes`; never guess. A line that is not understood stays as it was. Since 26.x one bad file stops the world from opening, and a function that spawns a loot table asking for killer/tool is refused as a whole.
- Recipes `crafting_special_*` in a namespace of the datapack crash 26.3+ ("duplicate value"): the converter leaves them out.
- The creators of registries (enchantment, dialog, biome...) need the world to be opened again; `usage()` says so. The villager of "every villager" trades only draws them when it opens its offers.
- `dptest.run(extra=...)`: a pair (command, regex) is asked again until the answer matches. Use it instead of a fixed pause.
- A dialog class cannot have methods called `fit` (EscDialog) or `done` (QDialog).
- Tests: `tests/test_v32.py`, `tests/test_ui_v32.py` (with `tests/fake_mc.py` as the server). Real servers: `tests/test_minecraft_more.py VERSIONS` (creators) and `tests/test_minecraft_convert.py OLD NEW` (an old datapack and the 3,500 official files of the old version), both with `IGORSBOX_TEST_EULA=1`.
- Run for real: creators in 1.20.1, 1.21.1, 1.21.8 and 26.4.1; converter in 13 pairs between 1.20.1 and 26.4.1; live test in 1.20.1, 1.21.1, 1.21.8 and 26.4.1. NOT tested: a player pressing the buttons of a dialog, trading or seeing the colours of a biome, "Enter the world" with the real game, Windows.

## 3.2.1
- **Patches (x.y.Z) have no name**, only the number, in the release title and in the README.
- New versions of Minecraft write `white-list=true` when `server.properties` does not say: always write that key (servers, live test, datapack test, server modpacks). Servers that already exist are never changed.
- `tests/test_minecraft_join.py VERSIONS` (real servers, `IGORSBOX_TEST_EULA=1`) knocks on the door like a player, in the live test and in a server made by the Server Manager. Run it when something about starting servers changes.

## 3.2.2
- 26.4 writes "System chat: " before "X joined the game" too: every regex on a server line has to accept it (`dplive.JOINED`, `ui_servers_extra.JOIN`, `lag`). `tests/fake_mc.py` writes it like that.
- `tests/test_minecraft_join.py` now goes all the way into the world and checks that the player becomes an operator.

## 3.3.0 - The World Update
- Logic without Qt: `nbt` (lossless: what is not changed comes out byte for byte; numbers keep their type), `world` (dimensions, players, chunks, lock), `worldfind`, `worldmap`, `worldedit`, `gamelang` (names from the translation of the game). Windows: `ui_worlds` (page 9) and `ui_worldmap` (the map widget).
- **Only `worldedit.commit()` and `undo()` write in a world.** They hold session.lock like the game, refuse when a file changed since it was read, copy the files to `DATA/world-edits` (10 per world), replace files whole, and put everything back if something fails. Never write in a world any other way.
- Before 1.16 the game does not hold session.lock: `used_by_java` looks in /proc, Linux only. On Windows a 1.8 to 1.15 world open in the game is NOT noticed.
- Where things are: game rules in `Data.GameRules` (texts) until 1.21.10, `Data.game_rules` (typed, snake_case) in 1.21.11, `data/minecraft/game_rules.dat` since 26.1. Since 26.1 also `world_clocks.dat`, `weather.dat`, `world_gen_settings.dat` (seed), `players/data/`, `dimensions/minecraft/overworld/`. `difficulty_settings` in level.dat. 26.4: block palettes are texts or `{id, properties}`, and a text in a mixed list comes as `{"": text}`; chunk `status` in lower case.
- Until 1.21 the owner of a world played alone is in level.dat AND in playerdata: `PlayerEdit` changes both. Since 26.1 level.dat only has `singleplayer_uuid`.
- A server writes its own name, mode and difficulty over the world: the page does not offer them there.
- Items: `count` since DataVersion 3837 (1.20.5), armour in `equipment` since 1.21.5. Trades and spawners look like items and are not (`NOT_ITEMS`).
- Map: tiles of 512 x 512 saved in `CACHE/world-maps`; change `worldmap.FORMAT` when they change. `assets/blockcolors.json` comes from `tools/block_colors.py` with client jars: run it again when new blocks come out.
- Tests: `tests/test_v33.py`, `tests/test_ui_v33.py` (needs `WORLDS`). Real servers, `IGORSBOX_TEST_EULA=1 CHECKER_HOME=folder`: `tests/world_maker.py OUT VERSIONS` makes worlds with known things inside, and `tests/test_minecraft_world.py OUT VERSIONS` edits them and asks the real Minecraft what it sees.
- Run for real in 1.8.9, 1.12.2, 1.16.5, 1.17.1, 1.20.1, 1.20.6, 1.21.8, 1.21.11, 26.1.2 and 26.4.1. NOT tested: a world played alone in the real game after an edit (only made by hand), worlds with many mods, Windows.

## 3.4.0 - One Click Away
- Logic without Qt: `advancements` (catalog from the game jar, datapacks, mods; progress of each player), `worldstats` (one shape for the statistics of every version, ranking, text for Discord), `feats` (achievements of the app). Windows: `ui_progress` (tabs 3 and 4 of Worlds, recap picture), `ui_feats`.
- The list of advancements is never shipped: it is read from `VERSIONS/<mc>/<mc>.jar`, the jar of the server, or a client jar downloaded to `CACHE/game-files` when the person clicks. Titles come from `gamelang.words`.
- Advancements: folder `advancement` since 1.21, `advancements` before, in `assets/` in 1.12. Since 26.1 the files of players are in `players/advancements` and `players/stats`. Until 1.11 the achievements are keys `achievement.*` of the statistics, and the list is in the language file. `requirements` = every group needs one of its criteria.
- Statistics: `play_one_minute` until 1.16 is in ticks, like `play_time`. Damage is in tenths of half a heart.
- Sending to Discord always shows the text and asks. The address of the webhook is never shown.
- `feats.mark(id)` is called where the thing happens, is cheap and never raises. `ui_feats.catch_up` marks in silence what was done before 3.4.0.
- **Bundles:** `tools/make_bundles.py` (called by make_release) makes the AppImage and the .exe from the last commit. Every part is pinned with SHA-256 in `tools/bundle/lock.json`; the kit stays in `~/.cache/igorsbox-build`. To update Python or PySide6 change the lock. Never put a build in /tmp: it has a quota.
- `app/bundle.txt` says which copy it is (`paths.BUNDLE`). `updates.method()` is `exe` or `appimage` there. The AppImage swaps its own file; the .exe closes the app, runs `/S /UPDATE`, waits up to a minute for the files and opens the app again.
- PySide6 wheels need glibc 2.34. Ubuntu does not bring libxcb-cursor: `app/xcb` has it and `start.py` loads what the system lacks. Never set LD_LIBRARY_PATH: the games would inherit it.
- The installer goes to the same folder as `windows/install.ps1` and replaces it (same entry in Settings → Apps). Uninstalling never deletes `%LOCALAPPDATA%\IgorsBox`.
- Tested: AppImage in a clean Ubuntu 22.04 (X11, bubblewrap); .exe in Wine (install, open every page, update while open, uninstall). NOT tested: the .exe on a real Windows, AppImage on Wayland and other distros, a real Discord channel.

## 3.5.0 - The Ultimate
- Logic without Qt: `modcheck` (reads fabric.mod.json / quilt.mod.json / mods.toml / neoforge.mods.toml and the jars inside, finds problems), `boost` (the performance pack and `repair`), `videoopts` (options.txt), `tune` (Java, memory, system), `papermode`, `official` (import from .minecraft), `nbtedit`. Windows: `ui_boost` (page 10, "Optimize", and the question before playing), `ui_nbt` (tab 5 of Worlds), `ui_official`.
- **The pack is a list of jobs, not of mods** (`boost.PARTS`): each part has the mods that do it, the preferred one first, and `install` takes the first with a version for that Minecraft and loader. Everything is downloaded to a hidden folder, checked by `modcheck` together with the mods of the person, and only then moved in. What conflicts is left out and told. New mods go in PARTS; check the licence and that it is on Modrinth.
- What was installed is in `<instance>/boost.json` (ids and part), so "Undo everything" never touches the mods of the person, and keeps what they need.
- `modcheck.problems`: only `stops=True` asks before playing. Unknown version text gives None = no opinion: never block a game for something not understood. Multi-loader jars are read as the family of the loader in use.
- `videoopts` only changes keys that exist in options.txt, because the names differ by version. Without the file the change waits (`video_wait`) for the second opening. Undo puts back only what is still as we left it.
- `tune.java_args`: since 26.x Mojang gives the arguments in `arguments["default-user-jvm"]`; the older ones get a short G1 list. Arguments of the person always win, and if they chose a garbage collector ours is left out.
- `tune.power_on/back` and `windows_apply/back` keep the old value in DATA (`power-before.json`, `windows-before.json`) and only put it back if nobody changed it since. Windows: only HKCU, never an administrator.
- `papermode` changes line by line (the comments stay), copies the files first and needs the server stopped. Keys checked in a real Paper 26.4.1.
- `nbtedit.File` finds the world of the file by itself and saves through `worldedit.commit`. A loose file gets a `.bak` next to it.
- Tests: `tests/test_v35.py`, `tests/test_ui_v35.py`.
- Run for real (hidden Weston screen with the GPU): the pack reaches the menu in Fabric 1.20.1, Forge 1.20.1, NeoForge 1.21.1 and 26.4.1, and plays a world in Fabric 26.4.1 (FPS 460 -> 739 mods -> 858 Balanced -> 1083 Most FPS). Real Paper 26.4.1 keeps every key of `papermode` and opens with the server arguments. A NeoForge dependency without `type` is required: authors do mark wrong versions on Modrinth, and `modcheck` is what catches them.
- "Window in the background" (Dynamic FPS) is off by default: without focus the game drops to 1 FPS even when visible, which is bad with tiling window managers.
- NOT tested: Windows (registry, power plan, priority), GameMode and two graphics cards (simulated only), a real .minecraft of the official launcher.
- **Quilt:** its version list comes out of order (it offered 0.24.0 of 2024 as the newest until 3.5.0): `sources.loader_versions` sorts it. Its jar says which Fabric Loader it stands for, and `boost.loader_version` reads that for `modcheck`. The pack opens in Quilt 0.30.2 with 1.21.1. On 2026-12-20 the site of Quilt had no 0.30.2 for 26.4.1 (404).

## 3.5.1
- `tune.soft_memory` + `java_args(..., max_mem)`: with ZGC (Mojang's default since 26.x) adds `-XX:SoftMaxHeapSize` = 3/8 of -Xmx (min 1024), unless the person wrote their own. Measured (26.4.1, Ultimate pack, 4096 MB, hidden screen): 3750 -> 1430-1548 MB peak, FPS the same (~855). 2048 MB soft gave ~1.9-2.3 GB.
- `tune` choice `unlock` ("FPS above the monitor", Linux only): `MESA_VK_WSI_PRESENT_MODE=mailbox` (26.x draws with Vulkan, through XWayland on compositors without fifo-v1, and stops at the monitor Hz), plus `vblank_mode=0` and `__GL_SYNC_TO_VBLANK=0` for OpenGL. Variables the person already set win. Turned on by creating an Ultimate (`ui_versions`) and by "Optimize everything".
- `installer.split_env`: `NAME=value` words in the Java fields go to `Plan.env` (Java took them as the main class and did not start); `ui.start_game` adds them to the environment and writes a line in the console.
- Tests: `tests/test_v351.py`. Tested for real: the environment variable unlocks 200 -> 700+ FPS in the user's PC; the soft limit with the real game. NOT tested: the unlock option through the real window of Igor's Box, Windows.

## 4.0.0 - A New Era
- Horizon left Igor's Box (`horizon_runtime.py`, `ui_horizon.py`, the button in Versions and the `horizon_path` setting are gone). Never delete a Horizon the person installed.
- **Fusion** = the user's fork of Horizon (`~/Projetos/fusion`, github.com/IgorOGamer1873/fusion, GPL 3.0). It has no launcher: Igor's Box is it. `fusion.py` (no Qt) + `ui_fusion.py` (FusionDialog), toolbar button "Fusion" right after "New instance", Ctrl+K entry.
- Flow: `install` (latest release, `*linux-x86_64.tar.gz` checked against `SHA256SUMS`, unpacked without links/absolute/`..`, swapped in whole), `prepare` (version json, client jar, libraries and assets of 26.4.1 the normal way + the server jar from Mojang, then `fusion-prepare --prepare --complete` with `JAVA_HOME` of Java 25; server.jar and `app/.local` removed after), `command`.
- **Account:** a Microsoft account is refreshed (`ensure_fresh` with Igor's Box's own client id) and sent as JSON on stdin (`--session-stdin`: name, uuid, access_token, user_type). Offline = `--name`. NEVER use, ship or ask for Horizon's Microsoft client id.
- Folders: `DATA/fusion/app`, `resources`, `game` (worlds, settings). `remove()` keeps `game`.
- Linux x86_64 only (`why_not`). The process is `win.fusion_proc`, separate from instances; `busy_with_games` counts it.
- Tests: the `fusion` step of `tests/test_ui_real.py` (fake release). Run for real: install from the real v0.1.0 release, prepare with the system JDK 25 (57 s) and with the JRE Igor's Box downloads (19 s), title screen offline and with a session on stdin (hidden screen). NOT tested: a real Microsoft account joining a server, Windows.
- Known old failure (also in 3.5.1): `test_ui_v30.py` step "search" (the anvil search).

## 4.1.1
- `ui_fusion.FCModsDialog` = `ModsDialog` for FC (a fake instance: mc 26.4.1, fabric, game_dir = FC mods folder, folder "."), Modrinth only (CurseForge later), `skip` = Fabric API's Modrinth id (`P7dR8mSH`) so it is never installed as a dependency. `server_side == "unsupported"` = client-only, marked.
- GitHub's API allows 60 questions an hour per address without an account, then answers 403. `core.limited(e)` + `core.github_latest(repo)` (github.com/REPO/releases/latest redirects to the tag; the tag page's `<title>Release NAME · …` is the title): `updates.latest` and `fusion.latest` use them when the API is limited; files come from `releases/download/TAG/NAME`. Tested for real with the limit at 0. Releases must keep the names `fusion-VERSION-linux-x86_64.tar.gz`, `SHA256SUMS` and the five Igor's Box packages.

## 4.1.0 - W Compatibility: FC (Fusion Compatibility)
- Released with Fusion 0.2.0. `fc.FUSION_NEEDED`: playing with mods updates an older Fusion first. Sources of FC Bridge in `tools/fcbridge`, of the test mod in `tools/fctest` (compiled against the 26.4.1 server, Fabric API and loader jars).
- 0.1: `fc.py` runs a hidden Fabric 26.4.1 server (127.0.0.1, offline mode, EULA asked first) with Fabric API and the person's mods; Fusion joins with `--server`; the server stops when Fusion closes and is saved when Igor's Box quits.
- 0.2: `assets/fc/fcbridge-0.2.0.jar` (source `tools/fcbridge`) reorders the mods' blocks (namespace, path) and items (full id) after vanilla with Fabric's `RemappableRegistry.remap(AUTHORITATIVE)` at SERVER_STARTING, and writes `fc-content.json`. `fc.make_content` makes one Fusion content mod per namespace (template = vanilla block with the same properties, nearest class; none -> stone + `state_properties` in Java order), jars staged in `game/jars/<sha512>.jar`, passed as `--dev-mod FOLDER`, with `FUSION_FC=1`.
- Fusion side (Fusion branch `fc`, `fusion_fc.rs`): `minecraft:register` lists the channels each side RECEIVES (the server lists `fabric:registry/sync/complete`); the answer must arrive before the pong of Fabric's ping. `fabric:registry/sync`: runs start at `last + delta`, last starting at 0 per registry; "" = minecraft.
- FC Bridge 0.2.1 (Biomes O' Plenty): Fusion's `sounds` is a vanilla BLOCK, so the bridge exports the vanilla block with the same sound set (`sound_set` keeps the set's name). Fusion's booleans must be `{"type":"boolean"}`. Fusion numbers a declared block's states by property name with each default first, Java in the property's own order: `default_state` is Java's first values (the server says the real state). A block whose template has no item (`template_item` air, e.g. a liquid on water) gets `"item": false` and its item is declared alone. One bad declaration stops the whole namespace from loading in Fusion.
- Fusion checks only blocks and items strictly; other registries it lacks (particles, fluids, entity types, block entities) are logged.
- BOP 26.3.0.0.33 (with GlitchCore, TerraBlender) for real: joined, 493 blocks and 498 items match, blocks/flowers/door/items drawn, a fresh lavender field looks right. Land generated before adding a mod keeps its old look. NOT tested: BOP boats/entities, particles, fluids (blood), biome colours of water/foliage, breaking and placing.
- FC 0.3 worlds (`fc.worlds`, `ui_fcworlds.py`): one folder per world in `fc/worlds`, settings in its `igorsbox-fc.json`; the server starts with `--universe <parent> --world <folder>` and `setup(port, world)` writes its mode, difficulty, hardcore, seed, type, structures. The world of 0.1/0.2 stays in `server/world` and is listed (never moved). On "joined", `on_join` sends `op`/`deop` and, once after an edit, `gamemode`. `delete_world` only takes folders of the list. 26.4 texts: `/time set` answers "Set minecraft:overworld to N tick(s)"; `time query daytime` is gone.
- Worlds tested for real: new world creative + flat + commands (op on join, the player's own `/time set` works), edited to survival without commands (deop, survival, the command refused), old world untouched.
- Tested for real (hidden screen): test mod 0.2 (gem, glow block, pillar registered out of order): no kick, Fusion says the 5 ids match, blocks and pillar axes drawn right, items with textures. Needs a Fusion with `fusion_fc.rs` (not in the 0.1.0 release). NOT tested: per-state light, blocks with no vanilla template, mod sounds/entities/block entities/screens, mods from other people.

## 4.2.0 - Rust & Coffee
- Released with Fusion 0.3.0 (the Java bridge) and FC 0.4.0. FC's version goes up only in Y until the user tests it and calls it 1.0.0.
- **Fusion instances** (`fusioninst.py`, no Qt): `DATA/fusion/instances/<id>/fusion-instance.json` + `game/`, `fc-mods/`, `fc-worlds/`. The program, resources and the FC server program stay shared.
  The first instance (`id "first"`, `legacy: true`) is a record only: it points at the folders of 4.0/4.1 (`fusion/game`, `fc/mods`, `fc/worlds`, `fc/server/world`), which never move. It is made the first time the list is read, if any of them exists; `fc` is on when there were FC mods or worlds.
  Unknown keys of the record are kept (`extra`). `delete` takes the old folders along for the first instance (after the person confirmed).
- `fc.select(inst)` points FC at an instance's mods, worlds and game folder (`fc.game_dir()` for the staged jars); `None` = the folders of 4.1. `fusion.command(acct, game_dir)`.
- UI: the launcher has sub-tabs **Minecraft** / **Fusion** (`win.game_tabs`); `ui_fusion.FusionPage` is made when its tab is first opened (no GitHub question at start-up). `FusionPanel` = the panel of the selected instance; `FusionInstanceDialog` = new/edit (name, FC, server memory). The toolbar button and Ctrl+K go to the tab (`win.open_fusion()` returns the page). FusionDialog is gone.
- On Windows (Fusion does not run there) the tab says why and lists nothing.
- Tested for real (`~/.cache/igorsbox-build/fc/e2e_inst.py`, hidden screen): an FC instance with only its own mod and world (joined, op, flat), a plain instance (title screen, own options.txt), the first instance's files byte for byte the same. NOT tested: the user's own data, clicking with a mouse, two Fusions at the same time (refused on purpose: one at a time).
- **Optimize the FC server** (instance option `boost`, off by default): `fc.BOOST` (Lithium, FerriteCore, ScalableLux from Modrinth) in `DATA/fusion/fc/boost` (shared, `boost.json` project -> file, None = no version), checked once a day, used offline; copied into the server after the person's mods, never into their folder; a mod the person already has is left out.
  Measured (`~/.cache/igorsbox-build/fc/bench_boost.py`, hidden screen, a player teleported 160 blocks every 2 s over new land, alternating runs): chunks reaching Fusion 3314 -> 5181 (+56%), land generated 75.8 -> 92.6 MB, FPS while flying 28.9 -> 26.3, tick 6.5 -> 6.7 ms. C2ME (alpha) on top added nothing (5187 chunks, FPS 24.5): left out.
- **Java mods** (instance option `java_mods`: `off` / `ahead` / `live`; jars in `<instance>/java-mods`): Fabric CLIENT mods run with Fusion's built-in `java_bridge` (Fusion branch `noite`, needs Fusion `javabridge.JAVA_NEEDED` = 0.3.0, not released). `javabridge.py` (no Qt) + the choice in `FusionInstanceDialog`, the "Java mods folder" link of the panel.
  Both modes put the mods on a **facade**: our own classes with Minecraft's names (`tools/javafacade`, built by `tools/javafacade/build.sh` into `assets/javabridge/facade-*.jar`; also stand-in mods for the Fabric API and SuperMartijn642's Config Lib, which keeps every setting's default). The real Fabric Loader 0.20.1 + Mixin run on it (`loader_libs`, 11 jars from Maven, sha1 pinned).
  `live`: writes `<instance>/java/jvm.args` (the Java machine's command, one argument per line); Fusion gets `FUSION_JAVA_JVM` + `FUSION_JAVA_LANG`, starts that Java with `-Dfusion.socket` and talks to it through a Unix socket.
  `ahead`: Fabric Loader with `-Dmixin.debug.export=true` (the mixed classes), the facade, the mods' classes and a `net.minecraft.fusion.Start` written as bytecode here (`start_class`: the person's Java is a JRE, no javac; straight code, class version 52; language lines in methods of 4000), then TeaVM 0.14.1 (19 jars from Maven, the smallest set that gives the same C), `patch_c` (WASI paths, 8-aligned array classes on wasm32), clang (system, with wasm32) with WASI's sysroot 35 (only the wasm32-wasip1 parts, ~58 MB). `<instance>/java/mods.wasm` is made again only when a mod, the facade or the language changes (`mods.stamp`); Fusion gets `FUSION_JAVA_MOD`. The module is made on the person's computer and never shared (a mod's licence may forbid it).
  The facade has: HUD text (Gui.render), item tooltips (Fabric API ItemTooltipCallback), Component with Minecraft's %s/%1$s rule, ChatFormatting, Identifier, ItemStack (item, count, damage, max damage), FabricLoader.isModLoaded, slf4j. A mod that needs more fails at the Fabric Loader or TeaVM step with the reason.
  Tested: `tests/test_javabridge.py` (the start class on a real Java with `-Xverify:all`, the C patch, the option, the folder, `env`), the step "fusion: Java mods" of `test_ui_real.py`. Run for real (hidden screen): Durability Tooltip 1.2.0 prepared by Igor's Box with its own JRE in both modes; the line "Durability: 1461 / 1561" appears under the game's lines in the inventory, identical in both. Measured (`~/.cache/igorsbox-build/fc/e2e_modes.py`, tooltip open): FPS 38.1 off, 38.6 ahead, 39.3 live (averages of 2-3 runs; the same within the noise); RAM Fusion 435 / 496 / 431 MB + Java 0 / 0 / 107 MB. First translation 17 s with downloads, then cached.
  NOT tested: other mods (each one needs its part of the facade), a person without clang (the message), the WASI download itself (the archives were copied from an earlier download of the same files), Windows (Fusion does not run there).
- Analysis of the night (not in the program): `~/.cache/igorsbox-build/modscan` (`scan.py`, `cover.py`), report in `~/.cache/igorsbox-build/relatorio-noite.md`.

## 4.3.0 - Coffee with Milk
- Released with Fusion 0.4.0 (`fc.FUSION_NEEDED` and `javabridge.JAVA_NEEDED` = 0.4.0) and FC 0.5.0 (FC Bridge 0.6.0, `assets/fc/fcbridge-0.6.0.jar`).
- FC Bridge writes `fc-menus.json` after the server starts (`fc.wait_menus`): `menus` (each mod menu's slots, made with a fake player, or through a mod block's block entity `MenuProvider`) and `entities` (id, category, size, living/mob/flying/swimming, max health, speed).
- `fc.menu_declaration` adds `screen.background` when the jar has `textures/gui/container/<name>.png` or `gui/<name>.png` at least as big as the panel. `fc.entity_declaration`: living mobs only, template by kind (parrot flying, drowned swimming, zombie monster, else wolf).
- GeckoLib mobs: `fc.geckolib_model` finds `<path>.geo.json` + `textures/entity/<path>.png` (+ `.animation.json`) in the mod's jar; `geo_part` turns Bedrock geometry into Fusion's model part (x mirrored, y down from 24, pivots relative, box UV like vanilla's ModelPart.Cube), `geo_animations` takes the `walk`/`idle` clips (keyframes, GeckoLib's `{"vector"}`, a small Molang: numbers, + - * /, sin/cos/abs, anim_time). Unknown Molang = that channel left out, never guessed. Fusion: `entity_type.model` {part, texture, animations}.
- Fusion also answers Fabric's mod protocol (`fabric:mod_protocol`) and reads `fabric-menu-api-v1:open_screen` as OpenScreen.
- Exports (`modpacks.export_mrpack`, `worldfiles.export_world`, `datapacks.export_zip`) go through `core.new_zip`: written to `NAME.part`, renamed when whole, removed on failure. `ui.err_text` explains a `BadZipFile`.
- Tested for real (hidden screen, scripts kept outside the repo): Traveler's Backpack joins; Farmer's Delight cooking pot opens with its texture; Untitled Duck Mod's duck and goose drawn with their model, texture and walk/idle. NOT tested: Traveler's Backpack and Waystones menus (not done), non-GeckoLib mobs' looks (a vanilla template), mobs flying/swimming/sitting animations, Molang beyond the small set, the user's own data.

## 4.3.1 and 4.3.2
- `skin3d.build_textures` flips bottom faces vertically: vanilla's ModelPart.Cube puts the top row of a bottom texture at the back of the box, `box_faces` starts at the front. Test in `tests/test_new1.py` (the SKIN3D step).
- `instances.list_instances` takes the id from the folder's name, not from `instance.json`: a folder renamed or copied by hand used to share the old folder with the original (seen with the user's data). `save()` then writes the folder's name as the id.
- Fusion 0.4.1 (2026-12-27): data pack dialogs work in Fusion's own worlds (no FC). No Igor's Box change: `fc.FUSION_NEEDED` stays 0.4.0 (FC worlds were fine), the Fusion tab's *Update* button offers 0.4.1.
