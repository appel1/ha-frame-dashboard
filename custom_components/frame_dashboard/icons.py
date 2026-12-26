"""Render Material Symbols Outlined dashboard icons."""

from functools import lru_cache
from pathlib import Path

from PIL import ImageDraw, ImageFont

FONT_DIR = Path(__file__).parent / "fonts"
FONT_PATH = FONT_DIR / "MaterialSymbolsOutlined.ttf"
CODEPOINTS_PATH = FONT_DIR / "MaterialSymbolsOutlined.codepoints"
FALLBACK_ICON = "help_outline"


@lru_cache(maxsize=1)
def _codepoints() -> dict[str, str]:
    """Load the mapping from icon names to Unicode characters."""
    return {
        name: chr(int(value, 16))
        for name, value in (
            line.split()
            for line in CODEPOINTS_PATH.read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip()
        )
    }


@lru_cache(maxsize=64)
def _font(size: int) -> ImageFont.FreeTypeFont:
    """Load and cache the icon font for the requested size."""
    return ImageFont.truetype(str(FONT_PATH), size)



@lru_cache(maxsize=1024)
def _glyph_bounds(
    glyph: str, size: int
) -> tuple[int, int, int, int]:
    """Return the visible pixel bounds of a glyph."""
    mask, (x, y) = _font(size).getmask2(glyph, mode="L")
    bounds = mask.getbbox()

    if bounds is None:
        return (0, 0, 0, 0)

    left, top, right, bottom = bounds
    return (left + x, top + y, right + x, bottom + y)


def draw_icon(
    draw: ImageDraw.ImageDraw,
    name: str,
    x: int,
    y: int,
    size: int,
    color,
) -> None:
    """Draw a Material Symbol centered within the icon area."""
    if size <= 0:
        return

    codepoints = _codepoints()
    glyph = codepoints.get(name, codepoints[FALLBACK_ICON])
    font = _font(size)

    left, top, right, bottom = _glyph_bounds(glyph, size)

    draw.text(
        (
            x + (size - (right - left)) // 2 - left,
            y + (size - (bottom - top)) // 2 - top,
        ),
        glyph,
        font=font,
        fill=color,
    )
