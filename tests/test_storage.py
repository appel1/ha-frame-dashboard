"""Tests for persistent artwork ownership."""

import asyncio
import json
import sys
import tempfile
import types
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.exceptions import HomeAssistantError

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.art_client import Artwork, ArtworkMetadata
from frame_dashboard.storage import (
    PublicationPhase,
    PublicationState,
    PublicationStorage,
    PublicationTransaction,
)


class StorageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = AsyncMock()

        patcher = patch(
            "frame_dashboard.storage.Store",
            return_value=self.store,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.store.path = str(Path(directory.name) / "publication.json")
        self.store.key = "frame_dashboard.test-entry"
        self.store.version = 1
        self.store.minor_version = 1
        self.store.async_save.side_effect = self._write_storage

        self.hass = Mock()
        self.hass.async_add_executor_job = AsyncMock(
            side_effect=asyncio.to_thread,
        )

        self.storage = PublicationStorage(
            self.hass,
            "test-entry",
        )

        self.original = Artwork("ORIGINAL", "ARTSTORE")

        self.metadata = ArtworkMetadata(
            image_date="2026:12:24 21:45:12",
            width=3840,
            height=2160,
            content_type="mobile",
        )

    async def _write_storage(self, data):
        Path(self.store.path).write_text(
            json.dumps({
                "key": self.store.key,
                "version": self.store.version,
                "minor_version": self.store.minor_version,
                "data": data,
            }),
            encoding="utf-8",
        )

    async def test_missing_storage_file_rejects_save(self):
        self.store.async_save.side_effect = None

        with self.assertRaises(HomeAssistantError):
            await self.storage.async_save(
                PublicationState(upload_pending=True)
            )

    async def test_stale_storage_file_rejects_save(self):
        await self.storage.async_save(PublicationState())
        self.store.async_save.side_effect = None

        with self.assertRaises(HomeAssistantError):
            await self.storage.async_save(
                PublicationState(upload_pending=True)
            )

    async def test_corrupt_storage_file_rejects_save(self):
        Path(self.store.path).write_text("{", encoding="utf-8")
        self.store.async_save.side_effect = None

        with self.assertRaises(HomeAssistantError):
            await self.storage.async_save(PublicationState())

    async def test_invalid_storage_header_rejects_save(self):
        for field, value in (
            ("key", "wrong-key"),
            ("version", 99),
            ("minor_version", 99),
        ):
            with self.subTest(field=field):
                self.store.async_save.side_effect = self._write_storage
                await self.storage.async_save(PublicationState())

                path = Path(self.store.path)
                stored = json.loads(path.read_text(encoding="utf-8"))
                stored[field] = value
                path.write_text(json.dumps(stored), encoding="utf-8")

                self.store.async_save.side_effect = None

                with self.assertRaises(HomeAssistantError):
                    await self.storage.async_save(PublicationState())

    async def test_empty_storage(self):
        self.store.async_load.return_value = None

        state = await self.storage.async_load()

        self.assertEqual(state, PublicationState())

    async def test_legacy_storage_preserves_unverified_ids(self):
        self.store.async_load.return_value = {
            "original": asdict(self.original),
            "owned_images": ["MY_F0001"],
            "active_image": "MY_F0001",
            "active_hash": "old-hash",
        }

        state = await self.storage.async_load()

        self.assertEqual(state.original, self.original)
        self.assertEqual(state.owned_images, {"MY_F0001"})
        self.assertEqual(state.active_image, "MY_F0001")
        self.assertEqual(state.active_hash, "old-hash")
        self.assertEqual(state.image_metadata, {})
        self.assertFalse(state.upload_pending)

    async def test_load_verified_metadata(self):
        self.store.async_load.return_value = {
            "owned_images": ["MY_F0001", "MY_F0002"],
            "image_metadata": {
                "MY_F0002": asdict(self.metadata),
            },
        }

        state = await self.storage.async_load()

        self.assertEqual(
            state.image_metadata,
            {"MY_F0002": self.metadata},
        )

        self.assertNotIn(
            "MY_F0001",
            state.image_metadata,
        )

    async def test_save_verified_metadata(self):
        state = PublicationState(
            original=self.original,
            owned_images={"MY_F0001", "MY_F0002"},
            active_image="MY_F0002",
            active_hash="test-hash",
            image_metadata={
                "MY_F0002": self.metadata,
            },
        )

        await self.storage.async_save(state)

        self.store.async_save.assert_awaited_once_with({
            "original": asdict(self.original),
            "owned_images": ["MY_F0001", "MY_F0002"],
            "active_image": "MY_F0002",
            "active_hash": "test-hash",
            "upload_pending": False,
            "transactions": [],
            "image_metadata": {
                "MY_F0002": asdict(self.metadata),
            },
        })

    async def test_roundtrip(self):
        original_state = PublicationState(
            original=self.original,
            owned_images={"MY_F0001", "MY_F0002"},
            active_image="MY_F0002",
            active_hash="test-hash",
            image_metadata={
                "MY_F0002": self.metadata,
            },
        )

        await self.storage.async_save(original_state)

        self.store.async_load.return_value = (
            self.store.async_save.call_args.args[0]
        )

        loaded_state = await self.storage.async_load()

        self.assertEqual(loaded_state, original_state)

    async def test_pending_upload_survives_roundtrip(self):
        state = PublicationState(upload_pending=True)

        await self.storage.async_save(state)

        self.store.async_load.return_value = (
            self.store.async_save.call_args.args[0]
        )

        loaded = await self.storage.async_load()

        self.assertTrue(loaded.upload_pending)

    def _transaction(self, **changes):
        transaction = PublicationTransaction(
            transaction_id="transaction-1",
            created_at="2026-12-27T14:00:00+00:00",
            image_hash="test-hash",
            expected_metadata=self.metadata,
            existing_ids=("MY_F0001", "MY_F0002"),
            previous_artwork=self.original,
        )
        return replace(transaction, **changes)

    async def test_transaction_roundtrip(self):
        for phase in PublicationPhase:
            with self.subTest(phase=phase):
                transaction = self._transaction(
                    phase=phase,
                    content_id="MY_F0003",
                )
                state = PublicationState(
                    transactions=[transaction],
                )

                await self.storage.async_save(state)

                self.store.async_load.return_value = json.loads(
                    Path(self.store.path).read_text(
                        encoding="utf-8"
                    )
                )["data"]

                loaded = await self.storage.async_load()

                self.assertEqual(loaded, state)

    async def test_legacy_storage_has_empty_journal(self):
        self.store.async_load.return_value = {
            "upload_pending": True,
        }

        state = await self.storage.async_load()

        self.assertEqual(state.transactions, [])
        self.assertTrue(state.upload_pending)

    async def test_invalid_transaction_phase_rejects_load(self):
        data = self._transaction().to_dict()
        data["phase"] = "unknown"

        self.store.async_load.return_value = {
            "transactions": [data],
        }

        with self.assertRaises(ValueError):
            await self.storage.async_load()

    async def test_prune_transactions(self):
        pending = self._transaction(
            transaction_id="pending",
            phase=PublicationPhase.UPLOADING,
        )

        finished = [
            self._transaction(
                transaction_id=f"finished-{index}",
                phase=(
                    PublicationPhase.COMPLETED
                    if index % 2 == 0
                    else PublicationPhase.ABANDONED
                ),
            )
            for index in range(15)
        ]

        state = PublicationState(
            transactions=[pending, *finished],
        )

        state.prune_transactions()

        self.assertEqual(
            state.transactions,
            [pending, *finished[-10:]],
        )

    async def test_transactions_are_not_shared_between_states(self):
        first = PublicationState()
        second = PublicationState()

        first.transactions.append(self._transaction())

        self.assertEqual(second.transactions, [])

    async def test_metadata_is_not_shared_between_states(self):
        first = PublicationState()
        second = PublicationState()

        first.image_metadata["MY_F0001"] = self.metadata

        self.assertEqual(second.image_metadata, {})


if __name__ == "__main__":
    unittest.main()
