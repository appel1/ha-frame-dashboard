"""Samsung Art Mode communication."""

import logging
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from PIL import Image
from samsungtvws import SamsungTVWS, exceptions

_LOGGER = logging.getLogger(__name__)


class ArtModeError(RuntimeError):
    """The TV is not available in Art Mode."""


class ArtworkVerificationError(RuntimeError):
    """Artwork identity could not be verified."""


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


@dataclass(frozen=True)
class UploadedArtwork:
    """An uploaded artwork with verified identity metadata."""

    content_id: str
    metadata: ArtworkMetadata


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

    def available(self) -> list[dict]:
        """Return the available artwork inventory."""
        self.require_art_mode()
        result = self._art.available()

        if not isinstance(result, list):
            raise ArtworkVerificationError(
                "Invalid artwork inventory"
            )

        for item in result:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("content_id"), str)
                or not item["content_id"]
            ):
                raise ArtworkVerificationError(
                    "Invalid artwork inventory entry"
                )

        return result

    def metadata(self, content_id: str) -> ArtworkMetadata | None:
        """Return consistent identity metadata for an artwork."""
        return self.metadata_from_inventory(
            content_id,
            self.available(),
        )

    @staticmethod
    def metadata_from_inventory(
        content_id: str,
        inventory: list[dict],
    ) -> ArtworkMetadata | None:
        """Resolve identity metadata from a validated inventory."""
        matches = [
            item for item in inventory
            if item["content_id"] == content_id
        ]

        if not matches:
            return None

        metadata = set()

        for item in matches:
            image_date = item.get("image_date")
            width = item.get("width")
            height = item.get("height")
            content_type = item.get("content_type")

            if (
                not isinstance(image_date, str)
                or not image_date
                or type(width) is not int
                or width <= 0
                or type(height) is not int
                or height <= 0
                or not isinstance(content_type, str)
                or not content_type
            ):
                raise ArtworkVerificationError(
                    f"Incomplete artwork metadata for {content_id}"
                )

            metadata.add(ArtworkMetadata(
                image_date=image_date,
                width=width,
                height=height,
                content_type=content_type,
            ))

        if len(metadata) != 1:
            raise ArtworkVerificationError(
                f"Conflicting artwork metadata for {content_id}"
            )

        return metadata.pop()

    def upload(self, image: bytes) -> UploadedArtwork:
        """Upload and verify a JPEG without selecting it."""
        self.require_art_mode()

        with Image.open(BytesIO(image)) as source:
            if source.format != "JPEG":
                raise ValueError("Expected a JPEG image")

            width, height = source.size

        existing_ids = {
            item["content_id"] for item in self.available()
        }

        image_date = datetime.now().strftime(
            "%Y:%m:%d %H:%M:%S"
        )

        expected = ArtworkMetadata(
            image_date=image_date,
            width=width,
            height=height,
            content_type="mobile",
        )

        self.require_art_mode()

        content_id = self._art.upload(
            image,
            matte="none",
            portrait_matte="none",
            file_type="jpg",
            date=image_date,
        )

        if (
            not isinstance(content_id, str)
            or not content_id
            or content_id in existing_ids
        ):
            raise ArtworkVerificationError(
                "TV returned an unexpected artwork ID"
            )

        if self.metadata(content_id) != expected:
            raise ArtworkVerificationError(
                f"Could not verify uploaded artwork {content_id}"
            )

        return UploadedArtwork(
            content_id=content_id,
            metadata=expected,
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
