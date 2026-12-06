"""The brand icons exist in the sizes Home Assistant expects and match the generator."""

from __future__ import annotations

import pytest
from PIL import Image, ImageChops, ImageStat

from scripts.make_icon import BRAND, draw


@pytest.mark.parametrize(("name", "size"), [("icon.png", 256), ("icon@2x.png", 512)])
def test_icon_is_generated(name: str, size: int) -> None:
    """Committed icons are square RGBA PNGs and match scripts/make_icon.py.

    Small differences are tolerated so that a Pillow update with slightly different
    rasterization does not fail; a changed design does.
    """
    with Image.open(BRAND / name) as image:
        assert image.format == "PNG"
        assert image.size == (size, size)
        assert image.mode == "RGBA"
        difference = ImageStat.Stat(ImageChops.difference(image, draw(size))).mean
        assert max(difference) < 1.0, "regenerate with: uv run python scripts/make_icon.py"
