"""Tests for safe preview file handling."""

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.preview import save_preview


class PreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)
        self.media = self.root / "media"
        self.media.mkdir()

        self.preview = self.media / "previews"

        for target, value in (
            ("frame_dashboard.backgrounds.MEDIA_ROOT", self.media),
            ("frame_dashboard.preview.MEDIA_ROOT", self.media),
            ("frame_dashboard.preview.PREVIEW_DIR", self.preview),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_save_preview(self):
        output = save_preview(b"preview")

        self.assertEqual(output, self.preview / "preview.jpg")
        self.assertEqual(output.read_bytes(), b"preview")

    def test_replace_existing_preview(self):
        output = save_preview(b"first")
        save_preview(b"second")

        self.assertEqual(output.read_bytes(), b"second")
        self.assertEqual(list(self.preview.iterdir()), [output])

    def test_directory_symlink_outside_media_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()

        self.preview.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(ValueError):
            save_preview(b"preview")

        self.assertEqual(list(outside.iterdir()), [])

    def test_directory_symlink_inside_media_is_rejected(self):
        other = self.media / "other"
        other.mkdir()

        protected = other / "preview.jpg"
        protected.write_bytes(b"protected")

        self.preview.symlink_to(other, target_is_directory=True)

        with self.assertRaises(ValueError):
            save_preview(b"preview")

        self.assertEqual(protected.read_bytes(), b"protected")

    def test_output_symlink_does_not_overwrite_target(self):
        outside = self.root / "protected.jpg"
        outside.write_bytes(b"protected")

        self.preview.mkdir()
        output = self.preview / "preview.jpg"
        output.symlink_to(outside)

        save_preview(b"preview")

        self.assertEqual(outside.read_bytes(), b"protected")
        self.assertFalse(output.is_symlink())
        self.assertEqual(output.read_bytes(), b"preview")


if __name__ == "__main__":
    unittest.main()
