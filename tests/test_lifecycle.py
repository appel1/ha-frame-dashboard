"""Tests for Frame Dashboard integration lifecycle."""

import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.const import CONF_HOST

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "frame_dashboard"

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

integration = importlib.import_module("frame_dashboard.__init__")


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_job_lifecycle(self):
        hass = Mock()
        hass.services.has_service.return_value = False
        hass.config_entries.async_forward_entry_setups = AsyncMock()
        hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)

        entry = Mock()
        entry.entry_id = "test-entry"
        entry.data = {CONF_HOST: "192.0.2.1"}

        controller = Mock()
        controller.async_initialize = AsyncMock()
        controller.async_stop = AsyncMock()

        remove_job = Mock()
        hass.async_add_shutdown_job.return_value = remove_job

        with (
            patch.object(integration, "Publisher"),
            patch.object(integration, "PublicationStorage"),
            patch.object(integration, "SettingsStorage"),
            patch.object(
                integration,
                "DashboardController",
                return_value=controller,
            ),
            patch.object(integration, "async_register_preview"),
            patch.object(integration, "async_unregister_preview"),
            patch.object(integration, "async_register_publication_actions"),
            patch.object(integration, "async_unregister_publication_actions"),
        ):
            self.assertTrue(await integration.async_setup_entry(hass, entry))

            hass.async_add_shutdown_job.assert_called_once()
            job = hass.async_add_shutdown_job.call_args.args[0]

            self.assertEqual(job.target, controller.async_stop)
            entry.async_on_unload.assert_any_call(remove_job)
            controller.async_start.assert_called_once()

            await job.target()
            controller.async_stop.assert_awaited_once()

            controller.async_stop.reset_mock()

            self.assertTrue(await integration.async_unload_entry(hass, entry))
            controller.async_stop.assert_awaited_once()

            # Simulate Home Assistant running unload callbacks.
            for call in entry.async_on_unload.call_args_list:
                call.args[0]()

            remove_job.assert_called_once()


if __name__ == "__main__":
    unittest.main()
