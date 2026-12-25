"""Tests for dashboard scheduling."""

import sys
import types
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import CoreState

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.scheduler import DashboardScheduler, rotation_due
from frame_dashboard.settings import DashboardSettings


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 23, 12, tzinfo=UTC)
        self.settings = DashboardSettings(
            image_mode="sequential",
            rotation_interval=60,
            last_rotation=self.now.isoformat(),
        )

    def test_fixed_image_never_rotates(self):
        settings = replace(
            self.settings,
            image_mode="fixed",
        )

        self.assertFalse(
            rotation_due(settings, self.now + timedelta(days=1))
        )

    def test_initial_rotation(self):
        settings = replace(self.settings, last_rotation=None)

        self.assertTrue(rotation_due(settings, self.now))

    def test_rotation_not_due(self):
        self.assertFalse(
            rotation_due(
                self.settings,
                self.now + timedelta(minutes=59),
            )
        )

    def test_rotation_due_at_boundary(self):
        self.assertTrue(
            rotation_due(
                self.settings,
                self.now + timedelta(minutes=60),
            )
        )

    def test_overdue_rotation(self):
        self.assertTrue(
            rotation_due(
                self.settings,
                self.now + timedelta(hours=2),
            )
        )

    def test_invalid_rotation_timestamp(self):
        settings = replace(
            self.settings,
            last_rotation="invalid",
        )

        self.assertTrue(rotation_due(settings, self.now))

    def test_naive_rotation_timestamp(self):
        settings = replace(
            self.settings,
            last_rotation="2026-12-23T12:00:00",
        )

        self.assertTrue(rotation_due(settings, self.now))


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = Mock()
        self.hass.state = CoreState.running
        self.controller = Mock()
        self.controller.async_scheduled_update = AsyncMock()

        self.scheduler = DashboardScheduler(
            self.hass,
            self.controller,
        )

        self.unsubscribe = Mock()
        self.track = Mock(return_value=self.unsubscribe)

        patcher = patch(
            "frame_dashboard.scheduler.async_track_time_interval",
            self.track,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.unsubscribe_start = Mock()
        self.at_start = Mock(
            return_value=self.unsubscribe_start
        )

        patcher = patch(
            "frame_dashboard.scheduler.async_at_started",
            self.at_start,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.tick = Mock()
        self.scheduler._async_tick = self.tick

    async def test_start_registers_timer(self):
        self.scheduler.async_start()

        self.track.assert_called_once()
        self.tick.assert_called_once()

    async def test_start_waits_for_home_assistant(self):
        self.hass.state = CoreState.not_running

        self.scheduler.async_start()

        self.at_start.assert_called_once()
        self.track.assert_not_called()
        self.tick.assert_not_called()

        callback = self.at_start.call_args.args[1]
        self.hass.state = CoreState.running
        callback(self.hass)

        self.track.assert_called_once()
        self.tick.assert_called_once()

    async def test_start_during_startup_waits_until_started(self):
        self.hass.state = CoreState.starting
        self.hass.is_running = True

        self.scheduler.async_start()

        self.at_start.assert_called_once()
        self.track.assert_not_called()
        self.tick.assert_not_called()

        callback = self.at_start.call_args.args[1]
        self.hass.state = CoreState.running
        callback(self.hass)

        self.track.assert_called_once()
        self.tick.assert_called_once()

    async def test_waiting_start_is_idempotent(self):
        self.hass.state = CoreState.not_running

        self.scheduler.async_start()
        self.scheduler.async_start()

        self.at_start.assert_called_once()
        self.track.assert_not_called()

    async def test_stop_cancels_waiting_start(self):
        self.hass.state = CoreState.not_running

        self.scheduler.async_start()
        await self.scheduler.async_stop()

        self.unsubscribe_start.assert_called_once()
        self.track.assert_not_called()
        self.tick.assert_not_called()

    async def test_late_start_callback_after_stop_is_ignored(self):
        self.hass.state = CoreState.not_running

        self.scheduler.async_start()
        callback = self.at_start.call_args.args[1]

        await self.scheduler.async_stop()
        callback(self.hass)

        self.track.assert_not_called()
        self.tick.assert_not_called()

    async def test_restart_after_cancelled_start(self):
        self.hass.state = CoreState.not_running

        self.scheduler.async_start()
        await self.scheduler.async_stop()

        self.hass.state = CoreState.running
        self.scheduler.async_start()

        self.track.assert_called_once()
        self.tick.assert_called_once()

    async def test_stop_after_deferred_start(self):
        self.hass.state = CoreState.not_running

        self.scheduler.async_start()

        callback = self.at_start.call_args.args[1]
        self.hass.state = CoreState.running
        callback(self.hass)

        await self.scheduler.async_stop()

        self.unsubscribe.assert_called_once()
        self.unsubscribe_start.assert_not_called()

    async def test_start_is_idempotent(self):
        self.scheduler.async_start()
        self.scheduler.async_start()

        self.track.assert_called_once()
        self.tick.assert_called_once()

    async def test_stop_unregisters_timer(self):
        self.scheduler.async_start()

        await self.scheduler.async_stop()

        self.unsubscribe.assert_called_once()

    async def test_stop_is_idempotent(self):
        self.scheduler.async_start()

        await self.scheduler.async_stop()
        await self.scheduler.async_stop()

        self.unsubscribe.assert_called_once()

    async def test_restart_after_stop(self):
        self.scheduler.async_start()
        await self.scheduler.async_stop()
        self.scheduler.async_start()

        self.assertEqual(self.track.call_count, 2)

    async def test_run_calls_controller(self):
        await self.scheduler._async_run()

        self.controller.async_scheduled_update.assert_awaited_once()

    async def test_controller_failure_is_handled(self):
        self.controller.async_scheduled_update.side_effect = (
            RuntimeError("Simulated failure")
        )

        with self.assertLogs(
            "frame_dashboard.scheduler",
            level="ERROR",
        ):
            await self.scheduler._async_run()


if __name__ == "__main__":
    unittest.main()
