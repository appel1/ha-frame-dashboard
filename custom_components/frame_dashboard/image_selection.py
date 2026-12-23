"""Background image selection strategies."""

import random

from homeassistant.exceptions import HomeAssistantError

from .settings import DashboardSettings


def choose_image(
    images: tuple[str, ...],
    settings: DashboardSettings,
    *,
    advance: bool = False,
) -> str:
    """Choose a background according to the configured strategy."""
    if not images:
        raise HomeAssistantError("No background images available")

    if settings.image_mode == "fixed":
        if settings.selected_image not in images:
            raise HomeAssistantError(
                "Select a valid fixed background image first"
            )

        return settings.selected_image

    current = settings.current_image

    if not advance and current in images:
        return current

    if settings.image_mode == "sequential":
        if current not in images:
            return images[0]

        return images[(images.index(current) + 1) % len(images)]

    candidates = [
        image for image in images
        if image != current
    ]

    return random.choice(candidates or images)
