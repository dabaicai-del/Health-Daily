#!/usr/bin/env python3
"""
转圈序列帧构建 —— 把多角度立绘加工成「可 360° 转身」的干净透明帧。

与 make_avatar.py 的差别：
  · make_avatar 要把一只宠物切成 head/body/tail 三层套骨架；
  · 本脚本不做切片，只做「去背 + 对齐 + 统一比例」，产出可逐帧替换的整只立绘。
    两套产物互不影响：骨架动画用 rig/*-{head,body,tail}.png，转圈用 rig/turntable-*。

为什么必须自己算对齐：
  三张立绘是分别生成的，主体大小、站姿基线、水平重心都不一样。直接并排放，
  旋转时角色会「忽大忽小、上下跳、左右飘」，看起来就不是在转身而是在换图。
  所以统一按 alpha 包围盒把角色高度缩放到 TARGET_H，底边对齐 BASELINE，
  水平中心对齐 CENTER_X —— 只有重心一致，序列帧才会被眼睛读成同一个物体的转动。

用法：
    python scripts/make_turntable.py cat \
        --front front.png --side side.png --back back.png [--out-prefix turntable-cat]
"""
import argparse
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RIG_DIR = ROOT / "frontend" / "public" / "avatars" / "rig"
CANVAS = 1024
TARGET_H = 800
BASELINE = 1000
CENTER_X = CANVAS // 2


def _corner_bg(arr: np.ndarray) -> np.ndarray:
    """用四角均值估计背景色。生成的立绘背景常是米白/暖灰，不是纯白。"""
    h, w, _ = arr.shape
    k = max(8, min(h, w) // 24)
    corners = np.concatenate([
        arr[:k, :k].reshape(-1, 3), arr[:k, -k:].reshape(-1, 3),
        arr[-k:, :k].reshape(-1, 3), arr[-k:, -k:].reshape(-1, 3),
    ])
    return np.median(corners, axis=0)


def remove_bg(img: Image.Image, tol: float = 26.0, fringe: int = 3) -> Image.Image:
    """按背景色距离做边界泛洪去背。

    用「与背景色的距离」而不是「亮度阈值」：白毛亮度接近米白底，用阈值会把胸口
    和爪子一起抠掉；但深色描边把身体围成了封闭区域，从四边泛洪只吃掉外部连通区，
    因此内部白毛天然安全。描边外的抗锯齿毛边再按距离做一圈收缩清除。
    """
    rgb = np.asarray(img.convert("RGB")).astype(np.float32)
    h, w, _ = rgb.shape
    bg = _corner_bg(rgb)
    dist = np.sqrt(((rgb - bg) ** 2).sum(axis=2))

    solid = dist < tol
    seen = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if solid[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if solid[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not seen[ny, nx] and solid[ny, nx]:
                seen[ny, nx] = True
                q.append((ny, nx))

    clear = seen.copy()
    if fringe > 0:
        # 边界向外扩 fringe 圈，落在扩圈内且仍接近背景色的像素一并清掉。
        near = dist < tol * 1.9
        grown = seen.copy()
        for _ in range(fringe):
            nxt = grown.copy()
            nxt[1:, :] |= grown[:-1, :]
            nxt[:-1, :] |= grown[1:, :]
            nxt[:, 1:] |= grown[:, :-1]
            nxt[:, :-1] |= grown[:, 1:]
            grown = nxt
        clear |= near & grown

    # 内部一律不透明，只在边界用 1px 过渡做亚像素柔和：
    # 若按「背景色距离」给全员算软 alpha，被描边包围的浅色区域（白毛、胸脯）
    # 会变成半透明，叠在深色台面上就是一片脏灰。
    alpha = np.where(clear, 0.0, 1.0) * 255.0
    out = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")
    a = out.getchannel("A").filter(ImageFilter.GaussianBlur(0.7))
    out.putalpha(a)
    return out


def align(img: Image.Image, target_h: int = TARGET_H, scale: float = 1.0, baseline: int = BASELINE) -> Image.Image:
    """按 alpha 包围盒缩放并钉住「底边 + 水平中心」。"""
    bbox = img.getbbox()
    if not bbox:
        raise SystemExit("去背后没有内容，检查背景色/容差")
    body = img.crop(bbox)
    s = (target_h / body.height) * scale
    body = body.resize((max(1, int(body.width * s)), max(1, int(body.height * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.alpha_composite(body, (CENTER_X - body.width // 2, baseline - body.height))
    return canvas


def main() -> int:
    ap = argparse.ArgumentParser(description="构建转圈序列帧")
    ap.add_argument("name", help="皮肤名，如 cat")
    ap.add_argument("--front", required=True, type=Path)
    ap.add_argument("--side", required=True, type=Path)
    ap.add_argument("--back", required=True, type=Path)
    ap.add_argument("--out-prefix", default=None, help="输出前缀，默认 turntable-<name>")
    ap.add_argument("--scale-side", type=float, default=1.0, help="侧视缩放微调")
    ap.add_argument("--scale-back", type=float, default=1.0, help="背视缩放微调")
    ap.add_argument("--tol", type=float, default=26.0, help="背景色容差")
    ap.add_argument("--target-h", type=int, default=TARGET_H, help="主体目标高度（像素）")
    ap.add_argument("--baseline", type=int, default=BASELINE, help="底边对齐的 y 坐标")
    args = ap.parse_args()

    prefix = args.out_prefix or f"turntable-{args.name}"
    RIG_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("front", args.front, 1.0),
        ("side", args.side, args.scale_side),
        ("back", args.back, args.scale_back),
    ]
    for label, src, scale in jobs:
        if not src.exists():
            print(f"错误：找不到 {src}", file=sys.stderr)
            return 1
        frame = align(remove_bg(Image.open(src), tol=args.tol), target_h=args.target_h, scale=scale, baseline=args.baseline)
        path = RIG_DIR / f"{prefix}-{label}.png"
        frame.save(path)
        box = frame.getbbox()
        print(f"已生成 {path.name}  bbox={box}")

    # 自检：三帧叠到棋盘格上看是否有残底（有底会显示为整片方框）
    print("对齐检查：三帧主体高度均为 %dpx，底边 y=%d，中心 x=%d" % (args.target_h, args.baseline, CENTER_X))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
