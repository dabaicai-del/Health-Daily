"""把立绘 PNG 转成 WebP：体积约降到 1/15，画面尺寸与透明度保持不变。

为什么值得做：public/avatars 下 22 张 1024×1024 PNG 合计 20 MB，
页面一进首屏就要拉 3~6 张（姿态图 + 骨架分层），等于几 MB 的下载。
同尺寸 WebP（q86，保留 alpha）实测单张 50~100 KB，肉眼看不出差别。

用法：
  python scripts/optimize_avatar_assets.py            # 转换并删除原 PNG
  python scripts/optimize_avatar_assets.py --keep-png # 只产出 WebP，保留原图

脚本会逐张比较 PNG 与 WebP 的平均绝对误差（MAE），超过 3/255 视为质量不合格并中止，
避免「体积下来了、画面糊了」。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AVATAR_DIR = ROOT / "frontend" / "public" / "avatars"


def mean_abs_error(a, b) -> float:
    """按合成到背景后再比：透明区域的 RGB 在 WebP 里会被改写，
    直接比 RGBA 会把「看不见的差异」算成几十的误差，误判质量不合格。"""
    from PIL import Image, ImageChops, ImageStat

    worst = 0.0
    for bg in ((255, 255, 255), (27, 46, 38)):  # 浅色纸底 / 深色主题底
        canvas_a = Image.new("RGB", a.size, bg)
        canvas_a.paste(a, mask=a.split()[3])
        canvas_b = Image.new("RGB", b.size, bg)
        canvas_b.paste(b, mask=b.split()[3])
        diff = ImageChops.difference(canvas_a, canvas_b)
        worst = max(worst, sum(ImageStat.Stat(diff).mean) / 3)
    return worst


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quality", type=int, default=86)
    parser.add_argument("--keep-png", action="store_true", help="保留原 PNG")
    parser.add_argument("--max-mae", type=float, default=3.0, help="允许的平均绝对误差上限（0~255）")
    args = parser.parse_args()

    from PIL import Image

    files = sorted(AVATAR_DIR.rglob("*.png"))
    if not files:
        print("没有找到 PNG，检查目录:", AVATAR_DIR)
        return 1

    before = 0
    after = 0
    worst = (0.0, "")
    for path in files:
        with Image.open(path) as raw:
            image = raw.convert("RGBA")
        target = path.with_suffix(".webp")
        before += os.path.getsize(path)
        image.save(target, "WEBP", quality=args.quality, method=4, exact=True)
        after += os.path.getsize(target)

        with Image.open(target) as back:
            mae = mean_abs_error(image, back.convert("RGBA"))
        if mae > args.max_mae:
            print(f"质量不合格 {path.name}: MAE={mae:.2f} > {args.max_mae}")
            return 2
        if mae > worst[0]:
            worst = (mae, path.name)
        if not args.keep_png:
            path.unlink()

    print(f"转换 {len(files)} 张：{before / 1048576:.1f} MB → {after / 1048576:.1f} MB "
          f"（{after / before * 100:.0f}%）")
    print(f"最大误差 {worst[0]:.2f}/255（{worst[1]}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
