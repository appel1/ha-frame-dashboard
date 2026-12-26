"""Tests for calendar agenda resolution."""

import sys
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.agenda import (
    async_resolve_agenda,
    async_resolve_agendas,
    event_datetime,
)

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 6, 15, 12, 0, tzinfo=TZ)


def event(summary, start, end):
    return {
        "summary": summary,
        "start": start,
        "end": end,
    }


class AgendaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = Mock()
        self.hass.services.async_call = AsyncMock()

        self.item = {
            "type": "agenda",
            "title": "Today",
            "calendars": ["calendar.family"],
        }

        self.enterContext(
            patch("frame_dashboard.agenda.dt_util.now", return_value=NOW)
        )
        self.enterContext(
            patch("frame_dashboard.agenda.dt_util.DEFAULT_TIME_ZONE", TZ)
        )

    async def resolve(self, events, **options):
        self.hass.services.async_call.return_value = {
            "calendar.family": {"events": events},
        }

        return await async_resolve_agenda(
            self.hass,
            {**self.item, **options},
        )

    async def test_default_title(self):
        self.item.pop("title")

        result = await self.resolve([])

        self.assertEqual(result["title"], "Calendar")

    async def test_default_multi_day_label(self):
        result = await self.resolve(
            [event("Holiday", "2026-06-16", "2026-06-17")],
            days=2,
        )

        self.assertEqual(
            result["items"][0]["items"][0]["text"],
            "16/06 · All day",
        )

    async def test_default_more_label(self):
        result = await self.resolve(
            [
                event("A", "2026-06-15", "2026-06-16"),
                event("B", "2026-06-15", "2026-06-16"),
            ],
            max_items=1,
        )

        self.assertEqual(
            result["items"][-1],
            {"type": "text", "text": "+1 more events"},
        )

    async def test_empty_calendar(self):
        result = await self.resolve([])

        self.assertEqual(result, {
            "type": "section",
            "title": "Today",
            "items": [],
        })

    async def test_all_day_event_uses_icon(self):
        result = await self.resolve([
            event("Holiday", "2026-06-15", "2026-06-16"),
        ])

        self.assertEqual(result["items"], [{
            "type": "row",
            "weights": [25, 75],
            "items": [
                {"type": "icon", "icon": "calendar_today"},
                {"type": "text", "text": "Holiday"},
            ],
        }])

    async def test_explicit_all_day_label(self):
        result = await self.resolve(
            [event("Holiday", "2026-06-15", "2026-06-16")],
            all_day_label="All day",
        )

        self.assertEqual(
            result["items"][0]["items"][0],
            {"type": "text", "text": "All day"},
        )

    async def test_timed_event_uses_local_time(self):
        result = await self.resolve([
            event(
                "Appointment",
                "2026-06-15T12:30:00Z",
                "2026-06-15T13:30:00Z",
            ),
        ])

        self.assertEqual(
            result["items"][0]["items"][0],
            {"type": "text", "text": "14:30"},
        )

    async def test_completed_events_hidden(self):
        result = await self.resolve([
            event(
                "Completed",
                "2026-06-15T09:00:00+02:00",
                "2026-06-15T12:00:00+02:00",
            ),
        ])

        self.assertEqual(result["items"], [])

    async def test_completed_events_can_be_shown(self):
        result = await self.resolve(
            [
                event(
                    "Completed",
                    "2026-06-15T09:00:00+02:00",
                    "2026-06-15T10:00:00+02:00",
                ),
            ],
            hide_completed=False,
        )

        self.assertEqual(len(result["items"]), 1)

    async def test_ongoing_event_is_visible(self):
        result = await self.resolve([
            event(
                "Ongoing",
                "2026-06-15T11:00:00+02:00",
                "2026-06-15T13:00:00+02:00",
            ),
        ])

        self.assertEqual(len(result["items"]), 1)

    async def test_tomorrow(self):
        result = await self.resolve(
            [
                event("Today", "2026-06-15", "2026-06-16"),
                event("Tomorrow", "2026-06-16", "2026-06-17"),
                event("Later", "2026-06-17", "2026-06-18"),
            ],
            day_offset=1,
        )

        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(
            result["items"][0]["items"][1]["text"],
            "Tomorrow",
        )

        self.hass.services.async_call.assert_awaited_once_with(
            "calendar",
            "get_events",
            {
                "entity_id": ["calendar.family"],
                "start_date_time": "2026-06-16T00:00:00+02:00",
                "end_date_time": "2026-06-17T00:00:00+02:00",
            },
            blocking=True,
            return_response=True,
        )

    async def test_multi_day_event_overlaps_requested_day(self):
        result = await self.resolve([
            event("Vacation", "2026-06-14", "2026-06-18"),
        ])

        self.assertEqual(len(result["items"]), 1)

    async def test_multi_day_agenda_includes_date(self):
        result = await self.resolve(
            [event("Holiday", "2026-06-16", "2026-06-17")],
            days=2,
            all_day_label="All day",
        )

        self.assertEqual(
            result["items"][0]["items"][0]["text"],
            "16/06 · All day",
        )

    async def test_duplicate_events_removed(self):
        duplicate = event(
            "Holiday", "2026-06-15", "2026-06-16"
        )

        self.hass.services.async_call.return_value = {
            "calendar.family": {"events": [duplicate]},
            "calendar.other": {"events": [duplicate]},
        }

        result = await async_resolve_agenda(
            self.hass,
            {
                **self.item,
                "calendars": [
                    "calendar.family",
                    "calendar.other",
                ],
            },
        )

        self.assertEqual(len(result["items"]), 1)

    async def test_events_sorted(self):
        result = await self.resolve([
            event(
                "Evening",
                "2026-06-15T18:00:00+02:00",
                "2026-06-15T19:00:00+02:00",
            ),
            event(
                "Afternoon",
                "2026-06-15T14:00:00+02:00",
                "2026-06-15T15:00:00+02:00",
            ),
            event("Holiday", "2026-06-15", "2026-06-16"),
        ])

        self.assertEqual(
            [row["items"][1]["text"] for row in result["items"]],
            ["Holiday", "Afternoon", "Evening"],
        )

    async def test_item_limit_and_remaining_count(self):
        result = await self.resolve(
            [
                event("A", "2026-06-15", "2026-06-16"),
                event("B", "2026-06-15", "2026-06-16"),
                event("C", "2026-06-15", "2026-06-16"),
            ],
            max_items=1,
            more_label="+{count} more",
        )

        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(
            result["items"][-1],
            {"type": "text", "text": "+2 more"},
        )

    async def test_custom_message(self):
        result = await self.resolve(
            [event("Bin collection", "2026-06-15", "2026-06-16")],
            icon="delete",
            messages={"Bin collection": "Put the bin outside"},
        )

        self.assertEqual(result["items"], [{
            "type": "icon_text",
            "icon": "delete",
            "text": "Put the bin outside",
        }])

    async def test_empty_summary_ignored(self):
        result = await self.resolve([
            event("  ", "2026-06-15", "2026-06-16"),
        ])

        self.assertEqual(result["items"], [])

    async def test_invalid_configuration(self):
        for options in (
            {"calendars": []},
            {"calendars": "calendar.family"},
            {"days": 0},
            {"days": 8},
            {"day_offset": -1},
            {"day_offset": 8},
            {"max_items": 0},
            {"max_items": 31},
        ):
            with (
                self.subTest(options=options),
                self.assertRaises(ValueError),
            ):
                await self.resolve([], **options)

        self.hass.services.async_call.assert_not_awaited()

    async def test_nested_agenda_resolution(self):
        self.hass.services.async_call.return_value = {
            "calendar.family": {"events": []},
        }

        config = {
            "items": [
                {"type": "text", "text": "Unchanged"},
                {
                    "type": "section",
                    "title": "Outer",
                    "items": [self.item],
                },
            ],
        }

        result = await async_resolve_agendas(self.hass, config)

        self.assertEqual(result["items"][0], config["items"][0])
        self.assertEqual(
            result["items"][1]["items"][0],
            {"type": "section", "title": "Today", "items": []},
        )
        self.assertEqual(
            config["items"][1]["items"][0]["type"],
            "agenda",
        )

    async def test_calendar_service_failure_propagates(self):
        self.hass.services.async_call.side_effect = RuntimeError(
            "Calendar unavailable"
        )

        with self.assertRaisesRegex(RuntimeError, "Calendar unavailable"):
            await async_resolve_agenda(self.hass, self.item)

    def test_date_only_uses_local_timezone(self):
        self.assertEqual(
            event_datetime("2026-06-15"),
            datetime(2026, 6, 15, tzinfo=TZ),
        )

    def test_invalid_datetime(self):
        with self.assertRaises(ValueError):
            event_datetime("invalid")


if __name__ == "__main__":
    unittest.main()
