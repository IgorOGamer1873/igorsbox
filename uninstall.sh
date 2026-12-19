#!/usr/bin/env bash
# Igor's Box uninstaller.
#   ./uninstall.sh                 interactive (asks what to do with your data)
#   --keep-data                    remove the program, keep instances/worlds/accounts
#   --purge                        also delete ALL Igor's Box data
#   --backup                       copy your worlds to ~/IgorsBox-backup-<date> before purging
#   -y, --yes                      do not ask questions (keeps data unless --purge is given)
#   --dry-run                      only show what would be removed
main() {
  share="${XDG_DATA_HOME:-$HOME/.local/share}"
  cfg="${XDG_CONFIG_HOME:-$HOME/.config}/igorsbox"
  cache="${XDG_CACHE_HOME:-$HOME/.cache}/igorsbox"
  data="$share/igorsbox"
  # data of the old MineBox name: never removed here (its worlds are not counted or backed up), only mentioned
  oldcfg="${XDG_CONFIG_HOME:-$HOME/.config}/minebox"; oldcache="${XDG_CACHE_HOME:-$HOME/.cache}/minebox"; olddata="$share/minebox"
  yes=0; dry=0; purge=""; backup=""; fail=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --purge) purge=y ;;
      --keep-data) purge=n ;;
      --backup) backup=y ;;
      -y|--yes) yes=1 ;;
      --dry-run) dry=1 ;;
      -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; return 0 ;;
      *) echo "Unknown option: $1 (try --help)"; return 2 ;;
    esac
    shift
  done

  safe() { case "$1" in ""|"/"|"$HOME"|"$HOME/") return 1 ;; *minebox*|*igorsbox*) return 0 ;; *) return 1 ;; esac; }
  ask() { local r; read -r -p "$1 " r || r=""; r="${r:-$2}"; [[ "$r" =~ ^[Yy] ]]; }
  size() { du -sh "$1" 2>/dev/null | cut -f1; }
  remove() {
    [ -e "$1" ] || [ -L "$1" ] || return 0
    safe "$1" || { echo "  refusing to remove '$1'"; fail=1; return; }
    if [ "$dry" = 1 ]; then echo "  [dry-run] would remove $1"; return; fi
    if rm -rf -- "$1"; then echo "  removed $1"; else echo "  FAILED to remove $1"; fail=1; fi
  }

  program=("$share/igorsbox-app" "$HOME/.local/bin/igorsbox" "$HOME/.local/bin/igorsbox-uninstall" "$HOME/.local/bin/igorsbox-update"
           "$share/applications/igorsbox.desktop" "$share/icons/hicolor/scalable/apps/igorsbox.svg"
           "$HOME/.local/bin/minebox-update" "$share/minebox-app" "$HOME/.local/share/minebox-app" "$HOME/.local/bin/minebox"
           "$HOME/.local/bin/minebox-uninstall" "$share/applications/minebox.desktop"
           "$HOME/.local/share/applications/minebox.desktop"
           "$share/icons/hicolor/scalable/apps/minebox.svg"
           "$HOME/.local/share/icons/hicolor/scalable/apps/minebox.svg")
  found=0
  for p in "${program[@]}"; do [ -e "$p" ] && found=1; done
  [ "$found" = 0 ] && [ ! -d "$data" ] && [ ! -d "$cfg" ] && [ ! -d "$olddata" ] && { echo "Igor's Box does not seem to be installed."; return 0; }

  # 1. make sure Igor's Box is not running
  if command -v pgrep >/dev/null 2>&1 && pids="$(pgrep -f 'python[0-9.]* -m minebox' 2>/dev/null)" && [ -n "$pids" ]; then
    if [ "$yes" = 1 ] || ask "Igor's Box is running. Close it now? [Y/n]" y; then
      [ "$dry" = 1 ] || { kill $pids 2>/dev/null; sleep 2; }
      echo "Closed Igor's Box."
    else
      echo "Close Igor's Box first, then run this again."; return 1
    fi
  fi

  # 2. decide what to do with the data
  worlds=0
  [ -d "$data/instances" ] && worlds="$(find "$data/instances" -mindepth 4 -maxdepth 4 -type d -path '*/minecraft/saves/*' 2>/dev/null | wc -l)"
  worlds=$((worlds + $(find "$data/servers" -mindepth 3 -maxdepth 3 -name level.dat 2>/dev/null | wc -l)))  # server worlds
  if [ -z "$purge" ]; then
    purge=n
    if [ "$yes" = 0 ] && { [ -d "$data" ] || [ -d "$cfg" ]; }; then
      echo "Your Igor's Box data (instances, mods, accounts, downloaded Java):"
      [ -d "$data" ] && echo "  $data ($(size "$data"), $worlds world(s))"
      [ -d "$cfg" ] && echo "  $cfg ($(size "$cfg"))"
      ask "Delete all of it too? [y/N]" n && purge=y
    fi
  fi
  if [ "$purge" = y ] && [ "$worlds" -gt 0 ]; then
    if [ -z "$backup" ] && [ "$yes" = 0 ]; then ask "Back up your $worlds world(s) first? [Y/n]" y && backup=y; fi
    if [ "$backup" = y ]; then
      dest="$HOME/IgorsBox-backup-$(date +%Y%m%d-%H%M%S)"
      echo "Backing up worlds to $dest ..."
      if [ "$dry" = 1 ]; then echo "  [dry-run] would copy worlds"; else
        for d in "$data"/instances/*/minecraft/saves; do
          [ -d "$d" ] || continue
          inst="$(basename "$(dirname "$(dirname "$d")")")"
          mkdir -p "$dest/$inst" && cp -a "$d/." "$dest/$inst/" || { echo "Backup failed, keeping all data."; return 1; }
        done
        while IFS= read -r lv; do  # servers/<id>/<world>/level.dat
          w="$(dirname "$lv")"; sid="$(basename "$(dirname "$w")")"
          mkdir -p "$dest/servers/$sid" && cp -a "$w" "$dest/servers/$sid/" || { echo "Backup failed, keeping all data."; return 1; }
        done < <(find "$data/servers" -mindepth 3 -maxdepth 3 -name level.dat 2>/dev/null)
      fi
    fi
  fi

  # 3. remove
  echo "Removing Igor's Box..."
  for p in "${program[@]}"; do remove "$p"; done
  remove "$cache"
  if [ "$purge" = y ]; then remove "$data"; remove "$cfg"; remove "$oldcache"; else
    [ -d "$data" ] && echo "  kept your data: $data and $cfg"
  fi
  for p in "$olddata" "$oldcfg"; do [ -d "$p" ] && echo "  kept old MineBox data: $p (it may have worlds; delete it yourself if you do not need it)"; done
  if [ "$dry" = 0 ]; then
    update-desktop-database "$share/applications" 2>/dev/null || true
    gtk-update-icon-cache -q "$share/icons/hicolor" 2>/dev/null || true
  fi
  [ -n "$dest" ] && [ "$dry" = 0 ] && echo "Your worlds were copied to $dest"
  if [ "$dry" = 1 ]; then echo "Dry run finished. Nothing was removed."
  elif [ "$fail" = 0 ]; then echo "Done. Igor's Box was uninstalled."; else echo "Finished with errors (see above)."; fi
  echo "Optional: sudo pacman -Rns pyside6 python-requests  (if nothing else uses them)"
  return "$fail"
}
main "$@"
exit $?
