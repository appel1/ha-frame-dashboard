"""Measure and arrange dashboard components."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from .models import (
    Component,
    Divider,
    Heading,
    IconText,
    Section,
    Spacer,
    Text,
)

FONT_DIR = Path(__file__).parent / "fonts"


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(str(FONT_DIR / name), size)


@dataclass(frozen=True)
class TextRow:
    text: str
    y: int
    font: ImageFont.FreeTypeFont
    role: str
    x: int = 0


@dataclass(frozen=True)
class Icon:
    name: str
    x: int
    y: int
    size: int


@dataclass(frozen=True)
class Separator:
    y: int


@dataclass(frozen=True)
class Layout:
    elements: tuple[TextRow | Icon | Separator, ...]
    height: int


def wrap_text(text, typeface, max_width):
    """Wrap text, including unusually long words."""
    rows = []

    for paragraph in text.split("\n"):
        line = ""

        for word in paragraph.split():
            candidate = f"{line} {word}" if line else word

            if typeface.getlength(candidate) <= max_width:
                line = candidate
                continue

            if line:
                rows.append(line)
                line = ""

            for char in word:
                if line and typeface.getlength(line + char) > max_width:
                    rows.append(line)
                    line = ""

                line += char

        rows.append(line)

    return rows


def has_content(item: Component) -> bool:
    """Determine whether a component contains visible content."""
    match item:
        case Heading(text=text, subtitle=subtitle):
            return bool(text.strip() or subtitle.strip())

        case Text(text=text) | IconText(text=text):
            return bool(text.strip())

        case Section(items=items):
            return any(has_content(child) for child in items)

        case _:
            return False


def measure(
    items: tuple[Component, ...],
    width: int,
    scale: float = 1.0,
) -> Layout:
    """Calculate the vertical layout of dashboard components."""
    elements = []
    y = 0

    def scaled(value):
        return max(1, round(value * scale))

    def gap(value):
        nonlocal y
        y += scaled(value)

    def add_text(
        text, size, role="primary", bold=False, indent=0
    ):
        nonlocal y

        if not text.strip():
            return

        typeface = font(scaled(size), bold)
        ascent, descent = typeface.getmetrics()
        step = ascent + descent + scaled(8)

        for row in wrap_text(text, typeface, width - indent):
            elements.append(
                TextRow(row, y, typeface, role, indent)
            )
            y += step

    def visit(item):
        nonlocal y

        match item:
            case Heading(text=text, subtitle=subtitle):
                add_text(subtitle, 42, "secondary")
                gap(8)
                add_text(text, 96, bold=True)
                gap(24)

            case Text(text=text):
                add_text(text, 58)
                gap(12)

            case IconText(icon=name, text=text):
                if not text.strip():
                    return

                icon_size = scaled(52)
                indent = icon_size + scaled(28)

                elements.append(
                    Icon(name, 0, y + scaled(4), icon_size)
                )

                add_text(text, 58, indent=indent)
                gap(12)

            case Divider():
                gap(16)
                elements.append(Separator(y))
                gap(24)

            case Spacer(size=size):
                gap({
                    "small": 16,
                    "medium": 32,
                    "large": 64,
                }[size])

            case Section(title=title, items=children):
                if not has_content(item):
                    return

                gap(30)
                add_text(title.upper(), 38, "secondary", True)
                gap(12)

                for child in children:
                    visit(child)

    for item in items:
        visit(item)

    return Layout(tuple(elements), y)
