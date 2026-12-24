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

from .art_client import ArtClient, Artwork
from .storage import PublicationStorage

_LOGGER = logging.getLogger(__name__)


def _current(host: str) -> Artwork:
    with ArtClient(host) as client:
        return client.current()


def _upload(
    host: str,
    image: bytes,
    expected: Artwork,
) -> str:
    with ArtClient(host) as client:
        if client.current() != expected:
            raise HomeAssistantError(
                "Current artwork changed before upload"
            )

        return client.upload(image)


def _select(
    host: str,
    artwork: Artwork,
    expected: Artwork,
) -> Artwork:
    with ArtClient(host) as client:
        if client.current() != expected:
            raise HomeAssistantError(
                "Current artwork changed before selection"
            )

        client.select(artwork)

        return client.current()


def _delete(
    host: str,
    content_id: str,
    expected_id: str,
) -> None:
    with ArtClient(host) as client:
        if client.current().content_id != expected_id:
            raise HomeAssistantError(
                "Current artwork changed before cleanup"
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

    async def async_check_ready(
        self,
        *,
        only_if_owned: bool = False,
    ) -> None:
        """Check whether publication is possible without changing the TV."""
        async with self._lock:
            current = await self._run(_current)

            if only_if_owned:
                state = await self._storage.async_load()

                if current.content_id not in state.owned_images:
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
            current = await self._run(_current)

            if (
                only_if_owned
                and current.content_id not in state.owned_images
            ):
                raise ManualSelectionError(
                    "The current artwork is not owned by Frame Dashboard"
                )

            digest = sha256(image).hexdigest()

            if (
                current.content_id == state.active_image
                and current.content_id in state.owned_images
                and digest == state.active_hash
            ):
                _LOGGER.debug("Dashboard is unchanged")
                return

            if current.content_id not in state.owned_images:
                state.original = current
                await self._storage.async_save(state)

            elif state.original is None:
                raise HomeAssistantError(
                    "Original artwork is unknown"
                )

            content_id = await self._run(
                _upload,
                image,
                current,
            )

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
            await self._storage.async_save(state)

            selected = await self._run(
                _select,
                Artwork(content_id),
                current,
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

    async def async_restore(self) -> None:
        """Restore the original artwork."""
        async with self._lock:
            state = await self._storage.async_load()
            current = await self._run(_current)

            if current.content_id not in state.owned_images:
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
            try:
                await self._run(
                    _delete,
                    content_id,
                    keep,
                )
            except Exception:
                _LOGGER.warning(
                    "Could not remove dashboard artwork %s",
                    content_id,
                    exc_info=True,
                )
                break

            state.owned_images.discard(content_id)
            await self._storage.async_save(state)
