"""Regression tests for the shipped dashboard examples."""

import asyncio
import sys
import types
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import yaml
from homeassistant.core import HomeAssistant
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

package = types.ModuleType("frame_dashboard")
package.__path__ = [
    str(ROOT / "custom_components" / "frame_dashboard")
]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.agenda import async_resolve_agendas
from frame_dashboard.config import parse_dashboard
from frame_dashboard.layout import TextRow, measure
from frame_dashboard.renderer import render
from frame_dashboard.templates import async_render_dashboard

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 6, 15, 17, 0, tzinfo=TZ)


def load_example(filename):
    with (ROOT / "examples" / filename).open(
        encoding="utf-8"
    ) as file:
        return yaml.safe_load(file)


def visible_text(dashboard):
    return " ".join(
        element.text
        for element in measure(dashboard.items, 1200).elements
        if isinstance(element, TextRow)
    )


class StaticExampleTests(unittest.TestCase):
    def test_static_example_renders(self):
        dashboard = parse_dashboard(
            load_example("dashboard.yaml")
        )

        with TemporaryDirectory() as directory:
            for size in ((3840, 2160), (1200, 1600)):
                with self.subTest(size=size):
                    source = Path(directory) / "background.jpg"
                    Image.new("RGB", size, "#506070").save(source)

                    image = render(source, dashboard)

                    self.assertEqual(image.size, (3840, 2160))
                    self.assertEqual(image.mode, "RGB")

        self.assertIn("Family dinner", visible_text(dashboard))


class HomeAssistantExampleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.hass = HomeAssistant(self.directory.name)

        self.enterContext(
            patch(
                "homeassistant.util.dt.now",
                return_value=NOW,
            )
        )
        self.enterContext(
            patch(
                "homeassistant.util.dt.DEFAULT_TIME_ZONE",
                TZ,
            )
        )

        self.calendar_call = self.enterContext(
            patch.object(
                type(self.hass.services),
                "async_call",
                new_callable=AsyncMock,
            )
        )

    async def resolve_example(self):
        config = load_example("dashboard-ha.yaml")
        resolved = async_render_dashboard(self.hass, config)
        resolved = await async_resolve_agendas(
            self.hass, resolved
        )
        return parse_dashboard(resolved)

    async def test_missing_entities(self):
        dashboard = await self.resolve_example()
        text = visible_text(dashboard)

        self.assertIn("WEEK", text)
        self.assertNotIn("Reminders", text)
        self.assertNotIn("Waste collection", text)
        self.assertNotIn("unknown", text)
        self.assertNotIn("unavailable", text)
        self.calendar_call.assert_not_awaited()

    async def test_available_entities(self):
        self.hass.states.async_set(
            "weather.home",
            "cloudy",
            {"temperature": 18},
        )
        self.hass.states.async_set(
            "sensor.living_room_temperature", "21.5"
        )
        self.hass.states.async_set(
            "sensor.dishwasher_status", "finished"
        )
        self.hass.states.async_set(
            "sensor.washing_machine_status", "running"
        )
        self.hass.states.async_set("calendar.family", "off")
        self.hass.states.async_set(
            "calendar.waste_collection", "off"
        )

        self.calendar_call.return_value = {
            "calendar.family": {
                "events": [
                    {
                        "summary": "Family dinner",
                        "start": "2026-06-15T18:00:00+02:00",
                        "end": "2026-06-15T19:00:00+02:00",
                    },
                    {
                        "summary": "Appointment",
                        "start": "2026-06-16T10:00:00+02:00",
                        "end": "2026-06-16T11:00:00+02:00",
                    },
                ],
            },
            "calendar.waste_collection": {
                "events": [
                    {
                        "summary": "Bin collection",
                        "start": "2026-06-16",
                        "end": "2026-06-17",
                    },
                ],
            },
        }

        dashboard = await self.resolve_example()
        text = visible_text(dashboard)

        self.assertIn("18°", text)
        self.assertIn("21.5°", text)
        self.assertIn("Family dinner", text)
        self.assertIn("Appointment", text)
        self.assertIn("Dishwasher is finished", text)
        self.assertIn("Put the bin out tonight", text)
        self.assertNotIn("Laundry is finished", text)

        source = Path(self.directory.name) / "background.jpg"
        def render_example():
            Image.new("RGB", (3840, 2160), "#506070").save(source)
            return render(source, dashboard)

        image = await asyncio.to_thread(render_example)
        self.assertEqual(image.size, (3840, 2160))
        self.assertEqual(image.mode, "RGB")
