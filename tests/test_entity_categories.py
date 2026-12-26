"""Tests for Frame Dashboard entity categories."""

import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "frame_dashboard"

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard import button, number, select, sensor, switch


class EntityCategoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_entity_categories(self):
        hass = Mock()
        entry = Mock()
        entry.entry_id = "test_entry"
        entry.runtime_data = Mock()

        expected = {
            "enabled": None,
            "refresh_dashboard": None,
            "next_image": None,
            "restore": None,
            "acknowledge_pending_upload": EntityCategory.CONFIG,
            "refresh_images": EntityCategory.CONFIG,
            "preview": EntityCategory.CONFIG,
            "image_mode": EntityCategory.CONFIG,
            "background": EntityCategory.CONFIG,
            "rotation_interval": EntityCategory.CONFIG,
            "refresh_interval": EntityCategory.CONFIG,
            "status": EntityCategory.DIAGNOSTIC,
            "current_image": EntityCategory.DIAGNOSTIC,
            "last_update": EntityCategory.DIAGNOSTIC,
            "next_update": EntityCategory.DIAGNOSTIC,
            "next_rotation": EntityCategory.DIAGNOSTIC,
            "last_error": EntityCategory.DIAGNOSTIC,
        }

        entities = []

        for platform in (button, number, select, sensor, switch):
            await platform.async_setup_entry(
                hass,
                entry,
                entities.extend,
            )

        self.assertEqual(len(entities), len(expected))

        actual = {entity.translation_key: entity.entity_category for entity in entities}

        self.assertEqual(actual, expected)


class AcknowledgeButtonTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = Mock()
        self.controller.runtime.upload_pending = True
        self.button = button.AcknowledgePendingUploadButton(
            self.controller, "test-entry", "acknowledge_pending_upload"
        )
        self.button.hass = Mock()
        self.button.hass.services.async_call = AsyncMock()

    async def test_availability(self):
        self.assertTrue(self.button.available)

        self.controller.runtime.upload_pending = False

        self.assertFalse(self.button.available)

    async def test_forwards_user_context(self):
        context = Context(user_id="test-user")
        self.button.async_set_context(context)

        await self.button.async_press()

        self.button.hass.services.async_call.assert_awaited_once_with(
            "frame_dashboard",
            "acknowledge_pending_upload",
            {},
            blocking=True,
            context=context,
        )

    async def test_rejects_missing_context(self):
        with self.assertRaises(HomeAssistantError):
            await self.button.async_press()

        self.button.hass.services.async_call.assert_not_awaited()

    async def test_rejects_context_without_user(self):
        self.button.async_set_context(Context())

        with self.assertRaises(HomeAssistantError):
            await self.button.async_press()

        self.button.hass.services.async_call.assert_not_awaited()

    async def test_propagates_service_denial(self):
        self.button.async_set_context(Context(user_id="test-user"))
        self.button.hass.services.async_call.side_effect = HomeAssistantError(
            "Permission denied"
        )

        with self.assertRaisesRegex(HomeAssistantError, "Permission denied"):
            await self.button.async_press()


if __name__ == "__main__":
    unittest.main()
