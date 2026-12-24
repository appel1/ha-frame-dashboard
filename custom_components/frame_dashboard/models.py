"""Rendering models for Frame Dashboard."""

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class BackgroundOptions:
    """Background image settings."""

    fit: Literal["adaptive", "cover"] = "adaptive"
    max_upscale: float = 2.0
    max_crop: float = 0.10


@dataclass(frozen=True)
class OverlayOptions:
    """Information panel appearance."""

    position: Literal[
        "auto",
        "top_left",
        "top_right",
        "bottom_left",
        "bottom_right",
    ] = "auto"

    theme: Literal["adaptive", "dark", "light"] = "adaptive"
    opacity: float = 0.85
    font_scale: float = 1.0


@dataclass(frozen=True)
class Heading:
    """Prominent heading with optional subtitle."""

    text: str
    subtitle: str = ""
    align: Literal["left", "center", "right"] = "left"


@dataclass(frozen=True)
class Text:
    """Plain text."""

    text: str
    align: Literal["left", "center", "right"] = "left"


@dataclass(frozen=True)
class IconText:
    """Text accompanied by an icon."""

    icon: str
    text: str
    align: Literal["left", "center", "right"] = "left"


@dataclass(frozen=True)
class IconOnly:
    """Standalone icon."""

    icon: str
    align: Literal["left", "center", "right"] = "left"


@dataclass(frozen=True)
class Divider:
    """Visual separator."""


@dataclass(frozen=True)
class Spacer:
    """Vertical spacing."""

    size: Literal["small", "medium", "large"] = "medium"


@dataclass(frozen=True)
class Section:
    """Group of related information."""

    title: str
    items: tuple["Component", ...] = ()


@dataclass(frozen=True)
class Metric:
    """Prominent value with optional icons and label."""

    value: str
    label: str = ""
    icon: str = ""
    align: Literal["left", "center", "right"] = "left"
    label_icon: str = ""


@dataclass(frozen=True)
class Notice:
    """Message with optional supporting information."""

    text: str
    subtitle: str = ""
    icon: str = ""
    align: Literal["left", "center", "right"] = "left"


@dataclass(frozen=True)
class Row:
    """Horizontally arranged components."""

    items: tuple["Component", ...] = ()
    weights: tuple[float, ...] = ()


Component = (
    Heading | Text | IconOnly | IconText | Divider | Spacer
    | Section | Metric | Notice | Row
)


@dataclass(frozen=True)
class Dashboard:
    """Complete rendering configuration and content."""

    background: BackgroundOptions = field(
        default_factory=BackgroundOptions
    )
    overlay: OverlayOptions = field(
        default_factory=OverlayOptions
    )
    items: tuple[Component, ...] = ()
