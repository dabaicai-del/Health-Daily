#!/usr/bin/env python3
"""
外观加工流水线 —— 「换皮不换骨」的核心工具。

输入：任意一张符合规范的卡通立绘（正面坐姿、纯白/透明底、无水印）
输出：head/body/tail 三张互斥羽化蒙版的透明贴图，直接套进通用骨架动画。

用法：
    python scripts/make_avatar.py <输入图> <输出名> [--head-cut 600]
                                  [--tail none|left|right] [--tail-x 680]
                                  [--tail-y 640] [--feather 12]

切图原则：头颈分界要落在下巴与脖子之间；尾巴只在画面里确实存在独立尾巴时才切出，
否则整只宠物留在 body 层，避免把脸颊或后腿误当尾巴造成黑色缺口。

产物写入 frontend/public/avatars/rig/<输出名>-{head,body,tail}.png
骨架层（CSS 关键帧）与状态映射完全不变，换外观只需替换这三张图。
"""
import argparse
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RIG_DIR = ROOT / "frontend" / "public" / "avatars" / "rig"
CANVAS = 1024


def remove_white_background(img: Image.Image) -> Image.Image:
    """泛洪填充去纯白/浅灰底，描边隔断保证白色毛皮、围巾不被误删。"""
    arr = np.asarray(img.convert("RGB")).astype(np.int16)
    h, w, _ = arr.shape
    mx, mn = arr.max(axis=2), arr.min(axis=2)
    # 放宽到米白/纸张底色；描边会隔断内部白毛，不会被误删。
    bg = (mn >= 205) & ((mx - mn) <= 42)

    seen = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if bg[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if bg[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not seen[ny, nx] and bg[ny, nx]:
                seen[ny, nx] = True
                q.append((ny, nx))

    # 清掉贴着透明背景的白/灰抗锯齿毛边。直接从边界泛洪不够：
    # 描边外侧常有一圈近白像素与背景不连通，叠到深色台面会变成难看的白色虚线。
    dilated = seen.copy()
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            if dy == 0 and dx == 0:
                continue
            shifted = np.zeros_like(seen)
            ys = slice(max(0, dy), h + min(0, dy))
            xs = slice(max(0, dx), w + min(0, dx))
            ysrc = slice(max(0, -dy), h - max(0, dy))
            xsrc = slice(max(0, -dx), w - max(0, dx))
            shifted[ys, xs] = seen[ysrc, xsrc]
            dilated |= shifted
    light_fringe = (mn >= 205) & ((mx - mn) <= 36) & dilated & ~seen
    clear = seen | light_fringe

    alpha = np.where(clear, 0, 255).astype(np.uint8)
    out = Image.fromarray(np.dstack([np.asarray(img.convert("RGB")), alpha]), "RGBA")
    bbox = out.getbbox()
    return out.crop(bbox) if bbox else out


def normalize_canvas(img: Image.Image) -> Image.Image:
    """缩放并居中到 1024×1024 透明画布。"""
    s = min(CANVAS / img.width, CANVAS / img.height)
    sized = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.alpha_composite(sized, ((CANVAS - sized.width) // 2, (CANVAS - sized.height) // 2))
    return canvas


def add_sticker_outline(img: Image.Image, width: int = 5) -> Image.Image:
    """给透明立绘补一圈深色卡边。

    ⚠️ 只在原画**没有**自带描边时才用。卡边是给整张图算 alpha 形态学，
    细线结构（胡须、尾尖绒毛）会被 MaxFilter 胀成一圈黑棍；而且卡边一旦
    在切层前烤进图片，三层各自都带着切口的黑边——尾巴一转就露出黑缝，
    静态时身体压在尾巴上也会有一条深色接缝，正是「断连」的视觉来源。
    原画本身已有深色描边时，务必关掉（默认关）。
    """
    alpha = img.getchannel("A")
    outer = alpha.filter(ImageFilter.MaxFilter(width * 2 + 1))
    inner = alpha.filter(ImageFilter.MinFilter(width))
    edge = ImageChops.subtract(outer, inner)
    outline = Image.new("RGBA", img.size, (42, 27, 20, 255))
    outline.putalpha(edge)
    return Image.alpha_composite(img, outline)


def smoothstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# 内置皮肤的切图预设。骨架动画的 transform-origin 与这些区域配套，
# 新增宠物时可显式传 --head-cut / --tail / --tail-x / --tail-y 覆盖。
PRESETS = {
    "pokemon-cat": {"head_cut": 600, "tail": "left", "tail_x": 260, "tail_y": 520},
    "pokemon-dog": {"head_cut": 650, "tail": "none", "tail_x": 0, "tail_y": 0},
    "pokemon-calico": {"head_cut": 580, "tail": "right", "tail_x": 720, "tail_y": 680},
}


def auto_regions(img: Image.Image, species: str) -> tuple[int, str, int, int]:
    """从归一化立绘的 alpha 轮廓自动推断头颈分界与尾巴方位。

    返回 (head_cut, tail, tail_x, tail_y)，直接喂给 slice_layers。
    这是「建档 API 生成新立绘后无人值守切片」的关键：不能每次手调参数。

    思路：
      - 头颈分界：自下而上扫描各行宽度，头部通常比身体窄；在 45%~68% 高度区间
        找宽度局部最窄的行作为颈部，取该行 Y 作为切点，找不到则用物种预设。
      - 尾巴：把画面按左右 halves 分开，在身体下半部（>45% 高度）比较两侧
        在远离中轴区域（左 <32% / 右 >68%）的像素占比；明显偏一侧则判为该侧，
        并记录该侧像素的起始 X / Y 作为切分起点。两侧都不明显则 none。
    """
    arr = np.asarray(img)
    a = arr[:, :, 3] > 32
    h = img.height
    ys, xs = np.where(a)
    if len(ys) == 0:
        preset = PRESETS.get(f"pokemon-{species}", {"head_cut": 600, "tail": "none", "tail_x": 0, "tail_y": 0})
        return preset["head_cut"], preset["tail"], preset["tail_x"], preset["tail_y"]

    # ---- 头颈分界：45%~68% 高度区间找最窄行 ----
    lo, hi = int(h * 0.45), int(h * 0.68)
    widths = np.array([int(a[y].sum()) for y in range(lo, hi)])
    neck_y = lo + int(widths.argmin())
    # 若最窄行几乎等于最宽行（轮廓变化不明显），退化物种预设
    head_cut = neck_y if widths.max() - widths.min() > h * 0.04 else int(h * 0.58)

    # ---- 尾巴方位：下半部远离中轴的两侧像素占比 ----
    band = a[int(h * 0.45):, :]
    left_band = band[:, : int(h * 0.32)]
    right_band = band[:, int(h * 0.68):]
    left_n, right_n = int(left_band.sum()), int(right_band.sum())
    threshold = max(40, int(band.sum() * 0.02))
    tail, tail_x, tail_y = "none", 0, 0
    if max(left_n, right_n) >= threshold:
        tail = "left" if left_n >= right_n else "right"
        side = left_band if tail == "left" else right_band
        sy, sx = np.where(side)
        offset_y = int(h * 0.45)
        tail_y = int(sy.min()) + offset_y if len(sy) else int(h * 0.55)
        tail_x = int(sx.max()) + 8 if tail == "left" else int(h * 0.68) + int(sx.min()) - 8
    return int(head_cut), tail, int(tail_x), int(tail_y)


def slice_layers(
    img: Image.Image,
    head_cut: int,
    tail: str = "none",
    tail_x: int = 0,
    tail_y: int = 0,
    feather: int = 12,
    tail_root: int = 72,
) -> dict[str, Image.Image]:
    """切出头/身/尾三层。

    头层与身体互斥（头在最上层且位移明显，重叠会露出「双头」）。

    尾巴层采用**根部重叠**：
      - tail_core 是尾巴主体，身体会让出来，保证身体不带着尾巴一起缩放；
      - 再向身体方向多留 tail_root 像素的根部补丁，尾巴层与身体层**都**保留这块。
    这样尾巴旋转时根部始终有内容衔接，不会与身体断连；
    静止时重叠部分同色且被身体（z-index 更高）盖住，看不出接缝。
    """
    base = np.asarray(img).astype(np.float32)
    a = base[:, :, 3]
    yy, xx = np.mgrid[0:CANVAS, 0:CANVAS].astype(np.float32)
    f = max(4, feather)
    root = max(0, tail_root)

    head = 1 - smoothstep(head_cut - f, head_cut + f, yy)

    def tail_region(expand: int) -> np.ndarray:
        if tail == "right":
            return (
                smoothstep(tail_x - expand - f, tail_x - expand + f, xx)
                * smoothstep(tail_y - expand - f, tail_y - expand + f, yy)
            )
        if tail == "left":
            return (
                (1 - smoothstep(tail_x + expand - f, tail_x + expand + f, xx))
                * smoothstep(tail_y - expand - f, tail_y - expand + f, yy)
            )
        return np.zeros_like(head)

    tail_core = tail_region(0) * (1 - head)
    tail_full = tail_region(root) * (1 - head) if tail != "none" else tail_core

    head = head * a / 255
    tail = tail_full * a / 255
    # 身体只让出尾巴主体，根部补丁保留双份，用于衔接旋转
    body = np.clip(a / 255 - head - tail_core * a / 255, 0, 1)

    layers = {}
    for name, mask in (("body", body), ("head", head), ("tail", tail)):
        out = base.copy()
        out[:, :, 3] = mask * 255
        layers[name] = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")
    return layers


def main() -> int:
    ap = argparse.ArgumentParser(description="把卡通立绘加工成可套骨架的三层贴图")
    ap.add_argument("source", type=Path, help="输入立绘路径")
    ap.add_argument("name", help="输出名，如 pet-orange（生成 -head/-body/-tail.png）")
    ap.add_argument("--head-cut", type=int, help="头颈分界 Y 坐标；内置皮肤已有预设")
    ap.add_argument("--tail", choices=("none", "left", "right"), help="尾巴在画面左侧/右侧；无独立尾巴用 none")
    ap.add_argument("--tail-x", type=int, help="尾巴切分起点 X 坐标")
    ap.add_argument("--tail-y", type=int, help="尾巴切分起点 Y 坐标")
    ap.add_argument("--feather", type=int, default=12, help="羽化半径，默认 12px")
    ap.add_argument("--tail-root", type=int, default=72, help="尾巴根部与身体重叠的像素，默认 72；断连时调大")
    ap.add_argument("--outline", type=int, default=0,
                    help="额外卡边宽度（px），仅当原画没有自带描边时使用；默认 0 表示不加")
    ap.add_argument("--auto", action="store_true",
                    help="从轮廓自动推断头颈分界与尾巴方位（建档流程无人值守时用）")
    args = ap.parse_args()

    if not args.source.exists():
        print(f"错误：找不到 {args.source}", file=sys.stderr)
        return 1

    preset = PRESETS.get(args.name, {"head_cut": 600, "tail": "none", "tail_x": 0, "tail_y": 0})
    img = normalize_canvas(remove_white_background(Image.open(args.source)))
    if args.outline > 0:
        img = add_sticker_outline(img, args.outline)

    if args.auto:
        head_cut, tail, tail_x, tail_y = auto_regions(img, args.name)
        print(f"自动推断：head_cut={head_cut} tail={tail} tail_x={tail_x} tail_y={tail_y}")
    else:
        head_cut, tail, tail_x, tail_y = (
            args.head_cut if args.head_cut is not None else preset["head_cut"],
            args.tail if args.tail is not None else preset["tail"],
            args.tail_x if args.tail_x is not None else preset["tail_x"],
            args.tail_y if args.tail_y is not None else preset["tail_y"],
        )
    layers = slice_layers(
        img,
        head_cut=head_cut,
        tail=tail,
        tail_x=tail_x,
        tail_y=tail_y,
        feather=args.feather,
        tail_root=args.tail_root,
    )
    RIG_DIR.mkdir(parents=True, exist_ok=True)
    for name, layer in layers.items():
        path = RIG_DIR / f"{args.name}-{name}.png"
        layer.save(path)
        print(f"已生成 {path.name}")

    # 自检：按真实渲染顺序叠 (尾 → 身 → 头) 还原原图
    comp = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    for name in ("tail", "body", "head"):
        comp = Image.alpha_composite(comp, layers[name])
    diff = np.abs(np.asarray(comp).astype(int) - np.asarray(img).astype(int)).mean()
    print(f"拼合误差 {diff:.2f}/255（<2 视为无缝）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
