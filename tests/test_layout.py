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

from frame_dashboard.config import parse_component, parse_dashboard
from frame_dashboard.layout import (
    Icon,
    Separator,
    TextRow,
    element_width,
    measure,
)
from frame_dashboard.models import (
    Divider,
    Heading,
    IconOnly,
    IconText,
    Metric,
    Notice,
    Row,
    Section,
    Text,
)


class LayoutTests(unittest.TestCase):

    def test_invalid_numeric_options(self):
        for section, field in (
            ("background", "max_upscale"),
            ("overlay", "font_scale"),
        ):
            for value in (
                float("nan"),
                float("inf"),
                float("-inf"),
                0,
                -1,
            ):
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaisesRegex(ValueError, field),
                ):
                    parse_dashboard({
                        section: {field: value},
                    })

    def test_valid_numeric_options(self):
        dashboard = parse_dashboard({
            "background": {"max_upscale": 2.0},
            "overlay": {"font_scale": 0.8},
        })

        self.assertEqual(dashboard.background.max_upscale, 2.0)
        self.assertEqual(dashboard.overlay.font_scale, 0.8)

    def test_metric(self):
        layout = measure(
            (Metric("3°", "Mulet", "cloud"),),
            1200,
        )
        self.assertGreater(layout.height, 0)

    def test_metric_label_icon(self):
        layout = measure(
            (
                Metric(
                    "4°",
                    "24,0°",
                    "cloud",
                    label_icon="home",
                ),
            ),
            500,
        )

        main_icon, value, label_icon, label = layout.elements

        self.assertIsInstance(label_icon, Icon)
        self.assertEqual(label_icon.name, "home")
        self.assertLess(label_icon.size, main_icon.size)
        self.assertGreater(label_icon.y, main_icon.y)
        self.assertLessEqual(
            label_icon.x + label_icon.size,
            label.x,
        )
        self.assertEqual(label.x, value.x)
        self.assertEqual(label.role, "secondary")

    def test_metric_label_icon_without_main_icon(self):
        layout = measure(
            (Metric("4°", "24,0°", label_icon="home"),),
            500,
        )

        _, icon, label = layout.elements

        self.assertEqual(icon.name, "home")
        self.assertLessEqual(icon.x + icon.size, label.x)

    def test_metric_empty_label_hides_label_icon(self):
        layout = measure(
            (Metric("4°", label_icon="home"),),
            500,
        )

        self.assertEqual(len(layout.elements), 1)
        self.assertIsInstance(layout.elements[0], TextRow)

    def test_metric_label_icon_configuration(self):
        item = parse_component({
            "type": "metric",
            "value": "4°",
            "label": "24,0°",
            "label_icon": "home",
        })

        self.assertEqual(item.label_icon, "home")

    def test_icon_configuration(self):
        item = parse_component({
            "type": "icon",
            "icon": "calendar_today",
        })

        self.assertEqual(item, IconOnly("calendar_today"))

    def test_all_day_calendar_alignment(self):
        for width in (800, 1200, 1500):
            with self.subTest(width=width):
                layout = measure((
                    Row(
                        items=(IconOnly("calendar_today"), Text("Christmas")),
                        weights=(25, 75),
                    ),
                    Row(
                        items=(Text("09:30"), Text("Family lunch")),
                        weights=(25, 75),
                    ),
                ), width)

                icon, all_day, time, event = layout.elements

                self.assertIsInstance(icon, Icon)
                self.assertEqual(all_day.x, event.x)
                self.assertEqual(time.y, event.y)
                self.assertLess(icon.x, all_day.x)
                self.assertLess(all_day.y, event.y)

    def test_icons_are_vertically_centered(self):
        components = (
            IconText("calendar_today", "Calendar"),
            Metric("4°", "23,4°", "cloud", label_icon="home"),
            Notice("Rain expected", "Tomorrow", "rainy"),
            Notice("", "Tomorrow", "rainy"),
        )

        for scale in (0.65, 1.0, 1.5):
            for component in components:
                with self.subTest(scale=scale, component=component):
                    layout = measure((component,), 1200, scale)

                    for index, icon in enumerate(layout.elements):
                        if not isinstance(icon, Icon):
                            continue

                        text = layout.elements[index + 1]
                        self.assertIsInstance(text, TextRow)

                        _, top, _, bottom = text.font.getbbox(
                            text.text, anchor="lt"
                        )

                        icon_center = icon.y + icon.size / 2
                        text_center = text.y + (top + bottom) / 2

                        self.assertAlmostEqual(
                            icon_center, text_center, delta=0.5
                        )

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

    def test_short_content_fits_narrow_row(self):
        row = Row(items=(Text("A"), Text("B")))

        layout = measure((row,), 500)

        first, second = layout.elements

        self.assertLess(first.x, second.x)
        self.assertEqual(first.y, second.y)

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
            {"type": "icon_text", "icon": "sunny", "text": "Sol"},
            {"type": "divider"},
            {"type": "spacer"},
            {"type": "section", "title": "Test"},
        ):
            with self.subTest(data=data):
                parse_component(data)


    def test_long_content_stacks(self):
        row = Row(items=(
            Text("A"),
            Text("Information"),
        ))

        layout = measure((row,), 500)

        texts = [
            element for element in layout.elements
            if isinstance(element, TextRow)
        ]

        self.assertEqual(texts[0].x, texts[1].x)
        self.assertGreater(texts[1].y, texts[0].y)

    def test_right_aligned_text(self):
        layout = measure(
            (Text("Test", align="right"),),
            800,
        )

        element = layout.elements[0]

        self.assertEqual(
            element.x + element_width(element, 800),
            800,
        )

    def test_center_aligned_text(self):
        layout = measure(
            (Text("Test", align="center"),),
            800,
        )

        element = layout.elements[0]

        self.assertEqual(
            element.x,
            (800 - element_width(element, 800)) // 2,
        )

    def test_metric_alignment_preserves_icon_position(self):
        left = measure(
            (Metric("4°", "Mulet", "cloud"),),
            500,
        )

        right = measure(
            (Metric("4°", "Mulet", "cloud", align="right"),),
            500,
        )

        offsets = {
            b.x - a.x
            for a, b in zip(
                left.elements,
                right.elements,
                strict=True,
            )
        }

        self.assertEqual(len(offsets), 1)
        self.assertGreater(offsets.pop(), 0)
        self.assertIsInstance(right.elements[0], Icon)

    def test_date_and_weather_fit_narrow_panel(self):
        row = Row(
            items=(
                Heading("23 december", "ONSDAG · VECKA 52"),
                Metric("4°", "Mulet", "cloud", align="right"),
            ),
            weights=(65, 35),
        )

        layout = measure((row,), 800)

        icon = next(
            element for element in layout.elements
            if isinstance(element, Icon)
        )

        self.assertGreater(icon.x, 500)
        self.assertLess(icon.y, 100)

    def test_trailing_divider_removed(self):
        layout = measure(
            (Text("Visible"), Divider(), Metric("")),
            1200,
        )

        self.assertFalse(any(
            isinstance(element, Separator)
            for element in layout.elements
        ))

    def test_redundant_dividers_removed(self):
        layout = measure(
            (
                Divider(),
                Text("First"),
                Divider(),
                Metric(""),
                Divider(),
                Text("Second"),
                Divider(),
            ),
            1200,
        )

        separators = [
            element for element in layout.elements
            if isinstance(element, Separator)
        ]

        self.assertEqual(len(separators), 1)

    def test_alignment_configuration(self):
        item = parse_component({
            "type": "metric",
            "value": "4°",
            "align": "right",
        })

        self.assertEqual(item.align, "right")

    def test_invalid_alignment(self):
        with self.assertRaises(ValueError):
            parse_component({
                "type": "text",
                "text": "Test",
                "align": "invalid",
            })


if __name__ == "__main__":
    unittest.main()
