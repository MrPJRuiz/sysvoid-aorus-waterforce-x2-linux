# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import tempfile
import unittest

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
