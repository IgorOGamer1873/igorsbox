#!/usr/bin/env bash
# Builds dist/igorsbox.tar.gz (Linux) and dist/igorsbox-windows.zip from the last commit.
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist; mkdir dist
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
git archive --format=tar.gz --prefix=igorsbox/ -o dist/igorsbox.tar.gz HEAD
git archive --prefix=igorsbox/ HEAD minebox requirements.txt LICENSE windows | tar -x -C "$tmp"
mv "$tmp"/igorsbox/windows/* "$tmp/igorsbox/"; rmdir "$tmp/igorsbox/windows"
out="$PWD/dist/igorsbox-windows.zip"
(cd "$tmp" && python3 -c 'import shutil,sys; shutil.make_archive(sys.argv[1][:-4], "zip", ".", "igorsbox")' "$out")
(cd dist && sha256sum igorsbox.tar.gz igorsbox-windows.zip > SHA256SUMS && cat SHA256SUMS)
