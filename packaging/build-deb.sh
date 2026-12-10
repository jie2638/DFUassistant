#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
version=$(tr -d '\r\n' < "$root/VERSION")
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
stage="$work/package"
mkdir -p "$stage/DEBIAN" "$root/dist"
cat > "$stage/DEBIAN/control" <<EOF
Package: dfuassistant
Version: $version-1
Section: utils
Priority: optional
Architecture: all
Maintainer: DFUassistant <jie2638@users.noreply.github.com>
Homepage: https://github.com/jie2638/DFUassistant
Depends: python3 (>= 3.8), python3-tk, libimobiledevice-utils, irecovery, usbmuxd
Description: USB device status and guided DFU entry
 Desktop assistant for recovery and DFU mode with key diagrams and timers.
EOF

install -Dm644 "$root/dfu_guide.py" "$stage/usr/share/dfuassistant/dfu_guide.py"
install -Dm644 "$root/VERSION" "$stage/usr/share/dfuassistant/VERSION"
install -Dm644 "$root/packaging/dfuassistant.png" "$stage/usr/share/dfuassistant/dfuassistant.png"
install -Dm644 "$root/packaging/dfuassistant-header.png" "$stage/usr/share/dfuassistant/dfuassistant-header.png"
install -Dm644 "$root/packaging/dfuassistant-header@2x.png" "$stage/usr/share/dfuassistant/dfuassistant-header@2x.png"
install -Dm644 "$root/packaging/dfuassistant.desktop" "$stage/usr/share/applications/dfuassistant.desktop"

for sz in 16 22 24 32 48 64 128 256; do
    install -Dm644 "$root/packaging/icons/dfuassistant-${sz}.png" \
        "$stage/usr/share/icons/hicolor/${sz}x${sz}/apps/dfuassistant.png"
done
install -Dm644 "$root/packaging/dfuassistant.svg" \
    "$stage/usr/share/icons/hicolor/scalable/apps/dfuassistant.svg"

install -Dm644 "$root/README.md" "$stage/usr/share/doc/dfuassistant/README.md"
cat > "$stage/usr/share/doc/dfuassistant/copyright" <<'EOF'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: DFUassistant
Source: https://github.com/jie2638/DFUassistant

Files: *
Copyright: 2026 DFUassistant <jie2638@users.noreply.github.com>
License: MIT
 Permission is hereby granted, free of charge, to any person obtaining a copy
 of this software and associated documentation files (the "Software"), to deal
 in the Software without restriction, including without limitation the rights
 to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 copies of the Software, and to permit persons to whom the Software is
 furnished to do so, subject to the following conditions:
 .
 The above copyright notice and this permission notice shall be included in all
 copies or substantial portions of the Software.
 .
 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 SOFTWARE.
EOF
cat > "$work/changelog.Debian" <<EOF
dfuassistant (${version}-1) unstable; urgency=medium

  * Release DFUassistant ${version} with multi-size icons, true vector SVG,
    WM_CLASS integration, adaptive window sizing, udev rules, and full
    Debian maintainer scripts.

 -- DFUassistant <jie2638@users.noreply.github.com>  $(date -R)
EOF
gzip -9 -n -c "$work/changelog.Debian" > "$stage/usr/share/doc/dfuassistant/changelog.Debian.gz"
chmod 0644 "$stage/usr/share/doc/dfuassistant/changelog.Debian.gz"

mkdir -p "$stage/lib/udev/rules.d"
cat > "$stage/lib/udev/rules.d/60-dfuassistant.rules" <<'EOF'
# DFUassistant: allow logged-in desktop users to access Apple Recovery/DFU/KIS USB devices
SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="1227", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="1280", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="1281", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="1282", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="1283", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="1881", MODE="0660", TAG+="uaccess"
EOF

cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ -S /run/udev/control ] && command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --subsystem-match=usb --attr-match=idVendor=05ac --action=change || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [ -d /usr/share/icons/hicolor ]; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    if systemctl is-active --quiet usbmuxd.service 2>/dev/null; then
        systemctl reload-or-restart usbmuxd.service 2>/dev/null || true
    fi
fi
EOF

cat > "$stage/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
EOF

cat > "$stage/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ -S /run/udev/control ] && command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [ -d /usr/share/icons/hicolor ]; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
EOF
chmod 0755 "$stage/DEBIAN/postinst" "$stage/DEBIAN/prerm" "$stage/DEBIAN/postrm"

mkdir -p "$stage/usr/bin"
cat > "$stage/usr/bin/dfuassistant" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -B /usr/share/dfuassistant/dfu_guide.py "$@"
EOF
chmod 0755 "$stage/usr/bin/dfuassistant"
dpkg-deb --root-owner-group -Zxz --build "$stage" "$root/dist/DFUassistant-${version}-linux.deb"
