# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline LCD media preparation, playback preview, and local export."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile


def export_clip(source, destination):
    """Publish a complete copy without replacing an existing file."""
    destination = Path(destination)
    if destination.suffix.lower() != ".mkv":
        raise ValueError("Choose a destination ending in .mkv.")
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".lcd-studio-") as staged:
        with Path(source).open("rb") as clip:
            shutil.copyfileobj(clip, staged)
        staged.flush()
        os.link(staged.name, destination)


def prepare_jarvis(output):
    """Generate a four-second cyan dial loop with no telemetry."""
    from .media import prepare, run_media_tool

    radius = "hypot(X-159.5,Y-159.5)"
    angle = "atan2(Y-159.5,X-159.5)"
    sweep = f"gt(cos({angle}-2*PI*N/100),0.7)"
    ticks = f"gt(cos(12*{angle}),-0.5)*between({radius},121,128)"
    rings = f"between({radius},106,108)+between({radius},139,141)"
    glow = f"({ticks})*(0.32+0.68*{sweep})+0.24*({rings})"
    effect = ":".join(
        f"{channel}='{base}+{intensity}*({glow})'"
        for channel, base, intensity in (("r", 3, 100), ("g", 10, 220), ("b", 18, 231))
    )
    with tempfile.TemporaryDirectory(prefix="jarvis-", dir=Path(output).parent) as directory:
        source = Path(directory) / "jarvis.mkv"
        run_media_tool([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi",
            "-i", "color=s=320x320:r=25:d=4", "-filter_threads", "2",
            "-vf", f"format=gbrp,geq={effect},format=yuv420p",
            "-c:v", "libx264", "-threads", "2", str(source),
        ])
        prepare(source, output, duration=4)


class LcdStudio:
    def __init__(self, parent, tk):
        from tkinter import filedialog, ttk

        self.dialog = filedialog
        self.window = tk.Toplevel(parent)
        self.window.title("LCD Studio")
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.workspace = tempfile.TemporaryDirectory(prefix="sysvoid-lcd-studio-")
        self.output = Path(self.workspace.name) / "prepared.mkv"
        self.log_path = Path(self.workspace.name) / "ffmpeg.log"
        self.process = None
        self.poll_id = None
        self.prepared = False
        self.source = None
        self.source_label = tk.StringVar(self.window, "Choose a local image, GIF, or video.")
        self.status = tk.StringVar(self.window, "Offline · 320 × 320 MKV")
        self.fit = tk.StringVar(self.window, "contain")
        self.duration = tk.StringVar(self.window, "10")

        panel = ttk.Frame(self.window, padding=18)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, textvariable=self.source_label, wraplength=400).grid(
            row=0, columnspan=3, sticky="w")
        self.open_button = ttk.Button(panel, text="Open media…", command=self.open_media)
        self.open_button.grid(row=1, column=0, sticky="w", pady=8)
        self.jarvis_button = ttk.Button(panel, text="Prepare JARVIS loop", command=self.jarvis)
        self.jarvis_button.grid(row=1, column=1, columnspan=2, sticky="w", padx=8)
        ttk.Label(panel, text="Fit").grid(row=2, column=0, sticky="w")
        ttk.Combobox(panel, textvariable=self.fit, values=("contain", "crop"),
                     state="readonly", width=10).grid(row=2, column=1, sticky="w", padx=8)
        ttk.Label(panel, text="Maximum seconds (1–60)").grid(row=3, column=0, sticky="w")
        ttk.Entry(panel, textvariable=self.duration, width=10).grid(
            row=3, column=1, sticky="w", padx=8)
        self.prepare_button = ttk.Button(panel, text="Prepare media", command=self.prepare)
        self.prepare_button.grid(row=4, column=0, pady=12, sticky="w")
        self.preview_button = ttk.Button(panel, text="Play preview", command=self.preview)
        self.preview_button.grid(row=4, column=1, padx=8, sticky="w")
        self.export_button = ttk.Button(panel, text="Export MKV…", command=self.export)
        self.export_button.grid(row=4, column=2, sticky="w")
        ttk.Label(panel, textvariable=self.status, wraplength=400).grid(
            row=5, columnspan=3, sticky="w")
        self.update_buttons()

    def update_buttons(self):
        idle = self.process is None
        for button, enabled in (
            (self.open_button, idle), (self.jarvis_button, idle),
            (self.prepare_button, idle and self.source is not None),
            (self.preview_button, idle and self.prepared),
            (self.export_button, idle and self.prepared),
        ):
            button.configure(state="normal" if enabled else "disabled")

    def open_media(self):
        source = self.dialog.askopenfilename(parent=self.window, filetypes=[
            ("LCD media", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.mkv *.mov *.webm"),
            ("All files", "*"),
        ])
        if source:
            self.source = Path(source).resolve()
            self.source_label.set(self.source.name)
            self.prepared = False
            self.status.set("Choose fit and duration, then prepare media.")
            self.update_buttons()

    def prepare(self):
        try:
            duration = float(self.duration.get())
            if not 1 <= duration <= 60:
                raise ValueError
        except ValueError:
            self.status.set("Enter a duration from 1 to 60 seconds.")
            return
        self.start_prepare([
            sys.executable, "-m", "waterforce_linux", "media", "prepare",
            str(self.source), str(self.output), "--fit", self.fit.get(),
            "--duration", str(duration),
        ])

    def jarvis(self):
        self.source = None
        self.source_label.set("JARVIS · four-second animation")
        self.start_prepare([sys.executable, "-m", __name__, str(self.output)])

    def start_prepare(self, command):
        self.prepared = False
        self.output.unlink(missing_ok=True)
        self.launch(command, preparing=True)

    def preview(self):
        self.launch([
            "ffplay", "-loglevel", "error", "-protocol_whitelist", "file,pipe",
            "-window_title", "LCD Studio preview · 320 × 320", "-x", "320", "-y", "320",
            "-loop", "0", "-an", str(self.output),
        ], preparing=False)

    def launch(self, command, preparing):
        try:
            with self.log_path.open("wb") as log:
                self.process = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=log, start_new_session=True,
                )
        except OSError as exc:
            self.status.set(str(exc))
            self.update_buttons()
            return
        self.status.set("Preparing media…" if preparing else "Close the player or press Q to return.")
        self.update_buttons()
        self.poll_id = self.window.after(100, self.poll, preparing)

    def poll(self, preparing):
        result = self.process.poll()
        if result is None:
            self.poll_id = self.window.after(100, self.poll, preparing)
            return
        self.poll_id = None
        self.process = None
        if result != 0:
            with self.log_path.open("rb") as log:
                log.seek(max(0, self.log_path.stat().st_size - 2000))
                error = log.read().decode(errors="replace").strip()
            self.status.set(error or "The media tool could not complete the operation.")
        else:
            if preparing:
                self.prepared = True
            self.status.set("Prepared. Play the preview or export the MKV.")
        self.update_buttons()

    def export(self):
        destination = self.dialog.asksaveasfilename(
            parent=self.window, defaultextension=".mkv",
            filetypes=[("Matroska video", "*.mkv")], confirmoverwrite=False,
        )
        if not destination:
            return
        try:
            export_clip(self.output, destination)
        except FileExistsError:
            self.status.set("That file already exists. Choose a new filename.")
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))
        else:
            self.status.set(f"Exported {Path(destination).name}.")

    def close(self):
        if self.poll_id is not None:
            self.window.after_cancel(self.poll_id)
        if self.process is not None:
            # Terminate the worker and any FFmpeg child in its isolated group.
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.process.wait()
        self.workspace.cleanup()
        self.window.destroy()


if __name__ == "__main__":
    try:
        prepare_jarvis(sys.argv[1])
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc))
