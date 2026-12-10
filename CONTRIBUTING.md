# Contributing to DFUassistant / 参与贡献

Thank you for your interest in contributing to **DFUassistant**!  
感谢你关注并愿意参与 **DFUassistant** 的改进！

## Ways to Contribute / 贡献方式

- **Bug Reports**: Use the Bug Report issue template and include your OS (Windows 10/11 or Linux distro), iPhone model, iOS version, cable type, and app version.
- **Feature Requests**: Use the Feature Request issue template and describe your use case clearly.
- **Pull Requests**: Bug fixes, Linux/Windows detection improvements, UI/UX refinements, and documentation improvements are welcome.

## Development & Testing / 开发与测试

### Windows

```powershell
python -B -m unittest -v
```

Build the Windows installer (requires 64-bit CPython with Tcl/Tk and Inno Setup 6):

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 -ISCC "<path-to-ISCC.exe>"
```

### Linux (Debian / Ubuntu)

```bash
sudo apt-get install -y python3-tk xvfb desktop-file-utils
xvfb-run -a python3 -B -m unittest -v
```

Build the `.deb` package:

```bash
bash packaging/build-deb.sh
```

## Guidelines / 提交规范

- Keep Windows and Linux documentation clearly separated in `README.md` and `README.en.md`.
- Maintain zero external runtime dependencies beyond Python's standard library (`tkinter`, `ctypes`) and OS-native Apple / `libimobiledevice` tools.
- Never add firmware-flashing, device-erasing, or driver-replacing functionality.
- Ensure all unit tests pass on both Windows and Linux before opening a PR.
- Keep commits focused and descriptive (e.g., `fix(linux): ...`, `feat(ui): ...`, `docs: ...`).
