#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/dfu-guide"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

if ! python3 -c 'import tkinter' >/dev/null 2>&1; then
    echo "缺少 tkinter，请先安装：sudo apt install -y python3-tk" >&2
    exit 1
fi

mkdir -p "$DATA" "$BIN" "$APPS"
install -m 0644 "$HERE/dfu_guide.py" "$DATA/dfu_guide.py"
install -m 0755 "$HERE/dfu-guide" "$DATA/dfu-guide"
if [ -f "$HERE/VERSION" ]; then
    install -m 0644 "$HERE/VERSION" "$DATA/VERSION"
fi
if [ -f "$HERE/packaging/dfuassistant.png" ]; then
    ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/256x256/apps"
    mkdir -p "$ICONS"
    install -m 0644 "$HERE/packaging/dfuassistant.png" "$DATA/dfuassistant.png"
    install -m 0644 "$HERE/packaging/dfuassistant.png" "$ICONS/dfuassistant.png"
fi
if [ -f "$HERE/packaging/dfuassistant.svg" ]; then
    SVG_ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
    mkdir -p "$SVG_ICONS"
    install -m 0644 "$HERE/packaging/dfuassistant.svg" "$SVG_ICONS/dfuassistant.svg"
fi
if [ -f "$HERE/packaging/dfuassistant-header.png" ]; then
    install -m 0644 "$HERE/packaging/dfuassistant-header.png" "$DATA/dfuassistant-header.png"
fi
if [ -f "$HERE/packaging/dfuassistant-header@2x.png" ]; then
    install -m 0644 "$HERE/packaging/dfuassistant-header@2x.png" "$DATA/dfuassistant-header@2x.png"
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [ -d "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" ]; then
    gtk-update-icon-cache -q -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$APPS" || true
fi

cat > "$BIN/dfu-guide" <<EOF
#!/usr/bin/env bash
exec "$DATA/dfu-guide" "\$@"
EOF
chmod 0755 "$BIN/dfu-guide"

cat > "$APPS/dfu-guide.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=DFU 引导助手
Name[en]=DFU Assistant
Comment=iPhone DFU 图文引导
Comment[en]=USB device detection and guided DFU entry
Exec="$DATA/dfu-guide"
Icon=dfuassistant
Terminal=false
Categories=Utility;System;
Keywords=DFU;iPhone;iOS;Recovery;Apple;USB;
StartupWMClass=dfuassistant
EOF

echo "已安装命令行启动器：$BIN/dfu-guide"
echo "应用菜单中可搜索：DFU 引导助手"
echo "若命令不在 PATH，请把 $BIN 加入 PATH。"
