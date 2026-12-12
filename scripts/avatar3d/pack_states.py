#!/usr/bin/env python3
"""把六态 3D 立绘去背、按统一比例尺摆到同一张画布上，输出前端用的 WebP。

为什么要手动缩放系数：AI 生成时每张的构图都不一样（躺下的猫在画面里可能和坐着的一样高），
只按包围盒统一高度会把"趴着"放大成"站着"。这里以 idle 为基准（高度 900px），
按状态给一个系数，保证切换状态时角色不会突然变大变小。
系数是美术参数，改完重跑即可。
"""
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from make_turntable import remove_bg  # noqa: E402

SRC = ROOT / "runs" / "avatar3d" / "gen"
OUT = ROOT / "frontend" / "public" / "avatars" / "stage3d"
CANVAS = 1024
BASE_H = 900
BASELINE = 1012
CENTER = 512
EXPORT = 768

STATES = ["idle", "eating", "sleeping", "playing", "alert", "abnormal"]
SCALE = {
    "cat": {"idle": 1.0, "eating": 0.96, "sleeping": 0.8, "playing": 1.05, "alert": 1.0, "abnormal": 0.92},
    "dog": {"idle": 1.0, "eating": 0.98, "sleeping": 0.95, "playing": 1.04, "alert": 1.0, "abnormal": 0.92},
}


def place(src: Path, height: int) -> Image.Image:
    img = remove_bg(Image.open(src))
    bbox = img.getbbox()
    if not bbox:
        raise SystemExit(f"去背后没有内容：{src}")
    body = img.crop(bbox)
    scale = height / body.height
    body = body.resize((max(1, round(body.width * scale)), height), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.alpha_composite(body, (CENTER - body.width // 2, BASELINE - body.height))
    return canvas


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for species, scales in SCALE.items():
        for state in STATES:
            src = SRC / f"{species}-{'front' if state == 'idle' else state}.png"
            if not src.exists():
                print(f"跳过（缺图）：{src.name}")
                continue
            frame = place(src, round(BASE_H * scales[state]))
            small = frame.resize((EXPORT, EXPORT), Image.LANCZOS)
            out = OUT / f"{species}-{state}.webp"
            small.save(out, "WEBP", quality=88, method=6)
            size = out.stat().st_size
            total += size
            print(f"{out.name}  {size / 1024:.0f}KB")
    print(f"合计 {total / 1024 / 1024:.2f}MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
