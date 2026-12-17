"""Derive every platform icon from the two brand masters.

The masters live in ``frontend/src/assets/brand``:

- ``pawnews-icon-master.png`` — full rounded tile, transparent corners.
- ``pawnews-mark-master.png`` — cream paw + red message dot on transparency.

All web, Android and desktop icons are derived from these files. If the master
changes, regenerate the committed outputs with the scripts in this folder and
``desktop/assets/make_app_icons.py``. Pillow and numpy are only needed by these
generator scripts, not by the web runtime.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

FRONTEND = Path(__file__).resolve().parent.parent
ICON_MASTER = FRONTEND / "src" / "assets" / "brand" / "pawnews-icon-master.png"
MARK_MASTER = FRONTEND / "src" / "assets" / "brand" / "pawnews-mark-master.png"

# 108dp adaptive layers keep their meaningful content inside a 66dp safe circle.
ADAPTIVE_SAFE_RADIUS = (66 / 108) / 2
# Maskable PWA icons keep content inside the central 80% circle.
MASKABLE_SAFE_RADIUS = 0.39


def load_icon() -> Image.Image:
    return Image.open(ICON_MASTER).convert("RGBA")


def load_mark() -> Image.Image:
    return Image.open(MARK_MASTER).convert("RGBA")


def mark_radius_fraction(mark: Image.Image) -> float:
    """Largest distance from the canvas centre to any mark pixel, over width."""
    alpha = np.asarray(mark)[..., 3]
    ys, xs = np.where(alpha > 8)
    cx = (mark.width - 1) / 2
    cy = (mark.height - 1) / 2
    radius = float(np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2).max())
    return radius / mark.width


def mark_layer(size: int, safe_radius: float) -> Image.Image:
    """Transparent layer with the mark centred and scaled into ``safe_radius``."""
    mark = load_mark()
    mark_side = round(size * safe_radius / mark_radius_fraction(mark))
    mark = mark.resize((mark_side, mark_side), Image.LANCZOS)
    off = (size - mark_side) // 2

    shadow_alpha = mark.split()[3].filter(ImageFilter.GaussianBlur(max(1.0, size * 0.014)))
    shifted = Image.new("L", mark.size, 0)
    shifted.paste(shadow_alpha, (0, max(1, round(size * 0.012))))
    shadow = Image.new("RGBA", mark.size, (4, 13, 10, 0))
    shadow.putalpha(shifted.point(lambda value: round(value * 0.34)))

    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.alpha_composite(shadow, (off, off))
    layer.alpha_composite(mark, (off, off))
    return layer


def background(size: int) -> Image.Image:
    """Full-bleed brand field matching the master icon's lighting."""
    coords = np.mgrid[0:size, 0:size].astype(np.float32)
    x = coords[1] / max(size - 1, 1)
    y = coords[0] / max(size - 1, 1)
    top = np.array([46, 67, 60], dtype=np.float32) * (1 - x[..., None]) + np.array([31, 52, 45], dtype=np.float32) * x[..., None]
    bottom = np.array([30, 51, 44], dtype=np.float32) * (1 - x[..., None]) + np.array([25, 46, 39], dtype=np.float32) * x[..., None]
    rgb = top * (1 - y[..., None]) + bottom * y[..., None]
    rng = np.random.default_rng(17)
    rgb += rng.normal(0.0, 0.8, (size, size, 1)).astype(np.float32)
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")


def compose_mark(size: int, safe_radius: float) -> Image.Image:
    """Full-bleed RGB icon for maskable PWA / iOS touch icons."""
    base = background(size).convert("RGBA")
    return Image.alpha_composite(base, mark_layer(size, safe_radius)).convert("RGB")


def adaptive_foreground(size: int) -> Image.Image:
    """Transparent adaptive-icon foreground (mark + soft shadow)."""
    return mark_layer(size, ADAPTIVE_SAFE_RADIUS)


def circular_mask(size: int) -> Image.Image:
    big = Image.new("L", (size * 4, size * 4), 0)
    from PIL import ImageDraw

    ImageDraw.Draw(big).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    return big.resize((size, size), Image.LANCZOS)
