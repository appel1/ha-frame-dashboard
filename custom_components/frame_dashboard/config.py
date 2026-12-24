"""Parse dashboard configuration into rendering models."""

from .models import (
    BackgroundOptions,
    Component,
    Dashboard,
    Divider,
    Heading,
    IconOnly,
    IconText,
    Metric,
    Notice,
    OverlayOptions,
    Row,
    Section,
    Spacer,
    Text,
)


def parse_component(data: dict) -> Component:
    """Parse a single dashboard component."""
    if not isinstance(data, dict):
        raise ValueError("Component must be a mapping")

    kind = data.get("type")
    align = data.get("align", "left")

    if align not in ("left", "center", "right"):
        raise ValueError("Invalid component alignment")

    match kind:
        case "heading":
            return Heading(
                text=data["text"],
                subtitle=data.get("subtitle", ""),
                align=align,
            )

        case "text":
            return Text(text=data["text"], align=align)

        case "icon":
            return IconOnly(icon=data["icon"], align=align)

        case "icon_text":
            return IconText(
                icon=data["icon"],
                text=data["text"],
                align=align,
            )

        case "metric":
            return Metric(
                value=str(data["value"]),
                label=data.get("label", ""),
                icon=data.get("icon", ""),
                align=align,
                label_icon=data.get("label_icon", ""),
            )

        case "notice":
            return Notice(
                text=data["text"],
                subtitle=data.get("subtitle", ""),
                icon=data.get("icon", ""),
                align=align,
            )

        case "row":
            items = tuple(
                parse_component(item)
                for item in data.get("items", [])
            )

            weights = tuple(
                float(weight)
                for weight in data.get("weights", [])
            )

            if weights and len(weights) != len(items):
                raise ValueError(
                    "Row weights must match the number of items"
                )

            if any(
                not 0 < weight < float("inf")
                for weight in weights
            ):
                raise ValueError(
                    "Row weights must be positive and finite"
                )

            return Row(items=items, weights=weights)

        case "divider":
            return Divider()

        case "spacer":
            return Spacer(
                size=data.get("size", "medium"),
            )

        case "section":
            return Section(
                title=data["title"],
                items=tuple(
                    parse_component(item)
                    for item in data.get("items", [])
                ),
            )

        case _:
            raise ValueError(
                f"Unknown component type: {kind!r}"
            )


def parse_dashboard(data: dict) -> Dashboard:
    """Parse a complete dashboard configuration."""
    if not isinstance(data, dict):
        raise ValueError("Dashboard must be a mapping")

    background = BackgroundOptions(
        **data.get("background", {})
    )

    overlay = OverlayOptions(
        **data.get("overlay", {})
    )

    if background.fit not in ("adaptive", "cover"):
        raise ValueError("Invalid background fit")

    if not 0 < background.max_upscale < float("inf"):
        raise ValueError("max_upscale must be positive and finite")

    if not 0 <= background.max_crop <= 1:
        raise ValueError("max_crop must be between 0 and 1")

    if not 0 <= overlay.opacity <= 1:
        raise ValueError("opacity must be between 0 and 1")

    if not 0 < overlay.font_scale < float("inf"):
        raise ValueError("font_scale must be positive and finite")

    if overlay.theme not in ("adaptive", "dark", "light"):
        raise ValueError("Invalid overlay theme")

    if overlay.position not in (
        "auto",
        "top_left",
        "top_right",
        "bottom_left",
        "bottom_right",
    ):
        raise ValueError("Invalid overlay position")

    return Dashboard(
        background=background,
        overlay=overlay,
        items=tuple(
            parse_component(item)
            for item in data.get("items", [])
        ),
    )
