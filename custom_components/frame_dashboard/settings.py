"""Persistent user settings for Frame Dashboard."""

from dataclasses import asdict, dataclass
from typing import Literal

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN

STORAGE_VERSION = 1

ImageMode = Literal["fixed", "random", "sequential"]


@dataclass(frozen=True)
class DashboardSettings:
    """User-configurable dashboard settings."""

    enabled: bool = False
    image_mode: ImageMode = "random"
    selected_image: str | None = None
    current_image: str | None = None
    rotation_interval: int = 60
    refresh_interval: int = 5
    restore_on_disable: bool = True
    respect_manual_selection: bool = True
    activation_pending: bool = False
    restore_pending: bool = False
    manual_override: bool = False
    last_rotation: str | None = None

    def __post_init__(self):
        if self.image_mode not in (
            "fixed",
            "random",
            "sequential",
        ):
            raise ValueError("Invalid image mode")

        if self.rotation_interval < 1:
            raise ValueError(
                "Rotation interval must be at least one minute"
            )

        if self.refresh_interval < 1:
            raise ValueError(
                "Refresh interval must be at least one minute"
            )


class SettingsStorage:
    """Persist user settings for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
    ):
        self._store = Store(
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{entry_id}.settings",
        )

    async def async_load(self) -> DashboardSettings:
        """Load user settings."""
        data = await self._store.async_load()

        if data is None:
            return DashboardSettings()

        return DashboardSettings(**data)

    async def async_save(
        self,
        settings: DashboardSettings,
    ) -> None:
        """Persist user settings."""
        await self._store.async_save(asdict(settings))
