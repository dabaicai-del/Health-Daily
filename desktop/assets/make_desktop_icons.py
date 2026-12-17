"""从品牌主图生成桌面快捷方式、窗口和托盘图标。

跑法：`python desktop/assets/make_desktop_icons.py`

来源：`frontend/src/assets/brand/pawnews-icon-master.png`。产物：
`icon.ico`（Windows exe/快捷方式）、`icon.png`（Electron 窗口）、`tray.png`（托盘）。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SOURCE = ROOT / "frontend" / "src" / "assets" / "brand" / "pawnews-icon-master.png"


def main() -> int:
    icon = Image.open(SOURCE).convert("RGBA")
    icon.resize((512, 512), Image.LANCZOS).save(HERE / "icon.png")
    icon.save(
        HERE / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    icon.resize((32, 32), Image.LANCZOS).save(HERE / "tray.png")
    print("wrote desktop icon.ico, icon.png and tray.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
