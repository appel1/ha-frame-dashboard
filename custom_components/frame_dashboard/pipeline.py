"""Resolve and render dashboard configuration."""

import logging
from io import BytesIO
from pathlib import Path

import yaml

from homeassistant.core import HomeAssistant

from .backgrounds import (
    DEFAULT_BACKGROUND_DIR,
    select_background,
)
from .agenda import async_resolve_agendas
from .config import parse_dashboard
from .renderer import render
from .templates import async_render_dashboard

_LOGGER = logging.getLogger(__name__)


def load_config(config_path: Path) -> dict:
    """Read dashboard configuration."""
    with config_path.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def render_jpeg(
    config: dict,
    filename: str | None = None,
    directory: Path = DEFAULT_BACKGROUND_DIR,
    recursive: bool = False,
) -> bytes:
    """Render a dashboard as JPEG data."""
    dashboard = parse_dashboard(config)

    source = select_background(
        directory,
        filename,
        recursive,
    )

    _LOGGER.debug("Rendering dashboard using %s", source)

    with render(source, dashboard) as image:
        with BytesIO() as buffer:
            image.save(
                buffer,
                format="JPEG",
                quality=95,
                subsampling=0,
            )

            return buffer.getvalue()


async def async_render_jpeg(
    hass: HomeAssistant,
    filename: str | None = None,
    directory: Path = DEFAULT_BACKGROUND_DIR,
    recursive: bool = False,
) -> bytes:
    """Resolve templates and render a dashboard."""
    config_path = Path(
        hass.config.path("frame_dashboard", "dashboard.yaml")
    )

    config = await hass.async_add_executor_job(
        load_config,
        config_path,
    )

    config = async_render_dashboard(hass, config)
    config = await async_resolve_agendas(hass, config)

    return await hass.async_add_executor_job(
        render_jpeg,
        config,
        filename,
        directory,
        recursive,
    )
