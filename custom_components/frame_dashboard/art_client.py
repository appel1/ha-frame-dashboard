"""Samsung Art Mode communication."""

import logging
from dataclasses import dataclass

from samsungtvws import SamsungTVWS, exceptions

_LOGGER = logging.getLogger(__name__)


class ArtModeError(RuntimeError):
    """The TV is not available in Art Mode."""


@dataclass(frozen=True)
class Artwork:
    content_id: str
    category_id: str | None = None


@dataclass(frozen=True)
class ArtworkMetadata:
    """Identity metadata for a verified uploaded artwork."""

    image_date: str
    width: int
    height: int
    content_type: str


class ArtClient:
    """Synchronous client for Samsung Art Mode."""

    def __init__(self, host: str):
        self._art = SamsungTVWS(
            host=host,
            port=8002,
            timeout=30,
            name="Frame Dashboard",
        ).art()

    def __enter__(self):
        try:
            self._art.open()
            self.require_art_mode()
        except Exception:
            self._close()
            raise

        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self._close()

    def _close(self) -> None:
        """Close the connection without masking operation results."""
        try:
            self._art.close()
        except Exception:
            _LOGGER.warning(
                "Could not close Art Mode connection",
                exc_info=True,
            )

    def require_art_mode(self) -> None:
        """Ensure that Art Mode is currently active."""
        if self._art.get_artmode() != "on":
            raise ArtModeError("TV is not in Art Mode")

    def current(self) -> Artwork:
        """Return the currently displayed artwork."""
        self.require_art_mode()

        result = self._art.get_current()

        return Artwork(
            content_id=result["content_id"],
            category_id=result.get("category_id"),
        )

    def upload(self, image: bytes) -> str:
        """Upload a JPEG without explicitly selecting it."""
        self.require_art_mode()

        return self._art.upload(
            image,
            matte="none",
            portrait_matte="none",
            file_type="jpg",
            date="2026:01:02 03:04:05",
        )

    def select(self, artwork: Artwork) -> None:
        """Select artwork while Art Mode is active."""
        self.require_art_mode()

        self._art.select_image(
            artwork.content_id,
            category=artwork.category_id,
        )

    def delete(self, content_id: str) -> None:
        """Delete an image that is not currently displayed."""
        if self.current().content_id == content_id:
            raise RuntimeError(
                "Cannot delete the currently displayed artwork"
            )

        self.require_art_mode()

        if not self._art.delete(content_id):
            raise exceptions.ResponseError(
                f"TV did not confirm deletion of {content_id}"
            )
