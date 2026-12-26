"""The Frame Dashboard integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HassJob, HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .const import DOMAIN
from .controller import DashboardController
from .preview import (
    async_register_preview,
    async_unregister_preview,
)
from .publication_actions import (
    async_register_publication_actions,
    async_unregister_publication_actions,
)
from .publisher import Publisher
from .settings import SettingsStorage
from .storage import PublicationStorage

PLATFORMS = [
    Platform.SELECT,
    Platform.NUMBER,
    Platform.BUTTON,
    Platform.SWITCH,
    Platform.SENSOR,
]

type FrameDashboardConfigEntry = ConfigEntry[DashboardController]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FrameDashboardConfigEntry,
) -> bool:
    """Set up Frame Dashboard from a config entry."""
    if hass.services.has_service(DOMAIN, "publish"):
        raise ConfigEntryError(
            "Only one Frame Dashboard instance is currently supported"
        )

    publisher = Publisher(
        hass,
        entry.data[CONF_HOST],
        PublicationStorage(hass, entry.entry_id),
    )

    controller = DashboardController(
        hass,
        entry,
        publisher,
        SettingsStorage(hass, entry.entry_id),
    )

    await controller.async_initialize()

    entry.runtime_data = controller

    entry.async_on_unload(entry.add_update_listener(async_options_updated))

    await hass.config_entries.async_forward_entry_setups(
        entry,
        PLATFORMS,
    )

    async_register_preview(hass, controller)
    async_register_publication_actions(hass, entry)

    entry.async_on_unload(hass.async_add_shutdown_job(HassJob(controller.async_stop)))

    controller.async_start()

    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: FrameDashboardConfigEntry,
) -> bool:
    """Unload Frame Dashboard."""
    controller = entry.runtime_data
    await controller.async_stop()

    if not await hass.config_entries.async_unload_platforms(
        entry,
        PLATFORMS,
    ):
        controller.async_start()
        return False

    async_unregister_publication_actions(hass)
    async_unregister_preview(hass)

    return True


async def async_options_updated(
    hass: HomeAssistant,
    entry: FrameDashboardConfigEntry,
) -> None:
    """Apply updated background library options."""
    await entry.runtime_data.async_refresh_images()
