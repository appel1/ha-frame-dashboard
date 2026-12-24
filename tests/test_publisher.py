"""Tests for safe dashboard publication."""

import sys
import types
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.exceptions import HomeAssistantError
from PIL import Image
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

from frame_dashboard.art_client import (
    ArtClient,
    ArtModeError,
    Artwork,
    ArtworkMetadata,
    ArtworkVerificationError,
    UploadedArtwork,
)
from frame_dashboard.publisher import (
    ManualSelectionError,
    Publisher,
    TVUnavailableError,
    _delete,
    _select,
    _upload,
)
from frame_dashboard.storage import PublicationState


class PublisherTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original = Artwork("ORIGINAL", "ARTSTORE")
        self.dashboard = Artwork("MY_F0001")
        self.new_dashboard = Artwork("MY_F0002")
        self.state = PublicationState()
        self.metadata = ArtworkMetadata(
            image_date="2026:12:24 21:45:12",
            width=3840,
            height=2160,
            content_type="mobile",
        )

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
            UploadedArtwork(self.dashboard.content_id, self.metadata),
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

        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [
            self.dashboard,
            True,
            UploadedArtwork(self.new_dashboard.content_id, self.metadata),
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
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [self.dashboard, True]

        await self.publisher.async_check_ready(
            only_if_owned=True,
        )

        self.assertEqual(self.run.await_count, 2)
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

        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [self.dashboard, True]

        await self.publisher.async_publish(
            image,
            only_if_owned=True,
        )

        self.assertEqual(self.run.await_count, 2)
        self.storage.async_save.assert_not_awaited()

    async def test_readiness_rejects_legacy_artwork(self):
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = self.dashboard

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_check_ready(
                only_if_owned=True,
            )

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_readiness_rejects_changed_identity(self):
        self.state.owned_images.add(self.dashboard.content_id)
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [self.dashboard, False]

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_check_ready(
                only_if_owned=True,
            )

        self.assertEqual(self.run.await_count, 2)
        self.storage.async_save.assert_not_awaited()

    async def test_automatic_publish_rejects_legacy_artwork(self):
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = self.dashboard

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_publish(
                b"dashboard",
                only_if_owned=True,
            )

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_matching_hash_does_not_bypass_identity_check(self):
        image = b"unchanged dashboard"

        self.state.original = self.original
        self.state.owned_images.add(self.dashboard.content_id)
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata
        self.state.active_image = self.dashboard.content_id
        self.state.active_hash = sha256(image).hexdigest()

        self.run.side_effect = [self.dashboard, False]

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_publish(
                image,
                only_if_owned=True,
            )

        self.assertEqual(self.run.await_count, 2)
        self.storage.async_save.assert_not_awaited()

    async def test_restore_does_not_replace_legacy_artwork(self):
        self.state.original = self.original
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = self.dashboard

        await self.publisher.async_restore()

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_restore_does_not_replace_changed_identity(self):
        self.state.original = self.original
        self.state.owned_images.add(self.dashboard.content_id)
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [self.dashboard, False]

        await self.publisher.async_restore()

        self.assertEqual(self.run.await_count, 2)
        self.storage.async_save.assert_not_awaited()

    async def test_cleanup_continues_after_identity_mismatch(self):
        self.state.original = self.original
        self.state.owned_images.update({
            "MY_F0001",
            "MY_F0002",
            "MY_F0003",
        })
        self.state.image_metadata.update({
            content_id: self.metadata
            for content_id in self.state.owned_images
        })

        self.run.side_effect = [
            ArtworkVerificationError("Identity changed"),
            None,
        ]

        with self.assertLogs(
            "frame_dashboard.publisher",
            level="WARNING",
        ):
            await self.publisher._async_cleanup(
                self.state,
                keep="MY_F0003",
            )

        self.assertEqual(
            self.state.owned_images,
            {"MY_F0001", "MY_F0003"},
        )
        self.assertEqual(
            set(self.state.image_metadata),
            {"MY_F0001", "MY_F0003"},
        )
        self.assertEqual(self.run.await_count, 2)

    async def test_initial_publication(self):
        image = b"first dashboard"

        self.run.side_effect = [
            self.original,
            UploadedArtwork(self.dashboard.content_id, self.metadata),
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

        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [
            self.dashboard,
            True,
            UploadedArtwork(self.new_dashboard.content_id, self.metadata),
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
        self.assertEqual(self.run.await_count, 5)

    async def test_cleanup_leaves_legacy_artwork_on_tv(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(self.dashboard.content_id)

        self.run.side_effect = [
            self.dashboard,
            UploadedArtwork(
                self.new_dashboard.content_id,
                self.metadata,
            ),
            self.new_dashboard,
        ]

        await self.publisher.async_publish(
            b"updated dashboard",
        )

        self.assertEqual(self.run.await_count, 3)
        self.assertIn(
            self.dashboard.content_id,
            self.state.owned_images,
        )
        self.assertNotIn(
            self.dashboard.content_id,
            self.state.image_metadata,
        )
        self.assertEqual(
            self.state.image_metadata,
            {self.new_dashboard.content_id: self.metadata},
        )

    async def test_cleanup_removes_verified_metadata(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(self.dashboard.content_id)
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [
            self.dashboard,
            True,
            UploadedArtwork(
                self.new_dashboard.content_id,
                self.metadata,
            ),
            self.new_dashboard,
            None,
        ]

        await self.publisher.async_publish(b"updated dashboard")

        self.assertEqual(
            self.state.image_metadata,
            {self.new_dashboard.content_id: self.metadata},
        )

    async def test_verification_failure_prevents_selection(self):
        self.run.side_effect = [
            self.original,
            ArtworkVerificationError("Metadata mismatch"),
        ]

        with self.assertRaises(ArtworkVerificationError):
            await self.publisher.async_publish(b"dashboard")

        self.assertEqual(self.run.await_count, 2)
        self.assertFalse(self.state.owned_images)
        self.assertFalse(self.state.image_metadata)
        self.assertIsNone(self.state.active_image)

    async def test_restore_original(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(
            self.dashboard.content_id
        )

        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [
            self.dashboard,
            True,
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

    @staticmethod
    def jpeg():
        buffer = BytesIO()
        Image.new("RGB", (384, 216)).save(buffer, format="JPEG")
        return buffer.getvalue()

    def prepare_upload(self, existing=None, changes=None):
        self.art.upload.return_value = "MY_F0001"

        def inventory():
            if not self.art.upload.called:
                return existing or []

            metadata = {
                "content_id": "MY_F0001",
                "category_id": "MY-C0002",
                "image_date": self.art.upload.call_args.kwargs["date"],
                "width": 384,
                "height": 216,
                "content_type": "mobile",
            }

            metadata.update(changes or {})
            return [metadata]

        self.art.available.side_effect = inventory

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
        self.prepare_upload()
        self.art.close.side_effect = OSError("Close failed")

        with (
            self.assertLogs("frame_dashboard.art_client", level="WARNING"),
            ArtClient("test-tv") as client,
        ):
            uploaded = client.upload(self.jpeg())

        self.assertEqual(uploaded.content_id, "MY_F0001")

    def test_verified_upload(self):
        self.prepare_upload()

        with ArtClient("test-tv") as client:
            uploaded = client.upload(self.jpeg())

        self.assertEqual(uploaded.content_id, "MY_F0001")
        self.assertEqual(uploaded.metadata.width, 384)
        self.assertEqual(uploaded.metadata.height, 216)
        self.assertEqual(
            uploaded.metadata.image_date,
            self.art.upload.call_args.kwargs["date"],
        )

    def test_upload_rejects_existing_id(self):
        self.prepare_upload(
            existing=[{"content_id": "MY_F0001"}],
        )

        with (
            ArtClient("test-tv") as client,
            self.assertRaises(ArtworkVerificationError),
        ):
            client.upload(self.jpeg())

        self.art.delete.assert_not_called()
        self.art.select_image.assert_not_called()

    def test_upload_rejects_metadata_mismatch(self):
        for changes in (
            {"image_date": "wrong-date"},
            {"width": 999},
            {"height": 999},
            {"content_type": "unknown"},
            {"image_date": None},
        ):
            with self.subTest(changes=changes):
                self.art.reset_mock()
                self.prepare_upload(changes=changes)

                with (
                    ArtClient("test-tv") as client,
                    self.assertRaises(ArtworkVerificationError),
                ):
                    client.upload(self.jpeg())

                self.art.delete.assert_not_called()
                self.art.select_image.assert_not_called()

    def test_upload_rejects_missing_metadata(self):
        self.art.available.return_value = []
        self.art.upload.return_value = "MY_F0001"

        with (
            ArtClient("test-tv") as client,
            self.assertRaises(ArtworkVerificationError),
        ):
            client.upload(self.jpeg())

    def test_metadata_accepts_multiple_categories(self):
        item = {
            "content_id": "MY_F0001",
            "image_date": "2026:12:24 21:45:12",
            "width": 384,
            "height": 216,
            "content_type": "mobile",
        }

        self.art.available.return_value = [
            dict(item, category_id="MY-C0002"),
            dict(item, category_id="MY-C0008"),
        ]

        with ArtClient("test-tv") as client:
            metadata = client.metadata("MY_F0001")

        self.assertEqual(metadata.width, 384)

    def test_metadata_rejects_conflicting_categories(self):
        item = {
            "content_id": "MY_F0001",
            "image_date": "2026:12:24 21:45:12",
            "width": 384,
            "height": 216,
            "content_type": "mobile",
        }

        self.art.available.return_value = [
            dict(item, category_id="MY-C0002"),
            dict(item, category_id="MY-C0008", width=999),
        ]

        with (
            ArtClient("test-tv") as client,
            self.assertRaises(ArtworkVerificationError),
        ):
            client.metadata("MY_F0001")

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


class ArtworkDeletionTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("frame_dashboard.publisher.ArtClient")
        self.factory = patcher.start()
        self.addCleanup(patcher.stop)

        self.client = (
            self.factory.return_value.__enter__.return_value
        )

        self.metadata = ArtworkMetadata(
            image_date="2026:12:24 21:45:12",
            width=3840,
            height=2160,
            content_type="mobile",
        )

        self.client.current.return_value = Artwork("CURRENT")
        self.client.metadata.return_value = self.metadata

    def delete(self):
        _delete(
            "test-tv",
            "MY_F0001",
            "CURRENT",
            self.metadata,
        )

    def test_matching_metadata_allows_deletion(self):
        self.delete()

        self.client.metadata.assert_called_once_with("MY_F0001")
        self.client.delete.assert_called_once_with("MY_F0001")

    def test_changed_metadata_prevents_deletion(self):
        self.client.metadata.return_value = ArtworkMetadata(
            image_date="2026:12:24 22:00:00",
            width=3840,
            height=2160,
            content_type="mobile",
        )

        with self.assertRaises(ArtworkVerificationError):
            self.delete()

        self.client.delete.assert_not_called()

    def test_missing_artwork_does_not_trigger_deletion(self):
        self.client.metadata.return_value = None

        self.delete()

        self.client.delete.assert_not_called()

    def test_metadata_failure_prevents_deletion(self):
        self.client.metadata.side_effect = (
            exceptions.ConnectionFailure("Connection lost")
        )

        with self.assertRaises(exceptions.ConnectionFailure):
            self.delete()

        self.client.delete.assert_not_called()

    def test_changed_current_artwork_prevents_deletion(self):
        self.client.current.return_value = Artwork("OTHER")

        with self.assertRaises(HomeAssistantError):
            self.delete()

        self.client.metadata.assert_not_called()
        self.client.delete.assert_not_called()

    def test_selection_change_during_verification_prevents_deletion(self):
        self.client.current.side_effect = [
            Artwork("CURRENT"),
            Artwork("MY_F0001"),
        ]

        with self.assertRaises(HomeAssistantError):
            self.delete()

        self.client.delete.assert_not_called()


class ArtworkSelectionTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("frame_dashboard.publisher.ArtClient")
        self.factory = patcher.start()
        self.addCleanup(patcher.stop)

        self.client = (
            self.factory.return_value.__enter__.return_value
        )

        self.current = Artwork("CURRENT")
        self.target = Artwork("TARGET")

        self.metadata = ArtworkMetadata(
            image_date="2026:12:24 21:45:12",
            width=3840,
            height=2160,
            content_type="mobile",
        )

        self.client.current.return_value = self.current
        self.client.metadata.return_value = self.metadata

    def select(self):
        return _select(
            "test-tv",
            self.target,
            self.current,
            self.metadata,
            self.metadata,
        )

    def test_verified_selection(self):
        self.client.current.side_effect = [
            self.current,
            self.current,
            self.target,
        ]

        self.assertEqual(self.select(), self.target)
        self.client.select.assert_called_once_with(self.target)

    def test_manual_selection_before_upload(self):
        self.client.current.return_value = Artwork("OTHER")

        with self.assertRaises(ManualSelectionError):
            _upload("test-tv", b"dashboard", self.current)

        self.client.upload.assert_not_called()

    def test_manual_selection_before_select(self):
        self.client.current.return_value = Artwork("OTHER")

        with self.assertRaises(ManualSelectionError):
            self.select()

        self.client.select.assert_not_called()

    def test_current_identity_changed(self):
        self.client.metadata.return_value = None

        with self.assertRaises(ManualSelectionError):
            self.select()

        self.client.select.assert_not_called()

    def test_target_identity_changed(self):
        self.client.metadata.side_effect = [
            self.metadata,
            None,
        ]

        with self.assertRaises(ArtworkVerificationError):
            self.select()

        self.client.select.assert_not_called()

    def test_manual_selection_during_verification(self):
        self.client.current.side_effect = [
            self.current,
            Artwork("OTHER"),
        ]

        with self.assertRaises(ManualSelectionError):
            self.select()

        self.client.select.assert_not_called()

    def test_metadata_connection_failure_prevents_selection(self):
        self.client.metadata.side_effect = (
            exceptions.ConnectionFailure("Connection lost")
        )

        with self.assertRaises(exceptions.ConnectionFailure):
            self.select()

        self.client.select.assert_not_called()

    def test_restore_does_not_require_original_metadata(self):
        self.client.current.side_effect = [
            self.current,
            self.current,
            self.target,
        ]

        selected = _select(
            "test-tv",
            self.target,
            self.current,
            self.metadata,
        )

        self.assertEqual(selected, self.target)
        self.client.metadata.assert_called_once_with(
            self.current.content_id
        )
        self.client.select.assert_called_once_with(self.target)


if __name__ == "__main__":
    unittest.main()
