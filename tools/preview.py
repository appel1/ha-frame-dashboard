"""Generate local Frame Dashboard previews."""

import argparse
import sys
import types
from dataclasses import replace
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

# Load standalone modules without importing Home Assistant.
package = types.ModuleType("frame_dashboard")
package.__path__ = [
    str(ROOT / "custom_components" / "frame_dashboard")
]
sys.modules["frame_dashboard"] = package

from frame_dashboard.config import parse_dashboard
from frame_dashboard.renderer import render


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("source", type=Path)

    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT / "examples" / "dashboard.yaml",
    )

    parser.add_argument(
        "--fit",
        choices=["cover", "adaptive"],
    )

    args = parser.parse_args()

    with args.config.open(encoding="utf-8") as file:
        dashboard = parse_dashboard(yaml.safe_load(file))

    if args.fit:
        dashboard = replace(
            dashboard,
            background=replace(
                dashboard.background,
                fit=args.fit,
            ),
        )

    output = (
        ROOT / "previews" /
        f"{args.source.stem}-{dashboard.background.fit}.jpg"
    )

    output.parent.mkdir(exist_ok=True)

    image = render(args.source, dashboard)

    image.save(
        output,
        format="JPEG",
        quality=95,
        subsampling=0,
    )

    print(output)


if __name__ == "__main__":
    main()
