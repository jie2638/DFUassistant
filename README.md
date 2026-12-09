# DFUassistant

USB 状态检测、按键图示、倒计时。只引导进入 DFU，不刷机或抹除设备。

支持 iPhone 8／8 Plus、iPhone X 至 17 系列、iPhone Air、iPhone SE（第 2、3 代）。

| 平台 | 安装 |
| --- | --- |
| Debian / Ubuntu | `sudo apt install ./dfuassistant_1.1.0-1_all.deb` |
| Windows 10 / 11 x64 | 运行 `DFUassistant-1.1.1-win-x64-setup.exe`。需要本机安装 Apple Mobile Device Support x64。 |

1. 用数据线连接一台 iPhone。解锁后信任此电脑。
2. 点击「进入恢复模式」。已在恢复模式可直接开始引导。
3. 按倒计时操作。检测到 DFU 后松开所有键。

[手动进入恢复模式](https://support.apple.com/118106)。看到电脑与线缆图标即可。

恢复模式机型识别使用 [libirecovery 设备表](https://github.com/libimobiledevice/libirecovery/blob/1.3.1/src/libirecovery.c)。

## 已知问题

- **Windows DFU 识别**。iPhone X 实测可进入恢复模式。引导第一步约第 3 秒黑屏，第二步结束后仍保持黑屏。第三方工具显示设备处于 DFU，助手仍可能提示失败。
- **USB 诊断**。复现时 Windows 识别到 Apple KIS（`05AC:1881`）和 Apple RSM。助手使用 `05AC:1227` 确认标准 DFU，目前尚无法根据 KIS 设备记录确认 DFU。
- **恢复模式等待**。未发布的 Windows v1.1.3 测试版将等待上限从 15 秒延长到 18 秒，并改进了未能确认 DFU 时的提示。DFU 漏检仍待修复。

Linux 已在同一台 iPhone X 上实测进入 DFU。

## 构建与测试

- Linux：`bash packaging/build-deb.sh`（需要 `dpkg-deb`）。
- Windows：`powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 -ISCC <ISCC.exe>`（需要官方 64 位 CPython，含 Tcl/Tk，以及 Inno Setup 6）。
- 测试：`python -B -m unittest -v`。Linux 无桌面时使用 `xvfb-run -a python3 -B -m unittest -v`。

构建产物位于 `dist/`，不提交到 Git，在安装包分支提供下载。
