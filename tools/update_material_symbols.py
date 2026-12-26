# /// script
# requires-python = ">=3.13"
# dependencies = ["fonttools==4.69.1"]
# ///
"""Download and generate the bundled Material Symbols font."""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlretrieve

import fontTools
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

REVISION = "10ecc14790612ca8fd164e3f4ffe9c16fc50d5b7"
BASE_URL = (
    "https://raw.githubusercontent.com/google/material-design-icons/"
    f"{REVISION}"
)
FONT_NAME = "MaterialSymbolsOutlined"
SOURCE_NAME = f"{FONT_NAME}%5BFILL%2CGRAD%2Copsz%2Cwght%5D"

TARGET = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
    / "fonts"
)

AXES = {
    "FILL": 0,
    "GRAD": 0,
    "opsz": 24,
    "wght": 400,
}


def main():
    """Generate and validate the static font."""
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        source = directory / "variable.ttf"
        target = directory / f"{FONT_NAME}.ttf"
        codepoints = directory / f"{FONT_NAME}.codepoints"
        license_file = directory / "LICENSE-material-symbols.txt"

        urlretrieve(
            f"{BASE_URL}/variablefont/{SOURCE_NAME}.ttf",
            source,
        )
        urlretrieve(
            f"{BASE_URL}/variablefont/{SOURCE_NAME}.codepoints",
            codepoints,
        )
        urlretrieve(f"{BASE_URL}/LICENSE", license_file)

        with TTFont(source, recalcTimestamp=False) as font:
            cmap = font.getBestCmap()
            glyphs = font.getGlyphOrder()
            copyright_notice = font["name"].getDebugName(0)

            static = instantiateVariableFont(
                font, AXES, updateFontNames=True
            )
            static.save(target)

        with TTFont(target) as font:
            assert "fvar" not in font
            assert font.getBestCmap() == cmap
            assert font.getGlyphOrder() == glyphs

        names = {
            name: int(value, 16)
            for name, value in (
                line.split()
                for line in codepoints.read_text().splitlines()
                if line.strip()
            )
        }

        assert set(names.values()) <= set(cmap)

        for path in (target, codepoints, license_file):
            (TARGET / path.name).write_bytes(path.read_bytes())

        axes = "\n".join(
            f"  {name} = {value}"
            for name, value in AXES.items()
        )

        (TARGET / f"{FONT_NAME}.source.txt").write_text(
            f"Material Symbols Outlined\n"
            f"{copyright_notice}\n\n"
            f"Source: https://github.com/google/material-design-icons\n"
            f"Revision: {REVISION}\n"
            f"License: Apache License 2.0\n\n"
            f"Modified: converted from variable to static TrueType font.\n"
            f"FontTools version: {fontTools.__version__}\n\n"
            f"Font axes:\n{axes}\n\n"
            f"All original glyphs and Unicode mappings retained.\n",
            encoding="utf-8",
        )

        print(f"Named icons: {len(names)}")
        print(f"Glyphs: {len(glyphs)}")
        print(f"Font size: {target.stat().st_size / 1024**2:.2f} MiB")
        print(f"Updated {TARGET}")


if __name__ == "__main__":
    main()
