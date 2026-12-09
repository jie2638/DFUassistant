"""Windows USB discovery and target matching tests."""
import sys
import unittest
from unittest.mock import patch

import dfu_guide as guide
from win_usb import UsbDevice, _apple_pid, present_apple_devices


class WindowsUsbTests(unittest.TestCase):
    def setUp(self):
        platform = patch.object(guide, "WINDOWS", True)
        platform.start()
        self.addCleanup(platform.stop)

    def test_usb_instance_filters_interfaces_and_other_vendors(self):
        self.assertEqual(_apple_pid(r"USB\VID_05AC&PID_1281\ABC"), "1281")
        self.assertEqual(_apple_pid(r"usb\vid_05ac&pid_1227\DEF"), "1227")
        self.assertIsNone(_apple_pid(r"USB\VID_05AC&PID_1227&MI_00\ABC"))
        self.assertIsNone(_apple_pid(r"USB\VID_1234&PID_1227\ABC"))

    def test_dfu_is_matched_to_original_physical_port(self):
        recovery = UsbDevice("1281", "USBROOT(0)#USB(2)", "RECOVERY", 4)
        other = UsbDevice("1227", "USBROOT(0)#USB(3)", "OTHER", 5)
        with patch.object(guide, "_windows_devices", return_value=(recovery, other)) as scan:
            mode, has_recovery, targets = guide._read_global_status()
            self.assertEqual((mode, has_recovery), ("dfu", True))
            self.assertEqual(len(targets), 1)
            self.assertEqual(guide._probe_usb_port(targets[0].port), guide.UsbReading("recovery", 4))
            scan.return_value = (other,)
            self.assertEqual(guide._probe_usb_port(targets[0].port).mode, "none")
            scan.return_value += (UsbDevice("1227", recovery.port, "DFU", 6),)
            self.assertEqual(guide._probe_usb_port(targets[0].port).mode, "dfu")

    def test_no_location_and_failed_scan_do_not_make_targets(self):
        with patch.object(guide, "_windows_devices", return_value=(UsbDevice("1281", "", "RECOVERY", 4),)):
            self.assertEqual(guide._read_global_status(), ("recovery", True, ()))
        with patch.object(guide, "_windows_devices", side_effect=OSError):
            self.assertEqual(guide._read_global_status(), ("unknown", False, ()))
            self.assertEqual(guide._probe_usb_port("USBROOT(0)#USB(2)").mode, "unknown")

    def test_kis_port_is_reported_and_mobiledevice_confirms_dfu(self):
        kis = UsbDevice("1881", "USBROOT(0)#USB(2)", r"USB\VID_05AC&PID_1881\KIS", 7)
        with patch.object(guide, "_windows_devices", return_value=(kis,)):
            with patch.object(guide, "_win_restore_dfu_devices", return_value=()):
                self.assertEqual(guide._read_global_status(), ("kis", False, ()))
                self.assertEqual(guide._probe_usb_port(kis.port), guide.UsbReading("kis", 7))
                self.assertFalse(guide._windows_target_dfu(0xABCD, set(), guide.UsbReading("kis", 7)))
            dfu_info = ({"event": "dfu_add", "ecid": 0xABCD, "location": 0x14200000, "pid": 0x1227},)
            with patch.object(guide, "_win_restore_dfu_devices", return_value=dfu_info):
                self.assertEqual(guide._read_global_status(), ("dfu", False, ()))
                self.assertTrue(guide._windows_target_dfu(0xABCD, set(), guide.UsbReading("kis", 7)))
                self.assertFalse(guide._windows_target_dfu(0x9999, set(), guide.UsbReading("kis", 7)))
                self.assertFalse(guide._windows_target_dfu(
                    None, {(0xABCD, 0x14200000)}, guide.UsbReading("kis", 7)))
                self.assertTrue(guide._windows_target_dfu(None, set(), guide.UsbReading("kis", 7)))
                self.assertFalse(guide._windows_target_dfu(None, set(), guide.UsbReading("recovery", 4)))
            # MobileDevice DFU with ecid=0 (e.g. KIS handle without ECID) confirms when port left recovery.
            zero_ecid_dfu = ({"event": "dfu_add", "ecid": 0, "location": 0x14200000, "pid": 0x1227},)
            with patch.object(guide, "_win_restore_dfu_devices", return_value=zero_ecid_dfu):
                self.assertTrue(guide._windows_target_dfu(0xABCD, set(), guide.UsbReading("kis", 7)))
                self.assertFalse(guide._windows_target_dfu(0xABCD, {(0, 0x14200000)}, guide.UsbReading("kis", 7)))
        # Newly appeared 05AC:1227 on a different/companion port confirms DFU when target port turned to KIS.
        new_dfu = UsbDevice("1227", "USBROOT(0)#USB(9)", r"USB\VID_05AC&PID_1227\ECID_0000ABCD", 8)
        with (patch.object(guide, "_windows_devices", return_value=(kis, new_dfu)),
              patch.object(guide, "_win_restore_dfu_devices", return_value=())):
            self.assertTrue(guide._windows_target_dfu(0xABCD, set(), guide.UsbReading("kis", 7), set()))
            self.assertFalse(guide._windows_target_dfu(0xABCD, set(), guide.UsbReading("kis", 7), {new_dfu.instance}))
            self.assertFalse(guide._windows_target_dfu(0x9999, set(), guide.UsbReading("kis", 7), set()))
        # Apple KIS (05AC:1881) paired with child Apple RSM (KIS\VID_05AC&PID_0001) is recognized directly as DFU.
        kis_rsm = UsbDevice("1881", "USBROOT(0)#USB(2)", r"USB\VID_05AC&PID_1881\KIS", 7, kis_rsm=True)
        with (patch.object(guide, "_windows_devices", return_value=(kis_rsm,)),
              patch.object(guide, "_win_restore_dfu_devices", return_value=())):
            self.assertEqual(guide._read_global_status(), ("dfu", False, ()))
            self.assertEqual(guide.detect_mode(), "dfu")
            self.assertEqual(guide._probe_usb_port(kis_rsm.port), guide.UsbReading("dfu", 7))

    @unittest.skipUnless(sys.platform == "win32", "Windows SetupAPI")
    def test_native_enumeration_smoke(self):
        self.assertIsInstance(present_apple_devices(), tuple)
