"""Tests for dashboard rendering and overflow handling."""

import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

package = types.ModuleType("frame_dashboard")
package.__path__ = [
    str(ROOT / "custom_components" / "frame_dashboard")
]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.config import parse_dashboard
from frame_dashboard.layout import measure
from frame_dashboard.renderer import render


class RendererTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.landscape = Path(directory.name) / "landscape.jpg"
        self.portrait = Path(directory.name) / "portrait.jpg"

        Image.new("RGB", (1920, 1080), "#506070").save(
            self.landscape
        )
        Image.new("RGB", (1080, 1440), "#506070").save(
            self.portrait
        )

    def dashboard(self, count):
        return parse_dashboard({
            "background": {
                "fit": "adaptive",
                "max_upscale": 2.0,
                "max_crop": 0.1,
            },
            "overlay": {
                "font_scale": 1.0,
            },
            "items": [
                {"type": "text", "text": f"Item {i + 1}"}
                for i in range(count)
            ],
        })

    def test_content_fits_without_scaling(self):
        for source in (self.landscape, self.portrait):
            with self.subTest(source=source.name):
                dashboard = self.dashboard(5)

                with patch(
                    "frame_dashboard.renderer.measure",
                    wraps=measure,
                ) as measured:
                    image = render(source, dashboard)

                measured.assert_called_once()
                self.assertEqual(measured.call_args.args[2], 1.0)
                self.assertEqual(image.size, (3840, 2160))
                self.assertEqual(image.mode, "RGB")

    def test_content_fits_after_scaling(self):
        for source, width, max_height in (
            (self.landscape, 1200, 1880),
            (self.portrait, 1500, 2000),
        ):
            with self.subTest(source=source.name):
                count = 1

                while True:
                    dashboard = self.dashboard(count)

                    if measure(
                        dashboard.items, width, 1.0
                    ).height > max_height:
                        break

                    count += 1
                    self.assertLess(count, 100)

                self.assertLessEqual(
                    measure(
                        dashboard.items, width, 0.65
                    ).height,
                    max_height,
                )

                with patch(
                    "frame_dashboard.renderer.measure",
                    wraps=measure,
                ) as measured:
                    image = render(source, dashboard)

                self.assertGreater(measured.call_count, 1)

                scales = [
                    call.args[2]
                    for call in measured.call_args_list
                ]

                self.assertEqual(scales[0], 1.0)
                self.assertLess(scales[-1], 1.0)
                self.assertGreaterEqual(scales[-1], 0.65)

                layout = measure(
                    dashboard.items, width, scales[-1]
                )

                self.assertLessEqual(layout.height, max_height)
                self.assertEqual(len(layout.elements), count)
                self.assertEqual(image.size, (3840, 2160))

    def test_content_exceeds_available_space(self):
        for source in (self.landscape, self.portrait):
            with self.subTest(source=source.name):
                dashboard = self.dashboard(100)

                with (
                    patch(
                        "frame_dashboard.renderer.measure",
                        wraps=measure,
                    ) as measured,
                    self.assertRaisesRegex(
                        ValueError,
                        "Dashboard content does not fit "
                        "the available space",
                    ),
                ):
                    render(source, dashboard)

                self.assertEqual(
                    measured.call_args.args[2], 0.65
                )


if __name__ == "__main__":
    unittest.main()
