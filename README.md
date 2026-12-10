<p>
  <img src="packaging/dfuassistant.png" width="72" alt="DFUassistant Logo">
</p>

# DFUassistant

USB 状态检测、按键图示、倒计时。只引导进入 DFU，不刷机或抹除设备。

- **支持机型**：采用「侧边键 + 音量减」两步 DFU 按键序列的现代 iPhone（iPhone 8／8 Plus、X 至 17 系列、Air、SE 第 2／3 代，以及后续 A11 及更新芯片机型）；不支持 iPhone 7 及更早带物理 Home 键组合的机型。恢复模式机型识别结合 [libirecovery 设备表](https://github.com/libimobiledevice/libirecovery/blob/1.3.1/src/libirecovery.c) 与芯片能力判断。
- **界面特性**：支持简体中文 / English 切换，支持跟随系统 / 浅色 / 深色主题切换并自动记忆设置。
- **使用流程**：
  1. 用数据线连接一台 iPhone，解锁后信任此电脑。
  2. 点击「进入恢复模式」（已在恢复模式可直接开始引导，或参考 [Apple 官方步骤手动进入恢复模式](https://support.apple.com/118106)）。
  3. 按倒计时操作，检测到 DFU 后松开所有键。
- **安装包下载**：[GitHub Releases](https://github.com/jie2638/DFUassistant/releases)（本地构建产物位于 `dist/`，不提交到 `main` 分支）。**下载、安装或使用本软件即表示您已阅读并同意文末《[风险提示与免责声明](#风险提示与免责声明)》。**

---

## Windows 专栏

### 环境要求与安装

- **系统要求**：Windows 10 / 11 x64。
- **驱动依赖**：需要本机安装 **Apple Mobile Device Support x64**（或 iTunes / Apple Devices）。
- **安装方式**：从 [Releases](https://github.com/jie2638/DFUassistant/releases) 下载并运行 `DFUassistant-1.2.5-win.exe`，安装程序会自动创建开始菜单与桌面快捷方式。

### 检测与引导特性

- **DFU 识别**：除标准 DFU（`05AC:1227`）外，通过 Windows SetupAPI 直接关联识别 `Apple KIS（05AC:1881）` 与子设备 `Apple RSM（KIS\VID_05AC&PID_0001）` 父子设备链，并结合 `MobileDevice.dll` 设备通知确认 DFU；设备已在 DFU 时重开软件也可直接识别。
- **恢复模式切换与退出**：自动进入恢复模式的等待上限为 **25 秒**，底部倒计时与进度条实时显示剩余秒数；确认进入恢复模式后立即静默将 NVRAM `auto-boot` 恢复为 `true`（不触发重启），并在恢复模式界面提供一键「**退出恢复模式**」按钮，防止中途退出导致恢复模式循环。
- **外观与配置**：跟随系统模式读取 Windows 注册表 `AppsUseLightTheme` 并同步切换窗口标题栏深浅色；配置文件位于 `%APPDATA%\DFUassistant\settings.json`。

### 构建与测试（Windows）

- **构建安装包**（需要官方 64 位 CPython 含 Tcl/Tk，以及 Inno Setup 6）：
  ```powershell
  powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 -ISCC "<ISCC.exe>"
  ```
- **运行测试**：
  ```powershell
  python -B -m unittest -v
  ```

---

## Linux 专栏

### 环境要求与安装

- **系统要求**：Debian 11+ / Ubuntu 20.04+ 桌面环境。
- **系统依赖**：`python3 (>= 3.8)`、`python3-tk`、`libimobiledevice-utils`、`irecovery`、`usbmuxd`。
- **安装方式**：
  - `.deb` 安装（推荐）：从 [Releases](https://github.com/jie2638/DFUassistant/releases) 下载后执行：
    ```bash
    sudo apt install ./DFUassistant-1.2.5-linux.deb
    ```
    按 Debian 打包规范，`.deb` 会安装应用菜单入口（`/usr/share/applications/dfuassistant.desktop`）与全套 `hicolor` 图标并自动刷新缓存，可在系统应用菜单中搜索「DFU 引导助手」或「DFU Assistant」启动（不直接写入用户桌面目录；如需桌面快捷方式可手动复制该 `.desktop` 文件至桌面并赋予可执行权限）。
  - 脚本安装：仓库根目录执行 `bash install.sh`。

### 检测与引导特性

- **DFU 与恢复模式检测**：基于 `/sys/bus/usb/devices`（`sysfs`）与内核 Netlink uevent 监听，同时识别标准 DFU（`05AC:1227`）以及 `Apple Debug USB / KIS DFU（05AC:1881）`（支持跨 USB 端口重枚举确认）。
- **自动进入恢复模式与辅助重启**：通过 `libimobiledevice`（自动保留原始 UDID 大小写、未配对时自动触发 `idevicepair pair`，并在 Ubuntu `ideviceenterrecovery` 被 iOS 16+ 拒绝时自动回退调用 `libimobiledevice-1.0.so.6` 的 `lockdownd_client_new_with_handshake` + `lockdownd_enter_recovery` 完成加密握手）与 `irecovery` 实现恢复模式切换、进入后立即静默重置 `auto-boot=true`、一键「**退出恢复模式**」以及第 2.5 秒辅助重启；若自动切换失败，双系统均会在界面直接展示手动进入恢复模式的 3 步按键指引。自动进入恢复模式等待上限为 **25 秒** 并实时显示倒计时。`.deb` 安装包自带 `/lib/udev/rules.d/60-dfuassistant.rules` 权限规则，安装后无需 `sudo` 即可正常访问 Recovery／DFU／KIS 设备。
- **外观与配置**：完整支持新 Logo、中英文切换与主题切换；跟随系统模式依次检测 `gsettings`（GNOME）与 `~/.config/kdeglobals`（KDE）；配置文件位于 `~/.config/dfuassistant/settings.json`。

### 构建与测试（Linux）

- **构建 `.deb` 包**（需要 `dpkg-deb`）：
  ```bash
  bash packaging/build-deb.sh
  ```
- **运行测试**（无桌面环境使用 `xvfb-run`）：
  ```bash
  xvfb-run -a python3 -B -m unittest -v
  ```

---

## 安全与注意

### 安全性说明（不会损害 iOS 与用户数据）

- **零刷机、零抹除、零系统修改**：本工具只负责 USB 状态检测与 DFU 按键引导，不包含任何下载固件、发送 iBSS/iBEC/IPSW、刷机（Restore）、抹除数据或修改系统分区的功能，不会对 iOS 系统或个人数据造成损害。
- **所有发送至设备的指令均公开透明**：
  - **进入恢复模式**：仅在读取 `ProductType`（机型白名单校验）与 `UniqueChipID`（ECID 核对）后，发送一条苹果官方 Lockdown 协议指令重启至恢复模式（Linux 调用 `ideviceenterrecovery`，Windows 调用 `MobileDevice.dll` 的 `AMDeviceEnterRecovery`），与 iTunes / Finder / Apple Devices 机制一致。
  - **第 1 步第 2.5 秒辅助重启**：仅在核对目标设备 ECID 未变化且尚未断连时，将恢复模式下的 NVRAM 标志 `auto-boot` 恢复为正常开机默认值 `true` 并触发一次正常重启（Linux 通过 `irecovery` 执行 `setenv auto-boot true` → `saveenv` → `reboot`；Windows 调用 `AMRecoveryModeDeviceSetAutoBoot(True)` + `AMRecoveryModeDeviceReboot`）。该操作旨在卡准复位时机，并避免失败或中途取消后手机停留在恢复模式。
  - **第 2 步及之后全程只读**：松开侧边键后的倒计时与 DFU 检测阶段不再向设备发送任何指令，仅只读监听 USB 状态。
- **不替换或改动电脑驱动**：Windows 端仅通过系统 `SetupAPI` 与本机已安装的 Apple 运行库只读监测，不会像 Zadig 等工具那样替换系统 USB 驱动。

### 使用注意事项

- **避开系统更新与写入操作**：进入恢复模式／DFU 会触发设备重启，操作前请确保手机**未在进行 iOS 系统升级、备份或重要文件写入**，并保持充足电量。
- **单设备直连**：操作期间请仅连接一台目标 iPhone，并尽量直连电脑主板 USB 接口、避免使用不稳定转接器。
- **如何安全退出 DFU**：DFU 仅是苹果芯片 BootROM 的临时硬件等待状态，只要未执行刷机就不会改变手机里的任何内容。如需退出 DFU，直接按官方强制重启操作（**快速按一下音量加 → 快速按一下音量减 → 长按侧边键直到出现 Apple Logo**）即可原样回到原 iOS 系统，数据完好无损。

---

## 风险提示与免责声明

> **重要提示：下载、安装、运行或以任何方式使用本软件（包括但不限于预编译安装包与源代码），即视为您已完整阅读、充分理解并无条件同意本声明的全部条款；如您不同意任何条款，请勿下载或使用本软件。**

### 风险提示

1. **恢复模式循环风险（`auto-boot` 状态）**：点击「进入恢复模式」会通过 Apple 官方协议（`AMDeviceEnterRecovery` / `ideviceenterrecovery`）将设备 NVRAM 标志 `auto-boot` 置为 `false` 并重启进入恢复模式。若您在进入恢复模式后中途关闭软件、拔掉数据线、取消引导，或在两步引导第 1 步第 2.5 秒的辅助重启（重置 `auto-boot=true`）尚未完成前设备已提前断开，设备在后续普通重启时可能出现「**苹果 Logo 一闪即跳回恢复模式画面**」的恢复模式循环。
2. **按键与系统状态风险**：iOS 测试版（Beta）、电量不足、数据线／USB 接口供电不稳、保护壳挤压侧边键，或强制重启时多按住侧边键超过苹果 Logo 出现时机，均可能触发反复进入恢复界面（包括新版 iOS 的 `Continue holding for recovery…`）。
3. **操作前务必备份数据**：尽管本软件**不具备任何刷机、抹除或修改系统分区的功能**，不会直接破坏 iOS 系统与个人资料，但任何涉及恢复模式／DFU／重启的底层操作均存在偶发异常风险。**强烈建议在操作前先通过 iCloud 或电脑完成完整数据备份**，并避免在系统更新或重要写入期间操作。
4. **遇恢复模式循环的应对**：请勿在未备份的情况下于官方软件中误点「恢复 iPhone」（该操作会清空全部数据）。可尝试退出恢复模式（重置 `auto-boot=true`）、先进 DFU 后强制重启（看到苹果 Logo 立刻松手），或使用 Apple 官方工具优先选择「更新」以尽量保留资料。

### 免责声明

- 本软件为免费开源的辅助引导工具，严格按**「现状（AS IS）」**提供，不附带任何明示或暗示的担保（包括但不限于适销性、特定用途适用性、稳定性或零缺陷担保）。
- 本项目与 Apple Inc. 无任何隶属、授权或合作关系；`iPhone`、`iOS`、`DFU` 等商标归其各自权利人所有。
- 在适用法律允许的最大范围内，作者及所有贡献者**不对因下载、安装、运行、误操作或无法使用本软件而导致的任何直接、间接、偶然、特殊或后果性损失承担责任**，包括但不限于设备无法开机、陷入恢复模式循环、数据丢失、保修影响、时间或商业损失。
- **使用本软件产生的一切风险及后果均由使用者本人自行承担。下载、安装或使用即代表您已同意本声明。**
