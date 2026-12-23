"""Tests for dashboard status sensors."""

import sys
import types
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

from homeassistant.components.sensor import SensorDeviceClass

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.runtime import DashboardStatus, RuntimeStatus
from frame_dashboard.sensor import (
    DashboardStatusSensor,
    async_setup_entry,
)
from frame_dashboard.settings import DashboardSettings


class SensorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = Mock()
        self.controller.settings = DashboardSettings()
        self.controller.runtime = RuntimeStatus()

        entry = Mock()
        entry.entry_id = "test-entry"
        entry.runtime_data = self.controller

        add_entities = Mock()

        await async_setup_entry(
            Mock(),
            entry,
            add_entities,
        )

        self.sensors = {
            sensor.translation_key: sensor
            for sensor in add_entities.call_args.args[0]
        }

    async def test_all_sensors_registered(self):
        self.assertEqual(
            set(self.sensors),
            {
                "status",
                "current_image",
                "last_update",
                "next_update",
                "next_rotation",
                "last_error",
            },
        )

    async def test_status_sensor(self):
        sensor = self.sensors["status"]

        self.assertIsInstance(sensor, DashboardStatusSensor)
        self.assertEqual(
            sensor.device_class,
            SensorDeviceClass.ENUM,
        )

        for status in DashboardStatus:
            self.controller.runtime = RuntimeStatus(status=status)
            self.assertEqual(sensor.native_value, status.value)
            self.assertIn(status.value, sensor.options)

    async def test_current_background(self):
        self.controller.settings = DashboardSettings(
            current_image="photo.jpg",
        )

        self.assertEqual(
            self.sensors["current_image"].native_value,
            "photo.jpg",
        )

    async def test_timestamp_sensors(self):
        now = datetime.now(UTC)

        self.controller.runtime = RuntimeStatus(
            last_update=now,
            next_update=now,
            next_rotation=now,
        )

        for key in (
            "last_update",
            "next_update",
            "next_rotation",
        ):
            sensor = self.sensors[key]

            self.assertEqual(
                sensor.device_class,
                SensorDeviceClass.TIMESTAMP,
            )
            self.assertEqual(sensor.native_value, now)

    async def test_missing_values(self):
        for key, sensor in self.sensors.items():
            if key != "status":
                self.assertIsNone(sensor.native_value)

    async def test_long_error_is_truncated(self):
        self.controller.runtime = RuntimeStatus(
            last_error="x" * 500,
        )

        self.assertEqual(
            len(self.sensors["last_error"].native_value),
            255,
        )

    async def test_sensors_do_not_poll(self):
        for sensor in self.sensors.values():
            self.assertFalse(sensor.should_poll)


if __name__ == "__main__":
    unittest.main()
