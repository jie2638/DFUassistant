"""Regression tests for DFU guidance; no phone is needed."""

import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import dfu_guide as guide


TARGET = guide.GuideTarget(Path("/sys/bus/usb/devices/1-2"), "/devices/usb1/1-2", 3)
OTHER = guide.GuideTarget(Path("/sys/bus/usb/devices/1-3"), "/devices/usb1/1-3", 4)


def usb_event(action, target=TARGET, devtype="usb_device", product="5ac/1227/0", devnum=3):
    return (f"{action}@{target.devpath}\0ACTION={action}\0DEVPATH={target.devpath}\0"
            f"SUBSYSTEM=usb\0DEVTYPE={devtype}\0PRODUCT={product}\0DEVNUM={devnum}\0").encode()


class FakeSocket:
    def __init__(self, *packets):
        self.packets = list(packets)
        self.closed = False

    def recvfrom(self, size):
        if not self.packets:
            raise BlockingIOError
        return self.packets.pop(0)

    def close(self):
        self.closed = True


class UsbProbeTests(unittest.TestCase):
    def setUp(self):
        platform = patch.object(guide, "WINDOWS", False)
        platform.start()
        self.addCleanup(platform.stop)

    def test_product_allowlist_covers_shared_key_sequence(self):
        for product in ("iPhone10,1", "iPhone10,6", "iPhone12,8", "iPhone14,6", "iPhone17,5", "iPhone18,4", "iPhone19,1", "iPhone (CPID 8160)"):
            with self.subTest(product=product):
                self.assertTrue(guide._supported_product(product))
        for product in ("", "iPhone9,3", "iPhone10,9", "iPhone (CPID 8010)", "iPad13,4", "iPod9,1"):
            with self.subTest(product=product):
                self.assertFalse(guide._supported_product(product))
        self.assertEqual(guide.PRODUCT_BY_BOARD[(0x8015, 0x0E)], "iPhone10,6")
        self.assertEqual(guide._product_from_board(0x8160, 0x04), "iPhone (CPID 8160)")
        self.assertIsNone(guide._product_from_board(0x8010, 0x04))

    def test_new_recovery_target_must_match_ecid(self):
        with (patch.object(guide, "_recovery_targets", return_value=[TARGET, OTHER]),
              patch.object(guide, "_read_recovery_ecid", side_effect=lambda t: 123 if t == TARGET else 456)):
            self.assertEqual(guide._find_recovery_target(123, set()), TARGET)
            self.assertIsNone(guide._find_recovery_target(123, {TARGET}))

    def test_linux_reports_lockdown_rejection(self):
        udid = "00008020-001A2B3C4D5E6F78"
        with (patch.object(guide.shutil, "which", side_effect=lambda name: name),
              patch.object(guide, "_linux_enter_recovery_with_handshake", return_value=False) as hs,
              patch.object(guide.subprocess, "run", side_effect=[
                  SimpleNamespace(returncode=0, stdout=udid),
                  SimpleNamespace(returncode=0, stdout="iPhone10,6"),
                  SimpleNamespace(returncode=0, stdout="123"),
                  SimpleNamespace(returncode=0, stdout="", stderr="Failed to enter recovery mode."),
              ]) as run):
            self.assertEqual(guide._send_linux_recovery(), ("rejected", "iPhone10,6", 123))
            # Original UDID casing must be preserved for libimobiledevice/usbmuxd.
            self.assertEqual(run.call_args.args[0], ["ideviceenterrecovery", udid])
            hs.assert_called_once_with(udid)

    def test_linux_handshake_fallback_recovers_after_cli_rejection(self):
        udid = "00008020-001A2B3C4D5E6F78"
        with (patch.object(guide.shutil, "which", side_effect=lambda name: name),
              patch.object(guide, "_linux_enter_recovery_with_handshake", return_value=True) as hs,
              patch.object(guide.subprocess, "run", side_effect=[
                  SimpleNamespace(returncode=0, stdout=udid),
                  SimpleNamespace(returncode=0, stdout="iPhone10,6"),
                  SimpleNamespace(returncode=0, stdout="123"),
                  SimpleNamespace(returncode=1, stdout="", stderr="Failed to enter recovery mode."),
              ])):
            self.assertEqual(guide._send_linux_recovery(), ("sent", "iPhone10,6", 123))
            hs.assert_called_once_with(udid)

    def test_linux_auto_pairs_before_reading_lockdown(self):
        udid = "00008020-001A2B3C4D5E6F78"
        with (patch.object(guide.shutil, "which", side_effect=lambda name: name),
              patch.object(guide.subprocess, "run", side_effect=[
                  SimpleNamespace(returncode=0, stdout=udid),
                  SimpleNamespace(returncode=1, stdout=""),  # First ProductType fails (unpaired)
                  SimpleNamespace(returncode=0, stdout="SUCCESS: Paired"),  # idevicepair pair
                  SimpleNamespace(returncode=0, stdout="iPhone10,6"),  # Retry ProductType succeeds
                  SimpleNamespace(returncode=0, stdout="123"),  # UniqueChipID
                  SimpleNamespace(returncode=0, stdout="", stderr=""),  # ideviceenterrecovery
              ]) as run):
            self.assertEqual(guide._send_linux_recovery(), ("sent", "iPhone10,6", 123))
            self.assertEqual(run.call_args_list[2].args[0], ["idevicepair", "-u", udid, "pair"])
            self.assertEqual(run.call_args_list[5].args[0], ["ideviceenterrecovery", udid])

    def test_ecid_is_read_only_from_original_recovery_enumeration(self):
        with tempfile.TemporaryDirectory() as directory:
            port = Path(directory)
            (port / "devnum").write_text("3\n")
            (port / "idVendor").write_text("05ac\n")
            (port / "idProduct").write_text("1281\n")
            target = TARGET._replace(port=port)
            serial = port / "serial"
            for invalid in ("ECID:0", "XYZECID:abcd", "ECID:0123456789abcdef0", "ECID:123z"):
                serial.write_text(invalid)
                self.assertIsNone(guide._read_recovery_ecid(target))
            serial.write_text("CPID:8015 ECID:00000000ABCD1234 SRTG:[iBoot-test]\n")
            self.assertEqual(guide._read_recovery_ecid(target), 0xABCD1234)
            (port / "devnum").write_text("4\n")
            self.assertIsNone(guide._read_recovery_ecid(target))

    def test_missing_attributes_are_not_disconnect(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "usb"
            root.mkdir()
            port = root / "1-2"
            with patch.object(guide, "USB_ROOT", root):
                self.assertEqual(guide._probe_usb_port(port).mode, "none")
                port.mkdir()
                (port / "devnum").write_text("3\n")
                (port / "idVendor").write_text("05ac\n")
                self.assertEqual(guide._probe_usb_port(port).mode, "unknown")
                (port / "idProduct").write_text("1281\n")
                self.assertEqual(guide._probe_usb_port(port), guide.UsbReading("recovery", 3))
                (port / "idProduct").write_text("1227\n")
                self.assertEqual(guide._probe_usb_port(port), guide.UsbReading("dfu", 3))
                (port / "idProduct").write_text("1881\n")
                self.assertEqual(guide._probe_usb_port(port), guide.UsbReading("dfu", 3))
                self.assertEqual(guide.detect_mode(), "dfu")
                root.rename(Path(directory) / "unavailable")
                self.assertEqual(guide._probe_usb_port(port).mode, "unknown")

    def test_kernel_events_match_target_port_and_device(self):
        self.assertEqual(guide._target_usb_event(usb_event("remove"), TARGET), "remove")
        self.assertEqual(guide._target_usb_event(usb_event("add"), TARGET), "dfu")
        self.assertEqual(guide._target_usb_event(usb_event("add", product="5ac/1881/300"), TARGET), "dfu")
        self.assertIsNone(guide._target_usb_event(usb_event("remove", devnum=2), TARGET))
        self.assertIsNone(guide._target_usb_event(usb_event("remove", devtype="usb_interface"), TARGET))
        self.assertIsNone(guide._target_usb_event(usb_event("add", target=OTHER), TARGET))
        self.assertIsNone(guide._target_usb_event(usb_event("add", product="abcd/1227/0"), TARGET))
        self.assertIsNone(guide._target_usb_event(usb_event("add", product="5ac"), TARGET))


class TestApp(guide.DFUGuideApp):
    def __init__(self):
        self.now = 0.0
        self.scheduled = []
        self.bells = 0
        super().__init__()
        self.withdraw()

    def _load_app_prefs(self):
        return {"lang": "zh", "theme": "dark"}

    def _save_app_prefs(self):
        pass

    def _start_detector(self):
        pass

    def _open_guide_socket(self, token):
        pass

    def _close_guide_socket(self):
        if self._guide_socket is not None:
            self._guide_socket.close()
            self._guide_socket = None

    def after(self, ms, fn, *args):
        self.scheduled.append((self.now + ms / 1000, lambda: fn(*args)))

    def bell(self):
        self.bells += 1

    def advance_to(self, until):
        while self.scheduled:
            self.scheduled.sort(key=lambda item: item[0])
            when, callback = self.scheduled[0]
            if when > until:
                break
            self.scheduled.pop(0)
            self.now = when
            callback()
        self.now = until


class GuideFlowTests(unittest.TestCase):
    def setUp(self):
        platform = patch.object(guide, "WINDOWS", False)
        platform.start()
        self.addCleanup(platform.stop)
        try:
            self.app = TestApp()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(self.close_app)
        self.clock = patch.object(guide, "time", SimpleNamespace(monotonic=lambda: self.app.now))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.probe = patch.object(guide, "_probe_usb_port", return_value=guide.UsbReading("recovery", 3))
        self.read = self.probe.start()
        self.addCleanup(self.probe.stop)
        self.targets = patch.object(guide, "_recovery_targets", return_value=[TARGET])
        self.find = self.targets.start()
        self.addCleanup(self.targets.stop)
        self.snapshot = patch.object(guide, "_read_global_status", return_value=("recovery", True, (TARGET,)))
        self.status = self.snapshot.start()
        self.addCleanup(self.snapshot.stop)
        self.tool = self.enter_patch(guide.shutil, "which", return_value=None)
        self.serial = self.enter_patch(guide, "_read_recovery_serial", return_value="CPID:8015 BDID:0E")
        self.app._rescan()
        self.assertEqual(self.app.btn_primary["text"], "开始两步引导")

    def enter_patch(self, module, name, **kwargs):
        patcher = patch.object(module, name, **kwargs)
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def enable_restart(self):
        self.tool.return_value = "/usr/bin/irecovery"
        self.ecid = self.enter_patch(guide, "_read_recovery_ecid", return_value=0xABCD1234)
        self.query = self.enter_patch(guide, "_query_recovery_info", return_value={})
        self.proc = Mock(poll=Mock(return_value=None))
        self.proc.communicate = Mock(return_value=("", ""))
        self.proc.returncode = 0
        self.launch = self.enter_patch(guide.subprocess, "Popen", return_value=self.proc)

    def close_app(self):
        if not self.app._closing:
            self.app._on_close()

    def start(self):
        self.app.btn_primary.invoke()
        self.assertEqual(self.app.state, "hold_both")

    def send(self, *packets):
        sock = FakeSocket(*packets)
        self.app._guide_socket = sock
        self.app._check_guide_usb(self.app._guide_token)
        return sock

    def assert_success(self):
        self.assertEqual(self.app.title_lbl["text"], "成功进入 DFU")
        self.assertEqual(self.app.count_lbl["text"], "OK")
        self.assertEqual(self.app.state, "done")
        self.assertIsNone(self.app._guide_target)

    def test_target_disconnect_at_three_seconds_keeps_five_plus_ten_timing(self):
        self.start()
        self.app.advance_to(3)
        self.read.return_value = guide.UsbReading("none")
        self.app.advance_to(3.1)
        self.assertEqual(self.app.state, "hold_both")
        self.assertIn("约 3.0 秒检测到 USB 断连", self.app.sub_lbl["text"])
        self.assertIn("继续按住两键", self.app.sub_lbl["text"])
        self.assertEqual(self.app.count_lbl["text"], "2")
        self.app.advance_to(4.99)
        self.assertEqual(self.app.state, "hold_both")
        self.assertEqual(self.app.bells, 0)
        self.app.advance_to(5.1)
        self.assertEqual(self.app.state, "hold_volume_down")
        self.assertEqual(self.app.count_lbl["text"], "10")
        self.assertEqual(self.app.bells, 1)
        self.app.advance_to(14.99)
        self.assertEqual(self.app.state, "hold_volume_down")
        self.app.advance_to(15.2)
        self.assertEqual(self.app.state, "detect")

    def test_restart_launches_once_and_success_shows_measured_timing(self):
        self.enable_restart()
        self.start()
        self.app.advance_to(2.49)
        self.launch.assert_not_called()
        self.app.advance_to(2.51)
        self.assertEqual(
            [call.args[0][-1] for call in self.launch.call_args_list],
            ["setenv auto-boot true", "saveenv", "reboot"],
        )
        self.app.advance_to(3)
        self.read.return_value = guide.UsbReading("none")
        self.app.advance_to(3.1)
        self.assertEqual(self.app.state, "hold_both")
        self.app.advance_to(5.1)
        self.assertEqual(self.app.state, "hold_volume_down")
        self.app.advance_to(13.0)
        self.read.return_value = guide.UsbReading("dfu", 4)
        self.app.advance_to(13.1)
        self.assert_success()
        info = self.app.info.get("1.0", "end")
        self.assertIn("第 2.5 秒启动辅助重启", info)
        self.assertIn("第 3.0 秒检测到 USB 断连", info)
        self.assertIn("约 8.0 秒检测到 DFU", info)

    def test_unsupported_recovery_product_is_rejected_before_countdown(self):
        self.enable_restart()
        self.serial.return_value = ""
        self.query.return_value = {"product": "iPhone9,3"}
        self.app.btn_primary.invoke()
        self.assertEqual(self.app.state, "intro")
        self.assertIn(guide.SUPPORTED_TEXT, self.app.info.get("1.0", "end"))
        self.launch.assert_not_called()

    def test_restart_skips_when_target_ecid_changed(self):
        self.enable_restart()
        self.start()
        self.ecid.return_value = 0xABCD1235
        self.app.advance_to(2.6)
        self.launch.assert_not_called()
        self.assertIn("原恢复模式设备已变化", self.app.sub_lbl["text"])

    def test_restart_skips_when_device_disconnected_before_launch(self):
        self.enable_restart()
        self.start()
        self.read.return_value = guide.UsbReading("none")
        self.app.advance_to(2.6)
        self.launch.assert_not_called()

    def test_cancellation_stops_running_restart(self):
        self.enable_restart()
        self.start()
        self.app.advance_to(2.6)
        self.app.btn_secondary.invoke()
        self.assertEqual(self.launch.call_count, 3)
        self.app.advance_to(6)
        self.assertEqual(self.app.state, "intro")

    def test_canceled_restart_timer_cannot_fire_into_new_attempt(self):
        self.enable_restart()
        self.start()
        self.app.advance_to(1)
        self.app.btn_secondary.invoke()
        self.start()
        self.app.advance_to(2.6)
        self.launch.assert_not_called()
        self.app.advance_to(3.6)
        self.assertEqual(self.launch.call_count, 3)

    def test_restart_chain_finishes_before_loosing_side_button(self):
        self.enable_restart()
        self.start()
        self.app.advance_to(4.3)
        self.assertEqual(self.launch.call_count, 3)
        self.assertIn("辅助重启", self.app.sub_lbl["text"])
        self.assertEqual(self.app.state, "hold_both")
        self.app.advance_to(5.1)
        self.assertEqual(self.app.state, "hold_volume_down")

    def test_kernel_remove_records_disconnect_even_if_port_is_reconnected(self):
        self.start()
        self.send((usb_event("remove"), (0, 1)))
        self.assertEqual(self.app.state, "hold_both")
        self.assertIn("检测到 USB 断连", self.app.sub_lbl["text"])

    def test_changed_enumeration_number_is_disconnect_fallback(self):
        self.start()
        self.read.return_value = guide.UsbReading("recovery", 9)
        self.app.advance_to(0.1)
        self.assertEqual(self.app.state, "hold_both")
        self.assertIn("检测到 USB 断连", self.app.sub_lbl["text"])

    def test_read_errors_and_unrelated_events_do_not_show_disconnect(self):
        self.start()
        self.read.return_value = guide.UsbReading("unknown")
        self.send((usb_event("remove", target=OTHER), (0, 1)),
                  (usb_event("remove"), (1234, 1)),
                  (usb_event("add", target=OTHER), (0, 1)))
        self.app.advance_to(4.9)
        self.assertEqual(self.app.state, "hold_both")
        self.assertNotIn("检测到 USB 断连", self.app.sub_lbl["text"])
        self.app.advance_to(5.1)
        self.assertEqual(self.app.state, "hold_volume_down")
        self.assertIn("松开侧边键", self.app.phase_lbl["text"])
        self.assertEqual(self.app.sub_lbl["text"], "")

    def test_dfu_wins_over_remove_during_first_hold(self):
        self.start()
        sock = self.send((usb_event("remove"), (0, 1)), (usb_event("add"), (0, 1)))
        self.assert_success()
        self.assertTrue(sock.closed)
        self.app.advance_to(35)
        self.assert_success()
        self.assertEqual(self.app.bells, 1)

    def test_dfu_during_second_hold_preempts_timer(self):
        self.start()
        self.app.advance_to(5.1)
        self.assertEqual(self.app.state, "hold_volume_down")
        self.read.return_value = guide.UsbReading("dfu", 4)
        self.app.advance_to(5.2)
        self.assert_success()

    def test_dfu_during_final_wait_preempts_result_timer(self):
        self.start()
        self.app.advance_to(15.2)
        self.assertEqual(self.app.state, "detect")
        self.read.return_value = guide.UsbReading("dfu", 4)
        self.app.advance_to(15.3)
        self.assert_success()

    def test_result_deadline_rechecks_usb_before_failure(self):
        self.start()
        self.app.advance_to(15.2)
        self.assertEqual(self.app.state, "detect")
        # Withhold polling to exercise the deadline's own arbitration.
        with patch.object(self.app, "_guide_poll"):
            self.app.advance_to(29.9)
            self.read.return_value = guide.UsbReading("dfu", 4)
            self.app.advance_to(30.5)
        self.assert_success()

    def test_unrelated_global_dfu_neither_hides_start_nor_reports_success(self):
        self.app._handle_event(("mode", ("dfu", True, (TARGET,))))
        self.start()
        self.app.advance_to(31)
        self.assertEqual(self.app.state, "done")
        self.assertIn("没检测到 DFU", self.app.title_lbl["text"])
        self.assertIn("停在恢复模式", self.app.info.get("1.0", "end"))

    def test_start_does_not_switch_targets(self):
        self.find.return_value = [OTHER]
        self.read.return_value = guide.UsbReading("none")
        self.app.btn_primary.invoke()
        self.assertEqual(self.app.state, "intro")
        self.assertIsNone(self.app._guide_target)
        self.assertIn("设备已变化", self.app.info.get("1.0", "end"))

    def test_start_refuses_multiple_recovery_devices(self):
        self.find.return_value = [TARGET, OTHER]
        self.status.return_value = ("recovery", True, (TARGET, OTHER))
        self.app.btn_primary.invoke()
        self.assertEqual(self.app.state, "intro")
        self.assertEqual(self.app.btn_primary["text"], "重新检测")
        self.assertIn("多台恢复模式设备", self.app.info.get("1.0", "end"))

    def test_target_already_in_dfu_on_click(self):
        self.find.return_value = []
        self.read.return_value = guide.UsbReading("dfu", 4)
        self.app.btn_primary.invoke()
        self.assert_success()

    def test_canceled_attempt_cannot_advance_new_attempt(self):
        self.start()
        old_token = self.app._guide_token
        self.send((usb_event("remove"), (0, 1)))
        self.assertIn("检测到 USB 断连", self.app.sub_lbl["text"])
        self.app.btn_secondary.invoke()
        self.start()
        self.assertNotIn("检测到 USB 断连", self.app.sub_lbl["text"])
        self.read.return_value = guide.UsbReading("dfu", 4)
        self.app._check_guide_usb(old_token)
        self.app._guide_poll(old_token)
        self.assertEqual(self.app.state, "hold_both")
        self.read.return_value = guide.UsbReading("recovery", 3)
        self.app.advance_to(5.1)
        self.assertEqual(self.app.bells, 1)
        self.assertEqual(self.app.state, "hold_volume_down")

    def test_windows_kis_dfu_confirmed_by_mobiledevice_ecid(self):
        with (patch.object(guide, "WINDOWS", True),
              patch.object(guide, "_windows_devices", return_value=()),
              patch.object(guide, "_read_recovery_ecid", return_value=0xABCD1234),
              patch.object(guide, "_win_restore_dfu_devices", return_value=()) as dfu_watch,
              patch.object(guide, "_windows_helper_command", return_value=["noop"]),
              patch.object(guide.subprocess, "Popen", side_effect=OSError)):
            self.start()
            self.app.advance_to(3.0)
            self.read.return_value = guide.UsbReading("none")
            self.app.advance_to(5.1)
            self.assertEqual(self.app.state, "hold_volume_down")
            # Unrelated DFU device with different ECID must not trigger success.
            self.read.return_value = guide.UsbReading("kis", 7)
            dfu_watch.return_value = ({"event": "dfu_add", "ecid": 0x99999999, "location": 1},)
            self.app.advance_to(8.0)
            self.assertEqual(self.app.state, "hold_volume_down")
            # Matching ECID from MobileDevice.dll confirms DFU even over KIS (05ac:1881).
            dfu_watch.return_value = ({"event": "dfu_add", "ecid": 0xABCD1234, "location": 2},)
            self.app.advance_to(8.2)
            self.assert_success()

    def test_window_and_header_logo_assets_load(self):
        self.assertIsNotNone(self.app._icon_image)
        self.assertIsNotNone(self.app._header_logo)
        self.assertEqual(self.app.winfo_class(), "Dfuassistant")
        self.assertEqual(self.app.version_lbl["text"], f"v{guide.APP_VERSION}")
        self.assertIsNotNone(self.app._screen_ring)
        self.assertEqual(set(self.app._phone_glows), {"volup", "voldown", "side"})
        svg_path = Path(guide.__file__).resolve().parent / "packaging" / "dfuassistant.svg"
        self.assertNotIn("<image", svg_path.read_text(encoding="utf-8"))

    def test_background_sys_theme_event_updates_theme(self):
        self.app.set_theme("system")
        self.app.resolved_theme = "dark"
        self.app._handle_event(("sys_theme", "light"))
        self.assertEqual(self.app.resolved_theme, "light")
        self.assertEqual(self.app.colors["bg"], guide.THEMES["light"]["bg"])

    def test_auto_recovery_failure_shows_manual_recovery_steps_both_platforms(self):
        self.status.return_value = ("normal", False, ())
        self.app._rescan()
        for win_flag in (False, True):
            with (self.subTest(windows=win_flag),
                  patch.object(guide, "WINDOWS", win_flag),
                  patch.object(guide.threading, "Thread")):
                self.app.set_language("zh")
                self.app.start_auto_recovery()
                self.app._handle_auto_event(("auto_result", self.app._auto_token, "rejected"))
                info_zh = self.app.info.get("1.0", "end")
                self.assertIn("也可手动进入恢复模式", info_zh)
                self.assertIn("音量 +", info_zh)
                self.assertIn("音量 −", info_zh)
                self.assertIn("侧边键", info_zh)
                # Switching to English preserves and translates the manual recovery steps.
                self.app.set_language("en")
                info_en = self.app.info.get("1.0", "end")
                self.assertIn("Or enter Recovery Mode manually:", info_en)
                self.assertIn("Volume +", info_en)
                # Unsupported model must NOT show the Face ID manual recovery steps.
                self.app.set_language("zh")
                self.app.start_auto_recovery()
                self.app._handle_auto_event(("auto_result", self.app._auto_token, "unsupported"))
                self.assertNotIn("也可手动进入恢复模式", self.app.info.get("1.0", "end"))

    def test_auto_recovery_wait_shows_25s_countdown_on_windows(self):
        self.assertEqual(guide.AUTO_RECOVERY_POLL_SECONDS, 25)
        self.status.return_value = ("normal", False, ())
        self.app._rescan()
        with (patch.object(guide, "WINDOWS", True),
              patch.object(guide.threading, "Thread")):
            self.app.start_auto_recovery()
            self.assertEqual(self.app.state, "busy")
            self.assertEqual(self.app.count_lbl["text"], "…")
            self.app._handle_auto_event(("auto_wait", self.app._auto_token, self.app.now + 25))
            self.assertEqual(self.app.count_lbl["text"], "25")
            self.assertEqual(self.app.count_unit["text"], "秒")
            self.app.advance_to(3.1)
            self.assertEqual(self.app.count_lbl["text"], "22")
            self.assertIn("25 秒", self.app.sub_lbl["text"])

    def test_linux_guidance_supports_kis_dfu_and_clean_hints(self):
        self.status.return_value = ("normal", False, ())
        self.app._rescan()
        with patch.object(guide.threading, "Thread"):
            self.app.start_auto_recovery()
            self.app._handle_auto_event(("auto_wait", self.app._auto_token, self.app.now + 25))
            self.assertEqual(self.app.count_lbl["text"], "25")
            self.app.advance_to(3.1)
            self.assertEqual(self.app.count_lbl["text"], "22")
        # Cross-port KIS DFU (05ac:1881) confirms DFU once recovery port disconnects.
        self.status.return_value = ("recovery", True, (TARGET,))
        self.app._rescan()
        self.read.return_value = guide.UsbReading("recovery", 3)
        with patch.object(guide, "_linux_dfu_devices", return_value=set()) as linux_dfu:
            self.start()
            self.read.return_value = guide.UsbReading("none")
            linux_dfu.return_value = {("1-9", 11)}
            self.app.advance_to(6.0)
            self.assert_success()
        # Linux failure screen keeps clean hint without Windows driver wording.
        self.app._rescan()
        self.read.return_value = guide.UsbReading("recovery", 3)
        with patch.object(guide, "_linux_dfu_devices", return_value=set()):
            self.start()
            self.read.return_value = guide.UsbReading("none")
            self.app.advance_to(40)
        info = self.app.info.get("1.0", "end")
        self.assertIn("请检查数据线和 USB 端口。", info)
        self.assertNotIn("Apple Mobile Device Support", info)

    def test_autoboot_reset_and_exit_recovery_both_platforms(self):
        # Recovery intro exposes one-click Exit Recovery button in ZH & EN.
        self.assertEqual(self.app.btn_secondary["text"], "退出恢复模式")
        self.app.set_language("en")
        self.assertEqual(self.app.btn_secondary["text"], "Exit Recovery Mode")
        self.app.set_language("zh")
        # Clicking Exit Recovery enters busy exit state and handles completion.
        with patch.object(guide.threading, "Thread"):
            self.app.btn_secondary.invoke()
            self.assertEqual(self.app.state, "busy")
            self.assertEqual(self.app._auto_kind, "exit")
            self.app._handle_auto_event(("exit_wait", self.app._auto_token))
            self.assertEqual(self.app.phase_lbl["text"], "等待设备重启进入 iOS")
            self.status.return_value = ("normal", False, ())
            self.app._handle_auto_event(("exit_ok", self.app._auto_token))
            self.assertEqual(self.app.state, "intro")
            self.assertIn("已退出恢复模式", self.app.info.get("1.0", "end"))
        # Linux _ensure_recovery_autoboot sets auto-boot=true + saveenv WITHOUT rebooting.
        with (patch.object(guide, "WINDOWS", False),
              patch.object(guide.shutil, "which", return_value="/usr/bin/irecovery"),
              patch.object(guide.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run):
            self.assertTrue(guide._ensure_recovery_autoboot(0x1234))
            self.assertEqual([c.args[0][-1] for c in run.call_args_list], ["setenv auto-boot true", "saveenv"])
            run.reset_mock()
            self.assertEqual(guide._exit_recovery_device(0x1234), "sent")
            self.assertEqual([c.args[0][-1] for c in run.call_args_list],
                             ["setenv auto-boot true", "saveenv", "reboot"])
        # Windows _ensure_recovery_autoboot and _exit_recovery_device call helper flags.
        with (patch.object(guide, "WINDOWS", True),
              patch.object(guide, "_windows_helper", return_value=SimpleNamespace(returncode=0)) as helper):
            self.assertTrue(guide._ensure_recovery_autoboot(0x1234))
            self.assertEqual(helper.call_args.args, ("--set-autoboot", str(0x1234)))
            self.assertEqual(guide._exit_recovery_device(0x1234), "sent")
            self.assertEqual(helper.call_args.args, ("--exit-recovery", str(0x1234)))
        # _auto_recovery_worker automatically resets auto-boot as soon as recovery target appears.
        with (patch.object(guide, "WINDOWS", False),
              patch.object(guide, "_send_linux_recovery", return_value=("sent", "iPhone15,2", 0xABCD)),
              patch.object(guide, "_find_recovery_target", return_value=TARGET),
              patch.object(guide, "_ensure_recovery_autoboot", return_value=True) as reset_ab):
            self.app._auto_token += 1
            self.app._auto_recovery_worker(self.app._auto_token)
            reset_ab.assert_called_once_with(0xABCD)

    def test_language_switcher_supports_only_zh_and_en(self):
        self.assertEqual(guide.LANGS, ("zh", "en"))
        self.assertEqual(self.app.lang, "zh")
        self.assertEqual(self.app.btn_primary["text"], "开始两步引导")
        # Intro status notes re-translate dynamically when toggling language.
        self.app._auto_busy = True
        self.app._auto_token += 1
        self.app._handle_auto_event(("auto_ok", self.app._auto_token, TARGET, "iPhone15,2", 0xABCD))
        self.assertIn("已进入恢复模式", self.app.info.get("1.0", "end"))
        self.app.btn_lang.invoke()
        self.assertEqual(self.app.lang, "en")
        self.assertEqual(self.app.title(), "DFU Assistant")
        self.assertEqual(self.app.btn_primary["text"], "Start Two-Step Guide")
        self.assertIn("Entered Recovery Mode", self.app.info.get("1.0", "end"))
        self.assertNotIn("已进入恢复模式", self.app.info.get("1.0", "end"))
        # Unsupported languages are ignored.
        self.app.set_language("ja")
        self.assertEqual(self.app.lang, "en")
        # Language switch during active guide preserves state and updates text.
        self.app.btn_primary.invoke()
        self.assertEqual(self.app.state, "hold_both")
        self.assertEqual(self.app.title_lbl["text"], "Two-Step DFU Guide")
        self.app.toggle_language()
        self.assertEqual(self.app.lang, "zh")
        self.assertEqual(self.app.state, "hold_both")
        self.assertEqual(self.app.title_lbl["text"], "两步引导")

    def test_theme_switcher_cycles_system_light_dark(self):
        self.assertEqual(self.app.theme_pref, "dark")
        self.assertEqual(self.app.colors["bg"], guide.THEMES["dark"]["bg"])
        with patch.object(guide, "_detect_system_theme", return_value="light"):
            self.app.btn_theme.invoke()  # dark -> system
            self.assertEqual(self.app.theme_pref, "system")
            self.assertEqual(self.app.resolved_theme, "light")
            self.assertEqual(self.app.colors["bg"], guide.THEMES["light"]["bg"])
            self.app.btn_theme.invoke()  # system -> light
            self.assertEqual(self.app.theme_pref, "light")
            self.assertEqual(self.app.resolved_theme, "light")
            self.app.btn_theme.invoke()  # light -> dark
            self.assertEqual(self.app.theme_pref, "dark")
            self.assertEqual(self.app.resolved_theme, "dark")
            self.assertEqual(self.app.colors["bg"], guide.THEMES["dark"]["bg"])

    def test_workflow_stepper_and_done_screen_retranslate(self):
        self.status.return_value = ("none", False, ())
        self.app._rescan()
        self.assertEqual(self.app._workflow_stage(), 0)
        self.status.return_value = ("normal", False, ())
        self.app._rescan()
        self.assertEqual(self.app._workflow_stage(), 1)
        self.status.return_value = ("recovery", True, (TARGET,))
        self.app._rescan()
        self.assertEqual(self.app._workflow_stage(), 2)
        self.start()
        self.app.advance_to(3.0)
        self.read.return_value = guide.UsbReading("none")
        self.app.advance_to(3.1)
        self.app.advance_to(5.1)
        self.app.advance_to(9.5)
        self.read.return_value = guide.UsbReading("dfu", 4)
        self.app.advance_to(9.6)
        self.assertEqual(self.app.state, "done")
        self.assertEqual(self.app._workflow_stage(), 3)
        self.assertIn("检测到 USB 断连", self.app.info.get("1.0", "end"))
        self.app.set_language("en")
        info_en = self.app.info.get("1.0", "end")
        self.assertIn("USB disconnect detected", info_en)
        self.assertNotIn("检测到 USB 断连", info_en)
        self.assertIn("DFU detected ~", info_en)


if __name__ == "__main__":
    unittest.main()
