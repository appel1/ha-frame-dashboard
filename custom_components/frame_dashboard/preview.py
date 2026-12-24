"""Generate dashboard previews in Home Assistant."""

import logging
import os
import tempfile
from pathlib import Path

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .backgrounds import MEDIA_ROOT, validate_directory
from .const import DOMAIN
from .controller import DashboardController

_LOGGER = logging.getLogger(__name__)

PREVIEW_DIR = Path("/media/frame_dashboard_previews")


def save_preview(image: bytes) -> Path:
    """Atomically save a dashboard preview."""
    if PREVIEW_DIR.is_symlink():
        raise ValueError("Preview directory must not be a symbolic link")

    if not PREVIEW_DIR.resolve().is_relative_to(MEDIA_ROOT.resolve()):
        raise ValueError("Preview directory must be under /media")

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    directory = validate_directory(PREVIEW_DIR)

    output = directory / "preview.jpg"
    temporary = None

    try:
        with tempfile.NamedTemporaryFile(
            dir=directory,
            suffix=".jpg",
            delete=False,
        ) as file:
            temporary = Path(file.name)
            file.write(image)

        os.replace(temporary, output)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return output


def async_register_preview(
    hass: HomeAssistant,
    controller: DashboardController,
) -> None:
    """Register the preview action."""

    async def handle_preview(call: ServiceCall) -> None:
        try:
            filename = call.data.get("filename")

            if filename is None:
                image = await controller.async_preview()
            else:
                image = await controller.async_render(filename)

            output = await hass.async_add_executor_job(
                save_preview,
                image,
            )

        except Exception as err:
            _LOGGER.exception("Dashboard preview failed")
            raise HomeAssistantError(
                f"Dashboard preview failed: {err}"
            ) from err

        _LOGGER.info("Dashboard preview saved to %s", output)

    hass.services.async_register(
        DOMAIN,
        "preview",
        handle_preview,
        schema=vol.Schema({
            vol.Optional("filename"): str,
        }),
    )


def async_unregister_preview(hass: HomeAssistant) -> None:
    """Unregister the preview action."""
    hass.services.async_remove(DOMAIN, "preview")
