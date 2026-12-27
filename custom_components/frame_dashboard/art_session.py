"""Asynchronous lifecycle management for an Art Mode connection."""

import asyncio
import logging

from homeassistant.core import HomeAssistant

from .art_client import ArtClient

_LOGGER = logging.getLogger(__name__)


class ArtSession:
    """Run sequential ArtClient operations in the executor."""

    def __init__(self, hass: HomeAssistant, host: str):
        self._hass = hass
        self._host = host
        self._client: ArtClient | None = None
        self._lock = asyncio.Lock()

    async def _execute(self, function, *args):
        future = self._hass.async_add_executor_job(
            function, *args
        )

        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            # Cancellation must not leave an executor operation
            # running while the connection is being closed.
            while not future.done():
                try:
                    await asyncio.shield(future)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break

            if not future.cancelled():
                error = future.exception()

                if error is not None:
                    _LOGGER.debug(
                        "Art operation failed during cancellation",
                        exc_info=error,
                    )

            raise

    async def __aenter__(self):
        if self._client is not None:
            raise RuntimeError("Art session is already open")

        self._client = ArtClient(self._host)

        try:
            await self._execute(self._client.__enter__)
        except BaseException:
            await self._async_close()
            raise

        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self._async_close()

    async def _async_close(self):
        async with self._lock:
            client = self._client
            self._client = None

            if client is not None:
                await self._execute(
                    client.__exit__, None, None, None
                )

    async def run(self, operation: str, *args):
        """Execute one operation on the open connection."""
        async with self._lock:
            if self._client is None:
                raise RuntimeError("Art session is not open")

            return await self._execute(
                getattr(self._client, operation),
                *args,
            )
