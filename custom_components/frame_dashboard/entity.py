"""Common Frame Dashboard entity."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .controller import DashboardController


class FrameDashboardEntity(Entity):
    """Base entity for Frame Dashboard."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        controller: DashboardController,
        entry_id: str,
        key: str,
    ):
        self.controller = controller
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Frame Dashboard",
            manufacturer="Frame Dashboard",
            model="Art Mode Dashboard",
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self.controller.signal,
                self.async_write_ha_state,
            )
        )
