"""Generate the web/PWA icon files from the brand masters.

Run from the repository root (or any directory):
    python frontend/scripts/make_pwa_icons.py

Sources are ``src/assets/brand/pawnews-icon-master.png`` and
``pawnews-mark-master.png``; the generated files in ``public/`` are committed.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from icon_assets import (
    MASKABLE_SAFE_RADIUS,
    compose_mark,
    load_icon,
)

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"


def main() -> int:
    icon = load_icon()
    for size in (192, 512):
        icon.resize((size, size), Image.LANCZOS).save(PUBLIC / f"pwa-{size}.png")

    # Maskable and iOS touch icons must be full-bleed: the OS is responsible for masking.
    compose_mark(512, MASKABLE_SAFE_RADIUS).save(PUBLIC / "pwa-maskable-512.png")
    compose_mark(180, MASKABLE_SAFE_RADIUS).save(PUBLIC / "apple-touch-icon.png")

    for size in (16, 32, 48):
        icon.resize((size, size), Image.LANCZOS).save(PUBLIC / f"favicon-{size}.png")
    # Multi-resolution .ico for browser tabs and older Windows shells.
    icon.save(PUBLIC / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    print("wrote PWA, touch and favicon assets to", PUBLIC)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
