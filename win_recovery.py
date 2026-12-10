"""Normal-mode recovery via the locally installed Apple USB runtime."""

import ctypes as c
import json
import os
from pathlib import Path
import sys
import threading

UTF8 = 0x08000100


class Notification(c.Structure):
    _fields_ = [("device", c.c_void_p), ("message", c.c_uint32)]


Callback = c.CFUNCTYPE(None, c.POINTER(Notification), c.c_void_p)


def runtime_paths():
    roots = dict.fromkeys(os.environ.get(name) for name in ("CommonProgramW6432", "CommonProgramFiles"))
    return tuple(Path(root) / "Apple" / "Mobile Device Support" for root in roots if root)


def bind(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = restype, argtypes
    return fn


def _load_runtime(operation, *args):
    for folder in runtime_paths():
        try:
            with os.add_dll_directory(str(folder)):
                core = c.CDLL(str(folder / "CoreFoundation.dll"), winmode=0x1100)
                mobile = c.CDLL(str(folder / "MobileDevice.dll"), winmode=0x1100)
                return operation(mobile, core, *args)
        except (OSError, AttributeError, ValueError):
            continue
    return None


def enter_recovery(is_supported):
    """Read the model and ECID before sending one Lockdown recovery request."""
    result = _load_runtime(_enter, is_supported)
    return result if result is not None else ("runtime", "", None)


def _enter(mobile, core, is_supported):
    ptr = c.c_void_p
    connect = bind(mobile, "AMDeviceConnect", c.c_uint32, ptr)
    disconnect = bind(mobile, "AMDeviceDisconnect", c.c_uint32, ptr)
    paired = bind(mobile, "AMDeviceIsPaired", c.c_int, ptr)
    validate = bind(mobile, "AMDeviceValidatePairing", c.c_uint32, ptr)
    start = bind(mobile, "AMDeviceStartSession", c.c_uint32, ptr)
    stop = bind(mobile, "AMDeviceStopSession", c.c_uint32, ptr)
    copy_value = bind(mobile, "AMDeviceCopyValue", ptr, ptr, ptr, ptr)
    enter = bind(mobile, "AMDeviceEnterRecovery", c.c_uint32, ptr)
    interface = bind(mobile, "AMDeviceGetInterfaceType", c.c_uint32, ptr)
    subscribe = bind(mobile, "AMDeviceNotificationSubscribe", c.c_uint32,
                     Callback, c.c_uint32, c.c_uint32, ptr, c.POINTER(ptr))
    unsubscribe = bind(mobile, "AMDeviceNotificationUnsubscribe", c.c_uint32, ptr)
    retain = bind(core, "CFRetain", ptr, ptr)
    release = bind(core, "CFRelease", None, ptr)
    make_string = bind(core, "CFStringCreateWithCString", ptr, ptr, c.c_char_p, c.c_uint32)
    get_string = bind(core, "CFStringGetCString", c.c_bool, ptr, c.c_void_p, c.c_ssize_t, c.c_uint32)
    get_number = bind(core, "CFNumberGetValue", c.c_bool, ptr, c.c_int, ptr)
    run_loop = bind(core, "CFRunLoopRunInMode", c.c_int32, ptr, c.c_double, c.c_bool)
    default_mode = ptr.in_dll(core, "kCFRunLoopDefaultMode")

    def read_value(device, name, decode):
        key = make_string(None, name, UTF8)
        if not key:
            return None
        try:
            value = copy_value(device, None, key)
        finally:
            release(key)
        if not value:
            return None
        try:
            return decode(value)
        finally:
            release(value)

    def read_product(value):
        buf = c.create_string_buffer(64)
        if get_string(value, buf, len(buf), UTF8):
            return buf.value.decode("ascii", "replace")
        return None

    def read_ecid(value):
        ecid = c.c_int64()
        if get_number(value, 4, c.byref(ecid)):  # kCFNumberSInt64Type
            return c.c_uint64(ecid.value).value or None
        return None

    devices = set()
    lock = threading.Lock()

    @Callback
    def notification(info, _context):
        device, message = info.contents.device, info.contents.message
        with lock:
            if message == 1 and device and device not in devices and interface(device) == 1:
                retain(device)
                devices.add(device)
            elif message == 2 and device in devices:
                devices.remove(device)
                release(device)

    subscription = ptr()
    if subscribe(notification, 0, 0, None, c.byref(subscription)):
        return "service", "", None
    try:
        run_loop(default_mode, 1.0, False)
        with lock:
            if len(devices) != 1:
                return ("multiple" if devices else "device"), "", None
            device, = devices
            retain(device)
        try:
            if connect(device):
                return "connect", "", None
            try:
                if not paired(device) or validate(device) or start(device):
                    return "trust", "", None
                try:
                    product = read_value(device, b"ProductType", read_product)
                    if not product:
                        return "model", "", None
                    if not is_supported(product):
                        return "unsupported", product, None
                    ecid = read_value(device, b"UniqueChipID", read_ecid)
                    if ecid is None:
                        return "model", product, None
                    error = enter(device)
                    return (f"rejected:{error:08X}" if error else "sent"), product, ecid
                finally:
                    stop(device)
            finally:
                disconnect(device)
        finally:
            release(device)
    finally:
        unsubscribe(subscription)
        with lock:
            for device in devices:
                release(device)
            devices.clear()


RestoreCallback = c.CFUNCTYPE(None, c.c_void_p, c.c_void_p)
_restore_callbacks = ()


def recovery_device(ecid=None, action="reboot"):
    """Identify one recovery device, reset auto-boot, or restart the recovery device."""
    return _load_runtime(_recovery_device, ecid, action)


def set_autoboot(ecid=0):
    """Set auto-boot=true on a connected recovery device without rebooting."""
    return recovery_device(ecid, action="set_autoboot") is True


def exit_recovery(ecid=0):
    """Set auto-boot=true and reboot a connected recovery device back into iOS."""
    return recovery_device(ecid, action="exit") is True


def _recovery_device(mobile, core, ecid, action="reboot"):
    global _restore_callbacks
    ptr = c.c_void_p
    register = bind(mobile, "AMRestoreRegisterForDeviceNotifications", c.c_uint32,
                    RestoreCallback, RestoreCallback, RestoreCallback, RestoreCallback, c.c_uint32, ptr)
    get_ecid = bind(mobile, "AMRecoveryModeDeviceGetECID", c.c_uint64, ptr)
    get_chip = bind(mobile, "AMRecoveryModeDeviceGetChipID", c.c_uint32, ptr)
    get_board = bind(mobile, "AMRecoveryModeDeviceGetBoardID", c.c_uint32, ptr)
    run_loop = bind(core, "CFRunLoopRunInMode", c.c_int32, ptr, c.c_double, c.c_bool)
    default_mode = ptr.in_dll(core, "kCFRunLoopDefaultMode")
    retain = bind(core, "CFRetain", ptr, ptr)
    release = bind(core, "CFRelease", None, ptr)
    if ecid is not None:
        set_boot = bind(mobile, "AMRecoveryModeDeviceSetAutoBoot", c.c_uint32, ptr, c.c_bool)
        reboot = bind(mobile, "AMRecoveryModeDeviceReboot", c.c_uint32, ptr) if action != "set_autoboot" else None

    devices = {}
    lock = threading.Lock()

    @RestoreCallback
    def connected(device, _context):
        if not device:
            return
        with lock:
            if device not in devices:
                retain(device)
                devices[device] = (get_ecid(device), get_chip(device), get_board(device))

    @RestoreCallback
    def disconnected(device, _context):
        with lock:
            if devices.pop(device, None) is not None:
                release(device)

    @RestoreCallback
    def ignore(_device, _context):
        pass

    # This helper uses a process-scoped subscription. Keep the callbacks alive until exit.
    _restore_callbacks = (ignore, connected, disconnected)
    if register(ignore, connected, ignore, disconnected, 0, None):
        return None
    try:
        if ecid is None:
            run_loop(default_mode, 0.75, False)
            with lock:
                return next(iter(devices.values())) if len(devices) == 1 else None
        polls = 40 if action in ("exit", "set_autoboot") else 24
        for _ in range(polls):
            with lock:
                if ecid:
                    device = next((dev for dev, data in devices.items() if data[0] == ecid), None)
                else:
                    device = next(iter(devices)) if len(devices) == 1 else None
                if device is not None:
                    retain(device)
            if device is not None:
                try:
                    if set_boot(device, True) != 0:
                        return False
                    if action == "set_autoboot":
                        return True
                    return reboot(device) == 0
                finally:
                    release(device)
            run_loop(default_mode, 0.05, False)
        return False
    finally:
        with lock:
            for device in devices:
                release(device)
            devices.clear()


def watch_restore_devices():
    """Stream DFU and Recovery notifications from MobileDevice.dll as JSON lines."""
    result = _load_runtime(_watch_restore_devices)
    if result is None:
        print(json.dumps({"event": "unavailable"}), flush=True)
        return 1
    return 0


def _optional_bind(dll, name, restype, *argtypes):
    try:
        return bind(dll, name, restype, *argtypes)
    except AttributeError:
        return None


def _safe_int(fn, device, default=0):
    if fn is None:
        return default
    try:
        return int(fn(device))
    except (OSError, ValueError, TypeError):
        return default


def _watch_restore_devices(mobile, core):
    global _restore_callbacks
    ptr = c.c_void_p
    register = bind(mobile, "AMRestoreRegisterForDeviceNotifications", c.c_uint32,
                    RestoreCallback, RestoreCallback, RestoreCallback, RestoreCallback, c.c_uint32, ptr)
    get_dfu_ecid = _optional_bind(mobile, "AMDFUModeDeviceGetECID", c.c_uint64, ptr)
    get_dfu_chip = _optional_bind(mobile, "AMDFUModeDeviceGetChipID", c.c_uint32, ptr)
    get_dfu_board = _optional_bind(mobile, "AMDFUModeDeviceGetBoardID", c.c_uint32, ptr)
    get_dfu_loc = _optional_bind(mobile, "AMDFUModeDeviceGetLocationID", c.c_uint32, ptr)
    get_dfu_pid = _optional_bind(mobile, "AMDFUModeDeviceGetProductID", c.c_uint32, ptr)
    get_rec_ecid = _optional_bind(mobile, "AMRecoveryModeDeviceGetECID", c.c_uint64, ptr)
    get_rec_chip = _optional_bind(mobile, "AMRecoveryModeDeviceGetChipID", c.c_uint32, ptr)
    get_rec_board = _optional_bind(mobile, "AMRecoveryModeDeviceGetBoardID", c.c_uint32, ptr)
    get_rec_loc = _optional_bind(mobile, "AMRecoveryModeDeviceGetLocationID", c.c_uint32, ptr)
    run_loop = bind(core, "CFRunLoopRunInMode", c.c_int32, ptr, c.c_double, c.c_bool)
    default_mode = ptr.in_dll(core, "kCFRunLoopDefaultMode")
    retain = bind(core, "CFRetain", ptr, ptr)
    release = bind(core, "CFRelease", None, ptr)

    dfu_devices = {}
    rec_devices = {}
    lock = threading.Lock()
    stop = threading.Event()

    def emit(payload):
        try:
            print(json.dumps(payload), flush=True)
        except OSError:
            stop.set()

    @RestoreCallback
    def dfu_connected(device, _context):
        if not device:
            return
        with lock:
            if device in dfu_devices:
                return
            retain(device)
            info = {
                "ecid": _safe_int(get_dfu_ecid, device),
                "chip": _safe_int(get_dfu_chip, device),
                "board": _safe_int(get_dfu_board, device),
                "location": _safe_int(get_dfu_loc, device),
                "pid": _safe_int(get_dfu_pid, device, 0x1227),
            }
            dfu_devices[device] = info
        emit({"event": "dfu_add", **info})

    @RestoreCallback
    def dfu_disconnected(device, _context):
        with lock:
            info = dfu_devices.pop(device, None)
            if info is not None:
                release(device)
        if info is not None:
            emit({"event": "dfu_remove", "ecid": info["ecid"], "location": info["location"]})

    @RestoreCallback
    def rec_connected(device, _context):
        if not device:
            return
        with lock:
            if device in rec_devices:
                return
            retain(device)
            info = {
                "ecid": _safe_int(get_rec_ecid, device),
                "chip": _safe_int(get_rec_chip, device),
                "board": _safe_int(get_rec_board, device),
                "location": _safe_int(get_rec_loc, device),
            }
            rec_devices[device] = info
        emit({"event": "recovery_add", **info})

    @RestoreCallback
    def rec_disconnected(device, _context):
        with lock:
            info = rec_devices.pop(device, None)
            if info is not None:
                release(device)
        if info is not None:
            emit({"event": "recovery_remove", "ecid": info["ecid"], "location": info["location"]})

    _restore_callbacks = (dfu_connected, rec_connected, dfu_disconnected, rec_disconnected)
    if register(dfu_connected, rec_connected, dfu_disconnected, rec_disconnected, 0, None):
        return None

    def watch_stdin():
        try:
            while sys.stdin.read(1):
                pass
        except OSError:
            pass
        stop.set()

    threading.Thread(target=watch_stdin, daemon=True).start()
    emit({"event": "ready"})
    try:
        while not stop.is_set():
            run_loop(default_mode, 0.1, False)
    finally:
        with lock:
            for device in list(dfu_devices) + list(rec_devices):
                release(device)
            dfu_devices.clear()
            rec_devices.clear()
    return True
