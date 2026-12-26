"""Tests for dashboard controller state transitions."""

import asyncio
import sys
import types
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "frame_dashboard"

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.art_client import ArtModeError
from frame_dashboard.controller import DashboardController
from frame_dashboard.publisher import ManualSelectionError, TVUnavailableError
from frame_dashboard.runtime import DashboardStatus
from frame_dashboard.settings import DashboardSettings
from homeassistant.exceptions import HomeAssistantError


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = Mock()
        self.hass.is_stopping = False
        self.entry = Mock()
        self.entry.entry_id = "test-entry"
        self.entry.options = {}

        self.publisher = AsyncMock()
        self.publisher.async_has_pending_upload.return_value = False
        self.storage = AsyncMock()

        self.controller = DashboardController(
            self.hass,
            self.entry,
            self.publisher,
            self.storage,
        )

        self.controller.async_notify = Mock()
        self.controller.async_render = AsyncMock(return_value=b"dashboard")

        self.controller.images = (
            "first.jpg",
            "second.jpg",
            "third.jpg",
        )

        self.controller.settings = DashboardSettings(
            image_mode="sequential",
        )

    def configure(self, **changes):
        self.controller.settings = replace(
            self.controller.settings,
            **changes,
        )

    async def test_pending_upload_detected_at_initialization(self):
        self.publisher.async_has_pending_upload.return_value = True
        self.storage.async_load.return_value = DashboardSettings()

        with patch.object(
            self.controller, "async_refresh_images", new_callable=AsyncMock
        ):
            await self.controller.async_initialize()

        self.assertIs(self.controller.runtime.upload_pending, True)

    async def test_pending_upload_detected_after_failed_publication(self):
        self.publisher.async_publish.side_effect = HomeAssistantError("Upload failed")
        self.publisher.async_has_pending_upload.return_value = True

        with self.assertRaisesRegex(HomeAssistantError, "Upload failed"):
            await self.controller.async_publish()

        self.assertIs(self.controller.runtime.upload_pending, True)

    async def test_acknowledgement_clears_pending_upload_status(self):
        self.controller.async_set_runtime(upload_pending=True)

        await self.controller.async_acknowledge_pending_upload()

        self.publisher.async_acknowledge_pending_upload.assert_awaited_once()
        self.assertIs(self.controller.runtime.upload_pending, False)

    async def test_pending_status_read_failure_preserves_publication_error(self):
        self.publisher.async_publish.side_effect = HomeAssistantError("Upload failed")
        self.publisher.async_has_pending_upload.side_effect = OSError(
            "Storage unavailable"
        )

        with (
            self.assertLogs("frame_dashboard.controller", level="ERROR"),
            self.assertRaisesRegex(HomeAssistantError, "Upload failed"),
        ):
            await self.controller.async_publish()

        self.assertIsNone(self.controller.runtime.upload_pending)
        self.assertEqual(self.controller.runtime.last_error, "Upload failed")

    async def test_rendering_is_serialized(self):
        started = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def render(*args):
            calls.append(args[1])

            if len(calls) == 1:
                started.set()
                await release.wait()

            return b"dashboard"

        del self.controller.async_render

        with patch(
            "frame_dashboard.controller.async_render_jpeg",
            side_effect=render,
        ):
            first = asyncio.create_task(self.controller.async_render("first.jpg"))

            try:
                await asyncio.wait_for(started.wait(), timeout=1)

                second = asyncio.create_task(self.controller.async_render("second.jpg"))

                try:
                    await asyncio.sleep(0)
                    self.assertEqual(calls, ["first.jpg"])
                finally:
                    release.set()
                    await asyncio.gather(first, second)
            finally:
                release.set()
                await first

        self.assertEqual(calls, ["first.jpg", "second.jpg"])

    async def test_shutdown_skips_scheduled_publication(self):
        self.configure(enabled=True)
        self.hass.is_stopping = True

        await self.controller.async_scheduled_update()

        self.publisher.async_check_ready.assert_not_awaited()
        self.controller.async_render.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

    async def test_shutdown_skips_pending_restore(self):
        self.configure(enabled=False, restore_pending=True)
        self.hass.is_stopping = True

        await self.controller.async_scheduled_update()

        self.publisher.async_restore.assert_not_awaited()

    async def test_publish_rejected_during_shutdown(self):
        self.hass.is_stopping = True

        with self.assertRaises(HomeAssistantError):
            await self.controller.async_publish()

        self.controller.async_render.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

    async def test_offline_tv_skips_rendering(self):
        self.configure(enabled=True)

        self.publisher.async_check_ready.side_effect = TVUnavailableError(
            "TV unavailable"
        )

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.WAITING_FOR_TV,
        )

    async def test_inactive_art_mode_skips_rendering(self):
        self.configure(enabled=True)

        self.publisher.async_check_ready.side_effect = ArtModeError("Not in Art Mode")

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.WAITING_FOR_ART_MODE,
        )

    async def test_manual_artwork_skips_rendering(self):
        self.configure(enabled=True)

        self.publisher.async_check_ready.side_effect = ManualSelectionError(
            "Manual artwork"
        )

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

        self.assertTrue(self.controller.settings.manual_override)

    async def test_waiting_retries_after_one_minute(self):
        self.configure(
            enabled=True,
            refresh_interval=5,
            image_mode="fixed",
            selected_image="first.jpg",
        )

        self.publisher.async_check_ready.side_effect = TVUnavailableError(
            "TV unavailable"
        )

        await self.controller.async_scheduled_update()
        await self.controller.async_scheduled_update()

        self.publisher.async_check_ready.assert_awaited_once()

        self.publisher.async_check_ready.side_effect = None

        self.controller._last_attempt = datetime.now(UTC) - timedelta(seconds=61)

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_awaited_once()
        self.publisher.async_publish.assert_awaited_once()

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.ACTIVE,
        )

    async def test_trigger_bypasses_refresh_interval(self):
        self.configure(enabled=True, refresh_interval=5)

        await self.controller.async_scheduled_update()

        self.controller._last_attempt = datetime.now(UTC) - timedelta(seconds=16)

        await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.assertEqual(self.publisher.async_publish.await_count, 2)

    async def test_trigger_respects_minimum_interval(self):
        self.configure(enabled=True)

        await self.controller.async_scheduled_update()

        delay = await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.assertGreater(delay, 0)
        self.assertLessEqual(delay, 15)
        self.publisher.async_publish.assert_awaited_once()

    async def test_trigger_respects_offline_retry_interval(self):
        self.configure(enabled=True)

        self.publisher.async_check_ready.side_effect = TVUnavailableError(
            "TV unavailable"
        )

        await self.controller.async_scheduled_update()

        delay = await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.assertGreater(delay, 15)
        self.assertLessEqual(delay, 60)
        self.publisher.async_check_ready.assert_awaited_once()

    async def test_trigger_respects_disabled_dashboard(self):
        self.configure(enabled=False)

        delay = await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.assertIsNone(delay)
        self.publisher.async_check_ready.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

    async def test_trigger_respects_manual_override(self):
        self.configure(enabled=True, manual_override=True)

        delay = await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.assertIsNone(delay)
        self.publisher.async_publish.assert_not_awaited()

    async def test_trigger_preserves_background(self):
        rotation = datetime.now(UTC).isoformat()

        self.configure(
            enabled=True,
            current_image="second.jpg",
            last_rotation=rotation,
        )

        await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.controller.async_render.assert_awaited_once_with("second.jpg")

        self.assertEqual(
            self.controller.settings.last_rotation,
            rotation,
        )

    async def test_trigger_skips_shutdown(self):
        self.configure(enabled=True)
        self.hass.is_stopping = True

        delay = await self.controller.async_scheduled_update(
            triggered=True,
        )

        self.assertIsNone(delay)
        self.publisher.async_publish.assert_not_awaited()

    async def test_trigger_waits_for_busy_controller(self):
        self.configure(enabled=True)

        async with self.controller._action_lock:
            task = asyncio.create_task(
                self.controller.async_scheduled_update(
                    triggered=True,
                )
            )

            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.publisher.async_publish.assert_not_awaited()

        await asyncio.wait_for(task, timeout=1)

        self.publisher.async_publish.assert_awaited_once()

    async def test_disabled_does_not_publish(self):
        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_not_awaited()
        self.publisher.async_restore.assert_not_awaited()
        self.controller.async_render.assert_not_awaited()

    async def test_enable_publishes_dashboard(self):
        await self.controller.async_set_enabled(True)

        self.assertTrue(self.controller.settings.enabled)
        self.assertFalse(self.controller.settings.activation_pending)

        self.publisher.async_publish.assert_awaited_once_with(
            b"dashboard",
            only_if_owned=False,
        )

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.ACTIVE,
        )

    async def test_automatic_publish_requires_owned_image(self):
        self.configure(enabled=True)

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_awaited_once_with(
            b"dashboard",
            only_if_owned=True,
        )

    async def test_manual_selection_pauses_automation(self):
        self.configure(enabled=True)

        self.publisher.async_publish.side_effect = ManualSelectionError(
            "Manual artwork"
        )

        await self.controller.async_scheduled_update()

        self.assertTrue(self.controller.settings.manual_override)
        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.MANUAL_OVERRIDE,
        )

        self.publisher.async_publish.reset_mock()

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_not_awaited()

    async def test_persisted_manual_override_is_respected(self):
        self.configure(
            enabled=True,
            manual_override=True,
        )

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_not_awaited()

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.MANUAL_OVERRIDE,
        )

    async def test_explicit_publish_resumes_automation(self):
        self.configure(
            enabled=True,
            manual_override=True,
        )

        await self.controller.async_publish()

        self.assertFalse(self.controller.settings.manual_override)

        self.publisher.async_publish.assert_awaited_once_with(
            b"dashboard",
            only_if_owned=False,
        )

    async def test_refresh_preserves_background(self):
        rotation = datetime.now(UTC).isoformat()

        self.configure(
            enabled=True,
            current_image="second.jpg",
            last_rotation=rotation,
        )

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_awaited_once_with("second.jpg")

        self.assertEqual(
            self.controller.settings.last_rotation,
            rotation,
        )

    async def test_due_rotation_advances_background(self):
        self.configure(
            enabled=True,
            current_image="first.jpg",
            last_rotation=(datetime.now(UTC) - timedelta(hours=2)).isoformat(),
        )

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_awaited_once_with("second.jpg")

        self.assertEqual(
            self.controller.settings.current_image,
            "second.jpg",
        )

    async def test_fixed_mode_does_not_rotate(self):
        self.configure(
            enabled=True,
            image_mode="fixed",
            selected_image="third.jpg",
        )

        await self.controller.async_scheduled_update()

        self.controller.async_render.assert_awaited_once_with("third.jpg")

        self.assertIsNone(self.controller.runtime.next_rotation)

    async def test_art_mode_unavailable(self):
        self.configure(enabled=True)

        self.publisher.async_publish.side_effect = ArtModeError("Not in Art Mode")

        await self.controller.async_scheduled_update()

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.WAITING_FOR_ART_MODE,
        )

        self.assertIsNone(self.controller.settings.current_image)

    async def test_failed_publication_is_not_retried_immediately(self):
        self.configure(enabled=True)

        self.publisher.async_publish.side_effect = OSError("TV unavailable")

        await self.controller.async_scheduled_update()
        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_awaited_once()

    async def test_disable_restores_original(self):
        self.configure(enabled=True)

        await self.controller.async_set_enabled(False)

        self.publisher.async_restore.assert_awaited_once()

        self.assertFalse(self.controller.settings.enabled)
        self.assertFalse(self.controller.settings.restore_pending)

    async def test_disable_without_restore(self):
        self.configure(
            enabled=True,
            restore_on_disable=False,
        )

        await self.controller.async_set_enabled(False)

        self.publisher.async_restore.assert_not_awaited()
        self.assertFalse(self.controller.settings.enabled)

    async def test_restore_is_deferred_until_art_mode(self):
        self.configure(enabled=True)

        self.publisher.async_restore.side_effect = ArtModeError("Not in Art Mode")

        await self.controller.async_set_enabled(False)

        self.assertTrue(self.controller.settings.restore_pending)

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.RESTORE_PENDING,
        )

        self.publisher.async_restore.side_effect = None

        self.controller._last_attempt = datetime.now(UTC) - timedelta(minutes=2)

        await self.controller.async_scheduled_update()

        self.assertFalse(self.controller.settings.restore_pending)

        self.assertEqual(
            self.publisher.async_restore.await_count,
            2,
        )

    async def test_preview_does_not_modify_tv_or_settings(self):
        before = self.controller.settings

        result = await self.controller.async_preview()

        self.assertEqual(result, b"dashboard")
        self.assertEqual(self.controller.settings, before)

        self.publisher.async_publish.assert_not_awaited()
        self.publisher.async_restore.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()

    async def test_scheduled_update_skips_busy_controller(self):
        self.configure(enabled=True)

        async with self.controller._action_lock:
            await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_not_awaited()

    async def test_invalid_rotation_timestamp_is_recovered(self):
        self.configure(
            enabled=True,
            last_rotation="invalid",
        )

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_awaited_once()

    async def test_failed_activation_does_not_leave_permission(self):
        self.publisher.async_publish.side_effect = ArtModeError("Not in Art Mode")

        await self.controller.async_set_enabled(True)

        self.assertFalse(self.controller.settings.activation_pending)

        self.publisher.async_publish.reset_mock()
        self.publisher.async_publish.side_effect = None

        self.controller._last_attempt = datetime.now(UTC) - timedelta(minutes=10)

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_awaited_once_with(
            b"dashboard",
            only_if_owned=True,
        )

    async def test_persisted_activation_cannot_override_artwork(self):
        self.configure(
            enabled=True,
            activation_pending=True,
        )

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_awaited_once_with(
            b"dashboard",
            only_if_owned=True,
        )

    async def test_naive_rotation_timestamp_is_recovered(self):
        self.configure(
            enabled=True,
            last_rotation="2026-12-23T12:00:00",
        )

        await self.controller.async_scheduled_update()

        self.publisher.async_publish.assert_awaited_once()

    async def test_unload_rejects_manual_actions(self):
        await self.controller.async_stop()

        for action in (
            self.controller.async_publish,
            self.controller.async_next_image,
            self.controller.async_restore,
            self.controller.async_acknowledge_pending_upload,
            lambda: self.controller.async_set_enabled(True),
            lambda: self.controller.async_set_enabled(False),
        ):
            with (
                self.subTest(action=action),
                self.assertRaisesRegex(
                    HomeAssistantError,
                    "unloading",
                ),
            ):
                await action()

        self.publisher.async_publish.assert_not_awaited()
        self.publisher.async_restore.assert_not_awaited()
        self.publisher.async_acknowledge_pending_upload.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()

    async def test_unload_skips_scheduled_updates(self):
        self.configure(enabled=True)

        await self.controller.async_stop()
        await self.controller.async_scheduled_update()

        self.publisher.async_check_ready.assert_not_awaited()
        self.publisher.async_publish.assert_not_awaited()

    async def test_unload_waits_for_publication(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def publish(*args, **kwargs):
            started.set()
            await release.wait()

        self.publisher.async_publish.side_effect = publish

        publication = asyncio.create_task(self.controller.async_publish())

        await asyncio.wait_for(started.wait(), timeout=1)

        stopping = asyncio.create_task(self.controller.async_stop())

        try:
            await asyncio.sleep(0)
            self.assertTrue(self.controller._stopping)
            self.assertFalse(stopping.done())
        finally:
            release.set()
            await asyncio.gather(publication, stopping)

        self.assertEqual(
            self.controller.runtime.status,
            DashboardStatus.ACTIVE,
        )

    async def test_queued_action_is_rejected_during_unload(self):
        async with self.controller._action_lock:
            publication = asyncio.create_task(self.controller.async_publish())

            await asyncio.sleep(0)

            stopping = asyncio.create_task(self.controller.async_stop())

            await asyncio.sleep(0)

        try:
            with self.assertRaisesRegex(
                HomeAssistantError,
                "unloading",
            ):
                await publication
        finally:
            await stopping

        self.publisher.async_publish.assert_not_awaited()

    async def test_restart_after_failed_unload_allows_actions(self):
        self.controller.scheduler.async_start = Mock()

        await self.controller.async_stop()

        self.controller.async_start()

        await self.controller.async_publish()

        self.controller.scheduler.async_start.assert_called_once()
        self.publisher.async_publish.assert_awaited_once()

    async def test_failed_manual_publish_cancels_pending_restore(self):
        self.configure(restore_pending=True)

        self.publisher.async_publish.side_effect = TVUnavailableError("TV unavailable")

        with self.assertRaises(TVUnavailableError):
            await self.controller.async_publish()

        self.assertFalse(self.controller.settings.restore_pending)

        await self.controller.async_scheduled_update()

        self.publisher.async_restore.assert_not_awaited()

    async def test_failed_next_image_cancels_pending_restore(self):
        self.configure(restore_pending=True)

        self.publisher.async_publish.side_effect = TVUnavailableError("TV unavailable")

        with self.assertRaises(TVUnavailableError):
            await self.controller.async_next_image()

        self.assertFalse(self.controller.settings.restore_pending)

        await self.controller.async_scheduled_update()

        self.publisher.async_restore.assert_not_awaited()

    async def test_pending_restore_is_cancelled_before_preflight(self):
        self.configure(restore_pending=True)

        async def check_ready(**kwargs):
            self.assertFalse(self.controller.settings.restore_pending)
            self.storage.async_save.assert_awaited_once()
            raise ArtModeError("Not in Art Mode")

        self.publisher.async_check_ready.side_effect = check_ready

        with self.assertRaises(ArtModeError):
            await self.controller.async_publish()

        self.assertFalse(self.controller.settings.restore_pending)
        self.publisher.async_publish.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
