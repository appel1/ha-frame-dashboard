"""Periodic dashboard scheduling."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from homeassistant.core import CoreState, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started

_LOGGER = logging.getLogger(__name__)

CHECK_INTERVAL = timedelta(seconds=30)


def next_rotation_at(settings, now: datetime) -> datetime | None:
    """Return the next scheduled background rotation."""
    if settings.image_mode == "fixed":
        return None

    if settings.last_rotation is None:
        return now

    try:
        last_rotation = datetime.fromisoformat(
            settings.last_rotation
        )

        if last_rotation.tzinfo is None:
            return now

    except ValueError:
        return now

    return last_rotation + timedelta(
        minutes=settings.rotation_interval
    )


def rotation_due(settings, now: datetime) -> bool:
    """Return whether a background rotation is due."""
    next_rotation = next_rotation_at(settings, now)
    return next_rotation is not None and now >= next_rotation


class DashboardScheduler:
    """Schedule dashboard work without overlapping executions."""

    def __init__(self, hass, controller):
        self._hass = hass
        self._controller = controller
        self._unsubscribe = None
        self._unsubscribe_start = None
        self._task = None
        self._stopping = False

    @callback
    def async_start(self):
        """Start periodic scheduling."""
        if (
            self._unsubscribe is not None
            or self._unsubscribe_start is not None
        ):
            return

        self._stopping = False

        if self._hass.state is CoreState.running:
            self._async_start_timer()
        else:
            self._unsubscribe_start = async_at_started(
                self._hass,
                self._async_start_timer,
            )

    @callback
    def _async_start_timer(self, _hass=None):
        """Begin scheduling once Home Assistant has started."""
        self._unsubscribe_start = None

        if self._stopping or self._unsubscribe is not None:
            return

        self._unsubscribe = async_track_time_interval(
            self._hass,
            self._async_tick,
            CHECK_INTERVAL,
        )

        self._async_tick(datetime.now(UTC))

    @callback
    def _async_tick(self, now):
        """Start work if no previous execution is running."""
        if self._stopping:
            return

        if self._task is not None and not self._task.done():
            return

        self._task = self._hass.async_create_task(
            self._async_run(),
            "Frame Dashboard scheduled update",
        )

    async def _async_run(self):
        try:
            await self._controller.async_scheduled_update()

        except Exception:
            _LOGGER.exception("Scheduled dashboard update failed")

    async def async_stop(self):
        """Stop scheduling and allow ongoing work to finish."""
        self._stopping = True

        if self._unsubscribe_start is not None:
            self._unsubscribe_start()
            self._unsubscribe_start = None

        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None

        if self._task is not None:
            await asyncio.shield(self._task)
            self._task = None
