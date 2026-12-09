#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DFU 引导助手。

状态检测 / 自动进入恢复模式 / 两步按键 / 结果诊断。
"""

import json
import math
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from typing import NamedTuple, Optional

WINDOWS = sys.platform == "win32"
NO_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)

APPLE_VID = "05ac"
PID_DFU = "1227"
PID_KIS = "1881"
RECOVERY_PIDS = {"1280", "1281", "1282", "1283"}
NORMAL_PIDS = tuple(f"{pid:04x}" for pid in range(0x1290, 0x12b0))
USB_MODES = {
    PID_DFU: "dfu",
    **dict.fromkeys(RECOVERY_PIDS, "recovery"),
    **dict.fromkeys(NORMAL_PIDS, "normal"),
    PID_KIS: "kis",
}
USB_ROOT = Path("/sys/bus/usb/devices")
USB_PORT = re.compile(r"\d+-\d+(?:\.\d+)*")
# Linux netlink.h; Python does not always expose this protocol constant.
NETLINK_KOBJECT_UEVENT = 15
GUIDE_POLL_MS = 50

HOLD_BOTH_SECONDS = 5
HOLD_VOL_DOWN_SECONDS = 10
RECOVERY_RESTART_MS = 2500
RECOVERY_RESTART_CUTOFF_MS = 4250
RECOVERY_COMMAND_TIMEOUT = 0.65
RESULT_TIMEOUT_SECONDS = 15
AUTO_RECOVERY_POLL_SECONDS = 20
AUTO_RECOVERY_TIMEOUT_SECONDS = 10

C = {
    "bg": "#0d1117",
    "panel": "#161b22",
    "panel2": "#1f2630",
    "border": "#30363d",
    "fg": "#e6edf3",
    "text": "#c9d1d9",
    "muted": "#8b949e",
    "accent": "#58a6ff",
    "green": "#3fb950",
    "amber": "#d29922",
    "red": "#f85149",
    "yellow": "#f2cc60",
    "button": "#21262d",
}

MODE_INFO = {
    "dfu": ("DFU", "05ac:1227", C["green"]),
    "recovery": ("恢复模式", "USB", C["amber"]),
    "normal": ("正常模式", "USB", C["accent"]),
    "kis": ("Apple KIS", "05ac:1881", C["amber"]),
    "none": ("未检测到", "—", C["muted"]),
    "unknown": ("USB 状态暂不可读", "—", C["muted"]),
    "other": ("其他 USB 模式", "—", C["muted"]),
}

# Board IDs in ProductType order, from libirecovery's device database.
IPHONE_BOARDS = (
    (10, 0x8015, {1: 0x02, 2: 0x04, 3: 0x06, 4: 0x0A, 5: 0x0C, 6: 0x0E}),
    (11, 0x8020, {2: 0x0E, 4: 0x0A, 6: 0x1A, 8: 0x0C}),
    (12, 0x8030, {1: 0x04, 3: 0x06, 5: 0x02, 8: 0x10}),
    (13, 0x8101, {1: 0x0A, 2: 0x0C, 3: 0x0E, 4: 0x08}),
    (14, 0x8110, {2: 0x0C, 3: 0x0E, 4: 0x08, 5: 0x0A, 6: 0x10, 7: 0x18, 8: 0x1A}),
    (15, 0x8120, {2: 0x0C, 3: 0x0E, 4: 0x08, 5: 0x0A}),
    (16, 0x8130, {1: 0x04, 2: 0x06}),
    (17, 0x8140, {1: 0x0C, 2: 0x0E, 3: 0x08, 4: 0x0A, 5: 0x04}),
    (18, 0x8150, {1: 0x0C, 2: 0x0E, 3: 0x08, 4: 0x0A}),
)
PRODUCT_BY_BOARD = {
    (chip, board): f"iPhone{family},{variant}"
    for family, chip, models in IPHONE_BOARDS
    for variant, board in models.items()
}
SUPPORTED_PRODUCTS = {product.casefold() for product in PRODUCT_BY_BOARD.values()}
SUPPORTED_TEXT = "支持 iPhone 8／8 Plus、X 至 17 系列、Air 和 SE（第 2、3 代）。"
STEPS = (
    ("同时按住侧边键和音量减", f"按满 {HOLD_BOTH_SECONDS} 秒"),
    ("松开侧边键，继续按住音量减", f"最多 {HOLD_VOL_DOWN_SECONDS} 秒"),
    ("全部松开，继续检测 DFU", f"最多 {RESULT_TIMEOUT_SECONDS} 秒"),
)


def _supported_product(product):
    return product.casefold() in SUPPORTED_PRODUCTS


class UsbReading(NamedTuple):
    mode: str
    devnum: Optional[int] = None


class GuideTarget(NamedTuple):
    port: Path | str
    devpath: str
    devnum: int


def _windows_devices():
    from win_usb import present_apple_devices
    return present_apple_devices()


class _WindowsRestoreWatcher:
    """Background bridge to MobileDevice.dll DFU/Recovery notifications on Windows."""

    def __init__(self):
        self._lock = threading.Lock()
        self._dfu = {}
        self._recovery = {}
        self._proc = None
        self._stopped = False

    def start(self):
        if not WINDOWS:
            return
        with self._lock:
            if self._proc is not None or self._stopped:
                return
            try:
                proc = subprocess.Popen(
                    _windows_helper_command("--watch-restore"),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, errors="replace", creationflags=NO_CONSOLE,
                )
            except OSError:
                self._stopped = True
                return
            self._proc = proc
        threading.Thread(target=self._reader, args=(proc,), daemon=True).start()

    def _reader(self, proc):
        try:
            assert proc.stdout is not None
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                event = msg.get("event")
                if event == "unavailable":
                    break
                key = (msg.get("ecid", 0), msg.get("location", 0))
                with self._lock:
                    if event == "dfu_add":
                        self._dfu[key] = msg
                    elif event == "dfu_remove":
                        self._dfu.pop(key, None)
                    elif event == "recovery_add":
                        self._recovery[key] = msg
                    elif event == "recovery_remove":
                        self._recovery.pop(key, None)
        except OSError:
            pass
        finally:
            with self._lock:
                if self._proc is proc:
                    self._proc = None
                    self._dfu.clear()
                    self._recovery.clear()
            try:
                proc.wait(timeout=0.5)
            except (OSError, subprocess.SubprocessError):
                pass

    def dfu_devices(self):
        with self._lock:
            return tuple(self._dfu.values())

    def recovery_devices(self):
        with self._lock:
            return tuple(self._recovery.values())

    def stop(self):
        with self._lock:
            self._stopped = True
            proc, self._proc = self._proc, None
            self._dfu.clear()
            self._recovery.clear()
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
        except OSError:
            pass
        threading.Thread(target=proc.wait, daemon=True).start()


_win_restore_watcher = None


def _win_restore_dfu_devices():
    watcher = _win_restore_watcher
    return watcher.dfu_devices() if watcher is not None else ()


def _win_restore_recovery_devices():
    watcher = _win_restore_watcher
    return watcher.recovery_devices() if watcher is not None else ()


def _windows_target_dfu(ecid, preexisting, reading, preexisting_usb_dfu=()):
    if not WINDOWS:
        return False
    target_left_recovery = reading.mode in ("none", "kis", "other")
    dfu_devices = _win_restore_dfu_devices()
    if dfu_devices:
        if ecid is not None and any(dev.get("ecid") == ecid for dev in dfu_devices):
            return True
        new_devices = [dev for dev in dfu_devices
                       if (dev.get("ecid"), dev.get("location")) not in preexisting]
        if new_devices and target_left_recovery:
            if ecid is None or any(not dev.get("ecid") for dev in new_devices):
                return True
    if target_left_recovery:
        try:
            usb_devices = _windows_devices()
        except OSError:
            usb_devices = ()
        for dev in usb_devices:
            if dev.pid != PID_DFU or dev.instance in preexisting_usb_dfu:
                continue
            dev_ecid = _serial_number(dev.instance.rsplit("\\", 1)[-1], "ECID")
            if ecid is None or dev_ecid is None or dev_ecid == ecid:
                return True
    return False


def _probe_usb_port(port):
    if WINDOWS:
        try:
            devices = [d for d in _windows_devices() if d.port and d.port == port]
        except OSError:
            return UsbReading("unknown")
        if len(devices) == 1:
            item = devices[0]
            return UsbReading(USB_MODES.get(item.pid, "other"), item.devnum)
        return UsbReading("unknown" if devices else "none")
    try:
        devnum = int((port / "devnum").read_text().strip())
        vid = (port / "idVendor").read_text().strip().lower()
        pid = (port / "idProduct").read_text().strip().lower()
        if devnum != int((port / "devnum").read_text().strip()):
            return UsbReading("unknown")
        if not re.fullmatch(r"[0-9a-f]{4}", vid) or not re.fullmatch(r"[0-9a-f]{4}", pid):
            return UsbReading("unknown")
        return UsbReading(USB_MODES.get(pid, "other") if vid == APPLE_VID else "other", devnum)
    except FileNotFoundError:
        # Missing attributes on a still-present node are not a disconnect.
        try:
            port.stat()
        except FileNotFoundError:
            try:
                USB_ROOT.stat()
            except OSError:
                return UsbReading("unknown")
            return UsbReading("none")
        except OSError:
            pass
    except (OSError, ValueError):
        pass
    return UsbReading("unknown")


def _recovery_targets():
    if WINDOWS:
        try:
            return _windows_recovery_targets(_windows_devices())
        except OSError:
            return []
    targets = []
    try:
        for port in USB_ROOT.iterdir():
            if not USB_PORT.fullmatch(port.name):
                continue
            reading = _probe_usb_port(port)
            if reading.mode != "recovery":
                continue
            try:
                devpath = str(port.resolve(strict=True).relative_to("/sys"))
            except (OSError, ValueError):
                # A recovery device vanished while binding the target; don't pick another.
                return []
            targets.append(GuideTarget(port, f"/{devpath}", reading.devnum))
    except OSError:
        return []
    return targets


def _windows_recovery_targets(devices):
    return [GuideTarget(d.port, d.instance, d.devnum) for d in devices
            if d.pid in RECOVERY_PIDS and d.port]


def _read_recovery_serial(target):
    if WINDOWS:
        return target.devpath.rsplit("\\", 1)[-1] if target in _recovery_targets() else ""
    reading = UsbReading("recovery", target.devnum)
    if _probe_usb_port(target.port) != reading:
        return ""
    try:
        serial = (target.port / "serial").read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return ""
    return serial if _probe_usb_port(target.port) == reading else ""


def _serial_number(serial, field):
    match = re.search(rf"(?:^|[\s_&]){field}[:_]([0-9a-f]{{1,16}})(?=[\s_&]|$)", serial, re.I)
    return int(match[1], 16) if match else None


def _read_recovery_ecid(target):
    return _serial_number(_read_recovery_serial(target), "ECID") or None


def _query_recovery_info(exe, ecid):
    try:
        out = subprocess.run(
            [exe, "-i", hex(ecid), "-q"], capture_output=True,
            text=True, errors="replace", timeout=2, creationflags=NO_CONSOLE,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    info = {}
    for line in out.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            info[key.strip().lower()] = value.strip()
    return info


def _lockdown_value(exe, udid, key):
    result = subprocess.run(
        [exe, "-u", udid, "-k", key], capture_output=True,
        text=True, errors="replace", timeout=5, creationflags=NO_CONSOLE,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def _target_usb_event(data, target):
    fields = dict(field.split("=", 1) for field in data.decode("ascii", "replace").split("\0") if "=" in field)
    if (fields.get("SUBSYSTEM") != "usb" or fields.get("DEVTYPE") != "usb_device"
            or fields.get("DEVPATH") != target.devpath):
        return None
    try:
        action = fields.get("ACTION")
        if action == "remove":
            devnum = fields.get("DEVNUM")
            if devnum is None or int(devnum) == target.devnum:
                return "remove"
        elif action == "add":
            vid, pid, *_ = fields.get("PRODUCT", "").split("/")
            if (int(vid, 16), int(pid, 16)) == (int(APPLE_VID, 16), int(PID_DFU, 16)):
                return "dfu"
    except ValueError:
        pass
    return None


def _pids_from_sysfs():
    base = USB_ROOT
    if not os.path.isdir(base):
        return None
    try:
        entries = os.listdir(base)
    except OSError:
        return None
    pids = set()
    for name in entries:
        dev = os.path.join(base, name)
        try:
            with open(os.path.join(dev, "idVendor"), "r", encoding="ascii", errors="ignore") as f:
                if f.read().strip().lower() != APPLE_VID:
                    continue
            with open(os.path.join(dev, "idProduct"), "r", encoding="ascii", errors="ignore") as f:
                pids.add(f.read().strip().lower())
        except OSError:
            continue
    return pids


def _pids_from_lsusb():
    exe = shutil.which("lsusb")
    if not exe:
        return None
    try:
        out = subprocess.run([exe], capture_output=True, text=True, errors="replace", timeout=5, creationflags=NO_CONSOLE).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return {m.lower() for m in re.findall(r"ID\s+05ac:([0-9a-fA-F]{4})", out)}


def _detected_pids():
    if WINDOWS:
        try:
            return {d.pid for d in _windows_devices()}
        except OSError:
            return set()
    pids = _pids_from_sysfs()
    if pids is None:
        pids = _pids_from_lsusb()
    return pids or set()


def _mode_from_pids(pids):
    for pid, mode in USB_MODES.items():
        if pid in pids:
            return mode
    return "none"


def detect_mode():
    return _mode_from_pids(_detected_pids())


def _read_global_status():
    if WINDOWS:
        try:
            devices = _windows_devices()
        except OSError:
            return "unknown", False, ()
        pids = {d.pid for d in devices}
        if _win_restore_dfu_devices():
            pids.add(PID_DFU)
        return _mode_from_pids(pids), bool(RECOVERY_PIDS.intersection(pids)), tuple(_windows_recovery_targets(devices))
    pids = _detected_pids()
    has_recovery = bool(RECOVERY_PIDS.intersection(pids))
    return _mode_from_pids(pids), has_recovery, tuple(_recovery_targets()) if has_recovery else ()


def _send_linux_recovery():
    cli, info, enter = map(shutil.which, ("idevice_id", "ideviceinfo", "ideviceenterrecovery"))
    if not all((cli, info, enter)):
        return "runtime", "", None
    result = subprocess.run([cli, "-l"], capture_output=True, text=True, errors="replace", timeout=5)
    if result.returncode:
        return "service", "", None
    udids = {line.strip().lower() for line in result.stdout.splitlines()
             if re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{8}-[0-9a-fA-F]{16})", line.strip())}
    if len(udids) != 1:
        return ("multiple" if udids else "device"), "", None
    udid = udids.pop()
    product = _lockdown_value(info, udid, "ProductType")
    if not product:
        return "trust", "", None
    if not _supported_product(product):
        return "unsupported", product, None
    value = _lockdown_value(info, udid, "UniqueChipID")
    if not re.fullmatch(r"[0-9]{1,20}", value) or not 0 < int(value) < 2**64:
        return "model", product, None
    result = subprocess.run([enter, udid], capture_output=True, text=True,
                            errors="replace", timeout=AUTO_RECOVERY_TIMEOUT_SECONDS)
    # Some older releases print an error but still exit zero.
    rejected = result.returncode or any(
        "Failed to enter recovery mode." in output for output in (result.stdout, result.stderr)
    )
    return ("rejected" if rejected else "sent"), product, int(value)


def _windows_helper_command(*args):
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    script = Path(__file__).resolve()
    bootstrap = (
        "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
        "runpy.run_path(sys.argv.pop(1),run_name='__main__')"
    )
    return [str(python), "-I", "-B", "-c", bootstrap, str(script.parent), str(script), *args]


def _windows_helper(*args, timeout=AUTO_RECOVERY_TIMEOUT_SECONDS):
    return subprocess.run(
        _windows_helper_command(*args), capture_output=True, text=True,
        timeout=timeout, creationflags=NO_CONSOLE,
    )


def _windows_recovery_details():
    try:
        result = _windows_helper("--identify-recovery", timeout=2.5)
        if result.returncode == 0:
            return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _find_recovery_target(ecid, previous):
    targets = _recovery_targets()
    for target in targets:
        if target in previous:
            continue
        actual = _read_recovery_ecid(target)
        if actual is None and WINDOWS and len(targets) == 1:
            watched = _win_restore_recovery_devices()
            if len(watched) == 1 and watched[0].get("ecid"):
                actual = watched[0]["ecid"]
            else:
                details = _windows_recovery_details()
                if details and _recovery_targets() == [target]:
                    actual = details[0]
        if actual == ecid:
            return target
    return None


def rounded_rect(canvas, x0, y0, x1, y1, r, **kwargs):
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    points = [
        x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r,
        x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
        x0, y1, x0, y1 - r, x0, y0 + r, x0, y0,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def _asset_path(name):
    base = Path(__file__).resolve().parent
    for folder in (base, base / "packaging"):
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


class DFUGuideApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DFU 引导助手")
        self.geometry("1080x720")
        self.minsize(900, 640)
        self.configure(bg=C["bg"])
        self.family = self._pick_family()
        self.mono = self._pick_mono()

        self.mode = "none"
        self._has_recovery = False
        self._recovery_ports = ()
        self.state = "intro"
        self._seq = 0
        self._guide_token = 0
        self._guide_target = None
        self._guide_ecid = None
        self._guide_preexisting_dfu = set()
        self._guide_preexisting_usb_dfu = set()
        self._guide_socket = None
        self._guide_mode = "unknown"
        self._verified_recovery = None
        self._device_identity = "iPhone"
        self._hold_started_at = None
        self._volume_started_at = None
        self._recovery_left_at = None
        self._restart_proc = None
        self._restart_note = ""
        self._auto_token = 0
        self._auto_busy = False
        self._auto_wait_deadline = None
        self._closing = False
        self._events = queue.Queue()
        self._bar_frac = 0.0
        self._bar_color = C["accent"]
        self._phone_buttons = {}
        self._phone_labels = {}
        self._screen_text = None
        self._icon_image = None
        self._header_logo = None

        self._apply_window_icon()
        self._build_ui()
        self._start_detector()
        self.after(100, self._drain_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.show_intro()

    # ---------- 外观 ----------

    def _apply_window_icon(self):
        if WINDOWS:
            ico = _asset_path("dfuassistant.ico")
            if ico is not None:
                try:
                    self.iconbitmap(default=str(ico))
                except tk.TclError:
                    pass
        png = _asset_path("dfuassistant.png")
        if png is not None:
            try:
                self._icon_image = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icon_image)
            except tk.TclError:
                self._icon_image = None

    def _pick_family(self):
        installed = set(tkfont.families(self))
        for name in (
            "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
            "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei",
            "PingFang SC", "DejaVu Sans",
        ):
            if name in installed:
                return name
        return "TkDefaultFont"

    def _pick_mono(self):
        installed = set(tkfont.families(self))
        for name in ("JetBrains Mono", "DejaVu Sans Mono", "Consolas", "Liberation Mono", "Courier New"):
            if name in installed:
                return name
        return self.family

    def _build_ui(self):
        header = tk.Frame(self, bg=C["bg"])
        header.pack(fill="x", padx=26, pady=(18, 6))
        logo_path = _asset_path("dfuassistant-header.png")
        if logo_path is not None:
            try:
                self._header_logo = tk.PhotoImage(file=str(logo_path))
                tk.Label(header, image=self._header_logo, bg=C["bg"], bd=0).pack(side="left", padx=(0, 10))
            except tk.TclError:
                self._header_logo = None
        tk.Label(header, text="DFU 引导助手", bg=C["bg"], fg=C["fg"],
                 font=(self.family, 19, "bold")).pack(side="left")
        tk.Label(header, text="支持 iPhone 8／X 至 17 系列、Air 与 SE（第 2、3 代）", bg=C["bg"],
                 fg=C["muted"], font=(self.family, 10)).pack(side="left", padx=(14, 0), pady=(7, 0))

        status_box = tk.Frame(header, bg=C["bg"])
        status_box.pack(side="right")
        self.dot = tk.Canvas(status_box, width=16, height=16, bg=C["bg"], highlightthickness=0)
        self.dot.pack(side="left")
        self.status_lbl = tk.Label(status_box, text="检测中…", bg=C["bg"],
                                   fg=C["muted"], font=(self.family, 11, "bold"))
        self.status_lbl.pack(side="left", padx=(4, 0))

        body = tk.Frame(self, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=26, pady=(6, 0))

        left = tk.Frame(body, bg=C["panel"], highlightbackground=C["border"], highlightthickness=1)
        left.pack(side="left", fill="y")
        self.phone = tk.Canvas(left, width=352, height=470, bg=C["panel"], highlightthickness=0)
        self.phone.pack(padx=6, pady=6)
        self._draw_phone()

        right = tk.Frame(body, bg=C["panel"], highlightbackground=C["border"], highlightthickness=1)
        right.pack(side="left", fill="both", expand=True, padx=(16, 0))

        self.title_lbl = tk.Label(right, text="", bg=C["panel"], fg=C["fg"],
                                  font=(self.family, 23, "bold"), anchor="w", justify="left")
        self.title_lbl.pack(fill="x", padx=28, pady=(26, 10))

        self.info = tk.Text(right, bg=C["panel"], fg=C["text"], bd=0, highlightthickness=0,
                            relief="flat", wrap="word", cursor="arrow", insertwidth=0,
                            font=(self.family, 12), spacing1=1, spacing3=2)
        self.info.pack(fill="both", expand=True, padx=28, pady=(0, 18))
        self.info.configure(state="disabled")
        self._configure_info_tags()

        footer = tk.Frame(self, bg=C["panel"], highlightbackground=C["border"], highlightthickness=1)
        footer.pack(fill="x", padx=26, pady=(14, 22))

        row = tk.Frame(footer, bg=C["panel"])
        row.pack(fill="x", padx=26, pady=(16, 10))

        count_box = tk.Frame(row, bg=C["panel"])
        count_box.pack(side="left")
        self.count_lbl = tk.Label(count_box, text="—", bg=C["panel"], fg=C["accent"],
                                  font=(self.mono, 52, "bold"), width=3, anchor="e")
        self.count_lbl.pack(side="left")
        self.count_unit = tk.Label(count_box, text="", bg=C["panel"], fg=C["muted"],
                                   font=(self.family, 11))
        self.count_unit.pack(side="left", anchor="s", pady=(0, 14))

        btn_box = tk.Frame(row, bg=C["panel"])
        btn_box.pack(side="right")
        self.btn_primary = tk.Button(btn_box, text="", bg=C["accent"], fg="#0b1220",
                                     activebackground="#79b8ff", activeforeground="#0b1220",
                                     font=(self.family, 11, "bold"), relief="flat", bd=0,
                                     padx=20, pady=10, cursor="hand2")
        self.btn_secondary = tk.Button(btn_box, text="", bg=C["button"], fg=C["fg"],
                                       activebackground=C["panel2"], activeforeground=C["fg"],
                                       font=(self.family, 11), relief="flat", bd=0,
                                       padx=16, pady=10, cursor="hand2")

        text_box = tk.Frame(row, bg=C["panel"])
        text_box.pack(side="left", fill="both", expand=True, padx=(20, 16))
        self.phase_lbl = tk.Label(text_box, text="准备就绪", bg=C["panel"], fg=C["fg"],
                                  font=(self.family, 16, "bold"), anchor="w", justify="left")
        self.phase_lbl.pack(fill="x", anchor="w")
        self.sub_lbl = tk.Label(text_box, text="", bg=C["panel"], fg=C["muted"],
                                font=(self.family, 10), anchor="w", justify="left")
        self.sub_lbl.pack(fill="x", anchor="w", pady=(3, 0))

        self.bar = tk.Canvas(footer, height=8, bg=C["panel"], highlightthickness=0)
        self.bar.pack(fill="x", padx=26, pady=(0, 16))
        self.bar.bind("<Configure>", lambda _e: self._draw_bar())

        # 底部倒计时区优先占位，窗口变小时也不被正文挤掉。
        body.pack_forget()
        footer.pack_forget()
        footer.pack(side="bottom", fill="x", padx=26, pady=(14, 22))
        body.pack(fill="both", expand=True, padx=26, pady=(6, 0))

    def _configure_info_tags(self):
        self.info.tag_configure("h", font=(self.family, 15, "bold"), foreground=C["fg"],
                                spacing1=12, spacing3=5)
        self.info.tag_configure("p", font=(self.family, 12), foreground=C["text"],
                                spacing1=2, spacing3=5)
        self.info.tag_configure("dim", font=(self.family, 11), foreground=C["muted"],
                                spacing1=5, spacing3=7)
        self.info.tag_configure("ok", font=(self.family, 12, "bold"), foreground=C["green"],
                                spacing1=4, spacing3=6)
        self.info.tag_configure("warn", font=(self.family, 12, "bold"), foreground=C["amber"],
                                spacing1=4, spacing3=6)
        self.info.tag_configure("bad", font=(self.family, 12, "bold"), foreground=C["red"],
                                spacing1=4, spacing3=6)
        self.info.tag_configure("step", font=(self.family, 12), foreground=C["text"],
                                lmargin1=6, lmargin2=20, spacing1=3, spacing3=4)
        self.info.tag_configure("step_on", font=(self.family, 13, "bold"), foreground=C["yellow"],
                                lmargin1=6, lmargin2=20, spacing1=4, spacing3=5)
        self.info.tag_configure("mono", font=(self.mono, 11), foreground="#9fb3c8",
                                lmargin1=12, lmargin2=12, spacing1=2, spacing3=5)

    def _draw_phone(self):
        c = self.phone
        c.delete("all")
        x0, y0, x1, y1 = 120, 30, 280, 426
        rounded_rect(c, x0 - 7, y0 - 7, x1 + 7, y1 + 7, 42, fill="#090d12", outline="")
        rounded_rect(c, x0, y0, x1, y1, 34, fill="#0e141c", outline=C["border"], width=2)
        rounded_rect(c, x0 + 10, y0 + 10, x1 - 10, y1 - 10, 26,
                     fill="#070b10", outline="#1d2633", width=1)
        rounded_rect(c, 174, 38, 226, 52, 7, fill="#0e141c", outline="")
        c.create_line(190, 45, 210, 45, fill="#2a3644", width=2)
        c.create_oval(216, 42, 222, 48, fill="#1d2633", outline="")

        c.create_text(200, 88, text=self._device_identity, fill=C["muted"],
                      font=(self.family, 9), width=150, justify="center")
        self._screen_text = c.create_text(200, 146, text="等待连接", fill=C["muted"],
                                          font=(self.family, 13, "bold"), width=132,
                                          justify="center")
        c.create_line(178, 400, 222, 400, fill="#2a3644", width=3)

        def button(x0b, y0b, x1b, y1b, key):
            item = rounded_rect(c, x0b, y0b, x1b, y1b, 3,
                                fill="#2b3440", outline="#46525f", width=1)
            self._phone_buttons[key] = item

        button(111, 140, 120, 186, "volup")
        button(111, 198, 120, 244, "voldown")
        button(280, 150, 289, 246, "side")

        def label(x, y, text, key):
            item = c.create_text(x, y, text=text, fill=C["muted"], font=(self.family, 10),
                                 anchor="e" if x < 200 else "w")
            self._phone_labels[key] = item

        label(104, 163, "音量 +", "volup")
        label(104, 221, "音量 −", "voldown")
        label(296, 191, "侧边键", "side")
        c.create_line(107, 163, 112, 163, fill="#46525f")
        c.create_line(107, 221, 112, 221, fill="#46525f")
        c.create_line(289, 191, 294, 191, fill="#46525f")

    def _show_product(self, product):
        identity = product or "iPhone"
        if self._device_identity != identity:
            self._device_identity = identity
            self._draw_phone()

    def _refresh_status(self):
        if self._guide_target is not None or self.state == "done":
            mode = self._guide_mode
        else:
            mode = "recovery" if self.state == "intro" and self._has_recovery else self.mode
        name, code, color = MODE_INFO[mode]
        self.dot.delete("all")
        self.dot.create_oval(2, 2, 14, 14, fill=color, outline="")
        self.status_lbl.config(text=f"{name}  {code}", fg=color)

    # ---------- 状态检测 ----------

    def _start_detector(self):
        global _win_restore_watcher
        if WINDOWS:
            _win_restore_watcher = _WindowsRestoreWatcher()
            _win_restore_watcher.start()
        threading.Thread(target=self._detector_loop, daemon=True).start()

    def _detector_loop(self):
        last = None
        while not self._closing:
            try:
                status = _read_global_status()
            except Exception:
                status = ("none", False, ())
            if status != last:
                last = status
                self._events.put(("mode", status))
            time.sleep(0.5)

    def _drain_events(self):
        if self._closing:
            return
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            self._handle_event(event)
        self.after(100, self._drain_events)

    def _handle_event(self, event):
        kind = event[0]
        if kind == "mode":
            status = event[1]
            if status == (self.mode, self._has_recovery, self._recovery_ports):
                return
            self.mode, self._has_recovery, self._recovery_ports = status
            if self.state == "intro":
                self.show_intro()
            elif self._guide_target is None and self.state != "done":
                self._refresh_status()
            return
        if kind.startswith("auto_"):
            self._handle_auto_event(event)
            return
        if kind.startswith("helper_"):
            token = event[1]
            if token != self._guide_token:
                return
            if kind == "helper_ok":
                self._restart_note = f"{self._restart_note} 已发送重启指令。"
                if self.state == "hold_both" and self._recovery_left_at is None:
                    self._set_sub(f"{self._restart_note} 继续按住两键")
            elif kind == "helper_fail":
                self._restart_note += " 辅助重启未完成。"
                if self.state == "hold_both" and self._recovery_left_at is None:
                    self._set_sub(f"{self._restart_note} 继续按住两键")

    # ---------- 通用面板 ----------

    def _set_info(self, blocks):
        self.info.configure(state="normal")
        self.info.delete("1.0", "end")
        for text, tag in blocks:
            self.info.insert("end", text + "\n", tag)
        self.info.configure(state="disabled")

    def _render_steps(self, steps, active_index):
        blocks = []
        for index, (action, timing) in enumerate(steps):
            active = index == active_index
            prefix = "▶" if active else "  "
            suffix = f"    {timing}" if timing else ""
            blocks.append((f"{prefix} {index + 1}. {action}{suffix}",
                           "step_on" if active else "step"))
        self._set_info(blocks)

    def _set_buttons(self, primary, secondary):
        self.btn_primary.pack_forget()
        self.btn_secondary.pack_forget()
        if primary:
            text, command = primary
            self.btn_primary.config(text=text, command=command)
            self.btn_primary.pack(side="right")
        if secondary:
            text, command = secondary
            self.btn_secondary.config(text=text, command=command)
            self.btn_secondary.pack(side="right", padx=(0, 10))

    def _set_phase(self, text, color, banner=False):
        self.phase_lbl.config(
            text=text,
            fg=C["bg"] if banner else color,
            bg=color if banner else C["panel"],
            font=(self.family, 18 if banner else 16, "bold"),
            padx=12 if banner else 0,
            pady=4 if banner else 0,
        )

    def _set_sub(self, text):
        self.sub_lbl.config(text=text)

    def _set_count(self, text, color, unit=""):
        self.count_lbl.config(text=text, fg=color)
        self.count_unit.config(text=unit)

    def _set_bar(self, fraction, color):
        self._bar_frac = max(0.0, min(1.0, fraction))
        self._bar_color = color
        self._draw_bar()

    def _draw_bar(self):
        c = self.bar
        c.delete("all")
        width = max(c.winfo_width(), 1)
        height = max(c.winfo_height(), 8)
        c.create_rectangle(0, 2, width, height - 2, fill=C["panel2"], outline="")
        filled = int(width * self._bar_frac)
        if filled > 2:
            c.create_rectangle(0, 2, filled, height - 2, fill=self._bar_color, outline="")

    def _set_screen(self, text, color=None):
        if self._screen_text is not None:
            self.phone.itemconfigure(self._screen_text, text=text, fill=color or C["muted"])

    def set_highlight(self, keys):
        keys = set(keys)
        for key, item in self._phone_buttons.items():
            active = key in keys
            self.phone.itemconfigure(item,
                                     fill=C["yellow"] if active else "#2b3440",
                                     outline=C["yellow"] if active else "#46525f",
                                     width=3 if active else 1)
            self.phone.itemconfigure(self._phone_labels[key],
                                     fill=C["yellow"] if active else C["muted"])

    # ---------- 首页 ----------

    def _rescan(self):
        self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
        self.show_intro()

    def show_intro(self, note=None, note_level="ok"):
        self._stop_guide_watch()
        self._seq += 1
        self._auto_token += 1
        self._auto_busy = False
        self._auto_wait_deadline = None
        self.state = "intro"
        self._set_buttons(None, None)
        self._set_bar(0.0, C["accent"])
        self._set_count("—", C["accent"], "")
        self._set_phase("准备就绪", C["fg"])
        self._set_sub("")
        self.set_highlight(())
        self._refresh_status()
        if self._verified_recovery and self._verified_recovery[0] not in self._recovery_ports:
            self._verified_recovery = None
        self._show_product(self._verified_recovery[1] if self._verified_recovery else "")

        blocks = [(note, note_level)] if note else []
        primary = ("重新检测", self._rescan)
        secondary = None
        if self._has_recovery:
            title, screen, color = "设备在恢复模式", "恢复模式", C["amber"]
            if len(self._recovery_ports) > 1:
                blocks.append(("检测到多台恢复模式设备。请只连接目标设备。", "warn"))
            elif not self._recovery_ports:
                blocks.append(("无法确认 USB 端口。请重新连接。", "warn"))
            else:
                target = self._recovery_ports[0]
                for step, timing in STEPS[:2]:
                    blocks.append((f"{step} · {timing}", "step"))
                blocks.append((SUPPORTED_TEXT, "dim"))
                primary = ("开始两步引导", lambda: self.start_two_step(target))
        elif self.mode == "dfu":
            title, screen, color = "设备已在 DFU", "DFU", C["green"]
            primary = ("关闭", self._on_close)
        elif self.mode == "normal":
            title, screen, color = "设备在正常模式", "正常模式", C["accent"]
            primary = ("进入恢复模式", self.start_auto_recovery)
            blocks.append(("请解锁并信任此电脑。", "p"))
            blocks.append((SUPPORTED_TEXT, "dim"))
        else:
            title, screen, color = "未检测到设备", "未连接", C["muted"]
            blocks.append(("请用 USB 数据线连接设备。", "p"))
            if self.mode == "unknown":
                title = "暂时无法读取 USB 状态"
        self.title_lbl.config(text=title)
        self._set_info(blocks)
        self._set_screen(screen, color)
        self._set_buttons(primary, secondary)

    # ---------- 自动进恢复模式 ----------

    def start_auto_recovery(self):
        if self.state != "intro" or self.mode != "normal":
            return
        self._seq += 1
        self._auto_token += 1
        token = self._auto_token
        self._auto_busy = True
        self._auto_wait_deadline = None
        self.state = "busy"
        self.title_lbl.config(text="正在尝试进入恢复模式")
        self._set_info([("请保持 USB 连接。", "p")])
        self.set_highlight(())
        self._set_screen("正在切换…", C["accent"])
        self._set_phase("发送恢复模式指令", C["accent"])
        self._set_sub("")
        self._set_count("…", C["accent"], "")
        self._set_bar(0.2, C["accent"])
        self._set_buttons(None, None)
        threading.Thread(target=self._auto_recovery_worker, args=(token,), daemon=True).start()
        self.after(80, lambda: self._auto_anim(token))

    def _auto_recovery_worker(self, token):
        previous = set(_recovery_targets())
        try:
            if WINDOWS:
                result = _windows_helper("--enter-recovery")
                if result.returncode != 0:
                    raise ValueError("Windows recovery helper failed")
                status, product, ecid = json.loads(result.stdout)
            else:
                status, product, ecid = _send_linux_recovery()
        except subprocess.TimeoutExpired:
            status, product, ecid = "timeout", "", None
        except (OSError, ValueError, subprocess.SubprocessError):
            status, product, ecid = "service", "", None
        if status == "sent" and (not isinstance(ecid, int) or not 0 < ecid < 2**64):
            status = "model"
        if status != "sent":
            self._events.put(("auto_result", token, status))
            return
        deadline = time.monotonic() + AUTO_RECOVERY_POLL_SECONDS
        self._events.put(("auto_wait", token, deadline))
        while token == self._auto_token and not self._closing and time.monotonic() < deadline:
            target = _find_recovery_target(ecid, previous)
            if target:
                self._events.put(("auto_ok", token, target, product, ecid))
                return
            time.sleep(0.25)
        self._events.put(("auto_result", token, "unconfirmed"))

    def _auto_anim(self, token):
        if token != self._auto_token or not self._auto_busy:
            return
        if self._auto_wait_deadline is not None:
            remaining = max(0.0, self._auto_wait_deadline - time.monotonic())
            secs = max(1, math.ceil(remaining)) if remaining > 0 else 0
            self._set_count(str(secs), C["accent"], "秒")
            self._set_bar(1.0 - remaining / AUTO_RECOVERY_POLL_SECONDS, C["accent"])
            self._set_sub(f"正在检测恢复模式    剩余约 {secs} 秒（最长 {AUTO_RECOVERY_POLL_SECONDS} 秒）")
        else:
            self._set_bar(0.45 + 0.35 * math.sin(time.monotonic() * 3.0), C["accent"])
        self.after(80, lambda: self._auto_anim(token))

    def _handle_auto_event(self, event):
        kind = event[0]
        token = event[1]
        if token != self._auto_token or not self._auto_busy:
            return
        if kind == "auto_wait":
            self._auto_wait_deadline = event[2] if len(event) > 2 else time.monotonic() + AUTO_RECOVERY_POLL_SECONDS
            self._set_phase("等待设备进入恢复模式", C["accent"])
            self._set_count(str(AUTO_RECOVERY_POLL_SECONDS), C["accent"], "秒")
            self._set_bar(0.0, C["accent"])
            self._set_sub(f"正在检测恢复模式    剩余约 {AUTO_RECOVERY_POLL_SECONDS} 秒（最长 {AUTO_RECOVERY_POLL_SECONDS} 秒）")
            self._set_buttons(None, ("取消", self.show_intro))
            return
        if kind == "auto_ok":
            target, product, ecid = event[2:]
            self._verified_recovery = target, product, ecid
            self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
            if target in self._recovery_ports:
                self.bell()
                self.show_intro(note="已进入恢复模式。")
            else:
                self.show_intro(note="设备已离开恢复模式。", note_level="warn")
            return
        status = event[2].partition(":")[0]
        notes = {
            "runtime": "请安装 Apple 设备支持组件后重试。" if WINDOWS else "请安装 libimobiledevice-utils。",
            "service": "无法连接设备服务。请重新连接 USB。",
            "device": "无法确认 USB 设备。请重新连接。",
            "multiple": "请只连接一台设备。",
            "connect": "连接失败。请重新插拔 USB。",
            "trust": "请解锁 iPhone 并信任此电脑。",
            "model": "无法读取设备型号或标识。",
            "unsupported": SUPPORTED_TEXT,
            "rejected": "设备拒绝进入恢复模式。",
            "timeout": "恢复模式请求超时。",
            "unconfirmed": "未检测到这台设备进入恢复模式。",
        }
        self.show_intro(note=notes.get(status, notes["service"]), note_level="warn")

    # ---------- 两步引导 ----------

    def start_two_step(self, target):
        if self.state != "intro":
            return
        self._guide_token += 1
        token = self._guide_token
        self._guide_target = target
        self._guide_mode = "recovery"
        # Subscribe before revalidating, so a fast USB transition isn't lost at Start.
        self._open_guide_socket(token)
        targets = _recovery_targets()
        if len(targets) > 1:
            note = "检测到多台恢复模式设备。请只保留要引导的手机。"
        elif targets != [target]:
            self._check_guide_usb(token)
            if token != self._guide_token:  # DFU already appeared at the displayed port.
                return
            note = "设备已变化，请重试。"
        else:
            self._restart_note = ""
            exe = None if WINDOWS else shutil.which("irecovery")
            ecid = _read_recovery_ecid(target)
            serial = _read_recovery_serial(target)
            product = PRODUCT_BY_BOARD.get((_serial_number(serial, "CPID"), _serial_number(serial, "BDID")))
            if self._verified_recovery and target == self._verified_recovery[0]:
                _, product, ecid = self._verified_recovery
            elif not WINDOWS and exe and ecid and not product:
                info = _query_recovery_info(exe, ecid)
                product = info.get("producttype") or info.get("product")
            if WINDOWS and not product:
                watched = _win_restore_recovery_devices()
                if len(watched) == 1 and (ecid is None or ecid == watched[0].get("ecid")):
                    ecid = watched[0].get("ecid") or ecid
                    product = PRODUCT_BY_BOARD.get((watched[0].get("chip"), watched[0].get("board")))
            if WINDOWS and not product:
                details = _windows_recovery_details()
                if details and (ecid is None or ecid == details[0]):
                    ecid, chip, board = details
                    product = PRODUCT_BY_BOARD.get((chip, board))
            if not _supported_product(product or ""):
                self.show_intro(note="无法确认兼容机型。" if not product else SUPPORTED_TEXT, note_level="warn")
                return
            if _probe_usb_port(target.port) != UsbReading("recovery", target.devnum):
                self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
                self.show_intro(note="设备已变化，请重试。", note_level="warn")
                return
            self._guide_ecid = ecid
            self._guide_preexisting_dfu = (
                {(d.get("ecid"), d.get("location")) for d in _win_restore_dfu_devices()}
                if WINDOWS else set()
            )
            if WINDOWS:
                try:
                    self._guide_preexisting_usb_dfu = {d.instance for d in _windows_devices() if d.pid == PID_DFU}
                except OSError:
                    self._guide_preexisting_usb_dfu = set()
            else:
                self._guide_preexisting_usb_dfu = set()
            self._show_product(product)
            self._two_phase(0)
            self._refresh_status()
            if ecid and (WINDOWS or exe):
                self.after(RECOVERY_RESTART_MS, self._attempt_recovery_restart, token, exe, ecid)
            else:
                self._restart_note = "本次未使用辅助重启。"
            self._guide_poll(token)
            return
        self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
        self.show_intro(note=note, note_level="warn")

    def _open_guide_socket(self, token):
        if WINDOWS:
            return
        sock = None
        try:
            sock = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_KOBJECT_UEVENT)
            sock.setblocking(False)
            sock.bind((0, 1))  # Kernel uevent multicast group.
            self.tk.createfilehandler(sock, tk.READABLE, lambda _file, _mask: self._check_guide_usb(token))
        except (AttributeError, OSError, tk.TclError):
            if sock is not None:
                sock.close()
        else:
            self._guide_socket = sock

    def _close_guide_socket(self):
        sock = self._guide_socket
        self._guide_socket = None
        if sock is not None:
            self.tk.deletefilehandler(sock)
            sock.close()

    def _stop_guide_watch(self):
        self._stop_recovery_restart()
        if self._guide_target is not None:
            self._guide_token += 1
            self._guide_target = None
            self._guide_ecid = None
            self._guide_preexisting_dfu = set()
            self._guide_preexisting_usb_dfu = set()
            self._close_guide_socket()

    def _attempt_recovery_restart(self, token, exe, ecid):
        if token != self._guide_token or self.state != "hold_both":
            return
        self._check_guide_usb(token)
        if token != self._guide_token or self._recovery_left_at is not None:
            return
        actual = _read_recovery_ecid(self._guide_target)
        if actual != ecid and (not WINDOWS or actual is not None):
            self._restart_note = "原恢复模式设备已变化，跳过辅助重启。"
            self._set_sub(self._restart_note)
            return
        elapsed_ms = (time.monotonic() - self._hold_started_at) * 1000
        remaining_ms = int(RECOVERY_RESTART_CUTOFF_MS - elapsed_ms)
        if remaining_ms <= 0:
            self._restart_note = "已错过辅助重启时机，本次未发送。"
            return
        self._restart_note = f"第 {elapsed_ms / 1000:.1f} 秒启动辅助重启。"
        self._set_sub(f"{self._restart_note} 继续按住两键")
        threading.Thread(
            target=self._recovery_helper_worker,
            args=(token, exe, ecid), daemon=True,
        ).start()
        self.after(remaining_ms, self._expire_recovery_restart, token)

    def _run_recovery_command(self, exe, ecid, command):
        proc = None
        try:
            args = (_windows_helper_command("--restart-recovery", str(ecid)) if WINDOWS
                    else [exe, "-i", hex(ecid), "-c", command])
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, errors="replace", creationflags=NO_CONSOLE,
            )
            self._restart_proc = proc
            proc.communicate(timeout=1.5 if WINDOWS else RECOVERY_COMMAND_TIMEOUT)
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            if proc is not None:
                try:
                    proc.kill()
                    proc.communicate(timeout=0.2)
                except (OSError, subprocess.SubprocessError):
                    pass
            return False
        finally:
            if self._restart_proc is proc:
                self._restart_proc = None

    def _recovery_helper_worker(self, token, exe, ecid):
        if WINDOWS:
            if token != self._guide_token or self._recovery_left_at is not None:
                return
            result = self._run_recovery_command(None, ecid, "reboot")
            self._events.put(("helper_ok", token) if result else ("helper_fail", token, "reboot"))
            return
        for command in ("setenv auto-boot true", "saveenv", "reboot"):
            if token != self._guide_token or self._recovery_left_at is not None:
                return
            if not self._run_recovery_command(exe, ecid, command):
                self._events.put(("helper_fail", token, command))
                return
        self._events.put(("helper_ok", token))

    def _expire_recovery_restart(self, token):
        if (token == self._guide_token and self._stop_recovery_restart()
                and self.state == "hold_both" and self._recovery_left_at is None):
            self._restart_note += " 辅助重启超时。"
            self._set_sub(f"{self._restart_note} 继续按住两键")

    def _stop_recovery_restart(self):
        proc, self._restart_proc = self._restart_proc, None
        if proc is None or proc.poll() is not None:
            return False
        try:
            proc.kill()
        except OSError:
            return False
        # Reap the child without blocking Tk's countdown.
        threading.Thread(target=proc.wait, daemon=True).start()
        return True

    def _guide_poll(self, token):
        if token != self._guide_token or self._guide_target is None:
            return
        self._check_guide_usb(token)
        if token == self._guide_token:
            self.after(GUIDE_POLL_MS, lambda: self._guide_poll(token))

    def _check_guide_usb(self, token):
        target = self._guide_target
        if token != self._guide_token or target is None:
            return
        removed = dfu_event = False
        sock = self._guide_socket
        if sock is not None:
            # Bound the drain so other devices can't starve the Tk UI.
            for _ in range(64):
                try:
                    data, sender = sock.recvfrom(8192)
                except BlockingIOError:
                    break
                except OSError:
                    self._close_guide_socket()
                    break
                if sender[0] == 0:  # Only trust messages from the kernel.
                    event = _target_usb_event(data, target)
                    removed |= event == "remove"
                    dfu_event |= event == "dfu"
        reading = _probe_usb_port(target.port)
        if dfu_event or reading.mode == "dfu" or _windows_target_dfu(
                self._guide_ecid, self._guide_preexisting_dfu, reading,
                self._guide_preexisting_usb_dfu):
            self._success()
            return
        if reading.mode != self._guide_mode:
            self._guide_mode = reading.mode
            self._refresh_status()
        reenumerated = reading.devnum is not None and reading.devnum != target.devnum
        if (self.state == "hold_both" and self._recovery_left_at is None
                and (removed or reading.mode == "none" or reenumerated)):
            self._recovery_left_at = time.monotonic() - self._hold_started_at
            self._stop_recovery_restart()
            self._set_sub(f"约 {self._recovery_left_at:.1f} 秒检测到 USB 断连 · 继续按住两键")

    def _two_phase(self, index):
        steps = STEPS
        if index == 0:
            self._run_phase(
                title="两步引导",
                steps=steps,
                index=0,
                seconds=HOLD_BOTH_SECONDS,
                action="同时按住侧边键和音量减",
                sub="即使设备提前黑屏，也继续按住两键，等松键提示",
                color=C["yellow"],
                highlight=("side", "voldown"),
                screen="按住两键",
                on_done=lambda: self._two_phase(1),
            )
        elif index == 1:
            self._stop_recovery_restart()
            self.bell()
            self._run_phase(
                title="两步引导",
                steps=steps,
                index=1,
                seconds=HOLD_VOL_DOWN_SECONDS,
                action="松开侧边键，继续按住音量减",
                sub="",
                color=C["green"],
                highlight=("voldown",),
                screen="按住音量减",
                banner=True,
                on_done=self._two_release,
            )

    def _two_release(self):
        self.bell()
        self._result_phase("两步引导", STEPS, 2)

    # ---------- 计时与结果 ----------

    def _run_phase(self, *, title, steps, index, seconds, action, sub, color,
                   highlight, screen, on_done, banner=False):
        self._seq += 1
        seq = self._seq
        self._auto_busy = False
        self.state = "hold_both" if index == 0 else "hold_volume_down"
        self.title_lbl.config(text=title)
        self._render_steps(steps, index)
        self.set_highlight(highlight)
        self._set_screen(screen, color)
        self._set_phase(action, color, banner=banner)
        self._set_sub(sub)
        unit = "秒"
        self._set_count(str(seconds), color, unit)
        self._set_bar(0.0, color)
        self._set_buttons(None, ("取消", self.show_intro))
        started_at = time.monotonic()
        if index == 0:
            self._hold_started_at = started_at
            self._recovery_left_at = None
        else:
            self._volume_started_at = started_at
        end = started_at + seconds

        def tick():
            if seq != self._seq:
                return
            remaining = end - time.monotonic()
            if remaining <= 0:
                self._check_guide_usb(self._guide_token)
                if seq == self._seq:
                    on_done()
                return
            self._set_count(str(max(1, math.ceil(remaining))), color, unit)
            self._set_bar(1.0 - remaining / seconds, color)
            self.after(50, tick)

        tick()

    def _result_phase(self, title, steps, index):
        self._seq += 1
        seq = self._seq
        self._auto_busy = False
        self.state = "detect"
        self.title_lbl.config(text=title)
        self._render_steps(steps, index)
        self.set_highlight(())
        self._set_screen("识别中…", C["accent"])
        self._set_phase("全部松开 · 继续检测 DFU", C["accent"])
        self._set_sub("")
        self._set_count(str(RESULT_TIMEOUT_SECONDS), C["accent"], "秒")
        self._set_bar(0.0, C["accent"])
        self._set_buttons(None, ("取消", self.show_intro))
        deadline = time.monotonic() + RESULT_TIMEOUT_SECONDS

        def tick():
            if seq != self._seq:
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._check_guide_usb(self._guide_token)
                if seq == self._seq:
                    self._failure()
                return
            self._set_count(str(max(1, math.ceil(remaining))), C["accent"], "秒")
            self._set_bar(1.0 - remaining / RESULT_TIMEOUT_SECONDS, C["accent"])
            name, code, _ = MODE_INFO[self._guide_mode]
            self._set_sub(f"当前状态：{name}  {code}    最长等待 {RESULT_TIMEOUT_SECONDS} 秒")
            self.after(200, tick)

        tick()

    def _timing_notes(self):
        notes = [(self._restart_note, "dim")] if self._restart_note else []
        elapsed = self._recovery_left_at
        notes.append((f"第 {elapsed:.1f} 秒检测到 USB 断连。" if elapsed is not None
                      else "第一步未检测到 USB 断连。", "dim"))
        return notes

    def _success(self):
        notes = self._timing_notes() if self.state in ("hold_both", "hold_volume_down", "detect") else []
        if self.state == "hold_volume_down":
            elapsed = time.monotonic() - self._volume_started_at
            notes.append((f"第 2 步开始后约 {elapsed:.1f} 秒检测到 DFU。", "dim"))
        self._stop_guide_watch()
        self._seq += 1
        self._auto_busy = False
        self.state = "done"
        self._guide_mode = "dfu"
        self._refresh_status()
        self.title_lbl.config(text="成功进入 DFU")
        self._set_info([
            ("[OK] 设备已进入 DFU", "ok"),
            ("", "p"),
            ("可以松开所有按键了。", "h"),
        ] + notes)
        self.set_highlight(())
        self._set_screen("DFU 模式", C["green"])
        self._set_phase("成功进入 DFU", C["green"], banner=True)
        self._set_sub("05ac:1227 · 可以松开所有按键")
        self._set_count("OK", C["green"], "")
        self._set_bar(1.0, C["green"])
        self._set_buttons(("重新开始", self.show_intro), None)
        self.bell()

    def _failure(self):
        self._stop_guide_watch()
        self._seq += 1
        self._auto_busy = False
        self.state = "done"
        self._refresh_status()
        name, code, _ = MODE_INFO[self._guide_mode]
        self.title_lbl.config(text=f"{RESULT_TIMEOUT_SECONDS} 秒内没检测到 DFU")
        blocks = [
            (f"当前状态：{name}  ({code})", "bad"),
            ("", "p"),
        ]
        blocks += self._timing_notes()
        tip = {
            "recovery": ("停在恢复模式", "请按倒计时松键后重试。"),
            "normal": ("回到正常模式", "请重新进入恢复模式。"),
            "kis": ("检测到 Apple KIS (05ac:1881)", "设备可能已通过 KIS 通道进入 DFU，但未能由 Apple 驱动确认。请确认已安装最新版 Apple Mobile Device Support 或 Apple Devices 后重试。"),
        }.get(self._guide_mode, ("未确认 DFU", "请检查数据线和 USB 端口；若设备保持黑屏，请确认已安装 Apple Mobile Device Support 并重试。"))
        blocks += [(tip[0], "warn"), (tip[1], "p")]
        self._set_info(blocks)
        self.set_highlight(())
        self._set_screen("未进入", C["red"])
        self._set_phase("没检测到 DFU", C["red"], banner=True)
        self._set_sub(f"当前：{name}  {code}")
        self._set_count("—", C["red"], "")
        self._set_bar(0.0, C["red"])
        self._set_buttons(("重新开始", self.show_intro), None)

    # ---------- 退出 ----------

    def _on_close(self):
        global _win_restore_watcher
        self._closing = True
        self._auto_token += 1
        self._stop_guide_watch()
        self._seq += 1
        self._auto_busy = False
        watcher, _win_restore_watcher = _win_restore_watcher, None
        if watcher is not None:
            watcher.stop()
        self.destroy()


def main():
    if WINDOWS:
        args = sys.argv[1:]
        if args == ["--enter-recovery"]:
            from win_recovery import enter_recovery
            print(json.dumps(enter_recovery(_supported_product)))
            return 0
        if args == ["--identify-recovery"]:
            from win_recovery import recovery_device
            print(json.dumps(recovery_device()))
            return 0
        if args == ["--watch-restore"]:
            from win_recovery import watch_restore_devices
            return watch_restore_devices()
        if len(args) == 2 and args[0] == "--restart-recovery" and args[1].isascii() and args[1].isdecimal():
            from win_recovery import recovery_device
            return 0 if recovery_device(int(args[1])) is True else 1
    if sys.argv[1:] == ["--check"]:
        print(detect_mode())
        return 0
    try:
        app = DFUGuideApp()
    except tk.TclError as exc:
        print(f"无法启动图形界面：{exc}", file=sys.stderr)
        if not WINDOWS:
            print("请在 Linux 桌面会话中运行。", file=sys.stderr)
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
