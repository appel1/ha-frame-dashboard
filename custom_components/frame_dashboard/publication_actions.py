"""Home Assistant dashboard publication actions."""

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def async_register_publication_actions(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Register dashboard publication actions."""
    controller = entry.runtime_data

    async def handle_publish(call: ServiceCall) -> None:
        try:
            await controller.async_publish(
                call.data.get("filename"),
            )

        except HomeAssistantError:
            raise

        except Exception as err:
            _LOGGER.exception("Dashboard publication failed")
            raise HomeAssistantError(
                f"Dashboard publication failed: {err}"
            ) from err

    async def handle_acknowledge_pending_upload(
        call: ServiceCall,
    ) -> None:
        await controller.async_acknowledge_pending_upload()

    async def handle_restore(call: ServiceCall) -> None:
        try:
            await controller.async_restore()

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

    async_register_admin_service(
        hass,
        DOMAIN,
        "acknowledge_pending_upload",
        handle_acknowledge_pending_upload,
        schema=vol.Schema({}),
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
    hass.services.async_remove(
        DOMAIN,
        "acknowledge_pending_upload",
    )
