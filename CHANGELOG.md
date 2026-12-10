# Changelog / 更新日志

## v1.3.0 (2026-12-10)
- **UI/UX**: Sleek fully rounded cyber-aurora design with 3-stage live workflow stepper (`Connect → Recovery → DFU Mode`), stadium pill buttons with vector icons, rounded countdown pod, rounded neon phase banner, and enhanced iPhone X showcase stage.
- **Windows**: Enabled native HiDPI awareness (`SetProcessDpiAwareness`), explicit Win32 `WM_SETICON` titlebar/taskbar icon binding, seamless Windows 11 titlebar theming, and 64-bit safe single-instance mutex handle typing.
- **Dual-OS**: Full dynamic Chinese/English re-translation across all intro, active guide, success, and failure screens; honest Exit Recovery timeout detection; updated `install.sh` to install scalable SVG and refresh icon/desktop caches.
- **Docs**: Added bilingual repository switcher (`README.md` / `README.en.md`), MIT `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, and issue/PR templates.

## v1.2.6 (2026-12-10)
- Fixed missing Windows titlebar icon by preventing `iconphoto` from overwriting multi-resolution `.ico` and binding `WM_SETICON`.
- Upgraded typography priority (`MiSans`, `HarmonyOS Sans SC`, `Noto Sans SC`, `Segoe UI Variable`, `Cascadia Code`) and rounded Bento cards / pill controls.
- Automatically reset `auto-boot=true` upon confirming Recovery Mode, added one-click **Exit Recovery Mode**, and extended Recovery Mode wait countdown to 25 seconds.

## v1.2.3 (2026-12-10)
- Fixed Linux iOS 16+ Recovery Mode rejection via `ctypes` fallback to `libimobiledevice-1.0.so.6` encrypted handshake (`lockdownd_client_new_with_handshake` + `lockdownd_enter_recovery`).
- Added 3-step manual Recovery Mode instructions on both Windows and Linux when auto-entry fails.

## v1.2.2 (2026-12-10)
- Simplified release installer filenames (`DFUassistant-<ver>-win.exe`, `DFUassistant-<ver>-linux.deb`).
- Improved Debian packaging compliance (maintainer scripts, `hicolor` icons, pure-vector SVG, `udev` rules, `StartupWMClass`, single-instance lock, adaptive window sizing) and added GitHub Actions CI.

## v1.2.1 (2026-12-10)
- Added Linux `05ac:1881` (Apple Debug USB / KIS DFU) detection and cross-port re-enumeration support.

## v1.2.0 (2026-12-10)
- Added Simplified Chinese / English switcher and System / Light / Dark theme switcher with persistence.
- Replaced application icons and desktop shortcut icons across Windows and Linux.
- Improved Windows KIS/RSM DFU recognition and 20-second recovery countdown.

## v1.1.0 – v1.1.1 (2026-12-09)
- Initial Windows SetupAPI + `MobileDevice.dll` support and Linux `sysfs` / Netlink two-step DFU guidance.
