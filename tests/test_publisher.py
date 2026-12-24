"""Tests for safe dashboard publication."""

import sys
import types
import unittest
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.exceptions import HomeAssistantError
from samsungtvws import exceptions
from websocket import (
    WebSocketConnectionClosedException,
    WebSocketTimeoutException,
)

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.art_client import ArtClient, ArtModeError, Artwork
from frame_dashboard.publisher import (
    ManualSelectionError,
    Publisher,
    TVUnavailableError,
)


@dataclass
class State:
    original: Artwork | None = None
    owned_images: set[str] = field(default_factory=set)
    active_image: str | None = None
    active_hash: str | None = None


class PublisherTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original = Artwork("ORIGINAL", "ARTSTORE")
        self.dashboard = Artwork("MY_F0001")
        self.new_dashboard = Artwork("MY_F0002")
        self.state = State()

        self.storage = AsyncMock()
        self.storage.async_load.return_value = self.state

        self.hass = AsyncMock()

        self.publisher = Publisher(
            self.hass,
            "test-tv",
            self.storage,
        )

        self.run = self.hass.async_add_executor_job

    async def test_readiness_check_handles_offline_tv(self):
        self.run.side_effect = OSError("Connection refused")

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_check_ready()

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_connection_errors_are_classified(self):
        for error_type in (
            OSError,
            exceptions.ConnectionFailure,
            WebSocketConnectionClosedException,
            WebSocketTimeoutException,
        ):
            with self.subTest(error_type=error_type):
                error = error_type("Connection failed")
                self.run.side_effect = error

                with self.assertRaises(TVUnavailableError) as raised:
                    await self.publisher.async_check_ready()

                self.assertIs(raised.exception.__cause__, error)

    async def test_authorization_error_is_not_offline(self):
        self.run.side_effect = exceptions.UnauthorizedError(
            "Authorization rejected"
        )

        with self.assertRaises(HomeAssistantError) as raised:
            await self.publisher.async_check_ready()

        self.assertNotIsInstance(
            raised.exception,
            TVUnavailableError,
        )

    async def test_api_errors_are_not_offline(self):
        for error_type in (
            exceptions.ResponseError,
            exceptions.MessageError,
            ArtModeError,
        ):
            with self.subTest(error_type=error_type):
                error = error_type("Operation failed")
                self.run.side_effect = error

                with self.assertRaises(error_type) as raised:
                    await self.publisher.async_check_ready()

                self.assertIs(raised.exception, error)

    async def test_failed_selection_preserves_uploaded_image(self):
        self.run.side_effect = [
            self.original,
            self.dashboard.content_id,
            exceptions.ConnectionFailure("Connection lost"),
        ]

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(b"dashboard")

        self.assertEqual(self.run.await_count, 3)
        self.assertIsNone(self.state.active_image)
        self.assertEqual(
            self.state.owned_images,
            {self.dashboard.content_id},
        )

    async def test_failed_cleanup_preserves_image_ownership(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(self.dashboard.content_id)

        self.run.side_effect = [
            self.dashboard,
            self.new_dashboard.content_id,
            self.new_dashboard,
            exceptions.ConnectionFailure("Connection lost"),
        ]

        with self.assertLogs("frame_dashboard.publisher", level="WARNING"):
            await self.publisher.async_publish(b"updated dashboard")

        self.assertEqual(
            self.state.active_image,
            self.new_dashboard.content_id,
        )
        self.assertEqual(
            self.state.owned_images,
            {
                self.dashboard.content_id,
                self.new_dashboard.content_id,
            },
        )

    async def test_readiness_check_respects_manual_selection(self):
        self.run.return_value = self.original

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_check_ready(
                only_if_owned=True,
            )

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_readiness_check_accepts_owned_artwork(self):
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = self.dashboard

        await self.publisher.async_check_ready(
            only_if_owned=True,
        )

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_manual_selection_is_respected(self):
        self.run.return_value = self.original

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_publish(
                b"dashboard",
                only_if_owned=True,
            )

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_unchanged_dashboard_is_not_uploaded(self):
        image = b"unchanged dashboard"

        self.state.original = self.original
        self.state.owned_images.add(
            self.dashboard.content_id
        )
        self.state.active_image = self.dashboard.content_id
        self.state.active_hash = sha256(image).hexdigest()

        self.run.return_value = self.dashboard

        await self.publisher.async_publish(
            image,
            only_if_owned=True,
        )

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_initial_publication(self):
        image = b"first dashboard"

        self.run.side_effect = [
            self.original,
            self.dashboard.content_id,
            self.dashboard,
        ]

        await self.publisher.async_publish(image)

        self.assertEqual(self.state.original, self.original)
        self.assertEqual(
            self.state.active_image,
            self.dashboard.content_id,
        )
        self.assertEqual(
            self.state.owned_images,
            {self.dashboard.content_id},
        )
        self.assertEqual(
            self.state.active_hash,
            sha256(image).hexdigest(),
        )

    async def test_refresh_removes_previous_dashboard(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(
            self.dashboard.content_id
        )

        self.run.side_effect = [
            self.dashboard,
            self.new_dashboard.content_id,
            self.new_dashboard,
            None,
        ]

        await self.publisher.async_publish(
            b"updated dashboard",
            only_if_owned=True,
        )

        self.assertEqual(self.state.original, self.original)
        self.assertEqual(
            self.state.owned_images,
            {self.new_dashboard.content_id},
        )
        self.assertEqual(self.run.await_count, 4)

    async def test_restore_original(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(
            self.dashboard.content_id
        )

        self.run.side_effect = [
            self.dashboard,
            self.original,
            None,
        ]

        await self.publisher.async_restore()

        self.assertIsNone(self.state.active_image)
        self.assertIsNone(self.state.active_hash)
        self.assertIsNone(self.state.original)
        self.assertFalse(self.state.owned_images)

    async def test_restore_respects_manual_selection(self):
        self.state.original = self.original
        self.state.owned_images.add(
            self.dashboard.content_id
        )

        self.run.return_value = Artwork("OTHER_ARTWORK")

        await self.publisher.async_restore()

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_failed_upload_does_not_select_image(self):
        self.run.side_effect = [
            self.original,
            OSError("Simulated connection failure"),
        ]

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(
                b"dashboard"
            )

        self.assertEqual(self.run.await_count, 2)
        self.assertIsNone(self.state.active_image)
        self.assertFalse(self.state.owned_images)


class ArtClientTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("frame_dashboard.art_client.SamsungTVWS")
        self.tv = patcher.start()
        self.addCleanup(patcher.stop)

        self.art = self.tv.return_value.art.return_value
        self.art.get_artmode.return_value = "on"

    def test_close_failure_does_not_mask_open_failure(self):
        error = exceptions.ConnectionFailure("Open failed")
        self.art.open.side_effect = error
        self.art.close.side_effect = OSError("Close failed")

        with (
            self.assertLogs("frame_dashboard.art_client", level="WARNING"),
            self.assertRaises(exceptions.ConnectionFailure) as raised,
            ArtClient("test-tv"),
        ):
            self.fail("Connection should not open")

        self.assertIs(raised.exception, error)

    def test_close_failure_does_not_mask_operation_failure(self):
        error = exceptions.ResponseError("Operation failed")
        self.art.close.side_effect = OSError("Close failed")

        with (
            self.assertLogs("frame_dashboard.art_client", level="WARNING"),
            self.assertRaises(exceptions.ResponseError) as raised,
            ArtClient("test-tv"),
        ):
            raise error

        self.assertIs(raised.exception, error)

    def test_close_failure_preserves_successful_upload(self):
        self.art.upload.return_value = "MY_F0001"
        self.art.close.side_effect = OSError("Close failed")

        with (
            self.assertLogs("frame_dashboard.art_client", level="WARNING"),
            ArtClient("test-tv") as client,
        ):
            content_id = client.upload(b"dashboard")

        self.assertEqual(content_id, "MY_F0001")

    def test_unconfirmed_deletion_is_response_error(self):
        self.art.get_current.return_value = {
            "content_id": "OTHER",
        }
        self.art.delete.return_value = False

        with (
            ArtClient("test-tv") as client,
            self.assertRaises(exceptions.ResponseError),
        ):
            client.delete("MY_F0001")

    def test_current_artwork_cannot_be_deleted(self):
        self.art.get_current.return_value = {
            "content_id": "MY_F0001",
        }

        with (
            ArtClient("test-tv") as client,
            self.assertRaises(RuntimeError),
        ):
            client.delete("MY_F0001")

        self.art.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
