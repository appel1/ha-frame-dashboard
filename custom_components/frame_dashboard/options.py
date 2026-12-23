"""Frame Dashboard configuration options."""

from pathlib import Path

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .backgrounds import (
    DEFAULT_BACKGROUND_DIR,
    validate_directory,
)
from .const import (
    CONF_BACKGROUND_DIRECTORY,
    CONF_INCLUDE_SUBDIRECTORIES,
)


class FrameDashboardOptionsFlow(config_entries.OptionsFlow):
    """Configure Frame Dashboard options."""

    async def async_step_init(
        self,
        user_input: dict | None = None,
    ) -> FlowResult:
        """Configure the background library."""
        errors = {}

        options = self.config_entry.options

        if user_input is not None:
            try:
                directory = await self.hass.async_add_executor_job(
                    validate_directory,
                    Path(user_input[CONF_BACKGROUND_DIRECTORY]),
                )

            except (ValueError, OSError):
                errors[CONF_BACKGROUND_DIRECTORY] = (
                    "invalid_directory"
                )

            else:
                user_input[CONF_BACKGROUND_DIRECTORY] = str(
                    directory
                )

                return self.async_create_entry(
                    title="",
                    data=user_input,
                )

        defaults = (
            user_input if user_input is not None else options
        )

        schema = vol.Schema({
            vol.Required(
                CONF_BACKGROUND_DIRECTORY,
                default=defaults.get(
                    CONF_BACKGROUND_DIRECTORY,
                    str(DEFAULT_BACKGROUND_DIR),
                ),
            ): str,
            vol.Required(
                CONF_INCLUDE_SUBDIRECTORIES,
                default=defaults.get(
                    CONF_INCLUDE_SUBDIRECTORIES,
                    False,
                ),
            ): bool,
        })

        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
        )
