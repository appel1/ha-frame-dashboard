"""Discover and select dashboard background images."""

from pathlib import Path

SUPPORTED_EXTENSIONS = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
})


def list_backgrounds(directory: Path) -> list[Path]:
    """List supported background images."""
    if not directory.is_dir():
        raise ValueError(
            f"Background directory does not exist: {directory}"
        )

    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file()
        and not path.is_symlink()
        and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def select_background(
    directory: Path,
    filename: str | None = None,
) -> Path:
    """Select a background image."""
    backgrounds = list_backgrounds(directory)

    if not backgrounds:
        raise ValueError(
            f"No supported images found in {directory}"
        )

    if filename is None:
        return backgrounds[0]

    for path in backgrounds:
        if path.name == filename:
            return path

    raise ValueError(f"Background image not found: {filename}")
