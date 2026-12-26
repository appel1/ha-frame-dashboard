"""Tests for dashboard scheduling."""

import sys
import types
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import CoreState, Event, State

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
        self.hass.is_stopping = False
        self.hass.config.path.return_value = "/config/frame_dashboard/dashboard.yaml"
        self.hass.async_add_executor_job = AsyncMock(return_value={})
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

    async def test_trigger_schedules_update(self):
        self.scheduler.async_request_update()

        self.assertTrue(self.scheduler._trigger_pending)
        self.hass.loop.call_later.assert_called_once_with(
            2.0, self.scheduler._async_trigger_tick
        )

    async def test_multiple_triggers_are_coalesced(self):
        self.scheduler.async_request_update()
        self.scheduler.async_request_update()
        self.scheduler.async_request_update()

        self.hass.loop.call_later.assert_called_once()

    async def test_trigger_calls_controller(self):
        self.controller.async_scheduled_update.return_value = None

        await self.scheduler._async_run(triggered=True)

        self.controller.async_scheduled_update.assert_awaited_once_with(
            triggered=True
        )

    async def test_trigger_retry_preserves_delay(self):
        self.controller.async_scheduled_update.return_value = 30.0

        await self.scheduler._async_run(triggered=True)
        self.scheduler.async_request_update()

        self.assertTrue(self.scheduler._trigger_pending)
        self.hass.loop.call_later.assert_called_once_with(
            30.0, self.scheduler._async_trigger_tick
        )

    async def test_trigger_waits_for_running_update(self):
        self.scheduler._task = Mock()
        self.scheduler._task.done.return_value = False

        self.scheduler.async_request_update()
        self.scheduler._async_trigger_tick()

        self.assertTrue(self.scheduler._trigger_pending)
        self.assertIsNone(self.scheduler._trigger_timer)
        self.hass.async_create_task.assert_not_called()

    async def test_pending_trigger_is_rescheduled(self):
        self.scheduler._trigger_pending = True

        await self.scheduler._async_run()

        self.hass.loop.call_later.assert_called_once_with(
            2.0, self.scheduler._async_trigger_tick
        )

    async def test_stop_cancels_pending_trigger(self):
        self.scheduler.async_request_update()
        timer = self.scheduler._trigger_timer

        await self.scheduler.async_stop()

        timer.cancel.assert_called_once()
        self.assertIsNone(self.scheduler._trigger_timer)
        self.assertFalse(self.scheduler._trigger_pending)

    async def test_trigger_after_stop_is_ignored(self):
        await self.scheduler.async_stop()
        self.scheduler.async_request_update()

        self.assertFalse(self.scheduler._trigger_pending)
        self.hass.loop.call_later.assert_not_called()

    async def test_trigger_during_shutdown_is_ignored(self):
        self.hass.is_stopping = True
        self.scheduler.async_request_update()

        self.assertFalse(self.scheduler._trigger_pending)
        self.hass.loop.call_later.assert_not_called()

    async def test_retry_after_stop_is_ignored(self):
        self.controller.async_scheduled_update.return_value = 30.0
        self.scheduler._stopping = True

        await self.scheduler._async_run(triggered=True)

        self.assertFalse(self.scheduler._trigger_pending)
        self.hass.loop.call_later.assert_not_called()

    async def test_reload_registers_triggers(self):
        self.hass.async_add_executor_job.return_value = {
            "update_triggers": [
                {"entity_id": "media_player.sonos"}
            ]
        }

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_run()

        track.assert_called_once_with(
            self.hass,
            ["media_player.sonos"],
            self.scheduler._async_entity_changed,
        )

    async def test_unchanged_config_keeps_subscription(self):
        self.hass.async_add_executor_job.return_value = {
            "update_triggers": [{"entity_id": "sensor.test"}]
        }

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()

        track.assert_called_once()

    async def test_triggered_update_does_not_reload_config(self):
        self.controller.async_scheduled_update.return_value = None

        await self.scheduler._async_run(triggered=True)

        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_stop_unregisters_entity_subscription(self):
        self.hass.async_add_executor_job.return_value = {
            "update_triggers": [{"entity_id": "sensor.test"}]
        }

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler.async_stop()

        track.return_value.assert_called_once()
        self.assertEqual(self.scheduler._triggers, ())
        self.assertIsNone(self.scheduler._unsubscribe_triggers)

    async def test_changed_config_replaces_subscription(self):
        self.hass.async_add_executor_job.side_effect = [
            {"update_triggers": [{"entity_id": "sensor.first"}]},
            {"update_triggers": [{"entity_id": "sensor.second"}]},
        ]

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            first = Mock()
            second = Mock()
            track.side_effect = [first, second]

            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()

        first.assert_called_once()
        second.assert_not_called()
        self.assertEqual(track.call_count, 2)
        self.assertEqual(track.call_args.args[1], ["sensor.second"])

    async def test_removed_triggers_unregister_subscription(self):
        self.hass.async_add_executor_job.side_effect = [
            {"update_triggers": [{"entity_id": "sensor.test"}]},
            {},
        ]

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()

        track.return_value.assert_called_once()
        self.assertEqual(self.scheduler._triggers, ())

    async def test_missing_config_unregisters_subscription(self):
        self.hass.async_add_executor_job.side_effect = [
            {"update_triggers": [{"entity_id": "sensor.test"}]},
            FileNotFoundError(),
        ]

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()

        track.return_value.assert_called_once()
        self.assertEqual(self.scheduler._triggers, ())

    async def test_invalid_config_preserves_subscription(self):
        self.hass.async_add_executor_job.side_effect = [
            {"update_triggers": [{"entity_id": "sensor.test"}]},
            {"update_triggers": "invalid"},
        ]

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_reload_update_triggers()

            with self.assertLogs("frame_dashboard.scheduler", level="ERROR"):
                await self.scheduler._async_reload_update_triggers()

        track.assert_called_once()
        track.return_value.assert_not_called()
        self.assertEqual(
            self.scheduler._triggers[0].entity_id, "sensor.test"
        )

    async def test_entity_events_are_filtered(self):
        entity_id = "media_player.sonos"
        self.hass.async_add_executor_job.return_value = {
            "update_triggers": [
                {
                    "entity_id": entity_id,
                    "attributes": ["media_title"],
                }
            ]
        }

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            await self.scheduler._async_reload_update_triggers()

        callback = track.call_args.args[2]

        for state, title, volume, expected in [
            ("playing", "Song A", 0.8, False),
            ("playing", "Song B", 0.5, True),
            ("paused", "Song A", 0.5, True),
            ("playing", "Song A", 0.5, False),
        ]:
            with self.subTest(state=state, title=title, volume=volume):
                self.hass.loop.call_later.reset_mock()
                self.scheduler._trigger_timer = None
                self.scheduler._trigger_pending = False

                callback(Event("state_changed", {
                    "entity_id": entity_id,
                    "old_state": State(entity_id, "playing", {
                        "media_title": "Song A",
                        "volume_level": 0.5,
                    }),
                    "new_state": State(entity_id, state, {
                        "media_title": title,
                        "volume_level": volume,
                    }),
                }))

                self.assertEqual(
                    self.scheduler._trigger_pending, expected
                )
                self.assertEqual(
                    self.hass.loop.call_later.called, expected
                )

    async def test_repeated_config_error_is_logged_once(self):
        self.hass.async_add_executor_job.return_value = {
            "update_triggers": "invalid"
        }

        with self.assertLogs("frame_dashboard.scheduler", level="ERROR") as logs:
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()

        self.assertEqual(len(logs.records), 1)

    async def test_config_error_is_logged_again_after_recovery(self):
        invalid = {"update_triggers": "invalid"}
        self.hass.async_add_executor_job.side_effect = [
            invalid, {}, invalid
        ]

        with self.assertLogs("frame_dashboard.scheduler", level="ERROR") as logs:
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()
            await self.scheduler._async_reload_update_triggers()

        self.assertEqual(len(logs.records), 2)

    async def test_failed_subscription_preserves_previous_triggers(self):
        self.hass.async_add_executor_job.side_effect = [
            {"update_triggers": [{"entity_id": "sensor.first"}]},
            {"update_triggers": [{"entity_id": "sensor.second"}]},
            {"update_triggers": [{"entity_id": "sensor.second"}]},
        ]

        first = Mock()
        second = Mock()

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ) as track:
            track.side_effect = [
                first, RuntimeError("Registration failed"), second
            ]

            await self.scheduler._async_reload_update_triggers()

            with self.assertRaises(RuntimeError):
                await self.scheduler._async_reload_update_triggers()

            first.assert_not_called()
            self.assertEqual(
                self.scheduler._triggers[0].entity_id, "sensor.first"
            )
            self.assertIs(self.scheduler._unsubscribe_triggers, first)

            await self.scheduler._async_reload_update_triggers()

        first.assert_called_once()
        second.assert_not_called()
        self.assertEqual(track.call_count, 3)
        self.assertEqual(
            self.scheduler._triggers[0].entity_id, "sensor.second"
        )
        self.assertIs(self.scheduler._unsubscribe_triggers, second)

    async def test_removing_triggers_cancels_pending_update(self):
        self.hass.async_add_executor_job.side_effect = [
            {"update_triggers": [{"entity_id": "sensor.test"}]},
            {},
        ]

        with patch(
            "frame_dashboard.scheduler.async_track_state_change_event"
        ):
            await self.scheduler._async_reload_update_triggers()

            self.scheduler.async_request_update()
            timer = self.scheduler._trigger_timer

            await self.scheduler._async_reload_update_triggers()

        timer.cancel.assert_called_once()
        self.assertFalse(self.scheduler._trigger_pending)
        self.assertIsNone(self.scheduler._trigger_timer)
        self.assertEqual(self.scheduler._triggers, ())

        self.scheduler._async_trigger_tick()
        self.hass.async_create_task.assert_not_called()


if __name__ == "__main__":
    unittest.main()
