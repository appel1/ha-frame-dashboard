"""Publish and restore dashboard artwork."""

import asyncio
import logging
from hashlib import sha256

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from samsungtvws import exceptions
from websocket import (
    WebSocketConnectionClosedException,
    WebSocketTimeoutException,
)

from .art_client import (
    ArtClient,
    Artwork,
    ArtworkMetadata,
    ArtworkVerificationError,
    UploadedArtwork,
)
from .storage import PublicationState, PublicationStorage

_LOGGER = logging.getLogger(__name__)

MAX_TRACKED_IMAGES = 5


def _current(
    host: str,
    known_metadata: dict[str, ArtworkMetadata] | None = None,
) -> tuple[Artwork, bool]:
    """Read current artwork and verify ownership in one connection."""
    with ArtClient(host) as client:
        artwork = client.current()

        metadata = (
            known_metadata.get(artwork.content_id)
            if known_metadata is not None
            else None
        )

        if metadata is None:
            return artwork, False

        actual = client.metadata(artwork.content_id)

        if client.current() != artwork:
            raise ManualSelectionError(
                "Current artwork changed during verification"
            )

        return artwork, actual == metadata


def _upload(
    host: str,
    image: bytes,
    expected: Artwork,
) -> UploadedArtwork:
    with ArtClient(host) as client:
        if client.current() != expected:
            raise ManualSelectionError(
                "Current artwork changed before upload"
            )

        return client.upload(image)


def _select(
    host: str,
    artwork: Artwork,
    expected: Artwork,
    expected_metadata: ArtworkMetadata | None = None,
    target_metadata: ArtworkMetadata | None = None,
) -> Artwork:
    with ArtClient(host) as client:
        if client.current() != expected:
            raise ManualSelectionError(
                "Current artwork changed before selection"
            )

        inventory = (
            client.available()
            if expected_metadata is not None
            or target_metadata is not None
            else []
        )

        if (
            expected_metadata is not None
            and ArtClient.metadata_from_inventory(
                expected.content_id,
                inventory,
            ) != expected_metadata
        ):
            raise ManualSelectionError(
                "Current artwork identity changed before selection"
            )

        if (
            target_metadata is not None
            and ArtClient.metadata_from_inventory(
                artwork.content_id,
                inventory,
            ) != target_metadata
        ):
            raise ArtworkVerificationError(
                "Target artwork identity changed before selection"
            )

        if client.current() != expected:
            raise ManualSelectionError(
                "Current artwork changed during verification"
            )

        client.select(artwork)

        return client.current()


def _delete(
    host: str,
    content_id: str,
    expected_id: str,
    metadata: ArtworkMetadata,
) -> None:
    with ArtClient(host) as client:
        if client.current().content_id != expected_id:
            raise HomeAssistantError(
                "Current artwork changed before cleanup"
            )

        actual = client.metadata(content_id)

        if actual is None:
            return

        if actual != metadata:
            raise ArtworkVerificationError(
                f"Artwork identity changed for {content_id}"
            )

        if client.current().content_id != expected_id:
            raise HomeAssistantError(
                "Current artwork changed during cleanup"
            )

        client.delete(content_id)


class TVUnavailableError(HomeAssistantError):
    """The TV could not be reached."""


class ManualSelectionError(HomeAssistantError):
    """The user has selected artwork outside Frame Dashboard."""


class Publisher:
    """Manage dashboard artwork for one TV."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        storage: PublicationStorage,
    ):
        self._hass = hass
        self._host = host
        self._storage = storage
        self._lock = asyncio.Lock()

    async def _run(self, function, *args):
        try:
            return await self._hass.async_add_executor_job(
                function,
                self._host,
                *args,
            )
        except exceptions.UnauthorizedError as err:
            raise HomeAssistantError(
                "TV rejected Art Mode authorization"
            ) from err
        except (
            OSError,
            exceptions.ConnectionFailure,
            WebSocketConnectionClosedException,
            WebSocketTimeoutException,
        ) as err:
            raise TVUnavailableError(
                "Art Mode connection unavailable"
            ) from err

    async def _async_current(
        self,
        state: PublicationState | None = None,
    ) -> tuple[Artwork, bool]:
        """Read current artwork with optional ownership verification."""
        metadata = (
            {
                content_id: value
                for content_id, value in state.image_metadata.items()
                if content_id in state.owned_images
            }
            if state is not None
            else None
        )

        return await self._run(_current, metadata)

    async def async_has_pending_upload(self) -> bool:
        """Return whether an uncertain artwork upload is pending."""
        async with self._lock:
            state = await self._storage.async_load()
            return state.upload_pending

    async def async_check_ready(
        self,
        *,
        only_if_owned: bool = False,
    ) -> None:
        """Check whether publication is possible without changing the TV."""
        async with self._lock:
            state = (
                await self._storage.async_load()
                if only_if_owned
                else None
            )

            _, owned = await self._async_current(state)

            if only_if_owned and not owned:
                raise ManualSelectionError(
                    "The current artwork is not owned by Frame Dashboard"
                )

    async def async_publish(
        self,
        image: bytes,
        *,
        only_if_owned: bool = False,
    ) -> None:
        """Publish a rendered dashboard."""
        async with self._lock:
            state = await self._storage.async_load()
            current, owned = await self._async_current(state)

            if only_if_owned and not owned:
                raise ManualSelectionError(
                    "The current artwork is not owned by Frame Dashboard"
                )

            digest = sha256(image).hexdigest()

            if (
                current.content_id == state.active_image
                and owned
                and digest == state.active_hash
            ):
                _LOGGER.debug("Dashboard is unchanged")
                return

            if state.upload_pending:
                raise HomeAssistantError(
                    "A previous artwork upload has an uncertain outcome. "
                    "Inspect the TV artwork library, then press "
                    "'Acknowledge uncertain upload' under Configuration "
                    "on the Frame Dashboard device page before publishing again."
                )

            if not owned:
                state.original = current
                await self._storage.async_save(state)

            elif state.original is None:
                raise HomeAssistantError(
                    "Original artwork is unknown"
                )

            if len(state.image_metadata) >= MAX_TRACKED_IMAGES:
                await self._async_cleanup(
                    state,
                    keep=current.content_id,
                )

                if len(state.image_metadata) >= MAX_TRACKED_IMAGES:
                    raise HomeAssistantError(
                        "Dashboard artwork limit reached. "
                        "Previous uploads could not be safely removed."
                    )

            state.upload_pending = True
            await self._storage.async_save(state)

            uploaded = await self._run(
                _upload,
                image,
                current,
            )
            content_id = uploaded.content_id

            if (
                not content_id
                or content_id == current.content_id
                or content_id in state.owned_images
                or (
                    state.original is not None
                    and content_id == state.original.content_id
                )
            ):
                raise HomeAssistantError(
                    "TV returned an unexpected artwork ID"
                )

            state.owned_images.add(content_id)
            state.image_metadata[content_id] = uploaded.metadata
            state.upload_pending = False
            await self._storage.async_save(state)

            selected = await self._run(
                _select,
                Artwork(content_id),
                current,
                (
                    state.image_metadata[current.content_id]
                    if owned
                    else None
                ),
                uploaded.metadata,
            )

            if selected.content_id != content_id:
                raise HomeAssistantError(
                    "TV did not confirm dashboard selection"
                )

            state.active_image = content_id
            state.active_hash = digest

            await self._storage.async_save(state)

            _LOGGER.info(
                "Published dashboard artwork %s",
                content_id,
            )

            await self._async_cleanup(
                state,
                keep=content_id,
            )

    async def async_acknowledge_pending_upload(self) -> None:
        """Clear an uncertain upload after manual inspection."""
        async with self._lock:
            state = await self._storage.async_load()

            if not state.upload_pending:
                return

            state.upload_pending = False
            await self._storage.async_save(state)

            _LOGGER.info("Pending artwork upload acknowledged")

    async def async_restore(self) -> None:
        """Restore the original artwork."""
        async with self._lock:
            state = await self._storage.async_load()
            current, owned = await self._async_current(state)

            if not owned:
                _LOGGER.info(
                    "Dashboard is not currently displayed"
                )
                return

            if state.original is None:
                raise HomeAssistantError(
                    "Original artwork is unknown"
                )

            selected = await self._run(
                _select,
                state.original,
                current,
                state.image_metadata[current.content_id],
            )

            if selected.content_id != state.original.content_id:
                raise HomeAssistantError(
                    "TV did not confirm artwork restoration"
                )

            state.active_image = None
            state.active_hash = None

            await self._storage.async_save(state)

            await self._async_cleanup(
                state,
                keep=selected.content_id,
            )

            if not state.owned_images:
                state.original = None
                await self._storage.async_save(state)

            _LOGGER.info("Original artwork restored")

    async def _async_cleanup(self, state, keep: str) -> None:
        """Remove previously uploaded dashboard images."""
        protected = {keep}

        if state.original is not None:
            protected.add(state.original.content_id)

        for content_id in sorted(
            state.owned_images - protected
        ):
            metadata = state.image_metadata.get(content_id)

            if metadata is None:
                _LOGGER.debug(
                    "Leaving unverified artwork %s on TV",
                    content_id,
                )
                continue

            try:
                await self._run(
                    _delete,
                    content_id,
                    keep,
                    metadata,
                )
            except ArtworkVerificationError:
                _LOGGER.warning(
                    "Leaving artwork %s with unverifiable identity on TV",
                    content_id,
                )
                continue

            except Exception:
                _LOGGER.warning(
                    "Could not remove dashboard artwork %s",
                    content_id,
                    exc_info=True,
                )
                break

            state.owned_images.discard(content_id)
            state.image_metadata.pop(content_id, None)
            await self._storage.async_save(state)
