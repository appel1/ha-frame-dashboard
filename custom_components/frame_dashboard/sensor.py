"""Frame Dashboard status sensors."""

from collections.abc import Callable
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .controller import DashboardController
from .entity import FrameDashboardEntity
from .runtime import DashboardStatus

type SensorValue = str | datetime | None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Frame Dashboard sensors."""
    controller = entry.runtime_data

    async_add_entities([
        DashboardStatusSensor(controller, entry.entry_id),
        DashboardValueSensor(
            controller,
            entry.entry_id,
            "current_image",
            lambda c: c.settings.current_image,
            icon="mdi:image",
        ),
        DashboardValueSensor(
            controller,
            entry.entry_id,
            "last_update",
            lambda c: c.runtime.last_update,
            device_class=SensorDeviceClass.TIMESTAMP,
        ),
        DashboardValueSensor(
            controller,
            entry.entry_id,
            "next_update",
            lambda c: c.runtime.next_update,
            device_class=SensorDeviceClass.TIMESTAMP,
        ),
        DashboardValueSensor(
            controller,
            entry.entry_id,
            "next_rotation",
            lambda c: c.runtime.next_rotation,
            device_class=SensorDeviceClass.TIMESTAMP,
        ),
        DashboardValueSensor(
            controller,
            entry.entry_id,
            "last_error",
            lambda c: (
                c.runtime.last_error[:255]
                if c.runtime.last_error
                else None
            ),
            icon="mdi:alert-circle-outline",
        ),
    ])


class DashboardStatusSensor(FrameDashboardEntity, SensorEntity):
    """Report the dashboard's operational status."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:monitor-dashboard"

    def __init__(
        self,
        controller: DashboardController,
        entry_id: str,
    ):
        super().__init__(controller, entry_id, "status")
        self._attr_options = [
            status.value for status in DashboardStatus
        ]

    @property
    def native_value(self) -> str:
        """Return the current operational status."""
        return self.controller.runtime.status.value


class DashboardValueSensor(FrameDashboardEntity, SensorEntity):
    """Expose a value from the dashboard controller."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        controller: DashboardController,
        entry_id: str,
        key: str,
        value_fn: Callable[[DashboardController], SensorValue],
        *,
        device_class: SensorDeviceClass | None = None,
        icon: str | None = None,
    ):
        super().__init__(controller, entry_id, key)
        self._value_fn = value_fn
        self._attr_device_class = device_class
        self._attr_icon = icon

    @property
    def native_value(self) -> SensorValue:
        """Return the current sensor value."""
        return self._value_fn(self.controller)
