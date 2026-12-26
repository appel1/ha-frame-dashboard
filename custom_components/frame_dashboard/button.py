"""Frame Dashboard buttons."""

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import FrameDashboardEntity
from .preview import save_preview


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    controller = entry.runtime_data

    async_add_entities(
        [
            RefreshImagesButton(controller, entry.entry_id, "refresh_images"),
            RefreshDashboardButton(controller, entry.entry_id, "refresh_dashboard"),
            NextImageButton(controller, entry.entry_id, "next_image"),
            PreviewButton(controller, entry.entry_id, "preview"),
            RestoreButton(controller, entry.entry_id, "restore"),
            AcknowledgePendingUploadButton(
                controller, entry.entry_id, "acknowledge_pending_upload"
            ),
        ]
    )


class RefreshImagesButton(FrameDashboardEntity, ButtonEntity):
    """Refresh available background images."""

    _attr_entity_category = EntityCategory.CONFIG

    _attr_icon = "mdi:folder-refresh-outline"

    async def async_press(self) -> None:
        await self.controller.async_refresh_images()


class RefreshDashboardButton(FrameDashboardEntity, ButtonEntity):
    """Refresh the currently displayed dashboard."""

    _attr_icon = "mdi:refresh"

    async def async_press(self) -> None:
        await self.controller.async_publish()


class NextImageButton(FrameDashboardEntity, ButtonEntity):
    """Publish the next background image."""

    _attr_icon = "mdi:image-move"

    @property
    def available(self) -> bool:
        return (
            self.controller.settings.image_mode != "fixed"
            and len(self.controller.images) > 1
        )

    async def async_press(self) -> None:
        await self.controller.async_next_image()


class PreviewButton(FrameDashboardEntity, ButtonEntity):
    """Generate a dashboard preview."""

    _attr_entity_category = EntityCategory.CONFIG

    _attr_icon = "mdi:image-search-outline"

    async def async_press(self) -> None:
        image = await self.controller.async_preview()

        await self.hass.async_add_executor_job(
            save_preview,
            image,
        )


class RestoreButton(FrameDashboardEntity, ButtonEntity):
    """Restore the original artwork."""

    _attr_icon = "mdi:restore"

    async def async_press(self) -> None:
        await self.controller.async_restore()


class AcknowledgePendingUploadButton(FrameDashboardEntity, ButtonEntity):
    """Acknowledge an uncertain artwork upload."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:alert-circle-check-outline"

    @property
    def available(self) -> bool:
        return self.controller.runtime.upload_pending is True

    async def async_press(self) -> None:
        context = self._context

        if context is None or context.user_id is None:
            raise HomeAssistantError(
                "An administrator must acknowledge the pending upload"
            )

        await self.hass.services.async_call(
            DOMAIN,
            "acknowledge_pending_upload",
            {},
            blocking=True,
            context=context,
        )
