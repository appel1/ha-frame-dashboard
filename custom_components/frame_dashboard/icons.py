"""Scalable monochrome dashboard icons."""

from PIL import ImageDraw


def draw_icon(
    draw: ImageDraw.ImageDraw,
    name: str,
    x: int,
    y: int,
    size: int,
    color,
) -> None:
    """Draw an icon using a normalized 24x24 coordinate system."""

    scale = size / 24
    stroke = max(2, round(scale * 1.8))

    def point(px, py):
        return (
            round(x + px * scale),
            round(y + py * scale),
        )

    def bounds(x1, y1, x2, y2):
        return (*point(x1, y1), *point(x2, y2))

    def line(*points):
        draw.line(
            [point(*p) for p in points],
            fill=color,
            width=stroke,
            joint="curve",
        )

    def circle(cx, cy, radius):
        draw.ellipse(
            bounds(
                cx - radius, cy - radius,
                cx + radius, cy + radius,
            ),
            outline=color,
            width=stroke,
        )

    def rectangle(x1, y1, x2, y2, radius=2):
        draw.rounded_rectangle(
            bounds(x1, y1, x2, y2),
            radius=round(radius * scale),
            outline=color,
            width=stroke,
        )

    match name:
        case "check-circle":
            circle(12, 12, 9)
            line((7, 12), (10.5, 15.5), (17, 9))

        case "thermometer":
            line((9, 14), (9, 5))
            draw.arc(
                bounds(9, 2, 15, 8),
                180, 360,
                fill=color,
                width=stroke,
            )
            line((15, 5), (15, 14))
            draw.arc(
                bounds(6, 12, 18, 24),
                300, 240,
                fill=color,
                width=stroke,
            )
            line((12, 8), (12, 18))
            circle(12, 18, 1.5)

        case "clock":
            circle(12, 12, 9)
            line((12, 6), (12, 12), (16, 14))

        case "calendar":
            rectangle(3, 5, 21, 21)
            line((3, 10), (21, 10))
            line((8, 3), (8, 7))
            line((16, 3), (16, 7))

        case "sun":
            circle(12, 12, 4.5)

            for start, end in (
                ((12, 1), (12, 4)),
                ((12, 20), (12, 23)),
                ((1, 12), (4, 12)),
                ((20, 12), (23, 12)),
                ((4, 4), (6, 6)),
                ((18, 18), (20, 20)),
                ((4, 20), (6, 18)),
                ((18, 6), (20, 4)),
            ):
                line(start, end)

        case "cloud":
            draw.arc(
                bounds(2, 9, 12, 19),
                90, 270,
                fill=color,
                width=stroke,
            )
            draw.arc(
                bounds(6, 3, 18, 15),
                180, 360,
                fill=color,
                width=stroke,
            )
            draw.arc(
                bounds(13, 9, 23, 19),
                270, 90,
                fill=color,
                width=stroke,
            )
            line((7, 19), (18, 19))

        case "trash" | "trash-2":
            line((3, 6), (21, 6))
            line((9, 6), (9, 3), (15, 3), (15, 6))
            line((5, 6), (6, 21), (18, 21), (19, 6))
            line((10, 10), (10, 17))
            line((14, 10), (14, 17))

        case "washing-machine":
            rectangle(3, 2, 21, 22)
            line((3, 7), (21, 7))
            circle(12, 14, 5)
            line((6, 4.5), (8, 4.5))
            line((16, 4.5), (18, 4.5))

        case "zap":
            line(
                (13, 2), (4, 14), (11, 14),
                (10, 22), (20, 10), (13, 10),
                (13, 2),
            )

        case "battery-charging":
            rectangle(2, 6, 20, 18)
            line((23, 10), (23, 14))
            line((12, 8), (8, 13), (13, 13), (11, 16))

        case "door-open":
            line((3, 22), (22, 22))
            line((6, 22), (6, 3), (19, 3), (19, 22))
            line((6, 3), (15, 6), (15, 20), (6, 22))
            circle(12, 13, 0.6)

        case _:
            # Unknown icons must not prevent rendering.
            circle(12, 12, 8)
            circle(12, 12, 1)
