"""Persistent dashboard publication state."""

import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .art_client import Artwork, ArtworkMetadata
from .const import DOMAIN

STORAGE_VERSION = 1
MAX_FINISHED_TRANSACTIONS = 10


class PublicationPhase(StrEnum):
    PREPARED = "prepared"
    UPLOADING = "uploading"
    UPLOADED = "uploaded"
    SELECTING = "selecting"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


@dataclass(frozen=True)
class PublicationTransaction:
    """Persistent record of an attempted dashboard publication."""

    transaction_id: str
    created_at: str
    image_hash: str
    expected_metadata: ArtworkMetadata
    existing_ids: tuple[str, ...]
    previous_artwork: Artwork
    phase: PublicationPhase = PublicationPhase.PREPARED
    content_id: str | None = None

    @property
    def finished(self) -> bool:
        return self.phase in {
            PublicationPhase.COMPLETED,
            PublicationPhase.ABANDONED,
        }

    def to_dict(self) -> dict:
        data = asdict(self)
        data["phase"] = self.phase.value
        data["existing_ids"] = list(self.existing_ids)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "PublicationTransaction":
        return cls(
            transaction_id=data["transaction_id"],
            created_at=data["created_at"],
            image_hash=data["image_hash"],
            expected_metadata=ArtworkMetadata(
                **data["expected_metadata"]
            ),
            existing_ids=tuple(data["existing_ids"]),
            previous_artwork=Artwork(**data["previous_artwork"]),
            phase=PublicationPhase(data["phase"]),
            content_id=data.get("content_id"),
        )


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

    transactions: list[PublicationTransaction] = field(
        default_factory=list
    )

    def prune_transactions(self) -> None:
        """Retain recent finished and all unfinished transactions."""
        finished_ids = [
            transaction.transaction_id
            for transaction in self.transactions
            if transaction.finished
        ]

        keep_ids = set(
            finished_ids[-MAX_FINISHED_TRANSACTIONS:]
        )

        self.transactions = [
            transaction
            for transaction in self.transactions
            if not transaction.finished
            or transaction.transaction_id in keep_ids
        ]


class PublicationStorage:
    """Persist publication state for one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str):
        self._hass = hass
        self._store = Store(
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{entry_id}",
            atomic_writes=True,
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
            transactions=[
                PublicationTransaction.from_dict(transaction)
                for transaction in data.get("transactions", [])
            ],
            image_metadata={
                content_id: ArtworkMetadata(**metadata)
                for content_id, metadata in
                data.get("image_metadata", {}).items()
            },
        )

    async def async_save(self, state: PublicationState) -> None:
        """Persist publication state."""
        data = {
            "original": (
                asdict(state.original)
                if state.original is not None
                else None
            ),
            "owned_images": sorted(state.owned_images),
            "active_image": state.active_image,
            "active_hash": state.active_hash,
            "upload_pending": state.upload_pending,
            "transactions": [
                transaction.to_dict()
                for transaction in state.transactions
            ],
            "image_metadata": {
                content_id: asdict(metadata)
                for content_id, metadata in
                state.image_metadata.items()
            },
        }

        await self._store.async_save(data)

        await self._hass.async_add_executor_job(
            _verify_saved_data,
            Path(self._store.path),
            self._store.key,
            self._store.version,
            self._store.minor_version,
            data,
        )


def _verify_saved_data(
    path: Path,
    key: str,
    version: int,
    minor_version: int,
    expected: dict,
) -> None:
    """Verify publication state directly from the storage file."""
    try:
        with path.open(encoding="utf-8") as file:
            stored = json.load(file)
    except (OSError, ValueError) as err:
        raise HomeAssistantError(
            "Could not verify saved artwork publication state"
        ) from err

    if stored != {
        "key": key,
        "version": version,
        "minor_version": minor_version,
        "data": expected,
    }:
        raise HomeAssistantError(
            "Saved artwork publication state does not match expected state"
        )
