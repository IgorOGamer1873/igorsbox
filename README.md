# Igor's Box

Minecraft Java toolbox for Linux and Windows (Python + PySide6). Sections: Launcher, Optimize, Servers, Worlds, Datapacks, Resource Packs, Calculators, Apps, Desper.

Site: https://igorogamer1873.github.io/igorsbox/

**The easy way (everything comes along, nothing else to install):** from the [latest release](https://github.com/IgorOGamer1873/igorsbox/releases/latest)
- **Windows 10/11:** download `IgorsBox-setup.exe` and double-click it. No administrator. It has no paid signature, so Windows may show a blue warning: *More info → Run anyway*.
- **Linux (Ubuntu 22.04, Debian 12, Fedora 36 or newer, 64-bit):** download `IgorsBox-x86_64.AppImage`, allow it to run (Properties → Executable, or `chmod +x`) and double-click it. It offers to enter the app menu.

Both update themselves from inside, and find the worlds and settings you already have.

**Arch Linux (pacman package):** extract the tar, then in the folder run `makepkg -si` (it pulls `pyside6`, `python-requests`, `python-psutil` and `python-xlib`).
Update = extract the new tar and run `makepkg -si` again. Remove = `sudo pacman -R igorsbox`.
**Any distro (no root):** `sudo pacman -S pyside6 python-requests python-psutil python-xlib` (or `pip install --user PySide6 requests psutil python-xlib`), then `./install.sh`
Update later (install.sh method): `igorsbox-update new-igorsbox.tar.gz` (add `--backup-worlds` to copy your worlds first), or Igor's Box home screen > Update from file
Uninstall: `igorsbox-uninstall` (see `--help`)
**Linux from the terminal (no root):**
```sh
curl -fL https://github.com/IgorOGamer1873/igorsbox/releases/latest/download/igorsbox.tar.gz | tar xz
./igorsbox/install.sh
```
**Windows from PowerShell:**
```powershell
cd $env:TEMP
irm https://github.com/IgorOGamer1873/igorsbox/releases/latest/download/igorsbox-windows.zip -OutFile igorsbox.zip
Expand-Archive igorsbox.zip igorsbox-new -Force
.\igorsbox-new\igorsbox\install.bat
```
**Windows by hand:** download `igorsbox-windows.zip` from the releases page, extract it and double-click `install.bat` (details in `windows/README.txt`). The new `.exe` installer was only tested in Wine so far, not on a real Windows PC.
Run without installing: `python3 -m igorsbox`

Your worlds, instances, accounts and settings live in `~/.local/share/igorsbox` and `~/.config/igorsbox`.
Installing or updating only replaces the program in `~/.local/share/igorsbox-app`, and `migrate.py` upgrades the data format
(with a small snapshot of settings and instance files in `~/.local/share/igorsbox/backups`) when a new version needs it.

Version lists are fetched live (Mojang, Prism meta, Fabric, Quilt, Forge, NeoForge), so new Minecraft versions appear without updating Igor's Box.
Datapack Editor suggestions (blocks, items, entities...) also come from the game's own data, so they follow new versions.
Microsoft sign-in: enter a short code on microsoft.com (automatic), or sign in on the Microsoft page and paste the address you land on. Offline accounts also work.

## Optimize
One button makes a Minecraft lighter: performance mods in the right version, balanced video settings, the memory it needs and the Java settings Mojang recommends.
It says what it will do before, what it did after, and *Undo everything* takes it back. Each part can also be used by itself. Before a game opens,
Igor's Box checks whether the mods work together, says what is wrong in plain words and offers to fix it.

## Fusion
**Fusion** is Minecraft Java Edition 26.4.1 rewritten in Rust ([IgorOGamer1873/fusion](https://github.com/IgorOGamer1873/fusion), GPL 3.0, a fork of Horizon).
It has no launcher of its own: the **Fusion** button next to *New instance* downloads it (checked against the release's `SHA256SUMS`), downloads Minecraft 26.4.1
from Mojang the usual way, lets Fusion's own tool turn those files into its resources (a few minutes, once per version), and starts it with the account chosen in Igor's Box.
No Minecraft file ever comes from Fusion's release. Linux x86_64 only for now.

**FC (Fusion Compatibility)** plays Fabric mods with Fusion: *Play with mods (FC)* runs a hidden Fabric server of 26.4.1 in your computer (127.0.0.1 only,
offline mode, the Minecraft EULA asked first) with Fabric API and the mods of the *FC mods folder*, and Fusion joins it. The mods run in Java on the server;
FC Bridge, a small server mod that comes with Igor's Box, puts their blocks and items in Fusion's order and describes them, and Igor's Box turns that into
Fusion content mods (textures, models and animations come from the mods' own jars). Worlds are chosen in a list, each with its own game mode, difficulty and commands. *Download mods* gets Fabric mods from Modrinth straight into the FC mods folder.
Works: mods that only the server needs, and blocks and items (tested with Biomes O' Plenty). Not yet: new mobs, chests and machines that draw things, mod screens,
particles, mod sounds and liquids. Needs Fusion 0.2.0 or newer (updated by itself).

**Fusion instances:** the launcher has a *Fusion* tab next to *Minecraft*. Each Fusion instance has its own worlds, settings and FC mods; the program of Fusion is downloaded once and shared.
*Optimize the FC server* (an option of the instance) puts Lithium, FerriteCore and ScalableLux in the hidden server, apart from your mods: new land reached Fusion 56% faster in our test.

**Java mods (client, experimental):** Fabric mods that only run in the client (HUD, tooltips) in the instance's *Java mods folder*, run together with Fusion. Two ways, chosen in the instance:
*In real time* (a Java machine runs the real Fabric Loader and Mixin next to the game, about 110 MB of memory more) or *Translate them ahead* (the mods are translated once into WebAssembly that Fusion runs itself; needs `clang`, downloads about 80 MB of tools the first time).
The translated mod is made in your computer and stays there. For now very few mods work: what the mods see is a small copy of Minecraft's classes that grows over time. Tested with Durability Tooltip. Needs Fusion 0.3.0.

## Datapack Editor
New datapacks get load/tick automatically (Ctrl+Shift+L adds them to any pack, using its namespace). Right-click a folder in the
file tree > New file here to create files inside it (or type `utils/my_function`). Press F1 for all keyboard shortcuts.
The command checker and suggestions use the official command tree of the datapack's Minecraft version, downloaded from the
Spyglass API / misode's mcmeta (with a saved copy for offline use); registries (blocks, items, entities...) come from the same place,
and JSON files (advancements, recipes, loot tables, tags) get suggestions too.
Rest the mouse on a word (or Ctrl+I) to read what it does, with an example. F2 renames a function, file or id everywhere it is used.
*Test → Live test* (Shift+F6) keeps a test world open and shows the errors of the real Minecraft each time you save. *Create* has forms for
recipes, loot tables, advancements, items, bosses, enchantments, villager trades, dialogs, structures and biomes.
*Tools → Convert to another version* takes an old datapack to a newer Minecraft, in a copy.

## Server Manager
Create Vanilla, Paper, Fabric, Forge or NeoForge servers, start/stop them with a live console, edit common settings and host
them on this computer. Datapacks from the Datapack Editor can be installed straight into a server's world (with an optional
/reload when it is running). Servers live in `~/.local/share/igorsbox/servers`. For players outside your network, the *playit*
tab gives the server a public address (see 3.0.0).

## Worlds
Every world of your instances and servers, from Minecraft 1.8 to the newest, in one page (or open the folder of any world).
*Find items* looks inside chests, shulker boxes, minecarts, mobs, players and ender chests, and only reads. *Map* draws what was already explored.
*Edit* changes game rules, time, weather, spawn and players, and the map can delete chunks so Minecraft makes them again. A world that is open in
the game is never changed, the files that change are copied first to `~/.local/share/igorsbox/world-edits` (the last 10 changes of each world), and *Undo a change* puts them back.

*Advancements* shows what each player did and what is missing in each one, also of datapacks and mods (and the achievements of 1.8 to 1.11). The list comes from the game
files on your computer. *Statistics* has the numbers Minecraft keeps, a ranking when more than one person played, and *Recap picture*, an image to send to friends.

## Not done yet
UPnP.

## Updates
Newest first. Click to open.

<details>
<summary><b>4.X.X</b></summary>

<details>
<summary><b>4.3.2</b></summary>

- **Instances renamed by hand:** an instance whose folder was renamed or copied in the file manager kept using the original's folder, so two instances shared the same mods and worlds. Each instance now uses its own folder. Nothing is moved or deleted.

</details>

<details>
<summary><b>4.3.1</b></summary>

- **Skin preview:** the underside of the head (and of the hands and feet) was drawn upside down in the 3D skin preview. It now matches the game.

</details>

<details>
<summary><b>4.3.0 - Coffee with Milk</b></summary>

- **Mods' mobs in Fusion (FC 0.5.0):** mobs of Fabric mods now exist in Fusion. Mobs made with GeckoLib are drawn with the mod's own model and texture and play its walk and idle animations (tested with Untitled Duck Mod); other mobs look like a similar vanilla mob for now.
- **Mods' menus:** blocks of mods with a menu open in Fusion, with the mod's own picture when it has one (tested with the cooking pot of Farmer's Delight). Mods that ask the client which version it has (like Traveler's Backpack) can now be joined.
- **Sounds, particles, fluids and light of mods:** mod blocks give the light of each state, and mods' sounds, particles and fluids work in Fusion (tested with the blood of Biomes O' Plenty).
- **Java mods:** they can draw icons and items on the HUD (tested with Crosshair Indicator), and one mod that fails no longer stops the others.
- **Export:** a modpack, world or datapack is written under a temporary name and only gets its real name when it is whole. Importing a half-written file gave "File is not a zip file"; now it says what happened.
- Needs Fusion 0.4.0, which Igor's Box downloads by itself.

</details>

<details>
<summary><b>4.2.0 - Rust & Coffee</b></summary>

- **Fusion tab with instances:** the launcher now has the tabs *Minecraft* and *Fusion*. Create as many Fusion instances as you want, each with its own worlds, settings and FC mods, like normal instances. What you had before 4.2.0 becomes the first instance, without moving any file.
- **Optimize the FC server:** an option of the instance that puts Lithium, FerriteCore and ScalableLux in the hidden server, never in your mods folder. Measured (a player flying over new land): chunks reaching Fusion 3314 → 5181 (more is better), FPS while flying 28.9 → 26.3 (more is better: Fusion has more to draw).
- **Java mods (experimental):** Fabric client mods run with Fusion, *in real time* (a Java machine next to the game) or *translated ahead* (into WebAssembly, needs `clang`). Only a few mods work for now; tested with Durability Tooltip, the same in both ways. Needs Fusion 0.3.0, which Igor's Box downloads by itself.
- **FC 0.4.0.**

</details>

<details>
<summary><b>4.1.1</b></summary>

- **Download mods for FC:** a *Download mods* button in the Fusion window searches Modrinth for Fabric mods of 26.4.1 and puts them in the FC mods folder, with what they need (Fabric API is left out: Igor's Box already puts its own in the server). Mods that only run in the client are marked. CurseForge comes later.
- **GitHub's limit:** without an account, GitHub's API answers only 60 questions an hour per internet connection, and after that it answered "403 Client Error" when looking for a new Igor's Box or Fusion. Now Igor's Box then asks github.com's normal pages, which have no such limit.
- *Open folder*, *FC mods folder* and *Remove Fusion* moved to the *More* menu of the Fusion window.

</details>

<details>
<summary><b>4.1.0 - W Compatibility</b></summary>

- **FC (Fusion Compatibility):** *Play with mods (FC)* in the Fusion window plays Fabric mods with Fusion. A hidden Fabric server runs the mods in this computer and Fusion joins it.
- **Blocks and items of mods:** textures, models, animated textures, states and light come over. Tested for real with Biomes O' Plenty (493 blocks and 498 items, its flowers and a freshly generated lavender field).
- **FC worlds:** a list to create, edit, play and delete worlds, each with its own game mode, difficulty, commands (you become an operator), and for a new world hardcore, seed, world type and structures. The FC world from before is kept and listed.
- FC needs Fusion 0.2.0, which Igor's Box downloads by itself before the first game with mods.
- Not yet: new mobs, chests and machines that draw things, mod screens, particles, sounds and liquids. Land generated before a mod was added keeps its old look.

</details>

<details>
<summary><b>4.0.0 - A New Era</b></summary>

- **Fusion:** a new button next to *New instance*. Fusion is Minecraft 26.4.1 rewritten in Rust (its own project, GPL 3.0). Igor's Box is its launcher: one click downloads it, prepares the game files and opens it.
- **Your account goes along:** Fusion plays with the account chosen in Igor's Box. A Microsoft account is passed to the game directly (no second sign-in inside Fusion); offline accounts also work.
- Measured in one PC (RX 570, 1080p, same world), Fusion against the official Horizon build: average FPS the same (748 vs 749, higher is better), 1% low 348 vs 311 (higher is better), world load 9.5 s vs 11.1 s (lower is better), memory 1023 MB vs 1084 MB (lower is better).
- **Horizon left Igor's Box:** the *Horizon…* window in Ready-made versions is gone. A Horizon launcher you installed stays where it is; Igor's Box only stopped opening it.
- Fusion keeps its worlds in its own folder. *Remove Fusion* takes away the program and its prepared files, never the worlds.

</details>

</details>

<details>
<summary><b>3.X.X</b></summary>

<details>
<summary><b>3.5.1</b></summary>

- **Ultimate, faster than before:** Java now keeps its memory low (ZGC tries to stay under about 3/8 of the memory you give it, and still goes past when the game needs). Measured in one PC (RX 570, 1080p, Minecraft 26.4.1, same world and video settings): the peak of memory went from 3.8 GB to 1.5 GB with the same FPS (about 855).
- **FPS above the monitor** (Optimize → This computer, Linux): the game could stop at the Hz of the monitor even with VSync off. Now it goes further, without tearing the picture. It is for every instance, and it turns on by itself with the Ultimate and with *Optimize everything*.
- Fixed: writing something like `vblank_mode=0` in the Java arguments made the game not open. Now `NAME=value` is used as an environment variable, and the console says so.

</details>

<details>
<summary><b>3.5.0 - The Ultimate</b></summary>

Features focused on performance, and a few more.
- **Optimize**, a new page: choose a Minecraft and press one button. It installs the performance mods that exist for that version (Fabric, Quilt, Forge and NeoForge, from Modrinth), in versions that go along with each other and with your own mods. What has no version yet is left out, and you are told. Measured once in one PC (RX 570, 1080p, Minecraft 26.4.1 with Fabric, a village with many chests and animals): about 460 FPS before, 739 with the mods, 858 with *Balanced* and 1083 with *Most FPS*. Yours will be different. Shader support and very distant terrain are there too, off until you tick them.
- **Video settings** in two levels, *Balanced* and *Most FPS*, with a way back to yours.
- **Memory and Java:** suggests the right amount of memory for the number of mods and for your PC, and opens the game with the Java settings Mojang recommends for each version (Settings → Java turns it off).
- **This computer** (optional): the strong graphics card in laptops with two, full power while you play, and on Windows no background recording and Minecraft first. Nothing needs an administrator, and it goes back afterwards.
- **Do the mods work together?** Before opening, Igor's Box looks for missing, repeated, damaged, wrong-version and conflicting mods, and can fix them. It only turns mods off, it never deletes them. *Play anyway* is always there.
- **Ultimate** in *Ready-made versions*: the newest Minecraft with all of this already done.
- **Servers:** performance mods for Fabric, Forge and NeoForge (players install nothing), Java settings made for servers, and *Like vanilla* for Paper, which gives back TNT duplicators, big farms and other machines Paper turns off.
- **NBT**, a new tab in Worlds: open, search and change any value of the files of a world, with a copy before and undo. Loose `.nbt` and `.dat` files too.
- **Bring from the official launcher:** your profiles, worlds and mods from `.minecraft`, as copies.
- Fixed: Quilt instances were created with an old loader from 2024 instead of the newest one.

</details>

<details>
<summary><b>3.4.0 - One Click Away</b></summary>

- **Installers that bring everything:** `IgorsBox-setup.exe` for Windows and `IgorsBox-x86_64.AppImage` for Linux. No Python, no terminal, no administrator. They update themselves, and use the worlds, accounts and settings you already have. On Windows it replaces the copy installed by script.
- **Advancements:** two new tabs in Worlds. See the advancements of each player, how far each one is and exactly what is missing, like the biomes of *Adventuring Time*. Datapacks and mods are included, and so are the old achievements of 1.8 to 1.11.
- **Statistics:** time played, blocks mined, mobs, deaths, distance by each way of travelling and more, for every version since 1.8.
- **Ranking:** when more than one person played, who played, mined, died and walked the most. On a server you can send it to your Discord channel; it always shows the message and asks first.
- **Recap picture:** an image with the map and the numbers of the world, or of one player, to save or copy.
- **Achievements of Igor's Box:** 18 of them, just for fun. They stay on your computer and can be turned off in Settings → Advanced.

</details>

<details>
<summary><b>3.3.0 - The World Update</b></summary>

- **New page: Worlds.** All the worlds of your instances and servers together, also reachable from the Worlds tab of an instance, from *More* in a server and from Ctrl+K.
- **Find items:** type "diamond" (or the name in your language, or the name you gave it in an anvil) and see how many there are and where: chests, barrels, shulker boxes inside chests, bundles, minecarts, mobs, players and ender chests, in every dimension. Copy a `/tp` to get there or see the places on the map. With the search empty it lists everything in the world. It also says how many chests of structures nobody has opened yet.
- **Map:** the world from above with zoom, without opening the game. The mouse shows the block, the height and the coordinates; spawn, players and what you searched for are marked. In the Nether it looks under the roof.
- **Edit:** game rules with an explanation of each one, difficulty, time, weather, spawn, name, cheats, and the health, food, XP, mode, position, inventory and ender chest of each player.
- **Delete chunks:** choose them on the map and Minecraft makes them again, new, the next time somebody goes there.
- **Careful with your worlds:** it refuses to write while the world is open in the game or in a server, shows the list of changes before saving, copies the files first and has *Undo a change*.
- Works with worlds from 1.8 to 26.4, which keep these things in four different ways.
- Fixed: the seed and hardcore of 26.1+ worlds did not show up in the instance.

</details>

<details>
<summary><b>3.2.2</b></summary>

- Fixed: in Minecraft 26.4 whoever entered the world of the live test did not become an operator, so no command worked. *Run this function* also did not run as the player.

</details>

<details>
<summary><b>3.2.1</b></summary>

- Fixed: nobody could enter the world of the live test in new versions of Minecraft ("You are not white-listed on this server!").
- Fixed: new servers came with the whitelist on, because new versions of Minecraft turn it on by themselves. Now it starts off, and you can turn it on in the server's Settings. Servers you already have are not changed.

</details>

<details>
<summary><b>3.2.0 - More for Datapacks!</b></summary>

- **Explanations under the mouse:** rest the mouse on a command, selector, component, enchantment, effect, gamerule or JSON key (or press Ctrl+I) to read what it does, with an example that works in the version of the datapack. On a function of yours it shows its first comment and who calls it. It can be turned off in Settings.
- **Real rename (F2):** functions, loot tables, tags, folders and the whole namespace change name together with every place that uses them. It shows the list first; what it is not sure about comes unticked, and the state before goes to the History.
- **Live test (Shift+F6):** a test world stays open while you work. Each save goes there and reloads by itself, and the errors of Minecraft show up on the right line of the editor. Enter the world with one button, or run the open function from there. It only listens on this computer and needs your agreement to the Minecraft EULA.
- **Five new creators:** enchantments (1.21+), villager trades (a merchant of yours from 1.20.5, or every villager of a profession from 26.1), dialogs with buttons that also work for players who are not operators (1.21.6+), structures from your own `.nbt` files, and biomes, with an optional world made only of them.
- **Version converter** (Tools → Convert to another version): rewrites the commands, recipes, loot tables, advancements, conditions and item data of an old datapack for a newer Minecraft, in a copy. The original does not change. In the end it lists what changed and what still needs your hand. World generation, enchantments and dialogs are only copied.
- The bar of the editor fits in the window again: new/open are in the *Datapack* button, and the two tests in *Test* (*Test once* is still F6).
- Fixed: the datapack test complained about text displays that were right. Two open copies of Igor's Box could spoil each other's saved game data.

</details>

<details>
<summary><b>3.1.0 - Server and Friends</b></summary>

- **Invite friends** (button in the server): a code or a `.mrpack` file with the right Minecraft, the mods players need and the address, filled in with the playit one. The friend imports it and *Play* goes straight into the server.
- **Instances by code:** Launcher → *Share by code…* makes a short text with the version and the mods, resource packs and shaders that are on Modrinth; *Import → From a code…* shows what is inside before downloading. Worlds and settings never go in.
- **Tasks:** restart, back up, write in the chat, run a command, start or stop the server at a time of the day or every so often. Players are warned 5 minutes and 1 minute before a restart. They only run while Igor's Box is open.
- **Performance:** says in words if the server has lag, with TPS, memory and players over time.
- **Discord notices (optional, off by default):** a message in your channel when the server turns on, stops or somebody joins, through a webhook you make. No bot.
- A `.mrpack` can be dropped on the window. Backups with the server on wait for Minecraft to finish saving. A failed import no longer leaves half an instance behind.
- Fixed: the server output was read in pieces, and sometimes a line (like somebody joining) was not recognised. A chat message could also pretend that a player had joined.

</details>

<details>
<summary><b>3.0.0 - Officially Igor's Box</b></summary>

- **New interface:** a Home that shows the first steps and then what you were playing, a side menu in groups, one family of icons, screens that explain what to do when they are empty, and short forms with the rest under *More options*.
- **Search everything with `Ctrl+K`:** pages, instances, worlds, servers, calculators and settings.
- **Launcher:** click an instance to see its panel with Play, Mods, Worlds, Screenshots and more. A frozen game can be closed there.
- **Every window redone:** each one says what it is for, buttons have icons, rare actions moved to a *More* menu, and empty lists tell what to do. Instances and servers have a side menu, server settings are grouped, and the mod search shows the picture of each mod.
- **Games has its own page** in the side menu, under Launcher (it was a tab of Apps).
- The program folder is now called `igorsbox` everywhere; servers made before are converted on the first start.
- **playit.gg in the Server Manager:** connect once in the browser, and each server you share gets an address that works on the internet. It turns on and off with the server. The *playit* tab shows the address, connections, traffic, log and all addresses of the PC.
  Igor's Box downloads the official playit program (checked by sha256) the first time. playit.gg is a service of another company, with its own [terms](https://playit.gg/terms); Igor's Box is not affiliated with it.
- Icons by [Lucide](https://lucide.dev) (ISC licence, in `igorsbox/assets/icons/LICENSE`).

</details>

</details>

<details>
<summary><b>2.X.X</b></summary>

<details>
<summary><b>2.8.0</b></summary>

- **Resource Pack Editor** (under Datapack Editor): change textures (with a small pixel editor), sounds and texts, give items a second look with their own `/give` command, check for mistakes,
  install into an instance or export a `.zip`. The original files come from your own copy of Minecraft. Sounds that are not `.ogg` need `ffmpeg`.
- **Calculators**: Nether coordinates, cheapest anvil order, experience, circles and spheres layer by layer, stacks and chests.
- **Datapack history** (Tools, `Ctrl+Alt+H`): save versions by hand, or turn on automatic ones; see what changed and go back. **Datapack map** (`Ctrl+Alt+M`): who calls whom, unused and missing functions.
- **Mod profiles** that you create, and **Find the guilty mod**, which tests half of the mods at a time. Do not open an important world during that search.
- **Cleanup** (Launcher): shows what takes space and deletes only what you tick.
- **Mod updates** also check CurseForge when there is a key in Settings. Fixed: an update with the same file name as the old one was not installed.

</details>

<details>
<summary><b>2.7.1</b></summary>

- CurseForge: the window now says whether the key is missing, refused, or right but not accepted by CurseForge's search yet (that can happen with a new key). Before, it asked for a key even when there was one.
- CurseForge: search for a number to find a project by its **Project ID** (shown on the mod's page). It works even while the search is closed.

</details>

<details>
<summary><b>2.7.0</b></summary>

- **More versions:** NeoForge for Minecraft 1.20.1 (it also runs Forge 1.20.1 mods), and **Legacy Fabric** for 1.3 to 1.13, in instances and servers.
- **CurseForge** next to Modrinth in the download window: mods, resource packs and shaders, with the required mods. It needs your own free API key
  ([console.curseforge.com](https://console.curseforge.com/)) in Settings → Advanced; CurseForge forbids sharing keys. When an author only allows downloading on the site, Igor's Box opens the page instead.
- **Fixed: old Forge.** Forge 1.6 to 1.12.2 could not be installed at all. Forge up to 1.5.2 is no longer offered (no installer, or it ignores the instance folder).
- **Fixed: Forge servers up to 1.16.5 were started as plain Minecraft, without loading the mods.** Servers you already have are repaired the next time you start them: make a backup of the world first.

</details>

<details>
<summary><b>2.6.1</b></summary>

- **Change the version of an instance:** right-click it → *Change version…* (also in its Settings tab). Pick any Minecraft version and loader; it shows which mods
  will be updated, which already work and which do not exist for it, then asks whether to change **with or without a backup**. If something fails the instance stays as it was.
- *Go back to a previous version…* restores a backup (version, worlds, mods, settings); what is there now is saved first. Backups are in the instance's `version-backups` folder.
- **More shortcuts in the Datapack Editor:** Ctrl+P open a file by name, F12 go to the function/loot table/recipe under the cursor, F8 / Shift+F8 next/previous problem,
  Ctrl+Shift+T reopen a closed tab, Alt+1…5 create recipe/loot table/advancement/item/boss, Ctrl+Shift+D new datapack, Ctrl+Shift+R show folder, Ctrl++ / Ctrl+- / Ctrl+0 text size. F1 lists all.
- Fixed: Ctrl+S, Ctrl+N, F5, F6 and Ctrl+Shift+I did nothing while typing in the Datapack Editor, and Ctrl+N, F5 and Shift+F5 did nothing in the server list.
- Fixed: the Delete key in the file list did nothing in Portuguese; shortcuts stopped working after closing a tab with Ctrl+W.

</details>

<details>
<summary><b>2.6.0</b></summary>

- **The Datapack Editor's checker reads inside the arguments now:** selectors, item components, block states, NBT, text
  components, particles, ranges, coordinates and macro lines, with the rules of the datapack's own version. It also says what
  Minecraft ignores in silence (like `clickEvent` since 1.21.5). Recipes, advancements, loot tables, predicates, item modifiers
  and tags are checked while you type. Messages are translated.
- **Colour tool** (Tools → Colours, Ctrl+Alt+C): HEX for `color:`, the number for leather armour (`dyed_color`), a ready `give`
  command, survival dye mixing and gradient text. With the cursor on a colour, Insert replaces it.
- Fixes: packs with more than 800 functions showed existing functions as missing; the tellraw generator wrote click/hover events
  that 1.21.5+ ignores, and now takes HEX colours; “kill a mob” advancements created for 26.2 did not load; problems in multi-line commands are shown on the right line.

</details>

<details>
<summary><b>2.5.1</b></summary>

The New Folder button is back on the Datapack Editor toolbar (2.5.0 had moved it into the Tools menu).

</details>

<details>
<summary><b>2.5.0</b></summary>

- **New version notice.** At startup the app asks GitHub for the newest release and offers to update (checksum verified; nothing is installed without asking; can be turned off in Settings → Network and privacy). pacman installs get the command to run.
- **Crash explainer.** When the game closes with an error, the app says in plain words what probably happened (missing or wrong mod, wrong Java, memory, video driver…). "Explain this log" does the same for old logs.
- **World backups** (off by default): before each launch, changed worlds are copied and only the last N are kept. Settings → Backups; restore in instance → Worlds → Backups. The replaced world is kept aside.
- **Datapack Editor → Create:** forms for recipes, loot tables, advancements, items and bosses (items and bosses need 1.20.5+).
- **Datapack Editor → Test (F6):** runs the datapack in a temporary vanilla server on this computer and shows what Minecraft complained about. Needs your agreement to the Minecraft EULA. No player joins, so player-only parts are not exercised.
- **Server → Modpack:** export a `.mrpack` for friends (server-only mods left out, config only if you ask) or create a server from a `.mrpack` (no Quilt).
- **Server → Version:** change the Minecraft version with a full backup, mod check and automatic rollback; "Go back to a previous version" undoes it later. Backups in `version-backups/` are never deleted by the app.
- **Diary** (instances and servers): play time, deaths, blocks, advancements and play sessions. **Gallery:** screenshots of every instance, by world and date.
- Fixes: the command checker rejected every command after `execute … run`, did not understand the 26.4 command data, and new datapacks for format 82+ now use `min_format`/`max_format`.

</details>

<details>
<summary><b>2.4.0</b></summary>

Skins window: 3D preview (drag to rotate, scroll to zoom, double-click to reset, Spin and Walk options). Drawn in software with QPainter, so it needs no OpenGL. Supports classic/slim arms, 64x32 skins and the overlay layers (hat, jacket, sleeves, pants).

</details>

<details>
<summary><b>2.3.3</b></summary>

Fixes Forge/NeoForge instances that crashed at start with `Module minecraft contains package com.mojang.blaze3d.platform` (the vanilla client jar was loaded as a second module). Java choice: each game now gets exactly the Java it asks for (17 for 1.20.1) and Igor's Box downloads it when missing, instead of using any newer Java it finds (Forge 1.20.1 on Java 25 is not safe).

</details>

<details>
<summary><b>2.3.2</b></summary>

Apps tab: favorites, hide/unhide, details, launch options (extra arguments and environment variables per app) and Uninstall. Flatpak and Igor's Box AppImages are removed for real (after confirmation); your own menu entries only lose the entry; system packages only show the command to run, nothing is removed for you; on Windows it opens Settings → Apps.

</details>

<details>
<summary><b>2.3.1</b></summary>

Apps can now run **inside** Igor's Box (their window is placed in the Running tab). Needs X11 or XWayland: Settings → Window → X11 mode on Wayland (or the app offers to turn it on). `Run command with output` keeps the old behaviour. Windows: not available yet.

</details>

<details>
<summary><b>2.3.0</b></summary>

Apps tab (replaces the Games entry; Games is inside it): open any program, run it inside Igor's Box with its output, install AppImage / Flatpak / .exe. Optional: `fuse2` (AppImages), `flatpak`, `wine` or `umu-launcher`.

</details>

<details>
<summary><b>2.1.0</b></summary>

English and Portuguese (Brasil) for the whole app (Settings → Language, applied after restart; first run follows the system language). New Home tagline.

</details>

<details>
<summary><b>2.0.0</b></summary>

- **New name and logo, red accent.** People who had the old green accent get red once; other accents stay.
- **Games tab.** Lists your installed Steam games (read from Steam's own files, opened through Steam; no login, no downloads) and lets you add local games. Local Windows programs on Linux run through umu-launcher (Proton) or Wine if installed (experimental, only the command is built). Play time is tracked for local games.
- Not tested for real: Steam/Proton/Wine launching, Windows scripts, makepkg, the real network.

</details>

</details>

<details>
<summary><b>1.X.X</b></summary>

<details>
<summary><b>1.9.0: Horizon manager</b></summary>

Versions → **Horizon…** detects an already installed Horizon launcher (saved path, PATH, usual folders) or downloads the official one, lists installed builds and instances (the launcher's own output), installs/removes builds and creates instances through its commands. "Remove launcher from Igor's Box" deletes only the launcher Igor's Box downloaded; an existing install is never deleted. Horizon's own data (builds, worlds) stays unless you remove builds first. Untested against the real Horizon.

</details>

<details>
<summary><b>1.8.0: Horizon launcher download</b></summary>

Ready-made versions can download the **official Horizon launcher** from GitHub (checked against the release's `SHA256SUMS`) into Igor's Box's own folder, install a game build with `horizon-launcher install latest`, and start it with `horizon-launcher play`. It also sets documented launcher settings (prune old versions, keep 2, minimize while playing). Igor's Box never downloads Horizon game builds itself and does not touch Horizon's signing/account checks. Horizon still needs your own Minecraft 26.3 copy and Microsoft account (set up once in Horizon's window). Linux x86-64 / Windows x64 only. The Ed25519 signature on `SHA256SUMS` is not verified by Igor's Box. Untested against the real Horizon.

</details>

<details>
<summary><b>1.7: Transfer</b></summary>

Toolbar > **Transfer** copies worlds, mods/plugins, resource packs, shaders and settings (options.txt, servers.dat) between any instance and
any server, both directions. It only copies: the source is never changed. Before a world goes to another version it compares versions and
warns when the world is newer than the destination (older versions can refuse or corrupt it). Sending a world to a server keeps the server's
old world next to it. Server (Paper) worlds bring their Nether/End folders along when they go to an instance. The destination server must be stopped.

</details>

<details>
<summary><b>1.6: Ready-made versions (Minecraft 26.3 only for now)</b></summary>

Toolbar > **Versions** creates ready-made instances. The first preset is *Fabric + Rust boost*: Fabric 26.3 plus Fabric API, Sodium, Lithium,
FerriteCore, Ferrite (native Rust for tick math) and Oxidizium (native Rust replacement of the vanilla math class), all fetched live from Modrinth. A part that has no
build for 26.3 is skipped and reported. Oxidizium adds its required JVM flags to the instance automatically.
The Horizon launcher (a separate Minecraft rewrite in Rust, 26.3 only, own .hmod mods, no Fabric) can be started from that window,
but Igor's Box cannot control it. mcRust is not installed automatically (restrictive licence, no Modrinth page, version 0.1.0).

</details>

<details>
<summary><b>1.5</b></summary>

- **Instance window** (select an instance and press *Manage*, or right-click > Manage…): tabs for Mods, Resource packs,
  Shader packs, Worlds, Screenshots, Log, Notes and Settings. Drag mods, packs, shaders or world .zip files onto the window (or use
  *Add files…*), enable/disable with the checkbox, remove, check Modrinth for mod updates, play a world directly.
- **Logs:** coloured levels, Debug/Info/Warn/Error filters, search, wrap, copy, save, upload to mclo.gs (always asks first), old logs and
  crash reports, plus the console output of the last launch. A crash dialog appears when the game exits with an error.
- **Import / export:** Modrinth modpacks (.mrpack) in and out, Prism/MultiMC instances in. Duplicate, groups, icons, notes, play time.
- **Settings** for everything (Ctrl+,): theme (dark/light) and accent colour, Java/memory, window size, launch behaviour, proxy,
  editor, server defaults, tray icon. Every instance can override Java, memory, window size, JVM/game arguments and auto-join a server.
- **Datapack Editor:** search/replace across the datapack (Ctrl+Alt+F), tellraw/title generator (Ctrl+Alt+T), optional pack.png on export.
- **Server Manager:** backups (manual, on stop, restore), auto-restart after a crash, players tab (op/kick/ban/whitelist through server
  commands), mods/plugins tab with Modrinth, import an existing server folder, memory use in the status line.
- Home screen shows your recent worlds: double-click one to launch straight into it.

</details>

</details>

## License
GPL-3.0-or-later, see `LICENSE`. Unofficial project, not affiliated with Mojang or Microsoft.
