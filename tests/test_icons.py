"""Tests for Material Symbols icon rendering."""

import unittest

from frame_dashboard.icons import _codepoints, draw_icon
from PIL import Image, ImageDraw


class IconTests(unittest.TestCase):
    @staticmethod
    def render(name, size=48):
        image = Image.new("L", (size + 20, size + 20))
        draw_icon(
            ImageDraw.Draw(image),
            name,
            10,
            10,
            size,
            255,
        )
        return image

    def test_icon_library(self):
        self.assertGreaterEqual(len(_codepoints()), 4000)

    def test_known_icons(self):
        names = (
            "home",
            "calendar_today",
            "sunny",
            "rainy",
            "rainy_heavy",
            "rainy_snow",
            "snowing",
            "foggy",
            "music_note",
            "door_open",
            "check_circle",
            "local_laundry_service",
            "bolt",
        )

        fallback = self.render("help_outline").tobytes()

        for name in names:
            with self.subTest(name=name):
                self.assertIn(name, _codepoints())
                image = self.render(name)
                self.assertIsNotNone(image.getbbox())
                self.assertNotEqual(image.tobytes(), fallback)

    def test_distinct_icons(self):
        names = ("home", "sunny", "music_note", "calendar_today")
        images = {self.render(name).tobytes() for name in names}
        self.assertEqual(len(images), len(names))

    def test_unknown_icon_uses_fallback(self):
        self.assertEqual(
            self.render("nonexistent_icon").tobytes(),
            self.render("help_outline").tobytes(),
        )

    def test_icon_bounds(self):
        for size in (12, 16, 24, 32, 48, 96):
            for name in ("home", "sunny", "music_note", "rainy"):
                with self.subTest(size=size, name=name):
                    bounds = self.render(name, size).getbbox()
                    self.assertIsNotNone(bounds)
                    left, top, right, bottom = bounds
                    self.assertGreaterEqual(left, 10)
                    self.assertGreaterEqual(top, 10)
                    self.assertLessEqual(right, 10 + size)
                    self.assertLessEqual(bottom, 10 + size)

    def test_zero_size(self):
        self.assertIsNone(self.render("home", 0).getbbox())
