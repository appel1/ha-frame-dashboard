"""Tests for Frame Dashboard entity categories."""

import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock

from homeassistant.helpers.entity import EntityCategory

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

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

        actual = {
            entity.translation_key: entity.entity_category
            for entity in entities
        }

        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
