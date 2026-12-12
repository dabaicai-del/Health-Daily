#!/usr/bin/env python3
"""把对齐好的 3D 立绘 PNG 压成前端用的 WebP。

为什么要单独一步：对齐后的画布是 1024² 透明图，直接进前端每张 700~900KB；
WebP q88 + 768² 后单帧约 60~90KB，转圈四帧（含镜像）总负载可控。

只处理 stage3d-* 三视图，不碰旧立绘；旧图保留，随时可回退。
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
RIG = ROOT / "frontend" / "public" / "avatars" / "rig"
TARGET = 768


def main() -> int:
    names = sorted(p for p in RIG.glob("stage3d-*.png"))
    if not names:
        print("没有找到 stage3d-*.png，先跑 scripts/make_turntable.py")
        return 1
    total = 0
    for src in names:
        img = Image.open(src).convert("RGBA")
        img = img.resize((TARGET, TARGET), Image.LANCZOS)
        out = src.with_suffix(".webp")
        img.save(out, "WEBP", quality=88, method=6)
        size = out.stat().st_size
        total += size
        print(f"{out.name}  {size / 1024:.0f}KB")
    print(f"合计 {total / 1024 / 1024:.2f}MB / {len(names)} 帧")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
