# DFUassistant

USB 状态检测、按键图示、倒计时。只引导进入 DFU，不刷机或抹除设备。

| 平台 | 安装 | 功能 |
| --- | --- | --- |
| Debian / Ubuntu | `sudo apt install ./dfuassistant_1.0.0-1_all.deb` | 自动进入恢复模式、辅助重启、DFU 引导 |
| Windows 10 / 11 x64 | 运行 `DFUassistant-1.0.0-win-x64-setup.exe` | 手动进入恢复模式、选择按键布局、DFU 引导 |

1. 用数据线连接设备，进入恢复模式。
2. 核对按键布局，开始倒计时。
3. 提示进入 DFU 后松开按键。

手动进入恢复模式：[iPhone / iPod touch](https://support.apple.com/118106) · [iPad](https://support.apple.com/108925)。看到电脑与线缆图标即可，不要点击“恢复”。

未知型号请手动核对布局。Windows 安装包未签名，不安装驱动；若 USB 无法识别，请检查数据线或 Apple 官方驱动。Linux 应在桌面会话中运行，建议以普通用户启动。

## 构建与测试

- Linux：`bash packaging/build-deb.sh`（需要 `dpkg-deb`）。
- Windows：`powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 -ISCC <ISCC.exe>`（需要官方 64 位 CPython，含 Tcl/Tk，以及 Inno Setup 6）。
- 测试：`python -B -m unittest -v`。Linux 无桌面时使用 `xvfb-run -a python3 -B -m unittest -v`。

构建产物位于 `dist/`，不提交到 Git，随 Release 发布。模拟测试不代表真机兼容认证。
