"""Frame Dashboard switches."""

from homeassistant.components.switch import SwitchEntity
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
        DashboardSwitch(
            entry.runtime_data,
            entry.entry_id,
            "enabled",
        ),
    ])


class DashboardSwitch(FrameDashboardEntity, SwitchEntity):
    """Enable or disable Frame Dashboard."""

    _attr_icon = "mdi:picture-in-picture-bottom-right"

    @property
    def is_on(self) -> bool:
        return self.controller.settings.enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.controller.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.controller.async_set_enabled(False)
