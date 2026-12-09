"""Read present USB devices via Windows SetupAPI (no driver changes)."""

import ctypes as c
from ctypes import wintypes as w
import re
from typing import NamedTuple
from uuid import UUID


class UsbDevice(NamedTuple):
    pid: str
    port: str
    instance: str
    devnum: int
    kis_rsm: bool = False


class Guid(c.Structure):
    _fields_ = [("data", c.c_ubyte * 16)]


class DeviceInfo(c.Structure):
    _fields_ = [("cbSize", w.DWORD), ("ClassGuid", Guid),
                ("DevInst", w.DWORD), ("Reserved", c.c_void_p)]


class PropertyKey(c.Structure):
    _fields_ = [("fmtid", Guid), ("pid", w.DWORD)]


LOCATION_PATHS = PropertyKey(
    Guid.from_buffer_copy(UUID("a45c254e-df1c-4efd-8020-67d146a850e0").bytes_le), 37)
DEVICE_PARENT = PropertyKey(
    Guid.from_buffer_copy(UUID("4340a6c5-93fa-4706-972c-7b648008a5a7").bytes_le), 8)
APPLE_DEVICE = re.compile(r"USB\\VID_05AC&PID_([0-9A-F]{4})(?:&REV_[0-9A-F]+)?\\[^\\]+", re.I)
APPLE_KIS_RSM = re.compile(r"KIS\\VID_05AC&PID_0001\\[^\\]+", re.I)


def _apple_pid(instance):
    match = APPLE_DEVICE.fullmatch(instance)
    return match[1].lower() if match else None


def _location_paths(api, handle, info):
    kind = w.ULONG()
    size = w.DWORD()
    buffer = c.create_string_buffer(16384)
    if api.SetupDiGetDevicePropertyW(handle, c.byref(info), c.byref(LOCATION_PATHS),
                                    c.byref(kind), buffer, len(buffer), c.byref(size), 0):
        if kind.value == 0x2012:  # DEVPROP_TYPE_STRING_LIST
            paths = buffer.raw[:size.value].decode("utf-16-le", errors="replace").split("\0")
            return next((value.upper() for value in paths if value), "")
    return ""


def _setupapi():
    api = c.WinDLL("setupapi", use_last_error=True)
    info = c.POINTER(DeviceInfo)
    for name, result, args in (
        ("SetupDiGetClassDevsW", w.HANDLE, (c.c_void_p, w.LPCWSTR, w.HWND, w.DWORD)),
        ("SetupDiEnumDeviceInfo", w.BOOL, (w.HANDLE, w.DWORD, info)),
        ("SetupDiGetDeviceInstanceIdW", w.BOOL, (w.HANDLE, info, w.LPWSTR, w.DWORD, c.c_void_p)),
        ("SetupDiGetDevicePropertyW", w.BOOL, (w.HANDLE, info, c.POINTER(PropertyKey),
                                             c.POINTER(w.ULONG), c.c_void_p, w.DWORD,
                                             c.POINTER(w.DWORD), w.DWORD)),
        ("SetupDiDestroyDeviceInfoList", w.BOOL, (w.HANDLE,)),
    ):
        function = getattr(api, name)
        function.restype, function.argtypes = result, args
    return api


def _device_parent(api, handle, info):
    kind = w.ULONG()
    size = w.DWORD()
    buffer = c.create_string_buffer(4096)
    if api.SetupDiGetDevicePropertyW(handle, c.byref(info), c.byref(DEVICE_PARENT),
                                     c.byref(kind), buffer, len(buffer), c.byref(size), 0):
        if kind.value == 0x12:  # DEVPROP_TYPE_STRING
            return buffer.raw[:size.value].decode("utf-16-le", errors="replace").rstrip("\0").upper()
    return ""


def _apple_rsm_parents(api):
    handle = api.SetupDiGetClassDevsW(None, "KIS", None, 0x06)  # PRESENT | ALLCLASSES
    if handle == c.c_void_p(-1).value or handle is None:
        return set()
    parents = set()
    try:
        index = 0
        info = DeviceInfo(cbSize=c.sizeof(DeviceInfo))
        instance = c.create_unicode_buffer(1024)
        while api.SetupDiEnumDeviceInfo(handle, index, c.byref(info)):
            index += 1
            if not api.SetupDiGetDeviceInstanceIdW(handle, c.byref(info), instance, len(instance), None):
                continue
            if APPLE_KIS_RSM.fullmatch(instance.value):
                parent = _device_parent(api, handle, info)
                if parent:
                    parents.add(parent)
    finally:
        api.SetupDiDestroyDeviceInfoList(handle)
    return parents


def present_apple_devices():
    api = _setupapi()
    rsm_parents = _apple_rsm_parents(api)
    handle = api.SetupDiGetClassDevsW(None, "USB", None, 0x06)  # PRESENT | ALLCLASSES
    if handle == c.c_void_p(-1).value or handle is None:
        raise c.WinError(c.get_last_error())
    devices = []
    try:
        index = 0
        info = DeviceInfo(cbSize=c.sizeof(DeviceInfo))
        instance = c.create_unicode_buffer(1024)
        while api.SetupDiEnumDeviceInfo(handle, index, c.byref(info)):
            index += 1
            if not api.SetupDiGetDeviceInstanceIdW(handle, c.byref(info), instance, len(instance), None):
                continue
            pid = _apple_pid(instance.value)
            if pid:
                upper_inst = instance.value.upper()
                port = _location_paths(api, handle, info) if pid in {"1227", "1280", "1281", "1282", "1283", "1881"} else ""
                kis_rsm = pid == "1881" and upper_inst in rsm_parents
                devices.append(UsbDevice(pid, port, upper_inst, info.DevInst, kis_rsm))
        if c.get_last_error() != 259:  # ERROR_NO_MORE_ITEMS
            raise c.WinError(c.get_last_error())
    finally:
        api.SetupDiDestroyDeviceInfoList(handle)
    return tuple(devices)
