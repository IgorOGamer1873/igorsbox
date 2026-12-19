Igor's Box for Windows
===================

Minecraft Java toolbox: Launcher, Datapack Editor and Server Manager.

INSTALL
  1. Extract this .zip anywhere (for example your Downloads folder).
  2. Double-click install.bat
     - It needs Python 3.10 or newer. If you do not have it, the installer offers to install it with winget,
       or opens python.org (tick "Add python.exe to PATH" there).
     - It creates a private Python environment and installs PySide6, requests and psutil (needs internet, a few minutes).
     - No administrator rights are needed. Igor's Box goes to %LOCALAPPDATA%\Programs\IgorsBox
  3. Open Igor's Box from the Start menu (and the desktop shortcut, if you chose one).

UPDATE (keeps your worlds, instances, servers, accounts and settings)
  - Double-click update.bat in the install folder, or drag the new .zip onto update.bat
  - Or: run install.bat from the new package (it detects the existing install and only replaces the program)
  - Or: Igor's Box home screen > "Update from file..."
  - update.bat accepts -BackupWorlds to copy your worlds to your user folder first.

UNINSTALL
  - Settings > Apps > Igor's Box > Uninstall, or run uninstall.bat
  - It asks what to do with your data (worlds, instances, servers, accounts). Options: -KeepData, -Purge, -Backup, -Yes, -DryRun

WHERE THINGS ARE
  Program:  %LOCALAPPDATA%\Programs\IgorsBox
  Data:     %LOCALAPPDATA%\IgorsBox\data      (instances, servers, Java, skins)
  Settings: %LOCALAPPDATA%\IgorsBox\config     (settings and accounts)

IF SOMETHING GOES WRONG
  - Run igorsbox-console.bat (in the install folder): it opens Igor's Box with a window that shows any error.
  - Errors are also saved in %LOCALAPPDATA%\IgorsBox\data\igorsbox.log
  - If PySide6 complains about a missing DLL, install the "Microsoft Visual C++ Redistributable" (x64) and try again.

NEW IN 1.5
  Instance window (Manage) with Mods / Resource packs / Shader packs / Worlds / Screenshots / Log / Notes / Settings, drag and drop
  files onto it, Modrinth mod updates, log viewer with filters and crash dialog, .mrpack import/export, Prism import, light theme,
  full Settings (Ctrl+,), backups / players / plugins in the Server Manager, search and tellraw in the Datapack Editor.
  Not tested on real Windows yet: only simulated on Linux with the Windows code paths switched on.


Coming from MineBox? Run install.bat again: it replaces the old program. On the first start, Igor's Box offers to move or copy your old data
(%LOCALAPPDATA%\MineBox) so your instances, worlds, servers and accounts come with you.
