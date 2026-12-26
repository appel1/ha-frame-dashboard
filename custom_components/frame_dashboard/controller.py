"""Central controller for Frame Dashboard."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .art_client import ArtModeError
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
from .image_selection import choose_image
from .pipeline import async_render_jpeg
from .publisher import ManualSelectionError, Publisher, TVUnavailableError
from .runtime import DashboardStatus, RuntimeStatus
from .scheduler import DashboardScheduler, next_rotation_at
from .settings import DashboardSettings, SettingsStorage

_LOGGER = logging.getLogger(__name__)

TRIGGER_MIN_INTERVAL = timedelta(seconds=15)
RETRY_INTERVAL = timedelta(minutes=1)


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
        self._action_lock = asyncio.Lock()
        self._render_lock = asyncio.Lock()
        self._stopping = False

        self.signal = f"{DOMAIN}_{entry.entry_id}_updated"

        self.settings = DashboardSettings()
        self.images: tuple[str, ...] = ()
        self.runtime = RuntimeStatus()
        self.scheduler = DashboardScheduler(hass, self)
        self._last_attempt: datetime | None = None

    @callback
    def async_start(self) -> None:
        """Allow dashboard actions and start scheduling."""
        self._stopping = False
        self.scheduler.async_start()

    async def async_stop(self) -> None:
        """Reject new actions and wait for ongoing work."""
        self._stopping = True

        await self.scheduler.async_stop()

        async with self._action_lock:
            pass

    def _ensure_running(self) -> None:
        """Reject actions while the integration is unloading."""
        if self._stopping or self.hass.is_stopping:
            raise HomeAssistantError(
                "Frame Dashboard is unloading"
            )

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
        await self._async_refresh_pending_upload()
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
        async with self._render_lock:
            return await async_render_jpeg(
                self.hass,
                filename,
                self.background_directory,
                self.include_subdirectories,
            )

    @callback
    def async_set_runtime(self, **changes) -> None:
        """Update observable runtime state."""
        runtime = replace(self.runtime, **changes)

        if runtime != self.runtime:
            self.runtime = runtime
            self.async_notify()

    async def _async_refresh_pending_upload(self) -> None:
        """Refresh the observable upload safety lock."""
        try:
            pending = await self.publisher.async_has_pending_upload()
        except Exception:
            _LOGGER.exception("Could not read pending upload status")
            pending = None

        self.async_set_runtime(upload_pending=pending)

    async def _async_publish(
        self,
        filename: str | None = None,
        *,
        advance: bool = False,
        automatic: bool = False,
        allow_takeover: bool = False,
    ) -> None:
        """Render and publish a selected background."""
        self._last_attempt = datetime.now(UTC)

        only_if_owned = (
            automatic
            and self.settings.respect_manual_selection
            and not allow_takeover
        )

        try:
            await self.publisher.async_check_ready(
                only_if_owned=only_if_owned,
            )

            self.async_set_runtime(
                status=DashboardStatus.UPDATING,
            )

            if filename is None:
                filename = choose_image(
                    self.images,
                    self.settings,
                    advance=advance,
                )

            image = await self.async_render(filename)

            await self.publisher.async_publish(
                image,
                only_if_owned=only_if_owned,
            )

            now = datetime.now(UTC)

            changes = {
                "current_image": filename,
                "activation_pending": False,
                "manual_override": False,
            }

            if (
                filename != self.settings.current_image
                or self.settings.last_rotation is None
                or advance
            ):
                changes["last_rotation"] = now.isoformat()

            await self.async_update_settings(**changes)

            self.async_set_runtime(
                status=DashboardStatus.ACTIVE,
                last_update=now,
                last_error=None,
            )

        except ManualSelectionError:
            await self.async_update_settings(
                manual_override=True,
                activation_pending=False,
            )

            self.async_set_runtime(
                status=DashboardStatus.MANUAL_OVERRIDE,
                last_error=None,
                next_update=None,
                next_rotation=None,
            )

            if not automatic:
                raise

        except TVUnavailableError:
            self.async_set_runtime(
                status=DashboardStatus.WAITING_FOR_TV,
                last_error=None,
            )

            if not automatic:
                raise

        except ArtModeError:
            self.async_set_runtime(
                status=DashboardStatus.WAITING_FOR_ART_MODE,
                last_error=None,
            )

            if not automatic:
                raise

        except Exception as err:
            self.async_set_runtime(
                status=DashboardStatus.ERROR,
                last_error=str(err),
            )

            if automatic:
                _LOGGER.debug(
                    "Automatic publication failed",
                    exc_info=True,
                )
            elif isinstance(err, HomeAssistantError):
                raise
            else:
                raise HomeAssistantError(
                    f"Dashboard publication failed: {err}"
                ) from err

        finally:
            await self._async_refresh_pending_upload()

    async def async_publish(
        self,
        filename: str | None = None,
    ) -> None:
        """Explicitly publish or resume the dashboard."""
        async with self._action_lock:
            self._ensure_running()
            await self.async_update_settings(
                restore_pending=False,
            )

            await self._async_publish(filename)

    async def async_next_image(self) -> None:
        """Explicitly advance to the next background."""
        async with self._action_lock:
            self._ensure_running()
            await self.async_update_settings(
                restore_pending=False,
            )

            await self._async_publish(advance=True)

    async def _async_restore(self, *, automatic=False) -> None:
        """Attempt to restore artwork without losing pending state."""
        self._last_attempt = datetime.now(UTC)

        try:
            await self.publisher.async_restore()

        except Exception as err:
            self.async_set_runtime(
                status=DashboardStatus.RESTORE_PENDING,
                last_error=(
                    None if isinstance(err, ArtModeError)
                    else str(err)
                ),
            )

            if not automatic and not isinstance(err, ArtModeError):
                raise

            return

        await self.async_update_settings(
            restore_pending=False,
        )

        self.async_set_runtime(
            status=DashboardStatus.DISABLED,
            last_error=None,
            next_update=None,
            next_rotation=None,
        )

    async def async_acknowledge_pending_upload(self) -> None:
        """Acknowledge an uncertain artwork upload."""
        async with self._action_lock:
            self._ensure_running()
            await self.publisher.async_acknowledge_pending_upload()
            await self._async_refresh_pending_upload()

    async def async_restore(self) -> None:
        """Disable automatic updates and restore original artwork."""
        async with self._action_lock:
            self._ensure_running()
            await self.async_update_settings(
                enabled=False,
                activation_pending=False,
                manual_override=False,
                restore_pending=True,
            )

            await self._async_restore()

    async def async_preview(self) -> bytes:
        """Render a preview without changing the TV."""
        filename = choose_image(
            self.images,
            self.settings,
        )

        return await self.async_render(filename)

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable automatic dashboard updates."""
        async with self._action_lock:
            self._ensure_running()
            if enabled:
                await self.async_update_settings(
                    enabled=True,
                    activation_pending=False,
                    manual_override=False,
                    restore_pending=False,
                )

                await self._async_publish(
                    automatic=True,
                    allow_takeover=True,
                )

            else:
                await self.async_update_settings(
                    enabled=False,
                    activation_pending=False,
                    manual_override=False,
                    restore_pending=self.settings.restore_on_disable,
                )

                if self.settings.restore_pending:
                    await self._async_restore(automatic=True)
                else:
                    self.async_set_runtime(
                        status=DashboardStatus.DISABLED,
                        next_update=None,
                        next_rotation=None,
                        last_error=None,
                    )

    async def async_scheduled_update(
        self,
        *,
        triggered: bool = False,
    ) -> float | None:
        """Perform automatic work or return a trigger retry delay."""
        if self._stopping or self.hass.is_stopping:
            return None

        if self._action_lock.locked() and not triggered:
            return None

        async with self._action_lock:
            if self._stopping or self.hass.is_stopping:
                return

            now = datetime.now(UTC)
            settings = self.settings

            if settings.restore_pending:
                if (
                    self._last_attempt is None
                    or now >= self._last_attempt + timedelta(minutes=1)
                ):
                    await self._async_restore(automatic=True)

                return

            if not settings.enabled:
                return

            if settings.manual_override:
                self.async_set_runtime(
                    status=DashboardStatus.MANUAL_OVERRIDE,
                    next_update=None,
                    next_rotation=None,
                )
                return

            waiting = self.runtime.status in (
                DashboardStatus.WAITING_FOR_TV,
                DashboardStatus.WAITING_FOR_ART_MODE,
            )

            refresh_interval = timedelta(
                minutes=1 if waiting else settings.refresh_interval
            )

            next_update = (
                self._last_attempt + refresh_interval
                if self._last_attempt is not None
                else now
            )

            next_rotation = next_rotation_at(settings, now)

            self.async_set_runtime(
                next_update=next_update,
                next_rotation=next_rotation,
            )

            advance = (
                next_rotation is not None
                and now >= next_rotation
            )

            # Keep the existing retry interval after failed attempts.
            min_interval = (
                TRIGGER_MIN_INTERVAL
                if triggered
                and self.runtime.status == DashboardStatus.ACTIVE
                else RETRY_INTERVAL
            )

            if self._last_attempt is not None:
                remaining = (
                    self._last_attempt + min_interval - now
                ).total_seconds()

                if remaining > 0:
                    return remaining if triggered else None

            if (
                triggered
                or now >= next_update
                or advance
            ):
                await self._async_publish(
                    advance=advance,
                    automatic=True,
                )
