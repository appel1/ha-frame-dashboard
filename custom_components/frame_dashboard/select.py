"""Image selection entities."""

from typing import ClassVar

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import FrameDashboardEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    controller = entry.runtime_data

    async_add_entities([
        ImageModeSelect(controller, entry.entry_id, "image_mode"),
        BackgroundSelect(controller, entry.entry_id, "background"),
    ])


class ImageModeSelect(FrameDashboardEntity, SelectEntity):
    """Select the image rotation strategy."""

    _attr_entity_category = EntityCategory.CONFIG

    _attr_options: ClassVar[list[str]] = [
        "fixed", "random", "sequential",
    ]
    _attr_icon = "mdi:image-multiple"

    @property
    def current_option(self) -> str:
        return self.controller.settings.image_mode

    async def async_select_option(self, option: str) -> None:
        await self.controller.async_update_settings(
            image_mode=option,
        )


class BackgroundSelect(FrameDashboardEntity, SelectEntity):
    """Select a specific background image."""

    _attr_entity_category = EntityCategory.CONFIG

    _attr_icon = "mdi:image"

    @property
    def options(self) -> list[str]:
        return list(self.controller.images)

    @property
    def available(self) -> bool:
        return bool(self.controller.images)

    @property
    def current_option(self) -> str | None:
        selected = self.controller.settings.selected_image

        if selected in self.controller.images:
            return selected

        return None

    async def async_select_option(self, option: str) -> None:
        if option not in self.controller.images:
            raise ValueError("Unknown background image")

        await self.controller.async_update_settings(
            selected_image=option,
        )
