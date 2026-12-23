"""Temporary diagnostic actions for Samsung Art Mode."""

import logging
from io import BytesIO

import voluptuous as vol
from PIL import Image, ImageDraw, ImageFont
from samsungtvws import SamsungTVWS

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def _create_test_image() -> bytes:
    """Generate a simple 4K test image."""
    image = Image.new("RGB", (3840, 2160), "#243447")
    draw = ImageDraw.Draw(image)

    font = ImageFont.load_default(size=120)
    small_font = ImageFont.load_default(size=48)

    draw.rectangle(
        (100, 100, 3740, 2060),
        outline="#8495a7",
        width=4,
    )

    draw.text(
        (1920, 1000),
        "Frame Dashboard",
        font=font,
        fill="white",
        anchor="mm",
    )

    draw.text(
        (1920, 1160),
        "Art Mode connectivity test",
        font=small_font,
        fill="#b9c9d9",
        anchor="mm",
    )

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def _execute(host: str, action: str, data: dict):
    """Execute a synchronous Art API operation."""
    art = SamsungTVWS(
        host=host,
        port=8002,
        timeout=30,
        name="Frame Dashboard",
    ).art()

    try:
        art.open()

        if art.get_artmode() != "on":
            raise HomeAssistantError("TV is not in Art Mode")

        if action == "test_upload":
            current = art.get_current()
            _LOGGER.warning("Original artwork: %s", current)

            content_id = art.upload(
                _create_test_image(),
                matte="none",
                portrait_matte="none",
                file_type="jpg",
            )

            _LOGGER.warning(
                "Test image uploaded: %s", content_id
            )

        elif action == "test_show":
            result = art.select_image(
                data["content_id"],
                category=data.get("category"),
            )
            _LOGGER.warning("Image selection response: %s", result)

        elif action == "test_cleanup":
            current = art.get_current()

            if current.get("content_id") == data["content_id"]:
                raise HomeAssistantError(
                    "Cannot delete the currently displayed artwork"
                )

            if not art.delete(data["content_id"]):
                raise HomeAssistantError(
                    "TV did not confirm image deletion"
                )

            _LOGGER.warning(
                "Deleted image: %s", data["content_id"]
            )

    finally:
        art.close()


def async_register_test_actions(
    hass: HomeAssistant, host: str
) -> None:
    """Register temporary diagnostic actions."""
    async def handle_action(call: ServiceCall) -> None:
        await hass.async_add_executor_job(
            _execute,
            host,
            call.service,
            dict(call.data),
        )

    schemas = {
        "test_upload": vol.Schema({}),
        "test_show": vol.Schema({
            vol.Required("content_id"): str,
            vol.Optional("category"): str,
        }),
        "test_cleanup": vol.Schema({
            vol.Required("content_id"): str,
        }),
    }

    for action, schema in schemas.items():
        hass.services.async_register(
            DOMAIN,
            action,
            handle_action,
            schema=schema,
        )


def async_unregister_test_actions(hass: HomeAssistant) -> None:
    """Remove temporary diagnostic actions."""
    for action in ("test_upload", "test_show", "test_cleanup"):
        hass.services.async_remove(DOMAIN, action)
