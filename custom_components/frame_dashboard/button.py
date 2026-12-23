"""Frame Dashboard buttons."""

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import FrameDashboardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([
        RefreshImagesButton(
            entry.runtime_data,
            entry.entry_id,
            "refresh_images",
        ),
    ])


class RefreshImagesButton(FrameDashboardEntity, ButtonEntity):
    """Refresh available background images."""

    _attr_icon = "mdi:folder-refresh-outline"

    async def async_press(self) -> None:
        await self.controller.async_refresh_images()
