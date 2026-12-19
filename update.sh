#!/usr/bin/env bash
# Updates Igor's Box from a new package. Your worlds, instances, accounts and settings are never touched.
#   igorsbox-update <package.tar.gz | https://...>  [--backup-worlds] [--yes] [--no-deps-check]
main() {
  share="${XDG_DATA_HOME:-$HOME/.local/share}"
  dest="$share/igorsbox-app"
  data="$share/igorsbox"; [ -d "$data" ] || data="$share/minebox"
  src=""; backup=0; fwd=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --backup-worlds) backup=1 ;;
      -y|--yes) ;;
      --no-deps-check) fwd="--no-deps-check" ;;
      -h|--help) sed -n '2,4p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; return 0 ;;
      -*) echo "Unknown option: $1 (try --help)"; return 2 ;;
      *) src="$1" ;;
    esac
    shift
  done
  [ -n "$src" ] || { echo "Usage: igorsbox-update <package.tar.gz | URL> [--backup-worlds]"; return 2; }

  tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
  if [[ "$src" =~ ^https?:// ]]; then
    command -v curl >/dev/null 2>&1 || { echo "curl is needed to download updates."; return 1; }
    echo "Downloading $src ..."
    curl -fL --progress-bar -o "$tmp/pkg.tar.gz" "$src" || { echo "Download failed."; return 1; }
    pkg="$tmp/pkg.tar.gz"
  else
    pkg="$src"
  fi
  [ -f "$pkg" ] || { echo "File not found: $pkg"; return 1; }
  mkdir -p "$tmp/x"
  tar -xzf "$pkg" -C "$tmp/x" 2>/dev/null || { echo "That is not a valid Igor's Box package (.tar.gz)."; return 1; }
  inst="$(find "$tmp/x" -maxdepth 2 -name install.sh | head -n1)"
  [ -n "$inst" ] && [ -f "$(dirname "$inst")/minebox/__init__.py" ] || { echo "That package does not look like Igor's Box."; return 1; }
  pdir="$(dirname "$inst")"
  version() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/minebox/__init__.py" 2>/dev/null; }
  echo "Updating Igor's Box ${oldv:=$(version "$dest")} -> $(version "$pdir")"
  [ "$(version "$dest")" = "$(version "$pdir")" ] && echo "(same version number: reinstalling the files)"

  count() {
    local a b
    a="$(find "$data/instances" -mindepth 4 -maxdepth 4 -type d -path '*/minecraft/saves/*' 2>/dev/null | wc -l)"
    b="$(find "$data/servers" -mindepth 3 -maxdepth 3 -name level.dat 2>/dev/null | wc -l)"
    echo $((a + b))
  }
  before="$(count)"
  if [ "$backup" = 1 ] && [ "$before" -gt 0 ]; then
    bk="$HOME/IgorsBox-backup-$(date +%Y%m%d-%H%M%S)"
    echo "Backing up $before world(s) to $bk ..."
    for d in "$data"/instances/*/minecraft/saves; do
      [ -d "$d" ] || continue
      inst_name="$(basename "$(dirname "$(dirname "$d")")")"
      mkdir -p "$bk/$inst_name" && cp -a "$d/." "$bk/$inst_name/" || { echo "Backup failed. Nothing was changed."; return 1; }
    done
    while IFS= read -r lv; do
      w="$(dirname "$lv")"; sid="$(basename "$(dirname "$w")")"
      mkdir -p "$bk/servers/$sid" && cp -a "$w" "$bk/servers/$sid/" || { echo "Backup failed. Nothing was changed."; return 1; }
    done < <(find "$data/servers" -mindepth 3 -maxdepth 3 -name level.dat 2>/dev/null)
  fi
  command -v pgrep >/dev/null 2>&1 && pgrep -f 'python[0-9.]* -m minebox' >/dev/null 2>&1 && \
    echo "Igor's Box is open right now: restart it after the update to use the new version."

  bash "$inst" $fwd || { echo "The update failed. Your previous Igor's Box is still installed and your data is untouched."; return 1; }
  after="$(count)"
  echo "Worlds before: $before, after: $after"
  [ "$before" = "$after" ] || echo "WARNING: the number of worlds changed. Your data is in $data (see --backup-worlds)."
  echo "Update finished."
}
main "$@"
exit $?
