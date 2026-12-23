"""The Frame Dashboard integration."""

import logging

from samsungtvws import SamsungTVWS

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .preview import (
    async_register_preview,
    async_unregister_preview,
)
from .publication_actions import (
    async_register_publication_actions,
    async_unregister_publication_actions,
)

_LOGGER = logging.getLogger(__name__)


def _test_connection(host: str) -> None:
    """Test read-only communication with the Samsung Art API."""
    art = SamsungTVWS(
        host=host,
        port=8002,
        timeout=10,
        name="Frame Dashboard",
    ).art()

    try:
        _LOGGER.warning("Testing Frame Dashboard connection to %s", host)

        supported = art.supported()
        _LOGGER.warning("Art Mode supported: %s", supported)

        if not supported:
            return

        art.open()
        _LOGGER.warning("Art API connection established")

        version = art.get_api_version()
        _LOGGER.warning("Art API version: %s", version)

        status = art.get_artmode()
        _LOGGER.warning("Art Mode status: %s", status)

        if status == "on":
            current = art.get_current()
            _LOGGER.warning("Current artwork: %s", current)

    except Exception:
        _LOGGER.exception("Frame Dashboard connection test failed")

    finally:
        art.close()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Set up Frame Dashboard from a config entry."""
    await hass.async_add_executor_job(
        _test_connection, entry.data[CONF_HOST]
    )
    async_register_preview(hass)
    async_register_publication_actions(hass, entry)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Unload a config entry."""
    async_unregister_publication_actions(hass)
    async_unregister_preview(hass)
    return True
