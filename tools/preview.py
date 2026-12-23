"""Generate local Frame Dashboard previews."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(
    0, str(ROOT / "custom_components" / "frame_dashboard")
)

from renderer import render


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "--fit",
        choices=["cover", "adaptive"],
        default="adaptive",
    )
    args = parser.parse_args()

    output = (
        ROOT / "previews" /
        f"{args.source.stem}-{args.fit}.jpg"
    )
    output.parent.mkdir(exist_ok=True)

    image = render(
        args.source,
        title="23 december",
        lines=[
            "Onsdag · 3°C · Mulet",
            "18:00  Uppesittarkväll",
            "Diskmaskinen är klar",
            "Ställ ut kärl 2 ikväll",
        ],
        fit=args.fit,
    )

    image.save(
        output,
        format="JPEG",
        quality=95,
        subsampling=0,
    )

    print(output)


if __name__ == "__main__":
    main()
