# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional host telemetry; no USB access and no third-party Python dependencies."""
from pathlib import Path
import shutil
import subprocess


def memory_percent(path="/proc/meminfo"):
    """Used RAM from MemAvailable; None means unavailable."""
    try:
        fields = {}
        for line in Path(path).read_text().splitlines():
            key, _, value = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                fields[key] = int(value.split()[0])
        total, available = fields["MemTotal"], fields["MemAvailable"]
        if total <= 0 or not 0 <= available <= total:
            return None
        return round(100 * (total - available) / total)
    except (OSError, ValueError, KeyError, IndexError):
        return None


def _number(value, maximum):
    try:
        result = round(float(value.strip()))
        return result if 0 <= result <= maximum else None
    except (ValueError, OverflowError):
        return None


def nvidia_metrics(index=0):
    """Read a single NVIDIA device, returning None for unsupported fields."""
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return {}
    try:
        result = subprocess.run([
            executable, "-i", str(index),
            "--query-gpu=temperature.gpu,clocks.gr,utilization.gpu,power.draw,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ], capture_output=True, text=True, timeout=1, check=True)
        rows = result.stdout.strip().splitlines()
        if len(rows) != 1:
            return {}
        temp, clock, load, power, used, total = rows[0].split(",")
        used, total = _number(used, 2**32), _number(total, 2**32)
        vram = round(100 * used / total) if total and used is not None and used <= total else None
        return {
            "gpu_temp": _number(temp, 125),
            "gpu_clock_mhz": _number(clock, 255999),
            "gpu_load": _number(load, 100),
            "gpu_power": _number(power, 65535),
            "gpu_vram": vram,
        }
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def snapshot(index=0):
    return {"memory_load": memory_percent(), **nvidia_metrics(index)}
