#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DFU 引导助手。

状态检测 / 自动进入恢复模式 / 两步按键 / 结果诊断。
"""

from __future__ import annotations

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
}
USB_ROOT = Path("/sys/bus/usb/devices")
USB_PORT = re.compile(r"\d+-\d+(?:\.\d+)*")
# Linux netlink.h; Python does not always expose this protocol constant.
NETLINK_KOBJECT_UEVENT = 15
GUIDE_POLL_MS = 50
GUIDE_NETLINK_POLL_MS = 250
IDLE_DETECT_SECONDS = 1.0
THEME_POLL_SECONDS = 10.0

HOLD_BOTH_SECONDS = 5
HOLD_VOL_DOWN_SECONDS = 10
RECOVERY_RESTART_MS = 2500
RECOVERY_RESTART_CUTOFF_MS = 4500
RECOVERY_COMMAND_TIMEOUT = 0.65
RESULT_TIMEOUT_SECONDS = 15
AUTO_RECOVERY_POLL_SECONDS = 25
AUTO_RECOVERY_TIMEOUT_SECONDS = 10

THEMES = {
    "dark": {
        "bg": "#070b16",
        "panel": "#0e1528",
        "panel2": "#18233d",
        "border": "#24355a",
        "border_hover": "#38bdf8",
        "shadow": "#040710",
        "accent_line": "#38bdf8",
        "grad_bar": ("#06b6d4", "#3b82f6", "#a855f7"),
        "fg": "#f8fafc",
        "text": "#cbd5e1",
        "muted": "#8fa3c0",
        "accent": "#22d3ee",
        "accent_cta": "#3b82f6",
        "cta_grad": ("#06b6d4", "#3b82f6", "#6366f1"),
        "cta_hover_grad": ("#22d3ee", "#60a5fa", "#818cf8"),
        "accent_fg": "#ffffff",
        "accent_hover": "#60a5fa",
        "green": "#34d399",
        "green_grad": ("#10b981", "#34d399"),
        "amber": "#fbbf24",
        "amber_grad": ("#f59e0b", "#fbbf24"),
        "red": "#fb7185",
        "red_grad": ("#f43f5e", "#fb7185"),
        "yellow": "#fcd34d",
        "button": "#141f38",
        "button_hover": "#1e2e52",
        "pill_bg": "#111b33",
        "badge_bg": "#111b33",
        "mono_fg": "#67e8f9",
        "stage_grid": "#17233d",
        "aura_accent": "#0d2542",
        "aura_green": "#0b2c27",
        "aura_amber": "#2d2110",
        "aura_red": "#301222",
        "aura_muted": "#121c33",
        "phone_shadow": "#03060c",
        "phone_steel": "#475569",
        "phone_steel_hi": "#94a3b8",
        "phone_body": "#0a0f1c",
        "phone_screen": "#050812",
        "phone_screen_border": "#1b2844",
        "phone_speaker": "#283548",
        "phone_antenna": "#334155",
        "phone_btn": "#334155",
        "phone_btn_border": "#64748b",
        "phone_halo_bg": "#0b1428",
        "phone_screen_muted": "#7c93b5",
        "screen_accent": "#22d3ee",
        "callout_bg": "#141f38",
        "callout_active_bg": "#2e2410",
        "banner_fg": "#070b16",
    },
    "light": {
        "bg": "#eef3fc",
        "panel": "#ffffff",
        "panel2": "#e2ebf8",
        "border": "#d0dcf2",
        "border_hover": "#6366f1",
        "shadow": "#dce5f6",
        "accent_line": "#4f46e5",
        "grad_bar": ("#06b6d4", "#3b82f6", "#8b5cf6"),
        "fg": "#0f172a",
        "text": "#1e293b",
        "muted": "#52637d",
        "accent": "#2563eb",
        "accent_cta": "#2563eb",
        "cta_grad": ("#0ea5e9", "#2563eb", "#7c3aed"),
        "cta_hover_grad": ("#38bdf8", "#3b82f6", "#8b5cf6"),
        "accent_fg": "#ffffff",
        "accent_hover": "#3b82f6",
        "green": "#059669",
        "green_grad": ("#059669", "#10b981"),
        "amber": "#d97706",
        "amber_grad": ("#d97706", "#f59e0b"),
        "red": "#e11d48",
        "red_grad": ("#e11d48", "#f43f5e"),
        "yellow": "#d97706",
        "button": "#f5f8ff",
        "button_hover": "#e7effe",
        "pill_bg": "#f5f8ff",
        "badge_bg": "#ffffff",
        "mono_fg": "#4338ca",
        "stage_grid": "#e5edf9",
        "aura_accent": "#dbeafe",
        "aura_green": "#d1fae5",
        "aura_amber": "#fef3c7",
        "aura_red": "#ffe4e6",
        "aura_muted": "#e8eef8",
        "phone_shadow": "#cbd6ea",
        "phone_steel": "#94a3b8",
        "phone_steel_hi": "#e2e8f0",
        "phone_body": "#0f172a",
        "phone_screen": "#070c18",
        "phone_screen_border": "#1e293b",
        "phone_speaker": "#334155",
        "phone_antenna": "#64748b",
        "phone_btn": "#64748b",
        "phone_btn_border": "#94a3b8",
        "phone_halo_bg": "#0e172a",
        "phone_screen_muted": "#94a3b8",
        "screen_accent": "#38bdf8",
        "callout_bg": "#f1f6ff",
        "callout_active_bg": "#fef3c7",
        "banner_fg": "#ffffff",
    },
}
C = dict(THEMES["dark"])
LANGS = ("zh", "en")
THEME_MODES = ("system", "light", "dark")

MODE_META = {
    "dfu": ("05ac:1227", "green"),
    "recovery": ("USB", "amber"),
    "normal": ("USB", "accent"),
    "kis": ("05ac:1881", "amber"),
    "none": ("—", "muted"),
    "unknown": ("—", "muted"),
    "other": ("—", "muted"),
}

STRINGS = {
    "zh": {
        "app_title": "DFU 引导助手",
        "app_subtitle": "支持 iPhone 8／X 至 17 系列、Air 与 SE（第 2、3 代）",
        "supported_text": "支持 iPhone 8／8 Plus、X 至 17 系列、Air 和 SE（第 2、3 代）。",
        "lang_btn": "简体中文",
        "theme_system": "跟随系统",
        "theme_light": "浅色",
        "theme_dark": "深色",
        "detecting": "检测中…",
        "waiting_conn": "等待连接",
        "vol_up": "音量 +",
        "vol_down": "音量 −",
        "side_btn": "侧边键",
        "ready": "准备就绪",
        "unit_sec": "秒",
        "mode_dfu": "DFU",
        "mode_recovery": "恢复模式",
        "mode_normal": "正常模式",
        "mode_kis": "Apple KIS",
        "mode_none": "未检测到",
        "mode_unknown": "USB 状态暂不可读",
        "mode_other": "其他 USB 模式",
        "btn_rescan": "重新检测",
        "btn_start_guide": "开始两步引导",
        "btn_close": "关闭",
        "btn_enter_recovery": "进入恢复模式",
        "btn_exit_recovery": "退出恢复模式",
        "btn_cancel": "取消",
        "btn_restart": "重新开始",
        "stage_connect": "连接设备",
        "stage_recovery": "恢复模式",
        "stage_dfu": "DFU 模式",
        "shortcut_hint": "Enter 执行主操作  ·  Esc 取消",
        "intro_recovery_title": "设备在恢复模式",
        "intro_recovery_screen": "恢复模式",
        "intro_multi_recovery": "检测到多台恢复模式设备。请只连接目标设备。",
        "intro_no_port": "无法确认 USB 端口。请重新连接。",
        "intro_dfu_title": "设备已在 DFU",
        "intro_dfu_screen": "DFU",
        "intro_normal_title": "设备在正常模式",
        "intro_normal_screen": "正常模式",
        "intro_normal_hint": "请解锁并信任此电脑。",
        "intro_none_title": "未检测到设备",
        "intro_none_screen": "未连接",
        "intro_none_hint": "请用 USB 数据线连接设备。",
        "intro_unknown_title": "暂时无法读取 USB 状态",
        "auto_title": "正在尝试进入恢复模式",
        "auto_keep_usb": "请保持 USB 连接。",
        "auto_screen": "正在切换…",
        "auto_sending": "发送恢复模式指令",
        "auto_waiting": "等待设备进入恢复模式",
        "auto_wait_sub": "正在检测恢复模式    剩余约 {secs} 秒（最长 {total} 秒）",
        "auto_ok_note": "已进入恢复模式（已恢复正常开机引导，重启可正常回到 iOS）。",
        "auto_left_note": "设备已离开恢复模式。",
        "exit_title": "正在退出恢复模式",
        "exit_keep_usb": "正在恢复正常开机引导并重启设备，请保持 USB 连接。",
        "exit_screen": "正在退出…",
        "exit_sending": "发送退出恢复模式指令",
        "exit_waiting": "等待设备重启进入 iOS",
        "exit_ok_note": "已退出恢复模式，设备正在重启进入 iOS。",
        "exit_fail_runtime_win": "退出恢复模式失败：请确认已安装 Apple Mobile Device Support。",
        "exit_fail_runtime_linux": "退出恢复模式失败：请先安装 irecovery。",
        "exit_fail_generic": "未能自动退出恢复模式。可长按侧边键强制重启，或在苹果官方工具中操作。",
        "note_runtime_win": "请安装 Apple 设备支持组件后重试。",
        "note_runtime_linux": "请安装 libimobiledevice-utils。",
        "note_service": "无法连接设备服务。请重新连接 USB。",
        "note_device": "无法确认 USB 设备。请重新连接。",
        "note_multiple": "请只连接一台设备。",
        "note_connect": "连接失败。请重新插拔 USB。",
        "note_trust": "请解锁 iPhone 并信任此电脑。",
        "note_model": "无法读取设备型号或标识。",
        "note_rejected": "设备拒绝进入恢复模式。",
        "note_timeout": "恢复模式请求超时。",
        "note_unconfirmed": "未检测到这台设备进入恢复模式。",
        "manual_rec_title": "也可手动进入恢复模式：",
        "manual_rec_step1": "1. 保持数据线连接电脑，快速按一下「音量 +」后松开",
        "manual_rec_step2": "2. 立即快速按一下「音量 −」后松开",
        "manual_rec_step3": "3. 立刻按住「侧边键」不松，直到屏幕出现「电脑与数据线」图标（约 15–20 秒，看到苹果 Logo 也不要松手）",
        "manual_rec_footer": "进入恢复模式后，助手会自动识别并显示「开始两步引导」。",
        "start_multi_recovery": "检测到多台恢复模式设备。请只保留要引导的手机。",
        "start_changed": "设备已变化，请重试。",
        "start_unknown_model": "无法确认兼容机型。",
        "step_0_action": "同时按住侧边键和音量减",
        "step_0_timing": "按满 {s} 秒",
        "step_1_action": "松开侧边键，继续按住音量减",
        "step_1_timing": "最多 {s} 秒",
        "step_2_action": "全部松开，继续检测 DFU",
        "step_2_timing": "最多 {s} 秒",
        "guide_title": "两步引导",
        "hold_both_sub": "即使设备提前黑屏，也继续按住两键，等松键提示",
        "hold_both_screen": "按住两键",
        "hold_voldown_screen": "按住音量减",
        "detect_screen": "识别中…",
        "detect_phase": "全部松开 · 继续检测 DFU",
        "detect_sub": "当前状态：{name}  {code}    最长等待 {total} 秒",
        "restart_unused": "本次未使用辅助重启。",
        "restart_changed": "原恢复模式设备已变化，跳过辅助重启。",
        "restart_missed": "已错过辅助重启时机，本次未发送。",
        "restart_started": "第 {sec:.1f} 秒启动辅助重启。",
        "restart_sent": " 已发送重启指令。",
        "restart_fail": " 辅助重启未完成。",
        "restart_timeout": " 辅助重启超时。",
        "keep_holding_both": "{note} 继续按住两键",
        "usb_disconnected_live": "约 {sec:.1f} 秒检测到 USB 断连 · 继续按住两键",
        "usb_disconnected_note": "第 {sec:.1f} 秒检测到 USB 断连。",
        "usb_not_disconnected_note": "第一步未检测到 USB 断连。",
        "dfu_timing_note": "第 2 步开始后约 {sec:.1f} 秒检测到 DFU。",
        "success_title": "成功进入 DFU",
        "success_ok": "[OK] 设备已进入 DFU",
        "success_release": "可以松开所有按键了。",
        "success_screen": "DFU 模式",
        "success_sub": "05ac:1227 · 可以松开所有按键",
        "fail_title": "{total} 秒内没检测到 DFU",
        "fail_status": "当前状态：{name}  ({code})",
        "fail_recovery_h": "停在恢复模式",
        "fail_recovery_p": "请按倒计时松键后重试。",
        "fail_normal_h": "回到正常模式",
        "fail_normal_p": "请重新进入恢复模式。",
        "fail_kis_h": "检测到 Apple KIS (05ac:1881)",
        "fail_kis_p": "设备可能已通过 KIS 通道进入 DFU，但未能由 Apple 驱动确认。请确认已安装最新版 Apple Mobile Device Support 或 Apple Devices 后重试。",
        "fail_other_h": "未确认 DFU",
        "fail_other_p": "请检查数据线和 USB 端口；若设备保持黑屏，请确认已安装 Apple Mobile Device Support 并重试。",
        "fail_other_p_linux": "请检查数据线和 USB 端口。",
        "fail_screen": "未进入",
        "fail_phase": "没检测到 DFU",
        "fail_sub": "当前：{name}  {code}",
    },
    "en": {
        "app_title": "DFU Assistant",
        "app_subtitle": "Supports iPhone 8 / X–17 series, Air & SE (2nd, 3rd gen)",
        "supported_text": "Supports iPhone 8/8 Plus, X–17 series, Air, and SE (2nd & 3rd gen).",
        "lang_btn": "English",
        "theme_system": "System",
        "theme_light": "Light",
        "theme_dark": "Dark",
        "detecting": "Detecting…",
        "waiting_conn": "Waiting",
        "vol_up": "Vol +",
        "vol_down": "Vol −",
        "side_btn": "Side",
        "ready": "Ready",
        "unit_sec": "s",
        "mode_dfu": "DFU",
        "mode_recovery": "Recovery",
        "mode_normal": "Normal",
        "mode_kis": "Apple KIS",
        "mode_none": "Not Detected",
        "mode_unknown": "USB Unavailable",
        "mode_other": "Other USB Mode",
        "btn_rescan": "Rescan",
        "btn_start_guide": "Start Two-Step Guide",
        "btn_close": "Close",
        "btn_enter_recovery": "Enter Recovery Mode",
        "btn_exit_recovery": "Exit Recovery Mode",
        "btn_cancel": "Cancel",
        "btn_restart": "Start Over",
        "stage_connect": "Connect",
        "stage_recovery": "Recovery",
        "stage_dfu": "DFU Mode",
        "shortcut_hint": "Enter Primary Action  ·  Esc Cancel",
        "intro_recovery_title": "Device in Recovery Mode",
        "intro_recovery_screen": "Recovery",
        "intro_multi_recovery": "Multiple recovery devices detected. Keep only the target device connected.",
        "intro_no_port": "Unable to confirm USB port. Please reconnect.",
        "intro_dfu_title": "Device Already in DFU",
        "intro_dfu_screen": "DFU",
        "intro_normal_title": "Device in Normal Mode",
        "intro_normal_screen": "Normal",
        "intro_normal_hint": "Unlock your iPhone and tap Trust This Computer.",
        "intro_none_title": "No Device Detected",
        "intro_none_screen": "Disconnected",
        "intro_none_hint": "Connect your iPhone with a USB cable.",
        "intro_unknown_title": "Unable to Read USB Status",
        "auto_title": "Entering Recovery Mode",
        "auto_keep_usb": "Keep the USB cable connected.",
        "auto_screen": "Switching…",
        "auto_sending": "Sending Recovery Command",
        "auto_waiting": "Waiting for Recovery Mode",
        "auto_wait_sub": "Detecting Recovery Mode    ~{secs}s left (up to {total}s)",
        "auto_ok_note": "Entered Recovery Mode (normal boot restored; restarting will return to iOS).",
        "auto_left_note": "Device left Recovery Mode.",
        "exit_title": "Exiting Recovery Mode",
        "exit_keep_usb": "Restoring normal boot and restarting your iPhone. Keep USB connected.",
        "exit_screen": "Exiting…",
        "exit_sending": "Sending Exit Recovery Command",
        "exit_waiting": "Waiting for iPhone to reboot into iOS",
        "exit_ok_note": "Exited Recovery Mode. Your iPhone is rebooting back into iOS.",
        "exit_fail_runtime_win": "Failed to exit Recovery Mode: verify Apple Mobile Device Support is installed.",
        "exit_fail_runtime_linux": "Failed to exit Recovery Mode: please install irecovery.",
        "exit_fail_generic": "Could not exit Recovery Mode automatically. Try a force restart or Apple's official tool.",
        "note_runtime_win": "Install Apple Mobile Device Support and try again.",
        "note_runtime_linux": "Please install libimobiledevice-utils.",
        "note_service": "Cannot connect to device service. Reconnect USB.",
        "note_device": "Cannot identify USB device. Reconnect USB.",
        "note_multiple": "Please connect only one device.",
        "note_connect": "Connection failed. Unplug and reconnect USB.",
        "note_trust": "Unlock your iPhone and trust this computer.",
        "note_model": "Unable to read device model or ECID.",
        "note_rejected": "Device rejected entering Recovery Mode.",
        "note_timeout": "Recovery Mode request timed out.",
        "note_unconfirmed": "Did not detect this device entering Recovery Mode.",
        "manual_rec_title": "Or enter Recovery Mode manually:",
        "manual_rec_step1": "1. Keep USB connected. Quickly press and release Volume +",
        "manual_rec_step2": "2. Immediately press and release Volume −",
        "manual_rec_step3": "3. Press and hold the Side button until the Connect to Computer screen appears (~15–20s; keep holding past the Apple logo)",
        "manual_rec_footer": "Once in Recovery Mode, this app will detect it automatically and show \"Start Two-Step Guide\".",
        "start_multi_recovery": "Multiple recovery devices detected. Keep only the target iPhone connected.",
        "start_changed": "Device changed. Please try again.",
        "start_unknown_model": "Unable to verify a compatible model.",
        "step_0_action": "Hold Side + Volume Down together",
        "step_0_timing": "Hold {s}s",
        "step_1_action": "Release Side, keep holding Volume Down",
        "step_1_timing": "Up to {s}s",
        "step_2_action": "Release all buttons, detecting DFU",
        "step_2_timing": "Up to {s}s",
        "guide_title": "Two-Step DFU Guide",
        "hold_both_sub": "Keep holding both buttons even if the screen turns black early",
        "hold_both_screen": "Hold Both",
        "hold_voldown_screen": "Hold Vol −",
        "detect_screen": "Detecting…",
        "detect_phase": "Release All · Detecting DFU",
        "detect_sub": "Status: {name}  {code}    Waiting up to {total}s",
        "restart_unused": "Assisted reboot was not used.",
        "restart_changed": "Recovery device changed; skipped assisted reboot.",
        "restart_missed": "Missed assisted reboot window.",
        "restart_started": "Started assisted reboot at {sec:.1f}s.",
        "restart_sent": " Reboot command sent.",
        "restart_fail": " Assisted reboot did not complete.",
        "restart_timeout": " Assisted reboot timed out.",
        "keep_holding_both": "{note} Keep holding both buttons",
        "usb_disconnected_live": "USB disconnect at ~{sec:.1f}s · Keep holding both",
        "usb_disconnected_note": "USB disconnect detected at {sec:.1f}s.",
        "usb_not_disconnected_note": "No USB disconnect detected during step 1.",
        "dfu_timing_note": "DFU detected ~{sec:.1f}s into step 2.",
        "success_title": "DFU Mode Entered",
        "success_ok": "[OK] Device is now in DFU Mode",
        "success_release": "You can release all buttons now.",
        "success_screen": "DFU Mode",
        "success_sub": "05ac:1227 · Release all buttons",
        "fail_title": "DFU Not Detected Within {total}s",
        "fail_status": "Current status: {name}  ({code})",
        "fail_recovery_h": "Still in Recovery Mode",
        "fail_recovery_p": "Follow the countdown to release buttons and try again.",
        "fail_normal_h": "Returned to Normal Mode",
        "fail_normal_p": "Please enter Recovery Mode again.",
        "fail_kis_h": "Detected Apple KIS (05ac:1881)",
        "fail_kis_p": "The device may have entered DFU over KIS, but Apple's driver has not confirmed it. Check Apple Mobile Device Support / Apple Devices and retry.",
        "fail_other_h": "DFU Not Confirmed",
        "fail_other_p": "Check your USB cable and port. If the screen stays black, verify Apple Mobile Device Support is installed and retry.",
        "fail_other_p_linux": "Check your USB cable and port.",
        "fail_screen": "Not in DFU",
        "fail_phase": "DFU Not Detected",
        "fail_sub": "Current: {name}  {code}",
    },
}


def _config_path():
    if WINDOWS:
        base = os.environ.get("APPDATA")
        root = Path(base) if base else (Path.home() / "AppData" / "Roaming")
        return root / "DFUassistant" / "settings.json"
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else (Path.home() / ".config")
    return root / "dfuassistant" / "settings.json"


def _load_prefs():
    prefs = {"lang": "zh", "theme": "system"}
    try:
        data = json.loads(_config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return prefs
    if isinstance(data, dict):
        if data.get("lang") in LANGS:
            prefs["lang"] = data["lang"]
        if data.get("theme") in THEME_MODES:
            prefs["theme"] = data["theme"]
    return prefs


def _save_prefs(lang, theme):
    try:
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"lang": lang, "theme": theme}, indent=2), encoding="utf-8")
    except OSError:
        pass


def _detect_system_theme():
    if WINDOWS:
        try:
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if value else "dark"
        except OSError:
            return "dark"
    gsettings = shutil.which("gsettings")
    if gsettings:
        for schema_key in (
            ("org.gnome.desktop.interface", "color-scheme"),
            ("org.gnome.desktop.interface", "gtk-theme"),
        ):
            try:
                res = subprocess.run(
                    [gsettings, "get", *schema_key], capture_output=True,
                    text=True, errors="replace", timeout=0.6,
                )
                val = res.stdout.strip().strip("'\"").lower()
                if "dark" in val:
                    return "dark"
                if "light" in val or (schema_key[1] == "color-scheme" and val == "default"):
                    return "light"
            except (OSError, subprocess.SubprocessError):
                pass
    try:
        kde = Path.home() / ".config" / "kdeglobals"
        if kde.is_file():
            for line in kde.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().lower().startswith("colorscheme="):
                    return "dark" if "dark" in line.lower() else "light"
    except OSError:
        pass
    return "dark"


def _hex_to_colorref(hx):
    hx = hx.lstrip("#")
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    return (b << 16) | (g << 8) | r


def _set_windows_dpi_awareness():
    if not WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _set_windows_app_id():
    if not WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DFUassistant.App")
    except Exception:
        pass


def _windows_toplevel_hwnd(window):
    import ctypes
    user32 = ctypes.windll.user32
    user32.GetParent.argtypes = [ctypes.c_void_p]
    user32.GetParent.restype = ctypes.c_void_p
    wid = window.winfo_id()
    return user32.GetParent(ctypes.c_void_p(wid)) or wid


def _apply_windows_hwnd_icon(window, ico_path):
    """Explicitly bind small (titlebar) and big (taskbar/Alt-Tab) HICONs via Win32 WM_SETICON."""
    if not WINDOWS or ico_path is None:
        return ()
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        ]
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int

        window.update_idletasks()
        hwnd = _windows_toplevel_hwnd(window)
        if not hwnd:
            return ()
        sm_cx = user32.GetSystemMetrics(49) or 16  # SM_CXSMICON
        sm_cy = user32.GetSystemMetrics(50) or 16  # SM_CYSMICON
        bg_cx = user32.GetSystemMetrics(11) or 32  # SM_CXICON
        bg_cy = user32.GetSystemMetrics(12) or 32  # SM_CYICON
        # IMAGE_ICON = 1, LR_LOADFROMFILE = 0x0010, WM_SETICON = 0x0080
        h_small = user32.LoadImageW(None, str(ico_path), 1, sm_cx, sm_cy, 0x0010)
        h_big = user32.LoadImageW(None, str(ico_path), 1, bg_cx, bg_cy, 0x0010)
        handles = []
        if h_small:
            user32.SendMessageW(ctypes.c_void_p(hwnd), 0x0080, 0, ctypes.c_void_p(h_small))
            handles.append(h_small)
        if h_big:
            user32.SendMessageW(ctypes.c_void_p(hwnd), 0x0080, 1, ctypes.c_void_p(h_big))
            handles.append(h_big)
        return tuple(handles)
    except Exception:
        return ()


def _destroy_windows_hicons(handles):
    if not WINDOWS or not handles:
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.DestroyIcon.argtypes = [ctypes.c_void_p]
        user32.DestroyIcon.restype = ctypes.c_int
        for h in handles:
            if h:
                user32.DestroyIcon(ctypes.c_void_p(h))
    except Exception:
        pass


def _apply_windows_titlebar_theme(window, dark, caption_hex=None):
    if not WINDOWS:
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = _windows_toplevel_hwnd(window)
        if not hwnd:
            return
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
        ]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            if dwm.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), attr, ctypes.byref(val), ctypes.sizeof(val)
            ) == 0:
                break
        if caption_hex:
            # Windows 11 DWMWA_CAPTION_COLOR = 35 (ignored gracefully on Windows 10)
            col = ctypes.c_uint32(_hex_to_colorref(caption_hex))
            dwm.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), 35, ctypes.byref(col), ctypes.sizeof(col)
            )
    except Exception:
        pass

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
SUPPORTED_TEXT = STRINGS["zh"]["supported_text"]
MIN_MODERN_IPHONE_FAMILY = 19
MIN_MODERN_CHIP_ID = 0x8015  # Apple A11 Bionic (iPhone 8 / X) and newer share Side + Vol-Down DFU sequence.
STEPS = (
    ("同时按住侧边键和音量减", f"按满 {HOLD_BOTH_SECONDS} 秒"),
    ("松开侧边键，继续按住音量减", f"最多 {HOLD_VOL_DOWN_SECONDS} 秒"),
    ("全部松开，继续检测 DFU", f"最多 {RESULT_TIMEOUT_SECONDS} 秒"),
)


def _supported_product(product):
    if not product:
        return False
    low = product.casefold()
    if low in SUPPORTED_PRODUCTS:
        return True
    match = re.fullmatch(r"iphone(\d+),(\d+)", low)
    if match and int(match[1]) >= MIN_MODERN_IPHONE_FAMILY and int(match[2]) >= 1:
        return True
    chip_match = re.fullmatch(r"iphone \(cpid ([0-9a-f]{4,8})\)", low)
    if chip_match and int(chip_match[1], 16) >= MIN_MODERN_CHIP_ID:
        return True
    return False


def _product_from_board(chip, board):
    product = PRODUCT_BY_BOARD.get((chip, board))
    if product:
        return product
    if isinstance(chip, int) and chip >= MIN_MODERN_CHIP_ID:
        return f"iPhone (CPID {chip:04X})"
    return None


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
            if not _windows_is_dfu_device(dev) or dev.instance in preexisting_usb_dfu:
                continue
            dev_ecid = _serial_number(dev.instance.rsplit("\\", 1)[-1], "ECID")
            if ecid is None or dev_ecid is None or dev_ecid == ecid:
                return True
    return False


def _windows_is_dfu_device(device):
    return device.pid == PID_DFU or (device.pid == PID_KIS and getattr(device, "kis_rsm", False))


def _windows_device_mode(device):
    if _windows_is_dfu_device(device):
        return "dfu"
    if device.pid == PID_KIS:
        return "kis"
    return USB_MODES.get(device.pid, "other")


def _probe_usb_port(port):
    if WINDOWS:
        try:
            devices = [d for d in _windows_devices() if d.port and d.port == port]
        except OSError:
            return UsbReading("unknown")
        if len(devices) == 1:
            item = devices[0]
            return UsbReading(_windows_device_mode(item), item.devnum)
        return UsbReading("unknown" if devices else "none")
    try:
        devnum = int((port / "devnum").read_text().strip())
        vid = (port / "idVendor").read_text().strip().lower()
        pid = (port / "idProduct").read_text().strip().lower()
        if devnum != int((port / "devnum").read_text().strip()):
            return UsbReading("unknown")
        if not re.fullmatch(r"[0-9a-f]{4}", vid) or not re.fullmatch(r"[0-9a-f]{4}", pid):
            return UsbReading("unknown")
        if vid == APPLE_VID and pid == PID_KIS:
            return UsbReading("dfu", devnum)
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
            if int(vid, 16) == int(APPLE_VID, 16) and int(pid, 16) in (int(PID_DFU, 16), int(PID_KIS, 16)):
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


def _linux_dfu_devices():
    found = set()
    try:
        for port in USB_ROOT.iterdir():
            if not USB_PORT.fullmatch(port.name):
                continue
            reading = _probe_usb_port(port)
            if reading.mode == "dfu" and reading.devnum is not None:
                found.add((port.name, reading.devnum))
    except OSError:
        pass
    return found


def _linux_target_dfu(preexisting, reading):
    if WINDOWS or reading.mode not in ("none", "other"):
        return False
    current = _linux_dfu_devices()
    return bool(current - preexisting)


def _detected_pids():
    if WINDOWS:
        try:
            devices = _windows_devices()
        except OSError:
            return set()
        pids = {d.pid for d in devices}
        if any(_windows_is_dfu_device(d) for d in devices):
            pids.add(PID_DFU)
        return pids
    pids = _pids_from_sysfs()
    if pids is None:
        pids = _pids_from_lsusb()
    pids = set(pids or ())
    if PID_KIS in pids:
        pids.add(PID_DFU)
    return pids


def _mode_from_pids(pids):
    for pid, mode in USB_MODES.items():
        if pid in pids:
            return mode
    return "none"


def detect_mode():
    return _mode_from_pids(_detected_pids())


def _scan_linux_sysfs():
    """Single-pass scan of /sys/bus/usb/devices returning (apple_pids, recovery_targets)."""
    if not os.path.isdir(USB_ROOT):
        return None, ()
    pids = set()
    targets = []
    target_vanished = False
    try:
        entries = list(USB_ROOT.iterdir())
    except OSError:
        return None, ()
    for port in entries:
        try:
            vid = (port / "idVendor").read_text(encoding="ascii", errors="ignore").strip().lower()
            if vid != APPLE_VID:
                continue
            pid = (port / "idProduct").read_text(encoding="ascii", errors="ignore").strip().lower()
        except OSError:
            continue
        if not re.fullmatch(r"[0-9a-f]{4}", pid):
            continue
        pids.add(pid)
        if pid in RECOVERY_PIDS and USB_PORT.fullmatch(port.name):
            reading = _probe_usb_port(port)
            if reading.mode == "recovery" and reading.devnum is not None:
                try:
                    devpath = str(port.resolve(strict=True).relative_to("/sys"))
                except (OSError, ValueError):
                    target_vanished = True
                else:
                    targets.append(GuideTarget(port, f"/{devpath}", reading.devnum))
    if PID_KIS in pids:
        pids.add(PID_DFU)
    return pids, (() if target_vanished else tuple(targets))


def _read_global_status():
    if WINDOWS:
        try:
            devices = _windows_devices()
        except OSError:
            return "unknown", False, ()
        pids = {d.pid for d in devices}
        if any(_windows_is_dfu_device(d) for d in devices) or _win_restore_dfu_devices():
            pids.add(PID_DFU)
        mode = _mode_from_pids(pids)
        if mode == "none" and PID_KIS in pids:
            mode = "kis"
        return mode, bool(RECOVERY_PIDS.intersection(pids)), tuple(_windows_recovery_targets(devices))
    pids, targets = _scan_linux_sysfs()
    if pids is None:
        pids = set(_pids_from_lsusb() or ())
        if PID_KIS in pids:
            pids.add(PID_DFU)
        has_recovery = bool(RECOVERY_PIDS.intersection(pids))
        return _mode_from_pids(pids), has_recovery, tuple(_recovery_targets()) if has_recovery else ()
    has_recovery = bool(RECOVERY_PIDS.intersection(pids))
    return _mode_from_pids(pids), has_recovery, targets if has_recovery else ()


def _linux_enter_recovery_with_handshake(udid):
    """Enter recovery via libimobiledevice with a paired SSL handshake (required on iOS 16+)."""
    import ctypes as c
    from ctypes.util import find_library

    candidates = []
    found = find_library("imobiledevice-1.0") or find_library("imobiledevice")
    if found:
        candidates.append(found)
    candidates.extend(("libimobiledevice-1.0.so.6", "libimobiledevice.so.6"))
    lib = None
    for name in dict.fromkeys(candidates):
        try:
            lib = c.CDLL(name)
            break
        except OSError:
            continue
    if lib is None:
        return False
    try:
        idevice_new = lib.idevice_new
        idevice_new.argtypes = (c.POINTER(c.c_void_p), c.c_char_p)
        idevice_new.restype = c.c_int
        idevice_free = lib.idevice_free
        idevice_free.argtypes = (c.c_void_p,)
        idevice_free.restype = c.c_int
        lockdown_new = lib.lockdownd_client_new_with_handshake
        lockdown_new.argtypes = (c.c_void_p, c.POINTER(c.c_void_p), c.c_char_p)
        lockdown_new.restype = c.c_int
        lockdown_enter = lib.lockdownd_enter_recovery
        lockdown_enter.argtypes = (c.c_void_p,)
        lockdown_enter.restype = c.c_int
        lockdown_free = lib.lockdownd_client_free
        lockdown_free.argtypes = (c.c_void_p,)
        lockdown_free.restype = c.c_int
    except AttributeError:
        return False

    dev = c.c_void_p()
    if idevice_new(c.byref(dev), udid.encode("ascii")) != 0 or not dev:
        return False
    client = c.c_void_p()
    try:
        if lockdown_new(dev, c.byref(client), b"dfuassistant") != 0 or not client:
            return False
        try:
            return lockdown_enter(client) == 0
        finally:
            lockdown_free(client)
    finally:
        idevice_free(dev)


def _send_linux_recovery():
    cli, info, enter = map(shutil.which, ("idevice_id", "ideviceinfo", "ideviceenterrecovery"))
    if not all((cli, info, enter)):
        return "runtime", "", None
    result = subprocess.run([cli, "-l"], capture_output=True, text=True, errors="replace", timeout=5)
    if result.returncode:
        return "service", "", None
    seen = {}
    for line in result.stdout.splitlines():
        raw = line.strip()
        if re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{8}-[0-9a-fA-F]{16})", raw):
            seen.setdefault(raw.lower(), raw)
    if len(seen) != 1:
        return ("multiple" if seen else "device"), "", None
    udid = next(iter(seen.values()))
    product = _lockdown_value(info, udid, "ProductType")
    if not product:
        pair = shutil.which("idevicepair")
        if pair:
            try:
                subprocess.run([pair, "-u", udid, "pair"], capture_output=True,
                               text=True, errors="replace", timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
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
    # Some older releases print an error but still exit zero; Ubuntu's 1.3.0 CLI
    # also omits the SSL handshake required by iOS 16+, so fall back to ctypes.
    rejected = result.returncode or any(
        "Failed to enter recovery mode." in output for output in (result.stdout, result.stderr)
    )
    if rejected and _linux_enter_recovery_with_handshake(udid):
        rejected = False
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


def _ensure_recovery_autoboot(ecid):
    """Best-effort reset of NVRAM auto-boot=true while staying in Recovery Mode."""
    if WINDOWS:
        try:
            result = _windows_helper("--set-autoboot", str(ecid or 0), timeout=4.0)
            return result.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    exe = shutil.which("irecovery")
    if not exe:
        return False
    prefix = [exe, "-i", hex(ecid)] if ecid else [exe]
    for cmd in ("setenv auto-boot true", "saveenv"):
        try:
            res = subprocess.run(
                [*prefix, "-c", cmd], capture_output=True, text=True,
                errors="replace", timeout=2.0, creationflags=NO_CONSOLE,
            )
            if res.returncode != 0:
                return False
        except (OSError, subprocess.SubprocessError):
            return False
    return True


def _exit_recovery_device(ecid):
    """Reset auto-boot=true and reboot a Recovery Mode device back into normal iOS."""
    if WINDOWS:
        try:
            result = _windows_helper("--exit-recovery", str(ecid or 0), timeout=6.0)
            return "sent" if result.returncode == 0 else "failed"
        except (OSError, subprocess.SubprocessError):
            return "failed"
    exe = shutil.which("irecovery")
    if not exe:
        return "runtime"
    prefix = [exe, "-i", hex(ecid)] if ecid else [exe]
    for cmd in ("setenv auto-boot true", "saveenv", "reboot"):
        try:
            res = subprocess.run(
                [*prefix, "-c", cmd], capture_output=True, text=True,
                errors="replace", timeout=3.0, creationflags=NO_CONSOLE,
            )
            if res.returncode != 0:
                return "failed"
        except (OSError, subprocess.SubprocessError):
            return "failed"
    return "sent"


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
        elif actual is None and not WINDOWS and len(targets) == 1:
            exe = shutil.which("irecovery")
            if exe:
                info = _query_recovery_info(exe, ecid)
                raw_ecid = info.get("ecid", "")
                if raw_ecid:
                    try:
                        actual = int(raw_ecid, 16)
                    except ValueError:
                        actual = None
        if actual == ecid:
            return target
    return None


def _hex_to_rgb(hx):
    hx = hx.lstrip("#")
    return int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)


def _rgb_to_hex(rgb):
    r, g, b = (max(0, min(255, int(round(v)))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _blend_hex(c1, c2, t):
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    t = max(0.0, min(1.0, float(t)))
    return _rgb_to_hex((r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t))


def _gradient_color(stops, t):
    if not stops:
        return "#3b82f6"
    if len(stops) == 1:
        return stops[0]
    t = max(0.0, min(1.0, float(t)))
    scaled = t * (len(stops) - 1)
    idx = min(int(scaled), len(stops) - 2)
    return _blend_hex(stops[idx], stops[idx + 1], scaled - idx)


def _is_dark_hex(hx):
    r, g, b = _hex_to_rgb(hx)
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def _rounded_rect_points(x0, y0, x1, y1, r, steps=12):
    r = max(0.0, min(float(r), (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    if r < 0.5:
        return [x0, y0, x1, y0, x1, y1, x0, y1]
    pts = []
    corners = (
        (x1 - r, y0 + r, -math.pi / 2, 0.0),
        (x1 - r, y1 - r, 0.0, math.pi / 2),
        (x0 + r, y1 - r, math.pi / 2, math.pi),
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    )
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            ang = a0 + (a1 - a0) * (i / steps)
            pts.append(cx + r * math.cos(ang))
            pts.append(cy + r * math.sin(ang))
    return pts


def rounded_rect(canvas, x0, y0, x1, y1, r, **kwargs):
    pts = _rounded_rect_points(x0, y0, x1, y1, r)
    return canvas.create_polygon(pts, smooth=False, **kwargs)


def _draw_gradient_pill(canvas, x0, y0, x1, y1, r, stops, outline="", width=1.0, gloss=False):
    w = x1 - x0
    h = y1 - y0
    if w <= 1 or h <= 1:
        return
    r = max(0.0, min(float(r), w / 2.0, h / 2.0))
    step = 2
    ix0, ix1 = int(round(x0)), int(round(x1))
    span = max(1, ix1 - ix0)
    for x in range(ix0, ix1 + 1, step):
        t = (x - ix0) / span
        col = _gradient_color(stops, t)
        inset = 0.0
        if r > 0.5:
            if x < x0 + r:
                dx = (x0 + r) - x
                inset = r - math.sqrt(max(0.0, r * r - dx * dx))
            elif x > x1 - r:
                dx = x - (x1 - r)
                inset = r - math.sqrt(max(0.0, r * r - dx * dx))
        yt = y0 + inset
        yb = y1 - inset
        if yb > yt:
            canvas.create_line(x, yt, x, yb, fill=col, width=step + 0.5)
    if gloss and w > r * 2 + 8 and h >= 18:
        canvas.create_line(
            x0 + r + 2, y0 + 1.5, x1 - r - 2, y0 + 1.5,
            fill=_blend_hex(stops[0], "#ffffff", 0.45), width=1,
        )
    if outline:
        rounded_rect(canvas, x0, y0, x1, y1, r, fill="", outline=outline, width=width)


class RoundedCard(tk.Canvas):
    """Smooth rounded Bento card with subtle shadow and optional top aurora gradient strip."""

    def __init__(self, master, parent_bg, panel_bg, border, shadow,
                 radius=18, pad_x=6, pad_top=6, pad_bot=6, accent_stops=None,
                 auto_height=False, fixed_width=None, **kw):
        super().__init__(master, bg=parent_bg, highlightthickness=0, bd=0, **kw)
        self._parent_bg = parent_bg
        self._panel_bg = panel_bg
        self._border = border
        self._shadow = shadow
        self._radius = radius
        self._pad_x = pad_x
        self._pad_top = pad_top
        self._pad_bot = pad_bot
        self._accent_stops = accent_stops
        self._auto_height = auto_height
        self._fixed_width = fixed_width
        self.inner = tk.Frame(self, bg=panel_bg, bd=0, highlightthickness=0)
        self._win_id = self.create_window(pad_x, pad_top, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._on_configure)
        if auto_height:
            self.inner.bind("<Configure>", self._on_inner_configure)

    def _on_inner_configure(self, _event=None):
        req_h = self.inner.winfo_reqheight() + self._pad_top + self._pad_bot + 4
        if req_h > 20 and abs(int(self.cget("height")) - req_h) > 1:
            self.configure(height=req_h)

    def _on_configure(self, _event=None):
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 12 or h < 12:
            return
        self.coords(self._win_id, self._pad_x, self._pad_top)
        self.itemconfigure(
            self._win_id,
            width=max(1, w - 2 * self._pad_x),
            height=max(1, h - self._pad_top - self._pad_bot - 2),
        )
        self._redraw(w, h)

    def _redraw(self, w=None, h=None):
        w = w or self.winfo_width()
        h = h or self.winfo_height()
        if w < 12 or h < 12:
            return
        self.delete("card_bg")
        # Soft ambient drop shadow
        pts_sh = _rounded_rect_points(2, 4, w - 1, h - 1, self._radius)
        self.create_polygon(pts_sh, smooth=False, fill=self._shadow, outline="", tags="card_bg")
        # Card body
        pts_card = _rounded_rect_points(1, 1, w - 2, h - 4, self._radius)
        self.create_polygon(pts_card, smooth=False, fill=self._panel_bg,
                            outline=self._border, width=1.2, tags="card_bg")
        # Sleek aurora top accent ribbon inset smoothly along the upper curve
        if self._accent_stops and w > self._radius * 2 + 24:
            rx0 = max(self._radius, 18)
            rx1 = w - rx0
            steps = 28
            for i in range(steps):
                t0 = i / steps
                t1 = (i + 1) / steps
                sx0 = rx0 + (rx1 - rx0) * t0
                sx1 = rx0 + (rx1 - rx0) * t1 + 1
                col = _gradient_color(self._accent_stops, (t0 + t1) / 2.0)
                self.create_line(sx0, 2.5, sx1, 2.5, fill=col, width=2.5,
                                 capstyle="round", tags="card_bg")
        self.tag_lower("card_bg")

    def set_theme(self, parent_bg, panel_bg, border, shadow, accent_stops=None):
        self._parent_bg = parent_bg
        self._panel_bg = panel_bg
        self._border = border
        self._shadow = shadow
        self._accent_stops = accent_stops
        self.configure(bg=parent_bg)
        self.inner.configure(bg=panel_bg)
        self._redraw()


class PillButton(tk.Canvas):
    """Rounded pill button with smooth aurora gradient (primary) or frosted glass pill (secondary)."""

    def __init__(self, master, text="", command=None, variant="secondary",
                 font=None, fg="#ffffff", parent_bg="#070b16",
                 fill="#141f38", hover_fill="#1e2e52",
                 border="#24355a", hover_border="#38bdf8",
                 grad=("#06b6d4", "#3b82f6", "#6366f1"),
                 hover_grad=("#22d3ee", "#60a5fa", "#818cf8"),
                 padx=18, pady=9, radius=99, min_width=0, icon=None):
        super().__init__(master, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self._text = text
        self._command = command
        self._state = "normal"
        self._variant = variant
        self._font = font or ("TkDefaultFont", 10)
        self._fg = fg
        self._parent_bg = parent_bg
        self._fill = fill
        self._hover_fill = hover_fill
        self._border = border
        self._hover_border = hover_border
        self._grad = grad
        self._hover_grad = hover_grad
        self._padx = padx
        self._pady = pady
        self._radius = radius
        self._min_width = min_width
        self._icon = icon
        self._hover = False
        self._pressed = False
        self._resize_to_content()
        self._redraw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def __getitem__(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().__getitem__(key)

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().cget(key)

    def configure(self, cnf=None, **kw):
        opts = dict(cnf or {})
        opts.update(kw)
        need_resize = False
        need_redraw = False
        for key in ("text", "command", "state", "variant", "font", "fg", "parent_bg",
                    "fill", "hover_fill", "border", "hover_border", "grad", "hover_grad",
                    "padx", "pady", "radius", "min_width", "icon"):
            if key in opts:
                val = opts.pop(key)
                setattr(self, f"_{key}", val)
                if key == "command":
                    self._hover = False
                    self._pressed = False
                if key in ("text", "font", "padx", "pady", "min_width", "icon"):
                    need_resize = True
                need_redraw = True
        # Ignore legacy tk.Button color keys passed by callers if any
        for legacy in ("bg", "activebackground", "activeforeground", "highlightbackground"):
            opts.pop(legacy, None)
        if opts:
            super().configure(**opts)
        if need_resize or need_redraw:
            super().configure(
                bg=self._parent_bg,
                cursor="arrow" if self._state == "disabled" else "hand2",
            )
        if need_resize:
            self._resize_to_content()
        if need_redraw:
            self._redraw()

    config = configure

    def _resize_to_content(self):
        try:
            f = tkfont.Font(root=self, font=self._font)
            tw = f.measure(self._text or " ")
            th = f.metrics("linespace")
        except tk.TclError:
            tw, th = len(self._text or " ") * 10, 18
        icon_w = 18 if self._icon else 0
        w = max(self._min_width, tw + icon_w + self._padx * 2 + 6)
        h = max(30, th + self._pady * 2 + 4)
        super().configure(width=w, height=h)
        self._btn_w = w
        self._btn_h = h

    def _draw_icon(self, ix, iy, color):
        kind = self._icon
        if kind == "sun":
            self.create_oval(ix - 3, iy - 3, ix + 3, iy + 3, outline=color, width=1.4, fill="")
            for deg in range(0, 360, 45):
                rad = math.radians(deg)
                self.create_line(
                    ix + 4.5 * math.cos(rad), iy + 4.5 * math.sin(rad),
                    ix + 6.2 * math.cos(rad), iy + 6.2 * math.sin(rad),
                    fill=color, width=1.2, capstyle="round",
                )
        elif kind == "moon":
            self.create_arc(ix - 5, iy - 5, ix + 5, iy + 5, start=45, extent=255,
                            style="arc", outline=color, width=1.6)
            self.create_arc(ix - 2, iy - 5, ix + 6, iy + 3, start=105, extent=155,
                            style="arc", outline=color, width=1.2)
        elif kind == "auto":
            self.create_oval(ix - 5, iy - 5, ix + 5, iy + 5, outline=color, width=1.4, fill="")
            self.create_arc(ix - 5, iy - 5, ix + 5, iy + 5, start=90, extent=180,
                            style="pieslice", fill=color, outline="")
        elif kind == "globe":
            self.create_oval(ix - 5.5, iy - 5.5, ix + 5.5, iy + 5.5, outline=color, width=1.3, fill="")
            self.create_oval(ix - 2.6, iy - 5.5, ix + 2.6, iy + 5.5, outline=color, width=1.1, fill="")
            self.create_line(ix - 5.2, iy, ix + 5.2, iy, fill=color, width=1.1)

    def _redraw(self):
        self.delete("all")
        w, h = getattr(self, "_btn_w", 80), getattr(self, "_btn_h", 34)
        dy = 1 if self._pressed else 0
        x0, y0, x1, y1 = 2, 1 + dy, w - 2, h - 3 + dy
        r = min(self._radius, (y1 - y0) / 2.0)
        disabled = self._state == "disabled"
        if self._variant == "primary":
            stops = self._hover_grad if (self._hover and not disabled) else self._grad
            if disabled:
                stops = tuple(_blend_hex(s, self._parent_bg, 0.5) for s in stops)
            elif not self._pressed:
                glow = _blend_hex(self._parent_bg, stops[len(stops) // 2], 0.32 if self._hover else 0.18)
                rounded_rect(self, x0, y0 + 2, x1, y1 + 2.5, r, fill=glow, outline="")
            outline = _blend_hex(stops[-1], "#ffffff", 0.42 if self._hover else 0.2)
            _draw_gradient_pill(self, x0, y0, x1, y1, r, stops, outline=outline, width=1.15, gloss=not disabled)
        else:
            bg = self._hover_fill if (self._hover and not disabled) else self._fill
            bd = self._hover_border if (self._hover and not disabled) else self._border
            rounded_rect(self, x0, y0, x1, y1, r, fill=bg, outline=bd, width=1.2)
        fg = _blend_hex(self._fg, self._parent_bg, 0.45) if disabled else self._fg
        cy = (y0 + y1) / 2.0
        if self._icon:
            try:
                tw = tkfont.Font(root=self, font=self._font).measure(self._text or " ")
            except tk.TclError:
                tw = len(self._text or " ") * 9
            total_w = 18 + tw
            start_x = (w - total_w) / 2.0
            self._draw_icon(start_x + 6, cy, fg)
            self.create_text(start_x + 18, cy, text=self._text, fill=fg, font=self._font, anchor="w")
        else:
            self.create_text(w / 2.0, cy, text=self._text, fill=fg, font=self._font)

    def _on_enter(self, _e):
        if self._state != "disabled":
            self._hover = True
            self._redraw()

    def _on_leave(self, _e):
        self._hover = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _e):
        if self._state != "disabled":
            self._pressed = True
            self._redraw()

    def _on_release(self, event):
        was_pressed = self._pressed
        self._pressed = False
        inside = 0 <= event.x <= getattr(self, "_btn_w", 0) and 0 <= event.y <= getattr(self, "_btn_h", 0)
        self._hover = inside and self._state != "disabled"
        self._redraw()
        if was_pressed and inside and self._state != "disabled":
            self.invoke()

    def invoke(self):
        if self._state != "disabled" and callable(self._command):
            self._command()


class StatusPill(tk.Canvas):
    """Stadium-shaped glowing status beacon pill."""

    def __init__(self, master, parent_bg="#070b16"):
        super().__init__(master, bg=parent_bg, highlightthickness=0, bd=0, width=130, height=32)
        self._parent_bg = parent_bg

    def update_status(self, name, code, color, parent_bg, pill_bg, border, font_name, font_code):
        self._parent_bg = parent_bg
        self.configure(bg=parent_bg)
        self.delete("all")
        try:
            f_name = tkfont.Font(root=self, font=font_name)
            f_code = tkfont.Font(root=self, font=font_code)
            w_name = f_name.measure(name)
            w_code = f_code.measure(code) if code and code != "—" else 0
            h_txt = max(f_name.metrics("linespace"), f_code.metrics("linespace"))
        except tk.TclError:
            w_name, w_code, h_txt = len(name) * 11, len(code) * 8, 16
        has_code = bool(code and code != "—")
        pad_l = 13
        dot_space = 18
        gap = 10 if has_code else 0
        pad_r = 14
        w = max(112, pad_l + dot_space + w_name + gap + w_code + pad_r)
        h = max(32, h_txt + 12)
        self.configure(width=w, height=h)
        r = (h - 2) / 2.0
        rim = _blend_hex(border, color, 0.45)
        bg = _blend_hex(pill_bg, color, 0.08)
        rounded_rect(self, 1, 1, w - 2, h - 2, r, fill=bg, outline=rim, width=1.2)
        cy = h / 2.0
        dx = pad_l + 5
        # Soft outer glow ring + crisp center beacon dot
        self.create_oval(dx - 6, cy - 6, dx + 6, cy + 6, fill=_blend_hex(bg, color, 0.28), outline="")
        self.create_oval(dx - 3.5, cy - 3.5, dx + 3.5, cy + 3.5, fill=color, outline="")
        tx = pad_l + dot_space
        self.create_text(tx, cy, text=name, fill=color, font=font_name, anchor="w")
        if has_code:
            code_fg = _blend_hex(color, "#ffffff", 0.28) if _is_dark_hex(bg) else color
            self.create_text(tx + w_name + gap, cy + 0.5, text=code,
                             fill=code_fg, font=font_code, anchor="w")


class WorkflowStepper(tk.Canvas):
    """Sleek 3-stage visual journey stepper (Connect -> Recovery -> DFU)."""

    def __init__(self, master, panel_bg="#0e1528"):
        super().__init__(master, bg=panel_bg, highlightthickness=0, bd=0, height=58)
        self._labels = ("", "", "")
        self._stage = 0  # 0=disconnected, 1=normal, 2=recovery/guide, 3=dfu done
        self._colors = dict(THEMES["dark"])
        self._font_label = ("TkDefaultFont", 9)
        self._font_num = ("TkDefaultFont", 8, "bold")
        self.bind("<Configure>", lambda _e: self._redraw())

    def update_stepper(self, labels, stage, colors, font_label, font_num):
        self._labels = tuple(labels)
        self._stage = stage
        self._colors = dict(colors)
        self._font_label = font_label
        self._font_num = font_num
        self.configure(bg=colors["panel"])
        self._redraw()

    def _redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 240)
        h = max(self.winfo_height(), 56)
        c = self._colors
        bg = c["panel"]
        # Soft recessed capsule track behind stepper
        track_bg = _blend_hex(bg, c["panel2"], 0.65)
        rounded_rect(self, 1, 2, w - 2, h - 2, 16, fill=track_bg, outline=c["border"], width=1)
        pad_x = max(56, min(92, w * 0.14))
        xs = (pad_x, w / 2.0, w - pad_x)
        cy = 22
        nr = 11
        # Connector bars between nodes
        for i in range(2):
            x0 = xs[i] + nr + 6
            x1 = xs[i + 1] - nr - 6
            if x1 <= x0:
                continue
            done_seg = self._stage > (i + 1)
            active_seg = self._stage == (i + 1)
            if done_seg:
                _draw_gradient_pill(self, x0, cy - 1.5, x1, cy + 1.5, 1.5, c["green_grad"])
            elif active_seg:
                _draw_gradient_pill(self, x0, cy - 1.5, x1, cy + 1.5, 1.5, c["grad_bar"])
            else:
                self.create_line(x0, cy, x1, cy, fill=c["border"], width=2, capstyle="round")

        # Draw the 3 stage nodes + labels
        for idx, (cx, label) in enumerate(zip(xs, self._labels)):
            completed = self._stage > idx
            active = self._stage == idx
            if completed:
                node_col = c["green"]
                self.create_oval(cx - nr - 3, cy - nr - 3, cx + nr + 3, cy + nr + 3,
                                 fill=_blend_hex(track_bg, node_col, 0.22), outline="")
                self.create_oval(cx - nr, cy - nr, cx + nr, cy + nr, fill=node_col, outline="")
                # Crisp vector checkmark
                self.create_line(cx - 4.2, cy + 0.3, cx - 1.2, cy + 3.4, cx + 4.5, cy - 3.2,
                                 fill=c["banner_fg"], width=2.0, capstyle="round", joinstyle="round")
                txt_col = c["green"]
            elif active:
                node_col = c["amber"] if idx == 1 else c["accent"]
                self.create_oval(cx - nr - 4, cy - nr - 4, cx + nr + 4, cy + nr + 4,
                                 fill=_blend_hex(track_bg, node_col, 0.25), outline="")
                self.create_oval(cx - nr, cy - nr, cx + nr, cy + nr,
                                 fill=bg, outline=node_col, width=2.0)
                self.create_text(cx, cy, text=f"0{idx + 1}", fill=node_col, font=self._font_num)
                txt_col = c["fg"]
            else:
                self.create_oval(cx - nr, cy - nr, cx + nr, cy + nr,
                                 fill=bg, outline=c["border"], width=1.4)
                self.create_text(cx, cy, text=f"0{idx + 1}", fill=c["muted"], font=self._font_num)
                txt_col = c["muted"]
            self.create_text(cx, h - 13, text=label, fill=txt_col, font=self._font_label)


class PhaseLabel(tk.Canvas):
    """Text label that smoothly transforms into a rounded neon pill when banner=True."""

    def __init__(self, master, text="", bg="#0e1528", fg="#f8fafc", font=None):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, height=34)
        self._text = text
        self._parent_bg = bg
        self._fg = fg
        self._banner_bg = bg
        self._banner = False
        self._font = font or ("TkDefaultFont", 15, "bold")
        self.bind("<Configure>", lambda _e: self._redraw())
        self._redraw()

    def __getitem__(self, key):
        if key == "text":
            return self._text
        return super().__getitem__(key)

    def cget(self, key):
        if key == "text":
            return self._text
        return super().cget(key)

    def configure(self, cnf=None, **kw):
        opts = dict(cnf or {})
        opts.update(kw)
        if "text" in opts:
            self._text = opts.pop("text")
        if "fg" in opts:
            self._fg = opts.pop("fg")
        if "font" in opts:
            self._font = opts.pop("font")
        if "banner" in opts:
            self._banner = bool(opts.pop("banner"))
        if "parent_bg" in opts:
            self._parent_bg = opts.pop("parent_bg")
        if "bg" in opts:
            val = opts.pop("bg")
            if self._banner:
                self._banner_bg = val
            else:
                self._parent_bg = val
        for legacy in ("padx", "pady", "anchor", "justify"):
            opts.pop(legacy, None)
        if opts:
            super().configure(**opts)
        super().configure(bg=self._parent_bg)
        self._redraw()

    config = configure

    def _redraw(self):
        self.delete("all")
        try:
            f = tkfont.Font(root=self, font=self._font)
            tw = f.measure(self._text or " ")
            th = f.metrics("linespace")
        except tk.TclError:
            tw, th = len(self._text or " ") * 14, 22
        h = max(32, th + (12 if self._banner else 4))
        if abs(int(self.cget("height")) - h) > 1:
            super().configure(height=h)
        cy = h / 2.0
        if self._banner:
            w = max(self.winfo_width(), tw + 32)
            pw = min(w - 2, tw + 28)
            r = (h - 4) / 2.0
            rounded_rect(self, 1, 2, 1 + pw, h - 2, r, fill=self._banner_bg, outline="")
            self.create_text(15, cy, text=self._text, fill=self._fg, font=self._font, anchor="w")
        else:
            self.create_text(0, cy, text=self._text, fill=self._fg, font=self._font, anchor="w")


def _asset_path(name):
    base = Path(__file__).resolve().parent
    for folder in (base, base / "packaging"):
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


def _read_app_version():
    path = _asset_path("VERSION")
    if path is not None:
        try:
            ver = path.read_text(encoding="utf-8").strip()
            if re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", ver):
                return ver
        except OSError:
            pass
    return "1.3.0"


APP_VERSION = _read_app_version()


class _SingleInstanceLock:
    """Prevent duplicate GUI instances from contending for USB/netlink resources."""

    def __init__(self):
        self._sock = None
        self._mutex = None

    def acquire(self):
        if WINDOWS:
            try:
                import ctypes
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
                kernel32.CreateMutexW.restype = ctypes.c_void_p
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.restype = ctypes.c_int
                handle = kernel32.CreateMutexW(None, False, "Local\\DFUassistantSingleInstance")
                if not handle:
                    return True
                if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
                    kernel32.CloseHandle(ctypes.c_void_p(handle))
                    return False
                self._mutex = handle
            except OSError:
                return True
            return True
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            sock.bind("\0dfuassistant.single")
            self._sock = sock
            return True
        except OSError:
            return False

    def release(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._mutex is not None:
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.restype = ctypes.c_int
                kernel32.CloseHandle(ctypes.c_void_p(self._mutex))
            except OSError:
                pass
            self._mutex = None


class DFUGuideApp(tk.Tk):
    def __init__(self):
        super().__init__(className="dfuassistant")
        prefs = self._load_app_prefs()
        self.lang = prefs.get("lang", "zh") if prefs.get("lang") in LANGS else "zh"
        self.theme_pref = prefs.get("theme", "system") if prefs.get("theme") in THEME_MODES else "system"
        self.resolved_theme = _detect_system_theme() if self.theme_pref == "system" else self.theme_pref
        self.colors = dict(THEMES[self.resolved_theme])

        self.title(self._t("app_title"))
        try:
            tk_scale = float(self.tk.call("tk", "scaling"))
        except (tk.TclError, ValueError):
            tk_scale = 1.3333
        ui_scale = max(1.0, min(1.35, tk_scale / 1.3333))
        sw = max(self.winfo_screenwidth(), 800)
        sh = max(self.winfo_screenheight(), 600)
        win_w = min(int(round(1080 * ui_scale)), max(760, sw - 80))
        win_h = min(int(round(724 * ui_scale)), max(560, sh - 90))
        self.geometry(f"{win_w}x{win_h}")
        self.minsize(760, 560)
        self.configure(bg=self.colors["bg"])
        self.family = self._pick_family()
        self.display_family = self._pick_display_family()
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
        self._guide_preexisting_linux_dfu = set()
        self._guide_socket = None
        self._guide_mode = "unknown"
        self._verified_recovery = None
        self._device_identity = "iPhone"
        self._hold_started_at = None
        self._volume_started_at = None
        self._recovery_left_at = None
        self._restart_proc = None
        self._restart_parts = []
        self._auto_token = 0
        self._auto_busy = False
        self._auto_kind = "enter"
        self._auto_wait_deadline = None
        self._closing = False
        self._events = queue.Queue()
        self._bar_frac = 0.0
        self._bar_color_key = "accent"
        self._phase_color_key = "fg"
        self._phase_banner = False
        self._count_color_key = "accent"
        self._screen_text_val = self._t("waiting_conn")
        self._screen_color_key = "muted"
        self._highlight_keys = ()
        self._done_kind = None
        self._done_has_timing = False
        self._done_dfu_elapsed = None
        self._intro_note = None
        self._intro_note_key = None
        self._intro_note_level = "ok"
        self._show_manual_recovery = False
        self._phone_buttons = {}
        self._phone_glows = {}
        self._phone_lines = {}
        self._phone_labels = {}
        self._phone_callout_bgs = {}
        self._phone_aura_far = None
        self._phone_aura_outer = None
        self._phone_aura = None
        self._screen_arc = None
        self._screen_arc2 = None
        self._screen_text = None
        self._screen_ring = None
        self._icon_image = None
        self._header_logo = None
        self._win_hicons = ()
        self._ico_path = None

        self._apply_window_icon()
        self._build_ui()
        self._apply_theme(redraw=False)
        self._bind_shortcuts()
        self._start_detector()
        self.after(100, self._drain_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.show_intro()

    # ---------- 语言与主题 ----------

    def _load_app_prefs(self):
        return _load_prefs()

    def _save_app_prefs(self):
        _save_prefs(self.lang, self.theme_pref)

    def _t(self, key, **kwargs):
        template = STRINGS[self.lang][key]
        return template.format(**kwargs) if kwargs else template

    def _steps(self):
        return (
            (self._t("step_0_action"), self._t("step_0_timing", s=HOLD_BOTH_SECONDS)),
            (self._t("step_1_action"), self._t("step_1_timing", s=HOLD_VOL_DOWN_SECONDS)),
            (self._t("step_2_action"), self._t("step_2_timing", s=RESULT_TIMEOUT_SECONDS)),
        )

    def _mode_info(self, mode):
        code, color_key = MODE_META[mode]
        return self._t(f"mode_{mode}"), code, self.colors[color_key]

    def _resolve_color(self, key_or_hex):
        return self.colors.get(key_or_hex, key_or_hex)

    def toggle_language(self):
        self.set_language("en" if self.lang == "zh" else "zh")

    def set_language(self, lang):
        if lang not in LANGS or lang == self.lang:
            return
        self.lang = lang
        self._save_app_prefs()
        self._apply_language()

    def cycle_theme(self):
        idx = THEME_MODES.index(self.theme_pref)
        self.set_theme(THEME_MODES[(idx + 1) % len(THEME_MODES)])

    def set_theme(self, theme_pref):
        if theme_pref not in THEME_MODES:
            return
        self.theme_pref = theme_pref
        self._save_app_prefs()
        self.resolved_theme = _detect_system_theme() if theme_pref == "system" else theme_pref
        self._apply_theme(redraw=True)

    def _bind_shortcuts(self):
        self.bind("<Return>", self._on_return_key)
        self.bind("<Escape>", self._on_escape_key)

    def _on_return_key(self, _event=None):
        if self.btn_primary.winfo_ismapped() and str(self.btn_primary["state"]) != "disabled":
            self.btn_primary.invoke()
            return "break"
        return None

    def _on_escape_key(self, _event=None):
        if self.btn_secondary.winfo_ismapped() and str(self.btn_secondary["state"]) != "disabled":
            self.btn_secondary.invoke()
            return "break"
        return None

    def _theme_monitor_loop(self):
        while not self._closing:
            time.sleep(THEME_POLL_SECONDS)
            if self._closing or self.theme_pref != "system":
                continue
            try:
                detected = _detect_system_theme()
            except Exception:
                continue
            if detected != self.resolved_theme:
                self._events.put(("sys_theme", detected))

    def _theme_btn_text(self):
        return self._t(f"theme_{self.theme_pref}")

    def _theme_btn_icon(self):
        return {"system": "auto", "light": "sun", "dark": "moon"}[self.theme_pref]

    def _format_restart_note(self):
        return "".join(self._t(key, **kw) for key, kw in self._restart_parts)

    def _workflow_stage(self):
        if self.state == "done":
            return 3 if self._done_kind == "success" else 2
        if self.state in ("hold_both", "hold_volume_down", "detect"):
            return 2
        if self.state == "busy":
            return 1 if self._auto_kind == "enter" else 2
        if self.mode == "dfu":
            return 3
        if self._has_recovery:
            return 2
        if self.mode == "normal":
            return 1
        return 0

    def _refresh_stepper(self):
        c = self.colors
        self._stepper.update_stepper(
            labels=(self._t("stage_connect"), self._t("stage_recovery"), self._t("stage_dfu")),
            stage=self._workflow_stage(),
            colors=c,
            font_label=(self.display_family, 9, "bold"),
            font_num=(self.mono, 8, "bold"),
        )

    def _apply_theme(self, redraw=True):
        c = self.colors = dict(THEMES[self.resolved_theme])
        self.configure(bg=c["bg"])
        self._header_frame.configure(bg=c["bg"])
        if self._logo_lbl is not None:
            self._logo_lbl.configure(bg=c["bg"])
        self._brand_box.configure(bg=c["bg"])
        self._brand_lbl.configure(bg=c["bg"], fg=c["fg"])
        self._subtitle_lbl.configure(bg=c["bg"], fg=c["muted"])
        self._right_header.configure(bg=c["bg"])
        self._controls_box.configure(bg=c["bg"])
        for btn in (self.btn_theme, self.btn_lang):
            btn.configure(
                parent_bg=c["bg"], fg=c["fg"],
                fill=c["button"], hover_fill=c["button_hover"],
                border=c["border"], hover_border=c["border_hover"],
            )
        self.btn_theme.configure(text=self._theme_btn_text(), icon=self._theme_btn_icon())
        self.btn_lang.configure(text=self._t("lang_btn"), icon="globe")

        self._body_frame.configure(bg=c["bg"])
        self._left_card.set_theme(c["bg"], c["panel"], c["border"], c["shadow"], c["grad_bar"])
        self.phone.configure(bg=c["panel"])
        self._right_card.set_theme(c["bg"], c["panel"], c["border"], c["shadow"], c["grad_bar"])
        self.title_lbl.configure(bg=c["panel"], fg=c["fg"])
        self.info.configure(bg=c["panel"], fg=c["text"])
        self._configure_info_tags()

        self._footer_card.set_theme(c["bg"], c["panel"], c["border"], c["shadow"], None)
        self._footer_row.configure(bg=c["panel"])
        pod_bg = _blend_hex(c["panel"], c["panel2"], 0.72)
        self._count_pod.set_theme(c["panel"], pod_bg, c["border"], c["panel"], None)
        self._count_box.configure(bg=pod_bg)
        self.count_lbl.configure(bg=pod_bg, fg=self._resolve_color(self._count_color_key))
        self.count_unit.configure(bg=pod_bg, fg=c["muted"])
        self._btn_box.configure(bg=c["panel"])
        self.btn_primary.configure(
            parent_bg=c["panel"], fg=c["accent_fg"],
            grad=c["cta_grad"], hover_grad=c["cta_hover_grad"],
        )
        self.btn_secondary.configure(
            parent_bg=c["panel"], fg=c["fg"],
            fill=c["button"], hover_fill=c["button_hover"],
            border=c["border"], hover_border=c["border_hover"],
        )
        self._text_box.configure(bg=c["panel"])
        phase_col = self._resolve_color(self._phase_color_key)
        self.phase_lbl.configure(
            parent_bg=c["panel"],
            banner=self._phase_banner,
            fg=c["banner_fg"] if self._phase_banner else phase_col,
            bg=phase_col if self._phase_banner else c["panel"],
        )
        self.sub_lbl.configure(bg=c["panel"], fg=c["muted"])
        self.bar.configure(bg=c["panel"])
        self._meta_bar.configure(bg=c["bg"])
        self._shortcut_lbl.configure(bg=c["bg"], fg=c["muted"])
        self.version_lbl.configure(bg=c["bg"], fg=c["muted"])
        _apply_windows_titlebar_theme(self, self.resolved_theme == "dark", caption_hex=c["bg"])
        if WINDOWS and self._ico_path is not None:
            _destroy_windows_hicons(self._win_hicons)
            self._win_hicons = _apply_windows_hwnd_icon(self, self._ico_path)
        if redraw:
            self._draw_phone()
            self._draw_bar()
            self._refresh_status()

    def _apply_language(self):
        self.title(self._t("app_title"))
        self._brand_lbl.configure(text=self._t("app_title"))
        self._subtitle_lbl.configure(text=self._t("app_subtitle"))
        self._shortcut_lbl.configure(text=self._t("shortcut_hint"))
        self.btn_theme.configure(text=self._theme_btn_text(), icon=self._theme_btn_icon())
        self.btn_lang.configure(text=self._t("lang_btn"), icon="globe")
        self._draw_phone()
        self._refresh_status()
        if self.state == "intro":
            self.show_intro(
                note=self._intro_note,
                note_key=self._intro_note_key,
                note_level=self._intro_note_level,
                manual_recovery=self._show_manual_recovery,
            )
        elif self.state == "busy":
            if self._auto_kind == "exit":
                self.title_lbl.configure(text=self._t("exit_title"))
                self._set_info([(self._t("exit_keep_usb"), "p")])
                self._set_screen(self._t("exit_screen"), "accent")
                self._set_phase(
                    self._t("exit_waiting") if self._auto_wait_deadline is not None else self._t("exit_sending"),
                    "accent",
                )
            else:
                self.title_lbl.configure(text=self._t("auto_title"))
                self._set_info([(self._t("auto_keep_usb"), "p")])
                self._set_screen(self._t("auto_screen"), "accent")
                if self._auto_wait_deadline is not None:
                    self._set_phase(self._t("auto_waiting"), "accent")
                    remaining = max(0.0, self._auto_wait_deadline - time.monotonic())
                    secs = max(1, math.ceil(remaining)) if remaining > 0 else 0
                    self._set_count(str(secs), "accent", self._t("unit_sec"))
                    self._set_sub(self._t("auto_wait_sub", secs=secs, total=AUTO_RECOVERY_POLL_SECONDS))
                    self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
                else:
                    self._set_phase(self._t("auto_sending"), "accent")
        elif self.state == "hold_both":
            self.title_lbl.configure(text=self._t("guide_title"))
            self._render_steps(self._steps(), 0)
            self._set_screen(self._t("hold_both_screen"), "yellow")
            self._set_phase(self._t("step_0_action"), "yellow")
            self.count_unit.configure(text=self._t("unit_sec"))
            self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
            if self._recovery_left_at is not None:
                self._set_sub(self._t("usb_disconnected_live", sec=self._recovery_left_at))
            elif self._restart_parts:
                note = self._format_restart_note()
                if self._restart_parts[0][0] == "restart_changed":
                    self._set_sub(note)
                else:
                    self._set_sub(self._t("keep_holding_both", note=note))
            else:
                self._set_sub(self._t("hold_both_sub"))
        elif self.state == "hold_volume_down":
            self.title_lbl.configure(text=self._t("guide_title"))
            self._render_steps(self._steps(), 1)
            self._set_screen(self._t("hold_voldown_screen"), "green")
            self._set_phase(self._t("step_1_action"), "green", banner=True)
            self.count_unit.configure(text=self._t("unit_sec"))
            self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
        elif self.state == "detect":
            self.title_lbl.configure(text=self._t("guide_title"))
            self._render_steps(self._steps(), 2)
            self._set_screen(self._t("detect_screen"), "accent")
            self._set_phase(self._t("detect_phase"), "accent")
            self.count_unit.configure(text=self._t("unit_sec"))
            name, code, _ = self._mode_info(self._guide_mode)
            self._set_sub(self._t("detect_sub", name=name, code=code, total=RESULT_TIMEOUT_SECONDS))
            self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
        elif self.state == "done":
            if self._done_kind == "success":
                self._render_success_view()
            elif self._done_kind == "failure":
                self._render_failure_view()

    # ---------- 外观 ----------

    def _apply_window_icon(self):
        ico_applied = False
        if WINDOWS:
            ico = _asset_path("dfuassistant.ico")
            if ico is not None:
                self._ico_path = ico
                try:
                    self.iconbitmap(str(ico))
                    self.iconbitmap(default=str(ico))
                    ico_applied = True
                except tk.TclError:
                    pass
                handles = _apply_windows_hwnd_icon(self, ico)
                if handles:
                    _destroy_windows_hicons(self._win_hicons)
                    self._win_hicons = handles
                    ico_applied = True
        png = _asset_path("dfuassistant.png")
        if png is not None:
            try:
                self._icon_image = tk.PhotoImage(file=str(png))
                # On Windows, calling iconphoto after iconbitmap overwrites the crisp
                # multi-size .ico titlebar icon with Tk's unscaled PNG conversion.
                if not (WINDOWS and ico_applied):
                    self.iconphoto(True, self._icon_image)
            except tk.TclError:
                self._icon_image = None

    def _pick_family(self):
        installed = set(tkfont.families(self))
        for name in (
            "MiSans", "HarmonyOS Sans SC", "OPPOSans", "PingFang SC",
            "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
            "Segoe UI Variable Text", "Microsoft YaHei UI",
            "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei", "DejaVu Sans",
        ):
            if name in installed:
                return name
        return "TkDefaultFont"

    def _pick_display_family(self):
        installed = set(tkfont.families(self))
        for name in (
            "MiSans", "HarmonyOS Sans SC", "OPPOSans", "PingFang SC",
            "Noto Sans SC Medium", "Noto Sans CJK SC", "Noto Sans SC",
            "Source Han Sans SC", "Segoe UI Variable Display", "Microsoft YaHei UI",
        ):
            if name in installed:
                return name
        return self.family

    def _pick_mono(self):
        installed = set(tkfont.families(self))
        for name in (
            "Cascadia Code", "JetBrains Mono", "Ubuntu Sans Mono",
            "DejaVu Sans Mono", "Consolas", "Liberation Mono", "Courier New",
        ):
            if name in installed:
                return name
        return self.family

    def _build_ui(self):
        c = self.colors
        header = tk.Frame(self, bg=c["bg"])
        header.pack(fill="x", padx=26, pady=(16, 8))
        self._header_frame = header
        self._logo_lbl = None
        try:
            tk_scale = float(self.tk.call("tk", "scaling"))
        except (tk.TclError, ValueError):
            tk_scale = 1.0
        logo_candidates = (
            ("dfuassistant-header@2x.png", "dfuassistant-header.png")
            if tk_scale >= 1.5 else ("dfuassistant-header.png",)
        )
        logo_path = next((p for name in logo_candidates if (p := _asset_path(name)) is not None), None)
        if logo_path is not None:
            try:
                self._header_logo = tk.PhotoImage(file=str(logo_path))
                self._logo_lbl = tk.Label(header, image=self._header_logo, bg=c["bg"], bd=0)
                self._logo_lbl.pack(side="left", padx=(0, 12))
            except tk.TclError:
                self._header_logo = None
        brand_box = tk.Frame(header, bg=c["bg"])
        brand_box.pack(side="left")
        self._brand_box = brand_box
        self._brand_lbl = tk.Label(brand_box, text=self._t("app_title"), bg=c["bg"], fg=c["fg"],
                                   font=(self.display_family, 18, "bold"), anchor="w")
        self._brand_lbl.pack(anchor="w")
        self._subtitle_lbl = tk.Label(brand_box, text=self._t("app_subtitle"), bg=c["bg"],
                                      fg=c["muted"], font=(self.family, 9), anchor="w")
        self._subtitle_lbl.pack(anchor="w", pady=(1, 0))

        right_header = tk.Frame(header, bg=c["bg"])
        right_header.pack(side="right")
        self._right_header = right_header

        self._status_pill = StatusPill(right_header, parent_bg=c["bg"])
        self._status_pill.pack(side="right")

        controls_box = tk.Frame(right_header, bg=c["bg"])
        controls_box.pack(side="right", padx=(0, 12))
        self._controls_box = controls_box
        self.btn_theme = PillButton(
            controls_box, text=self._theme_btn_text(), command=self.cycle_theme,
            variant="secondary", font=(self.family, 9), fg=c["fg"], parent_bg=c["bg"],
            fill=c["button"], hover_fill=c["button_hover"],
            border=c["border"], hover_border=c["border_hover"],
            padx=13, pady=6, radius=99, icon=self._theme_btn_icon(),
        )
        self.btn_theme.pack(side="left", padx=(0, 8))
        self.btn_lang = PillButton(
            controls_box, text=self._t("lang_btn"), command=self.toggle_language,
            variant="secondary", font=(self.family, 9), fg=c["fg"], parent_bg=c["bg"],
            fill=c["button"], hover_fill=c["button_hover"],
            border=c["border"], hover_border=c["border_hover"],
            padx=13, pady=6, radius=99, icon="globe",
        )
        self.btn_lang.pack(side="left")

        body = tk.Frame(self, bg=c["bg"])
        body.pack(fill="both", expand=True, padx=26, pady=(6, 0))
        self._body_frame = body

        left_card = RoundedCard(
            body, parent_bg=c["bg"], panel_bg=c["panel"], border=c["border"],
            shadow=c["shadow"], radius=22, pad_x=6, pad_top=8, pad_bot=6,
            accent_stops=c["grad_bar"], width=368, height=414,
        )
        left_card.pack(side="left", fill="y")
        self._left_card = left_card
        self.phone = tk.Canvas(left_card.inner, width=352, height=396, bg=c["panel"], highlightthickness=0)
        self.phone.pack(expand=True, fill="both")
        self._draw_phone()

        right_card = RoundedCard(
            body, parent_bg=c["bg"], panel_bg=c["panel"], border=c["border"],
            shadow=c["shadow"], radius=22, pad_x=10, pad_top=10, pad_bot=10,
            accent_stops=c["grad_bar"],
        )
        right_card.pack(side="left", fill="both", expand=True, padx=(16, 0))
        self._right_card = right_card
        right = right_card.inner

        self.title_lbl = tk.Label(right, text="", bg=c["panel"], fg=c["fg"],
                                  font=(self.display_family, 21, "bold"), anchor="w", justify="left")
        self.title_lbl.pack(fill="x", padx=20, pady=(14, 10))

        self._stepper = WorkflowStepper(right, panel_bg=c["panel"])
        self._stepper.pack(fill="x", padx=20, pady=(0, 14))

        self.info = tk.Text(right, bg=c["panel"], fg=c["text"], bd=0, highlightthickness=0,
                            relief="flat", wrap="word", cursor="arrow", insertwidth=0,
                            font=(self.family, 11), spacing1=3, spacing3=5)
        self.info.pack(fill="both", expand=True, padx=20, pady=(0, 12))
        self.info.configure(state="disabled")
        self._configure_info_tags()

        footer_card = RoundedCard(
            self, parent_bg=c["bg"], panel_bg=c["panel"], border=c["border"],
            shadow=c["shadow"], radius=22, pad_x=12, pad_top=8, pad_bot=8,
            accent_stops=None, auto_height=True, height=130,
        )
        footer_card.pack(fill="x", padx=26, pady=(12, 4))
        self._footer_card = footer_card
        footer = footer_card.inner

        row = tk.Frame(footer, bg=c["panel"])
        row.pack(fill="x", padx=12, pady=(6, 10))
        self._footer_row = row

        pod_bg = _blend_hex(c["panel"], c["panel2"], 0.72)
        count_pod = RoundedCard(
            row, parent_bg=c["panel"], panel_bg=pod_bg, border=c["border"],
            shadow=c["panel"], radius=16, pad_x=12, pad_top=6, pad_bot=6,
            accent_stops=None, width=124, height=74,
        )
        count_pod.pack(side="left")
        self._count_pod = count_pod
        count_box = tk.Frame(count_pod.inner, bg=pod_bg)
        count_box.pack(expand=True)
        self._count_box = count_box
        self.count_lbl = tk.Label(count_box, text="—", bg=pod_bg, fg=c["accent"],
                                  font=(self.mono, 32, "bold"), anchor="center")
        self.count_lbl.pack(side="left")
        self.count_unit = tk.Label(count_box, text="", bg=pod_bg, fg=c["muted"],
                                   font=(self.family, 10))
        self.count_unit.pack(side="left", anchor="s", pady=(0, 7), padx=(2, 0))

        btn_box = tk.Frame(row, bg=c["panel"])
        btn_box.pack(side="right")
        self._btn_box = btn_box
        self.btn_primary = PillButton(
            btn_box, text="", variant="primary",
            font=(self.display_family, 11, "bold"), fg=c["accent_fg"], parent_bg=c["panel"],
            grad=c["cta_grad"], hover_grad=c["cta_hover_grad"],
            padx=24, pady=10, radius=99, min_width=132,
        )
        self.btn_secondary = PillButton(
            btn_box, text="", variant="secondary",
            font=(self.family, 10), fg=c["fg"], parent_bg=c["panel"],
            fill=c["button"], hover_fill=c["button_hover"],
            border=c["border"], hover_border=c["border_hover"],
            padx=18, pady=9, radius=99,
        )

        text_box = tk.Frame(row, bg=c["panel"])
        text_box.pack(side="left", fill="both", expand=True, padx=(18, 16))
        self._text_box = text_box
        self.phase_lbl = PhaseLabel(text_box, text=self._t("ready"), bg=c["panel"], fg=c["fg"],
                                    font=(self.display_family, 15, "bold"))
        self.phase_lbl.pack(fill="x", anchor="w", pady=(6, 0))
        self.sub_lbl = tk.Label(text_box, text="", bg=c["panel"], fg=c["muted"],
                                font=(self.family, 10), anchor="w", justify="left")
        self.sub_lbl.pack(fill="x", anchor="w", pady=(3, 0))

        self.bar = tk.Canvas(footer, height=12, bg=c["panel"], highlightthickness=0)
        self.bar.pack(fill="x", padx=12, pady=(0, 8))
        self.bar.bind("<Configure>", lambda _e: self._draw_bar())

        meta_bar = tk.Frame(self, bg=c["bg"])
        self._meta_bar = meta_bar
        self._shortcut_lbl = tk.Label(
            meta_bar, text=self._t("shortcut_hint"), bg=c["bg"], fg=c["muted"],
            font=(self.family, 8), anchor="w",
        )
        self._shortcut_lbl.pack(side="left")
        self.version_lbl = tk.Label(
            meta_bar, text=f"v{APP_VERSION}", bg=c["bg"], fg=c["muted"],
            font=(self.mono, 9), anchor="e",
        )
        self.version_lbl.pack(side="right")

        # 底部版本号与倒计时区优先占位，窗口变小时也不被正文挤掉。
        body.pack_forget()
        footer_card.pack_forget()
        meta_bar.pack(side="bottom", fill="x", padx=28, pady=(0, 8))
        footer_card.pack(side="bottom", fill="x", padx=26, pady=(12, 4))
        body.pack(fill="both", expand=True, padx=26, pady=(6, 0))

    def _configure_info_tags(self):
        c = self.colors
        self.info.tag_configure("h", font=(self.display_family, 13, "bold"), foreground=c["fg"],
                                spacing1=10, spacing3=5)
        self.info.tag_configure("p", font=(self.family, 11), foreground=c["text"],
                                spacing1=2, spacing3=6)
        self.info.tag_configure("dim", font=(self.family, 10), foreground=c["muted"],
                                spacing1=6, spacing3=6)
        self.info.tag_configure("ok", font=(self.display_family, 11, "bold"), foreground=c["green"],
                                spacing1=4, spacing3=6)
        self.info.tag_configure("warn", font=(self.display_family, 11, "bold"), foreground=c["amber"],
                                spacing1=4, spacing3=6)
        self.info.tag_configure("bad", font=(self.display_family, 11, "bold"), foreground=c["red"],
                                spacing1=4, spacing3=6)
        self.info.tag_configure("step", font=(self.family, 11), foreground=c["text"],
                                lmargin1=8, lmargin2=24, spacing1=5, spacing3=5)
        self.info.tag_configure("step_on", font=(self.display_family, 12, "bold"), foreground=c["yellow"],
                                lmargin1=8, lmargin2=24, spacing1=6, spacing3=6)
        self.info.tag_configure("mono", font=(self.mono, 10), foreground=c["mono_fg"],
                                lmargin1=12, lmargin2=12, spacing1=2, spacing3=5)

    def _screen_color(self, key_or_hex):
        if key_or_hex == "accent":
            return self.colors["screen_accent"]
        return self._resolve_color(key_or_hex)

    def _aura_color(self, key):
        mapping = {
            "accent": "aura_accent",
            "green": "aura_green",
            "amber": "aura_amber",
            "yellow": "aura_amber",
            "red": "aura_red",
        }
        return self.colors[mapping.get(key, "aura_muted")]

    def _draw_phone(self):
        c = self.phone
        pal = self.colors
        c.delete("all")
        self._phone_buttons.clear()
        self._phone_glows.clear()
        self._phone_lines.clear()
        self._phone_labels.clear()
        self._phone_callout_bgs.clear()

        # Authentic iPhone X proportions centered on a subtle futuristic product stage.
        x0, y0, x1, y1 = 104, 18, 248, 376
        cx = (x0 + x1) // 2
        cy = (y0 + y1) // 2

        # Subtle futuristic dot-matrix tech stage backdrop
        grid_col = pal["stage_grid"]
        for gx in range(20, 340, 22):
            for gy in range(20, 384, 22):
                c.create_oval(gx - 1, gy - 1, gx + 1, gy + 1, fill=grid_col, outline="")

        # Three-layer feathered radial aurora bloom behind the iPhone X (reacts to state color)
        aura_col = self._aura_color(self._screen_color_key)
        self._phone_aura_far = c.create_oval(
            cx - 134, cy - 178, cx + 134, cy + 178,
            fill=_blend_hex(pal["panel"], aura_col, 0.28), outline="",
        )
        self._phone_aura_outer = c.create_oval(
            cx - 112, cy - 152, cx + 112, cy + 152,
            fill=_blend_hex(pal["panel"], aura_col, 0.62), outline="",
        )
        self._phone_aura = c.create_oval(
            cx - 88, cy - 122, cx + 88, cy + 122,
            fill=aura_col, outline="",
        )

        # Soft layered ambient shadow
        rounded_rect(c, x0 - 7, y0 - 4, x1 + 7, y1 + 8, 38, fill=pal["phone_shadow"], outline="")
        # Polished stainless steel outer frame (signature iPhone X metallic band)
        rounded_rect(c, x0 - 3, y0 - 3, x1 + 3, y1 + 3, 34,
                     fill=pal["phone_steel"], outline=pal["phone_steel_hi"], width=1.5)
        # Four subtle iPhone X stainless-steel antenna breaks
        for ay in (48, y1 - 32):
            c.create_line(x0 - 3, ay, x0, ay, fill=pal["phone_antenna"], width=3)
            c.create_line(x1, ay, x1 + 3, ay, fill=pal["phone_antenna"], width=3)

        # Jet-black glass front bezel
        rounded_rect(c, x0, y0, x1, y1, 30, fill=pal["phone_body"], outline="")

        # Edge-to-edge OLED display + subtle specular diagonal glass sheen
        sx0, sy0, sx1, sy1 = x0 + 7, y0 + 7, x1 - 7, y1 - 7
        rounded_rect(c, sx0, sy0, sx1, sy1, 24,
                     fill=pal["phone_screen"], outline=pal["phone_screen_border"], width=1)
        sheen_col = _blend_hex(pal["phone_screen"], "#38bdf8", 0.05)
        c.create_polygon(
            sx0 + 18, sy0 + 2, sx1 - 36, sy0 + 2, sx0 + 2, sy0 + 126, sx0 + 2, sy0 + 24,
            fill=sheen_col, outline="",
        )

        # Authentic iPhone X wide top Notch (flush with top bezel, curved bottom corners)
        nw = 36
        nh = 16
        notch_pts = [
            cx - nw - 6, sy0,
            cx - nw, sy0,
            cx - nw + 2, sy0 + nh,
            cx - nw + 10, sy0 + nh,
            cx + nw - 10, sy0 + nh,
            cx + nw - 2, sy0 + nh,
            cx + nw, sy0,
            cx + nw + 6, sy0,
        ]
        c.create_polygon(notch_pts, smooth=True, fill=pal["phone_body"], outline="")
        c.create_rectangle(cx - nw - 2, sy0 - 1, cx + nw + 2, sy0 + 6, fill=pal["phone_body"], outline="")
        # Earpiece speaker slit + Face ID / TrueDepth front camera dot inside notch
        c.create_line(cx - 13, sy0 + 8, cx + 9, sy0 + 8, fill=pal["phone_speaker"], width=3, capstyle="round")
        c.create_oval(cx + 16, sy0 + 5, cx + 22, sy0 + 11, fill="#0f172a", outline="#38bdf8", width=1)

        # Subtle iPhone X status bar ears ("9:41" left, micro battery right)
        c.create_text(sx0 + 16, sy0 + 9, text="9:41", fill="#94a3b8",
                      font=(self.mono, 7, "bold"))
        bx, by = sx1 - 23, sy0 + 6
        c.create_rectangle(bx, by, bx + 13, by + 6, outline="#94a3b8", fill="", width=1)
        c.create_rectangle(bx + 2, by + 2, bx + 10, by + 4, fill="#94a3b8", outline="")
        c.create_rectangle(bx + 14, by + 2, bx + 15, by + 4, fill="#94a3b8", outline="")

        # Device model tag near top of OLED screen
        c.create_text(cx, sy0 + 42, text=self._device_identity, fill=pal["phone_screen_muted"],
                      font=(self.mono, 8), width=120, justify="center")

        # Center futuristic HUD telemetry arcs + glowing status ring
        ring_y = 196
        ring_col = self._screen_color(self._screen_color_key)
        c.create_oval(cx - 50, ring_y - 50, cx + 50, ring_y + 50,
                      fill=pal["phone_halo_bg"], outline=pal["phone_screen_border"], width=1)
        self._screen_arc = c.create_arc(
            cx - 46, ring_y - 46, cx + 46, ring_y + 46,
            start=25, extent=130, style="arc",
            outline=_blend_hex(ring_col, pal["phone_halo_bg"], 0.45), width=1.6,
        )
        self._screen_arc2 = c.create_arc(
            cx - 46, ring_y - 46, cx + 46, ring_y + 46,
            start=205, extent=130, style="arc",
            outline=_blend_hex(ring_col, pal["phone_halo_bg"], 0.45), width=1.6,
        )
        self._screen_ring = c.create_oval(
            cx - 39, ring_y - 39, cx + 39, ring_y + 39,
            fill="", outline=ring_col, width=2.2,
        )
        self._screen_text = c.create_text(
            cx, ring_y, text=self._screen_text_val,
            fill=ring_col, font=(self.display_family, 11, "bold"), width=72, justify="center",
        )

        # Authentic iPhone X Home Indicator pill at bottom of OLED screen
        c.create_line(cx - 24, sy1 - 9, cx + 24, sy1 - 9, fill="#64748b", width=3.5, capstyle="round")

        # Left-side signature Ring/Silent mute switch
        rounded_rect(c, x0 - 7, 88, x0 - 3, 104, 2,
                     fill=pal["phone_btn"], outline=pal["phone_btn_border"], width=1)

        def hw_button(x0b, y0b, x1b, y1b, key):
            glow = rounded_rect(c, x0b - 4, y0b - 4, x1b + 4, y1b + 4, 5,
                                fill="", outline=pal["yellow"], width=2, state="hidden")
            self._phone_glows[key] = glow
            item = rounded_rect(c, x0b, y0b, x1b, y1b, 2,
                                fill=pal["phone_btn"], outline=pal["phone_btn_border"], width=1)
            self._phone_buttons[key] = item

        hw_button(x0 - 8, 120, x0 - 3, 160, "volup")
        hw_button(x0 - 8, 172, x0 - 3, 212, "voldown")
        hw_button(x1 + 3, 134, x1 + 8, 202, "side")

        def callout(side, ly, x_from, x_to, text, key):
            line = c.create_line(x_from, ly, x_to, ly, fill=pal["phone_btn_border"], width=1.5)
            self._phone_lines[key] = line
            try:
                tw = tkfont.Font(root=c, font=(self.family, 9, "bold")).measure(text)
            except tk.TclError:
                tw = len(text) * 9
            pw = max(54, tw + 18)
            ph = 24
            if side == "left":
                bx1 = x_from - 3
                bx0 = max(6, bx1 - pw)
            else:
                bx0 = x_to + 3
                bx1 = min(346, bx0 + pw)
            bg_pill = rounded_rect(
                c, bx0, ly - ph / 2, bx1, ly + ph / 2, ph / 2,
                fill=pal["callout_bg"], outline=pal["border"], width=1,
            )
            self._phone_callout_bgs[key] = bg_pill
            item = c.create_text((bx0 + bx1) / 2, ly, text=text, fill=pal["muted"],
                                 font=(self.family, 9))
            self._phone_labels[key] = item

        callout("left", 140, x0 - 20, x0 - 10, self._t("vol_up"), "volup")
        callout("left", 192, x0 - 20, x0 - 10, self._t("vol_down"), "voldown")
        callout("right", 168, x1 + 10, x1 + 20, self._t("side_btn"), "side")
        if self._highlight_keys:
            self.set_highlight(self._highlight_keys)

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
        name, code, color = self._mode_info(mode)
        c = self.colors
        self._status_pill.update_status(
            name=name, code=code, color=color,
            parent_bg=c["bg"], pill_bg=c["pill_bg"], border=c["border"],
            font_name=(self.display_family, 10, "bold"),
            font_code=(self.mono, 9),
        )
        self._refresh_stepper()

    # ---------- 状态检测 ----------

    def _start_detector(self):
        global _win_restore_watcher
        if WINDOWS:
            _win_restore_watcher = _WindowsRestoreWatcher()
            _win_restore_watcher.start()
        threading.Thread(target=self._detector_loop, daemon=True).start()
        threading.Thread(target=self._theme_monitor_loop, daemon=True).start()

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
            time.sleep(IDLE_DETECT_SECONDS)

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
        if kind == "sys_theme":
            detected = event[1]
            if self.theme_pref == "system" and detected in THEMES and detected != self.resolved_theme:
                self.resolved_theme = detected
                self._apply_theme(redraw=True)
            return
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
        if kind.startswith("auto_") or kind.startswith("exit_"):
            self._handle_auto_event(event)
            return
        if kind.startswith("helper_"):
            token = event[1]
            if token != self._guide_token:
                return
            if kind == "helper_ok":
                self._restart_parts.append(("restart_sent", {}))
                if self.state == "hold_both" and self._recovery_left_at is None:
                    self._set_sub(self._t("keep_holding_both", note=self._format_restart_note()))
            elif kind == "helper_fail":
                self._restart_parts.append(("restart_fail", {}))
                if self.state == "hold_both" and self._recovery_left_at is None:
                    self._set_sub(self._t("keep_holding_both", note=self._format_restart_note()))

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
        self._phase_color_key = color
        self._phase_banner = banner
        col = self._resolve_color(color)
        self.phase_lbl.config(
            text=text,
            parent_bg=self.colors["panel"],
            banner=banner,
            fg=self.colors["banner_fg"] if banner else col,
            bg=col if banner else self.colors["panel"],
            font=(self.display_family, 15 if banner else 15, "bold"),
        )

    def _set_sub(self, text):
        self.sub_lbl.config(text=text)

    def _set_count(self, text, color, unit=""):
        self._count_color_key = color
        self.count_lbl.config(text=text, fg=self._resolve_color(color))
        self.count_unit.config(text=unit)

    def _set_bar(self, fraction, color):
        self._bar_frac = max(0.0, min(1.0, fraction))
        self._bar_color_key = color
        self._draw_bar()

    def _draw_bar(self):
        c = self.bar
        pal = self.colors
        c.delete("all")
        width = max(c.winfo_width(), 1)
        height = max(c.winfo_height(), 10)
        y0, y1 = 2, height - 2
        r = max(2.0, (y1 - y0) / 2.0)
        rounded_rect(c, 0, y0, width, y1, r, fill=pal["panel2"], outline="")
        filled = int(width * self._bar_frac)
        if filled > 4:
            grad_map = {
                "accent": pal["grad_bar"],
                "green": pal["green_grad"],
                "amber": pal["amber_grad"],
                "yellow": pal["amber_grad"],
                "red": pal["red_grad"],
            }
            stops = grad_map.get(self._bar_color_key) or (self._resolve_color(self._bar_color_key),)
            _draw_gradient_pill(c, 0, y0, filled, y1, r, stops, outline="", gloss=False)
            # Bright leading highlight dot at active progress tip
            if filled > r * 2:
                tip_col = _blend_hex(stops[-1], "#ffffff", 0.55)
                c.create_oval(filled - r * 1.4, y0 + 1.5, filled - 1.5, y1 - 1.5, fill=tip_col, outline="")

    def _set_screen(self, text, color=None):
        self._screen_text_val = text
        self._screen_color_key = color or "muted"
        col = self._screen_color(self._screen_color_key)
        aura_col = self._aura_color(self._screen_color_key)
        if self._phone_aura_far is not None:
            self.phone.itemconfigure(
                self._phone_aura_far,
                fill=_blend_hex(self.colors["panel"], aura_col, 0.28),
            )
        if self._phone_aura_outer is not None:
            self.phone.itemconfigure(
                self._phone_aura_outer,
                fill=_blend_hex(self.colors["panel"], aura_col, 0.62),
            )
        if self._phone_aura is not None:
            self.phone.itemconfigure(self._phone_aura, fill=aura_col)
        arc_col = _blend_hex(col, self.colors["phone_halo_bg"], 0.45)
        if self._screen_arc is not None:
            self.phone.itemconfigure(self._screen_arc, outline=arc_col)
        if self._screen_arc2 is not None:
            self.phone.itemconfigure(self._screen_arc2, outline=arc_col)
        if self._screen_ring is not None:
            self.phone.itemconfigure(self._screen_ring, outline=col)
        if self._screen_text is not None:
            self.phone.itemconfigure(self._screen_text, text=text, fill=col)

    def set_highlight(self, keys):
        self._highlight_keys = tuple(keys)
        keyset = set(keys)
        pal = self.colors
        for key, item in self._phone_buttons.items():
            active = key in keyset
            self.phone.itemconfigure(item,
                                     fill=pal["yellow"] if active else pal["phone_btn"],
                                     outline=pal["yellow"] if active else pal["phone_btn_border"],
                                     width=2 if active else 1)
            glow = self._phone_glows.get(key)
            if glow is not None:
                self.phone.itemconfigure(glow, outline=pal["yellow"],
                                         state="normal" if active else "hidden")
            line = self._phone_lines.get(key)
            if line is not None:
                self.phone.itemconfigure(line, fill=pal["yellow"] if active else pal["phone_btn_border"],
                                         width=2.5 if active else 1.5)
            bg_pill = self._phone_callout_bgs.get(key)
            if bg_pill is not None:
                self.phone.itemconfigure(
                    bg_pill,
                    fill=pal["callout_active_bg"] if active else pal["callout_bg"],
                    outline=pal["yellow"] if active else pal["border"],
                    width=1.5 if active else 1,
                )
            self.phone.itemconfigure(
                self._phone_labels[key],
                fill=pal["yellow"] if active else pal["muted"],
                font=(self.display_family, 9, "bold") if active else (self.family, 9),
            )

    # ---------- 首页 ----------

    def _rescan(self):
        self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
        self.show_intro()

    def show_intro(self, note=None, note_level="ok", manual_recovery=False, note_key=None):
        self._stop_guide_watch()
        self._seq += 1
        self._auto_token += 1
        self._auto_busy = False
        self._auto_wait_deadline = None
        self._done_kind = None
        self._intro_note = note
        self._intro_note_key = note_key
        self._intro_note_level = note_level
        self._show_manual_recovery = bool(manual_recovery and not self._has_recovery and self.mode != "dfu")
        self.state = "intro"
        self._set_buttons(None, None)
        self._set_bar(0.0, "accent")
        self._set_count("—", "accent", "")
        self._set_phase(self._t("ready"), "fg")
        self._set_sub("")
        self.set_highlight(())
        self._refresh_status()
        if self._verified_recovery and self._verified_recovery[0] not in self._recovery_ports:
            self._verified_recovery = None
        self._show_product(self._verified_recovery[1] if self._verified_recovery else "")

        resolved_note = self._t(note_key) if note_key else note
        blocks = [(resolved_note, note_level)] if resolved_note else []
        primary = (self._t("btn_rescan"), self._rescan)
        secondary = None
        if self._has_recovery:
            title, screen, color = self._t("intro_recovery_title"), self._t("intro_recovery_screen"), "amber"
            if len(self._recovery_ports) > 1:
                blocks.append((self._t("intro_multi_recovery"), "warn"))
            elif not self._recovery_ports:
                blocks.append((self._t("intro_no_port"), "warn"))
            else:
                target = self._recovery_ports[0]
                for step, timing in self._steps()[:2]:
                    blocks.append((f"{step} · {timing}", "step"))
                blocks.append((self._t("supported_text"), "dim"))
                primary = (self._t("btn_start_guide"), lambda: self.start_two_step(target))
                secondary = (self._t("btn_exit_recovery"), lambda: self.start_exit_recovery(target))
        elif self.mode == "dfu":
            title, screen, color = self._t("intro_dfu_title"), self._t("intro_dfu_screen"), "green"
            primary = (self._t("btn_close"), self._on_close)
        elif self.mode == "normal":
            title, screen, color = self._t("intro_normal_title"), self._t("intro_normal_screen"), "accent"
            primary = (self._t("btn_enter_recovery"), self.start_auto_recovery)
            if self._show_manual_recovery:
                blocks.extend([
                    (self._t("manual_rec_title"), "h"),
                    (self._t("manual_rec_step1"), "step"),
                    (self._t("manual_rec_step2"), "step"),
                    (self._t("manual_rec_step3"), "step"),
                    (self._t("manual_rec_footer"), "dim"),
                ])
            else:
                blocks.append((self._t("intro_normal_hint"), "p"))
                blocks.append((self._t("supported_text"), "dim"))
        else:
            title, screen, color = self._t("intro_none_title"), self._t("intro_none_screen"), "muted"
            if self._show_manual_recovery:
                blocks.extend([
                    (self._t("manual_rec_title"), "h"),
                    (self._t("manual_rec_step1"), "step"),
                    (self._t("manual_rec_step2"), "step"),
                    (self._t("manual_rec_step3"), "step"),
                    (self._t("manual_rec_footer"), "dim"),
                ])
            else:
                blocks.append((self._t("intro_none_hint"), "p"))
            if self.mode == "unknown":
                title = self._t("intro_unknown_title")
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
        self._auto_kind = "enter"
        self._auto_wait_deadline = None
        self.state = "busy"
        self._refresh_stepper()
        self.title_lbl.config(text=self._t("auto_title"))
        self._set_info([(self._t("auto_keep_usb"), "p")])
        self.set_highlight(())
        self._set_screen(self._t("auto_screen"), "accent")
        self._set_phase(self._t("auto_sending"), "accent")
        self._set_sub("")
        self._set_count("…", "accent", "")
        self._set_bar(0.2, "accent")
        self._set_buttons(None, None)
        threading.Thread(target=self._auto_recovery_worker, args=(token,), daemon=True).start()
        self.after(80, lambda: self._auto_anim(token))

    def start_exit_recovery(self, target):
        if self.state != "intro" or not self._has_recovery:
            return
        self._seq += 1
        self._auto_token += 1
        token = self._auto_token
        self._auto_busy = True
        self._auto_kind = "exit"
        self._auto_wait_deadline = None
        self.state = "busy"
        self._refresh_stepper()
        self.title_lbl.config(text=self._t("exit_title"))
        self._set_info([(self._t("exit_keep_usb"), "p")])
        self.set_highlight(())
        self._set_screen(self._t("exit_screen"), "accent")
        self._set_phase(self._t("exit_sending"), "accent")
        self._set_sub("")
        self._set_count("…", "accent", "")
        self._set_bar(0.2, "accent")
        self._set_buttons(None, None)
        threading.Thread(target=self._exit_recovery_worker, args=(token, target), daemon=True).start()
        self.after(80, lambda: self._auto_anim(token))

    def _exit_recovery_worker(self, token, target):
        ecid = _read_recovery_ecid(target)
        if ecid is None and self._verified_recovery and self._verified_recovery[0] == target:
            ecid = self._verified_recovery[2]
        status = _exit_recovery_device(ecid)
        if status != "sent":
            self._events.put(("exit_fail", token, status))
            return
        self._events.put(("exit_wait", token))
        deadline = time.monotonic() + 15.0
        while token == self._auto_token and not self._closing and time.monotonic() < deadline:
            if _probe_usb_port(target.port) != UsbReading("recovery", target.devnum):
                self._events.put(("exit_ok", token))
                return
            time.sleep(0.25)
        if _probe_usb_port(target.port) == UsbReading("recovery", target.devnum):
            self._events.put(("exit_fail", token, "failed"))
        else:
            self._events.put(("exit_ok", token))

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
                # Immediately restore auto-boot=true in NVRAM (without rebooting) so the
                # phone cannot get trapped in a recovery loop if the user cancels or unplugs.
                _ensure_recovery_autoboot(ecid)
                self._events.put(("auto_ok", token, target, product, ecid))
                return
            time.sleep(0.25)
        self._events.put(("auto_result", token, "unconfirmed"))

    def _auto_anim(self, token):
        if token != self._auto_token or not self._auto_busy:
            return
        if self._auto_kind == "enter" and self._auto_wait_deadline is not None:
            remaining = max(0.0, self._auto_wait_deadline - time.monotonic())
            secs = max(1, math.ceil(remaining)) if remaining > 0 else 0
            self._set_count(str(secs), "accent", self._t("unit_sec"))
            self._set_bar(1.0 - remaining / AUTO_RECOVERY_POLL_SECONDS, "accent")
            self._set_sub(self._t("auto_wait_sub", secs=secs, total=AUTO_RECOVERY_POLL_SECONDS))
        else:
            self._set_bar(0.45 + 0.35 * math.sin(time.monotonic() * 3.0), "accent")
        self.after(80, lambda: self._auto_anim(token))

    def _handle_auto_event(self, event):
        kind = event[0]
        token = event[1]
        if token != self._auto_token or not self._auto_busy:
            return
        if kind == "exit_wait":
            self._auto_wait_deadline = time.monotonic() + 15.0
            self._set_phase(self._t("exit_waiting"), "accent")
            self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
            return
        if kind == "exit_ok":
            self._verified_recovery = None
            self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
            self.bell()
            self.show_intro(note_key="exit_ok_note")
            return
        if kind == "exit_fail":
            reason = event[2]
            if reason == "runtime":
                msg_key = "exit_fail_runtime_win" if WINDOWS else "exit_fail_runtime_linux"
            else:
                msg_key = "exit_fail_generic"
            self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
            self.show_intro(note_key=msg_key, note_level="warn")
            return
        if kind == "auto_wait":
            self._auto_wait_deadline = event[2] if len(event) > 2 else time.monotonic() + AUTO_RECOVERY_POLL_SECONDS
            self._set_phase(self._t("auto_waiting"), "accent")
            self._set_count(str(AUTO_RECOVERY_POLL_SECONDS), "accent", self._t("unit_sec"))
            self._set_bar(0.0, "accent")
            self._set_sub(self._t("auto_wait_sub", secs=AUTO_RECOVERY_POLL_SECONDS, total=AUTO_RECOVERY_POLL_SECONDS))
            self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
            return
        if kind == "auto_ok":
            target, product, ecid = event[2:]
            self._verified_recovery = target, product, ecid
            self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
            if target in self._recovery_ports:
                self.bell()
                self.show_intro(note_key="auto_ok_note")
            else:
                self.show_intro(note_key="auto_left_note", note_level="warn")
            return
        status = event[2].partition(":")[0]
        note_keys = {
            "runtime": "note_runtime_win" if WINDOWS else "note_runtime_linux",
            "service": "note_service",
            "device": "note_device",
            "multiple": "note_multiple",
            "connect": "note_connect",
            "trust": "note_trust",
            "model": "note_model",
            "unsupported": "supported_text",
            "rejected": "note_rejected",
            "timeout": "note_timeout",
            "unconfirmed": "note_unconfirmed",
        }
        self.show_intro(
            note_key=note_keys.get(status, "note_service"),
            note_level="warn",
            manual_recovery=(status != "unsupported"),
        )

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
            note_key = "start_multi_recovery"
        elif targets != [target]:
            self._check_guide_usb(token)
            if token != self._guide_token:  # DFU already appeared at the displayed port.
                return
            note_key = "start_changed"
        else:
            self._restart_parts = []
            exe = None if WINDOWS else shutil.which("irecovery")
            ecid = _read_recovery_ecid(target)
            serial = _read_recovery_serial(target)
            chip, board = _serial_number(serial, "CPID"), _serial_number(serial, "BDID")
            product = _product_from_board(chip, board)
            if self._verified_recovery and target == self._verified_recovery[0]:
                _, product, ecid = self._verified_recovery
            elif not WINDOWS and exe and ecid and not product:
                info = _query_recovery_info(exe, ecid)
                product = info.get("producttype") or info.get("product")
            if WINDOWS and not product:
                watched = _win_restore_recovery_devices()
                if len(watched) == 1 and (ecid is None or ecid == watched[0].get("ecid")):
                    ecid = watched[0].get("ecid") or ecid
                    product = _product_from_board(watched[0].get("chip"), watched[0].get("board"))
            if WINDOWS and not product:
                details = _windows_recovery_details()
                if details and (ecid is None or ecid == details[0]):
                    ecid, chip, board = details
                    product = _product_from_board(chip, board)
            if not _supported_product(product or ""):
                self.show_intro(
                    note_key="start_unknown_model" if not product else "supported_text",
                    note_level="warn",
                )
                return
            if _probe_usb_port(target.port) != UsbReading("recovery", target.devnum):
                self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
                self.show_intro(note_key="start_changed", note_level="warn")
                return
            if WINDOWS:
                self._guide_ecid = ecid
                self._guide_preexisting_dfu = {
                    (d.get("ecid"), d.get("location")) for d in _win_restore_dfu_devices()
                }
                try:
                    self._guide_preexisting_usb_dfu = {d.instance for d in _windows_devices() if _windows_is_dfu_device(d)}
                except OSError:
                    self._guide_preexisting_usb_dfu = set()
                self._guide_preexisting_linux_dfu = set()
            else:
                self._guide_ecid = None
                self._guide_preexisting_dfu = set()
                self._guide_preexisting_usb_dfu = set()
                self._guide_preexisting_linux_dfu = _linux_dfu_devices()
            self._show_product(product)
            self._two_phase(0)
            self._refresh_status()
            if ecid and (WINDOWS or exe):
                self.after(RECOVERY_RESTART_MS, self._attempt_recovery_restart, token, exe, ecid)
            else:
                self._restart_parts = [("restart_unused", {})]
            self._guide_poll(token)
            return
        self.mode, self._has_recovery, self._recovery_ports = _read_global_status()
        self.show_intro(note_key=note_key, note_level="warn")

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
            self._guide_preexisting_linux_dfu = set()
            self._close_guide_socket()

    def _attempt_recovery_restart(self, token, exe, ecid):
        if token != self._guide_token or self.state != "hold_both":
            return
        self._check_guide_usb(token)
        if token != self._guide_token or self._recovery_left_at is not None:
            return
        actual = _read_recovery_ecid(self._guide_target)
        if actual != ecid and (not WINDOWS or actual is not None):
            self._restart_parts = [("restart_changed", {})]
            self._set_sub(self._format_restart_note())
            return
        elapsed_ms = (time.monotonic() - self._hold_started_at) * 1000
        remaining_ms = int(RECOVERY_RESTART_CUTOFF_MS - elapsed_ms)
        if remaining_ms <= 0:
            self._restart_parts = [("restart_missed", {})]
            return
        self._restart_parts = [("restart_started", {"sec": elapsed_ms / 1000})]
        self._set_sub(self._t("keep_holding_both", note=self._format_restart_note()))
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
            proc.communicate(timeout=2.0 if WINDOWS else RECOVERY_COMMAND_TIMEOUT)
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
            self._restart_parts.append(("restart_timeout", {}))
            self._set_sub(self._t("keep_holding_both", note=self._format_restart_note()))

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
            interval = GUIDE_NETLINK_POLL_MS if self._guide_socket is not None else GUIDE_POLL_MS
            self.after(interval, lambda: self._guide_poll(token))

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
        if dfu_event or reading.mode == "dfu" or (
                WINDOWS and _windows_target_dfu(
                    self._guide_ecid, self._guide_preexisting_dfu, reading,
                    self._guide_preexisting_usb_dfu)) or (
                not WINDOWS and _linux_target_dfu(self._guide_preexisting_linux_dfu, reading)):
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
            self._set_sub(self._t("usb_disconnected_live", sec=self._recovery_left_at))

    def _two_phase(self, index):
        steps = self._steps()
        if index == 0:
            self._run_phase(
                title=self._t("guide_title"),
                steps=steps,
                index=0,
                seconds=HOLD_BOTH_SECONDS,
                action=self._t("step_0_action"),
                sub=self._t("hold_both_sub"),
                color="yellow",
                highlight=("side", "voldown"),
                screen=self._t("hold_both_screen"),
                on_done=lambda: self._two_phase(1),
            )
        elif index == 1:
            self._stop_recovery_restart()
            self.bell()
            self._run_phase(
                title=self._t("guide_title"),
                steps=steps,
                index=1,
                seconds=HOLD_VOL_DOWN_SECONDS,
                action=self._t("step_1_action"),
                sub="",
                color="green",
                highlight=("voldown",),
                screen=self._t("hold_voldown_screen"),
                banner=True,
                on_done=self._two_release,
            )

    def _two_release(self):
        self.bell()
        self._result_phase(self._t("guide_title"), self._steps(), 2)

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
        self._set_count(str(seconds), color, self._t("unit_sec"))
        self._set_bar(0.0, color)
        self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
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
            self._set_count(str(max(1, math.ceil(remaining))), color, self._t("unit_sec"))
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
        self._set_screen(self._t("detect_screen"), "accent")
        self._set_phase(self._t("detect_phase"), "accent")
        self._set_sub("")
        self._set_count(str(RESULT_TIMEOUT_SECONDS), "accent", self._t("unit_sec"))
        self._set_bar(0.0, "accent")
        self._set_buttons(None, (self._t("btn_cancel"), self.show_intro))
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
            self._set_count(str(max(1, math.ceil(remaining))), "accent", self._t("unit_sec"))
            self._set_bar(1.0 - remaining / RESULT_TIMEOUT_SECONDS, "accent")
            name, code, _ = self._mode_info(self._guide_mode)
            self._set_sub(self._t("detect_sub", name=name, code=code, total=RESULT_TIMEOUT_SECONDS))
            self.after(200, tick)

        tick()

    def _timing_notes(self):
        restart_note = self._format_restart_note()
        notes = [(restart_note, "dim")] if restart_note else []
        elapsed = self._recovery_left_at
        notes.append((self._t("usb_disconnected_note", sec=elapsed) if elapsed is not None
                      else self._t("usb_not_disconnected_note"), "dim"))
        return notes

    def _render_success_view(self):
        notes = self._timing_notes() if self._done_has_timing else []
        if self._done_dfu_elapsed is not None:
            notes.append((self._t("dfu_timing_note", sec=self._done_dfu_elapsed), "dim"))
        self.title_lbl.config(text=self._t("success_title"))
        self._set_info([
            (self._t("success_ok"), "ok"),
            ("", "p"),
            (self._t("success_release"), "h"),
        ] + notes)
        self.set_highlight(())
        self._set_screen(self._t("success_screen"), "green")
        self._set_phase(self._t("success_title"), "green", banner=True)
        self._set_sub(self._t("success_sub"))
        self._set_count("OK", "green", "")
        self._set_bar(1.0, "green")
        self._set_buttons((self._t("btn_restart"), self.show_intro), None)

    def _success(self):
        self._done_has_timing = self.state in ("hold_both", "hold_volume_down", "detect")
        self._done_dfu_elapsed = (
            time.monotonic() - self._volume_started_at if self.state == "hold_volume_down" else None
        )
        self._stop_guide_watch()
        self._seq += 1
        self._auto_busy = False
        self.state = "done"
        self._done_kind = "success"
        self._guide_mode = "dfu"
        self._refresh_status()
        self._render_success_view()
        self.bell()

    def _render_failure_view(self):
        name, code, _ = self._mode_info(self._guide_mode)
        self.title_lbl.config(text=self._t("fail_title", total=RESULT_TIMEOUT_SECONDS))
        blocks = [
            (self._t("fail_status", name=name, code=code), "bad"),
            ("", "p"),
        ]
        blocks += self._timing_notes()
        tips = {
            "recovery": (self._t("fail_recovery_h"), self._t("fail_recovery_p")),
            "normal": (self._t("fail_normal_h"), self._t("fail_normal_p")),
        }
        if WINDOWS:
            tips["kis"] = (self._t("fail_kis_h"), self._t("fail_kis_p"))
            default_tip = (self._t("fail_other_h"), self._t("fail_other_p"))
        else:
            default_tip = (self._t("fail_other_h"), self._t("fail_other_p_linux"))
        tip = tips.get(self._guide_mode, default_tip)
        blocks += [(tip[0], "warn"), (tip[1], "p")]
        self._set_info(blocks)
        self.set_highlight(())
        self._set_screen(self._t("fail_screen"), "red")
        self._set_phase(self._t("fail_phase"), "red", banner=True)
        self._set_sub(self._t("fail_sub", name=name, code=code))
        self._set_count("—", "red", "")
        self._set_bar(0.0, "red")
        self._set_buttons((self._t("btn_restart"), self.show_intro), None)

    def _failure(self):
        self._stop_guide_watch()
        self._seq += 1
        self._auto_busy = False
        self.state = "done"
        self._done_kind = "failure"
        self._refresh_status()
        self._render_failure_view()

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
        _destroy_windows_hicons(self._win_hicons)
        self._win_hicons = ()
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
        if len(args) == 2 and args[0] == "--set-autoboot" and args[1].isascii() and args[1].isdecimal():
            from win_recovery import set_autoboot
            return 0 if set_autoboot(int(args[1])) else 1
        if len(args) == 2 and args[0] == "--exit-recovery" and args[1].isascii() and args[1].isdecimal():
            from win_recovery import exit_recovery
            return 0 if exit_recovery(int(args[1])) else 1
        _set_windows_dpi_awareness()
        _set_windows_app_id()
    if sys.argv[1:] == ["--check"]:
        print(detect_mode())
        return 0
    instance_lock = _SingleInstanceLock()
    if not instance_lock.acquire():
        print("DFUassistant 已在运行中。", file=sys.stderr)
        return 0
    try:
        try:
            app = DFUGuideApp()
        except tk.TclError as exc:
            print(f"无法启动图形界面：{exc}", file=sys.stderr)
            if not WINDOWS:
                print("请在 Linux 桌面会话中运行。", file=sys.stderr)
            return 1
        app.mainloop()
    finally:
        instance_lock.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
