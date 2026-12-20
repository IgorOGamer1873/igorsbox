#!/usr/bin/env bash
# Builds dist/igorsbox.tar.gz (Linux), dist/igorsbox-windows.zip, the AppImage and the .exe installer from the last commit.
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist; mkdir dist
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
# The updater inside 2.8.0 and older refuses a package without a minebox/__init__.py, so the packages (not the repository,
# nor what gets installed) carry one with the version. It can go away when nobody is on 2.8.0 anymore.
bridge="$(grep '^__version__' igorsbox/__init__.py)"
git archive --format=tar --prefix=igorsbox/ -o "$tmp/linux.tar" HEAD
mkdir -p "$tmp/b/igorsbox/minebox"; echo "$bridge" > "$tmp/b/igorsbox/minebox/__init__.py"
tar -rf "$tmp/linux.tar" -C "$tmp/b" --owner=0 --group=0 igorsbox/minebox
gzip -9n < "$tmp/linux.tar" > dist/igorsbox.tar.gz; rm "$tmp/linux.tar"
git archive --prefix=igorsbox/ HEAD igorsbox requirements.txt LICENSE windows | tar -x -C "$tmp"
mv "$tmp"/igorsbox/windows/* "$tmp/igorsbox/"; rmdir "$tmp/igorsbox/windows"; mv "$tmp/b/igorsbox/minebox" "$tmp/igorsbox/"; rm -r "$tmp/b"
out="$PWD/dist/igorsbox-windows.zip"
(cd "$tmp" && python3 -c 'import shutil,sys; shutil.make_archive(sys.argv[1][:-4], "zip", ".", "igorsbox")' "$out")
python3 tools/make_bundles.py  # the AppImage and the .exe installer, which bring their own Python (needs wine)
(cd dist && sha256sum igorsbox.tar.gz igorsbox-windows.zip IgorsBox-x86_64.AppImage IgorsBox-setup.exe > SHA256SUMS && cat SHA256SUMS)
