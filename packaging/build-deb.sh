#!/bin/sh
# Build dist/keyglow_<version>_all.deb from app/ and tools/. No root needed.
# Install with:  sudo apt install ./dist/keyglow_<version>_all.deb
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$ROOT/app/keyglow/__init__.py")
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/keyglow"

install -d "$PKG/DEBIAN" "$PKG/usr/bin" "$PKG/usr/lib/keyglow/keyglow" "$PKG/usr/share/applications" \
           "$PKG/usr/share/icons/hicolor/scalable/apps" "$PKG/usr/lib/udev/rules.d" "$PKG/usr/share/doc/keyglow"

install -m 644 "$ROOT"/app/keyglow/*.py "$ROOT/app/keyglow/style.css" "$PKG/usr/lib/keyglow/keyglow/"
install -m 755 "$ROOT/tools/msi_led.py" "$PKG/usr/lib/keyglow/keyglow/msi_led.py"
install -m 755 "$ROOT/app/launch.py" "$PKG/usr/lib/keyglow/launch.py"
ln -s ../lib/keyglow/launch.py "$PKG/usr/bin/keyglow"
ln -s ../lib/keyglow/keyglow/msi_led.py "$PKG/usr/bin/msi-led"
install -m 644 "$ROOT/app/data/io.github.jrhunter77.Keyglow.desktop" "$PKG/usr/share/applications/"
install -m 644 "$ROOT/app/data/icons/hicolor/scalable/apps/io.github.jrhunter77.Keyglow.svg" "$PKG/usr/share/icons/hicolor/scalable/apps/"
install -m 644 "$ROOT/tools/99-msi-ms1608.rules" "$PKG/usr/lib/udev/rules.d/70-keyglow-ms1608.rules"
install -m 644 "$ROOT/README.md" "$PKG/usr/share/doc/keyglow/README.md"
install -m 644 "$ROOT/LICENSE" "$PKG/usr/share/doc/keyglow/copyright"

cat > "$PKG/DEBIAN/control" <<EOF
Package: keyglow
Version: $VERSION
Architecture: all
Maintainer: jrhunter77 <jrhunter77@users.noreply.github.com>
Section: utils
Priority: optional
Depends: python3 (>= 3.9), python3-gi, python3-gi-cairo, python3-cairo, gir1.2-gtk-3.0
Recommends: gir1.2-ayatanaappindicator3-0.1, gnome-shell-extension-appindicator
Installed-Size: $(du -sk "$PKG/usr" | cut -f1)
Description: Keyboard RGB lighting utility for the MS-1608 controller
 Colour picker, effects (steady, breathing, colour cycle, wave), per-zone
 colours, presets and a tray menu for laptop keyboards with the
 MysticLight MS-1608 USB controller (0db0:1608). Also installs the
 msi-led command-line tool and a udev rule so no root is needed.
 Unofficial; not affiliated with MSI.
EOF

cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
  udevadm control --reload-rules 2>/dev/null || true
  udevadm trigger --subsystem-match=hidraw --attr-match=idVendor=0db0 2>/dev/null || true
  gtk-update-icon-cache -q -t /usr/share/icons/hicolor 2>/dev/null || true
  update-desktop-database -q /usr/share/applications 2>/dev/null || true
fi
EOF
cat > "$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
udevadm control --reload-rules 2>/dev/null || true
gtk-update-icon-cache -q -t /usr/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
EOF
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"

chmod -R go-w "$PKG"
mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/keyglow_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$PKG" "$OUT" >/dev/null
echo "$OUT"
