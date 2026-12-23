"""Generate dashboard previews in Home Assistant."""

import logging
import os
import tempfile
from pathlib import Path

import voluptuous as vol
import yaml

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .backgrounds import select_background
from .config import parse_dashboard
from .const import DOMAIN
from .renderer import render
from .templates import async_render_dashboard

_LOGGER = logging.getLogger(__name__)

BACKGROUND_DIR = Path("/media/frame_dashboard")
PREVIEW_DIR = Path("/media/frame_dashboard_previews")


def load_config(config_path: Path) -> dict:
    """Read dashboard configuration."""
    with config_path.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def generate_preview(
    config: dict,
    filename: str | None = None,
) -> Path:
    """Render and save a dashboard preview."""
    dashboard = parse_dashboard(config)

    source = select_background(BACKGROUND_DIR, filename)

    _LOGGER.debug("Rendering dashboard using %s", source)

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    output = PREVIEW_DIR / "preview.jpg"

    temporary = None

    try:
        with render(source, dashboard) as image:
            with tempfile.NamedTemporaryFile(
                dir=PREVIEW_DIR,
                suffix=".jpg",
                delete=False,
            ) as file:
                temporary = Path(file.name)

                image.save(
                    file,
                    format="JPEG",
                    quality=95,
                    subsampling=0,
                )

        os.replace(temporary, output)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return output


def async_register_preview(hass: HomeAssistant) -> None:
    """Register the preview action."""
    config_path = Path(
        hass.config.path("frame_dashboard", "dashboard.yaml")
    )

    async def handle_preview(call: ServiceCall) -> None:
        try:
            config = await hass.async_add_executor_job(
                load_config,
                config_path,
            )

            config = async_render_dashboard(hass, config)

            output = await hass.async_add_executor_job(
                generate_preview,
                config,
                call.data.get("filename"),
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
