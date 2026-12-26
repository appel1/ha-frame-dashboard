"""Dashboard interval settings."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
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
        RotationInterval(
            controller, entry.entry_id, "rotation_interval"
        ),
        RefreshInterval(
            controller, entry.entry_id, "refresh_interval"
        ),
    ])


class IntervalEntity(FrameDashboardEntity, NumberEntity):
    """Common interval configuration."""

    _attr_entity_category = EntityCategory.CONFIG

    _attr_native_min_value = 1
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX


class RotationInterval(IntervalEntity):
    """Configure background rotation interval."""

    _attr_native_max_value = 10080
    _attr_icon = "mdi:timer-outline"

    @property
    def native_value(self) -> int:
        return self.controller.settings.rotation_interval

    async def async_set_native_value(self, value: float) -> None:
        await self.controller.async_update_settings(
            rotation_interval=int(value),
        )


class RefreshInterval(IntervalEntity):
    """Configure dashboard refresh interval."""

    _attr_native_max_value = 1440
    _attr_icon = "mdi:refresh"

    @property
    def native_value(self) -> int:
        return self.controller.settings.refresh_interval

    async def async_set_native_value(self, value: float) -> None:
        await self.controller.async_update_settings(
            refresh_interval=int(value),
        )
