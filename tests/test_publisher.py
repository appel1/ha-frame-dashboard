"""Tests for safe dashboard publication."""

import sys
import types
import unittest
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.art_client import Artwork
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

        self.publisher = Publisher(
            AsyncMock(),
            "test-tv",
            self.storage,
        )

        self.run = AsyncMock()
        patcher = patch.object(
            self.publisher,
            "_run",
            self.run,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_readiness_check_handles_offline_tv(self):
        self.run.side_effect = OSError("Connection refused")

        with self.assertRaises(TVUnavailableError):
            await self.publisher.async_check_ready()

        self.run.assert_awaited_once()
        self.storage.async_save.assert_not_awaited()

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

        with self.assertRaises(OSError):
            await self.publisher.async_publish(
                b"dashboard"
            )

        self.assertEqual(self.run.await_count, 2)
        self.assertIsNone(self.state.active_image)
        self.assertFalse(self.state.owned_images)


if __name__ == "__main__":
    unittest.main()
