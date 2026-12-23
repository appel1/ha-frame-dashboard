"""Central controller for Frame Dashboard."""

import asyncio
import logging
from dataclasses import replace
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .backgrounds import (
    DEFAULT_BACKGROUND_DIR,
    list_backgrounds,
    validate_directory,
)
from .const import (
    CONF_BACKGROUND_DIRECTORY,
    CONF_INCLUDE_SUBDIRECTORIES,
    DOMAIN,
)
from .pipeline import async_render_jpeg
from .publisher import Publisher
from .settings import DashboardSettings, SettingsStorage

_LOGGER = logging.getLogger(__name__)


def _discover_images(
    directory: Path,
    recursive: bool,
) -> tuple[str, ...]:
    """Discover images using relative filenames."""
    directory = validate_directory(directory)

    return tuple(
        path.relative_to(directory).as_posix()
        for path in list_backgrounds(directory, recursive)
    )


class DashboardController:
    """Manage dashboard settings and runtime state."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        publisher: Publisher,
        storage: SettingsStorage,
    ):
        self.hass = hass
        self.entry = entry
        self.publisher = publisher
        self._storage = storage
        self._lock = asyncio.Lock()

        self.signal = f"{DOMAIN}_{entry.entry_id}_updated"

        self.settings = DashboardSettings()
        self.images: tuple[str, ...] = ()

    @property
    def background_directory(self) -> Path:
        """Return the configured image directory."""
        return Path(
            self.entry.options.get(
                CONF_BACKGROUND_DIRECTORY,
                str(DEFAULT_BACKGROUND_DIR),
            )
        )

    @property
    def include_subdirectories(self) -> bool:
        """Return whether subdirectories are included."""
        return self.entry.options.get(
            CONF_INCLUDE_SUBDIRECTORIES,
            False,
        )

    async def async_initialize(self) -> None:
        """Load settings and discover background images."""
        self.settings = await self._storage.async_load()
        await self.async_refresh_images()

    @callback
    def async_notify(self) -> None:
        """Notify listeners about state changes."""
        async_dispatcher_send(self.hass, self.signal)

    async def async_update_settings(self, **changes) -> None:
        """Validate, persist and apply settings."""
        async with self._lock:
            settings = replace(self.settings, **changes)

            if settings == self.settings:
                return

            await self._storage.async_save(settings)

            self.settings = settings
            self.async_notify()

    async def async_refresh_images(self) -> None:
        """Refresh the list of available background images."""
        async with self._lock:
            try:
                self.images = await self.hass.async_add_executor_job(
                    _discover_images,
                    self.background_directory,
                    self.include_subdirectories,
                )

            except (ValueError, OSError) as err:
                _LOGGER.warning(
                    "Could not read background library: %s",
                    err,
                )
                self.images = ()

            self.async_notify()

    async def async_render(
        self,
        filename: str | None = None,
    ) -> bytes:
        """Render using the configured background library."""
        return await async_render_jpeg(
            self.hass,
            filename,
            self.background_directory,
            self.include_subdirectories,
        )
