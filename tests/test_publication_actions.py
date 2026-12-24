"""Tests for publication action permissions."""

import sys
import tempfile
import types
import unittest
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

from frame_dashboard.const import DOMAIN
from frame_dashboard.publication_actions import (
    async_register_publication_actions,
)
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized


class PublicationActionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.hass = HomeAssistant(directory.name)
        self.controller = AsyncMock()
        self.entry = Mock(runtime_data=self.controller)

        async_register_publication_actions(
            self.hass,
            self.entry,
        )

    async def acknowledge(self, context):
        await self.hass.services.async_call(
            DOMAIN,
            "acknowledge_pending_upload",
            {},
            blocking=True,
            context=context,
        )

    async def test_non_admin_cannot_acknowledge(self):
        user = Mock(is_admin=False)
        auth = Mock()
        auth.async_get_user = AsyncMock(return_value=user)

        with (
            patch.object(self.hass, "auth", auth, create=True),
            self.assertRaises(Unauthorized),
        ):
            await self.acknowledge(Context(user_id="test-user"))

        self.controller.async_acknowledge_pending_upload.assert_not_awaited()

    async def test_admin_can_acknowledge(self):
        user = Mock(is_admin=True)
        auth = Mock()
        auth.async_get_user = AsyncMock(return_value=user)

        with patch.object(self.hass, "auth", auth, create=True):
            await self.acknowledge(Context(user_id="test-admin"))

        self.controller.async_acknowledge_pending_upload.assert_awaited_once_with()

    async def test_internal_call_can_acknowledge(self):
        await self.acknowledge(Context())

        self.controller.async_acknowledge_pending_upload.assert_awaited_once_with()


if __name__ == "__main__":
    unittest.main()
