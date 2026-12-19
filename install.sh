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

version() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/minebox/__init__.py" 2>/dev/null; }
newv="$(version "$here")"
if [ -d "$dest/minebox" ]; then
  echo "Updating Igor's Box $(version "$dest") -> $newv (your worlds, accounts and settings are kept)"
else
  echo "Installing Igor's Box $newv"
fi

mkdir -p "$dest" "$bin" "$share/applications" "$share/icons/hicolor/scalable/apps"
# swap the program folder only after the new copy is complete, so a failed update never breaks the old version
rm -rf "$dest/minebox.new" "$dest/minebox.old"
cp -r "$here/minebox" "$dest/minebox.new"
find "$dest/minebox.new" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
[ -d "$dest/minebox" ] && mv "$dest/minebox" "$dest/minebox.old"
mv "$dest/minebox.new" "$dest/minebox"
rm -rf "$dest/minebox.old"
cp "$here/minebox/assets/igorsbox.svg" "$share/icons/hicolor/scalable/apps/igorsbox.svg"

cat > "$bin/igorsbox" <<LAUNCH
#!/usr/bin/env bash
cd "$dest" && exec python3 -m minebox "\$@"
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
# Igor's Box replaces MineBox: remove the old program files (your data in ~/.local/share/minebox is NOT touched;
# the app offers to move or copy it on first start)
rm -rf "$share/minebox-app" "$bin/minebox" "$bin/minebox-update" "$bin/minebox-uninstall" \
  "$share/applications/minebox.desktop" "$share/icons/hicolor/scalable/apps/minebox.svg"
update-desktop-database "$share/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$share/icons/hicolor" 2>/dev/null || true

echo "Igor's Box $newv is ready. Open it from your app menu, or run: igorsbox"
echo "Update later: igorsbox-update <new igorsbox.tar.gz>  (or Igor's Box home screen > Update from file)"
echo "Uninstall:    igorsbox-uninstall"
case ":$PATH:" in *":$bin:"*) ;; *) echo "Note: $bin is not in your PATH; use the app menu entry or add it." ;; esac
