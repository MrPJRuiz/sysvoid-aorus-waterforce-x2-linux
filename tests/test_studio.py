# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from waterforce_linux.media import prepare
from waterforce_linux.studio import export_clip


class StudioTests(unittest.TestCase):
    def test_export_copies_bytes_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "prepared.mkv"
            target = Path(directory) / "export.mkv"
            source.write_bytes(b"prepared video")
            export_clip(source, target)
            self.assertEqual(target.read_bytes(), b"prepared video")

            source.write_bytes(b"another video")
            with self.assertRaises(FileExistsError):
                export_clip(source, target)
            self.assertEqual(target.read_bytes(), b"prepared video")
            self.assertEqual(set(Path(directory).iterdir()), {source, target})

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "FFmpeg and ffprobe are optional")
    def test_full_range_jpeg_prepares_in_both_fit_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "photo.jpg"
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi",
                "-i", "testsrc2=s=96x64", "-frames:v", "1", "-threads", "1", str(source),
            ], check=True, timeout=15)
            for fit in ("contain", "crop"):
                with self.subTest(fit=fit):
                    output = Path(directory) / f"{fit}.mkv"
                    prepare(source, output, duration=1, fit=fit)
                    self.assertGreater(output.stat().st_size, 0)
