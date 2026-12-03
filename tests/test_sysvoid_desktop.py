# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from unittest.mock import Mock, patch

from waterforce_linux import desktop


class DesktopTests(unittest.TestCase):
    def test_missing_metric_is_not_zero(self):
        self.assertEqual(desktop.format_metric(None, "%"), "Unavailable")
        self.assertEqual(desktop.format_metric(0, "%"), "0%")

    def test_read_errors(self):
        self.assertIsNone(desktop.safe_read(Mock(side_effect=OSError)))

    def test_host_sampling_without_hardware(self):
        cpu = Mock(temp_path="/unused")
        cpu.load.return_value = 18
        cpu.freq_mhz.return_value = 4200
        with patch.object(desktop.sensors, "CpuSensors", return_value=cpu), patch.object(
                desktop, "read_temperature", return_value=42), patch.object(
                desktop.telemetry, "snapshot", return_value={"memory_load": 46}):
            self.assertEqual(desktop.HostSampler().sample(), {
                "memory_load": 46, "cpu_temp": 42, "cpu_load": 18, "cpu_clock_mhz": 4200})

    def test_missing_cpu(self):
        with patch.object(desktop.sensors, "CpuSensors", side_effect=OSError), patch.object(
                desktop.telemetry, "snapshot", return_value={"memory_load": 46}):
            self.assertEqual(desktop.HostSampler().sample(), {"memory_load": 46})
