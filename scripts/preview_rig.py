#!/usr/bin/env python3
"""
骨架切层自检 —— 把 head/body/tail 三层按某个角度旋转尾巴后重新叠起来，
输出一张对照图。用来在提交前确认「尾巴转动时不与身体断开」。

用法：
    python scripts/preview_rig.py pokemon-cat --origin 26,60 --angles -14,0,14
"""
import argparse
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RIG_DIR = ROOT / "frontend" / "public" / "avatars" / "rig"


def main() -> int:
    ap = argparse.ArgumentParser(description="骨架切层自检图")
    ap.add_argument("prefix", help="皮肤前缀，如 pokemon-cat")
    ap.add_argument("--origin", default="26,60", help="尾巴轴心（百分比），如 26,60")
    ap.add_argument("--angles", default="-16,0,16", help="尾巴旋转角度，逗号分隔")
    ap.add_argument("--size", type=int, default=340, help="每格尺寸")
    ap.add_argument("--out", default=str(ROOT / ".rig-preview.png"))
    args = ap.parse_args()

    try:
        head = Image.open(RIG_DIR / f"{args.prefix}-head.png").convert("RGBA")
        body = Image.open(RIG_DIR / f"{args.prefix}-body.png").convert("RGBA")
        tail = Image.open(RIG_DIR / f"{args.prefix}-tail.png").convert("RGBA")
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    ox, oy = (float(v) for v in args.origin.split(","))
    px = head.width * ox / 100
    py = head.height * oy / 100
    angles = [float(a) for a in args.angles.split(",")]

    sheet = Image.new("RGBA", (args.size * len(angles), args.size), (242, 237, 226, 255))
    for i, ang in enumerate(angles):
        # 以轴心为圆心旋转尾巴层，其余层不动
        rot = tail.rotate(
            -ang, resample=Image.BICUBIC, center=(px, py), fillcolor=(0, 0, 0, 0)
        )
        frame = Image.new("RGBA", head.size, (0, 0, 0, 0))
        frame.alpha_composite(rot)
        frame.alpha_composite(body)
        frame.alpha_composite(head)
        sheet.alpha_composite(frame.resize((args.size, args.size), Image.LANCZOS), (i * args.size, 0))

    sheet.convert("RGB").save(args.out)
    print(f"已输出 {args.out}（角度 {angles}，轴心 {ox}%/{oy}%）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
