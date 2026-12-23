"""Standalone image renderer for Frame Dashboard."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from .icons import draw_icon
from .layout import Icon, Separator, TextRow, measure
from .models import Dashboard

SIZE = (3840, 2160)


def _panel_color(photo, theme):
    """Determine panel background color."""
    if theme == "dark":
        return (22, 26, 26)

    if theme == "light":
        return (240, 238, 232)

    sample = photo.resize((1, 1), Image.Resampling.BOX)

    return tuple(
        max(18, int(c * 0.30))
        for c in sample.getpixel((0, 0))
    )


def render(
    source: Path,
    dashboard: Dashboard,
) -> Image.Image:
    """Render a configured dashboard."""
    width, height = SIZE
    background = dashboard.background
    options = dashboard.overlay

    with Image.open(source) as original:
        photo = ImageOps.exif_transpose(original).convert("RGB")

    pw, ph = photo.size

    cover_scale = max(width / pw, height / ph)
    crop_fraction = 1 - (
        width * height / (pw * ph * cover_scale**2)
    )

    sidebar = background.fit == "adaptive" and (
        cover_scale > background.max_upscale
        or crop_fraction > background.max_crop
    )

    panel_color = _panel_color(photo, options.theme)

    if options.theme == "light":
        primary = "#202422"
        secondary = "#515955"
        separator = "#A0A5A0"
    else:
        primary = "#F5F5F2"
        secondary = "#C0CAC5"
        separator = "#737E78"

    if sidebar:
        scale = min(
            height / ph,
            (width - 1000) / pw,
            background.max_upscale,
        )

        photo_width = max(1, round(pw * scale))
        photo_height = max(1, round(ph * scale))

        resized = photo.resize(
            (photo_width, photo_height),
            Image.Resampling.LANCZOS,
        )

        canvas = Image.new("RGB", SIZE, panel_color)

        canvas.paste(
            resized,
            (0, (height - photo_height) // 2),
        )

        available_width = width - photo_width
        panel_width = min(available_width - 200, 1500)
        x = photo_width + (available_width - panel_width) // 2
        max_height = height - 160

    else:
        canvas = ImageOps.fit(
            photo,
            SIZE,
            method=Image.Resampling.LANCZOS,
        )

        panel_width = 1200
        max_height = height - 280

    # Measure before drawing.
    scale = options.font_scale
    layout = measure(dashboard.items, panel_width, scale)

    # Reduce text size if the content is too tall.
    min_scale = min(scale, 0.65)

    while layout.height > max_height and scale > min_scale:
        scale = max(min_scale, scale * 0.9)
        layout = measure(dashboard.items, panel_width, scale)

    if layout.height > max_height:
        raise ValueError(
            "Dashboard content does not fit the available space"
        )

    if not layout.elements:
        return canvas

    if sidebar:
        y = (height - layout.height) // 2

    else:
        margin = 80
        padding = 60

        position = options.position

        if position == "auto":
            position = "bottom_left"

        x = (
            width - margin - padding - panel_width
            if position.endswith("right")
            else margin + padding
        )

        y = (
            margin + padding
            if position.startswith("top")
            else height - margin - padding - layout.height
        )

        overlay = Image.new("RGBA", SIZE)
        draw = ImageDraw.Draw(overlay)

        draw.rounded_rectangle(
            (
                x - padding,
                y - padding,
                x + panel_width + padding,
                y + layout.height + padding,
            ),
            radius=32,
            fill=(
                *panel_color,
                round(options.opacity * 255),
            ),
        )

        canvas = Image.alpha_composite(
            canvas.convert("RGBA"),
            overlay,
        ).convert("RGB")

    draw = ImageDraw.Draw(canvas)

    for element in layout.elements:
        match element:
            case TextRow():
                draw.text(
                    (x + element.x, y + element.y),
                    element.text,
                    font=element.font,
                    fill=(
                        secondary
                        if element.role == "secondary"
                        else primary
                    ),
                    anchor="lt",
                )

            case Icon():
                draw_icon(
                    draw,
                    element.name,
                    x + element.x,
                    y + element.y,
                    element.size,
                    secondary,
                )

            case Separator():
                draw.line(
                    (
                        x + element.x,
                        y + element.y,
                        x + element.x + (
                            element.width
                            if element.width is not None
                            else panel_width
                        ),
                        y + element.y,
                    ),
                    fill=separator,
                    width=2,
                )

    return canvas
