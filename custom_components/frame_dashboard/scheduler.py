"""Periodic dashboard scheduling."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from homeassistant.core import CoreState, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started

from .pipeline import load_config
from .update_triggers import UpdateTrigger, parse_update_triggers

_LOGGER = logging.getLogger(__name__)

CHECK_INTERVAL = timedelta(seconds=30)
TRIGGER_DEBOUNCE = 2.0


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
        self._trigger_timer = None
        self._trigger_pending = False
        self._triggers: tuple[UpdateTrigger, ...] = ()
        self._unsubscribe_triggers = None
        self._trigger_config_error: str | None = None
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

    async def _async_reload_update_triggers(self):
        """Reload trigger configuration without restarting Home Assistant."""
        try:
            path = Path(
                self._hass.config.path(
                    "frame_dashboard", "dashboard.yaml"
                )
            )
            config = await self._hass.async_add_executor_job(
                load_config, path
            )
            triggers = parse_update_triggers(config)
        except FileNotFoundError:
            triggers = ()
        except Exception as err:
            error = f"{type(err).__name__}: {err}"
            if error != self._trigger_config_error:
                _LOGGER.error(
                    "Failed to load dashboard update triggers: %s", error
                )
                self._trigger_config_error = error
            return

        self._trigger_config_error = None

        if not self._stopping and not self._hass.is_stopping:
            self.async_set_update_triggers(triggers)

    @callback
    def async_set_update_triggers(
        self, triggers: tuple[UpdateTrigger, ...]
    ):
        """Replace entity subscriptions when configuration changes."""
        if self._stopping or triggers == self._triggers:
            return

        unsubscribe = None

        if triggers:
            entity_ids = list(
                dict.fromkeys(trigger.entity_id for trigger in triggers)
            )
            unsubscribe = async_track_state_change_event(
                self._hass,
                entity_ids,
                self._async_entity_changed,
            )

        if self._unsubscribe_triggers is not None:
            self._unsubscribe_triggers()

        self._unsubscribe_triggers = unsubscribe
        self._triggers = triggers

        if not triggers:
            self._trigger_pending = False
            if self._trigger_timer is not None:
                self._trigger_timer.cancel()
                self._trigger_timer = None

    @callback
    def _async_entity_changed(self, event):
        """Request an update for relevant entity changes."""
        entity_id = event.data["entity_id"]
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]

        if any(
            trigger.entity_id == entity_id
            and trigger.matches(old_state, new_state)
            for trigger in self._triggers
        ):
            self.async_request_update()

    @callback
    def async_request_update(self):
        """Request a debounced dashboard update."""
        if self._stopping or self._hass.is_stopping:
            return

        self._trigger_pending = True
        if self._trigger_timer is None:
            self._async_schedule_trigger(TRIGGER_DEBOUNCE)

    @callback
    def _async_schedule_trigger(self, delay):
        """Schedule a pending trigger without creating a waiting task."""
        if self._stopping or self._hass.is_stopping:
            return

        if self._trigger_timer is not None:
            self._trigger_timer.cancel()

        self._trigger_timer = self._hass.loop.call_later(
            delay,
            self._async_trigger_tick,
        )

    @callback
    def _async_trigger_tick(self):
        """Execute a pending trigger when no update is running."""
        self._trigger_timer = None

        if (
            self._stopping
            or self._hass.is_stopping
            or not self._trigger_pending
        ):
            return

        if self._task is not None and not self._task.done():
            return

        self._trigger_pending = False
        self._task = self._hass.async_create_task(
            self._async_run(triggered=True),
            "Frame Dashboard triggered update",
        )

    async def _async_run(self, *, triggered=False):
        retry_delay = None
        try:
            if triggered:
                retry_delay = await self._controller.async_scheduled_update(
                    triggered=True,
                )
            else:
                await self._async_reload_update_triggers()
                await self._controller.async_scheduled_update()
        except Exception:
            _LOGGER.exception("Scheduled dashboard update failed")
        finally:
            if self._stopping or self._hass.is_stopping:
                self._trigger_pending = False
            elif retry_delay is not None:
                self._trigger_pending = True
                self._async_schedule_trigger(
                    max(TRIGGER_DEBOUNCE, retry_delay)
                )
            elif self._trigger_pending and self._trigger_timer is None:
                self._async_schedule_trigger(TRIGGER_DEBOUNCE)

    async def async_stop(self):
        """Stop scheduling and allow ongoing work to finish."""
        self._stopping = True
        self._trigger_pending = False

        if self._unsubscribe_triggers is not None:
            self._unsubscribe_triggers()
            self._unsubscribe_triggers = None

        self._triggers = ()

        if self._trigger_timer is not None:
            self._trigger_timer.cancel()
            self._trigger_timer = None

        if self._unsubscribe_start is not None:
            self._unsubscribe_start()
            self._unsubscribe_start = None

        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None

        if self._task is not None:
            await asyncio.shield(self._task)
            self._task = None
