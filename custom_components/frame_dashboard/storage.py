"""Persistent dashboard publication state."""

from dataclasses import asdict, dataclass, field

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .art_client import Artwork, ArtworkMetadata
from .const import DOMAIN

STORAGE_VERSION = 1


@dataclass
class PublicationState:
    original: Artwork | None = None
    owned_images: set[str] = field(default_factory=set)
    active_image: str | None = None
    active_hash: str | None = None
    upload_pending: bool = False
    image_metadata: dict[str, ArtworkMetadata] = field(
        default_factory=dict
    )


class PublicationStorage:
    """Persist publication state for one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str):
        self._store = Store(
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{entry_id}",
        )

    async def async_load(self) -> PublicationState:
        """Load previously saved publication state."""
        data = await self._store.async_load()

        if data is None:
            return PublicationState()

        original = data.get("original")

        return PublicationState(
            original=Artwork(**original) if original else None,
            owned_images=set(data.get("owned_images", [])),
            active_image=data.get("active_image"),
            active_hash=data.get("active_hash"),
            upload_pending=data.get("upload_pending", False),
            image_metadata={
                content_id: ArtworkMetadata(**metadata)
                for content_id, metadata in
                data.get("image_metadata", {}).items()
            },
        )

    async def async_save(self, state: PublicationState) -> None:
        """Persist publication state."""
        await self._store.async_save({
            "original": (
                asdict(state.original)
                if state.original is not None
                else None
            ),
            "owned_images": sorted(state.owned_images),
            "active_image": state.active_image,
            "active_hash": state.active_hash,
            "upload_pending": state.upload_pending,
            "image_metadata": {
                content_id: asdict(metadata)
                for content_id, metadata in
                state.image_metadata.items()
            },
        })
