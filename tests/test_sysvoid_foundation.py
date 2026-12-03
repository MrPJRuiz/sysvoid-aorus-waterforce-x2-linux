# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression tests that never open a real cooler."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from waterforce_linux import device, sensors


class HidValidationTests(unittest.TestCase):
    def setUp(self):
        self.cooler = device.Cooler.__new__(device.Cooler)
        self.cooler.fd = 123

    def test_malformed_hid_id_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            entry = Path(root) / "hidraw0" / "device"
            entry.mkdir(parents=True)
            (entry / "uevent").write_text("HID_ID=0003:invalid:00007A5E\n")
            with patch.object(device.glob, "glob", return_value=[str(entry.parent)]):
                self.assertEqual(device.find_hidraw(), [])

    def test_empty_query_rejected(self):
        with patch.object(self.cooler, "send") as send:
            with self.assertRaises(ValueError):
                self.cooler.query(b"")
            send.assert_not_called()

    def test_truncated_matching_reply_rejected(self):
        with patch.object(self.cooler, "_drain"), patch.object(self.cooler, "send"), \
             patch.object(device.select, "select", return_value=([123], [], [])), \
             patch.object(device.os, "read", return_value=b"\x99\xd6\x02"):
            with self.assertRaisesRegex(device.CoolerError, "truncated"):
                self.cooler.query(b"\xd6")

    def test_disconnected_query_rejected(self):
        with patch.object(self.cooler, "_drain"), patch.object(self.cooler, "send"), \
             patch.object(device.select, "select", return_value=([123], [], [])), \
             patch.object(device.os, "read", return_value=b""):
            with self.assertRaisesRegex(device.CoolerError, "disconnected"):
                self.cooler.query(b"\xd6")

    def test_full_reply_accepted(self):
        reply = b"\x99\xd6\x02\x00" + bytes(device.IN_LEN - 4)
        with patch.object(self.cooler, "_drain"), patch.object(self.cooler, "send"), \
             patch.object(device.select, "select", return_value=([123], [], [])), \
             patch.object(device.os, "read", return_value=reply):
            self.assertEqual(self.cooler.firmware(), "2.0")


class SensorDiscoveryTests(unittest.TestCase):
    def test_missing_preferred_input_uses_valid_package(self):
        with tempfile.TemporaryDirectory() as root:
            hw = Path(root) / "hwmon0"
            hw.mkdir()
            (hw / "name").write_text("coretemp\n")
            (hw / "temp1_label").write_text("Tctl\n")
            (hw / "temp2_label").write_text("Package id 0\n")
            valid = hw / "temp2_input"
            valid.write_text("45000\n")
            def fake_glob(pattern):
                return [str(hw)] if pattern == "/sys/class/hwmon/hwmon*" else [
                    str(hw / "temp1_label"), str(hw / "temp2_label")]
            with patch.object(sensors.glob, "glob", side_effect=fake_glob):
                self.assertEqual(sensors._find_cpu_temp_input(), str(valid))

    def test_invalid_frequency_is_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            bad, good = Path(root) / "bad", Path(root) / "good"
            bad.write_text("invalid\n")
            good.write_text("4200000\n")
            with patch.object(sensors.glob, "glob", return_value=[str(bad), str(good)]):
                self.assertEqual(sensors.CpuSensors.freq_mhz(), 4200)


if __name__ == "__main__":
    unittest.main()
