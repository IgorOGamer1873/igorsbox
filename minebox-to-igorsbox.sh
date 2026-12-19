#!/usr/bin/env bash
# Moves an existing MineBox install over to Igor's Box: installs the new program, removes the old MineBox
# program files and moves (or copies) your data, fixing the paths stored inside your instances and settings.
# Run it from the extracted Igor's Box folder:   ./minebox-to-igorsbox.sh [--move | --copy] [--yes] [--no-deps-check]
#   --move   rename your old data folders (default when you answer yes; nothing is left behind)
#   --copy   keep the old MineBox data as well (needs free disk space)
set -e
here="$(cd "$(dirname "$0")" && pwd)"
share="${XDG_DATA_HOME:-$HOME/.local/share}"
cfgh="${XDG_CONFIG_HOME:-$HOME/.config}"
cacheh="${XDG_CACHE_HOME:-$HOME/.cache}"
mode=""; yes=0; fwd=""
for a in "$@"; do
  case "$a" in
    --move) mode=move ;; --copy) mode=copy ;; -y|--yes) yes=1 ;; --no-deps-check) fwd="--no-deps-check" ;;
    -h|--help) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $a (try --help)"; exit 2 ;;
  esac
done
ask() { local r; read -r -p "$1 " r || r=""; r="${r:-$2}"; [[ "$r" =~ ^[Yy] ]]; }
[ -f "$here/install.sh" ] && [ -f "$here/minebox/rebrand.py" ] || { echo "Run this from the extracted Igor's Box folder (install.sh and minebox/ must be next to it)."; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is needed."; exit 1; }

# 1. nothing may be running while folders are renamed
if command -v pgrep >/dev/null 2>&1 && pids="$(pgrep -f 'python[0-9.]* -m minebox' 2>/dev/null)" && [ -n "$pids" ]; then
  if [ "$yes" = 1 ] || ask "MineBox/Igor's Box is running. Close it now? [Y/n]" y; then
    kill $pids 2>/dev/null || true; sleep 2
  else
    echo "Close it first, then run this again."; exit 1
  fi
fi

# 2. what is there to bring over?
old_data="$share/minebox"; old_cfg="$cfgh/minebox"; old_cache="$cacheh/minebox"
if [ -d "$old_data" ] || [ -d "$old_cfg" ]; then
  worlds=0
  [ -d "$old_data/instances" ] && worlds="$(find "$old_data/instances" -mindepth 4 -maxdepth 4 -type d -path '*/saves/*' 2>/dev/null | wc -l)"
  echo "Old MineBox data found: $old_data ($(du -sh "$old_data" 2>/dev/null | cut -f1), about $worlds world(s) in instances)"
  if [ -z "$mode" ]; then
    if [ "$yes" = 1 ]; then mode=move
    elif ask "Move it to Igor's Box? [Y/n] (n = copy it and keep the old one)" y; then mode=move; else mode=copy; fi
  fi
  if [ "$mode" = copy ]; then
    free=$(df -Pk "$share" | awk 'NR==2{print $4}'); need=$(du -sk "$old_data" 2>/dev/null | cut -f1)
    [ "${free:-0}" -gt "${need:-0}" ] || { echo "Not enough free disk space to copy ($need KB needed). Use --move or free some space."; exit 1; }
  fi
else
  echo "No old MineBox data found, so only the program is installed."
  mode=""
fi

# 3. install the new program (this also removes the old MineBox program files, never your data)
bash "$here/install.sh" $fwd

# 4. data: the same code the app uses (move/copy + path rewrite); it refuses to overwrite existing Igor's Box data
if [ -n "$mode" ]; then
  echo "Transferring your data ($mode)..."
  PYTHONPATH="$here" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from minebox import rebrand
if not rebrand.pending():
    print("Igor'"'"'s Box already has data, so nothing was moved. Open Igor'"'"'s Box > Settings > Transfer data from the old MineBox to merge it.")
else:
    print(rebrand.migrate(sys.argv[2]))
' "$here" "$mode"
  # the old log and leftovers of the old name are not needed
  rm -f "$old_cache/.keep" 2>/dev/null || true
fi
echo
echo "Done. Open Igor's Box from your app menu, or run: igorsbox"
[ "$mode" = copy ] && echo "Your old MineBox data is still in $old_data. Delete it yourself when you are sure everything is there."
exit 0
