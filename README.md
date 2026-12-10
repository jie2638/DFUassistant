<p>
  <img src="packaging/dfuassistant.png" width="72" alt="DFUassistant Logo">
</p>

# DFUassistant

USB 状态检测、按键图示、倒计时。只引导进入 DFU，不刷机或抹除设备。

- **支持机型**：iPhone 8／8 Plus、iPhone X 至 17 系列、iPhone Air、iPhone SE（第 2、3 代）。恢复模式机型识别使用 [libirecovery 设备表](https://github.com/libimobiledevice/libirecovery/blob/1.3.1/src/libirecovery.c)。
- **界面特性**：支持简体中文 / English 切换，支持跟随系统 / 浅色 / 深色主题切换并自动记忆设置。
- **使用流程**：
  1. 用数据线连接一台 iPhone，解锁后信任此电脑。
  2. 点击「进入恢复模式」（已在恢复模式可直接开始引导，或参考 [Apple 官方步骤手动进入恢复模式](https://support.apple.com/118106)）。
  3. 按倒计时操作，检测到 DFU 后松开所有键。
- **安装包下载**：[GitHub Releases](https://github.com/jie2638/DFUassistant/releases)（本地构建产物位于 `dist/`，不提交到 `main` 分支）。

---

## Windows 专栏

### 环境要求与安装

- **系统要求**：Windows 10 / 11 x64。
- **驱动依赖**：需要本机安装 **Apple Mobile Device Support x64**（或 iTunes / Apple Devices）。
- **安装方式**：从 [Releases](https://github.com/jie2638/DFUassistant/releases) 下载并运行 `DFUassistant-1.2.0-win-x64-setup.exe`，安装程序会自动创建开始菜单与桌面快捷方式。

### 检测与引导特性

- **DFU 识别**：除标准 DFU（`05AC:1227`）外，通过 Windows SetupAPI 直接关联识别 `Apple KIS（05AC:1881）` 与子设备 `Apple RSM（KIS\VID_05AC&PID_0001）` 父子设备链，并结合 `MobileDevice.dll` 设备通知确认 DFU；设备已在 DFU 时重开软件也可直接识别。
- **恢复模式切换**：自动进入恢复模式的等待上限为 **20 秒**，底部倒计时与进度条实时显示剩余秒数。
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

- **系统要求**：Debian / Ubuntu 桌面环境。
- **系统依赖**：`python3 (>= 3.10)`、`python3-tk`、`libimobiledevice-utils`、`irecovery`、`usbmuxd`。
- **安装方式**：
  - `.deb` 安装（推荐）：从 [Releases](https://github.com/jie2638/DFUassistant/releases) 下载后执行：
    ```bash
    sudo apt install ./dfuassistant_1.2.0-1_all.deb
    ```
  - 脚本安装：仓库根目录执行 `bash install.sh`。

### 检测与引导特性

- **引导与检测逻辑**：沿用已在实机验证的 `v1.1.0` 逻辑，基于 `/sys/bus/usb/devices`（`sysfs`）与内核 Netlink uevent 监听目标端口，并通过 `libimobiledevice` / `irecovery` 执行恢复模式切换与辅助重启；自动进入恢复模式等待上限为 **15 秒**。
- **外观与配置**：完整保留 `v1.2.0` 的新 Logo、中英文切换与主题切换；跟随系统模式依次检测 `gsettings`（GNOME）与 `~/.config/kdeglobals`（KDE）；配置文件位于 `~/.config/dfuassistant/settings.json`。

### 构建与测试（Linux）

- **构建 `.deb` 包**（需要 `dpkg-deb`）：
  ```bash
  bash packaging/build-deb.sh
  ```
- **运行测试**（无桌面环境使用 `xvfb-run`）：
  ```bash
  xvfb-run -a python3 -B -m unittest -v
  ```
