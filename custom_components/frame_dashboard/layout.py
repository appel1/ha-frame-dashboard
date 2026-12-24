"""Measure and arrange dashboard components."""

from dataclasses import dataclass, replace
from functools import lru_cache
from math import ceil
from pathlib import Path

from PIL import ImageFont

from .models import (
    Component,
    Divider,
    Heading,
    IconOnly,
    IconText,
    Metric,
    Notice,
    Row,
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
    x: int = 0
    width: int | None = None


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

        case IconOnly(icon=name):
            return bool(name.strip())

        case Text(text=text) | IconText(text=text):
            return bool(text.strip())

        case Metric(value=value):
            return bool(value.strip())

        case Notice(text=text, subtitle=subtitle):
            return bool(text.strip() or subtitle.strip())

        case Section(items=items) | Row(items=items):
            return any(has_content(child) for child in items)

        case _:
            return False



def element_width(element, width: int) -> int:
    """Return the horizontal extent of a layout element."""
    match element:
        case TextRow():
            left, _, right, _ = element.font.getbbox(
                element.text,
                anchor="lt",
            )
            return ceil(max(
                element.font.getlength(element.text),
                right,
                right - left,
            ))

        case Icon():
            return element.size

        case Separator():
            return element.width if element.width is not None else width


def centered_icon_y(text: TextRow, size: int) -> int:
    """Center an icon against the visible bounds of a text row."""
    _, top, _, bottom = text.font.getbbox(text.text, anchor="lt")
    return text.y + round((top + bottom - size) / 2)


def align_elements(elements, width: int, alignment: str):
    """Align a component while preserving its internal arrangement."""
    if not elements or alignment == "left":
        return elements

    right = max(
        element.x + element_width(element, width)
        for element in elements
    )

    remaining = max(0, width - right)

    offset = (
        remaining // 2
        if alignment == "center"
        else remaining
    )

    return [
        replace(element, x=element.x + offset)
        for element in elements
    ]


def clean_components(items):
    """Remove separators that do not separate visible content."""
    result = []
    pending = []
    seen_content = False

    for item in items:
        if isinstance(item, Divider):
            if seen_content and not any(
                isinstance(child, Divider)
                for child in pending
            ):
                pending.append(item)

        elif isinstance(item, Spacer):
            pending.append(item)

        elif has_content(item):
            result.extend(pending)
            pending.clear()
            result.append(item)
            seen_content = True

    # Preserve explicit trailing spacing, but not trailing dividers.
    result.extend(
        item for item in pending
        if isinstance(item, Spacer)
    )

    return result


def fits_column(item, width: int, scale: float) -> bool:
    """Check whether a component fits without breaking words."""
    if width <= 0:
        return False

    layout = measure((item,), width, scale)

    if any(
        element.x + element_width(element, width) > width
        for element in layout.elements
    ):
        return False

    # Compare against a practically unconstrained measurement.
    # A column may wrap between words, but not split a word.
    natural = measure((item,), 100_000, scale)

    natural_words = [
        word
        for element in natural.elements
        if isinstance(element, TextRow)
        for word in element.text.split()
    ]

    actual_words = [
        word
        for element in layout.elements
        if isinstance(element, TextRow)
        for word in element.text.split()
    ]

    return natural_words == actual_words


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

    def add_aligned_icon(name, x, size, text_index):
        """Insert an icon aligned with the first following text row."""
        text = elements[text_index]
        icon = Icon(name, x, centered_icon_y(text, size), size)
        elements.insert(text_index, icon)

    def visit(item):
        start = len(elements)
        visit_content(item)

        alignment = getattr(item, "align", "left")

        if alignment != "left":
            elements[start:] = align_elements(
                elements[start:],
                width,
                alignment,
            )

    def visit_content(item):
        nonlocal y

        match item:
            case Heading(text=text, subtitle=subtitle):
                add_text(subtitle, 34, "secondary")
                gap(8)
                add_text(text, 76, bold=True)
                gap(24)

            case Text(text=text):
                add_text(text, 54)
                gap(12)

            case IconOnly(icon=name):
                icon_size = scaled(46)
                typeface = font(scaled(54))
                reference = TextRow("00:00", y, typeface, "primary")
                elements.append(
                    Icon(name, 0, centered_icon_y(reference, icon_size),
                         icon_size)
                )
                ascent, descent = typeface.getmetrics()
                y += ascent + descent + scaled(8)
                gap(12)

            case IconText(icon=name, text=text):
                if not text.strip():
                    return

                icon_size = scaled(52)
                indent = icon_size + scaled(28)

                text_index = len(elements)
                add_text(text, 54, indent=indent)
                add_aligned_icon(name, 0, icon_size, text_index)
                gap(12)

            case Metric(value=value, label=label, icon=name):
                if not has_content(item):
                    return

                start = y
                indent = 0

                if name:
                    icon_size = scaled(64)
                    indent = icon_size + scaled(20)

                text_index = len(elements)
                add_text(value, 76, bold=True, indent=indent)

                if name:
                    add_aligned_icon(name, 0, icon_size, text_index)

                if label.strip() and item.label_icon:
                    label_size = scaled(32)
                    label_indent = max(
                        indent,
                        label_size + scaled(12),
                    )

                    text_index = len(elements)
                    add_text(
                        label,
                        36,
                        "secondary",
                        indent=label_indent,
                    )
                    add_aligned_icon(
                        item.label_icon,
                        label_indent - label_size - scaled(12),
                        label_size,
                        text_index,
                    )
                else:
                    add_text(label, 36, "secondary", indent=indent)

                if name:
                    y = max(y, start + icon_size + scaled(8))

                gap(16)

            case Notice(text=text, subtitle=subtitle, icon=name):
                if not has_content(item):
                    return

                start = y
                indent = 0

                if name:
                    icon_size = scaled(46)
                    indent = icon_size + scaled(24)

                text_index = len(elements)
                add_text(text, 54, indent=indent)
                add_text(
                    subtitle,
                    38,
                    "secondary",
                    indent=indent,
                )

                if name:
                    add_aligned_icon(name, 0, icon_size, text_index)

                if name:
                    y = max(y, start + icon_size + scaled(4))

                gap(16)

            case Row(items=children, weights=weights):
                columns = [
                    (child, weight)
                    for child, weight in zip(
                        children,
                        weights or (1.0,) * len(children),
                        strict=True,
                    )
                    if has_content(child)
                ]

                if not columns:
                    return

                column_gap = scaled(40)
                available = width - column_gap * (len(columns) - 1)
                total_weight = sum(weight for _, weight in columns)

                widths = [
                    int(available * weight / total_weight)
                    for _, weight in columns
                ]

                widths[-1] += available - sum(widths)

                # Stack vertically only when content cannot fit.
                if not all(
                    fits_column(child, column_width, scale)
                    for (child, _), column_width in zip(
                        columns, widths, strict=True
                    )
                ):
                    for child, _ in columns:
                        visit(child)
                    return

                offset = 0
                row_height = 0

                for (child, _), column_width in zip(columns, widths, strict=True):
                    child_layout = measure(
                        (child,),
                        column_width,
                        scale,
                    )

                    for element in child_layout.elements:
                        elements.append(
                            replace(
                                element,
                                x=element.x + offset,
                                y=element.y + y,
                            )
                        )

                    row_height = max(
                        row_height,
                        child_layout.height,
                    )

                    offset += column_width + column_gap

                y += row_height

            case Divider():
                gap(16)
                elements.append(Separator(y, width=width))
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
                add_text(title.upper(), 34, "secondary")
                gap(12)

                for child in clean_components(children):
                    visit(child)

    for item in clean_components(items):
        visit(item)

    return Layout(tuple(elements), y)
