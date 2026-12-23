"""Home Assistant dashboard publication actions."""

import asyncio
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .pipeline import async_render_jpeg
from .publisher import Publisher
from .storage import PublicationStorage

_LOGGER = logging.getLogger(__name__)


def async_register_publication_actions(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Register dashboard publication actions."""
    storage = PublicationStorage(hass, entry.entry_id)

    publisher = Publisher(
        hass,
        entry.data[CONF_HOST],
        storage,
    )

    action_lock = asyncio.Lock()

    async def handle_publish(call: ServiceCall) -> None:
        async with action_lock:
            try:
                image = await async_render_jpeg(
                    hass,
                    call.data.get("filename"),
                )

                await publisher.async_publish(image)

            except HomeAssistantError:
                raise

            except Exception as err:
                _LOGGER.exception("Dashboard publication failed")
                raise HomeAssistantError(
                    f"Dashboard publication failed: {err}"
                ) from err

    async def handle_restore(call: ServiceCall) -> None:
        async with action_lock:
            try:
                await publisher.async_restore()

            except HomeAssistantError:
                raise

            except Exception as err:
                _LOGGER.exception("Artwork restoration failed")
                raise HomeAssistantError(
                    f"Artwork restoration failed: {err}"
                ) from err

    hass.services.async_register(
        DOMAIN,
        "publish",
        handle_publish,
        schema=vol.Schema({
            vol.Optional("filename"): str,
        }),
    )

    hass.services.async_register(
        DOMAIN,
        "restore",
        handle_restore,
        schema=vol.Schema({}),
    )


def async_unregister_publication_actions(
    hass: HomeAssistant,
) -> None:
    """Unregister dashboard publication actions."""
    hass.services.async_remove(DOMAIN, "publish")
    hass.services.async_remove(DOMAIN, "restore")
