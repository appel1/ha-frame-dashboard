"""Publish and restore dashboard artwork."""

import asyncio
import logging
from contextlib import AsyncExitStack
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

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
from .art_session import ArtSession
from .storage import (
    PublicationPhase,
    PublicationState,
    PublicationStorage,
    PublicationTransaction,
)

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


def _recovery_snapshot(
    host: str,
    content_id: str,
) -> tuple[Artwork, ArtworkMetadata | None]:
    """Read the identity and current selection without modifying the TV."""
    with ArtClient(host) as client:
        current = client.current()
        metadata = client.metadata(content_id)

        if client.current() != current:
            raise ArtworkVerificationError(
                "Current artwork changed during publication recovery"
            )

        return current, metadata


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
        return await self._async_tv_call(
            self._hass.async_add_executor_job(
                function, self._host, *args
            )
        )

    @staticmethod
    async def _async_tv_call(awaitable):
        try:
            return await awaitable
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

    @staticmethod
    def _has_pending_upload(state: PublicationState) -> bool:
        return state.upload_pending or any(
            not transaction.finished
            for transaction in state.transactions
        )

    @staticmethod
    def _advance_transaction(
        state: PublicationState,
        transaction: PublicationTransaction,
        phase: PublicationPhase,
        **changes,
    ) -> PublicationTransaction:
        updated = replace(transaction, phase=phase, **changes)
        state.transactions[state.transactions.index(transaction)] = updated
        state.prune_transactions()
        return updated

    async def _async_recover_publication(
        self, state: PublicationState
    ) -> None:
        """Reconcile a persistent transaction without modifying the TV."""
        pending = [
            transaction for transaction in state.transactions
            if not transaction.finished
        ]

        if len(pending) != 1:
            return

        transaction = pending[0]
        phase = transaction.phase

        if phase == PublicationPhase.PREPARED:
            # UPLOADING must be durably saved before invoking the upload.
            if transaction.content_id is not None or state.upload_pending:
                return

            self._advance_transaction(
                state, transaction, PublicationPhase.ABANDONED
            )
            await self._storage.async_save(state)
            return

        content_id = transaction.content_id
        expected = transaction.expected_metadata

        # A timestamp alone is not sufficient to claim an unknown upload.
        if (
            not isinstance(content_id, str)
            or not content_id
            or content_id in transaction.existing_ids
            or content_id == transaction.previous_artwork.content_id
            or state.original is None
            or content_id == state.original.content_id
        ):
            return

        if phase == PublicationPhase.UPLOADING:
            # The upload returned an ID but verification was interrupted.
            # Do not accept an ID already registered to other artwork.
            if (
                content_id in state.owned_images
                or content_id in state.image_metadata
            ):
                return

        elif phase in (
            PublicationPhase.UPLOADED,
            PublicationPhase.SELECTING,
        ):
            if (
                content_id not in state.owned_images
                or state.image_metadata.get(content_id) != expected
            ):
                return
        else:
            return

        current, actual = await self._run(
            _recovery_snapshot, content_id
        )

        if actual is None:
            # An unverified upload may not be visible in the inventory yet.
            # An already verified image may simply have been removed.
            if (
                phase == PublicationPhase.UPLOADING
                or current.content_id == content_id
            ):
                return

        elif actual != expected:
            return

        else:
            state.owned_images.add(content_id)
            state.image_metadata[content_id] = expected

        if current.content_id == content_id:
            state.active_image = content_id
            state.active_hash = transaction.image_hash
            result = PublicationPhase.COMPLETED
        else:
            # Preserve the current selection. The verified image remains
            # registered for normal cleanup after a later publication.
            result = PublicationPhase.ABANDONED

        self._advance_transaction(state, transaction, result)
        state.upload_pending = False
        await self._storage.async_save(state)

        _LOGGER.info(
            "Recovered dashboard publication %s: %s",
            transaction.transaction_id,
            result.value,
        )

    @staticmethod
    def _require_no_pending_upload(state: PublicationState) -> None:
        if Publisher._has_pending_upload(state):
            raise HomeAssistantError(
                "A previous artwork upload has an uncertain outcome. "
                "Inspect the TV artwork library, then press "
                "'Acknowledge uncertain upload' under Configuration "
                "on the Frame Dashboard device page before publishing again."
            )

    async def _async_upload_transaction(
        self,
        state: PublicationState,
        image: bytes,
        digest: str,
        current: Artwork,
        owned: bool,
    ) -> tuple[PublicationTransaction, UploadedArtwork]:
        """Prepare, persist, upload and register verified artwork."""
        async with AsyncExitStack() as stack:
            session = await self._async_tv_call(
                stack.enter_async_context(
                    ArtSession(self._hass, self._host)
                )
            )
            prepared = await self._async_tv_call(
                session.run("prepare_upload", image)
            )

            transaction = PublicationTransaction(
                transaction_id=uuid4().hex,
                created_at=datetime.now(UTC).isoformat(),
                image_hash=digest,
                expected_metadata=prepared.metadata,
                existing_ids=prepared.existing_ids,
                previous_artwork=current,
            )
            state.transactions.append(transaction)
            state.prune_transactions()
            await self._storage.async_save(state)

            transaction = self._advance_transaction(
                state, transaction, PublicationPhase.UPLOADING
            )
            state.upload_pending = True
            await self._storage.async_save(state)

            try:
                unchanged = await self._async_tv_call(
                    session.run(
                        "verify_upload_context",
                        prepared,
                        current,
                        state.image_metadata[current.content_id]
                        if owned else None,
                    )
                )
                if not unchanged:
                    raise ManualSelectionError(
                        "Current artwork changed before upload"
                    )
            except Exception:
                # The actual upload has not been invoked.
                self._advance_transaction(
                    state, transaction, PublicationPhase.ABANDONED
                )
                state.upload_pending = False
                await self._storage.async_save(state)
                raise

            content_id = await self._async_tv_call(
                session.run("transfer_prepared", image, prepared)
            )

            if (
                not isinstance(content_id, str)
                or not content_id
                or content_id == current.content_id
                or content_id in state.owned_images
                or content_id in state.image_metadata
                or content_id in prepared.existing_ids
                or (
                    state.original is not None
                    and content_id == state.original.content_id
                )
            ):
                raise ArtworkVerificationError(
                    "TV returned an unexpected artwork ID"
                )

            # Preserve the returned ID before making another TV request.
            # It is not owned artwork until metadata verification succeeds.
            transaction = self._advance_transaction(
                state,
                transaction,
                PublicationPhase.UPLOADING,
                content_id=content_id,
            )
            await self._storage.async_save(state)

            uploaded = await self._async_tv_call(
                session.run("verify_prepared_upload", content_id, prepared)
            )
            if (
                uploaded.content_id != content_id
                or uploaded.metadata != prepared.metadata
            ):
                raise ArtworkVerificationError(
                    "TV returned an unexpected artwork identity"
                )

            state.owned_images.add(content_id)
            state.image_metadata[content_id] = uploaded.metadata
            transaction = self._advance_transaction(
                state,
                transaction,
                PublicationPhase.UPLOADED,
                content_id=content_id,
            )
            await self._storage.async_save(state)

            return transaction, uploaded

    async def async_has_pending_upload(self) -> bool:
        """Return whether an uncertain artwork upload is pending."""
        async with self._lock:
            state = await self._storage.async_load()
            return self._has_pending_upload(state)

    async def async_check_ready(
        self,
        *,
        only_if_owned: bool = False,
    ) -> None:
        """Check whether publication is possible without changing the TV."""
        async with self._lock:
            state = await self._storage.async_load()
            await self._async_recover_publication(state)
            self._require_no_pending_upload(state)

            _, owned = await self._async_current(
                state if only_if_owned else None
            )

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
            await self._async_recover_publication(state)
            self._require_no_pending_upload(state)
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

            transaction, uploaded = await self._async_upload_transaction(
                state, image, digest, current, owned
            )
            content_id = uploaded.content_id

            transaction = self._advance_transaction(
                state, transaction, PublicationPhase.SELECTING
            )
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
            self._advance_transaction(
                state, transaction, PublicationPhase.COMPLETED
            )
            state.upload_pending = False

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

            if not self._has_pending_upload(state):
                return

            state.transactions = [
                transaction if transaction.finished else replace(
                    transaction, phase=PublicationPhase.ABANDONED
                )
                for transaction in state.transactions
            ]
            state.prune_transactions()
            state.upload_pending = False
            await self._storage.async_save(state)

            _LOGGER.info("Pending artwork upload acknowledged")

    async def async_restore(self) -> None:
        """Restore the original artwork."""
        async with self._lock:
            state = await self._storage.async_load()
            await self._async_recover_publication(state)

            if any(not transaction.finished for transaction in state.transactions):
                raise HomeAssistantError(
                    "Acknowledge the unfinished publication before restoring artwork"
                )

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
