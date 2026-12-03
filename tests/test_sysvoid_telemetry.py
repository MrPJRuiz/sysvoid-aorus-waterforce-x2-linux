# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from waterforce_linux import monitor, presets, telemetry


class ExtendedTelemetryTests(unittest.TestCase):
    def test_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "meminfo"
            p.write_text("MemTotal: 1000 kB\nMemAvailable: 650 kB\n")
            self.assertEqual(telemetry.memory_percent(p), 35)
            p.write_text("MemTotal: 0 kB\n")
            self.assertIsNone(telemetry.memory_percent(p))

    def test_nvidia_parse(self):
        with patch.object(telemetry.shutil, "which", return_value="/usr/bin/nvidia-smi"), patch.object(
                telemetry.subprocess, "run", return_value=Mock(stdout="52, 1800, 40, 120.3, 4096, 8192\n")):
            self.assertEqual(telemetry.nvidia_metrics(), {
                "gpu_temp": 52, "gpu_clock_mhz": 1800, "gpu_load": 40,
                "gpu_power": 120, "gpu_vram": 50})

    def test_nvidia_unavailable(self):
        with patch.object(telemetry.shutil, "which", return_value=None):
            self.assertEqual(telemetry.nvidia_metrics(), {})

    def test_packet(self):
        packet = b"\x99" + monitor.f2_sensor_payload(42, 18, 4200, extra={
            "memory_load": 46, "gpu_temp": 38, "gpu_clock_mhz": 1800,
            "gpu_load": 20, "gpu_power": 300, "gpu_vram": 50})
        self.assertEqual(len(packet), 24)
        self.assertEqual(packet[4], 42)
        self.assertEqual(packet[11], 18)
        self.assertEqual(packet[14:22], bytes([46, 38, 1, 8, 20, 1, 44, 50]))

    def test_missing_and_out_of_range(self):
        packet = b"\x99" + monitor.f2_sensor_payload(42, 18, 4200, extra={
            "memory_load": None, "gpu_temp": 999, "gpu_load": -1})
        self.assertEqual(packet[14:], bytes(10))
        self.assertEqual(packet, b"\x99" + monitor.f2_sensor_payload(42, 18, 4200))

    def test_jarvis_label_and_color(self):
        self.assertEqual(presets.live_label({"preset": "jarvis"}), "JARVIS ONLINE")
        self.assertEqual(presets.PRESETS["jarvis"]["mode"], 2)
        self.assertEqual(len(presets.PRESETS["jarvis"]["colors"]), 12)
