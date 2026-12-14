"""把爪讯图标写进 Android 的 mipmap，替换 Capacitor 默认图标。

跑法：python frontend/scripts/make_android_icons.py
来源：frontend/public/pwa-512.png（和托盘/PWA 同一套形状）
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "public" / "pwa-512.png"
RES = ROOT / "android" / "app" / "src" / "main" / "res"

# Android 各密度下的启动图标边长
SIZES = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}


def round_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    return mask


def main() -> int:
    source = Image.open(SRC).convert("RGBA")
    for folder, size in SIZES.items():
        target = RES / folder
        target.mkdir(parents=True, exist_ok=True)
        icon = source.resize((size, size), Image.LANCZOS)
        icon.save(target / "ic_launcher.png")
        rounded = icon.copy()
        rounded.putalpha(round_mask(size))
        rounded.save(target / "ic_launcher_round.png")
        # 自适应图标的前景（108dp 画布里只占中间 72dp）：这里直接给整张图，
        # 会被系统裁成圆形/方形，我们的图形本身在安全区内。
        icon.save(target / "ic_launcher_foreground.png")
    print(f"wrote {len(SIZES)} densities × 3 icons")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
