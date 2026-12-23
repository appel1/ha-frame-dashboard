"""Tests for standalone dashboard rendering."""

import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

package = types.ModuleType("frame_dashboard")
package.__path__ = [
    str(ROOT / "custom_components" / "frame_dashboard")
]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.config import parse_component
from frame_dashboard.layout import TextRow, measure
from frame_dashboard.models import Metric, Notice, Row, Section, Text


class LayoutTests(unittest.TestCase):

    def test_metric(self):
        layout = measure(
            (Metric("3°", "Mulet", "cloud"),),
            1200,
        )
        self.assertGreater(layout.height, 0)

    def test_weighted_row(self):
        row = Row(
            items=(Text("Datum"), Text("Väder")),
            weights=(65, 35),
        )

        layout = measure((row,), 1200)

        texts = [
            element
            for element in layout.elements
            if isinstance(element, TextRow)
        ]

        self.assertEqual(len(texts), 2)
        self.assertEqual(texts[0].y, texts[1].y)
        self.assertGreater(texts[1].x, 600)

    def test_narrow_row_stacks(self):
        row = Row(items=(Text("A"), Text("B")))

        layout = measure((row,), 500)

        first, second = layout.elements

        self.assertEqual(first.x, second.x)
        self.assertGreater(second.y, first.y)

    def test_empty_section(self):
        section = Section(
            "Empty",
            (Notice(""), Metric("")),
        )

        layout = measure((section,), 1200)

        self.assertEqual(layout.height, 0)
        self.assertFalse(layout.elements)

    def test_empty_row_column(self):
        row = Row(
            items=(Metric(""), Text("Visible")),
            weights=(1, 2),
        )

        layout = measure((row,), 1200)

        self.assertEqual(len(layout.elements), 1)
        self.assertEqual(layout.elements[0].x, 0)

    def test_invalid_weights(self):
        with self.assertRaises(ValueError):
            parse_component({
                "type": "row",
                "weights": [1, 2],
                "items": [
                    {"type": "text", "text": "A"},
                ],
            })

    def test_negative_weights(self):
        with self.assertRaises(ValueError):
            parse_component({
                "type": "row",
                "weights": [-1],
                "items": [
                    {"type": "text", "text": "A"},
                ],
            })

    def test_legacy_components(self):
        for data in (
            {"type": "heading", "text": "Datum"},
            {"type": "text", "text": "Text"},
            {"type": "icon_text", "icon": "sun", "text": "Sol"},
            {"type": "divider"},
            {"type": "spacer"},
            {"type": "section", "title": "Test"},
        ):
            with self.subTest(data=data):
                parse_component(data)


if __name__ == "__main__":
    unittest.main()
