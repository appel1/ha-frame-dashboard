"""Background image discovery and selection."""

import os
from pathlib import Path

MEDIA_ROOT = Path("/media")
DEFAULT_BACKGROUND_DIR = MEDIA_ROOT / "frame_dashboard"

SUPPORTED_EXTENSIONS = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
})


def validate_directory(directory: Path) -> Path:
    """Validate a background directory."""
    if not directory.is_absolute():
        raise ValueError("An absolute directory path is required")

    root = MEDIA_ROOT.resolve()
    directory = directory.resolve(strict=True)

    if not directory.is_relative_to(root):
        raise ValueError("Background directory must be under /media")

    if not directory.is_dir():
        raise ValueError("Background path is not a directory")

    if not os.access(directory, os.R_OK | os.X_OK):
        raise ValueError("Background directory is not readable")

    return directory


def list_backgrounds(
    directory: Path,
    recursive: bool = False,
) -> list[Path]:
    """Discover supported background images."""
    directory = validate_directory(directory)

    images = []

    for root, dirs, files in os.walk(
        directory,
        followlinks=False,
    ):
        root = Path(root)

        dirs[:] = [
            name for name in dirs
            if not (root / name).is_symlink()
        ] if recursive else []

        for name in files:
            path = root / name

            if (
                path.suffix.lower() in SUPPORTED_EXTENSIONS
                and not path.is_symlink()
                and path.is_file()
                and path.resolve().is_relative_to(directory)
            ):
                images.append(path)

    return sorted(images)


def select_background(
    directory: Path,
    filename: str | None = None,
    recursive: bool = False,
) -> Path:
    """Select an image from the configured library."""
    directory = validate_directory(directory)
    backgrounds = list_backgrounds(directory, recursive)

    if not backgrounds:
        raise ValueError(
            f"No supported images found in {directory}"
        )

    if filename is None:
        return backgrounds[0]

    for path in backgrounds:
        if path.relative_to(directory).as_posix() == filename:
            return path

    raise ValueError(f"Background image not found: {filename}")
