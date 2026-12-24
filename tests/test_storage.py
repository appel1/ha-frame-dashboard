"""Tests for persistent artwork ownership."""

import sys
import types
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.art_client import Artwork, ArtworkMetadata
from frame_dashboard.storage import PublicationState, PublicationStorage


class StorageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = AsyncMock()

        patcher = patch(
            "frame_dashboard.storage.Store",
            return_value=self.store,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.storage = PublicationStorage(
            Mock(),
            "test-entry",
        )

        self.original = Artwork("ORIGINAL", "ARTSTORE")

        self.metadata = ArtworkMetadata(
            image_date="2026:12:24 21:45:12",
            width=3840,
            height=2160,
            content_type="mobile",
        )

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

    async def test_metadata_is_not_shared_between_states(self):
        first = PublicationState()
        second = PublicationState()

        first.image_metadata["MY_F0001"] = self.metadata

        self.assertEqual(second.image_metadata, {})


if __name__ == "__main__":
    unittest.main()
