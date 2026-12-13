"""生成托盘图标（一次性脚本，产物 desktop/assets/tray.png 入库）。

为什么用代码画而不是找一张图：托盘图标只有 16–32 px，从立绘缩放会糊成一团。
这里用两个形状（墨绿圆角底 + 象牙色肉垫）保证 16 px 下仍然认得出。

跑法：`python desktop/assets/make_tray_icon.py`
"""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 32
BG = (28, 51, 43, 255)        # --ink #1c332b
FG = (242, 237, 226, 255)     # --bg  #f2ede2

root = Path(__file__).resolve().parent
image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)

# 圆角底：比正圆更稳，16px 下不会看着像个点
draw.rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=7, fill=BG)

# 肉垫：一个掌心 + 三个脚趾，居中偏下
draw.ellipse([9, 14, 23, 25], fill=FG)
draw.ellipse([5, 8, 10, 14], fill=FG)
draw.ellipse([13, 6, 19, 12], fill=FG)
draw.ellipse([22, 8, 27, 14], fill=FG)

out = root / "tray.png"
image.save(out)
print(f"{out} ({out.stat().st_size} bytes)")
