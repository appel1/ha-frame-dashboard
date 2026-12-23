"""Standalone image renderer for Frame Dashboard."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE = (3840, 2160)
FONT_DIR = Path(__file__).parent / "fonts"


def _font(size: int, bold: bool = False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(str(FONT_DIR / name), size)


def _wrap_text(text, font, max_width):
    """Wrap text to the available pixel width."""
    result = []

    for paragraph in text.split("\n"):
        line = ""

        for word in paragraph.split():
            candidate = f"{line} {word}" if line else word

            if line and font.getlength(candidate) > max_width:
                result.append(line)
                line = word
            else:
                line = candidate

        result.append(line)

    return result


def _panel_color(photo):
    """Derive a dark background color from the photograph."""
    sample = photo.resize((1, 1), Image.Resampling.BOX)
    return tuple(
        max(18, int(c * 0.30))
        for c in sample.getpixel((0, 0))
    )


def render(
    source: Path,
    *,
    title: str,
    lines: list[str],
    fit: str = "adaptive",
    max_upscale: float = 2.0,
    max_crop: float = 0.10,
) -> Image.Image:
    """Render a background image with an information panel."""
    width, height = SIZE

    with Image.open(source) as original:
        photo = ImageOps.exif_transpose(original).convert("RGB")

    pw, ph = photo.size

    cover_scale = max(width / pw, height / ph)
    crop_fraction = 1 - (
        width * height / (pw * ph * cover_scale**2)
    )

    sidebar = fit == "adaptive" and (
        cover_scale > max_upscale or crop_fraction > max_crop
    )

    if sidebar:
        # Reserve enough space for readable information.
        min_panel_width = 1000

        scale = min(
            height / ph,
            (width - min_panel_width) / pw,
            max_upscale,
        )

        photo_width = max(1, round(pw * scale))
        photo_height = max(1, round(ph * scale))

        background = photo.resize(
            (photo_width, photo_height),
            Image.Resampling.LANCZOS,
        )

        canvas = Image.new("RGB", SIZE, _panel_color(photo))

        canvas.paste(
            background,
            (0, (height - photo_height) // 2),
        )

        x = photo_width + 100
        panel_width = width - x - 100
        padding = 0

        title_font = _font(100, bold=True)
        body_font = _font(64)

    else:
        canvas = ImageOps.fit(
            photo,
            SIZE,
            method=Image.Resampling.LANCZOS,
        )

        x = 140
        panel_width = 1300
        padding = 60

        title_font = _font(96, bold=True)
        body_font = _font(58)

    title_rows = _wrap_text(title, title_font, panel_width)

    body_rows = [
        row
        for line in lines
        for row in _wrap_text(line, body_font, panel_width)
    ]

    title_step = int(title_font.size * 1.3)
    body_step = int(body_font.size * 1.5)

    content_height = (
        len(title_rows) * title_step
        + 90
        + len(body_rows) * body_step
    )

    if sidebar:
        y = max(80, (height - content_height) // 2)

    else:
        y = height - content_height - padding - 80

        overlay = Image.new("RGBA", SIZE)
        draw = ImageDraw.Draw(overlay)

        draw.rounded_rectangle(
            (
                x - padding,
                y - padding,
                x + panel_width + padding,
                y + content_height + padding,
            ),
            radius=32,
            fill=(15, 20, 20, 215),
        )

        canvas = Image.alpha_composite(
            canvas.convert("RGBA"), overlay
        ).convert("RGB")

    draw = ImageDraw.Draw(canvas)

    for row in title_rows:
        draw.text(
            (x, y),
            row,
            font=title_font,
            fill="#FFFFFF",
            anchor="lt",
        )
        y += title_step

    y += 20

    draw.line(
        (x, y, x + panel_width, y),
        fill="#8A9290",
        width=2,
    )

    y += 70

    for row in body_rows:
        draw.text(
            (x, y),
            row,
            font=body_font,
            fill="#EEEEEE",
            anchor="lt",
        )
        y += body_step

    return canvas
