# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only desktop telemetry and LCD mockup; never opens the cooler."""
from importlib.resources import files
from concurrent.futures import ThreadPoolExecutor
import argparse
import signal
import time

from . import sensors, telemetry
from .monitor import read_temperature
from .studio import LcdStudio


APP_NAME = "sysVoid - AORUS WaterForce II"

def safe_read(reader):
    try:
        return reader()
    except (OSError, ValueError, IndexError):
        return None


def format_metric(value, suffix=""):
    return "Unavailable" if value is None else f"{value}{suffix}"


class HostSampler:
    def __init__(self, gpu_index=0):
        self.gpu_index = gpu_index
        self.cpu = safe_read(sensors.CpuSensors)

    def sample(self):
        if self.cpu is None:
            self.cpu = safe_read(sensors.CpuSensors)
        result = telemetry.snapshot(self.gpu_index)
        if self.cpu is not None:
            temp = safe_read(lambda: read_temperature(self.cpu.temp_path))
            if temp is None:
                self.cpu.temp_path = safe_read(sensors._find_cpu_temp_input)
            result.update(cpu_temp=temp,
                          cpu_load=safe_read(self.cpu.load),
                          cpu_clock_mhz=safe_read(self.cpu.freq_mhz) or None)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu-index", type=int, default=0)
    args = parser.parse_args(argv)
    if args.gpu_index < 0:
        parser.error("--gpu-index must be nonnegative")
    try:
        import tkinter as tk
    except ImportError:
        parser.exit(1, "Tkinter unavailable. On Ubuntu: sudo apt install python3-tk\n")

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        parser.exit(1, f"Desktop display unavailable: {exc}\n")
    root.title(APP_NAME)
    icon_path = files("waterforce_linux").joinpath("assets", "sysvoid-waterforce.png")
    icon = tk.PhotoImage(data=icon_path.read_bytes())
    root.iconphoto(True, icon)
    root.geometry("720x480")
    root.minsize(650, 480)
    root.configure(bg="#0a1420")
    bg, cyan, muted = "#0a1420", "#67e8f9", "#93a9bc"

    def label(parent, text, size=12, color="#e0faff"):
        return tk.Label(parent, text=text, bg=bg, fg=color,
                        font=("DejaVu Sans", size), anchor="w")

    label(root, APP_NAME, 18, cyan).pack(anchor="w", padx=22, pady=(18, 4))
    label(root, "READ-ONLY HOST MONITOR  •  LCD DESIGN PREVIEW", 10, muted).pack(anchor="w", padx=22)
    panel = tk.Frame(root, bg=bg)
    panel.pack(fill="both", expand=True, padx=20, pady=12)
    canvas = tk.Canvas(panel, width=320, height=320, bg=bg, highlightthickness=0)
    canvas.pack(side="left", padx=(0, 16))
    canvas.create_oval(8, 8, 312, 312, fill="#030a12", outline="#395b70", width=3)
    canvas.create_oval(25, 25, 295, 295, outline="#164e63", width=2)
    for angle in range(0, 360, 30):
        canvas.create_arc(35, 35, 285, 285, start=angle, extent=23,
                          style=tk.ARC, outline=cyan, width=5)
    canvas.create_oval(54, 54, 266, 266, outline="#164e63", width=2)
    canvas.create_text(160, 99, text="JARVIS", fill=cyan, font=("DejaVu Sans", 23, "bold"))
    temp_id = canvas.create_text(160, 151, text="--", fill="#e0faff",
                                 font=("DejaVu Sans", 48, "bold"))
    canvas.create_text(160, 202, text="CPU TEMPERATURE", fill=cyan, font=("DejaVu Sans", 10))
    status_id = canvas.create_text(160, 226, text="SAMPLING", fill=muted, font=("DejaVu Sans", 9))
    details = tk.Frame(panel, bg=bg)
    details.pack(side="left", fill="both", expand=True)
    metrics = (("cpu_load", "CPU utilization", "%"),
               ("cpu_clock_mhz", "CPU clock", " MHz"),
               ("memory_load", "System memory", "%"),
               ("gpu_temp", "GPU temperature", " °C"),
               ("gpu_load", "GPU utilization", "%"),
               ("gpu_vram", "GPU memory", "%"),
               ("gpu_power", "GPU power", " W"))
    values = {}
    for key, title, suffix in metrics:
        row = tk.Frame(details, bg=bg)
        row.pack(fill="x", pady=3)
        label(row, title, 10, muted).pack(side="left")
        value = label(row, "—", 12, cyan)
        value.pack(side="right")
        values[key] = (value, suffix)
    studio = None

    def open_studio():
        nonlocal studio
        if studio is None or not studio.window.winfo_exists():
            studio = LcdStudio(root, tk)
        studio.window.lift()

    tk.Button(root, text="LCD Studio…", command=open_studio).pack(anchor="w", padx=22)
    footer = label(root, "No device access. Preview is not sent to the physical LCD.", 10, muted)
    footer.pack(anchor="w", padx=22, pady=(0, 12))

    pool = ThreadPoolExecutor(max_workers=1)
    sampler = HostSampler(args.gpu_index)
    future = None
    next_sample = 0.0
    interrupted = False

    def poll():
        nonlocal future, next_sample
        if interrupted:
            root.quit()
            return
        if future is not None and future.done():
            try:
                data = future.result()
            except Exception:
                data = {}
            future = None
            next_sample = time.monotonic() + 1.5
            temp = data.get("cpu_temp")
            canvas.itemconfigure(temp_id, text="--" if temp is None else f"{temp}°")
            canvas.itemconfigure(status_id, text="SENSOR UNAVAILABLE" if temp is None else "HOST TELEMETRY")
            for key, (widget, suffix) in values.items():
                widget.configure(text=format_metric(data.get(key), suffix))
        if future is None and time.monotonic() >= next_sample:
            future = pool.submit(sampler.sample)
        root.after(100, poll)

    def interrupt(signum, frame):
        nonlocal interrupted
        interrupted = True

    # Tk periodically returns to Python via poll(), even with no window input.
    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        root.protocol("WM_DELETE_WINDOW", root.quit)
        root.after(0, poll)
        root.mainloop()
    finally:
        try:
            if studio is not None and studio.window.winfo_exists():
                studio.close()
        finally:
            pool.shutdown(cancel_futures=True)
            root.destroy()
            signal.signal(signal.SIGINT, previous)
    return 130 if interrupted else 0


if __name__ == "__main__":
    raise SystemExit(main())
