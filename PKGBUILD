# Maintainer: you
# Build and install from the extracted Igor's Box folder:   makepkg -si
pkgname=igorsbox
pkgver=4.0.0
pkgrel=1
pkgdesc="Igor's Box: Minecraft launcher, datapack editor, server manager and a games library"
arch=('any')
url="https://github.com/IgorOGamer1873/igorsbox"
license=('GPL-3.0-or-later')
depends=('python' 'pyside6' 'python-requests' 'python-psutil' 'python-xlib')
optdepends=('jre-openjdk: use your own Java (the app can also download the right Java by itself)'
            'fuse2: run AppImages normally (otherwise use compatibility mode)'
            'flatpak: install .flatpak files from the Apps tab'
            'wine: run Windows .exe files'
            'umu-launcher: run Windows .exe files with Proton')
# The sources are the files next to this PKGBUILD (igorsbox/ and packaging/), so there is nothing to download.
source=()
sha256sums=()
options=(!strip !debug)

pkgver() {
  sed -n 's/^__version__ = "\(.*\)"/\1/p' "$startdir/igorsbox/__init__.py"
}

package() {
  cd "$startdir"
  install -dm755 "$pkgdir/usr/lib/igorsbox"
  cp -r igorsbox "$pkgdir/usr/lib/igorsbox/igorsbox"
  find "$pkgdir/usr/lib/igorsbox" -name __pycache__ -type d -prune -exec rm -rf {} +
  python -m compileall -q -d /usr/lib/igorsbox/igorsbox "$pkgdir/usr/lib/igorsbox/igorsbox"
  install -Dm755 /dev/stdin "$pkgdir/usr/bin/igorsbox" <<'LAUNCH'
#!/bin/sh
export PYTHONPATH="/usr/lib/igorsbox${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m igorsbox "$@"
LAUNCH
  install -Dm644 packaging/igorsbox.desktop "$pkgdir/usr/share/applications/igorsbox.desktop"
  install -Dm644 igorsbox/assets/igorsbox.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/igorsbox.svg"
  install -Dm644 README.md "$pkgdir/usr/share/doc/igorsbox/README.md"
}
