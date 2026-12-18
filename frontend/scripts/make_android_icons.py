#!/usr/bin/env python3
"""把微光·独白图标写进 Android 的 mipmap，替换 Capacitor 默认图标。

跑法：python frontend/scripts/make_android_icons.py
来源：frontend/src/assets/brand/pawnews-icon-master.png（完整图标）
      frontend/src/assets/brand/pawnews-mark-master.png（自适应图标前景）
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from icon_assets import adaptive_foreground, circular_mask, load_icon

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "android" / "app" / "src" / "main" / "res"

DENSITIES = {
    "mdpi": 1.0,
    "hdpi": 1.5,
    "xhdpi": 2.0,
    "xxhdpi": 3.0,
    "xxxhdpi": 4.0,
}


def main() -> int:
    icon = load_icon()
    for name, scale in DENSITIES.items():
        folder = RES / f"mipmap-{name}"
        folder.mkdir(parents=True, exist_ok=True)

        # Legacy launcher icon (Android < 8 / launchers without adaptive support).
        size = round(48 * scale)
        legacy = icon.resize((size, size), Image.LANCZOS)
        legacy.save(folder / "ic_launcher.png")
        rounded = legacy.copy()
        rounded.putalpha(circular_mask(size))
        rounded.save(folder / "ic_launcher_round.png")

        # Adaptive foreground: only the mark, transparent, inside the safe zone.
        # A 108dp layer maps to 108 * densityScale pixels; the helper keeps the
        # mark within the 66dp safe circle so launchers may mask it freely.
        fg_size = round(108 * scale)
        adaptive_foreground(fg_size).save(folder / "ic_launcher_foreground.png")

    background = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="ic_launcher_background">#1C332B</color>
</resources>
"""
    (RES / "values" / "ic_launcher_background.xml").write_text(background, encoding="utf-8")
    print(f"wrote {len(DENSITIES)} densities × 3 icons and the adaptive background color")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
