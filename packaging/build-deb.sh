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
Depends: python3 (>= 3.10), python3-tk, libimobiledevice-utils, irecovery, usbmuxd
Description: USB device status and guided DFU entry
 Desktop assistant for recovery and DFU mode with key diagrams and timers.
EOF
install -Dm644 "$root/dfu_guide.py" "$stage/usr/share/dfuassistant/dfu_guide.py"
install -Dm644 "$root/packaging/dfuassistant.png" "$stage/usr/share/dfuassistant/dfuassistant.png"
install -Dm644 "$root/packaging/dfuassistant-header.png" "$stage/usr/share/dfuassistant/dfuassistant-header.png"
install -Dm644 "$root/packaging/dfuassistant.desktop" "$stage/usr/share/applications/dfuassistant.desktop"
install -Dm644 "$root/packaging/dfuassistant.png" "$stage/usr/share/icons/hicolor/256x256/apps/dfuassistant.png"
install -Dm644 "$root/packaging/dfuassistant.svg" "$stage/usr/share/icons/hicolor/scalable/apps/dfuassistant.svg"
install -Dm644 "$root/README.md" "$stage/usr/share/doc/dfuassistant/README.md"
mkdir -p "$stage/usr/bin"
cat > "$stage/usr/bin/dfuassistant" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -B /usr/share/dfuassistant/dfu_guide.py "$@"
EOF
chmod 0755 "$stage/usr/bin/dfuassistant"
dpkg-deb --root-owner-group -Zxz --build "$stage" "$root/dist/dfuassistant_${version}-1_all.deb"
