#!/usr/bin/env bash
# Installs or updates Igor's Box for the current user (no root needed).
# Updating never touches your worlds, instances, accounts or settings.  --no-deps-check skips the dependency test.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
share="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$share/igorsbox-app"
bin="$HOME/.local/bin"

if [ "$1" != "--no-deps-check" ] && ! python3 -c "import PySide6, requests, psutil, Xlib" 2>/dev/null; then
  echo "Missing dependencies. On Arch Linux run:  sudo pacman -S pyside6 python-requests python-psutil python-xlib"
  echo "Other distros: pip install --user PySide6 requests psutil python-xlib"
  exit 1
fi

version() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/igorsbox/__init__.py" 2>/dev/null; }
newv="$(version "$here")"
if [ -d "$dest/igorsbox" ]; then
  echo "Updating Igor's Box $(version "$dest") -> $newv (your worlds, accounts and settings are kept)"
else
  echo "Installing Igor's Box $newv"
fi

mkdir -p "$dest" "$bin" "$share/applications" "$share/icons/hicolor/scalable/apps"
# swap the program folder only after the new copy is complete, so a failed update never breaks the old version
rm -rf "$dest/igorsbox.new" "$dest/igorsbox.old"
cp -r "$here/igorsbox" "$dest/igorsbox.new"
find "$dest/igorsbox.new" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
[ -d "$dest/igorsbox" ] && mv "$dest/igorsbox" "$dest/igorsbox.old"
mv "$dest/igorsbox.new" "$dest/igorsbox"
rm -rf "$dest/igorsbox.old"
cp "$here/igorsbox/assets/igorsbox.svg" "$share/icons/hicolor/scalable/apps/igorsbox.svg"

cat > "$bin/igorsbox" <<LAUNCH
#!/usr/bin/env bash
cd "$dest" && exec python3 -m igorsbox "\$@"
LAUNCH
cp "$here/uninstall.sh" "$bin/igorsbox-uninstall"
cp "$here/update.sh" "$bin/igorsbox-update"
chmod +x "$bin/igorsbox" "$bin/igorsbox-uninstall" "$bin/igorsbox-update"

cat > "$share/applications/igorsbox.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Igor's Box
Comment=Minecraft tools and your games
Exec=$bin/igorsbox
Icon=igorsbox
Terminal=false
Categories=Game;
StartupWMClass=igorsbox
DESKTOP
rm -rf "$dest/minebox"  # name of this folder up to 2.8.0
update-desktop-database "$share/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$share/icons/hicolor" 2>/dev/null || true

echo "Igor's Box $newv is ready. Open it from your app menu, or run: igorsbox"
echo "Update later: igorsbox-update <new igorsbox.tar.gz>  (or Igor's Box home screen > Update from file)"
echo "Uninstall:    igorsbox-uninstall"
case ":$PATH:" in *":$bin:"*) ;; *) echo "Note: $bin is not in your PATH; use the app menu entry or add it." ;; esac
