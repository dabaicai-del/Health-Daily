"""生成 PWA 图标（一次性脚本，产物 frontend/public/pwa-*.png 入库）。

用和托盘图标同一套形状（墨绿圆角底 + 象牙色肉垫），保证任务栏、托盘、主屏幕上是同一个标识。
跑法：`python frontend/scripts/make_pwa_icons.py`
"""

from pathlib import Path

from PIL import Image, ImageDraw

BG = (28, 51, 43, 255)      # --ink
FG = (242, 237, 226, 255)   # --bg
OUT = Path(__file__).resolve().parent.parent / "public"


def draw_icon(size: int, padding_ratio: float) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad = int(size * padding_ratio)
    # Android 的 maskable 图标会被裁成圆形/方形，内容必须留在中间安全区
    draw.rounded_rectangle(
        [pad, pad, size - 1 - pad, size - 1 - pad],
        radius=int((size - 2 * pad) * 0.22),
        fill=BG,
    )
    # 肉垫：一个掌心 + 三个脚趾，按比例缩放
    inner = size - 2 * pad
    cx, cy = size / 2, size / 2

    def rel(x: float, y: float) -> tuple[float, float]:
        return cx + (x - 0.5) * inner, cy + (y - 0.5) * inner

    def ellipse(x0, y0, x1, y1):
        a, b = rel(x0, y0)
        c, d = rel(x1, y1)
        draw.ellipse([a, b, c, d], fill=FG)

    ellipse(0.34, 0.50, 0.66, 0.80)   # 掌心
    ellipse(0.20, 0.30, 0.38, 0.48)   # 左趾
    ellipse(0.42, 0.24, 0.58, 0.42)   # 中趾
    ellipse(0.62, 0.30, 0.80, 0.48)   # 右趾
    return image


for size, pad in ((192, 0.08), (512, 0.08), (512, 0.22)):
    name = f"pwa-{size}.png" if pad < 0.1 else f"pwa-maskable-{size}.png"
    draw_icon(size, pad).save(OUT / name)
    print(f"{(OUT / name).name} {(OUT / name).stat().st_size} bytes")
