<p>
  <img src="packaging/dfuassistant.png" width="72" alt="DFUassistant Logo">
</p>

# DFUassistant

[简体中文](README.md) | **English**

Real-time USB state detection, visual button diagrams, and guided countdown timers. Guides your iPhone into DFU mode only — **no firmware flashing and no data erasure**.

- **Supported Models**: Modern iPhones using the two-step **Side + Volume Down** DFU key sequence (iPhone 8 / 8 Plus, iPhone X through 17 series, Air, SE 2nd / 3rd gen, and newer A11+ devices). Older models with a physical Home button (iPhone 7 and earlier) are not supported. Recovery-mode model verification combines the [libirecovery device table](https://github.com/libimobiledevice/libirecovery/blob/1.3.1/src/libirecovery.c) with chip capability checks.
- **UI & Experience**: Sleek rounded modern tech UI featuring a live 3-stage workflow stepper (`Connect → Recovery → DFU Mode`) and an iPhone X exterior mockup; supports instant **Simplified Chinese / English** switching and **System / Light / Dark** themes with persisted preferences.
- **How to Use**:
  1. Connect one iPhone via USB, unlock it, and tap **Trust This Computer**.
  2. Click **Enter Recovery Mode** (if already in Recovery Mode, you can start the guide directly, or follow [Apple's official steps to enter Recovery Mode manually](https://support.apple.com/118106)).
  3. Follow the live countdown and button prompts, and release all buttons as soon as DFU is detected.
- **Downloads**: [GitHub Releases](https://github.com/jie2638/DFUassistant/releases) (local build artifacts are written to `dist/` and not committed to `main`). **By downloading, installing, or using this software, you acknowledge and agree to the [Risk Notice & Disclaimer](#risk-notice--disclaimer) below.**

---

## Windows

### Requirements & Installation

- **OS**: Windows 10 / 11 (x64).
- **Driver / Runtime**: Requires **Apple Mobile Device Support x64** (installed via iTunes or Apple Devices).
- **Install**: Download and run `DFUassistant-1.3.0-win.exe` from [Releases](https://github.com/jie2638/DFUassistant/releases). The installer automatically creates Start Menu and Desktop shortcuts.

### Detection & Guidance Features

- **DFU Detection**: In addition to standard DFU (`05AC:1227`), DFUassistant uses Windows SetupAPI to correlate the `Apple KIS (05AC:1881)` parent and `Apple RSM (KIS\VID_05AC&PID_0001)` child device chain alongside `MobileDevice.dll` notifications — including immediate recognition if the app is launched while a device is already in DFU mode.
- **Entering & Exiting Recovery Mode**: Waits up to **25 seconds** with a live countdown and progress bar when entering Recovery Mode; once confirmed, immediately restores NVRAM `auto-boot=true` silently (without rebooting) and provides a one-click **Exit Recovery Mode** button to prevent accidental recovery loops.
- **Appearance & Settings**: Enables Windows HiDPI awareness for crisp rendering, binds native multi-resolution `.ico` titlebar/taskbar icons and syncs Windows 11 titlebar theme colors; follows `AppsUseLightTheme` in System mode. Preferences are stored at `%APPDATA%\DFUassistant\settings.json`.

### Build & Test (Windows)

- **Build Installer** (requires official 64-bit CPython with Tcl/Tk and Inno Setup 6):
  ```powershell
  powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 -ISCC "<ISCC.exe>"
  ```
- **Run Tests**:
  ```powershell
  python -B -m unittest -v
  ```

---

## Linux

### Requirements & Installation

- **OS**: Debian 11+ / Ubuntu 20.04+ desktop environment.
- **Dependencies**: `python3 (>= 3.8)`, `python3-tk`, `libimobiledevice-utils`, `irecovery`, `usbmuxd`.
- **Install**:
  - `.deb` package (recommended): Download from [Releases](https://github.com/jie2638/DFUassistant/releases) and run:
    ```bash
    sudo apt install ./DFUassistant-1.3.0-linux.deb
    ```
    Following Debian packaging conventions, the `.deb` installs the application menu entry (`/usr/share/applications/dfuassistant.desktop`) and the full `hicolor` icon set (plus scalable SVG) and refreshes caches automatically. Launch "DFU Assistant" / "DFU 引导助手" from your application launcher (it does not write directly into your `~/Desktop` folder; copy the `.desktop` file manually if you want a desktop shortcut).
  - Script install: Run `bash install.sh` from the repository root.

### Detection & Guidance Features

- **DFU & Recovery Detection**: Monitors `/sys/bus/usb/devices` (`sysfs`) and kernel Netlink uevents to detect standard DFU (`05AC:1227`) as well as `Apple Debug USB / KIS DFU (05AC:1881)` (including cross-port re-enumeration confirmation).
- **Auto Recovery & Assisted Reboot**: Uses `libimobiledevice` (preserving exact UDID casing, auto-pairing via `idevicepair pair` when needed, and falling back via `ctypes` to `libimobiledevice-1.0.so.6`'s `lockdownd_client_new_with_handshake` + `lockdownd_enter_recovery` when Ubuntu's `ideviceenterrecovery` CLI is rejected by iOS 16+) together with `irecovery` for entering Recovery Mode, silently resetting `auto-boot=true` upon entry, one-click **Exit Recovery Mode**, and the 2.5-second assisted reboot. If auto-entry fails, both platforms display a clear 3-step manual Recovery Mode guide. Waits up to **25 seconds** with a live countdown. The `.deb` package bundles `/lib/udev/rules.d/60-dfuassistant.rules` so Recovery / DFU / KIS devices work without `sudo`.
- **Appearance & Settings**: Full support for the app logo, Chinese/English switching, and theme switching; System theme checks `gsettings` (GNOME) and `~/.config/kdeglobals` (KDE). Preferences are stored at `~/.config/dfuassistant/settings.json`.

### Build & Test (Linux)

- **Build `.deb` Package** (requires `dpkg-deb`):
  ```bash
  bash packaging/build-deb.sh
  ```
- **Run Tests** (use `xvfb-run` in headless environments):
  ```bash
  xvfb-run -a python3 -B -m unittest -v
  ```

---

## Safety & Notes

### Safety Guarantee (Will Not Harm iOS or User Data)

- **Zero Flashing, Zero Erasing, Zero System Modification**: DFUassistant only monitors USB states and guides button timing. It contains no code to download firmware, upload iBSS/iBEC/IPSW images, restore, erase data, or modify iOS partitions.
- **Transparent, Minimal Device Commands**:
  - **Entering Recovery Mode**: Only after verifying `ProductType` (supported-model allowlist) and `UniqueChipID` (ECID), sends one standard Apple Lockdown command to reboot into Recovery Mode (`ideviceenterrecovery` / `lockdownd_enter_recovery` on Linux, `MobileDevice.dll` `AMDeviceEnterRecovery` on Windows) — identical to iTunes / Finder / Apple Devices.
  - **Assisted Reboot at 2.5s of Step 1**: Only after confirming the target ECID is unchanged and still connected, restores NVRAM `auto-boot=true` and triggers one clean reboot (`irecovery` `setenv auto-boot true` → `saveenv` → `reboot` on Linux; `AMRecoveryModeDeviceSetAutoBoot(True)` + `AMRecoveryModeDeviceReboot` on Windows) to align reset timing and ensure the device boots normally if canceled.
  - **Read-Only from Step 2 Onward**: Once you release the Side button, DFUassistant sends no further commands to the device and only observes USB state read-only.
- **No Driver Replacement**: On Windows, DFUassistant reads device state via system `SetupAPI` and your existing Apple runtime; it never replaces USB drivers (unlike tools such as Zadig).

### Usage Notes

- **Avoid Active Updates or Writes**: Entering Recovery/DFU reboots your device. Make sure your iPhone is **not installing an iOS update, backing up, or writing critical files**, and has sufficient battery.
- **Connect One Device Directly**: Keep only the target iPhone connected, ideally directly to a motherboard USB port rather than an unstable hub/adapter.
- **How to Safely Exit DFU**: DFU is a temporary BootROM hardware waiting state; as long as no restore is started, nothing on your device is changed. To exit DFU, perform a standard force restart (**quickly press Volume Up → quickly press Volume Down → hold the Side button until the Apple logo appears**) to boot right back into iOS with all data intact.

---

## Risk Notice & Disclaimer

> **Notice: By downloading, installing, or using this software (including prebuilt installers and source code), you acknowledge that you have read and agree to the notes and disclaimer below.**

### Usage Tips & Rare Edge Cases

1. **Low-Probability Recovery Mode Loop (`auto-boot` State)**: Clicking **Enter Recovery Mode** reboots the device via Apple's official protocol, which temporarily sets the NVRAM flag `auto-boot=false`. Previously, unplugging the USB cable or closing the app right after entering Recovery Mode could leave the device rebooting back to the Recovery screen. **The current release automatically restores `auto-boot=true` immediately upon confirming Recovery Mode and adds a one-click "Exit Recovery Mode" button, greatly reducing the chance of this occurring.**
2. **Easy Recovery If Your iPhone Stays on the Recovery Screen**:
   - Reconnect the USB cable and click **Exit Recovery Mode** in DFUassistant to reboot normally back into iOS;
   - Or use Apple's official tools (Apple Devices / iTunes / Finder) or `irecovery` to exit Recovery Mode;
   - When performing a force restart, **release the Side button as soon as the Apple logo appears** (continuing to hold on newer iOS versions re-triggers Recovery Mode).
   - Important: Unless you have a full backup, **do not** click "Restore iPhone" in Apple's official tools, as restoring erases all device data.
3. **General Recommendation**: This tool only detects USB state and guides button timing — it **never flashes, erases, or alters iOS or personal data**. As good practice, avoid running it during system updates and keep regular backups of important data.

### Disclaimer

- This software is a free, open-source utility provided strictly **"AS IS"**, without warranty of any kind, express or implied.
- This project is not affiliated with, authorized by, or endorsed by Apple Inc. `iPhone`, `iOS`, `DFU`, and related marks are trademarks of their respective owners.
- To the maximum extent permitted by applicable law, the authors and contributors shall not be liable for any direct, indirect, incidental, or consequential damages (including device issues, data loss, or lost time) arising from the use or misuse of this software.
- **By downloading, installing, or using this software, you agree to this disclaimer and assume all associated risks.**
