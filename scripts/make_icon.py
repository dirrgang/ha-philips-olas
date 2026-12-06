"""Generate the brand icons (custom_components/philips_olas/brand/).

Draws a ceiling fan seen from below: three swept blades around a lit centre on a
rounded square. Deliberately generic: no Philips or Signify trademark, no wave or
shield motif. Rendered at 4x and downsampled for anti-aliasing. Same approach as
home-assistant-cycling-gear-advisor. Run: ``uv run python scripts/make_icon.py``.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

BRAND = Path(__file__).resolve().parents[1] / "custom_components" / "philips_olas" / "brand"
BACKGROUND = (0, 121, 107, 255)
FOREGROUND = (255, 255, 255, 255)
LIGHT = (255, 213, 79, 255)
BLADES = 3


def _blade(angle: float, center: float, inner: float, outer: float) -> list[tuple[float, float]]:
    """Outline of one paddle blade in relative coordinates (0..1), slightly swept."""
    steps = 160
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        r = inner + (outer - inner) * t
        sweep = angle + 0.30 * t  # blades lean back against the rotation
        # Narrow at the hub, widest towards the tip, rounded end.
        half = 0.035 + 0.075 * math.sin(math.pi / 2 * min(1.0, t / 0.75))
        if t > 0.75:
            half *= math.sqrt(max(0.0, 1 - ((t - 0.75) / 0.25) ** 2))
        dx, dy = math.cos(sweep), math.sin(sweep)
        nx, ny = -dy, dx
        x, y = center + r * dx, center + r * dy
        left.append((x + nx * half, y + ny * half))
        right.append((x - nx * half, y - ny * half))
    return left + right[::-1]


def draw(size: int) -> Image.Image:
    """Icon of the given edge length."""
    scale = 4
    s = size * scale
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=BACKGROUND)

    def p(x: float, y: float) -> tuple[int, int]:
        return round(x * s), round(y * s)

    c = 0.5
    for k in range(BLADES):
        angle = -math.pi / 2 + k * 2 * math.pi / BLADES
        d.polygon([p(x, y) for x, y in _blade(angle, c, 0.08, 0.41)], fill=FOREGROUND)
    hub = 0.15
    d.ellipse((*p(c - hub, c - hub), *p(c + hub, c + hub)), fill=FOREGROUND)
    lamp = 0.105
    d.ellipse((*p(c - lamp, c - lamp), *p(c + lamp, c + lamp)), fill=LIGHT)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    """Write icon.png (256 px) and icon@2x.png (512 px)."""
    BRAND.mkdir(parents=True, exist_ok=True)
    draw(256).save(BRAND / "icon.png", optimize=True)
    draw(512).save(BRAND / "icon@2x.png", optimize=True)


if __name__ == "__main__":
    main()
