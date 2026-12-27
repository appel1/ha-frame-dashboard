"""Tests for safe dashboard publication."""

import sys
import types
import unittest
from dataclasses import replace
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
    PreparedUpload,
    UploadedArtwork,
)
from frame_dashboard.publisher import (
    ManualSelectionError,
    Publisher,
    TVUnavailableError,
    _current,
    _delete,
    _recovery_snapshot,
    _select,
)
from frame_dashboard.storage import (
    PublicationPhase,
    PublicationState,
    PublicationTransaction,
)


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

        patcher = patch("frame_dashboard.publisher.ArtSession")
        self.addCleanup(patcher.stop)
        self.session = patcher.start().return_value.__aenter__.return_value

    def mock_publication(
        self, current, uploaded, *following, verification_error=None
    ):
        self.run.side_effect = [current, *following]
        self.prepared = PreparedUpload(
            self.metadata,
            tuple(sorted({current[0].content_id, *self.state.owned_images})),
        )
        operations = [self.prepared, True]
        if isinstance(uploaded, BaseException):
            operations.append(uploaded)
        else:
            operations.extend((
                uploaded.content_id,
                verification_error if verification_error is not None else uploaded,
            ))
        self.session.run.side_effect = operations

    def pending_transaction(self, phase, *, content_id=None, registered=False):
        self.state.original = self.original
        self.state.upload_pending = phase != PublicationPhase.PREPARED
        transaction = PublicationTransaction(
            transaction_id="test-transaction",
            created_at="2026-12-27T14:00:00+00:00",
            image_hash=sha256(b"dashboard").hexdigest(),
            expected_metadata=self.metadata,
            existing_ids=(self.original.content_id,),
            previous_artwork=self.original,
            phase=phase,
            content_id=content_id,
        )
        self.state.transactions = [transaction]
        if registered:
            self.state.owned_images.add(content_id)
            self.state.image_metadata[content_id] = self.metadata
        return transaction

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

    async def test_storage_failure_stops_publication(self):
        prepare = ["prepare_upload"]
        upload = [
            *prepare, "verify_upload_context", "transfer_prepared"
        ]
        verified = [*upload, "verify_prepared_upload"]
        for failed_save, expected_executor, expected_session in (
            (1, [_current], []),
            (2, [_current], prepare),
            (3, [_current], prepare),
            (4, [_current], upload),
            (5, [_current], verified),
            (6, [_current], verified),
            (7, [_current, _select], verified),
        ):
            with self.subTest(failed_save=failed_save):
                self.state = PublicationState()
                self.storage.reset_mock()
                self.storage.async_load.return_value = self.state
                self.storage.async_save.side_effect = [
                    *([None] * (failed_save - 1)),
                    HomeAssistantError("Storage write failed"),
                ]

                self.run.reset_mock()
                self.session.run.reset_mock()
                self.mock_publication(
                    (self.original, False),
                    UploadedArtwork(
                        self.dashboard.content_id,
                        self.metadata,
                    ),
                    self.dashboard,
                )

                with self.assertRaisesRegex(
                    HomeAssistantError,
                    "Storage write failed",
                ):
                    await self.publisher.async_publish(b"dashboard")

                self.assertEqual(
                    [call.args[0] for call in self.run.await_args_list],
                    expected_executor,
                )
                self.assertEqual(
                    [call.args[0] for call in self.session.run.await_args_list],
                    expected_session,
                )

    async def test_failed_selection_preserves_uploaded_image(self):
        self.mock_publication(
            (self.original, False),
            UploadedArtwork(self.dashboard.content_id, self.metadata),
            exceptions.ConnectionFailure("Connection lost"),
        )

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(b"dashboard")

        self.assertEqual(self.run.await_count, 2)
        self.assertIsNone(self.state.active_image)
        self.assertTrue(self.state.upload_pending)
        self.assertEqual(
            self.state.transactions[-1].phase, PublicationPhase.SELECTING
        )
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

        self.mock_publication(
            (self.dashboard, True),
            UploadedArtwork(self.new_dashboard.content_id, self.metadata),
            self.new_dashboard,
            exceptions.ConnectionFailure("Connection lost"),
        )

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
        self.run.return_value = (self.original, False)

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

        self.run.side_effect = [(self.dashboard, True)]

        await self.publisher.async_check_ready(
            only_if_owned=True,
        )

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_manual_selection_is_respected(self):
        self.run.return_value = (self.original, False)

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

        self.run.side_effect = [(self.dashboard, True)]

        await self.publisher.async_publish(
            image,
            only_if_owned=True,
        )

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_readiness_rejects_legacy_artwork(self):
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = (self.dashboard, False)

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

        self.run.side_effect = [(self.dashboard, False)]

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_check_ready(
                only_if_owned=True,
            )

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_automatic_publish_rejects_legacy_artwork(self):
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = (self.dashboard, False)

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

        self.run.side_effect = [(self.dashboard, False)]

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_publish(
                image,
                only_if_owned=True,
            )

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_restore_does_not_replace_legacy_artwork(self):
        self.state.original = self.original
        self.state.owned_images.add(self.dashboard.content_id)
        self.run.return_value = (self.dashboard, False)

        await self.publisher.async_restore()

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

    async def test_restore_does_not_replace_changed_identity(self):
        self.state.original = self.original
        self.state.owned_images.add(self.dashboard.content_id)
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        self.run.side_effect = [(self.dashboard, False)]

        await self.publisher.async_restore()

        self.assertEqual(self.run.await_count, 1)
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

    async def test_upload_limit_blocks_publication(self):
        self.state.original = self.original
        self.state.owned_images.update(
            f"MY_F{i:04d}" for i in range(1, 6)
        )
        self.state.image_metadata.update({
            content_id: self.metadata
            for content_id in self.state.owned_images
        })

        self.run.return_value = (self.dashboard, True)

        with patch.object(
            self.publisher,
            "_async_cleanup",
            new_callable=AsyncMock,
        ) as cleanup, self.assertRaisesRegex(
            HomeAssistantError,
            "artwork limit reached",
        ):
            await self.publisher.async_publish(b"dashboard")

        cleanup.assert_awaited_once()
        self.run.assert_awaited_once()
        self.assertEqual(len(self.state.image_metadata), 5)

    async def test_upload_limit_allows_publication_after_cleanup(self):
        self.state.original = self.original
        self.state.owned_images.update(
            f"MY_F{i:04d}" for i in range(1, 6)
        )
        self.state.image_metadata.update({
            content_id: self.metadata
            for content_id in self.state.owned_images
        })

        async def cleanup(state, keep):
            state.owned_images.discard("MY_F0005")
            state.image_metadata.pop("MY_F0005", None)

        self.mock_publication(
            (self.dashboard, True),
            UploadedArtwork("MY_F0006", self.metadata),
            Artwork("MY_F0006"),
        )

        with patch.object(
            self.publisher,
            "_async_cleanup",
            side_effect=cleanup,
        ):
            await self.publisher.async_publish(b"dashboard")

        self.assertEqual(self.state.active_image, "MY_F0006")
        self.assertEqual(len(self.state.image_metadata), 5)

    async def test_legacy_images_do_not_count_towards_limit(self):
        self.state.owned_images.update(
            f"LEGACY_{i}" for i in range(10)
        )

        self.mock_publication(
            (self.original, False),
            UploadedArtwork(
                self.dashboard.content_id,
                self.metadata,
            ),
            self.dashboard,
        )

        await self.publisher.async_publish(b"dashboard")

        self.assertEqual(len(self.state.image_metadata), 1)
        self.assertEqual(len(self.state.owned_images), 11)

    async def test_pending_upload_blocks_new_upload(self):
        self.state.upload_pending = True
        self.run.return_value = (self.original, False)

        with self.assertRaisesRegex(
            HomeAssistantError,
            "uncertain outcome",
        ):
            await self.publisher.async_publish(b"dashboard")

        self.run.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()

    async def test_upload_failure_preserves_pending_flag(self):
        self.mock_publication(
            (self.original, False),
            OSError("Connection lost"),
        )

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(b"dashboard")

        self.assertTrue(self.state.upload_pending)

    async def test_verification_failure_preserves_pending_flag(self):
        self.mock_publication(
            (self.original, False),
            UploadedArtwork(self.dashboard.content_id, self.metadata),
            verification_error=ArtworkVerificationError("Metadata mismatch"),
        )

        with self.assertRaises(ArtworkVerificationError):
            await self.publisher.async_publish(b"dashboard")

        self.assertTrue(self.state.upload_pending)
        transaction = self.state.transactions[-1]
        self.assertEqual(transaction.phase, PublicationPhase.UPLOADING)
        self.assertEqual(transaction.content_id, self.dashboard.content_id)
        self.assertFalse(self.state.owned_images)

    async def test_successful_upload_clears_pending_flag(self):
        self.mock_publication(
            (self.original, False),
            UploadedArtwork(
                self.dashboard.content_id,
                self.metadata,
            ),
            self.dashboard,
        )

        await self.publisher.async_publish(b"dashboard")

        self.assertFalse(self.state.upload_pending)
        self.assertIn(
            self.dashboard.content_id,
            self.state.image_metadata,
        )

    async def test_pending_flag_is_saved_before_upload(self):
        saved = []

        async def save(state):
            if state.transactions:
                saved.append((
                    state.transactions[-1].phase, state.upload_pending
                ))

        self.storage.async_save.side_effect = save
        self.run.return_value = (self.original, False)

        async def execute(operation, *args):
            if operation == "prepare_upload":
                return PreparedUpload(
                    self.metadata, (self.original.content_id,)
                )
            if operation == "verify_upload_context":
                return True
            if operation == "transfer_prepared":
                self.assertEqual(
                    saved,
                    [
                        (PublicationPhase.PREPARED, False),
                        (PublicationPhase.UPLOADING, True),
                    ],
                )
                raise OSError("Connection lost")

            self.fail("Unexpected session operation")

        self.session.run.side_effect = execute

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(b"dashboard")

        self.assertTrue(self.state.upload_pending)
        self.assertEqual(
            self.state.transactions[-1].phase, PublicationPhase.UPLOADING
        )

    async def test_preparation_failure_does_not_lock_upload(self):
        self.run.return_value = (self.original, False)
        self.session.run.side_effect = OSError("Connection lost")

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(b"dashboard")

        self.assertFalse(self.state.upload_pending)
        self.assertEqual(self.state.transactions, [])
        self.session.run.assert_awaited_once_with(
            "prepare_upload", b"dashboard"
        )

    async def test_changed_context_abandons_before_upload(self):
        self.run.return_value = (self.original, False)
        self.session.run.side_effect = [
            PreparedUpload(
                self.metadata, (self.original.content_id,)
            ),
            False,
        ]

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_publish(b"dashboard")

        self.assertFalse(await self.publisher.async_has_pending_upload())
        self.assertEqual(
            self.state.transactions[-1].phase, PublicationPhase.ABANDONED
        )
        self.assertEqual(
            [call.args[0] for call in self.session.run.await_args_list],
            ["prepare_upload", "verify_upload_context"],
        )

    async def test_recover_prepared_transaction(self):
        self.pending_transaction(PublicationPhase.PREPARED)
        self.run.return_value = (self.original, False)

        await self.publisher.async_check_ready()

        self.assertEqual(
            self.state.transactions[0].phase, PublicationPhase.ABANDONED
        )
        self.assertFalse(await self.publisher.async_has_pending_upload())
        self.run.assert_awaited_once_with(_current, "test-tv", None)
        self.session.run.assert_not_awaited()

    async def test_legacy_pending_blocks_preflight(self):
        self.state.upload_pending = True

        with self.assertRaisesRegex(HomeAssistantError, "uncertain outcome"):
            await self.publisher.async_check_ready(only_if_owned=True)

        self.run.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()

    async def test_unknown_upload_id_remains_pending(self):
        transaction = self.pending_transaction(PublicationPhase.UPLOADING)

        with self.assertRaisesRegex(HomeAssistantError, "uncertain outcome"):
            await self.publisher.async_check_ready()

        self.assertEqual(self.state.transactions, [transaction])
        self.assertTrue(await self.publisher.async_has_pending_upload())
        self.run.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()
        self.session.run.assert_not_awaited()

    async def test_recover_returned_id_before_ownership_check(self):
        transaction = self.pending_transaction(
            PublicationPhase.UPLOADING, content_id=self.dashboard.content_id
        )
        self.run.side_effect = [
            (self.dashboard, self.metadata),
            (self.dashboard, True),
        ]

        await self.publisher.async_check_ready(only_if_owned=True)

        self.assertEqual(
            self.state.transactions[0].phase, PublicationPhase.COMPLETED
        )
        self.assertEqual(
            self.state.image_metadata, {self.dashboard.content_id: self.metadata}
        )
        self.assertEqual(self.state.owned_images, {self.dashboard.content_id})
        self.assertEqual(self.state.active_image, self.dashboard.content_id)
        self.assertEqual(self.state.active_hash, transaction.image_hash)
        self.assertFalse(self.state.upload_pending)
        self.assertEqual(
            [call.args[0] for call in self.run.await_args_list],
            [_recovery_snapshot, _current],
        )
        self.session.run.assert_not_awaited()

    async def test_recover_unselected_returned_id(self):
        self.pending_transaction(
            PublicationPhase.UPLOADING, content_id=self.dashboard.content_id
        )
        self.run.side_effect = [
            (self.original, self.metadata),
            (self.original, False),
        ]

        await self.publisher.async_check_ready()

        self.assertEqual(
            self.state.transactions[0].phase, PublicationPhase.ABANDONED
        )
        self.assertEqual(self.state.owned_images, {self.dashboard.content_id})
        self.assertFalse(self.state.upload_pending)
        self.assertIsNone(self.state.active_image)
        self.session.run.assert_not_awaited()

    async def test_returned_id_with_missing_metadata_stays_pending(self):
        transaction = self.pending_transaction(
            PublicationPhase.UPLOADING, content_id=self.dashboard.content_id
        )
        self.run.return_value = (self.original, None)

        with self.assertRaisesRegex(HomeAssistantError, "uncertain outcome"):
            await self.publisher.async_check_ready()

        self.assertEqual(self.state.transactions, [transaction])
        self.assertTrue(self.state.upload_pending)
        self.assertFalse(self.state.owned_images)
        self.storage.async_save.assert_not_awaited()

    async def test_returned_id_with_changed_metadata_stays_pending(self):
        transaction = self.pending_transaction(
            PublicationPhase.UPLOADING, content_id=self.dashboard.content_id
        )
        self.run.return_value = (
            self.dashboard, replace(self.metadata, image_date="different")
        )

        with self.assertRaisesRegex(HomeAssistantError, "uncertain outcome"):
            await self.publisher.async_check_ready()

        self.assertEqual(self.state.transactions, [transaction])
        self.assertTrue(self.state.upload_pending)
        self.assertFalse(self.state.owned_images)
        self.storage.async_save.assert_not_awaited()

    async def test_recovery_preserves_manual_selection(self):
        self.pending_transaction(
            PublicationPhase.UPLOADED,
            content_id=self.dashboard.content_id,
            registered=True,
        )
        other = Artwork("OTHER")
        self.run.side_effect = [
            (other, self.metadata),
            (other, False),
        ]

        with self.assertRaises(ManualSelectionError):
            await self.publisher.async_check_ready(only_if_owned=True)

        self.assertEqual(
            self.state.transactions[0].phase, PublicationPhase.ABANDONED
        )
        self.assertFalse(self.state.upload_pending)
        self.assertEqual(self.state.owned_images, {self.dashboard.content_id})
        self.assertIsNone(self.state.active_image)
        self.assertEqual(
            [call.args[0] for call in self.run.await_args_list],
            [_recovery_snapshot, _current],
        )
        self.session.run.assert_not_awaited()

    async def test_recover_selection_without_reuploading(self):
        self.pending_transaction(
            PublicationPhase.SELECTING,
            content_id=self.dashboard.content_id,
            registered=True,
        )
        self.run.side_effect = [
            (self.dashboard, self.metadata),
            (self.dashboard, True),
        ]

        await self.publisher.async_publish(
            b"dashboard", only_if_owned=True
        )

        self.assertEqual(
            self.state.transactions[0].phase, PublicationPhase.COMPLETED
        )
        self.assertFalse(self.state.upload_pending)
        self.assertEqual(
            [call.args[0] for call in self.run.await_args_list],
            [_recovery_snapshot, _current],
        )
        self.session.run.assert_not_awaited()

    async def test_recover_verified_image_removed_from_tv(self):
        self.pending_transaction(
            PublicationPhase.SELECTING,
            content_id=self.dashboard.content_id,
            registered=True,
        )
        self.run.side_effect = [
            (self.original, None),
            (self.original, False),
        ]

        await self.publisher.async_check_ready()

        self.assertEqual(
            self.state.transactions[0].phase, PublicationPhase.ABANDONED
        )
        self.assertFalse(self.state.upload_pending)
        self.session.run.assert_not_awaited()

    async def test_restore_recovers_verified_selection_first(self):
        self.pending_transaction(
            PublicationPhase.SELECTING,
            content_id=self.dashboard.content_id,
            registered=True,
        )
        self.run.side_effect = [
            (self.dashboard, self.metadata),
            (self.dashboard, True),
            self.original,
            None,
        ]

        await self.publisher.async_restore()

        self.assertFalse(self.state.upload_pending)
        self.assertIsNone(self.state.active_image)
        self.assertIsNone(self.state.original)
        self.assertFalse(self.state.owned_images)
        self.assertEqual(
            [call.args[0] for call in self.run.await_args_list],
            [_recovery_snapshot, _current, _select, _delete],
        )

    async def test_recovery_connection_failure_keeps_transaction(self):
        transaction = self.pending_transaction(
            PublicationPhase.SELECTING,
            content_id=self.dashboard.content_id,
            registered=True,
        )
        self.run.side_effect = OSError("TV offline")

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_check_ready()

        self.assertEqual(self.state.transactions, [transaction])
        self.assertTrue(self.state.upload_pending)
        self.storage.async_save.assert_not_awaited()

    async def test_recovery_rejects_existing_id(self):
        transaction = self.pending_transaction(
            PublicationPhase.UPLOADING, content_id=self.original.content_id
        )

        with self.assertRaisesRegex(HomeAssistantError, "uncertain outcome"):
            await self.publisher.async_check_ready()

        self.assertEqual(self.state.transactions, [transaction])
        self.run.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()

    async def test_multiple_unfinished_transactions_remain_pending(self):
        transaction = self.pending_transaction(PublicationPhase.PREPARED)
        self.state.transactions.append(
            replace(transaction, transaction_id="second")
        )

        with self.assertRaisesRegex(HomeAssistantError, "uncertain outcome"):
            await self.publisher.async_check_ready()

        self.assertTrue(await self.publisher.async_has_pending_upload())
        self.run.assert_not_awaited()
        self.storage.async_save.assert_not_awaited()

    async def test_acknowledge_pending_upload(self):
        self.state.upload_pending = True
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.active_hash = "test-hash"
        self.state.owned_images.add(self.dashboard.content_id)
        self.state.image_metadata[
            self.dashboard.content_id
        ] = self.metadata

        await self.publisher.async_acknowledge_pending_upload()

        self.assertFalse(self.state.upload_pending)
        self.assertEqual(self.state.original, self.original)
        self.assertEqual(
            self.state.active_image,
            self.dashboard.content_id,
        )
        self.assertEqual(self.state.active_hash, "test-hash")
        self.assertEqual(
            self.state.owned_images,
            {self.dashboard.content_id},
        )
        self.assertEqual(
            self.state.image_metadata,
            {self.dashboard.content_id: self.metadata},
        )

        self.storage.async_save.assert_awaited_once()
        self.run.assert_not_awaited()

    async def test_acknowledge_unfinished_transaction_preserves_ownership(self):
        self.mock_publication(
            (self.original, False),
            UploadedArtwork(self.dashboard.content_id, self.metadata),
            OSError("Connection lost"),
        )

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(b"dashboard")

        self.assertTrue(await self.publisher.async_has_pending_upload())
        await self.publisher.async_acknowledge_pending_upload()

        self.assertFalse(await self.publisher.async_has_pending_upload())
        self.assertEqual(
            self.state.transactions[-1].phase, PublicationPhase.ABANDONED
        )
        self.assertEqual(
            self.state.image_metadata,
            {self.dashboard.content_id: self.metadata},
        )

    async def test_acknowledge_without_pending_upload_is_noop(self):
        await self.publisher.async_acknowledge_pending_upload()

        self.storage.async_save.assert_not_awaited()
        self.run.assert_not_awaited()

    async def test_initial_publication(self):
        image = b"first dashboard"

        self.mock_publication(
            (self.original, False),
            UploadedArtwork(self.dashboard.content_id, self.metadata),
            self.dashboard,
        )

        phases = []
        returned_ids = []
        owned_at_save = []

        async def save(state):
            if state.transactions:
                phases.append(state.transactions[-1].phase)
                returned_ids.append(state.transactions[-1].content_id)
                owned_at_save.append(set(state.owned_images))

        self.storage.async_save.side_effect = save

        await self.publisher.async_publish(image)

        self.assertEqual(phases, [
            PublicationPhase.PREPARED,
            PublicationPhase.UPLOADING,
            PublicationPhase.UPLOADING,
            PublicationPhase.UPLOADED,
            PublicationPhase.SELECTING,
            PublicationPhase.COMPLETED,
        ])
        self.assertEqual(returned_ids[:3], [
            None, None, self.dashboard.content_id
        ])
        self.assertEqual(owned_at_save[:3], [set(), set(), set()])
        self.assertEqual(owned_at_save[3], {self.dashboard.content_id})
        self.assertFalse(self.state.upload_pending)
        transaction = self.state.transactions[-1]
        self.assertEqual(transaction.content_id, self.dashboard.content_id)
        self.assertEqual(transaction.image_hash, sha256(image).hexdigest())
        self.assertEqual(transaction.expected_metadata, self.metadata)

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

        self.mock_publication(
            (self.dashboard, True),
            UploadedArtwork(self.new_dashboard.content_id, self.metadata),
            self.new_dashboard,
            None,
        )

        await self.publisher.async_publish(
            b"updated dashboard",
            only_if_owned=True,
        )

        self.assertEqual(self.state.original, self.original)
        self.assertEqual(
            self.state.owned_images,
            {self.new_dashboard.content_id},
        )
        self.assertEqual(self.run.await_count, 3)

    async def test_cleanup_leaves_legacy_artwork_on_tv(self):
        self.state.original = self.original
        self.state.active_image = self.dashboard.content_id
        self.state.owned_images.add(self.dashboard.content_id)

        self.mock_publication(
            (self.dashboard, False),
            UploadedArtwork(
                self.new_dashboard.content_id,
                self.metadata,
            ),
            self.new_dashboard,
        )

        await self.publisher.async_publish(
            b"updated dashboard",
        )

        self.assertEqual(self.run.await_count, 2)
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

        self.mock_publication(
            (self.dashboard, True),
            UploadedArtwork(
                self.new_dashboard.content_id,
                self.metadata,
            ),
            self.new_dashboard,
            None,
        )

        await self.publisher.async_publish(b"updated dashboard")

        self.assertEqual(
            self.state.image_metadata,
            {self.new_dashboard.content_id: self.metadata},
        )

    async def test_verification_failure_prevents_selection(self):
        self.mock_publication(
            (self.original, False),
            UploadedArtwork(self.dashboard.content_id, self.metadata),
            verification_error=ArtworkVerificationError("Metadata mismatch"),
        )

        with self.assertRaises(ArtworkVerificationError):
            await self.publisher.async_publish(b"dashboard")

        self.assertEqual(self.run.await_count, 1)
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
            (self.dashboard, True),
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

        self.run.return_value = (Artwork("OTHER_ARTWORK"), False)

        await self.publisher.async_restore()

        self.assertEqual(self.run.await_count, 1)
        self.storage.async_save.assert_not_awaited()

    async def test_failed_upload_does_not_select_image(self):
        self.mock_publication(
            (self.original, False),
            OSError("Simulated connection failure"),
        )

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_publish(
                b"dashboard"
            )

        self.assertEqual(self.run.await_count, 1)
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

    def test_transfer_returns_id_before_metadata_verification(self):
        self.prepare_upload()
        image = self.jpeg()

        with ArtClient("test-tv") as client:
            prepared = client.prepare_upload(image)
            content_id = client.transfer_prepared(image, prepared)

            self.assertEqual(content_id, "MY_F0001")
            self.assertEqual(self.art.available.call_count, 1)
            uploaded = client.verify_prepared_upload(content_id, prepared)

        self.assertEqual(uploaded.metadata, prepared.metadata)
        self.assertEqual(self.art.available.call_count, 2)

    def test_upload_context_rejects_manual_selection(self):
        self.art.get_current.return_value = {"content_id": "OTHER"}
        self.art.available.return_value = []

        with ArtClient("test-tv") as client:
            prepared = client.prepare_upload(self.jpeg())
            self.assertFalse(
                client.verify_upload_context(prepared, Artwork("EXPECTED"))
            )

        self.art.upload.assert_not_called()

    def test_upload_context_rejects_inventory_change(self):
        self.art.get_current.return_value = {"content_id": "ORIGINAL"}
        self.art.available.side_effect = [
            [],
            [{"content_id": "NEW"}],
        ]

        with (
            ArtClient("test-tv") as client,
            self.assertRaisesRegex(
                ArtworkVerificationError, "inventory changed"
            ),
        ):
            prepared = client.prepare_upload(self.jpeg())
            client.verify_upload_context(prepared, Artwork("ORIGINAL"))

        self.art.upload.assert_not_called()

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

    def test_prepare_upload_does_not_modify_tv(self):
        self.art.available.return_value = [
            {"content_id": "MY_F0002"},
            {"content_id": "MY_F0001"},
            {"content_id": "MY_F0002"},
        ]

        with ArtClient("test-tv") as client:
            prepared = client.prepare_upload(self.jpeg())

        self.assertEqual(
            prepared.existing_ids,
            ("MY_F0001", "MY_F0002"),
        )
        self.assertEqual(prepared.metadata.width, 384)
        self.assertEqual(prepared.metadata.height, 216)
        self.assertEqual(prepared.metadata.content_type, "mobile")

        self.art.upload.assert_not_called()
        self.art.select_image.assert_not_called()
        self.art.delete.assert_not_called()

    def test_prepare_upload_rejects_non_jpeg(self):
        buffer = BytesIO()
        Image.new("RGB", (384, 216)).save(buffer, format="PNG")

        with (
            ArtClient("test-tv") as client,
            self.assertRaisesRegex(ValueError, "Expected a JPEG"),
        ):
            client.prepare_upload(buffer.getvalue())

        self.art.upload.assert_not_called()

    def test_prepared_upload_preserves_metadata(self):
        self.prepare_upload()
        image = self.jpeg()

        with ArtClient("test-tv") as client:
            prepared = client.prepare_upload(image)
            uploaded = client.upload_prepared(image, prepared)

        self.assertEqual(uploaded.metadata, prepared.metadata)
        self.assertEqual(
            self.art.upload.call_args.kwargs["date"],
            prepared.metadata.image_date,
        )
        self.assertEqual(self.art.available.call_count, 2)

    def test_prepared_upload_rechecks_art_mode(self):
        self.prepare_upload()
        image = self.jpeg()

        with ArtClient("test-tv") as client:
            prepared = client.prepare_upload(image)
            self.art.get_artmode.return_value = "off"

            with self.assertRaises(ArtModeError):
                client.upload_prepared(image, prepared)

        self.art.upload.assert_not_called()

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

        self.factory.metadata_from_inventory.side_effect = (
            ArtClient.metadata_from_inventory
        )

        self.inventory = [
            self.inventory_item(self.current.content_id),
            self.inventory_item(self.target.content_id),
        ]

        self.client.available.return_value = self.inventory

    def inventory_item(self, content_id):
        return {
            "content_id": content_id,
            "image_date": self.metadata.image_date,
            "width": self.metadata.width,
            "height": self.metadata.height,
            "content_type": self.metadata.content_type,
        }

    def select(self):
        return _select(
            "test-tv",
            self.target,
            self.current,
            self.metadata,
            self.metadata,
        )

    def test_recovery_snapshot_does_not_modify_tv(self):
        self.client.metadata.return_value = self.metadata

        result = _recovery_snapshot("test-tv", self.target.content_id)

        self.assertEqual(result, (self.current, self.metadata))
        self.client.metadata.assert_called_once_with(self.target.content_id)
        self.client.select.assert_not_called()
        self.client.delete.assert_not_called()

    def test_recovery_snapshot_rejects_changed_selection(self):
        self.client.metadata.return_value = self.metadata
        self.client.current.side_effect = [self.current, self.target]

        with self.assertRaises(ArtworkVerificationError):
            _recovery_snapshot("test-tv", self.target.content_id)

        self.client.select.assert_not_called()
        self.client.delete.assert_not_called()

    def test_verified_selection(self):
        self.client.current.side_effect = [
            self.current,
            self.current,
            self.target,
        ]

        self.assertEqual(self.select(), self.target)
        self.client.available.assert_called_once_with()
        self.client.select.assert_called_once_with(self.target)

    def test_manual_selection_before_select(self):
        self.client.current.return_value = Artwork("OTHER")

        with self.assertRaises(ManualSelectionError):
            self.select()

        self.client.select.assert_not_called()

    def test_current_identity_changed(self):
        self.client.available.return_value = [
            self.inventory_item(self.target.content_id),
        ]

        with self.assertRaises(ManualSelectionError):
            self.select()

        self.client.select.assert_not_called()

    def test_target_identity_changed(self):
        self.client.available.return_value = [
            self.inventory_item(self.current.content_id),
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
        self.client.available.side_effect = (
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
        self.client.available.assert_called_once_with()
        self.factory.metadata_from_inventory.assert_called_once_with(
            self.current.content_id,
            self.inventory,
        )
        self.client.select.assert_called_once_with(self.target)


class ArtworkOwnershipTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("frame_dashboard.publisher.ArtClient")
        self.factory = patcher.start()
        self.addCleanup(patcher.stop)

        self.client = (
            self.factory.return_value.__enter__.return_value
        )

        self.artwork = Artwork("MY_F0001")
        self.metadata = ArtworkMetadata(
            image_date="2026:12:24 21:45:12",
            width=3840,
            height=2160,
            content_type="mobile",
        )

        self.client.current.return_value = self.artwork
        self.client.metadata.return_value = self.metadata

    def test_verified_ownership_uses_one_connection(self):
        result = _current(
            "test-tv",
            {self.artwork.content_id: self.metadata},
        )

        self.assertEqual(result, (self.artwork, True))
        self.factory.assert_called_once_with("test-tv")
        self.client.metadata.assert_called_once_with(
            self.artwork.content_id
        )
        self.assertEqual(self.client.current.call_count, 2)

    def test_unknown_artwork_skips_inventory(self):
        result = _current("test-tv", {})

        self.assertEqual(result, (self.artwork, False))
        self.client.metadata.assert_not_called()
        self.client.current.assert_called_once_with()

    def test_read_without_ownership_check(self):
        result = _current("test-tv")

        self.assertEqual(result, (self.artwork, False))
        self.client.metadata.assert_not_called()

    def test_missing_metadata_is_not_owned(self):
        self.client.metadata.return_value = None

        result = _current(
            "test-tv",
            {self.artwork.content_id: self.metadata},
        )

        self.assertEqual(result, (self.artwork, False))

    def test_changed_metadata_is_not_owned(self):
        self.client.metadata.return_value = ArtworkMetadata(
            image_date="2026:12:24 22:00:00",
            width=3840,
            height=2160,
            content_type="mobile",
        )

        result = _current(
            "test-tv",
            {self.artwork.content_id: self.metadata},
        )

        self.assertEqual(result, (self.artwork, False))

    def test_manual_selection_during_verification(self):
        self.client.current.side_effect = [
            self.artwork,
            Artwork("OTHER"),
        ]

        with self.assertRaises(ManualSelectionError):
            _current(
                "test-tv",
                {self.artwork.content_id: self.metadata},
            )

    def test_connection_failure_is_not_unknown_ownership(self):
        self.client.metadata.side_effect = (
            exceptions.ConnectionFailure("Connection lost")
        )

        with self.assertRaises(exceptions.ConnectionFailure):
            _current(
                "test-tv",
                {self.artwork.content_id: self.metadata},
            )


if __name__ == "__main__":
    unittest.main()
